#!/usr/bin/env python3
"""Does switching one rule off take away its own decisions and nothing else?

    python dev/ablate_decisions.py OUTDIR [--list N]

OUTDIR is what dev/ablate.py wrote: OUTDIR/<job>/_all.json with _all.decisions.json (every rule on) and, for each
rule, <rule>.json with <rule>.decisions.json (that rule off). For every rule, over all jobs:

  own       decisions of the rule with every rule on that stand behind what was adopted: those of the merges and
            after them, and those a fusion made about bars that come from that fusion (how often it decides)
  apart     its decisions in a fusion about bars that were taken from another fusion (decisions.json keeps each
            fusion's decisions whole: pipeline/decisions.py)
  idle      its decisions (of own) with which nothing within their reach changed when the rule was switched off:
            recorded, and without effect on what is adopted (the change was undone, or changed nothing that is kept).
            Not counted where another rule's decision about the same value came in its place (that is handed),
            nor a choice of reading in a bar that another decision took from or gave back to the second fusion.
            Not a fault; a rule with many is one to look at
  left      decisions of the rule that are still there with it off: must be 0, else the switch does not reach
            every place the rule acts
  handed    decisions of other rules that went or came with it off, where the other rule is registered as following
            the rule that changed there (rules.REGISTRY[other].follows: it decides only where that one did not), or
            is no-rule (no rule decided): the dependency is declared. The same, wherever it is, where the other is
            registered as following a rule switched off that recorded no decision in the job: a rule that only
            keeps another from a place changes no value and records nothing (keyboard-no-cross keeps cross-heads
            from keyboard staves), so what it kept the other from shows only as the other's decisions with it off
  downstr   decisions of other rules that went or came with it off, where the other rule is registered as reading
            what changed there: the adopted version of a bar (reads adopted), an engine's reading (reads audiveris
            or homr, where the change is to field a, h, a.dur ...; such a change also changes the adopted version
            of its bar and may change the bar lengths the staves of its system vote), or a value its evidence names (evidence clef,
            and a decision of field clef changed). All three only "there", which is the rule's own bar, staff or system; with evidence
            other-staves the same bar column of the system; with neighbour-bars its staff in the same system and the
            systems next to it; with other-systems anywhere.
            Both are followed round by round: a decision so explained changes something in its turn (a choice
            handed on changes the adopted version of its bar, which the corrections read), and what that explains
            is counted the same way.
  undecl    decisions of other rules that went or came with it off and are neither of these: must be 0, each is a
            dependency between rules that the registry does not show
  bars      staff-bars whose adopted reading changed, and staves whose clef changed (as ablate.py counts them)
  unowned   pieces of those bars (a value of the bar, a value of an event at an onset, the events as a whole) that
            changed and are within reach of no decision that went or came: a decision reaches the value it names at
            its place (reach(): by place and field alone, the same for every rule), so a decision about the ties of
            a bar explains no pitch in it; and a decision a fusion made reaches a bar only where the bar comes from
            that fusion. Not counted where a decision that stands in both runs reads what changed
            (repeat-sign's, which makes the bar the bar before it, hands on whatever changed in that one): only a
            decision about that very bar that fills it whole, and only for changes in the bars next to it

  basis     jobs in which the main fusion is of another reading with the rule off (second-reading off: the page as
            it is, not the straightened one). A bar that comes from another fusion than before is another bar: its
            pieces are not held against the decisions (nor is the clef of a staff where the main fusion is
            another: the staves are the main fusion's), and what reads it may decide
            otherwise (downstr). idle is not counted in such a job

A decision is the same one when it was made in the same part (fusion, merge, after) and rule, place, field, before
and after are the same. The decisions of all parts are held against the registry alike; those of a fusion that
only one of the two runs made are left out (nothing to compare them with). A job in which the systems
themselves are other with the rule off (another layout) is counted under "layout" and left out of the rest: places
cannot be compared there. Exit 1 when any "left", "undecl" or "unowned" is not 0."""
import argparse, collections, glob, json, os, sys
from fractions import Fraction
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import rules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import decisions_check


