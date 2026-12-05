"""Structural validator for score.json: machine-readable diagnostics + risk flags for the visual review.

usage: validate.py work/score.json [--report work/validation.json] [--parts B,Pno] [--measures 0-20]
                   [--ranges "S=C4-A5,A=F3-D5,T=C3-A4,B=E2-E4"] [--strict]
exit code 0 = no errors (warnings allowed), 1 = blocking errors (no final output may be produced from it)

Checks (code - severity):
  E_SCHEMA / E_DUP_ID / E_REF           ids, references, required fields
  E_VOICE_OVERLAP   E   events of one voice overlap in time
  E_MEASURE_OVER    E   a voice runs past the end of its measure
  E_MEASURE_UNDER   E   no voice of the staff reaches the end of the bar (missing rest/note or wrong duration)
  E_STAFF_GAP       E   a stretch of the bar that no voice of the staff covers
  E_GAP             E   a voice stops and starts again with nothing in between (missing note/rest) - unless
                        recorded as an implied rest with score.py op accept_gap (reason required)
  W_VOICE_PARTIAL   W   a voice is present only for part of the bar while others cover the rest (normal engraving)
  E_VOICE_SPLIT     E   (rc4) two voices of a staff never sound together in the bar - one line split over two voice ids
  E_VOICE_IDENTITY  E   (rc4) a single-voice bar whose voice id the staff uses nowhere in the 4 bars around it
  E_TIE_DANGLING    E   tie start with no matching stop (same pitch, starting exactly where it ends) / stop without start
  E_PITCH           E   impossible pitch (alter outside -2..2, MIDI outside 0..127)
  W_RANGE           W   pitch outside the part's range (if --ranges)
  W_ACC_RULE        W   stored alter differs from what key signature + printed accidentals + ties imply
  W_EMPTY_PART      W   selected part has no notes
  E_PLAYBACK        E   D.C./D.S./Coda/Fine present and no explicit playback order (blocks MIDI only)
  E_ORDER           E   the explicit playback order disagrees with the printed structure (blocks MIDI only)
  E_TRANSPOSE_UNSET E   part name reads as a transposing instrument and no transposition is recorded (MIDI only)
  W_PERC_KEY        W   unpitched notes without a GM drum key
Every error carries "blocks": the deliverables it makes unreleasable (names | midi | musicxml).
Risk flags (info, for the review queue): R_CHORD3 (>=3 heads), R_ACC2 (>=2 printed accidentals in a chord),
R_HEAD_COLUMNS (3.0: notehead x positions contradict the second/mirroring rule - a pitch is probably misread),
  R_SECOND (adjacent seconds in a chord), R_TUPLET, R_TIE_BAR (tie across a barline), R_MULTIVOICE, R_LOW_GRADE,
  R_OTTAVA (note under an 8va/8vb line).
Equal durations are only a NECESSARY condition - they do not prove the rhythm is the printed one.
"""
import argparse, json, os, sys
from collections import defaultdict
from fractions import Fraction as Fr
sys.path.insert(0, os.path.dirname(__file__))
import music
from score import load, F, fs, measure_starts, check_spelling, attr_at
from common import write_json_atomic


def diag(out, code, sev, msg, **where):
    out.append(dict(code=code, severity=sev, message=msg, **where))


def parse_ranges(s):
    r = {}
    for part in [x for x in s.split(',') if x.strip()]:
        k, v = part.split('=')
        lo, hi = v.split('-')
        r[k.strip()] = (music.midi_number(*_so(lo)), music.midi_number(*_so(hi)))
    return r


def _so(p):
    st, al, oc = music.parse_pitch(p)
    return st, oc, al


BLOCKS = {   # which deliverables an error makes unreleasable (v2.2: an error is not blocking "everything")
    'E_PLAYBACK': ['midi'], 'E_ORDER': ['midi'], 'E_TIE_DANGLING': ['midi', 'musicxml'],
    'E_MEASURE_OVER': ['midi', 'musicxml'], 'E_VOICE_OVERLAP': ['midi', 'musicxml'],
    'E_MEASURE_UNDER': ['names', 'midi', 'musicxml'], 'E_STAFF_GAP': ['names', 'midi', 'musicxml'],
    'E_GAP': ['names', 'midi', 'musicxml'], 'E_VOICE_SPLIT': ['midi', 'musicxml'],
    'E_VOICE_IDENTITY': ['midi', 'musicxml'], 'E_TRANSPOSE_UNSET': ['midi'],
}
ALL = ['names', 'midi', 'musicxml']


