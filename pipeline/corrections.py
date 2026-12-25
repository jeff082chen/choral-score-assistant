"""After a reading is chosen for every bar (fuse.decide): marks that cannot be right are dropped and
what the engines give in part is completed. Each rule is one function; tidy() runs those that look at one system,
the others follow a staff from system to system.

Every rule here changes the chosen reading, so every one is listed in rules.py and can be left out to measure
what it is worth (dev/ablate.py)."""
import collections, functools, os
from fractions import Fraction as F
import bars as BAR
from bar_text import text
import decisions
import playing_order
import rules
from page_image import tie_arrives, ottava_marks, fermata_marks, repeat_dots
from readings import fill_of, notes_of


def cross(staff):
    """-> per bar of a staff in one system: are its notes sounds without pitch, drawn with crosses for heads
    (cross_head)? Two such heads that are half the bar's notes or more say so; a bar with fewer notes to judge
    (a single stroke, a 'repeat the bar before' sign) goes with the bar before it. Not on the staves of a keyboard:
    its chords are heads one on another, which the image test takes for crosses now and then, and a bar so marked
    sends its page through Audiveris once more."""
    if not rules.on('cross-heads') or (staff.get('kind') == 'keyboard' and rules.on('keyboard-no-cross')):
        return [False] * len(staff['bars'])
    out = []
    for b in staff['bars']:
        k, m = b.get('heads') or (0, 0)
        out.append(k >= rules.value('cross-heads', 'heads') and k >= rules.value('cross-heads', 'share') * m
                   if m >= rules.value('cross-heads', 'notes') else bool(k == m and out and out[-1]))
    return out


def fermata_homr(system, n):
    """Where the engines agree on the notes and Audiveris's reading was taken, a fermata homr read over one of them (or over
    a rest that begins at the same moment) goes with it, and then faces the vote of the staves as any other. Only homr's:
    checked on the page, 80 of the 83 this adds are printed, while of 20 only Audiveris read and the vote dropped none is."""
    for st in system['staves']:
        for b in st['bars']:
            if b.get('status') != 'agree' or b.get('source') != 'audiveris':
                continue
            seen = {(F(e['onset']), bool(e['rest'])) for e in BAR.reading(b, 'homr') or [] if e.get('fermata')}
            for i, e in enumerate(b.get('events') or []):
                if not e.get('fermata') and (F(e['onset']), bool(e['rest'])) in seen:
                    b['events'][i] = dict(e, fermata=True); n['fermata from homr'] += 1


def fermata_vote(system, n):
    """A fermata stops every part, so it stands on every staff, over notes and rests alike: one that fewer than half
    of them show is an accent, a tenuto dash or a dynamic the engine took for one (the same vote of the staves as
    for bar length and key). A fermata found in the image by its shape (fermatas) stands: 'seen'."""
    for c in range(system['ncol']):
        read = [st for st in system['staves'] if st['bars'][c].get('events')]
        have = [st for st in read if any(e.get('fermata') for e in st['bars'][c]['events'])]
        if have and len(have) < rules.value('fermata-vote', 'share') * len(read):
            for st in have:
                b = st['bars'][c]
                if not any(e.get('fermata') == 'seen' for e in b['events']):
                    b['events'] = [dict(e, fermata=False) for e in b['events']]; n['fermata dropped'] += 1


def grace_both(system, n):
    """A grace note stands where both engines read one before the same note: each of them takes other small signs
    for grace notes (homr whole passages of cross noteheads, Audiveris a clef inside the bar). One the local model
    saw in the picture stands as well (grace_check.grace_notes)."""
    for st in system['staves']:
        for b in st['bars']:
            both = [{F(e['onset']) for e in BAR.reading(b, k) or [] if e.get('grace')} for k in ('audiveris', 'homr')]
            for i, e in enumerate(b.get('events') or []):
                if e.get('grace') and e.get('grace_mark') != 'seen' and F(e['onset']) not in both[0] & both[1]:
                    b['events'][i] = {k: v for k, v in e.items() if k != 'grace'}; n['grace note of one engine dropped'] += 1


def silent_bar(system, n):
    """A bar with nothing but rests is silent for its whole length, whatever lengths the engines gave the rests"""
    for st in system['staves']:
        for b in st['bars']:
            evs = b.get('events') or []
            if evs and all(e['rest'] for e in evs) and b.get('L') and (len(evs) > 1 or F(evs[0]['dur']) != F(b['L'])):
                keep = next((e for e in evs if e.get('fermata')), evs[0])
                b['events'] = [dict(keep, onset=F(0), dur=F(b['L']), whole_rest=True)]; n['silent bar made whole'] += 1


