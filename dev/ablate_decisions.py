#!/usr/bin/env python3
"""Does switching one rule off take away its own decisions and nothing else?

    python dev/ablate_decisions.py OUTDIR [--list N]

OUTDIR is what dev/ablate.py wrote: OUTDIR/<job>/_all.json with _all.decisions.json (every rule on) and, for each
rule, <rule>.json with <rule>.decisions.json (that rule off). For every rule, over all jobs:

  own       decisions of the rule with every rule on (how often it fires)
  left      decisions of the rule that are still there with it off: must be 0, else the switch does not reach
            every place the rule acts
  handed    decisions of other rules that went or came with it off, where the other rule is registered as following
            the rule that changed there (rules.REGISTRY[other].follows: it decides only where that one did not), or
            is no-rule (no rule decided): the dependency is declared. The same, wherever it is, where the rule
            switched off is registered as following the other (keyboard-no-cross, which only keeps cross-heads from
            a staff, has nothing to keep it from when cross-heads is off)
  downstr   decisions of other rules that went or came with it off, where the other rule is registered as reading
            what changed there: the adopted version of a bar (reads adopted), an engine's reading (reads audiveris
            or homr, where the change is to field a, h, a.dur ...; such a change also changes the adopted version
            of its bar and may change the bar lengths the staves of its system vote), or a value its evidence names (evidence clef,
            and a decision of field clef changed). All three only "there", which is the rule's own bar, staff or system; with evidence
            other-staves the same bar column of the system; with neighbour-bars its staff in the same system and the
            systems next to it; with other-systems anywhere.
            Also a copy (carried: what the second fusion decided, taken along with a bar or a page by
            second-reading) on a page where a decision of second-reading itself went or came and is explained:
            whether the copy is there is that choice's doing, not the doing of the rule whose name it keeps.
            And a copy of what the second fusion decided about the bars of a system, on a page that has such
            copies in one run only, one of them of the rule switched off: with that decision gone the two fusions
            count the bars of the page differently, the page is taken whole and none of its copies is taken along
            (a page taken whole from the main fusion is no decision and leaves no record of its own).
            And every copy, when the rule switched off is second-reading itself.
            Both are followed round by round: a decision so explained changes something in its turn (a choice
            handed on changes the adopted version of its bar, which the corrections read), and what that explains
            is counted the same way.
  undecl    decisions of other rules that went or came with it off and are neither of these: must be 0, each is a
            dependency between rules that the registry does not show
  bars      staff-bars whose adopted reading changed, and staves whose clef changed (as ablate.py counts them)
  unowned   changed staff-bars at which the rule had no decision and no other rule's decision came or went, and
            where no decision that stands in both runs reads what changed (repeat-sign's, which makes the bar the bar
            before it, hands on whatever changed in that one): a change no record explains

A decision is the same one when rule, place, field, before and after are the same. A job in which the systems
themselves are other with the rule off (another layout) is counted under "layout" and left out of the rest: places
cannot be compared there. Exit 1 when any "left", "undecl" or "unowned" is not 0."""
import argparse, collections, glob, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import rules


CARRIER = 'second-reading'      # the rule whose choices take copies of the other fusion's decisions along (fuse.merge)


def decisions(path):
    """-> {identity of a decision: its record}"""
    if not os.path.exists(path):
        sys.exit(f'{path}: no decisions beside the fusion (made before stage 2B?)')
    return {json.dumps([r['rule'], r['at'], r['field'], r['before'], r['after']], sort_keys=True): r
            for r in json.load(open(path))['decisions']}


def bars(path):
    """-> (the layout, {(page, system, staff, col): what was adopted there})"""
    f = json.load(open(path))
    out = {}
    for s in f['systems']:
        for k, st in enumerate(s['staves']):
            out[s['page'], s['system'], k, None] = json.dumps(st.get('clef'))      # the staff itself: its clef
            for c, b in enumerate(st['bars']):
                out[s['page'], s['system'], k, c] = json.dumps(
                    [b.get('events'), b.get('L'), b.get('key'), b.get('unpitched'), s['repeats'][c], s['endings'][c]], sort_keys=True)
    return [(s['page'], s['system'], s['ncol'], len(s['staves'])) for s in f['systems']], out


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
    A change to the bar lines of a system (field extents) is a change to homr's reading of its bars as well."""
    f, p = r['field'], place(r)
    engine = {'a': 'audiveris', 'h': 'homr'}.get(f.split('.')[0]) if f in ('a', 'h') or f[:2] in ('a.', 'h.') else None
    if f == 'extents':
        engine = 'homr'     # homr gives no bar lines: its notes are put into the bars by where the bar lines stand
    one_bar = p[2] is not None and p[3] is not None
    out = [(p, {f} | ({engine} if engine else set()) | ({'adopted'} if one_bar or engine else set()))]
    if engine:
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


