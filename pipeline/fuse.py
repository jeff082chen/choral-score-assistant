#!/usr/bin/env python3
"""Fuse two OMR readings (Audiveris, homr) of a job into one reading per staff and bar, on the physical layout.

usage: fuse.py JOB.json [--pages 3-12] [--out work/fused.json]

Needs, in the job's work directory: pages/p-NNN.png, staves.json (staves.py), omr/audiveris/p-NNN/*.mxl + *.omr
and omr/homr/p-NNN/*.musicxml (omr.py run --engine audiveris | homr). No language model is used here.

What is decided by rule:
- staves and systems come from the page image: five-line staves (staves.py), and two neighbouring staves are in
  one system when the system's left barline joins them;
- each engine's notes are placed on those staves by position (Audiveris: its own staff geometry; homr: the image
  position it writes next to each note), so a staff one engine missed shifts nothing;
- every staff of a system has the same bars, and every staff of a bar has the same length: the bar length is the
  most common length among all readings of that bar, and a reading whose length differs is invalid;
- where the engines agree the reading is accepted; where they differ and exactly one is valid, that one is taken;
  what is left is settled by which engine the other staves' notes support (doubling; Audiveris only with
  every note that is its own), then by a fixed preference,
  and is marked 'uncertain' for an optional later check.

Each staff of work/fused.json also carries what the words under it are, for slur-new-word: lyric_x, the places
(pixels of the page image) where a word of the page OCR (voices.py) begins and the lyric text has a syllable with a
letter ([] where there is no lyric text); and, on a sung staff whose text was read, lyric_text
(pipeline/lyric_text.py): {"bands": the text lines found under the staff, [top, bottom] in pixels; "lines": for each
line its syllables ({"text", "x0", "x1", "x": its centre, "hy": a hyphen follows, "status": pdftext or ocr; an OCR
syllable also "conf"}), or null for a line not read (a page of pixels reads its first line only); "lang": the OCR
language}.

The lyrics step (lyrics.py) takes the syllables from it instead of reading the text again.

Each staff also carries role, the role voices.py gave it (voice, keyboard, instrument, skip; what the user
answered about the staff counts, as in voices.py), read by system-key only. A system whose key the staves did not
settle and homr's readings did (system-key) carries key_by "tie", and a line in its conflicts, for the user to say
the key. A staff's key is the key its system opens with; where the key changes inside the system, every bar from
the change on carries key, the new key (system-key). Read the key of a bar as bar.get('key', staff['key']).
Each bar also carries a_key, the key its Audiveris reading was read under (null where Audiveris has no reading of
the staff placed in bars); a bar taken from the other Audiveris reading (merge) brings its own. system-key reads
Audiveris' key there only: a reading not placed in bars has no vote. A staff's key before system-key (and where the
votes settle none) is Audiveris' key of the staff as read, or homr's where Audiveris has none: also where Audiveris'
reading of the staff was not placed in bars. The key is printed at the start of the system, and Audiveris reads it
without its bars having to match, so a reading not placed may still have the key right; it has no vote because the
reading as a whole is not reliable, but it stands where nothing else decides. On 001-121 that was so on 2 staves
(008 p3 s0, 036 p2 s1), both right where homr was wrong: a sample of 2, no more.

The work is split over four modules: page_image.py (what the image shows), readings.py (each engine's notes on the
staves), this one (bar columns, bar lengths, which reading stands) and corrections.py (what is mended afterwards).
The rules are named in rules.py.
"""
import argparse, collections, contextlib, glob, io, json, math, os, re, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import readings, rules
from frozen import freeze, copied
from page_image import group_systems, image_barlines, cross_head, repeat_glyph, eight_under_clef
from readings import (mid_y, notes_of, fill_of, read_audiveris, read_homr, homr_bars, own_extents, out_of_order, audiveris_staves,
                      undot)
import decisions  # noqa: E402
import bar_text  # noqa: E402
import as_read  # noqa: E402
import bar_counts  # noqa: E402
import breves, fermata  # noqa: E402
import system_cuts  # noqa: E402
import bars as BAR  # noqa: E402
import places  # noqa: E402
import reread  # noqa: E402
from answer_form import JOINS  # noqa: E402
from corrections import doubted, settle, cross, tidy, name_lines, repeat_signs, page_ties, tied_pitch, ottavas, fermatas, sung_anew, tied_without_a_curve, other_side, end_unseen
from jsonio import dump_atomic  # noqa: E402



def octaves(e, n):
    """the event n octaves higher, its grace notes with it"""
    up = lambda ps: [(s, al, o + n) for s, al, o in ps]
    return dict(e, pitches=up(e['pitches']), **({'grace': up(e['grace'])} if e.get('grace') else {}))


def staff_vote(per_staff):
    """per_staff: one set of values per staff -> Counter(value -> number of staves showing it)"""
    return collections.Counter(v for vals in per_staff for v in set(vals))


def top(votes, prefer):
    """the value most staves show; among equals the preferred one, else the largest"""
    best = max(votes.values())
    tied = [v for v, k in votes.items() if k == best]
    return prefer if prefer in tied else max(tied)


def bar_lengths(cols, usual, before=None):
    """The length of each bar of a system, from what its staves show. cols, one per bar: votes (Counter(length ->
    staves showing it), staff_vote), homr (the length most of homr's staves show, or None), a and h ({length: parts
    whose reading by that engine shows it}), in_force (the lengths by the time signature Audiveris
    read and by the one homr writes: metre_h below), printed (the length by the one Audiveris read, or None), rests
    (Counter of the lengths of the whole rests read there); usual: the system's usual length; before: the usual
    length of the system before. -> one dict per bar: length, by (the rule that set it, or None), count (the length
    by the count of staves, usual-length applied) and counted (the length by the count alone).
    Not all of the length is decided here: a bar rest-length leaves without one (a system nothing is read in, at the
    head of a piece) gets it from the systems that follow, in lengths_from_later."""
    def counted(x):
        v = x['votes']
        return top(v, usual if v[usual] == max(v.values()) else x['homr']) if v else usual
    def count(x):
        # the prevailing bar length holds wherever two staves show it (an engine that drops or adds a note does so
        # on many staves at once, so the count alone can mislead); only where they do not, the bar has another
        # length (change of metre, pickup) and the staves vote.
        v = x['votes']
        return usual if not v or (v[usual] >= rules.value('usual-length', 'staves') and rules.on('usual-length')) else counted(x)
    first = [count(x) for x in cols]
    out = []
    for c, x in enumerate(cols):
        v, hl, sa, sh = x['votes'], x['homr'], x['a'], x['h']
        L = L0 = first[c]
        by = None
        if v:
            # A part both engines read with the same length is the strongest witness. Where no part is read so
            # with the usual length and none with the length the count gave, the bar has the length most parts
            # are read with by both: if two parts are, or it is the length most of homr's staves show as well
            # (one part alone can be misread the same way twice: a triplet, a note cut off at the edge).
            both = collections.Counter({y: len(sa[y] & sh[y]) for y in v if sa[y] & sh[y]})
            best = top(both, hl) if both else None
            flux = any(0 <= k < len(cols) and first[k] != usual for k in (c - 1, c + 1))
            if rules.on('both-read-length') and both and not both[usual] and not both[L] and (both[best] >= rules.value('both-read-length', 'parts') or best == hl):
                by = 'both-read-length' if L != best else None; L = best
            elif rules.on('cut-to-metre') and L == usual and hl and usual < hl <= rules.value('cut-to-metre', 'long') * usual and not sh[usual] \
                    and len(sh[hl]) >= rules.value('cut-to-metre', 'homr_parts') and len(sa[usual]) < len(sh[hl]) and not sa[usual] - set(sh[hl]):
                # The usual length shown by Audiveris alone, in fewer parts than homr reads with one other
                # length (three parts or more, none of homr's with the usual one): Audiveris cut the bar to the
                # metre in force where the signature changes for a bar and it did not read the change. Only for a
                # longer bar: a shorter one is as often homr missing a dot on every staff.
                L = hl; by = 'cut-to-metre'
            elif rules.on('single-reading-length') and L != usual and usual and len(sa[L] | sh[L]) < rules.value('single-reading-length', 'parts') and not both[L] and L not in x['in_force'] and not flux \
                    and (v[usual] or (L > usual and x['in_force'] <= {usual})):
                # A length unlike the usual one that one engine shows in one part only, with no time signature
                # for it there, between bars of the usual length, is that reading's mistake where another
                # reading shows the usual length, or where the bar would be longer than usual (a note too
                # many, a missed bar line; a bar shorter than the others at a change of metre is often read
                # by one engine alone). What homr writes as a time signature counts here for what it is, the usual
                # length of its own bars around this one (metre_h): it says that homr mostly reads that length.
                L = usual; by = 'single-reading-length'
        if not L and rules.on('rest-length'):
            # Every part rests through the bar (the bars before the voices enter) and nothing in the system
            # shows a length: the bar is as long as the bars of the system before, or as the time signature
            # read there says (Audiveris's; only without one the one homr writes, worked out from its own bars), or else as long as the engines made its whole rests. Without this the silence
            # had no length and was left out. The length is a guess the report lists (export.doubtful_lengths).
            # Where there is none of these (a system no engine reads anything in, at the head of a piece), the
            # systems that follow give it (lengths_from_later).
            L = before or x['printed'] or (min(x['in_force']) if x['in_force'] else x['rests'].most_common(1)[0][0] if x['rests'] else L)
            by = 'rest-length'
        out.append(dict(length=L, by=by, count=L0, counted=counted(x)))
    return out


RANK = {'repeat-sign': 1, 'agree': 0, 'rule-length': 1, 'rule-doubling': 2, 'prior': 3, 'single': 4, 'single-invalid': 5, 'missing': 6}


def better_evidence(by, bx, heads_win=False):
    """second-reading: does the other fusion's bar `by` rest on better evidence than the bar `bx` it would replace (the
    order of RANK; `heads_win`: a tie goes to `by`)? One engine alone (single) is no better evidence than two that differ
    (prior): that the other reading has nothing in the bar settles no dispute, and the bar must stay on the review list.
    Two statuses of `by` are no evidence for taking it:
    - rule-doubling: the doubling rule is no evidence in a merge, either way. It decides by the pitches another staff
      has, and a whole bar read in the wrong clef can share them by chance. So a bar of the other fusion that it decided
      replaces nothing, and one of this fusion that it decided gives way to a bar whose length, or both engines, decide.
    - rule-length when the two fusions give the bar different lengths: the length decided that reading against another
      length than this fusion's. Both engines alike (agree) still count, since their agreement bears out the length."""
    if by['status'] == 'rule-doubling' or (by['status'] == 'rule-length' and by['L'] != bx['L']):
        return False
    return RANK.get(by['status'], 9) < RANK.get(bx['status'], 9) + heads_win


def taken_before(obj, field, otherwise):
    """what obj had for field before this merge: the after of the last second-reading decision of that field on it
    (an earlier merge took it from another fusion), otherwise what the main fusion had"""
    last = decisions.kept(obj, lambda r: r['rule'] == 'second-reading' and r['field'] == field)
    return last[-1]['after'] if last else otherwise


