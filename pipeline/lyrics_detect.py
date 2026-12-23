"""Lyric syllables under a staff: OCR / PDF text layer / typed text, aligned to the notes, ready for IPA.

usage:
  lyrics_detect.py detect job.json --notes notes_final.json [--verse 0]
                   [--lang chi_tra] [--roman-band 1 --roman-lang vie] [--source auto|pdftext|ocr]
       -> work/lyrics_template.json {sid: {page, s, band, bands, syllables:[{x, text, roman, hy, note, align}]}}
Moved from the old skill's scripts/lyrics.py (removed; tag skill-v3.0.1) with only the detect command on the notes the pipeline gives (pipeline/lyrics.py);
the score route (--score, --voice) and the commands set, sheets, text and mark were removed with it.
Coordinates are pixels of work/pages/p-NNN.png (original page). Alignment: syllables -> notes by an
order-preserving dynamic programme (cost = x distance; notes may stay without syllable = melisma, a syllable
without a note is flagged "align": "none"). A missing verse is an ERROR (v1 silently used the last line).
OCR text is a draft: status "ocr" until checked/typed ("checked").
"""
import argparse, copy, html, json, os, re, sys, tempfile
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from common import (load_job, wpath, binarize, line_at, rect_to_orig, write_json_atomic,
                    EXIT_BLOCKED)
import ocr


def staves_from_notes(job, recs, parts):
    out = []
    for r in recs:
        if parts and r['part'] not in parts:
            continue
        p = r['page']
        segs = r['segs']
        conv = lambda x, y, p=p: rect_to_orig(job, p, x, y)[1]
        notes = [dict(x=n['x'], id=n['id']) for n in r['notes'] if not n.get('tie_prev')]
        ded = {}
        for n in notes:
            ded.setdefault(round(n['x'] / (0.8 * r['s'])), n)
        out.append(dict(sid=r['sid'], part=r['part'], page=p, x0=r['x0'], x1=r['x1'], s=r['s'],
                        top=lambda x, segs=segs, conv=conv: conv(x, line_at(segs, x)[0]),
                        bot=lambda x, segs=segs, conv=conv: conv(x, line_at(segs, x)[0] + 4 * line_at(segs, x)[1]),
                        notes=sorted(ded.values(), key=lambda n: n['x']), read=r.get('read')))
    return out


def clear_of_staff(b, st, down):
    """the page (black and white) from the top line of the staff to row down, over its width, without the ink that
    reaches into the staff: a stem, a flag, a beam or a note on ledger lines hangs from the staff, a word does not. The
    staff under it hangs from it too, by the line down the left edge of the system
    -> (row of the page it starts at, pixels)"""
    x0, x1 = int(st['x0']), int(st['x1'])
    xs, ends = np.arange(x0, x1), (x0, x1)
    bot = np.interp(xs, ends, [st['bot'](x) for x in ends])
    y0 = max(0, int(min(st['top'](x) for x in ends)))
    win = b[y0:down, x0:x1]
    lab, n = ndi.label(win)
    ys = np.arange(y0, y0 + win.shape[0])[:, None]
    hangs = np.zeros(n + 1, bool)
    hangs[lab[ys <= bot]] = True
    return y0, win & ~hangs[lab]


def text_bands(b, st, next_top=None):
    """the text lines under a staff, from the top down: [(top row, bottom row), ...]"""
    s = st['s']
    xm = (st['x0'] + st['x1']) / 2
    ya = int(st['bot'](xm) + 1.0 * s)
    down = int(min(st['bot'](xm) + 12 * s, b.shape[0] - 1))
    yb = int(min(down, (next_top - 0.6 * s) if next_top else 1e9))
    x0, x1 = int(st['x0']), int(st['x1'])
    y0, win = clear_of_staff(b, st, down + 1)         # past the next staff: what joins it to this one is there
    win = win[ya - y0:yb - y0]
    lab, n = ndi.label(win)
    mask = np.zeros_like(win)
    for i, sl in enumerate(ndi.find_objects(lab)):
        h = sl[0].stop - sl[0].start; w = sl[1].stop - sl[1].start
        if 0.35 * s <= h <= 2.4 * s and w <= 5 * s:
            mask[sl] |= lab[sl] == i + 1
    prof = mask.sum(axis=1)
    rows = np.where(prof > max(3, 0.004 * (x1 - x0)))[0]
    bands, cur = [], []
    for r in rows:
        if cur and r - cur[-1] > 0.35 * s:
            bands.append(cur); cur = []
        cur.append(r)
    if cur:
        bands.append(cur)
    # a text line is at least ~0.8 staff spaces tall; thinner bands are note heads, ledger lines or stems just
    # under the staff (v2.2 try-and-error: such a sliver was taken as the lyric line, so the IPA 'under the lyrics'
    # was aimed at the lyrics themselves)
    return [(int(ya + g[0]), int(ya + g[-1])) for g in bands if g[-1] - g[0] >= 0.8 * s]