def layout_copy(r):
    """a copy of what the second fusion decided about the bars of a system: fuse.merge takes these along for every
    system of a page that it goes through bar by bar, and for none of a page it takes whole"""
    return bool(r.get('carried')) and 'col' not in r['at'] and r['field'] in ('ncol', 'extents')


def compare(base, off, rule):
    """one job, one rule -> counts, the dependent rules, the unexplained bars"""
    (lay0, b0), (lay1, b1) = bars(base + '.json'), bars(off + '.json')
    d0, d1 = decisions(base + '.decisions.json'), decisions(off + '.decisions.json')
    n = collections.Counter(own=sum(r['rule'] == rule for r in d0.values()))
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
    # Pages that have copies of what the second fusion decided about the bars of their systems in one run and none
    # in the other, a copy of the rule's own decision among them: the two fusions count the bars of the page alike
    # only with the rule on (or only with it off), and a page they count differently is taken whole (fuse.merge)
    copies = [collections.defaultdict(list), collections.defaultdict(list)]
    for k, d in enumerate((d0, d1)):
        for r in d.values():
            if layout_copy(r):
                copies[k][r['at']['page']].append(r['rule'])
    left_alone = {p for p in set(copies[0]) ^ set(copies[1]) if rule in copies[0].get(p, []) + copies[1].get(p, [])}
    source = [(rule, q, w) for r in own for q, w in what(r)]
    kinds = {}
    before = getattr(rules.REGISTRY.get(rule), 'follows', None) or ()
    while True:
        found = []
        for i, r in enumerate(rest):
            if i in kinds:
                continue
            reg = rules.REGISTRY.get(r['rule'])
            reads, evidence = set(getattr(reg, 'reads', ())), set(getattr(reg, 'evidence', ()))
            after = (getattr(reg, 'follows', None) or ()) if r['rule'] != 'no-rule' else None       # no-rule follows every rule
            p = place(r)
            k = 'handed' if r['rule'] in before else None     # a rule the one switched off follows: wherever it is
            for by, q, w in source:
                if (after is None or by in after) and near(p, q, evidence, order):
                    k = 'handed'; break
                if (w & evidence or w & reads) and near(p, q, evidence, order):
                    k = 'downstr'
            if not k and r.get('carried') and any(j in kinds and rest[j]['rule'] == CARRIER and not rest[j].get('carried')
                                                  and rest[j]['at']['page'] == r['at']['page'] for j in range(len(rest))):
                k = 'downstr'       # a copy goes or comes with the choice that carries it
            if not k and r.get('carried') and rule == CARRIER:
                k = 'downstr'       # second-reading itself is off: nothing is taken from the second fusion, no copy either
            if not k and layout_copy(r) and r['at']['page'] in left_alone:
                k = 'downstr'       # the page is no longer taken bar by bar: all its copies go together
            if k:
                kinds[i] = k; found += [(r['rule'], q, w) for q, w in what(r)]
        if not found:
            break
        source += found
    n.update(kinds.get(i, 'undecl') for i in range(len(rest)))
    dep = collections.Counter(r['rule'] + ('' if i in kinds else ' (undeclared)') for i, r in enumerate(rest))
    explained = [q for _, q, _ in source] + [place(r) for r in rest]
    changed = [k for k in b0 if b0[k] != b1.get(k)]
    n['bars'] = len(changed)
    # A bar that changed with no decision coming or going is still explained where a decision that stands in both
    # runs reads what changed: repeat-sign's 'this bar is the bar before it' takes over whatever changed there
    def standing(k):
        for key, r in d0.items():
            if key in d1 and covers(place(r), k):
                reg = rules.REGISTRY.get(r['rule'])
                reads, evidence = set(getattr(reg, 'reads', ())), set(getattr(reg, 'evidence', ()))
                if any((w & evidence or w & reads) and q != place(r) and near(place(r), q, evidence, order) for _, q, w in source):
                    return True
        return False
    unowned = [k for k in changed if not any(covers(p, k) for p in explained) and not standing(k)]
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
    cols = ('own', 'left', 'handed', 'downstr', 'undecl', 'bars', 'unowned', 'layout')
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
            print('    unowned: job %s page %s system %s staff %s bar %s' % (x[:4] + ('(clef)' if x[4] is None else x[4],)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
