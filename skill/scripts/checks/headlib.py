"""Shared context for the page-image checks (v2.2).

v2.1 read 'work/score.json' relative to the current directory at import time, cached images by page number only,
used fixed pixel constants (61 px median blur, sp = 20) and multiplied every tuplet by 3/2. Here:
  * Ctx(job.json) holds explicit inputs: job root, score (loaded through score.load), overrides, revisions
  * caches are keyed by (image path, mtime) and live on the Ctx (several jobs/DPIs in one process are safe)
  * all sizes scale with the local staff space; the background filter size follows the page's staff space
  * written values (hollow heads, dots) come from music.written_type (printed type/dots when the source had them)
Coordinates: 'page-px' = pixels of work/pages/p-NNN.png (the original page as displayed).
"""
import json, os, sys
from fractions import Fraction as F
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_HERE, os.path.dirname(_HERE)]
import numpy as np
import music
import score as SC


class Ctx:
    def __init__(self, job_path, score_path=None):
        from common import load_job
        self.job = load_job(job_path)
        self.root = os.path.dirname(self.job['_path'])
        self.work = self.job['work']
        self.score_path = score_path or os.path.join(self.work, 'score.json')
        self.sc = SC.load(self.score_path)
        self.W = self.overrides()
        self._pages, self._lm, self._prior = {}, {}, None
        self.lay = self.sc.get('layout', {}).get('staves', [])
        self.revision = SC.content_revision(self.sc)

    # ------------------------------------------------------------------ inputs
    def overrides(self):
        """work/overrides.json (optional) - page facts for the checks only: clefs/ottava the reading missed
        (they must ALSO be corrected in score.json; a check refuses an override that contradicts the score),
        rebox (re-estimate these boxes), bbox_fix {note id: [x, y, w, h]} boxes measured by hand."""
        p = os.path.join(self.work, 'overrides.json')
        d = json.load(open(p)) if os.path.exists(p) else {}
        for k, v in (('clefs', []), ('ottava', []), ('rebox', []), ('bbox_fix', {})):
            d.setdefault(k, v)
        return d

    def save_score(self):
        SC.save(self.sc, self.score_path)

    # ------------------------------------------------------------------ images
    def page_path(self, pg):
        return os.path.join(self.work, 'pages', f'p-{pg:03d}.png')

    def page(self, pg, sp=None):
        """binary ink of the page with the background levelled; filter size ~3 staff spaces (not a fixed 61 px)"""
        import cv2
        path = self.page_path(pg)
        if not os.path.exists(path):
            return None
        key = (path, os.path.getmtime(path))
        if key not in self._pages:
            g = cv2.imread(path, 0)
            if g is None or g.size == 0:
                return None
            sp_ = sp or self.page_spacing(pg) or 20.0
            k = int(max(15, round(3 * sp_))) | 1
            bg = cv2.medianBlur(g, min(k, 255)).astype(np.float32) + 1
            n = np.clip(g.astype(np.float32) / bg * 255, 0, 255).astype(np.uint8)
            self._pages[key] = dict(g=g, b=(n < 150).astype(np.uint8), nolines={})
        return self._pages[key]

    def page_spacing(self, pg):
        sts = [s for s in self.lay if s['page'] == pg]
        if not sts:
            return None
        sp = [(s['lines'][4][0][1] - s['lines'][0][0][1]) / 4 for s in sts if s['lines'][0] and s['lines'][4]]
        return float(np.median(sp)) if sp else None

    def line_thickness(self, pg):
        """staff-line thickness in pixels (mode of short vertical ink runs crossing the layout lines). Line
        removal thresholds use it: at 400 dpi lines are 4 px, and a fixed 3 px rule (v2.1) left every staff line
        in place - every tie window then looked like an arc and every ring like a filled head."""
        P = self.page(pg)
        if P is None:
            return 3
        if 'lt' in P:
            return P['lt']
        b = P['b']
        runs = []
        for st in [s for s in self.lay if s['page'] == pg][:6]:
            for ln in st['lines']:
                for x in np.linspace(st['left'] + 40, st['right'] - 40, 25):
                    y = int(round(ly(ln, x))); x = int(x)
                    if not (3 <= y < b.shape[0] - 3) or not b[y, x]:
                        continue
                    u = y
                    while u > 0 and b[u - 1, x] and y - u < 10:
                        u -= 1
                    d = y
                    while d < b.shape[0] - 1 and b[d + 1, x] and d - y < 10:
                        d += 1
                    runs.append(d - u + 1)
        P['lt'] = int(np.median(runs)) if runs else 3
        return P['lt']

    def nolines(self, pg, sp):
        import cv2
        P = self.page(pg)
        k = max(3, int(round(0.32 * sp)))
        if k not in P['nolines']:
            P['nolines'][k] = cv2.morphologyEx(P['b'], cv2.MORPH_OPEN, np.ones((k, 1), np.uint8))
        return P['nolines'][k]

    # ------------------------------------------------------------------ geometry
    def staff_of(self, e):
        m = e['measure']
        c = [s for s in self.lay if s['part'] == e['part'] and s['staff'] == e['staff'] and any(mm[0] == m for mm in s['measures'])]
        return c[0] if c else None

    def measure_x(self, st, m):
        r = [(mm[1], mm[2]) for mm in st['measures'] if mm[0] == m]
        return r[0] if r else None

    def line_model(self, pg, st):
        """5 staff lines as functions of x, fitted on the page around the layout lines (robust to bends)"""
        key = (self.page_path(pg), pg, st.get('system'), st['part'], st['staff'])
        if key in self._lm:
            return self._lm[key]
        P = self.page(pg)
        x0, x1 = st['left'], st['right']
        lay = lambda x: [ly(st['lines'][i], x) for i in range(5)]
        L = lay((x0 + x1) / 2)
        sp = (L[4] - L[0]) / 4
        if P is None or sp <= 2:
            self._lm[key] = lay
            return lay
        b = P['b'].astype(bool)
        d = max(2, int(round(0.3 * sp)))
        thin = b & ~np.roll(b, d, axis=0) & ~np.roll(b, -d, axis=0)
        grid = np.arange(x0 + 0.5 * sp, x1 - 0.5 * sp, 0.5 * sp)
        if len(grid) < 3:
            self._lm[key] = lay
            return lay
        # rc4: fit an evenly spaced 5-line comb per column (offset +-0.8 space, spacing +-10 %) instead of
        # shifting the layout lines as one block by at most 0.4 space. On 厝 p.4 the OMR layout lines crossed
        # each other (two lines came from their end points only) and sat 2/3 of a space off on a bent scan, so
        # every head there read one step off. A comb shifted by a whole space overlaps only 4 of the 5 lines,
        # so the true position still wins; ties go to the smaller shift. Columns without clear lines (beams,
        # text) keep the layout.
        sps = [(lambda q: (q[4] - q[0]) / 4)(lay(xg)) for xg in grid]
        sp0 = float(np.median(sps))
        Y = np.zeros((5, len(grid)))
        ok = np.zeros(len(grid), bool)
        for j, xg in enumerate(grid):
            a = int(max(0, xg - 1.5 * sp)); z = int(min(b.shape[1], xg + 1.5 * sp))
            prof = thin[:, a:z].sum(1).astype(float)
            prof = np.maximum(np.maximum(prof, np.roll(prof, 1)), np.roll(prof, -1))   # tilted / 3-px lines
            yc = lay(xg)
            mid = sum(yc) / 5
            best = (-1, None)
            rng = int(0.8 * sp0)
            for dd in sorted(range(-rng, rng + 1), key=abs):
                for ss in np.arange(0.9 * sp0, 1.1 * sp0 + 0.01, 0.5):
                    ys = [mid + dd + (k - 2) * ss for k in range(5)]
                    v = sum(prof[int(round(y))] for y in ys if 0 <= int(round(y)) < len(prof))
                    if v > best[0] + 1e-9:
                        best = (v, ys)
            ok[j] = best[0] >= 0.55 * 5 * (z - a)
            Y[:, j] = best[1] if ok[j] else yc
        if ok.sum() >= 2:       # columns without clear lines: interpolate between fitted columns, not the layout
            for i in range(5):
                Y[i, ~ok] = np.interp(grid[~ok], grid[ok], Y[i, ok])
        sm = np.array([[np.median(Y[i, max(0, j - 2):j + 3]) for j in range(len(grid))] for i in range(5)])
        f = lambda x: [float(np.interp(x, grid, sm[i])) for i in range(5)]
        self._lm[key] = f
        return f

    def local_lines(self, pg, st, x):
        return self.line_model(pg, st)(x)

    def clef_at(self, e):
        return SC.attr_at(self.sc, e['part'], e['staff'], e['measure'], e['onset'], 'clef')

    def ottava(self, e):
        for p_, st_, m_, a_, b_, sh in self.W['ottava']:
            if p_ == e['part'] and st_ == e['staff'] and m_ == e['measure'] and F(a_) <= F(e['onset']) < F(b_):
                return sh
        return int(e.get('ottava', 0) or 0)

    def written_pos(self, e, n):
        """staff position of the PRINTED head (0 = bottom line): sounding pitch -> clef in force -> ottava"""
        return music.staff_pos(self.clef_at(e), n['step'], n['octave']) - 7 * self.ottava(e)

    def page_of(self, e):
        return self.sc['measures'][e['measure']]['page']


