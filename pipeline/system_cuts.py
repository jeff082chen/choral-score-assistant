"""One system of a page that is two (rules: cut-answered), as the user says it: "page 7 system 2 is two systems, the first has 4 staves".

A line or a brace at the left that runs from one system into the next makes the image show them as one, with all the staves of both under each
other. It is kept in answers.json by the staff the lower system begins with, as the image detector found it (staves.json, counted from 0 down the page), which
stays the same when the systems are found otherwise:

  "cuts": ["p7.st4"]

fuse.py cuts there after everything else that puts staves together (cut). The bars and systems behind it are counted anew, and voices.py names the
staves from the start, so names on other pages can change too: the run shows which did, and what they were (kept.py). To take it back the two are said to be
one ("page 7 systems 2+3 are one system", answer.joined_systems)."""
import collections, re
import places

CUT = r'p(\d+)\.st(\d+)'
_SAID = [re.compile(r'(?i)(?<![A-Za-z0-9])p(?:age|\.)?\s*(?P<page>\d+)\s*[,，]?\s*s(?:ystem|\.)?\s*(?P<nth>\d+)\s+(?:is|are)\s+two\s+systems\s*[,，;；:]?\s*(?:and\s+)?the\s+(?:first|upper|top)(?:\s+one)?\s+has\s+(?P<n>\d+)\s+sta(?:ves|ff)(?![A-Za-z])'),
         re.compile(r'第\s*(?P<page>\d+)\s*頁\s*第?\s*(?P<nth>\d+)\s*(?:個)?系統\s*(?:其實)?\s*是\s*兩\s*個系統\s*[,，;；]?\s*(?:上面(?:的|那個|那一個)?|第一個)\s*有\s*(?P<n>\d+)\s*行(?:譜)?')]


def take(said, fused, out, tops):
    """-> ([understood], [what could not be placed], the answer without them). tops: questions.image_tops"""
    told, bad = [], []; systems = fused['systems']

    def one(m):
        what = ' '.join(m.group(0).split()); page, nth, n = (int(m[k]) for k in ('page', 'nth', 'n')); here = [s for s in systems if s['page'] == page]
        if not 1 <= nth <= len(here):
            bad.append(f'{what}: page {page} has {len(here)} systems as read here'); return ' '
        s = here[nth - 1]; sts = s['staves']
        if not 1 <= n < len(sts):
            bad.append(f'{what}: that system has {places.staves(len(sts))}, so the first can have ' + (f'1 to {len(sts) - 1}' if len(sts) > 1 else 'none of them and leave one to the other')); return ' '
        if sts[n]['top'] not in tops.get(page, []):
            bad.append(f'{what}: staff {n + 1} was not found in the picture by itself, so the place cannot be kept'); return ' '
        places.fits_no_more(out, page, fused); out['cuts'] = sorted({*(out.get('cuts') or []), f'p{page}.st{tops[page].index(sts[n]["top"])}'}); gone = places.of_page_gone(out, page)
        told.append(f'page {page}: system {nth} is two systems, the first with {places.staves(n)} and the second with {len(sts) - n}. The systems of the page and the bars after it are counted anew. {NAMES_LATER}'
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
    it holds) with those cut that the user said are two. -> (systems, first, count, the staff each of the lower ones begins with). told: only staves the page
    has (fuse.laid_together)"""
    begins = {}
    for x, k in told:
        begins[next(j for j, st in enumerate(staves) if st is pictured[k])] = k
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


NAMES_LATER = 'The names of the staves are worked out anew and may change, on other pages too: the run lists after this which did'


def counted_anew(answers, was):
    """the pages whose systems the user put together or apart since the reading was last shown (was: what kept.py noted then)"""
    return {int(re.match(r'p(\d+)', x).group(1)) for kind in ('cuts', 'joins') for x in set(answers.get(kind) or []) ^ set(was.get(kind) or [])}


def names_changed(was, now, pages):
    """the systems on other pages whose staves got other names than they had when the reading was last shown (kept.reading), those with the same
    change in one line: ['page 2 systems 1-3; page 4 system 1: staff 3: Bar+B -> B']"""
    a, b = was['systems'], now['systems']; alike = {}
    for k in b:
        page, nth = map(int, re.findall(r'\d+', k))
        if page not in pages and k in a and a[k][1] != b[k][1]:
            alike.setdefault(from_to(a[k][1], b[k][1]), {}).setdefault(page, []).append(nth)
    return [f'{"; ".join(on_page(p, ns) for p, ns in at.items())}: {what}' for what, at in alike.items()]


def on_page(page, ns):
    """'page 2 systems 1-3, 5'. ns: numbers, going up"""
    runs = []
    for n in ns:
        if runs and runs[-1][-1] == n - 1:
            runs[-1].append(n)
        else:
            runs.append([n])
    return f'page {page} system{"s" if len(ns) > 1 else ""} ' + ', '.join(f'{r[0]}-{r[-1]}' if len(r) > 1 else str(r[0]) for r in runs)


def from_to(old, new):
    """the staves of one system that are called otherwise, from the top. old, new: as kept.reading notes who is on them"""
    a, b = [called(x) for x in old], [called(x) for x in new]
    if len(a) != len(b):
        return f'from the top: {", ".join(a)} -> {", ".join(b)}'
    return '; '.join(f'staff {k}: ' + (f'{x} -> {y}' if x != y else f'{x}, but the names change at another place in the system') for k, (x, y, o, n) in enumerate(zip(a, b, old, new), 1) if o != n)


def called(who):
    """a staff as kept.reading notes it ([role, the voices, the changes inside the system]), as an answer would name it"""
    import questions
    name = lambda role, *voices: questions.now_named(dict(role=role, voices=voices)); more = who[-1] if isinstance(who[-1], list) else []
    here = name(*(x for x in who if not isinstance(x, list))); other = [x for x in dict.fromkeys(name(*c[2:]) for c in more) if x != here]
    return here + (f' (in some bars {", ".join(other)})' if other else '')


def told_of_names(was, now, pages):
    """what the user is told of the names after these pages were counted anew"""
    if not pages:
        return []
    others, gone, come = names_changed(was, now, pages), [x for x in was['voices'] if x not in now['voices']], [x for x in now['voices'] if x not in was['voices']]
    out = [f'After your answer about the systems of page {", ".join(map(str, sorted(pages)))} the staves of these systems on other pages got other names too (before -> now); please look at them above:', *(f'- {x}' for x in others)] if others else []
    out += [f'No longer a voice of the piece, so it has no files any more: {", ".join(gone)}'] if gone else []
    out += [f'New as a voice of the piece: {", ".join(come)}'] if come else []
    return out + [''] if out else []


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
