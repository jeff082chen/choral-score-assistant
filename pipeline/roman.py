#!/usr/bin/env python3
"""Romanisation under lyrics that are not in Latin letters and have none printed: one syllable under each character.

usage: roman.py JOB.json [--model qwen3.8:27b-q4_K_M] [--host http://localhost:11434] [--all]
needs: work/guide_read.json (the words of every system as the local model read them, pipeline/guide.py),
       work/guide.json (the language), work/fused.json, work/voices.json
writes: work/roman_lines.json  the model's syllables per line
        work/roman.json   per staff: y of the line to print, items [{x, text, pron}] and whether they are placed
                          under their characters (annotate.py prints them)
Taiwanese (--tailo-dict or CSA_TWBLG: dict-twblg.json of the Ministry of Education dictionary as published by
g0v/moedict-data-twblg; the data is not part of this repository): each line is cut into the longest dictionary
words, whose Tâi-lô is taken as printed there; a single character with several readings is given to the local
model with those readings to choose from, and stays marked as unsure (printed in grey-blue with a question mark),
as does a character the dictionary does not have. Measured on ten lines of printed Tâi-lô, the dictionary alone
was wrong on about one syllable in six, the local model alone on two in three.
Other languages: the local model romanises each distinct line, one syllable per character (a line is taken only
when the count fits). Where the characters stand is found in the image: the row of large glyphs under the staff, cut into
characters with the line's own text as the guide. The syllables go under the characters when that fits well;
otherwise the whole line is printed at the left end of the staff and marked as not placed. Lines with a
printed romanisation are left alone, and so is a score that prints one for most of its lines (--all: romanise all).
"""
import argparse, collections, json, os, re, sys, unicodedata
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'skill', 'scripts')]
import guide

FIT = 0.5        # mean misfit per token up to which a line counts as placed (see characters)
SCHEMA = dict(type='object', required=['lines'], properties=dict(lines=dict(type='array', items=dict(
    type='array', items=dict(type='object', required=['c', 's'], properties=dict(c=dict(type='string'), s=dict(type='string')))))))
PROMPT = '''These are lines of the lyrics of a choral piece, each given as the list of its characters and words.
Language: {language}.
For every line return the same list in the same order as pairs {"c": the item as given, "s": how it is sung}: one
syllable for a character, in the usual romanisation of that language with its tone marks (Tâi-lô for Taiwanese,
pinyin for Mandarin, Hepburn for Japanese ...), chosen for the word the character is part of. An item already in
Latin letters is repeated unchanged.
Lines:
{lines}'''


TAIWANESE = re.compile(r'hokkien|taiwan|min.?nan|台語|臺語|閩南', re.I)
PICK_SCHEMA = dict(type='object', required=['picks'], properties=dict(picks=dict(type='array', items=dict(
    type='object', required=['n', 'reading'], properties=dict(n=dict(type='integer'), reading=dict(type='string'))))))
PICK_PROMPT = '''Lines of Taiwanese (Hokkien) lyrics. For some characters the dictionary gives several readings, or none.
For each numbered question choose the reading that fits the word and the line (colloquial readings are usual in
songs); where no readings are listed give the Tâi-lô yourself. Answer with {"n": the question number, "reading": ...}.
{questions}'''


def load_tailo(path):
    """-> (words {text: [syllables]}, chars {char: [readings, literary ones last]}) from dict-twblg.json"""
    words, chars = {}, {}
    for e in json.load(open(path)):
        t = e['title']; hs = [h for h in e['heteronyms'] if h.get('trs')]
        if not hs:
            continue
        if len(t) == 1:
            hs = sorted(hs, key=lambda h: h.get('reading') == '文')
            chars[t] = list(dict.fromkeys(v.strip().lstrip('-') for h in hs for v in h['trs'].split('/')))
        else:
            syl = re.split(r'[-\s]+', hs[0]['trs'].split('/')[0].strip())
            if len(syl) == len(t):
                words[t] = syl
    return words, chars


def tailo(toks, words, chars):
    """-> [(syllable or None, the readings to choose from, [] when it is sure)] per token; longest dictionary word first"""
    out, i = [], 0
    while i < len(toks):
        if latin(toks[i][0]):
            out.append((toks[i], [])); i += 1; continue
        for n in range(min(8, len(toks) - i), 1, -1):
            w = ''.join(toks[i:i + n])
            if all(len(t) == 1 for t in toks[i:i + n]) and w in words:
                out += [(s_, []) for s_ in words[w]]; i += n; break
        else:
            r = chars.get(toks[i], [])
            out.append((r[0], []) if len(r) == 1 else (r[0] if r else None, r or ['?'])); i += 1
    return out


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


