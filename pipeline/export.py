#!/usr/bin/env python3
"""Write practice MIDI and audio from fused.json + voices.json: one track per voice, ties joined, repeats played
out, fermatas held, tempo from the printed metronome mark.

usage: export.py JOB.json [--out out] [--tempo 96] [--program 0] [--programs T2=cello,S=52] [--no-audio] [--soundfont FILE] [--unpitched T2,B2:1-8]

Files: OUT/midi/all.mid (voices), OUT/midi/<voice>.mid (that voice alone), OUT/midi/<voice>_guide.mid (that voice
loud, the others soft), piano.mid (the keyboard staves), instrument.mid (other staves without words),
all_with_accompaniment.mid, and the same names as .mp3 under OUT/audio (fluidsynth, ffmpeg and a sound font). Audio
asked for and not made is said in export_report.json "audio" and on stderr, and the exit code is 4 (NO_AUDIO).
A voice whose staff holds two notes at once (divisi) also gets <voice>-upper and <voice>-lower (three or more
lines: <voice>-div1 ... from the top).
"""
import argparse, collections, glob, itertools, json, os, re, shutil, subprocess, sys
from fractions import Fraction as F
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import questions
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from jsonio import dump_atomic  # noqa: E402
import bars as BAR  # noqa: E402
import readings  # noqa: E402
from corrections import cut_short  # noqa: E402
import as_read, fermata, free_repeats, grace_places, heard, leave_out, note_edits, playing_order, rules  # noqa: E402
from playing_order import first_endings  # noqa: E402

STEP = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
FERMATA_FACTOR = 2.0        # a held note lasts this many times its written length
TEMPO_WORDS = [('grave', 40), ('largo', 50), ('lento', 54), ('adagio', 66), ('andante', 80), ('moderato', 100),
               ('allegretto', 110), ('allegro', 126), ('vivace', 152), ('presto', 176)]


def midi_pitch(p):
    return 12 * (int(p[2]) + 1) + STEP[p[0]] + int(p[1])


RAMP = {'slower': 0.75, 'faster': 1.25}         # where a rit. / accel. arrives, as a share of the tempo it leaves
STEP_CHANGE = {'meno mosso': 0.88, 'piu mosso': 1.12}
RAMP_BARS = 2                                   # a rit. / accel. with nothing after it is spread over this many bars


def opening_mark(bars, marks):
    """the metronome mark of the beginning: the first one, where it stands in the first system. One that comes later is a change of tempo
    (the piece begins with a word alone, 'Andante')"""
    i, e = next(((i, e) for i in sorted(marks) for e in marks[i] if e['kind'] == 'mark'), (None, None))
    return e if e and [bars[i][k] for k in ('page', 'system')] == [bars[0][k] for k in ('page', 'system')] else None


def unsure_units(bars, marks, fixed=None):
    """the metronome marks whose number was read but not the note it counts (voices.note_value), for the report; that of the beginning
    is not played where a tempo is given for it (fixed)"""
    given = opening_mark(bars, marks) if fixed else None
    return [dict(bar=i + 1, page=bars[i]['page'], printed=e['printed'], bpm=e['bpm'])
            for i in sorted(marks) for e in marks[i] if e.get('unit_unsure') and e is not given]


def held(tempi, ferms, written=(), said=()):
    """{time: tempo} of the score -> the tempo map [(time, tempo)] with every fermata [(from, to)] slowed: whatever tempo the score has from one of
    its ends to the other, each step of a ritardando too, and after it the tempo the score has there. written: them by where the notes are written, of which those count that
    fermata.together leaves (with said, the user's); a span that is only in ferms is a part of one of these, as a note is played behind its grace note"""
    slowed, out, slow = {}, [], False
    kept = fermata.together(written, said)
    ferms = [(s, e) for s, e in ferms if any(a <= s and e <= b for a, b in kept)] if written else ferms
    for s, e in sorted(set(ferms)):
        slowed[s] = True; slowed[e] = False          # the end of a shorter note ends it for all
    every = rules.on('fermata-every-step')
    for x in sorted({*tempi, *slowed}):
        bpm = tempi.get(x) or bpm; slow = slowed.get(x, slow)
        out.append((x, bpm / FERMATA_FACTOR if slow and (every or x in slowed) else bpm))
    return out


def tempo_profile(bars, marks, fixed):
    """the written tempo, bar by bar: -> ([[(offset in the bar, bpm)] per bar], first tempo, where it comes from).
    A metronome mark sets the tempo; rit. and accel. change it gradually up to the next tempo direction; a tempo
    returns to the last mark; meno / piu mosso step it. A tempo that is given (fixed) is that of the beginning: it stands in place of the
    mark there, and every later mark is played as printed."""
    printed = [(i, e['bpm']) for i in sorted(marks) for e in marks[i] if e['kind'] == 'mark']
    # without a mark at the beginning it has the default, not the tempo of a later section
    first = opening_mark(bars, marks); opening = first and first['bpm']
    base = fixed or opening or 90
    source = 'option --tempo' if fixed else 'printed metronome mark' if opening else \
        f'default (the first metronome mark is at bar {printed[0][0] + 1})' if printed else 'default (no mark found)'
    cur = ref = base
    profile = [[] for _ in bars]
    ramp = None                                  # (first bar, last bar, from, to)
    at = sorted(marks)
    for i in range(len(bars)):
        for e in marks.get(i, []):
            ramp = None
            if e['kind'] == 'mark':
                cur = ref = fixed if fixed and e is first else e['bpm']
            elif e['kind'] == 'a tempo':
                cur = ref
            elif e['kind'] in STEP_CHANGE:
                cur = cur * STEP_CHANGE[e['kind']]
            elif e['kind'] in RAMP:
                nxt = next((j for j in at if j > i), len(bars))
                ramp = (i, min(nxt, i + RAMP_BARS, len(bars)) - 1, cur, cur * RAMP[e['kind']])
        if ramp and ramp[0] <= i <= ramp[1]:
            span = sum((bars[j]['L'] for j in range(ramp[0], ramp[1] + 1)), F(0))
            before = sum((bars[j]['L'] for j in range(ramp[0], i)), F(0))
            q = F(0)
            while q < bars[i]['L']:
                profile[i].append((q, ramp[2] + (ramp[3] - ramp[2]) * float((before + q) / span)))
                q += 1
            cur = ramp[3] if i == ramp[1] else cur
        else:
            profile[i].append((F(0), cur))
    return profile, base, source


def sounded(e):
    """the event as it is played -> [(onset, dur, pitches, ties)]: grace notes before a note are short and take
    their time from its beginning. e["late"]: the time those take that stand before another note of its chord (by_hand)"""
    g = e.get('grace') or []
    on, dur = F(e['onset']), F(e['dur']); late = min(e.get('late', F(0)), dur / 2); on, dur = on + late, dur - late
    step = min(F(1, 8), dur / (2 * len(g))) if g else F(0)
    return [(on + k * step, step, [p], [False]) for k, p in enumerate(g)] + \
           [(on + len(g) * step, dur - len(g) * step, e['pitches'], e['ties'])]


def by_hand(events, edits):
    """the events of a staff's bar with the notes the user wrote by hand (answer.py): a note added to the note at a
    moment, put in its place, the note taken away, or a note put in at a beat with a length of its own (a line the
    engines did not read at all). Without edits the list itself.
    e["hand"]: the notes that came besides one the engines read there (voice_lines); e["place"]: where a note was read that the lengths given for the bar
    move (note_edits.moments)"""
    if not edits:
        return events
    out = [dict(e) for e in events]
    for x in sorted(edits, key=lambda x: x['op'] == 'lengths'):          # the lengths of the whole bar last: the others name the notes where they were read
        on = F(x['onset']); ps = [tuple(p) for p in x.get('pitches') or []]
        at = [e for e in out if not e['rest'] and e['pitches'] and F(e['onset']) == on]
        if x['op'] == 'lengths':
            to = note_edits.moments(x)
            out = [dict(e, place=e['onset'], onset=str(to[F(e['onset'])][0]), dur=str(to[F(e['onset'])][1])) if F(e['onset']) in to else e for e in out]
            continue
        if x['op'] in ('tie', 'untie', 'len'):
            of = tuple(x['of']) if x.get('of') else None
            for e in at:
                named = [tuple(p) for p in e['pitches'] if of in (None, tuple(p))]; both = list(zip(e['pitches'], e['ties']))
                if x['op'] != 'len' and named:
                    e['ties'] = [x['op'] == 'tie' if tuple(p) in named else t for p, t in both]
                elif named:
                    if len(named) < len(both):          # the others of the chord keep theirs, and begin where they did behind a grace note
                        out.append(dict(e, late=sounded(e)[-1][0] - on, pitches=[p for p, _ in both if tuple(p) not in named], ties=[t for p, t in both if tuple(p) not in named], grace=[]))
                    e.update(dur=x['dur'], pitches=[p for p, _ in both if tuple(p) in named], ties=[t for p, t in both if tuple(p) in named])
            continue
        if x.get('of') and x['op'] in ('set', 'drop'):          # one note of a chord, by its name: the others stay
            e = next((e for e in at if tuple(x['of']) in [tuple(q) for q in e['pitches']]), None)
            if e:
                kept = [(p, t) for p, t in zip(e['pitches'], e['ties']) if tuple(p) != tuple(x['of'])]
                came = [p for p in ps if p not in [tuple(q) for q, _ in kept]]; tied = note_edits.flagged(came, [t for p, t in zip(e['pitches'], e['ties']) if tuple(p) == tuple(x['of'])])
                both = kept + [(p, tied) for p in came]
                e['pitches'], e['ties'] = [p for p, _ in both], [t for _, t in both]
            continue
        if x['op'] == 'insert':
            out.append(dict(onset=str(on), dur=x.get('dur') or '1', rest=False, pitches=ps, ties=[False] * len(ps), fermata=False, hand=ps))
        elif x['op'] == 'drop':
            out = [e for e in out if not any(e is a for a in at)]
        if x['op'] in ('add', 'set') and at:
            had = {tuple(p): t for e in at for p, t in zip(e['pitches'], e['ties'])}; new = [p for p in dict.fromkeys(ps) if p not in had]
            tied = x['op'] == 'set' and note_edits.flagged(new, [t for p, t in had.items() if p not in ps])
            to = note_edits.shared_out(new if x['op'] == 'add' else list(dict.fromkeys(ps)), [([tuple(p) for p in e['pitches']], F(e['dur'])) for e in at])
            for e, mine in zip(at, to):
                own = list(zip(e['pitches'], e['ties'])); came = [p for p in mine if p in new]
                e['hand'] = [*e.get('hand', []), *came] if x['op'] == 'add' or len(new) < len(ps) else []
                both = [(p, t) for p, t in own if x['op'] == 'add' or tuple(p) in mine] + [(p, tied) for p in came]
                e['pitches'], e['ties'] = [p for p, _ in both], [t for _, t in both]
            small = next((e['grace'] for e in at if e.get('grace')), None); left = [e for e in at if e['pitches']]
            if small and left and not any(e.get('grace') for e in left):
                left[0]['grace'] = small
            if left and any(e.get('fermata') for e in at) and not any(e.get('fermata') for e in left):
                left[0]['fermata'] = True
            out = [e for e in out if e['rest'] or e['pitches'] or not any(e is a for a in at)]
    return sorted(out, key=lambda e: F(e['onset']))


def together(voices):
    """-> the pairs of voices that stand on different staves of one system at the same time"""
    out = set()
    for vs in voices['systems']:
        moments = sorted({(0, F(0))} | {(ch['col'], F(ch.get('onset') or 0)) for r in vs['staves'] for ch in r.get('changes') or []})
        for c, on in moments:
            rows = [questions.role_at(r, c, on)['voices'] for r in vs['staves']]
            out |= {frozenset((a, b)) for i, x in enumerate(rows) for y in rows[i + 1:] for a in x for b in y if a != b}
    return out


def sections(names, apart=()):
    """A voice and its numbered parts (B and B1, B2) are one section: what is written for the whole section is sung
    by each of its parts, and the section's own track holds all that any of its parts sings. A voice written on its
    own staff beside a numbered one at the same time (`apart`, see together) is another line, not that one's section.
    -> ({section: [its parts in order]}, {part: its section})"""
    parts = {v: sorted(n for n in names if n != v and n.startswith(v) and n[len(v):].isdigit()) for v in names}
    parts = {v: ps for v, ps in parts.items() if not any(frozenset((v, n)) in apart for n in ps)}
    parts = {v: ps for v, ps in parts.items() if ps}
    return parts, {n: v for v, ps in parts.items() for n in ps}


