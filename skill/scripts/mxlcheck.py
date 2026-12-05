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

3.0.0-rc4 (P0-02) adds the semantics around the notes - rc3 reported 0 differences for a file whose time and key
signatures had been changed:
  time / key / clef      as change timelines per part (time, key) and per staff (clef); a writer restating an
                         unchanged value is equivalent, a missing, extra or different change is not
  transpose              <transpose> chromatic / diatonic of a transposing part (score.json stores WRITTEN pitch)
  ottava                 <octave-shift> spans: which notes are under an 8va/8vb/15ma line (pitches are sounding)
  tempo                  metronome marks (bpm in the beat unit incl. dots) and the <sound tempo> they play at
  repeat / ending / jump repeat barlines and times, volta brackets, D.C./D.S./Fine/Segno/Coda (+ <sound>)
  voice_identity         one logical voice of a staff keeps ONE voice number across the whole piece
  dots / tuplet          printed value (type, dots) and time-modification ratio of every note, and the file's
                         <duration> agreeing with the printed value it shows ('notation')
Each class is tagged as printed notation, playback semantics or both (LAYER); `unsupported(sc)` lists what the
exporter cannot write, and a formal MusicXML release is blocked while the list is not empty.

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
           'missing', 'extra', 'part', 'time', 'key', 'clef', 'transpose', 'ottava', 'tempo', 'repeat', 'ending', 'jump',
           'voice_identity', 'dots', 'tuplet', 'notation')
# which meaning a difference changes: what is printed, what is played, or both (P0-02: kept apart in the report)
LAYER = dict(pitch='both', onset='both', duration='both', chord='both', rest='both', grace='both', tie='both',
             staff='printed', voice='printed', lyric='printed', accidental='printed', missing='both', extra='both',
             part='both', time='both', key='printed', clef='printed', transpose='both', ottava='printed', tempo='both',
             repeat='both', ending='both', jump='both', voice_identity='printed', dots='printed', tuplet='printed',
             notation='both')
TYPE_QL = {'maxima': F(32), 'long': F(16), 'breve': F(8), 'whole': F(4), 'half': F(2), 'quarter': F(1),
           'eighth': F(1, 2), '16th': F(1, 4), '32nd': F(1, 8), '64th': F(1, 16), '128th': F(1, 32), '256th': F(1, 64)}
CLEFS = {'treble': ('G', 2, 0), 'treble8': ('G', 2, -1), 'treble8va': ('G', 2, 1), 'bass': ('F', 4, 0),
         'bass8': ('F', 4, -1), 'alto': ('C', 3, 0), 'tenor': ('C', 4, 0), 'soprano': ('C', 1, 0), 'baritone': ('F', 3, 0)}
JUMPS = {   # score.json jump name (music21 RepeatExpression class) -> (MusicXML <sound> attributes, words)
    'Fine': ({'fine': 'yes'}, 'Fine'), 'DaCapo': ({'dacapo': 'yes'}, 'D.C.'),
    'DaCapoAlFine': ({'dacapo': 'yes'}, 'D.C. al Fine'), 'DaCapoAlCoda': ({'dacapo': 'yes'}, 'D.C. al Coda'),
    'DalSegno': ({'dalsegno': 'segno'}, 'D.S.'), 'DalSegnoAlFine': ({'dalsegno': 'segno'}, 'D.S. al Fine'),
    'DalSegnoAlCoda': ({'dalsegno': 'segno'}, 'D.S. al Coda'), 'Segno': ({'segno': 'segno'}, None),
    'Coda': ({'coda': 'coda'}, None), 'AlCoda': ({'tocoda': 'coda'}, 'To Coda')}


def tempo_beat(unit, ndots):
    q = TYPE_QL.get(unit, F(1))
    return q * (2 - F(1, 2 ** ndots))


