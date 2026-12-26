"""What the page image itself shows, asked where the engines do not tell or do not agree: which staves stand in
one system, where the bar lines are, whether a notehead is a cross, whether a dot follows it, whether a bar holds
only the sign 'repeat the bar before', whether a curve arrives at a note from the page before.

Nothing here knows of the engines' readings: every function takes the image and a place on it."""

THR = 0.95
SLANT = 0.04       # how far the bar lines of a system may lean (run over rise): a page scanned askew
SLANT_STEP = 0.15  # staff spacing: the slants tried move the bottom staff this much one from the next
GROWN = 0.08       # share of a staff's rows where ink grows out of a column's side: a stem's head or flag
GROWN_REACH = 0.4  # staff spacing the ink must run on from the column's edge, with no gap
COLUMN = 0.8       # height of the staff a column covers to count as the column's width
LINE_ROWS = 0.2    # staff spacing either side of a staff line's middle that is the line (left out where ink grows)


JOIN = 0.9          # share of the gap between two staves that the line down the left edge must cover
LEAN = 0.06         # how far that line may lean (rise over run): a photographed page is straightened in y only


def group_systems(img, staves):
    """indices of staves per system: neighbours are joined when ink runs down the left edge between them.
    The line is thin: it is looked for in the page binarised against its surroundings (on a photograph it is
    grey and a single threshold for the page loses it), and along any lean up to LEAN."""
    import cv2, numpy as np
    _, binimg = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    blk = max(15, (img.shape[1] // 60) | 1)
    local = (cv2.adaptiveThreshold(img, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, blk, 12) > 0) & (img < 215)
    systems, cur = [], [0] if staves else []
    for j in range(len(staves) - 1):
        a, b = staves[j], staves[j + 1]
        sp = a['spacing']
        y0, y1 = int(a['lines'][4] + sp), int(b['lines'][0] - sp)
        joined = False
        if y1 > y0:
            # a vertical line that runs through the whole gap, at or left of where the two staves begin
            xa = max(0, int(min(s['x0'] for s in staves) - 3 * sp)); xb = int(max(a['x0'], b['x0']) + 3 * sp)
            win = local[y0:y1, xa:xb].astype('uint8')
            if win.size:
                k = max(3, int(sp / 4))
                wide = cv2.dilate(win, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1)))
                h = wide.shape[0]
                for drift in range(-int(LEAN * h), int(LEAN * h) + 1, k):       # the line's shift over the gap
                    lean = cv2.warpAffine(wide, np.float32([[1, drift / h, 0], [0, 1, 0]]), (wide.shape[1], h), flags=cv2.INTER_NEAREST)
                    if float(lean.mean(axis=0).max()) > JOIN:
                        joined = True; break
        if joined:
            cur.append(j + 1)
        else:
            systems.append(cur); cur = [j + 1]
    if cur:
        systems.append(cur)
    return systems, binimg


STARTS = 14         # staff spacing left of where a staff is said to begin from which its lines are looked for (a page cut at the left: they begin elsewhere)
EDGE = 0.9          # share of a staff's height the line at its left end must cover


def left_line(binimg, st):
    """how much of the height of a staff the line at its left end covers (0 to 1), along any lean up to LEAN; None where the beginning of
    its five lines was not found. binimg: binarised against the surroundings, as in group_systems"""
    import cv2, numpy as np
    sp = st['spacing']; ys = np.linspace(st['top'], st['bottom'], 5); n = int(2 * sp); r = max(1, int(0.15 * sp))
    x0, x1 = max(0, int(st['x0'] - STARTS * sp)), min(binimg.shape[1], int(st['x0'] + 10 * sp))
    lines = np.stack([binimg[max(0, int(y) - r):int(y) + r + 1, x0:x1].any(axis=0) for y in ys]).sum(axis=0) >= 4
    run = np.convolve(lines, np.ones(n), 'valid') if len(lines) >= n else np.zeros(0)
    begins = np.flatnonzero((run >= 0.9 * n) & lines[:len(run)])
    if not len(begins):
        return None
    x = x0 + int(begins[0]); w = binimg[int(ys[0]):int(ys[4]) + 1, max(0, int(x - 0.6 * sp)):int(x + 0.6 * sp) + 1].astype('uint8')
    w = cv2.dilate(w, np.ones((1, max(3, int(sp / 4))), 'uint8')); h = w.shape[0]; most = int(LEAN * h) + 1
    return max(float(cv2.warpAffine(w, np.float32([[1, d / h, 0], [0, 1, 0]]), (w.shape[1], h), flags=cv2.INTER_NEAREST).mean(axis=0).max()) for d in range(-most, most + 1))


SWING = 0.2         # staff spacing: how far the tip of a brace stands left of its two arms


