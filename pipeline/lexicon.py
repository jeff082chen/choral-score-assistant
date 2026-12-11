#!/usr/bin/env python3
"""Dictionaries for lyrics in Han characters whose reading the local model does not know well: Taiwanese (Hokkien)
and Taiwanese Hakka. Which of the two a text is in is decided by the words it uses, and each character gets the
reading of the dictionary word it is part of.

The data is not part of this repository (Ministry of Education dictionaries, CC BY-ND 3.0 TW, as published by g0v):
  taiwanese  CSA_TWBLG = dict-twblg.json   github.com/g0v/moedict-data-twblg   Tâi-lô
  hakka      CSA_HAKKA = dict-hakka.json   github.com/g0v/moedict-data-hakka   客語拼音 with tone values, six accents

usage (to see what is decided for a job): lexicon.py JOB.json
"""
import collections, json, os, re, sys, unicodedata

KINDS = dict(
    taiwanese=dict(name='Taiwanese (Hokkien)', roman='Tâi-lô', env='CSA_TWBLG', label=re.compile(r'hokkien|taiwanese(?! hakka)|min.?nan|台語|臺語|閩南', re.I)),
    hakka=dict(name='Taiwanese Hakka', roman='Hakka pinyin (客語拼音)', env='CSA_HAKKA', label=re.compile(r'hakka|客', re.I)))
# the accents of the Hakka dictionary and the mark each one carries there
ACCENTS = dict(sixian='四', hailu='海', dapu='大', raoping='平', zhaoan='安', nansixian='南')
ACCENT_NAMES = dict(sixian='四縣', hailu='海陸', dapu='大埔', raoping='饒平', zhaoan='詔安', nansixian='南四縣')
MARGIN = 1.5      # one dictionary has to explain this many times the characters the other does to overrule the label


def latin(ch):
    return ch.isascii() or unicodedata.name(ch, '').startswith('LATIN') or unicodedata.category(ch).startswith('M')


def load_taiwanese(path, accent=None):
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


def load_hakka(path, accent='sixian'):
    """-> (words, chars) as load_taiwanese, from dict-hakka.json in one accent. A reading there is
    "四⃞ma³¹sa¹¹ 海⃞ma²⁴sa⁵⁵ ...": the accent's mark, then the syllables, each ending in its tone value."""
    mark = ACCENTS[accent]; words, chars = {}, {}
    part = re.compile(mark + '\u20de([^\u20de]*?)(?=\\s*.\u20de|$)')
    for e in json.load(open(path)):
        t = e['title']; readings = []
        for h in e['heteronyms']:
            for seg in part.findall(h.get('pinyin') or ''):
                for alt in re.split(r'[、，；]', seg):       # several ways of saying it; (文) (白) marks dropped
                    syl = re.findall(r'[a-z]+[¹²³⁴⁵]+', alt)
                    if len(syl) == len(t) and syl not in readings:
                        readings.append(syl)
        if not readings:
            continue
        if len(t) == 1:
            chars[t] = [r[0] for r in readings]
        else:
            words[t] = readings[0]
    return words, chars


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


def with_word_readings(words, chars):
    """a character the dictionary has no entry for gets the readings it has inside the dictionary's words, the most
    frequent first (several: a choice, as for any character with several readings)"""
    seen = {}
    for w, syl in words.items():
        for c, s_ in zip(w, syl):
            if c not in chars:
                seen.setdefault(c, collections.Counter())[s_.lower()] += 1
    return words, dict(chars, **{c: [s_ for s_, _ in n.most_common()] for c, n in seen.items()})


LOAD = dict(taiwanese=lambda p, accent=None: with_word_readings(*load_taiwanese(p)),
            hakka=lambda p, accent='sixian': with_word_readings(*load_hakka(p, accent)))


def cut(toks, words, chars):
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


PICK_SCHEMA = dict(type='object', required=['picks'], properties=dict(picks=dict(type='array', items=dict(
    type='object', required=['n', 'reading'], properties=dict(n=dict(type='integer'), reading=dict(type='string'))))))
PICK_PROMPT = '''Lines of {name} lyrics. For some characters the dictionary gives several readings, or none.
For each numbered question choose the reading that fits the word and the line (colloquial readings are usual in
songs); where no readings are listed give the reading yourself in {roman}, written like the listed ones. Answer with {"n": the question number, "reading": ...}.
{questions}'''


def scheme(kind, accent, language):
    """what a stored reading was made with: it is not reused for another language or accent"""
    return kind + (':' + accent if kind == 'hakka' else '') if kind else 'model:' + str(language)


def kept(work, scheme_, want):
    """the readings of lyric lines stored by an earlier step or run (work/roman_lines.json), for the lines in want
    -> (pron {line: [syllables]}, unsure {line: [positions that were a choice or a guess]}, the function that stores them)"""
    path = os.path.join(work, 'roman_lines.json')
    old = json.load(open(path)) if os.path.exists(path) else {}
    old = old if old.get('#') == scheme_ else {}
    pron = {t: old[t] for t in want if t in old}; unsure = {t: old.get('?' + t, []) for t in want}

    def keep():
        rest = {k: v for k, v in old.items() if k.lstrip('?') not in want}       # lines of the other step (guide, score)
        json.dump(dict(rest, **pron, **{'?' + t: u for t, u in unsure.items() if t in pron and u}, **{'#': scheme_}),
                  open(path, 'w'), ensure_ascii=False, indent=1)
    return pron, unsure, keep