def tie_union(system, n):
    """Where both engines read the same notes, a tie that either of them saw is kept: each misses ties the other
    sees far more often than it invents one (a curve that is a slur: see ties_by_the_page). On a bar without pitch,
    only a tie both saw. Where neither saw one, the rule says nothing: a tie another rule found in the image (over a
    line break, in a chord, against a new word) is not undone by it.
    The same notes are the same heads: onset, length, letter and octave. The accidental is not compared: system-key
    and tied-pitch settle it after this rule, and tied-pitch carries an accidental only over a tie already there."""
    def flags(evs):
        return {(F(e['onset']), F(e['dur']), p[0], p[2]): bool(t) for e in evs if not e['rest']
                for p, t in zip(e['pitches'], e.get('ties') or [False] * len(e['pitches']))}
    for st in system['staves']:
        seq = []                                      # notes of the comparable bars in order: [bar, event, pitch, a, h]
        for b in st['bars']:
            ra, rh = BAR.reading(b, 'audiveris'), BAR.reading(b, 'homr')       # what each engine saw
            fa, fh, fe = flags(ra or []), flags(rh or []), flags(b.get('events') or [])
            if not (ra and rh and b.get('events')) or not (set(fa) == set(fh) == set(fe)):
                seq.append(None); continue
            for i in sorted(range(len(b['events'])), key=lambda i: F(b['events'][i]['onset'])):
                e = b['events'][i]
                for k, pch in enumerate([] if e['rest'] else e['pitches']):
                    key = (F(e['onset']), F(e['dur']), pch[0], pch[2])
                    seq.append([b, i, k, fa[key], fh[key]])
        for x in seq:
            if not x:
                continue
            b, i, k, a, h = x
            if not (a or h):
                continue        # neither engine saw a tie here: nothing for this rule to say (one another rule set stays)
            want = (h and a) if b.get('unpitched') else (h or a)
            e = b['events'][i]
            ties = list(e.get('ties') or [False] * len(e['pitches']))
            if bool(ties[k]) != want:
                ties[k] = want
                b['events'][i] = dict(e, ties=ties); n['tie from the other engine'] += 1


def chord_tie(system, n):
    """A chord tied to the same chord: the engines often give the tie on one of its notes only"""
    for st in system['staves']:
        prev = {}                                     # voice -> (bar, index of its last event, its end on the system's timeline)
        t0 = F(0)
        for c, b in enumerate(st['bars']):
            evs = b.get('events') or []
            for i in sorted(range(len(evs)), key=lambda i: F(evs[i]['onset'])):
                e = evs[i]
                if e['rest']:
                    prev.pop(e.get('voice'), None); continue
                on = t0 + F(e['onset'])
                p = prev.get(e.get('voice'))
                if p and p[2] == on:
                    q = p[0]['events'][p[1]]
                    if (len(q['pitches']) > 1 and sorted(map(tuple, q['pitches'])) == sorted(map(tuple, e['pitches']))
                            and any(q.get('ties') or []) and not all(q['ties'])):
                        p[0]['events'][p[1]] = dict(q, ties=[True] * len(q['pitches'])); n['chord tie completed'] += 1
                prev[e.get('voice')] = (b, i, on + F(e['dur']))
            t0 += F(b['L']) if b.get('L') else F(0)


TIDY = (('fermata-homr', fermata_homr), ('fermata-vote', fermata_vote), ('grace-both', grace_both), ('silent-bar', silent_bar), ('tie-union', tie_union),
        ('chord-tie', chord_tie))


def tidy(system):
    """the rules that look at one system, in this order -> counts of what was changed"""
    n = collections.Counter()
    with decisions.watch('cross-heads', [system]):
        # keyboard-no-cross keeps the test from a keyboard's staves (cross): no such bar is ever marked, so nothing
        # changes there and nothing is noted. What it does shows with it off, as the bars cross-heads then marks
        for st in system['staves']:
            for b, x in zip(st['bars'], cross(st)):
                if x:
                    b['unpitched'] = True
    for name, rule in TIDY:
        if rules.on(name):
            with decisions.watch(name, [system]):
                rule(system, n)
    return n


def name_lines(systems, rows):
    """Every staff is told which lines of music it carries: st['line']. A line is one voice or one hand of the
    keyboard through the whole piece, whatever staff of a system it stands on: a voice by its name (voices.assign),
    a staff without one by its place among the staves of its kind in the system (keyboard 1 of 2). What reaches over
    a line break (a tie, a kept accidental, a repeated bar) follows these lines and not the position of a staff."""
    for s, row in zip(systems, rows):
        count = collections.Counter(x['role'] for x in row); seen = collections.Counter()
        for st, x in zip(s['staves'], row):
            seen[x['role']] += 1
            st['line'] = list(x['voices']) or [f"{x['role']} {seen[x['role']]} of {count[x['role']]}"]
    # a decision where it changes what reaches over a line break: the staves of the system before that a staff
    # follows on from by its lines, where they are not those it follows on from by its place
    for prev, s in zip(systems, systems[1:]):
        for k, st in enumerate(s['staves']):
            by = lambda named: [j for j, p in enumerate(prev['staves']) if set(line_of(prev, p, j, named)) & set(line_of(s, st, k, named))]
            if by(True) != by(False):
                decisions.note(st, 'voice-lines', 'line', by(False), by(True), ('other-systems',))


