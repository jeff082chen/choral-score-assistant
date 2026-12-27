#!/usr/bin/env python3
"""Decide which staves are voices, name them, and follow each voice through the systems. No language model.

usage: voices.py JOB.json [--fused work/fused.json] [--out work/voices.json] [--lang eng]

Evidence, all from the page image through OCR (tesseract) and from the layout:
- a staff with words under it is sung (expression words such as cresc. or dim. are not lyrics);
- the two staves of a keyboard part are braced (the OMR engine reports the pair);
- the name printed left of a staff (Soprano, S., Ten., Bar. ...) names the voice, also when it names two
  ("Tenor and Bass", "S. A."): then the staff carries both and is split into upper and lower notes;
- a system with the same staves as the system before keeps the same voices in the same order; when the number of
  voice staves changes and nothing is printed, voices are matched in order by clef, and the system is flagged.
"""
import argparse, collections, csv, glob, io, json, os, re, statistics, sys, zipfile
import xml.etree.ElementTree as ET
os.environ.setdefault('OMP_THREAD_LIMIT', '1')      # see run.py: one thread per tesseract call
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from jsonio import dump_atomic  # noqa: E402
import bars as BAR  # noqa: E402
import decisions  # noqa: E402
import rules  # noqa: E402
import ocr  # noqa: E402
import free_repeats, leave_out, names_over  # noqa: E402
import playing_order  # noqa: E402
from common import binarize  # noqa: E402
from page_image import EDGE, braces, left_line, rest_signs  # noqa: E402

EXPRESSION = set('''cresc cresc. dim dim. rit rit. rall rall. poco a tempo mp mf pp ff sf sfz fp molto piu più meno mosso
accel accel. dolce legato staccato marcato sempre subito sub. div div. unis unis. tutti solo soli ten ten. espress
espress. cantabile leggiero sost sost. morendo allarg allarg. ritard ritard. ritenuto senza con ped ped. simile'''.split())
VOICE_NAMES = [   # (pattern on the cleaned label, voice)
    (r'^(s|sop|sopr|soprano|sopranos|soprani|cantus|superius|discantus)\.?\d?$', 'S'), (r'^(ms|mezzo|mezzosoprano)\.?$', 'Mz'),
    (r'^(a|alt|alto|altos|alti|contralto|altus)\.?\d?$', 'A'), (r'^(ct|countertenor|countertenors|contratenor)\.?\d?$', 'Ct'), (r'^(t|ten|tenor|tenors|tenori|tenore)\.?\d?$', 'T'),
    (r'^(bar|bari|barit|baritone|baritones)\.?\d?$', 'Bar'), (r'^(b|bass|basses|bassi|basso|bassus)\.?\d?$', 'B'),
]
INSTRUMENT_NAMES = r'^(pno|piano|pf|pianoforte|org|organ|kbd|keyboard|double|bass guitar|guitar|harp|vln|violin|cello|flute|' + '|'.join(w for k in ('percussion', 'whole words', 'short forms') for w in rules.words('instrument-named', k)) + r')\.?$'
INSTRUMENTS_ALONE = '(' + '|'.join(rules.words('instrument-named', 'alone')) + r')\.?'
DEFAULT_ORDER = {1: ['V'], 2: ['S', 'A'], 3: ['S', 'A', 'B'], 4: ['S', 'A', 'T', 'B'], 5: ['S', 'A', 'T', 'Bar', 'B'],
                 6: ['S1', 'S2', 'A', 'T', 'Bar', 'B'], 8: ['S1', 'S2', 'A1', 'A2', 'T1', 'T2', 'B1', 'B2']}


def ocr_words(image_path, lang='eng', max_side=3000, cache=None):
    """[(text, conf, x0, y0, x1, y1)] in the coordinates of the image: a file, or its grey pixels"""
    import cv2
    img = cv2.imread(image_path, 0) if isinstance(image_path, str) else image_path
    k = min(1.0, max_side / max(img.shape))
    small = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else img
    args = ['--psm', '11', 'tsv']
    key = ocr.key(small, lang, args, k)
    if cache and os.path.exists(cache):
        kept = json.load(open(cache))
        if isinstance(kept, dict) and kept.get('key') == key:          # the same pixels read the same way
            return [tuple(w) for w in kept['words']]
    ok, buf = cv2.imencode('.png', small)
    got = ocr.tesseract(['stdin', 'stdout', '-l', lang] + args, 'voices.py (the words of the page)', buf.tobytes())
    if got is None:
        return []                   # not read (no language pack): kept in no cache, so a run with the pack reads it
    out = []
    for row in csv.DictReader(io.StringIO(got.decode('utf-8', 'replace')), delimiter='\t', quoting=csv.QUOTE_NONE):
        t = (row.get('text') or '').strip()
        try:
            conf = float(row['conf']); x, y, w, h = (int(row[c]) / k for c in ('left', 'top', 'width', 'height'))
        except (ValueError, KeyError, TypeError):
            continue
        if t and conf >= 0:
            out.append((t, conf, x, y, x + w, y + h))
    if cache:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        dump_atomic(dict(key=key, words=out), cache, ensure_ascii=False)
    return out


def clean(t):
    return re.sub(r'[^a-zà-ÿ.]', '', t.lower())


def roman_numbers(text):
    """the text beside a staff with a Roman number set apart from the name (Soprano II, S.II) as a number, its strokes often read as l, | or !; not where
    a word goes on (Solo Instrument), and a single | or ! says nothing by itself (read_names)"""
    return re.sub(r'(?<=[A-Za-zà-ÿ])(?:\.\s*|\s+)([Il|!]{2,3}|[Il])\.?(?=$|[\s/&,+])', lambda m: str(len(m.group(1))), text)


SIDE_BY_SIDE = r'\bor\b|\band\b|[/,&+()\[\]]'         # between two names that each stand for themselves


def voice_beside(text):
    """the names of voices in a text that names an instrument too, side by side with it (Tenor or Trumpet, Soprano (Flute)); None where it does not. A
    voice's name right before an instrument's is part of that (Bass Clarinet, Tenor Sax)"""
    if not rules.on('voice-or-instrument'):
        return None
    parts = [p for p in re.split(SIDE_BY_SIDE, roman_numbers(text), flags=re.I) if clean(p)]; played = [names_in(p) is None for p in parts]
    sung = [p for p, x in zip(parts, played) if not x and (names_in(p) or any(re.match(SOLO_WORDS, clean(t)) for t in p.split()))]
    return ', '.join(sung) if any(played) and sung else None


def label_voices(text):
    """printed staff name -> list of voices it names ([] = unknown, None = an instrument); of a voice and an instrument side by side, the voice"""
    return names_in(voice_beside(text) or text)


def names_in(text):
    """label_voices of a text as one name. A number printed with
    the name belongs to it (A1, Tenor 2); after a one-letter name, l / I and Z are a badly read 1 and 2.
    A Roman number set apart from the name is one too (roman_numbers)."""
    text = roman_numbers(text)
    toks = [clean(t) for t in re.split(r'[\s/&,+]+|\band\b', text) if clean(t)]
    if any(re.match(INSTRUMENT_NAMES, t) for t in toks) or len(toks) == 1 and re.fullmatch(INSTRUMENTS_ALONE, toks[0]):
        return None
    out = []
    for raw in re.split(r'[\s/&,+]+|\band\b', text):
        m = re.fullmatch(r'([SATBsatb])([lIZz|!])', raw.strip()) or \
            re.fullmatch(r'([A-Za-zà-ÿ]+)\.?\s*([1-9])?\.?', raw.strip())
        if not raw.strip():
            continue
        if not m:
            if re.fullmatch(r'[1-9]\.?', raw.strip()) and out and not out[-1][-1].isdigit():
                out[-1] += raw.strip()[0]              # 'Tenor 2' read as two words
                continue
            return []
        t, num = clean(m.group(1)), m.group(2) or ''
        num = {'l': '1', 'I': '1', '|': '1', '!': '1', 'Z': '2', 'z': '2'}.get(num, num)
        for pat, v in VOICE_NAMES:
            if re.match(pat, t):
                out.append(v + num); break
        else:
            return []                                  # other text beside the staff: not a name
    return out


def read_names(texts):
    """label_voices of the texts beside the staves of one system. A single | or ! behind a name is the edge of the bracket more often than a I: it is
    the number 1 only where another staff of the system has that name with a 2"""
    names = [label_voices(t) for t in texts]; two = {v[:-1] for l in names for v in l or [] if v.endswith('2')}
    for k, t in enumerate(texts):
        one = label_voices(re.sub(r'(?<=[A-Za-zà-ÿ])(?:\.\s*|\s+)[|!]\.?\s*$', ' 1', t))
        if one and len(one) == 1 and one[0].endswith('1') and one[0][:-1] in two:
            names[k] = one
    return names


import numpy as np
import cv2
from fractions import Fraction as F


TEMPO_WORDS = [   # (pattern on the cleaned words of a line, what it does to the tempo)
    (r'\b(a tempo|tempo primo|tempo i)\b', 'a tempo'), (r'\b(rit|ritard|ritardando|rall|rallentando|riten|ritenuto|allarg|allargando)\b', 'slower'),
    (r'\b(accel|accelerando|string|stringendo)\b', 'faster'), (r'\bmeno mosso\b', 'meno mosso'), (r'\bpi[uù] mosso\b', 'piu mosso')]
ALSO_A_WORD = {'string'}       # abbreviations that are an ordinary word too (String Bass): a direction only with the full stop


