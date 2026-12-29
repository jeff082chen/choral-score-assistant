"""The order the bars are played in: repeats (twice, or as often as the user says), first endings, and the jumps the
user writes out (D.S., D.C., al Fine, al Coda). The words that print such a thing are looked for on the pages and asked
about (questions.py); nothing is done on their account alone, because the sign a D.S. goes back to is not read.

What the user says is kept in answers.json "order", by places of the pages, which stay the same however bars are counted:
  {"times": [{"from": "p20.s0.b1", "to": "p20.s1.b2", "times": 3}],
   "jumps": [{"after": "p11.s0.b2", "to": "p4.s0.b0", "stop": "p8.s0.b0", "coda_from": null, "coda_to": null, "repeats": false}],
   "endings": [{"from": "p5.s0.b3", "to": "p6.s1.b1"}],         the first ending of the repeat that ends with bar "to"; "from" null: it has none
  "only": [{"from": "p2.s0.b0", "to": "p2.s1.b0", "voices": ["S"], "times": [2]}]}     bars these voices sing only some of the times
                                                                they are played ("last" for the last time); in the others they rest (resting)
  "left_out": bars played in no file (leave_out.py)

Also here: the bars of rest the user puts in where one sign stands for several bars (a thick line with a number), and with
them the number every bar is counted by (numbers). answers.json "rests", by the place of a bar read from the page:
  {"p2.s1.b2": {"before": 16}}      16 bars of rest before that bar ("after": behind it; "is": the bar read is the sign)
"""
import collections, itertools, re
import bars as BAR
import rules

MOST_TIMES = 10
MOST_RESTS = 200

# a bar as the user names it: its number as counted by this program, or page, system (from 1 down the page) and bar of
# the system
_BAR = (r'(?:p(?:age)?\.?\s*\d+[\s,，]*s(?:ystem)?\.?\s*\d+[\s,，]*(?:bar|b|m)\.?\s*\d+'
        r'|第?\s*\d+\s*頁[\s,，]*第?\s*\d+\s*個?系統[\s,，]*第?\s*\d+\s*小節|第\s*\d+\s*小節|(?:(?:bars?|b|mm?\.?|measures?)\s*)?\d+)')
_ZH = dict(zip('一二兩三四五六七八九十', (1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 10)))
_THEN = r'\s*[,，;；]?\s*(?:and\s+|then\s+|再)?'
_TIMES = [re.compile(r'(?i)(?<![A-Za-z])repeat\s+(' + _BAR + r')\s*(?:-|–|to)\s*(' + _BAR + r')\s*[,:]?\s*(?:x\s*(\d+)|(\d+)\s*(?:x|times))(?![A-Za-z0-9])'),
          re.compile(r'(?:第\s*(\d+)\s*[-–到至]\s*(\d+)\s*小節|(' + _BAR + r')\s*[-–到至]\s*(' + _BAR + r'))\s*[,，]?\s*(?:共)?[奏唱]\s*(\d+|[一二兩三四五六七八九十])\s*[次遍]')]
_JUMP = [re.compile(r'(?i)(?<![A-Za-z])after\s+(' + _BAR + r')\s*,?\s*go\s+back\s+to\s+(' + _BAR + r')'
                    r'(?:' + _THEN + r'stop\s+(?:at|after)\s+(' + _BAR + r'))?'
                    r'(?:' + _THEN + r'after\s+(' + _BAR + r')\s*,?\s*go\s+to\s+(' + _BAR + r'))?'
                    r'(' + _THEN + r'with\s+(?:the\s+)?repeats)?(?![A-Za-z0-9])'),
         re.compile(r'(' + _BAR + r')\s*[之以]?後\s*[,，]?\s*回到\s*(' + _BAR + r')'
                    r'(?:' + _THEN + r'停在\s*(' + _BAR + r'))?'
                    r'(?:' + _THEN + r'(' + _BAR + r')\s*[之以]?後\s*[,，]?\s*跳到\s*(' + _BAR + r'))?'
                    r'(' + _THEN + r'照反覆)?')]
_NO_JUMP = [re.compile(r'(?i)(?<![A-Za-z])after\s+(' + _BAR + r')\s*,?\s*(?:no|do\s+not)\s+jump(?![A-Za-z])'),
            re.compile(r'(' + _BAR + r')\s*[之以]?後\s*不跳')]

_ENDING = [re.compile(r'(?i)(?<![A-Za-z])(?P<first>' + _BAR + r')(?:\s*(?:-|–|to)\s*(?P<last>' + _BAR + r'))?\s+(?:is|are)\s+(?P<no>not\s+(?:the\s+|a\s+)?|no\s+)?(?:the\s+|a\s+)?(?:first|1st)\s+ending(?![A-Za-z])'),
           re.compile(r'(?:第\s*(?P<first>\d+)\s*[-–到至]\s*(?P<last>\d+)\s*小節|(?P<one>' + _BAR + r')(?:\s*[-–到至]\s*(?P<to>' + _BAR + r'))?)\s*(?P<no>不)?是\s*第\s*[一1]\s*(?:個)?\s*結尾')]


_VOICE = r"[A-Z][A-Za-z0-9.'-]*(?:\s+(?:Solo|[12]))*"
_VOICES = _VOICE + r'(?:\s*(?:\+|,|，|、|&|and|和|與|跟)\s*' + _VOICE + r')*'
_NTH = r'(?:\d+\s*(?:st|nd|rd|th)?|first|second|third|fourth|last)'
_ONLY = [re.compile(r'(?<![A-Za-z])(?P<v>' + _VOICES + r')\s+(?i:sings?)\s+(?i:(?P<lo>' + _BAR + r'))(?:\s*(?:-|–|to)\s*(?i:(?P<hi>' + _BAR + r')))?\s*,?\s*(?i:(?:(?P<all>every\s+time)|only\s+(?:on\s+)?(?:the\s+)?(?P<n>'
                    + _NTH + r'(?:(?:\s+times?)?\s*(?:,\s*and|,|and|&)\s*(?:the\s+)?' + _NTH + r')*)\s+times?))(?![A-Za-z0-9])'),
         re.compile(r'(?P<v>' + _VOICES + r')\s*[唱的]?\s*(?:第\s*(?P<first>\d+)\s*[-–到至]\s*(?P<last>\d+)\s*小節|(?P<lo>' + _BAR + r')(?:\s*[-–到至]\s*(?P<hi>' + _BAR + r'))?)\s*[,，]?\s*'
                    r'(?:(?P<all>每次都)|只在?\s*(?P<n>(?:(?:第?\s*[\d一二兩三四五六七八九十]+|最後一)\s*(?:[次遍]?\s*[、,，和]\s*)?)+)\s*[次遍])\s*唱?')]
_NTHS = dict(first=1, second=2, third=3, fourth=4)


def with_rests(fused, answers):
    """the systems with the bars of rest the user put in, as s["rests"] {bar of the system: {"before" | "after" | "is": how
    many}}: every count of bars (slots, numbers, export.build) goes by it"""
    for s in fused['systems']:
        s.pop('rests', None)
        here = {c: r for c in range(s['ncol']) for r in [((answers or {}).get('rests') or {}).get(f'p{s["page"]}.s{s["system"]}.b{c}')] if r}
        if here:
            s['rests'] = here
    return fused


def put_in(s, c):
    """(bars of rest before bar c of a system, bars of rest behind it, how many bars bar c itself stands for as the sign of
    a rest: 0 where it is no such sign; the bars behind it begin with the rest of these)"""
    r = (s.get('rests') or {}).get(c) or {}
    return r.get('before', 0), r.get('after', 0) + max(0, r.get('is', 0) - 1), r.get('is', 0)


def slots(systems):
    """the bars of the piece in the order they are printed, each by its place: 'p3.s0.b2', the third bar of the first
    system of page 3; a bar of rest put in before it 'p3.s0.b2<1', behind it 'p3.s0.b2>1'. The number a bar is counted
    by is its position in this list, from 1."""
    out = []
    for s in systems:
        for c in range(s['ncol']):
            at = f'p{s["page"]}.s{s["system"]}.b{c}'; before, behind, _ = put_in(s, c)
            out += [f'{at}<{k}' for k in range(1, before + 1)] + [at] + [f'{at}>{k}' for k in range(1, behind + 1)]
    return out


def nth_time(x):
    """', time 2 it is played' for a place in a bar that is played more than once (export.written_at), else nothing"""
    return f', time {x["time"]} it is played' if x.get('time') else ''


def numbers(systems):
    """-> for every system the number of each of its bars read from the page, counted from 1 through the piece with the
    bars of rest put in"""
    out, n = [], 0
    for s in systems:
        row = []
        for c in range(s['ncol']):
            before, behind, _ = put_in(s, c)
            row.append(n + before + 1); n += before + 1 + behind
        out.append(row)
    return out


BY_THE_OLD = 'All of this answer was read by the numbers as they were; the next one goes by the new list in questions.md'


def recount(text, old, new):
    """bar numbers in a text ("9-40") as counted before a change of the rests, as they are counted after it"""
    def one(m):
        n = int(m.group(0))
        if not 1 <= n <= len(old):
            return m.group(0)
        key = old[n - 1]
        return str(new.index(key if key in new else re.split('[<>]', key)[0]) + 1)
    return re.sub(r'\d+', one, text)


def named(text, systems, at):
    """the place of a bar the user names -> (its place or None, why not)"""
    n = [int(x) for x in re.findall(r'\d+', text)]
    if len(n) == 1:
        return (at[n[0] - 1], None) if 1 <= n[0] <= len(at) else (None, f'no bar {n[0]} in this piece (it has {len(at)} bars as counted here)')
    page, nth, bar = n
    here = [s for s in systems if s['page'] == page]
    if not 1 <= nth <= len(here):
        return None, f'page {page} has {len(here)} systems as read here, not {nth}'
    if not 1 <= bar <= here[nth - 1]['ncol']:
        return None, f'system {nth} of page {page} has {here[nth - 1]["ncol"]} bars as read here, not {bar}'
    return f'p{page}.s{here[nth - 1]["system"]}.b{bar - 1}', None


