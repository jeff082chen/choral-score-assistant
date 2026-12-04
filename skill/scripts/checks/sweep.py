"""Bar-by-bar review images - the review of record (v2.2).

usage: check.py sweep job.json [--parts S,A] [--measures 0-7] [--bars 2] [--out work/sweep] [--raw]

Every image: the selected staves of one system for a few bars. Print faded; drawn on it per note an ellipse
at the WRITTEN staff position of the stored pitch (colour = logical voice), the pitch name (~ = tie start), and
above each event its written value ('8.' dotted eighth, '(3:2)8' triplet eighth, 'r4' rest); a line under each
staff spells the bar's rhythm per voice with onsets, so rhythm is compared event by event, not by bar sums.
--raw adds the unfaded crop above (nothing drawn over the printed symbols).
Coverage (work/checks/sweep.json): one item per (part, staff, bar) - PASS = drawn completely, FLAGGED = notes
without a position (listed; they are NOT silently dropped), SKIPPED = bar not in the page layout (listed for
review by hand). The index of images (file, page, system, bars, parts, content revision) is what review marks
cite as evidence: score.py checks that the cited image covers the marked bars at the current revision.
"""
import hashlib, os, sys
from collections import defaultdict
from fractions import Fraction as F
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_HERE, os.path.dirname(_HERE)]
import numpy as np
import music, qa
import headlib as HL


def vcolor(v):
    """distinct BGR colour for any voice id (not int(voice): ids may be 'B1', '1a' ...)"""
    pal = [(0, 120, 0), (170, 0, 170), (0, 90, 210), (150, 90, 0), (0, 140, 160), (120, 0, 0)]
    if str(v).isdigit():
        return pal[(int(v) - 1) % len(pal)]
    return pal[int(hashlib.md5(str(v).encode()).hexdigest(), 16) % len(pal)]


def rhythm_line(ctx, evs):
    out = []
    for e in sorted(evs, key=lambda e: F(e['onset'])):
        lab = HL.written_label(e)
        out.append(f"{e['onset']}:" + ('r' + lab if e['rest'] else lab) + ('*' if e.get('hidden') else ''))
    return ' '.join(out)