def with_letter(syllables):
    """the syllables with a letter in them (not a dash, a dot, a digit, or the private glyph a text layer draws an extender with)"""
    return [t for t in syllables if re.search(r'[^\W\d_]', t.get('text') or '')]


def lyric_lines(bands, st, words):
    """the lines to read as lyrics, from the lines found under a staff (rule low-line); words: those of the page's text
    layer ([]: it has none): a first line they have a letter on is read however low it is
    -> (lines, the first line where it is passed over, or None)"""
    import rules
    if rules.on('low-line') and len(bands) > 1 and bands[0][1] - bands[0][0] < rules.value('low-line', 'height') * st['s'] \
            and not with_letter(band_words(words, st, bands[0])):
        return bands[1:], bands[0]
    return bands, None


def band_crop(gray, x0, x1, yt, ybot, s):
    """the pixels ocr_band reads for a text line"""
    pad = int(0.45 * s)
    return gray[max(0, yt - pad):ybot + pad, int(x0):int(x1)]


BAND_ARGS = ['--psm', '7', 'tsv']


def ocr_band(gray, x0, x1, yt, ybot, s, lang):
    crop = band_crop(gray, x0, x1, yt, ybot, s)
    img = Image.fromarray(crop)
    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
        img.save(f.name)
        got = ocr.tesseract([f.name, '-', '-l', lang] + BAND_ARGS, 'lyrics_detect.py (the words under a staff)')
    os.unlink(f.name)
    if got is None:
        return []                   # not read: no language pack
    out = got.decode('utf-8', 'replace')
    toks = []
    for line in out.splitlines()[1:]:
        f = line.split('\t')
        if len(f) < 12 or not f[11].strip():
            continue
        raw = f[11].strip()
        left, w = int(f[6]), int(f[8])
        if re.fullmatch(r'[-–]+', raw):
            if toks:
                toks[-1]['hy'] = True
            continue
        txt = raw.strip('|_—')
        if not txt or re.fullmatch(r'[-_–—.,;:!?\'"’‘“” |]+', txt):
            continue
        # CJK: one syllable per character
        pieces = list(txt) if re.fullmatch(r'[㐀-鿿豈-﫿]+', txt) else [p for p in re.split(r'(?<=\w)-(?=\w)', txt) if p]
        tot = sum(len(p) for p in pieces) or 1
        x = x0 + left
        for k, p in enumerate(pieces):
            pw = w * len(p) / tot
            hy = (k < len(pieces) - 1 and not re.fullmatch(r'[㐀-鿿]', p)) or p.endswith('-')
            toks.append(dict(x0=round(x), x1=round(x + pw), x=round(x + pw / 2), text=p.strip('-–'),
                             conf=float(f[10]), hy=hy, status='ocr'))
            x += pw
    return sorted(toks, key=lambda t: t['x'])


def pdf_words(job, page, info):
    """exact words of a vector text layer, in pixels of the displayed (rotated) page"""
    from render import pdftotext
    out = pdftotext(['-f', str(page), '-l', str(page), '-bbox', '-cropbox', job['pdf'], '-'], 'the text layer', page)
    l, b_, r, t = info['crop']
    rot = info['rotate']
    Wd = info['img_w']
    k = Wd / ((t - b_) if rot in (90, 270) else (r - l))
    words = []
    for m in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)</word>', out):
        x0, y0, x1, y1 = (float(m.group(i)) for i in range(1, 5))     # pdftotext: already the displayed orientation
        words.append(dict(x0=x0 * k, x1=x1 * k, y0=y0 * k, y1=y1 * k, text=html.unescape(m.group(5))))
    return words