_PLACE = r'(?:p(?:age)?\.?\s*\d+[\s,，]*s(?:ystem)?\.?\s*\d+[\s,，]*(?:bar|b|m)\.?\s*\d+(?!\d)|第?\s*\d+\s*頁[\s,，]*第?\s*\d+\s*個?系統[\s,，]*第?\s*\d+\s*小節)'
_LINK = r'\s*(?:-|–|,(?!\s*第)|、|\bto\b|\band\b|到|至|和)\s*'
_PLACES = re.compile(r'(?i)(?<![A-Za-z0-9])' + _PLACE + '(?:' + _LINK + _PLACE + r')*(?P<more>' + _LINK + r'(?:第\s*)?\d+(?!\d|\s*(?:頁|行|個?系統|次|拍)))?')


def by_number(said, systems):
    """'page 2 system 3 bar 1' (第 2 頁第 3 系統第 1 小節) in an answer as the number the bar is counted by, 'bar 9' (第 9 小節), so that every form that
    names a bar takes it; ranges and lists of them too. A place there is not, or one with a bare number behind it (which could be meant either way), leaves
    its line out and is told. -> (the answer, [what could not be placed])"""
    at, bad, out = slots(systems), [], []
    for line in re.split(r'(?<=[\n;；。])', said):
        why = []

        def one(m):
            text = m.group(0); ns = []
            if m.group('more'):
                why.append(f'"{text}": please give the last bar by its page and system too, or both by their numbers'); return text
            for x in re.findall('(?i)' + _PLACE, text):
                key, no = named(x, systems, at)
                if no:
                    why.append(no); return text
                ns.append(at.index(key) + 1)
            links = re.split('(?i)' + _PLACE, text)[1:-1]; row = str(ns[0]) + ''.join(f'{b}{n}' for b, n in zip(links, ns[1:]))
            return f'第 {row} 小節' if '頁' in text else f'bar{"s" * (len(ns) > 1)} {row}'
        new = _PLACES.sub(one, line)
        bad += [f'{line.strip()}: {why[0]}'] if why else []; out.append('\n' if why else new)
    return ''.join(out), bad


def said_times(times):
    """[2] -> 'the 2nd time'"""
    if times == 'last':
        return 'the last time'
    names = [f'{n}{"th" if 10 < n % 100 < 14 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")}' for n in times]
    return f'the {" and ".join([", ".join(names[:-1])] * (len(names) > 1) + names[-1:])} time'


def take(said, systems, out):
    """what the user wrote about the playing order, in the forms questions.md gives:
        repeat 113-120 x3                                            (第 113-120 小節奏 3 次)
        after bar 72 go back to bar 10, stop at bar 49               (第 72 小節後回到第 10 小節，停在第 49 小節)
        after bar 40 go back to bar 1, after bar 20 go to bar 41     (第 40 小節後回到第 1 小節，第 20 小節後跳到第 41 小節)
    'with repeats' (照反覆) behind a jump: the repeats are taken again after it. 'after bar 72 no jump' (第 72 小節後不跳)
    takes a jump back.
        bars 36-45 are the first ending                              (第 36-45 小節是第一結尾)
        S sings bars 7-10 only the 2nd time                          (S 第 7-10 小節只在第 2 次唱)      also 'the last time' (最後一次);
    'S sings bars 7-10 every time' (每次都唱) takes it back.
    'bars 36-45 are no first ending' (不是第一結尾): the repeat that ends there has none. A bar is a number as counted here, or 'page 2 system 3 bar 1' (第 2 頁第 3 系統第 1 小節).
    What does not come about in the bars as they are played with all of this is not kept, and the reason is said (not_applied).
    -> ([understood], [what could not be placed], the answer without them)"""
    told, bad, at, tries = [], [], slots(systems), []
    number = lambda key: at.index(key) + 1

    def bars_of(what, *texts):
        got = [(None, None) if t is None else named(t, systems, at) for t in texts]
        why = [w for _, w in got if w]
        if why:
            bad.append(f'{what}: {"; ".join(why)}')
            return None
        return [k for k, _ in got]

    def times(m):
        what = ' '.join(m.group(0).split()); g = [x for x in m.groups() if x is not None]
        got = bars_of(what, g[0], g[1]); n = _ZH.get(g[2]) or int(g[2])
        if got is None:
            return ' '
        a, b = got
        if number(a) > number(b):
            bad.append(f'{what}: bar {number(b)} comes before bar {number(a)}'); return ' '
        if not 1 <= n <= MOST_TIMES:
            bad.append(f'{what}: a repeat is played 1 to {MOST_TIMES} times'); return ' '
        order = out.setdefault('order', {})
        order['times'] = [x for x in order.get('times') or [] if x['to'] != b] + [{'from': a, 'to': b, 'times': n}]
        told.append(f'bars {number(a)}-{number(b)} are played {n} time{"s" * (n != 1)} in all')
        return ' '

    def jump(m):
        what = ' '.join(m.group(0).split())
        got = bars_of(what, *m.groups()[:5])
        if got is None:
            return ' '
        after, to, stop, coda_from, coda_to = got; n = lambda key: number(key) if key else None
        why = ('it goes back to a bar that comes later' if n(to) > n(after) else
               'the bar it stops at comes before the bar it goes back to' if stop and not coda_to and n(stop) < n(to) else
               'the bar it leaves for the coda is not between the bar it goes back to and the bar it goes back from'
               if coda_from and not n(to) <= n(coda_from) <= n(after) else
               'the coda does not come after the bar it is reached from' if coda_to and n(coda_to) <= n(coda_from) else None)
        if why:
            bad.append(f'{what}: {why}'); return ' '
        repeats = bool(m.group(6)); x = dict(after=after, to=to, stop=stop, coda_from=coda_from, coda_to=coda_to, repeats=repeats)
        tries.append(('jumps', x, what, f'after bar {n(after)} back to bar {n(to)}' + (f', from bar {n(coda_from)} on to bar {n(coda_to)}' if coda_to else '')
                    + (f', and the piece ends with bar {n(stop)}' if stop else ', and on to the end') + '; after the jump '
                    + ('the repeats are taken again' if repeats else 'the repeats are not taken again (the convention; "with repeats" if they are)')))
        return ' '

    def no_jump(m):
        what = ' '.join(m.group(0).split()); got = bars_of(what, m.group(1))
        if got is None:
            return ' '
        order = out.get('order') or {}; left = [x for x in order.get('jumps') or [] if x['after'] != got[0]]
        if len(left) == len(order.get('jumps') or []):
            bad.append(f'{what}: no jump was given there'); return ' '
        order['jumps'] = left; told.append(f'no jump after bar {number(got[0])}')
        return ' '

    def ending(m):
        what = ' '.join(m.group(0).split()); g = m.groupdict(); a = g['first'] or g.get('one'); b = g['last'] or g.get('to') or a
        got = bars_of(what, a, b)
        if got is None:
            return ' '
        a, b = got
        if number(a) > number(b):
            bad.append(f'{what}: bar {number(b)} comes before bar {number(a)}'); return ' '
        tries.append(('endings', {'from': None if g['no'] else a, 'to': b}, what, f'the repeat that ends with bar {number(b)} has no first ending' if g['no'] else
                      (f'bars {number(a)}-{number(b)} are' if a != b else f'bar {number(b)} is') + ' the first ending, left out the last time'))
        return ' '

    def only(m):
        what = ' '.join(m.group(0).split()); g = m.groupdict(); a = g['lo'] or g['first']; b = g['hi'] or g.get('last') or a
        got = bars_of(what, a, b)
        if got is None:
            return ' '
        a, b = got; vs = [' '.join(v.split()) for v in re.split(r'\s*(?:\+|,|，|、|&|\band\b|和|與|跟)\s*', g['v']) if v]
        if number(a) > number(b):
            bad.append(f'{what}: bar {number(b)} comes before bar {number(a)}'); return ' '
        if g['n'] and re.search('(?i)last|最後', g['n']) and re.search(r'(?i)\d|first|second|third|fourth|[、,，和&]|\band\b', g['n']):
            bad.append(f'{what}: "the last time" is taken only by itself, not together with other times. Say every one by its number, the last one too '
                       '(where they are played 3 times: the 1st and 3rd time)'); return ' '
        n = None if g['all'] else 'last' if re.search('(?i)last|最後', g['n']) else \
            sorted({_NTHS.get(x.lower()) or _ZH.get(x) or int(x) for x in re.findall(r'(?i)\d+|first|second|third|fourth|[一二兩三四五六七八九十]', g['n'])})
        if n not in (None, 'last') and not 1 <= n[0] <= n[-1] <= MOST_TIMES:
            bad.append(f'{what}: the times are counted from 1 to {MOST_TIMES}'); return ' '
        bars = f'bars {number(a)}-{number(b)}' if a != b else f'bar {number(a)}'
        tries.append(('only', {'from': a, 'to': b, 'voices': vs, 'times': n}, what,
                      f'{", ".join(vs)}: {bars} ' + (f'only {said_times(n)} they are played; the other times there is silence in this voice' if n else 'every time they are played')))
        return ' '

    def put(kind, x):
        """x laid over what was said before; for a time to sing: what was said of these voices in any of these bars no longer holds"""
        order = out.setdefault('order', {}); key = {'jumps': 'after', 'endings': 'to'}.get(kind); old = order.get(kind) or []; left = [y for y in old if y[key] != x[key]] if key else []
        for y in old if kind == 'only' else ():
            rest = [v for v in y['voices'] if v not in x['voices']] if y['from'] in at and y['to'] in at and number(y['from']) <= number(x['to']) and number(x['from']) <= number(y['to']) else y['voices']
            left += [dict(y, voices=rest)] if rest else []
        order[kind] = left + ([x] if kind != 'only' or x['times'] else [])
    for pats, do in ((_ONLY, only), (_NO_JUMP, no_jump), (_JUMP, jump), (_TIMES, times), (_ENDING, ending)):
        for pat in pats:
            said = pat.sub(do, said)
    # the repeats are laid down; now the endings, which need them, then the jumps, and last who sings only some of the times
    for kind in ('endings', 'jumps', 'only'):
        these = [t for t in tries if t[0] == kind]; was = {k: list(v) for k, v in (out.get('order') or {}).items()}
        for _, x, *_ in these:
            put(kind, x)
        why = [not_applied(systems, out['order'], kind, x) for _, x, *_ in these]
        if any(why):                    # as if these had not been said
            out['order'] = was
            for (_, x, *_), no in zip(these, why):
                if not no:
                    put(kind, x)
        for (_, _, what, text), no in zip(these, why):
            (bad if no else told).append(f'{what}: {no}' if no else text)
    return told, bad, said


