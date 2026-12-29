"""Names of voices printed over a staff inside a line of music, where that staff is given to others: from there on somebody else
sings it, or joins ("Soprano" over the staff of the altos, "+ Soprano 2"). Nothing is changed on their account: how far they hold is
not printed. questions.py asks, with an answer to copy (answers.json "systems", "changes")."""
import re
from fractions import Fraction as F

import bars as BAR
import places
import rules
from said import NAME_HERE

_NAMES = tuple((v, '|'.join(rules.words('direction-who', v))) for v in ('S', 'Mz', 'A', 'T', 'Bar', 'B'))
_WORD = re.compile(r"(?i)(?P<plus>\+\s*(?:\d+\s+)?)?(?:(?<![A-Za-z])|(?<=sopr[jil|]))(?:(?P<nth>1st|Ist|2nd)\s+)?(?:" + '|'.join(f'(?P<{v}>{p})' for v, p in _NAMES) + r")(?=[jil|]alt|[^a-z]|$)[jil|]?[.,]?\s*(?P<n>[12](?![0-9]))?(?:['’]?s\b)?")
_WITH = re.compile('(?i)^(?:' + '|'.join(rules.words('direction-who', 'beside')) + ')*$')     # what may stand beside the names
_VOICE = re.compile('(?:' + '|'.join(f'(?P<{v}>{v}|(?i:{p}))' for v, p in _NAMES) + r')\s*(?P<n>[12])?(?![A-Za-z0-9])')        # a voice as answers and the program name it
LEFT = re.compile(r'(?i)\W*(?:[SATB]|MS|CT|' + '|'.join(p for _, p in _NAMES) + r')(?![A-Za-z])')       # a name at the left end of a staff
SHORT = set(rules.words('direction-who', 'of its own'))        # a word of its own too (ten. = tenuto): a name only beside another one


def named(text):
    """the voices a printed text names -> ([names], whether they join those who sing already), or None where it is another text"""
    got = list(_WORD.finditer(text))
    if not got or not re.sub(r'(?i)^(?:[^a-z]|1st|Ist|2nd|and\b|e\b|high\b|low\b)*', '', text)[:1].isupper() and not any(m.group('plus') for m in got) or not _WITH.match(_WORD.sub(' ', text)):
        return None
    if len(got) == 1 and re.sub(r'\W', '', got[0].group(0)).lower() in SHORT:
        return None
    return list(dict.fromkeys(next(v for v, _ in _NAMES if m.group(v)) + (m.group('n') or {'1': '1', 'i': '1', '2': '2'}.get((m.group('nth') or ' ')[0].lower(), '')) for m in got)), any(m.group('plus') for m in got)


def runs(words):
    """the words of a page put together as they stand beside each other on a line -> [(text, x0, y0, x1, y1)]"""
    back, gap, line, two = rules.value('direction-who', 'join_back'), rules.value('direction-who', 'join'), rules.value('direction-who', 'line'), rules.value('direction-who', 'two_lines'); out = []
    for w in sorted(words, key=lambda w: w[2]):
        h = w[5] - w[3]; y = (w[3] + w[5]) / 2
        for r in out:
            if r[3] - back * h <= w[2] <= r[3] + gap * max(h, r[4] - r[2]) and abs(y - r[5]) < line * max(h, r[4] - r[2]):
                r[0] += ' ' + w[0]; r[2] = min(r[2], w[3]); r[4] = max(r[4], w[5]); r[3] = w[4]; r[5] = y; break
        else:
            out.append([w[0], w[2], w[3], w[4], w[5], y])
    out.sort(key=lambda r: r[2]); lines = []
    for r in out:           # a name in two lines ("TENORS / and BASSES")
        over = next((o for o in lines if abs(o[1] - r[1]) < two * (o[4] - o[2]) and 0 < r[2] - o[2] < two * (o[4] - o[2]) and named(o[0]) and named(r[0])), None)
        if over:
            over[0] += ' ' + r[0]; over[3] = max(over[3], r[3]); over[4] = r[4]
        else:
            lines.append(r)
    return [tuple(r[:5]) for r in lines]


