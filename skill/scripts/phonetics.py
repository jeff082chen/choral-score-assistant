"""Fill IPA per sung syllable with provenance; never overwrite a locked (hand-checked) value silently.

usage: phonetics.py job.json [--lyrics lyrics_template.json] [--out lyrics_final.json]
           [--dict words.json] [--syllables syllables.json] [--romanization tailo|poj] [--tones citation]
           [--g2p none|espeak] [--lang en-us] [--overwrite] [--no-stress] [--pron respell|ipa]

Priority per syllable (first that applies wins; references/lyrics-ipa.md):
  1 locked     ipa already in the template with "ipa_status": "locked" (hand-checked) - kept unless --overwrite
  2 syllables  {"SID": {"3": "peɪn"}} explicit per-syllable values (become "locked")
  3 printed    a romanization printed in the score (syllable field "roman") converted by rule
               (--romanization tailo|poj: tailo.py, MOE table) -> "sourced"
  4 dict       {"painful": "ˈpeɪn.fʊl"} or {"painful|en-GB": ...}: per WORD, '.' = sung syllable breaks -> "sourced"
  5 vocables   doo, la, oo, hum ... -> "sourced"
  6 g2p        espeak-ng draft -> "draft" (must be reviewed; spoken, not sung pronunciation)
Pronunciation line (3.0.0): IPA above stays the checked source of truth; the line SHOWN under the lyrics is
the syllable field "pron" - by default an English-reader respelling derived from that IPA (respell.py; most
choir singers do not read IPA), or the IPA itself with --pron ipa (when the user / conductor asks for IPA).
A romanisation printed in the score or given by the user ("roman") is never rewritten: it is kept verbatim and
the respelling is an extra line under it (only an explicit request replaces it).
A word whose IPA cannot be split to its printed syllables stays "pending" on EVERY syllable (v1 put the whole
word on the first syllable and called it done). Exit code 1 while anything is pending/conflict, so the
overlay cannot silently ship a half-done line.
"""
import argparse, json, os, re, shutil, subprocess, sys, unicodedata
sys.path.insert(0, os.path.dirname(__file__))
from common import load_job, wpath, write_json_atomic, EXIT_BLOCKED

VOCABLES = {'doo': 'du', 'du': 'du', 'ba': 'ba', 'bah': 'bɑ', 'da': 'da', 'la': 'la', 'fa': 'fa', 'loo': 'lu',
            'oo': 'u', 'ooh': 'u', 'oh': 'o', 'o': 'o', 'ah': 'ɑ', 'aw': 'ɔ', 'aah': 'ɑ', 'ee': 'i', 'eh': 'ɛ',
            'hum': 'm', 'mm': 'm', 'mmm': 'm', 'hm': 'm', 'nn': 'n', 'ng': 'ŋ', 'dum': 'dʊm', 'pa': 'pa',
            'na': 'na', 'ya': 'ja', 'ta': 'ta', 'dah': 'dɑ', 'doh': 'do', 'bum': 'bʌm', 'woo': 'wu', 'wah': 'wɑ'}
VOWELS = set('aeiouyæɑɐɒɔəɘɚɛɜɝɞɤɨɪʉʊʌʏøœɶɯɵ')


def _is_vocable_word(syls, romanization, tones):
    """A word of printed vocables: every syllable is a known vocable and either it is printed capitalised
    (vocable lines are printed 'Doo Doo Wah', romanised lyrics in lower case) or the romanisation rule
    cannot read it at all."""
    if not all(norm(t['text']) in VOCABLES for t in syls):
        return False
    if all(t['text'][:1].isupper() for t in syls):
        return True
    import tailo        # main() imports it locally: a lower-case vocable raised NameError here (rc4 test)
    for t in syls:
        try:
            tailo.syllable_ipa(tailo.poj_to_tailo(t['roman']) if romanization == 'poj' else t['roman'], tones)
        except tailo.TailoError:
            return True
    return False


def norm(w):
    return re.sub(r"[^\w']", '', unicodedata.normalize('NFC', w).lower().replace('’', "'")).strip("'")


def nuclei(ipa):
    starts, prev_v = [], False
    for i, ch in enumerate(ipa):
        base = unicodedata.normalize('NFD', ch)[0]
        v = base in VOWELS
        if v and not prev_v:
            starts.append(i)
        prev_v = v or (prev_v and (ch in 'ːˑ' or unicodedata.category(ch) == 'Mn'))
    return starts