def put_rests_in(systems, bars, events, tempo_marks):
    """the bars of rest the user put in (playing_order.with_rests), among the bars read, in place: silent, each as long as the
    time signature in force before them says. The bar that is itself the sign for the rest falls silent and takes that
    length; a repeat that ends at it ends with the last bar of the rest. A tempo (not a rit. or accel.) found over the bar behind
    a rest is taken to begin with the rest: the sign has no bar of its own to stand over.
    events: lists of what sounds in each bar"""
    old, marks = list(bars), dict(tempo_marks); was = [list(x) for x in events]; new = []
    for x in [bars, tempo_marks] + events:
        x.clear()
    at = [(s, c) for s in systems for c in range(s['ncol'])]
    for i, (b, (s, c)) in enumerate(zip(old, at)):
        before, behind, sign = playing_order.put_in(s, c)
        like = old[i - 1] if i and (before or sign) else b          # the bar whose time signature is in force there
        L = F(4 * like['metre'][0], like['metre'][1]) if like.get('metre') else like['L']
        rest = lambda: dict(L=L, metre=like['metre'], key=like.get('key'), repeat_start=False, repeat_end=False, ending=None, ending_starts=[],
                            page=b['page'], system=b['system'], ferm=[], put_in=True)
        if marks.get(i):
            first = [e for e in marks[i] if before and e['kind'] not in RAMP]; own = [e for e in marks[i] if e not in first]
            for k, es in ((len(bars), first), (len(bars) + before, own)):
                if es:
                    tempo_marks.setdefault(k, []).extend(es)
        bars += [rest() for _ in range(before)]
        if sign:
            b = {**rest(), 'repeat_start': b['repeat_start'], 'repeat_end': b['repeat_end'] and sign == 1, 'ending_starts': b['ending_starts']}
        bars += [b] + [rest() for _ in range(behind)]
        if sign > 1 and old[i]['repeat_end']:
            bars[len(bars) - behind + sign - 2]['repeat_end'] = True
        for x, y in zip(events, was):
            x += [[] for _ in range(before)] + [[] if sign else y[i]] + [[] for _ in range(behind)]


def within(events, L):
    """the events of a bar whose length the user gave: none sounds past its end (rules: given-length-ends). A note cut there keeps its tie. The
    tie of one that ends before it, with no note of its pitch there to go on, leads nowhere now and is none: the note ends where it is written"""
    out = [e if F(e['onset']) + F(e['dur']) <= L else dict(e, dur=str(L - F(e['onset']))) for e in events if F(e['onset']) < L]
    goes_on = lambda e, p: (end := F(e['onset']) + F(e['dur'])) == L or any(F(x['onset']) == end and midi_pitch(p) in map(midi_pitch, x['pitches']) for x in out if not x['rest'])
    return [dict(e, ties=[t and goes_on(e, p) for p, t in zip(e['pitches'], e['ties'])]) if any(e.get('ties') or []) else e for e in out]


def build(fused, voices, default_tempo, said=None):
    """said: what the user wrote about the playing order (playing_order.said_order)"""
    systems = fused['systems']
    bars = []           # global bar list
    names = list(voices['voices'])
    parts, whole = sections(names, together(voices))
    per_voice = {v: [] for v in names}      # per bar: list of events
    edited = []         # the notes the user changed, for the ties at them (note_edits.settle)
    silent = []         # the notes a voice does not get because it rests: (voice, bar, onset, pitch)
    accomp = {'piano': [], 'instrument': []}  # keyboard staves together; other staves without words together
    tempo_marks = {}
    metres = metres_read(systems)
    keys = keys_read(systems)
    for si, (s, vs) in enumerate(zip(systems, voices['systems'])):
        n = len(s['staves'])
        # the voices each staff holds in this system, with their sections and parts; so which of the staves of a voice one is (flatten)
        holds = [{x for r in (r0, *(r0.get('changes') or [])) if r['role'] == 'voice' for v in r['voices'] for x in (v, *parts.get(v, ()), whole.get(v, v))}
                 for r0 in vs['staves']]
        staves_of = {v: [sk for sk, on in enumerate(holds) if v in on] for v in names}
        for e in vs['evidence'].get('tempo') or []:
            tempo_marks.setdefault(len(bars) + min(e['col'], s['ncol'] - 1), []).append(e)
        for c in range(s['ncol']):
            starts, ends = questions.repeat_votes(s, c)
            bars.append(dict(L=F(s['lengths'][c]), metre=metre_of(s, c, F(s['lengths'][c]), metres, bars[-1] if bars else None), key=keys[si][c], repeat_start=starts, repeat_end=ends, ending=None,
                             ending_starts=(s.get('endings') or [[]] * s['ncol'])[c],
                             page=s['page'], system=s['system'],
                             ferm=sorted({(F(e['onset']), F(e['dur'])) for _, e in fermata.holding(s, c)}), ferm_said=fermata.said_whole(s, c)))
            # What each staff is, note by note: the voices of a line of music may change staff inside a system, from
            # a bar or from a note of a bar on (questions.role_at).
            sw = sorted({(x['voice'], x['onset']) for r in vs['staves'] for x in r.get('swaps') or [] if x['col'] == c})
            if sw:
                bars[-1]['swaps'] = sw          # where the user says the lines of a divided voice cross
            for name in accomp:
                accomp[name].append([])
            for v in names:
                per_voice[v].append([])
            for sk, (st, role0) in enumerate(zip(s['staves'], vs['staves'])):
                read = BAR.adopted(st['bars'][c]); given = (s.get('length_by') or {c: None})[c] == 'answer' and rules.on('given-length-ends')
                edits = [(x, questions.role_at(role0, c, x['onset'])) for x in role0.get('edits') or [] if x['col'] == c]
                own = [(note_edits.owner(role, x), x) for x, role in edits if role['role'] == 'voice' and note_edits.owner(role, x)]       # made in what one voice gets, below
                rest = [(x, role) for x, role in edits if not any(x is y for _, y in own)]
                written = by_hand(read, [x for x, _ in rest])
                hand = written is not read
                written = within(written, bars[-1]['L']) if given else written
                bars[-1]['given'] = given
                hand_ = sum(r['role'] == role0['role'] for r in vs['staves'][:sk])          # which of the hands
                edited += [(bars[-1], sk, hand_, x, {w for u in us for w in (u, *parts.get(u, ()), whole.get(u, u))})
                           for us, x in [*(([u], x) for u, x in own), *((role['voices'] if role['role'] == 'voice' else ['piano'], x) for x, role in rest)]]
                if hand or own:      # notes the user wrote: said so in the report
                    of_them = [v for v in role0.get('voices') or [] if hand] + [v for v, _ in own] + [f'piano ({x["voice"]})' for x, role in rest if role['role'] == 'keyboard' and x.get('voice')]
                    bars[-1].setdefault('by_hand', []).extend(v for v in dict.fromkeys(of_them) if v not in bars[-1].get('by_hand', []))
                for x, role in rest:      # kept from before the voice was kept with it: it changes them all
                    if role['role'] == 'voice' and len(role['voices']) > 1:
                        bars[-1].setdefault('by_hand_all', []).append(dict(voices=list(role['voices']), onset=F(x['onset']), op=x['op']))
                played = [e for e in written if not e['rest'] and e['pitches']]
                # every note of the staff in this bar, to see what sounds together: (start, duration, pitch, its event, tie), where it is written: the
                # time a grace note takes from the note it stands before does not make that note another voice's
                flat = [(F(e['onset']), F(e['dur']), midi_pitch(p), j, t) for j, e in enumerate(played) for p, t in zip(e['pitches'], e['ties'])]
                whole_bar = bar_rest(st['bars'][c]) if rules.on('bar-rest-beside') else None
                for j, e in enumerate(played):
                    on, pitches, ties = F(e['onset']), e['pitches'], e['ties']
                    role = questions.role_at(role0, c, e['onset'])
                    if role['role'] in ('keyboard', 'instrument'):
                        accomp['piano' if role['role'] == 'keyboard' else 'instrument'][-1].extend(
                            dict(onset=at, dur=dur, fermata=e.get('fermata', False), notes=[(midi_pitch(p), t) for p, t in zip(ps, ts)], staff=sk, hand_=hand_, written=on, grace=ps is not e['pitches'], spell={midi_pitch(p): p for p in ps},
                                 **({'place': F(e['place'])} if 'place' in e else {})) for at, dur, ps, ts in sounded(e))
                        continue
                    if role['role'] != 'voice':
                        continue
                    of = len(role['voices'])
                    # who sings this staff: voice -> (position among the staff's voices, (which part of the section, of) or None)
                    carried = []
                    for k, v in enumerate(role['voices']):
                        carried.append((v, k, None))
                        carried += [(kid, k, (i, len(parts[v]))) for i, kid in enumerate(parts.get(v, ()))]
                        if v in whole:
                            carried.append((whole[v], k, None))
                    for v, k, part in carried:
                        if v not in per_voice:
                            sys.exit(f'page {s["page"]}, system {s["system"] + 1}, staff {sk + 1} is sung by {v}, which is no voice of this piece ({", ".join(names)}): its notes would be in no file. Run voices.py again')
                        ps = sorted(((midi_pitch(p), t) for p, t in zip(pitches, ties)), key=lambda x: -x[0])
                        # A staff shared by several voices, or a section's staff that divides into its parts: of the
                        # notes that sound together (also one held while the other line moves: lines of different
                        # rhythm), the top one to the first, the bottom one to the last; a single note is sung by
                        # all of them, but for a voice that rests there (beside_rest). Where the user says the lines cross, the other way round. More notes than
                        # voices: the ones between go by the chord they stand in (between).
                        added, unsure = set(), set()       # pitches of this event the voice has besides its own; and of these, the ones not known to be its own: two voices have them, or one engine alone reads them
                        alike = st['bars'][c].get('status') == 'agree' or hand     # both engines, or an answer
                        which, tag = ((k, of), f'staff:{sk}') if of > 1 else (part, f'voice:{role["voices"][k]}')
                        if which:
                            stack = sorted((x for x in flat if x[0] <= on < x[0] + x[1]), key=lambda x: (-x[2], x[3]))
                            if questions.swapped(role0, c, e['onset'], tag):
                                stack = stack[::-1]
                            if of > 1 and len(stack) == 1 and not hand:
                                line = whole_bar or (beside_rest(st['bars'][c], F(on), stack[0][2]) if rules.on('rest-beside') else None)
                                if line and k == ((of - 1 if line == 'upper' else 0) if not questions.swapped(role0, c, e['onset'], tag) else (0 if line == 'upper' else of - 1)):
                                    if part is None and v == role['voices'][k]:
                                        bars[-1].setdefault('beside_rest', []).append(dict(staff=sk, voice=v, onset=on, name=name_of(pitches[0]), whole=bool(whole_bar)))
                                    silent.append((v, len(bars) - 1, on, stack[0][2]))
                                    continue
                            if len(stack) > 1:
                                mine = [pick(stack, *which)]
                                if of > 1:
                                    more = between(stack, of)
                                    mine += [n for n, lines, _ in more if k in lines]
                                    for n, lines, sure in more if v == role['voices'][0] else []:       # noted once for the staff
                                        if n[3] == j:
                                            bars[-1].setdefault('between', []).append(
                                                dict(staff=sk, voices=list(role['voices']), onset=on, note=n[2], to=[role['voices'][i] for i in lines],
                                                     by='chord' if sure else 'both', name=name_of(next(p for p in pitches if midi_pitch(p) == n[2]))))
                                ps = [(n[2], n[4]) for n in mine if n[3] == j]
                                added = {n[2] for n in mine[1:] if n[3] == j}
                                unsure = {n[2] for n, _, told in (more if of > 1 else []) if not (told and alike) and n[3] == j}
                        if not ps:
                            continue
                        if st['bars'][c].get('unpitched'):     # cross noteheads (fuse.py): a sound without pitch
                            ps = [(UNPITCHED, any(t for _, t in ps))]
                        *grace, (at, dur, _, _) = sounded(e)          # a grace note is sung by who sings the note it stands before
                        for start, length, heads, sung_, small in [(o, d, x, [(UNPITCHED if st['bars'][c].get('unpitched') else midi_pitch(q), False) for q in x], True) for o, d, x, _ in grace] + [(at, dur, pitches, ps, False)]:
                            per_voice[v][-1].append(dict(onset=start, dur=length, notes=sung_, fermata=e.get('fermata', False), spell={midi_pitch(p): p for p in heads}, staff=sk, written=on,
                                                         row=(staves_of[v].index(sk), len(staves_of[v])), added=set() if small else added, unsure=set() if small else unsure, grace=small,
                                                         hand={midi_pitch(p) for p in e.get('hand') or []}, sure=alike, **({'place': F(e['place'])} if 'place' in e else {})))
                for v, x in sorted(own, key=lambda z: z[1]['op'] == 'lengths'):            # the numbered parts of the voice and its section sing it as it does
                    ps = [tuple(p) for p in x.get('pitches') or []] if x['op'] == 'insert' else []
                    put = [dict(onset=x['onset'], dur=x.get('dur') or '1', rest=False, pitches=ps, ties=[False] * len(ps))] if ps else []
                    put = within(put, bars[-1]['L']) if given else put
                    for u in dict.fromkeys([v, *parts.get(v, ()), whole.get(v, v)]):
                        here = [e for e in per_voice[u][-1] if e['staff'] == sk]
                        came = [dict(onset=F(e['onset']), dur=F(e['dur']), notes=sorted(((midi_pitch(p), False) for p in e['pitches']), key=lambda z: -z[0]), fermata=False, spell={midi_pitch(p): p for p in e['pitches']},
                                     staff=sk, written=F(e['onset']), row=(staves_of[u].index(sk), len(staves_of[u])), added=set(), unsure=set(), grace=False, hand={midi_pitch(p) for p in e['pitches']}, sure=True) for e in put]
                        now = note_edits.change(here, x, came)
                        if st['bars'][c].get('unpitched'):
                            for e in now:
                                e['notes'] = [(UNPITCHED, any(t for _, t in e['notes']))]
                        per_voice[u][-1] = sorted([e for e in per_voice[u][-1] if e['staff'] != sk] + now, key=lambda e: (e['staff'], e['onset']))
    end_ties(bars, per_voice, silent)
    if rules.on('tie-over-grace'):
        ties_over_grace(bars, per_voice)
    if any(s.get('rests') for s in systems):
        put_rests_in(systems, bars, [*per_voice.values(), *accomp.values()], tempo_marks)
    playing_order.repeats_set(bars, said)
    first_endings(bars, said)
    leave_out.mark(bars, [*per_voice.values(), *accomp.values()], said)
    if edited:
        note_edits.settle(bars, {**per_voice, **accomp}, edited, playing_order.bar_order(bars, said, []))
    return bars, per_voice, tempo_marks, accomp