def same(name, voice):
    """whether a printed name means that voice: S is S1 and S Solo too, S1 is S"""
    a, b = (_VOICE.match(x) for x in (name, voice))
    if not a or not b:
        return False
    kind = lambda m: next(v for v, _ in _NAMES if m.group(v)); n, k = a.group('n'), b.group('n')
    return kind(a) == kind(b) and (not n or not k or n == k)


def printed(words_by_page, systems):
    """-> [dict(page, system, staff, col, x, text, names, joins)]: the names over each staff, from its left end on, nearer to it than to the staff above"""
    if not rules.on('direction-who'):
        return []
    out = []
    for si, s in enumerate(systems):
        for k, st in enumerate(s.get('staves') or []):
            up = s['staves'][k - 1]['bottom'] if k else st['top'] - rules.value('direction-who', 'above') * st['spacing']
            near = [w for w in words_by_page.get(s['page']) or [] if up < (w[3] + w[5]) / 2 < st['top'] and w[2] > st['x0'] and (not k or st['top'] - (w[3] + w[5]) / 2 < (w[3] + w[5]) / 2 - up)]
            for text, x0, y0, x1, y1 in runs(near):
                got = named(text)
                if got:
                    out.append(dict(kind='who', page=s['page'], system=si, staff=k, x=x0, col=max([c for c, (a, _) in enumerate(s.get('extents') or []) if a <= x0 + rules.value('direction-who', 'slack') * st['spacing']] or [0]), text=text, names=got[0], joins=got[1]))
    return sorted(out, key=lambda d: (d['system'], d['staff'], d['x']))


def notes(s, k):
    """the notes of a staff in a system -> [(bar, onset, end, x or None)]"""
    out = []
    for c, b in enumerate(s['staves'][k]['bars']):
        at = {F(e['onset']): e['pos'][0] for v in ('events', 'h') for e in b.get(v) or [] if e.get('pos') and not e['rest']}
        out += [(c, F(e['onset']), F(e['onset']) + F(e['dur']), at.get(F(e['onset']))) for e in BAR.adopted(b) if e['pitches'] and not e['rest']]
    return sorted(out, key=lambda n: n[:2])


def first_note(s, k, col, x):
    """the first note after printed words at x in bar col -> (bar, onset), None if none follows in the system. Without the places of the notes in the bar, its first one"""
    slack = rules.value('direction-who', 'slack') * s['staves'][k]['spacing']
    return next(((c, o) for c, o, _, at in notes(s, k) if c > col or c == col and (at is None or at > x - slack)), None)


def together(s, row, k, voice, begin, end):
    """the other staff of the system on which that voice has notes at the same time as staff k, between two moments (bar, onset), or None"""
    import questions
    within = lambda j: [(c, a, b) for c, a, b, _ in notes(s, j) if begin <= (c, a) < end]
    mine = within(k)
    return next((j for j, r in enumerate(row) if j != k and any(voice in questions.role_at(r, c, a)['voices'] and any(c == d and a < f and e < b for d, e, f in mine) for c, a, b in within(j))), None)


def follow(systems, voices, si, k, sj):
    """the staff of system sj that carries on staff k of system si: the one with the same voices, else none"""
    vs = voices['systems'][si]['staves'][k]['voices']
    return next((j for j, r in enumerate(voices['systems'][sj]['staves']) if r['role'] == 'voice' and r['voices'] == vs), None)


