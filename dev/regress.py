#!/usr/bin/env python3
"""Does a change to the fusion alter what is read from scores already read? Fuses each job again from the engine
outputs it has and compares the played reading, bar by bar, with the one kept from before.

  regress.py BASELINES JOB.json ...            fuse again and report the staff-bars that differ
  regress.py BASELINES JOB.json ... --update   keep the present reading as the baseline

BASELINES is a folder of your own, outside the repository: the readings are derived from the scores. A job needs
work/staves.json and work/omr/ (run.py leaves them). tests/ holds what must stay true on made-up bars; this tells
what a change does on real scores, which must then be looked at."""
import argparse, json, os, subprocess, sys
from fractions import Fraction as F

HERE = os.path.dirname(os.path.abspath(__file__))


def played(b):
    return sorted((str(F(e['onset'])), str(F(e['dur'])),
                   tuple(sorted((p[0], p[1], p[2], bool(t)) for p, t in zip(e['pitches'], e.get('ties') or [False] * len(e['pitches'])))),
                   bool(e.get('fermata')), tuple(map(tuple, e.get('grace') or []))) for e in b.get('events') or [] if not e['rest'])


def differing(new, old):
    """-> [(system, bar counted through the piece, staff)] or None when the layout itself differs"""
    shape = lambda f: [(s['ncol'], len(s['staves'])) for s in f['systems']]
    if shape(new) != shape(old):
        return None
    out, bar = [], 0
    for si, (s, t) in enumerate(zip(new['systems'], old['systems'])):
        out += [(si, bar + c + 1, k) for k, (x, y) in enumerate(zip(s['staves'], t['staves']))
                for c, (p, q) in enumerate(zip(x['bars'], y['bars'])) if played(p) != played(q)]
        bar += s['ncol']
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('baselines'); ap.add_argument('jobs', nargs='+'); ap.add_argument('--update', action='store_true')
    a = ap.parse_args()
    os.makedirs(a.baselines, exist_ok=True)
    changed = 0
    for i, job in enumerate(a.jobs):
        name = f'{i + 1}-' + os.path.basename(os.path.dirname(os.path.abspath(job)))
        base, now = os.path.join(a.baselines, name + '.json'), os.path.join(a.baselines, name + '.now.json')
        r = subprocess.run([sys.executable, os.path.join(HERE, '..', 'pipeline', 'fuse.py'), job, '--out', now], capture_output=True, text=True)
        if r.returncode:
            print(f'{name}: fuse failed\n{r.stderr[-400:]}'); changed += 1; continue
        if a.update or not os.path.exists(base):
            os.replace(now, base); print(f'{name}: baseline kept'); continue
        d = differing(json.load(open(now)), json.load(open(base)))
        total = sum(len(st['bars']) for s in json.load(open(base))['systems'] for st in s['staves'])
        print(f'{name}: ' + ('layout differs' if d is None else f'{len(d)} of {total} staff-bars differ' + (f': {d}' if d else '')))
        changed += d is None or bool(d)
    sys.exit(1 if changed else 0)


if __name__ == '__main__':
    main()