def not_applied(systems, order, kind, x):
    """why one thing said about the playing order does not come about as the bars are played with all of the order; None where it does.
    The same words as in the report (export.py), and what to say with it"""
    import questions
    if not all(s.get('repeats') for s in systems):          # no signs were read into these systems: nothing can be said (export.py needs them)
        return None
    said, one = said_order(order, systems)[0], said_order({kind: [x]}, systems)[0]; bars = questions.order_bars(systems, said)
    if kind == 'endings':
        no = endings_not_done(bars, one)
    else:
        played = bar_order(bars, said)
        no = not_done(played, one) if kind == 'jumps' else resting(played, one, x['voices'])[1] if x['times'] else []
    more = '. If they are repeated, say that with it in one answer: repeat A-B xN, with A and B the first and the last bar of the repeat, N how often it is played' if no and kind == 'only' else ''
    return no[0] + more if no else None


def undone(systems, order, voices):
    """what of the user's playing order does not come about, as the report says it (export.py). voices: the names of the voices there are"""
    if not order or not all(s.get('repeats') for s in systems):
        return []
    import leave_out, questions
    said, gone = said_order(order, systems); bars = questions.order_bars(systems, said); played = bar_order(bars, said)
    return gone + endings_not_done(bars, said) + not_done(played, said) + leave_out.not_done(bars, said) + resting(played, said, voices)[1]


_REST = [re.compile(r'(?i)(?<![A-Za-z])(?P<side>before|after)\s+(?P<bar>' + _BAR + r')\s*,?\s*(?:rest\s+(?:for\s+)?(?P<n>\d+)\s*bars?|(?P<n2>\d+)\s*bars?\s+(?:of\s+)?rest)(?![A-Za-z])'),
         re.compile(r'(?P<bar>' + _BAR + r')\s*[之以]?(?P<side>前|後)\s*[,，]?\s*休(?:息|止)?\s*(?P<n>\d+)\s*(?:個)?小節')]
_IS_REST = [re.compile(r'(?i)(?<![A-Za-z])(?P<bar>' + _BAR + r')\s+is\s+(?P<n>\d+)\s*bars?\s+(?:of\s+)?rest(?![A-Za-z])'),
            re.compile(r'(?P<bar>' + _BAR + r')\s*是\s*(?P<n>\d+)\s*(?:個)?小節(?:的)?休止')]


def take_rests(said, systems, out):
    """the bars of rest the user puts in:
        before bar 20 rest 16 bars          (第 20 小節前休 16 小節)      also 'after bar 20 rest 16 bars' (at the end of the piece)
        bar 20 is 16 bars of rest           (第 20 小節是 16 小節休止)    the bar read there is the sign itself
    0 takes them back. Kept in out["rests"]; the bars go on being counted as before until all of the answer is read
    (rests_done). -> ([understood], [what could not be placed], the answer without them)"""
    told, bad, at = [], [], slots(systems)

    def put(m):
        what = ' '.join(m.group(0).split()); g = m.groupdict(); n = int(g['n'] or g.get('n2')); key, why = named(g['bar'], systems, at)
        side = {'before': 'before', '前': 'before', 'after': 'after', '後': 'after'}[g['side'].lower()] if g.get('side') else 'is'
        why = why or (f'bar {at.index(key) + 1} is itself a bar of rest an answer put in' if re.search('[<>]', key) else
                      f'0 to {MOST_RESTS} bars of rest can be put in' if n > MOST_RESTS else None)
        if why:
            bad.append(f'{what}: {why}'); return ' '
        rests = out.setdefault('rests', {}); here = {k: v for k, v in (rests.pop(key, None) or {}).items() if k != side}
        if n:
            here[side] = n
        if here:
            rests[key] = here
        told.append((f'bar {at.index(key) + 1} is ' if side == 'is' else f'{side} bar {at.index(key) + 1}: ')
                    + (f'{n} bar{"s" * (n != 1)} of rest' if n else 'no bars of rest' if side != 'is' else 'a bar as it was read'))
        return ' '
    for pat in _IS_REST + _REST:
        said = pat.sub(put, said)
    return told, bad, said


def rests_done(fused, out, systems=False, counts=False):
    """count the bars anew after an answer about rests: the ranges of bars kept as numbers go with it. -> a line for the
    user, or None where nothing changed. systems: the same answer puts systems together or apart, counts: it gives a system another number of bars.
    How many bars there are then is only known when the systems are read again, so it is not said; with systems the ranges stay as they were
    given, and kept.check stops for them"""
    if systems:
        return None
    old = slots(fused['systems']); new = slots(with_rests(fused, out)['systems'])
    if old == new:
        return None
    for v in (out.get('voices') or {}).values():
        if v.get('bars'):
            v['bars'] = recount(v['bars'], old, new)
    if out.get('unpitched'):
        out['unpitched'] = ','.join(v + sep + recount(r, old, new) for v, sep, r in (x.partition(':') for x in out['unpitched'].split(',')))
    first = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
    return ('the bars are counted anew' + ('' if counts else f' from bar {first + 1} on: the piece now has {len(new)} bars (before: {len(old)})') + f'. {BY_THE_OLD}')


def rest_places(found, s):
    """Between which bars of a system the signs for several bars of rest stand (page_image.rest_signs of every staff). The engines
    leave such a bar out and the bar lines about it are not to be relied on: the place follows from where the notes and rests
    of the bars stand. found: [(staff, left, right)] -> [dict(col, side, signs, staves)], side as in answers.json "rests": 'before' bar
    col, 'after' the last one, or 'is': all that was read as bar col stands at the sign itself (its number read as notes)"""
    sp = s['staves'][0]['spacing']; at = []
    for c in range(s['ncol']):
        at.append([e['pos'][0] for st in s['staves'] for es in (BAR.adopted(st['bars'][c]), BAR.reading(st['bars'][c], 'homr')) for e in es or [] if e.get('pos')])
        if not at[-1] and s.get('extents'):
            at[-1] = [sum(s['extents'][c]) / 2]
    signs = []                  # one for the staves it stands on
    for k, a, b in sorted(found, key=lambda x: x[1]):
        if signs and a < signs[-1][1]:
            signs[-1][1] = max(b, signs[-1][1]); signs[-1][2].add(k)
        else:
            signs.append([a, b, {k}])
    out = []
    for a, b, on in signs:
        col, side = next(((c, 'is') for c, xs in enumerate(at) if xs and a - sp <= min(xs) and max(xs) <= b + sp), None) or \
            next(((c, 'before') for c, xs in enumerate(at) if xs and min(xs) > (a + b) / 2), None) or (s['ncol'] - 1, 'after')
        if out and (out[-1]['col'], out[-1]['side']) == (col, side):
            out[-1]['signs'] += 1; out[-1]['staves'] = max(out[-1]['staves'], len(on))
        else:
            out.append(dict(col=col, side=side, signs=1, staves=len(on)))
    return out


def rests_open(voices, systems, rests):
    """the signs for several bars of rest the user has not said a number for yet -> [(index of the system, the sign)]"""
    return [(si, r) for si, (s, v) in enumerate(zip(systems, voices['systems'])) for r in (v.get('evidence') or {}).get('rest_signs') or []
            if r['side'] not in ((rests or {}).get(f'p{s["page"]}.s{s["system"]}.b{r["col"]}') or {})]


def parts(ask, here, lines, filling=(), whole=False):
    """a question in the parts questions.md shows it in (questions.shown): what is asked, in one sentence; what was read here and why
    it is asked; the line or lines to fill in; what the letters in them stand for, and when no answer is needed. whole: nothing in the lines is
    left open, they are an answer as they stand: then they are shown to be copied, and the line to fill in is empty. The note of the
    question says the same in one piece, for the report and for the local model"""
    return dict(ask=ask, here=list(here), lines=['?'] if whole else list(lines), copy=list(lines) if whole else [], filling=list(filling))


def rests_asked(voices, systems, rests):
    """the questions about them"""
    qs = []; no = numbers(systems)
    for si, r in rests_open(voices, systems, rests):
        s = systems[si]; n = no[si][r['col']]; many = r['signs'] > 1
        answer = f'bar {n} is N bars of rest' if r['side'] == 'is' else f'{r["side"]} bar {n} rest N bars'
        there = (f'{r["signs"]} signs for several bars of rest (thick lines with a number over each) stand' if many else
                 'A sign for several bars of rest (a thick line with a number over it) stands') \
            + (f' where bar {n} was read' if r['side'] == 'is' else f' {r["side"]} bar {n}') \
            + (f', on {r["staves"]} of {len(s["staves"])} staves' if r['staves'] < len(s['staves']) else '') + '.'
        early, unread = 'These bars are not in the files: everything behind them comes too early.', 'The number is not read by this program.'
        then = f'The bars behind it are then counted {"N - 1" if r["side"] == "is" else "N"} higher'
        qs.append(dict(kind='bars of rest', system=si, page=s['page'], bar=n,
                       note=f'{there} {early} {unread} '
                            + (f'Add the numbers up and answer "{answer}"' if many else f'Answer "{answer}", with N the number printed over it')
                            + f'. {then}; all bar numbers in one answer are those of the list above. {COUNTED}',
                       parts=parts('How many bars of rest are printed there?', [there, early, unread], [answer],
                                   ['N: the numbers printed over the signs, added up.' if many else 'N: the number printed over the sign.', f'{then}.',
                                    'If there is no such sign in the picture, no answer is needed.'])))
    return qs