def norm_ending(x):
    if x in (None, '', [], 0):
        return ()
    if isinstance(x, (list, tuple)):
        return tuple(sorted(int(v) for v in x))
    return tuple(sorted(int(v) for v in str(x).replace(' ', '').split(',') if v))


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
        sem = dict(attrs=[], transpose=None, tempos=[], measures=[])
        ott = {}                                   # staff -> active octave shift (octaves; +1 = 8va)
        for mi, M in enumerate(P.findall('measure')):
            cur = 0
            last = None
            gcount = Counter()
            mrec = dict(repeat_start=False, repeat_end=0, ending=set(), jumps=set())
            sem['measures'].append(mrec)
            for el in M:
                if el.tag == 'attributes':
                    div = int(el.findtext('divisions') or div)
                    on = F(cur, div)
                    for k in el.findall('key'):
                        sem['attrs'].append(('key', None, mi, on, int(k.findtext('fifths') or 0)))
                    for t in el.findall('time'):
                        sem['attrs'].append(('time', None, mi, on, f"{t.findtext('beats')}/{t.findtext('beat-type')}"))
                    for c in el.findall('clef'):
                        sem['attrs'].append(('clef', int(c.get('number') or 1), mi, on,
                                             (c.findtext('sign'), int(c.findtext('line') or 0),
                                              int(c.findtext('clef-octave-change') or 0))))
                    tr = el.find('transpose')
                    if tr is not None and sem['transpose'] is None:
                        sem['transpose'] = (int(tr.findtext('chromatic') or 0) + 12 * int(tr.findtext('octave-change') or 0),
                                            int(tr.findtext('diatonic') or 0) + 7 * int(tr.findtext('octave-change') or 0))
                elif el.tag == 'direction':
                    on = F(cur, div) + F(int(el.findtext('offset') or 0), div)
                    st = int(el.findtext('staff') or 1)
                    for dt in el.findall('direction-type'):
                        for mm in dt.findall('metronome'):
                            if mm.findtext('per-minute'):
                                sem['tempos'].append(('mark', mi, on, round(float(mm.findtext('per-minute')), 2),
                                                      tempo_beat(mm.findtext('beat-unit'), len(mm.findall('beat-unit-dot')))))
                        for os_ in dt.findall('octave-shift'):
                            # a TIME span per staff (MuseScore writes the stop right after the last note of one
                            # voice, before a <backup> to the other voices under the same line)
                            ty, sz = os_.get('type'), int(os_.get('size') or 8)
                            n_oct = {8: 1, 15: 2, 22: 3}.get(sz, 1)
                            if ty in ('down', 'up'):
                                ott.setdefault(st, []).append([(mi, on), None, n_oct if ty == 'down' else -n_oct])
                            elif ty == 'stop' and ott.get(st) and ott[st][-1][1] is None:
                                ott[st][-1][1] = (mi, on)
                        if dt.find('segno') is not None:
                            mrec['jumps'].add('segno-sign')
                        if dt.find('coda') is not None:
                            mrec['jumps'].add('coda-sign')
                    snd = el.find('sound')
                    if snd is not None:
                        if snd.get('tempo'):
                            sem['tempos'].append(('sound', mi, on, round(float(snd.get('tempo')), 2), F(1)))
                        for k in ('fine', 'dacapo', 'dalsegno', 'segno', 'coda', 'tocoda'):
                            if snd.get(k):
                                mrec['jumps'].add(k)
                elif el.tag == 'sound':
                    for k in ('fine', 'dacapo', 'dalsegno', 'segno', 'coda', 'tocoda'):
                        if el.get(k):
                            mrec['jumps'].add(k)
                elif el.tag == 'barline':
                    rp = el.find('repeat')
                    if rp is not None and rp.get('direction') == 'forward':
                        mrec['repeat_start'] = True
                    if rp is not None and rp.get('direction') == 'backward':
                        mrec['repeat_end'] = int(rp.get('times') or 2) - 1
                    en = el.find('ending')
                    if en is not None:
                        mrec['ending'] |= set(norm_ending(en.get('number')))
                    if el.find('segno') is not None:
                        mrec['jumps'].add('segno-sign')
                    if el.find('coda') is not None:
                        mrec['jumps'].add('coda-sign')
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
                    tm = el.find('time-modification')
                    ev = dict(staff=staff, voice=voice, measure=mi, onset=F(on, div), dur=F(dur, div),
                              rest=el.find('rest') is not None, grace=g is not None, gk=gk,
                              slash=(g.get('slash') == 'yes') if g is not None else None,
                              type=el.findtext('type') if g is not None else None,
                              ptype=el.findtext('type'), dots=len(el.findall('dot')),
                              tm=F(int(tm.findtext('actual-notes')), int(tm.findtext('normal-notes'))) if tm is not None else F(1),
                              measure_rest=(el.find('rest') is not None and el.find('rest').get('measure') == 'yes'),
                              ottava=0,
                              notes=[note] if note else [], lyrics=list(lyr), hidden=el.get('print-object') == 'no')
                    evs.append(ev)
                    last = ev
                    if g is None:
                        cur += dur
        for e in evs:
            if e['notes']:
                pos = (e['measure'], e['onset'])
                for a, b, sh in ott.get(e['staff'], []):
                    if a <= pos and (b is None or pos < b):
                        e['ottava'] = sh
        parts.append(dict(name=names.get(P.get('id'), ''), events=evs, sem=sem))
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
                                    for l in e.get('lyrics', [])], hidden=bool(e.get('hidden')),
                            ptype=e.get('type'), dots=e.get('dots'), tm=_tuplet_ratio(e.get('tuplet')),
                            ottava=int(e.get('ottava', 0) or 0) if not e['rest'] else 0, svoice=str(e['voice'])))
        sem = dict(attrs=[], transpose=None, tempos=[], measures=[])
        for a in sc['attrs']:
            if a['part'] != pid:
                continue
            for k in ('key', 'time', 'clef'):
                if k in a:
                    v = CLEFS.get(a[k], ('?', 0, 0)) if k == 'clef' else a[k]
                    sem['attrs'].append((k, (a.get('staff') or 1) if k == 'clef' else None, a['measure'], F(a['offset']), v))
        tr = p.get('transpose')
        if tr and (tr.get('chromatic') or tr.get('diatonic')):
            sem['transpose'] = (int(tr.get('chromatic') or 0), int(tr.get('diatonic') or 0))
        for t in sc.get('tempos', []):
            sem['tempos'].append(('mark', t['measure'], F(t['offset']), round(float(t['bpm']), 2), F(t['beat'])))
        for m in sc['measures']:
            js = set()
            for j in m.get('jumps') or []:
                snd, _ = JUMPS.get(j, ({}, None))
                js |= set(snd)
                if j == 'Segno':
                    js.add('segno-sign')
                if j == 'Coda':
                    js.add('coda-sign')
            sem['measures'].append(dict(repeat_start=bool(m.get('repeat_start')), repeat_end=int(m.get('repeat_end') or 0),
                                        ending=set(norm_ending(m.get('ending'))), jumps=js))
        out.append(dict(name=p['name'], events=evs, sem=sem, staves=p.get('staves', 1)))
    return out


