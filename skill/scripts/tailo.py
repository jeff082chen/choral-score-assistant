"""Taiwanese (Tâi-lô / POJ romanization) -> IPA, deterministic, per syllable.

Source: Ministry of Education, 臺灣台語羅馬字拼音方案 (2006, rev. 2024) initial/final/IPA tables
(references/sources.md). Output is PHONEMIC, following the MOE table (o = [ə], oo = [ɔ], -nn = nasal vowel,
-h = [ʔ], syllabic m/ng). Not applied (on purpose - they are style or accent choices for the conductor):
  * palatalisation ts/tsh/s/j before i ([tɕ tɕʰ ɕ dʑ]) - see diction notes
  * accent variants (o as [o]/[ɤ]; Tâi-pak vs Lō-kang vowels)
  * tone sandhi; with tones="citation" the CITATION tone of the printed syllable is appended (Chao letters)
In singing the melody carries the pitch, so tones are off by default.

usage: python3 tailo.py "thinn kah tē tiong-kan" [--tones citation] [--poj]
"""
import re, sys, unicodedata

INITIALS = [('tsh', 'tsʰ'), ('ts', 'ts'), ('ph', 'pʰ'), ('th', 'tʰ'), ('kh', 'kʰ'), ('ng', 'ŋ'),
            ('p', 'p'), ('b', 'b'), ('m', 'm'), ('t', 't'), ('n', 'n'), ('l', 'l'), ('k', 'k'), ('g', 'g'),
            ('h', 'h'), ('s', 's'), ('j', 'dz')]
TONE_MARKS = {'́': 2, '̀': 3, '̂': 5, '̄': 7, '̍': 8, '̋': 9, '̆': 9}
CHAO = {1: '˦˦', 2: '˥˧', 3: '˨˩', 4: '˧˨', 5: '˨˦', 7: '˧˧', 8: '˦', 9: '˧˥'}   # common Taipei-type values


class TailoError(ValueError):
    pass


def poj_to_tailo(s):
    s = unicodedata.normalize('NFD', s)
    s = s.replace('o͘', 'oo').replace('ⁿ', 'nn').replace('chh', 'tsh').replace('ch', 'ts')
    s = re.sub(r'o([aeiou])', lambda m: 'u' + m.group(1) if m.group(1) in 'ae' else m.group(0), s)
    s = re.sub(r'e(ng|k)\b', r'i\1', s)
    return unicodedata.normalize('NFC', s)


def split_tone(syl):
    """-> (plain lowercase syllable, tone number or None)"""
    d = unicodedata.normalize('NFD', syl.strip().lower())
    tone = None
    out = []
    for ch in d:
        if ch in TONE_MARKS:
            tone = TONE_MARKS[ch]
        elif unicodedata.category(ch) == 'Mn':
            continue
        else:
            out.append(ch)
    plain = ''.join(out)
    if tone is None:
        tone = 4 if re.search(r'[ptkh]$', plain) else 1
    return plain, tone


def syllable_ipa(syl, tones=None):
    plain, tone = split_tone(syl)
    plain = re.sub(r'[^a-z]', '', plain)
    if not plain:
        raise TailoError(f'empty syllable {syl!r}')
    ini, rest = '', plain
    for r, ipa in INITIALS:
        if plain.startswith(r) and len(plain) > len(r):
            ini, rest = ipa, plain[len(r):]
            break
    # syllabic nasals: m, ng, hm, hng, sng, tng ... (no vowel letter)
    if not re.search(r'[aeiou]', rest):
        if rest == 'ng':
            core = 'ŋ̍'
        elif rest == 'm':
            core = 'm̩'
        elif plain in ('ng', 'm'):
            ini, core = '', 'ŋ̍' if plain == 'ng' else 'm̩'
        elif re.fullmatch(r'(ng|m)h', rest):
            core = ('ŋ̍' if rest.startswith('ng') else 'm̩') + 'ʔ'
        else:
            raise TailoError(f'cannot parse {syl!r}')
        return ini + core + (CHAO[tone] if tones == 'citation' else '')
    m = re.fullmatch(r'([aeiou]+)(nn)?(ng|m|n|p|t|k|h)?(nn)?(h)?', rest)
    if not m:
        raise TailoError(f'cannot parse final of {syl!r} ({rest!r})')
    vow, nas1, coda, nas2, h2 = m.groups()
    nasal = bool(nas1 or nas2)
    if nas2 and coda and coda != 'h':
        raise TailoError(f'odd nasal marking in {syl!r}')
    if h2:
        coda = (coda or '') + 'h'
    # vowels: oo -> ɔ ; o before m/ng/p/k -> ɔ ; other o -> ə (MOE table)
    v = vow.replace('oo', 'ɔ')
    if 'o' in v:
        if coda in ('ng', 'm', 'p', 'k'):
            v = v.replace('o', 'ɔ')
        else:
            v = v.replace('o', 'ə')
    if nasal:
        v = ''.join(ch + '̃' for ch in v)
    cmap = {None: '', 'ng': 'ŋ', 'm': 'm', 'n': 'n', 'p': 'p̚', 't': 't̚', 'k': 'k̚', 'h': 'ʔ'}
    out = ini + v + cmap.get(coda, coda or '')
    if tones == 'citation':
        out += CHAO[tone]
    return unicodedata.normalize('NFC', out)


def text_ipa(text, tones=None, poj=False):
    if poj:
        text = poj_to_tailo(text)
    words = []
    for w in text.split():
        sy = [x for x in re.split(r'-+', w) if x]
        words.append('.'.join(syllable_ipa(x, tones) for x in sy))
    return ' '.join(words)


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    print(text_ipa(' '.join(args), 'citation' if '--tones' in sys.argv else None, '--poj' in sys.argv))
