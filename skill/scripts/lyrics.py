"""Lyric syllables under a staff: OCR / PDF text layer / typed text, aligned to the notes, ready for IPA.

usage:
  lyrics.py detect job.json (--score work/score.json --parts P4 | --notes notes_final.json) [--verse 0]
                   [--lang chi_tra] [--roman-band 1 --roman-lang vie] [--source auto|pdftext|ocr]
       -> work/lyrics_template.json {sid: {page, s, band, bands, syllables:[{x, text, roman, hy, note, align}]}}
  lyrics.py set job.json SID "thinn kah tē tiong-kan ..." [--field roman|text]
       typed/verified text replaces OCR, syllable by syllable (hyphens = word continues); counts must match
  lyrics.py sheets job.json [--lyrics lyrics_template.json]      review crops: band box, text, roman, IPA, note link
  lyrics.py text job.json [--lyrics lyrics_final.json] [--target zh-TW]   phrases with anchors -> translation.json
  lyrics.py mark job.json SID[,SID] --evidence IMG [--reviewer X]    line compared with the print (3.0, hash-bound)
Coordinates are pixels of work/pages/p-NNN.png (original page). Alignment: syllables -> notes by an
order-preserving dynamic programme (cost = x distance; notes may stay without syllable = melisma, a syllable
without a note is flagged "align": "none"). A missing verse is an ERROR (v1 silently used the last line).
OCR text is a draft: status "ocr" until checked/typed ("checked").
"""
import argparse, html, json, os, re, shutil, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi
sys.path.insert(0, os.path.dirname(__file__))
from common import (load_job, wpath, binarize, line_at, find_font, rect_to_orig, die, write_json_atomic,
                    register_text_font, EXIT_BLOCKED)


def staves_from_score(job, sc, parts, voice=None):
    from midi import resolve_parts
    pids = resolve_parts(sc, parts) if parts else [p['id'] for p in sc['parts']]
    out = []
    for k, st in enumerate(sc.get('layout', {}).get('staves', [])):
        if st['part'] not in pids:
            continue
        top = st['lines'][0]; bot = st['lines'][4]
        xs = [p[0] for p in top]
        s = float(np.mean([b[1] - t[1] for t, b in zip(top, bot)])) / 4
        notes = []
        for e in sc['events']:
            if e['part'] != st['part'] or e['staff'] != st['staff'] or e['rest'] or (voice and e['voice'] != voice):
                continue
            bx = [n['src']['bbox'] for n in e['notes'] if n.get('src', {}).get('bbox') and n['src']['page'] == st['page']]
            if not bx:
                continue
            x = float(np.mean([b[0] + b[2] / 2 for b in bx]))
            y = float(np.mean([b[1] + b[3] / 2 for b in bx]))
            ty = float(np.interp(x, [p[0] for p in top], [p[1] for p in top]))
            by = float(np.interp(x, [p[0] for p in bot], [p[1] for p in bot]))
            if not (ty - 7 * s <= y <= by + 7 * s):        # systems share the x range: keep this staff's notes only
                continue
            if st['left'] - 5 <= x <= st['right'] + 5 and not all(n.get('tie') in ('stop', 'continue') for n in e['notes']):
                notes.append(dict(x=x, id=e['id'], measure=e['measure']))
        out.append(dict(sid=f"{st['part']}|{st['page']}|s{st['system']}", part=st['part'], page=st['page'],
                        x0=st['left'], x1=st['right'], top=lambda x, L=top: float(np.interp(x, [p[0] for p in L], [p[1] for p in L])),
                        bot=lambda x, L=bot: float(np.interp(x, [p[0] for p in L], [p[1] for p in L])), s=s,
                        notes=sorted(notes, key=lambda n: n['x'])))
    return out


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
                        notes=sorted(ded.values(), key=lambda n: n['x'])))
    return out


