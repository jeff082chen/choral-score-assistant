"""CV notehead detection on the target staves (the light route: pitch labels without full OMR, and the fallback
when OMR fails). Works on the rectified page (staves.py), so photos with tilted/bent staves are fine.

usage: detect.py job.json [--parts "Bass II,Tenor"] [--only PAGE:IDX,...] [--out notes_auto.json]
       detect.py job.json --make-template PAGE X Y      (hollow-head template for half/whole notes in spaces)
writes work/notes_auto.json: one record per target staff, notes[] with stable ids "<sid>@x<x>p<pos>"

Pipeline per staff (references/reading-notation.md explains the rules):
 1 staff lines refined + removed; filled heads (blob shape) and hollow heads (enclosed holes) found
 2 stems found on BOTH sides of every head, both directions -> heads sharing a stem = one chord
   (displaced heads of a second sit on the other side of the stem; v1 grouped by a fixed x distance and split them)
 3 voices: stem up = voice 1, down = voice 2 when the staff carries two voices (target "voices": 2 or auto)
 4 the musical structure is kept complete; the target's "chord" (all|highest|lowest) and "voice" rules select
   AFTER voices are known (v1 picked the lowest note first and filtered by stem afterwards)
 5 accidentals: every accidental glyph left of a chord is found and classified first, then matched to the heads
   by minimum-cost assignment on vertical position (unmatched / ambiguous allowed, one glyph never used twice)
 6 ties per chord note; spelling by the accidental state machine (music.spell): a tie continues the pitch
   without setting the bar state.
Rhythm hints (hollow, stem, beams/flags, dots) are only hints for the CV->score.json route (score_cv.py).
"""
import argparse, json, os, sys
import numpy as np
import cv2
from scipy import ndimage as ndi
from scipy.optimize import linear_sum_assignment
sys.path.insert(0, os.path.dirname(__file__))
from common import (load_job, wpath, load_binary, line_at, disk, iter_targets, key_at, clef_at, sid, die,
                    write_json_atomic)
import music

HMIN = 0.80   # min notehead height in staff spaces (lower finds more heads on lines, but more beam bits)


# ----------------------------------------------------------------------------- staff lines
def refine_lines(b, lines, x0, x1, step=250):
    s = float(np.mean(np.diff(lines)))
    top, bot = int(lines[0] - s), int(lines[4] + s)
    region = b[top:bot, x0:x1]
    cnt = region.sum(axis=0)
    segs = []
    for sx in range(0, region.shape[1], step):
        cols = np.arange(sx, min(region.shape[1], sx + step))
        clean = cols[(cnt[cols] <= 5 * max(4, 0.3 * s)) & (cnt[cols] >= 5)]
        if len(clean) < 15:
            continue
        prof = region[:, clean].mean(axis=1)
        ys = []
        for L in lines:
            c = int(round(L - top))
            lo, hi = max(0, c - int(0.35 * s)), min(len(prof), c + int(0.35 * s) + 1)
            w = prof[lo:hi]; idx = np.arange(lo, hi)
            if w.sum() == 0:
                ys.append(L); continue
            m = w >= 0.5 * w.max()
            ys.append(float((idx[m] * w[m]).sum() / w[m].sum()) + top)
        A = np.vstack([np.ones(5), np.arange(5)]).T
        coef, *_ = np.linalg.lstsq(A, np.array(ys), rcond=None)
        segs.append((x0 + sx + step / 2, float(coef[0]), float(coef[1])))
    return segs or [(x0, lines[0], s)]


def line_thickness(b, segs, x0, x1):
    runs = []
    for x in range(x0 + 30, x1 - 30, 9):
        a, d = line_at(segs, x)
        for k in range(5):
            y = int(round(a + k * d))
            if 0 < y < b.shape[0] - 1 and b[y, x]:
                u = y
                while u > 0 and b[u - 1, x] and y - u < 8: u -= 1
                dn = y
                while dn < b.shape[0] - 1 and b[dn + 1, x] and dn - y < 8: dn += 1
                runs.append(dn - u + 1)
    return int(np.median(runs)) if runs else 3


def remove_lines(sub, segs, top, x0, lt):
    nl = sub.copy()
    H, W = sub.shape
    for cx in range(0, W, 40):
        a, d = line_at(segs, x0 + cx + 20)
        for k in range(5):
            yc = int(round(a + k * d - top))
            for c in range(cx, min(W, cx + 40)):
                cand = [yy for yy in (yc, yc - 1, yc + 1, yc - 2, yc + 2) if 0 <= yy < H and sub[yy, c]]
                if not cand:
                    continue
                y = cand[0]; u = y; dn = y
                while u - 1 >= 0 and sub[u - 1, c] and y - u < 12: u -= 1
                while dn + 1 < H and sub[dn + 1, c] and dn - y < 12: dn += 1
                if dn - u + 1 <= lt + 1:
                    nl[u:dn + 1, c] = False
    return nl


# ----------------------------------------------------------------------------- stems / rhythm hints
def vrun(b, x, y, step, s):
    n, yy = 0, y
    while 0 <= yy < b.shape[0] and 0 <= x < b.shape[1] and b[yy, x]:
        n += 1; yy += step
    return n, yy - step


def stems_of(b, h, s):
    """all stem candidates touching the head: list of (direction, stem_x, tip_y, length) - a stem may leave
    from either edge in either direction (displaced heads of a second have the stem on the 'wrong' side)."""
    out = []
    y = int(h['y'])
    for side, xs in (('R', range(int(h['r']) - 4, int(h['r']) + 3)), ('L', range(int(h['l']) - 2, int(h['l']) + 5))):
        for direction, step in (('up', -1), ('down', 1)):
            best = (0, None, None)
            for x in xs:
                n, tip = vrun(b, x, y + step * int(0.3 * s), step, s)
                if n > best[0]:
                    best = (n, x, tip)
            if best[0] >= 2.2 * s:
                out.append((direction, best[1], best[2], best[0], side))
    return out


