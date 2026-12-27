"""How long a bar is, where the user says so; and the bars asked about because double whole notes (breves) may be printed in them.

An answer gives the length of any bar, for all staves of its system: "bar 12 is 3 beats long", "bars 12-13, 20 are 2.5 beats long",
"bar 12 is 6 eighth notes long". A beat is a quarter note, whatever the time signature. It is kept by place in answers.json:

  "lengths": {"p2.s1.b0": 8, "p2.s1.b3": "5/2"}

fuse.py takes it in place of the length the staves show, and chooses the reading of every staff by it. "bar 12 is as long as read" takes it back.

The bars asked about are twice as long as they are taken to be.
homr reads a breve as a whole note and Audiveris mostly reads nothing. Where most staves of a bar hold one, the bar is taken to be four
quarters long, though the staff that moves fills eight. Such bars are put to the user in one question (rules: breve-asked), and nothing is
changed without an answer. Where the answer says 8, a whole note alone in the bar is a breve (rules: breve, breve-answered). 4 is an answer too:
ordinary whole notes are printed, the bar stays as it is and is not asked about again."""
import re
from fractions import Fraction as F
import bars as BAR
import playing_order, rules, tempos
from said import number_words

LONG = 8            # quarters: a bar of double whole notes
READ = 4            # what a bar that is asked about is taken to be
LEAST, MOST, STEP = F(1, 2), F(16), F(1, 8)         # quarters: an eighth note at least, whole thirty-second notes
BEAT = 'A beat is a quarter note here, whatever the time signature: a bar of 6/8 is 3 beats long, one of 2/2 is 4.'


def _end(events):
    return max([F(e['onset']) + F(e['dur']) for e in events or []], default=F(0))


def _notes(events):
    return sum(not e['rest'] for e in events or [])


def _is_one(staff):
    """whether a staff's bar can hold a breve: homr reads one whole note or rest and nothing else, Audiveris no note"""
    h, a = BAR.reading(staff, 'homr') or [], BAR.reading(staff, 'audiveris') or []; whole = rules.value('breve', 'whole')
    return len(h) == 1 and F(h[0]['onset']) == 0 and F(h[0]['dur']) == whole == _end(BAR.adopted(staff)) and not _notes(a) and _end(a) in (0, LONG)


def found(systems):
    """the bars taken to be four quarters long in which a staff with two notes or more fills eight and every other staff that holds anything
    can hold a breve -> [(system, bar of the system)]"""
    out = []
    for si, s in enumerate(systems) if rules.on('breve-asked') and rules.on('breve') else ():
        for c in [c for c, L in enumerate(s.get('lengths') or []) if F(L) == rules.value('breve', 'whole')]:
            bars = [st['bars'][c] for st in s['staves'] if c < len(st.get('bars') or [])]
            filled = [_notes(BAR.adopted(b)) > 1 and _end(BAR.adopted(b)) == LONG for b in bars]; rest = [b for b, f in zip(bars, filled) if not f and _end(BAR.adopted(b))]
            if any(filled) and rest and all(map(_is_one, rest)):
                out.append((si, c))
    return out


def stays(staff):
    """whether a staff's bar holds one whole note that stays four quarters long in a bar given eight (rules: breve, breve-answered): one that homr
    did not read alone from the start of the bar, or in whose bar Audiveris reads a note"""
    ev, h, a = (r or [] for r in (BAR.adopted(staff), BAR.reading(staff, 'homr'), BAR.reading(staff, 'audiveris'))); whole = rules.value('breve', 'whole')
    alone = lambda r, *lengths: len(r) == 1 and not r[0]['rest'] and F(r[0]['onset']) == 0 and F(r[0]['dur']) in lengths
    return alone(ev, whole) and not (alone(h, whole, LONG) and not _notes(a) and rules.on('breve') and rules.on('breve-answered'))


