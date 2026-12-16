#!/usr/bin/env python3
"""Are the engines' readings left as they were read? Runs the steps after the engines on a copy of each job (as
dev/snapshot.py does) with every reading watched: the notes of each staff and bar as readings.py gives them to
fuse.py (Audiveris' bars, homr's events), and the bars' "a" and "h" as every later step loads them from
work/fused.json. Each change made to them in place is kept with the place in the pipeline that made it
(module, function, line) and the bar it belongs to.

  readings_check.py OUTDIR JOB.json ... [--host URL] [--snapshot DIR]

OUTDIR/<job name>.json: "changed": the bar readings ("a" or "h" of [page, system, staff, column]) whose content at
the end of a step is not what it was when fuse_page made the bar (or the step loaded fused.json), with the places
that changed them; "calls": every call that changed a reading's list or event, also those that put back what was
there; "derived": how many bar readings fuse_page made anew from the engine's (another octave, dots taken off,
homr's notes counted anew in the bar, a breve, a repeat sign's bar emptied), which are no change in place.
OUTDIR/summary.json adds them up by place in the pipeline.
--host: also the arbitration, as dev/snapshot.py does. --snapshot DIR: also keep the artefacts as dev/snapshot.py
make keeps them, to check that watching the readings changed nothing (snapshot.py compare BASELINE DIR).
At the end of stage 2A the list of changes must be empty.
"""
import argparse, atexit, collections, json, os, runpy, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.abspath(os.path.join(HERE, '..', 'pipeline'))
sys.path.insert(0, HERE)


# --- inside a step: containers that note who changes them -------------------------------------------------------

ARMED = {}          # id -> the container, for the containers made here from a reading (not their copies)
CHANGES = []        # (where, what, container id)


def where():
    """the first place in the pipeline on the stack below this module"""
    f = sys._getframe(2)
    while f and not (f.f_code.co_filename.startswith(PIPE + os.sep)):
        f = f.f_back
    return f'{os.path.basename(f.f_code.co_filename)}:{f.f_code.co_name}:{f.f_lineno}' if f else '?'


def note(self, op, key=None):
    if ARMED.get(id(self)) is self:
        CHANGES.append((where(), op if key is None or not isinstance(key, str) else f'{op} {key}', id(self)))


def _watch(cls, ops):
    for op in ops:
        base = getattr(cls.__mro__[1], op)

        def wrapped(self, *a, _op=op, _base=base, **k):
            note(self, _op, a[0] if a and _op in ('__setitem__', '__delitem__', 'pop', 'setdefault') else None)
            return _base(self, *a, **k)
        setattr(cls, op, wrapped)


class WList(list):
    pass


class WDict(dict):
    pass


_watch(WList, ('__setitem__', '__delitem__', '__iadd__', '__imul__', 'append', 'extend', 'insert', 'pop', 'remove',
               'clear', 'sort', 'reverse'))
_watch(WDict, ('__setitem__', '__delitem__', '__ior__', 'pop', 'popitem', 'clear', 'update', 'setdefault'))


def watched(x, seen=None):
    """x with every list and dict in it watched (made anew once: a container met twice stays one)"""
    seen = {} if seen is None else seen
    if id(x) in seen:
        return seen[id(x)]
    if isinstance(x, (list, dict)) and ARMED.get(id(x)) is x:     # watched already: watch what was put into it since, in place
        seen[id(x)] = x
        for k, v in list(enumerate(x) if isinstance(x, list) else x.items()):
            w = watched(v, seen)
            if w is not v:
                (list if isinstance(x, list) else dict).__setitem__(x, k, w)
        return x
    if isinstance(x, list):
        w = WList(); seen[id(x)] = w; w.extend(watched(v, seen) for v in x)
    elif isinstance(x, dict):
        w = WDict(); seen[id(x)] = w; w.update((k, watched(v, seen)) for k, v in x.items())
    else:
        return x
    ARMED[id(w)] = w
    return w


def containers(x, out=None):
    out = [] if out is None else out
    if isinstance(x, (list, dict)):
        out.append(x)
        for v in (x.values() if isinstance(x, dict) else x):
            containers(v, out)
    return out


