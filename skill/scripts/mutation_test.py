"""Measure how many injected errors the checks catch on THIS score (sensitivity on real engraving), and how many
flags they raise where nothing was changed (false positives).

    python3 mutation_test.py JOB --parts "S,A" [--n 10] [--kinds pitch,alter,...] [--seed 7]
                             [--checks verify,hollowcheck,accrules,tiecheck,align,extraheads,seconds,lyricpos]

3.0 rc3 (P1-03) method:
  1 baseline   the checks run on an untouched copy of the job; flags that exist there are not detections
  2 mutations  at most ONE mutation per staff-bar (so a flag can be traced to one cause), of these kinds:
                 pitch        a note one staff step up/down
                 alter        an unprinted sharp/flat added to a natural note
                 duration     a half note made a quarter (open head read as filled)
                 rhythm       a filled note halved and the rest of its voice in the bar moved earlier
                 rest         a single note turned into a rest
                 missing_note one note of a chord deleted
                 extra_note   a note added to a chord a third above/below, where nothing is printed
                 voice        an event moved to a voice number the staff does not use
                 tie_removed / tie_added   between two equal notes
                 lyric        a syllable bound to the next note (a melisma shifted by one)
  3 detection  a mutation is CAUGHT only by a NEW must-resolve flag (not in the baseline) that is
                 - location-matched: same part / staff / bar, and on the mutated note or event when the flag names
                   one (bar-level checks such as extraheads and the validator name only the bar), and
                 - type-matched: from a check that can see that kind of error (EXPECT below).
               A new flag at the right place from another check is counted separately (`other_check`), not as caught.
  4 false positives: NEW flags in staff-bars where nothing was mutated, per check, with the number of items the
               check reported. New flags elsewhere in a mutated staff-bar are consequences (reported, not scored).
  extraheads is advisory (its flags do not block a release): a catch only by it is reported separately.
  5 gate block (rc4): a mutation BLOCKS the release gate when any new non-advisory flag lands in its staff-bar (or
               the bar after) - an open must-resolve item or validator error, whichever check raised it. A caught
               mutation always blocks; a missed one can still block through another check. The baseline's own open
               flags are resolved in the real job, so they are not counted.
The real job is never changed; scratch copies link the page images. Report the numbers as measured; a
detection rate is for these kinds on this engraving, not a property of the skill.
"""
import argparse, copy, json, os, random, shutil, subprocess, sys, tempfile
from collections import defaultdict
from fractions import Fraction as F

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import load_job, wpath  # noqa: E402

LET = 'CDEFGAB'
KINDS = ['pitch', 'alter', 'duration', 'rhythm', 'rest', 'missing_note', 'extra_note', 'voice', 'tie_removed',
         'tie_added', 'lyric']
EXPECT = {
    'pitch': {'verify', 'accrules', 'seconds'},
    'alter': {'accrules'},
    'duration': {'hollowcheck', 'verify', 'align', 'validate'},
    'rhythm': {'align', 'validate', 'verify'},
    'rest': {'extraheads', 'validate'},
    'missing_note': {'extraheads', 'seconds'},
    'extra_note': {'verify', 'seconds', 'accrules'},
    'voice': {'validate', 'align'},
    'tie_removed': {'tiecheck'},
    'tie_added': {'tiecheck'},
    'lyric': {'lyricpos'},
}
DEFAULT_CHECKS = 'verify,hollowcheck,accrules,tiecheck,align,extraheads,seconds,lyricpos'


def shift(n, d):
    i = LET.index(n['step']) + d
    n['octave'] += i // 7
    n['step'] = LET[i % 7]


def _unit(e):
    return (e['part'], e['staff'], e['measure'])