def end_ties(bars, per_voice, silent):
    """a note tied to one its voice does not get (silent, rules: rest-beside and bar-rest-beside) is not tied: it ends where it is written. Left
    tied it would wait for a partner that never comes, and be in no file"""
    for v, i, on, pitch in silent:
        before = per_voice[v][i] if on else per_voice[v][i - 1] if i else []
        for e in before:
            if e['onset'] + e['dur'] == (on or bars[i - 1]['L']):
                e['notes'] = [(p, t and p != pitch) for p, t in e['notes']]


def ties_over_grace(bars, per_voice):
    """between the two notes a tie joins there is no other note of the voice: where a grace note stands before the second one the line is no tie, and
    the first note ends where it is written"""
    for v, ev in per_voice.items():
        for i, here in enumerate(ev):
            for on, staff in {(e['written'], e['staff']) for e in here if e['grace']}:
                second = {p for e in here if e['written'] == on and e['staff'] == staff and e['onset'] > on for p, _ in e['notes']}
                for e in here if on else ev[i - 1] if i else ():
                    if e['staff'] == staff and e['onset'] + e['dur'] == (on or bars[i - 1]['L']):
                        e['notes'] = [(p, t and p not in second) for p, t in e['notes']]


def flatten(bars, order, bar_events, off=(), late=True):
    """off: the positions of the playing order at which these are silent (playing_order.resting); a tie into one ends there.
    late: with the notes whose tie finds no partner (False for the lines of a voice, which are without them: rules, tied-note-no-line; but for a
    note tied by an answer, or left tied at a note an answer changed: note_edits.settle)
    row of an event: (which of the staves of the voice it is on, of how many), from the top. While a voice stands on as many staves as
    before, a tie is joined on its own staff only (rules: tie-own-staff); from one number of staves to another by the pitch, as for a voice of one staff
    -> [(start, duration, pitch)] in quarter notes on the played timeline; ties joined; plus fermata spans"""
    t = F(0); played = []
    for k, i in enumerate(order):
        played.append((t, i if k not in off else None)); t += bars[i]['L']
    own = rules.on('tie-own-staff')
    notes, open_ties, ferm, loose = [], {}, [], []      # open_ties: {(pitch, staff): (start, duration, of how many staves, whether the user says it is tied)}
    for t_bar, i in played:
        if i is None:
            notes += [(s0, d0, pitch) for (pitch, _), (s0, d0, *_) in open_ties.items()]; open_ties = {}
        for e in sorted(bar_events[i] if i is not None else (), key=lambda e: e['onset']):
            st = t_bar + e['onset']
            if e['fermata']:
                ferm.append((st, st + e['dur']))
            row, of = (e.get('row') if own else None) or (0, 1)
            for pitch, tie in e['notes']:
                met = [k for k, (s0, d0, n, _) in open_ties.items() if k[0] == pitch and s0 + d0 == st and (k[1] == row or n != of)]
                if met:
                    s0, d0, _, is_held = open_ties.pop(min(met, key=lambda k: k[1] != row))
                    rec = (s0, d0 + e['dur'], pitch)
                else:
                    rec = (st, e['dur'], pitch)
                held = pitch in e.get('tied', ()) or bool(met) and is_held
                # the staves of a keyboard are one here: a tie an answer gives one hand is not broken off by the same note in the other one
                key, n = ((pitch, ('hand', e['staff'])), 0) if held and e.get('row') is None else ((pitch, row), of)
                if key in open_ties:       # tied on, and the next note of that pitch is not the one it is tied to
                    loose.append((*open_ties.pop(key), pitch))
                if tie:
                    open_ties[key] = (rec[0], rec[1], n, held)
                else:
                    notes.append(rec)
    # A tie that finds no partner ends where it was written: at the end, and also where the pitch comes again later and is not the note it was tied to
    for (pitch, _), (s0, d0, *_) in open_ties.items():
        notes.append((s0, d0, pitch))
    # (loose). If the pitch begins again before that, it ends there: one voice does not sing it twice at once, and one_at_a_time would give the later note
    # the length of the longer one. One during which that pitch sounds already, from its beginning to its end, is not written a second time. One that
    # begins under another of its pitch and lasts longer is not either, but for a voice on several staves (tie-own-staff): its end would be silent.
    for s0, d0, of, _, pitch in sorted((n for n in loose if late or n[3]), key=lambda n: -n[1]):
        if not any(n[2] == pitch and n[0] <= s0 < n[0] + n[1] and (of == 1 or s0 + d0 <= n[0] + n[1]) for n in notes):
            again = min((n[0] for n in notes if n[2] == pitch and n[0] > s0), default=s0 + d0)
            notes.append((s0, min(d0, again - s0), pitch))
    return sorted(notes), ferm, t


def sung(bars, order, events, off=(), late=True):
    """what flatten gives, for a voice. A tie is joined by its pitch, on one staff, so a note the voice has besides its own (added), tied on, takes
    the place of an own note of that pitch, or the other way round, and one of them breaks off or is gone. What the own notes give by
    themselves is put back whole, for the pieces of it, and so is an added note that nothing holds (rules: own-note-first).
    flatten keeps the staves of a voice apart (tie-own-staff), but an added note stands on the staff of the own one, so this part is still needed"""
    notes, ferm, total = flatten(bars, order, events, off, late)
    if not rules.on('own-note-first') or not any(e.get('added') for b in events for e in b):
        return notes, ferm, total
    some = lambda own: flatten(bars, order, [[dict(e, notes=[n for n in e['notes'] if (n[0] in (e.get('added') or ())) != own]) for e in b] for b in events], off, late)[0]
    held = lambda n, by: any(m[2] == n[2] and m[0] <= n[0] and n[0] + n[1] <= m[0] + m[1] for m in by)
    own, added = some(True), some(False); begins = {(n[0], n[2]) for n in own + added}
    notes = [n for n in notes if (n[0], n[2]) in begins]       # not the rest of one broken off, which would be struck again
    lost = [n for n in own if not held(n, notes)]
    notes = [n for n in notes if n in own or not held(n, lost)] + lost
    return sorted(notes + [n for n in added if not held(n, notes)]), ferm, total


def stacks(notes, crossed=()):
    """notes: [(start, duration, pitch, ...)] -> [(the notes that begin at a moment, all that sound at it from the top)]
    for every moment a note begins. A note held by one line while another moves is in the stack of each of those
    moments: lines of different rhythm are told apart by it. crossed: spans in which the stack is read from the bottom"""
    out, active = [], []
    by = collections.defaultdict(list)
    for n in notes:
        by[n[0]].append(n)
    for t in sorted(by):
        active = [n for n in active if n[0] + n[1] > t] + by[t]
        down = -1 if any(a <= t < b for a, b in crossed) else 1
        out.append((by[t], sorted(active, key=lambda n: (-n[2] * down, n[0]))))
    return out


def pick(stack, i, k):
    """the note of a stack for line i of k: from the top, the last line the lowest; fewer notes than lines: the lines
    take them from the top"""
    return stack[min(i, len(stack) - 1) if i < k - 1 else len(stack) - 1]


def beside_rest(bar, on, pitch):
    """a note alone on a shared staff: 'upper' or 'lower', the line it is of, where both engines read a rest of another line at
    its moment (rules: rest-beside); None where they do not. A rest of the whole bar says nothing: that bar may be another
    line's altogether. Which line rests is told by the heights homr saw the two at"""
    for name in ('a', 'h'):
        evs = bar.get(name) or []
        note = next((e for e in evs if not e['rest'] and F(e['onset']) == on and any(midi_pitch(p) == pitch for p in e['pitches'])), None)
        rest = note and next((e for e in evs if e['rest'] and not e.get('whole_rest') and e.get('voice') != note.get('voice')
                              and F(e['onset']) <= on < F(e['onset']) + F(e['dur'])), None)
        if not rest:
            return None
    if not (rest.get('pos') and note.get('pos')) or rest['pos'][1] == note['pos'][1]:
        return None
    return 'lower' if rest['pos'][1] < note['pos'][1] else 'upper'


def bar_rest(bar):
    """'upper' or 'lower', the line of a shared staff that sings, where both engines mark the other line with a rest of the whole bar
    (rules: bar-rest-beside); None where they do not, where two notes sound at once, or where notes stand on both sides of the rest"""
    alone = []
    for name in ('a', 'h'):
        evs = bar.get(name) or []
        notes = sorted((e for e in evs if not e['rest']), key=lambda e: F(e['onset']))
        rests = [e for e in evs if e.get('whole_rest') and e.get('voice') not in {n.get('voice') for n in notes}]
        if not notes or len(rests) != 1 or any(len(n['pitches']) != 1 for n in notes) \
                or any(F(m['onset']) < F(n['onset']) + F(n['dur']) for n, m in zip(notes, notes[1:])):
            return None
        alone.append((rests[0], notes))
    rest, notes = alone[1]                       # homr's: it says where on the page they stand
    if not rest.get('pos') or not all(n.get('pos') for n in notes):
        return None
    y = rest['pos'][1]
    return 'lower' if all(n['pos'][1] > y for n in notes) else 'upper' if all(n['pos'][1] < y for n in notes) else None


