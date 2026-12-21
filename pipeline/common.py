"""Shared helpers: job config, work paths, page images, staff geometry, fonts.

Moved from the old skill's scripts/common.py (removed; tag skill-v3.0.1) with only what the pipeline uses; the code of each function is as it was there,
except load_job, which no longer fills in or checks the settings of the old skill (naming, style, parts...), as no
step of the pipeline reads them.
"""
import glob, hashlib, json, os, subprocess, sys
import numpy as np
EXIT_OK, EXIT_BLOCKED, EXIT_USAGE, EXIT_DEPENDENCY = 0, 1, 2, 3


def die(msg, code=EXIT_USAGE):
    print(f'ERROR: {msg}', file=sys.stderr)
    sys.exit(code)


def load_job(path):
    job = json.load(open(path, encoding='utf-8'))
    root = os.path.dirname(os.path.abspath(path))
    job['_path'] = os.path.abspath(path)
    if 'pdf' not in job:        # as the old skill's check said it; without it render fails on a KeyError
        die('job.json is invalid:\n  "pdf" is required')
    if not os.path.isabs(job.get('pdf', '')) and 'pdf' in job:
        job['pdf'] = os.path.join(root, job['pdf'])
    job['work'] = os.path.join(root, job.get('work', 'work')) if not os.path.isabs(job.get('work', '')) else job['work']
    os.makedirs(job['work'], exist_ok=True)
    return job


def wpath(job, *name):
    return os.path.join(job['work'], *name)


def file_hash(path, n=1 << 20):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(n)
            if not b:
                break
            h.update(b)
    return h.hexdigest()[:16]


_TESSERACT = []


def tesseract_version():
    """the first line tesseract --version prints ('' without tesseract), asked once"""
    if not _TESSERACT:
        try:
            r = subprocess.run(['tesseract', '--version'], capture_output=True, text=True)
            _TESSERACT.append(((r.stdout or r.stderr).splitlines() or [''])[0].strip())
        except OSError:
            _TESSERACT.append('')
    return _TESSERACT[0]


def ocr_key(pixels, lang, args, *more):
    """the key a reading by tesseract is kept under: everything its result depends on. The pixels it is given (their
    hash, not where on the page they were cut: a staff that moves changes the crop), the language, its parameters,
    the folder of its language files (TESSDATA_PREFIX), tesseract's version and what the caller adds to the result
    (an offset, a scale)"""
    h = hashlib.sha256()
    h.update(json.dumps([list(pixels.shape), str(pixels.dtype), lang, list(args), os.environ.get('TESSDATA_PREFIX', ''),
                         tesseract_version(), [round(float(m), 6) for m in more]]).encode())
    h.update(np.ascontiguousarray(pixels).tobytes())
    return h.hexdigest()


def _json_default(o):
    try:
        import numpy as _np
        if isinstance(o, _np.integer):
            return int(o)
        if isinstance(o, _np.floating):
            return float(o)
        if isinstance(o, _np.ndarray):
            return o.tolist()
    except ImportError:
        pass
    from fractions import Fraction
    if isinstance(o, Fraction):
        return str(o)
    raise TypeError(f'{type(o).__name__} is not JSON serializable')


def write_json_atomic(path, obj, indent=None):
    """unique temp file in the same folder, fsync'd, then renamed; a failed dump leaves no partial file
    (jsonio.dump_atomic, with the folder made first)"""
    from jsonio import dump_atomic
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    dump_atomic(obj, path, encoding='utf-8', ensure_ascii=False, indent=indent, default=_json_default)