def mutate(sc, lyr, pids, kinds, n_per, rnd):
    """apply the mutations in place; -> list of dict(kind, part, staff, measures, notes, events)"""
    evs = [e for e in sc['events'] if e['part'] in pids and not e.get('grace')]
    notes = [(e, n) for e in evs if not e['rest'] for n in e['notes'] if (n.get('src') or {}).get('bbox')]
    used = set()
    muts = []

    def free(*es):
        return all(_unit(e) not in used for e in es)

    def take(kind, es, nids, extra=None):
        for e in es:
            used.add(_unit(e))
        muts.append(dict(kind=kind, part=es[0]['part'], staff=es[0]['staff'], measures=sorted({e['measure'] for e in es}),
                         events=[e['id'] for e in es], notes=list(nids), **(extra or {})))

    def shuffled(cands):
        cands = list(cands)
        rnd.shuffle(cands)
        return cands
    by_voice = defaultdict(list)
    for e in sorted(evs, key=lambda e: (e['measure'], F(e['onset']))):
        by_voice[(e['part'], e['staff'], e['voice'])].append(e)
    for kind in kinds:
        k = 0
        if kind == 'pitch':
            for e, n in shuffled((e, n) for e, n in notes if n.get('tie') not in ('stop', 'continue')):
                if k >= n_per or not free(e):
                    continue
                shift(n, rnd.choice([-1, 1])); take(kind, [e], [n['id']]); k += 1
        elif kind == 'alter':
            for e, n in shuffled((e, n) for e, n in notes if n.get('printed') is None and n['alter'] == 0
                                 and n.get('tie') not in ('stop', 'continue')):
                if k >= n_per or not free(e):
                    continue
                n['alter'] = rnd.choice([-1, 1]); take(kind, [e], [n['id']]); k += 1
        elif kind == 'duration':
            for e in shuffled(e for e in evs if not e['rest'] and F(e['dur']) == 2 and not e.get('tuplet')):
                if k >= n_per or not free(e):
                    continue
                e['dur'] = '1'; e.pop('type', None); e.pop('dots', None)
                take(kind, [e], [n['id'] for n in e['notes']]); k += 1
        elif kind == 'rhythm':
            cands = []
            for seq in by_voice.values():
                for a_, b_ in zip(seq, seq[1:]):
                    if a_['measure'] == b_['measure'] and not a_['rest'] and not a_.get('tuplet') and \
                            F(a_['dur']) in (F(1), F(1, 2)) and F(a_['onset']) + F(a_['dur']) == F(b_['onset']):
                        cands.append((a_, seq))
            for e, seq in shuffled(cands):
                if k >= n_per or not free(e):
                    continue
                d = F(e['dur']) / 2
                later = [x for x in seq if x['measure'] == e['measure'] and F(x['onset']) > F(e['onset'])]
                e['dur'] = str(d); e.pop('type', None); e.pop('dots', None)
                for x in later:
                    x['onset'] = str(F(x['onset']) - d)
                take(kind, [e] + later, [n['id'] for x in [e] + later for n in x['notes']]); k += 1
        elif kind == 'rest':
            for e in shuffled(e for e in evs if not e['rest'] and len(e['notes']) == 1
                              and e['notes'][0].get('tie') is None and (e['notes'][0].get('src') or {}).get('bbox')):
                if k >= n_per or not free(e):
                    continue
                ids = [n['id'] for n in e['notes']]
                e['rest'], e['notes'] = True, []
                take(kind, [e], ids); k += 1
        elif kind == 'missing_note':
            for e in shuffled(e for e in evs if not e['rest'] and len(e['notes']) >= 2):
                if k >= n_per or not free(e):
                    continue
                n = rnd.choice(e['notes'])
                if n.get('tie') in ('start', 'stop', 'continue'):
                    continue
                e['notes'].remove(n)
                take(kind, [e], [n['id']]); k += 1
        elif kind == 'extra_note':
            for e in shuffled(e for e in evs if not e['rest'] and e['notes']
                              and (e['notes'][0].get('src') or {}).get('bbox')):
                if k >= n_per or not free(e):
                    continue
                base = rnd.choice(e['notes'])
                if not (base.get('src') or {}).get('bbox'):
                    continue
                nn = {kk: copy.deepcopy(v) for kk, v in base.items() if kk not in ('tie', 'printed', 'src')}
                nn['id'] = base['id'] + 'x'; nn['tie'] = None; nn['printed'] = None
                d = rnd.choice([-2, 2])
                shift(nn, d)
                if any((m['step'], m['octave']) == (nn['step'], nn['octave']) for m in e['notes']):
                    continue
                b = base['src']['bbox']
                half = b[3] / 2.0                        # a head is about one staff space high
                nn['src'] = dict(page=base['src'].get('page'), engine='mutation', auto=True,
                                 bbox=[b[0], b[1] - d * half, b[2], b[3]])
                e['notes'].append(nn)
                take(kind, [e], [nn['id']]); k += 1
        elif kind == 'voice':
            usedv = defaultdict(set)
            for e in evs:
                usedv[_unit(e)].add(e['voice'])
            for e in shuffled(e for e in evs if not e['rest'] and len(usedv[_unit(e)]) == 1):
                if k >= n_per or not free(e):
                    continue
                e['voice'] = '9'
                take(kind, [e], [n['id'] for n in e['notes']]); k += 1
        elif kind in ('tie_removed', 'tie_added'):
            pairs = []
            for seq in by_voice.values():
                for a_, b_ in zip(seq, seq[1:]):
                    if len(a_['notes']) != 1 or len(b_['notes']) != 1 or a_['rest'] or b_['rest']:
                        continue
                    na, nb = a_['notes'][0], b_['notes'][0]
                    if (na['step'], na['alter'], na['octave']) != (nb['step'], nb['alter'], nb['octave']):
                        continue
                    if kind == 'tie_removed' and na.get('tie') == 'start' and nb.get('tie') == 'stop':
                        pairs.append((a_, b_))
                    if kind == 'tie_added' and not na.get('tie') and not nb.get('tie'):
                        pairs.append((a_, b_))
            for a_, b_ in shuffled(pairs):
                if k >= n_per or not free(a_, b_):
                    continue
                na, nb = a_['notes'][0], b_['notes'][0]
                if kind == 'tie_removed':
                    na['tie'] = None; nb['tie'] = None
                else:
                    na['tie'] = 'start'; nb['tie'] = 'stop'
                take(kind, [a_, b_], [na['id'], nb['id']]); k += 1
        elif kind == 'lyric' and lyr:
            ev = {e['id']: e for e in evs}
            cands = []
            for sid, rec in lyr.items():
                if not isinstance(rec, dict) or not rec.get('syllables'):
                    continue
                order = [nt['id'] for nt in rec.get('notes', [])]
                taken = {s_.get('note') for s_ in rec['syllables']}
                for s_ in rec['syllables']:
                    if s_.get('note') in ev and s_['note'] in order:
                        j = order.index(s_['note'])
                        if j + 1 < len(order) and order[j + 1] not in taken and order[j + 1] in ev:
                            cands.append((s_, order[j + 1]))
            for s_, nxt in shuffled(cands):
                if k >= n_per:
                    break
                e0, e1 = ev[s_['note']], ev[nxt]
                if not free(e0, e1):
                    continue
                s_['note'] = nxt
                take(kind, [e0, e1], [], dict(syllable=s_.get('text'))); k += 1
    return muts