def text_bands(b, st, next_top=None):
    s = st['s']
    xm = (st['x0'] + st['x1']) / 2
    ya = int(st['bot'](xm) + 1.0 * s)
    yb = int(min(st['bot'](xm) + 12 * s, (next_top - 0.6 * s) if next_top else 1e9, b.shape[0] - 1))
    x0, x1 = int(st['x0']), int(st['x1'])
    win = b[ya:yb, x0:x1]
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


def ocr_band(gray, x0, x1, yt, ybot, s, lang):
    pad = int(0.45 * s)
    crop = gray[max(0, yt - pad):ybot + pad, int(x0):int(x1)]
    img = Image.fromarray(crop)
    with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as f:
        img.save(f.name)
        out = subprocess.run(['tesseract', f.name, '-', '-l', lang, '--psm', '7', 'tsv'], capture_output=True, text=True).stdout
    os.unlink(f.name)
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
    out = subprocess.run(['pdftotext', '-f', str(page), '-l', str(page), '-bbox', '-cropbox', job['pdf'], '-'],
                         capture_output=True, text=True).stdout
    l, b_, r, t = info['crop']
    rot = info['rotate']
    Wd = info['img_w']
    k = Wd / ((t - b_) if rot in (90, 270) else (r - l))
    words = []
    for m in re.finditer(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)</word>', out):
        x0, y0, x1, y1 = (float(m.group(i)) for i in range(1, 5))     # pdftotext: already the displayed orientation
        words.append(dict(x0=x0 * k, x1=x1 * k, y0=y0 * k, y1=y1 * k, text=html.unescape(m.group(5))))
    return words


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
    if a.score:
        from score import load
        sts = staves_from_score(job, load(a.score), parts, a.voice)
    else:
        sts = staves_from_notes(job, json.load(open(a.notes if os.path.isabs(a.notes) else wpath(job, a.notes))), parts)
    if a.pages:
        from common import parse_pages
        keep = set(parse_pages(a.pages, info['_pdf']['pages']))
        sts = [st for st in sts if st['page'] in keep]
    have_ocr = shutil.which('tesseract') is not None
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
        bands = text_bands(b, st, min(below) if below else None)
        if a.verse >= len(bands):
            problems.append(f'{st["sid"]}: verse {a.verse} requested, only {len(bands)} text line(s) found')
            continue
        band = bands[a.verse]
        syl = []
        if a.source in ('auto', 'pdftext') and info[str(p)].get('kind') == 'vector':
            if p not in pdfw:
                pdfw[p] = pdf_words(job, p, info[str(p)])
            for w in pdfw[p]:
                cy = (w['y0'] + w['y1']) / 2
                if st['x0'] <= (w['x0'] + w['x1']) / 2 <= st['x1'] and band[0] - 0.5 * st['s'] <= cy <= band[1] + 0.5 * st['s']:
                    syl.append(dict(x0=round(w['x0']), x1=round(w['x1']), x=round((w['x0'] + w['x1']) / 2),
                                    text=w['text'].strip('-–'), hy=w['text'].endswith('-'), status='pdftext'))
        if not syl and a.source in ('auto', 'ocr'):
            if not have_ocr:
                die('tesseract not installed: type the text with "lyrics.py set" instead')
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


