"""IPA -> English-reader respelling ("pronunciation respelling"), the DEFAULT pronunciation line since 3.0.0.

Why: most singers in an amateur choir do not read IPA. A respelling that an English reader pronounces
roughly right (Wikipedia "Help:Pronunciation respelling key" style: ah, ee, oo, eh, aw, uh, ay, oh, eye, ow,
oy, sh, ch, zh, ng, kh, th/dh ...) is read at sight. It is LOSSY - vowel quality, aspiration, length, tone and
nasality are approximated - so IPA stays the source of truth: respelling is DERIVED from the checked IPA
(phonetics.py), never typed by hand, and inherits its provenance / status.

Romanisations printed in the score or given by the user are NOT respelled away: they are kept verbatim
(syllable field "roman") and shown as printed; the respelling is an extra line (references/lyrics-ipa.md §0).

Language tables:
  * generic  - IPA symbols mapped to the English respelling key
  * nan-TW   - Taiwanese: aspiration is phonemic (p/ph, t/th, k/kh, ts/tsh), English has no unaspirated
               voiceless initials. Learner romanisations of Thai (another language with the same three-way
               contrast) write unaspirated p/t as "bp"/"dt"; we use bp, dt, gk, dz-ts for p, t, k, ts and
               plain p, t, k, ch for the aspirated ones (an English initial p/t/k is aspirated). Voiced b, g
               stay b, g. Nasal vowels get "(n)", the glottal coda -h an apostrophe, unreleased -p -t -k stay.
usage: python3 respell.py "tʰĩ ka.ʔ" [--lang nan-TW]
"""
import re, sys, unicodedata

# longest first; values are respellings
VOWELS = [('aɪ', 'eye'), ('ai', 'eye'), ('au', 'ow'), ('ei', 'ay'), ('oi', 'oy'), ('ɔi', 'oy'), ('aʊ', 'ow'), ('eɪ', 'ay'), ('oʊ', 'oh'), ('əʊ', 'oh'), ('ɔɪ', 'oy'), ('ɪə', 'eer'),
          ('eə', 'air'), ('ʊə', 'oor'),
          ('a', 'ah'), ('ɑ', 'ah'), ('ɐ', 'uh'), ('æ', 'a'), ('e', 'ay'), ('ɛ', 'eh'), ('ə', 'uh'), ('ɚ', 'er'),
          ('ɜ', 'er'), ('ʌ', 'uh'), ('i', 'ee'), ('ɪ', 'ih'), ('ɨ', 'ih'), ('o', 'oh'), ('ɔ', 'aw'), ('ɒ', 'o'),
          ('u', 'oo'), ('ʊ', 'uu'), ('y', 'ew'), ('ʏ', 'ew'), ('ø', 'eu'), ('œ', 'eu'), ('ɯ', 'uu'), ('ɤ', 'uh')]
CONS = [('tʃ', 'ch'), ('dʒ', 'j'), ('tɕ', 'ch'), ('dʑ', 'j'), ('ts', 'ts'), ('dz', 'dz'),
        ('ʃ', 'sh'), ('ʒ', 'zh'), ('ɕ', 'sh'), ('ʑ', 'zh'), ('θ', 'th'), ('ð', 'dh'), ('ŋ', 'ng'), ('ɲ', 'ny'),
        ('ʎ', 'ly'), ('j', 'y'), ('x', 'kh'), ('χ', 'kh'), ('ç', 'h'), ('ʁ', 'r'), ('ʀ', 'r'), ('ɾ', 'r'),
        ('ɹ', 'r'), ('r', 'r'), ('ʔ', "'"), ('ɡ', 'g'), ('β', 'v'), ('ɸ', 'f'), ('ʋ', 'v'), ('ɣ', 'g'),
        ('p', 'p'), ('b', 'b'), ('t', 't'), ('d', 'd'), ('k', 'k'), ('g', 'g'), ('f', 'f'), ('v', 'v'),
        ('s', 's'), ('z', 'z'), ('h', 'h'), ('m', 'm'), ('n', 'n'), ('l', 'l'), ('w', 'w')]
# Taiwanese initials (onset only): unaspirated vs aspirated
NAN_ONSET = [('tsʰ', 'ts'), ('ts', 'dz'), ('pʰ', 'p'), ('tʰ', 't'), ('kʰ', 'k'), ('p', 'bp'), ('t', 'dt'),
             ('k', 'gk'), ('dz', 'z')]
DROP = set('ˈˌːˑ.̚ ̩̍')            # stress, length, syllable dots, unreleased, syllabic marks
VOWEL_CH = set(''.join(v for v, _ in VOWELS))


def _strip(ipa):
    d = unicodedata.normalize('NFD', ipa)
    out, nasal = [], False
    for ch in d:
        if ch == '̃':          # combining tilde: nasal vowel
            nasal = True
            continue
        if ch in DROP or (unicodedata.category(ch) == 'Mn'):
            continue
        if ch in '˥˦˧˨˩':           # tone letters
            continue
        out.append(ch)
    return ''.join(out), nasal


def syllable(ipa, lang=None):
    """one sung syllable (no '.') -> respelling"""
    s, nasal = _strip(ipa)
    out, i = [], 0
    if (lang or '').startswith('nan'):
        for a, b in NAN_ONSET:
            if s.startswith(a) and len(s) > len(a):
                out.append(b); i = len(a)
                break
    while i < len(s):
        for tab in (VOWELS, CONS):
            hit = next(((a, b) for a, b in tab if s.startswith(a, i)), None)
            if hit:
                out.append(hit[1]); i += len(hit[0])
                break
        else:
            if s[i] in 'ʰ':
                i += 1
                continue
            out.append(s[i]); i += 1
    r = ''.join(out)
    # a glide before a vowel: ee+ah -> yah, oo+ah -> wah (ia, ua, iau ... in Taiwanese / Mandarin / Latin)
    r = re.sub(r'ee(?=(ah|eh|ay|aw|oh|uh|oo|ow))', 'y', r)
    r = re.sub(r'oo(?=(ah|eh|ay|ee|aw|eye))', 'w', r)
    r = re.sub(r'^y(?=ee)', '', r)
    r = re.sub(r'(?<=[a-z])eye', 'igh', r).replace('wigh', 'why')     # sai -> sigh, uai -> why
    if nasal:
        r += '(n)'
    return r


def respell(ipa, lang=None):
    """a word or line: '.' separates sung syllables (kept as '-'), spaces separate words"""
    return ' '.join('-'.join(syllable(p, lang) for p in w.split('.') if p) for w in ipa.split())


if __name__ == '__main__':
    lang = None
    args = sys.argv[1:]
    if '--lang' in args:
        k = args.index('--lang'); lang = args[k + 1]; del args[k:k + 2]
    print(respell(' '.join(args), lang))
