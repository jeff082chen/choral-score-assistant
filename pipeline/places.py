"""Where the user's answers belong, and whether that place is still what it was.

An answer about a system, a staff or a bar is kept by its place: "p8.s1" is the second system of page 8. When the pages are
read otherwise (another version, other options, two systems put together) the same name can be another system, or none. So
fuse.py writes down the systems it found (work/systems.json), kept.py those the user was shown and those each answer was
given for (work/kept.json), and every step takes only the answers whose place is still the same: every staff of the system
lies over the staff it lay over then, more than over any other of the page. What is left out is told: the run stops for it
once, and the report says it first."""
import json, os, re
import playing_order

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


def shape(s, read=''):
    """what is written down of a system: how many bars, where its staves are on the page, how they were read (voices.assign), and
    its number on the page as the user counts (numbered)"""
    return dict(bars=s['ncol'], staves=[[st['top'], st['bottom']] for st in s['staves']], read=read, number=None)


def numbered(shapes, systems):
    """the systems of the piece get their number on their page, from 1; those left out of the piece keep None"""
    seen = {}
    for s in systems:
        seen[s['page']] = shapes[slot(s)]['number'] = seen.get(s['page'], 0) + 1
    return shapes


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
    """the staff of the page that lies most over what was staff k of a system then (at: its shape) -> (slot, staff), or None"""
    top, bottom = at['staves'][k]
    over = [(min(bottom, b) - max(top, t), s, i) for s, g in now.items() if s.startswith(page + '.') for i, (t, b) in enumerate(g['staves'])]
    most = max(over, default=(0,))
    return most[1:] if most[0] > 0 else None


def staves(n):
    return f'{n} staff' if n == 1 else f'{n} staves'


def of_page_gone(out, page):
    """what was said before about a place on this page counted its systems as they were: it is taken out. -> how many answers"""
    gone = [(kind, k) for kind in ('systems', *BY_BAR) for k in (out.get(kind) or {}) if k.startswith(f'p{page}.s')]
    for kind, k in gone:
        del out[kind][k]
    for kind, given in (out.get('order') or {}).items():       # the playing order: an entry that names a bar of this page
        left = [x for x in given if not any(str(v).startswith(f'p{page}.s') for v in x.values())]
        gone += [(kind, x) for x in given if x not in left]
        out['order'][kind] = left
    return len(gone)


def misfit(value, places, now, at):
    """why an answer has no place in the systems as they are now, in words; None where it has.
    at: {slot: shape} of the systems it was given for; {} where that is not known: then only what is certain without it counts"""
    for p in places:
        s = system_of(p); page = s.split('.')[0]; g = now.get(s)
        here = f'Page {page[1:]} has ' + (', '.join(f'system {x["number"]} ({staves(len(x["staves"]))}: {x["read"]})' for k, x in now.items() if x['number'] and k.startswith(page + '.')) or 'no systems') + ' now'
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
        if type(value) is int and p == s and g['bars'] != value:           # "counts"
            import bar_counts
            return f'{bar_counts.none_has(value, g.get("count_read"))}. It has {bar_counts.bars(g["bars"])}'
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


def in_force(answers, work, now=None):
    """-> (the answers that have a place in the systems as they are now, {name: what the user is told} of the others)"""
    now = found(work) if now is None else now
    if now is None:
        return answers, {}
    p = os.path.join(work, KEPT)
    was = (json.load(open(p)) if os.path.exists(p) else {})
    out = {}
    for name, (value, places) in entries(answers).items():
        at = given_for(was, name, value, places); why = misfit(value, places, now, at)
        if why:
            out[name] = told(name, value, places, why, at)
    return without(answers, out), out


def given_for(was, name, value, places):
    """the systems an answer was given for, {slot: shape}: as kept with it; for one written since, as they were shown last"""
    old = (was.get('places') or {}).get(name)
    shown = old['at'] if old and old['said'] == value else was.get('shown') or {}
    return {s: shown[s] for s in dict.fromkeys(map(system_of, places)) if s in shown}


def with_these(answers, held, names):
    """answers with those of the answers held that are named, but where answers has one for the same place"""
    for kind in ('systems', *BY_BAR):
        for k, v in (held.get(kind) or {}).items():
            if f'{kind} {k}' in names and k not in (answers.get(kind) or {}):
                answers.setdefault(kind, {})[k] = v
    for kind, xs in (held.get('order') or {}).items():
        old = [x for x in xs or [] if f'{kind} {json.dumps(x, sort_keys=True)}' in names]
        if old:
            here = answers.setdefault('order', {}).setdefault(kind, [])
            here += [x for x in old if x not in here]
    return answers


def given_again(work, names):
    """answers the user gave anew, also in the same words: they are for the systems shown last, not for those of the first time"""
    from jsonio import dump_atomic
    p = os.path.join(work, KEPT)
    was = json.load(open(p)) if os.path.exists(p) else {}
    if set(names) & set(was.get('places') or {}):
        dump_atomic(dict(was, places={k: v for k, v in was['places'].items() if k not in names}), p, ensure_ascii=False, indent=1)
