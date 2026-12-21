"""Which files does each step of run.py's table really read and write? (Linux, needs strace)

    python dev/trace_io.py JOB_DIR [--lang eng]

JOB_DIR is a finished piece (job.json, work/ with the pages and the engines' readings). It is copied, the steps of
run.IO that need no engine are run on the copy under strace, and what each opened, looked for, wrote, renamed or
removed inside the piece is compared with what the table says the step reads and writes. Printed per step: files
read that the table names neither as input nor as output, and files written that it does not name as output.
Temporary files of the atomic writer (.NAME.xxxx.tmp) are left out. Exit code 1 when anything is listed.

A step skipped on the strength of the table gives a stale result when the table misses an input, and is not run
again for a lost output when it misses an output; this is the check of the table against the programs.

Known and meant: fuse and voices read and write work/ocr, a cache made from the page images (kept by the time the
image was written), which the table does not name.

The model is not asked here, so before the steps after it (export, review) a work/adopted.json with no changes is
put in place, made from the files there then, as grace_check.py writes one when nothing changed: that the steps which
read it are told so in the table is checked too.
"""
import argparse, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.join(HERE, '..', 'pipeline')
sys.path.insert(0, PIPE)

CALLS = 'openat,open,access,stat,newfstatat,statx,rename,renameat,renameat2,unlink,unlinkat,mkdir'
WRITES = ('O_WRONLY', 'O_RDWR', 'O_CREAT', 'rename', 'unlink', 'mkdir')
MEANT = {'fuse': ('work/ocr',), 'voices': ('work/ocr',)}


def commands(job, out, lang):
    py = sys.executable
    p = lambda name: os.path.join(PIPE, name)
    j = os.path.join(job, 'job.json')
    return [('staves', [py, p('staves.py'), j, '--no-overview']),
            ('fuse', [py, p('fuse.py'), j]),
            ('percussion', [py, p('percussion.py'), j, '--lang', lang]),
            ('voices', [py, p('voices.py'), j, '--lang', lang]),
            ('questions', [py, p('questions.py'), j, '--out', out]),
            ('export', [py, p('export.py'), j, '--out', out, '--program', '0', '--no-audio']),
            ('review', [py, p('review.py'), job])]


def under(rel, names):
    return any(rel == n or rel.startswith(n + '/') for n in names)


def touched(trace, job):
    """-> (read, written): paths inside the piece, relative to it; folders themselves are left out"""
    read, written = set(), set()
    for line in open(trace):
        for path in re.findall(r'"(%s/[^"]*)"' % re.escape(job), line):
            rel = os.path.relpath(path, job)
            if re.search(r'(^|/)\.[^/]+\.tmp$', rel) or os.path.isdir(path):
                continue
            (written if any(w in line for w in WRITES) else read).add(rel)
    return read, written


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job_dir'); ap.add_argument('--lang', default='eng')
    a = ap.parse_args()
    if not shutil.which('strace'):
        sys.exit('strace is needed (Linux)')
    import run
    bad = 0
    with tempfile.TemporaryDirectory(prefix='csa-trace-') as tmp:
        job = os.path.join(os.path.realpath(tmp), 'job')
        shutil.copytree(a.job_dir, job)
        out = os.path.join(job, 'out'); os.makedirs(out, exist_ok=True)
        for key, cmd in commands(job, out, a.lang):
            if key == 'export':          # where grace_check.py would have written its record
                import bars, json
                work = os.path.join(job, 'work')
                rec = dict(fused=bars.digest(os.path.join(work, bars.FUSED)), voices=bars.digest(os.path.join(work, 'voices.json')),
                           top={}, bars={})
                json.dump(rec, open(os.path.join(work, bars.ADOPTED), 'w'))
            trace = os.path.join(tmp, key + '.strace')
            r = subprocess.run(['strace', '-f', '-q', '-e', 'trace=' + CALLS, '-o', trace] + cmd, capture_output=True, text=True)
            if r.returncode not in (0, 3):
                print(f'{key}: exit code {r.returncode}\n{r.stderr[-1500:]}'); bad += 1
                continue
            ins, outs = run.IO[key][:2]
            read, written = touched(trace, job)
            meant = MEANT.get(key, ())
            r_un = sorted(x for x in read - written if not under(x, ins) and not under(x, outs) and not under(x, meant))
            w_un = sorted(x for x in written if not under(x, outs) and not under(x, meant))
            print(f'{key}: read {len(read)}, wrote {len(written)}'
                  + ('' if not r_un else f'\n  read, not in the table: {r_un[:20]}')
                  + ('' if not w_un else f'\n  written, not in the table: {w_un[:20]}'))
            bad += bool(r_un or w_un)
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
