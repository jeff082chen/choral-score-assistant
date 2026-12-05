"""One entry point for the page checks, the review images, the review sample and the release status (v2.2/2.3).

usage:
  check.py run job.json [--checks all|verify,accrules,...] [--parts S,A] [--measures 0-20] [--score PATH]
      read-only checks -> work/checks/<id>.json (unified items + coverage) and one summary line each
  check.py boxes job.json [--apply]          box proposal (work/checks/boxes.json); --apply writes it via score.save
  check.py sweep job.json [--parts ...] [--measures ...] [--bars 2] [--raw] [--out work/sweep]
  check.py tiles job.json CHECK OUT.png [--state FLAGGED] [--kind NOHEAD] [--first 0 --count 36]
  check.py resolve job.json CHECK --items KEY[,KEY] --as false-positive|accepted|fixed --reason "..." [--reviewer X]
  check.py status job.json --for names|text|midi [--parts ...] [--measures ...] [--release final|checked]
      release gate + what is missing
  check.py sample job.json --parts ... [--measures ...] [--max-error 0.15]
      (level "checked", 2.3) draw the random bars to review besides the risk bars; prints them with their sweep
      images; run again after corrections to see the error bound and draw more bars if it is above the target
Checks: verify (heads at the pitch position, hollow/filled, dots, accidental ink), accrules (accidental glyphs by
height), seconds (displaced heads), hollowcheck (ring template), tiecheck (arcs vs ties, also across system
breaks), align (onset columns), extraheads (unclaimed head-like ink per bar), boxes (proposal only).
Item keys for resolve: printed by tiles and in the report ("key").
Exit: run/sweep 0 (a check reports, it does not decide); status 0 = releasable, 1 = blocked.
"""
import argparse, json, os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_HERE, os.path.join(_HERE, 'checks')]
import qa
from common import die, EXIT_BLOCKED

DEFAULT_REQUIRED = qa.DEFAULT_REQUIRED          # one table for status, overlay.py and midi.py (2.3)


def sel_of(a, ctx):
    from midi import resolve_parts
    parts = set(resolve_parts(ctx.sc, [x for x in a.parts.split(',') if x.strip()])) if a.parts else None
    mr = None
    if a.measures:
        lo, _, hi = a.measures.partition('-')
        mr = (int(lo), int(hi or lo))
    return dict(parts=parts, measures=mr)


def item_key(it):
    return f"{it.get('note') or it.get('event') or (str(it.get('part')) + ':' + str(it.get('measure')))}|{it.get('kind', '')}"


def annotate(rep, work, sc=None, job_root=None):
    res = qa.load_resolutions(os.path.join(work, 'checks'))
    for it in rep['items']:
        it['key'] = item_key(it)
        if sc is not None:
            r = qa.valid_resolution(rep['check_id'], rep.get('rule_version'), it, sc, res, job_root)
            if r:
                it['resolution'] = r['resolution']
    return rep


def ctx_of(a):
    import headlib
    return headlib.Ctx(a.job, a.score or None)


def cmd_run(a):
    import pagechecks as PC
    ctx = ctx_of(a)
    sel = sel_of(a, ctx)
    ids = list(PC.CHECKS) if a.checks == 'all' else [x.strip() for x in a.checks.split(',') if x.strip()]
    os.makedirs(os.path.join(ctx.work, 'checks'), exist_ok=True)
    for cid in ids:
        if cid not in PC.CHECKS:
            die(f'unknown check {cid}; have {list(PC.CHECKS)}')
        try:
            rep = PC.CHECKS[cid](ctx, sel)
        except Exception as ex:                    # a crashing check is an ERROR item, never a pass
            import traceback
            rep = qa.report(cid, PC.RULES.get(cid, '?'), ctx.sc, [qa.item(cid, 'ERROR', reason=f'{type(ex).__name__}: {ex}')])
            rep['traceback'] = traceback.format_exc()[-2000:]
        annotate(rep, ctx.work)
        qa.write_report(os.path.join(ctx.work, 'checks', f'{cid}.json'), rep)
        print(qa.summary_line(rep))
        if cid == 'boxes' and a.apply:
            n = PC.apply_boxes(ctx, rep)
            print(f'   applied {n} box changes (score saved; re-run the checks: the content revision changed)')
        if cid == 'accrules' and a.apply:
            n = PC.apply_printed(ctx, rep)
            if n:
                print(f'   applied {n} printed-accidental records (score saved; re-run the checks and re-review those bars)')


