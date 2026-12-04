"""Visual review: crops that put the recognised music next to the printed music, ordered by risk.

usage:
  review.py score job.json --score work/score.json [--parts B,Pno] [--measures 0-7] [--risk-only] [--out review]
      one image per (page, system, 2 measures): original pixels + notehead boxes + pitch names + short event
      numbers; RED = a validator error/risk touches that event. Writes review/queue.md (what to check, worst first)
      and review/index.json (crop -> event ids), so corrections can use the ids.
  review.py notes job.json [--notes notes_auto.json] [--sids "S1;S2"] [--out review_cv]
      CV route: half-staff crops with the label above every note, the note id suffix below, barline ticks,
      orange boxes = rejected head-sized blobs, '?' = unclear accidental, '~' = tie continuation.
  review.py zoom job.json PAGE X0 Y0 X1 Y1 out.png [--rect] [--scale 3]
      enlarged crop with a pixel ruler, for reading dense chords and accidentals.
Recording the review (2.2+): score.py apply ... {"op": "mark", "part": ..., "measures": [...], "aspects": ["pitch",
"rhythm"], "evidence": {"kind": "sweep" | "zoom" | "image", "ref": "<image you compared>"}}; a mark without
evidence is refused. The delivery note may only claim what is marked.
"""
import argparse, json, os, sys
from collections import defaultdict
import numpy as np
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(__file__))
from common import load_job, wpath, page_image_path, line_at, find_font, die, write_json_atomic
import music

FB = find_font(['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'])
FR = find_font(['/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'])


def cmd_score(a):
    job = load_job(a.job)
    from score import load, F
    from validate import validate
    from midi import resolve_parts
    sc = load(a.score)
    parts = resolve_parts(sc, [x for x in a.parts.split(',') if x.strip()]) if a.parts else [p['id'] for p in sc['parts']]
    mr = tuple(int(x) for x in a.measures.split('-')) if a.measures else None
    diags = validate(sc, parts, mr)
    hot = defaultdict(list)
    for d in diags:
        if d['severity'] in ('error', 'risk', 'warning') and d.get('event'):
            hot[d['event']].append(d['code'])
        elif d['severity'] == 'error' and 'measure' in d:
            hot[(d.get('part'), d['measure'])].append(d['code'])
    outdir = wpath(job, a.out)
    os.makedirs(outdir, exist_ok=True)
    lay = [s for s in sc.get('layout', {}).get('staves', []) if s['part'] in parts]
    systems = defaultdict(list)
    for s in lay:
        systems[(s['page'], s['system'])].append(s)
    index, queue = {}, []
    evs_by_m = defaultdict(list)
    for e in sc['events']:
        if e['part'] in parts:
            evs_by_m[e['measure']].append(e)
    for (page, sy), sts in sorted(systems.items()):
        ms = sts[0]['measures']
        if mr:
            ms = [m for m in ms if mr[0] <= m[0] <= mr[1]]
        if not ms:
            continue
        im = Image.open(page_image_path(job, page, 'orig')).convert('RGB')
        for k in range(0, len(ms), 2):
            grp = ms[k:k + 2]
            x0, x1 = grp[0][1] - 40, grp[-1][2] + 20
            ys = [p[1] for s in sts for ln in (s['lines'][0], s['lines'][4]) for p in ln]
            y0, y1 = min(ys) - 110, max(ys) + 110
            crop = im.crop((int(x0), int(y0), int(x1), int(y1))).copy()
            d = ImageDraw.Draw(crop)
            f = ImageFont.truetype(FB, 20)
            fs_ = ImageFont.truetype(FR, 15)
            ids, nrisk = [], 0
            n = 0
            for mi, _, _ in grp:
                d.text((grp[0][1] - x0 if mi == grp[0][0] else [g for g in grp if g[0] == mi][0][1] - x0, 4),
                       f'm{mi} ({sc["measures"][mi]["number"]})', fill=(0, 0, 200), font=f)
                for e in sorted(evs_by_m.get(mi, []), key=lambda e: (e['part'], e['staff'], F(e['onset']))):
                    if e['rest']:
                        continue
                    risky = hot.get(e['id']) or hot.get((e['part'], e['measure']))
                    col = (220, 0, 0) if risky else (0, 150, 0)
                    n += 1
                    ids.append(dict(n=n, event=e['id'], codes=risky or []))
                    for nt in e['notes']:
                        bb = nt.get('src', {}).get('bbox')
                        if not bb or nt['src'].get('page') != page:
                            continue
                        bx, by = bb[0] - x0, bb[1] - y0
                        d.rectangle([bx - 1, by - 1, bx + bb[2] + 1, by + bb[3] + 1], outline=col, width=2)
                        d.text((bx + bb[2] + 3, by - 4), music.pitch_str(nt['step'], nt['alter'], nt['octave'], False),
                               fill=(0, 60, 220), font=fs_)
                    bb = next((nt['src']['bbox'] for nt in e['notes'] if nt.get('src', {}).get('bbox')), None)
                    if bb:
                        d.text((bb[0] - x0, bb[1] - y0 + bb[3] + 2), str(n), fill=col, font=fs_)
                    if risky:
                        nrisk += 1
            if a.risk_only and not nrisk:
                continue
            name = f'p{page:03d}-s{sy}-m{grp[0][0]:03d}.png'
            crop.save(os.path.join(outdir, name))
            index[name] = ids
            queue.append((nrisk, name, sorted({c for i in ids for c in i['codes']})))
    write_json_atomic(os.path.join(outdir, 'index.json'), index, indent=1)
    queue.sort(key=lambda q: -q[0])
    with open(os.path.join(outdir, 'queue.md'), 'w') as fh:
        fh.write('# Review queue (most flagged first)\n\nRed = validator error/risk on that event. Check every crop '
                 'against the print: heads, accidentals, rhythm (onsets!), voices, ties.\n\n')
        for nr, name, codes in queue:
            fh.write(f'- [ ] {name}: {nr} flagged events {", ".join(codes)}\n')
    print(f'{len(index)} crops in {outdir}; queue.md lists {sum(1 for q in queue if q[0])} crops with flags')