def line_of(system, st, k, named=True):
    """the lines a staff carries: as name_lines told it, or else (and with named False) its place among the staves"""
    return (named and st.get('line')) or [f"staff {k + 1} of {len(system['staves'])}"]


def before(systems):
    """-> per system, per staff: the staves of the system before it that carry one of its lines (see name_lines).
    Staves that were not told their lines go by position among the same number of staves."""
    out, prev = [], None
    for s in systems:
        out.append([[p for j, p in enumerate(prev['staves']) if set(line_of(prev, p, j)) & set(line_of(s, st, k))] if prev else []
                    for k, st in enumerate(s['staves'])])
        prev = s
    return out


def repeat_signs(systems):
    """A bar that holds a 'repeat the bar before' sign and no notes plays the bar before it on the same line
    (also across a line break, when one staff carries that line there). -> number of bars filled"""
    n = 0
    for s, came in zip(systems, before(systems)):
        for st, prev in zip(s['staves'], came):
            before_bar = prev[0]['bars'][-1] if len(prev) == 1 and prev[0]['bars'] else None
            for b in st['bars']:
                if b.get('again') and before_bar and (b.get('status') == 'repeat-sign' or not notes_of(b.get('events') or [])) \
                        and notes_of(before_bar.get('events') or []) and (b.get('sign') or F(before_bar['L']) == F(b['L'])):
                    b.update(events=[dict(e) for e in before_bar['events']], status='repeat-sign', source=before_bar.get('source'),
                             unpitched=bool(before_bar.get('unpitched')))
                    n += 1
                before_bar = b
    return n


def left_out(bar):
    """the events of the reading not taken, where the length of the bar chose the shorter of two readings and the
    longer one begins with all of it (cut-short); [] anywhere else. What is compared:
      - the notes, each by its onset counted from the start of the bar, its length and its pitch; rests are not compared;
      - every note of the shorter reading is in the longer one (which may hold more notes under it too);
      - a note of the longer one starts at or after the end of the shorter one, its rests counted in that end.
    Both readings hold a note. One that differs from the shorter one in any note is not listed (measured: see the
    development log)."""
    if bar.get('status') != 'rule-length' or not rules.on('cut-short'):
        return []
    kept, other = [[dict(e, onset=F(e['onset']), dur=F(e['dur'])) for e in BAR.reading(bar, n) or []]
                   for n in (('audiveris', 'homr') if bar.get('source') == 'audiveris' else ('homr', 'audiveris'))]
    end, notes = fill_of(kept), notes_of(kept)
    if not notes or not notes <= notes_of(other) or not any(e['onset'] >= end and not e['rest'] for e in other):
        return []
    return [e for e in other if not notes_of([e]) <= notes]


def played(systems):
    """-> {(id of the staff, bar): (staff, bar)}: the bar that a bar filled by the sign 'repeat the bar before'
    (repeat_signs) plays"""
    origin = {}
    for s, came in zip(systems, before(systems)):
        for st, prev in zip(s['staves'], came):
            last = (prev[0], len(prev[0]['bars']) - 1) if len(prev) == 1 and prev[0]['bars'] else None
            for c, b in enumerate(st['bars']):
                if b.get('status') == 'repeat-sign' and last:
                    origin[(id(st), c)] = origin.get((id(last[0]), last[1]), last)
                last = (st, c)
    return origin


DOUBTED = ('missing', 'single-invalid', 'prior', 'vote')      # the statuses of a bar that good evidence did not settle


def doubted(bar):
    """why a bar is on the review list by its own readings: cut-short, one of DOUBTED, or None. A bar a reading was placed in by its edges
    alone and taken (placed_taken) is in doubt for what it would be without that reading"""
    return 'cut-short' if left_out(bar) else bar['placed'] if placed_taken(bar) else bar.get('status') if bar.get('status') in DOUBTED else None


def other_reading(bar):
    """a bar settled in the fusion it was taken from, while another fusion of the page could not settle it and had taken other
    notes there -> dict(reason, taken) of the latest such fusion; None anywhere else. What is compared: the notes by onset,
    length and pitch; rests are not compared. A bar a sign repeats is none."""
    if not rules.on('other-reading') or bar.get('again') or doubted(bar):
        return None
    heads = lambda evs: sorted((F(e['onset']), F(e['dur']), *map(str, p)) for e in evs or [] if not e['rest'] for p in e['pitches'])
    kept = heads(BAR.adopted(bar))
    return next((x for x in reversed(bar.get('doubted_there') or []) if heads(x['taken']) != kept), None)