def jump_kinds(m):
    j = ' '.join(m.get('jumps') or []).lower()
    return dict(dc='dacapo' in j or 'd.c' in j, ds='dalsegno' in j or 'd.s' in j, segno='segno' in j and 'dalsegno' not in j,
                coda='coda' in j, fine='fine' in j, tocoda='tocoda' in j or 'to coda' in j)


def check_order(sc, order):
    """explicit playback order (measure indices) against the printed structure. -> list of (code, message, measure)"""
    out = []
    n = len(sc['measures'])
    if not order:
        return [('E_ORDER', 'empty playback order', None)]
    bad = [i for i in order if not isinstance(i, int) or not 0 <= i < n]
    if bad:
        return [('E_ORDER', f'playback order has indices outside 0..{n - 1}: {bad[:6]}', None)]
    seen = set(order)
    if any(not sc['measures'][i].get('pickup') and i not in seen and i not in (0,) for i in range(n)) and \
            not any(jump_kinds(m)['fine'] or jump_kinds(m)['coda'] or m.get('ending') for m in sc['measures']):
        missing = [i for i in range(n) if i not in seen]
        out.append(('E_ORDER', f'measures never played: {missing[:8]} (no Fine/Coda/volta explains a skip)', None))
    for k, (a, b) in enumerate(zip(order, order[1:])):
        if b == a + 1:
            continue
        j = jump_kinds(sc['measures'][a])
        rep = sc['measures'][a].get('repeat_end') or sc['measures'][b].get('repeat_start') or sc['measures'][a + 1 if a + 1 < n else a].get('ending')
        if j['dc'] and b != 0 and not sc['measures'][0].get('pickup'):
            out.append(('E_ORDER', f'after D.C. in measure {a} the order continues at {b}, not at the beginning', a))
        elif j['ds'] and not jump_kinds(sc['measures'][b])['segno']:
            out.append(('E_ORDER', f'after D.S. in measure {a} the order goes to {b}, which has no segno', a))
        elif not (j['dc'] or j['ds'] or j['tocoda'] or j['coda'] or rep or sc['measures'][b].get('repeat_start')
                  or any(sc['measures'][x].get('ending') for x in (a, b))):
            out.append(('E_ORDER', f'order jumps {a} -> {b} but nothing printed there explains a jump', a))
    if len(order) > 4 * n + 16:
        out.append(('E_ORDER', f'playback order has {len(order)} bars for {n} printed bars (loop?)', None))
    return out


def _covered(intervals, a, b):
    """parts of [a, b) not covered by the union of intervals -> list of (x, y)"""
    gaps, t = [], a
    for x, y in sorted(intervals):
        if y <= t:
            continue
        if x > t:
            gaps.append((t, min(x, b)))
        t = max(t, y)
        if t >= b:
            break
    if t < b:
        gaps.append((t, b))
    return [(x, y) for x, y in gaps if y > x]


def ds_of(e):
    """diatonic step numbers of the event's notes, input order"""
    return [music.LETTERS.index(n['step']) + 7 * n['octave'] for n in e['notes']]


