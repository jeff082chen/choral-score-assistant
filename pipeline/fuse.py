#!/usr/bin/env python3
"""Fuse two OMR readings (Audiveris, homr) of a job into one reading per staff and bar, on the physical layout.

usage: fuse.py JOB.json [--pages 3-12] [--out work/fused.json]

Needs, in the job's work directory: pages/p-NNN.png, staves.json (staves.py), omr/audiveris/p-NNN/*.mxl + *.omr
and omr/homr/p-NNN/*.musicxml (omr.py run --engine audiveris | homr). No language model is used here.

What is decided by rule:
- staves and systems come from the page image: five-line staves (staves.py), and two neighbouring staves are in
  one system when the system's left barline joins them;
- each engine's notes are placed on those staves by position (Audiveris: its own staff geometry; homr: the image
  position it writes next to each note), so a staff one engine missed shifts nothing;
- every staff of a system has the same bars, and every staff of a bar has the same length: the bar length is the
  most common length among all readings of that bar, and a reading whose length differs is invalid;
- where the engines agree the reading is accepted; where they differ and exactly one is valid, that one is taken;
  what is left is settled by which engine the other staves' notes support (doubling), then by a fixed preference,
  and is marked 'uncertain' for an optional later check.
"""
import argparse, collections, glob, json, os, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', 'skill', 'scripts')
sys.path[:0] = [HERE, SCRIPTS]
import mxl

THR = 0.95
PREFER = 'homr'          # fixed preference when no rule decides


def mid_y(st):
    return st['lines'][2]


def group_systems(img, staves):
    """indices of staves per system: neighbours are joined when ink runs down the left edge between them"""
    import cv2
    _, binimg = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    systems, cur = [], [0] if staves else []
    for j in range(len(staves) - 1):
        a, b = staves[j], staves[j + 1]
        sp = a['spacing']
        y0, y1 = int(a['lines'][4] + sp), int(b['lines'][0] - sp)
        joined = False
        if y1 > y0:
            # a vertical line that runs through the whole gap, at or left of where the two staves begin
            xa = max(0, int(min(s['x0'] for s in staves) - 3 * sp)); xb = int(max(a['x0'], b['x0']) + 3 * sp)
            win = (binimg[y0:y1, xa:xb] == 0).astype('uint8')
            if win.size:
                k = max(3, int(sp / 4))
                cols = cv2.blur(win.mean(axis=0).reshape(1, -1).astype('float32'), (1, 1))[0]
                run = cv2.dilate(win, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1))).mean(axis=0)
                joined = float(run.max()) > 0.9
        if joined:
            cur.append(j + 1)
        else:
            systems.append(cur); cur = [j + 1]
    if cur:
        systems.append(cur)
    return systems, binimg


def image_barlines(binimg, sts):
    """x of the bar lines of one system, from the image: a bar line crosses every staff from its top line to its
    bottom line at the same x (a stem does that on one staff at most). -> extents [(xa, xb)] of the bars"""
    import numpy as np
    x0 = int(min(s['x0'] for s in sts)); x1 = int(max(s['x1'] for s in sts))
    sp = sts[0]['spacing']
    votes = np.zeros(x1 - x0 + 1)
    for s in sts:
        top, bot = int(round(s['lines'][0])), int(round(s['lines'][4]))
        col = (binimg[top:bot + 1, x0:x1 + 1] == 0).mean(axis=0) >= THR
        k = max(1, int(sp * 0.3))
        votes += np.convolve(col, np.ones(2 * k + 1), 'same') > 0
    hit = np.where(votes >= max(2, 0.7 * len(sts)) if len(sts) > 1 else votes >= 1)[0]
    xs = []
    for x in hit:
        if xs and x - xs[-1][-1] <= 1.2 * sp:
            xs[-1].append(x)
        else:
            xs.append([x])
    bl = [x0 + (g[0] + g[-1]) / 2 for g in xs]
    bl = [x for x in bl if x - x0 > 3 * sp]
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


def undot(gray, events, L, sp):
    """A reading that overfills its bar and fills it exactly once the dots the image does not show are taken off
    is read without them (homr gives a dot to some notes that have none, cross noteheads above all).
    -> the events, changed or as they were"""
    if not events or len({e.get('voice') for e in events}) > 1 or sum(e['dur'] for e in events) <= L:
        return events
    out, t = [], F(0)
    for e in sorted(events, key=lambda e: e['onset']):
        d = e['dur']
        if not e['rest'] and e.get('pos') and d.numerator == 3 and d.denominator & (d.denominator - 1) == 0 \
                and dot_seen(gray, e['pos'][0], e['pos'][1], sp) is False:
            d = d * 2 / 3
        out.append(dict(e, onset=t, dur=d)); t += d
    return out if t == L else events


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
    return any(c[1][0] < sc[0] and c[1][1] < sc[1] for c in dots) or any(c[1][0] > sc[0] and c[1][1] > sc[1] for c in dots)


def staff_vote(per_staff):
    """per_staff: one set of values per staff -> Counter(value -> number of staves showing it)"""
    return collections.Counter(v for vals in per_staff for v in set(vals))


def top(votes, prefer):
    """the value most staves show; among equals the preferred one, else the largest"""
    best = max(votes.values())
    tied = [v for v, k in votes.items() if k == best]
    return prefer if prefer in tied else max(tied)


def nearest_staff(staves, y, tol=3.0):
    j = min(range(len(staves)), key=lambda k: abs(mid_y(staves[k]) - y))
    return j if abs(mid_y(staves[j]) - y) <= tol * staves[j]['spacing'] else None


def notes_of(events, shift=0):
    return frozenset((e['onset'], e['dur'], s, a, o + shift) for e in events if not e['rest'] for s, a, o in e['pitches'])


