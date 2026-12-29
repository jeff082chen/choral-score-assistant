"""How many bars a system has, as the user says it: "page 3 system 2 has 5 bars" (rules: count-answered).

The engines count the bars of some systems differently, and the count taken is wrong on some pages. The user says what the page shows; it is kept by
the place of the system in answers.json:

  "counts": {"p3.s1": 5}

fuse.py then takes the system from a reading with as many bars: one of Audiveris (it may have read the page twice), else homr's, else homr's and
Audiveris's notes between the lines counted in the image, and then the report says so. Where nothing has them the system stays as it was, and the
run stops once to say so (places.misfit).

Another count in one system must change no other. A page that was read twice by Audiveris is taken from one of the two readings by how
well its bars agree, and a system cut otherwise would change that choice for the whole page. So the choice is made without the answer, and the
systems the user spoke of are then put in (put_in): where both readings of Audiveris have that many bars, from the one its page was taken from."""
import re
import bars as BAR
import breves, decisions, places, playing_order

MOST = 40
_ASK = r'p(?:age|\.)?\s*(?P<page>\d+)\s*[,，]?\s*s(?:ystem|\.)?\s*(?P<nth>\d+)\s+has\s+'
_ZH = r'第\s*(?P<page>\d+)\s*頁\s*第?\s*(?P<nth>\d+)\s*(?:個)?系統\s*'
_SAID = [re.compile(r'(?i)(?<![A-Za-z0-9])' + _ASK + r'(?P<n>\d+)\s+(?:bars?|measures?)(?![A-Za-z])(?!\s+of\b)'), re.compile(_ZH + r'有\s*(?P<n>\d+)\s*(?:個)?小節(?!\s*[休的])')]
_BACK = [re.compile(r'(?i)(?<![A-Za-z0-9])' + _ASK + r'as\s+many\s+bars\s+as\s+read(?![A-Za-z])'), re.compile(_ZH + r'的?小節數\s*照讀到的')]


def bars(n):
    return f'{n} bar{"s" * (n != 1)}'


def take(said):
    """-> ([(what was written, page, which system of the page, how many bars; None: as read)], the answer without them). They are laid down last
    (lay_down): all else in the answer goes by the bars as they are counted now"""
    found = []

    def one(m):
        found.append((' '.join(m.group(0).split()), int(m['page']), int(m['nth']), int(m['n']) if 'n' in m.groupdict() else None)); return ' '
    for pat in _SAID + _BACK:
        said = pat.sub(one, said)
    return found, said


def by_bar(out, slot, systems):
    """the answers that name bars of this system by their place, in words"""
    at = playing_order.slots(systems); told = []
    for name, (value, where) in places.entries(out).items():
        here = [p for p in where if re.match(re.escape(slot) + r'\.b\d', p)]
        if here:
            ns = sorted({at.index(p) + 1 for p in (re.sub('@.*', '', p) for p in here) if p in at})
            kind = name.partition(' ')[0]; told.append(('who sings from a bar on' if kind == 'systems' else places.WHAT[kind]) + (f' (bar{"s" * (len(ns) > 1)} {", ".join(map(str, ns))})' if ns else ''))
    for about, text in places.ranges(out).items():          # those kept by number
        if any(p and re.match(re.escape(slot) + r'\.b\d', p) for p in places.bars_at(text, at)):
            told.append(f'{about}, bars {text}')
    return told


