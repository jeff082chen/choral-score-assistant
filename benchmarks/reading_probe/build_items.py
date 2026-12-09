#!/usr/bin/env python3
"""Build probe items: one image per (voice part, bar) cut from the page, with the reference reading.

usage: build_items.py JOB.json REFERENCE.musicxml OUT_DIR --map "P1=S,P2=A,P3=T,P4=Bar,P5=B" [--n 120] [--seed 1]

JOB.json is a choral-score-annotator job whose work/score.json was imported from OMR (it supplies the staff
geometry and the bar boundaries; its notes are NOT used as the reference). REFERENCE.musicxml is a reviewed
transcription of the same bars. Bars are matched by index: bar i of the job = measure i of the reference, so
the job must hold the piece from its first bar without gaps; --pages stops before a page that was not imported,
and the alignment check printed at the end shows a page whose bars do not correspond.
OUT_DIR gets items.json and images/. Both hold copyrighted material when the score is: keep them out of git.
"""
import argparse, json, os, random, sys
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', '..', 'skill', 'scripts')
sys.path[:0] = [HERE, SCRIPTS, os.path.join(SCRIPTS, 'checks')]
import probe_lib as C
from fractions import Fraction as F


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('reference'); ap.add_argument('out')
    ap.add_argument('--map', required=True, help='job part id = reference part name, comma separated')
    ap.add_argument('--n', type=int, default=120); ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--max-side', type=int, default=1568, help='largest side in pixels after --scale; larger crops are reduced')
    ap.add_argument('--scale', type=float, default=1.0, help='enlarge the crop by this factor (after cropping)')
    ap.add_argument('--vmargin', type=float, default=4.5, help='staff spaces kept above and below the staff')
    ap.add_argument('--notes-only', action='store_true', help='leave out bars that hold only rests')
    ap.add_argument('--pages', help='only these pages, e.g. 3-8 (use it to stop before the first page that was not imported)')
    a = ap.parse_args()
    import cv2
    import headlib as HL
    ctx = HL.Ctx(a.job)
    ref = C.gt_measures(a.reference)
    pmap = dict(kv.split('=') for kv in a.map.split(','))
    os.makedirs(os.path.join(a.out, 'images'), exist_ok=True)
    pages = None
    if a.pages:
        lo, _, hi = a.pages.partition('-')
        pages = range(int(lo), int(hi or lo) + 1)
    # alignment check: how often the OMR reading of a bar has the reference's pitch letters, per page.
    # A page near 0% means the bars of the job and of the reference are not the same bars.
    omr = {}
    for e in ctx.sc['events']:
        if not e.get('grace') and not e['rest']:
            omr.setdefault((e['part'], e['measure']), []).append((float(F(str(e['onset']))), e))
    agree = {}
    cands = []
    for st in ctx.lay:
        if st['part'] not in pmap or (pages is not None and st['page'] not in pages):
            continue
        bars = ref[pmap[st['part']]]
        for m, xa, xb in st['measures']:
            if m >= len(bars):
                continue
            b = bars[m]
            if not b['events'] or any(e.get('unsupported') for e in b['events']) or b['voices'] > 1:
                continue
            if a.notes_only and all(e['rest'] for e in b['events']):
                continue
            cands.append((st, m, xa, xb, b))
            got = [sorted(n['step'] for n in e['notes']) for _, e in sorted(omr.get((st['part'], m), []), key=lambda t: t[0])]
            want = [sorted(p[0] for p in e['pitches']) for e in b['events'] if not e['rest']]
            ag = agree.setdefault(st['page'], [0, 0]); ag[1] += 1; ag[0] += got == want
    random.Random(a.seed).shuffle(cands)
    items = []
    for st, m, xa, xb, b in cands[:a.n]:
        P = ctx.page(st['page'])
        if P is None:
            continue
        g = P['g']
        xm = (xa + xb) / 2
        top, bot = HL.ly(st['lines'][0], xm), HL.ly(st['lines'][4], xm)
        sp = (bot - top) / 4
        x0, x1 = int(max(0, xa - 1.2 * sp)), int(min(g.shape[1], xb + 0.8 * sp))
        y0, y1 = int(max(0, top - a.vmargin * sp)), int(min(g.shape[0], bot + a.vmargin * sp))
        crop = g[y0:y1, x0:x1]
        if a.scale != 1:
            crop = cv2.resize(crop, None, fx=a.scale, fy=a.scale, interpolation=cv2.INTER_CUBIC)
        k = a.max_side / max(crop.shape)
        if k < 1:
            crop = cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        name = pmap[st['part']]
        fn = f'{name}_m{m:03d}.png'
        cv2.imwrite(os.path.join(a.out, 'images', fn), crop)
        items.append(dict(id=f'{name}|{m}', part=name, measure=m, number=b['number'], page=st['page'],
                          system=st.get('system'), image=os.path.join('images', fn), clef=b['clef'], key=b['key'],
                          time=b['time'], reference=[{k2: e[k2] for k2 in ('rest', 'pitches', 'type', 'dots', 'triplet', 'tie')}
                                                     for e in b['events']]))
    items.sort(key=lambda i: (i['part'], i['measure']))
    json.dump(dict(job=os.path.basename(os.path.dirname(os.path.abspath(a.job))), reference=os.path.basename(a.reference),
                   seed=a.seed, items=items), open(os.path.join(a.out, 'items.json'), 'w'), ensure_ascii=False, indent=1)
    print(f'{len(items)} items of {len(cands)} candidate part-bars -> {a.out}')
    print('alignment check - bars whose OMR pitch letters equal the reference, per page: '
          + ', '.join(f'p{p} {x}/{n}' for p, (x, n) in sorted(agree.items())))


if __name__ == '__main__':
    main()