def fill_of(events):
    return max([e['onset'] + e['dur'] for e in events], default=F(0))


AUD_VARIANT = ''      # which Audiveris reading fuse_page uses: the directory work/omr/audiveris<AUD_VARIANT>


def aud_dir(job_work, page):
    """Audiveris may have read a page several times: as it is (omr/audiveris), straightened (omr/audiveris-rect,
    only for pages staves.py found bent) and looking for cross noteheads (omr/audiveris-heads). AUD_VARIANT says
    which one this pass uses; a page that reading does not have is taken from the usual ones."""
    for v in (AUD_VARIANT, '', '-rect'):
        d = os.path.join(job_work, 'omr', 'audiveris' + v, f'p-{page:03d}')
        if glob.glob(os.path.join(d, '*.mxl')):
            break
    return d


RANK = {'repeat-sign': 1, 'agree': 0, 'rule-key': 1, 'rule-length': 1, 'rule-doubling': 2, 'single': 3, 'prior': 4, 'single-invalid': 5, 'missing': 6}


def cross(staff):
    """-> per bar of a staff in one system: are its notes sounds without pitch, drawn with crosses for heads
    (cross_head)? Two such heads that are half the bar's notes or more say so; a bar with fewer notes to judge
    (a single stroke, a 'repeat the bar before' sign) goes with the bar before it."""
    out = []
    for b in staff['bars']:
        k, m = b.get('heads') or (0, 0)
        out.append(k >= 2 and k * 2 >= m if m >= 2 else bool(k == m and out and out[-1]))
    return out


def merge(main, alt, heads=False):
    """Two fusions of the same pages that differ only in which Audiveris reading was used. Audiveris reads bent
    pages better when they are straightened and flat pages better as they are, and no measure of the bend
    separates the two cases reliably, so both readings are made and each bar takes the fusion in which it was
    decided on better evidence (both engines agree > a rule decided > one engine only > fixed preference). The
    second Audiveris reading therefore counts only where it is confirmed by homr or by a rule; ties keep `main`.
    `heads`: the second reading looked for cross noteheads; in a bar of such notes it knows more and also wins a tie.
    A page whose systems or bar columns differ between the two is taken whole from the fusion with more agreeing bars."""
    by_page = collections.defaultdict(lambda: ([], []))
    for k, f in enumerate((main, alt)):
        for s in f['systems']:
            by_page[s['page']][k].append(s)
    out = []; note = collections.Counter()
    for page in sorted(by_page):
        m, a = by_page[page]
        same = len(m) == len(a) and all(x['ncol'] == y['ncol'] and len(x['staves']) == len(y['staves']) for x, y in zip(m, a))
        if not same:
            agree = [sum(b['status'] == 'agree' for s in f for st in s['staves'] for b in st['bars']) for f in (m, a)]
            out += a if agree[1] > agree[0] else m
            note['pages_taken_whole_from_' + ('alt' if agree[1] > agree[0] else 'main')] += 1
            continue
        for x, y in zip(m, a):
            for sx, sy in zip(x['staves'], y['staves']):
                for i, (bx, by, cr) in enumerate(zip(sx['bars'], sy['bars'], cross(sx))):
                    if RANK.get(by['status'], 9) < RANK.get(bx['status'], 9) + (heads and cr):
                        sx['bars'][i] = dict(by, audiveris_page='alt'); note['bars_from_alt'] += 1
            out.append(x)
    return dict(main, systems=out, merge=dict(note))


def read_audiveris(job_work, page, staves):
    """-> {staff index: dict(clef, system_key, bars=[events], extents=[(xa, xb)] | None, kind)}"""
    import omr
    d = aud_dir(job_work, page)
    mx = sorted(glob.glob(os.path.join(d, '*.mxl'))); om = glob.glob(os.path.join(d, '*.omr'))
    if not mx or not om:
        return {}
    parts = mxl.read(mx[0])
    sheet = omr.read_omr_sheet(om[0])
    out = {}
    per_sys = []                      # per part: measures split at system breaks
    for p in parts:
        runs, cur = [], []
        for m in p['measures']:
            if m['new_system'] and cur:
                runs.append(cur); cur = []
            cur.append(m)
        runs.append(cur); per_sys.append(runs)
    for sid, st in sheet['staves'].items():
        xm = (st['left'] + st['right']) / 2
        ys = omr.staff_line_y(st['lines'], xm)
        j = nearest_staff(staves, ys[2], 1.5)
        pi = st['logical'] - 1
        if j is None or pi >= len(parts) or st['system'] >= len(per_sys[pi]):
            continue
        ms = per_sys[pi][st['system']]
        stacks = sheet['stacks'][st['system']]
        k = str(st['staff'])
        bars = [[e for e in m['events'] if e['staff'] == k] for m in ms]
        clef = ms[0]['clefs'].get(k)
        out[j] = dict(clef=clef, bars=bars, lengths=[m['length'] for m in ms], system=st['system'],
                      extents=[(s['left'], s['right']) for s in stacks] if len(stacks) == len(ms) else None,
                      kind='keyboard' if parts[pi]['staves'] > 1 else 'single',
                      repeats=[(m['repeat_start'], m['repeat_end'], m['endings']) for m in ms],
                      time=[m['time'] for m in ms], tempo=[m['tempo'] for m in ms], key=ms[0]['key'],
                      again=[m['again'] for m in ms])
    return out