def run_sweep(ctx, sel, outdir, bars=2, raw=False, scale=1.0):
    import cv2
    os.makedirs(outdir, exist_ok=True)
    sc = ctx.sc
    parts = sel.get('parts') or {p['id'] for p in sc['parts']}
    mr = sel.get('measures')
    items, index = [], []
    systems = defaultdict(list)
    for st in ctx.lay:
        if st['part'] in parts:
            systems[(st['page'], st.get('system'))].append(st)
    in_layout = set()
    by_m = defaultdict(list)
    for e in sc['events']:
        if e['part'] in parts and not e.get('grace'):
            by_m[(e['part'], e['staff'], e['measure'])].append(e)
    graces = defaultdict(list)
    for e in sc['events']:
        if e['part'] in parts and e.get('grace'):
            graces[(e['part'], e['staff'], e['measure'])].append(e)
    k = 0
    for (pg, sy), sts in sorted(systems.items(), key=lambda kv: (kv[0][0], kv[0][1] if kv[0][1] is not None else -1)):
        sts = sorted(sts, key=lambda s: s['lines'][2][0][1])
        ms = sorted({tuple(mm) for s in sts for mm in s['measures']})
        ms = [m for m in ms if not mr or mr[0] <= m[0] <= mr[1]]
        if not ms:
            continue
        P = ctx.page(pg)
        if P is None:
            continue
        g = P['g']
        for c0 in range(0, len(ms), bars):
            grp = ms[c0:c0 + bars]
            x0 = int(max(0, grp[0][1] - 30)); x1 = int(min(g.shape[1], grp[-1][2] + 20))
            ys = [p[1] for s in sts for ln in (s['lines'][0], s['lines'][4]) for p in ln]
            y0 = int(max(0, min(ys) - 110)); y1 = int(min(g.shape[0], max(ys) + 150))
            crop = g[y0:y1, x0:x1]
            img = cv2.cvtColor((crop.astype(np.float32) * 0.5 + 255 * 0.5).astype(np.uint8), cv2.COLOR_GRAY2BGR)
            fs = 0.42
            for s in sts:
                xm = (x0 + x1) / 2
                for m, ma, mb in grp:
                    in_layout.add((s['part'], s['staff'], m))
                    evs = by_m.get((s['part'], s['staff'], m), [])
                    missing = []
                    for e in evs:
                        tops = []
                        col = vcolor(e.get('lv') or e['voice'])
                        for n in e['notes']:
                            bb = (n.get('src') or {}).get('bbox')
                            if not bb or n['src'].get('page') not in (pg, None):
                                missing.append(n['id'])
                                continue
                            x = bb[0] + bb[2] / 2
                            L = ctx.local_lines(pg, s, x); sp = (L[4] - L[0]) / 4
                            pos = ctx.written_pos(e, n); y = L[4] - pos * sp / 2
                            c = (0, 0, 255) if n['src'].get('auto') else col
                            cv2.ellipse(img, (int(x - x0), int(y - y0)), (int(0.62 * sp), int(0.42 * sp)), 0, 0, 360, c, 1)
                            lab = music.pitch_str(n['step'], n['alter'], n['octave']) + ('~' if n.get('tie') in ('start', 'continue') else '')
                            cv2.putText(img, lab, (int(x - x0 + 0.7 * sp), int(y - y0 + 0.3 * sp)), cv2.FONT_HERSHEY_SIMPLEX, fs, c, 1)
                            tops.append((y, x, sp))
                        if tops:
                            y, x, sp = min(tops)
                            cv2.putText(img, HL.written_label(e), (int(x - x0 - 0.4 * sp), int(y - y0 - 0.9 * sp)),
                                        cv2.FONT_HERSHEY_SIMPLEX, fs, (200, 60, 0), 1)
                        elif e['rest']:
                            # rests have no box: placed by onset inside the bar, so a missed/extra rest is visible
                            xr = ma + (mb - ma) * (0.08 + 0.85 * float(F(e['onset']) / F(sc['measures'][m]['length'])))
                            yr = HL.ly(s['lines'][0], xr) - 0.4 * (HL.ly(s['lines'][4], xr) - HL.ly(s['lines'][0], xr))
                            cv2.putText(img, 'r' + HL.written_label(e) + ('*' if e.get('hidden') else ''),
                                        (int(xr - x0), int(yr - y0)), cv2.FONT_HERSHEY_SIMPLEX, fs, (60, 60, 200), 1)
                    for e in graces.get((s['part'], s['staff'], m), []):
                        for n in e['notes']:
                            bb = (n.get('src') or {}).get('bbox')
                            if bb:
                                cv2.putText(img, 'g' + music.pitch_str(n['step'], n['alter'], n['octave']),
                                            (int(bb[0] - x0), int(bb[1] - y0 - 4)), cv2.FONT_HERSHEY_SIMPLEX, fs, (0, 0, 200), 1)
                    # rhythm per voice under the staff
                    yb = HL.ly(s['lines'][4], (ma + mb) / 2) + 18
                    vs = sorted({e.get('lv') or e['voice'] for e in evs}, key=str)
                    for vi, v in enumerate(vs):
                        txt = f'v{v} ' + rhythm_line(ctx, [e for e in evs if (e.get('lv') or e['voice']) == v])
                        cv2.putText(img, txt[:90], (int(ma - x0 + 4), int(yb - y0 + 13 * vi)), cv2.FONT_HERSHEY_SIMPLEX,
                                    0.36, vcolor(v), 1)
                    name = next((p['name'] for p in sc['parts'] if p['id'] == s['part']), s['part'])
                    w = dict(part=s['part'], staff=s['staff'], measure=m, number=sc['measures'][m]['number'], page=pg, system=sy)
                    if missing:
                        items.append(qa.item('sweep', 'FLAGGED', kind='NO-POSITION', must_resolve=True,
                                             reason=f'{len(missing)} notes without a box are not drawn: {missing[:4]}', **w))
                    else:
                        items.append(qa.item('sweep', 'PASS', **w))
                cv2.putText(img, next((p['name'] for p in sc['parts'] if p['id'] == s['part']), s['part'])[:8],
                            (2, int(HL.ly(s['lines'][2], x0 + 5) - y0)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1)
            for m, ma, mb in grp:
                cv2.putText(img, f'bar {sc["measures"][m]["number"]} (m{m})', (int(ma - x0 + 4), 18), cv2.FONT_HERSHEY_SIMPLEX,
                            0.5, (200, 0, 0), 1)
            if raw:
                rawc = cv2.cvtColor(crop, cv2.COLOR_GRAY2BGR)
                img = np.vstack([rawc, np.full((6, img.shape[1], 3), 255, np.uint8), img])
            if scale != 1:
                img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            fn = f'{k:03d}_p{pg}_s{sy}_b{sc["measures"][grp[0][0]]["number"]}-{sc["measures"][grp[-1][0]]["number"]}.png'
            cv2.imwrite(os.path.join(outdir, fn), img)
            index.append(dict(file=os.path.relpath(os.path.join(outdir, fn), ctx.root), page=pg, system=sy,
                              measures=[m for m, _, _ in grp], parts=sorted({s['part'] for s in sts}), revision=ctx.revision))
            k += 1
    # bars of the selection that the layout does not show: listed, never silently skipped
    for p in sc['parts']:
        if p['id'] not in parts:
            continue
        for stf in range(1, p['staves'] + 1):
            for m in range(len(sc['measures'])):
                if (mr and not mr[0] <= m <= mr[1]) or (p['id'], stf, m) in in_layout:
                    continue
                if not any(e['part'] == p['id'] and e['staff'] == stf and e['measure'] == m for e in sc['events']):
                    continue
                items.append(qa.item('sweep', 'SKIPPED', part=p['id'], staff=stf, measure=m,
                                     number=sc['measures'][m]['number'], reason='bar not in the page layout: no image - '
                                     'review it with review.py zoom and score.py show'))
    rep = qa.report('sweep', '2.2.0', sc, items, scope=dict(parts=sorted(parts), measures=list(mr) if mr else 'all'))
    rep['images'] = index
    return rep


if __name__ == '__main__':      # 2.1 CLI: sweep.py --all OUTDIR  (run from the job folder)
    import subprocess
    out = sys.argv[2] if len(sys.argv) > 2 and sys.argv[1] == '--all' else 'work/sweep'
    sys.exit(subprocess.call([sys.executable, os.path.join(_HERE, '..', 'check.py'), 'sweep', 'job.json', '--out', out]))