def said_order(order, systems):
    """answers.json "order" as indices of the bars -> (dict(times=[(first, last, times)], jumps=[...], endings=[(first or None, last)], only=[dict(from, to, voices, times)], left_out=[(first, last)]),
    [what no longer fits the bars as they are read now])"""
    at = {k: i for i, k in enumerate(slots(systems))}; bad = []; said = dict(times=[], jumps=[], endings=[], only=[], left_out=[])
    signs = {}          # the bar that is the sign of a rest -> the last bar of that rest
    for s in systems:
        for c in s.get('rests') or {}:
            sign = put_in(s, c)[2]; place = f'p{s["page"]}.s{s["system"]}.b{c}'
            if sign:
                signs[place] = f'{place}>{sign - 1}' if sign > 1 else place
    for kind in ('times', 'jumps', 'endings', 'only', 'left_out'):
        for x in (order or {}).get(kind) or []:
            keys = {k: v for k, v in x.items() if k not in ('times', 'repeats', 'voices') and v}
            for k in ('after' if kind == 'jumps' else 'to', 'stop', 'coda_from'):      # what ends with the sign of a rest ends with its last bar
                if keys.get(k) in signs:
                    keys[k] = signs[keys[k]]
            gone = [v for v in keys.values() if v not in at]
            if gone:
                bad.append(f'the answer about the playing order at {", ".join(gone)} is not applied: there is no such bar as the pages are read now')
            elif kind == 'times':
                said['times'].append((at[keys['from']], at[keys['to']], x['times']))
            elif kind == 'only':
                said['only'].append(dict(x, **{k: at[v] for k, v in keys.items()}))
            elif kind == 'left_out':
                said['left_out'].append((at[keys['from']], at[keys['to']]))
            elif kind == 'endings':
                said['endings'].append((at[keys['from']] if 'from' in keys else None, at[keys['to']]))
            else:
                said['jumps'].append(dict({k: at[v] for k, v in keys.items()}, repeats=x.get('repeats', False)))
    return said, bad


def repeats_set(bars, said):
    """the repeats the user gave a number of times, marked in the bars like the ones read: their ends, how often"""
    for a, b, n in (said or {}).get('times') or []:
        bars[a]['repeat_start'] = bars[a]['repeat_start'] or n > 1
        bars[b].update(repeat_end=n > 1, times=n, back=a)


def goes_back_to(bars, i):
    """the bar the repeat that ends with bar i goes back to: the one the user named, or the last sign before it, or the
    beginning of the piece"""
    return bars[i].get('back', max([k for k in range(i + 1) if bars[k]['repeat_start']] or [0]))


def no_ending(bars, a, b):
    """why bars a to b cannot be the first ending the user says they are; None where they can"""
    if not bars[b]['repeat_end']:
        return f'no repeat ends with bar {b + 1} (repeat A-{b + 1} x2 says so, with A its first bar)'
    if any(x['repeat_end'] for x in bars[a:b]):
        return 'another repeat ends inside them'
    if a <= goes_back_to(bars, b):
        return f'the repeat goes back to bar {goes_back_to(bars, b) + 1}, and nothing of it would be left to be repeated'
    return None


def endings_not_done(bars, said):
    """the first endings of the user's answer that do not fit the bars, said for the report"""
    return [f'bars {a + 1}-{b + 1} are not taken as a first ending: {why}' if a is not None else f'bar {b + 1}: {why}'
            for a, b in (said or {}).get('endings') or []
            for why in [no_ending(bars, a, b) if a is not None else None if bars[b]['repeat_end'] else f'no repeat ends with bar {b + 1}, so it has no first ending to leave out'] if why]


def first_endings(bars, said=None):
    """mark the bars of the first endings (rules: first-ending). A first ending is the bar or bars under a bracket numbered 1 that
    close with a repeat sign; a bracket seen anywhere else is not one (the engines take other lines for brackets). It never
    begins where the repeat begins, at its sign or at the first bar of the piece: nothing would be left to be repeated.
    What the user says about the ending of a repeat stands (said: said_order), where it fits the bars"""
    told = {b: a for a, b in (said or {}).get('endings') or [] if a is None or not no_ending(bars, a, b)}
    for b, a in told.items():
        for x in bars[a:b + 1] if a is not None else []:
            x['ending'] = 1
    if not rules.on('first-ending'):
        return
    whole = lambda j: j == 0 or bars[j]['repeat_start']
    for i, b in enumerate(bars):
        if b['repeat_end'] and i not in told:
            near = itertools.takewhile(lambda j: sum(not x.get('put_in') for x in bars[j:i + 1]) <= rules.value('first-ending', 'longest'), range(i, -1, -1))
            for j in near:
                if j < i and (bars[j]['repeat_end'] or bars[j + 1]['repeat_start']):
                    break
                if '1' in bars[j]['ending_starts'] and not whole(j):
                    for x in bars[j:i + 1]:
                        x['ending'] = 1
                    break
            else:
                # no bracket 1 was read, but a bracket 2 begins right after the repeat sign: there is no second ending
                # without a first, and the first ends at the sign. Its beginning is not known: the one bar is taken.
                if i + 1 < len(bars) and '2' in bars[i + 1]['ending_starts'] and not whole(i):
                    b['ending'] = 1
    lengthen(bars, said)


def begins_system(bars, k):
    """whether bar k is the first bar read in its system (bars of rest an answer put in before it do not count)"""
    return not any((x['page'], x['system']) == (bars[k]['page'], bars[k]['system']) and not x.get('put_in') for x in bars[:k])


def endings_open(bars, said=None):
    """The first endings of which only the last bar is taken, while a bracket numbered 1 was read at the first bar of a system inside the same
    repeat (rules: ending-start-asked): the ending may begin there. Most such brackets are not there, so nothing is taken from them.
    bars: as first_endings leaves them. Not where the user has said what the ending is.
    -> [(the bar taken, [the bars of the brackets])], from 0"""
    out, told = [], {b for _, b in (said or {}).get('endings') or []}
    for i, b in enumerate(bars if rules.on('ending-start-asked') else []):
        if not b['repeat_end'] or b.get('ending') != 1 or i in told or i and bars[i - 1].get('ending') == 1:
            continue
        inside = itertools.takewhile(lambda k: not bars[k]['repeat_end'], range(i - 1, goes_back_to(bars, i), -1))
        at = [k for k in inside if '1' in bars[k]['ending_starts'] and begins_system(bars, k)]
        if at:
            out.append((i, at[::-1]))
    return out


def endings_asked(bars, said, systems):
    """the questions about them, one for each repeat, with the picture of the system of the nearest bracket: where the ending begins is left open"""
    qs = []; at = slots(systems); of = {f'p{s["page"]}.s{s["system"]}': i for i, s in enumerate(systems)}
    nth = lambda si: [i for i, s in enumerate(systems) if s['page'] == systems[si]['page']].index(si) + 1
    for i, ks in endings_open(bars, said):
        si = of[at[ks[-1]].split('.b')[0]]; many = len(ks) > 1
        places = ' and '.join(f'bar {k + 1} (page {systems[x]["page"]} system {nth(x)}, its first bar)' for k in ks for x in [of[at[k].split('.b')[0]]])
        here = [f'The repeat that ends with bar {i + 1} has a first ending. The files take bar {i + 1} alone for it.',
                f'{"Brackets" if many else "A bracket"} numbered 1 {"were" if many else "was"} also read earlier in this repeat, at {places}.',
                'This program often reads such a bracket at the beginning of a line where none is printed.']
        answer, letter = f'bars A-{i + 1} are the first ending', 'A: the first bar under the bracket numbered 1 (please look on the page).'
        none = f'If only bar {i + 1} is under it, no answer is needed.'
        qs.append(dict(kind='playing order', system=si, page=systems[si]['page'], bar=ks[-1] + 1,
                       note=f'{" ".join(here)} If the first ending begins before bar {i + 1}, answer "{answer}". {letter} {none} {COUNTED}',
                       parts=parts(f'Where does the first ending before the repeat sign of bar {i + 1} begin?', here, [answer], [letter, none])))
    return qs


def longer_endings(bars, said=None):
    """The first endings that may begin earlier than the program takes them to: inside the same repeat, before the bar taken, another
    bracket numbered 1 was read, and not at the first bar of a system, where the engines see many that are not there (rules:
    ending-longer). Not where the user has said what the ending is. -> [dict(first, last: the bars taken by first-ending, from 0;
    others: the bars of the other brackets, the nearest first; taken: the bar the ending is played from instead, where there is
    one other bracket only (lengthen))]"""
    out = [b['lengthened'] for b in bars if b.get('lengthened')]; told = {b for _, b in (said or {}).get('endings') or []}
    for i, b in enumerate(bars if rules.on('ending-longer') else []):
        if not b['repeat_end'] or b.get('ending') != 1 or i in told:
            continue
        j = i
        while j and bars[j - 1].get('ending') == 1 and not bars[j - 1]['repeat_end']:
            j -= 1
        others = []
        for k in range(j - 1, goes_back_to(bars, i), -1):
            if bars[k]['repeat_end']:
                break
            if '1' in bars[k]['ending_starts'] and not begins_system(bars, k):
                others.append(k)
        if others:
            out.append(dict(first=j, last=i, others=others))
    return sorted(out, key=lambda x: x['last'])