def _flags(work, checks, validate_report):
    """-> [dict(check, key, part, staff, measure, note, event, kind)] of must-resolve flags"""
    out = []
    for c in checks:
        p = os.path.join(work, 'checks', f'{c}.json')
        if not os.path.exists(p):
            continue
        for i in json.load(open(p))['items']:
            if i['state'] != 'FLAGGED':
                continue
            if c == 'extraheads':
                # advisory, one item per bar listing the unclaimed blobs: one flag per blob, so a new blob in a bar
                # that already had one is still seen
                for o in i.get('observed') or []:
                    out.append(dict(check=c, key=f'{i.get("part")}|{i.get("staff")}|{i.get("measure")}|'
                                    f'{round(o["x"] / 10)}|{o["pos"]}', part=i.get('part'), staff=i.get('staff'),
                                    measure=i.get('measure'), note=None, event=None,
                                    kind=('HEAD-' + o['strong'].upper()) if o.get('strong') else i.get('kind'),
                                    advisory=not (i.get('must_resolve') and o.get('strong'))))
            elif i.get('must_resolve'):
                out.append(dict(check=c, key=i.get('key') or json.dumps(i, sort_keys=True), part=i.get('part'),
                                staff=i.get('staff'), measure=i.get('measure'), note=i.get('note'),
                                event=i.get('event'), kind=i.get('kind')))
    if validate_report and os.path.exists(validate_report):
        for d in json.load(open(validate_report)).get('diagnostics', []):
            if d.get('severity') == 'error':
                # bar-level: the validator names the event NEXT to a gap / overlap, not the one that caused it
                out.append(dict(check='validate', key=f'{d.get("code")}|{d.get("part")}|{d.get("measure")}|{d.get("event")}',
                                part=d.get('part'), staff=None, measure=d.get('measure'), note=None,
                                event=None, kind=d.get('code')))
    return out