def bars_of(fused):
    for s in fused.get('systems') or []:
        for k, st in enumerate(s.get('staves') or []):
            for c, b in enumerate(st.get('bars') or []):
                yield (s['page'], s['system'], k, c), b


FIRST = {}           # id of a bar's "a" or "h" -> (it, the hash of its content when the bar was made or loaded)
DERIVED = set()     # ids of the bar readings fuse_page made anew from the engine's (no change in place)


def content(x):
    return json.dumps(x, sort_keys=True, default=str)


def first_seen(fused, derived=False):
    for _, b in bars_of(fused):
        for side in ('a', 'h'):
            r = b.get(side)
            if isinstance(r, list) and id(r) not in FIRST:
                FIRST[id(r)] = (r, content(r))
                if derived and (side == 'a' and ARMED.get(id(r)) is not r or any(ARMED.get(id(e)) is not e for e in r)):
                    DERIVED.add(id(r))


def report(step, fused, path):
    """the changes made in place to the readings of the bars of `fused`: every call that changed one of their lists
    or events (some put back what was there), and the bars whose reading is not what it was when made or loaded"""
    owner = {}
    for pos, b in bars_of(fused):
        for side in ('a', 'h'):
            for c in containers(b.get(side)):
                owner.setdefault(id(c), list(pos) + [side])
    calls = [dict(step=step, where=w, what=op, bar=owner.get(i)) for w, op, i in CHANGES]
    by_bar = collections.defaultdict(set)
    for c in calls:
        if c['bar']:
            by_bar[tuple(c['bar'])].add(c['where'])
    changed, derived = [], collections.Counter()
    for pos, b in bars_of(fused):
        for side in ('a', 'h'):
            r = b.get(side)
            if not isinstance(r, list):
                continue
            derived[side] += id(r) in DERIVED
            was = FIRST.get(id(r))
            if was and was[0] is r and was[1] != content(r):
                changed.append(dict(bar=list(pos) + [side], by=sorted(by_bar.get(tuple(pos) + (side,), ()))))
    json.dump(dict(calls=calls, changed=changed, derived=dict(derived)), open(path, 'w'), indent=0)


def run_step(script, args, path):
    """runs a pipeline script with the readings watched; writes what changed them to `path`"""
    sys.path.insert(0, PIPE)
    step = os.path.basename(script)[:-3]
    sys.argv = [script] + args
    if step == 'fuse':
        import readings, jsonio
        ra, rh = readings.read_audiveris, readings.read_homr
        readings.read_audiveris = lambda *a, **k: {j: dict(r, bars=watched(r['bars'])) for j, r in ra(*a, **k).items()}
        readings.read_homr = lambda *a, **k: {j: dict(r, events=watched(r['events'])) for j, r in rh(*a, **k).items()}
        dump = jsonio.dump_atomic

        def kept(obj, p, *a, **k):
            if os.path.basename(p) == 'fused.json':
                report(step, obj, path)
            return dump(obj, p, *a, **k)
        jsonio.dump_atomic = kept
        import fuse
        made = fuse.fuse_page

        def fuse_page(*a, **k):
            systems = made(*a, **k)
            first_seen(dict(systems=systems), derived=True)
            for _, b in bars_of(dict(systems=systems)):     # what fuse_page made anew is watched from here on too
                for side in ('a', 'h'):
                    if isinstance(b.get(side), list):
                        w = watched(b[side])
                        if w is not b[side]:
                            FIRST[id(w)] = (w, FIRST[id(b[side])][1])
                            if id(b[side]) in DERIVED:
                                DERIVED.add(id(w))
                            b[side] = w
            return systems
        fuse.fuse_page = fuse_page
        return fuse.main()
    loaded = []
    load = json.load

    def watching(fp, *a, **k):
        x = load(fp, *a, **k)
        if os.path.basename(getattr(fp, 'name', '')) == 'fused.json' and isinstance(x, dict):
            for _, b in bars_of(x):
                for side in ('a', 'h'):
                    if isinstance(b.get(side), list):
                        b[side] = watched(b[side])
            first_seen(x)
            loaded.append(x)
        return x
    json.load = watching
    atexit.register(lambda: [report(step, x, path) for x in loaded[:1]] or report(step, {}, path))
    runpy.run_path(script, run_name='__main__')


# --- outside: the jobs ------------------------------------------------------------------------------------------

