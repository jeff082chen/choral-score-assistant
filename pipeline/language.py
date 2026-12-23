"""The language the words under the voices are read in, and who said so. The user is asked it once per score
(questions.py, kind "language"; the answer is the setting lyrics_language, in the user's words). A PDF of several
pieces is asked it once for all of them (whole_language.py), and a piece's own answer stands over that. --lang on the
command line says it too; without any of these it is English, and out/report.md says that nobody said it.

Only the words under the voices (fuse.py, lyrics.py) follow the answer. Voice names, tempo marks and the names of
percussion staves are read in --lang: a score with Chinese words often names its voices in English, and what another
language does to them has not been measured."""
import json, os, re

DEFAULT = 'eng'
WHOLE = 'whole.json'              # in the folder of a piece: what was said for it when the whole PDF was run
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


def words_of(said):
    """the user's words for a language, None where they said nothing (or "auto")"""
    said = str(said or '').strip()
    return said if said and said.lower() not in NOT_SAID else None


def chosen(answers, given=None, above=None):
    """answers.json, --lang (None: not on the command line) and what holds for the whole PDF (above()) -> {pack,
    by: answer | whole | command line | default, said: the user's words in the piece's own answer, None where there are
    none, given, whole: their words for the whole PDF, asked: the question stands with the whole PDF}. The piece's own
    answer stands over that for the whole PDF, and that over the command line."""
    said = words_of(((answers or {}).get('settings') or {}).get('lyrics_language'))
    whole = words_of((above or {}).get('lyrics_language'))
    p, w = pack_of(said), pack_of(whole)
    by = 'answer' if p else 'whole' if w else 'command line' if given else 'default'
    return dict(pack=p or w or given or DEFAULT, by=by, said=said, given=given, whole=whole,
                asked=by == 'default' and not said and bool((above or {}).get('asked')))


def above(folder):
    """what run.py handed down to the piece in this folder when it ran the whole PDF (whole_language.py): {} for a
    piece of its own"""
    p = os.path.join(folder, WHOLE)
    return json.load(open(p)) if os.path.exists(p) else {}


def of(folder, given=None):
    """chosen() for the piece in this folder (the one with job.json)"""
    p = os.path.join(folder, 'answers.json')
    return chosen(json.load(open(p)) if os.path.exists(p) else {}, given, above(folder))


def stated(folder):
    """the language in the user's words, for the lyric guide and the romanisation: '' where they said none"""
    c = of(folder)
    return c['said'] or c['whole'] or ''


def told(c):
    """what chosen() found, in words, for questions.md and report.md"""
    name = f'{PACKS[c["pack"]][0]} ({c["pack"]})' if c['pack'] in PACKS else c['pack']
    only = (f'; --lang {c["given"]} on the command line is used for voice names, tempo marks and percussion staff names only'
            if c['given'] and c['given'] != c['pack'] else '')
    if c['by'] == 'answer':
        return f'{name}, from your answer "{c["said"]}"{only}'
    unread = f'; your answer "{c["said"]}" names no single language the program can read' if c['said'] else ''
    if c['by'] == 'whole':
        return f'{name}, from your answer for the whole PDF "{c["whole"]}"{only}{unread}'
    if c['by'] == 'command line':
        return f'{name}, from --lang on the command line{unread}'
    return (f'{name}, the default: nobody has said which language it is{unread}'
            + ('; it is asked once for all the pieces of the PDF, in questions.md beside pieces.md' if c['asked'] else ''))