def _counts(work, checks):
    n = {}
    for c in checks:
        p = os.path.join(work, 'checks', f'{c}.json')
        if os.path.exists(p):
            n[c] = json.load(open(p))['coverage'].get('reported', 0)
    return n


def _matches(f, m):
    if f['part'] != m['part'] or f['measure'] not in m['measures']:
        return False
    if f.get('staff') not in (None, m['staff']):
        return False
    if f.get('note') or f.get('event'):
        ids = set(m['notes']) | set(m['events'])
        return f.get('note') in ids or f.get('event') in ids
    return True                                       # a bar-level flag


def _in_bar(f, m):
    """the mutated staff-bars and the bar after them (a tie or a shifted note carries over the barline)"""
    return f['part'] == m['part'] and f.get('staff') in (None, m['staff']) and \
        f['measure'] in set(m['measures']) | {max(m['measures']) + 1}


def evaluate(base_flags, mut_flags, muts):
    """scoring: -> (rows, false_positives, same_bar). Baseline flags never count; location AND check type must
    match for a catch. A new flag elsewhere in a mutated staff-bar (or the bar after it) is a consequence (a changed accidental state,
    a shifted onset), reported as same_bar - neither a catch nor a false positive. A new flag in a staff-bar
    without any mutation is a false positive."""
    base = {f['key'] for f in base_flags}
    new = [f for f in mut_flags if f['key'] not in base]
    rows = []
    for m in muts:
        at = [f for f in new if _matches(f, m)]
        good = [f for f in at if f['check'] in EXPECT[m['kind']]]
        # rc4: gate block - a NEW non-advisory flag in the mutated staff-bar (or the bar after) leaves an open
        # must-resolve item / validator error, so the release gate stays BLOCKED until someone looks, even if the
        # flag is from another check or names a neighbouring note
        blocks = any(_in_bar(f, m) and not f.get('advisory') for f in new)
        rows.append(dict(m, caught=bool(good), gate_block=blocks,
                         advisory_only=bool(good) and all(f.get('advisory') for f in good),
                         by=sorted({f'{f["check"]}:{f["kind"]}' for f in good}),
                         other_check=sorted({f'{f["check"]}:{f["kind"]}' for f in at if f not in good})))
    fp = [f for f in new if not any(_in_bar(f, m) for m in muts)]
    same_bar = [f for f in new if any(_in_bar(f, m) for m in muts) and not any(_matches(f, m) for m in muts)]
    return rows, fp, same_bar


def _scratch(job_path, src_work, sc, lyr):
    tmp = tempfile.mkdtemp(prefix='csa-mut-')
    jd = json.load(open(job_path))
    jd['work'] = 'work'
    os.makedirs(os.path.join(tmp, 'work', 'checks'))
    json.dump(jd, open(os.path.join(tmp, 'job.json'), 'w'), indent=1)
    for f in os.listdir(src_work):
        if f in ('score.json', 'checks', 'sweep', 'revisions', 'lyrics_final.json'):
            continue
        os.symlink(os.path.join(src_work, f), os.path.join(tmp, 'work', f))
    json.dump(sc, open(os.path.join(tmp, 'work', 'score.json'), 'w'))
    if lyr is not None:
        json.dump(lyr, open(os.path.join(tmp, 'work', 'lyrics_final.json'), 'w'), ensure_ascii=False)
    return tmp


