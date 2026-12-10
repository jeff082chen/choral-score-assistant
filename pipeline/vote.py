#!/usr/bin/env python3
"""Let one more OMR engine break ties between the two main engines. Rules only, no reference, no model.

usage: vote.py JOB.json ENGINE_DIR [--pattern "p-{page:03d}.s{k}.musicxml"] [--status prior,model] [--out fused.json]

ENGINE_DIR holds what the extra engine read: one MusicXML per system (k counts the systems of a page from 1, top to
bottom). The engine is used only as a vote, never as a source of notes of its own:
  1. A system file counts only if it has parts with exactly as many bars as the system.
  2. For every staff, the engine part that belongs to it is the one that agrees best with the bars of that staff
     on which the two main engines already agree (whole-octave shift allowed). It must agree on at least two such
     bars and on at least half of them; otherwise the engine has no say on this staff in this system.
  3. On a bar where the two main engines differ and no rule decided (status in --status), the engine votes for the
     reading it equals note for note. A bar it reads differently from both is left as it was.
A voted bar gets status "vote". Run it after fuse.py and voices.py and before arbitrate.py, so that the local model
is asked only about what is still open.
"""
import argparse, collections, json, os, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, '..', 'skill', 'scripts'))
import mxl

MIN_AGREE, MIN_SHARE = 2, 0.5


def notes(events):
    out = set()
    for e in events or []:
        if not e['rest']:
            for p in e['pitches']:
                out.add((F(e['onset']), F(e['dur']), p[0], int(p[1]), int(p[2])))
    return frozenset(out)


def shifted(ns, k):
    return frozenset((o, d, s, a, octv + k) for o, d, s, a, octv in ns)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('engine_dir'); ap.add_argument('--pattern', default='p-{page:03d}.s{k}.musicxml')
    ap.add_argument('--status', default='prior,model'); ap.add_argument('--out')
    a = ap.parse_args()
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    path = os.path.join(work, 'fused.json')
    fused = json.load(open(path))
    wanted = set(a.status.split(','))
    c = collections.Counter(); kpage = collections.Counter()
    for s in fused['systems']:
        kpage[s['page']] += 1
        f = os.path.join(a.engine_dir, a.pattern.format(page=s['page'], k=kpage[s['page']]))
        parts = []
        if os.path.exists(f):
            try:
                parts = [[notes(m['events']) for m in p['measures']] for p in mxl.read(f)]
            except Exception:
                c['system_files_unreadable'] += 1
        parts = [p for p in parts if len(p) == s['ncol']]
        c['systems'] += 1; c['systems_usable'] += bool(parts)
        for st in s['staves']:
            open_bars = [i for i, b in enumerate(st['bars']) if b.get('status') in wanted and b.get('a') is not None
                         and b.get('h') is not None and notes(b['a']) != notes(b['h'])]
            if not open_bars:
                continue
            c['open_bars'] += len(open_bars)
            agree = [i for i, b in enumerate(st['bars']) if b.get('status') == 'agree' and notes(b['events'])]
            best = (0, None)
            for p in parts:
                for k in (0, -1, 1):
                    e = [shifted(x, -k) for x in p]
                    n = sum(e[i] == notes(st['bars'][i]['events']) for i in agree)
                    if n > best[0]:
                        best = (n, e)
            if best[1] is None or best[0] < MIN_AGREE or best[0] < MIN_SHARE * len(agree):
                c['no_vote_no_reliable_part'] += len(open_bars); continue
            for i in open_bars:
                b = st['bars'][i]
                side = 'a' if best[1][i] == notes(b['a']) else 'h' if best[1][i] == notes(b['h']) else None
                if side is None:
                    c['no_vote_differs_from_both'] += 1; continue
                src = 'audiveris' if side == 'a' else 'homr'
                c['voted'] += 1; c['voted_changing_the_bar'] += src != b.get('source')
                b.update(events=b[side], status='vote', source=src, uncertain=False, decided_from=b.get('status'))
    json.dump(fused, open(a.out or path, 'w'))
    print(json.dumps(dict(c)))


if __name__ == '__main__':
    main()