def read(want, kind, data, pron, unsure, ask):
    """the reading of every line of want ({line: tokens}) that pron does not have yet, from the dictionary; the
    characters with several readings or none are put to the local model (ask(prompt, schema) -> answer) with the
    readings to choose from, and stay marked in unsure. Without an answer the first reading stands."""
    words, chars = data
    lines = [t for t in want if t not in pron]
    got = {t: cut(want[t], words, chars) for t in lines}
    asks = [(t, k) for t in lines for k, (_, opts) in enumerate(got[t]) if opts]
    picks = {}
    for i in range(0, len(asks), 40):
        qs = '\n'.join(f'{n}. line "{t}", character {want[t][k]} (number {k + 1} in the line): '
                       + ('readings ' + ', '.join(got[t][k][1]) if got[t][k][1] != ['?'] else 'no reading listed')
                       for n, (t, k) in enumerate(asks[i:i + 40], i))
        try:
            ans = ask(PICK_PROMPT.replace('{name}', KINDS[kind]['name']).replace('{roman}', KINDS[kind]['roman']).replace('{questions}', qs), PICK_SCHEMA)
            picks.update({int(x['n']): x['reading'].strip() for x in ans['picks']})
        except (ValueError, OSError, KeyError) as e:
            print(f'questions {i}-{i + 40}: {type(e).__name__}')
    for t in lines:
        syl = [s_ or '?' for s_, _ in got[t]]
        for n, (t2, k) in enumerate(asks):
            if t2 == t and picks.get(n) and (got[t][k][1] == ['?'] or picks[n] in got[t][k][1]):
                syl[k] = picks[n]
        pron[t] = syl; unsure[t] = [k for k, (_, opts) in enumerate(got[t]) if opts]


def explained(lines, words, other):
    """how many characters of the lines (lists of tokens) stand in a word of this dictionary that the other
    dictionary does not have: the words that tell the two languages apart"""
    n = 0
    for toks in lines:
        i = 0
        while i < len(toks):
            for k in range(min(8, len(toks) - i), 1, -1):
                w = ''.join(toks[i:i + k])
                if w in words and all(len(t) == 1 for t in toks[i:i + k]):
                    n += k if w not in other else 0; i += k; break
            else:
                i += 1
    return n


def paths():
    return {k: os.environ.get(v['env']) for k, v in KINDS.items() if os.environ.get(v['env']) and os.path.exists(os.environ[v['env']])}


def decide(label, lines, stated='', accent='sixian', have=None):
    """which dictionary the lyrics are read with -> (kind or None, why, (words, chars) or None).
    stated: the language the user named (it settles the matter); label: the language the model named; lines: the
    lyric lines as lists of tokens. The model tells Taiwanese and Hakka apart poorly (both are Han characters with
    many shared words), so when it names either one and both dictionaries are there, the words decide: the language
    whose own words (not in the other dictionary) cover clearly more of the text. A text the model takes for
    another language (Mandarin, Japanese) is left to it."""
    have = paths() if have is None else have
    named = [k for k, v in KINDS.items() if v['label'].search(stated or '')]
    if stated and not named:
        return None, f'the language was given as {stated}', None
    kind = named[0] if named else None; why = 'the language was given by the user'
    if not kind:
        labelled = [k for k, v in KINDS.items() if v['label'].search(label or '')]
        if not labelled:
            return None, f'the model read the language as {label}', None
        kind = labelled[0]; why = f'the model read the language as {label}'
        if len(have) == len(KINDS):
            data = {k: LOAD[k](have[k], accent) for k in KINDS}
            own = {k: explained(lines, data[k][0], data[o][0]) for k, o in (('taiwanese', 'hakka'), ('hakka', 'taiwanese'))}
            best = max(own, key=own.get); rest = max(v for k, v in own.items() if k != best)
            if best != kind and own[best] >= 4 and own[best] >= MARGIN * max(rest, 1):
                kind = best
                why = (f'the model read the language as {label}, but the words are those of {KINDS[best]["name"]}: '
                       f'{own[best]} characters in words only its dictionary has, against {rest}')
            return kind, why, data[kind]
    return (kind, why, LOAD[kind](have[kind], accent)) if kind in have else (kind, why + f'; no dictionary ({KINDS[kind]["env"]} is not set)', None)


if __name__ == '__main__':
    HERE = os.path.dirname(os.path.abspath(__file__))
    sys.path[:0] = [HERE, os.path.join(HERE, '..', 'skill', 'scripts')]
    from common import load_job, wpath
    work = wpath(load_job(sys.argv[1]))
    read = json.load(open(os.path.join(work, 'guide_read.json')))
    g = json.load(open(os.path.join(work, 'guide.json'))).get('answer') or {}
    lines = [tokens(r['lyrics']) for staves in read.values() for r in staves]
    data = {k: LOAD[k](p) for k, p in paths().items()}
    if len(data) == 2:
        print({k: explained(lines, data[k][0], data[o][0]) for k, o in (('taiwanese', 'hakka'), ('hakka', 'taiwanese'))})
    print(decide(g.get('language'), lines)[:2])
