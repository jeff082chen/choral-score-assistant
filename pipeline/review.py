#!/usr/bin/env python3
"""List every bar whose reading the pipeline could not settle with good evidence, for review by a person or by an
outside model. Deterministic: it decides nothing, it only reports what the fusion already recorded.

usage: review.py JOB_DIR [--include single] [--pages DIR]

Written to JOB_DIR/out/review/: review.json (machine-readable), review.html (the same for a person, opens offline)
and images/<id>.png. Each item carries where the bar is (page, system, staff, part, bar number), why it is listed,
the reading that was kept, the reading of each engine, and the image of the bar, so that the reviewer never has to
trust the pipeline's word. Nothing in the practice material is changed by this step.

Reasons, strongest first:
  missing          no engine read the bar: the bar is empty in the output
  single-invalid   one engine read it and the reading does not fill the bar
  prior            the engines differ, no rule decided, the default engine (homr) was taken
  vote             the engines differ, a third engine decided
  cut-short        the length of the bar chose the shorter of two readings, and the longer one holds all its notes and
                   goes on after its end (corrections.left_out): notes may be missing from the output
  past-end         a note of a voice ends after the end of the bar (export.past_end): the length of the bar and the notes
                   kept do not go together. A bar listed for another reason keeps that reason and is told this as well
  not-filled       the engines agree or a rule decided, and what was kept does not end where the bar ends (not_filled), the first
                   and the last bar of the piece aside. On an instrument of two staves a line may go over to the other
                   staff: where the other staff fills the bar exactly the item says so and comes after the others
  drum-rest        a staff with a percussion clef, a bar only one engine read, and that one as silent
  reading-gap      the length of the bar chose the reading taken, and inside it there is a time no note and no rest of any
                   voice covers (reading_gap). Not listed where length-other names the whole bar. On an instrument of two
                   staves, where the other staff sounds there, the item says so and comes after the others
  other-reading    the page was fused twice, the other fusion could not settle the bar and had taken other notes in it
                   (corrections.other_reading); not listed where length-other names the whole bar
  read-again       notes ended after the end of the bar; homr read the system once more, alone, and the lengths of the same notes are taken
                   from there, as they fill the bar (reread.py). What else is said of the bar is told as well
  ending-longer    another bracket numbered 1 was read inside a repeat, before the bar its first ending is taken to begin at
                   (playing_order.longer_endings): one item for the bar of that bracket, all staves (unit "bar"). Where
                   it is the only other one the ending is played from it
  note-between     a staff shared by several voices has more notes at once than voices: which of the ones between went to one voice by
                   their stem, and which to both (export.between_listed). One item for a staff of a system
  clef-changed     a bass or C clef was read on this staff and a treble clef is taken, as on the other staves of its voices (rules:
                   clef-other-systems). One item for the staff, at its first bar with notes
  length-other     the page was read twice by Audiveris, and the two fusions take the bar to be of different lengths: one item
                   for the bar, not one for each of its staves (unit "bar")
  single           only one engine read the bar (listed with --include single)
  grace            a grace note stands on the word of homr and the local model (the bar itself may be settled)
  copied           the bar repeats the bar before by its sign, and that bar is listed: the copy is as unsure (which bar it plays is said)
  percussion       a one-line percussion staff (work/percussion.json): a bar whose strokes do not fill it, a bar where
                   nothing was read, or a whole staff not read as it stands (given to no system, lying inside a
                   five-line staff, or next to another one-line staff); the last also as a note on the system
Bars decided by agreement or by a length or doubling rule are not listed, but for cut-short, past-end,
not-filled, reading-gap and length-other; of the bars one engine read, only those under single-invalid and drum-rest.
"""
import argparse, collections, html, json, os
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
from bar_text import text
from page_image import crop_of
from jsonio import dump_atomic  # noqa: E402
import bars as BAR  # noqa: E402
import export, playing_order, questions, readings, rules  # noqa: E402
from corrections import left_out, other_reading, played, said_left_out  # noqa: E402