def placed_taken(bar):
    """a bar of a staff on which Audiveris counts other bars than the system has: its reading was placed here by the edges of the bar alone
    (fuse.by_edges; placed: the status it would have without), it was taken, and its notes are not those homr read"""
    heads = lambda evs: sorted((F(e['onset']), F(e['dur']), *map(str, p)) for e in evs or [] if not e['rest'] for p in e['pitches'])
    return bool(bar.get('placed')) and bar.get('source') == 'audiveris' and heads(BAR.adopted(bar)) != heads(BAR.reading(bar, 'homr'))


def said_left_out(bar):
    """what is said of a bar whose longer reading was not taken (left_out)"""
    other = 'homr' if bar.get('source') == 'audiveris' else 'Audiveris'
    more = '; '.join(f'beat {float(e["onset"]) + 1:g}: {text([e])}' for e in left_out(bar))
    return f'the shorter of two readings was taken and {other} read on after its end: notes may be missing from the output. {other} also read {more}'


def cut_short(systems):
    """the bars listed under cut-short, and the bars that play one of them by the sign 'repeat the bar before'
    -> [dict(bar, page, system, staff, length, why)], counted from 1, bars through the piece"""
    origin, out = played(systems), []
    number = {id(st): row for s, row in zip(systems, playing_order.numbers(systems)) for st in s['staves']}
    for s in systems:
        for k, st in enumerate(s['staves']):
            for c, b in enumerate(st['bars']):
                src, col = origin.get((id(st), c), (st, c))
                if left_out(src['bars'][col]):
                    of = f' (it plays bar {number[id(src)][col]} by the repeat sign)' if (src, col) != (st, c) else ''
                    out.append(dict(bar=number[id(st)][c], page=s['page'], system=s['system'] + 1, staff=k + 1, length=str(b['L']),
                                    why=f'system {s["system"] + 1}, staff {k + 1}{of}: {said_left_out(src["bars"][col])}'))
    return out


def page_ties(job_work, systems):
    """A tie that runs over a line break is drawn in two halves, and over a page break the engines, reading page by
    page, cannot see it at all. It is there when the first note of the new system has the pitch the last note of the
    system before has (on the same line of music) and a curve arrives at it from the left edge of its system: such
    a curve joining two notes of one pitch is a tie.
    -> number of ties set"""
    import cv2
    n = 0
    prev = None
    for s, came in zip(systems, before(systems)):
        if prev and s.get('extents') and rules.on('page-tie' if prev['page'] != s['page'] else 'line-tie'):
            rect = os.path.join(job_work, 'rect', f'p-{s["page"]:03d}.png')
            gray = cv2.imread(rect if os.path.exists(rect) else os.path.join(job_work, 'pages', f'p-{s["page"]:03d}.png'), 0)
            watched = decisions.watch('page-tie' if prev['page'] != s['page'] else 'line-tie',
                                      [dict(staves=[p for ps in came for p in ps])])      # the staves the line came from
            watched.__enter__()
            for p, q in [(p, q) for q, ps in zip(s['staves'], came) for p in ps] if gray is not None else ():
                b0, b1 = (p['bars'] or [None])[-1], (q['bars'] or [None])[0]
                if not b0 or not b1 or not b0.get('L') or b0.get('unpitched') or b1.get('unpitched'):
                    continue
                where = {(x[0], x[2]): e['pos'] for e in BAR.current(b1, 'homr') or [] if not e['rest'] and e.get('pos') and F(e['onset']) == 0
                         for x in e['pitches']}
                first = {(x[0], x[2]): t for e in b1.get('events') or [] if not e['rest'] and F(e['onset']) == 0
                         for x, t in zip(e['pitches'], e.get('ties') or [False] * len(e['pitches']))}
                deg = sorted('CDEFGAB'.index(st_) + 7 * o for st_, o in first)
                reach = (deg[-1] - deg[0]) * q['spacing'] / 2 if deg else 0       # a chord: its ties lie above and below it
                for i, e in enumerate(b0.get('events') or []):
                    if e['rest'] or F(e['onset']) + F(e['dur']) != F(b0['L']):
                        continue
                    ties = list(e.get('ties') or [False] * len(e['pitches']))
                    for k, x in enumerate(e['pitches']):
                        key = (x[0], x[2])
                        if not ties[k] and key in first and key in where and \
                                tie_arrives(gray, where[key][0], where[key][1], q['spacing'], s['extents'][0][0], first[key], reach):
                            ties[k] = True; n += 1
                    b0['events'][i] = dict(e, ties=ties)
            watched.__exit__(None)
        prev = s
    return n