def open_(directions, systems, voices):
    """the names over a staff that speak of somebody the staff is not given to -> [dict(d, voices, now, first, last)]: first and last are
    (system, bar), first with the onset of the note it begins at. The last bar is only suggested: the one before the first
    note behind the next name over the staff that carries it on or at its left end, or before a system no staff of which has the same voices or where somebody named has notes on another staff; None where none of these follows"""
    import questions
    over = [d for d in directions or [] if d['kind'] == 'who']; out = []
    for n, d in enumerate(over):
        si, k = d['system'], d['staff']; s = systems[si]; row = voices['systems'][si]['staves']
        at = first_note(s, k, d['col'], d['x'])
        now = questions.role_at(row[k], *(at or (d['col'], 0))); has = now['voices'] if now['role'] == 'voice' else []
        if not at or not has or row[k].get('answered') and (not row[k].get('changes') or now['voices'] != row[k]['voices']) or all(any(same(v, w) for w in has) for v in d['names']) and not d['joins']:
            continue
        rest = [v for v in d['names'] if not any(same(v, w) for w in has)]
        if d['joins'] and not rest or not d['joins'] and len(rest) < len(d['names']) and all(any(same(v, w) for r in row[k + 1:] for w in r['voices']) for v in rest):
            continue                    # "Sopr. / Alti" over the staff of the sopranos, the altos on the next one: each has its own staff
        solo = ' Solo' if re.search(r'(?i)\bsoli?\b|\bsolo\b', d['text']) or not d['joins'] and all('solo' in w.lower() for w in has) else ''
        who = (has if d['joins'] else []) + [v + solo for v in (rest if d['joins'] else d['names'])]
        ends = [(o['system'], (first_note(systems[o['system']], o['staff'], o['col'], o['x']) or (o['col'],))[0]) for o in over if (o['system'], o['col'], o['x']) > (si, d['col'], d['x']) and (o['system'] == si and o['staff'] == k or
                o['system'] > si and follow(systems, voices, si, k, o['system']) == o['staff'])]
        for sj in range(si + 1, len(systems)):
            j = follow(systems, voices, si, k, sj)
            if j is None:               # nothing carries it on there: how it goes on is not known
                ends.append((sj, 0)); break
            ev = ((voices['systems'][sj].get('evidence') or {}).get('staves') or [])
            if j is not None and j < len(ev) and LEFT.match(ev[j]['label'] or ''):
                ends.append((sj, 0)); break
        for sj in range(si, min(ends)[0] + 1 if ends else len(systems)):       # where one of them has notes on another staff too, it cannot go on so far
            j = k if sj == si else follow(systems, voices, si, k, sj)
            if sj > si and j is not None and any(together(systems[sj], voices['systems'][sj]['staves'], j, v, (0, F(0)), (systems[sj]['ncol'], F(0))) is not None for v in who if v not in has):
                ends.append((sj, 0)); break
        last = None
        if ends:
            sj, col = min(ends)
            last = max((sj, col - 1), (si, at[0])) if col else (sj - 1, systems[sj - 1]['ncol'] - 1)
        out.append(dict(d=d, voices=who, now=has, first=(si, *at), last=last))
    return out


def asked(found, systems, voices):
    """the questions about them"""
    import playing_order
    start = [sum(s['ncol'] for s in systems[:i]) for i in range(len(systems) + 1)]; qs = []
    where = lambda i, c: f'{start[i] + c + 1} (page {systems[i]["page"]} system {nth(systems, i)} bar {c + 1})'
    for f in found:
        d = f['d']; si, col, on = f['first']; s = systems[si]; k = d['staff']; last = f['last']; who = '+'.join(f['voices'])
        ons = sorted({o for c, o, _, _ in notes(s, k) if c == col}); note = ons.index(on)
        a, b = start[si] + col + 1, start[last[0]] + last[1] + 1 if last else 'M'
        head = f'page {s["page"]} system {nth(systems, si)} staff '
        bars = f'bar{"" if a == b else "s"} {a}' + ('' if a == b else f'-{b}') + (f' from note {note + 1}' if note else '')
        end = (last[1] + 1, F(0)) if last and last[0] == si else (s['ncol'], F(0))
        also = next(((v, j) for v in f['voices'] for j in [together(s, voices['systems'][si]['staves'], k, v, (col, on), end)] if j is not None), None)
        are = 'are' if a != b else 'is'; answer = f'{head}{k + 1} {bars} {are} {who}'; second = f'{head}{also[1] + 1} {bars} {are} {NAME_HERE}' if also else ''
        there = f'"{d["text"]}" is printed over staff {k + 1} of page {s["page"]} system {nth(systems, si)}, before bar {where(si, col)}{f", note {note + 1}" if note else ""}.'
        now, none = f'The files give these notes to {" and ".join(f["now"])}.', 'Without an answer nothing is changed.'
        ends = f'Please look where it ends: bar {where(*last)} is only a suggestion. Put the last bar that is meant in its place' if last else ''
        # where the voice has notes on another staff at the same time, one line alone is refused (take): then none is shown to be copied, and both are explained
        both = f'{also[0]} has notes on staff {also[1] + 1} at the same time, and one voice cannot sing two staves' if also else ''
        pair = f'"{answer}" for these notes and "{second}" for those of staff {also[1] + 1}, with the name of who sings them in place of {NAME_HERE}' if also else ''
        qs.append(dict(kind='who sings', system=si, page=s['page'], staff=k, who=[start[si] + col, start[last[0]] + last[1] if last else None],
                       note=f'{there} {now} If {who} should sing them, answer ' + (f'with two lines: {pair}' if also else f'"{answer}"') + (f'. {ends}' if last else ', with M the last bar that is meant')
                            + (f'. {both}: one of the lines without the other is not used' if also else '') + f'. {none} {playing_order.COUNTED}',
                       parts=playing_order.parts(f'Does {who} sing these notes?', [there, now, *([f'The words may hold up to bar {where(*last)}: that is a guess, from where other words or another system begin.'] if last else []), none], ['?'] if also else [f'{head}{k + 1} bars {a}-M{f" from note {note + 1}" * bool(note)} are {who}'],
                                                 [f'If {who} should sing them, ' + (f'write two lines: {pair}.' if also else 'this is the line.'), *([f'{both}. One of the lines without the other is not used.'] if also else []),
                                                  f'{ends}.' if also and last else 'M: the last bar that is meant (please look on the page where it ends).'])))
    return qs


