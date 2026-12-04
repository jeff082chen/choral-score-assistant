"""Measure how many injected errors the page checks catch on THIS score (sensitivity on real engraving).

    python3 mutation_test.py JOB --parts "Soprano,Alto" [--pitch 30] [--dur 6] [--seed 7] [--checks verify,hollowcheck]

Copies the job into a scratch folder (page images are linked, not copied), changes N random notes of the
corrected score one staff step up or down and turns some half notes into quarters, runs the checks there and
reports how many changes were flagged as must-resolve. The real job is never touched.

Use it after the score has been corrected (the checks are clean or every flag is explained): a catch rate
well below 100 % means a clean check report is weak evidence for this engraving, and the visual review has
to carry more weight. Report the numbers; do not claim a sensitivity you did not measure.
"""
import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction as F

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import music  # noqa: E402
from common import load_job, wpath  # noqa: E402

LET = 'CDEFGAB'


def shift(n, d):
    i = LET.index(n['step']) + d
    n['octave'] += i // 7
    n['step'] = LET[i % 7]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job')
    ap.add_argument('--parts', required=True)
    ap.add_argument('--pitch', type=int, default=30)
    ap.add_argument('--dur', type=int, default=6)
    ap.add_argument('--alter', type=int, default=10, help='notes given a sharp/flat that is not printed')
    ap.add_argument('--ties', type=int, default=8, help='ties removed, and ties added between repeated notes')
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--checks', default='verify,hollowcheck,accrules,tiecheck')
    ap.add_argument('--keep', action='store_true', help='keep the scratch folder')
    a = ap.parse_args()
    job = load_job(a.job)
    sc = json.load(open(wpath(job, 'score.json')))
    names = [p.strip() for p in a.parts.split(',')]
    pids = {p['id'] for p in sc['parts'] if p['name'] in names or p['id'] in names}
    rnd = random.Random(a.seed)
    notes = [(e, n) for e in sc['events'] if e['part'] in pids and not e['rest'] and not e['grace']
             for n in e['notes'] if (n.get('src') or {}).get('bbox')]
    hol = [(e, n) for e, n in notes if music.is_hollow(F(e['dur']), e.get('tuplet'), e.get('type'), e.get('dots'))]
    fil = [(e, n) for e, n in notes if (e, n) not in hol]
    k_h = min(len(hol), max(1, a.pitch * len(hol) // max(1, len(notes)))) if a.pitch else 0
    pick = rnd.sample(hol, k_h) + rnd.sample(fil, max(0, min(len(fil), a.pitch - k_h)))
    muts = []
    for e, n in pick:
        d = rnd.choice([-1, 1])
        shift(n, d)
        muts.append(dict(kind='pitch', note=n['id'], hollow=(e, n) in hol, step=d))
    halves = [e for e in {id(e): e for e, _ in hol}.values() if F(e['dur']) == 2 and not e.get('tuplet')]
    for e in rnd.sample(halves, min(len(halves), a.dur)):
        e['dur'] = '1'
        e.pop('type', None); e.pop('dots', None)
        muts.append(dict(kind='duration', notes=[n['id'] for n in e['notes']]))
    used = {m.get('note') for m in muts}
    plain = [(e, n) for e, n in notes if n['id'] not in used and n.get('printed') is None and n['alter'] == 0
             and n.get('tie') not in ('stop', 'continue')]
    for e, n in rnd.sample(plain, min(len(plain), a.alter)):
        n['alter'] = rnd.choice([-1, 1])
        muts.append(dict(kind='alter', note=n['id'], hollow=False))
    seq = {}
    for e in sorted([e for e in sc['events'] if e['part'] in pids and not e['rest'] and not e['grace']],
                    key=lambda e: (e['measure'], F(e['onset']))):
        seq.setdefault((e['part'], e['staff'], e.get('lv') or e['voice']), []).append(e)
    tied, rep = [], []
    for evs in seq.values():
        for a_, b_ in zip(evs, evs[1:]):
            if len(a_['notes']) != 1 or len(b_['notes']) != 1:
                continue
            na, nb = a_['notes'][0], b_['notes'][0]
            if (na['step'], na['alter'], na['octave']) != (nb['step'], nb['alter'], nb['octave']):
                continue
            if na['id'] in used or nb['id'] in used:
                continue
            (tied if na.get('tie') == 'start' and nb.get('tie') == 'stop' else
             rep if not na.get('tie') and not nb.get('tie') else []).append((na, nb))
    for na, nb in rnd.sample(tied, min(len(tied), a.ties)):
        na['tie'] = None; nb['tie'] = None
        muts.append(dict(kind='tie_removed', note=na['id'], hollow=False))
    for na, nb in rnd.sample(rep, min(len(rep), a.ties)):
        na['tie'] = 'start'; nb['tie'] = 'stop'
        muts.append(dict(kind='tie_added', note=na['id'], hollow=False))
    tmp = tempfile.mkdtemp(prefix='csa-mut-')
    try:
        src_work = os.path.dirname(wpath(job, 'score.json'))
        jd = json.load(open(a.job))
        jd['work'] = 'work'
        os.makedirs(os.path.join(tmp, 'work'))
        json.dump(jd, open(os.path.join(tmp, 'job.json'), 'w'), indent=1)
        for f in os.listdir(src_work):
            if f in ('score.json', 'checks', 'sweep', 'revisions'):
                continue
            os.symlink(os.path.join(src_work, f), os.path.join(tmp, 'work', f))
        json.dump(sc, open(os.path.join(tmp, 'work', 'score.json'), 'w'))
        r = subprocess.run([sys.executable, os.path.join(HERE, 'check.py'), 'run', os.path.join(tmp, 'job.json'),
                            '--checks', a.checks, '--parts', a.parts], capture_output=True, text=True)
        if r.returncode not in (0, 1):
            print(r.stdout, r.stderr)
            sys.exit(2)
        flagged = {}
        for c in a.checks.split(','):
            p = os.path.join(tmp, 'work', 'checks', f'{c}.json')
            if not os.path.exists(p):
                continue
            for i in json.load(open(p))['items']:
                if i['state'] == 'FLAGGED' and i.get('must_resolve'):
                    flagged.setdefault(i.get('note'), []).append(f'{c}:{i.get("kind")}')
        rows = []
        for m in muts:
            ids = [m['note']] if m['kind'] != 'duration' else m['notes']
            hit = [k for i in ids for k in flagged.get(i, [])]
            rows.append(dict(m, caught=bool(hit), by=hit))
        def rate(sel):
            return f'{sum(r["caught"] for r in sel)}/{len(sel)}' if sel else '-'
        ph = [r for r in rows if r['kind'] == 'pitch' and r['hollow']]
        pf = [r for r in rows if r['kind'] == 'pitch' and not r['hollow']]
        du = [r for r in rows if r['kind'] == 'duration']
        al = [r for r in rows if r['kind'] == 'alter']
        tr = [r for r in rows if r['kind'] == 'tie_removed']
        ta = [r for r in rows if r['kind'] == 'tie_added']
        out = dict(seed=a.seed, checks=a.checks, pitch_open_heads=rate(ph), pitch_filled_heads=rate(pf),
                   half_to_quarter=rate(du), unprinted_accidental=rate(al),
                   tie_removed=rate(tr), tie_added=rate(ta), missed=[r for r in rows if not r['caught']])
        print(json.dumps({k: v for k, v in out.items() if k != 'missed'}))
        for r in out['missed']:
            print('  missed', r.get('note') or r.get('notes'), r['kind'])
        json.dump(out, open(os.path.join(src_work, 'checks', 'mutation_test.json'), 'w'), indent=1)
    finally:
        if not a.keep:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()