def not_filled(ns, systems):
    """what the user is told about the bars given eight beats in which that is so ('' where there are none). ns: their numbers"""
    at = {n: (s, c) for s, row in zip(systems, playing_order.numbers(systems)) for c, n in enumerate(row)}; out = []
    for n in [n for n in ns if n in at]:
        s, c = at[n]; ks = [k + 1 for k, st in enumerate(s.get('staves') or []) if c < len(st.get('bars') or []) and stays(st['bars'][c])]
        out += [f'bar {n} (staff {listed(ks)} from the top)'] if ks else []
    return '' if not out else (f'in {", ".join(out)} the whole note stays 4 beats long, with silence behind it: Audiveris read a note there too, or homr did not read that note alone in the bar')


def beside(given, systems, left=()):
    """what the user is told where a bar next to one given eight beats was asked about and is still four beats long ('' where there is none): what runs over
    its end sounds into the bar behind it. given: the bars that have their length, left: those the user says are as long as read, by number"""
    no = playing_order.numbers(systems); xs = [n for n in (no[si][c] for si, c in found(systems)) if n not in given and n not in left and {n - 1, n + 1} & set(given)]; many = len(xs) > 1
    return '' if not xs else (f'bar{"s" * many} {listed(xs)}, next to {"them" if len(given) > 1 else "it"}, {"were" if many else "was"} asked about too and {"stay" if many else "stays"} 4 beats long, so notes that go on after '
                              f'the end sound into the bar behind and can cut its notes short. If double whole notes are printed there, say that {"they are" if many else "it is"} {LONG} beats long too')


def unfilled(ns, systems, lengths, kept=False):
    """what the user is told about the staves whose notes do not end where a bar they gave the length of ends ('' where there are none).
    kept: the fusion was made with these lengths, so what it kept counts; before that, a staff one of whose readings ends there is no matter"""
    at = {n: (s, c) for s, row in zip(systems, playing_order.numbers(systems)) for c, n in enumerate(row)}; slots = playing_order.slots(systems); out = []
    for n in [n for n in ns if n in at]:
        s, c = at[n]; L = F(lengths[slots[n - 1]]); ks = []
        for k, st in enumerate(s.get('staves') or []):
            b = st['bars'][c] if c < len(st.get('bars') or []) else None; read = [] if b is None else [r for r in (BAR.adopted(b), *(() if kept else (BAR.reading(b, 'homr'), BAR.reading(b, 'audiveris')))) if r]
            if any(map(_notes, read)) and L not in map(_end, read) and not (L == LONG and any(len(r) == 1 and _end(r) == rules.value('breve', 'whole') for r in read)):          # (that one: not_filled)
                ks.append(k + 1)
        out += [f'bar {n} (staff {listed(ks)} from the top)'] if ks else []
    return '' if not out else f'in {", ".join(out)} the notes that were read do not end where the bar ends now: please look at them on the page'


def listed(ns):
    """[4, 12, 13] -> '4, 12-13'"""
    out = []
    for n in sorted(ns):
        if out and out[-1][1] == n - 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ', '.join(str(a) if a == b else f'{a}-{b}' for a, b in out)


def alone(systems):
    """the bars taken to be four quarters long under a time signature of eight in which every staff with notes was read as one whole note (rules: breve-alone):
    [(system, bar of the system)]"""
    out, metre = [], None
    for si, s in enumerate(systems) if rules.on('breve-alone') and rules.on('breve') else ():
        for c, L in enumerate(s.get('lengths') or []):
            # (homr's is the usual length of its own bars, not a signature read on the page: metre_h in fuse.py; what leaving it out here would change was not measured)
            for t in [t for key in ('metre_a', 'metre_h') if (t := (s.get(key) or [None] * (c + 1))[c])]:
                metre = F(4 * t[0], t[1])
            read = [[e for e in BAR.adopted(st['bars'][c]) or [] if not e['rest'] and e['pitches']] for st in s.get('staves') or [] if c < len(st.get('bars') or [])]
            if metre == LONG and F(L) == rules.value('breve', 'whole') and any(read) and all(len(r) == 1 and F(r[0]['onset']) == 0 and F(r[0]['dur']) == F(L) for r in read if r):
                out.append((si, c))
    return out