def validate(sc, parts=None, mrange=None, ranges=None, scope='octave', order=None):
    out = []
    pname = {p['id']: p['name'] for p in sc['parts']}
    sel = set()
    for p in sc['parts']:
        if not parts or p['id'] in parts or p['name'] in parts:
            sel.add(p['id'])
    if parts and not sel:
        diag(out, 'E_REF', 'error', f'no part matches {parts}; parts are ' +
             ', '.join(f'{p["id"]}={p["name"]}' for p in sc['parts']))
    # ids / refs
    seen = set()
    nm = len(sc['measures'])
    for e in sc['events']:
        for i in [e['id']] + [n['id'] for n in e['notes']]:
            if i in seen:
                diag(out, 'E_DUP_ID', 'error', f'duplicate id {i}', event=e['id'])
            seen.add(i)
        if not 0 <= e['measure'] < nm:
            diag(out, 'E_REF', 'error', f'measure {e["measure"]} outside 0..{nm - 1}', event=e['id'])
        if e['part'] not in pname:
            diag(out, 'E_REF', 'error', f'unknown part {e["part"]}', event=e['id'])
        if not e['rest'] and not e['notes']:
            diag(out, 'E_SCHEMA', 'error', 'note event without notes', event=e['id'])
    # playback structure: jumps need an explicit order, and an explicit order must agree with the print (v2.2:
    # the validator and midi.py read the SAME order; v2.1 rejected every jump even with --order)
    has_jumps = any(m.get('jumps') for m in sc['measures'])
    if order is not None:
        for code, msg, mi in check_order(sc, order):
            diag(out, code, 'error', msg, **({'measure': mi} if mi is not None else {}))
    elif has_jumps:
        for m in sc['measures']:
            if m.get('jumps'):
                diag(out, 'E_PLAYBACK', 'error', f'jump markings {m["jumps"]}: give the playback order explicitly '
                     '(job.json "playback": {"order": [...]}) - only repeat barlines and voltas expand automatically',
                     measure=m['i'])
    starts, total = measure_starts(sc)
    evs = [e for e in sc['events'] if e['part'] in sel and (not mrange or mrange[0] <= e['measure'] <= mrange[1])]
    acc_gaps = defaultdict(list)
    for g in sc.get('accepted_gaps', []):
        acc_gaps[(g['part'], g['staff'], g['voice'], g['measure'])].append((F(g['start']), F(g['end'])))
    # per voice timing + staff coverage (v2.2: no "lowest voice number = main voice" assumption)
    byv = defaultdict(list)
    for e in evs:
        if not e['grace']:
            byv[(e['part'], e['staff'], e['voice'], e['measure'])].append(e)
    staff_voices = defaultdict(set)
    for (pid, st, v, mi) in byv:
        staff_voices[(pid, st, mi)].add(v)
    for (pid, st, mi), vs in sorted(staff_voices.items()):
        L = F(sc['measures'][mi]['length'])
        where0 = dict(part=pid, staff=st, measure=mi, number=sc['measures'][mi]['number'])
        spans = {}
        for v in vs:
            lst = sorted(byv[(pid, st, v, mi)], key=lambda e: F(e['onset']))
            where = dict(where0, voice=v)
            t = None
            iv = []
            for e in lst:
                on, d = F(e['onset']), F(e['dur'])
                if t is not None and on < t:
                    diag(out, 'E_VOICE_OVERLAP', 'error', f'{e["id"]} starts at {fs(on)} before the previous event ends ({fs(t)})',
                         event=e['id'], **where)
                if t is not None and on > t:
                    if not any(a <= t and on <= b for a, b in acc_gaps.get((pid, st, v, mi), [])):
                        diag(out, 'E_GAP', 'error', f'voice {v}: nothing between {fs(t)} and {fs(on)} (missing note or rest, '
                             'or an implied rest - fix it or record accept_gap with a reason)', event=e['id'],
                             start=fs(t), end=fs(on), **where)
                iv.append((on, on + d))
                t = on + d if t is None else max(t, on + d)
                if e.get('hidden'):
                    diag(out, 'R_HIDDEN_REST', 'risk', 'rest hidden in the source (implied) - check the print', event=e['id'], **where)
            if t is not None and t > L:
                diag(out, 'E_MEASURE_OVER', 'error', f'voice {v} ends at {fs(t)} > bar length {fs(L)}', **where)
            spans[v] = iv
            if len(vs) > 1 and iv and (iv[0][0] > 0 or t < L):
                diag(out, 'W_VOICE_PARTIAL', 'warning', f'voice {v} covers {fs(iv[0][0])}..{fs(min(t, L))} of {fs(L)} '
                     '(another voice covers the rest: engravers omit rests of an inactive voice)', **where)
        # 3.0.0-rc4 (P1-01): logical voice identity. Two voices of one staff are polyphony only if they sound
        # together somewhere in the bar; two voice numbers whose events never overlap in time are one line split
        # over two voice ids (a misread voice assignment - MIDI lanes, MusicXML voices and lyrics follow the id)
        vl = sorted(spans)
        for i_ in range(len(vl)):
            for j_ in range(i_ + 1, len(vl)):
                a_, b_ = spans[vl[i_]], spans[vl[j_]]
                if a_ and b_ and not any(x0 < y1 and y0 < x1 for x0, x1 in a_ for y0, y1 in b_):
                    if not any(ga <= min(a_[0][0], b_[0][0]) and max(a_[-1][1], b_[-1][1]) <= gb
                               for v in (vl[i_], vl[j_]) for ga, gb in acc_gaps.get((pid, st, v, mi), [])):
                        diag(out, 'E_VOICE_SPLIT', 'error', f'voices {vl[i_]} and {vl[j_]} never sound together in this '
                             'bar: one line split over two voice ids? (fix the voice, or accept_gap with a reason)',
                             **where0)
        for a, b in _covered([x for iv in spans.values() for x in iv], Fr(0), L):
            code = 'E_MEASURE_UNDER' if b == L else 'E_STAFF_GAP'
            if not any(ga <= a and b <= gb for v in vs for ga, gb in acc_gaps.get((pid, st, v, mi), [])):
                diag(out, code, 'error', f'no voice of this staff covers {fs(a)}..{fs(b)} of the bar ({fs(L)}): '
                     'missed rest, dot or note', start=fs(a), end=fs(b), **where0)
    # 3.0.0-rc4 (P1-01): a staff-bar sung by ONE voice id that the staff uses nowhere within 4 bars on either side,
    # while its neighbours agree on another id: the voice identity broke for one bar (cross-bar continuity of the
    # logical voice; MIDI focus/minus lanes, divisi and lyric lines are built per voice id)
    single = {k: next(iter(v)) for k, v in staff_voices.items() if len(v) == 1}
    for (pid, st, mi), v in sorted(single.items()):
        near = [staff_voices.get((pid, st, mi + d)) for d in (-4, -3, -2, -1, 1, 2, 3, 4)]
        near = [x for x in near if x]
        if len(near) >= 2 and all(v not in x for x in near):
            ids = set().union(*near)
            if len(ids) == 1:
                diag(out, 'E_VOICE_IDENTITY', 'error', f'the bar is in voice {v}; the staff uses voice {next(iter(ids))} in '
                     'every bar around it: a misassigned voice id?', part=pid, staff=st, measure=mi,
                     number=sc['measures'][mi]['number'])
    # staves with no event at all in a measure (a staff must at least have a rest)
    for p in sc['parts']:
        if p['id'] not in sel:
            continue
        for st in range(1, p['staves'] + 1):
            for m in sc['measures']:
                if mrange and not mrange[0] <= m['i'] <= mrange[1]:
                    continue
                if not staff_voices.get((p['id'], st, m['i'])):
                    diag(out, 'E_MEASURE_UNDER', 'error', 'staff has no events at all in this measure',
                         part=p['id'], staff=st, measure=m['i'], number=m['number'])
    # ties: one-to-one, same staff position, exact end -> onset; same voice preferred (v2.2)
    stops = defaultdict(list)
    for e in evs:
        if e['rest']:
            continue
        on = starts[e['measure']] + F(e['onset'])
        for n in e['notes']:
            if n.get('tie') in ('stop', 'continue'):
                stops[(e['part'], e['staff'], n['step'], n['octave'], on)].append((e, n))
    used = set()
    for e in sorted(evs, key=lambda e: (e['measure'], F(e['onset']))):
        for n in e['notes']:
            if music.midi_number(n['step'], n['octave'], n['alter']) not in range(128) or not -2 <= n['alter'] <= 2:
                diag(out, 'E_PITCH', 'error', f'impossible pitch {n}', event=e['id'], note=n['id'])
            if n.get('tie') in ('start', 'continue'):
                end = starts[e['measure']] + F(e['onset']) + F(n.get('dur', e['dur']))
                cand = [c for c in stops.get((e['part'], e['staff'], n['step'], n['octave'], end), []) if id(c[1]) not in used]
                same = [c for c in cand if (c[0].get('lv') or c[0]['voice']) == (e.get('lv') or e['voice'])]
                pick = (same or cand or [None])[0]
                if pick is None:
                    if mrange and e['measure'] == mrange[1]:
                        continue      # continuation lies outside the selected range
                    diag(out, 'E_TIE_DANGLING', 'error', f'tie from {music.pitch_str(n["step"], n["alter"], n["octave"])} '
                         'has no continuation at the same staff position where the note ends', event=e['id'], note=n['id'],
                         part=e['part'], measure=e['measure'])
                    continue
                used.add(id(pick[1]))
                if not same:
                    diag(out, 'R_TIE_XVOICE', 'risk', f'tie continues in voice {pick[0]["voice"]} (from voice {e["voice"]})',
                         event=e['id'], note=n['id'], part=e['part'], measure=e['measure'])
                if pick[1]['alter'] != n['alter']:
                    diag(out, 'E_TIE_DANGLING', 'error', 'tied notes have different alterations', event=e['id'], note=n['id'],
                         part=e['part'], measure=e['measure'])
            if ranges:
                r = ranges.get(e['part']) or ranges.get(pname.get(e['part'], ''))
                mn = music.midi_number(n['step'], n['octave'], n['alter'])
                if r and not r[0] <= mn <= r[1]:
                    diag(out, 'W_RANGE', 'warning', f'{music.pitch_str(n["step"], n["alter"], n["octave"])} outside range',
                         event=e['id'], note=n['id'], part=e['part'], measure=e['measure'])
    for key, lst in stops.items():
        for e, n in lst:
            if id(n) not in used and not (mrange and e['measure'] == mrange[0]):
                diag(out, 'E_TIE_DANGLING', 'error', 'tie stop without a start', event=e['id'], note=n['id'],
                     part=e['part'], measure=e['measure'])
    # spelling rules
    for nid, old, new, why in check_spelling(sc, scope):
        e = next((e for e in evs if nid.startswith(e['id'] + '.n')), None)
        if e is None:
            continue
        diag(out, 'W_ACC_RULE', 'warning', f'stored alter {old:+d} but the accidental rules give {new:+d} ({why})',
             event=e['id'], note=nid, part=e['part'], measure=e['measure'])
    for pid in sel:
        if not any(e['part'] == pid and not e['rest'] for e in evs):
            diag(out, 'W_EMPTY_PART', 'warning', f'part {pid} ({pname[pid]}) has no notes in the selection', part=pid)
    # 2.3 accompaniment: transposing instruments, percussion keys
    for p in sc['parts']:
        if p['id'] not in sel:
            continue
        g = music.instrument_guess(p['name'])
        if g['transpose'] != (0, 0) and 'transpose' not in p:
            diag(out, 'E_TRANSPOSE_UNSET', 'error', f'part {p["id"]} ({p["name"]}) reads as a transposing instrument '
                 f'(usually sounds {g["transpose"][0]:+d} semitones from the print) but no transposition is recorded: '
                 'score.py op set_transpose (chromatic/diatonic; 0/0 if the part is printed at concert pitch)', part=p['id'])
        if any(n.get('unpitched') and not (n.get('perc_key') or p.get('perc_key'))
               for e in evs if e['part'] == p['id'] for n in e['notes']):
            diag(out, 'W_PERC_KEY', 'warning', f'part {p["id"]} ({p["name"]}): unpitched notes without a GM drum key play '
                 'as a snare (38): set_part perc_key or set_unpitched key', part=p['id'])
    # risk flags
    for e in evs:
        if e['rest']:
            continue
        w = dict(event=e['id'], part=e['part'], measure=e['measure'])
        if e.get('ottava'):
            diag(out, 'R_OTTAVA', 'risk', f'under an ottava line ({e["ottava"]:+d} octave): check where the line starts/ends', **w)
        if len(e['notes']) >= 3:
            diag(out, 'R_CHORD3', 'risk', f'{len(e["notes"])}-note chord', **w)
        if sum(1 for n in e['notes'] if n.get('printed') is not None) >= 2:
            diag(out, 'R_ACC2', 'risk', 'several printed accidentals in one chord', **w)
        ds = sorted(music.LETTERS.index(n['step']) + 7 * n['octave'] for n in e['notes'])
        if any(b - a == 1 for a, b in zip(ds, ds[1:])):
            diag(out, 'R_SECOND', 'risk', 'adjacent seconds (displaced noteheads)', **w)
        # 3.0 (rule CHD-1, MuseScore layoutChords2): where the heads were found must fit the pitches read -
        # heads in one column with a second between them, or displaced heads without one, mean a misread pitch
        bx = [(n.get('src') or {}).get('bbox') for n in e['notes']]
        pages = {(n.get('src') or {}).get('page') for n in e['notes']}
        if len(e['notes']) >= 2 and all(bx) and len(pages) == 1 and not any(n.get('unpitched') for n in e['notes']):
            ok_, why_ = music.head_columns_consistent(ds_of(e), [b[0] + b[2] / 2 for b in bx],
                                                      sorted(b[2] for b in bx)[len(bx) // 2])
            if not ok_:
                diag(out, 'R_HEAD_COLUMNS', 'risk', f'notehead columns do not fit the pitches read ({why_}): a head '
                     'is probably read a step off', **w)
        if e.get('tuplet'):
            diag(out, 'R_TUPLET', 'risk', f'tuplet {e["tuplet"]}', **w)
        if music.written_type(F(e['dur']), e.get('tuplet'), e.get('type'), e.get('dots'))[0] is None and not e['grace']:
            diag(out, 'W_DURATION', 'warning', f'duration {e["dur"]} is no single written value (tie? misread?)', **w)
        if e.get('type') and not e['grace']:
            # printed value that no longer matches the duration (v2.2: corrections left the OMR's type behind,
            # and the head/dot checks then judged the page against the stale value)
            pt = music.written_type(F(e['dur']), e.get('tuplet'))
            if pt[0] is not None and pt != (e['type'], int(e.get('dots') or 0)):
                diag(out, 'W_TYPE_DUR', 'warning', f'printed value {e["type"]}{"." * int(e.get("dots") or 0)} does not match '
                     f'duration {e["dur"]} ({pt[0]}{"." * pt[1]}): fix with set_type or set_dur', **w)
        if any(n.get('tie') in ('start', 'continue') for n in e['notes']) and \
                F(e['onset']) + F(e['dur']) >= F(sc['measures'][e['measure']]['length']):
            diag(out, 'R_TIE_BAR', 'risk', 'tie across the barline', **w)
        g = [n['src'].get('grade') for n in e['notes'] if (n.get('src') or {}).get('grade') is not None]
        if g and min(g) < 0.6:
            diag(out, 'R_LOW_GRADE', 'risk', f'low recognition grade {min(g):.2f}', **w)
    for (pid, st, mi), vs in staff_voices.items():
        if len(vs) > 1:
            diag(out, 'R_MULTIVOICE', 'risk', f'{len(vs)} voices on one staff', part=pid, staff=st, measure=mi)
    for d in out:
        if d['severity'] == 'error':
            d['blocks'] = BLOCKS.get(d['code'], ALL)
    return out


def summarize(diags):
    from collections import Counter
    c = Counter((d['severity'], d['code']) for d in diags)
    return {f'{s}:{k}': n for (s, k), n in sorted(c.items())}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('score'); ap.add_argument('--report', default='')
    ap.add_argument('--parts', default=''); ap.add_argument('--measures', default='')
    ap.add_argument('--ranges', default=''); ap.add_argument('--scope', default='octave')
    ap.add_argument('--strict', action='store_true', help='warnings W_* also block')
    ap.add_argument('--show', type=int, default=25, help='print at most N diagnostics per severity')
    ap.add_argument('--order', default='', help='explicit playback order "0-7,0-3,8-20" (default: job playback.order)')
    ap.add_argument('--for', dest='deliv', default='', choices=['', 'names', 'midi', 'musicxml'],
                    help='only errors that block this deliverable count for the exit code')
    a = ap.parse_args()
    sc = load(a.score)
    parts = [x.strip() for x in a.parts.split(',') if x.strip()] or None
    mr = None
    if a.measures:
        lo, _, hi = a.measures.partition('-')
        mr = (int(lo), int(hi or lo))
    from midi import parse_order
    order = parse_order(a.order) if a.order else None
    d = validate(sc, parts, mr, parse_ranges(a.ranges) if a.ranges else None, a.scope, order=order)
    errors = [x for x in d if (x['severity'] == 'error' and (not a.deliv or a.deliv in x.get('blocks', ALL)))
              or (a.strict and x['severity'] == 'warning')]
    rep = dict(score=os.path.abspath(a.score), revision=sc.get('meta', {}).get('revision'), parts=parts,
               measures=a.measures or 'all', ok=not errors, summary=summarize(d), diagnostics=d)
    if a.report:
        write_json_atomic(a.report, rep, indent=1)
    for sev in ('error', 'warning'):
        lst = [x for x in d if x['severity'] == sev]
        for x in lst[:a.show]:
            loc = ' '.join(f'{k}={x[k]}' for k in ('part', 'staff', 'voice', 'measure', 'number') if k in x)
            print(f"{sev.upper():7s} {x['code']:16s} {loc:40s} {x['message']}")
        if len(lst) > a.show:
            print(f'   ... {len(lst) - a.show} more {sev}s (see --report)')
    print('summary:', json.dumps(rep['summary']))
    print('RESULT:', 'OK' if rep['ok'] else f'BLOCKED ({len(errors)} errors)')
    sys.exit(0 if rep['ok'] else 1)


if __name__ == '__main__':
    main()
