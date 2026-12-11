"""Optical music recognition adapter: run an OMR engine page by page, import + link the result to the page images.

usage:
  omr.py run job.json [--pages 3-12] [--engine audiveris|homr] [--jobs 2] [--force]
      -> work/omr/p-NNN/  (engine output: .mxl and, for Audiveris, the .omr book with symbol geometry; run.log)
         one page per engine call, so one crashing page does not lose the others; exit 1 if any page failed
  omr.py import job.json --parts "S,A,T,B,Pno" [--pages ...] [--out work/score.json]
      -> score.json (score.py model) with every note linked to its notehead on work/pages/p-NNN.png
         (src.bbox, src.grade from the Audiveris .omr), staff geometry in score["layout"], and a link report.
  omr.py capabilities        which engines are installed (see doctor.py for the full matrix)

Engines (references/omr.md has the comparison):
  audiveris  Java app (AGPL-3.0), MusicXML + .omr symbol graph with pixel bounds. Default.
  homr       Python (AGPL-3.0), camera photos, MusicXML only (no symbol geometry) - second opinion.
The adapter never trusts the engine: score.json goes through validate.py and the visual review.
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as Fr
sys.path.insert(0, os.path.dirname(__file__))
from common import (load_job, wpath, parse_pages, die, write_json_atomic, EXIT_BLOCKED, EXIT_DEPENDENCY, file_hash,
                    rect_to_orig)
import music
import score as S

AUDIVERIS_CANDIDATES = ['audiveris', 'Audiveris', '/opt/audiveris/bin/Audiveris',
                        '/Applications/Audiveris.app/Contents/MacOS/Audiveris']


def variant_dir(engine, source):
    """work/omr/audiveris (original page images) | work/omr/audiveris-rect (straightened, staves.py)"""
    return engine if source == 'orig' else f'{engine}-{source}'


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


def run_page(engine, exe, img, outdir, timeout, switches=(), staves=None):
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
        # one-line percussion staves (drum, shaker, claps over the voices) are passed over unless switched on. The
        # switch is given only for a page that has such a line, so that every other page is read exactly as before.
        if lone_lines(img, staves):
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
    with open(os.path.join(outdir, 'run.log'), 'w') as log:
        try:
            r = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=timeout, env=env)
            code = r.returncode
        except subprocess.TimeoutExpired:
            code = 'timeout'
    # Audiveris writes one file per movement it detects (p.mvt1.mxl, p.mvt2.mxl): keep them all, in order
    mx = sorted(glob.glob(os.path.join(outdir, '*.mxl')) + glob.glob(os.path.join(outdir, '*.musicxml')),
                key=lambda f: [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', f)])
    return dict(code=code, musicxml=mx or None,
                omr=(glob.glob(os.path.join(outdir, '*.omr')) or [None])[0])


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
    vdir = f'{a.engine}-{a.tag}' if a.tag else variant_dir(a.engine, a.source)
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
        # a page read with other reading options than asked for now is read again
        if not a.force and st.get(str(p), {}).get('switches', []) == sw and glob.glob(os.path.join(out, '*.mxl')) + glob.glob(os.path.join(out, '*.musicxml')):
            print(f'page {p}: done before (use --force to redo)')
            continue
        if os.path.isdir(out):
            shutil.rmtree(out)
        todo.append((p, img, out, staves.get(str(p)) if src[p] == 'orig' else None))
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        res = list(ex.map(lambda t: (t[0], run_page(a.engine, exe, t[1], t[2], a.timeout, sw, t[3])), todo))
    # v2.2: failed pages are retried one at a time (seen on a real run: Audiveris instances in parallel threw
    # FileSystemAlreadyExistsException on one page; alone it went through)
    for k, (p, r) in enumerate(res):
        if (r['code'] != 0 or not r['musicxml']) and a.retries > 0:
            t = next(t for t in todo if t[0] == p)
            shutil.rmtree(t[2], ignore_errors=True)
            print(f'page {p}: failed ({r["code"]}), retrying alone')
            res[k] = (p, run_page(a.engine, exe, t[1], t[2], a.timeout, sw, t[3]))
    failed = []
    for p, r in res:
        ok = r['code'] == 0 and r['musicxml']
        print(f'page {p}: {"ok" if ok else "FAILED (" + str(r["code"]) + ")"} {", ".join(r["musicxml"] or [])}')
        if not ok:
            failed.append(p)
    for p, r in res:
        st[str(p)] = dict(code=r['code'], musicxml=r['musicxml'], omr=r['omr'], source=src[p], switches=sw,
                          image_sha=file_hash(os.path.join(wpath(job, 'pages' if src[p] == 'orig' else 'rect'),
                                                           f'p-{p:03d}.png')))
    write_json_atomic(status_path, st, indent=1)
    if failed:
        print(f'{len(failed)} page(s) failed: {failed} - see work/omr/{vdir}/p-NNN/run.log; '
              'these pages need the CV route or manual entry')
        sys.exit(EXIT_BLOCKED)


# ----------------------------------------------------------------------------- Audiveris .omr symbol layer
def read_omr_sheet(path):
    """-> dict(staves={id: {...}}, stacks=[...], heads=[...], alters=[...], systems=[...])"""
    z = zipfile.ZipFile(path)
    name = next(n for n in z.namelist() if re.match(r'sheet#\d+/sheet#\d+\.xml$', n))
    root = ET.fromstring(z.read(name))
    out = dict(staves={}, stacks=[], heads=[], alters=[], systems=[])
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


def staff_key(sheet, sid, part_staff_map):
    """Audiveris staff id -> (part_id, staff) through the logical part id; part_staff_map lists (part_id, staff)
    in the order of the MusicXML parts (= logical part ids 1..n)"""
    st = sheet['staves'][sid]
    by_logical = {}
    k = 0
    pids = []
    for pid, staff in part_staff_map:
        if pid not in pids:
            pids.append(pid)
        by_logical[(pids.index(pid) + 1, staff)] = (pid, staff)
    return by_logical.get((st['logical'], st['staff']), (None, None))


def missing_staves(sheet, part_staff_map):
    """[(system index, part_id, staff)] staves the layout expects that the engine did not find in a system"""
    out = []
    for si, sys_staves in enumerate(sheet['systems']):
        have = {staff_key(sheet, sid, part_staff_map) for sid in sys_staves}
        out += [(si, pid, staff) for pid, staff in part_staff_map if (pid, staff) not in have]
    return out


def link_page(sc, sheet, page, measure_base, part_staff_map):
    """Attach src.bbox/grade to the notes of one page. part_staff_map: list of (part_id, staff) in MusicXML part
    order; staves are matched through their logical part id, never through their order in the system."""
    heads_by = {}
    nstk_before = 0
    stack_index = {}
    for si, stacks in enumerate(sheet['stacks']):
        for k, stk in enumerate(stacks):
            stack_index[(si, k)] = measure_base + nstk_before + k
        nstk_before += len(stacks)
    il = sheet['interline'] or 20
    unplaced = 0
    for h in sheet['heads']:
        st = sheet['staves'].get(h['staff'])
        if st is None:
            unplaced += 1
            continue
        pid, staff = staff_key(sheet, h['staff'], part_staff_map)
        if pid is None:
            unplaced += 1
            continue
        x = h['bbox'][0] + h['bbox'][2] / 2
        stacks = sheet['stacks'][st['system']]
        k = next((i for i, s in enumerate(stacks) if s['left'] - il <= x < s['right'] + 0.5 * il), None)
        if k is None:
            unplaced += 1
            continue
        slots = stacks[k]['slots']
        if not slots:
            unplaced += 1
            continue
        sx, toff = min(slots, key=lambda s: abs(s[0] - x))
        if abs(sx - x) > 2.5 * il:
            unplaced += 1
            continue
        mi = stack_index[(st['system'], k)]
        pos = 4 - h['pitch']                     # Audiveris pitch: 0 = middle line, + = down; ours: 0 = bottom line
        heads_by.setdefault((pid, staff, mi, toff * 4), []).append(dict(h, pos=pos, x=x))
    linked = notes_total = 0
    for e in sc['events']:
        if e['rest'] or e['measure'] < measure_base or e['measure'] >= measure_base + nstk_before:
            continue
        cands = heads_by.get((e['part'], e['staff'], e['measure'], S.F(e['onset'])), [])
        for n in e['notes']:
            notes_total += 1
            pos = n['src'].get('pos')
            hit = [c for c in cands if c['pos'] == pos and not c.get('used')]
            if hit:
                c = hit[0]
                c['used'] = True
                n['src'].update(bbox=[round(v, 1) for v in c['bbox']], grade=round(c['grade'], 3), head=c['id'])
                linked += 1
    # fallback: where the engine's MusicXML onset disagrees with its own slot (a missed dot or rest shifts the
    # rest of the bar), match the remaining notes and heads of a bar in order, by staff position
    left = {}
    for (pid, staff, mi, _), cs in heads_by.items():
        for c in cs:
            if not c.get('used'):
                left.setdefault((pid, staff, mi), []).append(c)
    fallback = 0
    for e in sorted(sc['events'], key=lambda e: (e['measure'], S.F(e['onset']))):
        if e['rest'] or (e['part'], e['staff'], e['measure']) not in left:
            continue
        cs = sorted(left[(e['part'], e['staff'], e['measure'])], key=lambda c: c['x'])
        for n in e['notes']:
            if n['src'].get('bbox'):
                continue
            hit = next((c for c in cs if not c.get('used') and c['pos'] == n['src'].get('pos')), None)
            if hit:
                hit['used'] = True
                n['src'].update(bbox=[round(v, 1) for v in hit['bbox']], grade=round(hit['grade'], 3), head=hit['id'],
                                link='order')
                linked += 1
                fallback += 1
    heads_left = sum(1 for v in heads_by.values() for c in v if not c.get('used'))
    return dict(page=page, notes=notes_total, linked=linked, linked_by_order=fallback, heads_unmatched=heads_left,
                heads_unplaced=unplaced)


def layout_from_sheet(sheet, page, measure_base, part_staff_map):
    """staff geometry (5 lines as point lists) + measure x-ranges, for labels and review crops."""
    out = []
    nb = 0
    for si, sys_staves in enumerate(sheet['systems']):
        stacks = sheet['stacks'][si]
        for order, sid in enumerate(sys_staves):
            st = sheet['staves'][sid]
            pid, staff = staff_key(sheet, sid, part_staff_map)
            out.append(dict(page=page, system=si, part=pid, staff=staff, left=st['left'], right=st['right'],
                            lines=st['lines'], measures=[[measure_base + nb + k, s['left'], s['right']]
                                                         for k, s in enumerate(stacks)]))
        nb += len(stacks)
    return out


def _map_rect(job, page, sc, lay):
    """notehead boxes and staff lines read on the straightened image -> pixels of the original page (x is kept by
    the dewarp; y goes through the mesh), so every later drawing lands on the original PDF"""
    for e in sc['events']:
        for n in e['notes']:
            b = n['src'].get('bbox')
            if b and n['src'].get('page') == page:
                xc = b[0] + b[2] / 2
                _, y0 = rect_to_orig(job, page, xc, b[1])
                _, y1 = rect_to_orig(job, page, xc, b[1] + b[3])
                n['src']['bbox'] = [b[0], round(y0, 1), b[2], round(y1 - y0, 1)]
                n['src']['space'] = 'page-px (mapped from rect)'
    for st in lay:
        st['lines'] = [[[x, round(rect_to_orig(job, page, x, y)[1], 1)] for x, y in ln] for ln in st['lines']]
        st['source'] = 'rect'


def _expected_measures(job, page):
    sl = (job.get('source_layout') or {}).get('pages', {}).get(str(page))
    if not sl:
        return None
    return sum(b - a + 1 for a, b in sl.get('systems', []))


def regroup_by_systems(mxl, omr, layout, out):
    """3.0 (rc3, second real score): Audiveris sometimes gives each SYSTEM its own set of parts (page 3 of a
    scanned SATB + piano score came back as S,A,T,B,Soprano,Alto,Tenor,Bass,Piano - one quartet per system, the
    other quartet filled with whole-bar rests), so the page has twice the staves of the layout and was refused.
    The .omr book records, per system, which logical parts it holds in staff order; when every system holds exactly
    the layout's staves, the measures of system k are taken from the parts system k names. -> out path, or raises
    S.LayoutError with the reason (a system with fewer / more staves than the layout is not guessed)."""
    import zipfile, copy
    import xml.etree.ElementTree as ET
    with zipfile.ZipFile(omr) as z:
        book = ET.fromstring(z.read('book.xml'))
    pages = [pg for pg in book.iter('page') if pg.find('system') is not None]
    if len(pages) != 1:
        raise S.LayoutError(f'regroup: the book has {len(pages)} pages (movements) - not regrouped')
    systems = [[(pp.get('logical-id'), len(pp.findall('staff-configuration'))) for pp in sy.findall('part')]
               for sy in pages[0].findall('system')]
    want = [n for _, n in layout]
    for k, sy in enumerate(systems):
        if [n for _, n in sy] != want:
            raise S.LayoutError(f'regroup: system {k + 1} holds staves {[n for _, n in sy]}, the layout {want}')
    if mxl.endswith('.mxl'):
        with zipfile.ZipFile(mxl) as z:
            nm = next(n for n in z.namelist() if n.endswith('.xml') and not n.startswith('META'))
            root = ET.fromstring(z.read(nm))
    else:
        root = ET.parse(mxl).getroot()
    parts = {pt.get('id'): pt for pt in root.findall('part')}
    first = root.findall('part')[0]
    ms = first.findall('measure')
    starts = [i for i, m in enumerate(ms) if i == 0 or (m.find('print') is not None
                                                         and m.find('print').get('new-page') != 'no')]
    if len(starts) != len(systems):
        raise S.LayoutError(f'regroup: {len(starts)} system starts in the MusicXML, {len(systems)} systems in the book')
    bounds = list(zip(starts, starts[1:] + [len(ms)]))
    pl = root.find('part-list')
    sps = {sp.get('id'): sp for sp in pl.findall('score-part')}
    for sp in list(pl):
        pl.remove(sp)
    for pt in list(parts.values()):
        root.remove(pt)
    for j, (name, _) in enumerate(layout):
        src0 = 'P' + systems[0][j][0]
        sp = copy.deepcopy(sps[src0] if src0 in sps else next(iter(sps.values())))
        sp.set('id', f'P{j + 1}')
        if sp.find('part-name') is not None:
            sp.find('part-name').text = name
        pl.append(sp)
        newp = ET.SubElement(root, 'part', id=f'P{j + 1}')
        for k, (a, b) in enumerate(bounds):
            src = parts.get('P' + systems[k][j][0])
            if src is None:
                raise S.LayoutError(f'regroup: part P{systems[k][j][0]} of system {k + 1} not in the MusicXML')
            for m in src.findall('measure')[a:b]:
                newp.append(copy.deepcopy(m))
    ET.ElementTree(root).write(out, encoding='utf-8', xml_declaration=True)
    return out


def _import_variant(job, eng, vdir, page, names, base):
    """-> (score, reports, layout) of one page from one engine variant, or raises S.LayoutError"""
    stp = wpath(job, 'omr', vdir, 'status.json')
    status = json.load(open(stp)) if os.path.exists(stp) else {}
    rec = status.get(str(page)) or {}
    if not rec.get('musicxml'):
        raise S.LayoutError(f'{vdir}: no OMR result')
    d = wpath(job, 'omr', vdir, f'p-{page:03d}')
    mx = sorted([f for f in glob.glob(os.path.join(d, '*.mxl')) + glob.glob(os.path.join(d, '*.musicxml'))
                 if not f.endswith('.regrouped.musicxml')],          # our own derived file, not an engine result
                key=lambda f: [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', f)])
    pid_of = {nm: f'P{k + 1}' for k, (nm, _) in enumerate(names['global'])}
    local = names['pages'].get(page, names['global'])
    ids = [pid_of[nm] for nm, _ in local]
    parts_ = []
    regrouped = False
    for f in mx:
        try:
            parts_.append(S.import_musicxml(f, local, page, eng, base + sum(len(q['measures']) for q in parts_), ids, strict=True))
        except S.LayoutError as ex:
            if not (eng == 'audiveris' and rec.get('omr') and len(mx) == 1):
                raise
            try:
                rg = regroup_by_systems(f, rec['omr'], local, os.path.join(d, f'p-{page:03d}.regrouped.musicxml'))
            except S.LayoutError as ex2:
                raise S.LayoutError(f'{ex} | {ex2}')
            parts_.append(S.import_musicxml(rg, local, page, eng, base, ids, strict=True))
            regrouped = True
            print(f'page {page}: {vdir} parts regrouped per system from the .omr book ({os.path.basename(rg)})')
    sc = S.concat(parts_) if len(parts_) > 1 else parts_[0]
    exp = _expected_measures(job, page)
    if exp is not None and exp != len(sc['measures']):
        raise S.LayoutError(f'{vdir}: {len(sc["measures"])} measures read, the print has {exp} (job source_layout)')
    for e in sc['events']:
        for n in e['notes']:
            clef = S.attr_at(sc, e['part'], e['staff'], e['measure'], e['onset'], 'clef')
            # printed position: stored pitches are sounding under an 8va line (2.3)
            n['src']['pos'] = music.staff_pos(clef, n['step'], n['octave']) - 7 * int(e.get('ottava', 0) or 0)
            n['src']['clef_read'] = clef
            n['src']['variant'] = vdir
    reports, lay = [], []
    if eng == 'audiveris' and rec.get('omr'):
        sheet = read_omr_sheet(rec['omr'])
        if regrouped:       # parts now follow the layout in every system: a staff's part = its place in the system
            for st in sheet['staves'].values():
                st['logical'] = st['part_index'] + 1
        psm = [(pp['id'], k + 1) for pp in sc['parts'] for k in range(pp['staves'])]
        reports.append(link_page(sc, sheet, page, base, psm))
        lay = layout_from_sheet(sheet, page, base, psm)
        nb = 0
        sys_meas = []
        for stacks in sheet['stacks']:
            sys_meas.append((base + nb, base + nb + len(stacks) - 1))
            nb += len(stacks)
        reports[-1]['missing_staves'] = [dict(system=si, part=pid, staff=st, measures=list(sys_meas[si]))
                                         for si, pid, st in missing_staves(sheet, psm)]
        if rec.get('source') == 'rect':
            _map_rect(job, page, sc, lay)
    return sc, reports, lay


def cmd_import(a):
    job = load_job(a.job)
    eng = a.engine
    variants = [v.strip() for v in a.prefer.split(',') if v.strip()]
    vdirs = [variant_dir(eng, v) for v in variants]
    stp = wpath(job, 'omr', vdirs[0], 'status.json')
    status = json.load(open(stp)) if os.path.exists(stp) else {}
    pages = parse_pages(a.pages or job.get('pages', ''), 10 ** 6) if (a.pages or job.get('pages')) else \
        sorted(int(p) for p in status)
    gl = S.parse_layout(a.parts) or None
    if not gl:
        die('--parts "S,A,T,B,Pno:2" is required: part names in score order, :n = staves of that part')
    names = {'global': gl, 'pages': {}}
    for spec in [x for x in a.page_parts.split(';') if x.strip()]:
        pg, _, lay = spec.partition('=')
        loc = S.parse_layout(lay)
        unknown = [n for n, _ in loc if n not in [m for m, _ in gl]]
        if unknown:
            die(f'--page-parts {pg}: parts {unknown} are not in --parts')
        names['pages'][int(pg)] = loc
    scores, base, reports, layout, rejected, missing = [], 0, [], [], [], []
    # v2.2: the expected range is recorded independently of what was imported; every missing/rejected page (and
    # every part absent from a page) stays an explicit gap at its place (v2.1 concatenated around a missing
    # page: a shorter score that validated and made "complete" MIDI)
    scope = dict(pdf_sha=json.load(open(wpath(job, 'page_info.json')))['_pdf']['sha'], pages_selected=pages,
                 layout=a.parts, engine=eng, variants=variants, pages={}, gaps=[], part_gaps=[])
    for p in pages:
        tried, got = [], None
        for vd in vdirs:
            try:
                got = (vd,) + _import_variant(job, eng, vd, p, names, base)
                break
            except S.LayoutError as ex:
                tried.append(str(ex))
        if got is None:
            no_result = all('no OMR result' in t for t in tried)
            state = 'expected_missing' if no_result else 'rejected'
            print(f'page {p}: NOT imported - ' + ' | '.join(tried))
            (missing if no_result else rejected).append(p if no_result else dict(page=p, reason=' | '.join(tried)))
            scope['pages'][str(p)] = dict(state=state, tried=tried)
            scope['gaps'].append(dict(page=p, after_measure=base - 1, state=state, reason=' | '.join(tried)[:300]))
            continue
        vd, sc, rep, lay = got
        local = [n for n, _ in names['pages'].get(p, gl)]
        absent = [n for n, _ in gl if n not in local]
        for nm in absent:
            scope['part_gaps'].append(dict(page=p, part=f'P{[m for m, _ in gl].index(nm) + 1}', name=nm,
                                           measures=[base, base + len(sc['measures']) - 1], state='expected_missing',
                                           reason='staff not recognised on this page (--page-parts)'))
        scope['pages'][str(p)] = dict(state='processed', variant=vd, first_measure=base, measures=len(sc['measures']),
                                      absent_parts=absent, rejected_variants=tried)
        print(f'page {p}: {vd}, {len(sc["measures"])} measures' + (f', parts absent: {absent}' if absent else '')
              + (f' (rejected: {"; ".join(tried)})' if tried else ''))
        for ms in (rep[0].get('missing_staves', []) if rep else []):
            nm = next((n for k, (n, _) in enumerate(gl) if f'P{k + 1}' == ms['part']), ms['part'])
            scope['part_gaps'].append(dict(page=p, part=ms['part'], name=nm, staff=ms['staff'], system=ms['system'],
                                           measures=ms['measures'], state='expected_missing',
                                           reason=f'the engine found no staff for {nm} (staff {ms["staff"]}) in system '
                                                  f'{ms["system"] + 1}: whatever the MusicXML has there is not read from the print'))
            print(f'page {p}: system {ms["system"] + 1} has no {nm} staff {ms["staff"]} (bars {ms["measures"]})')
        reports += rep
        layout += lay
        base += len(sc['measures'])
        scores.append(sc)
    if not scores:
        die('nothing imported')
    allp = [dict(id=f'P{k + 1}', name=nm, staves=n, group=None) for k, (nm, n) in enumerate(gl)]
    for pp in allp:                  # 2.3: instrument metadata (role, program, transposition, percussion) of any page
        for sc_ in scores:
            for q in sc_['parts']:
                if q['id'] == pp['id']:
                    for k_ in ('role', 'midi_program', 'transpose', 'percussion'):
                        if k_ in q and k_ not in pp:
                            pp[k_] = q[k_]
    sc = S.concat(scores, all_parts=allp)
    for i, m in enumerate(sc['measures']):
        m['number_on_page'] = m['number']
        m['number'] = str(i + 1 + int(job.get('measure_offset', 0)))
    sc['layout'] = dict(staves=layout, image='work/pages/p-NNN.png')
    sc['meta']['link'] = reports
    sc['meta']['omr_missing_pages'] = missing
    sc['meta']['omr_rejected_pages'] = rejected
    sc['scope'] = scope
    # 3.0: what the notes can be compared with (qa.source_kind) and the page images they were linked on
    # (qa.page_signature: a re-rendered page makes the pitch reviews on it stale)
    import qa
    from common import page_image_path
    pinfo = json.load(open(wpath(job, 'page_info.json')))
    sc['meta']['source_kind'] = (job.get('source') or {}).get('kind', 'pdf')
    sc['meta']['source_sha'] = scope['pdf_sha']
    pim = {}
    for p in pages:
        ip = page_image_path(job, p, 'rect') if os.path.exists(page_image_path(job, p, 'rect')) else page_image_path(job, p, 'orig')
        if os.path.exists(ip):
            pim[str(p)] = qa.sha(dict(image=qa.file_sha(ip), info=pinfo.get(str(p))))
    sc['meta']['page_images'] = pim
    out = a.out or wpath(job, 'score.json')
    S.save(sc, out)
    tot = sum(r['notes'] for r in reports)
    lk = sum(r['linked'] for r in reports)
    print(f'{len(sc["parts"])} parts, {len(sc["measures"])} measures, {len(sc["events"])} events -> {out}')
    if reports:
        print(f'notehead links: {lk}/{tot} notes linked to a notehead box; per page:')
        for r in reports:
            print(f'   p{r["page"]}: {r["linked"]}/{r["notes"]} linked, unmatched heads {r["heads_unmatched"]}, '
                  f'unplaced heads {r["heads_unplaced"]}')
    if missing or rejected or scope['part_gaps']:
        print(f'INCOMPLETE: pages {missing + [r["page"] for r in rejected]} missing'
              + (f', parts absent on pages {sorted({g["page"] for g in scope["part_gaps"]})}' if scope['part_gaps'] else '')
              + ' - recorded as gaps in score.json scope; outputs that span them can only be drafts')
        sys.exit(EXIT_BLOCKED)


def synth_staff(job, sc, page, system, part, staff=1):
    """layout for a staff the engine did not find: staff lines from staves.py (own detection, mapped from the
    straightened page when it was bent), bar x-ranges from the neighbouring staves of the same system"""
    stp = wpath(job, 'staves.json')
    if not os.path.exists(stp):
        return None
    mine = json.load(open(stp)).get(str(page), [])
    lay = [l for l in sc['layout']['staves'] if l['page'] == page and l['system'] == system]
    if not lay:
        return None
    order = [(pp['id'], k + 1) for pp in sc['parts'] for k in range(pp['staves'])]
    idx = order.index((part, staff))
    mid = lambda l: sum(p[1] for p in l['lines'][2]) / len(l['lines'][2])
    below = [l for l in lay if order.index((l['part'], l['staff'])) > idx]
    above = [l for l in lay if order.index((l['part'], l['staff'])) < idx]
    lo = max((mid(l) for l in above), default=-1e9)
    hi = min((mid(l) for l in below), default=1e9)
    taken = [mid(l) for l in lay]
    cands = []
    for st in mine:
        xs = [st['x0'] + (st['x1'] - st['x0']) * k / 10 for k in range(11)]
        lines = [[[round(x, 1), round(rect_to_orig(job, page, x, y)[1], 1)] for x in xs] for y in st['lines']]
        m = sum(p[1] for p in lines[2]) / len(lines[2])
        sp = (st['lines'][4] - st['lines'][0]) / 4
        if lo < m < hi and all(abs(m - t) > 2 * sp for t in taken):
            cands.append((abs(m - (hi if hi < 1e9 else lo)), lines, st))
    if not cands:
        return None
    _, lines, st = min(cands, key=lambda c: c[0])
    ref = (below or above)[0]
    return dict(page=page, system=system, part=part, staff=staff, left=float(st['x0']), right=float(st['x1']),
                lines=lines, measures=[list(m) for m in ref['measures']], source='staves.py (staff missing in OMR)')


def cmd_fill_layout(a):
    """add page layout for staves recorded as missing (scope part_gaps with a system) so labels, checks and
    review images can reach the notes entered for them"""
    job = load_job(a.job)
    path = a.score or wpath(job, 'score.json')
    sc = S.load(path)
    n = 0
    todo = []
    for g in sc.get('scope', {}).get('part_gaps', []):
        if g.get('state') == 'excluded':
            continue
        if g.get('system') is not None:
            todo.append((g, g['system']))
        else:
            # 3.0 real run: a part declared absent for a whole page (--page-parts) had no system, so the staff
            # the user then entered by hand never got a layout and no check could look at it
            for sy in sorted({l['system'] for l in sc['layout']['staves'] if l['page'] == g['page']}):
                todo.append((g, sy))
    for g, sy in todo:
        g = dict(g, system=sy)
        if any(l['page'] == g['page'] and l['system'] == g['system'] and l['part'] == g['part'] and l['staff'] == g.get('staff', 1)
               for l in sc['layout']['staves']):
            continue
        st = synth_staff(job, sc, g['page'], g['system'], g['part'], g.get('staff', 1))
        if st is None:
            print(f'page {g["page"]} system {g["system"] + 1} {g["part"]}: no staff found by staves.py either')
            continue
        sc['layout']['staves'].append(st)
        n += 1
        print(f'page {g["page"]} system {g["system"] + 1} {g["part"]}: layout from staves.py '
              f'(lines at y {round(st["lines"][0][5][1])}..{round(st["lines"][4][5][1])})')
    if n:
        S.save(sc, path)
    print(f'{n} staves added to the layout')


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
    p = sp.add_parser('import'); p.add_argument('job'); p.add_argument('--parts', default=''); p.add_argument('--pages', default='')
    p.add_argument('--engine', default='audiveris'); p.add_argument('--out', default='')
    p.add_argument('--prefer', default='orig,rect', help='engine variants to try per page, in order (first that fits '
                   'the part layout and the expected bar count wins)')
    p.add_argument('--page-parts', default='', help='"10=S,A,T,B,Pno:2;12=..." layout of pages where a staff is '
                   'missing/hidden; the absent parts become explicit part gaps')
    sp.add_parser('capabilities')
    p = sp.add_parser('fill-layout'); p.add_argument('job'); p.add_argument('--score', default='')
    a = ap.parse_args()
    if a.cmd == 'fill-layout':
        cmd_fill_layout(a)
    elif a.cmd == 'run':
        cmd_run(a)
    elif a.cmd == 'import':
        cmd_import(a)
    else:
        print(json.dumps(dict(audiveris=find_audiveris(), homr=find_homr(), tessdata=tessdata()), indent=1))


if __name__ == '__main__':
    main()
