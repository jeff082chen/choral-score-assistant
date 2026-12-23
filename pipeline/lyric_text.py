"""The text lines printed under the sung staves and the syllables on them: read once, by fuse.py, and kept in
fused.json (st['lyric_text']), so that slur-new-word (fuse.py) and the lyrics (lyrics_detect.py, which puts the
syllables on the notes) go by the same text.

A sung staff is a staff voices.py gives the role voice with a voice named (sung_staff); the text under any other
staff (a keyboard's pedal marks, a cue, the words of the staff below) is not read here.
The lines are found in the image of the page (lyrics_detect.text_bands). On a page with a text layer (vector) the
words of every line are taken from it; on a page of pixels only the first line is read, by OCR (one tesseract
call a staff, as the lyrics step made before), and the other lines stay unread (None): reading them would cost one
OCR call more a line. The OCR of a line is kept in work/ocr/lyrics-p-NNN.LANG.json under ocr.key: the
line's pixels, where they start, the language, tesseract's parameters, language folder and version (as the page
and margin OCR of voices.py in work/ocr): a staff that moves reads its line again."""
import json, os, re
import numpy as np
from PIL import Image
from common import binarize, line_at, rect_to_orig, wpath
from jsonio import dump_atomic
import lyrics_detect as LD
import ocr as OCR


def sung_staff(role):
    """a staff whose text is lyrics: voices.py gave it the role voice and named a voice (a staff the user said is
    sung counts too: questions.apply_answers has set its role)"""
    return role.get('role') == 'voice' and bool(role.get('voices'))


def staff_records(systems, roles):
    """one record per sung staff: sid, page, x0, x1, s (spacing), segs (top line), part; roles: per system, per
    staff, the role from voices.py"""
    recs = []
    for s, r in zip(systems, roles):
        for k, (st, role) in enumerate(zip(s['staves'], r)):
            if not sung_staff(role):
                continue
            x1 = st.get('x1', s['extents'][-1][1])
            recs.append(dict(sid=f'p{s["page"]}.s{s["system"]}.st{k}', part='+'.join(role['voices']), page=s['page'],
                             x0=st['x0'], x1=x1, s=st['spacing'],
                             segs=[[st['x0'], st['top'], st['spacing']], [x1, st['top'], st['spacing']]]))
    return recs


def geometry(job, r):
    """the staff as lyrics_detect.text_bands takes it: its lines in pixels of the page image (work/pages)"""
    conv = lambda x, y: rect_to_orig(job, r['page'], x, y)[1]
    segs = r['segs']
    return dict(r, top=lambda x: conv(x, line_at(segs, x)[0]),
                bot=lambda x: conv(x, line_at(segs, x)[0] + 4 * line_at(segs, x)[1]))


def read(job, recs, lang='eng', source='auto', ocr=None):
    """-> {sid: dict(bands=[[top, bottom], ...], lines=[syllables of each line, or None where not read], lang)}, and
    passed_over=[top, bottom] where the first line found was too low to be read as lyrics (rule low-line).
    ocr(gray, x0, x1, top, bottom, s, lang) reads a line (lyrics_detect.ocr_band; a test passes its own)"""
    ocr = ocr or LD.ocr_band
    info = json.load(open(wpath(job, 'page_info.json')))
    out = {}
    by_page = {}
    for r in recs:
        by_page.setdefault(r['page'], []).append(geometry(job, r))
    for p, sts in sorted(by_page.items()):
        img = os.path.join(wpath(job, 'pages'), f'p-{p:03d}.png')
        gray = np.array(Image.open(img).convert('L'))
        b = binarize(gray)
        vector = source in ('auto', 'pdftext') and info[str(p)].get('kind') == 'vector'
        words = LD.pdf_words(job, p, info[str(p)]) if vector else []
        cpath = os.path.join(wpath(job, 'ocr'), f'lyrics-p-{p:03d}.{lang}.json')
        # readings by ocr.key of the line's pixels (and where they start: the syllables' x count from there)
        cache = {k: v for k, v in (json.load(open(cpath)) if os.path.exists(cpath) else {}).items() if len(k) == 64}
        n = len(cache)
        for st in sts:
            xm = (st['x0'] + st['x1']) / 2
            below = [o['top'](xm) for o in sts if o['top'](xm) > st['bot'](xm) + 2 * st['s']]
            bands, passed = LD.lyric_lines(LD.text_bands(b, st, min(below) if below else None), st['s'])
            lines = []
            for i, band in enumerate(bands):
                syl = LD.band_words(words, st, band) if vector else []
                if not syl and source in ('auto', 'ocr') and i == 0:
                    key = OCR.key(LD.band_crop(gray, st['x0'], st['x1'], band[0], band[1], st['s']), lang, LD.BAND_ARGS, st['x0'])
                    if key not in cache:
                        cache[key] = ocr(gray, st['x0'], st['x1'], band[0], band[1], st['s'], lang)
                    syl = cache[key]
                lines.append(syl if syl or vector or i == 0 else None)
            out[st['sid']] = dict(bands=[list(x) for x in bands], lines=lines, lang=lang)
            if passed:
                out[st['sid']]['passed_over'] = list(passed)
        if len(cache) > n:
            os.makedirs(os.path.dirname(cpath), exist_ok=True)
            dump_atomic(cache, cpath, ensure_ascii=False)
    return out


def said_passed_over(fused, voices):
    """what the report says of the staves whose first text line was passed over (rule low-line), one line a staff"""
    out = []; bar0 = 0
    for s, v in zip(fused['systems'], voices['systems']):
        for st, role in zip(s['staves'], v['staves']):
            line = (st.get('lyric_text') or {}).get('passed_over')
            if line:
                out.append(f'- bars {bar0 + 1}-{bar0 + s["ncol"]} {"+".join(role["voices"])} (page {s["page"]}, system {s["system"] + 1}): the first '
                           f'text line under the staff is lower than a line of lyrics usually is ({(line[1] - line[0]) / st["spacing"]:.2f} staff '
                           'spacings); the line under it was read as the lyrics')
        bar0 += s['ncol']
    return out


def starts_read(syllables, words, sp):
    """the word starts (x, words) of the page OCR that the lyric text has a syllable at: a syllable with a letter
    in it (not a dash, a dot, or the private glyph a text layer draws an extender with) from a staff spacing before
    the word start to half a staff spacing past its end"""
    import rules
    lo, hi = rules.value('slur-new-word', 'syllable_before'), rules.value('slur-new-word', 'syllable_after')
    syl = [t for t in syllables if re.search(r'[^\W\d_]', t.get('text') or '')]
    return [w for w in words if any(t['x0'] - lo * sp <= w <= t['x1'] + hi * sp for t in syl)]