def braces(binimg, staves):
    """k for each pair of staves k and k + 1 with a brace at their left. Looked for in the gap between the two, where no clef and no staff
    line stands: one stroke from top to bottom whose tip, about half-way, stands left of what is above it and of what is below it. A bracket
    and the line of the system are straight"""
    import cv2, numpy as np
    out = []
    for k, (a, b) in enumerate(zip(staves, staves[1:])):
        sp = a['spacing']; x0 = min(a['x0'], b['x0'])
        w = binimg[int(a['bottom'] + 0.2 * sp):int(b['top'] - 0.2 * sp), int(max(0, x0 - 3.5 * sp)):int(x0 + 3 * sp)].astype('uint8')
        if w.shape[0] < 15 or w.shape[1] < 3:
            continue
        w = cv2.morphologyEx(w, cv2.MORPH_CLOSE, np.ones((max(3, int(sp / 3) | 1), 1), 'uint8'))       # a stroke broken by the scan
        n, blob, box, _ = cv2.connectedComponentsWithStats(w, connectivity=8)
        for i in range(1, n):
            _, y, wide, h, _ = box[i]
            if y > 0.5 * sp or y + h < w.shape[0] - 0.5 * sp or not 0.3 * sp <= wide <= 2.5 * sp:
                continue
            middle = [np.flatnonzero(r).mean() if r.any() else np.nan for r in blob[y:y + h] == i]
            part = [np.nanmedian(middle[j * h // 15:(j + 1) * h // 15]) for j in range(15)]
            tip = int(np.nanargmin(part))
            if 5 <= tip <= 9 and min(max(part[:tip]), max(part[tip + 1:])) - part[tip] >= SWING * sp:
                out.append(k)
                break
    return out


EIGHT = (2.3, 3.25)     # how far under the bottom line the ink of a treble clef with an 8 ends, in staff spaces


def eight_under_clef(gray, st):
    """whether an 8 hangs under the clef of this staff: the ink under the clef (lines that run on down the page
    left aside) ends between EIGHT[0] and EIGHT[1] staff spaces under the bottom line; a plain treble clef ends
    above that, words under the staff run on below it. -> True, False, None (no image there)"""
    sp, x0, b = st['spacing'], int(st['x0']), st['lines'][4]
    win = gray[int(b + 0.5 * sp):int(b + 4.5 * sp), max(0, int(x0 + 0.7 * sp)):int(x0 + 3.2 * sp)] < 140
    if win.size == 0:
        return None
    rows = win[:, win.mean(axis=0) < 0.9].any(axis=1)
    depth = gap = 0
    for i, ink in enumerate(rows):
        if ink:
            depth, gap = i, 0
        else:
            gap += 1
            if gap > 0.3 * sp:
                break
    return EIGHT[0] <= 0.5 + depth / sp <= EIGHT[1]


def image_barlines(binimg, sts, said=None):
    """x of the bar lines of one system, from the image: a bar line crosses every staff from its top line to its
    bottom line at the same x (a stem does that on one staff at most). -> extents [(xa, xb)] of the bars. Where the
    bar lines lean as far as is looked for (SLANT), a note goes into said (a list): they may lean further."""
    import numpy as np
    x0 = int(min(s['x0'] for s in sts)); x1 = int(max(s['x1'] for s in sts))
    sp = sts[0]['spacing']
    k = max(1, int(sp * 0.3))
    need = max(2, 0.7 * len(sts)) if len(sts) > 1 else 1
    cols, mids = [], []
    for s in sts:
        top, bot = int(round(s['lines'][0])), int(round(s['lines'][4]))
        cols.append((binimg[top:bot + 1, x0:x1 + 1] == 0).mean(axis=0) >= THR)
        mids.append((top + bot) / 2)
    ym = (mids[0] + mids[-1]) / 2

    def voted(slope, least=need):
        # each staff's columns moved by where a line of this slant crosses it, against the middle of the system
        votes = np.zeros(x1 - x0 + 1)
        for col, y in zip(cols, mids):
            d = int(round(slope * (y - ym)))
            moved = np.zeros_like(col)
            if d >= 0:
                moved[:len(col) - d] = col[d:]
            else:
                moved[-d:] = col[:d]
            votes += np.convolve(moved, np.ones(2 * k + 1), 'same') > 0
        return votes >= least
    # A page scanned askew leans the bar lines of a system further from the top staff to the bottom one than the
    # window k allows. The slants tried are those that move the top and bottom staves further than k; the one taken
    # is the one under which the most columns are a bar line, and where slants either side of upright do equally
    # well, none is. A line found under it is added to the upright ones only where it crosses every staff: the
    # slant is one more thing chosen, so a line it alone shows needs more staves.
    hit = voted(0); slope = 0
    tall = mids[-1] - mids[0]
    if tall > 0:
        step = SLANT_STEP * sp / tall
        tried = [sl for n in range(1, int(SLANT / step) + 1) for sl in (n * step, -n * step) if abs(sl) * tall / 2 > k]
        score = {sl: int(voted(sl).sum()) for sl in tried}
        if score and max(score.values()) > int(hit.sum()):
            tops = [sl for sl in tried if score[sl] == max(score.values())]
            tops = [sl for sl in tops if abs(sl) == min(abs(t) for t in tops)]
            if len(tops) == 1:
                hit = hit | voted(tops[0], len(sts)); slope = tops[0]
                if abs(tops[0]) == max(abs(sl) for sl in tried) and said is not None:
                    said.append(f'bar lines lean {abs(tops[0]):.3f}, as far as the image is looked at ({SLANT}): '
                                'some may lean further and be missed')
    def grown(x):
        """Is the line at x (of the system, under the slant taken) a stem on every staff? A notehead or a flag grows out
        of its stem's side: ink runs on from the column's edge, with no gap, GROWN_REACH or further, on more than GROWN
        of the staff's rows (from a staff spacing above its top line to one below its bottom line, the staff lines left
        out). A clef, a time signature, a note or the dots of a repeat stand apart from a bar line. A line counts as a
        stem only where every staff says so (a bar line a note touches on one staff stays)."""
        H, W = binimg.shape
        for s in sts:
            sp = s['spacing']; top, bot = int(round(s['lines'][0])), int(round(s['lines'][4]))
            c = int(round(x + slope * ((top + bot) / 2 - ym)))
            if c - k < 0 or c + k >= W:
                return False
            cov = (binimg[top:bot + 1, c - k:c + k + 1] == 0).mean(axis=0)
            a = b = c - k + int(np.argmax(cov))
            while a > 0 and (binimg[top:bot + 1, a - 1] == 0).mean() >= COLUMN:
                a -= 1
            while b + 1 < W and (binimg[top:bot + 1, b + 1] == 0).mean() >= COLUMN:
                b += 1
            reach = max(1, int(round(GROWN_REACH * sp)))
            ya, yb = max(0, int(top - sp)), min(H, int(bot + sp) + 1)
            rows = np.ones(yb - ya, bool); d = max(1, int(round(LINE_ROWS * sp)))
            for y in s['lines']:
                rows[max(0, int(round(y)) - d - ya):max(0, int(round(y)) + d + 1 - ya)] = False
            sides = [binimg[ya:yb, lo:hi][rows] == 0 for lo, hi in ((a - reach, a), (b + 1, b + 1 + reach)) if lo >= 0 and hi <= W]
            if max((float(sd.all(axis=1).mean()) for sd in sides if sd.size), default=0.0) <= GROWN:
                return False
        return True

    hit = np.where(hit)[0]
    xs = []
    for x in hit:
        if xs and x - xs[-1][-1] <= 1.2 * sp:
            xs[-1].append(x)
        else:
            xs.append([x])
    bl = [x0 + (g[0] + g[-1]) / 2 for g in xs]
    bl = [x for x in bl if x - x0 > 3 * sp and not grown(x)]
    if not bl:
        return None
    cuts = [x0] + bl
    if x1 - bl[-1] > 3 * sp:
        cuts.append(x1 + 1)
    return list(zip(cuts[:-1], cuts[1:]))


def cross_head(gray, x, y, sp):
    """Is the notehead near (x, y) drawn as a cross (a sound without pitch)? Neither engine tells reliably, the
    image does: with the staff lines and the stem taken away, a cross has ink in each of the four corners of the head's
    box and little in the middle of its sides, a round head the other way round, and a cross encloses no white.
    -> True | False | None (nothing to judge there)"""
    import cv2, numpy as np
    r = int(round(1.6 * sp)); x, y = int(round(x)), int(round(y))
    if y - r < 0 or x - r < 0 or y + r > gray.shape[0] or x + r > gray.shape[1]:
        return None
    raw = (gray[y - r:y + r, x - r:x + r] < 140).astype(np.uint8)
    ink = raw.copy()
    rows = ink.mean(axis=1) > 0.75                       # staff lines: rows inked across the window
    ink[rows | np.roll(rows, 1) | np.roll(rows, -1)] = 0
    runs = np.zeros(ink.shape, int)                      # stems: columns of ink taller than a head
    for i in range(ink.shape[0]):
        runs[i] = (runs[i - 1] + 1) * ink[i] if i else ink[i]
    ink[:, runs.max(axis=0) > 1.6 * sp] = 0
    cx = cy = float(r)
    for _ in range(3):                                   # the engine's place is rough: centre on the ink
        h, w = 0.7 * sp, 0.8 * sp
        win = ink[int(cy - h):int(cy + h) + 1, int(cx - w):int(cx + w) + 1]
        if win.sum() < 0.1 * sp * sp:
            return None
        ys, xs = np.nonzero(win)
        cx, cy = int(cx - w) + xs.mean(), int(cy - h) + ys.mean()
    hw, hh = 0.6 * sp, 0.5 * sp

    def cell(i, j):                                      # share of ink in a cell of the 3 x 3 grid over the head
        a = ink[int(round(cy - hh + i * 2 * hh / 3)):int(round(cy - hh + (i + 1) * 2 * hh / 3)),
                int(round(cx - hw + j * 2 * hw / 3)):int(round(cx - hw + (j + 1) * 2 * hw / 3))]
        return a.mean() if a.size else 0
    corners = [cell(0, 0), cell(0, 2), cell(2, 0), cell(2, 2)]
    sides = max(np.mean([cell(0, 1), cell(2, 1)]), np.mean([cell(1, 0), cell(1, 2)]))
    if np.mean(corners) - sides <= 0.15 or min(corners) <= 0.3:
        return False
    # white shut in by ink (the inside of a hollow head, whole or in the halves a staff line cuts it into)
    n, lab, stats, cen = cv2.connectedComponentsWithStats(1 - raw, connectivity=4)
    for k in range(1, n):
        bx, by, bw, bh, area = stats[k]
        if bx > 0 and by > 0 and bx + bw < raw.shape[1] and by + bh < raw.shape[0] and area >= (0.3 * sp) ** 2 \
                and abs(cen[k][0] - cx) < 0.5 * sp and abs(cen[k][1] - cy) < 0.5 * sp:
            return False
    return True


def dot_seen(gray, x, y, sp):
    """Does a dot stand right of the notehead at (x, y): a small round blob of ink, free of the staff lines?
    -> True | False | None (off the page)"""
    import cv2, numpy as np
    x0, x1, y0, y1 = int(x + 0.6 * sp), int(x + 2.0 * sp), int(y - 0.8 * sp), int(y + 0.8 * sp)
    if y0 < 0 or x1 > gray.shape[1] or y1 > gray.shape[0]:
        return None
    ink = (gray[y0:y1, x0:x1] < 140).astype(np.uint8)
    rows = (gray[y0:y1, max(0, int(x - 3 * sp)):int(x + 3 * sp)] < 140).mean(axis=1) > 0.75
    ink[rows | np.roll(rows, 1) | np.roll(rows, -1)] = 0
    n, lab, stats, cen = cv2.connectedComponentsWithStats(ink, connectivity=8)
    return any(0.15 * sp <= bw <= 0.55 * sp and 0.12 * sp <= bh <= 0.55 * sp and area >= 0.5 * bw * bh and 0 < bx and bx + bw < ink.shape[1]
               for bx, by, bw, bh, area in stats[1:])


SIGN_DOT_OUT, SIGN_DOT_UP = 1, 0.5      # how far from the middle of its stroke a dot of the sign stands at most: widths of the stroke, heights


def repeat_glyph(gray, top, bottom, xa, xb, sp):
    """True when the bar holds nothing but the sign 'repeat the bar before': one slanted stroke with a dot on
    either side, in the middle of the staff"""
    import cv2, numpy as np
    pad = int(0.6 * sp)
    box = gray[int(top - sp):int(bottom + sp) + 1, int(xa + pad):int(xb - pad)]
    if box.size == 0 or box.shape[1] < 3 * sp:
        return False
    ink = (box < 140).astype('uint8')
    # staff lines out: rows that are ink over much of the width, and the row on either side of them
    rows = ink.mean(axis=1) > 0.3
    rows = rows | np.roll(rows, 1) | np.roll(rows, -1)
    thick = max((len(r) for r in ''.join('x' if v else ' ' for v in rows).split()), default=1)
    ink[rows] = 0
    ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((thick + 2, 3), np.uint8))   # what a line cut is joined again
    n, lab, stats, cent = cv2.connectedComponentsWithStats(ink, 8)
    W = ink.shape[1]; edge = max(2 * sp, 0.12 * W)
    comps = [(stats[i], cent[i], i) for i in range(1, n) if stats[i][4] >= (0.15 * sp) ** 2 and stats[i][3] > 0.2 * sp
             and not (stats[i][2] <= 0.4 * sp and stats[i][3] >= 3 * sp)                       # a bar line inside the box
             and not (stats[i][0] + stats[i][2] <= edge or stats[i][0] >= W - edge)]   # what hangs on a bar line, or over it from the next bar
    strokes = [c for c in comps if 1.2 * sp <= c[0][3] <= 3.2 * sp and 0.8 * sp <= c[0][2] <= 3.0 * sp]
    if len(strokes) != 1:
        return False
    s, sc, si = strokes[0]
    if not W / 3 <= sc[0] <= 2 * W / 3:          # the sign stands in the middle of its bar
        return False
    rest = [c for c in comps if c[2] != si]
    dots = [c for c in rest if c[0][2] <= 0.8 * sp and c[0][3] <= 0.8 * sp]
    if len(rest) != len(dots) or not 1 <= len(dots) <= 3:
        return False
    # the stroke rises to the right: most of its ink lies along that diagonal of its box (a dot may have run into it)
    x, y, w, h, area = s
    ys, xs = np.nonzero(lab == si)
    along = np.abs((xs - x) / w + (ys - y) / h - 1) < 0.35
    if area > 0.5 * w * h or along.mean() < 0.65:
        return False
    # a dot of the sign stands beside the stroke: above its left half or below its right half, no further out than the
    # stroke is wide, and within its height (the dot of a held note, of a fermata or of another bar's note does not)
    by = [((c[1][0] - sc[0]) / w, (c[1][1] - sc[1]) / h) for c in dots]
    return any(dx * dy > 0 and abs(dx) <= SIGN_DOT_OUT and abs(dy) <= SIGN_DOT_UP for dx, dy in by)


def repeat_dots(gray, top, bottom, x, sp):
    """The dots of a repeat sign at the line at x: two round dots over each other about the middle of the staff, with
    the bar line close beside them. The dots of a dotted third in the middle of the staff stand the same way: after
    the line they are further from it, its heads being between; before the line its heads stand left of them.
    -> (dots left of the line, dots right of the line)"""
    import cv2, numpy as np
    y0, x0 = max(0, int(top - 1.5 * sp)), max(0, int(x - 9 * sp))
    ink = (gray[y0:int(bottom + 1.5 * sp), x0:int(x + 9 * sp)] < 140).astype(np.uint8)
    if ink.size == 0:
        return False, False
    lines = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, int(2.5 * sp)), np.uint8))          # the staff lines
    k = max(2, int(0.12 * sp))
    blobs = cv2.morphologyEx(cv2.subtract(ink, lines), cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    n, _, stats, cen = cv2.connectedComponentsWithStats(blobs, connectivity=8)
    dots = [cen[i] for i, (_, _, w, h, area) in enumerate(stats) if i and 0.22 * sp <= w <= 0.75 * sp
            and 0.22 * sp <= h <= 0.75 * sp and area >= 0.55 * w * h]
    upright = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((int(3.2 * sp), 1), np.uint8)).any(axis=0)
    left = right = False
    for a in dots:
        for b in dots:
            at, mid = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - ((top + bottom) / 2 - y0)
            if not 0.75 * sp < b[1] - a[1] < 1.25 * sp or abs(a[0] - b[0]) >= 0.2 * sp or abs(mid) >= 0.45 * sp or abs(at + x0 - x) >= 2 * sp:
                continue
            heads = blobs[int(a[1] - 0.3 * sp):int(b[1] + 0.3 * sp), max(0, int(at - sp)):max(0, int(at - 0.45 * sp))].any()
            left |= bool(upright[int(at + 0.3 * sp):int(at + sp)].any() and not heads)
            right |= bool(upright[max(0, int(at - sp)):max(0, int(at - 0.3 * sp))].any())
    return left, right