def beside_listed(xs):
    """the entries of notes_beside_a_rest, one line for a voice on a staff of a system: every bar and note of it"""
    out = []
    for (page, system, staff, voice), ys in itertools.groupby(xs, key=lambda x: (x['page'], x['system'], x['staff'], x['voice'])):
        at = {}
        for y in ys:
            at.setdefault(y['bar'], []).append(f'beat {F(y["onset"]) + 1} {y["note"]}')
        out.append(dict(page=page, system=system, staff=staff, bar=min(at), voice=voice, why=f'staff {staff}: {voice} does not sing '
                        + '; '.join(f'bar {b}: {", ".join(n)}' for b, n in at.items()) + ': a rest is printed for it there, as both engines read it'))
    return out


def between(stack, k):
    """The notes of a stack that none of the k voices on a shared staff has by its place (pick): the stack holds more notes than
    voices (rules: note-between). Notes on one stem are read as one chord, so such a note belongs to the voice whose own note
    stands in the same chord. Where that is so of none or of several (all on one stem; whole notes, which have none), the page as
    read does not say whose it is: both voices next to it get it. A pitch one of the voices has already is no further note.
    -> [(note, the lines that get it, whether its chord said so)]"""
    if not rules.on('note-between'):
        return []
    own = [pick(stack, i, k) for i in range(k)]
    out = []
    for n in stack:
        if n[2] in {x[2] for x in own}:
            continue
        lines = [i for i in range(k) if own[i][3] == n[3]]
        sure = len(lines) == 1
        lines = lines if sure else [k - 2, k - 1]                   # pick: only between the last two
        if not any(x[2] == n[2] and set(lines) <= set(to) for x, to, _ in out):       # a pitch two chords have goes to the voice of each
            out.append((n, lines, sure))
    return out


def name_of(p):
    """['B', -1, 3] -> Bb3"""
    return p[0] + ('#' * p[1] if p[1] > 0 else 'b' * -p[1]) + str(p[2])


def beat_of(e):
    """where in its bar the user finds a note (an event of build): where it is written, not where it is played, which is later behind a grace note.
    Every beat that is shown goes by this, and the beats of the answers do"""
    return e.get('written', e['onset'])


def as_written(bars, order, per_voice):
    """{(voice, the moment a note begins as it is played, its pitch): that moment as it is written (beat_of)}, on the played timeline"""
    out, t = {}, F(0)
    for i in order:
        out.update({(v, t + e['onset'], p): t + beat_of(e) for v, ev in per_voice.items() for e in ev[i] for p, _ in e['notes']}); t += bars[i]['L']
    return out


def pauses(bars, order, per_voice):
    """the fermatas, as (from, to) on the played timeline: from where the note is written, so that one behind a grace note is one, not one more for the
    moment it is played at and one for each grace note"""
    out, t = set(), F(0)
    for i in order:
        out |= {(t + on, t + on + du) for on, du in bars[i]['ferm']}
        out |= {(t + beat_of(e), t + e['onset'] + e['dur']) for ev in per_voice.values() for e in ev[i] if e['fermata'] and not e.get('grace')}
        t += bars[i]['L']
    return out


def mark_left_out(bars, order, parts, voice_of, leaves, per_voice=None):
    """notes in each entry of `between` which voices have the note in their own file only, not in their lines (all.mid, the files of the
    lines of a divided voice): one not known to be the voice's (voice_lines), or one the lines had no room for (left_out).
    The entries say where a note is written, the parts where it is played: per_voice, as build gives it, has both"""
    lines = collections.defaultdict(list)
    for name, notes in leaves:
        lines[voice_of.get(name, name)] += notes
    sounds = lambda notes, t, p: any(n[2] == p and n[0] <= t < n[0] + n[1] for n in notes)
    t = F(0)
    for i in order:
        for x in bars[i].get('between') or []:
            def played(v):
                return {t + e['onset'] for e in per_voice[v][i] if not e['grace'] and beat_of(e) == x['onset']} if per_voice else {t + x['onset']}
            x['left_out'] = [v for v in x['to'] if v in x.get('left_out', []) or any(sounds(parts[v], at, x['note']) and not sounds(lines[v], at, x['note']) for at in played(v))]
        t += bars[i]['L']


def late_notes(bars, order, per_voice, off=None):
    """{voice: the notes it has whose tie finds no partner}, as played: they are in its own file, and in none of its lines (rules: tied-note-no-line)"""
    count = lambda v, late: collections.Counter(sung(bars, order, per_voice[v], (off or {}).get(v, ()), late)[0])
    return {v: sorted(count(v, True) - count(v, False)) for v in per_voice} if rules.on('tied-note-no-line') else {}


def in_no_line(bars, order, parts, voice_of, leaves, late=None, numbered=None, said=None, per_voice=None):
    """the notes of a voice that divides that none of its lines (so not all.mid either) sings when they begin, once for each place on the
    page: at that moment the voice has more notes than lines. Its own file has them. Those that mark_left_out names are not told again.
    late: also these notes, of every voice, divided or not (late_notes), marked `tied`; the lines of a section with numbered parts are those of its parts
    said: {voice: the bars with an answer about them} (answered_bars): there also of a voice that does not divide
    per_voice: as build gives it, to say where a note is written; without it the moments are those the notes are played at
    -> [dict(bar, page, system, voice, onset, note)], in the order of the page"""
    beats = as_written(bars, order, per_voice or {})
    lines = collections.defaultdict(list)
    for name, notes in leaves:
        lines[voice_of.get(name, name)] += notes
    starts, t = [], F(0)
    for i in order:
        starts.append(t); t += bars[i]['L']
    late = {v: {(n[0], n[2]) for n in ns} for v, ns in (late or {}).items() if ns}
    for v, kin in (numbered or {}).items():
        lines[v] = [n for x in kin for n in lines[x]]
    out = {}
    for v in sorted({*voice_of.values(), *late, *(said or {})}, key=list(parts).index):
        for at, d, p in (n[:3] for n in parts[v]):
            tied = (at, p) in late.get(v, ())
            k = max(j for j, start in enumerate(starts) if start <= at); i = order[k]; on = beats.get((v, at, p), at) - starts[k]
            if not tied and v not in voice_of.values() and i not in (said or {}).get(v, ()):
                continue
            if any(n[2] == p and n[0] <= at < n[0] + n[1] and (not tied or at + d <= n[0] + n[1]) for n in lines[v]):
                continue
            if tied or (i, on, -p, v) not in out and not any(x['note'] == p and x['onset'] == on and v in x.get('left_out', []) for x in bars[i].get('between') or []):
                out[(i, on, -p, v)] = dict(**({'tied': True} if tied else {}), bar=i + 1, page=bars[i]['page'], system=bars[i]['system'] + 1, voice=v, onset=str(on), note=sounding(p, bars[i].get('key')))
    return [out[k] for k in sorted(out)]


def answered_bars(bars, per_voice):
    """{voice: the bars (from 0) whose length the user gave, or in which they wrote a note for it}"""
    at = {v: {i for i, b in enumerate(bars) if b.get('given') or any(e.get('hand') for e in ev[i])} for v, ev in per_voice.items()}
    return {v: x for v, x in at.items() if x}


def sounding(p, fifths):
    """a midi number as the name of the note, its black keys as the key signature has them: flats in a key of flats, else sharps"""
    if p < 0:
        return 'a note without pitch'
    names = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B'] if (fifths or 0) < 0 else ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
    return f'{names[p % 12]}{p // 12 - 1}'


def said_left_out(xs):
    """xs: [(bar, entry of between)] -> where the notes are in the file of the voice only, in words; '' where there are none"""
    at = collections.defaultdict(set)
    for i, x in xs:
        for v in x.get('left_out') or []:
            at[v].add(i + 1)
    return ('. In the file of the voice only, not in all.mid nor in the files of its lines: '
            + '; '.join(f'{v} in bars {", ".join(map(str, sorted(b)))}' for v, b in at.items())) if at else ''


def between_listed(bars):
    """the notes between the voices of a shared staff, one entry for each staff of a system (for the report and the review list): which
    went to one voice by their stem and which to both. Where the same voices have notes that both got on many systems (rules:
    note-between, many), one entry for all of theirs, at the first
    -> [dict(page, system, staff, voices, first: the first bar, from 0; systems: how many it speaks for; stem, both: how many notes; why)]"""
    by = {}
    for i, b in enumerate(bars):
        for x in b.get('between') or []:
            by.setdefault((b['page'], b['system'], x['staff'], tuple(x['voices'])), []).append((i, x))
    out = []; many = collections.Counter(key[3] for key, xs in by.items() if any(x['by'] == 'both' for _, x in xs))
    for (page, system, staff, voices), xs in by.items():
        n = many[voices]; count = lambda ys: {k: sum(x['by'] == by_ for _, x in ys) for k, by_ in (('stem', 'chord'), ('both', 'both'))}
        entry = dict(page=page, system=system, staff=staff, voices=list(voices), first=xs[0][0])
        if n >= rules.value('note-between', 'many') and count(xs)['both']:
            if not any(x['voices'] == list(voices) and x['systems'] > 1 for x in out):
                all_ = [y for k, ys in by.items() if k[3] == voices and count(ys)['both'] for y in ys]; c = count(all_)
                out.append(dict(entry, systems=n, **c,
                                why=f'on {n} systems of the piece the staff of {", ".join(voices)} has more notes at once than voices: '
                                    + (f'{c["stem"]} of the notes between went to the voice whose stem they are on, ' if c['stem'] else '')
                                    + f'{c["both"]} are not on a stem with one voice only, and two voices both have them in the files (bars {", ".join(map(str, sorted({i + 1 for i, _ in all_})))}){said_left_out(all_)}. With so many of them the staff may be no '
                                    'staff of voices but a keyboard or another instrument: see which voices questions.md gives this staff, and say so in the answer if they are wrong'))
            continue
        def places(by_):
            at = collections.defaultdict(list)
            for i, x in xs:
                if x['by'] == by_:
                    at[(i, x['onset'])].append(x['name'] + (f' to {x["to"][0]}' if by_ == 'chord' else ''))
            return '; '.join(f'bar {i + 1} beat {on + 1}: {", ".join(names)}' for (i, on), names in at.items())
        c = count(xs); said = []
        if c['stem']:
            said.append(f'{c["stem"]} went to the voice whose stem {"it is" if c["stem"] == 1 else "they are"} on ({places("chord")})')
        if c['both']:
            two = sorted({tuple(x['to']) for _, x in xs if x['by'] == 'both'}, key=lambda t: [voices.index(v) for v in t])
            said.append(f'{c["both"]} {"is" if c["both"] == 1 else "are"} not on a stem with one voice only, and {" / ".join(" and ".join(t) for t in two)} both have {"it" if c["both"] == 1 else "them"} ({places("both")})')
        out.append(dict(entry, systems=1, **c, why=f'more notes at once than the voices of this staff ({", ".join(voices)}). Of the notes between the outer ones ' + '; '.join(said)
                        + said_left_out(xs) + f'. The outer notes are given from the top down: if the voices cross in one of these bars, answer "bar {xs[0][0] + 1} swap {voices[0]}" with the number of that bar'))
    return out


def voice_lines(notes, bars, order, events, crossed=(), sure=(), divide=True, off=(), count=None):
    """lines_first of all a voice sings. A note the user wrote beside a read one goes to its lines as any other does; where one of the notes
    it had would be left out or shorter for it, there is no line free at that moment, and the written note is in none (in_no_line tells it)"""
    hand = [(i, j, p) for i in dict.fromkeys(order) for j, e in enumerate(events[i] if events else ()) for p in e.get('hand') or () if any(p == q for q, _ in e['notes'])]
    if not hand:
        return lines_first(notes, bars, order, events, crossed, sure, divide, off, count)

    def got(out):
        left = [[dict(e, notes=[n for n in e['notes'] if (i, j, n[0]) not in out]) for j, e in enumerate(b)] for i, b in enumerate(events)]
        return lines_first(flatten(bars, order, left, off)[0], bars, order, left, crossed, sure, divide, off, count)
    own, out, starts, t = got(set(hand)), set(), collections.defaultdict(list), F(0)
    for i in order:
        starts[i].append(t); t += bars[i]['L']
    while True:
        now = got(out)
        lost = [n for l in own for n in l if not any(m[2] == n[2] and m[0] <= n[0] and n[0] + n[1] <= m[0] + m[1] for g in now for m in g)]
        for_ = {(i, j, p) for i, j, p in hand for s in starts[i] for e in [events[i][j]] if any(n[0] < s + e['onset'] + e['dur'] and s + e['onset'] < n[0] + n[1] for n in lost)} - out
        if not lost:
            return now
        if not for_:
            return own
        out |= for_