def by_number(lengths, at, n):
    """the bars the user gave the length n (None: any), by number. at: the bars of the piece (playing_order.slots)"""
    return sorted(at.index(k) + 1 for k, v in (lengths or {}).items() if n in (None, F(v)) and k in at)


def beats(v):
    """8 -> '8 beats', "5/2" -> '2.5 beats'"""
    return f'{float(F(v)):g} beat{"s" * (F(v) != 1)}'


def asked(systems, lengths=None):
    """the question about them: one for the piece. The bars of found() are in a line to copy; those of alone() are listed for the user to look at.
    lengths: what the user said of bars before; one that is as long as read is not asked about again"""
    said = by_number(lengths, playing_order.slots(systems), READ); no = playing_order.numbers(systems)
    at, look = ([(i, c) for i, c in z if no[i][c] not in said] for z in (found(systems), alone(systems)))
    if not at and not look:
        return []
    si = min(at + look)[0]; ns, xs = ([no[i][c] for i, c in z] for z in (at, look)); all_ = sorted(ns + xs)
    bars = lambda z: f'bar{"s" * (len(z) > 1)} {listed(z)}'; these = lambda z: 'these bars' if len(z) > 1 else 'this bar'; many = len(ns) > 1
    sign = 'A double whole note (a whole note with one or two upright lines at each side) is read as a whole note by this program.'
    here = [f'In {bars(ns)} one staff fills {LONG} beats, and every other staff that is not empty was read as one whole note or rest (4 beats).'] if ns else []
    here += [f'In {bars(xs)} every staff with notes was read as one whole note (4 beats), and the time signature read there is {LONG} beats long.'] if xs else []
    here += [sign + ' ' + BEAT, f'The files take {these(all_)} to be 4 beats long' + (': the notes of the staff that moves run on into the next bar.' if ns and not xs else '.')]
    none = f'Without an answer {these(all_)} stay{"s" * (len(all_) == 1)} 4 beats long.'; own = f'bar N is {LONG} beats long'; answer = f'{bars(ns)} {"are" if many else "is"} {LONG} beats long'; fill, say = [], []
    if ns:
        fill.append(f'If double whole notes are printed in {"the bars it names" if xs and many else "the bar it names" if xs else "them" if many else "it"}, this is the line' + ('; leave out the bars where they are not' if many else '') + '.')
        say.append(f'If double whole notes are printed {"in " + bars(ns) if xs else "there"}, answer "{answer}".')
    if xs:
        fill.append(f'Please look at {bars(xs)} on the page: ordinary whole notes may be printed there. Where they are double whole notes, write "{own}", with N the number of the bar{"; one line for each" if len(xs) > 1 else ""}.')
        say.append(f'Please look at {bars(xs)} on the page: ordinary whole notes may be printed there. Where they are double whole notes, answer "{own}", with N the number of the bar.')
    plain = f'Where ordinary whole notes are printed, "bar N is {READ} beats long" says so: nothing changes in the files, and the bar is not asked about again.'; fill.append(plain); say.append(plain)
    return [dict(kind='bar length', system=si, page=systems[si]['page'], bar=all_[0], note=f'{" ".join(here)} {" ".join(say)} {none} {playing_order.COUNTED}', **(dict(look=xs) if xs else {}),
                 parts=playing_order.parts(f'Are double whole notes ({LONG} beats) printed in {these(all_)}?', here, [answer if ns else own], [*fill, none], whole=bool(ns)))]


