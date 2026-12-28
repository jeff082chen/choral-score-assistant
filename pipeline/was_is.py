"""What an answer changes, place by place: what stood there before, and what stands there now. It is worked out from the answers
before and after and what the pages were read as, by the same functions the later steps go by (questions.apply_answers, role_at), not
from what the answer was understood as: so an entry that says other than the user meant shows here."""
import re
from fractions import Fraction as F
import bar_counts, breves, fermata, leave_out, places, playing_order, questions

ROLES = dict(k='keyboard', i='instrument', s='skip', v='voice')
KINDS = dict(swaps='lines that cross', notes='notes written by hand')


def as_read(v):
    """the staves of a system as the pages were read, before any answer; as they stand now where that is not written down"""
    if not v.get('layout_read'):
        return [dict(role=x['role'], voices=list(x['voices'])) for x in v['staves']]
    return [dict(role=ROLES[x[0]], voices=[n for n in x[2:].split('+') if n]) for x in questions.layout_staves(v['layout_read'])]


def name_of(x):
    return {'keyboard': 'piano', 'skip': 'not music'}.get(x['role'], '+'.join(x['voices']) or x['role'])


def rows_of(systems, voices, answers):
    rows = [as_read(v) for v in voices['systems']]
    questions.apply_answers(rows, systems, {'systems': answers.get('systems') or {}})
    return rows


def spans(a, b, ncol):
    """the parts of one staff where the two differ: [(from, to, was, is)], each moment a (bar of the system, onset); the end stands
    before its moment"""
    start, end = (0, F(0)), (ncol, F(0)); out = []
    at = sorted({start, end} | {(c['col'], F(c.get('onset') or 0)) for x in (a, b) for c in x.get('changes') or []})
    for lo, hi in zip(at, at[1:]):
        was, now = (name_of(questions.role_at(x, *lo)) for x in (a, b))
        if was == now:
            continue
        if out and out[-1][1:] == (lo, was, now):
            out[-1] = (out[-1][0], hi, was, now)
        else:
            out.append((lo, hi, was, now))
    return out


def of_staves(before, after, systems, voices):
    """who is on which staff. Systems changed as a whole in the same way are told in one line"""
    at = playing_order.slots(systems); number = lambda s, c: at.index(f'{places.slot(s)}.b{c}') + 1; whole, parts, seen = {}, [], {}
    for s, a, b in zip(systems, rows_of(systems, voices, before), rows_of(systems, voices, after)):
        seen[s['page']] = n = seen.get(s['page'], 0) + 1; all_of_it = []
        for k, (x, y) in enumerate(zip(a, b)):
            for lo, hi, was, now in spans(x, y, s['ncol']):
                if (lo, hi) == ((0, F(0)), (s['ncol'], F(0))):
                    all_of_it.append(f'staff {k + 1}: {was} -> {now}'); continue
                last = hi[0] if hi[1] else hi[0] - 1; first, to = number(s, lo[0]), number(s, last)
                parts.append(f'page {s["page"]} system {n} staff {k + 1}, bar{"s" * (to > first)} {first}' + (f'-{to}' if to > first else '')
                             + (f' from beat {lo[1] + 1}' if lo[1] else '') + (f' up to beat {hi[1] + 1} of the last bar' if hi[1] else '') + f': {was} -> {now}')
        if all_of_it:
            whole.setdefault('; '.join(all_of_it), []).append(f'page {s["page"]} system {n}')
    return [f'{", ".join(where)}, {what}' for what, where in whole.items()] + parts + of_left_out(before, after, systems)


def of_left_out(before, after, systems):
    """the systems the program left out of the piece (fuse.py, set_aside): in it by the answer, or not"""
    known = {places.slot(s) for s in systems}; out = []
    def text(x, k):
        ns = ((x.get('systems') or {}).get(k) or {}).get('staves') or []
        return ', '.join(n or '?' for n in ns) if any(n and n != 'skip' for n in ns) else 'not in the piece'
    for k in dict.fromkeys(k for x in (before, after) for k in x.get('systems') or {} if k not in known):
        if text(before, k) != text(after, k):
            out.append(f'the system left out of page {k[1:].split(".")[0]} ({k}): {text(before, k)} -> {text(after, k)}')
    return out


