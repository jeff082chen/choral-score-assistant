#!/usr/bin/env python3
"""Does a change alter what the whole pipeline writes for scores already read? Runs every step after the engines
again on a copy of each job (the engine outputs, the page images and the user's answers are the input) and keeps
all that the steps write in one comparable form.

  snapshot.py make OUTDIR JOB.json ...     run the steps and keep OUTDIR/<parent>__<folder>/ (one JSON file per artefact)
  snapshot.py compare OLD NEW [--added decisions.json]   what differs, artefact by artefact; exit 1 when anything
                                           does. --added: artefacts only NEW may hold (newer code adds them)

Steps run: fuse, percussion, voices, questions, export (no audio), review list, lyrics, the report as run.py writes it;
with --host also the grace check (grace_check.py), between the questions and the export, asking the model at that address (dev/model_tape.py replay
answers there from a tape, without a model). Not run: the engines (their outputs are the input) and the other
steps that call a model (guide, roman, answer).
The job folder itself is never written to: its work folder is copied (page images and engine outputs by link).
"The same" means the same in every field of every artefact below: a restructuring step must leave all of them
equal; a step meant to change the reading is judged on the list of differences.
Both snapshots of a comparison must come from the same machine: the text reading (tesseract) differs by version.
OUTDIR is a folder of your own outside the repository when the jobs are scores that may not be published.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile
# the steps run here hold the engines' readings so that a change to them fails (pipeline/frozen.py)
os.environ.setdefault('CSA_GUARD_READINGS', '1')
HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.join(HERE, '..', 'pipeline')
REPORT = 'import sys; sys.path.insert(0, sys.argv[1]); import run; run.report(sys.argv[2])'     # out/report.md, by the function run.py itself calls
INPUTS = ('staves.json', 'page_info.json', 'pieces.json')       # of the work folder, copied
LINKED = ('pages', 'rect', 'omr')           # large inputs no step after the engines writes to
STEPS = [       # (name, script, arguments after the job, exit codes that are no failure)
    ('fuse', 'fuse.py', [], (0,)),
    ('percussion', 'percussion.py', [], (0,)),
    ('voices', 'voices.py', [], (0,)),
    ('questions', 'questions.py', ['--out', '{out}'], (0, 3)),
    ('export', 'export.py', ['--out', '{out}', '--no-audio'], (0,)),
    ('review', 'review.py', ['{root}'], (0,)),
    ('lyrics', 'lyrics.py', [], (0,)),
    ('report', None, [], (0,)),
]


def copy_job(job, to):
    """the job folder as the steps need it, in `to`: nothing they write lands in the original"""
    src = os.path.dirname(os.path.abspath(job))
    cfg = json.load(open(job))
    work = cfg.get('work', 'work')
    os.makedirs(os.path.join(to, work))
    for name in os.listdir(src):
        p = os.path.join(src, name)
        if name in (work, 'out') or os.path.isdir(p):
            continue
        (os.symlink if name.lower().endswith('.pdf') else shutil.copy)(p, os.path.join(to, name))
    for name in os.listdir(os.path.join(src, work)):
        p, q = os.path.join(src, work, name), os.path.join(to, work, name)
        if name in LINKED:
            os.symlink(p, q)
        elif name in INPUTS or name == 'ocr':
            (shutil.copytree if os.path.isdir(p) else shutil.copy)(p, q)
        # everything else in the work folder is written by the steps run here
    return os.path.join(to, os.path.basename(job))


def said(root):
    """what the user set in their answer (answers.json "settings"), which run.py hands to the steps as options"""
    p = os.path.join(root, 'answers.json')
    return (json.load(open(p)) if os.path.exists(p) else {}).get('settings') or {}


def midi(path):
    """a MIDI file as plain data: every message of every track with its time in ticks"""
    import mido
    m = mido.MidiFile(path)
    out = dict(ticks_per_beat=m.ticks_per_beat, tracks=[])
    for tr in m.tracks:
        t, rows = 0, []
        for msg in tr:
            t += msg.time
            d = msg.dict(); d.pop('time')
            rows.append([t, d])
        out['tracks'].append(rows)
    return out


def timeless(x):
    """an artefact without how long the model took (grace_check.py keeps the seconds of each answer, review.py shows
    them): the one thing in the outputs that is not the same from run to run"""
    if isinstance(x, dict):
        return {k: timeless(v) for k, v in x.items() if k != 'seconds'}
    if isinstance(x, list):
        return [timeless(v) for v in x]
    return re.sub(r'("|&quot;)seconds\1: ?[0-9.]+(, ?)?', '', x) if isinstance(x, str) else x


def with_adopted(work, fused):
    """the fusion with what grace_check.py adopted laid over it (stage 2A, step 3: work/adopted.json), so that it can
    be compared with the fused.json of the code before, which grace_check.py rewrote. Written here from the description
    of the file, not by calling the pipeline, so that the two are a check on each other:
      {"fused": sha256 of work/fused.json, "voices": sha256 of work/voices.json,
       "top": {field: value}, "bars": {"PAGE.SYSTEM.STAFF.COLUMN": {field: value, or null for a field taken away}}}
    A file that was made for another fused.json or voices.json is not laid over, and the snapshot fails."""
    ad = json.load(open(os.path.join(work, 'adopted.json')))
    sha = lambda name: hashlib.sha256(open(os.path.join(work, name), 'rb').read()).hexdigest()
    if ad.get('fused') != sha('fused.json') or ad.get('voices') != sha('voices.json'):
        raise SystemExit(f'{work}: adopted.json was made for another fused.json or voices.json')
    fused.update(ad.get('top') or {})
    todo = dict(ad.get('bars') or {})
    for s in fused['systems']:
        for k, st in enumerate(s['staves']):
            for c, b in enumerate(st['bars']):
                for field, value in (todo.pop(f'{s["page"]}.{s["system"]}.{k}.{c}', None) or {}).items():
                    if value is None:
                        b.pop(field, None)
                    else:
                        b[field] = value
    if todo:
        raise SystemExit(f'{work}: adopted.json names bars the fusion does not have: {sorted(todo)[:5]}')
    return fused


def collect(root, cfg, log):
    """every artefact of a finished run -> {name: data}"""
    work, out = os.path.join(root, cfg.get('work', 'work')), os.path.join(root, 'out')
    art = {'steps': log}
    for name in sorted(os.listdir(work)):       # every file the steps left there; adopted.json is laid over the fusion (below)
        if name.endswith('.json') and name not in INPUTS + ('adopted.json',):
            art[name] = json.load(open(os.path.join(work, name)))
    if 'fused.json' in art and os.path.exists(os.path.join(work, 'adopted.json')):
        art['fused.json'] = with_adopted(work, art['fused.json'])
        if 'decisions.json' in art:     # the arbitration's decisions, kept in adopted.json, beside those of the fusion
            art['decisions.json']['decisions'] += json.load(open(os.path.join(work, 'adopted.json'))).get('decisions') or []
    for base, _, files in os.walk(out):
        for f in sorted(files):
            p = os.path.join(base, f); rel = 'out/' + os.path.relpath(p, out)
            if f.endswith('.mid'):
                art[rel] = midi(p)
            elif f.endswith('.json'):
                art[rel] = json.load(open(p))
            elif f.endswith(('.md', '.musicxml', '.txt', '.html')):
                art[rel] = open(p, encoding='utf-8').read().replace(root, '<job>').splitlines()
            else:                                   # pictures and the like: only whether they are the same
                art[rel] = dict(sha256=hashlib.sha256(open(p, 'rb').read()).hexdigest())
    return {k: timeless(v) for k, v in art.items()}


def job_name(job):
    """the name a job's snapshot is kept under: its folder and the folder above it (NO/piece -> NO__piece), so the
    same job has the same name whichever jobs are given with it and in whatever order"""
    d = os.path.dirname(os.path.abspath(job))
    return os.path.basename(os.path.dirname(d)) + '__' + os.path.basename(d)


def make(a):
    os.makedirs(a.outdir, exist_ok=True)
    failed = 0
    names = [job_name(j) for j in a.jobs]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        sys.exit(f'two jobs would be kept under one name: {twice}')
    for name, job in zip(names, a.jobs):
        cfg = json.load(open(job))
        with tempfile.TemporaryDirectory(prefix='csa-snap-') as tmp:
            root = os.path.join(tmp, 'job')
            os.makedirs(root)
            j = copy_job(job, root)
            log = []
            steps = list(STEPS)
            if a.host:              # the model's part, where run.py has it: after the questions, before the export
                at = [x[0] for x in steps].index('export')
                steps.insert(at, ('arbitrate', 'grace_check.py', ['--host', a.host] + (['--grace-model', a.model] if a.model else []), (0,)))
            for step, script, args, ok in steps:
                args = [x.format(out=os.path.join(root, 'out'), root=root) for x in args]
                if step == 'export' and said(root).get('tempo'):        # as run.py does: the tempo the user set
                    args += ['--tempo', str(said(root)['tempo'])]
                cmd = ['-c', REPORT, PIPE, root] if step == 'report' else [os.path.join(PIPE, script)] + ([] if script == 'review.py' else [j]) + args
                r = subprocess.run([sys.executable] + cmd, capture_output=True, text=True)
                log.append(dict(step=step, code=r.returncode,
                                stderr=[] if r.returncode in ok else r.stderr.replace(tmp, '<tmp>').splitlines()[-5:]))
                if r.returncode not in ok and step in ('fuse', 'voices'):
                    break                           # nothing after these can run without them
            art = collect(root, cfg, log)
        dst = os.path.join(a.outdir, name)
        shutil.rmtree(dst, ignore_errors=True)
        os.makedirs(dst)
        for k, v in art.items():
            p = os.path.join(dst, k.replace('/', '__') + ('' if k.endswith('.json') else '.json'))
            json.dump(v, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)      # in the order the step wrote it: a report lists by it
        bad = [x['step'] for x in log if x['stderr']]
        failed += bool(bad)
        print(f'{name}: {len(art)} artefacts' + (f', FAILED steps: {bad}' if bad else ''), flush=True)
    return 1 if failed else 0


def fused_bars(old, new):
    """how many staff-bars of two fused readings differ in any field, or None when the layout itself differs"""
    shape = lambda f: [(s['page'], s['ncol'], len(s['staves'])) for s in f['systems']]
    if shape(old) != shape(new):
        return None
    return sum(json.dumps(p, sort_keys=True) != json.dumps(q, sort_keys=True)
               for s, t in zip(old['systems'], new['systems']) for x, y in zip(s['staves'], t['staves'])
               for p, q in zip(x['bars'], y['bars']))


def compare(a):
    jobs = sorted(set(os.listdir(a.old)) | set(os.listdir(a.new)))
    differing = 0
    for name in jobs:
        o, n = os.path.join(a.old, name), os.path.join(a.new, name)
        if not (os.path.isdir(o) and os.path.isdir(n)):
            print(f'{name}: only in {"old" if os.path.isdir(o) else "new"}'); differing += 1; continue
        notes = []
        for f in sorted(set(os.listdir(o)) | set(os.listdir(n))):
            p, q = os.path.join(o, f), os.path.join(n, f)
            if not (os.path.exists(p) and os.path.exists(q)):
                if os.path.exists(q) and f in a.added:       # an artefact the newer code is meant to add
                    continue
                notes.append(f'{f}: only in {"old" if os.path.exists(p) else "new"}'); continue
            if open(p, 'rb').read() == open(q, 'rb').read():
                continue
            note = f
            if f == 'fused.json':
                d = fused_bars(json.load(open(p)), json.load(open(q)))
                note += ': layout differs' if d is None else f': {d} staff-bars differ' if d else ': differs outside the bars'
            notes.append(note)
        print(f'{name}: ' + ('same' if not notes else f'{len(notes)} artefacts differ\n    ' + '\n    '.join(notes)))
        differing += bool(notes)
    print(f'{len(jobs) - differing} of {len(jobs)} jobs the same')
    if not jobs:
        print('nothing to compare: neither folder holds a job')
    return 1 if differing or not jobs else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('make'); p.add_argument('outdir'); p.add_argument('jobs', nargs='+')
    p.add_argument('--host', help='where the model answers (dev/model_tape.py replay): the grace check is then run too')
    p.add_argument('--model', help='the model named in the questions, when it is not grace_check.py\'s own default (--grace-model)')
    p = sub.add_parser('compare'); p.add_argument('old'); p.add_argument('new')
    p.add_argument('--added', default='', type=lambda x: [n for n in x.split(',') if n],
                   help='artefacts NEW may hold that OLD lacks, by their file name in the snapshot (decisions.json): no '
                        'difference; one that both hold is compared as any other')
    a = ap.parse_args()
    sys.exit(make(a) if a.cmd == 'make' else compare(a))


if __name__ == '__main__':
    main()