def ly(ln, x):
    return float(np.interp(x, [p[0] for p in ln], [p[1] for p in ln]))


def ell(sp):
    import cv2
    a = max(3, int(0.62 * sp)); bb = max(2, int(0.42 * sp))
    m = np.zeros((2 * bb + 1, 2 * a + 1), np.uint8)
    cv2.ellipse(m, (a, bb), (a, bb), 0, 0, 360, 1, -1)
    return m.astype(bool), a, bb


def head_score(nl, x, y, sp):
    M, a, bb = ell(sp)
    xi, yi = int(round(x)), int(round(y))
    if yi - bb < 0 or xi - a < 0:
        return 0.0
    win = nl[yi - bb:yi + bb + 1, xi - a:xi + a + 1]
    if win.shape != M.shape:
        return 0.0
    return float(win[M].mean())


def best_x(nl, x, y, sp, r=0.7):
    best = (-1, x)
    for dx in range(-int(r * sp), int(r * sp) + 1):
        s = head_score(nl, x + dx, y, sp)
        if s > best[0]:
            best = (s, x + dx)
    return best


def center_dark(nl, x, y, sp):
    r = max(2, int(0.16 * sp))
    y0, x0 = int(y) - r, int(x) - r
    if y0 < 0 or x0 < 0:
        return 0.0
    w = nl[y0:int(y) + r + 1, x0:int(x) + r + 1]
    return float(w.mean()) if w.size else 0.0


def is_dotted(e):
    return music.dot_count(F(e['dur']), e.get('tuplet'), e.get('type'), e.get('dots')) > 0


def dots_of(e):
    return music.dot_count(F(e['dur']), e.get('tuplet'), e.get('type'), e.get('dots'))


def hollow_expected(e):
    return music.is_hollow(F(e['dur']), e.get('tuplet'), e.get('type'), e.get('dots'))


def written_label(e):
    """'4.', '8', 't8' (tuplet member), '4..' - for review drawings"""
    t, d = music.written_type(F(e['dur']), e.get('tuplet'), e.get('type'), e.get('dots'))
    num = {'breve': '0', 'whole': '1', 'half': '2', 'quarter': '4', 'eighth': '8', '16th': '16', '32nd': '32',
           '64th': '64', 'grace': 'g'}.get(t, '?' + str(e['dur']))
    return (('(' + e['tuplet'] + ')') if e.get('tuplet') else '') + num + '.' * (d or 0)