def nth(systems, i):
    """the number of a system on its page, from 1"""
    return sum(1 for s in systems[:i + 1] if s['page'] == systems[i]['page'])


_BARS = r'(?:bars?\s*(?P<a>\d+)(?:\s*(?:-|–|to)\s*(?:bar\s*)?(?P<b>\d+))?(?:\s*,?\s*from\s+note\s*(?P<note>\d+))?)'
_ZH = r'第\s*(?P<a>\d+)(?:\s*(?:-|–|~|到|至)\s*第?\s*(?P<b>\d+))?\s*小節(?:\s*,?，?從第\s*(?P<note>\d+)\s*個?音符?(?:起|開始)?)?'
_NAME = r'(?P<name>[^\n,，;；。]+?)(?:\.(?=\s|$)|(?=[\n,，;；。]|$))'
FORMS = [re.compile(r'(?i)(?<![A-Za-z])p(?:age)?\.?\s*(?P<page>\d+)[\s,，]*s(?:ystem)?\.?\s*(?P<system>\d+)[\s,，]*staff\s*(?P<staff>\d+)[\s,，]*' + _BARS + r'\s*(?:is|are|[:：=]|->|→)\s*(?:sung\s+by\s+)?' + _NAME),
         re.compile(r'第?\s*(?P<page>\d+)\s*頁[\s,，的]*第?\s*(?P<system>\d+)\s*個?系統[\s,，的]*第?\s*(?P<staff>\d+)\s*行(?:譜表?)?[\s,，的]*' + _ZH + r'\s*(?:是|由|改?由|改?唱|[:：=])\s*' + _NAME.replace('+?)', '+?)(?:唱)?', 1))]


