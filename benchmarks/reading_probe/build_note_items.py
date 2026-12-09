#!/usr/bin/env python3
"""Build single-note items: one enlarged image per notehead, the target marked by red arrows in the margins.

usage: build_note_items.py JOB.json REFERENCE.musicxml OUT_DIR --map "P1=S,..." [--n 120] [--pages 3-8]
                           [--space-px 80] [--seed 1]

The question for the model is purely visual: on which line or space of the staff does the marked notehead sit?
The reference position follows from the reference pitch and the clef. A notehead is taken only from a bar whose
OMR notes equal the reference notes (same count, same pitches), so that the OMR notehead box is known to belong
to that reference note; chords are left out. Items therefore come from bars the OMR read correctly - what is
measured is the model's eye, not its ability to find OMR errors.
"""
import argparse, json, os, random, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', '..', 'skill', 'scripts')
sys.path[:0] = [HERE, SCRIPTS, os.path.join(SCRIPTS, 'checks')]
import probe_lib as C

STEPS = 'CDEFGAB'
BOTTOM = {'treble': ('E', 4), 'treble8': ('E', 4), 'bass': ('G', 2)}


def dia(step, octave):
    return STEPS.index(step) + 7 * int(octave)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('reference'); ap.add_argument('out')
    ap.add_argument('--map', required=True); ap.add_argument('--n', type=int, default=120)
    ap.add_argument('--seed', type=int, default=1); ap.add_argument('--pages')
    ap.add_argument('--space-px', type=float, default=80, help='staff space in the output image, pixels')
    a = ap.parse_args()
    import cv2, numpy as np
    import headlib as HL
    ctx = HL.Ctx(a.job)
    ref = C.gt_measures(a.reference)
    pmap = dict(kv.split('=') for kv in a.map.split(','))
    pages = None
    if a.pages:
        lo, _, hi = a.pages.partition('-'); pages = range(int(lo), int(hi or lo) + 1)
    omr = {}
    for e in ctx.sc['events']:
        if not e.get('grace') and not e['rest']:
            omr.setdefault((e['part'], e['measure']), []).append(e)
    cands = []
    for st in ctx.lay:
        if st['part'] not in pmap or (pages is not None and st['page'] not in pages):
            continue
        bars = ref[pmap[st['part']]]
        for m, xa, xb in st['measures']:
            if m >= len(bars) or bars[m]['clef'] not in BOTTOM:
                continue
            b = bars[m]
            want = [e for e in b['events'] if not e.get('rest') and not e.get('unsupported')]
            got = sorted(omr.get((st['part'], m), []), key=lambda e: F(str(e['onset'])))
            if len(want) != len(got) or any(len(e['pitches']) != 1 for e in want) or any(len(e['notes']) != 1 for e in got):
                continue
            # written pitch of the OMR note must be the reference's written pitch (octave clef: reference is shifted)
            shift = 1 if b['clef'] == 'treble8' else 0
            ok = all(w['pitches'][0][0] == g['notes'][0]['step'] and int(w['pitches'][0][-1]) == g['notes'][0]['octave'] + shift
                     for w, g in zip(want, got))
            if not ok:
                continue
            for k, (w, g) in enumerate(zip(want, got)):
                bb = (g['notes'][0].get('src') or {}).get('bbox')
                if bb and g['notes'][0]['src'].get('page') in (st['page'], None):
                    cands.append((st, m, k, w, bb, b))
    random.Random(a.seed).shuffle(cands)
    os.makedirs(os.path.join(a.out, 'images'), exist_ok=True)
    items = []
    for st, m, k, w, bb, b in cands[:a.n]:
        P = ctx.page(st['page'])
        if P is None:
            continue
        g = P['g']
        xc = bb[0] + bb[2] / 2
        top, bot = HL.ly(st['lines'][0], xc), HL.ly(st['lines'][4], xc)
        sp = (bot - top) / 4
        x0, x1 = int(max(0, xc - 3.0 * sp)), int(min(g.shape[1], xc + 3.0 * sp))
        y0, y1 = int(max(0, top - 4.5 * sp)), int(min(g.shape[0], bot + 4.5 * sp))
        f = a.space_px / sp
        crop = cv2.cvtColor(cv2.resize(g[y0:y1, x0:x1], None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC), cv2.COLOR_GRAY2BGR)
        pad = int(0.9 * a.space_px)
        img = cv2.copyMakeBorder(crop, pad, pad, 0, 0, cv2.BORDER_CONSTANT, value=(255, 255, 255))
        x = int((xc - x0) * f); h = img.shape[0]; t = int(0.35 * a.space_px)
        cv2.fillPoly(img, [np.array([[x - t, 4], [x + t, 4], [x, pad - 4]])], (0, 0, 255))
        cv2.fillPoly(img, [np.array([[x - t, h - 4], [x + t, h - 4], [x, h - pad + 4]])], (0, 0, 255))
        p = w['pitches'][0]
        steps = dia(p[0], p[-1]) - dia(*BOTTOM[b['clef']])
        name = pmap[st['part']]
        fn = f'{name}_m{m:03d}_n{k}.png'
        cv2.imwrite(os.path.join(a.out, 'images', fn), img)
        items.append(dict(id=f'{name}|{m}|{k}', part=name, measure=m, note=k, page=st['page'], clef=b['clef'],
                          image=os.path.join('images', fn), reference_steps=steps, reference_pitch=p))
    items.sort(key=lambda i: (i['part'], i['measure'], i['note']))
    json.dump(dict(kind='notes', seed=a.seed, items=items), open(os.path.join(a.out, 'items.json'), 'w'),
              ensure_ascii=False, indent=1)
    from collections import Counter
    print(f'{len(items)} note items of {len(cands)} candidates -> {a.out}; reference positions: '
          f'{sorted(Counter(i["reference_steps"] for i in items).items())}')


if __name__ == '__main__':
    main()