def carry_on(events, i, keys):
    """the notes of events[i] named by keys (step, octave) give their accidental to the notes their ties run on to
    inside the bar"""
    while True:
        e = events[i]
        on = {(p[0], p[2]): p[1] for p, t in zip(e['pitches'], e.get('ties') or []) if t and (p[0], p[2]) in keys}
        end = F(e['onset']) + F(e['dur'])
        j = next((j for j in range(i + 1, len(events)) if not events[j]['rest'] and F(events[j]['onset']) == end
                  and any((p[0], p[2]) in on for p in events[j]['pitches'])), None)
        if not on or j is None:
            return i
        events[j] = dict(events[j], pitches=[(p[0], on.get((p[0], p[2]), p[1]), p[2]) for p in events[j]['pitches']])
        i, keys = j, set(on)


def tied_pitch(systems):
    """A note that a tie leads to over a bar line is the note it comes from: the accidental is printed once, before
    the first of the two, and the engines read the second by the key alone (also across a line break, on the staves
    that carry the same line). -> number of notes set right"""
    n = 0
    for s, came in zip(systems, before(systems)):
        for st, prev in zip(s['staves'], came):
            befores = [p['bars'][-1] for p in prev if p['bars']]
            for b in st['bars']:
                held = {(p[0], p[2]): p[1] for x in befores if x.get('L') for e in x.get('events') or []
                        if not e['rest'] and F(e['onset']) + F(e['dur']) == F(x['L'])
                        for p, t in zip(e['pitches'], e.get('ties') or []) if t}
                for i, e in enumerate(b.get('events') or [] if held else []):
                    if not e['rest'] and F(e['onset']) == 0 and any(held.get((p[0], p[2]), p[1]) != p[1] for p in e['pitches']):
                        b['events'][i] = dict(e, pitches=[(p[0], held.get((p[0], p[2]), p[1]), p[2]) for p in e['pitches']])
                        n += 1
                        carry_on(b['events'], i, set(held))
                befores = [b]
    return n


AGAIN = 3          # rounds of settle()


def notes_and_ties(system):
    return [[(e.get('pitches'), e.get('ties')) for e in b.get('events') or []] for st in system['staves'] for b in st['bars']]


def settle(sy):
    """A tie a rule completes can carry an accidental on (tied-pitch), and an accidental carried on can make two
    chords the same (chord-tie): after the other corrections of the fusion the two run again until neither changes
    anything.
    This ends: chord-tie only adds ties, and with the ties as they stand one pass of tied-pitch leaves nothing for a
    second (it goes through the systems in order, each note set from the one tied to it). AGAIN is a guard: a system
    still changed in the last round is noted as a conflict, not passed over. -> counts of what was changed"""
    tidied = collections.Counter()
    for round in range(1, AGAIN + 1):
        was = [notes_and_ties(s) for s in sy] if round == AGAIN else None
        more = collections.Counter()
        if rules.on('chord-tie'):
            for s in sy:
                with decisions.watch('chord-tie', [s]):
                    chord_tie(s, more)
        if rules.on('tied-pitch'):
            with decisions.watch('tied-pitch', sy):
                more['accidental kept over a tie'] += tied_pitch(sy)
        tidied.update(more)
        if not sum(more.values()):
            break
        for s, w in zip(sy, was or []):
            if notes_and_ties(s) != w:
                s['conflicts'].append(f'chord-tie and tied-pitch still changed this system in round {AGAIN}')
    return tidied


def ottavas(job_work, systems):
    """Notes under an '8va' sound an octave higher than printed, notes over an '8vb' (or an 8va set below the staff)
    an octave lower. The mark belongs to the staff under it, below the last staff of a system to that one; it holds for
    the notes from the 8 to the end of its dashed line (page_image.ottava_marks), or, without a line, for the notes
    right at it: a note counts whose head is over that span, half a notehead either side of its centre. A mark on a
    sung staff is not taken: voices are written in octave clefs, not under 8va lines, and above and below a sung staff
    stand its words and dynamics, which an 8 is read in (an italic g, a written character, an ff); a staff the user
    names an instrument is no sung staff. Where a note stands on the page is known from homr; a bar homr did not read
    cannot be placed and is marked unsure. -> number of notes moved"""
    n = 0
    pages = collections.defaultdict(list)
    for s in systems:
        pages[s['page']].append(s)
    for page, on_page in pages.items():
        gray = page_gray(job_work, page)
        staves = [(s, st) for s in on_page for st in s['staves']]
        if gray is None or not staves:
            continue
        sp = sum(st['spacing'] for _, st in staves) / len(staves)
        for x0, y0, x1, y1, x_end in ottava_marks(gray, sp, [(st['top'], st['bottom']) for _, st in staves]):
            y = (y0 + y1) / 2
            s, st = min(staves, key=lambda t: min(abs(y - t[1]['top']), abs(y - t[1]['bottom'])))
            under = [t for t in s['staves'] if t['top'] > y]
            if y > st['bottom'] and under:          # between two staves of a system: an 8va stands over its staff
                st = under[0]
            if st.get('role') == 'voice':
                continue
            up = 1 if y < st['top'] else -1
            head = rules.value('ottava', 'head') * sp
            lo, hi = x0 - head, (x_end if x_end > x1 else x1 + head)
            for b, (xa, xb) in zip(st['bars'], s.get('extents') or []):
                if xb < lo or xa > hi or not b.get('events') or b.get('unpitched'):
                    continue
                where = {F(e['onset']): e['pos'][0] for e in BAR.reading(b, 'homr') or [] if e.get('pos')}
                for i, e in enumerate(b['events']):
                    if e['rest'] or e.get('ottava'):
                        continue
                    x = where.get(F(e['onset']))
                    if x is None:
                        b['uncertain'] = True; b['ottava_near'] = up
                    elif lo <= x <= hi:
                        b['events'][i] = dict(e, pitches=[(p[0], p[1], p[2] + up) for p in e['pitches']], ottava=up); n += 1
                        if e.get('grace'):
                            b['events'][i]['grace'] = [(p[0], p[1], p[2] + up) for p in e['grace']]
    return n