def staff_taken(sx, sy, bar, was, origin):
    """A bar taken from the other fusion was read under that fusion's clef and octave of its staff. Where these differ
    from those the bar it replaces (was) was read under, the bar notes the difference (second-reading: the bar's
    before -> the other's): the main fusion's staff, or the fusion an earlier merge took that bar from."""
    octave = lambda st: {r['field']: r['after'] for r in decisions.kept(st, lambda r: r['field'].endswith('.octave'))}
    ox, oy = octave(sx), octave(sy)
    clef = taken_before(was, 'clef', sx['clef'])
    if clef != sy['clef']:
        decisions.note(bar, 'second-reading', 'clef', clef, sy['clef'], origin)
    for f in sorted(set(ox) | set(oy) | {r['field'] for r in decisions.kept(was, lambda r: r['rule'] == 'second-reading' and r['field'].endswith('.octave'))}):
        o = taken_before(was, f, ox.get(f, 0))
        if o != oy.get(f, 0):
            decisions.note(bar, 'second-reading', f, o, oy.get(f, 0), origin)


def agreeing(m, a):
    """the bars both engines read alike, in each of two fusions of a page"""
    return [sum(b['status'] == 'agree' for s in f for st in s['staves'] for b in st['bars']) for f in (m, a)]


def taken_whole(m, a):
    """how merge takes a page (m, a: its systems in the two fusions): None bar by bar, 'main' or 'alt' whole from that fusion"""
    if len(m) == len(a) and all(x['ncol'] == y['ncol'] and len(x['staves']) == len(y['staves']) for x, y in zip(m, a)):
        return None
    agree = agreeing(m, a)
    return 'alt' if agree[1] > agree[0] else 'main'


def merge(main, alt, heads=False, variants=('', ''), twice=()):
    """Two fusions of the same pages that differ only in which Audiveris reading was used. Audiveris reads bent
    pages better when they are straightened and flat pages better as they are, and no measure of the bend
    separates the two cases reliably, so both readings are made and each bar takes the fusion in which it was
    decided on better evidence (both engines agree > a rule decided > both read it and differ, fixed preference > one
    engine only; what counts as evidence there: better_evidence). The second Audiveris reading therefore counts only where it is confirmed by
    homr or by the bar's length; ties keep `main`.
    `heads`: the second reading looked for cross noteheads; in a bar of such notes it knows more and also wins a tie.
    A page whose systems or bar columns differ between the two is taken whole from the fusion with more agreeing bars.
    `twice`: the pages each fusion had an Audiveris reading of its own for. Where the two take a bar of them to be of different
    lengths, the system keeps the length not taken (length_other), for the review list (rule length-other)."""
    by_page = collections.defaultdict(lambda: ([], []))
    for k, f in enumerate((main, alt)):
        for s in f['systems']:
            by_page[s['page']][k].append(s)
    out = []; note = collections.Counter(); whole_from = {}; page_of = lambda x: int(re.match(r'p(\d+)', x)[1])
    for page in sorted(by_page):
        m, a = by_page[page]
        whole = whole_from[page] = taken_whole(m, a)
        if whole:
            agree = agreeing(m, a)
            out += a if whole == 'alt' else m
            was = taken_before(m[0], 'a', 'audiveris' + variants[0]) if m else 'audiveris' + variants[0]   # an earlier merge took it whole
            for x in (a if whole == 'alt' else []):         # the main reading's page stands as it is: no decision
                decisions.note(x, 'second-reading', 'a', was, 'audiveris' + variants[1], (was, 'audiveris' + variants[1]))
                decisions.note(x, 'second-reading', 'agreeing_bars', agree[0], agree[1], (was, 'audiveris' + variants[1]))
            note['pages_taken_whole_from_' + whole] += 1
            continue
        for x, y in zip(m, a):
            if page in twice and x['lengths'] != y['lengths']:
                x['length_other'] = [None if F(p) == F(q) else q for p, q in zip(x['lengths'], y['lengths'])]
            for sx, sy in zip(x['staves'], y['staves']):
                for i, (bx, by, cr) in enumerate(zip(sx['bars'], sy['bars'], cross(sx))):
                    doubts = doubted_there(bx, by)
                    if better_evidence(by, bx, heads and cr):
                        sx['bars'][i] = dict(by, audiveris_page='alt'); note['bars_from_alt'] += 1
                        # what the bar was until now, and the fusion it is taken from: what each decision rests on
                        origin = (taken_before(bx, 'a', taken_before(x, 'a', 'audiveris' + variants[0])), 'audiveris' + variants[1])
                        decisions.note(sx['bars'][i], 'second-reading', 'a', origin[0], origin[1], origin)
                        if bx['L'] != by['L']:     # its length is the other fusion's (the system's record is of the first)
                            decisions.note(sx['bars'][i], 'second-reading', 'L', bx['L'], by['L'], origin)
                        staff_taken(sx, sy, sx['bars'][i], bx, origin)
                    if doubts:
                        sx['bars'][i]['doubted_there'] = doubts
            out.append(x)
    # a system one fusion left out of the piece and the other did not is in the piece where the page taken has it
    there = {(s['page'], s['system']) for s in out}; aside = {}
    for f in (main, alt):
        for x in f.get('set_aside') or []:
            if (x['page'], x['system']) not in there:
                aside.setdefault((x['page'], x['system']), x)
    # the answers about what is one system that do not fit the staves are those that do not fit the ones the page was taken with
    unfit = {x: tops for f in (main, alt) for x, tops in (f.get('answers_not_fitting') or {}).items() if (whole_from.get(page_of(x)) == 'alt') == (f is alt)}
    rest = {k: v for k, v in main.items() if k != 'answers_not_fitting'}
    return dict(rest, systems=out, merge=dict(note), set_aside=[aside[k] for k in sorted(aside)], **(dict(answers_not_fitting=unfit) if unfit else {}))


def doubted_there(bx, by):
    """what the two fusions of a bar, and those merged into bx before, had taken where they could not settle it: [dict(reason, taken)],
    one for each such fusion. The review list names the bar where the fusion kept settled it otherwise (corrections.other_reading)"""
    return list(bx.get('doubted_there') or []) + [dict(reason=r, taken=copied(b.get('events') or [])) for b in (bx, by) for r in [doubted(b)] if r]


def read_twice(first, second, variant):
    """the pages the second fusion has another Audiveris reading of than the first (page -> folder of the reading). The
    reading that looks for cross noteheads (-heads) is no second reading of the lengths: none"""
    return {p for p, d in second.items() if d != first.get(p)} if variant != '-heads' else set()


class JoinAnswer(ValueError):
    """answers of answers.json "joins" (said) that cannot be done with the staves as they are found now"""
    def __init__(self, said, why):
        super().__init__(why); self.said = said


def hand_joined(groups, told, staves=(), pictured=()):
    """The systems of a page as the image shows them (lists of indices into staves), with those the user said are
    one system put together. told: the answers about this page, (answer, first, last) of the staves the image
    detector found on the page (pictured, staves.json, counted from 0 down the page) that are one system. The range
    holds those staves and any an engine added among them, or after the last of them up to the next staff the image
    detector found (or the foot of the page), or before the first of them down from the one above it (or the head of
    the page): a staff the image missed is named by the staves the image found around it. Such a staff alone does not
    bring its system into the range, though: at the foot of the system above, or at the head of the one below, it goes
    with the staves of its system the image found. An answer puts together
    the groups that lie wholly in its range; where they are one already, it does nothing. A group that reaches out
    of the range, or a range of staves the page does not have, cannot be done (JoinAnswer, said: the answers that are
    left out, laid_together): they were given for other systems than these. Answers whose ranges share staves are one range: three systems made one are two
    answers (0-3, 2-5), and a group 2-5 found whole lies in their range, not in either alone.
    -> (systems, the place of the first image system of each, how many image systems each holds)"""
    for said, a, b in told:
        if not 0 <= a <= b < len(pictured):
            raise JoinAnswer([said], f'answers.json "joins" {said!r}: the page has {len(pictured)} staves (counted from 0), '
                             f'not {a} to {b}')
    ranges = []                 # [answers, first, last], those that share staves put together
    for said, a, b in sorted(told, key=lambda t: (t[1], t[2])):
        if ranges and a <= ranges[-1][2]:
            ranges[-1] = [ranges[-1][0] + [said], ranges[-1][1], max(b, ranges[-1][2])]
        else:
            ranges.append([[said], a, b])
    together = set()            # i: group i is one system with group i - 1
    place = {id(x): k for k, x in enumerate(pictured)}; seen = [[place[id(staves[j])] for j in g if id(staves[j]) in place] for g in groups]
    for answers, a, b in ranges:
        said = ', '.join(repr(x) for x in answers)
        lo = mid_y(pictured[a - 1]) if a else -math.inf
        hi = mid_y(pictured[b + 1]) if b + 1 < len(pictured) else math.inf
        # a system goes by those of its staves the image found; one that has none, by where its staves stand
        within = [[a <= k <= b for k in ks] if ks else [lo < mid_y(staves[j]) < hi for j in g] for g, ks in zip(groups, seen)]
        out = [i for i, w in enumerate(within) if any(w) and not all(w)]
        if out:
            raise JoinAnswer(answers, f'answers.json "joins" {said}: the system of staves {groups[out[0]][0]}-{groups[out[0]][-1]} '
                             f'(as found on the page now) reaches out of staves {a}-{b}; say again which systems are one')
        inside = [i for i, w in enumerate(within) if all(w)]
        # every staff of the page is in one group (group_systems cuts the staves top down into groups, joined_groups
        # puts neighbours together) and staff a is in the range: some group reaches into it, whole or not
        assert inside, (said, groups)
        together |= set(inside[1:])
    out, first, count = [], [], []
    for i, idx in enumerate(groups):
        if out and i in together:
            out[-1] = out[-1] + list(idx); count[-1] += 1
        else:
            out.append(list(idx)); first.append(i); count.append(1)
    return out, first, count


def laid_together(groups, told, staves, pictured, cuts, left):
    """the systems of a page with all the user said of them (hand_joined, system_cuts.cut) -> (systems, first, count, lower). An answer that does not
    fit the staves found now is left out, not the run stopped: the answer that settles it is read only after this step. left: {the answer: the
    height of the staves it names, those the page has} is filled, and the run stops once to say so (kept.py)"""
    def leave(xs, of):
        for x in xs:
            left[x] = [pictured[k]['lines'][0] for k in range(of[x][0], of[x][1] + 1) if k < len(pictured)]
    while True:
        try:
            made = hand_joined(groups, told, staves, pictured); break
        except JoinAnswer as e:
            leave(e.said, {x: (a, b) for x, a, b in told}); told = [t for t in told if t[0] not in e.said]
    if rules.on('cut-answered'):
        off = [(x, k) for x, k in cuts if k >= len(pictured)]; leave([x for x, _ in off], {x: (k, k) for x, k in off}); cuts = [c for c in cuts if c not in off]
        if cuts:
            return system_cuts.cut(*made, cuts, staves, pictured)
    return *made, set()


def joins_held(joins, image_groups, idx, number=lambda j: j):
    """the decisions of join-groups about the system of staves idx: one for every join of groups it holds, also where
    the user joined it further (answers.json "joins"). before: the groups of staves the image shows that the join put
    together, each as the first and last of its staves the image detector found (number: their place down the page,
    counted from 0, the form of answers.json "joins"); after: how many staves each brought. A system left out whole
    (system_columns finds no bars for it) is in no system made, and its joins are recorded nowhere"""
    def span(g):
        k = [number(j) for j in g if number(j) is not None]
        return [k[0], k[-1]] if k else None
    return [('join-groups', 'joined', [span(g) for g in image_groups if set(g) <= set(J)], joins[J],
             ('image:barlines', 'image:staves')) for J in joins if set(J) <= set(idx)]