def read_homr(job_work, page, staves):
    """-> {staff index: dict(clef, events=[event with pos, bar id], kind)}"""
    d = os.path.join(job_work, 'omr', 'homr', f'p-{page:03d}')
    mx = sorted(glob.glob(os.path.join(d, '*.musicxml')))
    if not mx:
        return {}
    out = {}
    for pi, p in enumerate(mxl.read(mx[0])):
        lines = collections.defaultdict(list)            # staff number -> segments
        for mi, m in enumerate(p['measures']):
            for e in m['events']:
                if e['pos'] is None:
                    continue
                e = dict(e, bar=(pi, mi), clef=m['clefs'].get(e['staff']), repeat=(m['repeat_start'], m['repeat_end']), endings=m['endings'], key=m['key'],
                         mlen=m['length'])
                segs = lines[e['staff']]
                if not segs or e['pos'][0] < max(x['pos'][0] for x in segs[-1]) - 0.2 * (staves[0]['x1'] - staves[0]['x0']):
                    segs.append([])
                segs[-1].append(e)
        for k, segs in lines.items():
            for seg in segs:
                ys = sorted(e['pos'][1] for e in seg)
                j = nearest_staff(staves, ys[len(ys) // 2], 4.5)
                if j is None:
                    continue
                o = out.setdefault(j, dict(events=[], clef=None, kind=None))
                o['events'] += seg
                o['clef'] = o['clef'] or seg[0]['clef']
    return out


def homr_bars(events, extents, own=False):
    """events of one staff -> one list per bar column, by x; onsets are homr's own when the column holds exactly one
    homr measure, else rebuilt by adding durations per voice"""
    cols = [[] for _ in extents]
    ids = sorted({e['bar'] for e in events})

    def column(x):
        return next((i for i, (xa, xb) in enumerate(extents) if xa <= x < xb), None)
    if len(ids) == len(extents):
        # homr counts the same bars: a note belongs to the measure homr put it in, and positions only say which
        # column a measure is (one note's position can be far off, or fall on either side of a bar line)
        # The positions decide against the count only through measures with three notes or more: homr's place for a
        # single long note can be a whole bar off, and one or two such places are no evidence against an equal count.
        xs = {i: sorted(e['pos'][0] for e in events if e['bar'] == i) for i in ids}
        if own or all(column(xs[i][len(xs[i]) // 2]) == k for k, i in enumerate(ids) if len(xs[i]) >= 3):
            for e in events:
                cols[ids.index(e['bar'])].append(e)
            return cols
    for e in events:
        for i, (xa, xb) in enumerate(extents):
            if xa <= e['pos'][0] < xb:
                cols[i].append(e); break
    out = []
    for evs in cols:
        if len({e['bar'] for e in evs}) > 1:
            t = collections.defaultdict(F); fixed = []
            for e in sorted(evs, key=lambda e: e['pos'][0]):
                fixed.append(dict(e, onset=t[e['voice']])); t[e['voice']] += e['dur']
            evs = fixed
        out.append(evs)
    return out


def own_extents(events, st):
    """bar extents from homr's own measures (used when Audiveris gives none for the system)"""
    by = collections.OrderedDict()
    for e in sorted(events, key=lambda e: e['pos'][0]):
        by.setdefault(e['bar'], []).append(e['pos'][0])
    xs = list(by.values())
    cuts = [st['x0']] + [(max(xs[i]) + min(xs[i + 1])) / 2 for i in range(len(xs) - 1)] + [st['x1'] + 1]
    return list(zip(cuts[:-1], cuts[1:]))


def audiveris_staves(job_work, page):
    """the staves Audiveris found, as staves.json records (to add a staff the image detector missed)"""
    import omr
    om = glob.glob(os.path.join(aud_dir(job_work, page), '*.omr'))
    if not om:
        return []
    try:
        sheet = omr.read_omr_sheet(om[0])
    except Exception:
        return []
    out = []
    for st in sheet['staves'].values():
        ys = omr.staff_line_y(st['lines'], (st['left'] + st['right']) / 2)
        out.append(dict(lines=ys, x0=st['left'], x1=st['right'], spacing=(ys[4] - ys[0]) / 4, added_from='audiveris'))
    return out


def fuse_page(job_work, page, staves_all, octave_votes, shifts):
    import cv2
    staves = sorted(staves_all, key=mid_y)
    for extra in audiveris_staves(job_work, page):
        # a five-line staff an engine measured where the image detector found none
        if staves and all(abs(mid_y(extra) - mid_y(s)) > 2.5 * s['spacing'] for s in staves):
            staves.append(extra)
    staves = sorted(staves, key=mid_y)
    # staves.json is measured on the straightened page when staves.py made one (x is the same in both)
    rect = os.path.join(job_work, 'rect', f'p-{page:03d}.png')
    img = cv2.imread(rect if os.path.exists(rect) else os.path.join(job_work, 'pages', f'p-{page:03d}.png'), 0)
    A = read_audiveris(job_work, page, staves)
    H = read_homr(job_work, page, staves)
    systems = []
    groups, binimg = group_systems(img, staves)
    # Some scores draw no line down the left edge between the voices and the keyboard. Two neighbouring groups
    # are still one system when their bar lines stand at the same places and they are no further apart than
    # staves inside a system are.
    merged = []
    for idx in groups:
        if merged:
            up = merged[-1]
            e1 = image_barlines(binimg, [staves[j] for j in up]); e2 = image_barlines(binimg, [staves[j] for j in idx])
            sp = staves[idx[0]]['spacing']
            gap = staves[idx[0]]['lines'][0] - staves[up[-1]]['lines'][4]
            inner = [staves[b]['lines'][0] - staves[a]['lines'][4] for g in (up, idx) for a, b in zip(g, g[1:])]
            # bar lines inside the line (the left edge is not one); one may be missed in either group
            b1, b2 = sorted(([a for a, _ in e[1:]] for e in (e1 or [], e2 or [])), key=len)
            same = sum(any(abs(x - y) <= 0.6 * sp for y in b2) for x in b1)
            if len(b1) >= 3 and same == len(b1) and len(b2) - len(b1) <= 1 and inner and gap <= 1.3 * max(inner):
                merged[-1] = up + idx; continue
        merged.append(list(idx))
    groups = merged
    for si, idx in enumerate(groups):
        # bar columns of the system
        ext = None; conflict = None; own = False
        cands = collections.Counter(tuple(A[j]['extents']) for j in idx if j in A and A[j]['extents'])
        if cands:
            ext = list(cands.most_common(1)[0][0])
        h_counts = collections.Counter(len({e['bar'] for e in H[j]['events']}) for j in idx if j in H)
        if h_counts:
            n = h_counts.most_common(1)[0][0]
            ref = next(j for j in idx if j in H and len({e['bar'] for e in H[j]['events']}) == n)
            ext_h = own_extents(H[ref]['events'], staves[ref])
            if ext is None:
                ext = ext_h; own = True
            elif len(ext_h) != len(ext):
                # the engines count the bars of this system differently: count the bar lines in the image
                ext_i = image_barlines(binimg, [staves[j] for j in idx])
                ni = len(ext_i) if ext_i else None
                singles = [len({e['bar'] for e in H[j]['events']}) for j in idx if j in H and not (j in A and A[j]['kind'] == 'keyboard')]
                singles = [n for n in singles if n == collections.Counter(singles).most_common(1)[0][0]] if len(singles) > 3 else singles
                note = f'bar count: audiveris {len(ext)}, homr {len(ext_h)}, image {ni}'
                # homr reads every staff on its own: three or more staves with the same count are independent
                # observations; otherwise the image count decides between the two engines
                if (len(singles) >= 3 and len(set(singles)) == 1) or ni == len(ext_h):
                    ext = ext_h; own = True
                conflict = note + f' -> kept {len(ext)}'
        if own:
            # homr gives no bar lines: own_extents puts them between its notes. Where the image shows as many bars,
            # the bar lines measured there are the exact ones.
            ext_i = image_barlines(binimg, [staves[j] for j in idx])
            if ext_i and len(ext_i) == len(ext):
                ext = ext_i
        if ext is None:
            # no engine read this system. Dropping it would shift every later bar number, so its bars are kept
            # as empty bars, counted from the bar lines in the image.
            ext = image_barlines(binimg, [staves[j] for j in idx])
            if not ext:
                continue
            ext = [list(e) for e in ext]
            conflict = f'no engine read this system: {len(ext)} bars counted in the image and left empty'
        ncol = len(ext)
        rows = []
        for pos, j in enumerate(idx):
            a = A.get(j); h = H.get(j)
            a_bars = a['bars'] if a and len(a['bars']) == ncol else None
            h_bars = homr_bars(h['events'], ext, own) if h else None
            slot = (page, si, pos)
            # a bar the image shows to hold only the sign 'repeat the bar before' has no reading of its own: what the
            # engines make of the sign (nothing, a rest, made-up notes) is set aside, and the bar is filled from the
            # bar before it (repeat_signs)
            st = staves[j]
            sign = [repeat_glyph(img, st['lines'][0], st['lines'][4], xa, xb, st['spacing']) for xa, xb in ext]
            if any(sign):
                a_bars = a_bars and [[] if g else b for b, g in zip(a_bars, sign)]
                h_bars = h_bars and [[] if g else b for b, g in zip(h_bars, sign)]
            rows.append(dict(staff=j, slot=slot, a=a, h=h, a_bars=a_bars, h_bars=h_bars, sign=sign))
        sysrec = dict(page=page, system=si, ncol=ncol, staves=[], lengths=[], repeats=[], endings=[], conflicts=[])
        if conflict:
            sysrec['conflicts'].append(conflict)
        # What belongs to the whole system (the length of a bar, the key, a fermata) is decided by the staves
        # together: each staff gives one vote to every value one of its readings shows, the value most staves show
        # wins (staff_vote). One engine's mistake repeated on several staves then counts once per staff, and a staff
        # where either engine is right supports the right value.
        col_votes = [staff_vote([{fill_of(bars[c]) for bars in (r['a_bars'], r['h_bars']) if bars and bars[c] and notes_of(bars[c])}
                                 for r in rows]) for c in range(ncol)]
        # among lengths that equally many staves show, the one homr reads (the engine that is right more often)
        h_len = [collections.Counter(fill_of(r['h_bars'][c]) for r in rows if r['h_bars'] and r['h_bars'][c] and notes_of(r['h_bars'][c]))
                 for c in range(ncol)]
        h_len = [x.most_common(1)[0][0] if x else None for x in h_len]
        # the system's usual length: the one most of its bars have
        usual = collections.Counter(top(v, h_len[c]) for c, v in enumerate(col_votes) if v).most_common(1)
        usual = usual[0][0] if usual else F(0)
        for c in range(ncol):
            # the prevailing bar length holds wherever two staves show it (an engine that drops or adds a note does so
            # on many staves at once, so the count alone can mislead); only where they do not, the bar has another
            # length (change of metre, pickup) and the staves vote
            v = col_votes[c]
            L = usual if not v or v[usual] >= 2 else top(v, usual if v[usual] == max(v.values()) else h_len[c])
            sysrec['lengths'].append(L)
            rs = re_ = 0
            for r in rows:
                if r['a'] and r['a_bars']:
                    rs += r['a']['repeats'][c][0]; re_ += r['a']['repeats'][c][1]
                if r['h_bars'] and r['h_bars'][c]:
                    rs += r['h_bars'][c][0]['repeat'][0]; re_ += r['h_bars'][c][-1]['repeat'][1]
            sysrec['repeats'].append((rs, re_))
            # endings (volta brackets) that an engine sees starting over this bar, by number
            ends = {n for r in rows if r['a'] and r['a_bars'] for n, t in r['a']['repeats'][c][2] if t == 'start'} | \
                   {n for r in rows if r['h_bars'] and r['h_bars'][c] for e in r['h_bars'][c] for n, t in e.get('endings', ()) if t == 'start'}
            sysrec['endings'].append(sorted(ends))
        for r in rows:
            shift = shifts.get(r['slot'], 0) if shifts is not None else 0
            a_oct = r['a']['clef'][2] if r['a'] and r['a']['clef'] else None
            bars = []
            for c in range(ncol):
                L = sysrec['lengths'][c]
                ea = r['a_bars'][c] if r['a_bars'] else None
                eh = r['h_bars'][c] if r['h_bars'] else None
                if eh is not None and shift:
                    eh = [dict(e, pitches=[(s, al, o + shift) for s, al, o in e['pitches']]) for e in eh]
                # Audiveris misses the small 8 of an octave clef on some pages, or the whole clef (its notes are then
                # at written pitch): bring those to the slot's usual reading
                da = shift - (a_oct or 0) if shifts is not None and r['slot'] in shifts else 0
                if ea is not None and da:
                    ea = [dict(e, pitches=[(s, al, o + da) for s, al, o in e['pitches']]) for e in ea]
                if eh is not None and not eh and ea:
                    eh = None                       # homr has nothing in this bar: no reading, not an empty one
                hk = collections.Counter(e['key'] for e in eh if e.get('key') is not None).most_common(1) if eh else None
                if eh:
                    eh = undot(img, eh, L, staves[r['staff']]['spacing'])
                heads = [x for x in (cross_head(img, e['pos'][0], e['pos'][1], staves[r['staff']]['spacing'])
                                     for e in eh or [] if not e['rest'] and e.get('pos')) if x is not None]
                bars.append(dict(a=ea, h=eh, L=L, hkey=hk[0][0] if hk else None, heads=(sum(heads), len(heads)),
                                 again=bool(r['sign'][c] or r['a_bars'] and r['a']['again'][c]), sign=r['sign'][c]))
            ca, ch = (r['a'] or {}).get('clef'), (r['h'] or {}).get('clef')
            clef = ca or ch
            kinds = {x['kind'] for x in (r['a'], r['h']) if x and x['kind']}
            key = r['a']['key'] if r['a'] else (r['h']['events'][0]['key'] if r['h'] and r['h']['events'] else 0)
            sysrec['staves'].append(dict(staff=r['staff'], slot=r['slot'], clef=clef, bars=bars, key=key, a_oct=a_oct,
                                         clef_h=ch if ca and ch and ca[0] != ch[0] else None,
                                         shift=shift,
                                         kind='keyboard' if 'keyboard' in kinds else 'single',
                                         engines=[n for n, x in (('audiveris', r['a_bars']), ('homr', r['h_bars'])) if x],
                                         y=mid_y(staves[r['staff']]), x0=staves[r['staff']]['x0'],
                                         spacing=staves[r['staff']]['spacing'],
                                         top=staves[r['staff']]['lines'][0], bottom=staves[r['staff']]['lines'][4]))
        # a key signature that changes inside the line: Audiveris keeps the key of the line's start, homr reports the
        # change on each staff. From the first bar where most staves show another key up to the end of the line, every
        # staff carries that key.
        line_key = top(staff_vote([{st['key']} for st in sysrec['staves']]), None)
        keys = [staff_vote([{st['bars'][c]['hkey']} for st in sysrec['staves'] if st['bars'][c]['hkey'] is not None])
                for c in range(ncol)]
        keys = [top(v, line_key) if v and max(v.values()) * 2 > sum(v.values()) else None for v in keys]
        for c in range(ncol):
            later = [k for k in keys[c:] if k is not None]
            if keys[c] is not None and keys[c] != line_key and all(k == keys[c] for k in later):
                for st in sysrec['staves']:
                    for b in st['bars'][c:]:
                        b['key'] = keys[c]
                break
        for st in sysrec['staves']:
            for b in st['bars']:
                del b['hkey']
        sysrec['extents'] = ext
        times = collections.Counter(tuple(t) for r in rows if r['a'] and r['a_bars'] for t in r['a']['time'] if t)
        sysrec['time'] = list(times.most_common(1)[0][0]) if times else None
        systems.append(sysrec)
    return systems


def skeleton(events):
    return sorted((e['onset'], e['dur'], len(e['pitches'])) for e in events if not e['rest'])


def valid(events, L):
    return fill_of(events) == L or not notes_of(events)


def decide(system):
    """choose one reading per staff and bar; adds 'events', 'status', 'source' to every bar"""
    ncol = system['ncol']
    pending = []
    for c in range(ncol):
        for st in system['staves']:
            b = st['bars'][c]; L = b['L']
            ea, eh = b['a'], b['h']
            if not ea and not eh:           # no engine read a sign in this bar, not even a rest: unread, not silent
                b.update(events=[], status='missing', source=None, uncertain=True); continue
            if ea is None or eh is None:
                ev = ea if ea is not None else eh
                b.update(events=ev, status='single' if valid(ev, L) else 'single-invalid',
                         source='audiveris' if ea is not None else 'homr', uncertain=not valid(ev, L)); continue
            na, nh = notes_of(ea), notes_of(eh)
            if na == nh:
                src = 'audiveris' if valid(ea, L) or not valid(eh, L) else 'homr'
                b.update(events=ea if src == 'audiveris' else eh, status='agree', source=src); continue
            if b.get('key') is not None and {(t, d, s_, o) for t, d, s_, al, o in na} == {(t, d, s_, o) for t, d, s_, al, o in nh}:
                # same notes, other accidentals, in a bar after a key change only homr saw: Audiveris spelled the old key
                b.update(events=eh, status='rule-key', source='homr'); continue
            va, vh = valid(ea, L) and bool(na), valid(eh, L) and bool(nh)
            if va != vh:
                b.update(events=ea if va else eh, status='rule-length', source='audiveris' if va else 'homr'); continue
            # neither reading has notes that fill the bar: a whole-bar rest one engine saw stands against notes of the
            # other that do not add up (a rest sign taken for a note, notes made up on an empty staff)
            ra, rh = bool(ea) and not na, bool(eh) and not nh
            if ra != rh and not (va or vh):
                b.update(events=ea if ra else eh, status='rule-length', source='audiveris' if ra else 'homr'); continue
            pending.append((c, st))
    for c, st in pending:
        b = st['bars'][c]; ea, eh = b['a'], b['h']
        na, nh = notes_of(ea), notes_of(eh)
        # a note another staff has at the same moment supports the reading that holds it (voices are often doubled
        # by the accompaniment or by each other); only notes BOTH engines read on that other staff count, so that
        # one engine's misreading of the rhythm in several staves cannot support itself
        others = set()
        for o in system['staves']:
            ob = o['bars'][c]
            if o is st or ob['a'] is None or ob['h'] is None:
                continue
            for t, d, s_, al, _ in notes_of(ob['a']) & notes_of(ob['h']):
                others.add((t, s_, al))
        sa = sum((t, s_, al) in others for t, d, s_, al, o in na - nh)
        sh = sum((t, s_, al) in others for t, d, s_, al, o in nh - na)
        if sa != sh:
            b.update(events=ea if sa > sh else eh, status='rule-doubling', source='audiveris' if sa > sh else 'homr',
                     uncertain=True); continue
        b.update(events=ea if PREFER == 'audiveris' else eh, status='prior', source=PREFER, uncertain=True)


def tidy(system):
    """after the readings are chosen: drop marks that cannot be right, complete ties the engines give in part.
    -> counts of what was changed"""
    n = collections.Counter()
    # a fermata stops every part, so it stands on every staff, over notes and rests alike: one that fewer than half of them show
    # is an accent, a tenuto dash or a dynamic the engine took for one (the same vote of the staves as for bar length
    # and key)
    for c in range(system['ncol']):
        read = [st for st in system['staves'] if st['bars'][c].get('events')]
        have = [st for st in read if any(e.get('fermata') for e in st['bars'][c]['events'])]
        if have and len(have) * 2 < len(read):
            for st in have:
                b = st['bars'][c]
                b['events'] = [dict(e, fermata=False) for e in b['events']]; n['fermata dropped'] += 1
    # a bar with nothing but rests is silent for its whole length, whatever lengths the engines gave the rests
    for st in system['staves']:
        for b in st['bars']:
            evs = b.get('events') or []
            if evs and all(e['rest'] for e in evs) and b.get('L') and (len(evs) > 1 or F(evs[0]['dur']) != F(b['L'])):
                keep = next((e for e in evs if e.get('fermata')), evs[0])
                b['events'] = [dict(keep, onset=F(0), dur=F(b['L']), whole_rest=True)]; n['silent bar made whole'] += 1
    # A bar whose noteheads are crosses has no pitch (spoken rhythm, claps, percussion). Such a sound
    # is not held over, and the accents and slurs drawn over these notes are taken for ties by one engine or the
    # other: there a tie stands only where both engines read it.
    for st in system['staves']:
        for b, x in zip(st['bars'], cross(st)):
            if x:
                b['unpitched'] = True
                both = [{(F(e['onset']), F(e['dur'])) for e in b.get(k) or [] if not e['rest'] and any(e.get('ties') or [])} for k in 'ah']
                for i, e in enumerate(b.get('events') or []):
                    if not e['rest'] and any(e.get('ties') or []) and (F(e['onset']), F(e['dur'])) not in both[0] & both[1]:
                        b['events'][i] = dict(e, ties=[False] * len(e['pitches'])); n['tie over cross heads dropped'] += 1
    # Where both engines read the same notes, a tie that either of them saw is kept: each misses ties the other
    # sees far more often than it invents one. A tied note is not sung anew, though: where only Audiveris sees the
    # tie and a word begins under the note it leads to, the curve is a slur.
    def flags(evs):
        return {(F(e['onset']), F(e['dur']), tuple(p)): bool(t) for e in evs if not e['rest']
                for p, t in zip(e['pitches'], e.get('ties') or [False] * len(e['pitches']))}
    for st in system['staves']:
        seq = []                                      # notes of the comparable bars in order: [bar, event, pitch, a, h]
        for b in st['bars']:
            fa, fh, fe = (flags(b.get(k) or []) for k in ('a', 'h', 'events'))
            if not (b.get('a') and b.get('h') and b.get('events')) or not (set(fa) == set(fh) == set(fe)):
                seq.append(None); continue
            for i in sorted(range(len(b['events'])), key=lambda i: F(b['events'][i]['onset'])):
                e = b['events'][i]
                for k, pch in enumerate([] if e['rest'] else e['pitches']):
                    key = (F(e['onset']), F(e['dur']), tuple(pch))
                    seq.append([b, i, k, fa[key], fh[key]])
        for x in seq:
            if not x:
                continue
            b, i, k, a, h = x
            if a and not h and st.get('lyric_x'):
                e = b['events'][i]
                end = F(e['onset']) + F(e['dur'])
                c = st['bars'].index(b)
                src = b if end < F(b['L']) else st['bars'][c + 1] if c + 1 < len(st['bars']) else None
                at = end if end < F(b['L']) else F(0)
                tx = next((q['pos'][0] for q in (src.get('h') or [] if src else []) if q.get('pos') and not q['rest']
                           and F(q['onset']) == at), None)
                if tx is not None and any(abs(wx - tx) <= 1.5 * st['spacing'] for wx in st['lyric_x']):
                    a = False; n['slur with a new word, not a tie'] += 1
            want = (h and a) if b.get('unpitched') else (h or a)
            e = b['events'][i]
            ties = list(e.get('ties') or [False] * len(e['pitches']))
            if bool(ties[k]) != want:
                ties[k] = want
                b['events'][i] = dict(e, ties=ties); n['tie from the other engine'] += 1
    # a chord tied to the same chord: the engines often give the tie on one of its notes only
    for st in system['staves']:
        prev = {}                                     # voice -> (bar, index of its last event, its end on the system's timeline)
        t0 = F(0)
        for c, b in enumerate(st['bars']):
            evs = b.get('events') or []
            for i in sorted(range(len(evs)), key=lambda i: F(evs[i]['onset'])):
                e = evs[i]
                if e['rest']:
                    prev.pop(e.get('voice'), None); continue
                on = t0 + F(e['onset'])
                p = prev.get(e.get('voice'))
                if p and p[2] == on:
                    q = p[0]['events'][p[1]]
                    if (len(q['pitches']) > 1 and sorted(map(tuple, q['pitches'])) == sorted(map(tuple, e['pitches']))
                            and any(q.get('ties') or []) and not all(q['ties'])):
                        p[0]['events'][p[1]] = dict(q, ties=[True] * len(q['pitches'])); n['chord tie completed'] += 1
                prev[e.get('voice')] = (b, i, on + F(e['dur']))
            t0 += F(b['L']) if b.get('L') else F(0)
    return n


def repeat_signs(systems):
    """A bar that holds a 'repeat the bar before' sign and no notes plays the bar before it on the same staff
    (also across a line break, when the next system has the same staves). -> number of bars filled"""
    n = 0
    prev_sys = None
    for s in systems:
        for k, st in enumerate(s['staves']):
            before = prev_sys['staves'][k]['bars'][-1] if prev_sys and len(prev_sys['staves']) == len(s['staves']) and \
                prev_sys['staves'][k]['bars'] else None
            for b in st['bars']:
                if b.get('again') and before and (b.get('status') == 'repeat-sign' or not notes_of(b.get('events') or [])) and notes_of(before.get('events') or []) \
                        and (b.get('sign') or F(before['L']) == F(b['L'])):
                    b.update(events=[dict(e) for e in before['events']], status='repeat-sign', source=before.get('source'),
                             unpitched=bool(before.get('unpitched')))
                    n += 1
                before = b
        prev_sys = s
    return n


def tie_arrives(gray, x, y, sp, x_from):
    """Does a curve arrive at the notehead at (x, y) from the left, with nothing before it on the staff (x_from:
    where the system's first bar begins), and end there? A thin flat arc left of the head, staff lines taken out,
    and none like it leaving the head to the right: a slur that began on the page before runs on over the note."""
    import cv2, numpy as np
    xa, xb, y0, y1 = int(max(x_from, x - 6 * sp)), int(x + 3 * sp), int(y - 2 * sp), int(y + 2 * sp)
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
    left = [c for c in flat if c[2] >= 1.2 * sp and c[4] <= 0.45 * c[2] * c[3] and ha - 0.5 * sp <= c[0] + c[2] <= ha]
    right = [c for c in flat if hb <= c[0] <= hb + 0.5 * sp]
    return any(not any(r[1] < l[1] + l[3] + 0.5 * sp and l[1] < r[1] + r[3] + 0.5 * sp for r in right) for l in left)


def page_ties(job_work, systems):
    """The engines read page by page, so a tie that runs over a page break is lost. It is there when the first
    note of the new page has the pitch the last note of the old page has (on the same staff) and a curve arrives at
    it from the left edge of its system: such a curve joining two notes of one pitch is a tie.
    -> number of ties set"""
    import cv2
    n = 0
    prev = None
    for s in systems:
        if prev and prev['page'] != s['page'] and len(prev['staves']) == len(s['staves']) and s.get('extents'):
            rect = os.path.join(job_work, 'rect', f'p-{s["page"]:03d}.png')
            gray = cv2.imread(rect if os.path.exists(rect) else os.path.join(job_work, 'pages', f'p-{s["page"]:03d}.png'), 0)
            for p, q in zip(prev['staves'], s['staves']) if gray is not None else ():
                b0, b1 = (p['bars'] or [None])[-1], (q['bars'] or [None])[0]
                if not b0 or not b1 or not b0.get('L') or b0.get('unpitched') or b1.get('unpitched'):
                    continue
                where = {(x[0], x[2]): e['pos'] for e in b1.get('h') or [] if not e['rest'] and e.get('pos') and F(e['onset']) == 0
                         for x in e['pitches']}
                first = {(x[0], x[2]) for e in b1.get('events') or [] if not e['rest'] and F(e['onset']) == 0 for x in e['pitches']}
                for i, e in enumerate(b0.get('events') or []):
                    if e['rest'] or F(e['onset']) + F(e['dur']) != F(b0['L']):
                        continue
                    ties = list(e.get('ties') or [False] * len(e['pitches']))
                    for k, x in enumerate(e['pitches']):
                        key = (x[0], x[2])
                        if not ties[k] and key in first and key in where and \
                                tie_arrives(gray, where[key][0], where[key][1], q['spacing'], s['extents'][0][0]):
                            ties[k] = True; n += 1
                    b0['events'][i] = dict(e, ties=ties)
        prev = s
    return n


def tied_pitch(systems):
    """A note that a tie leads to over a bar line is the note it comes from: the accidental is printed once, before
    the first of the two, and the engines read the second by the key alone (also across a line break, when the next
    system has the same staves). -> number of notes set right"""
    n = 0
    prev_sys = None
    for s in systems:
        for k, st in enumerate(s['staves']):
            before = prev_sys['staves'][k]['bars'][-1] if prev_sys and len(prev_sys['staves']) == len(s['staves']) and \
                prev_sys['staves'][k]['bars'] else None
            for b in st['bars']:
                held = {(p[0], p[2]): p[1] for e in (before.get('events') or [] if before and before.get('L') else [])
                        if not e['rest'] and F(e['onset']) + F(e['dur']) == F(before['L'])
                        for p, t in zip(e['pitches'], e.get('ties') or []) if t}
                for i, e in enumerate(b.get('events') or [] if held else []):
                    if not e['rest'] and F(e['onset']) == 0 and any(held.get((p[0], p[2]), p[1]) != p[1] for p in e['pitches']):
                        b['events'][i] = dict(e, pitches=[(p[0], held.get((p[0], p[2]), p[1]), p[2]) for p in e['pitches']])
                        n += 1
                before = b
        prev_sys = s
    return n


def to_json(o):
    if isinstance(o, F):
        return str(o)
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    raise TypeError(type(o))


def settle_clefs(systems):
    """Where the engines name different clefs for a staff, the clef that staff has in the other systems with the
    same number of staves decides (there the engines agree); Audiveris' stays when they do not tell."""
    votes = collections.defaultdict(collections.Counter)
    for s in systems:
        for k, st in enumerate(s['staves']):
            if st['clef'] and not st['clef_h']:
                votes[len(s['staves']), k][st['clef'][0]] += 1
    for s in systems:
        for k, st in enumerate(s['staves']):
            top = votes[len(s['staves']), k].most_common(1)
            if st['clef_h'] and top and top[0][0] == st['clef_h'][0]:
                st['clef'] = st['clef_h']


def run(job_path, pages=None):
    from common import load_job, wpath, parse_pages
    job = load_job(job_path)
    work = wpath(job)
    staves = json.load(open(os.path.join(work, 'staves.json')))
    plist = sorted(int(p) for p in staves if staves[p])
    if pages:
        lo, _, hi = pages.partition('-')
        plist = [p for p in plist if int(lo) <= p <= int(hi or lo)]
    # pass 1: layout only, to find the voices
    first = []
    for p in plist:
        first += fuse_page(work, p, staves[str(p)], None, None)
    import voices as V
    settle_clefs(first)
    info = V.analyse(job_path, dict(systems=first))
    rows, names, flags = V.assign(dict(systems=first), info)
    # Octave clefs. homr never reads the small 8 under a clef and Audiveris misses it on some pages, so the octave
    # is decided once per voice. A tenor on a treble staff sounds an octave lower whether or not the 8 is printed
    # (or was read); any other voice goes by what Audiveris read on most of its staves.
    votes = collections.defaultdict(collections.Counter)
    for s, r in zip(first, rows):
        for st, role in zip(s['staves'], r):
            if len(role['voices']) == 1 and st['clef'] and st['clef'][0] == 'G' and st['a_oct'] is not None:
                votes[role['voices'][0]][st['a_oct']] += 1
    voice_shift = {}
    for v in names:
        c = votes.get(v)
        voice_shift[v] = -1 if v.startswith('T') else c.most_common(1)[0][0] if c else 0
    shifts = {}
    for s, r in zip(first, rows):
        for st, role in zip(s['staves'], r):
            if len(role['voices']) == 1 and st['clef'] and st['clef'][0] == 'G':
                shifts[tuple(st['slot'])] = voice_shift[role['voices'][0]]
    systems = []
    for p in plist:
        for s in fuse_page(work, p, staves[str(p)], None, shifts):
            decide(s); systems.append(s)
    settle_clefs(systems)
    for s, inf in zip(systems, info):
        for st, rec in zip(s['staves'], inf['staves']):
            st['lyric_x'] = rec.get('lyric_x', [])        # where the words under the staff begin (see tidy)
    return dict(pages=plist, octave_shifts={k: v for k, v in voice_shift.items() if v}, systems=systems)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('--pages'); ap.add_argument('--out')
    a = ap.parse_args()
    from common import load_job, wpath
    global AUD_VARIANT
    work = wpath(load_job(a.job))
    have = [v for v in ('-rect', '', '-heads') if glob.glob(os.path.join(work, 'omr', 'audiveris' + v, 'p-*', '*.mxl'))] or ['']
    AUD_VARIANT = have[0]
    res = run(a.job, a.pages)
    for v in have[1:]:
        AUD_VARIANT = v
        res = merge(res, run(a.job, a.pages), v == '-heads')
        print(f'Audiveris reading "audiveris{v}" merged in:', res['merge'])
    tidied = sum((tidy(s) for s in res['systems']), collections.Counter())
    tidied['bar repeated by sign'] = repeat_signs(res['systems'])
    tidied['tie over a page break'] = page_ties(work, res['systems'])
    tidied['accidental kept over a tie'] = tied_pitch(res['systems'])
    print('tidied:', dict(tidied))
    out = a.out or os.path.join(work, 'fused.json')
    json.dump(res, open(out + '.tmp', 'w'), default=to_json, ensure_ascii=False)
    os.replace(out + '.tmp', out)
    st = collections.Counter(b['status'] for s in res['systems'] for x in s['staves'] for b in x['bars'])
    print(f'{len(res["systems"])} systems on {len(res["pages"])} pages; staves per system: '
          f'{dict(collections.Counter(len(s["staves"]) for s in res["systems"]))}; bars by status: {dict(st)}')
    for s in res['systems']:
        for cf in s['conflicts']:
            print(f'  p{s["page"]} system {s["system"]}: {cf}')


if __name__ == '__main__':
    main()