def _tuplet_ratio(t):
    """'3:2' / '3:2,5:4' (nested, outer first) -> combined actual/normal ratio"""
    r = F(1)
    for x in (t or '').split(','):
        if ':' in x:
            a, b = x.split(':')
            r *= F(int(a), int(b))
    return r


def unsupported(sc, parts=None):
    """semantics the exporter cannot write (a formal MusicXML must then be blocked, not silently lossy)"""
    out = []
    sel = set(parts or [p['id'] for p in sc['parts']])
    for a in sc['attrs']:
        if a['part'] in sel and 'clef' in a and a['clef'] not in CLEFS:
            out.append(f'clef {a["clef"]!r} (part {a["part"]}, bar {a["measure"] + 1})')
    for m in sc['measures']:
        for j in m.get('jumps') or []:
            if j not in JUMPS:
                out.append(f'jump {j!r} (bar {m["i"] + 1})')
    for e in sc['events']:
        if e['part'] in sel and abs(int(e.get('ottava', 0) or 0)) > 3:
            out.append(f'ottava {e["ottava"]} ({e["id"]})')
    for pid in sel:
        for st, mp in voice_slots(sc, pid).items():
            if mp is None:
                out.append(f'staff {st} of {pid}: more than 4 voices sound in one bar (MusicXML convention: 4 per staff)')
    return sorted(set(out))


def voice_slots(sc, pid):
    """{staff: {score voice: slot 0..3} | None}: a stable voice number per logical voice of a staff for the whole
    piece. Voices that never share a bar may share a slot (OMR labels such as 1, 2, 5, 6, 7 on a piano staff);
    voices that share a bar never do. Greedy colouring in voice order; None if a bar needs more than 4."""
    vkey = lambda v: (int(v) if str(v).isdigit() else 99, str(v))
    by = defaultdict(lambda: defaultdict(set))
    for e in sc['events']:
        if e['part'] == pid:
            by[e['staff']][e['measure']].add(str(e['voice']))
    out = {}
    for st, bars in by.items():
        vs = sorted({v for b in bars.values() for v in b}, key=vkey)
        nb = {v: set() for v in vs}
        for b in bars.values():
            for v in b:
                nb[v] |= b - {v}
        slot = {}
        for v in vs:
            used = {slot[u] for u in nb[v] if u in slot}
            free = [k for k in range(4) if k not in used]
            if not free:
                slot = None
                break
            slot[v] = free[0]
        out[st] = slot
    return out