def joins_of(answers, page):
    """answers.json "joins": ["p5.st0-5", ...] (the staves of page 5 from the first to the sixth are one system; in another
    form it does not come here: answer_form.py) -> the answers about this page, (answer, first, last)"""
    said = [(j, *map(int, re.fullmatch(JOINS, j).groups())) for j in (answers or {}).get('joins') or []]
    return [(j, first, last) for j, p, first, last in said if p == page]


def system_usual(col_votes, h_len, before, made):
    """the usual length of a system: the one most of its bars have (by the vote of each column, col_votes, homr's
    length h_len breaking a tie); in a system where no two bars have the same length, and in one where no staff
    shows a length, the usual length of the system before (usual-carried, its decision appended to made)"""
    usual = collections.Counter(top(v, h_len[c]) for c, v in enumerate(col_votes) if v)
    own_usual = max(usual, key=lambda L: usual[L]) if usual else F(0)
    if before and rules.on('usual-carried') and (not usual or (max(usual.values()) < rules.value('usual-carried', 'same_length') and len(usual) > 1)):
        if before != own_usual:     # no two bars of the system have the same length: nothing is usual in it
            made.append(('usual-carried', 'length', own_usual, before, ('audiveris', 'homr', 'other-systems')))
        return before
    return own_usual


def is_breve(eh, ea, L, others, said=False):
    """homr has no note longer than a whole note: a whole note it reads alone in a bar twice as long is a breve, read
    as the longest note it knows (breve). Only where Audiveris reads no note in the bar (ea; where it does, the bar
    is a whole note and a rest homr missed: its reading stands), and where another part fills the eight quarters
    with several notes (others: the other readings of the bar's column; the length is not this bar's own doing).
    Where the user gave the bar its length (said), that answer is evidence enough (breve-answered)."""
    return bool(eh and len(eh) == 1 and not eh[0]['rest'] and F(eh[0]['onset']) == 0 and F(eh[0]['dur']) == rules.value('breve', 'whole')
                and L == rules.value('breve', 'bar') and not (ea and notes_of(ea)) and rules.on('breve')
                and (said and rules.on('breve-answered') or any(len(b) > 1 and notes_of(b) and fill_of(b) == L for b in others)))


def with_engine_staves(staves, extra):
    """the staves of a page, top down, with a five-line staff an engine measured where the image detector found none
    (staff-from-engine) -> (staves, the id of each staff so added)"""
    staves = sorted(staves, key=mid_y)
    added = []
    for x in extra:
        if rules.on('staff-from-engine') and staves and all(abs(mid_y(x) - mid_y(s)) > rules.value('staff-from-engine', 'apart') * s['spacing'] for s in staves):
            staves.append(x); added.append(id(x))
    return sorted(staves, key=mid_y), added


def joined_groups(groups, staves, binimg):
    """the groups of staves of a page (group_systems), two neighbours joined where they are one system (join-groups)
    -> (groups, {joined group: the sizes of the groups it was put together from})"""
    # Some scores draw no line down the left edge between the voices and the keyboard. Two neighbouring groups
    # are still one system when their bar lines stand at the same places and they are no further apart than
    # staves inside a system are.
    merged = []; joins = {}
    # how far apart staves inside a system are on this page, for two groups of one staff each that show none
    page_inner = [staves[b]['lines'][0] - staves[a]['lines'][4] for g in groups for a, b in zip(g, g[1:])]
    for idx in groups:
        if merged and rules.on('join-groups'):
            up = merged[-1]
            e1 = image_barlines(binimg, [staves[j] for j in up]); e2 = image_barlines(binimg, [staves[j] for j in idx])
            sp = staves[idx[0]]['spacing']
            gap = staves[idx[0]]['lines'][0] - staves[up[-1]]['lines'][4]
            inner = [staves[b]['lines'][0] - staves[a]['lines'][4] for g in (up, idx) for a, b in zip(g, g[1:])] or page_inner
            # bar lines inside the line (the left edge is not one); one may be missed in either group, and a
            # staff on its own shows stems as bar lines that a group of staves does not
            b1, b2 = sorted(([a for a, _ in e[1:]] for e in (e1 or [], e2 or [])), key=len)
            same = sum(any(abs(x - y) <= rules.value('join-groups', 'same_x') * sp for y in b2) for x in b1)
            if len(b1) >= rules.value('join-groups', 'bar_lines') and same == len(b1) \
                    and len(b2) - len(b1) <= max(1, int(len(b1) * rules.value('join-groups', 'count_apart'))) \
                    and inner and gap <= rules.value('join-groups', 'gap') * max(inner):
                joins[tuple(up + idx)] = joins.pop(tuple(up), [len(up)]) + [len(idx)]
                merged[-1] = up + idx; continue
        merged.append(list(idx))
    return merged, joins


def notes_by_bar(events):
    """x of homr's notes of one staff, one list per bar, left to right"""
    by = collections.defaultdict(list)
    for e in events:
        by[e['bar']].append(e['pos'][0])
    return [by[k] for k in sorted(by)]


def bar_lines_in_gaps(ext, lines, bars):
    """homr's bar extents ext with each bar line between two bars moved onto the one image bar line (x in lines)
    that stands in the gap between the notes of the two bars (the last note of the one, the first of the next, over
    every staff in bars, the x of its notes per bar). Where the gap holds no image bar line, or more than one (a double
    bar line, a repeat sign, or a stem taken for a bar line: which is the bar line is not known), or the gap is none
    (homr's next bar starts left of the end of the one before: its bars are in doubt), the bar line stays where it is;
    the last two are said. -> (extents, what is said)"""
    cuts = [ext[0][0]] + [b for _, b in ext[:-1]] + [ext[-1][1]]
    said = []
    for c in range(len(ext) - 1):
        if not bars:
            break
        lo = max(max(b[c]) for b in bars); hi = min(min(b[c + 1]) for b in bars)
        if hi <= lo:
            said.append(f"bar line {c + 1}: homr's bar {c + 2} starts left of the end of bar {c + 1} ({hi:.0f} < {lo:.0f}), "
                        'no image bar line taken')
            continue
        inside = [x for x in lines if lo < x < hi]
        if len(inside) == 1:
            cuts[c + 1] = inside[0]
        elif len(inside) > 1:
            said.append(f"bar line {c + 1}: {len(inside)} image bar lines between homr's bars "
                        f"({', '.join(f'{x:.0f}' for x in inside)}), none taken")
    return [(a, b) for a, b in zip(cuts[:-1], cuts[1:])], said


def columns_of(n, idx, staves, A, H, binimg, span, sp):
    """a reading of the system with n bars, for the number the user gave (count-answered): Audiveris's, else homr's, else the bar lines of the image
    -> (extents, whether they are homr's own, whose), or None"""
    a = collections.Counter(tuple(A[j]['extents']) for j in idx if j in A and len(A[j]['extents'] or ()) == n and not out_of_order(A[j]['extents'], sp))
    if a:
        return list(a.most_common(1)[0][0]), False, 'audiveris'
    h = next((j for j in idx if j in H and len({e['bar'] for e in H[j]['events']}) == n), None)
    if h is not None:
        return own_extents(H[h]['events'], span), True, 'homr'
    lines = image_barlines(binimg, [staves[j] for j in idx], [])
    return (lines, False, 'image:barlines') if lines and len(lines) == n else None


def bars_counted(idx, staves, A, H, binimg):
    """how many bars each reading has in this system, every number once: {'audiveris': [3, 4], 'homr': [4], 'image:barlines': [5]}. For a number the user gave that
    none of them can be taken for (columns_of)"""
    lines = image_barlines(binimg, [staves[j] for j in idx], [])
    return {'audiveris': sorted({len(A[j]['extents']) for j in idx if j in A and A[j]['extents']}), 'homr': sorted({len({e['bar'] for e in H[j]['events']}) for j in idx if j in H}), 'image:barlines': [len(lines)] if lines else []}


