"""Printed words that leave open how often something is repeated. Two kinds, both only told to the user:
  free count   "can be repeated as many times as desired": a passage all repeat together, as often as they like. The user is asked how often
               the files should play it (rules: count-left-open)
  on its own   "repeat individually": every singer repeats for himself. No order of bars plays that, so it is only said (rules: repeat-on-its-own)
The words are looked for in the text of the pages; the lists are in rules.py."""
import itertools
import re

import playing_order as PO
import rules

KINDS = (('free count', 'count-left-open'), ('on its own', 'repeat-on-its-own'))


def _pattern(rule):
    return re.compile(r'(?i)(?<![A-Za-z])(?:' + '|'.join(w for (r, _), ws in rules.WORDS.items() if r == rule for w in ws) + r')(?![A-Za-z])')


WORDS = {rule: _pattern(rule) for _, rule in KINDS}


def printed(words_by_page, systems):
    """{page: [(text, confidence, x0, y0, x1, y1)]} -> [dict(kind, page, text, box)]; words of one direction stand on one line. Not on a page without a system"""
    out = []; pages = {s['page'] for s in systems}
    for page, words in sorted(words_by_page.items()):
        text, first = '', []
        for w in words or []:
            first.append(len(text)); text += w[0] + ' '
        for kind, rule in KINDS if page in pages else ():
            for m in WORDS[rule].finditer(text) if rules.on(rule) else ():
                ws = [w for w, a in zip(words, first) if a < m.end() and a + len(w[0]) > m.start()]
                if PO._on_a_line(ws, rules.value('direction-order', 'line')):
                    out.append(dict(kind=kind, page=page, text=m.group(0), box=[round(f(w[i] for w in ws)) for i, f in ((2, min), (3, min), (4, max), (5, max))]))
    return out


def _bars(systems):
    """how many bars each system has, with the bars of rest an answer put in"""
    return [sum(sum(PO.put_in(s, c)[:2]) + 1 for c in range(s['ncol'])) for s in systems]


def _near(ds, systems, repeats):
    """the repeats that were read on the pages of these words, else those that begin on the page after; as playing_order.asked takes them"""
    page_of = [s['page'] for s, n in zip(systems, _bars(systems)) for _ in range(n)]; pages = {d['page'] for d in ds}
    return [(a, b) for a, b in repeats if pages & set(range(page_of[a], page_of[b] + 1))] or [(a, b) for a, b in repeats if page_of[a] - 1 in pages]


def open_(directions, systems, repeats, order):
    """(the words that leave the count open and of which the user has said nothing yet, the repeats they may be meant for: bars from 0). An answer about
    any of these repeats is one; where no repeat was read, any answer about how often"""
    ds = [d for d in directions or [] if d['kind'] == 'free count']; at = {k: i for i, k in enumerate(PO.slots(systems))}
    near = _near(ds, systems, repeats) if ds else []; said = [(at[x['from']], at[x['to']]) for x in (order or {}).get('times') or [] if x['from'] in at and x['to'] in at]
    return ([], []) if any(not near or any(a <= y and x <= b for a, b in near) for x, y in said) else (ds, near)


def _said(ds):
    return '; '.join(f'page {p}: ' + ', '.join(dict.fromkeys(f'"{d["text"]}"' for d in ds if d['page'] == p)) for p in dict.fromkeys(d['page'] for d in ds))


def asked(directions, systems, repeats, order):
    """at most one question and one notice for a piece"""
    qs = []; ds, near = open_(directions, systems, repeats, order); on = lambda p: next(i for i, s in enumerate(systems) if s['page'] == p)
    bars = lambda a, b: f'{a + 1}-{b + 1}' if b > a else f'{a + 1}'
    if ds:
        si = next(i for i, n in enumerate(itertools.accumulate(_bars(systems))) if n > near[0][0]) if near else on(ds[0]['page'])     # the system the repeat begins in
        here = [f'Words that leave open how often something is repeated were read ({_said(ds)}).',
                f'The repeat of bar{"s" * (near[0][1] > near[0][0])} {bars(*near[0])} is played twice.' if len(near) == 1 else
                f'The repeats of bars {", ".join(bars(*x) for x in near)} are played twice.' if near else 'No repeat was read there: the files play these bars once.']
        a, b = near[0] if len(near) == 1 else (None, None); which = f'{a + 1}-{b + 1}' if len(near) == 1 else 'A-B'
        letters = ['N: how often they are played in all. The page leaves it to you, so no number is proposed.', *([] if len(near) == 1 else ['A and B: the first and the last bar that is repeated (please look on the page).'])]
        way, none = f'To have them played another number of times, write "repeat {which} xN".', 'Without an answer the files stay as they are.'
        qs.append(dict(kind='playing order', system=si, page=systems[si]['page'], looks=[dict(name=f'The words: page {d["page"]}', page=d['page'], box=d['box']) for d in ds],
                       note=f'{" ".join(here)} {way} {" ".join(letters)} {none} {PO.COUNTED}', parts=PO.parts('How often should the files play these bars?', here, ['?'], [way, *letters, none])))
    own = [d for d in directions or [] if d['kind'] == 'on its own']
    if own:
        qs.append(dict(kind='playing order', rule='repeat-on-its-own', system=on(own[0]['page']), page=own[0]['page'], picture={k: own[0][k] for k in ('page', 'box')},
                       note=f'Words that tell each singer or group to repeat for itself were read ({_said(own)}). The files play the printed bars in time with all the others and do not repeat them like that: there they differ from a performance'))
    return qs