def beam_count(b, stem, tip, sx, s):
    if stem is None:
        return 0
    ya, yb = (int(tip - 0.2 * s), int(tip + 2.2 * s)) if stem == 'up' else (int(tip - 2.2 * s), int(tip + 0.2 * s))
    best = 0
    for dx in (-0.55, -0.35, 0.35, 0.55):
        x = int(sx + dx * s)
        if x < 0 or x >= b.shape[1]:
            continue
        col = b[max(0, ya):yb, x]
        runs, run = 0, 0
        for v in col:
            if v:
                run += 1
            else:
                if run >= 0.25 * s:
                    runs += 1
                run = 0
        if run >= 0.25 * s:
            runs += 1
        best = max(best, runs)
    return min(best, 4)


def dot_count(nl_full, h, s, top, x0):
    ya, yb = int(h['y'] - 0.8 * s - top), int(h['y'] + 0.4 * s - top)
    xa, xb = int(h['r'] + 0.1 * s - x0), int(h['r'] + 1.6 * s - x0)
    if ya < 0 or xa < 0:
        return 0
    win = nl_full[ya:yb, xa:xb]
    if win.size == 0:
        return 0
    lab, n = ndi.label(win)
    dots = 0
    for i, sl in enumerate(ndi.find_objects(lab)):
        hh = sl[0].stop - sl[0].start; ww = sl[1].stop - sl[1].start
        if sl[0].start == 0 or sl[1].start == 0 or sl[0].stop == win.shape[0] or sl[1].stop == win.shape[1]:
            continue
        fill = (lab[sl] == i + 1).sum() / float(hh * ww)
        if 0.25 * s <= hh <= 0.65 * s and 0.25 * s <= ww <= 0.65 * s and 0.6 <= ww / hh <= 1.6 and fill > 0.55:
            dots += 1
    return min(dots, 2)


def has_ledgers(b, h, segs, s, lt):
    p = h['pos']
    need = list(range(-2, p - 1, -2)) if p <= -2 else (list(range(10, p + 1, 2)) if p >= 10 else [])
    for L in need:
        a, d = line_at(segs, h['x'])
        y = int(round(a + 4 * d - L * d / 2))
        ok = False
        for yy in range(y - max(2, lt), y + max(2, lt) + 1):
            if yy < 0 or yy >= b.shape[0]:
                continue
            left = b[yy, int(h['l'] - 0.28 * s):int(h['l'] - 0.04 * s)]
            right = b[yy, int(h['r'] + 0.04 * s):int(h['r'] + 0.28 * s)]
            if left.size and right.size and left.mean() > 0.45 and right.mean() > 0.45:
                ok = True; break
        if not ok:
            return False
    return True


def content_start(res, t, s):
    """x where notes may start: right of clef, key signature and time signature. Time-signature digits are
    recognised as a vertically stacked PAIR (upper/lower half of the staff) or a single centred C/cut-C,
    so a chord near the start (one tall blob) is not mistaken for a header glyph."""
    nl, x0 = res['nl'], int(t['x0'])
    a, d = line_at(res['segs'], x0 + 5 * s)
    ymid = a + 2 * d - res['top']
    k = abs(t['key'])
    xa, xb = int(1.0 * s), int((9.0 + 1.3 * k) * s)
    win = nl[:, xa:xb]
    lab, _ = ndi.label(win)
    comps = []
    for sl in ndi.find_objects(lab):
        h = sl[0].stop - sl[0].start; w = sl[1].stop - sl[1].start
        comps.append(dict(t=sl[0].start, b=sl[0].stop, l=sl[1].start + xa, r=sl[1].stop + xa, h=h, w=w))
    right = x0 + 3.5 * s
    for c in comps:                                    # clef / key accidentals: tall and narrow
        if 1.3 * s <= c['h'] <= 3.3 * s and c['w'] <= 1.6 * s and c['l'] < (3.0 + 1.3 * k) * s:
            right = max(right, x0 + c['r'] + 0.3 * s)
        if c['h'] > 4.5 * s and c['l'] < 3.5 * s:       # G/F clef
            right = max(right, x0 + c['r'] + 0.3 * s)
    for c in comps:                                    # time signature: digit pair
        if not (1.4 * s <= c['h'] <= 2.4 * s and 0.8 * s <= c['w'] <= 2.4 * s):
            continue
        mates = [o for o in comps if o is not c and abs((o['l'] + o['r']) - (c['l'] + c['r'])) < 0.8 * s
                 and 1.4 * s <= o['h'] <= 2.4 * s and ((o['t'] + o['b']) / 2 - ymid) * ((c['t'] + c['b']) / 2 - ymid) < 0]
        centred = abs((c['t'] + c['b']) / 2 - ymid) < 0.4 * s and c['h'] >= 1.7 * s
        if (mates or centred) and c['l'] > right - x0 - 2 * s:
            right = max(right, x0 + max([c['r']] + [o['r'] for o in mates]) + 0.3 * s)
    return right


# ----------------------------------------------------------------------------- heads
def load_template(job, s):
    p = wpath(job, 'tpl_hollow.npy')
    if not os.path.exists(p):
        return None
    meta = json.load(open(wpath(job, 'tpl_hollow.json')))
    t = np.load(p).astype(np.float32)
    f = s / meta['s']
    return cv2.resize(t, (max(5, int(t.shape[1] * f)), max(5, int(t.shape[0] * f))))


def tpl_score(b, tpl, x, y):
    if tpl is None:
        return 1.0
    th, tw = tpl.shape
    ya, xa = int(round(y)) - th // 2 - 4, int(round(x)) - tw // 2 - 4
    if ya < 0 or xa < 0:
        return 0.0
    reg = b[ya:ya + th + 8, xa:xa + tw + 8].astype(np.float32)
    if reg.shape[0] < th or reg.shape[1] < tw:
        return 0.0
    return float(cv2.matchTemplate(reg, tpl, cv2.TM_CCOEFF_NORMED).max())