def take(said, systems, voices, out, name_of, is_name):
    """who sings part of a staff, written out:
        page 8 system 2 staff 1 bars 53-55 are S Solo          (第 8 頁第 2 系統第 1 行第 53-55 小節是 S Solo)
        page 8 system 2 staff 1 bars 53-55 from note 2 are S+A
    The bars are those of the piece; where they go on in the next systems the staff with the same voices is meant. -> ([what was
    understood], [what could not be placed], the answer without them). A voice that would have notes on two staves at once is refused."""
    import questions
    start = [sum(s['ncol'] for s in systems[:i]) for i in range(len(systems) + 1)]; told, bad, done = [], [], []
    before = {k: dict(v, changes=list(v.get('changes') or [])) for k, v in (out.get('systems') or {}).items()}

    def one(m):
        name = name_of(m.group('name'))
        if not is_name(name):
            return m.group(0)
        page, system, staff = (int(m.group(g)) for g in ('page', 'system', 'staff')); a = int(m.group('a')); b = int(m.group('b') or a)
        text = f'page {page} system {system} staff {staff} bar{"s" * (b > a)} {a}' + (f'-{b}' if b > a else '')
        si = next((i for i, s in enumerate(systems) if s['page'] == page and nth(systems, i) == system), None)
        if si is None:
            bad.append(f'{text}: page {page} has {sum(s["page"] == page for s in systems)} systems as read here, not {system}'); return ' '
        if not 1 <= staff <= len(systems[si]['staves']):
            bad.append(f'{text}: system {system} of page {page} has {len(systems[si]["staves"])} staves, not {staff}'); return ' '
        if not start[si] < a <= start[si + 1]:
            bad.append(f'{text}: system {system} of page {page} has the bars {start[si] + 1}-{start[si + 1]}'); return ' '
        if not a <= b <= start[-1]:
            bad.append(f'{text}: ' + (f'bar {b} comes before bar {a}' if b < a else f'no bar {b} in this piece (it has {start[-1]} bars as counted here)')); return ' '
        spans, on = [], F(0)
        if m.group('note'):
            ons = sorted({o for c, o, _, _ in notes(systems[si], staff - 1) if c == a - 1 - start[si]}); n = int(m.group('note'))
            if not 1 <= n <= len(ons):
                bad.append(f'{text}: staff {staff} has {len(ons)} notes in bar {a}, not {n}'); return ' '
            on = ons[n - 1]
        for sj in range(si, len(systems)):
            lo, hi = max(a - 1, start[sj]), min(b, start[sj + 1])
            if lo >= hi:
                continue
            k = staff - 1 if sj == si else follow(systems, voices, si, staff - 1, sj)
            if k is None:
                bad.append(f'{text}: no staff of page {systems[sj]["page"]} system {nth(systems, sj)} (bars {start[sj] + 1}-{start[sj + 1]}) has the voices of staff {staff}. Say it for that system by itself, with its staff'); return ' '
            spans.append((sj, k, lo - start[sj], hi - 1 - start[sj], on if sj == si else F(0)))
        for sj, k, lo, hi, o in spans:
            slot = places.slot(systems[sj]); here = out.setdefault('systems', {}).setdefault(slot, {}); here.pop('every', None)
            new = {'staff': k, 'from': f'b{lo}' + (f'@{o}' if o else ''), 'to': f'b{hi}', 'voices': name}
            here['changes'] = laid_over(here.get('changes') or [], new, systems[sj]['ncol']) + [new]
        done.append((text, name, spans)); return ' '
    for pat in FORMS:
        said = pat.sub(one, said)
    rows = [dict(role=r['role'], voices=r['voices']) for v in voices['systems'] for r in v['staves']]; now, i = [], 0
    for v in voices['systems']:
        now.append(rows[i:i + len(v['staves'])]); i += len(v['staves'])
    questions.apply_answers(now, systems, {'systems': out.get('systems') or {}})
    for text, name, spans in done:
        twice = next(((v, sj, j) for sj, k, lo, hi, o in spans for v in questions.role_of(name)['voices']
                      for j in [together(systems[sj], now[sj], k, v, (lo, o), (hi + 1, F(0)))] if j is not None), None)
        if twice:
            v, sj, j = twice
            bad.append(f'{text} -> {name}: {v} has notes on staff {j + 1} of page {systems[sj]["page"]} system {nth(systems, sj)} at the same time, and one voice cannot sing two staves. Say in the same answer who sings that staff')
        else:
            told.append(places.Told(f'{text} -> {name}', bars=[(sj, k, lo, hi, name, o) for sj, k, lo, hi, o in spans]))
    if len(told) < len(done):           # refused together: they may lean on each other
        bad.extend(f'{t}: not applied, because of the one that was refused' for t in told); told = []
        out['systems'] = {k: {x: y for x, y in v.items() if x != 'changes' or y} for k, v in before.items()}
        if not before:
            out.pop('systems')
    return told, bad, said


def laid_over(changes, new, ncol):
    """the changes said before of a system, without the part of that staff a new one speaks of"""
    import questions
    moment = lambda x: questions.place('.' + x)[1:]; b0 = lambda t: f'b{t[0]}' + (f'@{t[1]}' if t[1] else '')
    begin, end, out = moment(new['from']), (moment(new['to'])[0] + 1, 0), []
    for c in changes:
        a, z = moment(c['from']), (moment(c['to'])[0] + 1 if c.get('to') else ncol, 0)
        if c['staff'] != new['staff'] or z <= begin or a >= end:
            out.append(c); continue
        if a < begin:               # what went before stays; the new one begins later and holds from there on
            out.append(c)
        elif z > end:
            out.append(dict(c, **{'from': b0(end)}))
    return out