def split_ipa(ipa, n):
    """Split a word's IPA into n sung syllables: '.' breaks, else by vowel nuclei (one onset consonant)."""
    if n == 1:
        return [ipa.replace('.', '')], 'ok'
    if '.' in ipa:
        parts = ipa.split('.')
        if len(parts) == n:
            return parts, 'ok'
    clean = ipa.replace('.', '')
    st = nuclei(clean)
    if len(st) != n:
        return None, f'{len(st)} vowel groups for {n} printed syllables'
    cuts = []
    for k in range(1, n):
        b = st[k]
        j = st[k - 1]
        while j < b and (unicodedata.normalize('NFD', clean[j])[0] in VOWELS or clean[j] in 'ːˑ'
                         or unicodedata.category(clean[j]) == 'Mn'):
            j += 1
        cut = b - (1 if b - j >= 1 else 0)
        while cut > j and clean[cut - 1] in 'ˈˌ':
            cut -= 1
        cuts.append(cut)
    parts, last = [], 0
    for c in cuts:
        parts.append(clean[last:c]); last = c
    parts.append(clean[last:])
    return parts, 'split'


def g2p_espeak(word, lang):
    exe = shutil.which('espeak-ng') or shutil.which('espeak')
    if not exe:
        return None
    out = subprocess.run([exe, '-q', '--ipa', '-v', lang, word], capture_output=True, text=True).stdout.strip()
    return out or None


