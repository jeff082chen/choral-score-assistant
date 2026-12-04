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


def load_resolutions(work):
    p = os.path.join(work, 'checks', 'resolutions.json')
    return json.load(open(p)) if os.path.exists(p) else {}


def annotate(rep, work):
    res = load_resolutions(work).get(rep['check_id'], {})
    for it in rep['items']:
        it['key'] = item_key(it)
        if it['key'] in res:
            it['resolution'] = res[it['key']]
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


def cmd_resolve(a):
    from common import load_job, write_json_atomic
    job = load_job(a.job)
    p = os.path.join(job['work'], 'checks', 'resolutions.json')
    res = json.load(open(p)) if os.path.exists(p) else {}
    if not a.reason.strip():
        die('--reason is required: what was seen on the page')
    for k in [x for x in a.items.split(',') if x.strip()]:
        res.setdefault(a.check, {})[k] = dict(resolution=a.as_, reason=a.reason, reviewer=a.reviewer, at=qa.now())
    os.makedirs(os.path.dirname(p), exist_ok=True)
    write_json_atomic(p, res, indent=1)
    print(f'{len(a.items.split(","))} items of {a.check} resolved as {a.as_}')


def cmd_status(a):
    from common import load_job
    from score import load
    from midi import resolve_parts, resolve_order
    job = load_job(a.job)
    sc = load(a.score or os.path.join(job['work'], 'score.json'))
    parts = resolve_parts(sc, [x for x in a.parts.split(',') if x.strip()]) if a.parts else None
    mr = None
    if a.measures:
        lo, _, hi = a.measures.partition('-')
        mr = (int(lo), int(hi or lo))
    req, req_note = qa.required_checks_for(job, a.for_, sc)
    order = resolve_order(None, json.load(open(a.job))) if a.for_ == 'midi' else None
    lyr = None
    if a.for_ == 'text':
        lp = os.path.join(job['work'], a.lyrics)
        lyr = json.load(open(lp)) if os.path.exists(lp) else {}
    g = qa.release_gate(sc, a.for_, parts, mr, order=order, job_root=os.path.dirname(job['_path']),
                        required_checks=req, check_dir=os.path.join(job['work'], 'checks'), lyrics=lyr,
                        release=a.release)
    print(json.dumps(dict(ok=g['ok'], release=a.release, review=g['review'], required_checks=req or req_note,
                          sample=g.get('sample')), ensure_ascii=False, default=str))
    for b in g['blockers'][:40]:
        print(f"  {b['code']:24s} {b['message']}")
    if len(g['blockers']) > 40:
        print(f'  ... {len(g["blockers"]) - 40} more')
    print('RELEASABLE' if g['ok'] else f'BLOCKED ({len(g["blockers"])} blockers)')
    sys.exit(0 if g['ok'] else EXIT_BLOCKED)


def cmd_sample(a):
    from common import load_job
    from score import load
    from midi import resolve_parts, resolve_order
    job = load_job(a.job)
    sc = load(a.score or os.path.join(job['work'], 'score.json'))
    parts = resolve_parts(sc, [x for x in a.parts.split(',') if x.strip()]) if a.parts else [p['id'] for p in sc['parts']]
    mr = None
    if a.measures:
        lo, _, hi = a.measures.partition('-')
        mr = (int(lo), int(hi or lo))
    order = resolve_order(None, json.load(open(a.job)))
    cdir = os.path.join(job['work'], 'checks')
    new, st = qa.draw_sample(sc, parts, mr, cdir, order=order, target=a.max_error)
    idx_p = os.path.join(cdir, 'sweep_index.json')
    idx = json.load(open(idx_p)) if os.path.exists(idx_p) else {}
    def img(u):
        return [f for f, im in idx.items() if u[1] in im.get('measures', []) and u[0] in im.get('parts', [])][:1]
    print(f"target: unreviewed bars <= {st['target']:.0%} error rate (95 % upper bound); round {st['rounds']}")
    for pid, v in sorted(st['parts'].items()):
        print(f"  {pid}: {v['bars']} bars = {v['risk']} risk + {v['population']} others; sampled {v['sampled']}, "
              f"errors {v['errors']}, bound {v['bound']:.0%}" + ('' if v['complete'] else f", needs {v['need_more']} more"))
    if new:
        print(f'{len(new)} bars drawn - compare each with the print and mark it (evidence: its sweep image):')
        names = {p['id']: p['name'] for p in sc['parts']}
        for u in new:
            print(f"  {names.get(u[0], u[0])} ({u[0]}) printed bar {sc['measures'][u[1]].get('number', '?')} "
                  f"(measure index {u[1]})  " + ' '.join(img(u)))
    print(f"risk bars to review as well: {len(st['risk'])} (check.py status --release checked lists what is open)")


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
    p.add_argument('--max-error', type=float, default=None, help=f'target bound (default {qa.DEFAULT_MAX_ERROR})')
    p = sp.add_parser('tiles'); p.add_argument('job'); p.add_argument('check'); p.add_argument('out')
    p.add_argument('--state', default='FLAGGED'); p.add_argument('--kind', default='')
    p.add_argument('--first', type=int, default=0); p.add_argument('--count', type=int, default=36)
    p = sp.add_parser('resolve'); p.add_argument('job'); p.add_argument('check'); p.add_argument('--items', required=True)
    p.add_argument('--as', dest='as_', required=True, choices=['false-positive', 'accepted', 'fixed'])
    p.add_argument('--reason', required=True); p.add_argument('--reviewer', default='unknown')
    a = ap.parse_args()
    if a.cmd == 'boxes':
        a.checks = 'boxes'
        cmd_run(a)
        return
    {'run': cmd_run, 'sweep': cmd_sweep, 'tiles': cmd_tiles, 'resolve': cmd_resolve, 'status': cmd_status,
     'sample': cmd_sample}[a.cmd](a)


if __name__ == '__main__':
    main()