def decisions(path):
    """-> ({identity of a decision: its record, with 'part': the fusion ('f', its reading) or the merge ('m', the
    reading merged in) it was made in, or after them ('d',)}, (where each bar comes from: decisions_check.origin,
    the readings of the fusions in order))"""
    if not os.path.exists(path):
        sys.exit(f'{path}: no decisions beside the fusion (made before stage 2B?)')
    fusions, merges, after = decisions_check.parts(path)
    out = {}
    for part, made in [(('f', name), m) for name, m in fusions] + [(('m', name), m) for name, m in merges] + [(('d',), after)]:
        for r in made:
            out[json.dumps([part, r['rule'], r['at'], r['field'], r['before'], r['after']], sort_keys=True)] = dict(r, part=part)
    return out, (decisions_check.origin(fusions, merges), [name for name, _ in fusions])


def behind(r, run, bar=None):
    """does a decision stand behind what was adopted in a run (behind this bar, with bar)? run: (where each bar comes
    from, the readings of the fusions), the layout. Those of the merges and after them do. One a fusion made: where
    a bar it is about comes from that fusion; one of the main fusion about a whole system does in any case (the
    systems and their bars are the main fusion's wherever a page is not taken whole)"""
    if r['part'][0] != 'f':
        return True
    (of, names), layout = run
    if r['part'][1] not in names:
        return False
    i, p = names.index(r['part'][1]), place(r)
    if i == 0 and p[2] is None:
        return True
    ncol, staves = layout.get(p[:2], (0, 0))
    return any(of(p[0], p[1], k, c)[0] == i
               for k in (range(staves) if p[2] is None else [p[2]]) for c in (range(ncol) if p[3] is None else [p[3]])
               if bar is None or (k, c) == bar[2:])


def comes_from(run, k):
    """the reading of the fusion a bar comes from in a run"""
    (of, names), _ = run
    return names[of(*k)[0]]


def bars(path):
    """-> (the layout, {(page, system, staff, col): what was adopted there, piece by piece})"""
    f = json.load(open(path))
    out = {}
    for s in f['systems']:
        for k, st in enumerate(s['staves']):
            out[s['page'], s['system'], k, None] = {'clef': json.dumps(st.get('clef'))}      # the staff itself: its clef
            for c, b in enumerate(st['bars']):
                out[s['page'], s['system'], k, c] = dict(
                    events=b.get('events'), L=json.dumps(b.get('L')), key=json.dumps(b.get('key')),
                    unpitched=json.dumps(b.get('unpitched')), repeats=json.dumps(s['repeats'][c]), endings=json.dumps(s['endings'][c]))
    return [(s['page'], s['system'], s['ncol'], len(s['staves'])) for s in f['systems']], out


def onset(x):
    return str(Fraction(x))


def differs(x, y):
    """what differs between a bar (or staff) in two runs -> {(field, onset or None)}: a value of the bar itself, a
    value of an event at an onset, or ('events', None) where the events are not the same ones (other onsets,
    another number)"""
    out = {(f, None) for f in set(x) | set(y) if f != 'events' and x.get(f) != y.get(f)}
    a, b = x.get('events') or [], y.get('events') or []
    if [onset(e['onset']) for e in a] != [onset(e['onset']) for e in b]:
        out.add(('events', None))
    else:
        out |= {(f, onset(e['onset'])) for e, g in zip(a, b) for f in set(e) | set(g) if e.get(f) != g.get(f)}
    return out


WHOLE = {'source', 'events', 'a', 'h'}      # a decision that puts other events in the bar (or in a reading of it)
ALL = ('*', None)