def lines_first(notes, bars, order, events, crossed=(), sure=(), divide=True, off=(), count=None):
    """the lines of a voice, top to bottom, each a single line of melody: one where it does not divide, else those of split_divisi. Where
    more sounds than the lines hold, one of its notes is left out of them (the voice's own file keeps them all).
    A note between that is not known to be the voice's (two voices have it, the page not saying whose it is; or the engines do not read
    the bar alike, so that it may be no note at all) is in no line. One the stem gave to the voice in a bar both read alike is, unless
    a note of the voice's own is then left out or shorter: the lines are those of its own notes alone (rules: own-note-first).
    Of several that are all its own the lowest stays in one line. Which of those is right the pages of 001-121 do not tell: of 12
    places both notes are the voice's at 6, neither at 4, the highest at 1 and the lowest at 1.
    count: how many lines, where that is not to be judged by these notes (lines_read).
    notes: all the voice sings, as played; events: the same bar by bar, as build gives them.
    The notes whose tie finds no partner are in none of them (rules: tied-note-no-line)"""
    def lines(ns):
        got = (lines_of(ns, count, crossed) if (count or 1) > 1 else split_divisi(ns, crossed, sure) if divide and not count else None) or [ns]
        return got if len(got) > 1 or not overlaps(ns) else lines_of(ns, 1)
    late = not rules.on('tied-note-no-line')
    if not rules.on('own-note-first') or not any(e.get('added') for i in order for e in (events[i] if events else ())):
        return lines(flatten(bars, order, events, off, late)[0] if events and not late else notes)
    without = lambda out: lines(flatten(bars, order, [[dict(e, notes=[n for n in e['notes'] if n[0] not in e[out]]) for e in b] for b in events], off, late)[0])
    own, got = without('added'), without('unsure')
    held = lambda n: any(m[2] == n[2] and m[0] <= n[0] and n[0] + n[1] <= m[0] + m[1] for g in got for m in g)
    return got if all(held(n) for l in own for n in l) else own


def split_divisi(notes, crossed=(), sure=()):
    """the lines of a part that holds simultaneous notes, top to bottom: as many as the notes it holds at once more
    than a stray time (two, three, ...); each line also holds all the part sings undivided. None when it never divides.
    crossed: [(from, to)] spans of the played time in which the lines cross: there the notes go bottom to top.
    sure: the moments whose notes both engines read alike: one such moment with as many notes at once is no stray"""
    st = stacks(notes, crossed)
    often = lambda k: sum(len(stack) >= k for _, stack in st)
    seen = lambda k: any(len(stack) >= k and begin[0][0] in sure for begin, stack in st)
    k = 1
    while (often(k + 1) >= 3 and often(k + 1) >= 0.02 * len(st)) or seen(k + 1):
        k += 1            # a stray extra note is more likely a misreading than a divided part
    if k < 2:
        return None
    return lines_of(notes, k, crossed)


def overlaps(notes):
    """the moments a note begins while another of these notes still sounds, or two begin together"""
    out, end = [], F(0)
    for n in sorted(notes):
        if n[0] < end:
            out.append(n[0])
        end = max(end, n[0] + n[1])
    return sorted(set(out))


def written_at(times, bars, order):
    """the bars of the score that sound at these moments of the played time: [{bar (from 1), page}], and `time` where the
    bar is played more than once: which of those times this is"""
    out, starts, t = [], [], F(0)
    for i in order:
        starts.append(t); t += bars[i]['L']
    for at in times:
        k = max(n for n, start in enumerate(starts) if start <= at)      # by its place in the playing, not by its number: after a repeat the higher numbers have sounded
        i = order[k]
        out.append(dict(bar=i + 1, page=bars[i]['page'], **({'time': order[:k + 1].count(i)} if order.count(i) > 1 else {})))
    return out


def lines_of(notes, k, crossed=()):
    """The k lines of a part, top to bottom, each a single line of melody: no line holds two notes at a time. What the
    part sings undivided every line sings. Notes that begin together go to the lines that are free then, from the
    top, the last of them taking the lowest. A note that begins while every line holds one: if the lines share a held
    note (it began alone, so each took it), the line on the side of the new note gives it up, as a voice that rests
    and enters under or over the other's long note; else the line nearest in pitch ends its note there (two notes of
    one line read with too long a first). crossed: spans in which the lines are counted from the bottom."""
    lines = [[] for _ in range(k)]
    hold = [None] * k
    by = collections.defaultdict(list)
    for n in notes:
        by[n[0]].append(n)
    for t in sorted(by):
        hold = [n if n is not None and n[0] + n[1] > t else None for n in hold]
        order = list(range(k))[::-1] if any(a <= t < b for a, b in crossed) else list(range(k))
        new = sorted(by[t], key=lambda n: -n[2])
        free = [i for i in order if hold[i] is None]
        while len(new) > len(free):
            shared = [n for n in hold if n is not None and sum(x is n for x in hold) > 1]
            if not shared:
                break
            n = shared[0]
            mine = [i for i in order if hold[i] is n]
            i = mine[-1] if new[-1][2] <= n[2] else mine[0]
            lines[i] = [x for x in lines[i] if x is not n]; hold[i] = None
            free = [i for i in order if hold[i] is None]
        if not free:
            for n in new[:k]:
                i = min((i for i in order if hold[i] is not None and hold[i][0] < t), key=lambda i: abs(hold[i][2] - n[2]), default=None)
                if i is None:
                    break
                old = hold[i]; cut = (old[0], t - old[0]) + tuple(old[2:])
                for j in range(k):                   # every line that sings the old note ends it here
                    if hold[j] is old:
                        lines[j] = [cut if x is old else x for x in lines[j]]
                lines[i].append(n); hold[i] = n
            continue
        for p, i in enumerate(free):
            n = pick(new, p, len(free))
            lines[i].append(n); hold[i] = n
    return [sorted(l) for l in lines]


def keys_read(systems):
    """The key signature of every bar, in fifths (-3 = three flats), for what is written beside the notes (MIDI key
    signature, the MusicXML key): the key fuse.py decided (system-key: both engines' readings of every staff), read
    as bar.get('key', staff['key']), the one most staves with pitched notes have. A system without one (no notes,
    only rests or drums) keeps the key of the system before it; before the first that has one, that one's.
    -> [[fifths per bar column] per system]"""
    def pitched(st):
        return (st.get('clef') or ['?'])[0] != 'percussion' and st.get('role') != 'skip' \
            and any(not e.get('rest') for b in st['bars'] for e in BAR.adopted(b) or [])
    found = []
    for s in systems:
        sts = [st for st in s['staves'] if pitched(st)]
        row = []
        for c in range(s['ncol']):
            have = collections.Counter(k for k in (st['bars'][c].get('key', st.get('key')) for st in sts) if k is not None)
            row.append(have.most_common(1)[0][0] if have else None)
        found.append(row)
    first = next((k for ks in found for k in ks if k is not None), 0)
    out, now = [], first
    for ks in found:
        row = []
        for k in ks:
            now = now if k is None else k
            row.append(now)
        out.append(row)
    return out


def metres_read(systems):
    """-> {bar length: the time signature read most often for bars of that length}, Audiveris's readings (it reads
    the printed signature) before homr's (which supplies one for every system, printed or not)"""
    out = {}
    for key in ('metre_h', 'metre_a'):
        cnt = collections.defaultdict(collections.Counter)
        for s in systems:
            for t, L in zip(s.get(key) or [], s['lengths']):
                if t and t[1] & (t[1] - 1) == 0 and F(4 * t[0], t[1]) == F(L):
                    cnt[F(L)][tuple(t)] += 1
        out.update({L: c.most_common(1)[0][0] for L, c in cnt.items()})
    return out


def metre_of(system, c, L, seen, before=None):
    """The time signature of bar c, of length L quarter notes: the one Audiveris read in force there if it gives that
    length; else that of the bar before it when that bar is as long (a signature holds until another is printed:
    3/4 does not turn into 6/8 where no engine read the signature again); else the one read most often in the piece for bars of this length (seen: 6/8 and 3/4 are equally long,
    and so are 3/2, 6/4 and 12/8); else the plainest for the length. -> (beats, beat unit) or None"""
    t = (system.get('metre_a') or [None] * (c + 1))[c]
    if t and t[1] & (t[1] - 1) == 0 and F(4 * t[0], t[1]) == L:
        return tuple(t)
    if before and before['L'] == L and before.get('metre'):
        return before['metre']
    if L in seen:
        return seen[L]
    if L <= 0 or L.denominator & (L.denominator - 1) or 4 * L.denominator > 32:
        return None
    return (L.numerator, 4 * L.denominator)


def past_end(bars, per_voice):
    """the notes of the voices that end after the end of their bar -> {bar: {staff of its system: (voices, [(onset,
    dur, pitches)])}}, as they are written; bars and staves counted from 0"""
    out = {}
    for v, bar_events in per_voice.items():
        for i, ev in enumerate(bar_events[:len(bars)]):
            for e in ev:
                if e['onset'] + e['dur'] > bars[i]['L']:
                    vs, notes = out.setdefault(i, {}).setdefault(e['staff'], (set(), set()))
                    vs.add(v); notes.add((beat_of(e), e['dur'] + (0 if e.get('grace') else e['onset'] - beat_of(e)), tuple(tuple(p) for _, p in sorted(e['spell'].items()))))
    return {i: {k: (sorted(vs), sorted(notes)) for k, (vs, notes) in by.items()} for i, by in out.items()}


def odd_lengths(bars, per_voice):
    """Bars whose length is suspect: one such bar moves every later bar off the beat, which is heard as nothing but
    shows in a notation program as quintuplets and septuplets from there on.
    -> [dict(bar, page, length, why)]: a length that is no count of halves, quarters, eighths...; a length unlike both
    its neighbours' that neither repeats (a change of metre holds for more than one bar, a pickup stands at an end);
    notes that run past the end of their bar."""
    out = []; past = past_end(bars, per_voice)
    for i, b in enumerate(bars):
        L = b['L']; why = []
        if L.denominator & (L.denominator - 1):
            why.append(f'its length, {L} quarter notes, is not a whole number of eighths or sixteenths')
        over = sorted({v for vs, _ in past.get(i, {}).values() for v in vs})
        if over:
            why.append(f'notes of {", ".join(over)} run past its end ({L} quarter notes)')
        if why:
            out.append(dict(bar=i + 1, page=b['page'], length=str(L), why='; '.join(why)))
    return out