def system_columns(idx, staves, A, H, binimg, made, count=None):
    """the bar columns of one system (staves idx) from the engines' readings A, H and the bar lines in the image:
    bar-count, image-bar-lines; their decisions appended to made -> (extents or None where the system is left out
    (no engine read it), whether they are homr's own, the conflict to report). count: how many bars the user says it has"""
    # bar columns of the system
    ext = None; conflict = None; own = False
    lean = []          # what image_barlines says of bar lines leaning as far as it looks (said once)
    sp = staves[idx[0]]['spacing']
    span = dict(x0=min(staves[j]['x0'] for j in idx), x1=max(staves[j]['x1'] for j in idx))     # the system's
    # Audiveris's bars where they run one after the other (bar-order); otherwise they are no reading of the bar lines
    cands = collections.Counter(tuple(A[j]['extents']) for j in idx if j in A and A[j]['extents']
                                and not (rules.on('bar-order') and out_of_order(A[j]['extents'], sp)))
    dropped = {tuple(A[j]['extents']) for j in idx if j in A and A[j]['extents']} - set(cands)
    told = None                         # a reading left out is said, not dropped silently
    if dropped and rules.on('bar-order'):
        for d in sorted(dropped):
            made.append(('bar-order', 'extents', [list(e) for e in d], None, ('audiveris',)))
        told = ("bar extents: audiveris's bars of this system are out of order (" + out_of_order(list(sorted(dropped)[0]), sp)
                + '), not taken: check the bars against the page')
    if cands:
        ext = list(cands.most_common(1)[0][0])
    h_counts = collections.Counter(len({e['bar'] for e in H[j]['events']}) for j in idx if j in H)
    if h_counts:
        top = h_counts.most_common()
        tied = len(top) > 1 and top[0][1] == top[1][1]      # homr's staves count the bars differently, as many each way
        n = top[0][0]
        ref = next(j for j in idx if j in H and len({e['bar'] for e in H[j]['events']}) == n)
        ext_h = own_extents(H[ref]['events'], span)
        if ext is None:
            # homr is all there is: its bars stand, the first count of the tie among them (no evidence for it)
            ext = ext_h; own = True
            if tied:
                conflict = f'bar count: homr\'s staves count {" and ".join(str(c) for c, _ in top[:2])} as often -> kept {len(ext)}'
        elif tied and rules.on('bar-count'):
            # no count of homr's is a majority: nothing to set against Audiveris's; the staves still disagree, so
            # the system says so even where Audiveris' count is one of the tied ones
            conflict = (f'bar count: audiveris {len(ext)}, homr\'s staves {" and ".join(str(c) for c, _ in top[:2])} '
                        f'as often -> kept {len(ext)}')
        elif len(ext_h) != len(ext) and rules.on('bar-count'):
            # the engines count the bars of this system differently: count the bar lines in the image
            ext_i = image_barlines(binimg, [staves[j] for j in idx], lean)
            ni = len(ext_i) if ext_i else None
            singles = [len({e['bar'] for e in H[j]['events']}) for j in idx if j in H and not (j in A and A[j]['kind'] == 'keyboard')]
            if len(singles) > rules.value('bar-count', 'independent_staves'):
                # more staves than needed: those of the count most of them read, when one count is read most
                sc = collections.Counter(singles).most_common()
                singles = [] if len(sc) > 1 and sc[0][1] == sc[1][1] else [n for n in singles if n == sc[0][0]]
            note = f'bar count: audiveris {len(ext)}, homr {len(ext_h)}, image {ni}'
            # homr reads every staff on its own: three or more staves with the same count are independent
            # observations; otherwise the image count decides between the two engines
            if (len(singles) >= rules.value('bar-count', 'independent_staves') and len(set(singles)) == 1) or ni == len(ext_h):
                made.append(('bar-count', 'ncol', len(ext), len(ext_h), ('audiveris', 'homr', 'image:barlines')))
                # homr's count comes with homr's bar lines: the rule decides both
                made.append(('bar-count', 'extents', [list(e) for e in ext], [list(e) for e in ext_h], ('audiveris', 'homr', 'image:barlines')))
                ext = ext_h; own = True
            conflict = note + f' -> kept {len(ext)}'
    if ext and count:
        found = (ext, own, None) if len(ext) == count else columns_of(count, idx, staves, A, H, binimg, span, sp)
        if found and found[2]:
            made.append(('count-answered', 'extents', [list(e) for e in ext], [list(e) for e in found[0]], ('answers', found[2])))
        if found:
            # settled by the answer; whose bars they are goes to put_in (bar_counts.py)
            count_from = found[2] or ('homr' if own else 'audiveris'); ext, own = found[:2]; conflict = None; made.append(('count-answered', 'from', None, count_from, ('answers', count_from)))
    if own:
        # homr gives no bar lines: own_extents puts them between its notes. Where the image shows as many bars,
        # the bar lines measured there are the exact ones.
        ext_i = image_barlines(binimg, [staves[j] for j in idx], lean)
        if ext_i and len(ext_i) == len(ext) and rules.on('image-bar-lines'):
            if [list(e) for e in ext_i] != [list(e) for e in ext]:
                made.append(('image-bar-lines', 'extents', 'homr', 'image', ('homr', 'image:barlines')))
            ext = ext_i
        elif ext_i and len(ext_i) != len(ext) and rules.on('bar-line-gap'):
            # the image shows more or fewer bar lines than homr's bars: each of homr's bar lines goes onto the one the
            # image shows between the notes of the two bars, where there is exactly one
            bars = [notes_by_bar(H[j]['events']) for j in idx if j in H and len({e['bar'] for e in H[j]['events']}) == len(ext)]
            new, said = bar_lines_in_gaps(ext, [b for _, b in ext_i[:-1]], bars)
            if new != ext:
                made.append(('bar-line-gap', 'extents', [list(e) for e in ext], [list(e) for e in new], ('homr', 'image:barlines')))
                ext = new
            if said:
                conflict = (conflict + '; ' if conflict else '') + '; '.join(said)
    if ext and rules.on('first-column'):
        # the first bar begins where the system does. Audiveris measures it from one staff, and a staff that sets in
        # later on the page (a bent or pale left edge) would leave the first notes of the others in no bar.
        early = [e['pos'][0] for j in idx if j in H for e in H[j]['events'] if not e.get('rest') and span['x0'] <= e['pos'][0] < ext[0][0]]
        if early:
            new = [(span['x0'], ext[0][1])] + ext[1:]
            made.append(('first-column', 'extents', [list(e) for e in ext], [list(e) for e in new], ('homr', 'image:staves')))
            ext = new
    if lean:
        conflict = (conflict + '; ' if conflict else '') + lean[0]      # the first: both calls look at the same system
    if ext is not None and out_of_order(ext, sp):
        # not made right here (no clamping, no sorting): the system says so, and the review lists it
        conflict = (conflict + '; ' if conflict else '') + 'bar extents: ' + out_of_order(ext, sp)
    if told:
        conflict = told + ('; ' + conflict if conflict else '')
    if ext is None:
        # A system no engine read is left out. unread-system (kept it as empty bars counted in the image) was removed:
        # it decided nothing in any of the 233 jobs of 001-207, with the model or without; restore it (de71914) when a
        # score has a system neither engine reads and the bar numbers after it go wrong.
        return None, own, conflict
    return ext, own, conflict


def read_apart(parts, staves, A, H, binimg):
    """the systems the user put together to one (parts: the staves of each), as they are read each by itself, where they have not the same number of bars:
    [dict(staves=how many, bars=how many)], from the top; bars is None where no engine read it. [] where all have the same, which is what one system has"""
    out = []
    for part in parts:
        ext = system_columns(part, staves, A, H, binimg, [])[0]; out.append(dict(staves=len(part), bars=ext and len(ext)))
    return out if len({x['bars'] for x in out} - {None}) > 1 else []


def in_no_bar(events, bars, ext, pos):
    """homr's notes of a staff (the pos-th of its system) that homr_bars could put in no bar, for the system's notes: said,
    not dropped in silence. -> [the sentence] or []"""
    lost = [e for e in events if not e['rest'] and not any(xa <= e['pos'][0] < xb for xa, xb in ext)]
    if not lost or sum(map(len, bars)) == len(events):      # put by homr's own measures: every note is in a bar
        return []
    return [f'staff {pos + 1}: notes homr read outside every bar of the system are not in the output ({len(lost)}): {bar_text.text(lost)}']


def endings_over(a, A, idx):
    """the brackets of endings Audiveris read over each bar of this staff's system, over whichever of its staves they stand. Where its
    system is not one here (staves of it stand in another), the staff's own only: which system the others belong to is not known"""
    if 'system_endings' in a and all(j in idx for j, x in A.items() if x['system'] == a['system']):
        return a['system_endings']
    return [r[2] for r in a['repeats']]


