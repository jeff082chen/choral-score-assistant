"""Rasterize PDF pages and record the exact page geometry used for every later coordinate mapping.

usage: render.py job.json [--pages 3-12,15] [--dpi 300|auto|omr]
writes: work/pages/p-NNN.png (grey, the page as displayed: CropBox, /Rotate applied), work/page_info.json
  page_info[page] = {img_w, img_h, dpi, rotate, crop:[l,b,r,t], media:[...], user_unit, pdf_sha, kind}
  kind = "scan" (one full-page image, e.g. a phone photo / scanner) | "vector" (engraved, text/vector content)
--dpi auto: scans are rendered at the embedded image resolution (no resampling loss), vector pages at 300.
pdftoppm is called with -cropbox so the raster and the recorded box are the SAME box (v1 rendered the
MediaBox but mapped with the CropBox - labels shifted on PDFs whose boxes differ).
Re-rendering is skipped when the stored pdf hash + dpi + box match (stale images from another PDF are never reused).
"""
import argparse, json, os, re, subprocess
from PIL import Image
from pypdf import PdfReader
from common import load_job, wpath, parse_pages, file_hash, write_json_atomic, die


def pdftotext(args, who, page):
    """pdftotext's text; a program not there or failing stops the step (its empty text would read as a page with no
    text: a vector page taken for a scan, words under the staves lost without a word)"""
    try:
        r = subprocess.run(['pdftotext'] + args, capture_output=True, text=True)
    except FileNotFoundError:
        die(f'{who}: pdftotext not found (poppler): install poppler, then run again')
    if r.returncode:
        die(f'{who}: pdftotext failed on page {page} ({r.returncode}): {r.stderr.strip()}')
    return r.stdout


def pdftoppm(args, page):
    """a page image from pdftoppm; a program not there or failing stops the step and says which"""
    try:
        r = subprocess.run(['pdftoppm'] + args, capture_output=True, text=True)
    except FileNotFoundError:
        die('render.py: pdftoppm not found (poppler): install poppler, then run again')
    if r.returncode:
        die(f'render.py: pdftoppm failed on page {page} ({r.returncode}): {r.stderr.strip()}')


def image_ppi(pdf, page):
    """effective ppi of the largest image on the page (pdfimages -list), or None"""
    # None is for a page with no image in it; pdfimages not there, or failing, is no answer about the page
    try:
        r = subprocess.run(['pdfimages', '-f', str(page), '-l', str(page), '-list', pdf], capture_output=True, text=True)
    except FileNotFoundError:
        die('render.py: pdfimages not found (poppler): install poppler, then run again')
    if r.returncode:
        die(f'render.py: pdfimages failed on page {page} ({r.returncode}): {r.stderr.strip()}')
    out = r.stdout.splitlines()[2:]
    # v2.2: 1-bit scans are often drawn as a "stencil" (image mask), not an "image"; tiny 1x1 helper images have
    # fractional ppi ("0.120") - v2.1 crashed on int("0.120") and ignored stencils (scan read as vector page)
    best = None
    for line in out:
        f = line.split()
        if len(f) > 13 and f[2] in ('image', 'stencil'):
            try:
                w, h = int(f[3]), int(f[4])
                xp = max(float(f[12]), float(f[13]))
            except ValueError:
                continue
            if w * h < 10000:
                continue
            if best is None or w * h > best[0]:
                best = (w * h, int(round(xp)))
    return best[1] if best else None
OMR_INTERLINE = 20      # px between staff lines that the OMR engines are built around (300 dpi, 7 mm staff)