def _run(tmp, checks, parts):
    r = subprocess.run([sys.executable, os.path.join(HERE, 'check.py'), 'run', os.path.join(tmp, 'job.json'),
                        '--checks', ','.join(checks), '--parts', parts], capture_output=True, text=True)
    if r.returncode not in (0, 1):
        print(r.stdout, r.stderr)
        sys.exit(2)
    vr = os.path.join(tmp, 'work', 'checks', 'validate_report.json')
    subprocess.run([sys.executable, os.path.join(HERE, 'validate.py'), os.path.join(tmp, 'work', 'score.json'),
                    '--parts', parts, '--report', vr], capture_output=True, text=True)
    return vr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job')
    ap.add_argument('--parts', required=True)
    ap.add_argument('--n', type=int, default=10, help='mutations per kind')
    ap.add_argument('--kinds', default=','.join(KINDS))
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--checks', default=DEFAULT_CHECKS)
    ap.add_argument('--out', default='', help='report (default work/checks/mutation_test.json)')
    ap.add_argument('--keep', action='store_true', help='keep the scratch folders')
    a = ap.parse_args()
    job = load_job(a.job)
    src_work = os.path.dirname(wpath(job, 'score.json'))
    sc0 = json.load(open(wpath(job, 'score.json')))
    lp = os.path.join(src_work, 'lyrics_final.json')
    lyr0 = json.load(open(lp, encoding='utf-8')) if os.path.exists(lp) else None
    names = [p.strip() for p in a.parts.split(',')]
    pids = {p['id'] for p in sc0['parts'] if p['name'] in names or p['id'] in names}
    checks = [c.strip() for c in a.checks.split(',') if c.strip()]
    kinds = [k.strip() for k in a.kinds.split(',') if k.strip()]
    for k in kinds:
        if k not in EXPECT:
            sys.exit(f'unknown kind {k}; have {KINDS}')
    sc, lyr = copy.deepcopy(sc0), copy.deepcopy(lyr0)
    muts = mutate(sc, lyr, pids, kinds, a.n, random.Random(a.seed))
    tmps = []
    try:
        tb = _scratch(a.job, src_work, sc0, lyr0); tmps.append(tb)
        vb = _run(tb, checks, a.parts)
        tm = _scratch(a.job, src_work, sc, lyr); tmps.append(tm)
        vm = _run(tm, checks, a.parts)
        base_flags = _flags(os.path.join(tb, 'work'), checks, vb)
        mut_flags = _flags(os.path.join(tm, 'work'), checks, vm)
        rows, fp, same_bar = evaluate(base_flags, mut_flags, muts)
        n_items = _counts(os.path.join(tm, 'work'), checks)
        per_kind = {}
        for k in kinds:
            sel = [r for r in rows if r['kind'] == k]
            if sel:
                c = sum(r['caught'] for r in sel)
                gb = sum(r['gate_block'] for r in sel)
                per_kind[k] = dict(caught=c, injected=len(sel), rate=round(c / len(sel), 3),
                                   gate_block=gb, gate_block_rate=round(gb / len(sel), 3),
                                   by_advisory_flag_only=sum(r['advisory_only'] for r in sel),
                                   other_check_only=sum(1 for r in sel if not r['caught'] and r['other_check']))
        fp_by = defaultdict(int)
        for f in fp:
            fp_by[f['check']] += 1
        out = dict(seed=a.seed, parts=a.parts, checks=checks, n_per_kind=a.n, baseline_flags=len(base_flags),
                   detection=per_kind,
                   false_positives=dict(total=len(fp), by_check=dict(fp_by), items_reported=n_items),
                   same_bar_consequences=len(same_bar),
                   gate_block=dict(blocked=sum(r['gate_block'] for r in rows), injected=len(rows),
                                   rate=round(sum(r['gate_block'] for r in rows) / max(1, len(rows)), 3),
                                   baseline_blocking_flags=sum(1 for f in base_flags if not f.get('advisory'))),
                   missed=[dict(kind=r['kind'], notes=r['notes'], events=r['events'], other_check=r['other_check'])
                           for r in rows if not r['caught']],
                   caught=[dict(kind=r['kind'], events=r['events'], by=r['by']) for r in rows if r['caught']],
                   false_positive_flags=fp[:50])
        print(json.dumps(dict(detection=per_kind, false_positives=out['false_positives'], gate_block=out['gate_block'],
                              baseline_flags=len(base_flags)), indent=1))
        json.dump(out, open(a.out or os.path.join(src_work, 'checks', 'mutation_test.json'), 'w'), indent=1)
    finally:
        if not a.keep:
            for t in tmps:
                shutil.rmtree(t, ignore_errors=True)


if __name__ == '__main__':
    main()