def doubtful_lengths(fused):
    """Bars whose length rests on little: unlike most bars of their system, with no time signature read for it and no
    staff that both engines read with that length; or longer than the others against the metre in force (bars run
    together where a bar line was missed). -> [dict(bar, page, length, why)], bars counted from 1 through the piece"""
    out, numbers = [], playing_order.numbers(fused['systems'])
    fill = lambda ev: max([F(e['onset']) + F(e['dur']) for e in ev] or [F(0)])
    notes = lambda ev: bool(ev) and any(not e['rest'] for e in ev)
    def after(si, c):
        """the length of the first bar after bar c of system si that was not itself given its length as a rest"""
        for sj in range(si, len(fused['systems'])):
            x = fused['systems'][sj]
            for k in range(c + 1 if sj == si else 0, len(x['lengths'])):
                if k not in (x.get('rest_lengths') or ()):
                    return F(x['lengths'][k])
        return None
    for si, s in enumerate(fused['systems']):
        ls = [F(x) for x in s['lengths']]
        usual = max(set(ls), key=ls.count) if ls else F(0)
        doubted, loose = set(), []
        for c, L in enumerate(ls):
            if playing_order.put_in(s, c)[2] or (s.get('length_by') or {c: None})[c] == 'answer':       # the user has said what this bar is
                continue
            # (homr's is the usual length of its own bars, not a signature read on the page: metre_h in fuse.py; what leaving it out here would change was not measured)
            force = {F(4 * t[0], t[1]) for t in ((s.get('metre_a') or [None] * len(ls))[c], (s.get('metre_h') or [None] * len(ls))[c]) if t}
            agreed = any(notes(BAR.reading(st['bars'][c], 'audiveris')) and notes(BAR.reading(st['bars'][c], 'homr'))
                         and fill(BAR.reading(st['bars'][c], 'audiveris')) == fill(BAR.reading(st['bars'][c], 'homr')) == L
                         for st in s['staves'])
            # how many parts fill the bar exactly in some reading, and what other length several parts fill
            ends = [{fill(ev) for ev in (BAR.reading(st['bars'][c], 'audiveris'), BAR.reading(st['bars'][c], 'homr')) if notes(ev)}
                    for st in s['staves']]
            fits = sum(L in e for e in ends)
            others = collections.Counter(x for e in ends for x in e if x != L)
            other = max(others, key=others.get) if others and max(others.values()) >= 2 else None
            why = None
            run = sum(1 for k in (c - 1, c + 1) if 0 <= k < len(ls) and ls[k] == L)
            # (a length two bars in a row have is a change of metre, not one bar's misreading)
            if L != usual and L not in force and not agreed and not run:
                why = f'{L} quarter notes where most bars of the system have {usual}: no time signature was read for it and no staff is read so by both engines'
            elif L > usual and force and L not in force and not run:
                why = f'{L} quarter notes, longer than the other bars of the system ({usual}) and than the metre read there: a bar line may have been missed'
            elif force and L not in force and any(L / m in (2, 3, 4) for m in force):
                why = f'{L} quarter notes, a whole number of bars of the time signature read there: bar lines may have been missed'
            elif c in (s.get('rest_lengths') or ()) and L != after(si, c):       # not where the bar that follows bears it out
                why = f'{L} quarter notes of rest in every part, in a system that shows no length: taken from the bars before, the time signature or the rests'
            elif other is not None and others[other] > fits:
                why = f'{L} quarter notes, but {others[other]} parts fill {other} and {fits} fill {L}'
            if why:
                out.append(dict(bar=numbers[si][c], page=s['page'], length=str(L), why=why)); doubted.add(c)
            elif L not in force:
                loose.append(c)
        # In a system of three or more bar lengths where one bar is already in doubt, the others cannot be told right
        # by being like their neighbours: those no time signature read there explains are in doubt with it (after a
        # missed bar line the bars that follow are read one place off).
        if doubted and len(set(ls)) >= 3:
            out += [dict(bar=numbers[si][c], page=s['page'], length=str(ls[c]),
                         why=f'{ls[c]} quarter notes in a system of changing metre where another bar is in doubt, and no time signature read for it')
                    for c in loose]
    return out


def line_names(voice, k):
    """names of the k lines of a divided voice: -upper and -lower for two, -div1 ... (from the top) for more"""
    return [f'{voice}-upper', f'{voice}-lower'] if k == 2 else [f'{voice}-div{i + 1}' for i in range(k)]


UNPITCHED = -38      # a pitch below zero is a key of the percussion channel: -38 the snare drum, -39 a hand clap


def unpitched_bars(spec, n):
    """'T2,B2:1-8,B2:33-40' -> {voice: set of bar indexes}: voices (whole piece, or the written bars named) whose
    notes have no pitch, e.g. spoken rhythm or percussion written with cross noteheads. The engines do not tell the
    shape of a notehead, so this is the user's to say."""
    out = {}
    for item in filter(None, (spec or '').split(',')):
        v, _, rng = item.partition(':')
        lo, _, hi = rng.partition('-')
        out.setdefault(v.strip(), set()).update(range(int(lo) - 1, int(hi or lo)) if rng else range(n))
    return out


def no_pitch(per_voice, spec, n):
    """the notes of these voices, in these bars, without pitch, in place"""
    for v, idx in unpitched_bars(spec, n).items():
        if v not in per_voice:
            sys.exit(f'--unpitched: no voice {v} (voices: {", ".join(per_voice)})')
        for i in idx & set(range(n)):
            for e in per_voice[v][i]:
                e['notes'] = [(UNPITCHED, False)] if e['notes'] else []


def one_at_a_time(notes):
    """notes of one track, (start, end, pitch) in ticks -> the same with no two of one pitch sounding together. An end
    silences every note of its pitch on the track, so where two lines of a voice meet on a pitch the longer note broke off
    where the shorter one ended. The earlier note ends where the next begins, and the last one lasts until the latest end of
    them all; notes that begin together become one. A note that begins where the one before it ended is no overlap: it is
    struck again as it stands"""
    out, last = [], {}                  # last: {pitch: where in out its latest note is}
    for s, e, p in sorted(notes):
        i = last.get(p)
        if i is not None and s <= out[i][1]:
            s0, e0, _ = out[i]
            e = max(e, e0)
            if s == s0:
                out[i] = (s, e, p)
                continue
            out[i] = (s0, s, p)
        last[p] = len(out)
        out.append((s, e, p))
    return out


def tick(t, tpb=480):
    return int(round(t * tpb))


def ticks(notes, tpb=480):
    """(start, duration, pitch) in quarters -> (start, end, pitch) in ticks, as they stand in the file"""
    return one_at_a_time([(tick(s, tpb), tick(s + d, tpb) - 1, p) for s, d, p in notes])


def write_midi(path, tracks, tempo_map, total, metre, keys, program=0, tpb=480):
    """tracks: [(name, notes, velocity)], tempo_map: [(time in quarters, bpm)]; metre: [(time in quarters on the
    played timeline, (beats, beat unit))], every change of time signature; keys: [(time in quarters, fifths)], every
    change of key signature, the score's own (none: C); program: one for all, or
    {track name: program, '': the default} (a divided voice's halves, 'S-upper', take the voice's)"""
    import mido
    prog = program if isinstance(program, dict) else {'': program}
    mid = mido.MidiFile(ticks_per_beat=tpb)
    meta = mido.MidiTrack(); mid.tracks.append(meta)
    last = 0
    for t, kind, x in sorted([(t, 1, bpm) for t, bpm in tempo_map] + [(t, 0, m) for t, m in metre] + [(t, -1, k) for t, k in keys]):
        at = tick(t, tpb)
        if kind < 0:        # without it a notation program guesses a key from the notes and spells them by its guess
            name = ['Cb', 'Gb', 'Db', 'Ab', 'Eb', 'Bb', 'F', 'C', 'G', 'D', 'A', 'E', 'B', 'F#', 'C#'][max(-7, min(7, x)) + 7]
            meta.append(mido.MetaMessage('key_signature', key=name, time=at - last))
        elif kind:
            meta.append(mido.MetaMessage('set_tempo', tempo=mido.bpm2tempo(x), time=at - last))
        else:
            meta.append(mido.MetaMessage('time_signature', numerator=x[0], denominator=x[1], time=at - last))
        last = at
    for ch, (name, notes, vel) in enumerate(tracks):
        tr = mido.MidiTrack(); mid.tracks.append(tr)
        ch = (list(range(9)) + list(range(10, 16)))[ch % 15]      # never the percussion channel, however many tracks
        tr.append(mido.MetaMessage('track_name', name=name, time=0))
        tr.append(mido.Message('program_change', channel=ch % 16, program=prog.get(name, prog.get(re.sub(r'-(upper|lower|div\d+)$', '', name), prog.get('', 0))), time=0))
        evs = []
        for s, e, p in ticks(notes, tpb):
            evs.append((s, 1, p)); evs.append((e, 0, p))
        last = 0
        for at, on, p in sorted(evs, key=lambda e: (e[0], e[1])):
            # a note without pitch (--unpitched, a percussion staff) sounds as a drum on the percussion channel
            tr.append(mido.Message('note_on' if on else 'note_off', channel=9 if p < 0 else ch % 16,
                                   note=-p if p < 0 else min(127, p),
                                   velocity=vel if on else 0, time=max(0, at - last)))
            last = max(last, at)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mid.save(path)


def single_lines(names, numbered, voice_of):
    """the tracks of the file of all voices: every voice once, as its lines when it divides; a section (a voice with
    numbered parts) through its parts only. numbered: {section: its parts}; voice_of: {line: its voice}"""
    lines = collections.defaultdict(list)
    for name, v in voice_of.items():
        lines[v].append(name)
    return [x for v in names if v not in numbered for x in (lines.get(v) or [v])]


def tracks_of(parts, per_voice, bars, order, numbered, divide=True, off=None, count=None):
    """count: lines_read. parts: {voice: all it sings, as played} -> ({name: notes} of the files: every voice, and the lines of one that divides on its
    staff; {line: its voice}; [(name, notes)] of all.mid, each a single line)"""
    tracks = dict(parts)
    voice_of = {}           # a divided voice's line -> the voice
    single = {}             # the one line of a voice that does not divide
    for v, notes in parts.items():
        # a voice that divides on its staff gets a file for each half, which holds all the voice sings undivided;
        # a section with numbered parts has those for its halves
        crossed = []
        t = F(0)
        for i in order:
            crossed += [(t + F(on), t + bars[i]['L']) for x, on in bars[i].get('swaps') or [] if x == f'voice:{v}']
            t += bars[i]['L']
        sure = set(); t = F(0)
        for i in order:
            sure |= {t + e['onset'] for e in per_voice[v][i] if e.get('sure')} if v in per_voice else set()
            t += bars[i]['L']
        if v in numbered:
            continue
        lines = voice_lines(notes, bars, order, per_voice.get(v), crossed, sure, divide, (off or {}).get(v, ()), (count or {}).get(v))
        if len(lines) == 1:
            single[v] = lines[0]
        else:
            for name, notes_ in zip(line_names(v, len(lines)), lines):
                tracks[name] = notes_; voice_of[name] = v
    return tracks, voice_of, [(x, single.get(x, tracks[x])) for x in single_lines(list(parts), numbered, voice_of)]


def find_soundfont(explicit=None):
    for p in ([explicit] if explicit else []) + [
            '/usr/share/sounds/sf2/FluidR3_GM.sf2', '/usr/share/soundfonts/default.sf2', '/usr/share/sounds/sf2/default-GM.sf2',
            '/opt/homebrew/share/soundfonts/default.sf2', os.path.expanduser('~/soundfonts/FluidR3_GM.sf2'),
            os.path.expanduser('~/Library/Audio/Sounds/Banks/FluidR3_GM.sf2')]:
        if p and os.path.exists(p):
            return p
    import glob
    for pat in ('/opt/homebrew/Cellar/fluid-synth/*/share/fluid-synth/sf2/*.sf2', '/opt/homebrew/share/**/*.sf2',
                '/usr/local/share/**/*.sf2', os.path.expanduser('~/soundfonts/*.sf2'), os.path.expanduser('~/Library/Audio/Sounds/Banks/*.sf2')):
        hit = glob.glob(pat, recursive=True)
        if hit:      # the largest bank: the small ones are demonstration sets
            return max(hit, key=os.path.getsize)
    return None


NO_AUDIO = 4        # exit code: everything is written but the audio that was asked for (export_report.json "audio")


def audio_said(au):
    """the audio of export_report.json in words: made, not asked for, or what it lacks and which files failed"""
    if not au['asked']:
        return 'not asked for (--no-audio)'
    if au['lacks']:
        return 'not made: ' + ', '.join(au['lacks']) + ' not found'
    if au['failed']:
        return f'{au["made"]} of {au["of"]} made; ' + '; '.join(f'{x["file"]}: {x["why"]}' for x in au['failed'])
    return f'{au["made"]} of {au["of"]} made'


def render(mid, mp3, sf):
    """-> None when the mp3 is made, else what failed (the program, its exit code, the last line it wrote)"""
    wav = mp3[:-4] + '.wav'
    os.makedirs(os.path.dirname(mp3), exist_ok=True)
    def said(prog, r):
        last = (r.stderr or b'').decode(errors='replace').strip().splitlines()
        return f'{prog} failed ({r.returncode})' + (f': {last[-1]}' if last else '')
    r = subprocess.run(['fluidsynth', '-ni', '-g', '0.8', '-F', wav, '-r', '44100', sf, mid], capture_output=True)
    if r.returncode or not os.path.exists(wav):
        return said('fluidsynth', r) if r.returncode else 'fluidsynth wrote no sound'
    r = subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', wav,
                        # one loudness for every file (EBU R128 -18 LUFS, peaks <= -1.5 dBTP): a single voice is as loud as the tutti
                        '-af', 'loudnorm=I=-18:TP=-1.5:LRA=11', '-ar', '44100', '-codec:a', 'libmp3lame', '-q:a', '4', mp3], capture_output=True)
    os.remove(wav)
    return said('ffmpeg', r) if r.returncode else None