def tie_arrives(gray, x, y, sp, x_from, onward=False, reach=0):
    """Does a curve arrive at the notehead at (x, y) from the left, with nothing before it on the staff (x_from:
    where the system's first bar begins), and end there? A thin flat arc left of the head, staff lines taken out,
    and none like it leaving the head to the right: a slur that began on the page before runs on over the note
    (onward: the note is known to be tied to the next one, so a curve does leave it; reach: how far a chord
    spans from y, its ties lie above and below it)."""
    import cv2, numpy as np
    xa, xb, y0, y1 = int(max(x_from, x - 6 * sp)), int(x + 3 * sp), int(y - 2 * sp - reach), int(y + 2 * sp + reach)
    if y0 < 0 or y1 > gray.shape[0] or xb > gray.shape[1] or x - xa < 2 * sp:
        return False
    ink = (gray[y0:y1, xa:xb] < 140).astype(np.uint8)
    rows = (gray[y0:y1, max(0, int(x - 6 * sp)):int(x + 6 * sp)] < 140).mean(axis=1) > 0.6
    rows = rows | np.roll(rows, 1) | np.roll(rows, -1)
    thick = max((len(r) for r in ''.join('x' if v else ' ' for v in rows).split()), default=1)
    ink[rows] = 0
    ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((thick + 2, 1), np.uint8))   # what a line cut is joined again
    ha, hb = int(x - 0.7 * sp) - xa, int(x + 0.9 * sp) - xa                             # the head and its stem
    ink[:, ha:hb] = 0
    n, lab, stats, cen = cv2.connectedComponentsWithStats(ink, 8)
    flat = [(bx, by, bw, bh, area) for bx, by, bw, bh, area in stats[1:] if bw >= sp and bh <= sp]
    left = [c for c in flat if c[2] >= 1.2 * sp and c[4] <= 0.62 * c[2] * c[3] and ha - 0.8 * sp <= c[0] + c[2] <= ha]
    right = [c for c in flat if hb <= c[0] <= hb + 0.5 * sp]
    return any(onward or not any(r[1] < l[1] + l[3] + 0.5 * sp and l[1] < r[1] + r[3] + 0.5 * sp for r in right) for l in left)