def cmd_set(a):
    job = load_job(a.job)
    path = wpath(job, a.lyrics)
    lyr = json.load(open(path))
    if a.sid not in lyr:
        die(f'{a.sid} not in {path}; have {[k for k in lyr if not k.startswith("_")][:10]}')
    toks = []
    for w in a.text.split():
        parts = [p for p in re.split(r'-+', w) if p]
        for k, p in enumerate(parts):
            # "lov- _ ers": a trailing hyphen still joins the next syllable (v2.2: it was dropped, so the word
            # split in two and got no pronunciation)
            toks.append((p, k < len(parts) - 1 or (w.endswith('-') and p != '_')))
    if a.band is not None:
        bands = lyr[a.sid]['bands']
        if not 0 <= a.band < len(bands):
            die(f'{a.sid}: band {a.band} not in 0..{len(bands) - 1} (see the green boxes on the lyric sheet)')
        lyr[a.sid]['band'] = bands[a.band]
    syl = lyr[a.sid]['syllables']
    if a.by_notes or len(toks) != len(syl):
        if a.field != 'text' and not a.by_notes:
            die(f'{a.sid}: {len(toks)} syllables typed, {len(syl)} on the page: type the text line first (--by-notes)')
        if a.field == 'text':
            # rebuild from the notes: one token per sung note in order, "_" = this note continues the
            # previous syllable (melisma), so positions come from the music, not from OCR boxes
            notes = lyr[a.sid].get('notes') or []
            # a note tied from the previous one never starts a syllable: skip it without a "_" (v2.2 try-and-
            # error: every tie needed a hand-typed "_" and one missing marker shifted the rest of the line)
            try:
                from score import load as _load
                _sc = _load(wpath(job, 'score.json'))
                # 3.0: the line's notes are EVENT ids (detect stores e['id']); v2.2 compared them with note ids,
                # so the skip never fired and a tie added after detect shifted every later syllable
                tied_in = {e['id'] for e in _sc['events']
                           if e['notes'] and all(n.get('tie') in ('stop', 'continue') for n in e['notes'])}
                tied_in |= {n['id'] for e in _sc['events'] for n in e['notes'] if n.get('tie') in ('stop', 'continue')}
            except Exception:
                tied_in = set()
            if not a.keep_ties:
                notes = [x for x in notes if x['id'] not in tied_in]
            new, j = [], 0
            for p, hy in toks:
                while j < len(notes) and p == '_':
                    j += 1; p = None
                if p is None:
                    continue
                if j >= len(notes):
                    die(f'{a.sid}: more syllables than notes ({len(notes)}) - check "_" melisma markers')
                new.append(dict(x=round(notes[j]['x']), text=p, hy=hy, note=notes[j]['id'], align='ok', status='checked'))
                j += 1
            if j != len(notes) and not a.partial:
                die(f'{a.sid}: the typed line covers {j} of {len(notes)} notes (tied-into notes excluded) - a missing '
                    f'"_" or syllable shifts every later syllable; type the whole line or pass --partial')
            lyr[a.sid]['syllables'] = syl = new
            toks = [(t['text'], t['hy']) for t in new]
        elif len(toks) != len(syl):
            die(f'{a.sid}: {len(toks)} romanized syllables for {len(syl)} text syllables')
    for t, (p, hy) in zip(syl, toks):
        t[a.field] = p
        if a.field == 'text':
            t['hy'] = hy
        t['status'] = 'checked'
    write_json_atomic(path, lyr, indent=1)
    print(f'{a.sid}: {len(toks)} syllables set ({a.field})')


def cmd_sheets(a):
    job = load_job(a.job)
    lyr = json.load(open(wpath(job, a.lyrics)))
    outdir = wpath(job, a.out); os.makedirs(outdir, exist_ok=True)
    fpath = find_font(['/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'])           # Latin, IPA
    cjk = find_font(['/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
                     '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc', '/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf'])
    rows = []
    for sid_, r in lyr.items():
        if sid_.startswith('_'):
            continue
        im = Image.open(os.path.join(wpath(job, 'pages'), f'p-{r["page"]:03d}.png')).convert('RGB')
        d = ImageDraw.Draw(im)
        s = r['s']
        f = ImageFont.truetype(fpath, max(12, int(1.1 * s)))
        fc = ImageFont.truetype(cjk, max(12, int(1.1 * s))) if cjk else f
        yt, yb = r['band']
        d.rectangle([r['x0'], yt, r['x1'], yb], outline=(0, 170, 0), width=2)
        for i, t in enumerate(r['syllables']):
            col = (0, 60, 220) if t.get('align') == 'ok' else (220, 0, 0)
            d.text((t['x'], yb + 1.6 * s), t['text'], fill=col, font=fc, anchor='ms')
            if t.get('roman'):
                d.text((t['x'], yb + 2.9 * s), t['roman'], fill=(0, 120, 0), font=f, anchor='ms')
            pr = t['pron'] if 'pron' in t else t.get('ipa')
            if pr:
                d.text((t['x'], yb + 4.2 * s), pr, fill=(150, 0, 120), font=f, anchor='ms')
            d.text((t['x'], yb + 5.4 * s), str(i), fill=(200, 0, 0), font=f, anchor='ms')
        rows.append(im.crop((max(0, int(r['x0']) - 20), int(yt - 7 * s), int(r['x1']) + 20, int(yb + 6 * s))))
    for i in range(0, len(rows), 4):
        grp = rows[i:i + 4]
        sheet = Image.new('RGB', (max(g.width for g in grp), sum(g.height for g in grp)), 'white')
        y = 0
        for g in grp:
            sheet.paste(g, (0, y)); y += g.height
        sheet.save(os.path.join(outdir, f'l{i // 4:03d}.png'))
    print('sheets in', outdir)