def lengthen(bars, said=None):
    """play the first endings from the other bracket where longer_endings names one: a bracket printed in two pieces is read as two. Where
    it names several nothing says which of them it is: those stay as they are taken, and are only listed"""
    for x in longer_endings(bars, said):
        if len(x['others']) == 1:
            x['taken'] = x['others'][0]; bars[x['last']]['lengthened'] = x
            for b in bars[x['taken']:x['first']]:
                b['ending'] = 1


def said_longer(x):
    """a first ending that may be longer, for the review list and the report"""
    first, last, others = x['first'] + 1, x['last'] + 1, [k + 1 for k in x['others']]
    taken = f'bars {first}-{last} are' if last > first else f'bar {last} is'
    if 'taken' in x:
        return (f'bars {x["taken"] + 1}-{last} are played as the first ending: a bracket numbered 1 was read at bar {x["taken"] + 1} and another at bar {first}, '
                f'inside the same repeat, and they are taken for one printed in two pieces. If that is not right, answer "{taken} the first ending" '
                f'(the bars from {x["taken"] + 1} to {first - 1} are then played every time) or "{taken} no first ending"')
    return (f'{taken} taken as the first ending; another bracket numbered 1 was read at bar {" and at bar ".join(map(str, others))}, inside the same repeat. '
            f'If the first ending begins there, the bars from there to bar {first - 1} are played once too often. Then answer '
            + ' or '.join(f'"bars {k}-{last} are the first ending"' for k in others) + '; if it does not, no answer is needed')


def most_steps(bars, said=None):
    """the most steps bar_order can need, from the bars and the answer alone. Between two moves to another bar every step
    is at a later bar, so there are at most as many steps as bars. A repeat sign sends back one time less than it is
    played; the count begins again at most once for each jump; a jump moves once, and once more to its coda"""
    jumps = len((said or {}).get('jumps') or [])
    back = sum(max(0, b.get('times', 2) - 1) for b in bars if b['repeat_end'])
    return rules.value('order-bound', 'steps') * len(bars) * ((jumps + 1) * back + 2 * jumps + 1)


def bar_order(bars, said=None, cut=None):
    """indices of the bars in playing order: repeats, first endings (played every time but the last), and the jumps
    the user wrote out. A jump is taken once, when the repeats that end at its bar are done; on the way from the
    bar it goes back to, repeats are not taken again and first endings are left out (the convention), unless the user
    says so. The convention holds up to the bar jumped from, or to the coda: what comes after is new.
    An order that takes more steps than it can need goes round in a circle: it is stopped there, and cut (a list) gets
    the index of the bar it stopped at.
    The bars the user leaves out (leave_out.mark) are passed over every time"""
    jumps = list((said or {}).get('jumps') or [])
    order, i, start, played = [], 0, 0, collections.Counter()
    now, free = None, True          # the jump under way; whether repeats are taken
    again = lambda e: free and played[e] < bars[e].get('times', 2) - 1
    most, steps = most_steps(bars, said), 0
    while i < len(bars):
        steps += 1
        if steps > most:
            if cut is not None:
                cut.append(i)
            break
        b = bars[i]
        if b['repeat_start']:
            start = i
        if b.get('ending') == 1:
            e = i
            while not bars[e]['repeat_end'] and e + 1 < len(bars) and bars[e + 1].get('ending') == 1:
                e += 1
            if bars[e]['repeat_end'] and not again(e):
                i = e + 1               # the last time: past the first ending
                continue
        order.append(i)
        if b['repeat_end'] and again(i):
            played[i] += 1; i = b.get('back', start)
            continue
        if now and now.get('stop') == i and (now.get('coda_to') is None or now.get('left')):
            break
        if now and now.get('coda_from') == i and not now.get('left'):
            now['left'] = True; free = True; i = start = now['coda_to']
            continue
        if now and now['after'] == i:
            free = True
        jump = next((j for j in jumps if j['after'] == i), None)
        if jump:
            jumps.remove(jump); now = dict(jump); free = jump['repeats']; i = jump['to']
            start = max([k for k in range(i + 1) if bars[k]['repeat_start']] or [0])
            if free:
                played.clear()
            continue
        i += 1
    return [i for i in order if not bars[i].get('left_out')]


def not_done(order, said):
    """what of the user's playing order the bars did not come to: a jump from a bar never played, a stop never met"""
    out = []
    for j in (said or {}).get('jumps') or []:
        if j['after'] not in order:
            out.append(f'the jump after bar {j["after"] + 1} is not taken: that bar is not played')
        elif j.get('stop') is not None and order[-1] != j['stop'] and j is said['jumps'][-1]:
            out.append(f'the end at bar {j["stop"] + 1} is not reached (it stands in a first ending, or another jump leads past it)')
    return out


def singers(name, voices):
    """the voices of the files a name in an answer speaks of: that voice, or its numbered parts (S: S1, S2)"""
    return [v for v in voices if v == name or re.fullmatch(re.escape(name) + r'\d+', v)]


def passes(order, a, b):
    """which time each played bar of bars a to b belongs to: [(position in the playing order, time from 1)]. A time begins where the
    order comes into these bars, or goes back inside them. The bars are not counted one by one: a first ending is left out the last
    time, so its only time would be its last"""
    out, n = [], 0
    for p, i in enumerate(order):
        if a <= i <= b:
            n += p == 0 or not a <= order[p - 1] <= b or i <= order[p - 1]
            out.append((p, n))
    return out


def resting(order, said, voices):
    """what the user said is sung only some of the times -> ({voice: the positions of the playing order at which it rests}, [what of
    it does not come about])"""
    out, bad = collections.defaultdict(set), []
    for x in (said or {}).get('only') or []:
        turns = passes(order, x['from'], x['to']); last = turns[-1][1] if turns else 0; on = {last} if x['times'] == 'last' else set(x['times'])
        what = f'{", ".join(x["voices"])}, bars {x["from"] + 1}-{x["to"] + 1} only {said_times(x["times"])}'
        gone = [v for v in x['voices'] if not singers(v, voices)]
        if gone:
            bad.append(f'{what}: there is no voice {", ".join(gone)} (voices: {", ".join(voices)})')
        if not on & {n for _, n in turns}:
            bad.append(f'{what}: these bars are played {last} time{"s" * (last != 1)}; the voices sing them each time'); continue
        for v in x['voices']:
            for w in singers(v, voices):
                out[w] |= {p for p, n in turns if n not in on}
    return dict(out), bad


def spans(order):
    """[0, 1, 2, 1, 2, 3] -> '1-3, 2-4': the bars as they are played, counted from 1"""
    runs = []
    for i in order:
        if runs and i == runs[-1][1] + 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    return ', '.join(f'{a + 1}-{b + 1}' if b > a else f'{a + 1}' for a, b in runs)


# ---- the words on the pages

_N = {w: n for ws, n in (('two', 2), ('three', 3), ('four', 4), ('five', 5), ('six', 6), ('seven', 7), ('eight', 8), ('nine', 9), ('ten', 10),
                         ('third 3rd', 3), ('fourth 4th', 4), ('fifth 5th', 5), ('sixth 6th', 6)) for w in ws.split()}
# "three times", "4 times", "3rd time": how often a repeat is played. Not "3x" or "x 4" (on 001-121 these were lyrics and
# notes read as text), nor "2nd time only", which changes who sings and not how often.
# "repeat 2 times" has two meanings, 2 times in all or 2 more after the first (036 and 037 print it where the full score of
# the same piece, 033, has "three times through"), so both are put to the user.
TIMES_WORDS = re.compile(r'(?i)(?<![A-Za-z0-9])(?:(' + '|'.join(rules.words('direction-order', 'numbers')) + r')\s+times|(' + '|'.join(rules.words('direction-order', 'nth')) + r')\s+time)(?![A-Za-z])')
# "2nd time only", "2x only", "only the last time": who sings, some of the times. "for rehearsal only" is none
ONLY_WORDS = re.compile(r'(?i)(?<![A-Za-z0-9])(?:(?P<n>' + '|'.join(rules.words('direction-only', 'before')) + r')\s*(?:time)?\s*only|only\s+(?:for\s+|on\s+)?(?:the\s+)?(?P<m>' + '|'.join(rules.words('direction-only', 'after')) + r')\s+time)(?![A-Za-z])')


_HAN = '\u3040-\u30ff\u4e00-\u9fff\uff11-\uff19'


def _ways(name):
    """the ways to print one kind of such words (rules.py, direction-only) as one pattern; which time it is stands in a group n0, n1 ..."""
    out = []
    for i, w in enumerate([w for n in (name, f'{name}, unverified') if ('direction-only', n) in rules.WORDS for w in rules.words('direction-only', n)]):
        w = w.replace('{n}', f'(?P<n{i}>' + '|'.join(rules.words('direction-only', 'nth')) + ')').replace('{x}', f'n{i}')
        # between Han characters and kana the text reading may put blanks
        out.append(re.sub(f'(\\[[^\\]]*[{_HAN}][^\\]]*\\]|[{_HAN}])(\\?)?', lambda m: f'(?:{m.group(1)}\\s*)' + (m.group(2) or ''), w))
    return re.compile(r'(?i)(?<![A-Za-z0-9])(?:' + '|'.join(out) + r')(?![A-Za-z])')


MORE_WORDS = [(k, _ways(k)) for k in ('rests', 'that time', 'on the repeat', 'after the jump', 'every time', 'that time, alone')]
_NTH_OF = {w: n for ws, n in (('first ist lst prima ersten premiere première 一', 1), ('second seconda zweiten deuxieme deuxième seconde 二 兩 两', 2),
                              ('third terza dritten troisieme troisième 三', 3), ('fourth 四', 4), ('last ultima letzten derniere dernière 最後', 'last')) for w in ws.split()}


