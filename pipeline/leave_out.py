"""Bars the user leaves out of the piece: "leave out bars 6-7". They are played in no file, whichever time the order comes to them, and the score file does
not write them; every other bar keeps its number. For bars that are printed one behind the other and are not to be sung so, as the two versions of an ossia
Also here: the word "Ossia" on the pages, which is only pointed out (rules: ossia-read).

answers.json "order", "left_out": [{"from": "p1.s1.b2", "to": "p1.s1.b3"}], by places of the pages
"""
import itertools, re

import playing_order as PO
import rules

_RANGE = r'(?:' + PO._BAR + r')(?:\s*(?:-|–|to)\s*(?:' + PO._BAR + r'))?'
_MORE = r'(?:\s*(?:,\s*and|,|，|、|and|&)\s*' + _RANGE + r'(?!\d))*'
_NOT = r'(?!\s*(?:of|on|in|bpm|times?|x)\b)(?![A-Za-z0-9])'
_ZH_RANGE = r'(?:第\s*\d+\s*[-–到至]\s*\d+\s*小節|' + PO._BAR + r'(?:\s*[-–到至]\s*' + PO._BAR + r')?)'
_ZH_MORE = r'(?:\s*(?:,|，|、|和|與|跟)\s*' + _ZH_RANGE + r')*'
SAID = [(True, re.compile(r'(?i)(?<![A-Za-z])leave\s+out\s+(?:the\s+)?(?P<bars>' + _RANGE + _MORE + ')' + _NOT)),
        (False, re.compile(r'(?i)(?<![A-Za-z])(?:do\s+not|don\'t)\s+leave\s+out\s+(?:the\s+)?(?P<bars>' + _RANGE + _MORE + ')' + _NOT)),
        (True, re.compile(r'(?<![不別])(?:略過|跳過)\s*(?P<bars>' + _ZH_RANGE + _ZH_MORE + ')')),
        (False, re.compile(r'(?:不要?|別)\s*(?:略過|跳過)\s*(?P<bars>' + _ZH_RANGE + _ZH_MORE + ')'))]


def runs(bars):
    """{5, 6, 9} -> [(5, 6), (9, 9)]"""
    out = []
    for i in sorted(bars):
        if out and out[-1][1] == i - 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return [tuple(x) for x in out]


def numbers(order, slots):
    """the bars that answers.json "order" leaves out, from 1. slots: playing_order.slots"""
    return {i + 1 for x in (order or {}).get('left_out') or [] if x['from'] in slots and x['to'] in slots for i in range(slots.index(x['from']), slots.index(x['to']) + 1)}


def named(a, b):
    return f'bars {a + 1}-{b + 1}' if b > a else f'bar {a + 1}'


def why_not(a, b, repeats, jumps, n):
    """why bars a to b (from 0) cannot be left out, or None. A repeat or a jump has its ends there: without them it is not known what is played again.
    A repeat that lies in them as a whole goes with them. repeats: [(first, last)], as they are played; jumps: said_order's; n: the bars of the piece"""
    if a == 0 and b == n - 1:
        return 'nothing would be left'
    for s, e in repeats:
        if not (a <= s and e <= b) and (a <= s <= b or a <= e <= b):
            return f'the repeat of bars {s + 1}-{e + 1} {"begins" if a <= s <= b else "ends"} there'
    for j in jumps:
        at = next((j[k] for k in ('after', 'to', 'stop', 'coda_from', 'coda_to') if j.get(k) is not None and a <= j[k] <= b), None)
        if at is not None:
            return f'the jump after bar {j["after"] + 1} needs bar {at + 1}'
    return None


def take(said, systems, out):
    """what the user wrote about bars that are left out:
        leave out bars 6-7                 (略過第 6-7 小節)          also several: leave out bars 6-7 and 27-28
        do not leave out bars 6-7          (不要略過第 6-7 小節)      takes it back
    After playing_order.take: the repeats and the jumps of the same answer count. -> ([understood], [what cannot be done], the answer without them)"""
    import questions
    told, bad, at = [], [], PO.slots(systems)

    def kept():
        return {i for x in (out.get('order') or {}).get('left_out') or [] if x['from'] in at and x['to'] in at for i in range(at.index(x['from']), at.index(x['to']) + 1)}

    def put(bars):
        order = out.setdefault('order', {}); order['left_out'] = [{'from': at[a], 'to': at[b]} for a, b in runs(bars)]

    def fits(bars):
        """(the first of these ranges that cannot be left out, why) or None"""
        so = PO.said_order({k: v for k, v in (out.get('order') or {}).items() if k != 'left_out'}, systems)[0]; repeats = questions.repeats_read(systems)
        for a, b, n in so['times']:
            repeats = [r for r in repeats if r[1] != b] + [(a, b)] * (n > 1)
        return next(((a, b, why) for a, b in runs(bars) for why in [why_not(a, b, repeats, so['jumps'], len(at))] if why), None)

    def one(leave, m):
        what = ' '.join(m.group(0).split()); these = set()
        for r in re.finditer('(?i)' + _ZH_RANGE + '|' + _RANGE, m.group('bars')):
            ends = [PO.named(x, systems, at) for x in re.findall('(?i)' + PO._BAR, r.group(0))]; why = [w for _, w in ends if w]
            if why:
                bad.append(f'{what}: {"; ".join(why)}'); return ' '
            a, b = at.index(ends[0][0]), at.index(ends[-1][0])
            if a > b:
                bad.append(f'{what}: bar {b + 1} comes before bar {a + 1}'); return ' '
            these |= set(range(a, b + 1))
        now = kept(); then = now | these if leave else now - these; no = fits(then)
        if no:
            bad.append(f'{what}: {named(*no[:2])} cannot be left out: {no[2]}. Nothing is changed by this'); return ' '
        put(then); names = ', '.join(named(*r) for r in runs(these))
        told.append(f'{names}: ' + ('left out of all files, every time the order comes to them; the other bars keep their numbers' if leave else 'played as printed'))
        return ' '
    for leave, pat in SAID[1::2] + SAID[::2]:
        said = pat.sub(lambda m: one(leave, m), said)
    if not bad and kept() and (no := fits(kept())):         # left out before; what is said now about the repeats or the jumps needs these bars
        a, b, why = no; put(kept() - set(range(a, b + 1))); told.append(f'{named(a, b)}: played again, no longer left out: {why}')
    return told, bad, said