def tempo_words(words):
    """tempo directions among OCR words -> [(left edge, right edge of the words matched, kind)]"""
    out = []
    ws = sorted(words, key=lambda w: w[2])
    for i, w in enumerate(ws):
        h = max(1.0, w[5] - w[3])
        nxt = next((v for v in ws[i + 1:i + 4] if abs((v[3] + v[5]) / 2 - (w[3] + w[5]) / 2) < h and 0 <= v[2] - w[4] < 3 * h), None)
        one, two = clean(w[0]).rstrip('.'), None
        if nxt:
            two = one + ' ' + clean(nxt[0]).rstrip('.')
        word_only = one in ALSO_A_WORD and '.' not in w[0]
        for pat, kind in TEMPO_WORDS:
            pair = bool(two and re.fullmatch(pat, two))
            if pair or re.fullmatch(pat, one) and not word_only:
                out.append((w[2], nxt[4] if pair else w[4], kind)); break
    return out


TEMPO_TERMS = {'grave', 'largo', 'larghetto', 'lento', 'adagio', 'adagietto', 'andante', 'andantino', 'moderato', 'allegretto', 'allegro',
               'vivace', 'vivo', 'presto', 'prestissimo'}


def tempo_term(words, ext, sp):
    """the tempo in words at the beginning of a system ('Andante espressivo'), as read, or None: from the first tempo
    term over the first bar on, the words that follow it on its line. No tempo is worked out from it."""
    ws = sorted((w for w in words if w[1] >= 50), key=lambda w: w[2])
    for i, w in enumerate(ws):
        if clean(w[0]).rstrip('.') not in TEMPO_TERMS or tempo_col(ext, w[2], w[4], sp) != 0:
            continue
        said, h = [w], max(1.0, w[5] - w[3])
        for v in ws[i + 1:]:
            if abs((v[3] + v[5]) / 2 - (w[3] + w[5]) / 2) >= h / 2:
                continue            # on another line
            if v[2] - said[-1][4] >= 1.5 * h or not re.fullmatch(r'[^\W\d_]+[.,;:]?', v[0]):
                break               # far from it, or no word: a note, a number, a bracket
            said.append(v)
        return ' '.join(v[0] for v in said).rstrip('.,;:')
    return None


def tempo_col(ext, x, x1, sp):
    """the bar column of a tempo direction. Words belong to the bar their middle stands over: they are often
    printed a little before the note they begin at, so that the left edge lies before the bar line. A metronome mark
    is known by its left edge alone (x1 None) and may start up to a staff space before its bar."""
    at = x + sp if x1 is None else (x + x1) / 2
    return max([c for c, (xa, xb) in enumerate(ext) if xa <= at] or [0])


def tempo_events(words, marks, ext, sp):
    """the tempo directions over a system, left to right, each at its bar: words = the OCR words over the first staff,
    marks = metronome_marks of the same region -> [dict(x, kind, col; of a mark also bpm, printed, unit, and
    unit_unsure=True where the note in front of the number was not made out)]"""
    events = [dict(x=x, kind='mark', bpm=float(bpm * unit), printed=bpm, unit=str(unit), col=tempo_col(ext, x, None, sp), **({} if sure else dict(unit_unsure=True)))
              for x, bpm, unit, sure in marks]
    events += [dict(x=x, kind=kind, col=tempo_col(ext, x, x1, sp)) for x, x1, kind in tempo_words(words)]
    return sorted(events, key=lambda e: e['x'])


