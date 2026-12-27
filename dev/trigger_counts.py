#!/usr/bin/env python3
"""How often does each rule decide? One row per registered rule (pipeline/rules.py), in the order registered, and
one for no-rule (what stands where no rule decided), counted from the decisions written beside each fusion
(pipeline/decisions.py: decisions.json in three parts) and those of the model (adopted.json).

usage: trigger_counts.py DIR [DIR ...] > counts.tsv

A DIR is a folder dev/snapshot.py made or a work folder: decisions.json, and adopted.json with those of the model's step
(a snapshot of before 2026-12-27 holds these in decisions.json, under decisions, step other than fuse). Its score is the part of its name
before '__' (dev/snapshot.py names a job 001__01-piece), else the whole name.

Columns, each a count of decisions, none folded into another:
  main       decisions of the main fusion (fusions[0])
  other      decisions of the other fusions together (fusions[1:])
  merged     decisions of the merges and of the steps after the last one (merges, and decisions of step fuse)
  model      decisions of the model's step (grace_check.py: adopted.json, or decisions of another step)
  scores     the scores in which the rule decided anything, in any column
  jobs       the jobs (DIRs) in which it did"""
import collections, glob, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import decisions, rules

COLUMNS = ('main', 'other', 'merged', 'model')


def parts(d):
    """-> [(column, decisions)] of one folder"""
    x = json.load(open(os.path.join(d, 'decisions.json')))
    fusions = x.get('fusions') or []
    out = [('main', fusions[0]['decisions'] if fusions else [])]
    out += [('other', f['decisions']) for f in fusions[1:]]
    out += [('merged', m['decisions']) for m in x.get('merges') or []]
    out += [('merged', [r for r in x.get('decisions') or [] if r.get('step') == 'fuse'])]
    out += [('model', [r for r in x.get('decisions') or [] if r.get('step') != 'fuse'])]
    ad = os.path.join(d, 'adopted.json')
    if os.path.exists(ad):
        out.append(('model', json.load(open(ad)).get('decisions') or []))
    return out


def count(dirs):
    n = collections.defaultdict(collections.Counter); scores = collections.defaultdict(set); jobs = collections.Counter()
    for d in dirs:
        name = os.path.basename(os.path.normpath(d))
        seen = set()
        for col, recs in parts(d):
            for r in recs:
                n[r['rule']][col] += 1; seen.add(r['rule'])
        for rule in seen:
            scores[rule].add(name.split('__')[0]); jobs[rule] += 1
    return n, scores, jobs


def main():
    dirs = [d for a in sys.argv[1:] for d in sorted(glob.glob(a)) if os.path.exists(os.path.join(d, 'decisions.json'))]
    if not dirs:
        sys.exit(__doc__)
    n, scores, jobs = count(dirs)
    names = list(rules.REGISTRY) + [decisions.NO_RULE]
    names += sorted(set(n) - set(names))     # a name in the decisions that is no rule: shown, so it is seen
    print('\t'.join(('rule',) + COLUMNS + ('scores', 'jobs')))
    for name in names:
        print('\t'.join([name] + [str(n[name][c]) for c in COLUMNS] + [str(len(scores[name])), str(jobs[name])]))


if __name__ == '__main__':
    main()