WHY = {'missing': 'no engine read this bar; it is empty in the output',
       'single-invalid': 'only one engine read this bar and its reading does not fill the bar',
       'prior': 'the two engines differ and no rule decided; the default engine was kept',
       'vote': 'the two engines differ; a third engine decided',
       'cut-short': 'the shorter of two readings was taken',      # and what the other holds: corrections.said_left_out
       'past-end': 'notes of a voice end after the end of the bar',      # and which notes, in main
       'not-filled': 'the notes and rests kept do not fill the bar exactly',      # and by how much: main
       'drum-rest': 'only one engine read this bar of a percussion staff, and read no note in it: strokes or a repeat sign may be printed there',
       'other-reading': 'another reading of the page left this bar in doubt, with other notes than those kept',
       'read-again': 'the notes ended after the end of the bar; the system was read once more, alone, and the same notes were read there with lengths that fill the bar: these are taken',
       'length-other': 'two readings of the page take this bar to be of different lengths',      # and which: length_items
       'ending-longer': 'the first ending of a repeat is played from this bar, or may begin at it',      # which of the two: ending_items
       'note-between': 'notes stand between the voices of one staff',      # and which: between_items
       'clef-changed': 'the clef of this staff was read otherwise and is taken for a treble clef',      # and why: clef_items
       'single': 'only one engine read this bar',
       'grace': 'a grace note that homr alone read and the local model saw in the picture (grace_check.grace_notes)',
       'hand': 'notes of this bar were written by hand in an answer: they are the user\'s, not read from the page',
       'unseen': 'the local model was to look at this place but no picture of it could be cut from the page; the rules\' choice stands',
       'copied': 'this bar holds the sign \'repeat the bar before\' and plays a bar that is itself listed for review',
       'reading-gap': 'the reading taken ends with the bar but has a gap in it that no note and no rest fills',      # and where: main. After the reasons bars of voices have: nearly all are accompaniment
       'percussion': 'a one-line percussion staff (percussion.py) that was not read as it stands: see why'}
ORDER = list(WHY)


def percussion_items(work, fused):
    """what percussion.py could not read as it stands -> (review items, notes on whole systems); bars counted from 1
    as the review counts them (the index of percussion.json plus one)"""
    path = os.path.join(work, 'percussion.json')
    if not os.path.exists(path):
        return [], []
    pj = json.load(open(path))
    systems = fused['systems']
    items, notes = [], []
    number = [n for row in playing_order.numbers(systems) for n in row]       # percussion.json counts the bars read

    def item(iid, page, system, part, bar, why):
        return dict(id=iid, page=page, system=system, staff=None, bar_in_system=None, bar=bar, role='percussion', part=part,
                    reason='percussion', why=why, verdict=None, correction=None)
    for u in pj.get('unsolved') or []:
        items.append(item(f'perc.p{u["page"]}.b{u["bar"] + 1}', u['page'], systems[u['system']]['system'] + 1, u['staff'], number[u['bar']],
                          'the strokes read do not fill the bar: ' + u['note']))
    empty = collections.defaultdict(list)     # one item for a staff of a system, its empty bars named
    for u in pj.get('empty_bars') or []:
        empty[(u['system'], u['page'], u['staff'])].append(number[u['bar']])
    for (si, page, staff), bars in empty.items():
        system = systems[si]['system'] + 1
        why = (f'nothing was read in bar{"s" if len(bars) > 1 else ""} {", ".join(map(str, bars))} of this staff, not even a rest: '
               'silent in the output')
        items.append(item(f'perc.p{page}.s{system}.{staff}.empty', page, system, staff, bars[0], why))
        notes.append(dict(page=page, system=system, note=f'one-line staff {staff}: {why}'))
    for u in pj.get('unsure_lines') or []:
        system = None if u['near'] is None else u['near'] + 1
        n = u.get('printed_lines')
        kind = f'{n} lines close together' if n else 'a line read as a one-line staff'
        why = (f'{kind} at y {u["y"]} ({u["strokes"]} strokes, {u["rests"]} rests found on it): ' + '; '.join(u['why']))
        items.append(item(f'perc.p{u["page"]}.y{u["y"]}', u['page'], system, f'{n} lines' if n else 'one-line staff', None, why))
        notes.append(dict(page=u['page'], system=system, note=why))
    return items, notes


def length_items(fused):
    """the bars two readings of a page take to be of different lengths (fuse.merge, length_other): one item for a bar,
    whatever its staves -> [(item, system, column)]"""
    out = []
    for s, no in zip(fused['systems'], playing_order.numbers(fused['systems'])) if rules.on('length-other') else []:
        for c, other in enumerate(s.get('length_other') or []):
            if other is not None:
                L = F(s['lengths'][c])
                out.append((dict(id=f'p{s["page"]}.s{s["system"]}.b{c}', page=s['page'], system=s['system'] + 1, staff=None, bar_in_system=c + 1,
                                 bar=no[c], unit='bar', role=None, part=None, reason='length-other',
                                 why=f'{WHY["length-other"]}: {L} quarter notes was taken, the other reading gives {F(other)}',
                                 length=str(L), length_other=str(F(other)), verdict=None, correction=None), s, c))
    return out


