#!/usr/bin/env python3
"""Build arbitration items: every bar where the Audiveris and the homr reading differ becomes one item with the
bar image and both readings as candidates A and B (order decided by a hash of the item id). The reference says
which candidate is right ('A', 'B' or 'NEITHER'). Run them with ../reading_probe/run_probe.py (task arbitrate).

usage: build_arbitration_items.py JOB.json REFERENCE.musicxml HOMR_DIR OUT_DIR --map "P1=S,..." [--pages 3-8]
OUT_DIR holds copyrighted material when the score is: keep it out of git.
"""
import argparse, hashlib, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', '..', 'skill', 'scripts')
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'reading_probe'), SCRIPTS, os.path.join(SCRIPTS, 'checks')]
import probe_lib as C
import compare_omr as M

ACC = {0: '', 1: '#', -1: 'b', 2: '##', -2: 'bb'}


def as_events(tokens):
    return [dict(rest=t[0], pitches=[f'{s}{ACC.get(a, "")}{o}' for s, a, o in t[1]], type=t[2] or 'quarter', dots=t[3],
                 triplet=t[4], tie=t[5]) for t in tokens]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('reference'); ap.add_argument('homr_dir'); ap.add_argument('out')
    ap.add_argument('--map', required=True); ap.add_argument('--pages'); ap.add_argument('--vmargin', type=float, default=4.5)
    a = ap.parse_args()
    import cv2
    import headlib as HL
    ctx = HL.Ctx(a.job)
    ref = C.gt_measures(a.reference)
    pmap = dict(kv.split('=') for kv in a.map.split(','))
    pages = sorted({s['page'] for s in ctx.lay})
    if a.pages:
        lo, _, hi = a.pages.partition('-')
        pages = [p for p in pages if int(lo) <= p <= int(hi or lo)]
    A = M.audiveris_bars(ctx)
    H, covered = M.homr_bars(ctx, a.homr_dir, pages, HL)
    rows = []
    for st in ctx.lay:
        if st['part'] not in pmap or st['page'] not in pages:
            continue
        bars = ref[pmap[st['part']]]
        for m, xa, xb in st['measures']:
            if m >= len(bars) or (st['part'], m) not in H:
                continue
            b = bars[m]
            if not b['events'] or any(e.get('unsupported') for e in b['events']) or b['voices'] > 1:
                continue
            rows.append((st, m, xa, xb, b, M.ref_tokens(b['events']), A.get((st['part'], m), []), H[(st['part'], m)]))
    # one octave shift per (engine, part), as in compare_omr
    def shift(idx, part):
        return max((0, -1, 1), key=lambda k: sum(M.view(M.shift_oct(r[idx], k), 'staff_pos') == M.view(r[5], 'staff_pos')
                                                 for r in rows if r[0]['part'] == part))
    sh = {(i, p): shift(i, p) for p in pmap for i in (6, 7)}
    os.makedirs(os.path.join(a.out, 'images'), exist_ok=True)
    items = []
    for st, m, xa, xb, b, g, av, hv in rows:
        av = M.shift_oct(av, sh[(6, st['part'])]); hv = M.shift_oct(hv, sh[(7, st['part'])])
        if M.view(av, 'no_tie') == M.view(hv, 'no_tie') or not av or not hv:
            continue
        name = pmap[st['part']]; iid = f'{name}|{m}'
        swap = int(hashlib.sha1(iid.encode()).hexdigest(), 16) % 2 == 1
        cand = {'A': hv if swap else av, 'B': av if swap else hv}
        eng = {'A': 'homr' if swap else 'audiveris', 'B': 'audiveris' if swap else 'homr'}
        right = [k for k in 'AB' if M.view(cand[k], 'no_tie') == M.view(g, 'no_tie')]
        P = ctx.page(st['page']); gimg = P['g']
        xm = (xa + xb) / 2
        top, bot = HL.ly(st['lines'][0], xm), HL.ly(st['lines'][4], xm)
        sp = (bot - top) / 4
        x0, x1 = int(max(0, xa - 1.2 * sp)), int(min(gimg.shape[1], xb + 0.8 * sp))
        y0, y1 = int(max(0, top - a.vmargin * sp)), int(min(gimg.shape[0], bot + a.vmargin * sp))
        crop = gimg[y0:y1, x0:x1]
        k = 1568 / max(crop.shape)
        if k < 1:
            crop = cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        fn = f'{name}_m{m:03d}.png'
        cv2.imwrite(os.path.join(a.out, 'images', fn), crop)
        items.append(dict(id=iid, part=name, measure=m, page=st['page'], image=os.path.join('images', fn),
                          clef=b['clef'], key=b['key'], time=b['time'],
                          candidates={k2: as_events(v) for k2, v in cand.items()}, engines=eng,
                          answer=right[0] if right else 'NEITHER'))
    json.dump(dict(kind='arbitrate', items=items), open(os.path.join(a.out, 'items.json'), 'w'), ensure_ascii=False, indent=1)
    import collections
    print(len(items), 'items', dict(collections.Counter(i['engines'][i['answer']] if i['answer'] != 'NEITHER' else 'neither' for i in items)),
          dict(collections.Counter(i['answer'] for i in items)))


if __name__ == '__main__':
    main()
