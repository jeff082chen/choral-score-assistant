#!/usr/bin/env python3
"""Romanisation under lyrics that are not in Latin letters and have none printed: one syllable under each character.

usage: roman.py JOB.json [--model qwen3.8:27b-q4_K_M] [--host http://localhost:11434] [--all]
needs: work/guide_read.json (the words of every system as the local model read them, pipeline/guide.py),
       work/guide.json (the language), work/fused.json, work/voices.json
writes: work/roman.json   per staff: y of the line to print, items [{x, text, pron}] and whether they are placed
                          under their characters (annotate.py prints them)
The local model romanises each distinct line, one syllable per character (a line is taken only when the count
fits). Where the characters stand is found in the image: the row of large glyphs under the staff, cut into
characters at its gaps. The syllables go under the characters when their number equals the number of characters
found; otherwise the whole line is printed at the left end of the staff and marked as not placed. Lines with a
printed romanisation are left alone, and so is a score that prints one for most of its lines (--all: romanise all).
"""
import argparse, collections, json, os, re, sys, unicodedata
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'skill', 'scripts')]
import guide

SCHEMA = dict(type='object', required=['lines'], properties=dict(lines=dict(type='array', items=dict(
    type='object', required=['text', 'syllables'], properties=dict(text=dict(type='string'), syllables=dict(type='array', items=dict(type='string')))))))
PROMPT = '''These are lines of the lyrics of a choral piece. Language: {language}.
For every line give "syllables": how each character is sung, one syllable per character in the same order, in the
usual romanisation of that language with its tone marks (Tâi-lô for Taiwanese, pinyin for Mandarin, Hepburn for
Japanese ...). Words already in Latin letters are copied as one item each. Punctuation gets no item.
Lines:
{lines}'''


def latin(ch):
    return ch.isascii() or unicodedata.name(ch, '').startswith('LATIN') or unicodedata.category(ch).startswith('M')


def tokens(text):
    """the things that are sung, in order: every character of a script without spaces, every word in Latin letters"""
    out, word = [], ''
    for ch in text:
        if ch.isalpha() and latin(ch) or (word and unicodedata.category(ch).startswith('M')):
            word += ch; continue
        if word:
            out.append(word); word = ''
        if ch.isalpha():
            out.append(ch)
    return out + ([word] if word else [])