def reach(r):
    """what a decision can change in what is adopted, by its place and its field alone (pipeline/decisions.py: the
    record), whatever the rule -> [(place, what)], what a set of (field, onset or None), ALL in it for anything.
      about one event (onset): that value of the events at that onset; where it is their length, the onsets after it
          too, so the events as a whole
      about one bar: field source, events, a, h: all its events; any other field: that value of the bar
          (unpitched: the pitches of its events too)
      about a staff: clef, octave: the clef and the pitches of its events; anything else: anything in the staff
      about a system: length: the lengths of its bars (and with them their events, which are cut to it); the bars
          and bar lines themselves (ncol, extents) and anything else: anything in the system"""
    f, p = r['field'], place(r)
    name = f.split('.', 1)[1] if f[:2] in ('a.', 'h.') else f
    if 'onset' in r['at']:
        on = onset(r['at']['onset'])
        return [(p, {(name, on)} | ({('events', None), ALL} if name in ('dur', 'onset') else set()))]
    if p[2] is not None and p[3] is not None:
        if f in WHOLE:
            return [(p, {ALL})]
        return [(p, {(name, None)} | ({('pitches', '*')} if name == 'unpitched' else set()))]
    if p[2] is not None:
        return [(p, {('clef', None), ('pitches', '*')} if name in ('clef', 'octave') else {ALL})]
    return [(p, {('L', None), ALL} if name == 'length' else {ALL})]


def reached(what, piece):
    return ALL in what or piece in what or ((piece[0], '*') in what and piece[1] is not None)


def place(r):
    """the staff-bars a decision is about: its bar, or every bar of its staff or system"""
    at = r['at']
    return (at['page'], at['system'], at.get('staff'), at.get('col'))


def covers(p, bar):
    return p[:2] == bar[:2] and p[2] in (None, bar[2]) and (p[3] is None or p[3] == bar[3])


def what(r):
    """what a decision changes, for the rules that read it -> [(place, kinds)]. The field it names, at its place.
    About one bar: the adopted version of the bar. A change to an engine's reading of a bar (field a, h, a.dur ...):
    that reading, the adopted version too (it is taken from one of the readings), and the bar lengths of the whole
    system, which the staves vote from their readings (fuse.bar_lengths) without a rule's decision in between.
    A change to the bar lines of a system (field extents) is a change to homr's reading of its bars as well; a
    change to the number of its bars or to its staves (ncol, staff) one to both engines' readings of it."""
    f, p = r['field'], place(r)
    engine = {'a': 'audiveris', 'h': 'homr'}.get(f.split('.')[0]) if f in ('a', 'h') or f[:2] in ('a.', 'h.') else None
    if f == 'extents':
        engine = 'homr'     # homr gives no bar lines: its notes are put into the bars by where the bar lines stand
    one_bar = p[2] is not None and p[3] is not None
    # how many bars a system has, and which staves: both engines' readings of it are cut into its bars by that (a
    # reading that has another number of bars is not used at all: fuse_page), and a staff more is readings more
    whole = {'audiveris', 'homr'} if f in ('ncol', 'staff') and p[2] is None else set()
    out = [(p, {f} | ({engine} if engine else set()) | whole | ({'adopted'} if one_bar or engine or whole else set()))]
    if engine or whole:
        out.append(((p[0], p[1], None, None), {'length'}))
    return out


def near(p, q, evidence, order):
    """is place q within what a rule at place p looks at? Its own bar (or staff, or system); with evidence
    other-staves the same bar column of its system; with neighbour-bars its staff in its system and the systems
    next to it; with other-systems anywhere"""
    if covers(p, q) or covers(q, p) or 'other-systems' in evidence:
        return True
    if 'other-staves' in evidence and p[:2] == q[:2] and (p[3] is None or q[3] is None or p[3] == q[3]):
        return True
    if 'neighbour-bars' not in evidence or p[:2] not in order or q[:2] not in order:
        return False
    # in its own system the same staff; in the system before or after any staff (the same line of music may be
    # another staff there: corrections.before)
    return (p[2] is None or q[2] is None or p[2] == q[2]) if p[:2] == q[:2] else abs(order[p[:2]] - order[q[:2]]) == 1