def cmd_notes(a):
    job = load_job(a.job)
    recs = json.load(open(wpath(job, a.notes)))
    if a.sids:
        want = set(a.sids.split(';'))
        recs = [r for r in recs if r['sid'] in want or f"{r['page']}:{r['idx']}" in want]
    outdir = wpath(job, a.out)
    os.makedirs(outdir, exist_ok=True)
    rows = []
    for st in recs:
        im = Image.open(page_image_path(job, st['page'])).convert('RGB')
        d = ImageDraw.Draw(im)
        s = st['s']
        big = ImageFont.truetype(FB, max(12, int(1.3 * s)))
        small = ImageFont.truetype(FR, max(10, int(0.8 * s)))
        a_, _ = line_at(st['segs'], (st['x0'] + st['x1']) / 2)
        for bx in st.get('bars', []):
            d.line([bx, a_ - 1.0 * s, bx, a_ - 0.3 * s], fill=(255, 0, 255), width=3)
        for q in st.get('rejected', []):
            d.rectangle([q['x'] - q['w'] / 2, q['y'] - q['h'] / 2, q['x'] + q['w'] / 2, q['y'] + q['h'] / 2],
                        outline=(255, 140, 0), width=1)
        stack = defaultdict(int)
        for n in sorted(st['notes'], key=lambda n: -n['pos']):
            aa, dd = line_at(st['segs'], n['x'])
            d.rectangle([n['x'] - 0.65 * s, n['y'] - 0.5 * s, n['x'] + 0.65 * s, n['y'] + 0.5 * s],
                        outline=(0, 120, 255) if n.get('hollow') else (0, 170, 0), width=1)
            txt = music.pitch_str(n['letter'], n['alter'], n['octave'], False)
            col = (0, 60, 220)
            if n.get('det') == '?':
                txt += '?'; col = (230, 0, 0)
            if n.get('tie_prev'):
                txt = '~' + txt; col = (150, 150, 150)
            if n.get('manual'):
                col = (0, 140, 0)
            k = stack[n.get('group')]
            stack[n.get('group')] += 1
            d.text((n['x'], aa - 1.6 * s - k * 1.3 * s), txt, fill=col, font=big, anchor='ms')
            d.text((n['x'], aa + 4 * dd + 3.0 * s + (k % 2) * 0.9 * s), n['id'].split('@')[1], fill=(200, 0, 0),
                   font=small, anchor='ms')
        top = int(a_ - 9 * s)
        crop = im.crop((max(0, int(st['x0']) - 20), max(0, top), int(st['x1']) + 20, int(a_ + 9 * s)))
        W = crop.width // 2
        hdr = ImageDraw.Draw(crop)
        hdr.text((10, 5), st['sid'], fill=(200, 0, 0), font=big)
        rows += [crop.crop((0, 0, W + 40, crop.height)), crop.crop((W - 40, 0, crop.width, crop.height))]
    for i in range(0, len(rows), 6):
        grp = rows[i:i + 6]
        sheet = Image.new('RGB', (max(g.width for g in grp), sum(g.height for g in grp)), 'white')
        y = 0
        for g in grp:
            sheet.paste(g, (0, y)); y += g.height
        sheet.save(os.path.join(outdir, f'r{i // 6:03d}.png'))
    print('sheets in', outdir)