def detect_staff(b, t):
    lines = t['lines']
    s = float(np.mean(np.diff(lines)))
    x0, x1 = int(t['x0']), int(t['x1'])
    segs = refine_lines(b, lines, x0, x1)
    lt = line_thickness(b, segs, x0, x1)
    top = max(0, int(lines[0] - 5.5 * s)); bot = min(b.shape[0], int(lines[4] + 4.6 * s))
    sub = b[top:bot, x0:x1 + 5]
    nl = remove_lines(sub, segs, top, x0, lt)
    filled = ndi.binary_fill_holes(ndi.binary_closing(nl, structure=np.ones((3, 3))) | nl)
    # heads of a chord touch each other (thirds) and form one tall blob: erode to per-head cores, then grow
    # each core back to a head box (v1 used an opening, which re-merges touching heads)
    r_er = max(2, int(round(0.30 * s)))
    core = ndi.binary_erosion(filled, structure=disk(r_er))
    lab, _ = ndi.label(core)
    blobs = []
    for i, sl in enumerate(ndi.find_objects(lab)):
        m = lab[sl] == i + 1
        cy, cx = ndi.center_of_mass(m)
        cw, chh = sl[1].stop - sl[1].start, sl[0].stop - sl[0].start
        blobs.append(dict(x=float(cx + sl[1].start + x0), y=float(cy + sl[0].start + top), w=int(cw + 2 * r_er),
                          h=int(chh + 2 * r_er), l=int(sl[1].start + x0 - r_er), r=int(sl[1].stop + x0 + r_er),
                          t=int(sl[0].start + top - r_er), b=int(sl[0].stop + top + r_er), area=int(m.sum())))
    y0r, y4r = int(round(lines[0] - top)) + 1, int(round(lines[4] - top)) - 1
    full = nl[y0r:y4r, :].mean(axis=0) > 0.95
    bars, grp = [], []
    for x in np.where(full)[0]:
        if grp and x - grp[-1] > 1:
            if len(grp) <= max(7, 0.5 * s): bars.append(float(np.mean(grp)) + x0)
            grp = []
        grp.append(x)
    if grp and len(grp) <= max(7, 0.5 * s):
        bars.append(float(np.mean(grp)) + x0)
    holes = ndi.binary_fill_holes(sub) & ~sub
    hl, _ = ndi.label(holes)
    hollow = []
    for i, sl in enumerate(ndi.find_objects(hl)):
        h = sl[0].stop - sl[0].start; w = sl[1].stop - sl[1].start
        if not (0.45 * s <= h <= 0.95 * s and 0.75 * s <= w <= 1.5 * s):
            continue
        m = hl[sl] == i + 1
        cy, cx = ndi.center_of_mass(m)
        hollow.append(dict(x=float(cx + sl[1].start + x0), y=float(cy + sl[0].start + top), w=int(w), h=int(h),
                           frac=float(m.sum() / (w * h)), l=int(sl[1].start + x0 - 3), r=int(sl[1].stop + x0 + 3)))
    return dict(s=s, segs=segs, lt=lt, top=top, nl=nl, filled=filled, blobs=blobs, bars=bars, hollow=hollow)


_TPL = {}


def head_template(res, heads, s):
    """mean notehead mask of the clean single heads on this staff (fallback: a tilted ellipse)"""
    f, top, x0 = res['filled'], res['top'], None
    crops = []
    hh, hw = int(round(0.6 * s)), int(round(0.85 * s))
    for h in heads:
        if h.get('src') != 'blob' or h['hollow']:
            continue
        cy, cx = int(round(h['y'] - top)), int(round(h['x'] - res['x0']))
        c = f[cy - hh:cy + hh + 1, cx - hw:cx + hw + 1]
        if c.shape == (2 * hh + 1, 2 * hw + 1):
            crops.append(c.astype(np.float32))
    if len(crops) >= 3:
        _TPL[res.get('page')] = np.mean(crops, axis=0)
        return _TPL[res.get('page')]
    if res.get('page') in _TPL and _TPL[res['page']].shape == (2 * hh + 1, 2 * hw + 1):
        return _TPL[res['page']]
    t = np.zeros((2 * hh + 1, 2 * hw + 1), np.uint8)
    cv2.ellipse(t, (hw, hh), (int(0.62 * s), int(0.45 * s)), -20, 0, 360, 1, -1)
    return t.astype(np.float32)