def lines_read(fused, voices, said, unpitched=None, divide=True):
    """into how many lines each voice divides in the piece as read, without the answers about single bars (rules: lines-as-read)
    -> {voice: how many}; None where there is no such answer"""
    read = as_read.of(fused, voices, said) if rules.on('lines-as-read') else None
    if not read:
        return None
    bars, per_voice, _, _ = build(*read, None); order = playing_order.bar_order(bars, None); no_pitch(per_voice, unpitched, len(bars))
    parts = {v: sung(bars, order, ev)[0] for v, ev in per_voice.items()}
    many = collections.Counter(tracks_of(parts, per_voice, bars, order, sections(list(parts), together(voices))[0], divide)[1].values())
    return {v: many[v] or 1 for v in parts}


def written_in_no_line(fused, voices, order, unpitched=None):
    """the notes the user wrote that are in no line of their voice -> [(entry of in_no_line, how many lines the voice has)]. order: answers.json"""
    said = playing_order.said_order(order, fused['systems'])[0]; bars, per, _, _ = build(fused, voices, None, said); no_pitch(per, unpitched, len(bars))
    played = playing_order.bar_order(bars, said); off = playing_order.resting(played, said, list(per))[0]
    parts = {v: sung(bars, played, ev, off.get(v, ()))[0] for v, ev in per.items()}; numbered = sections(list(parts), together(voices))[0]
    count = lines_read(fused, voices, said, unpitched) or {}
    _, voice_of, leaves = tracks_of(parts, per, bars, played, numbered, True, off, count)
    hand = {(v, i, beat_of(e), sounding(p, bars[i].get('key'))) for v, ev in per.items() for i, b in enumerate(ev) for e in b for p in e['hand']}
    return [(x, len(numbered.get(x['voice'], ())) or count.get(x['voice'], 1)) for x in in_no_line(bars, played, parts, voice_of, leaves, None, numbered, answered_bars(bars, per), per)
            if (x['voice'], x['bar'] - 1, F(x['onset']), x['note']) in hand]


def strokes_of(percussion, fused, bars, order, wished):
    """the percussion staves that have a stroke -> {name: its strokes, as played}. wished: {name: the sound the user wants it to have}"""
    import gm
    perc = {}; number = [n for row in playing_order.numbers(fused['systems']) for n in row]
    for inst in percussion:
        said_key = wished.get(inst['name'])
        if said_key and not gm.drum(said_key):
            sys.exit(f'no percussion sound "{said_key}" for {inst["name"]} (a key 35-81 or a name such as: hand clap, cowbell, low conga, cabasa, tambourine)')
        ev = [[] for _ in bars]
        for b, strokes in inst['bars'].items():         # by the bars read, without the rests put in
            if not 0 <= int(b) < len(number):
                sys.exit(f'{inst["name"]} has strokes in bar {int(b) + 1} as read, and the score has {len(number)}: they would be in no file. Run percussion.py again')
            if not bars[number[int(b)] - 1].get('put_in'):
                for on, du, place in strokes:
                    key = gm.drum(said_key, place) if said_key else gm.drum(inst['name'], place)
                    ev[number[int(b)] - 1].append(dict(onset=F(on), dur=F(du), fermata=False, notes=[(-(key or 38), False)]))
        notes, _, _ = flatten(bars, order, ev)
        if notes:
            perc[inst['name']] = notes
    return perc


def played_beside(accomp, bars, order):
    """the staves that are not sung and hold a note -> {name: the notes, as played}"""
    notes = {name: flatten(bars, order, ev)[0] for name, ev in accomp.items()}
    return {name: x for name, x in notes.items() if x}


