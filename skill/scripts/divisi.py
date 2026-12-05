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

3.0.1 (P0-01): logical voice identity and four kinds of span.
  identity    a voice id keeps ONE sub-part across the piece: the staff's voice ids in order (1, 2, ...) are
              sub-parts 1, 2, ... (the last sub-part takes any further ids). 3.0.0 ranked the voices of each bar
              anew, so a bar holding only voice 2 made it sub-part 1.
  divided     another voice sounds at the same time: each voice on its own sub-part.
  one rests   another voice PRINTS A REST at that time: this voice's sub-part sings, the other rests. 3.0.0 counted
              only sounding voices, so a bar whose second voice only rested was treated as undivided and the
              resting sub-part got the other's notes (and both its rest and those notes).
  unison      one voice, the staff's first, with single notes: everybody sings them (chords split by pitch).
  uncertain   the print does not say: a voice alone where the other voice prints NOTHING (no note, no rest) in a
              bar that has both, or a bar written only in a later voice. split(..., uncertain='unison' | 'rest')
              decides; without a decision these spans are listed and verify_uncertain() makes them a release
              problem. 'unison' is the engraving convention of references/divisi.md (and 3.0.0 behaviour).

Library:  split(sc, part_ids, n=2, uncertain=None) -> (sc2, report)   the listed parts replaced by n sub-parts each
          coverage(sc, sc2, part_ids) -> [problems]    every sounding note of the written part is in >= 1 sub-part
          verify_lanes(sc, sc2, part_ids, uncertain=None) -> [problems]   3.0.1: EACH sub-part against its own
                      expected line (pitch, onset, duration, rests, ties), derived independently of split()
          verify_uncertain(report) -> [problems]       uncertain spans without a decision