def page_gray(job_work, page):
    """the page as the staves were measured on it: straightened where staves.py did that"""
    import cv2
    rect = os.path.join(job_work, 'rect', f'p-{page:03d}.png')
    return cv2.imread(rect if os.path.exists(rect) else os.path.join(job_work, 'pages', f'p-{page:03d}.png'), 0)


def other_side(job_work, systems):
    """A bar line read as a repeat sign on one side only, where the image shows dots on its other side as well, is one
    on both sides: a repeat ends there and the next begins. The other side takes the votes of the side read (it is the
    same line). A line no engine read as a repeat sign is left as it is, and so is a line at the end of a system.
    -> number of sides added"""
    n, pages = 0, {}
    for s in systems:
        old = s['repeats']
        for c in range(1, len(old)):          # the line between bar c - 1 and bar c
            end, start = old[c - 1][1], old[c][0]
            if bool(end) == bool(start):
                continue
            if s['page'] not in pages:
                pages[s['page']] = page_gray(job_work, s['page'])
            gray = pages[s['page']]
            if gray is None:
                continue
            side = 0 if start else 1          # the side not read: the dots left of the line end a repeat
            seen = sum(repeat_dots(gray, st['top'], st['bottom'], s['extents'][c - 1][1] if end else s['extents'][c][0], st['spacing'])[side]
                       for st in s['staves'])
            if seen < max(min(2, len(s['staves'])), rules.value('repeat-other-side', 'staves') * len(s['staves'])):
                continue
            at = c - 1 if start else c
            was = s['repeats'][at]
            now = (was[0], start) if start else (end, was[1])
            s['repeats'][at] = now
            decisions.note(s, 'repeat-other-side', 'repeats', was, now, ('audiveris', 'homr', 'image:repeat-dots', 'extents'), col=at)
            n += 1
    return n


def fermatas(job_work, systems):
    """A fermata the image shows and no engine read is set on the note or rest it stands at (placed by homr's
    positions); one that stands over a bar line holds the end of the bar before it, a pause between the bars.
    Each is marked fermata='seen': the shape is not mistaken for an accent, so fermata_vote leaves it.
    -> number of fermatas no engine had read"""
    n = 0
    pages = collections.defaultdict(list)
    for s in systems:
        pages[s['page']].append(s)
    for page, on_page in pages.items():
        gray = page_gray(job_work, page)
        staves = [(s, st) for s in on_page for st in s['staves']]
        if gray is None or not staves:
            continue
        sp = sum(st['spacing'] for _, st in staves) / len(staves)
        for x, y in set(fermata_marks(gray, sp, [(st['top'], st['bottom']) for _, st in staves])):
            s, st = min(staves, key=lambda t: min(abs(y - t[1]['top']), abs(y - t[1]['bottom'])))
            ext = s.get('extents') or []
            near_line = rules.value('fermata-image', 'on_bar_line') * sp
            c = next((c for c, (xa, xb) in enumerate(ext) if xa - near_line <= x <= xb + near_line), None)
            if c is None or c >= len(st['bars']):
                continue
            if c and x - ext[c][0] <= near_line:
                c, at = c - 1, 'end'                    # over the bar line: the bar before is held
            elif ext[c][1] - x <= near_line:
                at = 'end'
            else:
                at = 'note'
            b = st['bars'][c]
            evs = b.get('events') or []
            if at == 'end':
                i = max(range(len(evs)), key=lambda i: F(evs[i]['onset']) + F(evs[i]['dur']), default=None)
            else:
                near = [(abs(e['pos'][0] - x), F(e['onset'])) for e in BAR.reading(b, 'homr') or [] if e.get('pos')]
                on = min(near)[1] if near and min(near)[0] <= rules.value('fermata-image', 'to_note') * sp else None
                i = next((i for i, e in enumerate(evs) if F(e['onset']) == on), None)
            if i is not None:
                n += not evs[i].get('fermata')
                b['events'][i] = dict(evs[i], fermata='seen')
    return n


