#!/usr/bin/env python3
"""Independent MusicXML read-back (3.0.0-rc3, P0-06).

The exporter writes MusicXML through music21; rc2 verified it by re-importing it through music21 as well, and
compared a signature that skipped grace notes - so exporter and verifier could drop the same class of
symbols and agree. This reader shares no code with either: it walks the MusicXML with xml.etree only
(divisions, <backup>/<forward>, <chord/>, <grace/>, <tie>, <voice>, <staff>, <accidental>, <lyric>) and
compares what it finds with the canonical score.json, note by note:

  pitch, onset, duration, chord membership, rests, grace notes (order, value, slash, the note they precede),
  ties, staves, voices (as a partition of each measure/staff - voice NUMBERS may be renumbered by the writer,
  which notes sound together in one voice may not), lyrics (verse, text, syllabic), printed accidentals.

usage:
  mxlcheck.py check work/score.json OUT.musicxml [--parts P1,P6] [--lyrics work/lyrics_final.json]
  mxlcheck.py selftest work/score.json OUT.musicxml [...]   negative controls: every mutation class must be caught
Exit 0 = identical, 1 = differences (listed)."""
import argparse, copy, json, os, sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from fractions import Fraction as F

ACC = {'sharp': 1, 'flat': -1, 'natural': 0, 'double-sharp': 2, 'sharp-sharp': 2, 'flat-flat': -2}
CLASSES = ('pitch', 'onset', 'duration', 'chord', 'rest', 'grace', 'tie', 'staff', 'voice', 'lyric', 'accidental',
           'missing', 'extra', 'part')


# ----------------------------------------------------------------------------- MusicXML side (no music21)
def _tie(n):
    t = {x.get('type') for x in n.findall('tie')}
    return 'continue' if t == {'start', 'stop'} else (t.pop() if t else None)


def read_xml(path_or_root):
    """-> list of parts: dict(name, events=[dict(staff, voice, measure, onset, dur, rest, grace, gk, slash, type,
    notes=[(step, alter, octave, tie, printed)], lyrics=[(verse, text, syllabic)])])"""
    root = path_or_root if isinstance(path_or_root, ET.Element) else ET.parse(path_or_root).getroot()
    names = {sp.get('id'): (sp.findtext('part-name') or '') for sp in root.iter('score-part')}
    parts = []
    for P in root.findall('part'):
        div = 1
        evs = []
        for mi, M in enumerate(P.findall('measure')):
            cur = 0
            last = None
            gcount = Counter()
            for el in M:
                if el.tag == 'attributes':
                    div = int(el.findtext('divisions') or div)
                elif el.tag == 'backup':
                    cur -= int(el.findtext('duration'))
                elif el.tag == 'forward':
                    cur += int(el.findtext('duration'))
                elif el.tag == 'note':
                    staff = int(el.findtext('staff') or 1)
                    voice = (el.findtext('voice') or '1').strip()
                    g = el.find('grace')
                    dur = 0 if g is not None else int(el.findtext('duration') or 0)
                    p = el.find('pitch')
                    acc = el.findtext('accidental')
                    note = None if p is None else (p.findtext('step'), int(float(p.findtext('alter') or 0)),
                                                   int(p.findtext('octave')), _tie(el),
                                                   ACC.get((acc or '').strip()) if acc else None)
                    lyr = tuple((int(l.get('number') or 1), (l.findtext('text') or ''), l.findtext('syllabic') or 'single')
                                for l in el.findall('lyric'))
                    if el.find('chord') is not None and last is not None:
                        if note:
                            last['notes'].append(note)
                        last['lyrics'] += lyr
                        continue
                    on = cur
                    gk = None
                    if g is not None:
                        gk = gcount[(staff, voice, on)]
                        gcount[(staff, voice, on)] += 1
                    ev = dict(staff=staff, voice=voice, measure=mi, onset=F(on, div), dur=F(dur, div),
                              rest=el.find('rest') is not None, grace=g is not None, gk=gk,
                              slash=(g.get('slash') == 'yes') if g is not None else None,
                              type=el.findtext('type') if g is not None else None,
                              notes=[note] if note else [], lyrics=list(lyr), hidden=el.get('print-object') == 'no')
                    evs.append(ev)
                    last = ev
                    if g is None:
                        cur += dur
        parts.append(dict(name=names.get(P.get('id'), ''), events=evs))
    return parts