def _repeats(bars):
    return [(PO.goes_back_to(bars, i), i) for i, b in enumerate(bars) if b['repeat_end']]


def not_done(bars, said):
    """what the user left out and cannot be, for the report (the pages may be read in another way since)"""
    return [f'{named(a, b)} are not left out: {why}' if b > a else f'{named(a, b)} is not left out: {why}' for a, b in (said or {}).get('left_out') or []
            for why in [why_not(a, b, _repeats(bars), said.get('jumps') or [], len(bars))] if why]


def mark(bars, voices, said):
    """mark the bars left out (playing_order.bar_order and notation.write pass over them). voices: the bars of every voice; a note tied into the gap ends where
    it is written: what it is tied to is not played, and the first note behind the gap is another one"""
    for a, b in (said or {}).get('left_out') or []:
        if why_not(a, b, _repeats(bars), said.get('jumps') or [], len(bars)):
            continue
        for x in bars[a:b + 1]:
            x['left_out'] = True
        for v in voices if a else ():
            for e in v[a - 1]:
                if e['onset'] + e['dur'] >= bars[a - 1]['L']:
                    e['notes'] = [(p, False) for p, _ in e['notes']]


# ---- the word on the pages

WORD = re.compile(r'(?i)(?<![A-Za-z])(?:' + '|'.join(rules.words('ossia-read', 'seen')) + r')(?![A-Za-z])')


def printed(words_by_page, systems):
    """-> [dict(kind='ossia', page, text, box, bar)]: the word where it stands in a system or right over it, nearer than the height of a staff; bar: the bar it stands
    over, from 0. One that stands apart, with a staff of its own, is no part of the bars that are played"""
    out = []; first = [0, *itertools.accumulate(sum(sum(PO.put_in(s, c)[:2]) + 1 for c in range(s['ncol'])) for s in systems)]; no = PO.numbers(systems)
    for page, words in sorted(words_by_page.items()) if rules.on('ossia-read') else ():
        for w in words or []:
            for si, s in enumerate(systems):
                top, low = s['staves'][0], s['staves'][-1]; x = w[2]; c = next((c for c, (a, b) in enumerate(s['extents']) if a <= x < b), None)
                if s['page'] == page and WORD.search(w[0]) and c is not None and top['top'] - (top['bottom'] - top['top']) <= w[5] and w[3] <= low['bottom']:
                    out.append(dict(kind='ossia', page=page, text=w[0], box=[round(v) for v in w[2:6]], system=s['system'], col=c))
                    break
    return out


def asked(directions, systems, order):
    """one notice for a piece; not for a page the user has left bars out of"""
    gone = {int(re.match(r'p(\d+)', x[k]).group(1)) for x in (order or {}).get('left_out') or [] for k in ('from', 'to')}
    ds = [d for d in directions or [] if d['kind'] == 'ossia' and d['page'] not in gone]
    if not ds:
        return []
    no = PO.numbers(systems); at = {(s['page'], s['system']): i for i, s in enumerate(systems)}
    bar = lambda d: no[at[d['page'], d['system']]][d['col']]
    where = ', '.join(f'page {d["page"]}: "{d["text"]}" near bar {bar(d)}' for d in ds)
    return [dict(kind='playing order', rule='ossia-read', system=at[ds[0]['page'], ds[0]['system']], page=ds[0]['page'], bar=bar(ds[0]), picture={k: ds[0][k] for k in ('page', 'box')},
                 note=f'The word for another version of some bars was read ({where}). The bar is only roughly where the word stands: go by the picture and the page. Where both versions are printed one '
                      'behind the other, each in bars of its own, the files play both, one after the other. There may be more of them in the piece than the word was read for')]