def lay_down(found, systems, out):
    """-> ([understood], [what could not be placed])"""
    told, bad, of = [], [], {}
    for _, page, nth, n in found:
        of.setdefault((page, nth), set()).add(n)
    for what, page, nth, n in dict.fromkeys(found):
        here = [s for s in systems if s['page'] == page]; old = out.get('counts') or {}
        if not 1 <= nth <= len(here):
            bad.append(f'{what}: page {page} has {len(here)} systems as read here'); continue
        s = here[nth - 1]; slot = places.slot(s); name = f'page {page} system {nth}'
        if len(of[page, nth]) > 1:
            bad.append(f'{what}: this answer gives that system two numbers of bars, and neither is used'); continue
        if n is None and slot not in old:
            bad.append(f'{what}: no number was given for it before, so there is nothing to take back'); continue
        if n is not None and not 1 <= n <= MOST:
            bad.append(f'{what}: a system can be given 1 to {MOST} bars'); continue
        first = by_bar(out, slot, systems) if n != s['ncol'] else []
        if first:
            bad.append(f'{what}: answers of yours name bars of that system by number, and with another number of bars they would mean others: {"; ".join(first)}. '
                       'Take these back first, then say how many bars it has, then give them again by the new numbers'); continue
        if n is None:
            told.append(f'{name}: as many bars as read' + ('. Where that is another number, the bars after it are counted anew' if old.pop(slot) == s['ncol'] else ', as it has now: the number you gave was not used')); continue
        if n != s['ncol'] and old.get(slot) == n:
            told.append(f'{name}: {UNUSED}you gave {bars(n)} before, and no reading that can be taken has that many there. It stays at {bars(s["ncol"])}'); continue
        out.setdefault('counts', {})[slot] = n
        told.append(f'{name}: {bars(n)}, as it has now' if n == s['ncol'] else f'{name}: you say it has {bars(n)}')          # whether a reading has that many only the fusion shows (came_to)
    if 'counts' in out and not out['counts']:
        del out['counts']
    return told, bad


def changed(before, after, systems):
    """what an answer changes, for the reply (was_is.py)"""
    a, b = (x.get('counts') or {} for x in (before, after)); seen = {}; out = []; word = lambda v: 'as read' if v is None else str(v)
    for s in systems:
        seen[s['page']] = nth = seen.get(s['page'], 0) + 1; k = places.slot(s)
        if a.get(k) != b.get(k):
            out.append(f'page {s["page"]} system {nth}, number of bars: {word(a.get(k))} -> {word(b.get(k))}')
    return out


FROM = {'audiveris': 'It is divided into bars as Audiveris read it now', 'homr': 'It is divided into bars as homr read it now',
        'image:barlines': 'Neither reading program had that many, so it is divided at the bar lines counted in the picture now'}


def anew(s):
    """whose bars a system has that was read otherwise before the user gave the number of its bars, and what to do about it, in words; '' for another"""
    return f' {FROM[s["count_from"]]}, and the notes of every bar of this system were taken anew: please listen to it once with the page before you.' if s.get('count_anew') else ''


UNUSED = 'NOT USED, '


def came_to(before, systems, given, new):
    """for the reply, what came of the numbers of bars this answer gives (new: the places of the systems; given: every number given, by place). before, systems:
    those of the piece before the answer and with it"""
    seen, out, had, renumbered = {}, [], {places.slot(s): s['ncol'] for s in before}, False
    for s in systems:
        seen[s['page']] = nth = seen.get(s['page'], 0) + 1; k = places.slot(s)
        if k not in new:
            continue
        n, now, was = given[k], s['ncol'], had[k]; name = f'page {s["page"]} system {nth}'; more = now - was; renumbered |= bool(more)
        after = '' if s is systems[-1] else f'. Every bar after it is counted {abs(more)} {"higher" if more > 0 else "lower"} from now on' if more else ', and the bars after it keep their numbers'
        if n != now:
            out.append(f'{name}: {UNUSED}{none_has(n, s.get("count_read"))}. ' + (f'It has {bars(now)} again, as read; before this answer it had {was}' if more else f'It stays at {bars(now)}') + after)
        elif more or anew(s):
            out.append((f'{name}:' + (f' it has {bars(now)} now and had {was}{after}.' if more else '') + anew(s)).rstrip('.'))
    return out + (['all of this answer was read by the numbers of the bars as they were; the next one goes by the new list in questions.md'] if renumbered else [])


NONE_HAS = 'no reading that can be taken has '


def none_has(n, read):
    """why a number of bars is not used, in the same words in the reply, where the run stops for it, and in the report. read: count_read of the system, or None"""
    return f'{NONE_HAS}{bars(n)} there{counted(read or {})}'


def counted(read):
    """how many bars each reading has, in words. read: fuse.bars_counted"""
    word = lambda k: ' or '.join(map(str, read.get(k) or [])) or 'none'
    return f' (Audiveris has {word("audiveris")}, homr {word("homr")}, the bar lines counted in the picture {word("image:barlines")})' if read else ''


def not_used(changes, told):
    """the lines of what an answer changes (changed), with a word on those numbers that came to nothing. told: came_to"""
    void = {x.partition(':')[0] for x in told if f': {UNUSED}' in x}
    return [c + ' (not used, see above)' if c.partition(', number of bars: ')[0] in void else c for c in changes]