def omr_dpi_needed(pdf, pages, probe_dpi=200):
    """resolution at which the staves of this PDF have OMR_INTERLINE px between lines (measured on up to 5 pages)"""
    import statistics, tempfile
    import numpy as np
    from common import binarize
    from staves import run_lengths
    vals = []
    with tempfile.TemporaryDirectory() as tmp:
        for p in pages[::max(1, len(pages) // 5)][:5]:
            out = os.path.join(tmp, f'p{p}')
            pdftoppm(['-f', str(p), '-l', str(p), '-singlefile', '-cropbox', '-r', str(probe_dpi), '-gray', '-png', pdf, out], p)
            try:
                lt, d = run_lengths(binarize(np.array(Image.open(out + '.png').convert('L'))))
                vals.append(d)
            except Exception:
                pass
    if not vals:
        return 300
    return probe_dpi * OMR_INTERLINE / statistics.median(vals)


def omr_dpi(need, ppi):
    """Vector page: the needed resolution, at least 300. Scan: its own resolution divided by a whole number (no
    resampling blur), the smallest such value that still reaches the needed one. Never above 600."""
    if not ppi:
        return int(min(600, max(300, round(need / 50) * 50)))
    cands = [ppi / k for k in (1, 2, 3, 4)]
    ok = [c for c in cands if c >= 0.95 * need]
    return int(round(min(600, min(ok) if ok else ppi)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--pages', default=''); ap.add_argument('--dpi', default='')
    a = ap.parse_args()
    job = load_job(a.job)
    if not os.path.exists(job['pdf']):
        die(f'PDF not found: {job["pdf"]}')
    reader = PdfReader(job['pdf'])
    n = len(reader.pages)
    pages = parse_pages(a.pages or job.get('pages', ''), n)
    os.makedirs(wpath(job, 'pages'), exist_ok=True)
    info_path = wpath(job, 'page_info.json')
    info = json.load(open(info_path)) if os.path.exists(info_path) else {}
    sha = file_hash(job['pdf'])
    omr_need = None
    for p in pages:
        pg = reader.pages[p - 1]
        cb, mb = pg.cropbox, pg.mediabox
        uu = float(pg.get('/UserUnit', 1) or 1)
        rot = int(pg.get('/Rotate', 0) or 0) % 360
        ppi = image_ppi(job['pdf'], p)
        txt = pdftotext(['-f', str(p), '-l', str(p), job['pdf'], '-'], 'render.py', p)
        kind = 'scan' if ppi and len(re.sub(r'\s', '', txt)) < 200 else 'vector'
        dpi_req = a.dpi or str(job.get('dpi', 300))
        if dpi_req == 'omr':
            if omr_need is None:
                omr_need = omr_dpi_needed(job['pdf'], pages)
            dpi = omr_dpi(omr_need, ppi if kind == 'scan' else None)
        else:
            dpi = int(min(600, ppi)) if dpi_req == 'auto' and kind == 'scan' and ppi else (300 if dpi_req == 'auto' else int(dpi_req))
        crop = [float(cb.left), float(cb.bottom), float(cb.right), float(cb.top)]
        out = os.path.join(wpath(job, 'pages'), f'p-{p:03d}.png')
        old = info.get(str(p))
        if old and old.get('pdf_sha') == sha and old.get('dpi') == dpi and old.get('crop') == crop and os.path.exists(out):
            print('page', p, 'up to date')
            continue
        # -r is per inch of PDF user space; UserUnit scales user space -> physical size
        r = dpi * uu
        pdftoppm(['-f', str(p), '-l', str(p), '-singlefile', '-cropbox', '-r', f'{r:.4f}', '-gray', '-png', job['pdf'], out[:-4]], p)
        w, h = Image.open(out).size
        info[str(p)] = dict(img_w=w, img_h=h, dpi=dpi, rotate=rot, crop=crop,
                            media=[float(mb.left), float(mb.bottom), float(mb.right), float(mb.top)],
                            user_unit=uu, pdf_sha=sha, kind=kind, image_ppi=ppi)
        # the box we rendered must give this pixel size (catches box/rotation mismatches early)
        Wu, Hu = (crop[2] - crop[0]) * uu, (crop[3] - crop[1]) * uu
        ew, eh = (Hu, Wu) if rot in (90, 270) else (Wu, Hu)
        if abs(ew * r / uu / 72 - w) > 2 or abs(eh * r / uu / 72 - h) > 2:
            print(f'WARNING page {p}: raster {w}x{h} differs from the expected CropBox size '
                  f'{ew * r / uu / 72:.0f}x{eh * r / uu / 72:.0f}')
        print(f'rendered page {p}: {w}x{h} at {dpi} dpi ({kind}{", image " + str(ppi) + " ppi" if ppi else ""})')
    info['_pdf'] = dict(path=job['pdf'], sha=sha, pages=n)
    write_json_atomic(info_path, info, indent=1)


if __name__ == '__main__':
    main()