def ending_items(fused, bars, said):
    """the brackets that may be the beginning of a first ending taken to be shorter (playing_order.longer_endings), one item for
    each repeat, at the bracket nearest to the bar taken -> [(item, system, column)]"""
    at = {no - 1: (s, c) for s, row in zip(fused['systems'], playing_order.numbers(fused['systems'])) for c, no in enumerate(row)}
    out = []
    for x in playing_order.longer_endings(bars, said):
        s, c = at[x['others'][0]]
        out.append((dict(id=f'ending.p{s["page"]}.s{s["system"]}.b{c}', page=s['page'], system=s['system'] + 1, staff=None, bar_in_system=c + 1,
                         bar=x['others'][0] + 1, unit='bar', role=None, part=None, reason='ending-longer',
                         why=f'{WHY["ending-longer"]}: {playing_order.said_longer(x)}', verdict=None, correction=None), s, c))
    return out


def between_items(fused, bars):
    """the notes between the voices of a shared staff (export.between_listed), one item for a staff of a system
    -> [(item, system, column, staff)]"""
    at = {no - 1: (s, c) for s, row in zip(fused['systems'], playing_order.numbers(fused['systems'])) for c, no in enumerate(row)}
    out = []
    for x in export.between_listed(bars):
        s, c = at[x['first']]; k = x['staff']
        out.append((dict(id=f'between.p{s["page"]}.s{s["system"]}.k{k}', page=s['page'], system=s['system'] + 1, staff=k + 1, bar_in_system=c + 1,
                         bar=x['first'] + 1, unit='bar', role='voice', part='+'.join(x['voices']), reason='note-between',
                         why=f'{WHY["note-between"]}: {x["why"]}', verdict=None, correction=None), s, c, s['staves'][k]))
    return out


def clef_items(fused, rows):
    """the staves whose clef was changed (rules: clef-other-systems), one item each -> [(item, system, column, staff)]"""
    out = []; name = {'F': 'a bass clef', 'C': 'a C clef'}
    for s, row, no in zip(fused['systems'], rows, playing_order.numbers(fused['systems'])):
        for k, st in enumerate(s['staves']):
            if st.get('clef_read'):
                c = next((c for c, b in enumerate(st['bars']) if any(not e['rest'] for e in BAR.adopted(b) or [])), 0)
                lower = ', sounding an octave lower' if st.get('shift') == -1 else ''
                out.append((dict(id=f'clef.p{s["page"]}.s{s["system"]}.k{k}', page=s['page'], system=s['system'] + 1, staff=k + 1, bar_in_system=c + 1, bar=no[c], unit='bar', role='voice',
                                 part='/'.join(row['staves'][k]['voices']) or None, reason='clef-changed', verdict=None, correction=None,
                                 why=f'{WHY["clef-changed"]}{lower}: {name[st["clef_read"][0]]} was read, but the other staves of this voice have a treble clef and its notes were read as in one. It holds for the whole staff of this system'),
                            s, c, st))
    return out


OTHER_STAFF = 'this staff does not fill the bar and the other staff of the same instrument does: the notes may go over to that staff'