def cmd_sweep(a):
    import sweep as SW
    ctx = ctx_of(a)
    sel = sel_of(a, ctx)
    out = a.out if os.path.isabs(a.out) else os.path.join(ctx.root, a.out)
    rep = SW.run_sweep(ctx, sel, out, a.bars, a.raw, a.scale)
    annotate(rep, ctx.work)
    os.makedirs(os.path.join(ctx.work, 'checks'), exist_ok=True)
    qa.write_report(os.path.join(ctx.work, 'checks', 'sweep.json'), rep)
    idx_p = os.path.join(ctx.work, 'checks', 'sweep_index.json')
    idx = json.load(open(idx_p)) if os.path.exists(idx_p) else {}
    for im in rep['images']:
        idx[im['file']] = im
    from common import write_json_atomic
    write_json_atomic(idx_p, idx, indent=1)
    print(qa.summary_line(rep))
    print(f'{len(rep["images"])} images in {out}')


def cmd_tiles(a):
    import cv2, numpy as np
    from common import load_job
    job = load_job(a.job)
    rep = json.load(open(os.path.join(job['work'], 'checks', f'{a.check}.json')))
    its = [it for it in rep['items'] if it['state'] == a.state and (not a.kind or it.get('kind') == a.kind)]
    its = its[a.first:a.first + a.count]
    tiles, pages = [], {}
    for i, it in enumerate(its, a.first):
        ob = it.get('observed') if isinstance(it.get('observed'), dict) else None
        if ob and 'x' in ob:
            x, y = int(ob['x']), int(ob['y'])
        elif it.get('bbox'):
            b = it['bbox']; x, y = int(b[0] + b[2] / 2), int(b[1] + b[3] / 2)
        else:
            continue
        pg = it.get('page')
        if pg not in pages:
            pages[pg] = cv2.imread(os.path.join(job['work'], 'pages', f'p-{pg:03d}.png'))
        img = pages[pg].copy(); cv2.circle(img, (x, y), 16, (0, 0, 255), 1)
        c = img[max(0, y - 90):y + 90, max(0, x - 130):x + 110]
        c = cv2.copyMakeBorder(c, 0, 180 - c.shape[0], 0, 240 - c.shape[1], 0, value=(255, 255, 255))
        c = cv2.resize(c, None, fx=1.4, fy=1.4, interpolation=cv2.INTER_CUBIC)
        cv2.putText(c, f"{i} b{it.get('number', '?')} {it.get('part', '')} {str(it.get('kind', ''))[:16]}", (3, 14), 0, 0.42, (200, 0, 0), 1)
        cv2.rectangle(c, (0, 0), (c.shape[1] - 1, c.shape[0] - 1), 0, 1)
        tiles.append(c)
        print(i, it.get('key') or item_key(it), it.get('reason', '')[:90])
    if not tiles:
        print('nothing to show'); return
    while len(tiles) % 6:
        tiles.append(np.full_like(tiles[0], 255))
    cv2.imwrite(a.out, np.vstack([np.hstack(tiles[k:k + 6]) for k in range(0, len(tiles), 6)]))
    print(len(its), 'tiles ->', a.out)


def _parse_ev(a):
    if not getattr(a, 'evidence', ''):
        return None
    ev = json.loads(a.evidence) if a.evidence.strip().startswith('{') else dict(kind='image', ref=a.evidence)
    return ev


def cmd_resolve(a):
    """3.0 (P0-02): every resolution is bound to the item's fingerprint - check, rule version, item, observed /
    expected, box, the notation content around it and the page image. A change to any of them voids it."""
    from common import load_job
    from score import load
    job = load_job(a.job)
    root = os.path.dirname(job['_path'])
    sc = load(a.score or os.path.join(job['work'], 'score.json'))
    cdir = os.path.join(job['work'], 'checks')
    rep = json.load(open(os.path.join(cdir, f'{a.check}.json')))
    keys = [x for x in a.items.split(',') if x.strip()]
    by_key = {}
    for it in rep['items']:
        by_key.setdefault(item_key(it), []).append(it)
    recs, errs = [], []
    for k in keys:
        if k not in by_key:
            errs.append(f'{k}: not an item of the current {a.check} report')
            continue
        for it in by_key[k]:
            if it['state'] == 'PASS':
                continue
            try:
                recs.append(qa.make_resolution(a.check, rep.get('rule_version'), it, sc, a.as_, a.reason, a.reviewer,
                                               _parse_ev(a), root))
            except ValueError as ex:
                errs.append(f'{k}: {ex}')
    for e in errs:
        print('ERROR', e)
    if errs:
        sys.exit(EXIT_BLOCKED)
    qa.save_resolutions(cdir, a.check, recs)
    print(f'{len(recs)} items of {a.check} resolved as {a.as_} (bound to their current fingerprint)')


