"""Find five-line staves (robust to photos: tilt, curvature, grey lines), straighten the page, draw overview sheets.

usage: staves.py job.json [--pages 3-12] [--no-rectify] [--no-overview]
writes: work/staves.json   {page: [{lines:[y0..y4], x0, x1, spacing}]}   (coordinates of the RECTIFIED image)
        work/rect/p-NNN.png  straightened page (only when the staff lines are measurably bent/tilted)
        work/rect/p-NNN.npz  mesh: grid xs, target ys T, source ys Y  -> exact, invertible y-mapping per column
        work/overview/ov-NNN.png (4 pages per sheet, staff indices left and right)
Method: adaptive binarization -> horizontal-line mask -> 5-line groups in vertical strips -> strips linked into
staves (tolerates tilt/curvature and missing strips) -> per-column monotone y-mapping that makes every
detected staff line straight. x is never changed, so stems stay vertical within the tilt angle (< 2 deg).
Every coordinate later drawn on the PDF goes rect -> original via the mesh (common.rect_to_orig).
"""
import argparse, json, os, sys
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(__file__))
from common import load_job, wpath, binarize, find_font, parse_pages, write_json_atomic, die


def run_lengths(b, axis_cols=60):
    """typical line thickness and staff spacing from vertical run lengths of sampled columns"""
    H, W = b.shape
    blk, wht = np.zeros(64, int), np.zeros(256, int)
    for x in np.linspace(W * 0.1, W * 0.9, axis_cols).astype(int):
        col = b[:, x].astype(np.int8)
        d = np.diff(np.concatenate([[0], col, [0]]))
        st, en = np.where(d == 1)[0], np.where(d == -1)[0]
        for s0, e0 in zip(st, en):
            if e0 - s0 < 64:
                blk[e0 - s0] += 1
        for s0, e0 in zip(en[:-1], st[1:]):
            if e0 - s0 < 256:
                wht[e0 - s0] += 1
    lt = int(np.argmax(blk[1:]) + 1)
    sp = int(np.argmax(wht[3:]) + 3)
    return lt, sp + lt


def line_mask(b, d):
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, int(2.2 * d)), 1))
    return cv2.morphologyEx(b.astype(np.uint8), cv2.MORPH_OPEN, k) > 0


# A page is straightened when a staff line rises or falls by more than this many staff spaces across the page
# (half a space is one step of the scale). Measured on scores 001-121 (588 straightened pages, Audiveris's reading
# of the straightened page against its reading of the page as it is, each fused with homr's): under half a space
# the two agree with homr equally often (1,269 bars of 1,699 each) and the straightened one is the better of the
# two in 32 bars, the other in 38; from one space up the straightened one is the better in three times as many.
# Straightening costs a second reading of the page and a second search for the staves, on a softer image.
BEND = 0.5


def strip_width(d):
    return int(max(60, 7 * d))


def thin(d):
    """staff lines are at most this thick; beams (~0.5 space) are thicker"""
    return max(3, 0.32 * d)


