"""Where the user's answers belong, and whether that place is still what it was.

An answer about a system, a staff or a bar is kept by its place: "p8.s1" is the second system of page 8. When the pages are
read otherwise (another version, other options, two systems put together) the same name can be another system, or none. So
fuse.py writes down the systems it found (work/systems.json), kept.py those the user was shown and those each answer was
given for (work/kept.json), and every step takes only the answers whose place is still the same. What is left out is told: the
run stops for it once, and the report says it first.

One rule holds for every answer, by whatever it is kept (follow): each bar it is about, those between its first and its last too, is looked for among
the bars as they are now, and the answer goes with them, under the names and numbers they have now. A bar is the one it was where every staff of its system
and both its bar lines stand on the page where they stood then, at most as far away as rules.py says (answer-same-bar). What an answer about a whole system says (who is on its staves, an
octave, how many bars it has) is about its staves alone. Where a bar is not found, or one stands between them now that was not there, the user is asked to
look again, and is given no number.

Where something stands is kept as a place on the page of the PDF, in points (frame): the page may be made into a picture of another size, or straightened or
not, and it is the same place. The picture it was read from is written down with it. Another PDF is another page: nothing on it is the same.

A record of an older version has no bar lines. For such an answer what was compared then is compared (misfit), and the user is told so where it stops."""
import json, os, re
import playing_order, rules

FILE = 'systems.json'
KEPT = 'kept.json'
BY_BAR = ('swaps', 'notes', 'rests', 'octaves', 'lengths', 'counts', 'fermatas')          # octaves, counts: by system
WHAT = dict(swaps='lines that cross', notes='notes written by hand', rests='bars of rest', octaves='the octave of a staff', lengths='how long a bar is', counts='how many bars a system has', fermatas='the fermatas of a bar', times='how often bars are played', jumps='a jump', endings='a first ending', only='bars sung only some of the times', left_out='bars left out')


class Told(str):
    """a line of the reply about a staff, with the place and the name it was made from: what is worked out from it later is taken from these
    and never from the words. staff: (system, staff, name); bars: [(system, staff, first bar, last bar, name, the moment
    of the first bar it begins at)], all counted from 0"""
    def __new__(cls, text, **place):
        line = super().__new__(cls, text); vars(line).update(place); return line


_ABOUT = re.compile(r'(?:^|" -> )(?:page \d+ system \d+ staff \d+(?: bars? \d+(?:-\d+)?(?: from note \d+)?)?|from bar \d+(?: note [^>]*)? to the end of its system \([^)]*\)) -> ')


def with_places(told):
    """these lines of a reply, each of which has the place it is about where its words are those of a line about a staff: a Told that was joined, cut or
    formatted is a bare text again, and would pass for a line about nothing"""
    for x in told:
        if _ABOUT.search(x) and not (getattr(x, 'staff', None) or getattr(x, 'bars', None)):
            raise AssertionError(f'a line of the reply lost the place it was made from: {x}')
    return told


def slot(s):
    return f'p{s["page"]}.s{s["system"]}'


def system_of(place):
    return re.match(r'p\d+\.s\d+', place).group(0)


def said(name, shapes=None):
    """'p8.s1.b3' -> 'page 8 system 2 bar 4': places are counted from 0 inside, from 1 for the user. The systems of a page are
    counted as the questions list them (shapes: {slot: shape}), without those left out of the piece; one of these is named as its
    question names it"""
    m = re.match(r'p(\d+)\.s(\d+)(?:\.b(\d+))?', name); g = (shapes or {}).get(system_of(name))
    n = g['number'] if g else int(m.group(2)) + 1
    return (f'page {m.group(1)} system {n}' if n else f'the system left out of page {m.group(1)} ({system_of(name)})') + (f' bar {int(m.group(3)) + 1}' if m.group(3) else '')


def shape(s, read='', frame=None):
    """what is written down of a system: how many bars, where its staves are on the page, how they were read (voices.assign), and
    its number on the page as the user counts (numbered). frame: where they and the bar lines are on the page of the PDF (frames)"""
    out = dict(bars=s['ncol'], staves=[[st['top'], st['bottom']] for st in s['staves']], read=read, number=None)
    at = frame(s) if frame and s.get('extents') else None
    return dict(out, on_page=at) if at else out


