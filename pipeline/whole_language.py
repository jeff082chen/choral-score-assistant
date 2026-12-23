#!/usr/bin/env python3
"""A PDF of several pieces: the language of the words is asked once for all of them, and handed down to each.

usage: whole_language.py OUT_DIR [--said "piece 1 is Latin, the rest Chinese"] [--lang eng] [--model M] [--host H]
       whole_language.py OUT_DIR --ask [--lang eng]
needs: OUT_DIR/_scan/work/pieces.json (segment.py); --ask: the readings of the pieces (run.py ran each)
writes: OUT_DIR/answers.json ("languages": {"3-6": "拉丁文"}, by the pages of a piece; the user's words under "said"),
        whole.json in the folder of every piece (language.above); with --ask OUT_DIR/questions.md and OUT_DIR/questions/
exit: 0; with --ask 3 where the question is open

A piece is named by its number in pieces.md or by pages that hold all of it; written out it is taken as it stands:
    language piece 1: Latin      language p3-6: Latin      language rest: Chinese      language all: Chinese
Anything else is read by the local model. Nothing is guessed: a language no pack reads, a piece that is not there, pages
that hold only part of a piece, and two languages for one piece in one answer are said back and change nothing.
A piece nothing was said for asks for itself once an answer has come for others; what a piece's own answers.json says
stands over what is said here."""
import argparse, json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from jsonio import dump_atomic  # noqa: E402
import bars as BAR  # noqa: E402
import language, questions  # noqa: E402

SCHEMA = dict(type='object', required=['languages', 'unclear'], properties=dict(
    languages=dict(type='array', items=dict(type='object', required=['where', 'first', 'last', 'language'], properties=dict(
        where=dict(type='string', enum=['all', 'rest', 'piece', 'pages']), first=dict(type='integer'), last=dict(type='integer'),
        language=dict(type='string')))),
    unclear=dict(type='array', items=dict(type='string'))))
PROMPT = '''A PDF holds several pieces of choral music. The user was asked in which language the words of each are.
The pieces:
{pieces}

The user's answer:
"{said}"

Return JSON:
- "languages": one entry for each statement of the answer about a language, and none for what the answer does not say:
  "where": "piece" (one piece, or several in a row, by number: "the first" is 1), "pages" (pages of the PDF), "rest"
  (only if the answer says so: the rest, the others, 其餘, 其他), or "all" (a language with no place named, or for everything).
  A title of the list above names that piece.
  "first", "last": the numbers of the pieces or pages (the same number twice for one); 0 for "rest" and "all".
  "language": the language in the user's own words, not translated.
- "unclear": every part of the answer that is not about a language, or whose place is none of these (a refrain, a voice,
  a bar, a line of the page), in the user's words.'''
WRITTEN = re.compile(r'\blanguage\s+(?:(?P<kind>piece|p)\.?\s*(?P<a>\d+)(?:\s*-\s*(?P<b>\d+))?|(?P<word>all|rest))\s*:\s*(?P<lang>[^;,\n，；]+)', re.I)


def written_out(said):
    """the statements written out -> (entries as the model gives them, the answer without them)"""
    out = []
    for m in WRITTEN.finditer(said):
        a = int(m.group('a') or 0)
        where = m.group('word').lower() if m.group('word') else 'piece' if m.group('kind').lower() == 'piece' else 'pages'
        out.append(dict(where=where, first=a, last=int(m.group('b') or a), language=m.group('lang').strip()))
    return out, WRITTEN.sub(' ', said)


def key(pc):
    return f'{pc["first"]}-{pc["last"]}'


def said_place(e):
    n = f'{e["first"]}' if e['first'] == e['last'] else f'{e["first"]}-{e["last"]}'
    return e['where'] if e['where'] in ('all', 'rest') else f'{"piece" if e["where"] == "piece" else "page"}{"s" if "-" in n else ""} {n}'


def place(entries, pieces, kept):
    """the statements of one answer laid over what was said before -> ({pages of the piece: the user's words},
    [what could not be taken])"""
    out, bad = dict(kept), []
    named = {}          # piece -> the statements about it by number or page; one it cannot take still names it
    for e in entries:
        if e['where'] in ('all', 'rest'):
            continue
        a, b = sorted((e['first'], e['last']))
        if e['where'] == 'piece':
            hit = [pc for pc in pieces if a <= pc['index'] <= b]
            gone = [n for n in range(a, b + 1) if n not in {pc['index'] for pc in pieces}]
            if gone:
                bad.append(f'{said_place(e)}: {e["language"]}: there is no piece {", ".join(map(str, gone))} (there are {len(pieces)})')
        else:
            hit = [pc for pc in pieces if pc['first'] <= b and a <= pc['last']]
            if not hit:
                bad.append(f'{said_place(e)}: {e["language"]}: no piece is on these pages')
        for pc in hit:
            part = e['where'] == 'pages' and not (a <= pc['first'] and pc['last'] <= b)
            named.setdefault(key(pc), []).append(None if part else e['language'])
            if part:
                bad.append(f'{said_place(e)}: {e["language"]}: these pages hold only part of piece {pc["index"]} (pages {key(pc)}), '
                           'and a language for part of a piece cannot be taken yet')
    wide = dict(all=[], rest=[])
    for e in entries:
        if e['where'] in wide:
            if language.words_of(e['language']) and not language.pack_of(e['language']):
                bad.append(f'{e["where"]}: {e["language"]}: not a single language the program can read')
            wide[e['where']].append(e['language'])
    for pc in pieces:
        k = key(pc)
        words = named.get(k) or wide['all'] or ([] if k in kept else wide['rest'])
        words = [w for w in words if w]
        by_name = k in named
        what = {language.pack_of(w) if language.words_of(w) else 'nothing' for w in words}
        if None in what:
            if by_name:         # said for all or the rest: listed once above
                bad.append(f'piece {pc["index"]}: {" / ".join(words)}: not a single language the program can read')
        elif len(what) > 1:
            bad.append(f'piece {pc["index"]}: two languages were said for it: ' + ' and '.join(f'"{w}"' for w in dict.fromkeys(words)))
        elif what == {'nothing'}:           # "auto": as if nothing had been said
            out.pop(k, None)
        elif what:
            out[k] = words[-1]
    return out, bad