# ----------------------------------------------------------------------------- score.json side
def expected(sc, parts):
    import re
    out = []
    for pid in parts:
        p = next(q for q in sc['parts'] if q['id'] == pid)
        evs = []
        for e in sc['events']:
            if e['part'] != pid:
                continue
            m = re.search(r'\.g(\d+)$', e['id'])
            evs.append(dict(staff=e['staff'], voice=str(e['voice']), measure=e['measure'], onset=F(e['onset']),
                            dur=F(0) if e.get('grace') else F(e['dur']), rest=bool(e['rest']), grace=bool(e.get('grace')),
                            gk=(int(m.group(1)) if m else 0) if e.get('grace') else None,
                            slash=bool(e.get('grace_slash')) if e.get('grace') else None,
                            type=(e.get('type') or 'eighth') if e.get('grace') else None,
                            notes=[(n['step'], int(n['alter']), int(n['octave']), n.get('tie'), n.get('printed'))
                                   for n in e['notes']],
                            lyrics=[(int(l.get('verse', 1)), l['text'], l.get('syllabic') or 'single')
                                    for l in e.get('lyrics', [])], hidden=bool(e.get('hidden'))))
        out.append(dict(name=p['name'], events=evs))
    return out


def _grace_rank(evs):
    """grace order counted per (staff, voice, measure, onset): the writer's ids may skip numbers"""
    by = defaultdict(list)
    for e in evs:
        if e['grace']:
            by[(e['staff'], e['voice'], e['measure'], e['onset'])].append(e)
    for v in by.values():
        for k, e in enumerate(sorted(v, key=lambda e: e['gk'])):
            e['gk'] = k


def _key(e):
    return (e['staff'], e['measure'], e['onset'], e['grace'], e['gk'] if e['grace'] else -1)


def _fmt(e):
    return (f"s{e['staff']} m{e['measure']} @{e['onset']}" + (f" grace#{e['gk']}" if e['grace'] else '') +
            f" v{e['voice']} " + ('rest' if e['rest'] else ' '.join(f'{s}{a:+d}{o}' for s, a, o, *_ in sorted(e['notes']))))


