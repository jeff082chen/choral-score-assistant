"""Shared helpers: job config (validated), work paths, page images, staff geometry, fonts.

Pitch spelling / naming / accidental rules live in music.py; the score model in score.py.
"""
import glob, hashlib, json, os, subprocess, sys
import numpy as np
from PIL import Image

SCHEMA_VERSION = 2

# ----------------------------------------------------------------------------- errors / exit codes
EXIT_OK, EXIT_BLOCKED, EXIT_USAGE, EXIT_DEPENDENCY = 0, 1, 2, 3


def die(msg, code=EXIT_USAGE):
    print(f'ERROR: {msg}', file=sys.stderr)
    sys.exit(code)


# ----------------------------------------------------------------------------- job / schema
TARGET_KEYS = {'page', 'staff', 'clef', 'key', 'key_changes', 'clef_changes', 'tonic', 'mode', 'chord', 'voice',
               'voices', 'lines', 'x0', 'x1', 'xmin', 'pitch_range', 'label', 'measure_offset'}
CLEFS = {'treble', 'treble8', 'treble8va', 'bass', 'bass8', 'alto', 'tenor', 'soprano', 'baritone'}
CHORD_MODES = {'all', 'lowest', 'highest'}
NAMING_SYSTEMS = {'letter', 'fixed-do', 'movable-do', 'jianpu'}


def _check_target(pname, k, t, errs):
    where = f'parts.{pname}.targets[{k}]'
    unknown = set(t) - TARGET_KEYS
    if unknown:
        errs.append(f'{where}: unknown key(s) {sorted(unknown)} (allowed: {sorted(TARGET_KEYS)})')
    if 'page' not in t or not isinstance(t['page'], int):
        errs.append(f'{where}: "page" (int) is required')
    if 'staff' not in t and 'lines' not in t:
        errs.append(f'{where}: needs "staff" (index from the overview sheet) or "lines" [y0..y4]')
    if t.get('clef', 'treble') not in CLEFS:
        errs.append(f'{where}: clef {t.get("clef")!r} not in {sorted(CLEFS)}')
    if not isinstance(t.get('key', 0), int) or not -7 <= t.get('key', 0) <= 7:
        errs.append(f'{where}: key must be an int -7..7 (+sharps/-flats)')
    if t.get('chord', 'all') not in CHORD_MODES:
        errs.append(f'{where}: chord must be one of {sorted(CHORD_MODES)}')
    for name, n in (('key_changes', 2), ('clef_changes', 2)):
        for ch in t.get(name, []):
            if not (isinstance(ch, list) and len(ch) == n):
                errs.append(f'{where}: {name} entries are [x, value]')
    v = t.get('voice')
    if v is not None:
        rules = v if isinstance(v, list) else [v]
        for r in rules:
            if not isinstance(r, dict) or r.get('stem') not in ('up', 'down'):
                errs.append(f'{where}: voice rule needs "stem": "up"|"down" (optional "x0","x1")')


def validate_job(job):
    errs = []
    if 'pdf' not in job:
        errs.append('"pdf" is required')
    nm = job.get('naming', {})
    if nm.get('system', 'letter') not in NAMING_SYSTEMS:
        errs.append(f'naming.system must be one of {sorted(NAMING_SYSTEMS)}')
    if job.get('chord', 'all') not in CHORD_MODES:
        errs.append(f'chord must be one of {sorted(CHORD_MODES)}')
    for pname, pdef in job.get('parts', {}).items():
        if not isinstance(pdef, dict) or not isinstance(pdef.get('targets'), list):
            errs.append(f'parts.{pname}: needs "targets": [...]')
            continue
        unknown = set(pdef) - {'targets', 'midi_program', 'kind', 'range', 'chord'}
        if unknown:
            errs.append(f'parts.{pname}: unknown key(s) {sorted(unknown)}')
        for k, t in enumerate(pdef['targets']):
            _check_target(pname, k, t, errs)
    return errs


def load_job(path, check=True):
    job = json.load(open(path, encoding='utf-8'))
    root = os.path.dirname(os.path.abspath(path))
    job['_path'] = os.path.abspath(path)
    if not os.path.isabs(job.get('pdf', '')) and 'pdf' in job:
        job['pdf'] = os.path.join(root, job['pdf'])
    job['work'] = os.path.join(root, job.get('work', 'work')) if not os.path.isabs(job.get('work', '')) else job['work']
    job.setdefault('dpi', 300)
    job.setdefault('naming', {})
    nm = job['naming']
    nm.setdefault('system', 'letter')          # letter | fixed-do | movable-do | jianpu
    nm.setdefault('accidentals', 'unicode')    # unicode | ascii
    nm.setdefault('octave', False)             # append octave number (letter only)
    nm.setdefault('ti', 'Si')                  # fixed-do 7th degree: Si | Ti
    nm.setdefault('minor', 'la-based')         # movable-do minor: la-based | do-based
    nm.setdefault('transposing', 'written')    # 2.3: transposing instruments labelled written | sounding
    job.setdefault('ties', 'first')            # label: first | all
    job.setdefault('chord', 'all')             # all | lowest | highest  (v2 default: keep every note)
    job.setdefault('accidental_scope', 'octave')   # octave | all-octaves (older editions)
    job.setdefault('pitch_range', [-8, 16])    # staff positions accepted (0 = bottom line)
    job.setdefault('style', {})
    st = job['style']
    st.setdefault('color', [0.0, 0.33, 0.85])
    st.setdefault('size', 6.6)
    st.setdefault('acc_size', 8.2)
    st.setdefault('ipa_color', [0.55, 0.0, 0.45])
    st.setdefault('ipa_size', 6.0)
    st.setdefault('min_size', 5.0)             # labels never shrink below this (pt)
    job.setdefault('parts', {})
    if check:
        errs = validate_job(job)
        if errs:
            die('job.json is invalid:\n  ' + '\n  '.join(errs))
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
    """unique temp file in the same folder, fsync'd, then renamed; a failed dump leaves no partial file"""
    import tempfile
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.' + os.path.basename(path) + '.', suffix='.tmp', dir=d)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False, indent=indent, default=_json_default)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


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