def _nth(text):
    """which time a word names: 1 ... 9, 'last', or None where it was read as something else"""
    t = re.sub(r'\s?x$', '', text.lower().strip())
    return _NTH_OF.get(t) or (int(t[0]) if t[0].isdigit() else None)


# D.S. and D.C. only together with where they end: a note is easily read as "dS"
JUMP_WORDS = re.compile(r'(?i)(?<![A-Za-z])(' + '|'.join(rules.words('direction-order', 'jumps')) + r')\s+al\s+(fine|coda)(?![A-Za-z])')
# the same with the D not read, and the words written out with no end read behind them
JUMP_CUT = re.compile(r'(?i)(?<![A-Za-z.])(' + '|'.join(rules.words('direction-order', 'jumps, first letter lost')) + r')\s+al\s+(fine|coda)(?![A-Za-z])')
JUMP_ALONE = re.compile(r'(?i)(?<![A-Za-z])(' + '|'.join(rules.words('direction-order', 'jumps, written out')) + r')(?![A-Za-z])()')


def _on_a_line(ws, line):
    h = max(1.0, max(w[5] - w[3] for w in ws)); y = [(w[3] + w[5]) / 2 for w in ws]
    return max(y) - min(y) < line * h


def _beside(ws, words, line):
    """whether another word stands on the line of these, nearer than two of their heights"""
    h = max(1.0, max(w[5] - w[3] for w in ws)); y = (min(w[3] for w in ws) + max(w[5] for w in ws)) / 2; a, b = min(w[2] for w in ws), max(w[4] for w in ws)
    return any(re.search(r'[^\W\d_]{2}', v[0]) and v not in ws and abs((v[3] + v[5]) / 2 - y) < line * h and max(v[2] - b, a - v[4]) < rules.value('direction-only', 'alone') * h for v in words)


def verses(words_by_page, systems):
    """the numbers of verses under the staves (rules: verses-numbered): [dict(kind 'verses', page, system, staff, numbers, text)]. They are looked for in the
    text of the page and in the lyrics of the staff, where those were read; whether the staff sings and whether a repeat is read there is for verses_open"""
    out = []; number = lambda text: int(m.group(1)) if (m := re.fullmatch(r'(\d{1,2})\.', text)) else None
    for si, s in enumerate(systems):
        below = min((o['staves'][0]['top'] for o in systems[si + 1:] if o['page'] == s['page'] and o.get('staves')), default=None)
        for k, st in enumerate(s.get('staves') or []):
            lo, hi, sp = st['bottom'], s['staves'][k + 1]['top'] if k + 1 < len(s['staves']) else below, st['spacing']
            at = [(w[2], (w[3] + w[5]) / 2, number(w[0])) for w in words_by_page.get(s['page']) or [] if number(w[0]) and lo < (w[3] + w[5]) / 2 and (hi is None or (w[3] + w[5]) / 2 < hi)]
            read = st.get('lyric_text') or {}
            at += [(x['x0'], sum(band) / 2, number(x['text'])) for band, line in zip(read.get('bands') or [], read.get('lines') or []) for x in line or [] if number(x['text'])]
            best, left = [], None
            for x0, _, _ in at:
                n = list(dict.fromkeys(v for _, v in sorted({(round(y / sp), v) for x, y, v in at if abs(x - x0) < rules.value('verses-numbered', 'left') * sp})))
                if len(n) > max(1, len(best)) and n[0] in (1, 2) and n[1] - n[0] in (1, 2) and n == sorted(n):
                    best, left = n, x0; high = {v: y / sp for x, y, v in at if abs(x - x0) < rules.value('verses-numbered', 'left') * sp}
            if best:        # the bar they stand in: that of the notes behind them, whose first may lie a little to the right of them
                col = max([c for c, (a, _) in enumerate(s.get('extents') or []) if a <= left + rules.value('verses-numbered', 'before') * sp] or [0])
                out.append(dict(kind='verses', page=s['page'], system=si, staff=k, col=col, numbers=best, even=evenly(best, high), text=' '.join(f'{n}.' for n in best)))
    return out


def evenly(numbers, high):
    """whether the numbers stand as far below each other as they are apart, so that the last is the number of a verse too and not one of a page or a bar
    that stands further down. high: {number: its height}; a verse that was not read leaves a gap of its own height"""
    step = min((high[b] - high[a]) / (b - a) for a, b in zip(numbers, numbers[1:]))
    return all(abs(high[n] - high[numbers[0]] - (n - numbers[0]) * step) < rules.value('verses-repeated', 'even') * step for n in numbers)


def verses_open(directions, systems, voices, repeats, order):
    """the numbered verses under a sung staff of a system in which no repeat is read and of which the user has said nothing yet, one entry for a system"""
    out = {}; at = {k: i for i, k in enumerate(slots(systems))}
    said = [(at[x['from']], at[x['to']]) for x in (order or {}).get('times') or [] if x['from'] in at and x['to'] in at]
    for d in directions or []:
        if d['kind'] == 'verses' and voices['systems'][d['system']]['staves'][d['staff']]['role'] == 'voice':
            s = systems[d['system']]; bars = [at[f'p{s["page"]}.s{s["system"]}.b{c}'] for c in range(s['ncol'])]
            if not any(a <= bars[-1] and bars[0] <= b for a, b in [*repeats, *said]) and len(d['numbers']) > len(out.get(d['system'], d | dict(numbers=[]))['numbers']):
                out[d['system']] = d
    return [out[k] for k in sorted(out)]


def verses_repeated(directions, systems, voices, repeats, order):
    """the repeats under which more verses are numbered than the two times they are played, and of which the user has said nothing yet
    (rules: verses-repeated): [dict(page, system, text, first, last: bars from 0, times: the last verse, or None where the numbers do not say how often)]"""
    if not rules.on('verses-repeated'):
        return []
    at = {k: i for i, k in enumerate(slots(systems))}; found = collections.defaultdict(list)
    said = [(at[x['from']], at[x['to']]) for x in (order or {}).get('times') or [] if x['from'] in at and x['to'] in at]
    for d in directions or []:
        if d['kind'] == 'verses' and voices['systems'][d['system']]['staves'][d['staff']]['role'] == 'voice':
            s = systems[d['system']]; bar = at[f'p{s["page"]}.s{s["system"]}.b{d["col"]}']
            for a, b in repeats:
                if a <= bar <= b and not any(x <= b and a <= y for x, y in said):
                    found[a, b].append(d)
    out = []
    for (a, b), ds in sorted(found.items()):
        ns = {n for d in ds for n in d['numbers']}; most = max(ns)
        if most > 2:
            # only odd or only even verses stand there, the last number is out of line, or more than can be answered: how often it is sung is for the user to say
            sure = any(n + 1 in ns for n in ns) and most <= MOST_TIMES and any(d['even'] for d in ds if d['numbers'][-1] == most)
            out.append(dict(page=ds[0]['page'], system=ds[0]['system'], text=max(ds, key=lambda d: (d['numbers'][-1], len(d['numbers'])))['text'], first=a, last=b, times=most if sure else None))
    return out


def verses_repeated_asked(open_, systems):
    """the questions about them: one with the lines to copy, and one where the number is left open"""
    qs = []
    for xs in ([x for x in open_ if x['times']], [x for x in open_ if not x['times']]):
        if not xs:
            continue
        sure = bool(xs[0]['times']); lines = [f'repeat {x["first"] + 1}-{x["last"] + 1} x{x["times"] or "N"}' for x in xs]; many = len(xs) > 1
        here = [f'Numbered verses stand under the notes of a repeat, more than two: '
                + '; '.join(f'bars {x["first"] + 1}-{x["last"] + 1} (from page {x["page"]}), numbers read: {x["text"].rstrip(".")}' for x in xs) + '.',
                f'The files play {"these repeats" if many else "this repeat"} twice.', 'Some of the numbers may not have been read: please compare the last one with the page.' if sure else
                'The numbers do not say how often it is sung.']
        none = f'Without an answer {"they are" if many else "it is"} played twice.'; each = ' (one line for each)' if many else ''
        n = 'x and the number behind it: how often it is sung in all, once for each verse. Write another number if you sing fewer verses or the page has more.' if sure else \
            'N: how often it is sung in all, once for each verse.'
        qs.append(dict(kind='playing order', system=xs[0]['system'], page=xs[0]['page'],
                       note=f'{" ".join(here)} If all verses are sung, answer{each} {", ".join(chr(34) + x + chr(34) for x in lines)}. {n} {none} {COUNTED}',
                       parts=parts(f'Are all the verses of {"these repeats" if many else "this repeat"} sung?', here, lines, [n, none], whole=sure)))
    return qs


def verses_asked(open_, systems):
    """one question about them"""
    if not open_:
        return []
    at = slots(systems); first = lambda s: at.index(f'p{s["page"]}.s{s["system"]}.b0') + 1; d = open_[0]
    nth = lambda si: [i for i, s in enumerate(systems) if s['page'] == systems[si]['page']].index(si) + 1
    places = '; '.join(f'page {x["page"]} system {nth(x["system"])}, which begins with bar {first(systems[x["system"]])}: {x["text"]}' for x in open_)
    turns = ('If the passages are sung in turns (verse 1 in the first, verse 2 in the second, then verse 3 in the first again), it is one repeat over both: A is the first bar of the first passage, B the last bar of the second, '
             'N the number of verses of the first passage; and where the second passage has one verse fewer, a second line says so, "bars C-D are the first ending", with its first and last bar: they are left out the last time')
    there, now, none = f'Numbered verses stand under the notes ({places}) and no repeat sign was read there.', 'The files play these bars once.', 'Without an answer they are played once.'
    answer, many = 'repeat A-B xN', f'if all verses of one passage are sung before the next passage begins, one answer for each passage. {turns}' if len(open_) > 1 else ''
    return [dict(kind='playing order', system=d['system'], page=d['page'],
                 note=f'{there} {now} If they are sung once for each verse, answer "{answer}", with A the first and B the last bar that is sung again (please look on the page), and N the number of verses you sing'
                      f'{"; " + many if many else ""}. {none} {COUNTED}',
                 parts=parts('Are these bars sung once for each verse?', [there, now, none], [answer],
                             ['A and B: the first and the last bar that is sung again (please look on the page).', 'N: the number of verses you sing.', *([f'I{many[1:]}.'] if many else [])]))]


