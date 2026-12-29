"""One system of a page that is two (rules: cut-answered), as the user says it: "page 7 system 2 is two systems, the first has 4 staves".

A line or a brace at the left that runs from one system into the next makes the image show them as one, with all the staves of both under each
other. It is kept in answers.json by the staff the lower system begins with, as the image detector found it (staves.json, counted from 0 down the page), which
stays the same when the systems are found otherwise:

  "cuts": ["p7.st4"]

fuse.py cuts there after everything else that puts staves together (cut). The bars and systems behind it are counted anew, and voices.py names the
staves from the start, so names on other pages can change too: the run shows which did, and what they were, and which files come and go (kept.py). To take it back the two are said to be
one ("page 7 systems 2+3 are one system", answer.joined_systems)."""
import collections, re
import bar_counts, places

CUT = r'p(\d+)\.st(\d+)'
_SAID = [re.compile(r'(?i)(?<![A-Za-z0-9])p(?:age|\.)?\s*(?P<page>\d+)\s*[,，]?\s*s(?:ystem|\.)?\s*(?P<nth>\d+)\s+(?:is|are)\s+two\s+systems\s*[,，;；:]?\s*(?:and\s+)?the\s+(?:first|upper|top)(?:\s+one)?\s+has\s+(?P<n>\d+)\s+sta(?:ves|ff)(?![A-Za-z])'),
         re.compile(r'第\s*(?P<page>\d+)\s*頁\s*第?\s*(?P<nth>\d+)\s*(?:個)?系統\s*(?:其實)?\s*是\s*兩\s*個系統\s*[,，;；]?\s*(?:上面(?:的|那個|那一個)?|第一個)\s*有\s*(?P<n>\d+)\s*行(?:譜)?')]


def take(said, fused, out, tops, anew=None):
    """-> ([understood], [what could not be placed], the answer without them). tops: questions.image_tops; anew: as in answer.joined_systems"""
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
        places.fits_no_more(out, page, fused); out['cuts'] = sorted({*(out.get('cuts') or []), f'p{page}.st{tops[page].index(sts[n]["top"])}'}); gone = places.of_page_gone(out, page); from_here(anew, page, nth)
        told.append(f'page {page}: system {nth} is two systems, the first with {places.staves(n)} and the second with {len(sts) - n}. {NAMES_LATER}'
                    + ('. NOTE: this is between the two staves of a piano as it was read, please check it on the page' if all((x.get('kind') or x.get('role')) == 'keyboard' for x in sts[n - 1:n + 1]) else '')
                    + (f'; {gone} earlier answers about places on this page are taken back, say them again if they still hold' if gone else ''))
        return ' '
    for pat in _SAID:
        said = pat.sub(one, said)
    return told, bad, said


def from_here(anew, page, nth):
    if anew is not None:
        anew[page] = min(nth, anew.get(page, nth))


_TO = r'\s*(?:-|–|to|到|至)\s*'
_NO_BAR = r'(?!\d|\.\d|\s*(?:bars?|measures?|beats?|x|times|個?小節|拍|次|個)(?![A-Za-z]))'          # "after bar 20, 16 bars of rest" names one bar
_NAMED = [re.compile(r'(?i)(?<![A-Za-z])(?:bars?|measures?|mm?\.|repeat)\s*(?P<bars>\d+(?:' + _TO + r'(?:bar\s*)?\d+)?(?:\s*(?:,\s*and\b|,|，|、|\band\b|&|和)\s*\d+' + _NO_BAR + '(?:' + _TO + r'\d+)?)*)'),
          re.compile(r'第\s*(?P<bars>\d+(?:' + _TO + r'\d+)?(?:\s*(?:,|，|、|和|與|跟)\s*(?:第\s*)?\d+(?:' + _TO + r'\d+)?)*)\s*小節')]
_SYSTEM = [re.compile(r'(?i)(?<![A-Za-z0-9])p(?:age)?\.?\s*(\d+)[\s,，]*s(?:ystem)?\.?\s*(\d+)'), re.compile(r'第?\s*(\d+)\s*頁[\s,，的]*第?\s*(\d+)\s*個?系統')]
# kept by the bars at their ends, whatever is between: the rest name each bar for itself
_BY_ENDS = re.compile(r'(?i)(?<![A-Za-z])(?:repeat|ending|leave\s+out|sings?\b.*\b(?:time|only))(?![A-Za-z])|[奏唱]|結尾|略過|跳過')
_SENTENCES = re.compile(r'(?<=[\n;；。])|(?<=\.)(?<!\bp\.)(?<!\bs\.)(?<!\bm\.)(?<!\bmm\.)(?=\s)')


def not_now(said, anew):
    """what the reply says of a sentence that is not laid down because systems are put together or apart in the same answer"""
    where = ' and '.join(f'page {p} from system {n} on' for p, n in sorted(anew.items()))
    return (f'"{said}" is NOT used this time and changes nothing: this answer also puts systems together or apart, so the systems of {where} are counted anew, and the bars from there on too. '
            'Look at the new numbers of the bars after the next run, and say it again with them')


