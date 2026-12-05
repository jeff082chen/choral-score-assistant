"""Divisi: split one written vocal part into its sub-parts (S -> S1 / S2) for practice MIDI and audio.

A choral staff that divides shows it in one of three ways (references/divisi.md has the conventions and sources):
  chords      the sub-parts share stems (same rhythm): one event with 2+ notes. The TOP note belongs to part 1,
              the BOTTOM note to the last part; a chord of fewer notes than parts gives its top note to part 1 and
              its bottom note to the last part, and the parts in between are reported (the print does not say who
              doubles whom).
  voices      the sub-parts have their own stems (different rhythms): voice rank on the staff in this bar decides -
              the first (stem-up) voice is part 1, the next is part 2 - by VOICE, not by pitch, so crossed parts
              stay on their own line. Where the other voice has nothing at all (no note, no rest: engravers drop the
              rests of an inactive voice) the line is sung by both; a printed rest keeps that sub-part silent.
  unison      one note on one stem in a bar that is otherwise divided, or any bar without divisi: everyone sings it,
              so it is copied to every sub-part.
Notes keep their ties; a tie whose partner went to another sub-part ends where it is (reported, not invented).

Library:  split(sc, part_ids, n=2) -> (sc2, report)   sc2: the listed parts replaced by n sub-parts each
          coverage(sc, sc2, part_ids) -> [problems]    every sounding note of the written part is in >= 1 sub-part
CLI:      divisi.py report work/score.json --parts S,A,T,B [--n 2]   where each part divides, and the questions
"""
import argparse, copy, json, os, sys
from collections import defaultdict
from fractions import Fraction as Fr
sys.path.insert(0, os.path.dirname(__file__))
import music


def F(x):
    return Fr(x) if not isinstance(x, Fr) else x


def _midi(n):
    return music.midi_number(n['step'], n['octave'], n.get('alter') or 0)


def _rank_targets(k, n):
    """note index (0 = top) -> sub-part index, for a chord of k notes and n sub-parts"""
    if k == 1:
        return [list(range(n))]
    if k >= n:
        return [[min(n - 1, round(i * (n - 1) / (k - 1)))] for i in range(k)]
    return [[0]] + [[i] for i in range(1, k - 1)] + [[n - 1]]


def split(sc, part_ids, n=2):
    sc2 = copy.deepcopy(sc)
    rep = dict(n=n, parts={})
    keep = [e for e in sc2['events'] if e['part'] not in part_ids]
    new_parts = []
    by = defaultdict(list)
    for e in sc2['events']:
        if e['part'] in part_ids:
            by[(e['part'], e['staff'], e['measure'])].append(e)
    for p in sc2['parts']:
        if p['id'] not in part_ids:
            new_parts.append(p)
            continue
        r = rep['parts'][p['id']] = dict(name=p['name'], divided_bars=[], chord_bars=[], voice_bars=[],
                                         middle_unassigned=[], over_n=[], crossings=[], ties_cut=[])
        for k in range(n):
            q = copy.deepcopy(p)
            q['id'] = f'{p["id"]}d{k + 1}'
            q['name'] = f'{p["name"]} {k + 1}'
            q['divisi_of'] = p['id']
            new_parts.append(q)
        for (pid, staff, m), evs in sorted((x for x in by.items() if x[0][0] == p['id']), key=lambda x: x[0][2]):
            voices = sorted({str(e['voice']) for e in evs if not e['grace']}, key=lambda v: (len(v), v))
            sounding_voices = sorted({str(e['voice']) for e in evs if not e['grace'] and not e['rest']},
                                     key=lambda v: (len(v), v))
            multi = len(sounding_voices) > 1
            divided = multi or any(len(e['notes']) > 1 for e in evs if not e['rest'])
            if divided:
                r['divided_bars'].append(m)
            if multi:
                r['voice_bars'].append(m)
            if any(len(e['notes']) > 1 for e in evs if not e['rest']):
                r['chord_bars'].append(m)
            spans = defaultdict(list)          # voice -> [(on, off)] of everything printed in it, rests included
            for e in evs:
                if not e['grace']:
                    spans[str(e['voice'])].append((F(e['onset']), F(e['onset']) + F(e['dur'])))
            rank = {v: min(i, n - 1) for i, v in enumerate(voices)}
            for e in evs:
                v = str(e['voice'])
                on, off = F(e['onset']), F(e['onset']) + F(e['dur'])
                if multi:
                    others = [w for w in voices if w != v]
                    covered = any(a < off and on < b for w in others for a, b in spans[w])
                    targets_ev = [rank[v]] if covered else list(range(n))
                    if not covered and rank[v] != 0 and len(voices) > 1:
                        pass                    # a lower voice alone in that span: everyone sings it (unison)
                else:
                    targets_ev = list(range(n))
                if e['rest'] or len(e['notes']) <= 1 or (multi and len(targets_ev) == 1):
                    for k in targets_ev:
                        keep.append(_copy_event(e, p['id'], k, e['notes']))
                    if multi and len(targets_ev) == 1 and len(e['notes']) > 1:
                        r['over_n'].append(dict(measure=m, event=e['id'], notes=len(e['notes']),
                                                note='a chord inside one voice of a voice-divided bar: kept together'))
                    continue
                notes = sorted(e['notes'], key=lambda x: -_midi(x))
                tg = _rank_targets(len(notes), n)
                per = defaultdict(list)
                for nt, ks in zip(notes, tg):
                    for k in ks:
                        if k in targets_ev:
                            per[k].append(nt)
                if len(notes) > n:
                    r['over_n'].append(dict(measure=m, event=e['id'], notes=len(notes)))
                if 2 <= len(notes) < n:
                    r['middle_unassigned'].append(dict(measure=m, event=e['id'], notes=len(notes)))
                for k in targets_ev:
                    if per.get(k):
                        keep.append(_copy_event(e, p['id'], k, per[k]))
            # crossings in voice-divided bars: part 1 below part 2 at the same moment
            if multi and len(voices) >= 2:
                v1, v2 = voices[0], voices[1]
                for e1 in (e for e in evs if str(e['voice']) == v1 and not e['rest'] and not e['grace']):
                    for e2 in (e for e in evs if str(e['voice']) == v2 and not e['rest'] and not e['grace']):
                        a1, b1 = F(e1['onset']), F(e1['onset']) + F(e1['dur'])
                        a2, b2 = F(e2['onset']), F(e2['onset']) + F(e2['dur'])
                        if a1 < b2 and a2 < b1 and min(map(_midi, e1['notes'])) < max(map(_midi, e2['notes'])):
                            r['crossings'].append(dict(measure=m, upper=e1['id'], lower=e2['id']))
    sc2['parts'] = new_parts
    sc2['events'] = keep
    # ties: a start whose continuation went to another sub-part ends there
    for p in new_parts:
        if not p.get('divisi_of'):
            continue
        evs = sorted((e for e in keep if e['part'] == p['id'] and not e['rest']),
                     key=lambda e: (e['measure'], F(e['onset'])))
        for i, e in enumerate(evs):
            for nt in e['notes']:
                if nt.get('tie') in ('start', 'continue'):
                    end = F(e['onset']) + F(e['dur'])
                    nxt = [x for x in evs[i + 1:] if (x['measure'] == e['measure'] and F(x['onset']) == end)
                           or (x['measure'] == e['measure'] + 1 and F(x['onset']) == 0
                               and end == F(sc2['measures'][e['measure']]['length']))]
                    if not any(_midi(y) == _midi(nt) for x in nxt for y in x['notes']):
                        rep['parts'][p['divisi_of']]['ties_cut'].append(dict(part=p['id'], note=nt['id']))
                        nt['tie'] = 'stop' if nt['tie'] == 'continue' else None
    return sc2, rep