def check(a):
    import snapshot
    os.makedirs(a.outdir, exist_ok=True)
    total = collections.Counter(); derived = collections.Counter(); bars_by = collections.Counter()
    jobs_with = collections.defaultdict(set)
    for job in a.jobs:
        name = snapshot.job_name(job)
        with tempfile.TemporaryDirectory(prefix='csa-readings-') as tmp:
            root = os.path.join(tmp, 'job'); os.makedirs(root)
            j = snapshot.copy_job(job, root)
            steps = list(snapshot.STEPS)
            if a.host:
                at = [x[0] for x in steps].index('export')
                steps.insert(at, ('arbitrate', 'arbitrate.py', ['--host', a.host], (0,)))
            calls, changed, der, log = [], [], collections.Counter(), []
            for step, script, args, ok in steps:
                args = [x.format(out=os.path.join(root, 'out'), root=root) for x in args]
                if step == 'export' and snapshot.said(root).get('tempo'):
                    args += ['--tempo', str(snapshot.said(root)['tempo'])]
                res = os.path.join(tmp, step + '.json')
                r = subprocess.run([sys.executable, os.path.abspath(__file__), '--step', os.path.join(PIPE, script), res, '--']
                                   + ([] if script == 'review.py' else [j]) + args, capture_output=True, text=True)
                log.append(dict(step=step, code=r.returncode,
                                stderr=[] if r.returncode in ok else r.stderr.replace(tmp, '<tmp>').splitlines()[-5:]))
                if os.path.exists(res):
                    x = json.load(open(res))
                    calls += x['calls']; der.update(x['derived'])
                    changed += [dict(c, step=step) for c in x['changed']]
                if r.returncode not in ok and step in ('fuse', 'voices'):
                    break
            if a.snapshot:
                art = snapshot.collect(root, json.load(open(job)), log)
                dst = os.path.join(a.snapshot, name); os.makedirs(dst, exist_ok=True)
                for k, v in art.items():
                    p = os.path.join(dst, k.replace('/', '__') + ('' if k.endswith('.json') else '.json'))
                    json.dump(v, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=0, sort_keys=True)
        json.dump(dict(changed=changed, calls=calls, derived=dict(der), steps=log),
                  open(os.path.join(a.outdir, name + '.json'), 'w'), indent=0)
        for c in calls:
            total[(c['step'], c['where'], c['what'])] += 1
        for c in changed:
            for w in c['by'] or ['(no call seen)']:
                bars_by[(c['step'], w)] += 1; jobs_with[(c['step'], w)].add(name)
        derived.update(der)
        bad = [x['step'] for x in log if x['stderr']]
        print(f'{name}: {len(changed)} bar readings changed in place ({len(calls)} calls); made anew by fuse_page {dict(der)}'
              + (f'; FAILED {bad}' if bad else ''), flush=True)
    rows = [dict(step=s, where=w, bars_changed=n, jobs=len(jobs_with[(s, w)])) for (s, w), n in bars_by.most_common()]
    json.dump(dict(changed_by_place=rows, calls_by_place=[dict(step=s, where=w, what=o, calls=n) for (s, w, o), n in total.most_common()],
                   derived=dict(derived), jobs=len(a.jobs)), open(os.path.join(a.outdir, 'summary.json'), 'w'), indent=1)
    for r in rows:
        print(f"{r['bars_changed']:7d} bar readings in {r['jobs']:3d} jobs  {r['step']:10s} {r['where']}")
    n = sum(1 for f in os.listdir(a.outdir) if f != 'summary.json' for _ in json.load(open(os.path.join(a.outdir, f)))['changed'])
    print(f'{n} bar readings changed in place in all; calls that changed a reading list or event: {sum(total.values())}; '
          f'bar readings made anew by fuse_page: {dict(derived)}')
    return 1 if n else 0


def main():
    if len(sys.argv) > 1 and sys.argv[1] == '--step':
        script, path = sys.argv[2], sys.argv[3]
        return run_step(script, sys.argv[5:], path)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('outdir'); ap.add_argument('jobs', nargs='+')
    ap.add_argument('--host'); ap.add_argument('--snapshot')
    return check(ap.parse_args())


if __name__ == '__main__':
    sys.exit(main())