def _timeline(items):
    """[(measure, onset, value)] -> list of CHANGES: a restated, unchanged value is dropped (equivalent)"""
    out, prev = [], object()
    for m, on, v in sorted(set(items), key=lambda x: (x[0], x[1], str(x[2]))):
        if v != prev:
            out.append((m, on, v))
        prev = v
    return out


def compare_semantics(E, G, pn):
    """time/key/clef timelines, transpose, tempo marks, repeats/endings/jumps of one part"""
    diffs = []
    se, sg = E['sem'], G.get('sem') or dict(attrs=[], transpose=None, tempos=[], measures=[])
    for kind in ('time', 'key', 'clef'):
        staves = sorted({a[1] for a in se['attrs'] + sg['attrs'] if a[0] == kind})
        for st in staves:
            te = _timeline([(a[2], a[3], a[4]) for a in se['attrs'] if a[0] == kind and a[1] == st])
            tg = _timeline([(a[2], a[3], a[4]) for a in sg['attrs'] if a[0] == kind and a[1] == st])
            if not te and kind == 'clef' and tg == [(0, F(0), ('G', 2, 0))]:
                continue                  # score without a clef attr: the writer's default treble
            if te != tg:
                miss = [x for x in te if x not in tg]; extra = [x for x in tg if x not in te]
                diffs.append((kind, pn, f'staff {st}' if st else '-',
                              f'{[(m + 1, str(o), v) for m, o, v in miss]} expected, '
                              f'{[(m + 1, str(o), v) for m, o, v in extra]} in the file'))
    if se['transpose'] != sg['transpose']:
        diffs.append(('transpose', pn, '-', f'{se["transpose"]} expected, {sg["transpose"]} in the file'))
    return diffs