def compare(exp_parts, got_parts):
    """-> list of (class, part, where, detail)"""
    diffs = []
    if len(exp_parts) != len(got_parts):
        diffs.append(('part', '-', '-', f'{len(exp_parts)} parts expected, {len(got_parts)} in the file'))
    for E, G in zip(exp_parts, got_parts):
        pn = E['name']
        if E['name'] != G['name']:
            diffs.append(('part', pn, '-', f'part name {G["name"]!r} in the file'))
        ev_e = [e for e in E['events'] if not (e['rest'] and e['hidden'])]
        ev_g = [e for e in G['events'] if not (e['rest'] and e['hidden'])]
        _grace_rank(ev_e); _grace_rank(ev_g)
        # hidden rests (print-object="no": the writer's fill-in for a voice that starts late) are not music and
        # were dropped above; a visible rest is matched by position and duration, any voice
        left_e, left_g = [], []
        ge = defaultdict(list); gg = defaultdict(list)
        for e in ev_e:
            ge[_key(e)].append(e)
        for e in ev_g:
            gg[_key(e)].append(e)
        for k in sorted(set(ge) | set(gg), key=lambda k: (k[0], k[1], k[2], k[3], k[4])):
            a, b = ge.get(k, []), gg.get(k, [])
            an = [e for e in a if not e['rest']]; bn = [e for e in b if not e['rest']]
            ar = [e for e in a if e['rest']]; br = [e for e in b if e['rest']]
            where = f's{k[0]} m{k[1]} @{k[2]}' + (f' grace#{k[4]}' if k[3] else '')
            # pitched events at one position: match voice-free by pitch set, then compare the rest
            pool = list(bn)
            for x in an:
                cand = [y for y in pool if sorted(n[:3] for n in y['notes']) == sorted(n[:3] for n in x['notes'])]
                if not cand:
                    cand = [y for y in pool if y['dur'] == x['dur']] or pool
                if not cand:
                    left_e.append(x)
                    continue
                y = cand[0]
                pool.remove(y)
                px, py = sorted(n[:3] for n in x['notes']), sorted(n[:3] for n in y['notes'])
                if px != py:
                    cls = 'chord' if len(px) != len(py) else 'pitch'
                    diffs.append((cls, pn, where, f'{px} expected, {py} in the file'))
                if x['dur'] != y['dur']:
                    diffs.append(('duration', pn, where, f'{x["dur"]} expected, {y["dur"]} in the file'))
                tx = sorted((n[:3], n[3]) for n in x['notes']); ty = sorted((n[:3], n[3]) for n in y['notes'])
                if px == py and tx != ty:
                    diffs.append(('tie', pn, where, f'{[t for t in tx if t not in ty]} expected, {[t for t in ty if t not in tx]} in the file'))
                ax = sorted((n[:3], n[4]) for n in x['notes']); ay = sorted((n[:3], n[4]) for n in y['notes'])
                if px == py and ax != ay:
                    diffs.append(('accidental', pn, where, f'printed {[t for t in ax if t not in ay]} expected, '
                                                           f'{[t for t in ay if t not in ax]} in the file'))
                if x['grace'] and (x['slash'] != y['slash'] or x['type'] != y['type']):
                    diffs.append(('grace', pn, where, f'grace {x["type"]}/slash={x["slash"]} expected, '
                                                      f'{y["type"]}/slash={y["slash"]} in the file'))
                if sorted(x['lyrics']) != sorted(y['lyrics']):
                    diffs.append(('lyric', pn, where, f'{x["lyrics"]} expected, {y["lyrics"]} in the file'))
                x['_match'] = y; y['_match'] = x
            left_g.extend(pool)
            # rests: a score rest must be in the file (any voice) with its duration
            rp = list(br)
            for x in ar:
                y = next((y for y in rp if y['dur'] == x['dur']), None)
                if y is None:
                    diffs.append(('rest', pn, where, f'rest {x["dur"]} not in the file'))
                else:
                    rp.remove(y)
                    x['_match'] = y; y['_match'] = x
            for y in rp:        # a VISIBLE rest the score does not have (writer fill-ins are print-object="no")
                diffs.append(('rest', pn, where, f'visible rest {y["dur"]} in the file, not in the score'))
        # unmatched events: the same notes on the other staff = 'staff'; in the same bar/staff at another onset =
        # 'onset'; everything else missing/extra ('grace' for grace notes)
        def pk(e):
            return (e['grace'], tuple(sorted(n[:3] for n in e['notes'])))
        for x in list(left_e):
            y = next((y for y in left_g if pk(y) == pk(x) and y['measure'] == x['measure'] and y['onset'] == x['onset']
                      and y['staff'] != x['staff']), None)
            cls = 'staff'
            if y is None:
                y = next((y for y in left_g if pk(y) == pk(x) and y['measure'] == x['measure'] and y['staff'] == x['staff']), None)
                cls = 'onset'
            if y is not None:
                left_e.remove(x); left_g.remove(y)
                diffs.append((cls, pn, f's{x["staff"]} m{x["measure"]} @{x["onset"]}',
                              f'{_fmt(x)} expected, {_fmt(y)} in the file'))
        for x in left_e:
            diffs.append(('grace' if x['grace'] else 'missing', pn, f's{x["staff"]} m{x["measure"]} @{x["onset"]}',
                          'not in the file: ' + _fmt(x)))
        for y in left_g:
            diffs.append(('grace' if y['grace'] else 'extra', pn, f's{y["staff"]} m{y["measure"]} @{y["onset"]}',
                          'in the file, not in the score: ' + _fmt(y)))
        # voices: the partition of each (staff, measure) into voices must be the same (labels may differ)
        part_e = defaultdict(lambda: defaultdict(set)); part_g = defaultdict(lambda: defaultdict(set))
        for e in ev_e:
            if '_match' in e:
                part_e[(e['staff'], e['measure'])][e['voice']].add(id(e['_match']))
        for e in ev_g:
            if '_match' in e:
                part_g[(e['staff'], e['measure'])][e['voice']].add(id(e))
        for sm in sorted(set(part_e) | set(part_g)):
            A = sorted(sorted(v) for v in part_e[sm].values())
            # the writer may split a score voice only by adding fill-in rests; compare on matched events
            B = sorted(sorted(v) for v in part_g[sm].values() if v)
            if A != B:
                diffs.append(('voice', pn, f's{sm[0]} m{sm[1]}', f'{len(A)} voice(s) expected, notes grouped into '
                                                                 f'{len(B)} voice(s) differently in the file'))
        for e in ev_e + ev_g:
            e.pop('_match', None)
    return diffs