def strip_runs(hm, sw):
    """the rows with a line in each of the half-overlapping strips of the page: (x_center, ink share of each row, [runs
    of neighbouring rows])"""
    for x0 in range(0, hm.shape[1] - sw // 2, sw // 2):
        prof = hm[:, x0:x0 + sw].mean(axis=1)
        runs = []
        for r in np.where(prof > 0.45)[0]:
            if runs and r - runs[-1][-1] <= 1:
                runs[-1].append(r)
            else:
                runs.append([r])
        yield x0 + sw / 2, prof, runs


def thin_lines(gray):
    """every thin horizontal line of a page, of a five-line staff or not -> ([(x_center, [y of each line])] for the
    strips, the page's staff spacing, the width of a strip)"""
    b = binarize(gray); _, d = run_lengths(b); sw = strip_width(d)
    return [(x, [float(np.average(r, weights=prof[r])) for r in runs if len(r) <= thin(d)])
            for x, prof, runs in strip_runs(line_mask(b, d), sw)], d, sw


def strip_groups(hm, d, sw, lt=0):
    """5-line groups per vertical strip: list of (x_center, [y0..y4]); lt: the thickness of the page's lines, given
    only for the first look at the page (the looks for small and for pale staves have their own allowances)"""
    out = []
    for x, prof, runs in strip_runs(hm, sw):
        heavy = max(thin(d), min(lt + 1, 0.45 * d))

        def groups(cap):
            cents = [float(np.average(cur, weights=prof[cur])) for cur in runs if len(cur) <= cap]
            found, i = [], 0
            while i <= len(cents) - 5:
                g = cents[i:i + 5]
                gaps = np.diff(g)
                if gaps.min() > 0.7 * d and gaps.max() < 1.35 * d and gaps.max() - gaps.min() < 0.3 * d:
                    found.append(g)
                    i += 5
                else:
                    i += 1
            return found
        here = groups(thin(d))
        if heavy > thin(d):
            # A line may show one row thicker than the page's lines are (a slight tilt inside the strip, the blur of
            # the straightened image): where the lines are heavy for their spacing that row decided whether the
            # staff was found. Such lines count only where the thin ones give no staff at that height, and never
            # one as thick as a beam.
            here += [g for g in groups(heavy) if all(g[4] < o[0] or g[0] > o[4] for o in here)]
        out += [(x, g) for g in sorted(here)]
    return out


def link(groups, d, sw):
    """chain strip groups into staves by nearest predicted continuation"""
    by_x = {}
    for x, g in groups:
        by_x.setdefault(x, []).append(g)
    xs = sorted(by_x)
    chains = []
    for x in xs:
        for g in by_x[x]:
            best = None
            for c in chains:
                lx, lg = c[-1]
                if x - lx > 4 * sw or x <= lx:
                    continue
                slope = 0.0
                if len(c) >= 2:
                    px, pg = c[-2]
                    slope = (lg[0] - pg[0]) / (lx - px)
                    slope = max(-0.06, min(0.06, slope))
                pred = lg[0] + slope * (x - lx)
                err = abs(g[0] - pred)
                # from one strip to the next a staff line cannot move by half a space: that is its neighbour
                if err < (0.5 if x - lx <= sw else 0.8) * d and (best is None or err < best[0]):
                    best = (err, c)
            if best:
                best[1].append((x, g))
            else:
                chains.append([(x, g)])
    return [c for c in chains if len(c) >= 3]


def staff_extent(b, c, d):
    """left/right ends of a staff: walk along the predicted lines while >= 4 of 5 lines have ink"""
    xs = np.array([x for x, _ in c]); Y = np.array([g for _, g in c])
    H, W = b.shape

    def ys_at(x):
        return [float(np.interp(x, xs, Y[:, k])) for k in range(5)]

    def ink(x):
        n = 0
        for y in ys_at(x):
            y = int(round(y))
            if 1 < y < H - 2 and b[y - 2:y + 3, int(x)].any():
                n += 1
        return n >= 4
    left, gap = xs.min(), 0
    x = xs.min()
    while x > 1:
        x -= 1
        if ink(x):
            left, gap = x, 0
        else:
            gap += 1
            if gap > 2.0 * d:
                break
    right, gap = xs.max(), 0
    x = xs.max()
    while x < W - 2:
        x += 1
        if ink(x):
            right, gap = x, 0
        else:
            gap += 1
            if gap > 2.0 * d:
                break
    return int(left), int(right)


SMALL = 0.72        # a small staff's spacing as a share of the page's, for the second look
# a faint staff line: FAINT grey levels darker than the paper above and below it at FAINT_SHARE percent of its points
FAINT, FAINT_SHARE = 10, 70


def faint_lines(gray, d):
    """Staff lines too pale for the binarisation (a weak scan or print). Along a stretch of a line most points are
    darker than the paper just above and below it, however little; along a row that crosses notes, stems or letters
    only some are. So each row of a stretch is given the grey that most of its points are darker than."""
    H, W = gray.shape
    w = max(30, int(6 * d))
    cols = list(range(0, max(1, W - w // 2), w // 2))
    along = np.stack([np.percentile(gray[:, x:x + w], FAINT_SHARE, axis=1) for x in cols], axis=1).astype(np.uint8)
    r = max(2, int(round(0.35 * d)))
    paper = cv2.dilate(along, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 2 * r + 1)))
    m = (paper.astype(np.int16) - along) >= FAINT
    return cv2.resize(m.astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST) > 0


def same_lines(s, o, d):
    """do two staff candidates that share a stretch of the page run along the same five lines there (and not one
    of them a line higher or lower: four lines of the staff and a ledger line, a line of a neighbouring staff)?"""
    long, short = (s, o) if len(s['xs']) >= len(o['xs']) else (o, s)
    near = [abs(y[0] - long['Y'][int(np.argmin([abs(x - z) for z in long['xs']]))][0])
            for x, y in zip(short['xs'], short['Y']) if long['xs'][0] <= x <= long['xs'][-1]]
    return bool(near) and np.median(near) < 0.5 * d


def detect(gray):
    b = binarize(gray)
    lt, d = run_lengths(b)
    hm = line_mask(b, d)
    sw = strip_width(d)
    groups = strip_groups(hm, d, sw, lt)
    chains = link(groups, d, sw)
    # a second look for staves printed smaller than the page's own (a rehearsal piano under the choir, an ossia):
    # their lines stand too close for the spacing measured on the whole page
    small = link(strip_groups(hm, SMALL * d, sw), SMALL * d, sw)
    # and one for staves whose lines are too pale to be binarised
    faint = link(strip_groups(hm | faint_lines(gray, d), d, sw), d, sw)
    staves = []
    for c, dd, pale in [(c, d, False) for c in chains] + [(c, SMALL * d, False) for c in small] + [(c, d, True) for c in faint]:
        x0, x1 = staff_extent(b, c, dd)
        if pale:        # its extent is that of its own lines: the binarised image does not have them
            x0, x1 = min(x0, c[0][0]), max(x1, c[-1][0])
        if x1 - x0 < 12 * d:
            continue
        staves.append(dict(xs=[x for x, _ in c], Y=[g for _, g in c], x0=x0, x1=x1, pale=pale))
    staves.sort(key=lambda s: np.mean([g[0] for g in s['Y']]))
    # drop duplicates (two chains for one staff)
    # two staves cannot overlap vertically: keep the longer chain (a false group is usually beams/text)
    out = []
    for s in staves:
        clash = [o for o in out if abs(np.mean([g[0] for g in s['Y']]) - np.mean([g[0] for g in o['Y']])) < 4.6 * d]
        if clash:
            o = clash[0]
            left, right = (s, o) if s['xs'][-1] < o['xs'][0] else (o, s)
            if (min(s['xs'][-1], o['xs'][-1]) < max(s['xs'][0], o['xs'][0])
                    and abs(right['Y'][0][0] - left['Y'][-1][0]) <= 0.5 * d + 0.06 * (right['xs'][0] - left['xs'][-1])):
                # side by side at one height: the two parts of one staff (a page that curves away from the camera
                # carries the far part off the line of the near one), if the lines of the one can run on into the
                # other's: no further off than a line leans, or it is a part of another candidate at this height
                both = sorted(list(zip(s['xs'], s['Y'])) + list(zip(o['xs'], o['Y'])))
                out[out.index(o)] = dict(xs=[x for x, _ in both], Y=[y for _, y in both], pale=s['pale'] and o['pale'],
                                         x0=min(s['x0'], o['x0']), x1=max(s['x1'], o['x1']))
            elif s['pale'] != o['pale'] and same_lines(s, o, d):
                # The same staff as its dark and as its pale lines show it (the same five lines: a candidate a line
                # off is another reading of the place, and the longer of the two stands, below). The dark lines
                # stand; where the pale ones reach well beyond them (the staff fades on that side), the staff
                # reaches as far.
                dark, pale = (o, s) if s['pale'] else (s, o)
                more = [(x, y) for x, y in zip(pale['xs'], pale['Y'])
                        if (x < dark['xs'][0] and pale['x0'] < dark['x0'] - 2 * sw) or (x > dark['xs'][-1] and pale['x1'] > dark['x1'] + 2 * sw)]
                both = sorted(list(zip(dark['xs'], dark['Y'])) + more)
                out[out.index(o)] = dict(xs=[x for x, _ in both], Y=[y for _, y in both], pale=False,
                                         x0=pale['x0'] if pale['x0'] < dark['x0'] - 2 * sw else dark['x0'],
                                         x1=pale['x1'] if pale['x1'] > dark['x1'] + 2 * sw else dark['x1'])
            else:
                # which stands if they are not the same lines: the one seen in more strips (how far a candidate
                # reaches is measured along the lines printed there, whichever candidate they belong to)
                size = lambda t: (len(t['xs']), t['x1'] - t['x0'])
                long, short = (s, o) if size(s) > size(o) else (o, s)
                near = [abs(y[0] - long['Y'][int(np.argmin([abs(x - z) for z in long['xs']]))][0])
                        for x, y in zip(short['xs'], short['Y']) if long['xs'][0] <= x <= long['xs'][-1]]
                if near and np.median(near) < 0.5 * d:
                    # the same lines found twice, one reaching further than the other: one staff, as far as both reach
                    both = sorted(list(zip(long['xs'], long['Y'])) + [(x, y) for x, y in zip(short['xs'], short['Y'])
                                                                    if x < long['xs'][0] or x > long['xs'][-1]])
                    long = dict(xs=[x for x, _ in both], Y=[y for _, y in both], pale=long['pale'],
                                x0=min(s['x0'], o['x0']), x1=max(s['x1'], o['x1']))
                out[out.index(o)] = long
            continue
        out.append(s)
    for s in out:
        del s['pale']
    return out, lt, d, b


def mesh(staves, W, H, step=8):
    """grid xs, target ys T (one per staff line), source ys Y[line, grid] - monotone in every column"""
    gx = np.arange(0, W + step, step, dtype=float)
    cx = W / 2
    lines_T, lines_Y = [], []
    for s in staves:
        xs = np.array(s['xs']); Y = np.array(s['Y'])
        for k in range(5):
            yk = np.interp(gx, xs, Y[:, k])
            lines_T.append(float(np.interp(cx, xs, Y[:, k])))
            lines_Y.append(yk)
    T = np.array(lines_T); Yg = np.array(lines_Y)
    o = np.argsort(T)
    T, Yg = T[o], Yg[o]
    keep = [0]
    for i in range(1, len(T)):                      # monotone in every column, else drop that line
        if np.all(Yg[i] > Yg[keep[-1]] + 0.5) and T[i] > T[keep[-1]] + 0.5:
            keep.append(i)
    return gx, T[keep], Yg[keep]


def rect_maps(gx, T, Yg, W, H):
    """map_y[y', x] = source y for every output pixel (x unchanged)"""
    yy = np.arange(H, dtype=np.float32)
    cols = np.empty((len(gx), H), np.float32)
    for j in range(len(gx)):
        Ys = Yg[:, j]
        src = np.interp(yy, T, Ys)
        lo, hi = yy < T[0], yy > T[-1]
        src[lo] = yy[lo] - T[0] + Ys[0]
        src[hi] = yy[hi] - T[-1] + Ys[-1]
        cols[j] = src
    xs = np.arange(W, dtype=np.float32)
    # linear interpolation between grid columns
    j = np.clip((xs / (gx[1] - gx[0])).astype(int), 0, len(gx) - 2)
    t = (xs - gx[j]) / (gx[1] - gx[0])
    map_y = (cols[j] * (1 - t)[:, None] + cols[j + 1] * t[:, None]).T.astype(np.float32)
    map_x = np.tile(xs, (H, 1)).astype(np.float32)
    return map_x, map_y


def straight_staves(gray, d_hint=None):
    """staff detection on an already straight image: lines constant in y"""
    st, lt, d, b = detect(gray)
    out = []
    for s in st:
        Y = np.array(s['Y'])
        lines = [float(np.median(Y[:, k])) for k in range(5)]
        out.append(dict(lines=lines, x0=s['x0'], x1=s['x1'], spacing=float(np.mean(np.diff(lines)))))
    return out, lt, d


def overview(job, pages, st):
    path = find_font(['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'])
    if not path:
        die('staves.py: no font for the overview sheets (fontconfig\'s fc-match found none, nor DejaVu Sans): '
            'install fontconfig or a DejaVu font, or run with --no-overview')
    font = ImageFont.truetype(path, 40)
    os.makedirs(wpath(job, 'overview'), exist_ok=True)
    thumbs = []
    from common import page_image_path
    for p in pages:
        im = Image.open(page_image_path(job, p)).convert('RGB')
        dr = ImageDraw.Draw(im)
        for i, s in enumerate(st[str(p)]):
            y0, y4 = s['lines'][0], s['lines'][4]
            dr.rectangle([s['x0'], y0, s['x1'], y4], outline=(255, 0, 0), width=4)
            dr.text((5, y0 - 10), str(i), fill=(255, 0, 0), font=font)
            dr.text((s['x1'] + 10, y0 - 10), str(i), fill=(255, 0, 0), font=font)
        dr.text((im.width // 2 - 80, 40), f'PDF p{p}', fill=(0, 0, 255), font=font)
        w = 827
        thumbs.append(im.resize((w, int(im.height * w / im.width))))
    for k in range(0, len(thumbs), 4):
        group = thumbs[k:k + 4]
        H = max(t.height for t in group)
        sheet = Image.new('RGB', (827 * 2, H * 2), 'white')
        for j, t in enumerate(group):
            sheet.paste(t, ((j % 2) * 827, (j // 2) * H))
        sheet.save(wpath(job, f'overview/ov-{k // 4:03d}.png'))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--pages', default='')
    ap.add_argument('--no-rectify', action='store_true'); ap.add_argument('--no-overview', action='store_true')
    a = ap.parse_args()
    job = load_job(a.job)
    info = json.load(open(wpath(job, 'page_info.json')))
    pages = parse_pages(a.pages or job.get('pages', ''), info['_pdf']['pages'])
    path = wpath(job, 'staves.json')
    st = json.load(open(path)) if os.path.exists(path) else {}
    os.makedirs(wpath(job, 'rect'), exist_ok=True)
    for p in pages:
        src = os.path.join(wpath(job, 'pages'), f'p-{p:03d}.png')
        gray = np.array(Image.open(src).convert('L'))
        H, W = gray.shape
        staves, lt, d, b = detect(gray)
        rp, mp = wpath(job, 'rect', f'p-{p:03d}.png'), wpath(job, 'rect', f'p-{p:03d}.npz')
        bend = 0.0
        for s in staves:
            Y = np.array(s['Y'])[:, 0]
            bend = max(bend, float(Y.max() - Y.min()))
        if staves and bend > BEND * d and not a.no_rectify:
            gx, T, Yg = mesh(staves, W, H)
            mx, my = rect_maps(gx, T, Yg, W, H)
            rect = cv2.remap(gray, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            Image.fromarray(rect).save(rp)
            np.savez_compressed(mp, gx=gx, T=T, Y=Yg)
            final, lt2, d2 = straight_staves(rect)
        else:
            for f in (rp, mp):
                if os.path.exists(f):
                    os.remove(f)
            final, lt2, d2 = straight_staves(gray)
        st[str(p)] = final
        print(f'page {p}: {len(final)} staves (spacing {d:.1f}px, line {lt}px, max bend {bend:.0f}px'
              f'{", rectified" if os.path.exists(mp) else ""}) tops {[round(s["lines"][0]) for s in final]}')
    write_json_atomic(path, st, indent=1)
    if not a.no_overview:
        overview(job, pages, st)
        print('overview sheets in', wpath(job, 'overview'))


if __name__ == '__main__':
    main()