def other_staff(k, roles):
    """the other staff of the two-staff instrument staff k belongs to, as a list; empty for a staff that has none"""
    keys = [j for j, r in enumerate(roles) if r == 'keyboard']
    return [j for j in keys[keys.index(k) // 2 * 2:][:2] if j != k] if k in keys else []


def not_filled(s, c, k, roles):
    """what staff k of system s keeps of bar c does not end where the bar ends -> dict(ends: the beats it lasts, length,
    other_staff_fills: it is too short, and the other staff of its two-staff instrument ends with the bar); None where
    it does, where it holds no note, where the engines differ and nothing decided (listed for that), and in a bar a
    sign repeats. roles: what each staff of the system is (voices.json)"""
    b = s['staves'][k]['bars'][c]; L = F(s['lengths'][c])
    if not rules.on('not-filled') or not (b.get('status') == 'agree' or str(b.get('status')).startswith('rule-')):
        return None
    ends = lambda j: max([F(e['onset']) + F(e['dur']) for e in BAR.adopted(s['staves'][j]['bars'][c]) or []] or [F(0)])
    if not any(not e['rest'] for e in BAR.adopted(b) or []) or ends(k) == L:
        return None
    return dict(ends=str(ends(k)), length=str(L), other_staff_fills=ends(k) < L and any(ends(j) == L for j in other_staff(k, roles)))


def reading_gap(s, c, k, roles):
    """the times of bar c that nothing kept of staff k of system s covers, where the bar's length chose the reading taken and
    that reading ends with the bar -> dict(gaps: [[from, to]] in quarter notes from the start of the bar, other_staff_sounds:
    the other staff of its two-staff instrument has a note in every one of them); None anywhere else.
    All voices of the staff count together: a time is a gap when no note and no rest of any voice covers it, as the voice
    numbers are each engine's own and a second voice may leave its rests out. The notes of a chord begin and end together
    and count once. A gap may be at the start of the bar; at the end it is no gap but a bar not filled (not_filled)."""
    b = s['staves'][k]['bars'][c]; L = F(s['lengths'][c]); kept = BAR.adopted(b) or []
    if not rules.on('reading-gap') or b.get('status') != 'rule-length' or all(e['rest'] for e in kept):
        return None
    t, gaps = F(0), []
    for on, off in sorted((F(e['onset']), F(e['onset']) + F(e['dur'])) for e in kept):
        if on > t:
            gaps.append((t, on))
        t = max(t, off)
    if t != L or not gaps:
        return None
    sounds = lambda j, g: any(not e['rest'] and F(e['onset']) < g[1] and F(e['onset']) + F(e['dur']) > g[0] for e in BAR.adopted(s['staves'][j]['bars'][c]) or [])
    return dict(gaps=[[str(x), str(y)] for x, y in gaps], other_staff_sounds=any(all(sounds(j, g) for g in gaps) for j in other_staff(k, roles)))


def drum_rest(st, b):
    """a bar of a staff with a percussion clef that one engine read, as rests only"""
    return rules.on('drum-rest') and (st.get('clef') or ['?'])[0] == 'percussion' and b.get('status') == 'single' \
        and not b.get('again') and all(e['rest'] for e in BAR.adopted(b) or [])


def past_end_notes(notes):
    """the notes that end after the end of a bar (export.past_end) -> [dict(at_beat, reading)]"""
    return [dict(at_beat=f'{float(on) + 1:g}', reading=text([dict(onset=on, dur=dur, rest=False, pitches=ps, ties=[False] * len(ps))]))
            for on, dur, ps in notes]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job_dir'); ap.add_argument('--include', default=''); ap.add_argument('--pages')
    a = ap.parse_args()
    import cv2
    work = os.path.join(a.job_dir, 'work')
    fused = playing_order.with_rests(BAR.fusion(work), questions.answers_in_force(os.path.join(a.job_dir, 'job.json'), work)); vj = json.load(open(os.path.join(work, 'voices.json')))
    want = {'missing', 'single-invalid', 'prior', 'vote', 'cut-short', 'past-end', 'not-filled', 'drum-rest', 'reading-gap', 'other-reading', 'read-again'} | set(filter(None, a.include.split(',')))
    pdir = a.pages or os.path.join(work, 'pages')
    out = os.path.join(a.job_dir, 'out', 'review'); os.makedirs(os.path.join(out, 'images'), exist_ok=True)
    items, pages, bar0 = [], {}, 0
    first = {}; no = playing_order.numbers(fused['systems'])
    for si, s in enumerate(fused['systems']):
        for k, st in enumerate(s['staves']):
            first[id(st)] = no[si]
        bar0 += s['ncol']
    bar0_end = bar0

    over = {}         # (staff, bar) -> its notes that end after the end of the bar, as the export plays them
    said = playing_order.said_order(questions.answers_in_force(os.path.join(a.job_dir, 'job.json'), work).get('order'), fused['systems'])[0]
    gbars, per_voice, _, _ = export.build(fused, vj, None, said)
    order = playing_order.bar_order(gbars, said)
    off = playing_order.resting(order, said, list(per_voice))[0]
    parts = {v: export.sung(gbars, order, by, off.get(v, ()))[0] for v, by in per_voice.items()}
    export.mark_left_out(gbars, order, parts, *export.tracks_of(parts, per_voice, gbars, order, export.sections(list(parts), export.together(vj))[0], off=off, count=export.lines_read(fused, vj, said))[1:], per_voice)
    if rules.on('past-end'):
        at = {no[si][c] - 1: (s, c) for si, s in enumerate(fused['systems']) for c in range(s['ncol'])}
        over = {(id(at[i][0]['staves'][k]), at[i][1]): (notes, gbars[i]['L'])
                for i, by in export.past_end(gbars, per_voice).items() for k, (_, notes) in by.items()}

    unfilled, n = {}, 0         # (staff, bar) -> what not_filled says of it
    for si, s in enumerate(fused['systems']):
        for c in range(s['ncol']):
            for k, st in enumerate(s['staves']) if 0 < n + c < bar0_end - 1 else []:
                x = not_filled(s, c, k, [r['role'] for r in vj['systems'][si]['staves']])
                if x:
                    unfilled[id(st), c] = x
        n += s['ncol']
    whole_bar = {(id(st), c) for _, s, c in length_items(fused) for st in s['staves']}
    gaps = {(id(st), c): x for si, s in enumerate(fused['systems']) for k, st in enumerate(s['staves']) for c in range(s['ncol'])
            if (id(st), c) not in whole_bar for x in [reading_gap(s, c, k, [r['role'] for r in vj['systems'][si]['staves']])] if x}

    def picture(it, s, c, staves):
        """the image of bar c over these staves of the system, cut out and named in the item"""
        if s['page'] not in pages:
            # the page as the staves were measured on it: straightened where staves.py did that
            f = next((os.path.join(d, n) for d in ([] if a.pages else [os.path.join(work, 'rect')]) + [pdir]
                      for n in (f'p-{s["page"]:03d}.png', f'p-{s["page"]:02d}.png', f'p-{s["page"]}.png')
                      if os.path.exists(os.path.join(d, n))), None)
            pages[s['page']] = cv2.imread(f, 0) if f else None
        g = pages[s['page']]
        sp = staves[0]['spacing']
        crop, _ = crop_of(g, lambda: (staves[0]['top'] - 4.5 * sp, staves[-1]['bottom'] + 4.5 * sp,
                                      s['extents'][c][0] - 3 * sp, s['extents'][c][1] + 3 * sp))
        if crop is not None:           # a bar the engines placed off the page has no picture
            kk = 1200 / max(crop.shape)
            if kk < 1:
                crop = cv2.resize(crop, None, fx=kk, fy=kk, interpolation=cv2.INTER_AREA)
            it['image'] = f'images/{it["id"]}.png'
            cv2.imwrite(os.path.join(out, it['image']), crop)

    def own_status(st, c):
        b = st['bars'][c]
        if b.get('read_again'):
            return 'read-again'
        if left_out(b):
            return 'cut-short'
        if (id(st), c) in over and b.get('status') not in want:
            return 'past-end'
        if (id(st), c) in unfilled:
            return 'not-filled'
        if drum_rest(st, b):
            return 'drum-rest'
        if (id(st), c) in gaps:
            return 'reading-gap'
        if (id(st), c) not in whole_bar and other_reading(b):
            return 'other-reading'
        return b.get('status') or ('missing' if not BAR.adopted(b) and BAR.reading(b, 'audiveris') is None and BAR.reading(b, 'homr') is None else None)
    # a bar the sign 'repeat the bar before' filled (corrections.repeat_signs) plays what it copied, and so is as unsure
    # as the bar it copied: where that bar is listed, so is the copy, saying which bar it plays. Its content is unchanged
    origin = played(fused['systems'])
    for si, s in enumerate(fused['systems']):
        for k, st in enumerate(s['staves']):
            sv = vj['systems'][si]['staves'][k]
            for c, b in enumerate(st['bars']):
                status = own_status(st, c)
                src = origin.get((id(st), c))
                copied = src and own_status(*src) in want
                if copied:
                    status = 'copied'
                hand = [x for x in sv.get('edits') or [] if x.get('col') == c]
                if status not in want and not copied:
                    if hand:
                        status = 'hand'
                    elif any(e.get('grace_mark') == 'seen' for e in BAR.adopted(b) or []):
                        status = 'grace'
                    elif b.get('not_arbitrated'):
                        status = 'unseen'
                    else:
                        continue
                L = F(b['L']) if b.get('L') else None
                clef = st['clef'] or ['G', 2, 0]
                iid = f'p{s["page"]}.s{s["system"]}.st{k}.b{c}'
                it = dict(id=iid, page=s['page'], system=s['system'] + 1, staff=k + 1, bar_in_system=c + 1, bar=no[si][c],
                          role=sv['role'], part='/'.join(sv['voices']) or None, reason=status, why=WHY[status],
                          clef='bass' if clef[0] == 'F' else 'treble, sounding an octave lower' if st.get('shift') == -1 else 'treble',
                          key_fifths=b.get('key', st.get('key')) or 0, time=f'{L.numerator}/{4 * L.denominator}' if L else None,
                          kept=text(BAR.adopted(b)), kept_from=b.get('source'),
                          readings={'audiveris': text(BAR.reading(b, 'audiveris')) if BAR.reading(b, 'audiveris') is not None else None,
                                    'homr': text(BAR.reading(b, 'homr')) if BAR.reading(b, 'homr') is not None else None},
                          verdict=None, correction=None)
                if status == 'cut-short':
                    it['why'] = said_left_out(b)
                    it['left_out'] = [dict(at_beat=str(F(e['onset']) + 1), reading=text([e])) for e in left_out(b)]
                if copied:
                    it['copied_from'] = dict(bar=first[id(src[0])][src[1]], reason=own_status(*src))
                    it['why'] += f' (bar {it["copied_from"]["bar"]}, listed as {own_status(*src)})'
                if (id(st), c) in over:
                    notes, length = over[id(st), c]
                    it['past_end'] = past_end_notes(notes)
                    it['why'] = ((it['why'] + '; ') if status != 'past-end' else '') + (
                        f'the bar is taken to be {length} quarter notes long, and these notes end after that: '
                        + '; '.join(f'beat {x["at_beat"]}: {x["reading"]}' for x in it['past_end']))
                if status == 'read-again' and b.get('status') in want:
                    it['why'] += '; before, ' + WHY[b['status']]
                if status == 'not-filled':
                    x = it['not_filled'] = unfilled[id(st), c]
                    it['why'] += f': they last {x["ends"]} quarter notes and the bar is taken to be {x["length"]}' + (f'. {OTHER_STAFF[0].upper()}{OTHER_STAFF[1:]}' if x['other_staff_fills'] else '')
                if status == 'reading-gap':
                    x = it['reading_gap'] = gaps[id(st), c]
                    it['why'] += ': ' + ', '.join(f'from beat {float(F(g[0]) + 1):g} to beat {float(F(g[1]) + 1):g}' for g in x['gaps']) + (
                        '. The other staff of the same instrument has notes there, so the line may go over to it' if x['other_staff_sounds'] else '')
                if status == 'other-reading':
                    x = other_reading(b)
                    it['other_reading'] = dict(reason=x['reason'], notes=text(x['taken']))
                    it['why'] += f' ({x["reason"]} there): ' + (text(x['taken']) or 'nothing read')
                if hand:        # what the user wrote: the kept reading above is the page's, before these
                    it['by_hand'] = [dict(op=x['op'], at_beat=str(F(x['onset']) + 1), notes=x.get('pitches'), length=x.get('dur'),
                                          **({k: x[k] for k in ('voice', 'of') if x.get(k)} if len(sv['voices']) > 1 else {})) for x in hand]
                seen = [e for e in BAR.adopted(b) or [] if e.get('grace_mark') == 'seen']
                if seen:        # which grace notes, before which note: the text of the reading does not show them
                    acc = {0: '', 1: '#', -1: 'b', 2: '##', -2: 'bb'}
                    name = lambda p: f'{p[0]}{acc.get(int(p[1]), "")}{p[2]}'
                    it['grace_notes'] = [dict(before=name(e['pitches'][0]), at_beat=str(F(e['onset']) + 1), grace=[name(p) for p in e['grace']])
                                         for e in seen]
                    it['why'] += '; grace notes the local model saw: ' + ', '.join(
                        f'{" ".join(x["grace"])} before {x["before"]} (beat {x["at_beat"]})' for x in it['grace_notes'])
                if b.get('not_arbitrated'):      # page_image.crop_of: why the model was not shown it
                    it['not_arbitrated'] = b['not_arbitrated']
                    if status != 'unseen':
                        it['why'] += '; the local model was not shown it: ' + b['not_arbitrated']
                picture(it, s, c, [st])
                items.append(it)
    notes = [dict(page=s['page'], system=s['system'] + 1, note=c) for s in fused['systems'] for c in (s.get('conflicts') or [])]
    notes += [dict(page=x['page'], system=x['system'] + 1, note=questions.said_aside(x)) for x in fused.get('set_aside') or []]
    for it, s, c in length_items(fused) + ending_items(fused, gbars, said):
        picture(it, s, c, s['staves']); items.append(it)
    for it, s, c, st in between_items(fused, gbars) + clef_items(fused, vj['systems']):
        picture(it, s, c, [st]); items.append(it)
    pi, pn = percussion_items(work, fused)
    items += pi; notes += pn
    of_page = {}
    for s in fused['systems']:
        of_page.setdefault(s['page'], []).append(s)
    notes += [dict(page=p, system=ss[0]['system'] + 1, note=f'the whole page: {readings.said_missing(m)}')      # said once, on its first system
              for p, ss in of_page.items() for m in readings.engines_missing(work, p, ss)]
    items.sort(key=lambda i: (ORDER.index(i['reason']), (i.get('not_filled') or {}).get('other_staff_fills', False),
                              (i.get('reading_gap') or {}).get('other_staff_sounds', False), i['bar'] or 0, i['staff'] or 0))
    total = sum(len(st['bars']) for s in fused['systems'] for st in s['staves'])
    whole = sum(i.get('unit') == 'bar' for i in items)       # counted apart: they are bars, the others bars of one staff
    dump_atomic(dict(bars_total=total, listed=len(items) - whole, whole_bars_listed=whole, system_notes=notes, items=items),
                os.path.join(out, 'review.json'), ensure_ascii=False, indent=1, default=str)
    e = html.escape
    rows = []
    for i in items:
        if i['reason'] == 'percussion':
            rows.append(f'<section><h3>percussion: page {i["page"]}, system {i["system"]}, {e(str(i["part"]))}'
                        f'{", bar " + str(i["bar"]) if i["bar"] else ""}</h3><p>{e(i["why"])}</p></section>')
            continue
        if i.get('unit') == 'bar':
            rows.append(f'<section><h3>{e(i["reason"])}: page {i["page"]}, system {i["system"]}, bar {i["bar"]} ({"staff " + str(i["staff"]) if i["staff"] else "all staves"})</h3><p>{e(i["why"])}</p>'
                        + (f'<img src="{e(i["image"])}">' if i.get('image') else '<p>(no page image)</p>') + '</section>')
            continue
        rows.append(f'<section><h3>{e(i["reason"])}: page {i["page"]}, system {i["system"]}, staff {i["staff"]}'
                    f'{" (" + e(i["part"]) + ")" if i["part"] else ""}, bar {i["bar"]}</h3><p>{e(i["why"])}</p>'
                    + (f'<img src="{e(i["image"])}">' if i.get('image') else '<p>(no page image)</p>')
                    + f'<table><tr><th>kept ({e(str(i["kept_from"]))})</th><td>{e(i["kept"])}</td></tr>'
                    + ''.join(f'<tr><th>{n}</th><td>{e(v) if v is not None else "did not read this bar"}</td></tr>' for n, v in i['readings'].items())
                    + f'</table><p class="m">{e(i["clef"])} clef, key {i["key_fifths"]:+d} fifths, bar length {e(str(i["time"]))}; pitches are sounding pitches</p></section>')
    open(os.path.join(out, 'review.html'), 'w').write(
        '<!doctype html><meta charset="utf-8"><title>Bars to review</title><style>body{font:15px/1.5 sans-serif;max-width:60em;margin:2em auto;padding:0 1em}'
        'img{max-width:100%;border:1px solid #ccc}th{text-align:left;padding-right:1em;vertical-align:top;white-space:nowrap}section{border-top:1px solid #ccc;margin-top:1.5em}.m{color:#555}</style>'
        f'<h1>Bars to review</h1><p>{len(items) - whole} of {total} staff-bars are listed{f", and {whole} whole bar{chr(115) * (whole > 1)}" if whole else ""}. The practice material uses the kept reading of each.</p>'
        + (('<h2>Notes on whole systems</h2><ul>' + ''.join(f'<li>page {n["page"]}, system {n["system"]}: {e(str(n["note"]))}</li>' for n in notes) + '</ul>') if notes else '')
        + ''.join(rows))
    import collections
    print(out, len(items), 'of', total, dict(collections.Counter(i['reason'] for i in items)), len(notes), 'system notes')


if __name__ == '__main__':
    main()