def compare(base, off, rule):
    """one job, one rule -> counts, the dependent rules, the unexplained bars"""
    (lay0, b0), (lay1, b1) = bars(base + '.json'), bars(off + '.json')
    (d0, of0), (d1, of1) = decisions(base + '.decisions.json'), decisions(off + '.decisions.json')
    run0, run1 = (of0, {x[:2]: x[2:] for x in lay0}), (of1, {x[:2]: x[2:] for x in lay1})
    # A fusion made in one run only (second-reading off: one reading, and that one the page as it is, not the
    # straightened one) has nothing to be compared with: its decisions are left out, and so are the merges with it
    both = set(of0[1]) & set(of1[1])
    apart = lambda r: r['part'][0] != 'd' and r['part'][1] not in both
    d0, d1 = ({k: r for k, r in d.items() if not apart(r)} for d in (d0, d1))
    mine = [r for r in d0.values() if r['rule'] == rule]
    # its decisions behind what was adopted, and those a fusion made about bars that were not taken from it
    made = [r for r in mine if behind(r, run0)]
    n = collections.Counter(own=len(made), apart=len(mine) - len(made), basis=int(of0[1][0] != of1[1][0]))
    if lay0 != lay1:
        n['layout'] = 1
        return n, collections.Counter(), []
    order = {x[:2]: i for i, x in enumerate(lay0)}
    n['left'] = sum(r['rule'] == rule for r in d1.values())
    own = [r for r in d0.values() if r['rule'] == rule]
    rest = [r for k, r in d0.items() if k not in d1 and r['rule'] != rule] + [r for k, r in d1.items() if k not in d0 and r['rule'] != rule]
    # What changed, and where: at first what the rule itself decided; then, round by round, the decisions of other
    # rules that this explains, each of which changes something in its turn (a choice handed on changes the adopted
    # version of its bar, which the corrections read)
    source = [(rule, q, w) for r in own for q, w in what(r)]
    # a bar that comes from another fusion than before is another bar: its readings and what was adopted of them
    # are others, and so may be the bar lengths its system votes
    for k in b0:
        if k[3] is not None and k in b1 and comes_from(run0, k) != comes_from(run1, k):
            source += [(rule, k, {'adopted', 'audiveris', 'homr'}), (rule, (k[0], k[1], None, None), {'length'})]
    kinds = {}
    while True:
        found = []
        for i, r in enumerate(rest):
            if i in kinds:
                continue
            reg = rules.REGISTRY.get(r['rule'])
            reads, evidence = set(getattr(reg, 'reads', ())), set(getattr(reg, 'evidence', ()))
            after = (getattr(reg, 'follows', None) or ()) if r['rule'] != 'no-rule' else None       # no-rule follows every rule
            p = place(r)
            k = None
            if not own and after is not None and rule in after:
                # a rule that follows the one switched off, in a job where that one recorded nothing: it only keeps
                # the other from a place (keyboard-no-cross keeps cross-heads from keyboard staves, and changes no
                # value itself), so there is no place of its own to hold the other's new decisions against
                k = 'handed'
            for by, q, w in source:
                if (after is None or by in after) and near(p, q, evidence, order):
                    k = 'handed'; break
                if (w & evidence or w & reads) and near(p, q, evidence, order):
                    k = 'downstr'
            if k:
                kinds[i] = k; found += [(r['rule'], q, w) for q, w in what(r)]
        if not found:
            break
        source += found
    n.update(kinds.get(i, 'undecl') for i in range(len(rest)))
    dep = collections.Counter(r['rule'] + ('' if i in kinds else ' (undeclared)') for i, r in enumerate(rest))
    # Every piece of a bar that is another with the rule off (a value of the bar, a value of an event, its events as
    # a whole) must be within reach of a decision that went or came: one at that bar about that value, or a wider
    # one (reach). A decision about the ties of a bar explains no other pitch in it.
    # a decision a fusion made reaches a bar only in the run in which the bar comes from that fusion
    gone = {id(r) for k, r in d0.items() if k not in d1 or r['rule'] == rule}
    moved = [(p, what, r, run0 if id(r) in gone else run1) for r in own + rest for p, what in reach(r)]
    within = lambda p, what, r, run, k, piece: covers(p, k) and reached(what, piece) and (k[3] is None or behind(r, run, k))
    changed = {k: differs(b0[k], b1.get(k) or {}) for k in b0}
    n['bars'] = sum(bool(v) for v in changed.values())
    # A piece that changed with no decision coming or going is still explained where a decision that stands in both
    # runs reads what changed: repeat-sign's 'this bar is the bar before it' takes over whatever changed there
    def standing(k):
        for key, r in d0.items():
            p = place(r)
            # only a decision about this very bar that fills it whole (not one about its staff, system or page: such
            # a one would explain anything in all of them), and only by what changed in the bars next to it
            if key in d1 and p == k and r['field'] in WHOLE:
                reg = rules.REGISTRY.get(r['rule'])
                reads, evidence = set(getattr(reg, 'reads', ())), set(getattr(reg, 'evidence', ())) - {'other-systems', 'other-staves'}
                if any((w & evidence or w & reads) and q != p and near(p, q, evidence, order) for _, q, w in source):
                    return True
        return False
    # Another rule's decision about the same value that came in its place; or, for a choice of reading, another
    # decision that puts other events in that very bar (source, events, a: the bar taken from the second fusion)
    # that came or went with it: the bar is then another bar's, whatever its events
    others = rest
    came = [r for k, r in d1.items() if k not in d0 and r['rule'] != rule]
    alike = lambda f, g: f == g or (f in WHOLE and g in WHOLE)
    taken_over = lambda r: any(alike(c['field'], r['field']) and (covers(place(c), place(r)) or covers(place(r), place(c))) for c in came) \
        or (r['field'] in WHOLE and any(c['field'] in WHOLE and place(c) == place(r) for c in others))
    n['idle'] = 0 if n['basis'] else sum(not taken_over(r) and not any(within(p, what, r, run0, k, piece) for k, pieces in changed.items() for piece in pieces)
                    for r in made for p, what in reach(r)[:1])
    unowned = [k + (piece,) for k, pieces in changed.items() for piece in sorted(pieces, key=str)
               if not any(within(p, what, r, run, k, piece) for p, what, r, run in moved) and not standing(k)
               and (comes_from(run0, k) == comes_from(run1, k) if k[3] is not None else not n['basis'])]
    n['unowned'] = len(unowned)
    return n, dep, unowned


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('outdir'); ap.add_argument('--list', type=int, default=5)
    a = ap.parse_args()
    jobs = sorted(d for d in glob.glob(os.path.join(a.outdir, '*')) if os.path.exists(os.path.join(d, '_all.json')))
    if not jobs:
        sys.exit(f'{a.outdir}: no job with _all.json')
    names = sorted({os.path.basename(p)[:-5] for d in jobs for p in glob.glob(os.path.join(d, '*.json'))
                    if not p.endswith('.decisions.json')} - {'_all'})
    cols = ('own', 'apart', 'idle', 'left', 'handed', 'downstr', 'undecl', 'bars', 'unowned', 'layout', 'basis')
    print(f'{len(jobs)} jobs\n{"rule":20}' + ''.join(f'{c:>9}' for c in cols) + '  depends on it')
    bad = False
    for rule in names:
        total, deps, shown = collections.Counter(), collections.Counter(), []
        for d in jobs:
            if not os.path.exists(os.path.join(d, rule + '.json')):
                continue
            n, dep, unowned = compare(os.path.join(d, '_all'), os.path.join(d, rule), rule)
            total += n; deps += dep
            shown += [(os.path.basename(d),) + k for k in unowned]
        bad |= bool(total['left'] or total['undecl'] or total['unowned'])
        print(f'{rule:20}' + ''.join(f'{total[c]:>9}' for c in cols) + '  ' + ', '.join(f'{k} {v}' for k, v in deps.most_common()))
        for x in shown[:a.list]:
            print('    unowned: job %s page %s system %s staff %s bar %s: %s' % (
                x[:4] + ('(clef)' if x[4] is None else x[4], x[5][0] + ('' if x[5][1] is None else ' at ' + x[5][1]))))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