def _scope(a, sc):
    from midi import resolve_parts
    parts = resolve_parts(sc, [x for x in a.parts.split(',') if x.strip()]) if a.parts else None
    mr = None
    if a.measures:
        lo, _, hi = a.measures.partition('-')
        mr = (int(lo), int(hi or lo))
    return parts, mr


def cmd_status(a):
    """the gate exactly as the exporters apply it (release.Release.preflight: policy, plan, inventory, sample)"""
    import release as REL
    from common import load_job
    from score import load
    from midi import resolve_order
    job = load_job(a.job)
    root = os.path.dirname(job['_path'])
    sc = load(a.score or os.path.join(job['work'], 'score.json'))
    parts, mr = _scope(a, sc)
    kw = {}
    if a.for_ == 'midi':
        kw['order'] = resolve_order(None, json.load(open(a.job)))
    if a.for_ == 'text':
        lp = os.path.join(job['work'], a.lyrics)
        kw['lyrics'] = json.load(open(lp)) if os.path.exists(lp) else {}
        tp = os.path.join(job['work'], 'translation.json')
        kw['translation'] = json.load(open(tp)) if os.path.exists(tp) else None
    R = REL.Release(root, job, a.for_, [os.path.join(root, 'out', '_status_probe')], parts=parts or [p['id'] for p in sc['parts']],
                    mrange=mr, level=a.release)
    g = R.preflight(sc, **kw)          # preflight only: no lock, no file written
    print(json.dumps(dict(ok=g['ok'], release=a.release, review=g.get('review'), required_checks=g.get('required_checks'),
                          source_kind=g.get('source_kind'), sample=g.get('sample'), notes=g.get('notes')),
                     ensure_ascii=False, default=str))
    for b in g['blockers'][:40]:
        print(f"  {b['code']:24s} {b['message']}")
    if len(g['blockers']) > 40:
        print(f'  ... {len(g["blockers"]) - 40} more')
    print('RELEASABLE' if g['ok'] else f'BLOCKED ({len(g["blockers"])} blockers)')
    sys.exit(0 if g['ok'] else EXIT_BLOCKED)


def cmd_sample(a):
    """3.0 (P0-03): --plan freezes the population and draws the fixed sample ONCE; the result of each drawn bar is
    recorded with check.py sample-result; there is no second draw (no top-up)."""
    import sampling
    from common import load_job
    from score import load
    from midi import resolve_order
    job = load_job(a.job)
    sc = load(a.score or os.path.join(job['work'], 'score.json'))
    parts, mr = _scope(a, sc)
    parts = parts or [p['id'] for p in sc['parts']]
    order = resolve_order(None, json.load(open(a.job)))
    cdir = os.path.join(job['work'], 'checks')
    if a.plan:
        try:
            plan = sampling.create_plan(sc, parts, mr, cdir, target=a.max_error or sampling.DEFAULT_TARGET,
                                        order=order, reason=a.reason or None)
        except ValueError as ex:
            die(str(ex))
    else:
        plan, _ = sampling.load(cdir)
        if plan is None:
            die('no sample plan: check.py sample --plan (after the check flags are worked and the risk bars reviewed)')
    idx_p = os.path.join(cdir, 'sweep_index.json')
    idx = json.load(open(idx_p)) if os.path.exists(idx_p) else {}
    names = {p['id']: p['name'] for p in sc['parts']}
    def img(pid, m):
        return [f for f, im in idx.items() if m in im.get('measures', []) and pid in im.get('parts', [])][:1]
    print(f"plan {plan['created']}: target {plan['target']:.0%}, alpha {plan['alpha']}, {plan['method']}")
    for pid, pp in sorted(plan['parts'].items()):
        print(f"  {names.get(pid, pid)} ({pid}): {len(pp['risk'])} risk bars (all reviewed) + population N={pp['N']}, "
              f"sample n={pp['n']}")
        for k in pp['drawn']:
            u = sampling.unkey(k)
            print(f"    {k}  printed bar {sc['measures'][u[1]].get('number', '?')}  " + ' '.join(img(*u)))
    st = sampling.state(sc, parts, mr, cdir, order=order, job_root=os.path.dirname(job['_path']))
    for b in st['blockers'][:20]:
        print(f"  {b['code']:22s} {b['message']}")


