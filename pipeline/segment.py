#!/usr/bin/env python3
"""Find where each piece or movement of a PDF starts and ends, from the page layout alone.

usage: segment.py SCAN_JOB.json [--lang eng] [--out pieces.json]
needs: work/staves.json and work/page_info.json of a job that covers EVERY page (render.py and staves.py, 150 dpi is enough)
writes: work/pieces.json  {pieces: [{index, first, last, title, slug, cues}], pages: {page: features}, notes: [...]}

Engraving conventions used (no knowledge of any particular score):
  music page   at least two staves that span most of the page width. Covers, prefaces and text pages are not music.
  piece start  the first system of a piece leaves room above it for title, author and tempo line, and is indented
               to make room for the full staff names. Both are measured against the document's own usual page:
                 gap     the top staff sits at least GAP staff spaces lower than on the median music page
                 indent  the top system starts at least INDENT staff spaces further right than the median system
               A music page starts a piece when it is the first music page, when it follows a page without
               music, when both cues hold, or when one cue holds and a line of large text stands above the staff.
  piece end    the page before the next start, or before the next page without music.
A piece that begins in the middle of a page is not found (reported limit); such a page stays in the earlier piece.
The title is the largest line of text above the first staff (tesseract); it only names the output folder.
"""
import argparse, csv, io, json, os, re, statistics, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'skill', 'scripts'))

GAP, INDENT = 8.0, 3.0          # staff spaces
MIN_WIDTH = 0.5                 # a music staff covers at least this share of the page width
BIG_TEXT = 1.4                  # title letters are at least this many staff spaces high


def features(staves, info):
    """per page: music?, top of the first staff and left edge of the first system, both in staff spaces"""
    out = {}
    for p in sorted((k for k in info if k.isdigit()), key=int):
        st = staves.get(p, [])
        W = info[p]['img_w']
        wide = [s for s in st if (s['x1'] - s['x0']) >= MIN_WIDTH * W]
        if len(wide) < 2:
            out[int(p)] = dict(music=False, staves=len(st))
            continue
        sp = statistics.median(s['spacing'] for s in wide)
        top = min(wide, key=lambda s: s['lines'][0])
        out[int(p)] = dict(music=True, staves=len(wide), spacing=sp, top=top['lines'][0] / sp, x0=top['x0'] / sp,
                           top_px=top['lines'][0])
    return out


def line_above(image_path, y_limit, spacing):
    """is there a line as long as a staff above y_limit? Then the room over the top staff is not room for a title:
    a one-line percussion staff (drum, claps) stands there with its name."""
    import cv2
    img = cv2.imread(image_path, 0)
    if img is None or y_limit < 3 * spacing:
        return False
    ink = (img[:int(y_limit - spacing)] < 140).astype('uint8')
    long = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (int(img.shape[1] * 0.4), 1)))
    return bool(long.any())


def title_above(image_path, y_limit, spacing, lang):
    """(text, letter height in staff spaces) of the largest text line above y_limit, or (None, 0)"""
    import cv2
    img = cv2.imread(image_path, 0)
    if img is None or y_limit < 3 * spacing:
        return None, 0.0
    crop = img[:int(y_limit - spacing)]
    k = 2.0 if spacing < 14 else 1.0
    crop = cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC) if k != 1 else crop
    ok, buf = cv2.imencode('.png', crop)
    try:
        r = subprocess.run(['tesseract', 'stdin', 'stdout', '-l', lang, '--psm', '11', 'tsv'], input=buf.tobytes(),
                           capture_output=True)
    except FileNotFoundError:
        return None, 0.0
    lines = {}
    for row in csv.DictReader(io.StringIO(r.stdout.decode('utf-8', 'replace')), delimiter='\t', quoting=csv.QUOTE_NONE):
        t = (row.get('text') or '').strip()
        try:
            conf = float(row['conf']); h = int(row['height']) / k; x = int(row['left']) / k
        except (ValueError, KeyError, TypeError):
            continue
        if not t or conf < 30 or not re.search(r'[^\W\d_]{2,}', t):
            continue
        lines.setdefault((row['block_num'], row['par_num'], row['line_num']), []).append(
            (x, t, h, conf, x + int(row['width']) / k))
    cands = []
    for ws in lines.values():
        h = statistics.median(w[2] for w in ws) / spacing
        mid = (min(w[0] for w in ws) + max(w[4] for w in ws)) / 2
        cands.append((h, abs(mid - img.shape[1] / 2), statistics.mean(w[3] for w in ws), ' '.join(w[1] for w in sorted(ws))))
    if not cands:
        return None, 0.0
    size = max(c[0] for c in cands)
    # a title is centred; a tempo line of similar size is not. Text read with low confidence (another script,
    # ornamental type) still counts as a cue but is not used as a name.
    h, off, conf, text = min((c for c in cands if c[0] >= 0.8 * size), key=lambda c: c[1])
    return (text if conf >= 60 else ''), size