def fuse_page(job_work, page, staves_all, octave_votes, shifts, carry=None, told=(), shift_by=None, misread=(), answers=None, counts=None, cuts=(), left=None):
    import cv2
    shift_by = shift_by or {}           # the rule that gave each slot its octave (run)
    staves, added = with_engine_staves(staves_all, audiveris_staves(job_work, page))
    # staves.json is measured on the straightened page when staves.py made one (x is the same in both)
    rect = os.path.join(job_work, 'rect', f'p-{page:03d}.png')
    img = cv2.imread(rect if os.path.exists(rect) else os.path.join(job_work, 'pages', f'p-{page:03d}.png'), 0)
    A = read_audiveris(job_work, page, staves)
    H = read_homr(job_work, page, staves)
    systems = []
    groups, binimg = group_systems(img, staves)
    image_groups = groups
    merged, joins = joined_groups(groups, staves, binimg)
    groups, first_group, by_hand, lower = laid_together(merged, told, staves, staves_all, cuts, {} if left is None else left)
    number = {id(x): k for k, x in enumerate(staves_all)}     # a staff's place down the page as the image detector found it
    counts = counts or {}               # how many bars a system has, as the user says (by its place on the page)
    for si, idx in enumerate(groups):
        made = []                   # decisions about the system, noted on it once it is made: (rule, field, before, after, from)
        ext, own, conflict = system_columns(idx, staves, A, H, binimg, made, counts.get(si))
        if ext is None:
            continue
        ncol = len(ext)
        rows = []; outside = []
        for pos, j in enumerate(idx):
            a = A.get(j); h = H.get(j)
            a_bars = a['bars'] if a and len(a['bars']) == ncol else None
            h_bars = homr_bars(h['events'], ext, own) if h else None
            outside += in_no_bar(h['events'], h_bars, ext, pos) if h else []
            slot = (page, si, pos)
            # a bar the image shows to hold only the sign 'repeat the bar before' has no reading of its own: what the
            # engines make of the sign (nothing, a rest, made-up notes) is set aside, and the bar is filled from the
            # bar before it (repeat_signs)
            st = staves[j]
            sign = [rules.on('repeat-sign') and repeat_glyph(img, st['lines'][0], st['lines'][4], xa, xb, st['spacing']) for xa, xb in ext]
            aside = collections.defaultdict(list)        # what was set aside, by bar: noted on the bar once it is made
            if any(sign):
                for k, bs in (('audiveris', a_bars), ('homr', h_bars)):
                    for c, g in enumerate(sign):
                        if g and bs and bs[c]:
                            aside[c].append((k, bs[c]))
                a_bars = a_bars and [[] if g else b for b, g in zip(a_bars, sign)]
                h_bars = h_bars and [[] if g else b for b, g in zip(h_bars, sign)]
            rows.append(dict(staff=j, slot=slot, a=a, h=h, a_bars=a_bars, h_bars=h_bars, sign=sign, aside=aside))
        sysrec = dict(page=page, system=si, ncol=ncol, staves=[], lengths=[], length_by=[], repeats=[], endings=[], conflicts=[])
        # the place of its first group of staves as the image shows them (no longer read: answers.json "joins" names staves)
        sysrec['group'] = first_group[si]
        for whose in [y for rule, field, _, y, *_ in made if (rule, field) == ('count-answered', 'from')]:
            sysrec['count_from'] = whose                 # whose reading has as many bars as the user says
        if counts.get(si) and 'count_from' not in sysrec:
            sysrec['count_read'] = bars_counted(idx, staves, A, H, binimg)          # none has: what they have instead, for the reply
        if idx[0] in lower:
            sysrec['cut_by_hand'] = True                 # the user said it is a system of its own (answers.json "cuts")
            made.append(('cut-answered', 'system', None, 'cut', ('answers', 'image:staves')))
        if by_hand[si] > 1:
            sysrec['joined_by_hand'] = by_hand[si]      # the user said these systems are one (answers.json "joins")
            parts = merged[first_group[si]:first_group[si] + by_hand[si]]; apart = read_apart(parts, staves, A, H, binimg)
            if apart and sum(parts, []) == list(idx):       # (not where another answer cuts the system they were put together to)
                sysrec['read_apart'] = apart             # they have not the same number of bars: said in the reply and in report.md (system_cuts.apart)
        if tuple(idx) in joins:
            sysrec['joined'] = joins[tuple(idx)]          # the sizes of the groups of staves this system was put together from
        if conflict:
            sysrec['conflicts'].append(conflict)
        sysrec['conflicts'] += outside
        made += joins_held(joins, image_groups, idx, lambda j: number.get(id(staves[j])))
        made += [('staff-from-engine', 'staff', None, pos, ('audiveris', 'image:staves')) for pos, j in enumerate(idx) if id(staves[j]) in added]
        # What belongs to the whole system (the length of a bar, the key, a fermata) is decided by the staves
        # together: each staff gives one vote to every value one of its readings shows, the value most staves show
        # wins (staff_vote). One engine's mistake repeated on several staves then counts once per staff, and a staff
        # where either engine is right supports the right value.
        col_votes = [staff_vote([{fill_of(bars[c]) for bars in (r['a_bars'], r['h_bars']) if bars and bars[c] and notes_of(bars[c])}
                                 for r in rows]) for c in range(ncol)]
        # among lengths that equally many staves show, the one homr reads (the engine that is right more often)
        h_len = [collections.Counter(fill_of(r['h_bars'][c]) for r in rows if r['h_bars'] and r['h_bars'][c] and notes_of(r['h_bars'][c]))
                 for c in range(ncol)]
        h_len = [x.most_common(1)[0][0] if x else None for x in h_len]
        # the system's usual length: the one most of its bars have; in a system where no two bars have the same
        # length, and in one where no staff shows a length, the usual length of the system before
        before = (carry or {}).get('usual')
        usual = system_usual(col_votes, h_len, before, made)
        if carry is not None and usual:
            carry['usual'] = usual
        # the metre each engine has in force at each bar (the last time signature it read), as most staves have it
        def metre(per_staff):
            c = collections.Counter(tuple(t) for t in per_staff if t)
            return list(c.most_common(1)[0][0]) if c else None
        metre_a = [metre([r['a']['time'][c] for r in rows if r['a'] and r['a_bars'] and len(r['a']['time']) == ncol])
                             for c in range(ncol)]
        # not a time signature read on the page: homr always writes one, and works its upper number out from the length
        # most of its own bars have (only the lower one may be read)
        metre_h = [metre([e.get('time') for r in rows if r['h_bars'] for e in (r['h_bars'][c] or [])[:1]])
                             for c in range(ncol)]
        sysrec['metre_a'], sysrec['metre_h'] = metre_a, metre_h
        in_force = lambda c: {F(4 * t[0], t[1]) for t in (metre_a[c], metre_h[c]) if t}
        # which readings show a length together: the staves of one keyboard part are one witness (an engine reads the
        # two hands as one part, with one count of the bar), every other staff is its own
        def part(i):
            kb = lambda k: 0 <= k < len(rows) and bool(rows[k]['a']) and rows[k]['a'].get('kind') == 'keyboard'
            hp = lambda k: rows[k]['h']['events'][0]['bar'][0] if 0 <= k < len(rows) and rows[k]['h'] and rows[k]['h']['events'] else None
            while i and ((kb(i) and kb(i - 1)) or (hp(i) is not None and hp(i) == hp(i - 1))):
                i -= 1
            return i
        def shown(c, eng):
            """{length: parts whose reading by this engine shows it at bar c}"""
            out = collections.defaultdict(set)
            for i, r in enumerate(rows):
                b = r[eng] and r[eng][c]
                if b and notes_of(b):
                    out[fill_of(b)].add(part(i))
            return out
        cols = [dict(votes=col_votes[c], homr=h_len[c], a=shown(c, 'a_bars'), h=shown(c, 'h_bars'), in_force=in_force(c), printed=F(4 * metre_a[c][0], metre_a[c][1]) if metre_a[c] else None,
                     rests=collections.Counter(F(e['dur']) for r in rows for bs in (r['a_bars'], r['h_bars']) if bs and bs[c]
                                               for e in bs[c] if e.get('whole_rest') and F(e['dur']) > 0))
                for c in range(ncol)]
        given = breves.said_of(answers, page, si)               # the lengths the user gave
        for c, x in enumerate(bar_lengths(cols, usual, before)):
            if x['counted'] != x['count']:
                made.append(('usual-length', 'length', x['counted'], x['count'], ('audiveris', 'homr', 'other-staves'), c))
            L, by = (given[c], 'answer') if c in given else (x['length'], x['by'])
            if by == 'rest-length':
                sysrec.setdefault('rest_lengths', []).append(c)
            sysrec['length_by'].append(by)
            sysrec['lengths'].append(L)
            if by and by != 'answer' and L != x['count']:
                made.append((by, 'length', x['count'], L, decisions_from[by], c))
            rs = re_ = by_a = 0
            for r in rows:
                if r['a'] and r['a_bars']:
                    rs += r['a']['repeats'][c][0]; re_ += r['a']['repeats'][c][1]; by_a += r['a']['repeats'][c][1]
                if r['h_bars'] and r['h_bars'][c]:
                    rs += r['h_bars'][c][0]['repeat'][0]; re_ += r['h_bars'][c][-1]['repeat'][1]
            if rules.on('repeat-end-unseen') and re_ >= BAR.repeat_needed(len(rows)) and by_a in (0, re_) \
                    and end_unseen(img, [staves[r['staff']] for r in rows], ext[c][1]):
                sysrec.setdefault('ends_unseen', []).append(c)          # played as read, and asked about
            sysrec['repeats'].append((rs, re_))
            # endings (volta brackets) that an engine sees starting over this bar, by number
            ends = {n for r in rows if r['a'] and r['a_bars'] for n, t in endings_over(r['a'], A, idx)[c] if t == 'start'} | \
                   {n for r in rows if r['h_bars'] and r['h_bars'][c] for e in r['h_bars'][c] for n, t in e.get('endings', ()) if t == 'start'}
            sysrec['endings'].append(sorted(ends))
        for r in rows:
            shift = shifts.get(r['slot'], 0) if shifts is not None else 0
            a_oct = r['a']['clef'][2] if r['a'] and r['a']['clef'] else None
            bars = []
            octave = {}                                     # engine -> the shift its reading of this staff got
            for c in range(ncol):
                L = sysrec['lengths'][c]
                ea = r['a_bars'][c] if r['a_bars'] else None
                eh = r['h_bars'][c] if r['h_bars'] else None
                why = []                    # (rule, engine, reading before, after, from): noted on the bar once it is made
                if eh is not None and shift:
                    eh = [octaves(e, shift) for e in eh]
                    if eh:
                        octave['homr'] = shift
                # Audiveris misses the small 8 of an octave clef on some pages, or the whole clef (its notes are then
                # at written pitch): bring those to the slot's usual reading
                da = shift - (a_oct or 0) if shifts is not None and r['slot'] in shifts else 0
                if ea is not None and da:
                    ea = [octaves(e, da) for e in ea]
                    if ea:
                        octave['audiveris'] = da
                others = [b[c] for q in rows if q is not r for b in (q['a_bars'], q['h_bars']) if b and b[c]]; filled = is_breve(eh, ea, L, others)
                if filled or is_breve(eh, ea, L, others, c in given):
                    why.append(('breve' if filled else 'breve-answered', 'homr', eh, [dict(eh[0], dur=type(eh[0]['dur'])(L))], ('homr', 'audiveris', 'other-staves' if filled else 'answers')))
                    eh = why[-1][3]
                if eh is not None and not eh and ea and rules.on('homr-silent'):
                    why.append(('homr-silent', 'homr', eh, None, ('homr', 'audiveris')))
                    eh = None                       # homr has nothing in this bar: no reading, not an empty one
                if eh and rules.on('undot'):
                    why.append(('undot', 'homr', eh, undot(img, eh, L, staves[r['staff']]['spacing']), ('homr', 'image:dots')))
                    eh = why[-1][3]
                heads = [x for x in (cross_head(img, e['pos'][0], e['pos'][1], staves[r['staff']]['spacing'])
                                     for e in eh or [] if not e['rest'] and e.get('pos')) if x is not None]
                # from here on the two readings stay as they are (frozen.py): what is adopted is a copy (decide)
                bars.append(dict(a=freeze(ea), h=freeze(eh), a_key=r['a']['keys'][c] if r['a'] and r['a_bars'] else None,
                                 L=L, heads=(sum(heads), len(heads)),
                                 again=bool(r['sign'][c] or r['a_bars'] and r['a']['again'][c]), sign=r['sign'][c]))
                for k, evs in r['aside'].get(c, ()):
                    decisions.reading(bars[-1], 'repeat-sign', k, evs, [], (k, 'image:repeat-sign'))
                for rule, k, old, new, origin in why:
                    decisions.reading(bars[-1], rule, k, old, new, origin)
            ca, ch = (r['a'] or {}).get('clef'), (r['h'] or {}).get('clef')
            clef = ca or ch
            kinds = {x['kind'] for x in (r['a'], r['h']) if x and x['kind']}
            key = r['a']['key'] if r['a'] else (r['h']['events'][0]['key'] if r['h'] and r['h']['events'] else 0)
            hk = collections.Counter(e['key'] for e in (r['h'] or {}).get('events') or [] if e.get('key') is not None)
            sysrec['staves'].append(dict(staff=r['staff'], slot=r['slot'], clef=clef, bars=bars, key=key, a_oct=a_oct,
                                         key_h=hk.most_common(1)[0][0] if hk else None,
                                         clef_h=ch if ca and ch and ca[0] != ch[0] else None,
                                         shift=shift,
                                         kind='keyboard' if 'keyboard' in kinds else 'single',
                                         engines=[n for n, x in (('audiveris', r['a_bars']), ('homr', r['h_bars'])) if x],
                                         y=mid_y(staves[r['staff']]), x0=staves[r['staff']]['x0'],
                                         spacing=staves[r['staff']]['spacing'],
                                         top=staves[r['staff']]['lines'][0], bottom=staves[r['staff']]['lines'][4],
                                         eight=eight_under_clef(img, staves[r['staff']]) if shifts is None else None))
            if 'read_apart' in sysrec and r['a'] and not r['h'] and not r['a_bars']:
                sysrec['staves'][-1]['fits_no_bars'] = True          # its one reading has another number of bars than the system now
            if misread and tuple(r['slot']) in misread:
                st = sysrec['staves'][-1]; read = st['clef']; st.update(clef=list(TREBLE), clef_h=None, clef_read=read)
                decisions.note(st, 'clef-other-systems', 'clef', read, st['clef'], ('homr', 'other-systems'))
            for k, d in octave.items():     # the octave is the slot's: one decision for the staff of this system
                decisions.note(sysrec['staves'][-1], shift_by.get(r['slot'], 'octave-vote'), k[0] + '.octave', 0, d, (k, 'other-systems'))
        sysrec['extents'] = ext
        for rule, field, x, y, origin, *col in made:
            decisions.note(sysrec, rule, field, x, y, origin, col=col[0] if col else None)
        times = collections.Counter(tuple(t) for r in rows if r['a'] and r['a_bars'] for t in r['a']['time'] if t)
        sysrec['time'] = list(times.most_common(1)[0][0]) if times else None
        systems.append(sysrec)
    if systems:
        systems[0]['conflicts'] += readings.movement_trouble(job_work, page)
    return systems


decisions_from = {'both-read-length': ('audiveris', 'homr', 'other-staves'),
                  'cut-to-metre': ('audiveris', 'homr', 'other-staves', 'time-signature'),
                  'single-reading-length': ('audiveris', 'homr', 'other-staves', 'time-signature'),
                  'rest-length': ('audiveris', 'homr', 'other-systems', 'time-signature')}


def lengths_from_later(systems):
    """Bars in which every part rests and to which nothing before them or in their system gave a length (the piece
    opens on a system no engine reads anything in) are as long as most bars of the first later system that shows
    lengths; four quarters where the whole piece shows none. -> the number of bars set"""
    def usual(s):
        ls = [F(L) for c, L in enumerate(s['lengths']) if F(L) > 0 and c not in (s.get('rest_lengths') or ())]
        return max(set(ls), key=ls.count) if ls else None
    n = 0
    for i, s in enumerate(systems):
        for c in s.get('rest_lengths') or ():
            if not F(s['lengths'][c]):
                L = next((u for u in map(usual, systems[i + 1:]) if u), F(4))
                decisions.note(s, 'rest-length', 'length', s['lengths'][c], L, ('other-systems',), col=c)
                s['lengths'][c] = L; n += 1
                for st in s['staves']:
                    st['bars'][c]['L'] = L
    return n


def valid(events, L):
    return fill_of(events) == L or not notes_of(events)