def metronome_marks(gray, x0, x1, y0, y1, sp, lang='eng'):
    """Metronome marks ('note = number') in a region of the page, found by shape: an equals sign (two flat bars,
    one over the other) with a note standing in front of it; the number behind it is then read on its own.
    -> [(x on the page, beats per minute, note value in quarters, whether the note was made out)]"""
    X0, Y0 = int(max(0, x0)), int(max(0, y0))
    roi = gray[Y0:int(max(Y0, y1)), X0:int(x1)]
    if roi.size == 0 or min(roi.shape) < 8:
        return []
    k = 27.0 / sp                                   # work at a staff space of 27 px (text about 48 px high)
    roi = cv2.resize(roi, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA)
    _, bw = cv2.threshold(roi, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    n, lab, stats, cent = cv2.connectedComponentsWithStats(bw, 8)
    comps = [dict(i=i, x=s[0], y=s[1], w=s[2], h=s[3], a=s[4]) for i, s in enumerate(stats) if i and s[4] >= 12]
    out, done = [], set()
    for ex, wide, ey, kind in equals_signs(roi, comps):
        # the note: the tall component nearest to the left of the equals sign
        notes = [c for c in comps if c['x'] + c['w'] <= ex + 2 and ex - (c['x'] + c['w']) <= 60 and c['h'] >= 40
                 and c['y'] - 20 <= ey <= c['y'] + c['h'] + 20]
        if not notes:
            # a note printed at text size: its thin stem falls away when the whole region is made black and
            # white at once. The head left of the sign is looked at again by itself, with its own threshold.
            small = small_note(roi, comps, ex, ey, lab)
            whole = bool(small) and small[1] is not lab           # with its stem; a head alone only before a plain sign
            if small and (whole or kind == 'bars'):
                notes, lab = [small[0]], small[1]
        if not notes:
            continue
        nt = max(notes, key=lambda c: c['x'])
        if (nt['x'], nt['y']) in done:          # one note, one mark: a bar of its equals sign, thick enough, was taken for a sign once more
            continue
        value, sure = note_value(nt, comps, lab, ex)
        # before one block (which may be a thick dash): only a head beside it with its stem alone above, since a digit
        # can pass for a note with a flag ('20 - 30')
        if kind == 'block' and not (sure and value >= 1 and nt['y'] + nt['h'] / 2 < ey < nt['y'] + nt['h']):
            continue
        number = read_number(roi, comps, lab, ex + wide + 2, ey, lang)
        if number is None:
            continue
        # the indication starts where its line of text starts ('Adagio, note = 56' belongs to the bar under the A)
        left = nt['x']
        for c in sorted(comps, key=lambda c: -(c['x'] + c['w'])):
            if c['x'] < left and 0 <= left - (c['x'] + c['w']) <= 70 and c['h'] <= 110 \
                    and c['y'] + c['h'] >= ey - 40 and c['y'] <= ey + 40:
                left = c['x']
        out.append((X0 + left / k, number, value, sure)); done.add((nt['x'], nt['y']))
    return sorted(set(out))


def marks_over(gray, top, right, over, lang='eng'):
    """the metronome marks over a system: in the 9 staff spaces over its first staff, as metronome_marks gives them.
    When there is none, higher: a line for a reciter or a percussion player may stand between, or the mark stands at the
    edge of that strip. right = where the system ends, over = where the system before it on the page ends (0: none)"""
    sp = top['spacing']; x0 = top['x0'] - 6 * sp
    marks = metronome_marks(gray, x0, right, top['top'] - 9 * sp, top['top'] - sp, sp, lang)
    if not marks and top['top'] - 9 * sp > over:
        marks = metronome_marks(gray, x0, right, max(over, top['top'] - HIGHER * sp), top['top'] - 7 * sp, sp, lang)
    return marks


HIGHER = 22         # how far over the first staff a metronome mark is looked for, in staff spaces


def equals_signs(roi, comps):
    """the equals signs of a region (scaled to a staff space of 27 px) -> [(left edge, width, height of its middle,
    kind)]. Kinds: 'bars' two flat bars one over the other; 'dotted' the same with the dots of 'about equal' joined to
    them; 'block' printed so small that the two bars ran together: one full block, too high for a dash. The last two
    are common shapes: what stands before them has to be a note."""
    bars = [c for c in comps if c['w'] >= 1.6 * c['h'] and 14 <= c['w'] <= 80 and c['h'] <= 16]
    flat = lambda c: c['w'] >= 2.2 * c['h']
    out = [(a['x'], a['w'], (a['y'] + b['y'] + b['h']) / 2, 'bars' if flat(a) and flat(b) else 'dotted') for a in bars for b in bars
           if a is not b and a['y'] < b['y'] and abs(a['x'] - b['x']) <= 6 and abs(a['w'] - b['w']) <= 8 and b['y'] - a['y'] <= 30
           # a third bar over or under them: the character for 'three', not a sign
           and not any(c is not a and c is not b and flat(c) and abs(c['x'] + c['w'] / 2 - a['x'] - a['w'] / 2) <= 6
                       and a['y'] - 30 <= c['y'] <= b['y'] + 30 for c in bars)]
    return out + [(c['x'], c['w'], c['y'] + c['h'] / 2, 'block') for c in comps
                  if 14 <= c['w'] <= 40 and 9 <= c['h'] <= 24 and c['w'] >= 1.2 * c['h'] and c['a'] >= 0.75 * c['w'] * c['h']]


def in_row(roi, comps, lab, xa, ey):
    """the things that stand behind the equals sign on its line, one after another, everything else blanked, or None"""
    keep, end = [], xa
    for c in sorted((c for c in comps if c['x'] >= xa - 2 and c['y'] < ey + 14 and c['y'] + c['h'] > ey - 14 and c['h'] <= 60), key=lambda c: c['x']):
        if c['x'] - end > 45:
            break
        keep.append(c); end = max(end, c['x'] + c['w'])
    if not keep:
        return None
    y0, y1 = min(c['y'] for c in keep), max(c['y'] + c['h'] for c in keep)
    ink = cv2.dilate(np.isin(lab, [c['i'] for c in keep]).astype(np.uint8), np.ones((5, 5), np.uint8))
    return np.where(ink > 0, roi, 255).astype(np.uint8)[max(0, y0 - 3):y1 + 3, max(xa, keep[0]['x'] - 3):end + 3]


def read_number(roi, comps, lab, xa, ey, lang):
    """the number of a metronome mark: behind the equals sign (xa) on its line (ey). Read three times, at three
    sizes, from the row alone; the number read most often, of as many the one at the size it has. Where none is
    read, once more from the whole strip."""
    def read(crop, border):
        got = ocr.tesseract(['stdin', 'stdout', '-l', lang, '--psm', '7'], 'voices.py (a metronome mark)',
                            cv2.imencode('.png', cv2.copyMakeBorder(crop, *[border] * 4, cv2.BORDER_CONSTANT, value=255))[1].tobytes())
        m = got and re.match(r'\s*\(?(?:c\.?|cc?a\.?|circa)?\s*(\d{2,3})(?!\d)', got.decode('utf-8', 'replace'))
        return int(m.group(1)) if m and 30 <= int(m.group(1)) <= 240 else None
    row = in_row(roi, comps, lab, xa, ey)
    if row is not None:
        read_as = [read(row, 20), read(cv2.resize(row, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC), 40),
                   read(cv2.resize(row, None, fx=0.7, fy=0.7, interpolation=cv2.INTER_AREA), 20)]
        numbers = [n for n in read_as if n is not None]
        if numbers:
            return max(numbers, key=numbers.count)          # the first of as many
    strip = roi[max(0, int(ey - 45)):int(ey + 45), xa:xa + 260]
    return read(strip, 20) if strip.size else None


def small_note(roi, comps, ex, ey, lab):
    """a small note left of the equals sign at x = ex whose stem is not joined to its head in the black and white
    picture -> (the whole note as a component, the labels with it drawn in), (the head, the labels as they are) where
    no stem is seen, or None. The picture is the one
    metronome_marks scaled to a staff space of 27 px, so the sizes in pixels here are shares of a staff space
    (head 0.4 to 1 space high, stem and head 1.4 spaces or more, at most 2.2 spaces left of the sign)."""
    heads = [c for c in comps if c['x'] + c['w'] <= ex + 2 and ex - (c['x'] + c['w']) <= 60 and 10 <= c['h'] <= 30
             and 0.8 <= c['w'] / c['h'] <= 2.0 and c['a'] >= 0.45 * c['w'] * c['h'] and ey - 8 <= c['y'] + c['h'] / 2 <= ey + 30]
    heads.sort(key=lambda c: -c['x'])
    for hd in heads:
        x0, y0 = max(0, hd['x'] - 6), max(0, hd['y'] - 60)
        win = roi[y0:hd['y'] + hd['h'] + 3, x0:hd['x'] + hd['w'] + 14]
        if win.size == 0:
            continue
        # a hairline stem is light grey: everything clearly darker than the paper counts as ink here
        paper, ink = float(np.median(win)), float(win.min())
        bw = (win < paper - 0.12 * (paper - ink)).astype(np.uint8) * 255
        bw = cv2.dilate(bw, np.ones((3, 1), np.uint8))          # a stem broken into pieces is one stem
        n, lb, st, _ = cv2.connectedComponentsWithStats(bw, 8)
        i = lb[min(lb.shape[0] - 1, hd['y'] + hd['h'] // 2 - y0), min(lb.shape[1] - 1, hd['x'] + hd['w'] // 2 - x0)]
        if not i or st[i][3] < 38:           # no stem over or under the head: not a note
            continue
        new = lab.copy(); me = int(lab.max()) + 1
        new[y0:y0 + lb.shape[0], x0:x0 + lb.shape[1]][lb == i] = me
        return dict(i=me, x=x0 + st[i][0], y=y0 + st[i][1], w=st[i][2], h=st[i][3], a=st[i][4]), new
    return (heads[0], lab) if heads else None


def longest_run(row):
    """the first and last place of the longest run of ink in a row of a picture (there is some: rows of one glyph)"""
    ink = np.flatnonzero(row)
    parts = np.split(ink, np.flatnonzero(np.diff(ink) > 1) + 1)
    best = max(parts, key=len)
    return int(best[0]), int(best[-1])


def flags_on(mask, stem_up):
    """how many flags leave the stem of a note glyph: the most separate pieces of ink one above another in the four
    columns that begin two to the right of the stem, in the half away from the head"""
    h, w = mask.shape
    far = mask[:int(0.55 * h)] if stem_up else mask[-int(0.55 * h):]
    ink = far.sum(0)
    stem = int(np.argmax(ink >= 0.8 * ink.max()))
    while stem + 1 < w and ink[stem + 1] >= 0.8 * ink.max():
        stem += 1
    beside = far[:, stem + 2:stem + 6].astype(int)
    return int((np.diff(beside, axis=0, prepend=0) == 1).sum(0).max(initial=0))


# shares of the width of the head, for the note of a metronome mark: a flag reaches at least FLAG_REACH past it (seen:
# notes with a flag 0.46 to 0.73, without at most 0.09); a stem alone is at most STEM_ONLY wide. Both were set after
# looking at the 193 marks of 001-121: what they do there describes them and does not prove them
FLAG_REACH, STEM_ONLY = 0.25, 0.5


def note_value(nt, comps, lab, ex):
    """the value in quarters of a printed note glyph (component nt) standing left of x = ex, and whether it was made
    out: a note without a flag has only its stem in the half away from the head, a flag reaches past the head to the
    right. A glyph that shows neither (a flag under a stem that hangs down, a head cut off from its stem, no note at
    all) is taken as without a flag, and is not sure. A note with more than one flag is taken as an eighth, not sure."""
    mask = (lab[nt['y']:nt['y'] + nt['h'], nt['x']:nt['x'] + nt['w']] == nt['i']).astype(np.uint8)
    rows = mask.sum(1)
    stem_up = rows[:len(rows) // 2].mean() < rows[len(rows) // 2:].mean()
    head = mask[-int(0.42 * nt['h']):] if stem_up else mask[:int(0.42 * nt['h'])]
    # hollow head: background enclosed by ink
    pad = cv2.copyMakeBorder(head, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    ff = pad.copy(); cv2.floodFill(ff, None, (0, 0), 1)
    hole = int((ff == 0).sum())
    hollow = hole >= 0.06 * head.sum() and hole >= 12
    far = np.flatnonzero((mask[:int(0.45 * nt['h'])] if stem_up else mask[-int(0.45 * nt['h']):]).any(0))
    # the head, at its own end of the glyph: the longest run of ink of each row, since a flag may hang down beside it
    runs = [longest_run(row) for row in (mask[-int(0.25 * nt['h']):] if stem_up else mask[:int(0.25 * nt['h'])])]
    left, right = min(r[0] for r in runs), max(r[1] for r in runs)
    wide = right - left + 1
    flag = far[-1] - right >= FLAG_REACH * wide and not hollow
    sure = flags_on(mask, stem_up) == 1 if flag else bool(far[-1] - far[0] + 1 <= STEM_ONLY * wide)
    # dot: a small round component between the note and the equals sign, at the height of the head
    hy0 = nt['y'] + (nt['h'] * 0.5 if stem_up else 0); hy1 = hy0 + nt['h'] * 0.5 + 6
    dot = any(c for c in comps if c is not nt and nt['x'] + nt['w'] - 4 <= c['x'] and c['x'] + c['w'] <= ex
              and c['w'] <= 16 and c['h'] <= 16 and 0.6 <= c['w'] / c['h'] <= 1.7 and hy0 <= c['y'] + c['h'] / 2 <= hy1)
    unit = F(2) if hollow else F(1, 2) if flag else F(1)
    return (unit * F(3, 2) if dot else unit), sure


def text_row(gray, x0, x1, y0, y1, sp):
    """the fullest row of letter-sized marks in a band of the page: how many stand on one base line. Lyrics in any
    script are such a row; a slur, a hairpin, a line after a syllable or a stemmed note is not letter-sized."""
    if gray is None or y1 - y0 < sp or x1 <= x0:
        return 0
    crop = gray[max(0, int(y0)):int(y1), max(0, int(x0)):int(x1)]
    n, _, stats, _ = cv2.connectedComponentsWithStats((crop < 140).astype('uint8'), connectivity=8)
    base = sorted(int(t + h) for x, t, w, h, a in stats[1:] if 0.5 * sp <= h <= 2.6 * sp and 0.25 * sp <= w <= 3 * sp)
    best = j = 0
    for i, b in enumerate(base):
        while base[j] < b - 0.5 * sp:
            j += 1
        best = max(best, i - j + 1)
    return best


def margin_name(gray, st, lang='eng', kept=None):
    """the text left of one staff, read on its own as one line: a single letter (S, A, T, B) before a staff is
    passed over when the whole page is read. kept: readings already made, by ocr.key (added to)"""
    sp = st['spacing']
    crop = gray[max(0, int(st['top'] - 0.5 * sp)):int(st['bottom'] + 0.5 * sp), max(0, int(st['x0'] - 9 * sp)):max(1, int(st['x0'] - 0.6 * sp))]
    if crop.size == 0 or (crop < 140).mean() < 0.002:
        return ''
    return read_line(crop, 24 / sp, lang, kept)


def read_line(crop, k, lang, kept):
    """a piece of the margin, k times as large, read as one line -> the text, or None (no language pack)"""
    crop = cv2.copyMakeBorder(cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC), 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255)
    key = ocr.key(crop, lang, ['--psm', '7'])
    if kept is not None and key in kept:
        return kept[key]
    got = ocr.tesseract(['stdin', 'stdout', '-l', lang, '--psm', '7'], 'voices.py (a staff name)', cv2.imencode('.png', crop)[1].tobytes())
    if got is None:
        return None                 # not read: no language pack; nothing is kept for it
    text = got.decode('utf-8', 'replace').strip()
    if kept is not None:
        kept[key] = text
    return text


def margin_rows(gray, st, up=0, down=10 ** 6):
    """the rows of print left of one staff, from the top, each cut out by itself: two names under each other (S / A) are lost where the margin
    is read as one line. up, down: the middles to the staves above and below. What is taller than a letter (the bracket) is left out"""
    sp = st['spacing']; reach = rules.value('stacked-names', 'reach') * sp
    crop = gray[max(0, int(max(st['top'] - reach, up))):int(min(st['bottom'] + reach, down)), max(0, int(st['x0'] - 9 * sp)):max(1, int(st['x0'] - 0.6 * sp))]
    if crop.size == 0:
        return []
    n, lab, box, _ = cv2.connectedComponentsWithStats((crop < 140).astype('uint8'), connectivity=8)
    keep = np.isin(lab, [i for i in range(1, n) if box[i][3] <= rules.value('stacked-names', 'tall') * sp and box[i][4] > rules.value('stacked-names', 'speck') * sp * sp])
    ink = np.r_[False, keep.any(1), False]; edge = np.flatnonzero(ink[1:] != ink[:-1]); crop = np.where(cv2.dilate(keep.astype('uint8'), np.ones((3, 3))) > 0, crop, 255).astype('uint8'); out = []
    for a, b in zip(edge[::2], edge[1::2]):
        if b - a >= rules.value('stacked-names', 'letter') * sp:
            row = crop[max(0, a - 3):b + 3]; x = np.flatnonzero((row < 200).any(0)); out.append(row[:, max(0, x[0] - 4):x[-1] + 5])
    return out


def stacked_names(gray, st, up, down, lang='eng', kept=None):
    """the names printed under each other left of one staff, read row by row -> 'S A', or None where there is one row or a row is no voice's name:
    then what was read before stays. kept: as in margin_name"""
    rows = margin_rows(gray, st, up, down); names = []
    if not 2 <= len(rows) <= rules.value('stacked-names', 'rows'):
        return None
    for row in rows:
        text = read_line(row, 24 / st['spacing'], lang, kept)
        text = re.sub(r'^[\s()\[\]{}|\\/]+|[\s()\[\]{}|\\/]+$', '', text or '')     # the tip of a bracket beside the letter
        if not label_voices(text) or re.fullmatch(r'[a-z]\W*', text):      # a small letter alone: a speck or a piece of the clef, not a name
            return None
        names.append(text)
    return ' '.join(names)


def line_by_line(words):
    """OCR words (text, sure, left, top, right, bottom) in the order they are read: the lines from the top, each from the left. The names of a
    shared staff stand under each other, often each starting at its own place (Soprano, / Alto). A word is on the line of the word before it
    where the middle of one lies between the top and the bottom of the other"""
    rows, middle = [], lambda w: (w[3] + w[5]) / 2
    for w in sorted(words, key=middle):
        v = rows[-1][-1] if rows else None
        if v and (w[3] < middle(v) < w[5] or v[3] < middle(w) < v[5]):
            rows[-1].append(w)
        else:
            rows.append([w])
    return [w for row in rows for w in sorted(row, key=lambda w: w[2])]


def layout_note(row, rule, field, before, after, read=None):
    """a rule changed what a staff is taken for (row: its record in analyse's result): a decision, kept on the row. fuse.py finds the voices once for each
    fusion and puts it on that fusion's staff (decisions.json); the ones of the last time are in voices.json"""
    as_kept = lambda v: list(v) if isinstance(v, (list, tuple)) else v
    before, after = as_kept(before) or None, as_kept(after) or None         # before None: the first the staff is taken for
    if before != after:
        decisions.note(row, rule, field, before, after, rules.REGISTRY[rule].reads + rules.REGISTRY[rule].evidence, step='voices', read=read)


def analyse(job_path, fused, lang='eng'):
    from common import load_job, wpath
    job = load_job(job_path); work = wpath(job)
    words_by_page = {}; gray_by_page = {}; ink_by_page = {}
    systems = fused['systems']
    info = []
    mpath = os.path.join(work, 'ocr', f'margins.{lang}.json')     # readings by ocr.key: what was read where
    margins = {k: v for k, v in (json.load(open(mpath)) if os.path.exists(mpath) else {}).items() if len(k) == 64}
    for s in systems:
        p = s['page']
        if p not in words_by_page:
            rect = os.path.join(work, 'rect', f'p-{p:03d}.png')
            words_by_page[p] = ocr_words(rect if os.path.exists(rect) else os.path.join(work, 'pages', f'p-{p:03d}.png'), lang,
                                        cache=os.path.join(work, 'ocr', f'p-{p:03d}.{lang}.json'))
        W = words_by_page[p]
        if p not in gray_by_page:
            rect = os.path.join(work, 'rect', f'p-{p:03d}.png')
            gray_by_page[p] = cv2.imread(rect if os.path.exists(rect) else os.path.join(work, 'pages', f'p-{p:03d}.png'), 0)
        rec = []
        for k, st in enumerate(s['staves']):
            sp = st['spacing']
            nxt = s['staves'][k + 1]['top'] if k + 1 < len(s['staves']) else st['bottom'] + 9 * sp
            band = [w for w in W if st['bottom'] + 1.0 * sp < (w[3] + w[5]) / 2 < nxt - 1.0 * sp and w[2] > st['x0']]
            lyr = [w for w in band if w[1] >= 40 and len(re.sub(r'[^A-Za-zÀ-ÿ]', '', w[0])) >= 2
                   and clean(w[0]).rstrip('.') not in {e.rstrip('.') for e in EXPRESSION}]
            # where words begin: every word on a text row of the sure lyric words, short and faint ones too
            ys = [(w[3] + w[5]) / 2 for w in lyr]
            row = [w for w in band if re.search(r'[A-Za-zÀ-ÿ]', w[0]) and any(abs((w[3] + w[5]) / 2 - y) < 0.7 * sp for y in ys)
                   and clean(w[0]).rstrip('.') not in {e.rstrip('.') for e in EXPRESSION}]
            lab = [w for w in W if w[4] < st['x0'] and st['top'] - 1.5 * sp < (w[3] + w[5]) / 2 < st['bottom'] + 1.5 * sp]
            label = ' '.join(w[0] for w in line_by_line(lab))
            if label_voices(label) == [] and gray_by_page[p] is not None:      # no name read with the page: the margin alone
                name = margin_name(gray_by_page[p], st, lang, margins) or ''        # None: not read (no language pack)
                if label_voices(name):
                    label = name
            by_row = None
            if rules.on('stacked-names') and gray_by_page[p] is not None:
                by_row = stacked_names(gray_by_page[p], st, (s['staves'][k - 1]['bottom'] + st['top']) / 2 if k else 0, (st['bottom'] + nxt) / 2 if k + 1 < len(s['staves']) else 10 ** 6, lang, margins)
            rec.append(dict(**(dict(label_before=label) if by_row else {}), lyrics=len(lyr), label=by_row or label, clef=st['clef'], kind=st['kind'],
                            ink=text_row(gray_by_page[p], st['x0'], s['extents'][-1][1] if s.get('extents') else 10 ** 6, st['bottom'] + 1.0 * sp, nxt - 1.0 * sp, sp),
                            lyric_x=sorted(round(w[2]) for w in row)))
        if rules.on('keyboard-braced') and gray_by_page[p] is not None:
            if p not in ink_by_page:
                ink_by_page[p] = binarize(gray_by_page[p])
            for k in braces(ink_by_page[p], s['staves']):
                if any(label_voices(r['label']) or solo_name(r['label']) for r in rec[k:k + 2]):
                    continue
                if any(r['lyrics'] >= rules.value('keyboard-braced', 'words') for r in rec[k:k + 2]):
                    rec[k]['braced'] = True           # to the staff below; said under the question who sings the two (staff_hints.py)
                else:
                    for r in rec[k:k + 2]:
                        layout_note(r, 'keyboard-braced', 'kind', r['kind'], 'keyboard'); r['kind'] = 'keyboard'
        top = s['staves'][0]
        above = [w for w in W if top['top'] - 9 * top['spacing'] < (w[3] + w[5]) / 2 < top['top'] - 1 * top['spacing']]
        # tempo: metronome marks found by shape, tempo words from the text; each at the bar it stands over
        src = rect if os.path.exists(rect) else os.path.join(work, 'pages', f'p-{p:03d}.png')
        if p not in gray_by_page:
            gray_by_page[p] = cv2.imread(src, 0)
        sp = top['spacing']
        marks = []
        if gray_by_page[p] is not None:
            right = s['extents'][-1][1] if s.get('extents') else gray_by_page[p].shape[1]
            over = max([sp + o['staves'][-1]['bottom'] for o in systems if o['page'] == p and o['staves'][-1]['bottom'] < top['top']], default=0)
            marks = marks_over(gray_by_page[p], top, right, over, lang)
        signs = [(k, a, b) for k, st in enumerate(s['staves']) for a, b in
                 (rest_signs(gray_by_page[p], st['top'], st['bottom'], s['extents'][0][0], s['extents'][-1][1], st['spacing'])
                  if rules.on('rest-asked') and gray_by_page[p] is not None and s.get('extents') else [])]
        events = tempo_events(above, marks, s.get('extents') or [(top['x0'], top['x1'])], sp)
        term = None if info else tempo_term(above, s.get('extents') or [(top['x0'], top['x1'])], sp)       # of the piece's first system: questions.py shows it
        info.append(dict(staves=rec, tempo=events, **(dict(tempo_term=term) if term else {}),
                         **(dict(rest_signs=playing_order.rest_places(signs, s)) if signs else {}),
                         text_above=' '.join(w[0] for w in sorted(above, key=lambda w: w[2]) if w[1] >= 50)[:200]))
    os.makedirs(os.path.dirname(mpath), exist_ok=True)
    dump_atomic(margins, mpath, ensure_ascii=False)
    directions = playing_order.printed(words_by_page, systems)
    if rules.on('sign-read') and any(d['kind'] == 'jump' and d['to'] == 'sign' for d in directions):
        directions += playing_order.signs({p: sign_boxes(work, p) for p in words_by_page}, systems)
    if rules.on('fine-again') and playing_order.fine_wanted(directions):
        over = {p: [w for s in systems if s['page'] == p for w in words_over(work, gray_by_page[p], s, lang)] for p in words_by_page}
        directions += [dict(d, again=True) for d in playing_order.fines(over, systems)]
    return info, directions + names_over.printed(words_by_page, systems) + free_repeats.printed(words_by_page, systems) + leave_out.printed(words_by_page, systems)


def words_over(work, gray, s, lang):
    """the words over the first staff of a system, that strip of the page read by itself: a word lost where the whole page is read can be found
    so, and the other way round (rules: fine-again) -> as ocr_words, in the coordinates of the page"""
    st = s['staves'][0]; sp = st['spacing']
    y0, y1 = max(0, int(st['top'] - rules.value('fine-again', 'strip') * sp)), int(st['top'] - rules.value('fine-again', 'edge') * sp)
    if gray is None or y1 - y0 < sp:
        return []
    got = ocr_words(gray[y0:y1], lang, cache=os.path.join(work, 'ocr', f'over-p-{s["page"]:03d}-{s["system"]}.{lang}.json'))
    return [(t, c, a, b + y0, x, y + y0) for t, c, a, b, x, y in got]


def sign_boxes(work, page):
    """the signs a D.S. goes back to that Audiveris read on a page -> [(x0, y0, x1, y1)] in the pixels of the image the bars are measured on: of
    a page that was straightened only its reading of the straightened image is taken"""
    kind = 'audiveris-rect' if os.path.exists(os.path.join(work, 'rect', f'p-{page:03d}.png')) else 'audiveris'
    out = []
    for book in sorted(glob.glob(os.path.join(work, 'omr', kind, f'p-{page:03d}', '*.omr'))):
        with zipfile.ZipFile(book) as z:
            for name in z.namelist():
                if re.fullmatch(r'sheet#\d+/sheet#\d+\.xml', name):
                    for e in ET.fromstring(z.read(name)).iter():
                        b = e.find('bounds') if e.get('shape') == 'SEGNO' else None
                        if b is not None:
                            x, y, w, h = (int(b.get(k)) for k in 'xywh')
                            out.append((x, y, x + w, y + h))
    return out


def assign(fused, info):
    """-> per system: list per staff of dict(role, voices) ; plus the piece's voice list and flags"""
    systems = fused['systems']
    # Roles, system by system. Braced pairs are keyboard. In a choral score the voices stand together above the
    # keyboard, so every single staff above the first keyboard staff is a voice (also one that rests through the
    # system and so has no words under it); a single staff below the keyboard is a voice only with words under it.
    # A piece is sung when words stand under its staves in more than a few systems: the odd words read in an
    # instrument's part (a cue, a heading between the staves) do not make its staves voices.
    with_words = sum(any(r['lyrics'] >= 2 for r in inf['staves']) for inf in info)
    sung_anywhere = with_words >= rules.value('role-by-place', 'sung') * len(info) and with_words > 0
    # A brace the engine missed on one system: systems with the same staves (number and clefs) mostly agree on
    # which of them are the keyboard, and a staff with words under it is never one.
    shape = lambda inf: tuple((r['clef'] or ['?'])[0] for r in inf['staves'])
    kb_votes = collections.defaultdict(collections.Counter)
    for inf in info:
        if any(r['kind'] == 'keyboard' for r in inf['staves']):
            kb_votes[shape(inf)][tuple(r['kind'] == 'keyboard' for r in inf['staves'])] += 1
    for inf in info:
        # a staff whose clef no engine read (a page Audiveris gave up on) fits any clef
        cnt = collections.Counter()
        for sh, c in kb_votes.items():
            if len(sh) == len(inf['staves']) and all(a == b or b == '?' for a, b in zip(sh, shape(inf))):
                cnt.update(c)
        if cnt and not any(r['kind'] == 'keyboard' for r in inf['staves']):
            where, n = cnt.most_common(1)[0]
            # (a word or two read under a staff are no words where those systems all say it is the keyboard's, no
            # voice's name stands before it and the staves above have many times as many: a dynamic, a pedal mark,
            # words of the staff above)
            most = max([r['lyrics'] for r, kb in zip(inf['staves'], where) if not kb], default=0)
            stray = lambda r: len(cnt) == 1 and r['lyrics'] < min(rules.value('keyboard-same-clefs', 'stray words'), rules.value('keyboard-same-clefs', 'stray') * most) \
                and not (label_voices(r['label']) or solo_name(r['label']))
            if rules.on('keyboard-same-clefs') and n >= rules.value('keyboard-same-clefs', 'systems') and all(r['lyrics'] < 2 or stray(r) for r, kb in zip(inf['staves'], where) if kb):
                for r, kb in zip(inf['staves'], where):
                    if kb:
                        layout_note(r, 'keyboard-same-clefs', 'kind', r['kind'], 'keyboard'); r['kind'] = 'keyboard'
    # What is left without a keyboard after that. Words under a staff speak against a keyboard, but where the text
    # reading finds few words under the other staves too (a page it reads badly), the few it finds are no evidence,
    # and neither are the clefs read there: the systems of the piece with as many staves decide, when there are
    # several and they all have the keyboard on the same staves.
    by_size = collections.defaultdict(collections.Counter)
    for inf in info:
        if any(r['kind'] == 'keyboard' for r in inf['staves']):
            by_size[len(inf['staves'])][tuple(r['kind'] == 'keyboard' for r in inf['staves'])] += 1
    for inf in info:
        cnt = by_size.get(len(inf['staves']))
        if cnt and len(cnt) == 1 and not any(r['kind'] == 'keyboard' for r in inf['staves']):
            where, n = cnt.most_common(1)[0]
            others = [r['lyrics'] for r, kb in zip(inf['staves'], where) if not kb]
            if rules.on('keyboard-same-count') and n >= rules.value('keyboard-same-count', 'systems') \
                    and (not others or sum(others) < rules.value('keyboard-same-count', 'words') * len(others)):
                for r, kb in zip(inf['staves'], where):
                    if kb:
                        layout_note(r, 'keyboard-same-count', 'kind', r['kind'], 'keyboard'); r['kind'] = 'keyboard'
    # A piece with a keyboard whose brace no engine reports in the systems with the voices: there the two lowest
    # staves, a treble over a bass clef, never have words under them in all the systems of that size, while every
    # staff above them has words somewhere.
    if rules.on('keyboard-wordless') and any(r['kind'] == 'keyboard' for inf in info for r in inf['staves']):
        sizes = collections.defaultdict(list)
        for inf in info:
            sizes[len(inf['staves'])].append(inf)
        for n, group in sizes.items():
            if n < 3 or len(group) < rules.value('keyboard-wordless', 'systems') or any(r['kind'] == 'keyboard' for inf in group for r in inf['staves']):
                continue
            col = lambda k: [inf['staves'][k] for inf in group]
            wordless = lambda k: sum(r['lyrics'] < 2 for r in col(k)) >= rules.value('keyboard-wordless', 'share') * len(group)
            clefs = lambda k, c: sum((r['clef'] or ['?'])[0] == c for r in col(k)) >= rules.value('keyboard-wordless', 'share') * len(group)
            if wordless(n - 2) and wordless(n - 1) and clefs(n - 2, 'G') and clefs(n - 1, 'F') \
                    and all(any(r['lyrics'] >= rules.value('keyboard-wordless', 'words') for r in col(k)) for k in range(n - 2)):
                for inf in group:
                    for r in inf['staves'][n - 2:]:
                        layout_note(r, 'keyboard-wordless', 'kind', r['kind'], 'keyboard'); r['kind'] = 'keyboard'
    # A system made only of staves smaller than the piece's, over part of the width of its systems and without words:
    # an illustration (the ranges of the voices, an example in a preface), not music of the piece.
    size = statistics.median([st['spacing'] for s in systems for st in s['staves'] if st.get('spacing')] or [0])
    width = lambda s: max(e[1] for e in s['extents']) - min(e[0] for e in s['extents']) if s.get('extents') else 0
    usual = statistics.median([width(s) for s in systems] or [0])
    aside = lambda s, inf: rules.on('illustration-aside') and size and usual and s['staves'] and all(st.get('spacing') and st['spacing'] < rules.value('illustration-aside', 'size') * size for st in s['staves']) \
        and 0 < width(s) < rules.value('illustration-aside', 'width') * usual and all(r['lyrics'] < 2 for r in inf['staves'])
    # One staff alone over part of the width, in a piece whose systems have more: an ossia, a boxed text read as a
    # staff, or a line sung alone. Nothing here tells these apart, so the user is asked (questions.py) and until then it
    # is no part of the piece: a bar too many moves every bar number after it.
    # UNVERIFIED: its width was not set for this. Of the four one-staff systems of the development scores the two that are no
    # music of the piece are 0.28 and 0.59 of the usual width, so one lies right at the limit; the other two are over 0.9.
    # The scores not seen before have no such system: no harm and no evidence.
    most = collections.Counter(len(s['staves']) for s in systems).most_common(1)[0][0] if systems else 0
    alone = lambda s: rules.on('one-staff-aside') and len(s['staves']) == 1 and most > 1 and usual and 0 < width(s) < rules.value('one-staff-aside', 'width') * usual
    named = lambda r: bool(label_voices(r['label']) or solo_name(r['label']))
    role = {}
    for si, inf in enumerate(info):
        if aside(systems[si], inf) or alone(systems[si]):
            for k, r in enumerate(inf['staves']):
                role[(si, k)] = 'skip'; layout_note(r, 'illustration-aside' if aside(systems[si], inf) else 'one-staff-aside', 'role', r['kind'], 'skip')
            continue
        kinds = [r['kind'] for r in inf['staves']]
        if rules.on('roles-carried') and 'keyboard' not in kinds and si and len(info[si - 1]['staves']) == len(kinds) \
                and any(role[(si - 1, k)] == 'keyboard' for k in range(len(kinds))):
            # the engine did not report the brace here, but the system has the same staves as the one before
            for k, r in enumerate(inf['staves']):
                role[(si, k)] = role[(si - 1, k)]; layout_note(r, 'roles-carried', 'role', None, role[(si, k)])
            continue
        first_kb = kinds.index('keyboard') if 'keyboard' in kinds else None
        any_lyrics = any(r['lyrics'] >= 2 for r in inf['staves'] if r['kind'] != 'keyboard')
        for k, r in enumerate(inf['staves']):
            if r['kind'] == 'keyboard':
                role[(si, k)] = 'keyboard'
            elif rules.on('percussion-clef') and (r['clef'] or ['?'])[0] == 'percussion':        # a staff without pitch is an instrument's
                role[(si, k)] = 'instrument'; layout_note(r, 'percussion-clef', 'role', r['kind'], 'instrument'); continue
            elif first_kb is not None and k > first_kb:
                role[(si, k)] = 'voice' if sung_anywhere and r['lyrics'] >= 2 else 'instrument'
            elif first_kb is not None:
                role[(si, k)] = 'voice' if sung_anywhere else 'instrument'
            else:
                # (a staff with a voice's name before it is a voice, whatever was read of its words)
                role[(si, k)] = 'voice' if sung_anywhere and (r['lyrics'] >= 2 or any_lyrics or named(r)
                                                              or (si and role.get((si - 1, k)) == 'voice')) else 'instrument'
            if r['kind'] != 'keyboard':
                layout_note(r, 'role-by-place', 'role', None, role[(si, k)])
    # The voices are a property of the piece, not of its first system: printed names where there are any, else the
    # fullest system's staves named by clef and position. Every system then places
    # those voices on the voice staves it has, on its own, so a system without voices (an introduction for the
    # keyboard alone) or with fewer staves changes nothing for the systems after it.
    out, flags = [], []
    per = []
    solo = []            # per system: {staff: name} of the staves printed as a solo, which stand outside the choir's voices
    # A piece with two solo staves in one system has several soloists, and 'Solo' alone does not say which one a
    # staff is. There a solo printed without a voice's name is the solo of the voice on the staff below it, if that
    # voice is named and written in the solo's clef; else the soloist who sang last.
    several = any(sum(role[(si, k)] == 'voice' and solo_name(r['label']) == 'Solo' for k, r in enumerate(inf['staves'])) > 1
                  for si, inf in enumerate(info))
    last = None
    for si, (s, inf) in enumerate(zip(systems, info)):
        vst = [k for k in range(len(s['staves'])) if role[(si, k)] == 'voice']
        for k in vst:
            text = inf['staves'][k]['label']
            if voice_beside(text):
                layout_note(inf['staves'][k], 'voice-or-instrument', 'voices', None, [solo_name(text)] if solo_name(text) else label_voices(text), read=text)
        here = {k: solo_name(inf['staves'][k]['label']) for k in vst if solo_name(inf['staves'][k]['label'])}
        read_as = {k: [v] for k, v in here.items()}          # as printed: what the rule solo-told-apart starts from
        if several and rules.on('solo-told-apart'):
            for k in sorted(here):
                if here[k] == 'Solo':
                    below = next((j for j in vst if j > k and j not in here), None)
                    v = label_voices(inf['staves'][below]['label']) if below is not None else None
                    if v and len(v) == 1 and pool_of_clef(inf['staves'][k]['clef']) == pool_of_voice(v[0]):
                        here[k] = f'{v[0]} Solo'
                    elif last and last not in here.values():
                        here[k] = last
                last = here[k]
        like = next((j for j in range(si - 1, -1, -1) if len(systems[j]['staves']) == len(s['staves'])), None)
        if rules.on('solo-told-apart') and not here and like is not None and solo[like] \
                and all(k in vst and not inf['staves'][k]['label'] for k in solo[like]):
            here = dict(solo[like])          # the solo goes on in a system with as many staves as the last such one, unnamed here
        for k, v in here.items():
            layout_note(inf['staves'][k], 'solo-told-apart', 'voices', read_as.get(k), [v])
        if len(set(here.values())) < len(here):
            read_as = here; here = {k: f'{v}{i + 1}' if i else v for i, (k, v) in enumerate(sorted(here.items()))}
            for k, v in here.items():
                layout_note(inf['staves'][k], 'solo-numbered', 'voices', [read_as[k]], [v])
        solo.append(here)
        vst = [k for k in vst if k not in here]
        lab = read_names([inf['staves'][k]['label'] for k in vst])
        for k, l in zip(vst, lab):
            if 'label_before' in inf['staves'][k]:
                layout_note(inf['staves'][k], 'stacked-names', 'voices', label_voices(inf['staves'][k]['label_before']), l)
        for k, l in zip(vst, lab):
            if l is None:
                layout_note(inf['staves'][k], 'instrument-named', 'role', 'voice', 'instrument')
        vst, lab = [k for k, l in zip(vst, lab) if l is not None], [l for l in lab if l is not None]   # a named instrument is no voice
        per.append((vst, lab, [inf['staves'][k]['clef'] for k in vst]))
    def renamed(rule, new):
        """the names beside the staves as this rule leaves them, noted where it changed them"""
        for inf, (vst, old, _), (_, lab, _) in zip(info, per, new):
            for k, a, b in zip(vst, old, lab):
                layout_note(inf['staves'][k], rule, 'voices', a, b)
        return new
    # A part number stands only where another part of that voice is named somewhere in the piece (B1 with a B2), one
    # above 2 only with the part before it (B3 with a B2): a bar number printed before a staff, or the full stop
    # after the name, reads as a number otherwise. Not where the plain name stands on another staff of the system.
    read = {v for _, lab, _ in per for l in lab for v in l}
    numbered = lambda v: len(v) > 1 and v[-1].isdigit()
    lone = lambda v: numbered(v) and (v[:-1] + str(int(v[-1]) - 1) not in read if int(v[-1]) > 2
                                      else not any(x != v and numbered(x) and x[:-1] == v[:-1] for x in read))
    plain = lambda v, lab: v[:-1] if lone(v) and not any(v[:-1] in l for l in lab) else v
    if rules.on('number-alone'):
        per = renamed('number-alone', [(vst, [[plain(v, lab) for v in l] for l in lab], clefs) for vst, lab, clefs in per])
    # A staff name the text reading missed on one system is taken from the systems laid out the same way (same
    # number of voice staves), where most of them agree on it.
    by_layout = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    for vst, lab, _ in per:
        for k, l in enumerate(lab):
            if l:
                by_layout[len(vst)][k][tuple(l)] += 1
    for pos in by_layout.values():
        for cnt in pos.values():
            # a name read without its number is a reading of the numbered name seen at the same place
            for name in [n for n in cnt if len(n) == 1 and not n[0][-1].isdigit()]:
                full = [n for n in cnt if len(n) == 1 and n[0][:-1] == name[0] and n[0][-1].isdigit()]
                if full:
                    cnt[max(full, key=lambda n: cnt[n])] += cnt.pop(name)
    if rules.on('name-by-layout'):
        by_row = lambda inf, k: 'label_before' in inf['staves'][k]       # read row by row: no misreading for the others to correct (stacked-names)
        per = renamed('name-by-layout', [(vst, [l if by_row(inf, k) else list(top_label(by_layout[len(vst)][n], l)) for n, (k, l) in enumerate(zip(vst, lab))], clefs) for inf, (vst, lab, clefs) in zip(info, per)])
    printed = per
    doubted = [si for si, (vst, lab, clefs) in enumerate(per) if credible(lab, clefs) != lab] if rules.on('name-not-credible') else []
    if doubted:
        per = renamed('name-not-credible', [(vst, credible(lab, clefs), clefs) for vst, lab, clefs in per])
    groups = next(((si, two_groups(printed[si][1]), printed[si]) for si in doubted if two_groups(printed[si][1])), None)       # two groups of singers, each with its own voices: the names say so, though none can be used
    if groups:
        si, n, (_, lab, _) = groups; said = [', '.join(l[0] for l in part) for part in (lab[:n], lab[n:])]
        flags.append(dict(system=si, page=systems[si]['page'],
                          note=f'the names beside the staves run from top to bottom twice ({said[0]}, then {said[1]}): two groups of singers, as it seems (two choirs, or a choir and soloists). One name cannot stand for two voices, so these '
                               'names are passed over and the staves are named by position. To keep the groups apart, put the group behind each name, such as "A choir 1" and "A choir 2"'))
        doubted = [x for x in doubted if not two_groups(printed[x][1])]
    if doubted:
        flags.append(dict(system=doubted[0], page=systems[doubted[0]]['page'],
                          note='text beside the staves read as voice names that cannot be right there (a voice twice in one '
                               'system, or on a clef it is not written in): passed over, the staves are named by position'))
    # names printed anywhere in the piece are the piece's voices (the system that names the most; a staff it leaves
    # unnamed is the missing partner of a numbered name, or else named by its clef); without any, the
    # fullest system names them by clef and position
    named = max((x for x in per if any(x[1])), key=lambda x: (len({v for vs in x[1] for v in vs}), len(x[0])), default=None)
    piece = []
    if named:
        piece = complete_names(named[1], named[2]); si = next(i for i, x in enumerate(per) if x is named)
        for k, l, vs in zip(named[0], named[1], piece):
            layout_note(info[si]['staves'][k], 'names-completed', 'piece_voices', l, vs)
    else:
        most = max((len(v) for v, _, _ in per), default=0)
        si = next((i for i, (v, _, _) in enumerate(per) if len(v) == most), None)
        if most:
            piece = [[x] for x in default_names(per[si][2])]
            if [pool_of_clef(c) for c in per[si][2]] == ['high', 'low']:
                # a choir on one treble and one bass staff: a staff that mostly holds two notes at a time is two voices
                full = [(s, vst) for s, (vst, _, _) in zip(systems, per) if len(vst) == 2]
                pairs = [['S', 'A'], ['T', 'B']]
                piece = [pairs[j] if shared(full, j) else piece[j] for j in range(2)]
            for k, vs in zip(per[si][0], piece):
                layout_note(info[si]['staves'][k], 'names-by-clef', 'piece_voices', None, vs)
            flags.append(dict(system=si, page=systems[si]['page'], note=f'no staff names printed: assumed {["+".join(x) for x in piece]} by position'))
    flat = [x for vs in piece for x in vs]
    names_seen = list(dict.fromkeys(flat)); unnumbered = {}
    for si, (s, (vst, lab, clefs)) in enumerate(zip(systems, per)):
        # a name without a number in a piece whose voices of that name are numbered does not say which one it is
        read_as = lab
        lab = [[] if rules.on('name-without-number') and len(l) == 1 and l[0] not in flat and any(v[:-1] == l[0] and v[-1].isdigit() for v in flat) else l for l in lab]
        for k, a, b in zip(vst, read_as, lab):
            layout_note(info[si]['staves'][k], 'name-without-number', 'voices', a, b)
        def placed(lab):
            if lab and all(lab):
                return lab, None                                       # every voice staff is named in print
            if len(vst) == len(piece):
                return piece, 'names-of-the-piece'                     # the full layout
            if any(l in piece for l in lab) and align([l if l in piece else [] for l in lab], clefs, piece):
                return align([l if l in piece else [] for l in lab], clefs, piece), 'names-in-order'   # some staves are named: the others follow in order
            return spread(flat, clefs), 'names-spread'
        cur, by = placed(lab)
        if lab != read_as and placed(read_as)[0] != cur:
            unnumbered[si] = [(k, a[0], c) for k, a, b, c in zip(vst, read_as, lab, cur) if a != b]
        if by == 'names-spread':
            if vst:
                flags.append(dict(system=si, page=s['page'], uncertain=True,
                                  note=f'{len(vst)} voice staves of {len(piece)} without printed names{as_a_group(groups, clefs, systems)}: assumed {cur}'))
        for k, a, b in zip(vst, lab, cur) if by else ():
            layout_note(info[si]['staves'][k], by, 'voices', a, b)
        for vs in cur:
            for x in vs:
                if x not in names_seen:
                    names_seen.append(x)
        it = iter(cur)
        for x in solo[si].values():
            if x not in names_seen:
                names_seen.append(x)
        out.append([dict(role='voice', voices=next(it)) if k in vst else
                    dict(role='voice', voices=[solo[si][k]]) if k in solo[si] else
                    dict(role=role[(si, k)] if role[(si, k)] != 'voice' else 'instrument', voices=[])
                    for k in range(len(s['staves']))])
        for r, x in zip(info[si]['staves'], out[-1]):       # a name no rule touched is on record too, so that every sung staff tells where its name is from
            if x['role'] == 'voice' and not any(d['field'] == 'voices' for d in r.get(decisions.KEY, [])):
                layout_note(r, 'name-printed', 'voices', None, x['voices'], read=r['label'])
    return out, names_seen, flags + untried(systems, info, out, unnumbered)


def untried(systems, info, rows, unnumbered):
    """a question wherever one of the rules decided that no real page has tried yet (rules.py, keyboard-wordless): what was done, and why; without an
    answer it stays. unnumbered: {system: [(staff, the name read, the voices it was given)]} where name-without-number made a difference"""
    flags = []; many = lambda ks: 'staff ' + str(ks[0] + 1) if len(ks) == 1 else 'staves ' + ', '.join(str(k + 1) for k in ks[:-1]) + f' and {ks[-1] + 1}'
    for si, (s, inf, row) in enumerate(zip(systems, info, rows)):
        by = {rule: [k for k, r in enumerate(inf['staves']) if any(d['rule'] == rule for d in r.get(decisions.KEY, []))] for rule in ('keyboard-wordless', 'instrument-named', 'solo-numbered', 'voice-or-instrument')}
        said = []
        if by['keyboard-wordless']:
            said.append(f'{many(by["keyboard-wordless"])}, a treble over a bass clef, have no words in nearly all systems of this kind while the staves above have some: taken as the piano, not as voices')
        for k in by['instrument-named']:
            said.append(f'staff {k + 1} has the name of an instrument printed beside it ("{" ".join(inf["staves"][k]["label"].split())}"): taken as an instrument, not as a voice')
        for k in by['voice-or-instrument']:
            said.append(f'staff {k + 1} has the names of a voice and of an instrument printed beside it ("{" ".join(inf["staves"][k]["label"].split())}"): taken as the voice, not as the instrument')
        if by['solo-numbered']:
            ks = [k for k, x in enumerate(row) if len(x['voices']) == 1 and (solo_name(inf['staves'][k]['label']) or any(d['rule'] == 'solo-told-apart' for d in inf['staves'][k].get(decisions.KEY, [])))]
            said.append(f'{many(ks)} are solos, more than one with the same name: numbered from the top, {", ".join(row[k]["voices"][0] for k in ks)}')
        for k, name, vs in unnumbered.get(si, ()):
            said.append(f'staff {k + 1} is read as "{name}", without a number, in a piece where {name} is divided into numbered parts: taken as {"+".join(vs)}')
        flags += [dict(system=si, page=s['page'], note=x, told=True) for x in said]
    return flags


VOICES_DOWN = {v: i for i, v in enumerate(('S', 'Mez', 'A', 'T', 'Bar', 'B'))}
SOLO_WORDS = r'^(solo|soloist|lead|ld)\.?$'


def solo_name(text):
    """the voice name of a staff printed as a solo ('Solo', 'Lead', 'Bar. Solo', 'S. Solo'), else None: 'Solo', or
    the voice with ' Solo' after it, as scores print it ('T Solo'), so that a tenor solo is still a tenor"""
    toks = [clean(t) for t in re.split(r'[\s/&,+]+', text) if clean(t)]
    if not any(re.match(SOLO_WORDS, t) for t in toks):
        return None
    text = voice_beside(text) or text
    if names_in(text) is None:
        return None                 # Solo Violin: the instrument says more
    rest = names_in(' '.join(t for t in re.split(r'[\s/&,+]+', text) if clean(t) and not re.match(SOLO_WORDS, clean(t))))
    return f'{rest[0]} Solo' if rest and len(rest) == 1 else 'Solo'


def shared(full, j):
    """whether the j-th voice staff of these systems holds two voices: two notes sound together in more than
    a share ('names-by-clef', 'shared') of its bars that have notes. full: (fused system, indices of its voice staves)"""
    bars = two = 0
    for s, vst in full:
        for b in s['staves'][vst[j]]['bars']:
            at = collections.Counter()
            for e in BAR.adopted(b) or []:
                at[str(e['onset'])] += len(e['pitches'])
            if any(at.values()):
                bars += 1; two += max(at.values()) >= 2
    return bars > 0 and two > rules.value('names-by-clef', 'shared') * bars


def credible(lab, clefs):
    """the names read beside one system's voice staves, without those that cannot be names there: a voice on a
    staff whose clef it is never written in, and a voice named on two staves (text that is no name reads as one
    letter easily, and one letter is a voice)"""
    lab = [l if all(suits(v, c) is not None for v in l) else [] for l, c in zip(lab, clefs)]
    seen = collections.Counter(v for l in lab for v in l)
    return [l if all(seen[v] == 1 for v in l) else [] for l in lab]


def two_groups(lab):
    """the names of one system's voice staves, one a staff, run through the voices from the top twice, with three or more names in both runs
    -> the first staff of the second run, else None. (S S A T B is one choir, S A T B A one with a staff out of its place)"""
    if not rules.on('two-groups') or not all(len(l) == 1 for l in lab):
        return None
    names = [l[0] for l in lab]; place = [VOICES_DOWN.get(re.sub(r'\d+$', '', v)) for v in names]
    if None in place:
        return None
    back = [i for i in range(1, len(names)) if (place[i], names[i]) <= (place[i - 1], names[i - 1])]
    return back[0] if len(back) == 1 and len(set(names[:back[0]]) & set(names[back[0]:])) >= rules.value('two-groups', 'common') else None


def as_a_group(groups, clefs, systems):
    """in the note about a system without names: which of the two groups has as many staves with these clefs; nothing where neither or both have"""
    if not groups:
        return ''
    si, n, (_, lab, all_clefs) = groups; like = [k for k, part in enumerate((slice(0, n), slice(n, None))) if [pool_of_clef(c) for c in all_clefs[part]] == [pool_of_clef(c) for c in clefs]]
    return f', as many and with the clefs of the {("upper", "lower")[like[0]]} group on page {systems[si]["page"]} ({", ".join(l[0] for l in (lab[:n], lab[n:])[like[0]])})' if len(like) == 1 else ''


def top_label(counter, own):
    """the name most systems read at this position when more than half of them agree, else the system's own reading"""
    if counter:
        name, n = counter.most_common(1)[0]
        if not own or (n >= 2 and 2 * n > sum(counter.values())) or tuple(own) not in counter:
            return name
    return own or ()


ORDER = ['S', 'Mz', 'A', 'Ct', 'T', 'Bar', 'B']


def suits(voice, clef):
    """0 = the voice is at home on a staff with this clef, 1 = it can be written there, None = it cannot"""
    v, c = pool_of_voice(voice), pool_of_clef(clef)
    return 0 if v == c else 1 if v == 'tenor' or (voice.startswith('Ct') and c == 'tenor') else None


def complete_names(lab, clefs):
    """names for the staves a partly named system leaves unnamed: the partner a numbered name lacks (S2 without S1,
    T1 without T2) where its clef suits, else a name by clef"""
    have = {v for l in lab for v in l}
    partners = sorted({v[:-1] + ('2' if v[-1] == '1' else '1') for v in have if v[-1] in '12'} - have,
                      key=lambda v: (ORDER.index(v[:-1]) if v[:-1] in ORDER else 9, v[-1]))
    fallback = default_names(clefs)
    out = []
    for k, l in enumerate(lab):
        if not l:
            v = next((p for p in partners if suits(p, clefs[k]) is not None), None)
            if v:
                partners.remove(v)
            else:
                v = fallback[k]
                while v in have:
                    v += "'"
            have.add(v); l = [v]
        out.append(list(l))
    return out


def align(lab, clefs, piece):
    """a system's staves are some of the piece's voices in the piece's order: the staves with a printed name fix
    where, the others take the voices in between that their clef suits best. -> voices per staff, or None"""
    import itertools
    if len(lab) > len(piece):
        return None
    best = None
    for pick in itertools.combinations(range(len(piece)), len(lab)):
        cost = 0
        for l, c, j in zip(lab, clefs, pick):
            if l:
                cost = None if list(l) != list(piece[j]) else cost
            else:
                k = suits(piece[j][0], c)
                cost = None if k is None else cost + k
            if cost is None:
                break
        if cost is not None and (best is None or cost < best[0]):
            best = (cost, pick)
    return [list(piece[j]) for j in best[1]] if best else None


def pool_of_clef(c):
    """which voices a staff's clef suits: 'high' (treble), 'tenor' (treble with an 8 below), 'low' (bass)"""
    if not c:
        return 'high'
    if c[0] == 'F':
        return 'low'
    return 'tenor' if len(c) > 2 and c[2] == -1 else 'high'


def pool_of_voice(v):
    return 'tenor' if v.startswith('T') else 'low' if v.startswith('B') else 'high'


def default_names(clefs):
    """names for unnamed voice staves from their clefs: treble staves are S then A, a treble-8 staff is T, bass
    staves are (Bar,) B; more staves of a kind than names are numbered"""
    pools = [pool_of_clef(c) for c in clefs]
    names = dict(high={1: ['S'], 2: ['S', 'A'], 3: ['S1', 'S2', 'A'], 4: ['S1', 'S2', 'A1', 'A2']},
                 tenor={1: ['T'], 2: ['T1', 'T2']}, low={1: ['B'], 2: ['Bar', 'B'], 3: ['T', 'Bar', 'B'], 4: ['T1', 'T2', 'Bar', 'B']})
    if 'tenor' not in pools and pools.count('high') == 3 and pools.count('low') in (1, 2):
        # three treble staves over bass staves with no octave clef seen: S A T (the 8 is easy to miss)
        pools[[i for i, p in enumerate(pools) if p == 'high'][-1]] = 'tenor'
    out, used = [], collections.Counter()
    for p in pools:
        n = pools.count(p)
        lst = names[p].get(n) or [f'{p[0].upper()}{i + 1}' for i in range(n)]
        if p == 'low' and 'tenor' in pools and n == 3:
            lst = ['Bar', 'B1', 'B2']
        out.append(lst[used[p]]); used[p] += 1
    return out


def spread(voices, clefs):
    """known voices (top to bottom) onto a different number of staves: a voice goes to a staff whose clef suits it
    (S A to treble, T to treble-8 or else to bass, Bar B to bass; voices with no staff of their clef rest), and the voices of a
    pool share its staves evenly in order"""
    pools = [pool_of_clef(c) for c in clefs]
    if 'tenor' not in pools and any(pool_of_voice(v) == 'tenor' for v in voices):
        hi = [i for i, p in enumerate(pools) if p == 'high']
        n_high_voices = sum(pool_of_voice(v) == 'high' for v in voices)
        if len(hi) >= 2 and len(hi) > min(n_high_voices, 2) - 0 and len(hi) >= 3:
            pools[hi[-1]] = 'tenor'                       # the last of three or more treble staves is the tenor's
    want = collections.defaultdict(list)
    for v in voices:
        p = pool_of_voice(v)
        if p == 'tenor' and p not in pools and 'low' in pools:
            p = 'low'                    # a condensed score writes the tenor on the bass staff
        want[p].append(v)                # voices whose clef has no staff in this system rest
    out = []
    for p in dict.fromkeys(pools):
        idx = [i for i, q in enumerate(pools) if q == p]
        vs = want.get(p, [])
        # more voices than staves share them; more staves than voices: a voice is written on several (divisi)
        groups = split_even(vs, len(idx)) if len(vs) >= len(idx) else \
            [[vs[i * len(vs) // len(idx)]] if vs else [] for i in range(len(idx))]
        out += list(zip(idx, groups))
    return [g for _, g in sorted(out)]


def split_even(items, n):
    out, k = [], 0
    for i in range(n):
        size = (len(items) - k + (n - i) - 1) // (n - i)
        out.append(items[k:k + size]); k += size
    return out


def cut_pages(fused, work):
    """pages whose systems may be cut wrong (rules: system-cut-doubt) -> [{page, pairs: [the number on the page of a system and of the next, between
    which no line was seen]}]: two staves under each other in two systems, both without a line at their left end, on a page where a system has
    another number of staves than most of the piece"""
    systems = fused['systems']; out = []
    if not rules.on('system-cut-doubt') or not systems:
        return out
    usual = collections.Counter(len(s['staves']) for s in systems).most_common(1)[0][0]; pages = collections.OrderedDict()
    for s in systems:
        pages.setdefault(s['page'], []).append(s)
    for p, on in pages.items():
        if all(len(s['staves']) == usual for s in on):
            continue
        rect = os.path.join(work, 'rect', f'p-{p:03d}.png'); img = cv2.imread(rect if os.path.exists(rect) else os.path.join(work, 'pages', f'p-{p:03d}.png'), 0)
        if img is None:
            continue
        ink = (cv2.adaptiveThreshold(img, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, max(15, (img.shape[1] // 60) | 1), 12) > 0) & (img < 215)
        without = lambda st: (left_line(ink, st) or 0) < EDGE
        pairs = [[k + 1, k + 2] for k, (a, b) in enumerate(zip(on, on[1:])) if without(a['staves'][-1]) and without(b['staves'][0])]
        out += [dict(page=p, pairs=pairs)] if pairs else []
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('--fused'); ap.add_argument('--out'); ap.add_argument('--lang', default='eng')
    a = ap.parse_args()
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    fused = json.load(open(a.fused)) if a.fused else BAR.rules(work)
    info, directions = analyse(a.job, fused, a.lang)       # directions: words about the playing order
    rows, names, flags = assign(fused, info)
    made = decisions.of_rows(fused['systems'], [i['staves'] for i in info])
    import places, questions        # what the user answered about the staves replaces what was found
    raw = [questions.layout_key(r) for r in rows]      # the layouts as read: what "every" in answers.json "systems" speaks of
    answers, left_out = places.in_force(questions.load_answers(a.job), work)
    if questions.apply_answers(rows, fused['systems'], answers):
        every = lambda x: [x] + (x.get('changes') or [])        # a staff as its system says and as it changes inside it
        names = list(dict.fromkeys(names + [v for r in rows for x in r for y in every(x) for v in y['voices']]))
        names = [v for v in names if any(v in y['voices'] for r in rows for x in r for y in every(x))]
    tempos = [(s['page'], s['system'], e['col'], e.get('printed', e['kind'])) for s, i in zip(fused['systems'], info) for e in i['tempo']]
    cut = cut_pages(fused, work)
    res = dict(voices=names, systems=[dict(page=s['page'], system=s['system'], staves=r, evidence=i, layout_read=k)
                                      for s, r, i, k in zip(fused['systems'], rows, info, raw)], flags=flags, tempos=tempos,
               **(dict(cut_pages=cut) if cut else {}), **(dict(directions=directions) if directions else {}), **(dict(decisions=made) if made else {}))
    dump_atomic(res, a.out or os.path.join(work, 'voices.json'), ensure_ascii=False, indent=1)
    print('voices:', names, '| tempo marks:', tempos)
    print('layouts:', dict(collections.Counter(' '.join((x['role'][0] + ':' + '+'.join(x['voices'])) if x['voices'] else x['role'][0]
                                                         for x in r) for r in rows)))
    for f in flags:
        print('  flag:', f)
    for note in left_out.values():
        print('  ANSWER NOT APPLIED:', note)


if __name__ == '__main__':
    main()