_LIST = r'(?P<bars>\d+(?:\s*(?:-|–|to|到|至)\s*\d+)?(?:\s*(?:,|，|、|\band\b|和)\s*\d+(?:\s*(?:-|–|to|到|至)\s*\d+)?)*)'
_N = r'(?P<n>\d+(?:\.\d+)?(?:\s*/\s*\d+)?)'
_SAID = [re.compile(r'(?i)(?<![A-Za-z])bars?\s+' + _LIST + r'\s+(?:is|are)\s+' + _N + r'\s+(?P<unit>beats?|[A-Za-z♩♪][A-Za-z\s♩♪-]*?\s+notes?)\s+long(?![A-Za-z])'),
         re.compile(r'第\s*' + _LIST + r'\s*小節\s*(?:都)?是\s*' + _N + r'\s*(?P<unit>拍|個\s*[^\s\d，,。；;]{1,6}?音符)\s*長?(?!\s*[子的休])')]
_BACK = [re.compile(r'(?i)(?<![A-Za-z])bars?\s+' + _LIST + r'\s+(?:is|are)\s+as\s+long\s+as\s+read(?![A-Za-z])'),
         re.compile(r'第\s*' + _LIST + r'\s*小節\s*(?:的長度)?\s*照讀到的(?:長度)?')]


def take(said, systems, out):
    """what the user wrote about the length of bars:
        bars 12-13, 20 are 8 beats long       (第 12-13、20 小節是 8 拍): 2.5 and 5/2 are numbers too
        bar 12 is 6 eighth notes long         (第 12 小節是 6 個八分音符長)
        bar 12 is as long as read             (第 12 小節照讀到的長度): takes it back
    A bar given two lengths in one answer gets neither.
    -> ([understood], [what could not be placed], the answer without them)"""
    told, bad, at, given = [], [], playing_order.slots(systems), []; no = playing_order.numbers(systems)

    def one(m):
        what = ' '.join(m.group(0).split()); ns = []; L = None; why = None
        for a, b in re.findall(r'(\d+)(?:\s*(?:-|–|to|到|至)\s*(\d+))?', m.group('bars')):
            ns += range(int(a), int(b or a) + 1) if int(b or a) >= int(a) else [0]
        if m.groupdict().get('n'):
            unit = m.group('unit'); note = tempos.note_named(re.sub(r'^個\s*', '', unit)); each = F(1) if re.fullmatch(r'(?i)beats?|拍', unit) else tempos.NOTES[note] if note else None
            top, _, under = re.sub(r'\s', '', m.group('n')).partition('/')
            if each is None:
                why = f'the length is given in beats (quarter notes) or in notes of one kind: {", ".join(tempos.NOTES)}'
            elif under and not int(under):
                why = 'that is no length'
            else:
                L = F(top) / int(under or 1) * each
                why = None if LEAST <= L <= MOST and not L % STEP else f'a bar can be made {float(LEAST):g} to {float(MOST):g} beats long (a beat is a quarter note), in whole thirty-second notes'
        gone = [x for x in ns if not 1 <= x <= len(at)]; put_in = [x for x in ns if x not in gone and re.search('[<>]', at[x - 1])]
        why = f'no such bar in this piece (it has {len(at)} bars as counted here)' if gone else f'bar {put_in[0]} is itself a bar of rest an answer put in' if put_in else why
        bad.append(f'{what}: {why}') if why else given.append((what, ns, L)); return ' '
    for pat in _SAID + _BACK:
        said = pat.sub(one, said)
    of = {}
    for _, ns, L in given:
        for x in ns:
            of.setdefault(x, set()).add(L)
    for what, ns, L in given:
        two = [x for x in ns if len(of[x]) > 1]
        if two:
            bad.append(f'{what}: bar {two[0]} is given two lengths in this answer, and neither is used'); continue
        have = out.get('lengths') or {}; open_ = {no[i][c] for i, c in found(systems) + alone(systems)} - {x for x in ns if at[x - 1] in have}; name = f'bar{"s" * (len(ns) > 1)} {listed(ns)}'
        if L is None:
            back = [x for x in ns if at[x - 1] in have]
            if not back and not open_ & set(ns):
                bad.append(f'{what}: no length was given for it before, so there is nothing to take back'); continue
            for x in back:
                del have[at[x - 1]]
            for x in open_ & set(ns):           # one that is asked about: that is the answer
                out.setdefault('lengths', {})[at[x - 1]] = READ
            told.append(f'{name}: as long as read' + (', and not asked about again' if open_ & set(ns) else '')); continue
        for x in ns:
            out.setdefault('lengths', {})[at[x - 1]] = int(L) if L.denominator == 1 else str(L)
        by = lambda v: by_number(out['lengths'], at, v)
        notes = ((not_filled(ns, systems), beside(by(LONG), systems, [x for x in by(None) if x not in by(LONG)])) if L == LONG else ()) + (unfilled(ns, systems, out['lengths']),)
        told.append(f'{name}: {beats(L)} long' + (', and not asked about again' if L == READ and set(ns) <= open_ else '') + ''.join(f'. NOTE: {x}' for x in notes if x))
    return told, bad, said