def parse_pages(spec, n):
    if not spec:
        return list(range(1, n + 1))
    out = []
    for part in str(spec).split(','):
        part = part.strip()
        if '-' in part:
            a, b = part.split('-')
            out += list(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    bad = [p for p in out if not 1 <= p <= n]
    if bad:
        die(f'pages {bad} outside 1..{n}')
    return out


def page_image_path(job, page, kind='rect'):
    """kind: 'orig' = rasterized PDF page; 'rect' = dewarped (staff lines straight) if available."""
    if kind == 'rect':
        p = os.path.join(job['work'], 'rect', f'p-{page:03d}.png')
        if os.path.exists(p):
            return p
    return os.path.join(job['work'], 'pages', f'p-{page:03d}.png')


def binarize(gray):
    """Adaptive binarization (photos have uneven light; a global 128 threshold breaks thin grey lines)."""
    import cv2
    g = gray if gray.dtype == np.uint8 else gray.astype(np.uint8)
    # block ~ 1/60 of the page width keeps staff lines + heads, ignores page shading
    blk = max(15, (g.shape[1] // 60) | 1)
    ad = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, blk, 12) > 0
    return ad & (g < 215)
_mesh = {}


def _load_mesh(job, page):
    p = os.path.join(job['work'], 'rect', f'p-{page:03d}.npz')
    if not os.path.exists(p):
        return None
    key = (p, os.path.getmtime(p))
    if key not in _mesh:
        z = np.load(p)
        _mesh[key] = (z['gx'], z['T'], z['Y'])
    return _mesh[key]


def rect_to_orig(job, page, x, y):
    """pixel of work/rect/p-NNN.png -> pixel of work/pages/p-NNN.png (identity when the page was not bent)"""
    m = _load_mesh(job, page)
    if m is None:
        return x, y
    gx, T, Y = m
    col = np.array([np.interp(x, gx, Y[i]) for i in range(len(T))])
    if y < T[0]:
        return x, y - T[0] + col[0]
    if y > T[-1]:
        return x, y - T[-1] + col[-1]
    return x, float(np.interp(y, T, col))


def line_at(segs, x):
    """segs: list of (x_center, top_line_y, spacing). Returns (top_line_y, spacing) at x."""
    xs = np.array([g[0] for g in segs], float)
    a = float(np.interp(x, xs, [g[1] for g in segs]))
    d = float(np.interp(x, xs, [g[2] for g in segs]))
    return a, d
FONT_CANDIDATES = [
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
    '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc', '/usr/share/fonts/truetype/arphic/uming.ttc',
    '/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    '/Library/Fonts/Arial Unicode.ttf', '/System/Library/Fonts/Supplemental/Arial Unicode.ttf',
    '/System/Library/Fonts/PingFang.ttc', 'C:/Windows/Fonts/msjh.ttc', 'C:/Windows/Fonts/mingliu.ttc',
    'C:/Windows/Fonts/arialuni.ttf',
]


def find_font(preferred):
    for p in preferred:
        if os.path.exists(p):
            return p
    try:
        out = subprocess.run(['fc-match', '-f', '%{file}', 'DejaVu Sans'], capture_output=True, text=True).stdout
        if out and os.path.exists(out):
            return out
    except Exception:
        pass
    c = glob.glob('/usr/share/fonts/**/*.ttf', recursive=True)
    return c[0] if c else None


def _fc_files(lang):
    try:
        out = subprocess.run(['fc-list', f':lang={lang}', 'file', 'fontformat'], capture_output=True, text=True).stdout
    except Exception:
        return []
    tt, other = [], []
    for line in out.splitlines():
        path = line.split(':')[0].strip()
        (tt if 'TrueType' in line else other).append(path)
    return tt + other


def register_text_font(name, sample, path=None, lang=None):
    """Register an EMBEDDABLE TrueType font covering every character of `sample` (checked against the cmap).
    Returns (reportlab_name, path), or (None, raster_path) when only CFF/OTF fonts cover it (callers then draw
    an image: not searchable - say so in the delivery note), or (None, None) when nothing covers it."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from PIL import ImageFont  # noqa: F401  (kept as it was in the old skill)
    cands = ([path] if path else []) + (_fc_files(lang) if lang else [])
    need = {ord(ch) for ch in sample if not ch.isspace()}
    if need and max(need) < 0x0530:
        cands.append(find_font(['/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']) or '')
    cands += FONT_CANDIDATES
    raster = None
    for p in cands:
        p, _, idx = (p or '').partition('#')
        if not p or not os.path.exists(p):
            continue
        for sub in ([int(idx)] if idx else range(4 if p.lower().endswith('.ttc') else 1)):
            try:
                f = TTFont(name, p, subfontIndex=sub) if p.lower().endswith('.ttc') else TTFont(name, p)
            except Exception:
                if raster is None:
                    try:
                        from fontTools.ttLib import TTFont as FT
                        ft = FT(p, fontNumber=sub) if p.lower().endswith('.ttc') else FT(p)
                        if need.issubset(set(ft.getBestCmap())):
                            raster = p
                    except Exception:
                        pass
                break
            cmap = getattr(f.face, 'charToGlyph', {})
            if need and not need.issubset(set(cmap)):
                continue
            pdfmetrics.registerFont(f)
            return name, p
    return None, raster