def by_the_old(anew):
    """by which numbers the answer was read and the reply speaks, where systems are put together or apart"""
    import playing_order
    pages = sorted(anew); return [f'the systems of page{"s" * (len(pages) > 1)} {" and ".join(map(str, pages))} and the bars from there on are counted anew after this. {playing_order.BY_THE_OLD}. The numbers of bars in this reply are the old ones'] if anew else []


def later(said, systems, anew):
    """The sentences of an answer about a bar or a system that is another one with the same answer: of the pages where it puts systems together or
    cuts one, from there down (anew: {page: the first of them, from 1}). They speak of the systems as they were shown, and the bars there are counted
    anew, so nothing is laid down for them, and the reply says so where it would say what they do. A sentence that names such a bar beside others is
    left out whole. -> ([what the reply says], the answer without them)"""
    if not anew:
        return [], said
    import playing_order
    nth, other, seen = {}, set(), {}
    for s, row in zip(systems, playing_order.numbers(systems)):
        n = seen[s['page']] = seen.get(s['page'], 0) + 1
        if n >= anew.get(s['page'], n + 1):
            other.update(row); nth[s['page'], n] = row
    told, out = [], []
    for x in _SENTENCES.split(said):
        named = set(); ends = _BY_ENDS.search(x); by_no = playing_order.by_number(x, systems)[0]
        for m in (m for p in _NAMED for m in p.finditer(by_no)):
            for a, b in re.findall(r'(\d+)(?:' + _TO + r'(?:bar\s*)?(\d+))?', m['bars']):
                a, b = int(a), int(b or a); named |= {a, b} if ends else set(range(a, b + 1))
        pages = {p for (p, n), row in nth.items() if named & set(row)} | {int(p) for r in _SYSTEM for p, n in r.findall(x) if (int(p), int(n)) in nth}
        if not pages:
            out.append(x); continue
        told.append(not_now(' '.join(x.split()).rstrip(';；。'), {p: anew[p] for p in pages})); out.append('\n')
    return told, ''.join(out)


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
    change in one line: ['page 2 systems 1-3; page 4 system 1: staff 3: Bar+B -> B']. Not of a page whose systems are others now (counted_otherwise)"""
    a, b = was['systems'], now['systems']; alike = {}; pages = {*pages, *counted_otherwise(was, now)}
    for k in b:
        page, nth = map(int, re.findall(r'\d+', k))
        if page not in pages and a[k][1] != b[k][1]:
            alike.setdefault(from_to(a[k][1], b[k][1]), {}).setdefault(page, []).append(nth)
    return [f'{"; ".join(on_page(p, ns) for p, ns in at.items())}: {what}' for what, at in alike.items()]


def by_page(reading):
    """{page: [the staves of each of its systems, from the top]}, of what kept.reading notes"""
    out = {}
    for k, (_, staves) in reading['systems'].items():
        out.setdefault(int(re.findall(r'\d+', k)[0]), []).append(staves)
    return out


def counted_otherwise(was, now):
    """the pages that have other systems now than when the reading was last shown: another number of them, or of staves in one"""
    a, b = by_page(was), by_page(now); many = lambda x: [len(s) for s in x or ()]
    return {p for p in {*a, *b} if many(a.get(p)) != many(b.get(p))}


def names_here(was, now, pages):
    """the staves of these pages that are called otherwise, one line for a system as it is now. The systems are not the same, so a staff is known
    by its place down the page; where the page has more staves now, or fewer, all are listed as they were and as they are"""
    a, b = by_page(was), by_page(now); out = []; wide = lambda x: '; '.join(f'system {n}: ' + ', '.join(map(called, s)) for n, s in enumerate(x, 1)) or 'no systems'
    for page in sorted(pages):
        old = [(n, k, who) for n, s in enumerate(a.get(page, ()), 1) for k, who in enumerate(s, 1)]; new = b.get(page, [])
        if len(old) != sum(map(len, new)):
            out.append(f'page {page}: {wide(a.get(page, []))} -> {wide(new)}'); continue
        before = iter(old)
        for n, s in enumerate(new, 1):
            said = []
            for k, who in enumerate(s, 1):
                m, j, o = next(before)
                if o != who:
                    x, y = called(o), called(who); at = '' if (m, j) == (n, k) else f' (staff {j} of system {m} before)'
                    said.append(f'staff {k}{at}: ' + (f'{x} -> {y}' if x != y else f'{x}, but the names change at another place in the system'))
            out += [f'page {page} system {n}: ' + '; '.join(said)] if said else []
    return out


def files_changed(was, now):
    """what the user is told of the files, by export.files_to_come then and now: the voices that divide otherwise, and the files of no voice"""
    a, b = was.get('files'), now.get('files')
    if not a or not b:
        return ['Which other files change is not known: ' + ('they could not be worked out from the reading as it is now' if not b else 'they could not be worked out from the reading before this one' if 'files' in was else
                                                            'the reading before this one was kept by an earlier version of the program') + '.']
    out = []; short = lambda v, xs: ', '.join(x[len(v) + 1:] for x in xs)
    for v, xs in b['lines'].items():
        old = a['lines'].get(v, [])
        if xs != old:
            out.append(f'- {v}: ' + (f'divided into {short(v, xs)} now' + (f', and into {short(v, old)} before' if old else '') if xs else f'no longer divided into {short(v, old)}'))
    out = ['These voices divide otherwise now; each line has files of its own:', *out] if out else []
    rest = lambda x: [*x['percussion'], *['all_with_percussion'] * bool(x['percussion']), *x['beside'], *['all_with_accompaniment'] * bool(x['beside']), *x['groups']]
    each = lambda x, y: ', and one of every voice with the percussion (its name with _with_percussion)' if x['percussion'] and not y['percussion'] else ''
    gone, come = ([f for f in rest(x) if f not in rest(y)] for x, y in ((a, b), (b, a)))
    out += [f'Files that are not made any more: {", ".join(gone)}{each(a, b)}'] if gone else []
    return out + ([f'Files that are made now and were not before: {", ".join(come)}{each(b, a)}'] if come else [])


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
    return '; '.join(f'staff {k}: ' + (f'{x} -> {y}' if x != y else f'{x}, but the names change at another place in the system') for k, (x, y, o, n) in enumerate(zip(a, b, old, new), 1) if o != n)


def called(who):
    """a staff as kept.reading notes it ([role, the voices, a list for each change inside the system]), as an answer would name it"""
    import questions
    name = lambda role, *voices: questions.now_named(dict(role=role, voices=voices)); more = [x for x in who if isinstance(x, list)]
    here = name(*(x for x in who if not isinstance(x, list))); other = [x for x in dict.fromkeys(name(*c[2:]) for c in more) if x != here]
    return here + (f' (in some bars {", ".join(other)})' if other else '')


UNEVEN = 'The staves of one system all have the same bars. So either these are not one system, or the bar lines of one of them were read wrong: please look at the page.'


def uneven(a, b, x, y):
    """for the reply to an answer that puts systems a and b of a page together: x and y are the numbers of bars they have as read. '' where they are the same"""
    return '' if x == y else f' As read here, system {a} has {bar_counts.bars(x)} and system {b} has {bar_counts.bars(y)}. {UNEVEN}'


def apart(s):
    """what is said of a system the user put together from systems that were read with different numbers of bars (fuse.read_apart), or ''"""
    if not s.get('read_apart'):
        return ''
    parts, at, anew = [], 0, []
    for x in s['read_apart']:
        k = list(range(at + 1, at + x['staves'] + 1)); at += x['staves']; one = len(k) == 1
        parts.append((f'staff {k[0]}' if one else f'staves {k[0]}-{k[-1]}') + (f' with {bar_counts.bars(x["bars"])}' if x['bars'] else ' with no bars'))
        anew += k if x['bars'] != s['ncol'] else []
    named = lambda ks: ('staff ' if len(ks) == 1 else 'staves ') + ', '.join(map(str, ks)); none = [k for k in anew if s['staves'][k - 1].get('fits_no_bars')]; put = [k for k in anew if k not in none]
    return (f'read as systems with different numbers of bars ({"; ".join(parts)}), put together as one of {bar_counts.bars(s["ncol"])}.'
            + (f' The notes of {named(put)} are put into these bars anew.' if put else '')
            + (f' No notes of {named(none)} are there: they were read in other bars only.' if none else '') + f' {UNEVEN}')


def told_of_apart(systems, pages):
    """what the user is told of the systems on these pages after an answer put them together"""
    out = [f'- page {s["page"]} system {s["system"] + 1}: {apart(s)}' for s in systems if s['page'] in pages and s.get('read_apart')]
    return ['Your answer puts together systems that do not have the same number of bars:', *out, ''] if out else []


def told_of_names(was, now, pages):
    """what the user is told after these pages were counted anew: the names, the voices and the files that are others now"""
    if not pages:
        return []
    here = names_here(was, now, {*pages, *counted_otherwise(was, now)}); answered = 'After your answer about the systems of page ' + ', '.join(map(str, sorted(pages)))
    others, gone, come = names_changed(was, now, pages), [x for x in was['voices'] if x not in now['voices']], [x for x in now['voices'] if x not in was['voices']]
    out = [f'{answered} these staves are called otherwise (before -> now):', *(f'- {x}' for x in here)] if here else []
    out += [f'{answered} the staves of these systems on other pages got other names too (before -> now); please look at them above:', *(f'- {x}' for x in others)] if others else []
    out += [f'No longer a voice of the piece, so it has no files any more: {", ".join(gone)}'] if gone else []
    out += [f'New as a voice of the piece: {", ".join(come)}'] if come else []
    out += files_changed(was, now)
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