def band_words(words, st, band):
    """the words of a page's text layer (pdf_words) on a text line under the staff, as syllables"""
    out = []
    for w in words:
        cy = (w['y0'] + w['y1']) / 2
        if st['x0'] <= (w['x0'] + w['x1']) / 2 <= st['x1'] and band[0] - 0.5 * st['s'] <= cy <= band[1] + 0.5 * st['s']:
            out.append(dict(x0=round(w['x0']), x1=round(w['x1']), x=round((w['x0'] + w['x1']) / 2),
                            text=w['text'].strip('-–'), hy=w['text'].endswith('-'), status='pdftext'))
    return out


HEAD_HALF = 0.59       # half a black notehead in staff spaces (SMuFL noteheadBlack advance 1.18 sp)


def align(syls, notes, s):
    """order-preserving syllable -> note assignment (DP); notes without a syllable = melisma continuation.

    3.0 (references/musescore-research.md, rule LYR-1): MuseScore centres a syllable under its notehead, but a
    syllable that starts a melisma (an extender, or a hyphenated syllable whose next note has no syllable) is
    LEFT-aligned with the notehead (style lyricsMelismaAlign = left, lyricsCenterDashedSyllables = false). A
    long melisma syllable's centre can therefore sit over the NEXT note. Each match is scored with the anchor
    the rule allows: centre-to-centre, or left-edge-to-head-left - the latter only if the next note gets no
    syllable (the DP enforces that), so a left anchor cannot excuse a misplaced ordinary syllable."""
    n, m = len(syls), len(notes)
    if not n:
        return
    INF = 1e18
    skip_syl = 6.0 * s
    nl = [nt.get('xl', nt['x'] - HEAD_HALF * s) for nt in notes]

    def cost(i, j, f):
        sy = syls[i]
        if f == 0:
            return abs(sy['x'] - notes[j]['x'])
        if sy.get('x0') is None or j == m - 1:
            return INF
        return abs(sy['x0'] - nl[j])
    # E[i][j][f]: syllables 0..i placed, syllable i on note j with anchor f (1 = left: note j+1 must stay empty)
    E = np.full((n, m, 2), INF)
    P = {}                                       # back pointers: (i, j, f) -> (i0, j0, f0) or None
    # U[i]: best cost with syllables 0..i where syllable i is NOT placed, ending after note `last`
    for i in range(n):
        for j in range(m):
            for f in (0, 1):
                c = cost(i, j, f)
                if c >= INF:
                    continue
                best, arg = (i * skip_syl, None)            # every earlier syllable unplaced
                if i > 0:
                    for i0 in range(i - 1, -1, -1):          # previous PLACED syllable i0, those between unplaced
                        pen = (i - 1 - i0) * skip_syl
                        for j0 in range(j):
                            for f0 in (0, 1):
                                if E[i0, j0, f0] >= INF or (f0 == 1 and j0 >= j - 1):
                                    continue
                                v = E[i0, j0, f0] + pen
                                if v < best:
                                    best, arg = v, (i0, j0, f0)
                        if pen > best:
                            break
                E[i, j, f] = best + c
                P[(i, j, f)] = arg
    # end: last placed syllable k, the rest unplaced
    best, end = n * skip_syl, None
    for k in range(n):
        for j in range(m):
            for f in (0, 1):
                v = E[k, j, f] + (n - 1 - k) * skip_syl
                if v < best:
                    best, end = v, (k, j, f)
    for sy in syls:
        sy['note'], sy['align'] = None, 'none'
        sy.pop('anchor', None)
    while end is not None:
        i, j, f = end
        d = cost(i, j, f)
        syls[i]['note'] = notes[j]['id']
        syls[i]['align'] = 'ok' if d < 2.5 * s else 'far'
        syls[i]['anchor'] = 'left' if f else 'center'
        end = P[(i, j, f)]