def cmd_zoom(a):
    job = load_job(a.job)
    im = Image.open(page_image_path(job, a.page, 'rect' if a.rect else 'orig')).convert('RGB')
    c = im.crop((a.x0, a.y0, a.x1, a.y1))
    c = c.resize((c.width * a.scale, c.height * a.scale), Image.LANCZOS)
    d = ImageDraw.Draw(c)
    f = ImageFont.truetype(FR, 14)
    for x in range((a.x0 // 50 + 1) * 50, a.x1, 50):
        X = (x - a.x0) * a.scale
        d.line([X, 0, X, 10], fill=(255, 0, 0), width=2)
        d.text((X + 2, 10), str(x), fill=(255, 0, 0), font=f)
    for y in range((a.y0 // 50 + 1) * 50, a.y1, 50):
        Y = (y - a.y0) * a.scale
        d.line([0, Y, 10, Y], fill=(255, 0, 0), width=2)
        d.text((12, Y - 7), str(y), fill=(255, 0, 0), font=f)
    c.save(a.out)
    print('written', a.out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('score'); p.add_argument('job'); p.add_argument('--score', default='')
    p.add_argument('--parts', default=''); p.add_argument('--measures', default='')
    p.add_argument('--risk-only', action='store_true'); p.add_argument('--out', default='review')
    p = sp.add_parser('notes'); p.add_argument('job'); p.add_argument('--notes', default='notes_auto.json')
    p.add_argument('--sids', default=''); p.add_argument('--out', default='review_cv')
    p = sp.add_parser('zoom'); p.add_argument('job'); p.add_argument('page', type=int)
    for k in ('x0', 'y0', 'x1', 'y1'):
        p.add_argument(k, type=int)
    p.add_argument('out'); p.add_argument('--rect', action='store_true'); p.add_argument('--scale', type=int, default=3)
    a = ap.parse_args()
    if a.cmd == 'score':
        if not a.score:
            a.score = wpath(load_job(a.job), 'score.json')
        cmd_score(a)
    elif a.cmd == 'notes':
        cmd_notes(a)
    else:
        cmd_zoom(a)


if __name__ == '__main__':
    main()