def _copy_event(e, pid, k, notes):
    x = copy.deepcopy(e)
    x['part'] = f'{pid}d{k + 1}'
    x['id'] = f'{e["id"]}~d{k + 1}'
    x['notes'] = [dict(copy.deepcopy(nt), id=f'{nt["id"]}~d{k + 1}', divisi_src=nt['id']) for nt in notes]
    return x


def coverage(sc, sc2, part_ids):
    """independent of split(): every sounding note of a written part appears, same onset and pitch, in at least
    one of its sub-parts, and no sub-part sounds a note its written part does not have"""
    probs = []
    want = defaultdict(set)
    for e in sc['events']:
        if e['part'] in part_ids and not e['rest']:
            for nt in e['notes']:
                want[e['part']].add((e['measure'], F(e['onset']), _midi(nt), e['grace']))
    got = defaultdict(set)
    for e in sc2['events']:
        src = next((p.get('divisi_of') for p in sc2['parts'] if p['id'] == e['part']), None)
        if src in part_ids and not e['rest']:
            for nt in e['notes']:
                got[src].add((e['measure'], F(e['onset']), _midi(nt), e['grace']))
    for pid in part_ids:
        miss, extra = want[pid] - got[pid], got[pid] - want[pid]
        if miss:
            probs.append(f'{pid}: {len(miss)} notes in no sub-part, e.g. {sorted(miss)[:3]}')
        if extra:
            probs.append(f'{pid}: {len(extra)} sub-part notes not in the written part, e.g. {sorted(extra)[:3]}')
    return probs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('report')
    r.add_argument('score'); r.add_argument('--parts', required=True); r.add_argument('--n', type=int, default=2)
    a = ap.parse_args()
    from score import load
    from midi import resolve_parts
    sc = load(a.score)
    ids = resolve_parts(sc, [x for x in a.parts.split(',') if x.strip()])
    sc2, rep = split(sc, ids, a.n)
    num = {m['i'] if 'i' in m else k: m.get('number') for k, m in enumerate(sc['measures'])}
    for pid, x in rep['parts'].items():
        bars = lambda lst: ','.join(str(num.get(m, m + 1)) for m in lst) or '-'
        print(f'{pid} {x["name"]}: divided in bars {bars(x["divided_bars"])}')
        print(f'   chords (shared stems) {bars(x["chord_bars"])}; own stems {bars(x["voice_bars"])}')
        for k in ('over_n', 'middle_unassigned', 'crossings', 'ties_cut'):
            if x[k]:
                print(f'   {k}: {len(x[k])} e.g. {x[k][:2]}')
    for p in coverage(sc, sc2, ids):
        print('PROBLEM', p)


if __name__ == '__main__':
    main()