def slug(title, index):
    s = re.sub(r'[^a-z0-9]+', '-', (title or '').lower()).strip('-')
    s = re.sub(r'^\d+-', '', s)[:40].strip('-')
    return f'{index:02d}-{s}' if len(s) >= 3 else f'{index:02d}-piece'


def segment(feat, titles):
    """titles: page -> (text, size). Returns (pieces, notes)."""
    music = [p for p in sorted(feat) if feat[p]['music']]
    if not music:
        return [], ['no page with music found']
    med_top = statistics.median(feat[p]['top'] for p in music)
    med_x0 = statistics.median(feat[p]['x0'] for p in music)
    starts, notes = [], []
    for p in music:
        f = feat[p]
        gap = f['top'] - med_top >= GAP
        indent = f['x0'] - med_x0 >= INDENT
        text, size = titles.get(p, (None, 0.0))
        big = text is not None and size >= BIG_TEXT
        first = p == music[0] or not feat.get(p - 1, dict(music=False))['music']
        cues = [c for c, on in (('first music page', first), ('room above the first staff', gap),
                                ('indented first system', indent), ('large text above', big)) if on]
        f['cues'] = cues
        if first or (gap and indent) or ((gap or indent) and big):
            starts.append(p)
        elif gap or indent:
            notes.append(f'page {p}: one start cue only ({cues[0]}); kept in the running piece')
    pieces = []
    for i, p in enumerate(starts):
        last = p
        while last + 1 in feat and feat[last + 1]['music'] and (i + 1 == len(starts) or last + 1 < starts[i + 1]):
            last += 1
        text = titles.get(p, (None, 0.0))[0]
        pieces.append(dict(index=i + 1, first=p, last=last, title=text, slug=slug(text, i + 1), cues=feat[p]['cues']))
    return pieces, notes


def run(job_path, lang='eng'):
    from common import load_job, wpath
    job = load_job(job_path); work = wpath(job)
    staves = json.load(open(os.path.join(work, 'staves.json')))
    info = json.load(open(os.path.join(work, 'page_info.json')))
    feat = features(staves, info)
    music = [p for p in feat if feat[p]['music']]
    titles = {}
    if music:
        med_top = statistics.median(feat[p]['top'] for p in music)
        med_x0 = statistics.median(feat[p]['x0'] for p in music)
        for p in music:                      # only pages with at least one layout cue are worth an OCR call
            f = feat[p]
            if f['top'] - med_top >= GAP or f['x0'] - med_x0 >= INDENT or p == min(music) or not feat.get(p - 1, {}).get('music'):
                rect = os.path.join(work, 'rect', f'p-{p:03d}.png')
                img = rect if os.path.exists(rect) else os.path.join(work, 'pages', f'p-{p:03d}.png')
                if p != min(music) and line_above(img, f['top_px'], f['spacing']):
                    f['top'] = med_top                 # staves all the way up: no start of a piece by the room above
                    continue
                titles[p] = title_above(img, f['top_px'], f['spacing'], lang)
    pieces, notes = segment(feat, titles)
    res = dict(pieces=pieces, notes=notes, pages={str(p): feat[p] for p in sorted(feat)})
    return res, work


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--lang', default='eng'); ap.add_argument('--out')
    a = ap.parse_args()
    res, work = run(a.job, a.lang)
    out = a.out or os.path.join(work, 'pieces.json')
    json.dump(res, open(out, 'w'), ensure_ascii=False, indent=1)
    for pc in res['pieces']:
        print(f'piece {pc["index"]}: pages {pc["first"]}-{pc["last"]}  {pc["title"] or "(no title read)"}  [{"; ".join(pc["cues"])}]')
    for n in res['notes']:
        print('note:', n)


if __name__ == '__main__':
    main()