def files_to_come(work, fused, voices, answers, unpitched=None):
    """the files of the piece as it is read now, before any is written -> dict(lines={voice: the names of its lines, none where it does not
    divide}, percussion=[...], beside=[the staves not sung], groups=[...], heard=dict(bars, played, files=what sounds in each bar of each file made from the staves themselves, held: heard.of_files)); None where the files could not be made (main says why).
    fused: with the bars of rest put in, without the grace notes that the local model adopts later"""
    p = os.path.join(work, 'percussion.json')
    said = playing_order.said_order(answers.get('order'), fused['systems'])[0]; unpitched = unpitched or answers.get('unpitched')
    try:
        bars, per, _, accomp = build(fused, voices, None, said); no_pitch(per, unpitched, len(bars)); order = playing_order.bar_order(bars, said)
        off = playing_order.resting(order, said, list(per))[0]; parts = {v: sung(bars, order, ev, off.get(v, ()))[0] for v, ev in per.items()}
        tracks, voice_of, _ = tracks_of(parts, per, bars, order, sections(list(parts), together(voices))[0], True, off, lines_read(fused, voices, said, unpitched))
        perc = strokes_of(json.load(open(p))['instruments'] if os.path.exists(p) else [], fused, bars, order, answers.get('timbres') or {})
    except SystemExit:
        return None
    beside = played_beside(accomp, bars, order)
    sounds, held = heard.of_files({**{v: tracks[v] for v in parts}, **beside, **perc}, bars, order, tick, ticks)
    return dict(heard=dict(bars=len(bars), played=len(order), files=sounds, held=held),
                lines={v: [x for x, of in voice_of.items() if of == v] for v in parts}, percussion=list(perc), beside=list(beside),
                groups=[f'group_{g}' for g, vs in (answers.get('groups') or {}).items() if any(v in parts for v in vs)])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('--out'); ap.add_argument('--tempo', type=float)
    ap.add_argument('--program', default='0', help='General MIDI timbre of all voices, number or name (0 piano, 52 choir aahs)')
    ap.add_argument('--programs', help='timbre of single voices, groups or accompaniment staves: T2=cello,S=52,piano=organ')
    ap.add_argument('--no-audio', action='store_true'); ap.add_argument('--soundfont')
    ap.add_argument('--no-divisi', action='store_true', help='no files for the two halves of a voice that divides on its staff')
    ap.add_argument('--unpitched', help='voices without pitch, with written bars if not the whole piece: T2,B2:1-8')
    a = ap.parse_args()
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    fused = BAR.fusion(work); voices = json.load(open(os.path.join(work, 'voices.json')))
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.job)), 'out')
    import gm, questions
    answers = questions.answers_in_force(a.job, work)        # what the user answered (pipeline/questions.py, answer.py)
    playing_order.with_rests(fused, answers)
    said_order, order_notes = playing_order.said_order(answers.get('order'), fused['systems'])
    bars, per_voice, marks, accomp = build(fused, voices, a.tempo, said_order)
    order_cut = []
    order = playing_order.bar_order(bars, said_order, order_cut)
    off, off_notes = playing_order.resting(order, said_order, list(per_voice))      # sung only some of the times the bars are played
    a.unpitched = a.unpitched or answers.get('unpitched')
    # timbres: piano unless said otherwise; a group's timbre goes to its voices, a voice's own setting wins
    prog = {'': gm.program(a.program)}
    pp = os.path.join(work, 'percussion.json')
    percussion = json.load(open(pp))['instruments'] if os.path.exists(pp) else []
    wished = {**(answers.get('timbres') or {}), **gm.programs(a.programs)}      # a percussion staff's is a drum, below
    said = {k: gm.program(v) for k, v in wished.items() if k not in {i['name'] for i in percussion}}
    for g, vs in (answers.get('groups') or {}).items():
        prog.update({v: said[g] for v in vs if g in said})
    prog.update(said)
    no_pitch(per_voice, a.unpitched, len(bars))
    profile, base, tempo_source = tempo_profile(bars, marks, a.tempo)
    parts, total, ferms, whole = {}, F(0), [], []
    for v, bar_events in per_voice.items():
        notes, ferm, total = sung(bars, order, bar_events, off.get(v, ()))
        parts[v] = notes; ferms += ferm
    t = F(0)
    for i in order:
        ferms += [(t + on, t + on + du) for on, du in bars[i]['ferm']]; whole += [(t + on, t + on + du) for on, du in bars[i].get('ferm_said') or []]; t += bars[i]['L']
    # tempo map on the played timeline: the written tempo of every bar, fermatas slowed
    tmap = {}
    t = F(0)
    for i in order:
        for at, bpm in profile[i]:
            tmap[t + at] = bpm
        t += bars[i]['L']
    # the time signature of every played bar, written where it changes: a notation program opening the MIDI file then
    # bars it as the score does (without any, it assumes 4/4 throughout)
    metre, keys = [], []
    t = F(0); now = None
    for i in order:
        if bars[i]['metre'] and bars[i]['metre'] != now:
            now = bars[i]['metre']; metre.append((t, now))
        t += bars[i]['L']
    t = F(0); now = None                   # and the key signature, the score's own: C where it has none
    for i in order:
        k = bars[i].get('key') or 0
        if k != now:
            now = k; keys.append((t, k))
        t += bars[i]['L']
    tempo_map = held(tmap, ferms, pauses(bars, order, per_voice), whole)
    numbered, section_of = sections(list(parts), together(voices))
    tracks, voice_of, leaves = tracks_of(parts, per_voice, bars, order, numbered, not a.no_divisi, off, lines_read(fused, voices, said_order, a.unpitched, not a.no_divisi))
    mark_left_out(bars, order, parts, voice_of, leaves, per_voice)
    files = []
    names = list(parts)
    # the whole score once: a section's track already holds what its parts sing
    # The file of all voices holds one track for every single line: a divided voice as its lines, a section as its
    # numbered parts. A track then never holds two notes at a time, and what a voice sings undivided stands in
    # each of its lines (a notation program shows a track of chords on two staves, split by pitch, where the lower
    # staff looks like a lower part that rests whenever the voice sings in unison).
    # ...and a voice that is not divided but holds two notes somewhere (a chord one engine read once) is in this file
    # by one line (voice_lines): a track here never sounds two notes. The voice's own file keeps both, and the report lists them.
    write_midi(os.path.join(out, 'midi', 'all.mid'), [(x, n, 90) for x, n in leaves], tempo_map, total, metre, keys, prog)
    # The sound is made from one track for every voice, as before: with a track for every line, what a divided voice
    # sings in unison would sound twice, louder than where it divides.
    mixes = {'all': [(v, parts[v], 90) for v in names if v not in section_of]}
    shared = len(leaves) > 15               # more tracks than channels: some share one, and its timbre
    files.append('all')
    for v, notes in tracks.items():
        write_midi(os.path.join(out, 'midi', f'{v}.mid'), [(v, notes, 96)], tempo_map, total, metre, keys, prog); files.append(v)
        own = voice_of.get(v, v)
        kin = {own, section_of.get(own)} | set(numbered.get(own, ()))
        # the others, softly: not the voice's own section or parts, whose notes it already has; of another section
        # with parts, the section and not its parts
        others = [(o, parts[o], 45) for o in names if o not in kin and (o not in section_of or section_of[o] == section_of.get(own))]
        write_midi(os.path.join(out, 'midi', f'{v}_guide.mid'), [(v, notes, 110)] + others, tempo_map, total, metre, keys, prog)
        files.append(f'{v}_guide')
    # percussion staves (pipeline/percussion.py): each its own file, sounding as the drum its name stands for
    perc = strokes_of(percussion, fused, bars, order, wished)
    acc = played_beside(accomp, bars, order)
    for name, notes in perc.items():
        write_midi(os.path.join(out, 'midi', f'{name}.mid'), [(name, notes, 100)], tempo_map, total, metre, keys, prog); files.append(name)
    if perc:
        write_midi(os.path.join(out, 'midi', 'all_with_percussion.mid'),
                   [(v, parts[v], 90) for v in names] + [(n, x, 80) for n, x in perc.items()], tempo_map, total, metre, keys, prog)
        files.append('all_with_percussion')
        for v, notes in tracks.items():      # each voice against the percussion: the beat to sing to
            write_midi(os.path.join(out, 'midi', f'{v}_with_percussion.mid'),
                       [(v, notes, 105)] + [(n, x, 75) for n, x in perc.items()], tempo_map, total, metre, keys, prog)
            files.append(f'{v}_with_percussion')
    for name, notes in acc.items():
        write_midi(os.path.join(out, 'midi', f'{name}.mid'), [(name, notes, 90)], tempo_map, total, metre, keys, {**prog, '': 0}); files.append(name)
    if acc:
        write_midi(os.path.join(out, 'midi', 'all_with_accompaniment.mid'),
                   [(x, n, 95) for x, n in leaves] + [(n, x, 70) for n, x in acc.items()], tempo_map, total, metre, keys,
                   {**{n: 0 for n in acc}, **prog})
        files.append('all_with_accompaniment')
        mixes['all_with_accompaniment'] = [(v, parts[v], 95) for v in names] + [(n, x, 70) for n, x in acc.items()]
    # the same voices as a score for a notation program: note names, clefs, key and time signatures (notation.py)
    import notation
    notation.write(os.path.join(out, 'score.musicxml'), os.path.basename(os.path.dirname(os.path.abspath(out))) or 'score',
                [v for v in names if v not in numbered], bars, per_voice, fused, voices, tempo_map[0][1] if tempo_map else None,
                jumps=said_order['jumps'])
    # groups the user named (answers.json "groups": {"choir 1": ["A1", "T1", "B1"], ...}): one mix of each
    for g, vs in (answers.get('groups') or {}).items():
        vs = [v for v in vs if v in parts]
        if vs:
            write_midi(os.path.join(out, 'midi', f'group_{g}.mid'), [(v, parts[v], 90) for v in vs], tempo_map, total, metre, keys, prog)
            files.append(f'group_{g}')
    # files of an earlier run that this one does not write (a group of an earlier answer, a staff read under another name)
    for old in glob.glob(os.path.join(out, 'midi', '*.mid')) + glob.glob(os.path.join(out, 'audio', '*.mp3')):
        if os.path.splitext(os.path.basename(old))[0] not in files:
            os.remove(old)
    rendered = 0
    sf = find_soundfont(a.soundfont)
    # audio asked for and not made is said, never skipped in silence: what it lacks, or which files failed. The run
    # goes on (the MIDI, MusicXML and review list are of use without it); the exit code NO_AUDIO tells the caller
    lacks = [] if a.no_audio else [t for t in ('fluidsynth', 'ffmpeg') if not shutil.which(t)] + ([] if sf else ['a sound font'])
    failed = []
    if not a.no_audio and not lacks:
        for f in files:
            src = os.path.join(out, 'midi', f + '.mid')
            if f in mixes:
                src = os.path.join(out, 'audio', f + '.sound.mid')
                write_midi(src, mixes[f], tempo_map, total, metre, keys, {**{n: 0 for n in acc}, **prog} if f != 'all' else prog)
            why = render(src, os.path.join(out, 'audio', f + '.mp3'), sf)
            if why:
                failed.append(dict(file=f, why=why))
            else:
                rendered += 1
            if f in mixes:
                os.remove(src)
    by_page = {p: [s for s in fused['systems'] if s['page'] == p] for p in sorted({s['page'] for s in fused['systems']})}
    rep = dict(tracks_share_a_channel=shared, bars=len(bars), bars_played=len(order), repeats=[i for i, b in enumerate(bars) if b['repeat_end']],
               first_endings=[i for i, b in enumerate(bars) if b['ending'] == 1],
               tempo=base, tempo_source=tempo_source, opening_tempo_assumed=tempo_source.startswith('default'), tempo_unit_unsure=unsure_units(bars, marks, a.tempo), tempo_marks={str(k): [e.get('printed', e['kind']) for e in v] for k, v in marks.items()},
               fermatas=len(pauses(bars, order, per_voice)), voices={v: len(n) for v, n in tracks.items()},
               timbres={v: gm.NAMES[prog.get(v, prog[''])] for v in names},
               accompaniment={n: len(x) for n, x in acc.items()}, percussion={n: len(x) for n, x in perc.items()}, midi_files=len(files),
               audio_files=rendered, audio=dict(asked=not a.no_audio, made=rendered, of=0 if a.no_audio else len(files), lacks=lacks, failed=failed),
               engines_missing=[dict(page=p, **m) for p, ss in by_page.items() for m in readings.engines_missing(work, p, ss)],
               bars_read={str(p): readings.bars_read(ss) for p, ss in by_page.items()},
               soundfont=sf, minutes=round(sum(float(min(t1, total) - t0) / bpm for (t0, bpm), (t1, _) in
                                 zip(tempo_map, tempo_map[1:] + [(total, 0)]) if t0 < total), 2))
    # Every voice file that is not a section's or a divided voice's whole is one line of melody. Where one still holds
    # two notes at a time (a chord one engine alone read, taken for a stray note), the place is listed.
    rep['two_notes_in_one_line'] = [dict(voice=v, **x) for v in parts if v not in numbered and v not in voice_of.values()
                                    for x in written_at(overlaps(parts[v]), bars, order)]
    for x in rep['two_notes_in_one_line']:
        print(f'CHECK bar {x["bar"]} (page {x["page"]}{playing_order.nth_time(x)}): {x["voice"]} holds two notes at once', file=sys.stderr)
    omitted = in_no_line(bars, order, parts, voice_of, leaves, late_notes(bars, order, per_voice, off), numbered, answered_bars(bars, per_voice), per_voice)
    if omitted:
        rep['notes_in_no_line'] = omitted
        for x in omitted:
            print(f'CHECK bar {x["bar"]} (page {x["page"]}): {x["voice"]} {"has a note tied to one that does not follow on" if x.get("tied") else "has more notes at once than lines"}; {x["note"]} on beat {F(x["onset"]) + 1} is in the file of the voice only', file=sys.stderr)
    rep['systems_joined_by_hand'] = [dict(page=x['page'], system=x['system'] + 1, of=x['joined_by_hand']) for x in fused['systems'] if x.get('joined_by_hand')]
    # the playing order, where the user set it or the pages print words about it: how it is played, what is not followed
    left = playing_order.unanswered(voices.get('directions'), answers.get('order'))
    left += [d for d, *_ in playing_order.only_open(voices.get('directions'), fused['systems'], voices, questions.repeats_read(fused['systems']), answers.get('order'))]
    left += playing_order.verses_repeated(voices.get('directions'), fused['systems'], voices, questions.repeats_read(fused['systems']), answers.get('order'))
    left += playing_order.verses_open(voices.get('directions'), fused['systems'], voices, questions.repeats_read(fused['systems']), answers.get('order'))
    left += free_repeats.open_(voices.get('directions'), fused['systems'], questions.repeats_read(fused['systems']), answers.get('order'))[0]
    if left or any(said_order.values()) or order_notes or order_cut:
        rep['playing_order'] = dict(bars=playing_order.spans(order), not_applied=order_notes + playing_order.endings_not_done(bars, said_order) + playing_order.not_done(order, said_order) + leave_out.not_done(bars, said_order) + off_notes,
                                    **({'left_out': [dict(first=a + 1, last=b + 1) for a, b in leave_out.runs(i for i, x in enumerate(bars) if x.get('left_out'))]} if any(x.get('left_out') for x in bars) else {}),
                                    **({'only': [dict(voices=x['voices'], first=x['from'] + 1, last=x['to'] + 1, times=playing_order.said_times(x['times'])) for x in said_order['only']]} if said_order['only'] else {}),
                                    repeats_after_a_jump=sorted({'taken' if j['repeats'] else 'not taken (the convention)' for j in said_order['jumps']}),
                                    printed_not_followed=[dict(page=d['page'], text=d['text']) for d in left],
                                    **({'stopped_at': dict(bar=order_cut[0] + 1, page=bars[order_cut[0]]['page'])} if order_cut else {}))
    longer = playing_order.longer_endings(bars, said_order)     # with `taken`: played from there (the record of that decision)
    if longer:
        rep['first_endings_unsure'] = [dict(bar=x['first'] + 1, last=x['last'] + 1, others=[k + 1 for k in x['others']], page=bars[x['others'][0]]['page'],
                                            **({'taken': x['taken'] + 1} if 'taken' in x else {}), why=playing_order.said_longer(x)) for x in longer]
        for x in rep['first_endings_unsure']:
            print(f'CHECK bar {x["bar"]} (page {x["page"]}): {x["why"]}', file=sys.stderr)
    open_ = grace_places.unconfirmed(fused, voices.get('systems'), BAR.state(work))
    if open_:       # grace notes of homr without an answer of the model
        no = playing_order.numbers(fused['systems'])
        rep['grace_notes_unconfirmed'] = dict(open_, places=[dict(page=x['page'], system=fused['systems'][x['system']]['system'] + 1, staff=x['staff'] + 1,
                                                                  bar=no[x['system']][x['col']], stands=x['stands']) for x in open_['places']])
        print(f'CHECK {len(open_["places"])} grace notes nobody confirmed ({open_["why"]})', file=sys.stderr)
    noted = [dict(bar=i + 1, page=b['page'], **{k: str(v) if k == 'onset' else v for k, v in x.items()}) for i, b in enumerate(bars) for x in b.get('between') or []]
    if noted:       # every such note and what decided whose it is; only those both voices got are listed for a person
        rep['notes_between'] = noted
        rep['notes_between_listed'] = [dict(page=x['page'], system=x['system'] + 1, bar=x['first'] + 1, stem=x['stem'], both=x['both'], why=x['why']) for x in between_listed(bars)]
        for x in rep['notes_between_listed']:
            print(f'CHECK bar {x["bar"]} (page {x["page"]}): {x["why"]}', file=sys.stderr)
    silent = sorted((dict(bar=i + 1, page=b['page'], system=b['system'] + 1, staff=x['staff'] + 1, voice=x['voice'], onset=str(x['onset']), note=x['name'], whole=x['whole'])
              for i, b in enumerate(bars) for x in b.get('beside_rest') or []), key=lambda x: (x['page'], x['system'], x['staff'], x['voice'], x['bar'], F(x['onset'])))
    if silent:      # notes a voice of a shared staff does not get because it has a rest there
        rep['notes_beside_a_rest'] = silent
        rep['notes_beside_a_rest_listed'] = beside_listed(silent)
    if order_cut:
        print(f'CHECK bar {order_cut[0] + 1} (page {bars[order_cut[0]]["page"]}): the playing order goes round in a circle and was stopped there', file=sys.stderr)
    missing = playing_order.rests_open(voices, fused['systems'], answers.get('rests'))
    if missing:     # signs for several bars of rest nobody gave a number for: those bars are not in the files
        rep['rests_missing'] = [dict(page=fused['systems'][si]['page'], system=fused['systems'][si]['system'] + 1, side=r['side'], signs=r['signs'],
                                     bar=playing_order.numbers(fused['systems'])[si][r['col']]) for si, r in missing]
    put = [i for i, b in enumerate(bars) if b.get('put_in')]
    if put:         # the bars of rest the user put in, a run of them in one line
        runs = [[i for _, i in g] for _, g in itertools.groupby(enumerate(put), key=lambda x: x[1] - x[0])]
        after = lambda r: bars[r[-1] + 1]['metre'] if r[-1] + 1 < len(bars) else None
        rep['rests_put_in'] = [dict(first=r[0] + 1, last=r[-1] + 1, bars=len(r), page=bars[r[0]]['page'], length=str(bars[r[0]]['L']),
                                    then='/'.join(map(str, after(r))) if after(r) and after(r) != bars[r[0]]['metre'] else None) for r in runs]
    both = [dict(bar=i + 1, page=b['page'], beat=str(x['onset'] + 1), voices=x['voices'], op=x['op']) for i, b in enumerate(bars) for x in b.get('by_hand_all') or ()]
    if both:
        rep['notes_by_hand_of_all'] = both
    rep['notes_by_hand'] = [dict(bar=i + 1, page=b['page'], voices=b['by_hand']) for i, b in enumerate(bars) if b.get('by_hand')]
    rep['bar_lengths_to_check'] = sorted(odd_lengths(bars, per_voice) + doubtful_lengths(fused) + cut_short(fused['systems']), key=lambda x: x['bar'])
    for x in rep['bar_lengths_to_check']:
        print(f'CHECK bar {x["bar"]} (page {x["page"]}): {x["why"]}', file=sys.stderr)
    dump_atomic(rep, os.path.join(out, 'export_report.json'), indent=1)
    print(json.dumps(rep))
    if lacks or failed:
        print(f'AUDIO NOT MADE: {audio_said(rep["audio"])}', file=sys.stderr)
        sys.exit(NO_AUDIO)


if __name__ == '__main__':
    main()
