#!/usr/bin/env python3
"""What is each rule of the fusion worth? Fuse every job once with all rules and once without each rule, and count
the staff-bars whose reading changes.

usage: ablate.py OUTDIR JOB.json [JOB.json ...] [--rules a,b]

A rule that changes no bar anywhere does nothing we can measure. Which of the changed bars the rule set right is
not known here: compare with a checked reading (the bars a review found right must stay as they are).
Prints one line per rule: bars changed in each job, and writes OUTDIR/<job>/<rule>.json."""
import argparse, json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
import rules


def bars(path):
    """-> {(system, staff, bar): reading}, or None when the layout itself is another"""
    f = json.load(open(path))
    out = {('layout',): [(s['page'], s['ncol'], len(s['staves'])) for s in f['systems']]}
    for i, s in enumerate(f['systems']):
        for k, st in enumerate(s['staves']):
            out['clef', i, k] = st['clef']
            for c, b in enumerate(st['bars']):
                out[i, k, c] = (b.get('events'), b.get('L'), b.get('key'), b.get('unpitched'), s['repeats'][c], s['endings'][c])
    return out


def fuse(job, out, skip):
    os.makedirs(os.path.dirname(out), exist_ok=True)
    r = subprocess.run([sys.executable, os.path.join(HERE, '..', 'pipeline', 'fuse.py'), job, '--out', out],
                       env=dict(os.environ, CSA_SKIP_RULES=skip), capture_output=True, text=True)
    return r.returncode == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('outdir'); ap.add_argument('jobs', nargs='+'); ap.add_argument('--rules')
    a = ap.parse_args()
    names = a.rules.split(',') if a.rules else list(rules.RULES)
    labels = [f'{i + 1}-' + os.path.basename(os.path.dirname(os.path.abspath(j))) for i, j in enumerate(a.jobs)]   # two jobs may share a folder name
    base = {}
    for j, lab in zip(a.jobs, labels):
        p = os.path.join(a.outdir, lab, '_all.json')
        base[lab] = bars(p) if fuse(j, p, '') else None
    print('bars per job:', {lab: len(b) if b else 'failed' for lab, b in base.items()})
    print(f'{"rule":18}' + ''.join(f'{lab[:10]:>11}' for lab in labels) + '   total')
    for name in names:
        row = []
        for j, lab in zip(a.jobs, labels):
            p = os.path.join(a.outdir, lab, name + '.json')
            if base[lab] is None or not fuse(j, p, name):
                row.append('fail'); continue
            got = bars(p)
            if got['layout',] != base[lab]['layout',]:
                row.append('layout'); continue
            row.append(sum(json.dumps(got[k], sort_keys=True) != json.dumps(base[lab][k], sort_keys=True) for k in got))
        total = sum(x for x in row if isinstance(x, int))
        print(f'{name:18}' + ''.join(f'{x:>11}' for x in row) + f'{total:>8}' + ('  +layout' if 'layout' in row else ''), flush=True)


if __name__ == '__main__':
    main()