def _over(w, systems, page):
    """the system a word stands over, as a direction does: not further up than one stands over its first staff, and nearer to it
    than to the system above -> (index of the system, the bar its middle stands over) or None"""
    y, x = (w[3] + w[5]) / 2, (w[2] + w[4]) / 2
    for si, s in enumerate(systems):
        if s['page'] != page or not s.get('staves'):
            continue
        top, sp = s['staves'][0]['top'], s['staves'][0]['spacing']
        before = max([o['staves'][-1]['bottom'] for o in systems if o['page'] == page and o.get('staves') and o['staves'][-1]['bottom'] < top], default=None)
        if top - rules.value('direction-order', 'over') * sp < y < top - rules.value('direction-order', 'clear') * sp and (before is None or top - y < y - before):
            ext = s.get('extents') or []
            return si, max([c for c, (a, _) in enumerate(ext) if a <= x] or [0])
    return None


def _staff_under(w, systems, page):
    """the staff a word stands over, any of a system: the first one down the page from it, not further off than a direction stands -> (system, staff, bar)"""
    y, x = (w[3] + w[5]) / 2, (w[2] + w[4]) / 2
    under = [(st['top'], si, k) for si, s in enumerate(systems) if s['page'] == page for k, st in enumerate(s.get('staves') or []) if st['top'] - rules.value('direction-only', 'over') * st['spacing'] < y < st['top']]
    if not under:
        return None
    _, si, k = min(under)
    return si, k, max([c for c, (a, _) in enumerate(systems[si].get('extents') or []) if a <= x] or [0])


def printed(words_by_page, systems):
    """the words about the playing order on the pages: words_by_page {page: [(text, confidence, x0, y0, x1, y1)]} ->
    [dict(kind 'times' | 'jump' | 'fine', page, text, and times | to, then (None: not read) | system, col)]. 'Fine' is looked for only in a
    piece that prints a jump, over a system and with no other word beside it: a word of the lyrics it can be too."""
    out = []; order, only = rules.on('direction-order'), rules.on('direction-only')
    line, line_only = rules.value('direction-order', 'line'), rules.value('direction-only', 'line')
    for page, words in sorted(words_by_page.items()):
        text, first = '', []
        for w in words or []:
            first.append(len(text)); text += w[0] + ' '
        def of(m, start=None):
            return [w for w, a in zip(words, first) if a < m.end() and a + len(w[0]) > (m.start() if start is None else start)]
        for m in TIMES_WORDS.finditer(text) if order else ():
            if _on_a_line(of(m), line):
                n = (m.group(1) or m.group(2)).lower()
                again = m.group(1) and re.search(r'(?i)(?<![A-Za-z])repeat\s+$', text[:m.start()])
                again = again if again and _on_a_line(of(m, again.start()), line) else None
                out.append(dict(kind='times', page=page, text=(again.group(0) if again else '') + m.group(0), times=_N.get(n) or int(n),
                                **(dict(again=True) if again else {})))
        jumps = []
        for m in [m for pattern in (JUMP_WORDS, JUMP_CUT, JUMP_ALONE) for m in pattern.finditer(text)] if order else ():
            ws = of(m)
            if _on_a_line(ws, line) and not any(m.start() < b and a < m.end() for a, b in jumps):
                jumps.append((m.start(), m.end()))
                whole = (None, None, min(w[2] for w in ws), min(w[3] for w in ws), max(w[4] for w in ws), max(w[5] for w in ws))
                here = _over(whole, systems, page)
                out.append(dict(kind='jump', page=page, text=m.group(0), to='start' if re.match(r'(?i)(?:d\W*)?c|da\s', m.group(1)) else 'sign',
                                then=m.group(2).lower() or None, **(dict(system=here[0], col=here[1]) if here else {})))
        taken = []
        for kind, pattern in [('only', ONLY_WORDS), *MORE_WORDS] if only else ():
            for m in pattern.finditer(text):
                ws = of(m)
                if not _on_a_line(ws, line_only) or any(m.start() < b and a < m.end() for a, b in taken) or kind == 'that time, alone' and _beside(ws, words, line_only):
                    continue
                taken.append((m.start(), m.end()))
                here = _staff_under((None, None, min(w[2] for w in ws), min(w[3] for w in ws), max(w[4] for w in ws), max(w[5] for w in ws)), systems, page)
                n = next((_nth(x) for x in m.groupdict().values() if x), None)
                times = {'on the repeat': 2, 'after the jump': 'last', 'every time': 'every', 'that time, alone': _nth(m.group(0).split()[0]), 'rests': {1: 2, 2: 1}.get(n)}.get(kind, n)
                if here:
                    out.append(dict(kind='only', page=page, text=m.group(0).strip(), system=here[0], staff=here[1], col=here[2], times=times, **(dict(rests=n) if kind == 'rests' else {}),
                                    **(dict(bracket=True) if any(b in ws[0][0] for b in '(（') else {}), **({} if _beside(ws, words, line_only) else dict(alone=True))))
    out += verses(words_by_page, systems) if rules.on('verses-numbered') else []
    return out + (fines(words_by_page, systems) if any(d['kind'] == 'jump' for d in out) else [])


def fines(words_by_page, systems):
    """each Fine that stands over a system with no other word beside it, as printed gives them"""
    out = []
    for page, words in sorted(words_by_page.items()):
        for w in words or []:
            if not re.fullmatch(r'(?i)\W*fine\W*', w[0]):
                continue
            h = max(1.0, w[5] - w[3])
            beside = [v for v in words if v is not w and re.search(r'[^\W\d_]{2}', v[0]) and abs((v[3] + v[5]) / 2 - (w[3] + w[5]) / 2) < h
                      and max(v[2] - w[4], w[2] - v[4]) < rules.value('direction-order', 'alone') * h]
            here = _over(w, systems, page)
            if here and not beside:
                out.append(dict(kind='fine', page=page, text='Fine', system=here[0], col=here[1], box=[round(v) for v in w[2:6]]))
    return out


def fine_wanted(directions):
    """whether a jump is printed that ends at a Fine, or nothing read of where, and no Fine was read (rules: fine-again)"""
    return any(d['kind'] == 'jump' and d['then'] != 'coda' for d in directions) and not any(d['kind'] == 'fine' for d in directions)


def signs(boxes_by_page, systems):
    """the signs (segno) Audiveris read: {page: [(x0, y0, x1, y1)]} -> [dict(kind 'sign', page, text, box | system, col)], each at the bar it
    stands over; without system and col where it stands over none (rules: sign-read)"""
    out = []
    for page, boxes in sorted(boxes_by_page.items()):
        for box in sorted(boxes, key=lambda b: (b[1], b[0])):
            here = _over((None, None, *box), systems, page)
            out.append(dict(kind='sign', page=page, text='\U0001d10b', box=list(box), **(dict(system=here[0], col=here[1]) if here else {})))
    return out


COUNTED = 'Bars are counted by this program (the list above gives the first bar of every system) and can differ from the numbers printed in the score; ' \
          'a bar can also be named as "page 2 system 3 bar 1".'


def unanswered(directions, order):
    """the printed words the user has not said anything about yet"""
    done = {k for k, x in (('times', 'times'), ('jump', 'jumps')) if (order or {}).get(x)}
    return [d for d in directions or [] if d['kind'] in ('times', 'jump') and d['kind'] not in done]


def only_open(directions, systems, voices, repeats, order):
    """the printed words about who sings some of the times that the user has not said anything about yet: [(the words, the voices of that
    staff, the bar they stand at, the bar they may hold to, or None, what is printed at that end: 'words', 'repeat' or None)], bars from 0. Only an end
    that is printed is shown to the user (only-end); any other only tells which words belong together, being wrong too often. It is the bar of the next
    such words over the same staff (they stand again where it ends), or the one before where they name another time; else the end of
    the repeat. Staves with the same words over the same bars are one entry"""
    at = {k: i for i, k in enumerate(slots(systems))}; bar = lambda d: at[f'p{systems[d["system"]]["page"]}.s{systems[d["system"]]["system"]}.b{d["col"]}']
    found = []
    for d in directions or []:
        if d['kind'] == 'only':
            import questions
            vs = questions.role_at(voices['systems'][d['system']]['staves'][d['staff']], d['col'], systems[d['system']]['lengths'][d['col']])['voices']
            if vs and not any(b == bar(d) and v == vs for _, v, b in found):
                found.append((d, vs, bar(d)))
    said = [(at[x['from']], at[x['to']], x['voices']) for x in (order or {}).get('only') or [] if x['from'] in at and x['to'] in at]
    out, closed = [], set()
    for n, (d, vs, b) in enumerate(found):
        if n in closed or d['times'] == 'every' or any(lo <= b <= hi and set(vs) & {w for v in names for w in singers(v, vs)} for lo, hi, names in said):
            continue
        end = min([y for x, y in repeats if y >= b], default=None)
        i = min([i for i, (_, v, x) in enumerate(found) if x > b and v == vs and (end is None or x <= end)], key=lambda i: found[i][2], default=None)
        printed_end = None
        if rules.on('only-end') and d.get('alone') and 'rests' not in d and d['times']:
            closes = i is not None and found[i][0].get('bracket') and not d.get('bracket') and found[i][0]['times'] in (d['times'], None)
            printed_end = 'words' if closes else 'repeat' if end == b else None
        if i is not None:
            again = found[i][0]['times'] in (d['times'], None); end = found[i][2] - (not again); closed |= {i} if again else set()
        same = next((x for x in out if (x[0]['system'], x[0]['times'], x[2], x[3]) == (d['system'], d['times'], b, end)), None)
        if same:
            same[1].extend(v for v in vs if v not in same[1])
            if same[4] != printed_end:      # the staves do not show the same end: it is left open
                out[out.index(same)] = (*same[:4], None)
        else:
            out.append((d, list(vs), b, end, printed_end))
    return out


