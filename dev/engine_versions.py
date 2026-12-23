#!/usr/bin/env python3
"""Writes into the step records of our own piece folders which version of the engines read them, where the folder's run.log says so.

A record without a version is of an unknown one, and run.py reads the pages again. For the development scores, read before the
versions were recorded, that would be hours of reading for the same result. For those folders only, and run by hand: run.py never calls it.

  engine_versions.py OUT_DIR ...           what would be written
  engine_versions.py --write OUT_DIR ...   write it

The version is taken from run.log only where every run in it names the same one: a step does not say in which run it last ran. Where
there is no run.log, the runs differ or a run names none, nothing is written and the pages are read again. A record that has a
version is left as it is."""
import argparse, json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
from jsonio import dump_atomic  # noqa: E402

ENGINE = {'audiveris': ('audiveris', 'Audiveris'), 'audiveris-rect': ('audiveris', 'Audiveris'),
          'audiveris-heads': ('audiveris', 'Audiveris'), 'homr': ('homr', 'homr')}


def said(log, program, name):
    """the one version every run in the log names, or None"""
    runs = re.split(r'^== run\.py ', log, flags=re.M)
    if runs[0].strip() or len(runs) < 2:
        return None         # something ran before the first run that names its programs
    found = {m.group(1) if (m := re.search(rf'^  {program}: {name} (\S+) \(', r, re.M)) else None for r in runs[1:]}
    return found.pop() if len(found) == 1 else None


def fill(out, write=False):
    """-> what was (or would be) written: {step: version}, and the steps left without one"""
    steps, log = os.path.join(out, 'work', 'steps.json'), os.path.join(out, 'run.log')
    rec = json.load(open(steps)); text = open(log).read() if os.path.exists(log) else ''
    put, left = {}, []
    for key, (program, name) in ENGINE.items():
        if key in rec and rec[key].get('engine', 'unknown') == 'unknown':
            v = said(text, program, name)
            if v:
                put[key] = rec[key]['engine'] = v
            else:
                left.append(key)
    if put and write:
        dump_atomic(rec, steps, indent=1)
    return put, left


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out', nargs='+'); ap.add_argument('--write', action='store_true')
    a = ap.parse_args()
    for o in a.out:
        put, left = fill(o, a.write)
        print(f'{o}: ' + (', '.join(f'{k} {v}' for k, v in put.items()) or 'nothing to write') + (f'; not known: {", ".join(left)}' if left else ''))