def hand_down(out, pieces, said):
    """whole.json into the folder of every piece: what was said for it, and whether the question stands here"""
    for pc in pieces:
        folder = os.path.join(out, pc['slug'])
        os.makedirs(folder, exist_ok=True)
        dump_atomic(dict(piece=pc['index'], lyrics_language=said.get(key(pc)), asked=not any(key(p) in said for p in pieces)),
                    os.path.join(folder, language.WHOLE), ensure_ascii=False, indent=1)


def open_pieces(out, pieces, lang):
    """the pieces with sung words whose language nobody has said, while the question stands here (once an answer has come
    for some, the others ask for themselves) -> [(piece, its folder of work, its first system with words)]"""
    res = []
    for pc in pieces:
        folder = os.path.join(out, pc['slug']); work = os.path.join(folder, 'work')
        if not language.of(folder, lang)['asked'] or not os.path.exists(os.path.join(work, 'voices.json')):
            continue
        systems = BAR.rules(work)['systems']
        at = questions.first_words(systems, json.load(open(os.path.join(work, 'voices.json')))['systems'])
        if at:
            res.append((pc, work, systems[at[0]]))
    return res


def not_applied(out):
    """what could not be taken of the last answer for the whole PDF"""
    path = os.path.join(out, 'answers.json')
    return (json.load(open(path)) if os.path.exists(path) else {}).get('not_applied') or []


def ask(out, pieces, lang):
    """OUT_DIR/questions.md, where the language of some piece is open -> whether it is"""
    path = os.path.join(out, 'questions.md')
    left = open_pieces(out, pieces, lang)
    if not left:
        if os.path.exists(path):
            os.remove(path)
        return False
    os.makedirs(os.path.join(out, 'questions'), exist_ok=True)
    L = ['# One question for all the pieces', '',
         'Which language is the topmost line of words under the voices? The words are read as English until you say.', '',
         f'It can be: {language.SUPPORTED}. Characters with a romanisation under them: the language of the characters. Two languages one under '
         'the other: that of the upper line. Some words of another language in between (Ah, Woo): the main one.', '',
         'Answer for all of them (--answer "the lyrics are Hakka") or say which piece is in which (--answer "piece 1 is Latin, the rest '
         'Chinese"; the numbers are those of pieces.md, pages of the PDF will do as well), with the same command. Written out, it is taken '
         'as it stands, without the local model: `language piece 1: Latin; language rest: Chinese`. A piece you say nothing about asks '
         'for itself. Everything else about a piece is answered to that piece (its own questions.md).', '']
    bad = not_applied(out)
    L += (['Of your last answer this could not be taken:', ''] + [f'- {b}' for b in bad] + ['']) if bad else []
    for pc, work, s in left:
        img = f'questions/piece-{pc["index"]:02d}.png'
        questions.picture(work, s, os.path.join(out, img))
        L += [f'## Piece {pc["index"]}: {pc["title"] or "(no title read)"}, pages {key(pc)}', '', f'![]({img})', '']
    open(path, 'w').write('\n'.join(L) + '\n')
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out'); ap.add_argument('--said'); ap.add_argument('--ask', action='store_true'); ap.add_argument('--lang')
    ap.add_argument('--model', default='qwen3.8:27b-q4_K_M'); ap.add_argument('--host', default='http://localhost:11434')
    ap.add_argument('--timeout', type=int, default=600)
    a = ap.parse_args()
    pieces = json.load(open(os.path.join(a.out, '_scan', 'work', 'pieces.json')))['pieces']
    if a.ask:
        if ask(a.out, pieces, a.lang):
            print(f'Waiting for you: in which language are the words? {os.path.join(a.out, "questions.md")} (with pictures); --answer "..."')
            sys.exit(3)
        return
    path = os.path.join(a.out, 'answers.json')
    ans = json.load(open(path)) if os.path.exists(path) else {}
    if a.said:
        entries, rest = written_out(a.said); unclear = []
        if re.search(r'\w', rest):
            import guide
            got = guide.ask(a.host, a.model, PROMPT.replace('{pieces}', '\n'.join(
                f'- piece {pc["index"]}: pages {key(pc)}, {pc["title"] or "no title read"}' for pc in pieces)).replace('{said}', rest.strip()),
                a.timeout, SCHEMA, None, 2000)
            entries += got['languages']; unclear = got['unclear']
        ans['languages'], bad = place(entries, pieces, ans.get('languages') or {})
        ans.setdefault('said', []).append(a.said)
        ans['not_applied'] = bad
        dump_atomic(ans, path, ensure_ascii=False, indent=1)
        print('Understood from your answer:')
        for pc in pieces:
            print(f'  piece {pc["index"]} (pages {key(pc)}): {ans["languages"].get(key(pc)) or "not said"}')
        for b in bad:
            print(f'  NOT APPLIED: {b}')
        for u in unclear:
            print(f'  NOT understood here: {u} (what is not about a language is answered to the piece: run.py with its --pages and folder)')
    hand_down(a.out, pieces, ans.get('languages') or {})


if __name__ == '__main__':
    main()
