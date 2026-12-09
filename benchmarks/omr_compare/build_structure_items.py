#!/usr/bin/env python3
"""Build structure items: one image per system, cut with the staff boxes homr writes (--write-staff-positions),
with the expected list of staves (clef and kind per staff, top to bottom) given on the command line.

usage: build_structure_items.py OUT_DIR PAGES_DIR [PAGES_DIR ...] --name m1 --layout "treble:voice,treble:voice,treble8:voice,bass:voice,bass:voice,treble:keyboard,bass:keyboard,bass:instrument"

PAGES_DIR holds p-NNN.png and the p-NNN.txt homr wrote (one line per staff: kind x_centre y_centre width height,
relative to the page; kind 1 = a two-staff grand staff). Every system of the score must have the same layout;
a page whose staff boxes do not divide into whole systems is reported and skipped (that is a finding too).
"""
import argparse, glob, json, os


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out'); ap.add_argument('pages', nargs='+'); ap.add_argument('--name', required=True)
    ap.add_argument('--layout', required=True)
    ap.add_argument('--cuts', default='', help='for pages where homr miscounts the staves: NNN:y[/y...] = split the page into systems at these relative heights, e.g. 006:0.475')
    a = ap.parse_args()
    import cv2
    layout = [dict(zip(('clef', 'kind'), x.split(':'))) for x in a.layout.split(',')]
    n_staves = len(layout)
    os.makedirs(os.path.join(a.out, 'images'), exist_ok=True)
    items, report = [], {}
    for d in a.pages:
        for txt in sorted(glob.glob(os.path.join(d, 'p-*.txt'))):
            page = os.path.basename(txt)[2:5]
            boxes = sorted(([float(v) for v in line.split()] for line in open(txt) if line.strip()), key=lambda b: b[2])
            total = sum(2 if b[0] == 1 else 1 for b in boxes)
            report[f'{os.path.basename(d)}/p{page}'] = total
            cuts = None
            for c in a.cuts.split(','):
                if c.startswith(page + ':'):
                    cuts = [float(v) for v in c.split(':')[1].split('/')]
            if cuts is None and total % n_staves:
                continue
            img = cv2.imread(txt[:-4] + '.png', 0); H, W = img.shape
            groups, cur, acc = [], [], 0
            for b in boxes:
                if cuts is not None:
                    g = sum(b[2] > c for c in cuts)
                    while len(groups) <= g:
                        groups.append([])
                    groups[g].append(b)
                else:
                    cur.append(b); acc += 2 if b[0] == 1 else 1
                    if acc == n_staves:
                        groups.append(cur); cur, acc = [], 0
            for s, cur in enumerate(g for g in groups if g):
                y0 = min(c[2] - c[4] / 2 for c in cur) * H; y1 = max(c[2] + c[4] / 2 for c in cur) * H
                pad = 0.04 * H
                crop = img[int(max(0, y0 - pad)):int(min(H, y1 + pad)), :]
                k = 1568 / max(crop.shape)
                crop = cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
                fn = f'{a.name}_{os.path.basename(d)}_p{page}_s{s}.png'
                cv2.imwrite(os.path.join(a.out, 'images', fn), crop)
                items.append(dict(id=f'{a.name}|{os.path.basename(d)}|{page}|{s}', part='system', clef='-',
                                  image=os.path.join('images', fn), staves=layout,
                                  homr_staves=sum(2 if c[0] == 1 else 1 for c in cur)))
    old = []
    p = os.path.join(a.out, 'items.json')
    if os.path.exists(p):
        old = [i for i in json.load(open(p))['items'] if not i['id'].startswith(a.name + '|')]
    json.dump(dict(kind='structure', items=old + items), open(p, 'w'), ensure_ascii=False, indent=1)
    print(len(items), 'systems; staves found by homr per page:', report, '(expected a multiple of', n_staves, ')')


if __name__ == '__main__':
    main()