def runs(xs):
    """[(bar, was, is)] -> [(first, last, was, is)]"""
    out = []
    for n, was, now in xs:
        if out and out[-1][1] == n - 1 and out[-1][2:] == (was, now):
            out[-1] = (out[-1][0], n, was, now)
        else:
            out.append((n, n, was, now))
    return out


def of_order(before, after, systems):
    """how often bars are played, the jumps, the first endings, who sings only some of the times"""
    at = playing_order.slots(systems); n = lambda key: at.index(key) + 1 if key in at else key; out = []
    bars = lambda a, b: f'bars {n(a)}-{n(b)}' if a != b else f'bar {n(a)}'
    a, b = ((x.get('order') or {}) for x in (before, after))

    def by(kind, key, head, text, none):
        old, new = ({x[key]: x for x in o.get(kind) or []} for o in (a, b))
        for k in dict.fromkeys([*old, *new]):
            if old.get(k) != new.get(k):
                out.append(f'{head(new.get(k) or old[k])}: {text(old[k]) if k in old else none} -> {text(new[k]) if k in new else none}')
    by('times', 'to', lambda x: bars(x['from'], x['to']), lambda x: f'{bars(x["from"], x["to"])} played {x["times"]} time{"s" * (x["times"] != 1)}', 'as printed')
    by('jumps', 'after', lambda x: f'after bar {n(x["after"])}', lambda x: f'back to bar {n(x["to"])}' + (f', from bar {n(x["coda_from"])} on to bar {n(x["coda_to"])}' if x.get('coda_to') else '')
       + (f', ends with bar {n(x["stop"])}' if x.get('stop') else '') + (', with repeats' if x.get('repeats') else ', without repeats'), 'no jump')
    by('endings', 'to', lambda x: f'the repeat that ends with bar {n(x["to"])}', lambda x: f'first ending {bars(x["from"], x["to"])}' if x['from'] else 'no first ending', 'as read')
    if out and all(s.get('repeats') for s in systems):
        old, new = (playing_order.bar_order(questions.order_bars(systems, said), said) for said in (playing_order.said_order(o, systems)[0] for o in (a, b)))
        out += ['the bars are played in the same order as before'] if old == new else []

    def times(o):
        return {(v, i): 'only ' + playing_order.said_times(x['times']) for x in o.get('only') or [] if x['from'] in at and x['to'] in at for v in x['voices'] for i in range(n(x['from']), n(x['to']) + 1)}
    gone = lambda o: {i for x in o.get('left_out') or [] if x['from'] in at and x['to'] in at for i in range(n(x['from']), n(x['to']) + 1)}
    old, new = gone(a), gone(b)
    for these, was, now in ((new - old, 'played', 'left out'), (old - new, 'left out', 'played')):
        out += [f'{leave_out.named(x, y)}: {was} -> {now}' for x, y in leave_out.runs(i - 1 for i in these)]
    old, new = times(a), times(b)
    for v in dict.fromkeys(v for v, _ in [*old, *new]):
        got = [(i, old.get((v, i), 'every time'), new.get((v, i), 'every time')) for w, i in sorted({*old, *new}) if w == v and old.get((v, i)) != new.get((v, i))]
        out += [f'{v}, bar{"s" * (y > x)} {x}' + (f'-{y}' if y > x else '') + f': sings {was} -> {now}' for x, y, was, now in runs(got)]
    return out