def characters(binimg, st, y1):
    """the row of lyric characters under a staff -> (y under the row, [(xa, xb)] of the characters), or None.
    Glyph parts are the ink pieces about as tall as a staff space or more; they are gathered into rows and the row
    with the most large pieces is the one; pieces closer than a third of a space form one character."""
    import cv2
    sp = st['spacing']; y0 = int(st['bottom'] + 0.8 * sp); x0 = int(st['x0'])
    if y1 - y0 < sp:
        return None
    n, _, stats, cent = cv2.connectedComponentsWithStats((binimg[y0:y1, x0:] == 0).astype('uint8'), connectivity=8)
    parts = [(stats[i, 0], stats[i, 0] + stats[i, 2], stats[i, 1], stats[i, 1] + stats[i, 3]) for i in range(1, n)
             if 0.25 * sp <= stats[i, 3] <= 2.4 * sp and stats[i, 2] <= 2.6 * sp and stats[i, 4] >= 0.03 * sp * sp]
    rows = []
    for p in sorted(parts, key=lambda p: (p[2] + p[3]) / 2):
        yc = (p[2] + p[3]) / 2
        if rows and yc - rows[-1]['yc'] < 0.7 * sp:
            rows[-1]['parts'].append(p); rows[-1]['yc'] = sum((q[2] + q[3]) / 2 for q in rows[-1]['parts']) / len(rows[-1]['parts'])
        else:
            rows.append(dict(yc=yc, parts=[p]))
    big = lambda r: sum(p[3] - p[2] >= 1.1 * sp for p in r['parts'])
    rows = [r for r in rows if big(r) >= 2]
    if not rows:
        return None
    row = max(rows, key=big)
    top = min(p[2] for p in row['parts'] if p[3] - p[2] >= 1.1 * sp); bot = max(p[3] for p in row['parts'] if p[3] - p[2] >= 1.1 * sp)
    chars = []
    for p in sorted(q for q in row['parts'] if q[3] > top and q[2] < bot):
        if chars and p[0] - chars[-1][1] < 0.33 * sp:
            chars[-1][1] = max(chars[-1][1], p[1])
        else:
            chars.append([p[0], p[1]])
    return y0 + bot, [(x0 + a, x0 + b) for a, b in chars]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--model', default='qwen3.8:27b-q4_K_M'); ap.add_argument('--host', default='http://localhost:11434')
    ap.add_argument('--all', action='store_true'); ap.add_argument('--timeout', type=int, default=900)
    ap.add_argument('--copy-text', action='store_true', help='for testing the placement: print each character under itself, no model')
    a = ap.parse_args()
    import cv2
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    read = json.load(open(os.path.join(work, 'guide_read.json')))
    gpath = os.path.join(work, 'guide.json')
    language = ((json.load(open(gpath)).get('answer') or {}).get('language') if os.path.exists(gpath) else None) or 'unknown'
    fused = json.load(open(os.path.join(work, 'fused.json'))); vj = json.load(open(os.path.join(work, 'voices.json')))
    # the lines that need a romanisation: some character is not Latin, and none is printed with it
    want = collections.OrderedDict(); printed = 0
    for key, staves in read.items():
        for r in staves:
            tk = tokens(r['lyrics'])
            if any(not latin(t[0]) for t in tk):
                printed += bool(r['romanisation'])
                if a.all or not r['romanisation']:
                    want[r['lyrics']] = tk
    if not a.all and printed > len(want):       # the score prints its own romanisation: the few lines without are sighs
        want.clear()
    pron = {}
    if a.copy_text:
        pron = dict(want)
    elif want:
        lines = list(want)
        for i in range(0, len(lines), 20):       # a screenful at a time keeps the answer short
            part = lines[i:i + 20]
            try:
                ans = guide.ask(a.host, a.model, PROMPT.replace('{language}', language).replace('{lines}', '\n'.join(part)),
                                a.timeout, SCHEMA, None, 3000)
            except (ValueError, OSError) as e:
                print(f'lines {i}-{i + len(part)}: {type(e).__name__}'); continue
            for text, r in zip(part, ans['lines']):
                if len(r['syllables']) == len(want[text]):
                    pron[text] = r['syllables']
    out = {}; count = collections.Counter(); bins = {}
    for si, s in enumerate(fused['systems']):
        staves = read.get(f'p{s["page"]}.s{s["system"]}')
        if not staves:
            continue
        vs = [(k, st) for k, (st, r) in enumerate(zip(s['staves'], vj['systems'][si]['staves'])) if r['role'] == 'voice' and r['voices']]
        for (k, st), r in zip(vs, staves):
            if r['lyrics'] not in want:
                continue
            if r['lyrics'] not in pron:
                count['no romanisation with one syllable per character'] += 1; continue
            p = s['page']
            if p not in bins:
                img = cv2.imread(os.path.join(work, 'pages', f'p-{p:03d}.png'), 0)
                bins = {p: cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]}
            below = [x['top'] for x in s['staves'] if x['top'] > st['bottom']]
            y1 = int(min(below[0] - 1.2 * st['spacing'] if below else st['bottom'] + 9 * st['spacing'], bins[p].shape[0]))
            found = characters(bins[p], st, y1)
            syl = pron[r['lyrics']]
            placed = bool(found) and len(found[1]) == len(syl)
            count['placed under the characters' if placed else 'printed as a line'] += 1
            y = found[0] if found else st['bottom'] + 5 * st['spacing']
            xs = [(xa + xb) / 2 for xa, xb in found[1]] if placed else [None] * len(syl)
            out[f'p{p}.s{s["system"]}.st{k}'] = dict(page=p, y=float(y), x0=st['x0'], spacing=st['spacing'], placed=placed,
                                                    found=len(found[1]) if found else 0,
                                                    items=[dict(x=x, text=t, pron=q) for x, t, q in zip(xs, want[r['lyrics']], syl)])
    json.dump(out, open(os.path.join(work, 'roman.json'), 'w'), ensure_ascii=False, indent=1)
    print(json.dumps(dict(lines=len(want), romanised=len(pron), **count), ensure_ascii=False))


if __name__ == '__main__':
    main()