def changed(before, after, systems):
    """what an answer changes, for the reply (was_is.py)"""
    a, b = (x.get('lengths') or {} for x in (before, after)); at = playing_order.slots(systems); by = {}
    for n, k in enumerate(at, 1):
        if a.get(k) != b.get(k):
            by.setdefault((a.get(k), b.get(k)), []).append(n)
    word = lambda v: 'as read' if v is None else f'{beats(v)} long'
    return [f'bar{"s" * (len(ns) > 1)} {listed(ns)}, length: {word(x)} -> {word(y)}' for (x, y), ns in by.items()]


def reported(lengths, at, systems):
    """the lines of report.md about them; at: the bars of the piece (playing_order.slots)"""
    of = {}; long_ = by_number(lengths, at, LONG); all_ = by_number(lengths, at, None)
    for n in all_:
        of.setdefault(F(lengths[at[n - 1]]), []).append(n)
    out = [f'- bar{"s" * (len(ns) > 1)} {listed(ns)}: {beats(L)}. "bar {ns[0]} is as long as read" takes it back for bar {ns[0]}.' for L, ns in of.items()]
    return out + [f'- {x[0].upper()}{x[1:]}.' for x in (not_filled(long_, systems), beside(long_, systems, [n for n in all_ if n not in long_]), unfilled(all_, systems, lengths, kept=True)) if x]


def in_words(form, said):
    """whether a length the local model wrote as a form is one it may write: 4 or 8, the two answers to the question about double whole notes, or
    a number of beats that stands in the user's own words"""
    beats_ = {F(x) for x in re.findall(r'(\d+(?:\.\d+)?)\s*(?:beats?\b|拍)', said)} | {F(n) for x in re.findall(r'(?i)([^\W\d_]+)\s+beats?\b|([一二兩三四五六七八九十]+)\s*拍', said) for w in x if w for n in number_words(w)}
    lengths = [(m.group('n'), m.group('unit')) for p in _SAID for m in p.finditer(form)]
    return not any(p.search(form) for p in _BACK) and all(re.fullmatch(r'(?i)beats?|拍', u) and re.fullmatch(r'\d+(?:\.\d+)?', n) and F(n) in {LONG, READ} | beats_ for n, u in lengths)


# the form of such an answer for the local model (answer.in_forms): shown to it only where the question was asked
FORM = '''  bars A-B, C are 8 beats long               double whole notes (breves) are printed in these bars. Only where the user says so: "yes" to the question
                                             about them means every bar of the line it gives to answer with, and with "except bar C" every one but C
  bars A-B, C are 4 beats long               ordinary whole notes are printed in these bars. "no" to the question about them means every bar it names
'''


def said_of(answers, page, system):
    """{bar of the system, from 0: the length the user gave it}"""
    m = [(re.fullmatch(r'p(\d+)\.s(\d+)\.b(\d+)', k), F(v)) for k, v in ((answers or {}).get('lengths') or {}).items()]
    return {int(x.group(3)): L for x, L in m if (int(x.group(1)), int(x.group(2))) == (page, system)}