def decide(system):
    """choose one reading per staff and bar; adds 'events', 'status', 'source' to every bar. 'events' is a copy of the
    reading chosen: the corrections change it, never the readings"""
    ncol = system['ncol']
    pending = []
    for c in range(ncol):
        for st in system['staves']:
            b = st['bars'][c]; L = b['L']
            ea, eh = b['a'], b['h']
            if not ea and not eh:           # no engine read a sign in this bar, not even a rest: unread, not silent
                b.update(events=[], status='missing', source=None, uncertain=True); continue
            if ea is None or eh is None:
                ev = ea if ea is not None else eh
                b.update(events=copied(ev), status='single' if valid(ev, L) else 'single-invalid',
                         source='audiveris' if ea is not None else 'homr', uncertain=not valid(ev, L)); continue
            na, nh = notes_of(ea), notes_of(eh)
            if na == nh:
                src = 'audiveris' if valid(ea, L) or not valid(eh, L) else 'homr'
                b.update(events=copied(ea if src == 'audiveris' else eh), status='agree', source=src); continue
            va, vh = valid(ea, L) and bool(na), valid(eh, L) and bool(nh)
            if va != vh and rules.on('length'):
                b.update(events=copied(ea if va else eh), status='rule-length', source='audiveris' if va else 'homr')
                decisions.note(b, 'length', 'source', None, b['source'], ('audiveris', 'homr')); continue
            # neither reading has notes that fill the bar: a whole-bar rest one engine saw stands against notes of the
            # other that do not add up (a rest sign taken for a note, notes made up on an empty staff)
            ra, rh = bool(ea) and not na, bool(eh) and not nh
            if ra != rh and not (va or vh) and rules.on('rest-or-notes'):
                b.update(events=copied(ea if ra else eh), status='rule-length', source='audiveris' if ra else 'homr')
                decisions.note(b, 'rest-or-notes', 'source', None, b['source'], ('audiveris', 'homr')); continue
            pending.append((c, st))
    for c, st in pending:
        b = st['bars'][c]; ea, eh = b['a'], b['h']
        na, nh = notes_of(ea), notes_of(eh)
        # a note another staff has at the same moment supports the reading that holds it (voices are often doubled
        # by the accompaniment or by each other); only notes BOTH engines read on that other staff count, so that
        # one engine's misreading of the rhythm in several staves cannot support itself
        others = set()
        for o in system['staves']:
            ob = o['bars'][c]
            if o is st or ob['a'] is None or ob['h'] is None:
                continue
            for t, d, s_, al, _ in notes_of(ob['a']) & notes_of(ob['h']):
                others.add((t, s_, al))
        sa = sum((t, s_, al) in others for t, d, s_, al, o in na - nh)
        sh = sum((t, s_, al) in others for t, d, s_, al, o in nh - na)
        # Audiveris stands against homr only where every note it alone has is supported: one of them on another staff
        # says nothing of the others. The gain is in the bars this leaves to homr (holdout: 17 put right, 6 put wrong);
        # where every note is supported Audiveris is right little more often than not there (16 to 13): still open
        if (sh > sa or sa > sh and sa == len(na - nh)) and rules.on('doubling'):
            b.update(events=copied(ea if sa > sh else eh), status='rule-doubling', source='audiveris' if sa > sh else 'homr',
                     uncertain=True)
            decisions.note(b, 'doubling', 'source', None, b['source'], ['audiveris', 'homr'] + [f'staff:{k}' for k, o in enumerate(system['staves']) if o is not st])
            continue
        prefer = 'homr' if rules.on('prefer-homr') else 'audiveris'
        b.update(events=copied(ea if prefer == 'audiveris' else eh), status='prior', source=prefer, uncertain=True)
        decisions.note(b, 'prefer-homr' if prefer == 'homr' else decisions.NO_RULE, 'source', None, prefer, ('audiveris', 'homr'))


def signed(step, key):
    """the alteration a key signature gives a note name: 1, -1 or 0"""
    return 1 if step in 'FCGDAEB'[:max(key, 0)] else -1 if step in 'BEADGCF'[:max(-key, 0)] else 0


def crowded(systems):
    """A system with at least twice as many staves as the score's usual system may be two systems or more taken as
    one (join-groups, or a brace or line at the left that runs from one system into the next): nothing here is
    changed, the system says so, and the review and the report list it. -> how many systems were noted"""
    usual = system_cuts.usual(systems)         # where two counts are as common there is none, and nothing is noted
    n = 0
    for s in systems:
        if system_cuts.many(s, usual):
            s['conflicts'].append(f'{len(s["staves"])} staves, twice or more the {usual} of most systems of this score: '
                                  f'{system_cuts.CROWDED}; check its bars against the page')
            n += 1
    return n


def system_key(systems):
    """The staves of a system have one key signature, decided by the staves together (rule system-key). Every
    staff with pitches gives two votes, the key each engine read at its start: Audiveris' (one key a staff; none where
    its reading of the staff was not placed in bars, as a bar count it does not share: a reading not taken has no vote) and
    homr's in the first bar it read a key in (homr reads the key bar by bar, and a key that changes inside the
    system is not the key it opens with). Neither engine counts first. The key with at least 'votes' votes and more
    than 'majority' of them is the system's. Where none has and the readings differ, homr's own votes decide, if most of them are one key and
    that key is among those with the most votes: a preference measured on 001-121 (where the engines read a staff's
    key differently, homr was right on 324 staves, Audiveris on 171; on the scores held out, 311 and 62), not a sign that homr is reliable; such a system
    is marked (key_by 'tie') and noted in its conflicts, for the user to say the key. A key all of whose votes come
    from one engine, which reads another key on some staves, is taken the same way and marked key_by 'one-engine' (on
    001-121, 3 systems, all right; on the scores held out, 20, 3 wrong: about 1 in 8, where the systems not marked are
    wrong about 1 in 100). With neither, the staves keep
    their keys as read, and where these differ (a transposing instrument aside) the system notes it in its conflicts.
    Every staff then has the system's key (st['key']; before: Audiveris' key of the staff, or homr's where Audiveris
    has no reading of it), one decision of field key on the staff, but a staff that is no sung staff (the role
    voices.py gave it) and on which both engines read the same other key in at least 'apart' of its systems: a
    transposing instrument, left alone. A sung staff is never one: where both engines read another key on it and the
    votes go against them, it takes the system's key and the system notes the conflict.
    A key that changes inside a system is decided bar column by bar column in the same way (the votes: the key each
    engine read in the bar): the key of the last column that decides one, where it is another than the system's and
    the next system with a key opens in it (or there is none), from the first column that decides it on to the end
    of the system; a column that goes back on its own is no change back. Every bar of the staves set to the system's key, from that column on, takes key, the
    new key. One change a system: a second shows from the next system on.
    A plain note on a degree the key in force alters and the key its reading was made with does not takes the
    sign where the other engine read the note with it: a staff read with fewer signs gets them; not the other way
    round (a staff read with a sign too many is mostly one whose first accidental was taken for a signature, and its
    notes are right as they are; where Audiveris missed a change to a key with fewer signs, the signs it has too
    many stay).
    -> the number of bars changed"""
    # a staff of drums has no key, and its votes would outweigh those of the staves with pitches: a staff either
    # engine read a percussion clef on, or most of whose bars with notes have cross noteheads (unpitched), is one;
    # so is a staff voices.py (or the user) set aside as no music to read (role skip): what it holds is not pitch
    def pitched(st):
        if st.get('role') == 'skip':
            return False
        clefs = [c for c in (st.get('clef'), st.get('clef_h')) if c]
        played = [b for b in st['bars'] if any(not e['rest'] for e in b.get('events') or [])]
        return bool(clefs) and all(c[0] != 'percussion' for c in clefs) \
            and not (played and sum(bool(b.get('unpitched')) for b in played) * 2 > len(played))

    def opening(st):          # homr's key at the start of the staff in this system
        for b in st['bars']:
            for e in BAR.reading(b, 'homr') or []:
                if e.get('key') is not None:
                    return e['key']
        return st.get('key_h')

    def placed(st):           # Audiveris' key at the start of the staff, where its reading of the staff was placed in bars
        return next((b['a_key'] for b in st['bars'] if b.get('a_key') is not None), None)

    def at(st, c, engine):    # the key an engine read in bar c of a staff (homr: most of the notes of the bar)
        if engine == 'audiveris':
            return st['bars'][c]['a_key']
        hk = collections.Counter(e['key'] for e in BAR.reading(st['bars'][c], 'homr') or [] if e.get('key') is not None)
        return hk.most_common(1)[0][0] if hk else None

    def vote(sts, reads):
        """the key of the readings of these staves (reads(st) -> (Audiveris', homr's)), and how: None, 'tie', or
        'one-engine' (a majority of votes that all come from one engine, which does not read it on every staff)"""
        votes = collections.Counter(k for st in sts for k in reads(st) if k is not None)
        best = votes.most_common()
        if best and best[0][1] >= rules.value('system-key', 'votes') and best[0][1] > rules.value('system-key', 'majority') * sum(votes.values()):
            one = len(best) > 1 and any(all(reads(st)[e] is None for st in sts) for e in (0, 1))
            return best[0][0], 'one-engine' if one else None
        if len(best) > 1:         # the readings disagree (one key read by all, on too few staves, is left as read)
            top = {x for x, c in best if c == best[0][1]}
            own = collections.Counter(reads(st)[1] for st in sts if reads(st)[1] is not None).most_common(2)
            if own and (len(own) == 1 or own[0][1] > own[1][1]) and own[0][0] in top:
                return own[0][0], 'tie'
        return None, None
    cons, cols = [], []
    for s in systems:
        sts = [st for st in s['staves'] if pitched(st)]
        cons.append(vote(sts, lambda st: (placed(st), opening(st))))
        cols.append([vote(sts, lambda st: (at(st, c, 'audiveris'), at(st, c, 'homr'))) for c in range(s['ncol'])])
    # A key that changes inside a system: the key the last bar that decides one has, where it is not the key the
    # system opens with and the next system (with a key decided) opens in it, or there is none; from the first bar
    # that decides it on. It holds to the end of the system: a bar that goes back to the old key on its own is no
    # change back.
    turn = []
    for si, (s, (k, _)) in enumerate(zip(systems, cons)):
        known = [(c, kc, by) for c, (kc, by) in enumerate(cols[si]) if c and kc is not None]
        nk = next((x for x, _ in cons[si + 1:] if x is not None), None)
        if k is None or not known or known[-1][1] == k or nk not in (None, known[-1][1]):
            turn.append(None); continue
        new = known[-1][1]
        start = next(c for c, kc, _ in known if kc == new)
        how = {by for c, kc, by in known if c >= start and kc == new}
        turn.append((start, new, 'tie' if 'tie' in how else 'one-engine' if how == {'one-engine'} else None))
    apart = collections.Counter(); seen = collections.Counter()
    for s, (k, _) in zip(systems, cons):
        for i, st in enumerate(s['staves']):
            if k is not None and pitched(st) and placed(st) is not None:
                seen[(len(s['staves']), i)] += 1
                apart[(len(s['staves']), i)] += placed(st) == opening(st) != k
    n = 0
    exempt = lambda s, i, st: st.get('role') != 'voice' and apart[(len(s['staves']), i)] >= rules.value('system-key', 'apart') * max(1, seen[(len(s['staves']), i)])
    for s, (k, by), tn in zip(systems, cons, turn):
        if k is None:
            kept = [(i, st.get('key')) for i, st in enumerate(s['staves']) if pitched(st) and not exempt(s, i, st)]
            if len({x for _, x in kept}) > 1:      # the staves keep keys that differ: for the user to say the key
                s['conflicts'].append('key: the votes settle no key and the staves keep the keys they read, which differ: '
                                      + ', '.join(f'staff {i + 1} {x}' for i, x in kept))
            continue
        if by:
            s['key_by'] = by
            s['conflicts'].append(f'key: the staves do not agree on the key; homr\'s {k} is taken (a preference, not a reading both engines share)'
                                  if by == 'tie' else f'key: {k} is read by one engine only, and not on every staff; no reading of the other bears it out')
        if tn and tn[2]:
            s['key_by'] = tn[2] if s.get('key_by') != 'tie' else 'tie'
            s['conflicts'].append(f'key: from bar {tn[0] + 1} the staves do not agree on the new key; homr\'s {tn[1]} is taken (a preference, not a reading both engines share)'
                                  if tn[2] == 'tie' else f'key: from bar {tn[0] + 1}, {tn[1]} is read by one engine only, and not on every staff; no reading of the other bears it out')
        for i, st in enumerate(s['staves']):
            if not pitched(st):
                continue
            both = placed(st) if placed(st) is not None and placed(st) == opening(st) else None
            if exempt(s, i, st):
                continue
            if both is not None and both != k:
                s['conflicts'].append(f'key: both engines read {both} on staff {i + 1}; the system\'s {k} is taken')
            if st.get('key') != k:
                decisions.note(st, 'system-key', 'key', st.get('key'), k, ('audiveris', 'homr', 'other-staves') + (('voices',) if st.get('role') == 'voice' else ()))
                st['key'] = k
            for c, b in enumerate(st['bars']):
                kk = k
                if tn and c >= tn[0]:
                    kk = b['key'] = tn[1]       # a decision of field key on the bar (decisions.watch)
                keys = {e['key'] for e in b.get('events') or [] if e.get('key') is not None}
                read = keys.pop() if len(keys) == 1 else at(st, c, 'audiveris') if b.get('source') == 'audiveris' else None
                # the other engine read the key in force on this staff, and where it read this bar it has the note
                # with the sign (a natural printed before the note is read by both)
                other = at(st, c, 'homr') if b.get('source') == 'audiveris' else at(st, c, 'audiveris')
                if read is None or read == kk or other != kk:
                    continue
                theirs = BAR.reading(b, 'homr' if b.get('source') == 'audiveris' else 'audiveris')
                said = {(str(F(x['onset'])), y[0], y[2]): y[1] for x in theirs or [] if not x['rest'] for y in x['pitches']}
                changed = False
                for e in b['events']:
                    for q, p in enumerate(e['pitches'] if not e['rest'] else ()):
                        if p[1] == 0 and signed(p[0], read) == 0 and signed(p[0], kk) \
                                and said.get((str(F(e['onset'])), p[0], p[2])) == signed(p[0], kk):
                            e['pitches'][q] = type(p)([p[0], signed(p[0], kk)] + list(p[2:])); changed = True
                if changed:
                    b['key_set'] = [read, kk]; n += 1
    return n


