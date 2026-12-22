"""Optical music recognition adapter: run an OMR engine page by page, import + link the result to the page images.

usage:
  omr.py run job.json [--pages 3-12] [--engine audiveris|homr] [--jobs 2] [--force]
      -> work/omr/p-NNN/  (engine output: .mxl and, for Audiveris, the .omr book with symbol geometry; run.log)
         one page per engine call, so one crashing page does not lose the others; exit 1 if any page failed
  omr.py run job.json --one-line [--pages 3-12]
      -> work/omr/audiveris-lines/p-NNN/  the pages that have a one-line (percussion) staff, read once more by
         Audiveris with those staves switched on: for percussion.py alone, which takes the .omr book
(moved from the old skill's scripts/omr.py with only the run command, which the pipeline uses; the old skill was
removed, see tag skill-v3.0.1)

Engines (references/omr.md has the comparison):
  audiveris  Java app (AGPL-3.0), MusicXML + .omr symbol graph with pixel bounds. Default.
  homr       Python (AGPL-3.0), camera photos, MusicXML only (no symbol geometry) - second opinion.
The adapter never trusts the engine: score.json goes through validate.py and the visual review.
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as Fr
from common import (load_job, wpath, parse_pages, die, write_json_atomic, EXIT_BLOCKED, EXIT_DEPENDENCY, file_hash)
AUDIVERIS_CANDIDATES = ['audiveris', 'Audiveris', '/opt/audiveris/bin/Audiveris',
                        '/Applications/Audiveris.app/Contents/MacOS/Audiveris']


def variant_dir(engine, source):
    """work/omr/audiveris (original page images) | work/omr/audiveris-rect (straightened, staves.py)"""
    return engine if source == 'orig' else f'{engine}-{source}'


LINES = 'audiveris-lines'      # the reading with one-line staves switched on, for percussion.py alone


def find_audiveris():
    for c in AUDIVERIS_CANDIDATES:
        p = shutil.which(c) or (c if os.path.exists(c) else None)
        if p:
            return p
    return None


def find_homr():
    for c in [os.environ.get('CSA_HOMR', ''), 'homr', os.path.expanduser('~/.local/bin/homr')]:
        if not c:
            continue
        p = shutil.which(c) or (c if os.path.exists(c) else None)
        if p:
            return p
    return None


def tessdata():
    for d in ('/usr/share/tesseract-ocr/5/tessdata', '/usr/share/tesseract-ocr/4.00/tessdata', '/usr/share/tessdata',
              '/opt/homebrew/share/tessdata', '/usr/local/share/tessdata'):
        if os.path.isdir(d):
            return d
    return None
AUDIVERIS_MAX_PIXELS = 20_000_000      # Audiveris 5.x default of LoadStep.maxPixelCount
# Kinds of notation Audiveris looks for only when told to (its "processing switches", all off by default): each one
# costs time and can add false finds on a score without that notation, so a switch is turned on for the score
# that has it (answers.json "reading_options", set by the user or from the user's words by pipeline/answer.py).
SWITCHES = {
    'crossHeads': 'notes with x-shaped (cross) heads on a five-line staff: spoken, clapped, percussive or unpitched notes',
    'implicitTuplets': 'triplets or other tuplets printed without their number (three eighths under one beam in the time of two)',
    'tremolos': 'tremolo strokes through or between note stems',
    'smallHeads': 'small (cue-size) note heads: cue notes, an optional or alternative voice in small print',
    'smallBeams': 'beams of small (cue-size) notes',
    'partialWholeRests': 'a whole-bar rest sign that fills only part of a bar',
    'bothSharedHeadDots': 'two voices on one staff share one note head, and its dot belongs to both',
    'drumNotation': 'a five-line staff with a percussion clef (drum set)',
    'lyricsAboveStaff': 'words printed above the staff they belong to',
}


def lone_lines(img, staves):
    """how many long horizontal lines of the page are not a line of one of its five-line staves (staves.json: lines,
    x0, x1, spacing of each) and begin and end where such a staff does, within two staff spaces: the bracket of a
    system counts to the staff (a rule under a title or a line after a word does not). The staves found by staves.py are the measure: on a scan the lines of a staff come out of the
    line filter in pieces, and a piece must not count as a line of its own."""
    if not staves:
        return 0
    try:
        import cv2
        g = cv2.imread(img, 0)
        ink = (g < 140).astype('uint8')
        long = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (int(g.shape[1] * 0.4), 1)))
        rows = long.any(axis=1)
    except Exception:
        return 0
    n = 0
    for y in (y for y in range(1, len(rows)) if rows[y] and not rows[y - 1]):
        x0, x1 = int(long[y].nonzero()[0].min()), int(long[y].nonzero()[0].max())
        n += (all(not s['lines'][0] - 2.5 * s['spacing'] < y < s['lines'][-1] + 2.5 * s['spacing'] for s in staves)
              and any(abs(x0 - s['x0']) <= 2 * s['spacing'] and abs(x1 - s['x1']) <= 2 * s['spacing'] for s in staves))
    return n


def image_pixels(img):
    from PIL import Image
    with Image.open(img) as im:
        return im.size[0] * im.size[1]


def run_page(engine, exe, img, outdir, timeout, switches=(), one_line=False):
    os.makedirs(outdir, exist_ok=True)
    env = dict(os.environ)
    td = tessdata()
    if td:
        env.setdefault('TESSDATA_PREFIX', td)
    if engine == 'audiveris':
        # '-transcribe -export' in one run: with '-export -save' Audiveris 5.11 stored the book, then failed to load
        # it back for the export on some pages (UnmarshalException, "this.sequences" is null; seen on a real scan).
        # The .omr book is still written by this form.
        cmd = [exe, '-batch', '-transcribe', '-export', '-output', outdir]
        # one-line percussion staves (drum, shaker, claps over the voices) are passed over unless switched on. It is
        # on only in a reading of its own (--one-line): with it on, Audiveris leaves some pages unread that it reads
        # without it, and reads the five-line staves of others less well.
        if one_line:
            cmd += ['-constant', 'org.audiveris.omr.sheet.ProcessingSwitches.oneLineStaves=true']
        for w in switches:
            cmd += ['-constant', f'org.audiveris.omr.sheet.ProcessingSwitches.{w}=true']
        # 3.0: Audiveris refuses images over 20 Mpx (LoadStep.maxPixelCount: "Too large image ... Sheet ignored"),
        # which a 600 dpi A4 scan (render.py --dpi auto on a 630 ppi scan: 35 Mpx) exceeds. Raise the limit for
        # this page instead of downscaling, so the symbol geometry stays in page-image pixels.
        px = image_pixels(img)
        if px > AUDIVERIS_MAX_PIXELS:
            cmd += ['-constant', f'org.audiveris.omr.step.LoadStep.maxPixelCount={px + 1}']
        cmd += ['--', img]
    else:
        local = os.path.join(outdir, os.path.basename(img))
        shutil.copy(img, local)
        cmd = [exe, local]
    try:            # what the engine prints is kept in run.log, and read here for why it left no reading
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, env=env)
        code, said = r.returncode, r.stdout
    except subprocess.TimeoutExpired as e:
        code, said = 'timeout', e.stdout or b''
    text = said.decode('utf-8', 'replace')
    with open(os.path.join(outdir, 'run.log'), 'w') as log:
        log.write(text)
    # Audiveris writes one file per movement it detects (p.mvt1.mxl, p.mvt2.mxl): keep them all, in order
    mx = sorted(glob.glob(os.path.join(outdir, '*.mxl')) + glob.glob(os.path.join(outdir, '*.musicxml')),
                key=lambda f: [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', f)])
    return dict(code=code, musicxml=mx or None, why=None if mx and code == 0 else why_unread(text, code),
                omr=(glob.glob(os.path.join(outdir, '*.omr')) or [None])[0])


def why_unread(text, code):
    """why an engine left no reading of a page, from what it printed while it ran: 'refused: ...' (Audiveris found
    the staff lines too close: its own message), 'timed out', 'crashed: <the exception it threw>' (homr prints what its
    exception says, not its name; of a message of OpenCV, what comes after the place in its source), or 'unknown'"""
    m = re.search(r'too low interline value of (\d+) pixels', text)
    if m:
        return f'refused: staff lines {m.group(1)} pixels apart, too close for it'
    if code == 'timeout':
        return 'timed out'
    m = re.search(r'An error occurred while processing .*?\.png: (.+)', text)
    if m:
        return 'crashed: ' + m.group(1).split(' error: ')[-1].strip()
    ex = re.findall(r'\b(\w+(?:Exception|Error))\b', text.split('Caused by')[-1]) or re.findall(r'\b(\w+(?:Exception|Error))\b', text)
    return f'crashed: {ex[0]}' if ex else 'unknown'


def cmd_run(a):
    job = load_job(a.job)
    info = json.load(open(wpath(job, 'page_info.json')))
    pages = parse_pages(a.pages or job.get('pages', ''), info['_pdf']['pages'])
    exe = find_audiveris() if a.engine == 'audiveris' else find_homr()
    if not exe:
        die(f'{a.engine} is not installed - see references/omr.md (install) or use the CV route (detect.py)',
            EXIT_DEPENDENCY)
    todo = []
    # --tag NAME: one more reading of every page (straightened where staves.py made such an image), kept beside
    # the usual ones in work/omr/<engine>-NAME; fuse.py weighs it against them bar by bar
    # --one-line: only the pages with a line that is no line of a five-line staff, as they are (LINES)
    vdir = LINES if a.one_line else f'{a.engine}-{a.tag}' if a.tag else variant_dir(a.engine, a.source)
    sw = sorted(w for w in a.switches.split(',') if w) if a.engine == 'audiveris' else []
    if set(sw) - set(SWITCHES):
        die(f'unknown reading option {sorted(set(sw) - set(SWITCHES))}: known are {", ".join(SWITCHES)}')
    status_path = wpath(job, 'omr', vdir, 'status.json')
    st = json.load(open(status_path)) if os.path.exists(status_path) else {}
    sj = wpath(job, 'staves.json')
    staves = json.load(open(sj)) if os.path.exists(sj) else {}
    src = {}
    for p in pages:
        src[p] = 'rect' if a.tag and os.path.exists(os.path.join(wpath(job, 'rect'), f'p-{p:03d}.png')) else 'orig' if a.tag else a.source
        img = os.path.join(wpath(job, 'pages' if src[p] == 'orig' else 'rect'), f'p-{p:03d}.png')
        if not os.path.exists(img):
            if a.source == 'rect':
                print(f'page {p}: no straightened image (staves.py found the page straight) - skipped')
                continue
            die(f'{img} missing: run render.py first')
        out = wpath(job, 'omr', vdir, f'p-{p:03d}')
        # until 2026-12-22 the reading of a page as it is was made with the one-line staves switched on where it has
        # such a line; its status does not say so (no one_line): that page is read again
        lone = src[p] == 'orig' and a.engine == 'audiveris' and (a.one_line or str(p) in st and 'one_line' not in st[str(p)]) \
            and lone_lines(img, staves.get(str(p)))
        if a.one_line and not lone:
            shutil.rmtree(out, ignore_errors=True)       # a reading from when the page had such a line
            st.pop(str(p), None)
            continue
        old = lone and not a.one_line
        # a page read with other reading options than asked for now is read again
        if not a.force and not old and st.get(str(p), {}).get('switches', []) == sw and glob.glob(os.path.join(out, '*.mxl')) + glob.glob(os.path.join(out, '*.musicxml')):
            print(f'page {p}: done before (use --force to redo)')
            continue
        if os.path.isdir(out):
            shutil.rmtree(out)
        todo.append((p, img, out))
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        res = list(ex.map(lambda t: (t[0], run_page(a.engine, exe, t[1], t[2], a.timeout, sw, a.one_line)), todo))
    # v2.2: failed pages are retried one at a time (seen on a real run: Audiveris instances in parallel threw
    # FileSystemAlreadyExistsException on one page; alone it went through)
    for k, (p, r) in enumerate(res):
        if (r['code'] != 0 or not r['musicxml']) and a.retries > 0:
            t = next(t for t in todo if t[0] == p)
            shutil.rmtree(t[2], ignore_errors=True)
            print(f'page {p}: failed ({r["code"]}), retrying alone')
            res[k] = (p, run_page(a.engine, exe, t[1], t[2], a.timeout, sw, a.one_line))
    failed = []
    for p, r in res:
        ok = r['code'] == 0 and r['musicxml']
        print(f'page {p}: {"ok" if ok else "FAILED (" + str(r["code"]) + ")"} {", ".join(r["musicxml"] or [])}')
        if not ok:
            failed.append(p)
    for p, r in res:
        st[str(p)] = dict(code=r['code'], musicxml=r['musicxml'], omr=r['omr'], source=src[p], switches=sw, why=r['why'],
                          **(dict(one_line=a.one_line) if a.engine == 'audiveris' else {}),
                          image_sha=file_hash(os.path.join(wpath(job, 'pages' if src[p] == 'orig' else 'rect'),
                                                           f'p-{p:03d}.png')))
    if st or os.path.exists(status_path):        # no page has a one-line staff: nothing is written
        write_json_atomic(status_path, st, indent=1)
    if failed:
        print(f'{len(failed)} page(s) failed: {failed} - see work/omr/{vdir}/p-NNN/run.log; '
              'these pages need the CV route or manual entry')
        sys.exit(EXIT_BLOCKED)


def read_omr_sheet(path):
    """-> dict(staves={id: {...}}, stacks=[...], heads=[...], alters=[...], systems=[...], movements=[...])
    movements: for each system of the sheet, (its movement, its place in that movement), both from 0: a <page> of the
    sheet is a movement"""
    z = zipfile.ZipFile(path)
    name = next(n for n in z.namelist() if re.match(r'sheet#\d+/sheet#\d+\.xml$', n))
    root = ET.fromstring(z.read(name))
    out = dict(staves={}, stacks=[], heads=[], alters=[], systems=[],
               movements=[(m, k) for m, pg in enumerate(root.iter('page')) for k, _ in enumerate(pg.iter('system'))])
    sc = root.find('scale/interline')
    out['interline'] = float(sc.get('main')) if sc is not None else None
    for si, sysx in enumerate(root.iter('system')):
        sys_staves = []
        for pi, part in enumerate(sysx.findall('part')):
            for k, st in enumerate(part.findall('staff')):
                lines = []
                for ln in st.findall('lines/line'):
                    lines.append([(float(p.get('x')), float(p.get('y'))) for p in ln.findall('point')])
                sid = st.get('id')
                # the sheet's <part id> is the LOGICAL part (book.xml logical-part): a system where the engine
                # missed a staff has fewer parts, and order-in-system would shift every part below it (v2.1 bug,
                # seen on a real page: soprano staff missed -> alto heads linked to the soprano)
                out['staves'][sid] = dict(system=si, part_index=pi, logical=int(part.get('id') or pi + 1), staff=k + 1,
                                          left=float(st.get('left')),
                                          right=float(st.get('right')), lines=lines)
                sys_staves.append(sid)
        stacks = []
        il_ = out['interline'] or 20
        for stk in sysx.findall('stack'):
            slots = [(float(stk.get('left')) + float(s.get('x-offset')), Fr(s.get('time-offset')))
                     for s in stk.findall('slot')]
            left, right = float(stk.get('left')), float(stk.get('right'))
            if not slots and right - left < 4 * il_:
                # a narrow empty stack at the end of a system = cautionary key/time change, not a measure (the
                # MusicXML export has no measure for it; counting it shifted every later measure - v2.1 bug)
                out.setdefault('dropped_stacks', []).append(dict(system=si, left=left, right=right))
                continue
            stacks.append(dict(left=left, right=right, slots=slots))
        out['stacks'].append(stacks)
        out['systems'].append(sys_staves)
        for h in sysx.iter('head'):
            b = h.find('bounds')
            out['heads'].append(dict(id=h.get('id'), staff=h.get('staff'), pitch=int(float(h.get('pitch'))),
                                     shape=h.get('shape'), grade=float(h.get('ctx-grade') or h.get('grade') or 0),
                                     bbox=[float(b.get(k)) for k in ('x', 'y', 'w', 'h')], system=si))
        for al in sysx.iter('alter'):
            b = al.find('bounds')
            out['alters'].append(dict(id=al.get('id'), staff=al.get('staff'), shape=al.get('shape'),
                                      bbox=[float(b.get(k)) for k in ('x', 'y', 'w', 'h')], system=si))
    return out


def staff_line_y(lines, x):
    """y of each of the 5 lines at x (piecewise linear through the Audiveris points)"""
    import numpy as np
    return [float(np.interp(x, [p[0] for p in ln], [p[1] for p in ln])) for ln in lines]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('run'); p.add_argument('job'); p.add_argument('--pages', default='')
    p.add_argument('--engine', default='audiveris', choices=['audiveris', 'homr']); p.add_argument('--jobs', type=int, default=2)
    p.add_argument('--timeout', type=int, default=900); p.add_argument('--force', action='store_true')
    p.add_argument('--retries', type=int, default=1, help='re-run failed pages one at a time')
    p.add_argument('--switches', default='', help='kinds of notation Audiveris is to look for besides the usual: ' + ', '.join(SWITCHES))
    p.add_argument('--tag', default='', help='keep this reading beside the usual ones, as work/omr/<engine>-TAG')
    p.add_argument('--source', default='orig', choices=['orig', 'rect'],
                   help='rect = the straightened page from staves.py (photos, skewed scans); boxes are mapped back')
    p.add_argument('--one-line', action='store_true', help='read the pages that have a one-line staff once more, with such staves '
                   'switched on, as work/omr/' + LINES)
    a = ap.parse_args()
    if a.one_line and (a.engine != 'audiveris' or a.tag or a.source != 'orig'):
        ap.error('--one-line is a reading of its own: Audiveris, the pages as they are, no --tag')
    cmd_run(a)


if __name__ == '__main__':
    main()
