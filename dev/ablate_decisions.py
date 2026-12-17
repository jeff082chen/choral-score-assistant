#!/usr/bin/env python3
"""Does switching one rule off take away its own decisions and nothing else?

    python dev/ablate_decisions.py OUTDIR [--list N]

OUTDIR is what dev/ablate.py wrote: OUTDIR/<job>/_all.json with _all.decisions.json (every rule on) and, for each
rule, <rule>.json with <rule>.decisions.json (that rule off). For every rule, over all jobs:

  own       decisions of the rule with every rule on (how often it fires)
  left      decisions of the rule that are still there with it off: must be 0, else the switch does not reach
            every place the rule acts
  handed    decisions of other rules that went or came with it off, where the other rule is registered as following
            this one (rules.REGISTRY[other].follows: it decides only where this one did not), or is no-rule (no rule
            decided): the dependency is declared
  downstr   decisions of other rules that went or came with it off, where the other rule is registered as reading
            the adopted version (reads has adopted) and the decision is about a bar at which this rule had a decision
            or a handed one went or came: the rule works on what was adopted there, and that is another version now
            Also counted here: a rule registered with evidence naming a field this rule decides (evidence clef,
            and this rule has decisions of field clef): it reads what this rule decided
  undecl    decisions of other rules that went or came with it off and are neither of these: must be 0, each is a
            dependency between rules that the registry does not show
  bars      staff-bars whose adopted reading changed, and staves whose clef changed (as ablate.py counts them)
  unowned   changed staff-bars at which the rule had no decision and no other rule's decision came or went: a
            change no record explains

A decision is the same one when rule, place, field, before and after are the same. A job in which the systems
themselves are other with the rule off (another layout) is counted under "layout" and left out of the rest: places
cannot be compared there. Exit 1 when any "left", "undecl" or "unowned" is not 0."""
import argparse, collections, glob, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import rules


def follows(other, rule):
    """is the other rule declared to decide only where this one did not?"""
    return other == 'no-rule' or rule in (getattr(rules.REGISTRY.get(other), 'follows', None) or ())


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


def compare(base, off, rule):
    """one job, one rule -> counts, the dependent rules, the unexplained bars"""
    (lay0, b0), (lay1, b1) = bars(base + '.json'), bars(off + '.json')
    d0, d1 = decisions(base + '.decisions.json'), decisions(off + '.decisions.json')
    n = collections.Counter(own=sum(r['rule'] == rule for r in d0.values()))
    if lay0 != lay1:
        n['layout'] = 1
        return n, collections.Counter(), []
    n['left'] = sum(r['rule'] == rule for r in d1.values())
    gone = [r for k, r in d0.items() if k not in d1 and r['rule'] != rule]
    new = [r for k, r in d1.items() if k not in d0 and r['rule'] != rule]
    moved = {place(r) for r in gone + new if follows(r['rule'], rule)} | {place(r) for r in d0.values() if r['rule'] == rule}

    fields = {r['field'] for r in d0.values() if r['rule'] == rule}      # what this rule decides

    def kind(r):
        if follows(r['rule'], rule):
            return 'handed'
        reads = getattr(rules.REGISTRY.get(r['rule']), 'reads', ())
        if fields & set(getattr(rules.REGISTRY.get(r['rule']), 'evidence', ())):
            return 'downstr'
        return 'downstr' if 'adopted' in reads and place(r)[3] is not None and any(covers(p, place(r)) for p in moved) else 'undecl'
    n.update(kind(r) for r in gone + new)
    dep = collections.Counter(r['rule'] + ('' if kind(r) != 'undecl' else ' (undeclared)') for r in gone + new)
    explained = [place(r) for r in gone + new] + [place(r) for r in d0.values() if r['rule'] == rule]
    changed = [k for k in b0 if b0[k] != b1.get(k)]
    n['bars'] = len(changed)
    unowned = [k for k in changed if not any(covers(p, k) for p in explained)]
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