def both_tied(b, e, names):
    """whether each engine's own reading of the bar has a tie from the moment of e at one of the names (letter, octave)"""
    def tied(engine):
        return any(t and (p[0], p[2]) in names for r in BAR.reading(b, engine) or [] if F(r['onset']) == F(e['onset'])
                   for p, t in zip(r['pitches'], r.get('ties') or []))
    return tied('audiveris') and tied('homr')


def notes_in_order(st):
    """the notes of a staff from its first bar to its last -> [(bar, event index, x, y)]. homr's positions place them, and only
    in the bars where homr read the notes that stand (None, None elsewhere)"""
    seq = []
    for b in st['bars']:
        same = notes_of(BAR.current(b, 'homr') or []) == notes_of(b.get('events') or [])
        where = {F(e['onset']): e['pos'] for e in (BAR.current(b, 'homr') or [] if same else []) if e.get('pos') and not e['rest']}
        seq += [(b, i, *where.get(F(e['onset']), (None, None))) for i, e in
                sorted(enumerate(b.get('events') or []), key=lambda t: F(t[1]['onset'])) if not e['rest']]
    return seq


def sung_anew(systems):
    """A tied note is not sung anew: where a word begins under the note a tie leads to (notes placed by homr's
    positions in the bars homr read as they stand, each word given to the note it begins nearest to and close
    by), the curve is a slur and the tie is dropped; but not where both engines read a tie from that note: a word is
    misread, or placed under the wrong note, more often than both see a tie that is not there.
    -> number of ties dropped"""
    dropped = 0
    for s in systems:
        for st in s['staves']:
            sp = st['spacing']
            seq = notes_in_order(st)
            xs = [x for _, _, x, _ in seq if x is not None]
            mid, lo, hi = rules.value('slur-new-word', 'centre'), rules.value('slur-new-word', 'before'), rules.value('slur-new-word', 'after')
            sung = {min(xs, key=lambda x: abs(x - mid * sp - w)) for w in st.get('lyric_x') or [] if xs
                    and -lo * sp <= min(xs, key=lambda x: abs(x - mid * sp - w)) - w <= hi * sp}     # notes a word begins under
            for (b0, i, x0, y0), (b1, j, x1, y1) in zip(seq, seq[1:]):
                e, f = b0['events'][i], b1['events'][j]
                follows = F(e['onset']) + F(e['dur']) == (F(f['onset']) if b0 is b1 else F(b0['L'])) and (b0 is b1 or F(f['onset']) == 0)
                both = {(p[0], p[2]) for p in e['pitches']} & {(p[0], p[2]) for p in f['pitches']}
                if not follows or not both or x0 is None or x1 is None or x1 <= x0 or b0.get('unpitched') or b1.get('unpitched'):
                    continue
                ties = list(e.get('ties') or [False] * len(e['pitches']))
                tied = [k for k, p in enumerate(e['pitches']) if (p[0], p[2]) in both and ties[k]]
                if tied and x1 in sung and not both_tied(b0, e, both):
                    for k in tied:
                        ties[k] = False
                    b0['events'][i] = dict(e, ties=ties); dropped += 1
    return dropped


def no_curve(gray, x0, y1, x1, sp, chord):
    """Is there no curve that arrives at the note at (x1, y1) from the note at x0 (page_image.tie_arrives)? chord: the pitches of the
    second note. None where the two stand too near for a curve to be told, or the wrong way round, or the place lies at the edge of the page"""
    steps = sorted('CDEFGAB'.index(p[0]) + 7 * p[2] for p in chord)
    reach = (steps[-1] - steps[0]) * sp / 2
    if x1 - max(x0, x1 - 6 * sp) < 2 * sp:
        return None
    if int(y1 - 2 * sp - reach) < 0 or int(y1 + 2 * sp + reach) > gray.shape[0] or int(x1 + 3 * sp) > gray.shape[1]:
        return None
    return not tie_arrives(gray, x1, y1, sp, x0, True, reach)


def words_begin(page, geo, next_top, words):
    """where words begin on the line of lyrics under a staff, by their ink alone: what hangs from the staff is taken out first
    (lyrics_detect.clear_of_staff), and a first line lower than lyrics are is passed over where another is under it and the text layer
    of the page has no letter on it. page: black and white; words: a function that gives the words of the text layer
    -> [x], None where no line was found"""
    import numpy as np, re
    import lyrics_detect as LD
    lines, ink, top, left = LD.text_ink(page, geo, next_top, clear=True)
    if len(lines) > 1 and lines[0][1] - lines[0][0] < rules.value('tie-no-curve', 'low') * geo['s'] \
            and not any(re.search(r'[^\W\d_]', w['text']) for w in LD.band_words(words(), geo, lines[0])):
        lines = lines[1:]
    if not lines:
        return None
    cols = np.flatnonzero(ink[max(0, lines[0][0] - top):lines[0][1] - top + 1].any(0))
    gap = rules.value('tie-no-curve', 'gap') * geo['s']
    return [int(x) + left for k, x in enumerate(cols) if k == 0 or x - cols[k - 1] - 1 >= gap]