def set_syl(t, ipa, src, status, lang=None):
    t['ipa'] = unicodedata.normalize('NFC', ipa)
    t['ipa_src'], t['ipa_status'] = src, status
    if lang:
        t['ipa_lang'] = lang


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--lyrics', default='lyrics_template.json')
    ap.add_argument('--out', default='lyrics_final.json'); ap.add_argument('--dict', default='')
    ap.add_argument('--syllables', default=''); ap.add_argument('--romanization', default='', choices=['', 'tailo', 'poj'])
    ap.add_argument('--tones', default=None, choices=[None, 'citation'])
    ap.add_argument('--g2p', default='none', choices=['none', 'espeak']); ap.add_argument('--lang', default='en-us')
    ap.add_argument('--overwrite', action='store_true'); ap.add_argument('--no-stress', action='store_true')
    ap.add_argument('--pron', default='respell', choices=['respell', 'ipa'],
                    help='pronunciation line shown under the lyrics (default respell; ipa on request)')
    a = ap.parse_args()
    job = load_job(a.job)
    lyr = json.load(open(wpath(job, a.lyrics)))
    wd = {}
    if a.dict:
        raw = json.load(open(a.dict if os.path.isabs(a.dict) else wpath(job, a.dict)))
        for k, v in raw.items():
            w, _, lang = k.partition('|')
            wd[(norm(w), lang or None)] = v
    sy = json.load(open(a.syllables if os.path.isabs(a.syllables) else wpath(job, a.syllables))) if a.syllables else {}
    import tailo
    words, cur, cur_part = [], [], None
    def _order(k):
        # one part's lines in reading order, so a word hyphenated across a system break stays one word
        # (v2.2 try-and-error: the template interleaves parts per page, which split "a- | ding")
        p_, pg_, s_ = (k.split('|') + ['', '', ''])[:3]
        return (p_, int(pg_) if pg_.isdigit() else 0, s_)
    for sid_ in sorted((k for k in lyr if not k.startswith('_')), key=_order):
        rec = lyr[sid_]
        part = sid_.split('|')[0]
        if part != cur_part and cur:
            words.append(cur); cur = []
        cur_part = part
        for i, t in enumerate(rec['syllables']):
            cur.append((sid_, i))
            if not t.get('hy'):
                words.append(cur); cur = []
    if cur:
        words.append(cur)
    S = lambda r: lyr[r[0]]['syllables'][r[1]]
    pending, drafts = [], []
    for refs in words:
        syls = [S(r) for r in refs]
        tag = f'{refs[0][0]}#{refs[0][1]}'
        for r, t in zip(refs, syls):
            if str(r[1]) in sy.get(r[0], {}):
                set_syl(t, sy[r[0]][str(r[1])], 'syllables', 'locked')
        todo = [t for t in syls if a.overwrite or t.get('ipa_status') != 'locked']
        if not todo:
            continue
        if a.romanization and all(t.get('roman') for t in syls) and _is_vocable_word(syls, a.romanization, a.tones):
            # rc4: a printed vocable (Doo, Wah, Ah, Woo, Bum ...) inside a romanised song is not a romanisation:
            # it is sung as the vocable, so the printed-romanisation rule must not claim it (it either fails to
            # parse - 'Doo' - or parses to the wrong sound - Tâi-lô 'ah' = [aʔ]).
            for t in todo:
                set_syl(t, VOCABLES[norm(t['text'])], 'vocable', 'sourced')
            continue
        if a.romanization and all(t.get('roman') for t in syls):
            ok = True
            for t in todo:
                try:
                    set_syl(t, tailo.syllable_ipa(tailo.poj_to_tailo(t['roman']) if a.romanization == 'poj' else t['roman'],
                                                  a.tones), f'printed {a.romanization}', 'sourced', 'nan-TW')
                except tailo.TailoError as ex:
                    t.update(ipa='', ipa_src=f'printed {a.romanization}', ipa_status='pending', ipa_note=str(ex))
                    pending.append(f'{tag} {t.get("roman")!r}: {ex}')
                    ok = False
            continue
        word = ''.join(norm(t['text']) for t in syls)
        lang = a.lang
        src, ipa, status = None, None, 'sourced'
        if (word, lang) in wd or (word, None) in wd:
            src, ipa = 'dict', wd.get((word, lang)) or wd[(word, None)]
        elif all(norm(t['text']) in VOCABLES for t in syls):
            for t in todo:
                set_syl(t, VOCABLES[norm(t['text'])], 'vocable', 'sourced')
            continue
        elif a.g2p == 'espeak':
            ipa = g2p_espeak(word, lang)
            src, status = ('espeak ' + lang, 'draft') if ipa else (None, None)
        if not ipa:
            for t in todo:
                t.update(ipa='', ipa_status='pending')
            pending.append(f'{tag} {word!r}: no source - research it, add to --dict')
            continue
        if a.no_stress:
            ipa = ipa.replace('ˈ', '').replace('ˌ', '')
        parts, how = split_ipa(ipa, len(syls))
        if parts is None:
            for t in todo:
                t.update(ipa='', ipa_status='pending', ipa_note=f'{ipa}: {how}')
            pending.append(f'{tag} {word!r} -> {ipa}: {how}; give "{word}": "with.dots" in --dict')
            continue
        for t, p in zip(syls, parts):
            if t in todo:
                set_syl(t, p, src if how == 'ok' else src + '+split', status if how == 'ok' else 'draft', lang)
        if status == 'draft' or how == 'split':
            drafts.append(f'{tag} {word!r} -> {".".join(parts)} ({src}, {how})')
    if (a.lang or '').startswith('en'):
        # sung English: "the" before a vowel sound is [ðɪ] (one rule, applied to dict/vocable values only)
        flat = [S(r) for refs in words for r in refs]
        for t, nxt in zip(flat, flat[1:]):
            if norm(t['text']) == 'the' and not t.get('hy') and t.get('ipa_status') != 'locked' and t.get('ipa') \
                    and (nxt.get('ipa') or '').lstrip('ˈˌ')[:1] in VOWELS:
                t['ipa'] = 'ðɪ'; t['ipa_src'] = (t.get('ipa_src') or '') + '+the-before-vowel'
    import respell as RS
    for refs in words:
        for r in refs:
            t = S(r)
            lang_ = t.get('ipa_lang') or a.lang or ''
            if t.get('ipa') and t.get('ipa_status') not in ('pending', 'conflict'):
                if a.pron == 'respell' and lang_.startswith('en'):
                    # English lyrics ARE English spelling: a respelling would only repeat them
                    t['pron'], t['pron_system'] = '', 'none (English lyrics)'
                    continue
                t['pron'] = t['ipa'] if a.pron == 'ipa' else RS.respell(t['ipa'], lang_)
                t['pron_system'] = a.pron
            else:
                t.pop('pron', None); t.pop('pron_system', None)
    lyr['_meta'] = dict(romanization=a.romanization or None, tones=a.tones, lang=a.lang, pron=a.pron,
                        printed_roman_kept=bool(a.romanization), pending=len(pending), drafts=len(drafts))
    write_json_atomic(wpath(job, a.out), lyr, indent=1)
    print('->', wpath(job, a.out))
    for f in drafts[:40]:
        print('  draft (check):', f)
    for f in pending[:60]:
        print('  PENDING:', f)
    if pending:
        print(f'{len(pending)} pending syllables: not finished')
        sys.exit(EXIT_BLOCKED)


if __name__ == '__main__':
    main()