def doubted(ns, check):
    """which bars of this system are in the list of lengths to check. ns: the numbers of its bars; check: the entries of that list"""
    at = sorted({x['bar'] for x in check} & set(ns))
    return '' if not at else f' The length of bar{"s" * (len(at) > 1)} {breves.listed(at)} is not sure (see "Bar lengths to check"): if it is wrong on the page, say how long it is, as "bar {at[0]} is 3 beats long".'


def reported(counts, systems, check=()):
    """the lines of report.md about them. check: the bars whose length is in doubt (export_report.json)"""
    seen, out = {}, []; no = playing_order.numbers(systems)
    for s_, s in enumerate(systems):
        seen[s['page']] = nth = seen.get(s['page'], 0) + 1; n = counts.get(places.slot(s))
        if n is not None:
            out.append(f'- page {s["page"]} system {nth}: ' + (f'{bars(n)}.{anew(s)}{doubted(no[s_], check)} "page {s["page"]} system {nth} has as many bars as read" takes it back.' if n == s['ncol'] else
                       f'you said {bars(n)}, and {none_has(n, s.get("count_read"))}. It has {bars(s["ncol"])}.'))
    return out


COUNTED = re.compile(r'(?:^|; )bar count: ')


def how(systems):
    """{place of a system: how to answer}, for the line of the report that says the readings count its bars differently (COUNTED)"""
    seen, out = {}, {}
    for s in systems:
        seen[s['page']] = nth = seen.get(s['page'], 0) + 1
        out[places.slot(s)] = f'. Where the page shows another number of bars, say it: "page {s["page"]} system {nth} has N bars"'
    return out


def wanted(answers, work, now):
    """the numbers of bars the user gave for systems that are still those they were given for, by the places these have now"""
    out = {}
    for k, n in (answers.get('counts') or {}).items():
        out.update(places.in_force(dict(counts={k: n}), work, {s: dict(g, bars=n) for s, g in now.items()})[0].get('counts') or {})
    return out


def of_page(counts, page):
    """-> {which system of the page, from 0: how many bars}"""
    return {int(k.split('.s')[1]): n for k, n in (counts or {}).items() if k.startswith(f'p{page}.s')}


WHOSE = ('audiveris', 'homr', 'image:barlines')          # the first that has the number of bars the user gave


def put_in(systems, counts, steps):
    """the systems the user gave the number of bars of, in the place of those of the fusion (systems, changed). steps: for every Audiveris
    reading, in the order they were merged, ({page: whether merge took it whole, 'main' or 'alt', or None: bar by bar}, the systems as fused with
    the user's numbers, how two of one system become one: a function of both, bar by bar as in that merge). A system whose number of
    bars is Audiveris's own goes before one with homr's, and that before one cut at the lines of the image (count_from); among those alike it is
    taken as merge took the page. One that is not as it was read without the answer is marked (count_anew), for the reply and the report, and one no reading has that many
    bars of says how many they have (count_read). -> the places done"""
    done = []; read = lambda s: [[BAR.adopted(b) for b in st['bars']] for st in s['staves']]; tops = lambda s: [st['top'] for st in s['staves']]
    for i, s in enumerate(systems):
        slot = places.slot(s); have = None
        of = [(taken.get(s['page']), next((x for x in fused if places.slot(x) == slot and x['ncol'] == counts[slot] and tops(x) == tops(s)), None), merged) for taken, fused, merged in steps] if slot in counts else []
        best = min((WHOSE.index(x['count_from']) for _, x, _ in of if x), default=None)
        for whole, new, merged in of:
            new = new if new and WHOSE.index(new['count_from']) == best else None
            have = new or have if whole == 'alt' else have or new if whole == 'main' or not new or not have else merged(have, new)
        if have:
            if have['ncol'] != s['ncol']:
                decisions.note(have, 'count-answered', 'ncol', s['ncol'], have['ncol'], ('answers',))
            if read(have) != read(s):
                have['count_anew'] = True
            systems[i] = have; done.append(slot)
        elif slot in counts:
            here = [x['count_read'] for _, fused, _ in steps for x in fused if places.slot(x) == slot and tops(x) == tops(s) and x.get('count_read')]
            if here:
                s['count_read'] = {k: sorted({n for x in here for n in x[k]}) for k in WHOSE}
    return done