def compare_global(exp_parts, got_parts):
    """tempo marks (on any part) and the playback structure (on every part)"""
    diffs = []
    me = sorted({t[1:] for E in exp_parts for t in E['sem']['tempos']})
    mg = sorted({t[1:] for G in got_parts for t in (G.get('sem') or {}).get('tempos', []) if t[0] == 'mark'})
    if me != mg:
        diffs.append(('tempo', '-', '-', f'{[(m + 1, str(o), b, str(q)) for m, o, b, q in me if (m, o, b, q) not in mg]} '
                      f'expected, {[(m + 1, str(o), b, str(q)) for m, o, b, q in mg if (m, o, b, q) not in me]} in the file'))
    # what is PLAYED: <sound tempo> is quarter notes per minute
    pe = sorted({(m, o, round(b * float(q), 2)) for m, o, b, q in me})
    pg = sorted({(t[1], t[2], t[3]) for G in got_parts for t in (G.get('sem') or {}).get('tempos', []) if t[0] == 'sound'})
    if me and pe != pg:
        diffs.append(('tempo', '-', 'playback', f'sound tempo {pe} expected, {pg} in the file'))
    for E, G in zip(exp_parts, got_parts):
        ms_e, ms_g = E['sem']['measures'], (G.get('sem') or {}).get('measures', [])
        for i in range(max(len(ms_e), len(ms_g))):
            a = ms_e[i] if i < len(ms_e) else dict(repeat_start=False, repeat_end=0, ending=set(), jumps=set())
            b = ms_g[i] if i < len(ms_g) else dict(repeat_start=False, repeat_end=0, ending=set(), jumps=set())
            if (a['repeat_start'], a['repeat_end']) != (b['repeat_start'], b['repeat_end']):
                diffs.append(('repeat', E['name'], f'm{i}', f'start={a["repeat_start"]} end(times-1)={a["repeat_end"]} '
                              f'expected, start={b["repeat_start"]} end={b["repeat_end"]} in the file'))
            if a['ending'] != b['ending']:
                diffs.append(('ending', E['name'], f'm{i}', f'{sorted(a["ending"])} expected, {sorted(b["ending"])} in the file'))
            if a['jumps'] != b['jumps']:
                diffs.append(('jump', E['name'], f'm{i}', f'{sorted(a["jumps"])} expected, {sorted(b["jumps"])} in the file'))
    return diffs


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
        other_staff = defaultdict(set)    # staff -> {(measure, onset, grace, pitches)} found on OTHER staves of the file
        for y in ev_g:
            for st in {e['staff'] for e in ev_e} | {y['staff']}:
                if st != y['staff']:
                    other_staff[st].add((y['measure'], y['onset'], y['grace'], tuple(sorted(n[:3] for n in y['notes']))))
        for k in sorted(set(ge) | set(gg), key=lambda k: (k[0], k[1], k[2], k[3], k[4])):
            a, b = ge.get(k, []), gg.get(k, [])
            an = [e for e in a if not e['rest']]; bn = [e for e in b if not e['rest']]
            ar = [e for e in a if e['rest']]; br = [e for e in b if e['rest']]
            where = f's{k[0]} m{k[1]} @{k[2]}' + (f' grace#{k[4]}' if k[3] else '')
            # pitched events at one position: match voice-free by pitch set, then compare the rest
            pool = list(bn)
            for x in an:
                cand = [y for y in pool if sorted(n[:3] for n in y['notes']) == sorted(n[:3] for n in x['notes'])]
                if not cand and (k[1], k[2], k[3], tuple(sorted(n[:3] for n in x['notes']))) in other_staff.get(k[0], ()):
                    left_e.append(x)          # the same notes sit on another staff: a 'staff' difference, not 'pitch'
                    continue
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
                diffs += _value_diffs(x, y, pn, where)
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
                    diffs += _value_diffs(x, y, pn, where)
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
        # logical voice identity (rc4): one score voice of a staff is ONE voice number of the file across the piece
        vmap = defaultdict(lambda: defaultdict(set))
        for e in ev_e:
            if '_match' in e and not e['rest']:
                vmap[(e['staff'], e['voice'])][e['_match']['voice']].add(e['measure'])
        multi = {}
        for (st, v), got in vmap.items():
            if len(got) > 1:
                multi[(st, v)] = got
        for (st, v), got in sorted(multi.items()):
            diffs.append(('voice_identity', pn, f's{st} voice {v}', 'one logical voice written as voices ' +
                          ', '.join(f'{gv} (bars {sorted(m + 1 for m in ms)[:6]})' for gv, ms in sorted(got.items()))))
        if 'sem' in E:
            diffs += compare_semantics(E, G, pn)
        for e in ev_e + ev_g:
            e.pop('_match', None)
    if exp_parts and 'sem' in exp_parts[0]:
        diffs += compare_global(exp_parts, got_parts)
    return diffs


