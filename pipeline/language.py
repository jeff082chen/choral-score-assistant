"""The language the words under the voices are read in, and who said so. The user is asked it once per score
(questions.py, kind "language"; the answer is the setting lyrics_language, in the user's words); --lang on the command
line says it too; without either it is English, and out/report.md says that nobody said it.

Only the words under the voices (fuse.py, lyrics.py) follow the answer. Voice names, tempo marks and the names of
percussion staves are read in --lang: a score with Chinese words often names its voices in English, and what another
language does to them has not been measured."""
import re

DEFAULT = 'eng'
NOT_SAID = ('auto', 'default')      # what sets the setting back (questions.py SETTINGS): as if nothing had been said
# what the user may call a language -> the tesseract pack that reads it. The packs are those of dev/tessdata.json.
# (the short names of one character are not taken out of "語言" or "文字": 今日語言, 無法文字說明)
PACKS = {
    'eng': ('English', r'\benglish\b|英[文語语]'),
    'chi_tra': ('Chinese, Taiwanese or Hakka in traditional characters',
                r'\bchinese\b|\bmandarin\b|\bcantonese\b|\btaiwanese\b|\bhokkien\b|\bhakka\b|min.?nan|中文|(?<![英美韓韩德法])[國国][語语]|華語|漢[字語]|粵語|廣東話|[台臺][文語语](?![言字])|閩南|客家|客語'),
    'chi_sim': ('Chinese in simplified characters', r'\bsimplified\b|[簡简][體体]'),
    'jpn': ('Japanese', r'\bjapanese\b|日[文語语](?![言字])|日本'),
    'kor': ('Korean', r'\bkorean\b|[韓韩][文語语](?![言字])|[韓韩][國国]'),
    'vie': ('Vietnamese', r'\bvietnamese\b|越南|越[文語语](?![言字])'),
    'lat': ('Latin', r'\blatin\b|拉丁'),
    'deu': ('German', r'\bgerman\b|德[文語语](?![言字])|德[國国]'),
    'fra': ('French', r'\bfrench\b|法[文語语](?![言字])|法[國国]'),
    'ita': ('Italian', r'\bitalian\b|[義义意]大利|[義义][文語语](?![言字])'),
    'spa': ('Spanish', r'\bspanish\b|西班牙|西[文語语](?![言字])'),
    'por': ('Portuguese', r'\bportuguese\b|葡萄牙|葡[文語语](?![言字])'),
    'nld': ('Dutch', r'\bdutch\b|荷[蘭兰]'),
    'fin': ('Finnish', r'\bfinnish\b|芬[蘭兰]'),
    'est': ('Estonian', r'\bestonian\b|[愛爱]沙尼[亞亚]'),
}
# a language of another script written in Latin letters: no pack reads it, and the language alone would name the wrong one
ROMANISED = re.compile(r'romani[sz]|\bromaji\b|\bpinyin\b|tâi-?lô|\btai-?lo\b|拼音|[羅罗][馬马]|[台臺][羅罗]|白話字', re.I)
SUPPORTED = ', '.join(name for name, _ in PACKS.values())


def pack_of(said):
    """the pack for a language in the user's words, or its own code (chi_tra) -> None where none or several are named:
    nothing is guessed"""
    t = (said or '').strip()
    if t in PACKS:
        return t
    if ROMANISED.search(t):
        return None
    hits = {p for p, (_, names) in PACKS.items() if re.search(names, t, re.I)}
    if 'chi_sim' in hits:                       # "Chinese, simplified": the kind of Chinese
        hits.discard('chi_tra')
    return hits.pop() if len(hits) == 1 else None


def chosen(answers, given=None):
    """answers.json and --lang (None: not on the command line) -> {pack, by: answer | command line | default, said: the
    user's words, None where there are none, given}. The answer stands over the command line."""
    said = ((answers or {}).get('settings') or {}).get('lyrics_language') or None
    if said and said.strip().lower() in NOT_SAID + ('',):
        said = None
    p = pack_of(said)
    by = 'answer' if p else 'command line' if given else 'default'
    return dict(pack=p or given or DEFAULT, by=by, said=said, given=given)


def told(c):
    """what chosen() found, in words, for questions.md and report.md"""
    name = f'{PACKS[c["pack"]][0]} ({c["pack"]})' if c['pack'] in PACKS else c['pack']
    if c['by'] == 'answer':
        return (f'{name}, from your answer "{c["said"]}"'
                + (f'; --lang {c["given"]} on the command line is used for voice names, tempo marks and percussion staff names only'
                   if c['given'] and c['given'] != c['pack'] else ''))
    unread = f'; your answer "{c["said"]}" names no single language the program can read' if c['said'] else ''
    if c['by'] == 'command line':
        return f'{name}, from --lang on the command line{unread}'
    return f'{name}, the default: nobody has said which language it is{unread}'