def only_asked(open_, systems):
    """the questions about them"""
    places = slots(systems); qs = []

    def said(i):
        m = re.match(r'p(\d+)\.s(\d+)\.b(\d+)', places[i]); page = int(m.group(1))
        return f'{i + 1} (page {page} system {[s["system"] for s in systems if s["page"] == page].index(int(m.group(2))) + 1} bar {int(m.group(3)) + 1})'
    for d, vs, b, end, shown in open_:
        n = d['times']; nth = said_times(n if n == 'last' else [n]) if n else 'the Nth time'; who = ', '.join(vs)
        then = f'If {who} should sing them only then' if 'rests' not in d else f'If {who} should rest there {said_times([d["rests"]]) if d["rests"] and d["rests"] != "last" else "that time"}' \
            + (' and the bars are played twice' if n else '')
        s_ = 's' * (len(vs) == 1); there, now = f'"{d["text"]}" is printed over the staff of {who} at bar {said(b)}.', 'The files sing these bars every time.'
        if shown:       # the end is printed: a line to copy
            answer = f'{who} sing{s_} bar{"s" * (end > b)} {b + 1}{f"-{end + 1}" * (end > b)} only {nth}'
            ends = f'Such words stand there again, in brackets, at bar {said(end)}: that is taken as the end.' if shown == 'words' else f'Bar {b + 1} is the last bar of the repeat: that is taken as the end.'
            none = f'Without an answer {who} sing{s_} {"these bars" if end > b else "this bar"} every time {"they are" if end > b else "it is"} played.'
            how = 'Where the words are only about how something is sung (a slide, a dynamic), no answer is needed. If it ends at another bar, write that bar in its place.'
            qs.append(dict(kind='playing order', system=d['system'], page=d['page'], note=f'{there} {now} {ends} {then}, answer "{answer}". {none} {how} {COUNTED}',
                           parts=parts(f'Are these bars sung by {who} only some of the times they are played?', [there, now, ends, none], [answer], [f'{then}, this is the line.', how], whole=True)))
            continue
        answer = f'{who} sing{s_} bars {b + 1}-M only {nth}'; what = '' if n else 'the number printed' if 'rests' not in d else 'the times it does sing'
        last = 'the last bar that is meant (the program cannot tell where it ends: please look on the page)'
        none = f'Without an answer {who} sing{s_} these bars every time they are played.'; how = 'Where the words are only about how something is sung (a slide, a dynamic), no answer is needed.'
        qs.append(dict(kind='playing order', system=d['system'], page=d['page'],
                       note=f'{there} {now} {then}, answer "{answer}"' + (f', with N {what}' if what else '') + f', with M {last}. {none} {how} {COUNTED}',
                       parts=parts(f'Are these bars sung by {who} only some of the times they are played?', [there, now, none], [answer],
                                   [f'{then}, this is the line.', *([f'N: {what}.'] if what else []), f'M: {last}.', how])))
    return qs


def asked(directions, systems, repeats, order):
    """the questions about the words found: one for how often a repeat is played, one for a jump. repeats: [(first bar,
    last bar)] as read, from 0"""
    qs = []; open_ = unanswered(directions, order); at = slots(systems)
    counts = [sum(sum(put_in(s, c)[:2]) + 1 for c in range(s['ncol'])) for s in systems]; firsts = [sum(counts[:i]) for i in range(len(systems))]
    where = lambda d: at.index(f'p{systems[d["system"]]["page"]}.s{systems[d["system"]]["system"]}.b{d["col"]}') + 1 if 'system' in d else None
    page_of = lambda i: next(s['page'] for s, a in zip(reversed(systems), reversed(firsts)) if a <= i)
    said = lambda ds: '; '.join(f'page {p}: ' + ', '.join(dict.fromkeys(f'"{d["text"]}"' for d in ds if d['page'] == p)) for p in dict.fromkeys(d['page'] for d in ds))
    times = [d for d in open_ if d['kind'] == 'times']
    if times:
        n = max(d['times'] for d in times); pages = {d['page'] for d in times}
        more = next((d for d in times if d.get('again')), None)
        near = [(a, b) for a, b in repeats if pages & set(range(page_of(a), page_of(b) + 1))] or [(a, b) for a, b in repeats if page_of(a) in {p + 1 for p in pages}]
        si = next((i for i, f in enumerate(firsts) if near and f <= near[0][0] < f + counts[i]), None)
        si = next((i for i, s in enumerate(systems) if s['page'] == times[0]['page']), 0) if si is None else si
        there = f'Words about how often something is played were read ({said(times)}).'
        now = f'The repeat of bars {", ".join(f"{a + 1}-{b + 1}" for a, b in near)} is played twice.' if near else 'No repeat was read there.'
        case = f'If {"this" if more else f"{n} times"} is meant for {"it" if len(near) == 1 else "one of them"}' if near else 'If a repeat is printed'
        times_ = 'N' if more else n         # two readings of the words: which one holds is not for the program to fill in
        answer = f'repeat {near[0][0] + 1}-{near[0][1] + 1} x{times_}' if near else f'repeat A-B x{times_}'
        also = f'N: how often it is played in all. "{more["text"]}" can mean {more["times"]} times in all, or {more["times"]} times more after the first, which is {more["times"] + 1}' if more else ''
        qs.append(dict(kind='playing order', system=si, page=systems[si]['page'],
                       note=f'{there} {now} {case}, answer "{answer}"' + ('' if near else ', with its first and last bar')
                            + (f'. {also}' if also else '') + f'; otherwise no answer is needed. {COUNTED}',
                       parts=parts('How often are these bars played?', [there, now], [answer],
                                   [f'{case}, this is the line.', *([] if near else ['A and B: its first and its last bar.']), *([f'{also}.'] if also else []), 'Otherwise no answer is needed.'], whole=bool(near) and not more)))
    for d in [d for d in open_ if d['kind'] == 'jump'][:1]:
        si = d.get('system', next((i for i, s in enumerate(systems) if s['page'] == d['page']), 0)); bar = where(d)
        fine = [f for f in directions if f['kind'] == 'fine']
        # a jump is taken at the end of a line of music; words that end before its last bar were set to the left of where they hold
        at_end = bar and d['col'] == systems[d['system']]['ncol'] - 1; first = str(bar) if at_end else 'A'
        sign = [f for f in directions if f['kind'] == 'sign'] if d['to'] == 'sign' else []
        # one sign, over a bar, and before the jump: else which bar it is stays for the user to say
        known = len(sign) == 1 and where(sign[0]) and (not bar or where(sign[0]) <= bar)
        back = '1' if d['to'] == 'start' else str(where(sign[0])) if known else 'N'
        end = str(where(fine[0])) if len(fine) == 1 else 'M'
        here = [f'"{d["text"]}" is printed' + (f' over bar {bar}' if bar else '') + '.', 'The files play the bars in the order they are printed and do not jump.',
                *[f'The sign (\U0001d10b) was read ' + (f'over bar {where(f)} (page {f["page"]}).' if where(f) else f'on page {f["page"]}, over no bar.') for f in sign],
                *([f'"Fine" was read over bar {where(f)} (page {f["page"]}).' for f in fine] if d['then'] != 'coda' else []), *(['Where it ends was not read.'] if d['then'] is None else [])]
        answer = f'after bar {first} go back to bar {back}, ' + (f'stop at bar {end}' if d['then'] != 'coda' else 'after bar X go to bar Y')
        letters = [*([] if at_end else [('A', 'the last bar before it goes back (please look on the page)' if bar else 'the bar it stands at')]), *([('N', 'the bar of the sign it goes back to')] if back == 'N' else []),
                   *([('M', 'the bar where Fine stands')] if d['then'] == 'fine' and end == 'M' else [('M', 'the bar where it ends then (where Fine stands, or the last bar)')] if d['then'] is None and end == 'M' else []),
                   *([('X', 'the last bar before the coda is taken'), ('Y', 'the first bar of the coda')] if d['then'] == 'coda' else [])]
        # where the program read what stands in the line, to be compared with the page
        looks = [dict(name=f'{name}: page {f["page"]}, bar {where(f)}', page=f['page'], box=f['box']) for name, fs in (('The sign', sign), ('Fine', fine if d['then'] != 'coda' else [])) for f in fs if where(f) and f.get('box')] if known or any(f.get('again') for f in fine) else []
        if looks:
            here.append(f'The program read {"these places; the pictures show each of them" if len(looks) > 1 else "this place; the picture shows it"}. Please compare {"them" if len(looks) > 1 else "it"} with the page.')
        after = 'After the jump repeats are not taken again and first endings are left out; write "with repeats" behind it if they are taken.'; none = 'If the files should not jump, no answer is needed.'
        qs.append(dict(kind='playing order', system=si, page=d['page'], above=True, **(dict(looks=looks) if looks else {}),
                       note=f'{" ".join(here)} To follow it, answer "{answer}"' + ''.join((' and ' if k == 'Y' else ', with ' if k in 'AN' else ', ') + f'{k} {v}' for k, v in letters) + f'. {after} {none} {COUNTED}',
                       parts=parts('Should the files follow this jump?', here, [answer], [*(f'{k}: {v}.' for k, v in letters), after, none], whole=not letters)))
    return qs