def check(sc, xml, parts, lyr=None):
    import score as SC
    src = SC.with_reviewed_lyrics(sc, lyr) if lyr is not None else sc
    return compare(expected(src, parts), read_xml(xml))


# ----------------------------------------------------------------------------- negative controls
def _notes(root, pred=lambda n: True):
    return [n for n in root.iter('note') if pred(n)]


def mutations(root):
    """one mutation per class the reader must catch; each returns a mutated copy (or None if no target)"""
    def m(fn):
        r = copy.deepcopy(root)
        return r if fn(r) else None

    def pitch(r):
        n = _notes(r, lambda n: n.find('pitch') is not None and n.find('grace') is None)[len(_notes(r)) // 3]
        st = n.find('pitch/step'); st.text = 'C' if st.text != 'C' else 'D'; return True

    def onset(r):          # swap the durations of two consecutive notes of different length: onsets move
        ns = _notes(r, lambda n: n.find('grace') is None and n.find('chord') is None and n.find('duration') is not None)
        for a, b in zip(ns, ns[1:]):
            if a.findtext('duration') != b.findtext('duration') and a.findtext('voice') == b.findtext('voice'):
                da, db = a.find('duration'), b.find('duration'); da.text, db.text = db.text, da.text
                return True

    def duration(r):
        n = _notes(r, lambda n: n.find('grace') is None and n.find('duration') is not None and n.find('rest') is None)[-5]
        d = n.find('duration'); d.text = str(int(d.text) * 2); return True

    def chord(r):
        n = _notes(r, lambda n: n.find('chord') is not None)[0]
        par = next(p for p in r.iter() if n in list(p)); par.remove(n); return True

    def rest(r):
        n = _notes(r, lambda n: n.find('rest') is not None and n.get('print-object') != 'no')[0]
        n.remove(n.find('rest'))
        p = ET.SubElement(n, 'pitch'); ET.SubElement(p, 'step').text = 'C'; ET.SubElement(p, 'octave').text = '4'
        return True

    def grace(r):
        n = _notes(r, lambda n: n.find('grace') is not None)
        if not n:
            return False
        par = next(p for p in r.iter() if n[0] in list(p)); par.remove(n[0]); return True

    def grace_slash(r):
        n = _notes(r, lambda n: n.find('grace') is not None)
        if not n:
            return False
        g = n[0].find('grace'); g.set('slash', 'no' if g.get('slash') == 'yes' else 'yes'); return True

    def tie(r):
        n = _notes(r, lambda n: n.find('tie') is not None)[0]
        for t in n.findall('tie'):
            n.remove(t)
        return True

    def staff(r):
        n = _notes(r, lambda n: n.findtext('staff') == '1' and n.find('chord') is None and n.find('rest') is None
                   and n.find('grace') is None)
        if not n:
            return False
        n[len(n) // 2].find('staff').text = '2'; return True

    def voice(r):          # move one note of a two-voice measure into the other voice
        for M in r.iter('measure'):
            ns = [n for n in M.findall('note') if n.find('rest') is None and n.find('chord') is None and n.find('grace') is None]
            vs = sorted({n.findtext('voice') for n in ns if n.findtext('staff') in (None, '1')} - {None})
            if len(vs) >= 2:
                n = next(n for n in ns if n.findtext('voice') == vs[0] and n.findtext('staff') in (None, '1'))
                n.find('voice').text = vs[1]; return True

    def lyric(r):
        t = next(r.iter('lyric')).find('text'); t.text = (t.text or '') + 'x'; return True

    def accidental(r):
        n = _notes(r, lambda n: n.find('accidental') is not None)[0]
        n.remove(n.find('accidental')); return True

    return {k: m(f) for k, f in dict(pitch=pitch, onset=onset, duration=duration, chord=chord, rest=rest, grace=grace,
                                     grace_slash=grace_slash, tie=tie, staff=staff, voice=voice, lyric=lyric,
                                     accidental=accidental).items()}


def selftest(sc, xml, parts, lyr=None):
    """-> dict(baseline=[diffs], controls={name: n_diffs or None if no target})"""
    import score as SC
    src = SC.with_reviewed_lyrics(sc, lyr) if lyr is not None else sc
    exp = expected(src, parts)
    root = ET.parse(xml).getroot()
    res = dict(baseline=compare(copy.deepcopy(exp), read_xml(root)), controls={})
    for name, r in mutations(root).items():
        if r is None:
            res['controls'][name] = None
            continue
        d = compare(copy.deepcopy(exp), read_xml(r))
        cls = Counter(x[0] for x in d)
        # caught = a difference of the injected class (a mutation reported only as some other class is a miss)
        res['controls'][name] = dict(n=len(d), classes=dict(cls), caught=bool(set(cls) & EXPECT[name]))
    return res


EXPECT = dict(pitch={'pitch'}, onset={'onset'}, duration={'duration'}, chord={'chord'}, rest={'rest'},
              grace={'grace'}, grace_slash={'grace'}, tie={'tie'}, staff={'staff'}, voice={'voice'}, lyric={'lyric'},
              accidental={'accidental'})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['check', 'selftest'])
    ap.add_argument('score'); ap.add_argument('xml')
    ap.add_argument('--parts', default='')
    ap.add_argument('--lyrics', default='')
    a = ap.parse_args()
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import score as SC
    sc = SC.load(a.score)
    parts = [x for x in a.parts.split(',') if x] or [p['id'] for p in sc['parts']]
    lyr = json.load(open(a.lyrics)) if a.lyrics and os.path.exists(a.lyrics) else None
    if a.cmd == 'check':
        d = check(sc, a.xml, parts, lyr)
        by = Counter(x[0] for x in d)
        for x in d[:40]:
            print(' ', *x)
        print(f'{len(d)} differences' + (f' {dict(by)}' if d else ' - the file holds exactly the score'))
        sys.exit(1 if d else 0)
    res = selftest(sc, a.xml, parts, lyr)
    print('baseline differences:', len(res['baseline']))
    for k, v in res['controls'].items():
        print(f'  {k:12s} ' + ('no target in this file' if v is None else
                               ('CAUGHT' if v['caught'] else 'MISSED') + f' {v["classes"]}'))
    missed = [k for k, v in res['controls'].items() if v is not None and not v['caught']]
    sys.exit(1 if res['baseline'] or missed else 0)


if __name__ == '__main__':
    main()