def characters(binimg, st, y1, toks):
    """where the tokens of a lyric line stand under a staff -> (y under the row, [(xa, xb)] per token, cost), or None.
    Glyph parts are the ink pieces about as tall as a staff space or more; they are gathered into rows and the row
    with the most large pieces is the lyric row. Its parts are then dealt out to the tokens in order so that a
    character of a square script gets parts about as wide as the row is high and a word in Latin letters gets
    parts without a wide gap; thin parts on the base line (extender lines) may be passed over. The cost says how
    well that worked (per token; under about half a character's misfit is a good fit)."""
    import cv2
    sp = st['spacing']; y0 = int(st['bottom'] + 0.8 * sp); x0 = int(st['x0'])
    if y1 - y0 < sp or not toks:
        return None
    n, _, stats, cent = cv2.connectedComponentsWithStats((binimg[y0:y1, x0:] == 0).astype('uint8'), connectivity=8)
    parts = [(stats[i, 0], stats[i, 0] + stats[i, 2], stats[i, 1], stats[i, 1] + stats[i, 3]) for i in range(1, n)
             if stats[i, 3] <= 2.4 * sp and stats[i, 2] <= 2.6 * sp and stats[i, 4] >= 0.03 * sp * sp]
    big = [p for p in parts if p[3] - p[2] >= 1.1 * sp]
    rows = []
    for p in sorted(big, key=lambda p: (p[2] + p[3]) / 2):
        if rows and (p[2] + p[3]) / 2 - rows[-1][-1] < 0.7 * sp:
            rows[-1].append((p[2] + p[3]) / 2)
        else:
            rows.append([(p[2] + p[3]) / 2])
    if not rows or max(map(len, rows)) < 2:
        return None
    yc = sorted(max(rows, key=len))[len(max(rows, key=len)) // 2]
    inrow = [p for p in big if abs((p[2] + p[3]) / 2 - yc) < 0.7 * sp]
    top = min(p[2] for p in inrow); bot = max(p[3] for p in inrow)
    H = sorted(p[3] - p[2] for p in inrow)[len(inrow) // 2]
    ps = sorted(p for p in parts if p[3] > top and p[2] < bot + 0.3 * H)
    low = [p[3] - p[2] < 0.35 * H and p[2] > top + 0.6 * H for p in ps]       # thin and on the base line
    m, k = len(ps), len(toks); INF = 1e9
    f = [[INF] * (k + 1) for _ in range(m + 1)]; back = {}
    f[0][0] = 0
    for i in range(m + 1):
        for j in range(k + 1):
            if f[i][j] >= INF:
                continue
            if i < m:       # pass a part over
                c = f[i][j] + (0.1 if low[i] else 1.5)
                if c < f[i + 1][j]:
                    f[i + 1][j] = c; back[i + 1, j] = (i, j, None)
            if j < k:
                word = latin(toks[j][0]); gap = 0
                for e in range(i + 1, min(m, i + 14) + 1):
                    if e - 1 > i:
                        gap = max(gap, ps[e - 1][0] - max(q[1] for q in ps[i:e - 1]))
                    w = max(q[1] for q in ps[i:e]) - ps[i][0]
                    if w > (2.2 + 0.8 * len(toks[j])) * H:
                        break
                    c = 3 * max(0, gap) / H + 0.5 * abs(w - 0.5 * H * len(toks[j])) / H if word else 2 * abs(w - H) / H + max(0, gap) / H
                    if f[i][j] + c < f[e][j + 1]:
                        f[e][j + 1] = f[i][j] + c; back[e, j + 1] = (i, j, (ps[i][0], max(q[1] for q in ps[i:e])))
    if f[m][k] >= INF:
        return None
    out, i, j = [], m, k
    while (i, j) != (0, 0):
        i2, j2, span = back[i, j]
        if span:
            out.append(span)
        i, j = i2, j2
    return int(y0 + bot), [(int(x0 + a), int(x0 + b)) for a, b in reversed(out)], float(f[m][k] / k)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--model', default='qwen3.8:27b-q4_K_M'); ap.add_argument('--host', default='http://localhost:11434')
    ap.add_argument('--all', action='store_true'); ap.add_argument('--timeout', type=int, default=900)
    ap.add_argument('--tailo-dict', default=os.environ.get('CSA_TWBLG'))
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
    ppath = os.path.join(work, 'roman_lines.json')       # the model's answers are kept: a second run asks only for new lines
    kept = json.load(open(ppath)) if os.path.exists(ppath) else {}
    pron = {t: kept[t] for t in want if t in kept}
    unsure = {t: kept.get('?' + t, []) for t in want}      # positions in the line whose syllable was a choice or a guess
    if a.copy_text:
        pron = dict(want)
    elif want and a.tailo_dict and TAIWANESE.search(language):
        words, chars = load_tailo(a.tailo_dict)
        lines = [t for t in want if t not in pron]
        got = {t: tailo(want[t], words, chars) for t in lines}
        asks = [(t, k) for t in lines for k, (_, opts) in enumerate(got[t]) if opts]
        picks = {}
        for i in range(0, len(asks), 40):
            qs = '\n'.join(f'{n}. line "{t}", character {want[t][k]} (number {k + 1} in the line): '
                           + ('readings ' + ', '.join(got[t][k][1]) if got[t][k][1] != ['?'] else 'no reading listed')
                           for n, (t, k) in enumerate(asks[i:i + 40], i))
            try:
                ans = guide.ask(a.host, a.model, PICK_PROMPT.replace('{questions}', qs), a.timeout, PICK_SCHEMA, None, 3000)
                picks.update({int(x['n']): x['reading'].strip() for x in ans['picks']})
            except (ValueError, OSError, KeyError) as e:
                print(f'questions {i}-{i + 40}: {type(e).__name__}')
        for t in lines:
            syl = [s_ or '?' for s_, _ in got[t]]
            for n, (t2, k) in enumerate(asks):
                if t2 == t:
                    opts = got[t][k][1]
                    if picks.get(n) and (opts == ['?'] or picks[n] in opts):
                        syl[k] = picks[n]
            pron[t] = syl; unsure[t] = [k for k, (_, opts) in enumerate(got[t]) if opts]
        json.dump(dict(pron, **{'?' + t: u for t, u in unsure.items() if t in pron}), open(ppath, 'w'), ensure_ascii=False, indent=1)
    elif want:
        lines = [t for t in want if t not in pron]
        for i in range(0, len(lines), 10):       # a few at a time keeps the answer short
            part = lines[i:i + 10]
            try:
                ans = guide.ask(a.host, a.model, PROMPT.replace('{language}', language).replace(
                    '{lines}', '\n'.join(json.dumps(want[t], ensure_ascii=False) for t in part)), a.timeout, SCHEMA, None, 6000)
            except (ValueError, OSError) as e:
                print(f'lines {i}-{i + len(part)}: {type(e).__name__}'); continue
            for text, r in zip(part, ans['lines']):
                if [x['c'] for x in r] == want[text]:
                    pron[text] = [x['s'] for x in r]
            json.dump(dict(pron, **{'?' + t: u for t, u in unsure.items() if t in pron and u}), open(ppath, 'w'), ensure_ascii=False, indent=1)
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
            syl = pron[r['lyrics']]
            found = characters(bins[p], st, y1, want[r['lyrics']])
            placed = bool(found and found[2] <= FIT)
            count['placed under the characters' if placed else 'printed as a line'] += 1
            y = found[0] if found else st['bottom'] + 5 * st['spacing']
            xs = [(xa + xb) / 2 for xa, xb in found[1]] if placed else [None] * len(syl)
            out[f'p{p}.s{s["system"]}.st{k}'] = dict(page=p, y=float(y), x0=st['x0'], spacing=st['spacing'], placed=placed,
                                                    fit=round(float(found[2]), 2) if found else None,
                                                    items=[dict(x=x, text=t, pron=q, unsure=k in unsure.get(r['lyrics'], []))
                                                           for k, (x, t, q) in enumerate(zip(xs, want[r['lyrics']], syl))])
    tmp = os.path.join(work, 'roman.json.tmp')
    json.dump(out, open(tmp, 'w'), ensure_ascii=False, indent=1); os.replace(tmp, os.path.join(work, 'roman.json'))
    print(json.dumps(dict(lines=len(want), romanised=len(pron), syllables=sum(len(v) for v in pron.values()),
                          unsure=sum(len(unsure.get(t, [])) for t in pron), **count), ensure_ascii=False))


if __name__ == '__main__':
    main()