def tie_places(systems):
    """the ties of the sung staves that Audiveris alone read and that lead to the next note of the line, both notes with a place
    -> [(system, staff, notes in order, n: the first of the two, pitches tied)]"""
    out = []
    for s in systems:
        for k, st in enumerate(s['staves']):
            if st.get('role') != 'voice' or not st.get('lyric_text'):
                continue
            seq = notes_in_order(st)
            for n, ((b0, i, x0, _), (b1, j, x1, _)) in enumerate(zip(seq, seq[1:])):
                e, f = b0['events'][i], b1['events'][j]
                follows = F(e['onset']) + F(e['dur']) == (F(f['onset']) if b0 is b1 else F(b0['L'])) and (b0 is b1 or F(f['onset']) == 0)
                if not follows or x0 is None or x1 is None:
                    continue
                read = {en: {tuple(p) for r in BAR.reading(b0, en) or [] if not r['rest'] and F(r['onset']) == F(e['onset'])
                             for p, t in zip(r['pitches'], r.get('ties') or []) if t} for en in ('audiveris', 'homr')}
                # two events of one moment that both hold a pitch: which of the two the tie leaves from is not told, and neither is judged.
                # The first is out by `follows` above (what comes next in the line begins with it, not where it ends), the later one here
                twice = {tuple(p) for b, h, *_ in seq[:n] if b is b0 and F(b['events'][h]['onset']) == F(e['onset']) for p in b['events'][h]['pitches']}
                alone = [m for m, (p, t) in enumerate(zip(e['pitches'], e.get('ties') or [])) if t and tuple(p) in read['audiveris'] - read['homr'] - twice]
                if alone:
                    out.append((s, k, seq, n, alone))
    return out


def judge_ties(job, systems, places):
    """for every place of tie_places: (is there no curve between the two notes, does a word begin under the second), each None where it
    cannot be told. The word goes to the note it begins nearest to, and close by, as in sung_anew"""
    import json
    import numpy as np
    from PIL import Image
    import lyric_text as LT, lyrics_detect as LD
    from common import binarize, wpath
    grey = lambda *at: np.array(Image.open(wpath(job, *at)).convert('L'))
    info = json.load(open(wpath(job, 'page_info.json')))
    mid, lo, hi = rules.value('tie-no-curve', 'centre'), rules.value('tie-no-curve', 'before'), rules.value('tie-no-curve', 'after')
    out = [None] * len(places)
    for page in sorted({s['page'] for s, *_ in places}):
        name = f'p-{page:03d}.png'; whole = grey('pages', name); black = binarize(whole)
        gray = grey('rect', name) if os.path.exists(wpath(job, 'rect', name)) else whole
        here = [s for s in systems if s['page'] == page]
        sung = [[dict(role=st.get('role'), voices=['sung'] if st.get('lyric_text') else []) for st in s['staves']] for s in here]
        geo = {r['sid']: LT.geometry(job, r) for r in LT.staff_records(here, sung)}
        layer = functools.cache(lambda: LD.pdf_words(job, page, info[str(page)]) if info[str(page)].get('kind') == 'vector' else [])
        begins = {}
        for at, (s, k, seq, n, _) in enumerate(places):
            if s['page'] != page:
                continue
            sid = f'p{page}.s{s["system"]}.st{k}'; g = geo[sid]; sp = s['staves'][k]['spacing']
            (_, _, x0, _), (b1, j, x1, y1) = seq[n], seq[n + 1]
            if sid not in begins:
                xm = (g['x0'] + g['x1']) / 2
                under = [o['top'](xm) for o in geo.values() if o['top'](xm) > g['bot'](xm) + 2 * g['s']]
                begins[sid] = words_begin(black, g, min(under) if under else None, layer)
            xs = [x for _, _, x, _ in seq if x is not None]
            word = None if begins[sid] is None else any(
                min(xs, key=lambda x: abs(x - mid * sp - w)) == x1 and -lo * sp <= x1 - w <= hi * sp for w in begins[sid])
            out[at] = (no_curve(gray, x0, y1, x1, sp, b1['events'][j]['pitches']), word)
    return out


def tied_without_a_curve(job, systems):
    """A tie on a sung line that Audiveris alone read, where the page shows no curve arriving at the second note and a word begins
    under it, is none: the note is sung again. Where either cannot be told the tie stays. -> number of ties dropped"""
    places = tie_places(systems); dropped = 0
    for (_, _, seq, n, alone), (bare, word) in zip(places, judge_ties(job, systems, places)):
        if bare and word:
            b, i = seq[n][:2]; e = b['events'][i]
            b['events'][i] = dict(e, ties=[t and m not in alone for m, t in enumerate(e['ties'])]); dropped += len(alone)
    return dropped
