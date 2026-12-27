"""One system of a page that is two (rules: cut-answered), as the user says it: "page 7 system 2 is two systems, the first has 4 staves".

A line or a brace at the left that runs from one system into the next makes the image show them as one, with all the staves of both under each
other. It is kept in answers.json by the staff the lower system begins with, as the image detector found it (staves.json, counted from 0 down the page), which
stays the same when the systems are found otherwise:

  "cuts": ["p7.st4"]

fuse.py cuts there after everything else that puts staves together (cut). The bars and systems behind it are counted anew, and voices.py names the
staves from the start, so names on other pages can change too: the run shows which did (kept.py). To take it back the two are said to be
one ("page 7 systems 2+3 are one system", answer.joined_systems)."""
import collections, re
import places

CUT = r'p(\d+)\.st(\d+)'
_SAID = [re.compile(r'(?i)(?<![A-Za-z0-9])p(?:age|\.)?\s*(?P<page>\d+)\s*[,，]?\s*s(?:ystem|\.)?\s*(?P<nth>\d+)\s+(?:is|are)\s+two\s+systems\s*[,，;；:]?\s*(?:and\s+)?the\s+(?:first|upper|top)(?:\s+one)?\s+has\s+(?P<n>\d+)\s+sta(?:ves|ff)(?![A-Za-z])'),
         re.compile(r'第\s*(?P<page>\d+)\s*頁\s*第?\s*(?P<nth>\d+)\s*(?:個)?系統\s*(?:其實)?\s*是\s*兩\s*個系統\s*[,，;；]?\s*(?:上面(?:的|那個|那一個)?|第一個)\s*有\s*(?P<n>\d+)\s*行(?:譜)?')]


def take(said, systems, out, tops):
    """-> ([understood], [what could not be placed], the answer without them). tops: questions.image_tops"""
    told, bad = [], []

    def one(m):
        what = ' '.join(m.group(0).split()); page, nth, n = (int(m[k]) for k in ('page', 'nth', 'n')); here = [s for s in systems if s['page'] == page]
        if not 1 <= nth <= len(here):
            bad.append(f'{what}: page {page} has {len(here)} systems as read here'); return ' '
        s = here[nth - 1]; sts = s['staves']
        if not 1 <= n < len(sts):
            bad.append(f'{what}: that system has {places.staves(len(sts))}, so the first can have ' + (f'1 to {len(sts) - 1}' if len(sts) > 1 else 'none of them and leave one to the other')); return ' '
        if sts[n]['top'] not in tops.get(page, []):
            bad.append(f'{what}: staff {n + 1} was not found in the picture by itself, so the place cannot be kept'); return ' '
        out['cuts'] = sorted({*(out.get('cuts') or []), f'p{page}.st{tops[page].index(sts[n]["top"])}'}); gone = places.of_page_gone(out, page)
        told.append(f'page {page}: system {nth} is two systems, the first with {places.staves(n)} and the second with {len(sts) - n}. The systems of the page and the bars after it are counted anew'
                    + ('. NOTE: this is between the two staves of a piano as it was read, please check it on the page' if all((x.get('kind') or x.get('role')) == 'keyboard' for x in sts[n - 1:n + 1]) else '')
                    + (f'; {gone} earlier answers about places on this page are taken back, say them again if they still hold' if gone else ''))
        return ' '
    for pat in _SAID:
        said = pat.sub(one, said)
    return told, bad, said


def of_page(answers, page):
    """answers.json "cuts" -> [(the answer, the staff the lower system begins with)] of this page"""
    said = [(x, *map(int, re.fullmatch(CUT, x).groups())) for x in (answers or {}).get('cuts') or []]
    return [(x, k) for x, p, k in said if p == page]


def cut(groups, first, count, told, staves, pictured):
    """the systems of a page (as fuse.hand_joined gives them: lists of indices into staves, the place of the first group of each, how many
    it holds) with those cut that the user said are two. -> (systems, first, count, the staff each of the lower ones begins with), or a text: why an answer cannot be done"""
    begins = {}
    for x, k in told:
        at = next((j for j, st in enumerate(staves) if k < len(pictured) and st is pictured[k]), None)
        if at is None:
            return f'answers.json "cuts" {x!r}: the page has {len(pictured)} staves (counted from 0), not {k}'
        begins[at] = k
    out = []
    for g, f, c in zip(groups, first, count):
        run = []
        for j in g:
            if j in begins and run:
                out.append((run, f, c)); run = []
            run.append(j)
        out.append((run, f, c))
    was = {g[0] for g in groups}
    return *(list(x) for x in zip(*out)), {g[0] for g, _, _ in out} - was


def usual(systems):
    """the number of staves most systems have; 0 where two numbers are as common"""
    top = collections.Counter(len(s['staves']) for s in systems).most_common(2)
    return top[0][0] if top and (len(top) == 1 or top[0][1] > top[1][1]) else 0


def many(s, n):
    """whether this system has so many staves that it may be two (n: usual)"""
    return bool(n) and len(s['staves']) >= 2 * n


CROWDED = 'it may be two systems or more read as one'


def how(page, nth):
    return f'"page {page} system {nth} is two systems, the first has N staves", with N the number of staves of the upper one'


def names_changed(was, now, pages):
    """the systems on other pages whose staves got other names than they had when the reading was last shown (kept.reading): ['page 9 system 4']"""
    a, b = was['systems'], now['systems']; page = lambda k: int(k.split()[1])
    return [k for k in b if page(k) not in pages and k in a and a[k][1] != b[k][1]]


def reported(systems):
    """the lines of report.md about them"""
    return [f'- page {s["page"]} system {n} was cut off the one above it. "page {s["page"]} systems {n - 1}+{n} are one system" takes it back.'
            for s, n in zip(systems, down(systems)) if s.get('cut_by_hand')]


def down(systems):
    """the number of every system on its page, from 1"""
    seen, out = {}, []
    for s in systems:
        seen[s['page']] = seen.get(s['page'], 0) + 1; out.append(seen[s['page']])
    return out