def cmd_text(a):
    """phrases (split at punctuation / word count) with anchors SID#k, for translation and expression notes"""
    job = load_job(a.job)
    lyr = json.load(open(wpath(job, a.lyrics)))
    phrases, cur, words = [], None, []

    def flush():
        nonlocal cur, words
        if cur and words:
            cur['text'] = ' '.join(words)
            phrases.append(cur)
        cur, words = None, []
    word, start, cur_part = '', None, None

    def _order(k):
        # 3.0: one part's lines in reading order (as phonetics.py since 2.2), so 'a-' at a system break joins
        # the same part's next line, not the next part's first word ('aWith a hey' on the real run)
        p_, pg_, s_ = (k.split('|') + ['', '', ''])[:3]
        return (p_, int(pg_) if pg_.isdigit() else 0, s_)
    for sid_ in sorted((k for k in lyr if not k.startswith('_')), key=_order):
        rec = lyr[sid_]
        if sid_.split('|')[0] != cur_part:
            if word:                                   # a part's last line ended on a hyphen
                if cur is None:
                    cur = dict(start)
                words.append(word)
            flush(); word = ''
            cur_part = sid_.split('|')[0]
        carried = bool(word)          # this line starts by finishing the previous line's last word
        for i, t in enumerate(rec['syllables']):
            if not word:
                start = dict(anchor=f'{sid_}#{i}', page=rec['page'], x=t['x'])
            word += t['text'] + ('-' if t.get('hy') else '')
            if not t.get('hy'):
                if cur is None:
                    cur = dict(start)
                words.append(word); word = ''
                if re.search(r'[.,;:!?。，；：！？]$', words[-1]) or len(words) >= a.max_words or carried:
                    flush()     # a carried word closes its phrase: the gate's source text ends with that word
                carried = False
        if not word:            # a word hyphenated over the system break keeps its phrase open
            flush()
    if word:
        if cur is None:
            cur = dict(start)
        words.append(word)
    flush()
    out = dict(language=a.target, phrases=[dict(p, translation='', note='') for p in phrases])
    write_json_atomic(wpath(job, a.out), out, indent=1)
    print(f'{len(phrases)} phrases -> {wpath(job, a.out)}')