def ottava_marks(gray, spacing, staff_rows):
    """The 8 of an '8va' / '8vb', found by its shape: outside the staves, one stroke around two upright holes that
    stand one above the other and fill its height, nothing else on it, and after it small raised letters (joined to
    it or not) or the dashes of its line. A mark whose letters stand on the line of the 8 is not found. Neither engine reads the mark when it stands without a line.
    Its dashed line is followed along the row of its dashes, past what crosses it, to its last dash or its hook, however
    long it is (dashed_line).
    staff_rows: [(top, bottom)] of the page's staves. -> [(x0, y0, x1, y1, x_end)]: the mark, and where its dashed
    line ends (x1 where there is none)"""
    import cv2, numpy as np
    sp = spacing
    ink = (gray < 185).astype(np.uint8)
    H, W = ink.shape
    t = max(1, int(round(0.12 * sp)))                  # half the height of the band a dash stands in
    tt = t + 1
    off = int(round(0.45 * sp))                        # above and below a dash, nothing; something across it has ink there

    def across(r, xa, xb, strict):
        """per column from xa: ink at row r, and whether it is clear above or below it (strict: above and below)"""
        xa, xb = max(0, xa), min(W, xb)
        if r - off < 0 or r + off >= H:
            return np.zeros(max(0, xb - xa), bool), np.zeros(max(0, xb - xa), bool)
        at = ink[r - t: r + t + 1, xa:xb].any(0).astype(bool)
        up, down = ink[r - off, xa:xb].astype(bool), ink[r + off, xa:xb].astype(bool)
        return at, at & ~((up | down) if strict else (up & down))

    def height(r, a, b):
        """how far the ink at row r runs up and down in the middle column of a..b"""
        col = ink[:, int((a + b) / 2)]
        if not col[r - t: r + t + 1].any():
            return 0, 0
        r0 = r - t + int(np.argmax(col[r - t: r + t + 1]))
        u = d = 0
        while r0 - u - 1 >= 0 and col[r0 - u - 1]:
            u += 1
        while r0 + d + 1 < H and col[r0 + d + 1]:
            d += 1
        return u, d

    def dash(r, a, b, clean):
        """a dash: thin, not too short, clear above or below"""
        return clean and 0.25 * sp <= b - a and sum(height(r, a, b)) + 1 <= 0.4 * sp

    def pieces(at):
        """runs of ink: [(start, end)]"""
        edges = np.flatnonzero(np.diff(np.concatenate([[False], at, [False]]).astype(np.int8)))
        return list(zip(edges[::2], edges[1::2]))

    def dashed_line(x, y, w, h, xs, stop):
        """where the dashed line after the 8 ends, before `stop` (the next 8 on its row): its last dash, or the hook that
        closes it; None without dashes.
        The line runs along the row of the dashes; it goes on past what crosses it (a stem, a beam, a slur, a word)
        while dashes come again, and it ends at a gap or at its hook."""
        # its row: the row in the height of the 8 that runs through most dashes clear above and below just after it, the middle
        # of those that tie (the letters after the 8 are taller, and their strokes shorter than the dashes)
        found = []
        for r in range(y - int(0.3 * sp), y + h + 1):
            at, clean = across(r, xs, min(stop, xs + int(14 * sp)), True)
            found.append([r, [(a, b) for a, b in pieces(clean) if ink[r, xs + a: xs + b].any() and dash(r, xs + a, xs + b, True)]])
        most = max(len(f[1]) for f in found)
        if not most:
            return None
        r, ds = [f for f in found if len(f[1]) == most][int(len([f for f in found if len(f[1]) == most]) / 2)]
        ln = sorted(b - a for a, b in ds)[int(len(ds) / 2)]
        ds = [(a, b) for a, b in ds if 0.6 * ln <= b - a <= 1.6 * ln] or ds
        if xs + ds[0][0] > x + w + 3 * sp:
            return None                                                 # nothing near the mark
        dashes, x_at, last = [], xs + ds[0][0], xs + ds[0][0]
        while x_at < stop:
            at, clean = across(r, x_at, stop, False)
            moved = False
            for a, b in pieces(at):
                ok = clean[a:b].all()
                a, b = x_at + a, x_at + b
                if a - last > 2.5 * sp:
                    return ended(dashes)                                # a gap
                last = b
                if ok and dashes and b - a <= 0.4 * sp:
                    u, d = height(r, a, b)
                    if max(u, d) >= 0.6 * sp and min(u, d) <= tt:
                        return b                                        # the hook that closes the line (a dash and its hook are a line)
                if dash(r, a, b, ok):
                    dashes.append((a, b))
                    seg = ink[r - tt: r + tt + 1, a:b].sum(1)
                    nr = r - tt + int(round((seg * np.arange(len(seg))).sum() / seg.sum()))
                    if nr != r and across(r, a, b, True)[1].all():      # follow the row on a dash nothing touches
                        r, x_at, moved = nr, b, True
                        break
            if not moved:
                break
        return ended(dashes)

    def ended(dashes):
        """the end of a line of two dashes or more; one alone may be a stroke of the letters"""
        return dashes[-1][1] if len(dashes) > 1 else None

    cs, hier = cv2.findContours(ink, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for i, c in enumerate(cs if hier is not None else ()):
        x, y, w, h = cv2.boundingRect(c)
        if hier[0][i][3] != -1 or not (1.5 * sp < h < 2.6 * sp and 0.55 * h < w < 2.6 * h):
            continue
        if any(t - 0.5 * sp < y + h / 2 < b + 0.5 * sp for t, b in staff_rows):
            continue
        holes = []; j = hier[0][i][2]
        while j != -1:
            if cv2.contourArea(cs[j]) > (0.12 * sp) ** 2:
                holes.append(cv2.boundingRect(cs[j]))
            j = hier[0][j][0]
        two = sorted(sorted(holes)[:2], key=lambda r: r[1])       # the holes of the 8; letters joined to it come after
        if len(two) != 2 or len(holes) > 4:
            continue
        (ax, ay, aw, ah), (bx, by, bw, bh) = two
        w8 = min(w, int(0.8 * h))
        if by < ay + ah - 2 or abs((ax + aw / 2) - (bx + bw / 2)) > 0.45 * h or max(ax + aw, bx + bw) - x > w8 or by + bh - ay < 0.55 * h:
            continue
        if ah < 0.9 * aw or bh < 0.9 * bw:
            continue                                                # a flat loop: a letter g, not an 8
        body = np.zeros((h, w8), np.uint8)
        cv2.drawContours(body, [c], -1, 1, -1, offset=(-x, -y))    # the shape with its holes filled
        pts = cv2.findNonZero(body)
        if pts is None or body.sum() < 0.8 * cv2.contourArea(cv2.convexHull(pts)):
            continue                                                # strokes that stick out: a letter, a character, an &
        first = body.argmax(axis=1)[body.any(axis=1)]              # where each row of the shape begins
        after = ink[y + int(0.72 * h): y + h, x + w8 + 1: x + w8 + int(2.2 * sp)]
        if (first <= 0.12 * w8).mean() > 0.75 or after.any():
            continue                                                # a straight back: a B; or what follows is not raised: a word
        # after it: smaller letters, or dashes; the letters alone are no line, nor is something long
        band = ink[y: y + int(0.7 * h), :]
        cols = band.any(axis=0)
        run, gap, small = 0, 0, w > 0.95 * h
        for xx in range(x + w8, len(cols)):
            if cols[xx]:
                run += 1; gap = 0
                if run > 1.6 * sp:
                    break                                           # something long: not a dash
            else:
                small = small or 0 < run <= 1.2 * sp
                run = 0; gap += 1
                if small or gap > 1.8 * sp:
                    break
        if small:
            out.append((x, y, w, h, w8))
    # a line ends before the next 8 on its row: the dashes after that 8 are its own line
    ends = [dashed_line(x, y, w, h, x + w8, min([W] + [o[0] for o in out if o[0] > x + w and o[1] < y + h and y < o[1] + o[3]]))
            for x, y, w, h, w8 in out]
    return [(x, y, x + w, y + h, x + w if e is None else e) for (x, y, w, h, w8), e in zip(out, ends)]


def rest_signs(gray, top, bottom, xa, xb, sp):
    """The signs for several bars of rest on a staff: a thick line along its middle, four spaces long or longer, with a short
    upright stroke at both ends, joined to nothing else. The strip reaches two spaces past the staff: a beam between two stems
    looks the same when its heads, outside the staff, are cut off. -> [(left, right)] in the image"""
    import cv2, numpy as np
    y0 = max(0, int(top - 2 * sp)); x0 = max(0, int(xa))
    ink = (gray[y0:int(bottom + 2 * sp) + 1, x0:int(xb)] < 140).astype(np.uint8)
    if ink.size == 0:
        return []
    thick = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((max(3, int(0.45 * sp)), int(4 * sp)), np.uint8))
    n, _, stats, cen = cv2.connectedComponentsWithStats(thick, 8)
    if n < 2:
        return []
    whole = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((max(3, int(0.35 * sp)), 1), np.uint8))       # without the staff lines
    _, lab, box, _ = cv2.connectedComponentsWithStats(whole, 8)
    mid = (top + bottom) / 2 - y0; out = []
    for (x, y, w, h, _), (_, cy) in zip(stats[1:], cen[1:]):
        if not (0.45 * sp <= h <= 1.6 * sp and w >= 4 * sp and abs(cy - mid) <= 0.3 * sp):
            continue
        i = lab[int(cy), x + w // 2]
        if not i:
            continue
        bx, _, bw, bh, _ = box[i]
        if bw > w + sp or bh > 2.5 * sp:            # joined to other ink
            continue
        e = max(2, int(0.5 * sp)); ends = []
        for a in (bx, bx + bw - e):
            rows = np.where((lab[:, max(0, a):a + e] == i).any(axis=1))[0]
            ends.append((rows.min(), rows.max() + 1))
        if all(d - u >= sp and u < mid - 0.35 * sp and d > mid + 0.35 * sp and d - u > h + 0.2 * sp for u, d in ends):
            out.append((int(x + x0), int(x + w + x0)))
    return out


def fermata_marks(gray, spacing, staff_rows):
    """Fermatas, found by their shape: outside the staves, a thin arc with a dot at its middle, inside its span (under
    the arc, or over it when the fermata hangs below the staff). The engines miss some and read none that stands
    over a bar line. -> [(x, y)]: the dot of each"""
    import cv2, numpy as np
    sp = spacing
    ink = (gray < 150).astype(np.uint8)
    n, lab, stats, cen = cv2.connectedComponentsWithStats(ink, 8)
    dots = [(cx, cy) for (x, y, w, h, a), (cx, cy) in zip(stats[1:], cen[1:])
            if 0.2 * sp <= w <= 0.65 * sp and 0.2 * sp <= h <= 0.65 * sp and a >= 0.6 * w * h and abs(w - h) <= 0.2 * sp]
    out = []
    for i, (x, y, w, h, a) in enumerate(stats[1:], 1):
        if not (1.3 * sp <= w <= 3.5 * sp and 0.5 * sp <= h <= 1.8 * sp and w >= 1.4 * h and a <= 0.5 * w * h):
            continue
        if any(t - 0.3 * sp < y + h / 2 < b + 0.3 * sp for t, b in staff_rows):
            continue
        inside = [(cx, cy) for cx, cy in dots if abs(cx - (x + w / 2)) <= 0.2 * w and y - 0.2 * sp <= cy <= y + h + 0.2 * sp]
        if len(inside) != 1:
            continue
        # the arc bends away from the dot, and the two stand alone: strokes of a written character do neither
        arc = lab[y: y + h, x: x + w] == i
        ends, mid = arc[:, : max(1, w // 6)].any(axis=1) | arc[:, -max(1, w // 6):].any(axis=1), arc[:, w // 2 - 1: w // 2 + 2].any(axis=1)
        if not ends.any() or not mid.any():
            continue
        under = inside[0][1] > y + h / 2                            # the dot under the arc: the arc's middle is its top
        bends = np.argmax(mid) < np.argmax(ends) if under else len(mid) - np.argmax(mid[::-1]) > len(ends) - np.argmax(ends[::-1])
        m = int(0.3 * sp)
        box = lab[max(0, y - m): y + h + m, max(0, x - m): x + w + m]
        dot = lab[int(inside[0][1]), int(inside[0][0])]
        if bends and not ((box != 0) & (box != i) & (box != dot)).any():
            out.append((float(inside[0][0]), float(inside[0][1])))
    return out


MIN_SIDE = 2      # pixels: see crop_of


def crop_of(g, where):
    """the part of a page image between those bounds -> (image, None), or (None, why) where there is nothing to
    show: no page image (a page numbered anew after the pieces were cut again), bounds that are no numbers, bounds
    the wrong way round, or bounds outside the image (a place measured on another page or another scale). Such a
    place is not sent to the model; it is marked and listed (fused['not_arbitrated'], report.md)."""
    import math
    if g is None:
        return None, 'no image of the page'
    try:            # where(): (top, bottom, left, right), worked out from the staff and the bar, any of which may lack a value
        y0, y1, x0, x1 = (float(v) for v in where())
    except (TypeError, ValueError, KeyError, IndexError):
        return None, 'no place on the page'
    if not all(math.isfinite(v) for v in (y0, y1, x0, x1)):
        return None, 'no place on the page'
    h, w = g.shape[:2]
    y0, y1, x0, x1 = max(0, int(y0)), min(h, int(y1)), max(0, int(x0)), min(w, int(x1))
    # MIN_SIDE only tells nothing from something: a place the model is shown is at least a staff with its margins,
    # 9 staff spaces high (about 100 px at the resolution pages are read at), so any value from 1 to that gives the
    # same answers; 2 and not 1, so that a place that only touches the edge of the image (one row or column) is not
    # taken for a picture of it.
    if y1 - y0 < MIN_SIDE or x1 - x0 < MIN_SIDE:
        return None, f'its place lies outside the page image ({w}x{h})'
    return g[y0:y1, x0:x1], None