def _value_diffs(x, y, pn, where):
    """printed value (type, dots), tuplet ratio, ottava, and the file's own duration vs its printed value"""
    d = []
    if x.get('grace') or 'tm' not in x:
        return d
    if x.get('ptype') and y.get('ptype') and not y.get('measure_rest') and (x['ptype'], x.get('dots') or 0) != (y['ptype'], y['dots']):
        cls = 'dots' if x['ptype'] == y['ptype'] else 'notation'
        d.append((cls, pn, where, f'{x["ptype"]}+{x.get("dots") or 0} dots expected, {y["ptype"]}+{y["dots"]} in the file'))
    if x['tm'] != y.get('tm', F(1)):
        d.append(('tuplet', pn, where, f'ratio {x["tm"]} expected, {y.get("tm")} in the file'))
    if y.get('ptype') in TYPE_QL and not y.get('measure_rest'):
        shown = TYPE_QL[y['ptype']] * (2 - F(1, 2 ** y['dots'])) / y.get('tm', F(1))
        if shown != y['dur']:
            d.append(('notation', pn, where, f'the file prints {y["ptype"]}+{y["dots"]} dots (= {shown} quarters) '
                                             f'but plays {y["dur"]}'))
    if x.get('ottava', 0) != y.get('ottava', 0):
        d.append(('ottava', pn, where, f'octave shift {x.get("ottava", 0)} expected, {y.get("ottava", 0)} in the file'))
    return d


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
        try:
            return r if fn(r) else None
        except (IndexError, StopIteration, AttributeError):
            return None                   # no target of this class in the file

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

    # rc4 (P0-02): the semantics around the notes
    def first(r, path):
        return next(r.iter(path), None) if '/' not in path else r.find('.//' + path)

    def time(r):
        t = first(r, 'time/beats')
        if t is None:
            return False
        t.text = str(int(t.text) + 1); return True

    def key(r):
        k = first(r, 'key/fifths')
        if k is None:
            return False
        k.text = str(int(k.text) + 2 if int(k.text) < 5 else int(k.text) - 2); return True

    def clef(r):
        c = first(r, 'clef/sign')
        if c is None:
            return False
        c.text = 'F' if c.text != 'F' else 'G'
        return True

    def transpose(r):
        t = first(r, 'transpose/chromatic')
        if t is None:
            return False
        t.text = str(int(t.text) - 1); return True

    def ottava(r):
        for P in r.findall('part'):
            for M in P.findall('measure'):
                for d in M.findall('direction'):
                    if d.find('direction-type/octave-shift') is not None:
                        M.remove(d)
                        return True

    def tempo(r):
        t = first(r, 'metronome/per-minute')
        if t is None:
            return False
        t.text = str(float(t.text) + 12); return True

    def tempo_unit(r):          # printed beat unit changes, the <sound> playback stays: printed vs played split
        mm = next(r.iter('metronome'), None)
        if mm is None:
            return False
        bu = mm.find('beat-unit'); bu.text = 'half' if bu.text != 'half' else 'quarter'; return True

    def repeat(r):
        rp = next((x for x in r.iter('repeat') if x.get('direction') == 'backward'), None)
        if rp is None:
            return False
        rp.set('times', str(int(rp.get('times') or 2) + 1)); return True

    def repeat_drop(r):
        for P in r.findall('part'):
            for M in P.findall('measure'):
                for b in M.findall('barline'):
                    if b.find('repeat') is not None and b.find('repeat').get('direction') == 'forward':
                        b.remove(b.find('repeat'))
                        return True

    def ending(r):
        e = next(r.iter('ending'), None)
        if e is None:
            return False
        e.set('number', '3'); return True

    def jump(r):
        for P in r.findall('part'):
            for M in P.findall('measure'):
                for d in M.findall('direction'):
                    sd = d.find('sound')
                    if sd is not None and any(sd.get(k) for k in ('fine', 'dacapo', 'dalsegno', 'segno', 'coda', 'tocoda')):
                        M.remove(d)
                        return True

    def voice_identity(r):     # bar 2 of a two-voice staff: swap the two voice NUMBERS (same partition, swapped identity)
        for P in r.findall('part'):
            ms = P.findall('measure')
            for M in ms[1:]:
                ns = [n for n in M.findall('note') if n.find('voice') is not None and n.findtext('staff') in (None, '1')]
                vs = sorted({n.findtext('voice') for n in ns})
                if len(vs) == 2:
                    for n in ns:
                        n.find('voice').text = vs[1] if n.findtext('voice') == vs[0] else vs[0]
                    return True

    def dots(r):
        n = next((n for n in r.iter('note') if n.find('dot') is not None and n.find('grace') is None), None)
        if n is None:
            return False
        n.remove(n.find('dot')); return True

    def tuplet(r):
        tm = next(r.iter('time-modification'), None)
        if tm is None:
            return False
        tm.find('actual-notes').text = '5'; tm.find('normal-notes').text = '4'; return True

    return {k: m(f) for k, f in dict(pitch=pitch, onset=onset, duration=duration, chord=chord, rest=rest, grace=grace,
                                     grace_slash=grace_slash, tie=tie, staff=staff, voice=voice, lyric=lyric,
                                     accidental=accidental, time=time, key=key, clef=clef, transpose=transpose,
                                     ottava=ottava, tempo=tempo, tempo_unit=tempo_unit, repeat=repeat,
                                     repeat_drop=repeat_drop, ending=ending, jump=jump, voice_identity=voice_identity,
                                     dots=dots, tuplet=tuplet).items()}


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
              accidental={'accidental'}, time={'time'}, key={'key'}, clef={'clef'}, transpose={'transpose'},
              ottava={'ottava'}, tempo={'tempo'}, tempo_unit={'tempo'}, repeat={'repeat'}, repeat_drop={'repeat'},
              ending={'ending'}, jump={'jump'}, voice_identity={'voice_identity'}, dots={'dots', 'notation'},
              tuplet={'tuplet', 'notation'})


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