def to_json(o):
    if isinstance(o, F):
        return str(o)
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    raise TypeError(type(o))




TREBLE = ('G', 2, 0)


def settle_clefs(systems):
    """Where the engines name different clefs for a staff, the clef that staff has in the other systems with the
    same number of staves decides (there the engines agree); Audiveris' stays when they do not tell."""
    votes = collections.defaultdict(collections.Counter)
    for s in systems:
        for k, st in enumerate(s['staves']):
            if st['clef'] and not st['clef_h']:
                votes[len(s['staves']), k][st['clef'][0]] += 1
    for s in systems:
        for k, st in enumerate(s['staves']):
            top = votes[len(s['staves']), k].most_common(1)
            if st['clef_h'] and top and top[0][0] == st['clef_h'][0] and rules.on('clef-vote'):
                if st['clef'] != st['clef_h']:
                    decisions.note(st, 'clef-vote', 'clef', st['clef'], st['clef_h'], ('audiveris', 'homr', 'other-systems'))
                st['clef'] = st['clef_h']


def misread_clefs(systems, rows):
    """the staves whose bass or C clef is a misread treble clef (rules: clef-other-systems): those voices have a treble clef on most of
    their staves, and homr read the first note of this one and most of them as in a treble clef (a mark above the staff can bring it a stray event in another clef) -> {slot of the staff: the clef that was read}"""
    of = collections.defaultdict(list)
    for s, r in zip(systems, rows):
        for st, role in zip(s['staves'], r):
            if role['role'] == 'voice' and role['voices']:
                of[tuple(role['voices'])].append(st)
    out = {}
    for sts in of.values() if rules.on('clef-other-systems') else []:
        if sum((st['clef'] or ' ')[0] == 'G' for st in sts) * 2 <= len(sts):
            continue
        for st in sts:
            evs = [e for b in st['bars'] for e in sorted(b.get('h') or [], key=lambda e: F(e['onset']))]
            by_homr = [(e.get('clef') or ' ')[0] for e in [e for e in evs if not e['rest']] or evs]         # by the rests where it has no note
            if st['clef'] and st['clef'][0] in 'CF' and by_homr and by_homr[0] == 'G' and by_homr.count('G') > rules.value('clef-other-systems', 'most') * len(by_homr):
                out[tuple(st['slot'])] = list(st['clef'])
    return out


def eights_asked(systems, rows, shifts, answered=()):
    """the staves on a treble clef that sound as written though an 8 may be printed under the clef (rules: octave-clef-ask), of
    voices that are no tenor -> {slot of the staff: 'image' (the image shows an 8 on nearly all staves of these voices), or 'both' (Audiveris read one there too)}.
    answered: the staves (slot of the system, number) the user has spoken of"""
    of = collections.defaultdict(list)
    for s, r in zip(systems, rows):
        for k, (st, role) in enumerate(zip(s['staves'], r)):
            if role['role'] == 'voice' and role['voices'] and not any(v.startswith('T') for v in role['voices']) and st['clef'] and st['clef'][0] == 'G':
                of[tuple(role['voices'])].append((places.slot(s), k, st))
    out = {}
    for sts in of.values() if rules.on('octave-clef-ask') else []:
        looked = [st['eight'] for _, _, st in sts if st.get('eight') is not None]
        most = len(looked) >= rules.value('octave-clef-ask', 'staves') and sum(looked) >= rules.value('octave-clef-ask', 'seen') * len(looked)
        for slot, k, st in sts:
            if st.get('eight') and (most or st['a_oct'] == -1) and shifts.get(tuple(st['slot']), 0) != -1 and (slot, k) not in answered:
                out[tuple(st['slot'])] = 'both' if st['a_oct'] == -1 else 'image'
    return out


def run(job_path, pages=None, lang='eng', without=(), counts=None):
    """without: the answers it is made without (as_read.py). counts: the numbers of bars the user gave (bar_counts.py)"""
    from common import load_job, wpath
    job = load_job(job_path)
    work = wpath(job)
    staves = json.load(open(os.path.join(work, 'staves.json')))
    plist = sorted(int(p) for p in staves if staves[p])
    if pages:
        lo, _, hi = pages.partition('-')
        plist = [p for p in plist if int(lo) <= p <= int(hi or lo)]
    # pass 1: layout only, to find the voices
    import questions
    answers = {k: v for k, v in (questions.load_answers(job_path) or {}).items() if k not in without}      # systems the user said are one are put together before all else
    first = []; carry = {}; not_fitting = {}
    for p in plist:
        first += fuse_page(work, p, staves[str(p)], None, None, carry, joins_of(answers, p), cuts=system_cuts.of_page(answers, p), counts=bar_counts.of_page(counts, p), left=not_fitting)
    import voices as V
    settle_clefs(first)
    info, _ = V.analyse(job_path, dict(systems=first))
    rows, names, flags = V.assign(dict(systems=first), info)
    import questions                # what the user answered about the staves counts here as it does in voices.py
    frame = places.frames(work); here = {places.slot(s): places.shape(s, questions.layout_key(r), frame) for s, r in zip(first, rows)}
    in_force = places.in_force(answers, work, here, rough=True)[0]; questions.apply_answers(rows, first, in_force)
    names = list(dict.fromkeys(names + [v for r in rows for x in r for v in x['voices']]))
    # a system the user called no music (every staff "skip": an ossia set apart, a table of ranges) is not part of
    # the piece: it is left out here, so that no later step counts its bars
    out_of_piece = {(s['page'], s['system']) for s, r in zip(first, rows) if r and all(x['role'] == 'skip' for x in r)}
    by_user = {(s['page'], s['system']) for s, r in zip(first, rows) if any(x.get('answered') for x in r)}
    keep = [i for i, s in enumerate(first) if (s['page'], s['system']) not in out_of_piece]
    # what the rules decided about the staves of a system left out goes with this fusion's decisions: no staff of fused.json is there to keep it
    out_as = [i for i in range(len(first)) if i not in keep]; left_out = decisions.of_rows([first[i] for i in out_as], [info[i]['staves'] for i in out_as])
    first, rows, info = ([x[i] for i in keep] for x in (first, rows, info))
    misread = misread_clefs(first, rows)
    for s in first:
        for st in s['staves']:
            if tuple(st['slot']) in misread:
                st['clef'] = list(TREBLE)
    # Octave clefs. homr never reads the small 8 under a clef and Audiveris misses it on some pages, so the octave
    # is decided once per voice. A tenor on a treble staff sounds an octave lower whether or not the 8 is printed
    # (or was read); any other voice goes by what Audiveris read on most of its staves, and where Audiveris read
    # no 8 for it, by the image: an 8 hanging under the clef of nearly all its staves (the share 'seen' of at least
    # 'staves' staves, rules.py) is an octave clef.
    votes = collections.defaultdict(collections.Counter)
    seen = collections.defaultdict(list)
    for s, r in zip(first, rows):
        for st, role in zip(s['staves'], r):
            if len(role['voices']) == 1 and st['clef'] and st['clef'][0] == 'G':
                if st['a_oct'] is not None:
                    votes[role['voices'][0]][st['a_oct']] += 1
                if st.get('eight') is not None:
                    seen[role['voices'][0]].append(st['eight'])
    voice_shift = {}; voice_by = {}
    for v in names:
        c = votes.get(v)
        voice_shift[v] = -1 if v.startswith('T') and rules.on('tenor-octave') else c.most_common(1)[0][0] if c else 0
        voice_by[v] = 'tenor-octave' if v.startswith('T') and rules.on('tenor-octave') else 'octave-vote'
        if not voice_shift[v] and rules.on('octave-clef-image') and len(seen[v]) >= rules.value('octave-clef-image', 'staves') \
                and sum(seen[v]) >= rules.value('octave-clef-image', 'seen') * len(seen[v]):
            voice_shift[v] = -1; voice_by[v] = 'octave-clef-image'
    # A staff takes the octave of its voice. One that several voices share (also from a bar of the system on) is the
    # tenor's staff when they are all men's voices with a tenor among them (the basses written with the tenor on a
    # treble staff sound an octave lower as the tenor does); otherwise it has the octave they all have, if they agree.
    shifts = {}; shift_by = {}
    for s, r in zip(first, rows):
        for st, role in zip(s['staves'], r):
            sung = list(dict.fromkeys(v for x in [role] + (role.get('changes') or []) for v in x['voices']))
            if not sung or not st['clef'] or st['clef'][0] != 'G':
                continue
            if len(sung) > 1 and rules.on('tenor-octave') and any(v.startswith('T') for v in sung) \
                    and all(V.pool_of_voice(v) in ('tenor', 'low') for v in sung):
                shifts[tuple(st['slot'])] = -1; shift_by[tuple(st['slot'])] = 'tenor-octave'
            elif len({voice_shift.get(v, 0) for v in sung}) == 1 and (voice_by.get(sung[0]) != 'octave-vote' or rules.on('octave-vote')):
                shifts[tuple(st['slot'])] = voice_shift.get(sung[0], 0); shift_by[tuple(st['slot'])] = voice_by.get(sung[0], 'octave-vote')
    # what the user said of a staff on a treble clef (answers.json "octaves") goes before all of these; the others may be asked about
    said = in_force.get('octaves') or {}
    for s, r in zip(first, rows):
        for k, st in enumerate(s['staves']):
            d = (said.get(places.slot(s)) or {}).get(str(k))
            if d is not None and st['clef'] and st['clef'][0] == 'G':
                shifts[tuple(st['slot'])] = d; shift_by[tuple(st['slot'])] = 'octave-answered'
    asked = eights_asked(first, rows, shifts, {(places.slot(s), k) for s in first for k in range(len(s['staves'])) if str(k) in (said.get(places.slot(s)) or {})})
    systems = []; carry = {}; left = []
    for p in plist:
        for s in fuse_page(work, p, staves[str(p)], None, shifts, carry, joins_of(answers, p), shift_by, misread, in_force, cuts=system_cuts.of_page(answers, p), counts=bar_counts.of_page(counts, p)):
            (left if (s['page'], s['system']) in out_of_piece else systems).append(s)
    # the role voices.py gave each staff (voice, keyboard, instrument, ...), for the rules that read it (system-key)
    for s, r in zip(systems, rows):
        for st, role in zip(s['staves'], r):
            st['role'] = role['role']
            if tuple(st['slot']) in asked:
                st['eight_asked'] = asked[tuple(st['slot'])]
    decisions.handed_on(systems, [i['staves'] for i in info])
    lengths_from_later(systems)
    for s in systems:
        decide(s)
    settle_clefs(systems)
    if rules.on('voice-lines'):
        name_lines(systems, rows)
    # where the words under the staff begin (slur-new-word): the word starts of the page OCR (voices.py) at which
    # the lyric text has a syllable; the lyric text is read once, under the sung staves only, and kept for the
    # lyrics (pipeline/lyric_text.py)
    import lyric_text
    read = lyric_text.read(job, lyric_text.staff_records(systems, rows), lang)
    for s, inf in zip(systems, info):
        for k, (st, rec) in enumerate(zip(s['staves'], inf['staves'])):
            text = read.get(f'p{s["page"]}.s{s["system"]}.st{k}')
            if text:
                st['lyric_text'] = text
            st['lyric_x'] = lyric_text.starts_read([t for line in text['lines'] if line for t in line],
                                                   rec.get('lyric_x', []), st['spacing']) if text else []
    return dict(pages=plist, left_out=left_out, octave_shifts={k: v for k, v in voice_shift.items() if v}, systems=systems,
                set_aside=[aside_record(s) for s in not_answered(left, by_user)], **(dict(answers_not_fitting=not_fitting) if not_fitting else {})), here