def of_the_rest(before, after):
    out = []
    old, new = (x.get('voices') or {} for x in (before, after))
    for v in dict.fromkeys([*old, *new]):
        for field, none in (('kind', 'as read'), ('group', 'no group'), ('bars', 'all bars'), ('timbre', 'piano (default)')):
            was, now = ((x.get(v) or {}).get(field) or none for x in (old, new))
            if was != now:
                out.append(f'{v}, {field}: {was} -> {now}')
    own = lambda x: {k: t for k, t in (x.get('timbres') or {}).items() if k not in (x.get('voices') or {})}
    for k in dict.fromkeys([*own(before), *own(after)]):
        was, now = (own(x).get(k, 'default') for x in (before, after))
        if was != now:
            out.append(f'{k}, sound: {was} -> {now}')
    for k, d in questions.SETTINGS.items():
        was, now = (questions.setting(x, k) or d.get('shown', '') for x in (before, after))
        if was != now:
            out.append(f'{k}: {was} -> {now}')
    for w in sorted(set(before.get('reading_options') or []) ^ set(after.get('reading_options') or [])):
        out.append(f'{w}: ' + ('not looked for -> looked for' if w in (after.get('reading_options') or []) else 'looked for -> not looked for'))
    text = lambda x: ', '.join(f'{n} bars of rest ({side})' for side, n in sorted((x or {}).items())) or 'as read'
    for k in sorted({*(before.get('rests') or {}), *(after.get('rests') or {})}):
        was, now = (text((x.get('rests') or {}).get(k)) for x in (before, after))
        if was != now:
            out.append(f'{places.said(k)}: {was} -> {now}')
    for kind, what in KINDS.items():
        was, now = (x.get(kind) or {} for x in (before, after))
        out += [f'{places.said(k)}, {what}: {len(was.get(k) or [])} -> {len(now.get(k) or [])}' for k in sorted({*was, *now}) if was.get(k) != now.get(k)]
    for j in sorted(set(after.get('joins') or []) ^ set(before.get('joins') or [])):
        page = re.match(r'p(\d+)', j).group(1); on = j in (after.get('joins') or [])
        out.append(f'page {page}, staves {j.split("st")[-1]} counted from 0: ' + ('two systems -> one system' if on else 'one system -> two systems'))
    for j in sorted(set(after.get('cuts') or []) ^ set(before.get('cuts') or [])):
        page, k = re.findall(r'\d+', j); on = j in (after.get('cuts') or [])
        out.append(f'page {page}, at staff {k} counted from 0: ' + ('one system -> two systems' if on else 'two systems -> one system'))
    return out


def of_octaves(before, after, systems):
    """the staves on a treble clef that sound an octave lower, or as written"""
    old, new = (x.get('octaves') or {} for x in (before, after)); seen = {}; out = []; text = {None: 'as read', -1: 'an octave lower', 0: 'as written'}

    def told(s, k, was, now):
        # shift: the octave the staff was given (fuse.py). Where it is none and Audiveris read an 8, what sounds is not known here
        st = s['staves'][int(k)] if int(k) < len(s.get('staves') or ()) else {}; read = st.get('shift') if st.get('shift') or not st.get('a_oct') else None
        return f'{text[now]} already, as read: nothing changes' if was is None and now == read else f'{text[was]} -> {text[now]}'
    for s in systems:
        seen[s['page']] = n = seen.get(s['page'], 0) + 1; a, b = (x.get(places.slot(s)) or {} for x in (old, new))
        out += [f'page {s["page"]} system {n} staff {int(k) + 1}, octave: {told(s, k, a.get(k), b.get(k))}' for k in sorted({*a, *b}, key=int) if a.get(k) != b.get(k)]
    return out


def lines(before, after, systems, voices):
    """every place where the answers after say other than those before, 'where: was -> is'"""
    return of_staves(before, after, systems, voices) + bar_counts.changed(before, after, systems) + breves.changed(before, after, systems) + fermata.changed(before, after, systems) + of_order(before, after, systems) + of_octaves(before, after, systems) + of_the_rest(before, after)
