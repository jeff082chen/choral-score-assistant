"""The engines' readings as they are when the bars are made, kept beside the fusion, to check phase 2A against.

    python dev/readings_ref.py make JOB.json REF.json [--fused OUT.json] [--pages 1-3]
        runs fuse.py on the job and writes, for every bar of the fusion, the two readings (a, h) as fuse_page made
        them: before decide() and before any correction. --fused: the fusion itself is written there (the job's
        work/fused.json is not touched).
    python dev/readings_ref.py check REF.json FUSED.json
        how many readings of that fusion differ from the reference. Exit code 1 when any does. On the code before
        phase 2A this counts the readings the corrections wrote into; after it the count must be 0.
    python dev/readings_ref.py project REF.json FUSED.json OUT.json
        that fusion with its readings replaced by those of the reference, every other field as it is: what the
        fusion of the code before phase 2A must look like after it.

How the reference is taken: fuse.fuse_page is wrapped, and every bar it gives back gets a deep copy of its two
readings under two extra keys. The bars keep those through the rest of fuse.py (merge() copies a bar whole), and
they are taken out again before the fusion is written. That the extra keys change nothing is checked by the caller:
the fusion written with --fused must equal the one fuse.py writes itself.

A bar of the fusion is known by (page, system, staff, column).
"""
import argparse, copy, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.join(HERE, '..', 'pipeline')
A0, H0 = '\x00a at creation', '\x00h at creation'


def bars(fused):
    for s in fused['systems']:
        for k, st in enumerate(s['staves']):
            for c, b in enumerate(st['bars']):
                yield f'{s["page"]}.{s["system"]}.{k}.{c}', b


def make(a):
    sys.path.insert(0, PIPE)
    import fuse, tempfile
    inner = fuse.fuse_page

    def fuse_page(*args, **kw):
        systems = inner(*args, **kw)
        for s in systems:
            for st in s['staves']:
                for b in st['bars']:
                    b[A0], b[H0] = copy.deepcopy(b['a']), copy.deepcopy(b['h'])
        return systems
    fuse.fuse_page = fuse_page
    written = {}
    fuse.dump_atomic = lambda obj, path, **how: written.update(obj=obj, how=how)
    with tempfile.TemporaryDirectory() as tmp:
        sys.argv = ['fuse.py', a.job, '--out', os.path.join(tmp, 'fused.json')] + (['--pages', a.pages] if a.pages else [])
        fuse.main()
    fused, how = written['obj'], written['how']
    ref = {}
    for key, b in bars(fused):
        ref[key] = dict(a=b.pop(A0), h=b.pop(H0))
    plain = lambda x: json.loads(json.dumps(x, **how))
    json.dump(plain(ref), open(a.ref, 'w'), ensure_ascii=False)
    if a.fused:
        json.dump(fused, open(a.fused, 'w'), **how)
    print(f'{len(ref)} bars -> {a.ref}')


def check(a):
    ref, fused = json.load(open(a.ref)), json.load(open(a.fused))
    seen = dict(bars(fused))
    if set(seen) != set(ref):
        sys.exit(f'not the same bars: {len(set(seen) ^ set(ref))} only in one of the two')
    changed = {x: sum(seen[k][x] != ref[k][x] for k in ref) for x in 'ah'}
    print(f'{len(ref)} bars; readings that differ from the reference: a {changed["a"]}, h {changed["h"]}')
    sys.exit(1 if changed['a'] or changed['h'] else 0)


def project(a):
    ref, fused = json.load(open(a.ref)), json.load(open(a.fused))
    for key, b in bars(fused):
        b['a'], b['h'] = ref[key]['a'], ref[key]['h']
    json.dump(fused, open(a.out, 'w'), ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('make'); p.add_argument('job'); p.add_argument('ref'); p.add_argument('--fused'); p.add_argument('--pages')
    p = sp.add_parser('check'); p.add_argument('ref'); p.add_argument('fused')
    p = sp.add_parser('project'); p.add_argument('ref'); p.add_argument('fused'); p.add_argument('out')
    a = ap.parse_args()
    dict(make=make, check=check, project=project)[a.cmd](a)


if __name__ == '__main__':
    main()