# ----------------------------------------------------------------------------- page images
def page_image_path(job, page, kind='rect'):
    """kind: 'orig' = rasterized PDF page; 'rect' = dewarped (staff lines straight) if available."""
    if kind == 'rect':
        p = os.path.join(job['work'], 'rect', f'p-{page:03d}.png')
        if os.path.exists(p):
            return p
    return os.path.join(job['work'], 'pages', f'p-{page:03d}.png')


_cache = {}


def load_gray(job, page, kind='rect'):
    path = page_image_path(job, page, kind)
    if not os.path.exists(path):
        die(f'page image {path} missing - run render.py (and staves.py) first')
    key = (path, os.path.getmtime(path))          # path + mtime: no stale image across jobs
    if key not in _cache:
        if len(_cache) > 6:
            _cache.clear()
        _cache[key] = np.array(Image.open(path).convert('L'))
    return _cache[key]


def binarize(gray):
    """Adaptive binarization (photos have uneven light; a global 128 threshold breaks thin grey lines)."""
    import cv2
    g = gray if gray.dtype == np.uint8 else gray.astype(np.uint8)
    # block ~ 1/60 of the page width keeps staff lines + heads, ignores page shading
    blk = max(15, (g.shape[1] // 60) | 1)
    ad = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, blk, 12) > 0
    return ad & (g < 215)


def load_binary(job, page, kind='rect'):
    path = page_image_path(job, page, kind)
    key = ('b', path, os.path.getmtime(path) if os.path.exists(path) else 0)
    if key not in _cache:
        _cache[key] = binarize(load_gray(job, page, kind))
    return _cache[key]


# ----------------------------------------------------------------------------- rectified <-> original pixels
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


def orig_to_rect(job, page, x, y):
    m = _load_mesh(job, page)
    if m is None:
        return x, y
    gx, T, Y = m
    col = np.array([np.interp(x, gx, Y[i]) for i in range(len(T))])
    if y < col[0]:
        return x, y - col[0] + T[0]
    if y > col[-1]:
        return x, y - col[-1] + T[-1]
    return x, float(np.interp(y, col, T))


# ----------------------------------------------------------------------------- staff geometry
def line_at(segs, x):
    """segs: list of (x_center, top_line_y, spacing). Returns (top_line_y, spacing) at x."""
    xs = np.array([g[0] for g in segs], float)
    a = float(np.interp(x, xs, [g[1] for g in segs]))
    d = float(np.interp(x, xs, [g[2] for g in segs]))
    return a, d


def pos_to_y(segs, x, pos):
    a, d = line_at(segs, x)
    return a + 4 * d - pos * d / 2


def y_to_pos(segs, x, y):
    a, d = line_at(segs, x)
    return (a + 4 * d - y) / (d / 2)


def disk(r):
    y, x = np.ogrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= r * r


# ----------------------------------------------------------------------------- targets
def iter_targets(job, staves, parts=None):
    """Yield every target staff of the selected parts in score order, with ALL per-target overrides
    resolved against the job defaults (v1 dropped chord/xmin/pitch_range here)."""
    for pname, pdef in job['parts'].items():
        if parts and pname not in parts:
            continue
        for k, t in enumerate(pdef['targets']):
            page = t['page']
            if 'lines' in t:
                lines = t['lines']
                ref = (staves.get(str(page)) or [{}])[0]
                x0, x1 = t.get('x0', ref.get('x0')), t.get('x1', ref.get('x1'))
                if x0 is None or x1 is None:
                    die(f'{pname} target {k}: "lines" given but no x0/x1 and no detected staff on page {page}')
            else:
                pst = staves.get(str(page))
                if pst is None:
                    die(f'page {page} has no staves.json entry - run staves.py on it')
                if not 0 <= t['staff'] < len(pst):
                    die(f'{pname} target {k}: staff {t["staff"]} not on page {page} (0..{len(pst) - 1})')
                s = pst[t['staff']]
                lines, x0, x1 = s['lines'], t.get('x0', s['x0']), t.get('x1', s['x1'])
            yield dict(part=pname, idx=k, page=page, staff=t.get('staff'), lines=lines, x0=x0, x1=x1,
                       clef=t.get('clef', 'treble'), key=t.get('key', 0), key_changes=t.get('key_changes', []),
                       clef_changes=t.get('clef_changes', []), tonic=t.get('tonic'), mode=t.get('mode'),
                       chord=t.get('chord') or pdef.get('chord') or job['chord'], voice=t.get('voice'),
                       voices=t.get('voices'), xmin=t.get('xmin'),
                       pitch_range=t.get('pitch_range') or job['pitch_range'], label=t.get('label', ''))


def key_at(t, x):
    k = t['key']
    for cx, kk in sorted(t.get('key_changes', [])):
        if x > cx:
            k = kk
    return k


def clef_at(t, x):
    c = t['clef']
    for cx, cc in sorted(t.get('clef_changes', [])):
        if x > cx:
            c = cc
    return c


def sid(t):
    return f"{t['part']}|{t['page']}|{t['idx']}"


# ----------------------------------------------------------------------------- fonts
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
    from PIL import ImageFont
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