CLI:      divisi.py report work/score.json --parts S,A,T,B [--n 2]   where each part divides, and the questions
"""
import argparse, copy, json, math, os, sys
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
        # nearest sub-part; a note exactly between two goes to the upper one (3.0.1: round() rounded half to even,
        # so the tie-break flipped between chords)
        return [[min(n - 1, math.ceil(Fr(i * (n - 1), k - 1) - Fr(1, 2)))] for i in range(k)]
    return [[0]] + [[i] for i in range(1, k - 1)] + [[n - 1]]


def voice_identity(sc, pid, n):
    """{staff: {voice id: sub-part index}} over the WHOLE piece (logical voice identity, 3.0.1)"""
    ids = defaultdict(set)
    for e in sc['events']:
        if e['part'] == pid and not e['grace']:
            ids[e['staff']].add(str(e['voice']))
    return {st: {v: min(i, n - 1) for i, v in enumerate(sorted(vs, key=lambda v: (len(v), v)))}
            for st, vs in ids.items()}


def split(sc, part_ids, n=2, uncertain=None):
    if uncertain not in (None, 'unison', 'rest'):
        raise ValueError(f'uncertain must be unison or rest, not {uncertain!r}')
    policy = uncertain or 'unison'
    sc2 = copy.deepcopy(sc)
    rep = dict(n=n, parts={}, uncertain_policy=uncertain)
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
                                         middle_unassigned=[], over_n=[], crossings=[], ties_cut=[],
                                         one_rests=[], uncertain=[], identity_fallback=[])
        ident = voice_identity(sc, p['id'], n)
        r['identity'] = {str(st): m_ for st, m_ in ident.items()}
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
            # 3.0.1: a voice that only prints rests in this bar still divides it (its sub-part rests)
            multi = len(voices) > 1
            divided = len(sounding_voices) > 1 or any(len(e['notes']) > 1 for e in evs if not e['rest'])
            if divided:
                r['divided_bars'].append(m)
            if len(sounding_voices) > 1:
                r['voice_bars'].append(m)
            if any(len(e['notes']) > 1 for e in evs if not e['rest']):
                r['chord_bars'].append(m)
            spans = defaultdict(list)          # voice -> [(on, off, rest)] of everything printed in it
            for e in evs:
                if not e['grace']:
                    spans[str(e['voice'])].append((F(e['onset']), F(e['onset']) + F(e['dur']), e['rest']))
            rank = {v: ident.get(staff, {}).get(v, 0) for v in voices}
            if multi and len(set(rank.values())) < min(len(voices), n):
                # two voices of this bar on one sub-part while another is free: the ids are not consistent here
                r['identity_fallback'].append(dict(measure=m, staff=staff, voices=voices))
                rank = {v: min(i, n - 1) for i, v in enumerate(voices)}
            lone_later = not multi and voices and rank[voices[0]] != 0
            if lone_later:
                r['uncertain'].append(dict(measure=m, staff=staff, voice=voices[0], onset='0', why='only a later '
                                           'voice is written in this bar: do the other sub-parts rest or sing it?'))
            for e in evs:
                v = str(e['voice'])
                on, off = F(e['onset']), F(e['onset']) + F(e['dur'])
                own = False
                if multi:
                    others = [(a, b, rr) for w in voices if w != v for a, b, rr in spans[w] if a < off and on < b]
                    if others:
                        targets_ev = [rank[v]]
                        own = True
                        if not e['rest'] and not e['grace'] and all(rr for _, _, rr in others):
                            r['one_rests'].append(dict(measure=m, event=e['id'], sings=rank[v] + 1))
                    else:
                        if not e['grace'] and not e['rest']:      # a lone rest is silence either way
                            r['uncertain'].append(dict(measure=m, staff=staff, voice=v, onset=str(on),
                                                       why='the other voice prints nothing here (no note, no rest)'))
                        targets_ev = list(range(n)) if policy == 'unison' else [rank[v]]
                        own = policy == 'rest'
                elif lone_later and policy == 'rest':
                    targets_ev, own = [rank[v]], True
                else:
                    targets_ev = list(range(n))
                if e['rest'] or len(e['notes']) <= 1 or own:
                    for k in targets_ev:
                        keep.append(_copy_event(e, p['id'], k, e['notes']))
                    if own and len(e['notes']) > 1:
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
            if len(sounding_voices) >= 2:
                v1, v2 = sorted(voices, key=lambda v: rank[v])[:2]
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


# ----------------------------------------------------------------------------- 3.0.1 (P0-01): per sub-part check
def _lane_targets(k, n):
    """independent of _rank_targets: pitch rank (0 = top) of a k-note chord -> sub-part indices"""
    if k == 1:
        return [set(range(n))]
    out = []
    for i in range(k):
        if k >= n:
            x = Fr(i * (n - 1), k - 1)                  # position among the sub-parts
            lo = x.numerator // x.denominator
            out.append({lo if x - lo <= Fr(1, 2) else lo + 1})
        else:
            out.append({0} if i == 0 else {n - 1} if i == k - 1 else {i})
    return out


def expected_lanes(sc, pid, n, uncertain=None):
    """what EACH sub-part of written part pid must hold, worked out from the written score alone:
    {k: {'notes': Counter((measure, onset, dur, midi)), 'rests': Counter((measure, onset, dur))}}.
    Written separately from split() (slices of printed time per staff-bar, identity from the whole piece) so that a
    defect in one is not repeated in the other."""
    from collections import Counter
    pol = uncertain or 'unison'
    ids = defaultdict(set)
    for e in sc['events']:
        if e['part'] == pid and not e['grace']:
            ids[e['staff']].add(str(e['voice']))
    order = {st: sorted(vs, key=lambda v: (len(v), v)) for st, vs in ids.items()}
    lanes = {k: dict(notes=Counter(), rests=Counter()) for k in range(n)}
    bars = defaultdict(list)
    for e in sc['events']:
        if e['part'] == pid:
            bars[(e['staff'], e['measure'])].append(e)
    for (st, m), evs in bars.items():
        printed = defaultdict(list)
        for e in evs:
            if not e['grace']:
                printed[str(e['voice'])].append((F(e['onset']), F(e['onset']) + F(e['dur'])))
        here = sorted(printed, key=lambda v: (len(v), v))
        lane_of = {v: min(order[st].index(v), n - 1) for v in here}
        if len(here) > 1 and len(set(lane_of.values())) < min(len(here), n):
            lane_of = {v: min(i, n - 1) for i, v in enumerate(here)}
        for e in evs:
            v = str(e['voice'])
            a, b = F(e['onset']), F(e['onset']) + F(e['dur'])
            if len(here) > 1:
                alone = not any(x < b and a < y for w in here if w != v for x, y in printed[w])
                whole = (not alone) or pol == 'rest'
                ks = {lane_of[v]} if whole else set(range(n))
            else:
                first = lane_of.get(v, 0) == 0
                whole = not first and pol == 'rest'
                ks = {lane_of.get(v, 0)} if whole else set(range(n))
            if e['rest']:
                for k in ks:
                    lanes[k]['rests'][(m, a, F(e['dur']))] += 1
                continue
            ps = sorted((_midi(nt) for nt in e['notes']), reverse=True)
            if whole or len(ps) == 1:
                for k in ks:
                    for q in ps:
                        lanes[k]['notes'][(m, a, F(e['dur']), q, e['grace'])] += 1
            else:
                for q, tks in zip(ps, _lane_targets(len(ps), n)):
                    for k in tks & ks:
                        lanes[k]['notes'][(m, a, F(e['dur']), q, e['grace'])] += 1
    return lanes


def verify_lanes(sc, sc2, part_ids, uncertain=None):
    """3.0.1: every sub-part against its own expected line - pitch, onset, duration and rests per sub-part (not the
    union), a rest sounding together with a note on one line, and ties (no tie without a same-pitch continuation
    on its line; no written tie cut when both notes sit on the same line)"""
    from collections import Counter
    probs = []
    for pid in part_ids:
        subs = sorted((q['id'] for q in sc2['parts'] if q.get('divisi_of') == pid),
                      key=lambda x: int(x.rsplit('d', 1)[1]))
        if not subs:
            probs.append(f'{pid}: no sub-parts')
            continue
        exp = expected_lanes(sc, pid, len(subs), uncertain)
        for k, q in enumerate(subs):
            evs = [e for e in sc2['events'] if e['part'] == q]
            got_n = Counter((e['measure'], F(e['onset']), F(e['dur']), _midi(nt), e['grace'])
                            for e in evs if not e['rest'] for nt in e['notes'])
            got_r = Counter((e['measure'], F(e['onset']), F(e['dur'])) for e in evs if e['rest'])
            for what, want, got in (('notes', exp[k]['notes'], got_n), ('rests', exp[k]['rests'], got_r)):
                miss, extra = want - got, got - want
                if miss:
                    probs.append(f'{q}: {sum(miss.values())} expected {what} missing (pitch/onset/duration), '
                                 f'e.g. {sorted(miss)[:2]}')
                if extra:
                    probs.append(f'{q}: {sum(extra.values())} {what} that this sub-part does not sing, '
                                 f'e.g. {sorted(extra)[:2]}')
            # a rest and a note at the same time on one line (the 3.0.0 symptom of a resting voice)
            for r_ in (e for e in evs if e['rest']):
                a, b = F(r_['onset']), F(r_['onset']) + F(r_['dur'])
                hit = [e['id'] for e in evs if not e['rest'] and not e['grace'] and e['measure'] == r_['measure']
                       and F(e['onset']) < b and a < F(e['onset']) + F(e['dur'])]
                if hit:
                    probs.append(f'{q}: rest {r_["id"]} sounds together with {hit[:2]}')
            # ties on the line
            notes = [(e, nt) for e in evs if not e['rest'] for nt in e['notes']]
            ends = defaultdict(set)
            for e, nt in notes:
                ends[(e['measure'], F(e['onset']))].add(_midi(nt))
            lens = {i: F(mm.get('length', 0)) for i, mm in enumerate(sc2['measures'])}
            for e, nt in notes:
                if nt.get('tie') in ('start', 'continue'):
                    end = F(e['onset']) + F(e['dur'])
                    nxt = (e['measure'] + 1, F(0)) if end >= lens.get(e['measure'], end + 1) else (e['measure'], end)
                    if _midi(nt) not in ends.get(nxt, set()):
                        probs.append(f'{q}: tie from {nt["id"]} has no same-pitch continuation on this line')
        # a written tie whose two notes landed on the same line must stay
        src = {}
        for q in subs:
            for e in sc2['events']:
                if e['part'] == q and not e['rest']:
                    for nt in e['notes']:
                        src[(q, nt.get('divisi_src'))] = nt
        wn = {nt['id']: (e, nt) for e in sc['events'] if e['part'] == pid and not e['rest'] for nt in e['notes']}
        by_t = defaultdict(list)
        for e, nt in wn.values():
            by_t[(e['measure'], F(e['onset']), _midi(nt))].append(nt['id'])
        lens = {i: F(mm.get('length', 0)) for i, mm in enumerate(sc['measures'])}
        for e, nt in wn.values():
            if nt.get('tie') not in ('start', 'continue'):
                continue
            end = F(e['onset']) + F(e['dur'])
            nxt = (e['measure'] + 1, F(0)) if end >= lens.get(e['measure'], end + 1) else (e['measure'], end)
            for nid2 in by_t.get(nxt + (_midi(nt),), []):
                for q in subs:
                    a_, b_ = src.get((q, nt['id'])), src.get((q, nid2))
                    if a_ is not None and b_ is not None and a_.get('tie') not in ('start', 'continue'):
                        probs.append(f'{q}: written tie {nt["id"]} -> {nid2} is on this line but was cut')
    return probs


def verify_uncertain(rep):
    """uncertain spans are a release problem until the user / plan decides (split(..., uncertain=...))"""
    if rep.get('uncertain_policy'):
        return []
    out = []
    for pid, x in rep['parts'].items():
        if x.get('uncertain'):
            u = x['uncertain']
            out.append(f'{pid}: {len(u)} divisi spans the print does not decide (e.g. bar '
                       f'{u[0]["measure"] + 1}: {u[0]["why"]}) - answer unison or rest (midi.py --divisi-uncertain, '
                       'job playback.divisi_uncertain)')
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('report')
    r.add_argument('score'); r.add_argument('--parts', required=True); r.add_argument('--n', type=int, default=2)
    r.add_argument('--uncertain', choices=['unison', 'rest'], default=None)
    a = ap.parse_args()
    from score import load
    from midi import resolve_parts
    sc = load(a.score)
    ids = resolve_parts(sc, [x for x in a.parts.split(',') if x.strip()])
    sc2, rep = split(sc, ids, a.n, a.uncertain)
    num = {m['i'] if 'i' in m else k: m.get('number') for k, m in enumerate(sc['measures'])}
    for pid, x in rep['parts'].items():
        bars = lambda lst: ','.join(str(num.get(m, m + 1)) for m in lst) or '-'
        print(f'{pid} {x["name"]}: divided in bars {bars(x["divided_bars"])}')
        print(f'   chords (shared stems) {bars(x["chord_bars"])}; own stems {bars(x["voice_bars"])}')
        for k in ('over_n', 'middle_unassigned', 'crossings', 'ties_cut'):
            if x[k]:
                print(f'   {k}: {len(x[k])} e.g. {x[k][:2]}')
    for k in ('one_rests', 'uncertain', 'identity_fallback'):
        for pid, x in rep['parts'].items():
            if x.get(k):
                print(f'{pid} {k}: {len(x[k])} e.g. {x[k][:2]}')
    for p in coverage(sc, sc2, ids) + verify_lanes(sc, sc2, ids, a.uncertain) + verify_uncertain(rep):
        print('PROBLEM', p)


if __name__ == '__main__':
    main()