def cmd_detect(a):
    job = load_job(a.job)
    info = json.load(open(wpath(job, 'page_info.json')))
    parts = [p.strip() for p in a.parts.split(',') if p.strip()]
    sts = staves_from_notes(job, json.load(open(a.notes if os.path.isabs(a.notes) else wpath(job, a.notes))), parts)
    if a.pages:
        from common import parse_pages
        keep = set(parse_pages(a.pages, info['_pdf']['pages']))
        sts = [st for st in sts if st['page'] in keep]
    res, pdfw, problems = {}, {}, []
    allst = {}
    for st in sts:
        allst.setdefault(st['page'], []).append(st)
    for st in sts:
        p = st['page']
        gray = np.array(Image.open(os.path.join(wpath(job, 'pages'), f'p-{p:03d}.png')).convert('L'))
        b = binarize(gray)
        xm = (st['x0'] + st['x1']) / 2
        below = [o['top'](xm) for o in allst[p] if o['top'](xm) > st['bot'](xm) + 2 * st['s']]
        read = st.get('read') if a.source == 'auto' and (st.get('read') or {}).get('lang') == a.lang else None
        vector = a.source in ('auto', 'pdftext') and info[str(p)].get('kind') == 'vector'
        if read is None and vector and p not in pdfw:
            pdfw[p] = pdf_words(job, p, info[str(p)])
        bands = [tuple(x) for x in read['bands']] if read is not None else \
            lyric_lines(text_bands(b, st, min(below) if below else None), st, pdfw.get(p, []))[0]
        if a.verse >= len(bands):
            problems.append(f'{st["sid"]}: verse {a.verse} requested, only {len(bands)} text line(s) found')
            continue
        band = bands[a.verse]
        syl = []
        have = read is not None and a.verse < len(read['lines']) and read['lines'][a.verse] is not None
        if have:
            syl = copy.deepcopy(read['lines'][a.verse])        # the text fuse.py read (pipeline/lyric_text.py)
        elif vector:
            if p not in pdfw:
                pdfw[p] = pdf_words(job, p, info[str(p)])
            syl = band_words(pdfw[p], st, band)
        if not syl and not have and a.source in ('auto', 'ocr'):
            syl = ocr_band(gray, st['x0'], st['x1'], band[0], band[1], st['s'], a.lang)
        if a.roman_band is not None:
            rb = a.verse + a.roman_band
            if rb < len(bands):
                rom = ocr_band(gray, st['x0'], st['x1'], bands[rb][0], bands[rb][1], st['s'], a.roman_lang)
                # pair romanization tokens with the syllables in order (by x)
                for t in syl:
                    near = min(rom, key=lambda r: abs(r['x'] - t['x']), default=None)
                    if near and abs(near['x'] - t['x']) < 2.5 * st['s']:
                        t['roman'] = near['text']
        if not st['notes']:
            # nothing is sung on this staff here (rests): text under it belongs to another staff or is noise
            # (v2.2 try-and-error: OCR noise under a resting soprano became a 'word' with no pronunciation)
            syl = []
        align(syl, st['notes'], st['s'])
        res[st['sid']] = dict(page=p, s=st['s'], band=list(band), bands=[list(x) for x in bands], x0=st['x0'],
                              x1=st['x1'], syllables=syl, notes=[dict(x=n['x'], id=n['id']) for n in st['notes']])
        print(st['sid'], f'{len(bands)} text lines ->', ' '.join(t['text'] + ('-' if t.get('hy') else '') for t in syl))
    write_json_atomic(wpath(job, a.out), res, indent=1)
    for p_ in problems:
        print('ERROR', p_)
    unaligned = sum(1 for r in res.values() for t in r['syllables'] if t.get('align') != 'ok')
    print(f'-> {wpath(job, a.out)}; {unaligned} syllables not cleanly aligned; text status "ocr" = unchecked draft')
    if problems:
        sys.exit(EXIT_BLOCKED)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('detect'); p.add_argument('job'); p.add_argument('--notes', default='')
    p.add_argument('--parts', default=''); p.add_argument('--lang', default='eng'); p.add_argument('--verse', type=int, default=0)
    p.add_argument('--roman-band', type=int, default=None); p.add_argument('--roman-lang', default='vie')
    p.add_argument('--pages', default='')
    p.add_argument('--source', default='auto', choices=['auto', 'pdftext', 'ocr']); p.add_argument('--out', default='lyrics_template.json')
    a = ap.parse_args()
    cmd_detect(a)


if __name__ == '__main__':
    main()