def split_chord_blobs(res, t, heads, xmin):
    """Chord columns: heads in thirds touch and merge into one tall blob. Find the heads inside by template
    matching restricted to staff positions, with non-maximum suppression (two heads of one column are at
    least a third apart; a second sits in the neighbouring column)."""
    s, segs, top = res['s'], res['segs'], res['top']
    res['x0'] = int(t['x0'])
    lo, hi = t['pitch_range']
    tpl = head_template(res, heads, s)
    th, tw = tpl.shape
    f = res['filled'].astype(np.float32)
    out = []
    for bl in res['blobs']:
        if bl.get('ok') or bl['x'] <= xmin:
            continue
        if not (bl['h'] > 1.45 * s or bl['w'] > 2.0 * s) or bl['h'] > 10 * s or bl['w'] > 3.6 * s or bl['w'] < 0.9 * s:
            continue
        ya, yb = int(bl['t'] - top - th), int(bl['b'] - top + th)
        xa, xb = int(bl['l'] - res['x0'] - tw), int(bl['r'] - res['x0'] + tw)
        ya, xa = max(0, ya), max(0, xa)
        reg = f[ya:yb, xa:xb]
        if reg.shape[0] <= th or reg.shape[1] <= tw:
            continue
        ncc = cv2.matchTemplate(reg, tpl, cv2.TM_CCOEFF_NORMED)
        a_, d_ = line_at(segs, bl['x'])
        rows = {}
        for pos in range(lo, hi + 1):
            yabs = a_ + 4 * d_ - pos * d_ / 2
            if not (bl['t'] - 0.3 * s <= yabs <= bl['b'] + 0.3 * s):
                continue
            r0 = int(round(yabs - top - ya - th // 2))
            if 0 <= r0 < ncc.shape[0]:
                rows[pos] = ncc[max(0, r0 - 1):r0 + 2].max(axis=0)
        if not rows:
            continue
        # columns: x of the local maxima (a displaced second occupies the neighbouring column)
        peaks = []
        for pos, col in rows.items():
            for jj in range(len(col)):
                if col[jj] >= 0.55 and col[jj] == col[max(0, jj - tw // 2):jj + tw // 2 + 1].max():
                    peaks.append(jj)
        peaks.sort()
        cols = []
        for jj in peaks:
            if cols and jj - cols[-1][-1] <= 0.45 * tw:
                cols[-1].append(jj)
            else:
                cols.append([jj])
        # a chord with a stem: its heads touch the stem (either side); columns elsewhere are accidentals/dots
        sub_nl = res['nl'][max(0, int(bl['t'] - top)):int(bl['b'] - top), max(0, int(bl['l'] - res['x0'])):int(bl['r'] - res['x0'])]
        stem_x = []
        for c in range(sub_nl.shape[1]):
            col_ = sub_nl[:, c].astype(np.int8)
            dd = np.diff(np.concatenate([[0], col_, [0]]))
            if len(dd) and (np.where(dd == -1)[0] - np.where(dd == 1)[0]).max(initial=0) >= 2.5 * s:
                stem_x.append(c + int(bl['l']))
        keep = []
        for cl in cols:
            cx = int(round(np.median(cl)))
            xabs = cx + xa + tw / 2 + res['x0']
            if stem_x and min(abs(xabs - sx) for sx in stem_x) > 0.95 * s:
                continue
            w = {pos: float(col[max(0, cx - 2):cx + 3].max()) - 0.6 for pos, col in rows.items()}
            # choose positions (pairwise >= 2 apart = at least a third) maximising the summed evidence
            ps = sorted(w)
            best = {}
            for i, pos in enumerate(ps):
                take = max(0.0, w[pos]) + max([best[q][0] for q in ps[:i] if pos - q >= 2] or [0.0])
                prev = [q for q in ps[:i] if pos - q >= 2]
                chain = (best[max(prev, key=lambda q: best[q][0])][1] if prev else []) + ([pos] if w[pos] > 0 else [])
                skip = best[ps[i - 1]] if i else (0.0, [])
                best[pos] = (take, chain) if take >= skip[0] else skip
            chosen = best[ps[-1]][1] if ps else []
            for pos in chosen:
                keep.append((w[pos] + 0.6, pos, cx + xa + tw / 2 + res['x0']))
        for sc, pos, x in keep:
            a, d = line_at(segs, x)
            y = a + 4 * d - pos * d / 2
            hd = dict(x=x, y=y, w=int(1.25 * s), h=int(s), l=int(x - 0.62 * s), r=int(x + 0.62 * s), pos=pos, frac=0.0, src='split',
                      score=round(sc, 2))
            if not has_ledgers(res['b'], hd, segs, s, res['lt']):
                continue
            cy, cx = int(y - top), int(x - res['x0'])
            core = res['nl'][max(0, cy - int(0.2 * s)):cy + int(0.2 * s) + 1, max(0, cx - int(0.3 * s)):cx + int(0.3 * s) + 1]
            hd['hollow'] = bool(core.size and core.mean() < 0.6)
            out.append(hd)
    return out


def classify(b, t, res, tpl):
    s, segs = res['s'], res['segs']
    res['b'], res['x0'] = b, int(t['x0'])
    lo, hi = t['pitch_range']
    xmin = t.get('xmin') or content_start(res, t, s)
    res['xmin'] = xmin
    heads = []
    for bl in res['blobs']:
        a, d = line_at(segs, bl['x'])
        pos = (a + 4 * d - bl['y']) / (d / 2)
        bl['pos'] = int(round(pos))
        ok = (1.0 * s <= bl['w'] <= 2.0 * s and HMIN * s <= bl['h'] <= 1.45 * s and lo <= bl['pos'] <= hi
              and bl['x'] > xmin and bl['area'] >= 0.12 * s * s)
        bl['ok'] = bool(ok)
        if ok and not has_ledgers(b, bl, segs, s, res['lt']):
            bl['ok'] = False; bl['why'] = 'no ledger'
        if bl['ok']:
            cy, cx = int(bl['y'] - res['top']), int(bl['x'] - t['x0'])
            core = res['nl'][max(0, cy - int(0.2 * s)):cy + int(0.2 * s) + 1, max(0, cx - int(0.3 * s)):cx + int(0.3 * s) + 1]
            heads.append(dict(x=bl['x'], y=bl['y'], w=bl['w'], h=bl['h'], l=bl['l'], r=bl['r'], pos=bl['pos'],
                              frac=round(pos - round(pos), 2), hollow=bool(core.size and core.mean() < 0.6), src='blob'))
    heads += split_chord_blobs(res, t, heads, xmin)
    hol = res['hollow']
    for hv in hol:          # digit holes (0 6 8 9) of a time signature - only in the header area
        hv['tsig'] = hv['x'] < xmin + 1.0 * s and any(abs(hv['x'] - o['x']) < 0.5 * s and 1.6 * s <= abs(hv['y'] - o['y']) <= 2.4 * s for o in hol)
    for hv in hol:
        if hv['tsig'] or not (0.95 * s <= hv['w'] <= 1.55 * s and 0.6 * s <= hv['h'] <= 0.95 * s
                              and hv['frac'] <= 0.82 and hv['x'] > xmin):
            continue
        if any(abs(hv['x'] - q['x']) < 0.9 * s and abs(hv['y'] - q['y']) < 0.7 * s for q in heads):
            continue
        a, d = line_at(segs, hv['x'])
        pos = (a + 4 * d - hv['y']) / (d / 2)
        if not (lo <= round(pos) <= hi):
            continue
        hv['pos'] = int(round(pos))
        if not has_ledgers(b, hv, segs, s, res['lt']):
            continue
        yc, xl, xr = int(round(hv['y'])), int(hv['l']) + 3, int(hv['r']) - 3
        L = xl
        while L > 0 and b[yc, L - 1] and xl - L < s: L -= 1
        R = xr
        while R < b.shape[1] - 1 and b[yc, R + 1] and R - xr < s: R += 1
        if R - L < 1.1 * s:                # holes of accidentals (flat bulb, sharp/natural box) are narrower
            continue
        sc = tpl_score(b, tpl, hv['x'], hv['y'])
        if sc < 0.70 or (tpl is None and hv['frac'] > 0.80):
            continue
        if not stems_of(b, dict(hv, l=hv['l'] - 1, r=hv['r'] + 1), s) and tpl is None:
            yc = int(round(hv['y']))
            walls = []
            for xw in (hv['l'] + 1, hv['l'] + 2, hv['r'] - 2, hv['r'] - 1):
                if not (0 <= xw < b.shape[1]) or not b[yc, xw]:
                    continue
                u = yc
                while u > 0 and b[u - 1, xw] and yc - u < 4 * s: u -= 1
                dn = yc
                while dn < b.shape[0] - 1 and b[dn + 1, xw] and dn - yc < 4 * s: dn += 1
                walls.append(dn - u + 1)
            if not walls or max(walls) > 1.5 * s:
                continue
        heads.append(dict(x=hv['x'], y=hv['y'], w=int(1.4 * s), h=int(s), l=hv['l'], r=hv['r'], pos=int(round(pos)),
                          frac=round(pos - round(pos), 2), hollow=True, src='hole', score=round(sc, 2)))
    heads.sort(key=lambda h: (h['x'], -h['pos']))
    # one head per (column, position): the blob pass and the chord-split pass can both find it
    ded = []
    for h in heads:
        if any(q['pos'] == h['pos'] and abs(q['x'] - h['x']) < 0.75 * s for q in ded):
            continue
        ded.append(h)
    heads[:] = ded
    okb = [q for q in res['blobs'] if q.get('ok')]
    res['bars'] = [bx for bx in res['bars'] if not any(q['l'] - 4 <= bx <= q['r'] + 4 for q in okb)]
    return heads


# ----------------------------------------------------------------------------- chords by shared stem
def group_chords(b, heads, s):
    """heads sharing one stem form a chord; stemless heads group when they overlap in x (or are a displaced
    second). Returns list of groups (lists of heads) in x order; each head gets stem info."""
    for h in heads:
        st = stems_of(b, h, s)
        if st:
            # prefer the normal side (up: right edge, down: left edge), then the longest
            st.sort(key=lambda q: (not ((q[0] == 'up' and q[4] == 'R') or (q[0] == 'down' and q[4] == 'L')), -q[3]))
            h['stem'], h['stem_x'], h['stem_tip'] = st[0][0], st[0][1], st[0][2]
            h['stem_alt'] = [(q[0], q[1]) for q in st[1:]]
        else:
            h['stem'], h['stem_x'], h['stem_tip'], h['stem_alt'] = None, None, None, []
    n = len(heads)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i

    def union(i, j):
        parent[find(i)] = find(j)
    for i in range(n):
        for j in range(i + 1, n):
            a, c = heads[i], heads[j]
            if abs(a['x'] - c['x']) > 2.0 * s:
                continue
            sa = [(a['stem'], a['stem_x'])] + a['stem_alt'] if a['stem'] else []
            sc_ = [(c['stem'], c['stem_x'])] + c['stem_alt'] if c['stem'] else []
            shared = any(d1 == d2 and abs(x1 - x2) <= max(2, 0.3 * s) for d1, x1 in sa for d2, x2 in sc_)
            if shared and abs(a['pos'] - c['pos']) <= 16:
                union(i, j)
            elif not a['stem'] and not c['stem']:
                if abs(a['x'] - c['x']) < 0.5 * s or (abs(a['x'] - c['x']) < 1.4 * s and abs(a['pos'] - c['pos']) == 1):
                    union(i, j)
    groups = {}
    for i, h in enumerate(heads):
        groups.setdefault(find(i), []).append(h)
    out = sorted(groups.values(), key=lambda g: min(h['x'] for h in g))
    for g in out:
        dirs = [h['stem'] for h in g if h['stem']]
        d = max(set(dirs), key=dirs.count) if dirs else None
        for h in g:
            h['chord'] = len(g)
            h['gstem'] = d
    return out


def assign_voices(groups, t, s):
    """voice 1 = stem up, voice 2 = stem down when the staff carries two voices"""
    nv = t.get('voices')
    if nv is None:
        # auto: two voices if up- and down-stem groups overlap in x somewhere
        ups = [np.mean([h['x'] for h in g]) for g in groups if g[0]['gstem'] == 'up']
        dns = [np.mean([h['x'] for h in g]) for g in groups if g[0]['gstem'] == 'down']
        nv = 2 if any(abs(u - d) < 1.5 * s for u in ups for d in dns) else 1
    for g in groups:
        v = 1
        if nv == 2:
            if g[0]['gstem'] == 'down':
                v = 2
            elif g[0]['gstem'] is None:
                # stemless (whole note): lower one of two simultaneous groups is voice 2
                mates = [g2 for g2 in groups if g2 is not g and abs(np.mean([h['x'] for h in g2]) - np.mean([h['x'] for h in g])) < 1.5 * s]
                if mates and max(h['pos'] for h in g) < min(h['pos'] for m in mates for h in m):
                    v = 2
        for h in g:
            h['voice'] = v
    return nv


def select(groups, t):
    """apply the target's voice rule and chord mode to the COMPLETE structure"""
    rules = t.get('voice')
    rules = rules if isinstance(rules, list) else ([rules] if rules else [])
    out = []
    for gi, g in enumerate(groups):
        keep = g
        for r in rules:
            xg = np.mean([h['x'] for h in g])
            if r.get('x0', -1e9) <= xg <= r.get('x1', 1e9):
                want = 1 if r['stem'] == 'up' else 2
                keep = [h for h in keep if h['voice'] == want]
        if not keep:
            continue
        mode = t['chord']
        if mode == 'lowest':
            keep = [min(keep, key=lambda q: q['pos'])]
        elif mode == 'highest':
            keep = [max(keep, key=lambda q: q['pos'])]
        for h in keep:
            h['group'] = gi
        out += sorted(keep, key=lambda q: q['pos'])
    return out


# ----------------------------------------------------------------------------- accidentals
def classify_glyph(m, s):
    """m: boolean mask of one component. -> ('#'|'b'|'n'|'x'|'?', anchor_dy from mask top in px)"""
    H, W = m.shape
    strokes = []
    for c in range(W):
        col = m[:, c]
        best, run, st_ = (0, 0), 0, 0
        for r in range(H):
            if col[r]:
                run += 1
                if run > best[0]:
                    best = (run, r - run + 1)
            else:
                run = 0
        if best[0] >= 1.3 * s:
            strokes.append((c, best[1], best[1] + best[0]))
    grp = []
    for st in strokes:
        if grp and st[0] - grp[-1][-1][0] <= 1:
            grp[-1].append(st)
        else:
            grp.append([st])
    st2 = [dict(c=np.mean([q[0] for q in g]), top=min(q[1] for q in g), bot=max(q[2] for q in g)) for g in grp]
    if len(st2) == 1:
        g = st2[0]
        right = m[int(H * 0.55):, int(g['c']) + 2:]
        if right.size and right.mean() > 0.12 and g['top'] < 0.35 * H:
            return 'b', g['bot'] - 0.45 * s
        return '?', H / 2
    if len(st2) == 2:
        L, R = st2
        if L['top'] < R['top'] - 0.3 * s and L['bot'] < R['bot'] - 0.3 * s:
            return 'n', H / 2
        if abs(L['top'] - R['top']) < 0.6 * s:
            return '#', H / 2
        return '?', H / 2
    if not st2 and 0.7 * s <= H <= 1.3 * s and 0.7 * s <= W <= 1.3 * s:
        return 'x', H / 2
    return '?', H / 2


def find_accidentals(res, groups, t, s):
    """glyph candidates left of every chord, matched to heads by min-cost assignment (unmatched allowed)."""
    nl, top, x0 = res['nl'], res['top'], int(t['x0'])
    H, W = nl.shape
    allheads = [h for g in groups for h in g]
    mask = nl.copy()
    for h in allheads:                     # erase heads so a touching accidental becomes its own component
        ya, yb = int(h['y'] - 0.55 * s - top), int(h['y'] + 0.55 * s - top)
        xa, xb = int(h['l'] - x0), int(h['r'] - x0)
        mask[max(0, ya):max(0, yb), max(0, xa):max(0, xb)] = False
    # remove long vertical strokes (stems, barlines)
    vr = np.zeros(mask.shape, np.int32)
    for c in range(W):
        col = mask[:, c].astype(np.int8)
        d = np.diff(np.concatenate([[0], col, [0]]))
        for a, b2 in zip(np.where(d == 1)[0], np.where(d == -1)[0]):
            vr[a:b2, c] = b2 - a
    mask[vr > 3.4 * s] = False
    used = set()
    for gi, g in enumerate(groups):
        for h in g:
            h['det'] = None
        gl = min(h['l'] for h in g)
        prev_r = max([h['r'] for g2 in groups[:gi] for h in g2 if h['r'] < gl - 0.2 * s] or [x0])
        xa = int(max(prev_r + 0.1 * s, gl - 4.8 * s, res['xmin'] - 0.5 * s) - x0)
        xb = int(gl - x0 + 0.2 * s)
        ya = int(min(h['y'] for h in g) - 2.6 * s - top)
        yb = int(max(h['y'] for h in g) + 2.6 * s - top)
        ya, yb = max(0, ya), min(H, yb)
        if xb - xa < 0.5 * s or yb <= ya:
            continue
        win = mask[ya:yb, max(0, xa):xb]
        lab, nlab = ndi.label(win, structure=np.ones((3, 3)))
        cands = []
        for i, sl in enumerate(ndi.find_objects(lab)):
            if sl is None:
                continue
            hh, ww = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
            if not (0.7 * s <= hh <= 3.6 * s and 0.35 * s <= ww <= 1.8 * s):
                continue
            key = (ya + sl[0].start + top, max(0, xa) + sl[1].start + x0)
            if key in used:
                continue
            kind, ady = classify_glyph(lab[sl] == i + 1, s)
            if kind == 'x' and hh > 1.4 * s:
                continue
            cands.append(dict(kind=kind, y=ya + sl[0].start + top + ady, l=max(0, xa) + sl[1].start + x0,
                              r=max(0, xa) + sl[1].stop + x0, key=key, h=hh))
        if not cands:
            continue
        hs = sorted(g, key=lambda h: h['y'])
        BIG = 1e6
        C = np.full((len(cands), len(hs)), BIG)
        for i, c in enumerate(cands):
            for j, h in enumerate(hs):
                dy = abs(c['y'] - h['y']) / (s / 2)          # half-spaces
                if dy <= 1.1 and c['r'] <= h['l'] + 0.3 * s:
                    C[i, j] = dy + 0.05 * (h['l'] - c['r']) / s
        r_, c_ = linear_sum_assignment(C)
        for i, j in zip(r_, c_):
            if C[i, j] < BIG:
                hs[j]['det'] = cands[i]['kind']
                hs[j]['det_box'] = [cands[i]['l'], cands[i]['r']]
                used.add(cands[i]['key'])
        for i, c in enumerate(cands):
            if c['key'] not in used and c['kind'] != '?':
                # an accidental glyph no head claims: worth a look in review
                for h in g:
                    h.setdefault('acc_unmatched', 0)
                    h['acc_unmatched'] += 1


# ----------------------------------------------------------------------------- ties
def arc_between(nl, top, x0, xa, xb, yc, s, boxes, need_left=None, need_right=None):
    depth = min(4.5 * s, 2.2 * s + 0.08 * (xb - xa))
    ya, yb = int(yc - depth - top), int(yc + depth - top)
    ca, cb = int(xa - x0), int(xb - x0)
    ya, ca = max(0, ya), max(0, ca)
    win = nl[ya:yb, ca:cb].copy()
    if win.size == 0:
        return None
    for (l, r, t_, b_) in boxes:
        win[max(0, int(t_ - top - ya)):max(0, int(b_ - top - ya)), max(0, int(l - x0 - ca)):max(0, int(r - x0 - ca))] = False
    vr = np.zeros(win.shape, dtype=np.int32)
    for c in range(win.shape[1]):
        col = win[:, c].astype(np.int8)
        d = np.diff(np.concatenate([[0], col, [0]]))
        for a, b2 in zip(np.where(d == 1)[0], np.where(d == -1)[0]):
            vr[a:b2, c] = b2 - a
    win[vr >= 1.2 * s] = False
    joined = ndi.binary_dilation(win, structure=np.ones((3, 3)), iterations=2)
    lab, n = ndi.label(joined)
    lab = lab * win
    best = None
    for i, sl in enumerate(ndi.find_objects(lab)):
        if sl is None:
            continue
        m = lab[sl] == i + 1
        cols_any = np.where(m.any(axis=0))[0]
        if len(cols_any) == 0:
            continue
        w = cols_any[-1] - cols_any[0] + 1
        rows_any = np.where(m.any(axis=1))[0]
        h = rows_any[-1] - rows_any[0] + 1
        if w < 1.2 * s or h < 0.12 * s or h > 2.6 * s:
            continue
        if m.sum() / w > 0.45 * s:
            continue
        ys = []
        for c in (cols_any[0], cols_any[0] + w // 2, cols_any[-1]):
            rr = np.where(m[:, c])[0]
            if not len(rr):
                near = [cc for cc in range(max(0, c - 3), min(m.shape[1], c + 4)) if m[:, cc].any()]
                rr = np.where(m[:, near[0]])[0] if near else rr
            ys.append(rr.mean() if len(rr) else np.nan)
        if np.isnan(ys).any() or abs(ys[1] - (ys[0] + ys[2]) / 2) < 0.12 * s:
            continue
        L = sl[1].start + cols_any[0] + ca + x0; R = sl[1].start + cols_any[-1] + 1 + ca + x0
        if need_left and not (need_left[0] <= L <= need_left[1]):
            continue
        if need_right and not (need_right[0] <= R <= need_right[1]):
            continue
        best = (L, R)
    return best


def detect_ties(res, notes, all_heads, t, s):
    """tie = arc from a note to the next same-position note of the same voice (per chord note)"""
    nl, top, x0 = res['nl'], res['top'], int(t['x0'])
    boxes = [(h['l'] - 0.15 * s, h['r'] + 0.15 * s, h['y'] - 0.7 * s, h['y'] + 0.7 * s) for h in all_heads]
    for n in notes:
        n['tie_prev'] = False
        n['tie_next_open'] = False
    by_group = {}
    for n in notes:
        by_group.setdefault(n['group'], []).append(n)
    gids = sorted(by_group, key=lambda g: min(n['x'] for n in by_group[g]))
    for k, gid in enumerate(gids):
        for a in by_group[gid]:
            nxt = None
            for gid2 in gids[k + 1:]:
                cand = [b2 for b2 in by_group[gid2] if b2['voice'] == a['voice']]
                if cand:
                    nxt = [b2 for b2 in cand if b2['pos'] == a['pos']]
                    break
            if not nxt:
                continue
            b2 = nxt[0]
            if b2['x'] - a['x'] < 1.0 * s:
                continue
            span = arc_between(nl, top, x0, a['l'] - 0.5 * s, b2['r'] + 0.5 * s, a['y'], s, boxes,
                               need_left=(a['x'] - 0.6 * s, a['r'] + 1.3 * s), need_right=(b2['l'] - 1.3 * s, b2['x'] + 0.6 * s))
            if span and (span[1] - span[0]) >= 0.5 * (b2['x'] - a['x']):
                b2['tie_prev'] = True
    if notes:
        first = by_group[gids[0]]
        for f in first:
            span = arc_between(nl, top, x0, t['x0'] + 1.5 * s, f['r'] + 0.3 * s, f['y'], s, boxes,
                               need_left=(t['x0'], f['l'] - 1.5 * s), need_right=(f['l'] - 1.3 * s, f['x'] + 0.6 * s))
            if span:
                f['tie_prev'] = True; f['tie_cross'] = True
        for e in by_group[gids[-1]]:
            span = arc_between(nl, top, x0, e['l'] - 0.5 * s, t['x1'] + 2, e['y'], s, boxes,
                               need_left=(e['x'] - 0.6 * s, e['r'] + 1.3 * s), need_right=(t['x1'] - 2.5 * s, t['x1'] + 5))
            if span:
                e['tie_next_open'] = True


# ----------------------------------------------------------------------------- spelling
def spell_staff(job, t, notes, bars, carry=None):
    """music.spell over the staff (two passes: rules, then tie continuations take their source's pitch);
    carry = {(voice, step, octave): alter} of notes tied over the previous system break of this part."""
    for n in notes:
        clef = clef_at(t, n['x'])
        n['letter'], n['octave'] = music.diatonic(clef, n['pos'])
        n['clef'], n['key'] = clef, key_at(t, n['x'])
        n['meas'] = int(np.searchsorted(bars, n['x']))
    gx = {}
    for n in notes:
        gx[n['group']] = min(gx.get(n['group'], 1e9), n['x'])
    items = [dict(measure=n['meas'], onset=gx[n['group']], step=n['letter'], octave=n['octave'], key=n['key'],
                  printed=music.PRINTED.get(n.get('det')) if n.get('det') not in (None, '?') else None, tie_from=None)
             for n in notes]
    res = music.spell(items, lambda it: it['key'], job['accidental_scope'])
    for n, (alt, why) in zip(notes, res):
        n['alter'], n['why'] = alt, why
    last = {}
    for n in sorted(notes, key=lambda n: (gx[n['group']], n['pos'])):
        k = (n['voice'], n['letter'], n['octave'])
        if n.get('tie_prev'):
            src = last.get(k)
            if src is None and carry:
                src = carry.get(k)
            if src is None:
                n['tie_prev'] = False          # nothing to tie from (different staff position): slur, not tie
                n['tie_rejected'] = True
            elif n.get('det') in (None, '?'):
                n['alter'], n['why'] = src, 'tie'
            elif music.PRINTED.get(n['det']) != src:
                n['why'] = 'tie-conflict'
        last[k] = n['alter']
    for n in notes:
        n['pitch'] = music.pitch_str(n['letter'], n['alter'], n['octave'])
        n['midi'] = music.midi_number(n['letter'], n['octave'], n['alter'])


def run(job, parts=None, only=None):
    staves = json.load(open(wpath(job, 'staves.json')))
    out, carry = [], {}
    for t in iter_targets(job, staves, parts):
        if only and f"{t['page']}:{t['idx']}" not in only and f"{t['part']}:{t['page']}:{t['idx']}" not in only:
            continue
        b = load_binary(job, t['page'])
        res = detect_staff(b, t)
        res['page'] = t['page']
        s = res['s']
        heads = classify(b, t, res, load_template(job, s))
        groups = group_chords(b, heads, s)
        for h in heads:
            h['beams'] = beam_count(b, h['stem'] or h.get('gstem'), h['stem_tip'], h['stem_x'], s) if h['stem'] else 0
            h['dots'] = dot_count(res['nl'], h, s, res['top'], int(t['x0']))
        nv = assign_voices(groups, t, s)
        find_accidentals(res, groups, t, s)
        notes = select(groups, t)
        detect_ties(res, notes, heads, t, s)
        spell_staff(job, t, notes, res['bars'], carry.get(t['part']))
        carry[t['part']] = {(n['voice'], n['letter'], n['octave']): n['alter'] for n in notes if n.get('tie_next_open')}
        S_ = sid(t)
        for n in notes:
            n['id'] = f"{S_}@x{int(round(n['x']))}p{n['pos']}"
            for k in ('stem_alt',):
                n.pop(k, None)
        rec = {k: t[k] for k in ('part', 'idx', 'page', 'staff', 'lines', 'x0', 'x1', 'clef', 'key', 'key_changes',
                                 'clef_changes', 'tonic', 'mode', 'label', 'chord', 'voice')}
        rec.update(sid=S_, s=s, segs=res['segs'], bars=res['bars'], notes=notes, voices=nv, xmin=res['xmin'],
                   rejected=[dict(x=q['x'], y=q['y'], w=q['w'], h=q['h']) for q in res['blobs']
                             if not q.get('ok') and q['w'] >= 0.9 * s and q['h'] >= 0.6 * s])
        out.append(rec)
        nch = sum(1 for g in groups if len(g) >= 3)
        print(f"{t['part']} p{t['page']} #{t['idx']}: {len(notes)} notes in {len(set(n['group'] for n in notes))} chords/notes "
              f"({nch} chords of 3+), voices={nv}, {sum(1 for n in notes if n.get('det') in ('#', 'b', 'n', 'x'))} accidentals, "
              f"{sum(1 for n in notes if n.get('tie_prev'))} tie continuations, {len(res['bars'])} barlines")
    return out


def make_template(job, page, x, y):
    b = load_binary(job, page)
    staves = json.load(open(wpath(job, 'staves.json')))[str(page)]
    st = min(staves, key=lambda q: abs((q['lines'][0] + q['lines'][4]) / 2 - y))
    s = float(np.mean(np.diff(st['lines'])))
    hh, hw = int(0.8 * s), int(0.95 * s)
    win = b[y - int(s):y + int(s), x - int(1.2 * s):x + int(1.2 * s)]
    holes = ndi.binary_fill_holes(win) & ~win
    lab, n = ndi.label(holes)
    if n:
        k = max(range(n), key=lambda i: (lab == i + 1).sum())
        cy, cx = ndi.center_of_mass(lab == k + 1)
        y, x = int(round(y - int(s) + cy)), int(round(x - int(1.2 * s) + cx))
    tpl = b[y - hh:y + hh + 1, x - hw:x + hw + 1]
    np.save(wpath(job, 'tpl_hollow.npy'), tpl)
    json.dump({'s': s, 'page': page, 'x': x, 'y': y}, open(wpath(job, 'tpl_hollow.json'), 'w'))
    print('template saved', tpl.shape, 'centred at', x, y)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--parts', default=''); ap.add_argument('--only', default='')
    ap.add_argument('--out', default='notes_auto.json')
    ap.add_argument('--make-template', nargs=3, type=int, metavar=('PAGE', 'X', 'Y'))
    a = ap.parse_args()
    job = load_job(a.job)
    if a.make_template:
        make_template(job, *a.make_template)
        return
    if not os.path.exists(wpath(job, 'staves.json')):
        die('run staves.py first')
    parts = [p.strip() for p in a.parts.split(',') if p.strip()] or None
    only = set(x.strip() for x in a.only.split(',') if x.strip()) or None
    out = run(job, parts, only)
    path = wpath(job, a.out)
    if only and os.path.exists(path):
        old = {r['sid']: r for r in json.load(open(path))}
        for r in out:
            old[r['sid']] = r
        out = sorted(old.values(), key=lambda r: (list(job['parts']).index(r['part']), r['page'], r['idx']))
    write_json_atomic(path, out)
    print('notes:', sum(len(r['notes']) for r in out), '->', path)


if __name__ == '__main__':
    main()