def frames(work):
    """-> a function of a system: where its staves and its bars are on the page of the PDF, in points, with the picture they were read from. staves.py measures on the
    straightened page where it made one (work/rect), which moves things up and down only: a staff is taken where it is in the middle of the page"""
    import common
    p = os.path.join(work, 'page_info.json'); info = json.load(open(p)) if os.path.exists(p) else {}; seen = {}

    def frame(s):
        page = s['page']; g = info.get(str(page))
        if not g or not g.get('dpi'):
            return None
        job = dict(work=work); path = common.page_image_path(job, page)
        if page not in seen:
            seen[page] = dict(picture=os.path.relpath(path, work), sha=common.file_hash(path) if os.path.exists(path) else None, pdf=g.get('pdf_sha'), rotate=g.get('rotate', 0))
        k = 72 / g['dpi']; x = lambda v: round(v * k, 2)
        y = lambda v: round(float(common.rect_to_orig(job, page, g['img_w'] / 2, v)[1]) * k, 2)
        return dict(staves=[[y(st['top']), y(st['bottom'])] for st in s['staves']], bars=[[x(a), x(b)] for a, b in s['extents']],
                    space=round(sorted(st['spacing'] for st in s['staves'])[len(s['staves']) // 2] * k, 3), **seen[page])
    return frame


def numbered(shapes, systems):
    """the systems of the piece get their number on their page, from 1; those left out of the piece keep None. In the order of the pages and down the page,
    whatever readings they were taken from and when: what is written down does not hang on how it was put together"""
    seen = {}
    for s in systems:
        seen[s['page']] = shapes[slot(s)]['number'] = seen.get(s['page'], 0) + 1
    page_system = lambda k: tuple(map(int, re.findall(r'\d+', k)))
    return dict(sorted(shapes.items(), key=lambda x: (page_system(x[0])[0], x[1]['staves'][0][0] if x[1]['staves'] else 0, page_system(x[0]))))


def found(work):
    """the systems of the last fusion, {slot: shape}; None where it wrote none down"""
    p = os.path.join(work, FILE)
    return json.load(open(p)) if os.path.exists(p) else None


def entries(answers):
    """-> {name of an answer: (the answer, the places it names)}, of all that is kept by place"""
    out = {f'systems {k}': (v, [k] + [f'{k}.{x}' for c in v.get('changes') or [] for x in (c['from'], c.get('to')) if x])
           for k, v in (answers.get('systems') or {}).items()}
    out.update({f'{kind} {k}': (v, [k]) for kind in BY_BAR for k, v in (answers.get(kind) or {}).items()})
    for kind, xs in (answers.get('order') or {}).items():
        out.update({f'{kind} {json.dumps(x, sort_keys=True)}': (x, [v for v in x.values() if isinstance(v, str) and re.match(r'p\d+\.s\d+\.b', v)]) for x in xs or []})
    return out


def without(answers, names):
    """the answers but those named"""
    out = dict(answers)
    for kind in ('systems', *BY_BAR):
        if out.get(kind):
            out[kind] = {k: v for k, v in out[kind].items() if f'{kind} {k}' not in names}
    if out.get('order'):
        out['order'] = {kind: [x for x in xs or [] if f'{kind} {json.dumps(x, sort_keys=True)}' not in names] for kind, xs in out['order'].items()}
    return out


def where_now(at, k, now, page):
    """the staff of the page that lies most over what was staff k of a system then (at: its shape) -> (slot, staff), or None. Of two that lie over it alike, the one of a
    system of the piece: a system can be written down a second time, left out of the piece, where the readings of the page counted its systems differently"""
    top, bottom = at['staves'][k]
    over = [(min(bottom, b) - max(top, t), bool(g['number']), s, i) for s, g in now.items() if s.startswith(page + '.') for i, (t, b) in enumerate(g['staves'])]
    most = max(over, default=(0,))
    return most[2:] if most[0] > 0 else None


def staves(n):
    return f'{n} staff' if n == 1 else f'{n} staves'


def counted_anew(answers, earlier, was, pages):
    """what the reply says of the earlier answers about places on pages whose systems the user puts together or cuts: they go with their bars (follow); which
    ones have none any more is known when the page is put together anew, and kept.check names them. One of which it was never noted which systems it was given
    for (was: record) can go with nothing, and the names of the systems are others now: it is taken out here, and named. -> the lines"""
    lines = []
    for page in sorted(pages):
        mine = {k: (v, at) for k, (v, at) in entries(answers).items() if k in earlier and earlier[k][0] == v and any(x.startswith(f'p{page}.s') for x in at)}
        none = [k for k, (v, at) in mine.items() if not {system_of(x) for x in at} <= {*given_for(was, k, v, at)}]; left = without(answers, none); n = len(mine) - len(none)
        answers.update({k: left[k] for k in answers})
        lines += [f'page {page}: the {n} earlier answers about places on this page go with the staves and bars they were given for. Any whose bars are not there after this is listed when the run stops next, and is not used'
                  if n > 1 else f'page {page}: the earlier answer about a place on this page goes with the staves and bars it was given for. If they are not there after this, the run says so when it stops next, and it is not used'] if n else []
        lines += [told(k, *mine[k], 'when this answer was given it was not noted which place on the page it is for, and the systems of this page are counted anew now. It is taken back. If it still holds, say it again after the next run: its place is noted from then on, and this does not happen to it again') for k in none]
    return lines


def in_order(shapes):
    """the systems of the piece in the order they are printed; those left out of it have no number"""
    of = [s for s, g in shapes.items() if g.get('number')] or list(shapes)
    return sorted(of, key=lambda s: tuple(map(int, re.findall(r'\d+', s))))


def between(first, last, shapes):
    """every bar read from the pages, from one to another, by its place; None where one of the two is not there"""
    every = [f'{s}.b{c}' for s in in_order(shapes) for c in range(shapes[s]['bars'])]
    return every[every.index(first):every.index(last) + 1] if first in every and last in every else None


def bare(place):
    """the bar read from the page a place is in, without the moment of it (@1/2) or the bar of rest put in beside it (<1, >1)"""
    return re.split('[@<>]', place)[0]


def runs(name, value, places, at):
    """the bars an answer is about, in runs, each [first, last]; the last of a run to the end of its system is '...'. A list of one place is a bar for itself"""
    if name.startswith('systems '):
        k = name.partition(' ')[2]
        return [[f'{k}.{bare(c["from"])}', f'{k}.{bare(c["to"])}' if c.get('to') else '...'] for c in value.get('changes') or []]
    if isinstance(value, dict) and all(isinstance(value.get(x), str) for x in ('from', 'to')):
        return [[bare(value['from']), bare(value['to'])]]
    return [[bare(p)] for p in places if '.b' in p]


def closed(run, shapes):
    """a run to the end of a system, with its last bar"""
    s = system_of(run[0]); return [run[0], f'{s}.b{shapes[s]["bars"] - 1}'] if run[-1] == '...' and s in shapes else run


def alike(a, b, near):
    return len(a) == len(b) and all(abs(x - y) <= near for p, q in zip(a, b) for x, y in zip(p, q))


def near():
    """how far a staff or a bar line may stand from where it stood, in spaces between staff lines"""
    return rules.value('answer-same-bar', 'near')


def exact(at):
    """whether it is written down of these systems where their bars are, so that a bar can be found again; not in a record of an older version"""
    return bool(at) and rules.on('answer-same-bar') and all('on_page' in g for g in at.values())


def same_page(a, b):
    """whether two places are on one page of one PDF, however it was made into a picture; a picture that is the same is the same page also of another PDF"""
    return a['rotate'] == b['rotate'] and a['pdf'] is not None and a['pdf'] == b['pdf'] or a['sha'] is not None and (a['picture'], a['sha']) == (b['picture'], b['sha'])


def system_now(s, at, now):
    """the system that has every staff where system s had it (at: the systems then) -> its place now, or None. One of the piece goes before one that is left out of it
    (where_now): what was said of the music is not kept for a system that is not played. More than one: it is not known which, so None"""
    g = at[s]['on_page']; page = s.split('.')[0] + '.'
    there = [k for k, x in now.items() if k.startswith(page) and x.get('on_page') and same_page(g, x['on_page']) and alike(g['staves'], x['on_page']['staves'], near() * g['space'])]
    there = [k for k in there if now[k]['number']] or there
    return there[0] if len(there) == 1 else None


def bar_now(place, at, now, rough=False):
    """the bar that is where this one was: in the same system, both its bar lines where they were -> its place now, or None. rough: else the bar of
    that number, where the system has as many bars as then"""
    s = system_of(place); c = int(re.search(r'\.b(\d+)', place)[1]); to = system_now(s, at, now); g = at[s]['on_page']
    if to is None or c >= len(g['bars']):
        return None
    there = now[to]['on_page']['bars']
    return next((f'{to}.b{k}' for k, b in enumerate(there) if alike([g['bars'][c]], [b], near() * g['space'])), f'{to}.b{c}' if rough and len(there) == len(g['bars']) else None)


def row(run, at, now):
    """the bars of a run as they are now -> ({place then: place now}, None), or (None, why not)"""
    first, last = closed(run, at)[0], closed(run, at)[-1]; then = [first] if len(run) == 1 else between(first, last, at)
    if not then:
        return None, f'{said(first, at)} to {said(last, at)} are not bars one after another in the reading it was given for'
    to = {p: bar_now(p, at, now) for p in then}; gone = [p for p, q in to.items() if not q]
    if gone:
        lost = [p for p in gone if not system_now(system_of(p), at, now)]
        return None, (f'the staves of what was {said(system_of(lost[0]), at)} are not where they were' if lost else
                      f'what was {said(gone[0], at)} has no bar with its bar lines at the same places now' + (f', nor have {len(gone) - 1} more of its bars' if len(gone) > 1 else ''))
    ends = closed([to[first], '...'], now) if run[-1] == '...' else [to[first], to[last]]; more = [p for p in (between(*ends, now) or [] if len(run) > 1 else []) if p not in to.values()]
    return (to, None) if not more else (None, f'{said(more[0], now)} stands between its bars now' + (f', and {len(more) - 1} more' if len(more) > 1 else '') + ', and was not there then')


OLD = ' (This answer was kept by an older version of the program, which did not write down where the bars are on the page. So only the staves and the numbers could be compared)'


def misfit(value, places, now, at, name='', rough=False):
    """why an answer has no place in the systems as they are now, in words; None where it has.
    at: {slot: shape} of the systems it was given for; {} where that is not known: then only what is certain without it counts. rough: for a fusion whose
    bars are not the last word (fuse.run): the staves are looked at, and a bar is taken by its number too (bar_now)"""
    if exact(at):
        why = next((f'the staves of what was {said(s, at)} are not where they were' for s in at if s in map(system_of, places) and not system_now(s, at, now)), None) or \
            next((x for x in (row(r, at, now)[1] for r in (() if rough else runs(name, value, places, at))) if x), None) or \
            next((f'{said(p, at)} is not there' for p in places if rough and '.b' in p and not name.startswith('systems ') and not bar_now(bare(p), at, now, True)), None)
        if not why and isinstance(value, dict) and value.get('staves') and len(value['staves']) != len(at[places[0]]['staves']):
            why = f'it was given for {staves(len(value["staves"]))}, and that system has {len(at[places[0]]["staves"])}'
        return f'{why}. {layout(places[0].split(".")[0], now)}' if why else unread(value, places, {s: now[system_now(s, at, now)] for s in at if s in map(system_of, places)})
    why = by_name(value, places, now, at)
    return f'{why}{OLD}' if why and at else why


def layout(page, now):
    return f'Page {page[1:]} has ' + (', '.join(f'system {x["number"]} ({staves(len(x["staves"]))}: {x["read"]})' for k, x in now.items() if x['number'] and k.startswith(page + '.')) or 'no systems') + ' now'


def unread(value, places, now):
    """why the number of bars the user gave a system ("counts") is not used, where no reading has it; now: {the system it was given for: as it is now}"""
    if type(value) is int and '.b' not in places[0] and now[places[0]]['bars'] != value:
        import bar_counts
        return f'{bar_counts.none_has(value, now[places[0]].get("count_read"))}. It has {bar_counts.bars(now[places[0]]["bars"])}'
    return None


def by_name(value, places, now, at):
    """the same for a record without the bar lines, or with none: the name is the same, and as far as it is known the staves lie over those they lay over"""
    for p in places:
        s = system_of(p); page = s.split('.')[0]; g = now.get(s)
        here = layout(page, now)
        if g is None:
            return f'there is no {said(s, at)} now. {here}'
        n = len(value['staves']) if p == s and type(value) is not int and value.get('staves') else None
        if n not in (None, len(g['staves'])) or s in at and len(at[s]['staves']) != len(g['staves']):
            return f'it was given for {staves(n or len(at[s]["staves"]))}, {said(s, now)} has {len(g["staves"])}. {here}'
        if s in at:
            for k in range(len(at[s]['staves'])):
                to = where_now(at[s], k, now, page)
                if to != (s, k):
                    return (f'staff {k + 1} of what was {said(s, at)} is ' + (f'staff {to[1] + 1} of {said(to[0], now)}' if to else 'no staff') + f' now. {here}')
        if p == s and unread(value, [p], now):
            return unread(value, [p], now)
        b = re.search(r'\.b(\d+)', p)
        if b and int(b.group(1)) >= g['bars']:
            return f'there is no {said(p, now)}: that system has {g["bars"]} bars now'
    return None


def no_voice(answers, voices):
    """the answers about voices the reading does not have (order "only"), {name: what the user is told}: they do nothing"""
    out = {}
    for name, (value, places) in entries(answers).items():
        gone = [v for v in value['voices'] if not playing_order.singers(v, voices)] if name.startswith('only ') else []
        if gone:
            out[name] = told(name, value, places, f'there is no voice {", ".join(gone)} now. The voices are {", ".join(voices)}')
    return out


def rows_of(systems, page):
    """the systems of a page as they are read now, each with its staves counted down the page, in words"""
    out, k = [], 0
    for n, s in enumerate((s for s in systems if s['page'] == page), 1):
        m = len(s['staves']); out.append(f'system {n}: ' + (f'staff {k + 1}' if m == 1 else f'staves {k + 1}-{k + m}')); k += m
    return '; '.join(out) or 'no systems'


def not_fitting(fused):
    """the answers about what is one system or two that do not fit the staves found now (fuse.laid_together) -> {name: what the user is told}"""
    out = {}
    for x, tops in (fused.get('answers_not_fitting') or {}).items():
        page = int(re.match(r'p(\d+)', x)[1]); down = [st['top'] for s in fused['systems'] if s['page'] == page for st in s['staves']]
        named = [down.index(t) + 1 for t in tops if t in down]; cut = '-' not in x
        which = 'staves that are not found there now' if not named else f'staff {named[0]}' if len(named) == 1 else f'staves {named[0]}-{named[-1]}'
        out[f'{"cuts" if cut else "joins"} {x}'] = (f'page {page}: that ' + (f'a system begins at {which}' if cut else f'{which} are one system') + f', counted down the page. The program reads there now: {rows_of(fused["systems"], page)}. '
            + f'Say it again by these numbers of the systems, as "page {page} systems A+B are one system" or "page {page} system A is two systems, the first has N staves" with the numbers for the letters; this answer then goes')
    return out


def fits_no_more(out, page, fused):
    """what the user says now of the systems of a page takes the place of such an answer about it"""
    gone = [x for x in fused.get('answers_not_fitting') or {} if x.startswith(f'p{page}.')]
    for kind in ('joins', 'cuts'):
        if out.get(kind):
            out[kind] = [x for x in out[kind] if x not in gone]


def told(name, value, places, why, at=None):
    """an answer without a place, for the user: which, what it says, and why. at: the systems it was given for, for their numbers"""
    kind, _, k = name.partition(' ')
    if kind == 'systems':
        names = ', '.join(x or '(as read)' for x in value.get('staves') or [])
        return f'{said(k, at)}: ' + '; '.join([names] * bool(names) + [f'staff {c["staff"] + 1} from bar {int(re.search(r"[0-9]+", c["from"]).group(0)) + 1} of the system on: {c["voices"]}'
                                                                  for c in value.get('changes') or []]) + f' - {why}'
    more = f' ({", ".join(value["voices"])}: {playing_order.said_times(value["times"])})' if kind == 'only' else ''
    return f'{WHAT[kind]}{more}, {", ".join(said(p, at) for p in places)} - {why}'


def renamed(name, value, at, now, rough=False):
    """an answer that has its place, under the names its systems and bars have now -> (name, value)"""
    if not exact(at):
        return name, value
    system = {s: system_now(s, at, now) for s in at}
    place = lambda p: system[p] if p in system else bar_now(bare(p), at, now, rough) + p[len(bare(p)):]
    kind, _, k = name.partition(' ')
    if kind == 'systems':
        there = lambda c: all(bar_now(f'{k}.{bare(c[x])}', at, now, rough) for x in ('from', 'to') if c.get(x)); value = dict(value, changes=[c for c in value['changes'] if there(c)]) if rough and value.get('changes') else value
        col = lambda x: place(f'{k}.{x}').split('.')[-1]
        return f'{kind} {system[k]}', dict(value, changes=[dict(c, **{x: col(c[x]) for x in ('from', 'to') if c.get(x)}) for c in value['changes']]) if value.get('changes') else value
    if kind in BY_BAR:
        return f'{kind} {place(k)}', value
    value = {x: place(v) if isinstance(v, str) and re.match(r'p\d+\.s\d+\.b', v) else v for x, v in value.items()}
    return f'{kind} {json.dumps(value, sort_keys=True)}', value


def record(work):
    p = os.path.join(work, KEPT)
    return json.load(open(p)) if os.path.exists(p) else {}


def follow(answers, was, now, rough=False):
    """-> (the answers that have a place in the systems as they are now, by the names they have now; {name: what the user is told} of the others).
    was: what kept.py noted last, or {}"""
    good, lost = {}, {}; every = entries(answers)
    for name, (value, places) in every.items():
        at = given_for(was, name, value, places); why = misfit(value, places, now, at, name, rough)
        if why:
            lost[name] = told(name, value, places, why, at)
        else:
            good[name] = renamed(name, value, at, now, rough)
    if all(x == (name, every[name][0]) for name, x in good.items()):
        return without(answers, lost), lost
    out = dict(answers, **{kind: {} for kind in ('systems', *BY_BAR) if answers.get(kind)}, **(dict(order={kind: [] for kind in answers['order']}) if answers.get('order') else {}))
    for name, (new, value) in good.items():
        kind, _, k = new.partition(' ')
        if kind in ('systems', *BY_BAR):
            out[kind][k] = value
        else:
            out['order'][kind].append(value)
    return out, lost


def numbers_follow(answers, was, now):
    """the ranges of bars kept by number (voices, unpitched), by the numbers their bars have now -> (the answers, {what: (the bars as given, as they are now)}
    of those that changed). One that has not all its bars, or that is new, stays as it was given: kept.check has told of it"""
    slots = playing_order.slots(systems_of(now, answers)); changed = {}
    for about, text in ranges(answers).items():
        old = (was.get('ranges') or {}).get(about) or {}
        new = recounted(text, old, now, slots)[0] if old.get('bars') == text and old.get('every') and exact(old['of']) else text
        if new and new != text:
            changed[about] = (text, new)
    if not changed:
        return answers, {}
    out = dict(answers)
    if answers.get('voices'):
        out['voices'] = {v: dict(x, bars=changed[f'voice {v}'][1]) if f'voice {v}' in changed else x for v, x in answers['voices'].items()}
    if answers.get('unpitched'):
        out['unpitched'] = ','.join(v + sep + (changed[f'unpitched {v}'][1] if sep and f'unpitched {v}' in changed else r) for v, sep, r in (x.partition(':') for x in answers['unpitched'].split(',')))
    return out, changed


def systems_of(shapes, answers):
    """the systems written down, as playing_order counts their bars, the bars of rest the user put in with them"""
    page = lambda s: list(map(int, re.findall(r'\d+', s)))
    return playing_order.with_rests(dict(systems=[dict(page=page(s)[0], system=page(s)[1], ncol=shapes[s]['bars']) for s in in_order(shapes)]), answers)['systems']


def ranges(answers):
    """-> {what the answer is about: its bars}, of the answers that name bars by number"""
    out = {f'voice {n}': str(v['bars']) for n, v in (answers.get('voices') or {}).items() if isinstance(v, dict) and v.get('bars')}
    for x in (answers.get('unpitched') or '').split(','):
        v, _, b = x.partition(':')
        if b:
            out[f'unpitched {v}'] = b
    return out


def bars_at(text, slots, ends=False):
    """the bars a range names, every one of them, by their places; None for a number no bar has. ends: only those whose numbers are written"""
    out = []
    for part in re.findall(r'\d+(?:\s*[-–]\s*\d+)?', text):
        n = [int(x) for x in re.findall(r'\d+', part)]; out += n if ends else range(n[0], n[-1] + 1)
    return [slots[n - 1] if 1 <= n <= len(slots) else None for n in out]


def recounted(text, old, now, slots):
    """a range of bars by number, by the numbers its bars have now. old: what kept.py wrote down of it (at: every bar of it, by its place then; of: their systems);
    slots: the bars as they are counted now -> (the range, None), or (None, why not)"""
    n = 0; out = []; at = old['at']; of = old['of']
    for ends in ([int(x) for x in re.findall(r'\d+', part)] for part in re.findall(r'\d+(?:\s*[-–]\s*\d+)?', text)):
        mine = at[n:n + ends[-1] - ends[0] + 1]; n += len(mine)
        if not mine or None in mine:
            return None, 'some of these numbers had no bar when this was written'
        where = [bar_now(bare(p), of, now) and bar_now(bare(p), of, now) + p[len(bare(p)):] for p in mine]; gone = [(k, p) for k, (p, q) in enumerate(zip(mine, where)) if q not in slots]
        if gone:
            k, p = gone[0]; found = bar_now(bare(p), of, now)
            return None, f'what was bar {ends[0] + k} ({said(bare(p), of)}) ' + ('was a bar of rest you had put in, and it is not there now' if found else 'is not found where it was on the page') + (f', nor are {len(gone) - 1} more of them' if len(gone) > 1 else '')
        a, b = slots.index(where[0]), slots.index(where[-1])
        more = [p for p in slots[a:b + 1] if p not in where and p == bare(p)]          # bars of rest between them are ones the user put in
        if more:
            return None, f'{len(more)} bar{"s" * (len(more) != 1)} that {"were" if len(more) != 1 else "was"} not there then stand{"s" * (len(more) == 1)} between them now, the first on {said(bare(more[0]), now)}'
        out.append(f'{a + 1}-{b + 1}' if len(ends) > 1 else str(a + 1))
    rest = iter(out)
    return re.sub(r'\d+(?:\s*[-–]\s*\d+)?', lambda _: next(rest), text), None


def in_force(answers, work, now=None, rough=False):
    """-> (the answers that have a place in the systems as they are now, by the names and numbers they have now, {name: what the user is told} of the others)"""
    here = found(work) if now is None else now
    if here is None:
        return answers, {}
    was = record(work); out, lost = follow(answers, was, here, rough)
    return (numbers_follow(out, was, here)[0] if now is None else out), lost


def counted_now(answers, work):
    """{what: (the bars as the user gave them, as they are counted now)} of the ranges kept by number whose bars have other numbers now"""
    now = found(work); was = record(work)
    return numbers_follow(follow(answers, was, now)[0], was, now)[1] if now else {}


def told_of_numbers(changed):
    """the lines about them, for the run and for report.md"""
    return [f'{about}: your answer said bars {a}. The same bars are counted {b} now, and the answer is used for them' for about, (a, b) in changed.items()]


def given_for(was, name, value, places):
    """the systems an answer was given for, {slot: shape}: as kept with it; for one written since, as they were shown last. Those between the bars it names are with them"""
    old = (was.get('places') or {}).get(name)
    shown = old['at'] if old and old['said'] == value else was.get('shown') or {}
    named = [system_of(p) for p in places]
    for r in runs(name, value, places, shown) if all(s in shown for s in named) else ():
        named += [system_of(p) for p in between(*closed(r, shown), shown) or ()] if len(r) > 1 else []
    return {s: shown[s] for s in dict.fromkeys(named) if s in shown}


def with_these(answers, held, names):
    """answers with those of the answers held that are named, but where answers has one for the same place -> the names of those left out for that"""
    out = []
    for kind in ('systems', *BY_BAR):
        for k, v in (held.get(kind) or {}).items():
            if f'{kind} {k}' in names and k not in (answers.get(kind) or {}):
                answers.setdefault(kind, {})[k] = v
            elif f'{kind} {k}' in names:
                out.append(f'{kind} {k}')
    for kind, xs in (held.get('order') or {}).items():
        old = [x for x in xs or [] if f'{kind} {json.dumps(x, sort_keys=True)}' in names]
        if old:
            here = answers.setdefault('order', {}).setdefault(kind, [])
            here += [x for x in old if x not in here]
    return out


def given_again(work, names):
    """answers the user gave anew, also in the same words: they are for the systems shown last, not for those of the first time"""
    from jsonio import dump_atomic
    p = os.path.join(work, KEPT)
    was = json.load(open(p)) if os.path.exists(p) else {}
    if set(names) & set(was.get('places') or {}):
        dump_atomic(dict(was, places={k: v for k, v in was['places'].items() if k not in names}), p, ensure_ascii=False, indent=1)