def cmd_sample_result(a):
    import sampling
    from common import load_job
    job = load_job(a.job)
    ev = _parse_ev(a)
    errors = json.loads(a.errors) if a.errors else None
    try:
        from score import load as load_score
        r = sampling.record_result(os.path.join(job['work'], 'checks'), a.unit, a.outcome, ev, a.reviewer, errors,
                                   a.corrected or None, os.path.dirname(job['_path']),
                                   sc=load_score(os.path.join(job['work'], 'score.json')), kind=a.kind,
                                   reason=a.reason or None)
    except ValueError as ex:
        die(str(ex))
    h = r['history'][-1]
    print(a.unit, h['kind'], h.get('outcome') or '', '(initial verdict: %s)' % r['outcome'])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    for name in ('run', 'boxes', 'sweep', 'status'):
        p = sp.add_parser(name); p.add_argument('job'); p.add_argument('--parts', default=''); p.add_argument('--measures', default='')
        p.add_argument('--score', default='')
        if name == 'run':
            p.add_argument('--checks', default='all'); p.add_argument('--apply', action='store_true')
        if name == 'boxes':
            p.add_argument('--apply', action='store_true')
        if name == 'sweep':
            p.add_argument('--bars', type=int, default=2); p.add_argument('--raw', action='store_true')
            p.add_argument('--out', default='work/sweep'); p.add_argument('--scale', type=float, default=1.0)
        if name == 'status':
            p.add_argument('--for', dest='for_', required=True, choices=list(qa.DELIVERABLES))
            p.add_argument('--release', default='final', choices=list(qa.RELEASE_LEVELS))
            p.add_argument('--lyrics', default='lyrics_final.json')
    p = sp.add_parser('sample'); p.add_argument('job'); p.add_argument('--parts', default='')
    p.add_argument('--measures', default=''); p.add_argument('--score', default='')
    p.add_argument('--plan', action='store_true', help='freeze the population and draw the fixed sample')
    p.add_argument('--reason', default='', help='required to replace an existing plan (recorded in its history)')
    p.add_argument('--max-error', type=float, default=None, help='target bound on the unreviewed bars (default 0.15)')
    p = sp.add_parser('sample-result'); p.add_argument('job'); p.add_argument('unit', help='PART|MEASURE as printed')
    p.add_argument('outcome', nargs='?', default=None, choices=['correct', 'error'])
    p.add_argument('--evidence', required=True)
    p.add_argument('--kind', default='initial', choices=['initial', 'correction', 'recheck', 'amendment'],
                   help='rc4: the initial verdict is recorded once and never overwritten; a fix is a correction, the '
                        'new comparison a recheck; amendment = the initial verdict was wrong (--reason, other reviewer)')
    p.add_argument('--reason', default='', help='why an amendment is needed')
    p.add_argument('--errors', default='', help='JSON list [{"aspect": "pitch", "what": "..."}] for an error')
    p.add_argument('--corrected', default='', help='how it was corrected (score.py apply batch)')
    p.add_argument('--reviewer', default='unknown')
    p = sp.add_parser('tiles'); p.add_argument('job'); p.add_argument('check'); p.add_argument('out')
    p.add_argument('--state', default='FLAGGED'); p.add_argument('--kind', default='')
    p.add_argument('--first', type=int, default=0); p.add_argument('--count', type=int, default=36)
    p = sp.add_parser('resolve'); p.add_argument('job'); p.add_argument('check'); p.add_argument('--items', required=True)
    p.add_argument('--as', dest='as_', required=True, choices=list(qa.RESOLUTION_KINDS))
    p.add_argument('--reason', required=True); p.add_argument('--reviewer', default='unknown')
    p.add_argument('--evidence', default='', help='image path (or evidence JSON) - required for items the check '
                   'could not look at (SKIPPED / UNAVAILABLE / ERROR)')
    p.add_argument('--score', default='')
    a = ap.parse_args()
    if a.cmd == 'boxes':
        a.checks = 'boxes'
        cmd_run(a)
        return
    {'run': cmd_run, 'sweep': cmd_sweep, 'tiles': cmd_tiles, 'resolve': cmd_resolve, 'status': cmd_status,
     'sample': cmd_sample, 'sample-result': cmd_sample_result}[a.cmd](a)


if __name__ == '__main__':
    main()