def not_answered(left, by_user):
    """the systems left out of the piece (left) but those the user answered about (by_user: their page and number)"""
    return [s for s in left if (s['page'], s['system']) not in by_user]


def aside_record(s):
    """what is told of a system the program itself left out of the piece (voices.assign), for the question about it and
    the review list: where it is, and what was read in it"""
    lengths_from_later([s]); decide(s)
    return dict(page=s['page'], system=s['system'], ncol=s['ncol'],
                staves=[dict({k: st[k] for k in ('top', 'bottom', 'spacing')}, holds=[bar_text.text(b['events']) for b in st['bars']]) for st in s['staves']])


def fermatas_last(sy, answers, work, here):
    """no pause where Audiveris alone read one, then what the user said of the fermatas -> what was done, for the line it prints"""
    done = {}
    if rules.on('fermata-alone'):
        with decisions.watch('fermata-alone', sy):
            done['bar not held, its fermatas read by Audiveris alone'] = fermata.alone(sy)
    said = places.in_force(answers, work, here)[0].get('fermatas')
    if said and rules.on('fermata-answered'):
        with decisions.watch('fermata-answered', sy):
            done['bar with the fermatas the user gave'] = fermata.answered(sy, said)
    return done


def mended(a, work, without=()):
    """the fusion of the piece with everything mended in it -> (the fusion, the systems of the pages (places.py), its fusions and merges for decisions.json)"""
    import questions
    from common import load_job
    left = dict(without=without) if without else {}
    have = [v for v in ('-rect', '', '-heads') if glob.glob(os.path.join(work, 'omr', 'audiveris' + v, 'p-*', '*.mxl'))] or ['']
    alone = [v for v in have if v == ''] or have[:1]       # the one reading there is without the rule
    if not rules.on('second-reading'):
        have = alone
    readings.AUD_VARIANT = have[0]
    res, here = run(a.job, a.pages, a.lang, **left); frame = places.frames(work)
    where = lambda: {p: readings.aud_dir(work, p) for p in res['pages']}
    first_from = where()
    # the decisions of each fusion and of each merge, written as they are made (pipeline/decisions.py)
    made_in = lambda f: decisions.collect(f['systems'], to_json, mark=True) + f.pop('left_out')
    fusions = [dict(reading='audiveris' + have[0], decisions=made_in(res))]
    merges = []
    pages_of = lambda f: {p: [s for s in f['systems'] if s['page'] == p] for p in {s['page'] for s in f['systems']}}
    how_taken = [({}, None)]          # of every reading: which pages were taken from it whole, and how it is merged
    for v in have[1:]:
        readings.AUD_VARIANT = v
        alt, there = run(a.job, a.pages, a.lang, **left)
        fusions.append(dict(reading='audiveris' + v, decisions=made_in(alt)))
        m, x = pages_of(res), pages_of(alt); how = (v == '-heads', (have[0], v), read_twice(first_from, where(), v))
        how_taken.append(({p: taken_whole(m.get(p, []), x.get(p, [])) for p in {*m, *x}}, lambda x, y, how=how: merge(dict(systems=[x]), dict(systems=[y]), *how)['systems'][0]))
        res = merge(res, alt, *how)
        # the systems of the page as it was taken, with those left out of the piece: of a page taken whole, as the fusion has them that it was taken from
        whole = lambda k: how_taken[-1][0].get(int(re.match(r'p(\d+)', k)[1])); here = {**{k: g for k, g in there.items() if whole(k) != 'main'}, **{k: g for k, g in here.items() if whole(k) != 'alt'}}
        here.update({places.slot(s): places.shape(s, (here.get(places.slot(s)) or {}).get('read', ''), frame) for s in res['systems']})
        merges.append(dict(reading='audiveris' + v, decisions=decisions.collect(res['systems'], to_json, mark=True)))
        print(f'Audiveris reading "audiveris{v}" merged in:', res['merge'])
    # The numbers of bars the user gave (bar_counts.py), for the systems they were given for: these are known now, when the systems of every page are; one can come from a later
    # reading than the first. Then every reading is put together with these numbers
    given = bar_counts.wanted(questions.load_answers(a.job), work, here) if rules.on('count-answered') else None
    if given:
        steps = []
        for v, (taken, one) in zip(have, how_taken):
            readings.AUD_VARIANT = v; steps.append((taken, *run(a.job, a.pages, a.lang, counts=given, **left), one))
        done = bar_counts.put_in(res['systems'], given, [(taken, f['systems'], one) for taken, f, _, one in steps])
        here.update({places.slot(s): places.shape(s, next(h[places.slot(s)] for _, _, h, _ in steps if places.slot(s) in h)['read'], frame) for s in res['systems'] if places.slot(s) in done})
        for s in res['systems']:
            if s.get('count_read'):
                here[places.slot(s)]['count_read'] = s['count_read']
        print('systems with the number of bars the user gave:', ', '.join(done) or 'none')
    sy = res['systems']
    with decisions.watch('fermata-image', sy):
        seen = fermatas(work, sy) if rules.on('fermata-image') else 0
    tidied = sum((tidy(s) for s in sy), collections.Counter())
    tidied['fermata the image shows'] = seen
    if rules.on('repeat-other-side'):
        tidied['repeat sign on the other side of its line'] = other_side(work, sy)
    if rules.on('slur-new-word'):
        with decisions.watch('slur-new-word', sy):
            tidied['slur with a new word, not a tie'] = sung_anew(sy)
    if rules.on('tie-no-curve'):
        with decisions.watch('tie-no-curve', sy):
            tidied['tie without a curve, over a new word'] = tied_without_a_curve(load_job(a.job), sy)
    if rules.on('repeat-sign'):      # the bars the image shows the sign in, and those Audiveris read it in
        with decisions.watch('repeat-sign', sy):
            tidied['bar repeated by sign'] = repeat_signs(sy)
    if rules.on('system-key'):
        with decisions.watch('system-key', sy):
            tidied['bar set to the key of its system'] = system_key(sy)
    if rules.on('page-tie') or rules.on('line-tie'):
        tidied['tie over a page break'] = page_ties(work, sy)      # page-tie and line-tie switched and watched there
    if rules.on('tied-pitch'):
        with decisions.watch('tied-pitch', sy):
            tidied['accidental kept over a tie'] = tied_pitch(sy)
    if rules.on('ottava'):
        with decisions.watch('ottava', sy):
            tidied['note under an 8va'] = ottavas(work, sy)
    tidied.update(settle(sy))      # chord-tie and tied-pitch again, after the rest (corrections.settle)
    tidied['system with twice the usual staves, noted'] = crowded(sy)
    if rules.on('read-again'):          # last: the second reading of a system bears on nothing but the lengths in its over-long bars
        with decisions.watch('read-again', sy):
            read = reread.fill(work, sy)
        tidied['over-long bar filled by reading its system again'] = sum(x['filled'] for x in read)
        if read:
            res['read_again'] = read
    # the fermatas last: by the notes and rests as they stand in the end
    tidied.update(fermatas_last(sy, questions.load_answers(a.job), work, here))
    print('tidied:', dict(tidied))
    return res, here, fusions, merges


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('--pages'); ap.add_argument('--out')
    ap.add_argument('--lang', default='eng', help='language of the lyrics, for the OCR of the lyric text (as lyrics.py)')
    ap.add_argument('--ahead', help='a folder: what is made goes there under the names it has in work/, nothing in work/ changes (answer.py, for its reply)')
    a = ap.parse_args()
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    import questions
    read = None
    if (questions.load_answers(a.job) or {}).get('lengths'):          # the piece without the lengths the user gave, to be kept beside them
        with contextlib.redirect_stdout(io.StringIO()):
            read = mended(a, work, ('lengths',))[0]
    res, here, fusions, merges = mended(a, work); sy = res['systems']
    if read:
        as_read.keep(sy, read['systems'])
    to = a.ahead or work; out = a.out or os.path.join(to, 'fused.json')
    made = decisions.collect(res['systems'], to_json)
    dump_atomic(dict(fusions=fusions, merges=merges, decisions=made), decisions.path_beside(out, a.out is None), ensure_ascii=False)
    dump_atomic(res, out, default=to_json, ensure_ascii=False)
    if a.out is None:
        dump_atomic(places.numbered(here, res['systems']), os.path.join(to, places.FILE), ensure_ascii=False)
    st = collections.Counter(b['status'] for s in res['systems'] for x in s['staves'] for b in x['bars'])
    print(f'{len(res["systems"])} systems on {len(res["pages"])} pages; staves per system: '
          f'{dict(collections.Counter(len(s["staves"]) for s in res["systems"]))}; bars by status: {dict(st)}')
    for s in res['systems']:
        for cf in s['conflicts']:
            print(f'  p{s["page"]} system {s["system"]}: {cf}')


if __name__ == '__main__':
    main()