def cmd_mark(a):
    """3.0 (P0-06): a lyric line compared with the print - its syllable texts, hyphens, note links and the evidence
    image are hashed; any later change to the line makes the review stale (textqa.line_hash)"""
    import qa, textqa
    job = load_job(a.job)
    root = os.path.dirname(job['_path'])
    lp = wpath(job, a.lyrics)
    lyr = json.load(open(lp))
    ev = json.loads(a.evidence) if a.evidence.strip().startswith('{') else dict(kind='image', ref=a.evidence)
    ok, why = qa.evidence_ok(root, ev)
    if not ok:
        die(why)
    sids = [x for x in a.sids.split(',') if x.strip()]
    import score as SC
    sp = wpath(job, 'score.json')
    if not os.path.exists(sp):
        die('lyrics.py mark binds the line to the timing of its notes: work/score.json is needed')
    sc = SC.load(sp)
    for sid in sids:
        rec = lyr.get(sid)
        if not rec or not rec.get('syllables'):
            die(f'{sid}: no such line with syllables in {a.lyrics}')
        if any(t.get('status') != 'checked' for t in rec['syllables']) and not a.check_all:
            die(f'{sid}: some syllables are still OCR drafts - type / verify them (lyrics.py set), or --check-all if '
                'every syllable was compared with the print now')
        if a.check_all:
            for t in rec['syllables']:
                t['status'] = 'checked'
        if a.shared_voices:
            rec['shared_voices'] = [v.strip() for v in a.shared_voices.split(',') if v.strip()]
        un = textqa.unlisted_sung_events(rec, sc, sid.split('|')[0], textqa.sibling_listed(lyr, sid))
        if un:
            die(f'{sid}: the line does not list {len(un)} sung events of its bars ({un[:3]}) - re-align it first')
        rec['review'] = dict(hash=textqa.line_hash(rec, sc), evidence=ev, reviewer=a.reviewer, at=qa.now(),
                             binds='text, hyphens, note links, timing of the sung events (rc3)')
    write_json_atomic(lp, lyr, indent=1)
    print(f'{len(sids)} lines marked reviewed in {a.lyrics}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('detect'); p.add_argument('job'); p.add_argument('--score', default=''); p.add_argument('--notes', default='')
    p.add_argument('--parts', default=''); p.add_argument('--lang', default='eng'); p.add_argument('--verse', type=int, default=0)
    p.add_argument('--roman-band', type=int, default=None); p.add_argument('--roman-lang', default='vie')
    p.add_argument('--voice', default=None, help='score route: the voice that carries this lyric line')
    p.add_argument('--pages', default='')
    p.add_argument('--source', default='auto', choices=['auto', 'pdftext', 'ocr']); p.add_argument('--out', default='lyrics_template.json')
    p = sp.add_parser('set'); p.add_argument('job'); p.add_argument('sid'); p.add_argument('text')
    p.add_argument('--field', default='text', choices=['text', 'roman']); p.add_argument('--lyrics', default='lyrics_template.json')
    p.add_argument('--by-notes', action='store_true', help='place typed syllables on the notes in order ("_" = melisma;'
                   ' notes tied from the previous note are skipped automatically)')
    p.add_argument('--keep-ties', action='store_true', help='with --by-notes: tied-into notes need their own "_"')
    p.add_argument('--partial', action='store_true', help='with --by-notes: allow a line that covers only the first notes')
    p.add_argument('--band', type=int, default=None, help='which detected text line is this verse (0 = top)')
    p = sp.add_parser('sheets'); p.add_argument('job'); p.add_argument('--lyrics', default='lyrics_template.json')
    p.add_argument('--out', default='lyrics_review')
    p = sp.add_parser('text'); p.add_argument('job'); p.add_argument('--lyrics', default='lyrics_final.json')
    p.add_argument('--target', default='zh-TW'); p.add_argument('--max-words', type=int, default=14)
    p.add_argument('--out', default='translation.json')
    p = sp.add_parser('mark'); p.add_argument('job'); p.add_argument('sids', help='SID[,SID...]')
    p.add_argument('--evidence', required=True, help='the review sheet / page image compared (or evidence JSON)')
    p.add_argument('--shared-voices', default='', help='3.0.0-rc4: divisi voices of the staff that sing THIS line\'s '
                   'words (no text of their own), e.g. 2 - recorded on the line and bound into its review hash')
    p.add_argument('--lyrics', default='lyrics_final.json'); p.add_argument('--reviewer', default='unknown')
    p.add_argument('--check-all', action='store_true', help='every syllable of these lines was compared now')
    a = ap.parse_args()
    {'detect': cmd_detect, 'set': cmd_set, 'sheets': cmd_sheets, 'text': cmd_text, 'mark': cmd_mark}[a.cmd](a)


if __name__ == '__main__':
    main()
