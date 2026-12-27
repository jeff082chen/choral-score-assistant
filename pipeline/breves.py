"""Bars that are twice as long as they are taken to be, because double whole notes (breves) are printed in them.

homr reads a breve as a whole note and Audiveris mostly reads nothing. Where most staves of a bar hold one, the bar is taken to be four
quarters long, though the staff that moves fills eight. Such bars are put to the user in one question (rules: breve-asked), and nothing is
changed without an answer. The answer, "bars 12-13, 20 are 8 beats long", is kept by place in answers.json:

  "lengths": {"p2.s1.b0": 8, "p2.s1.b3": 4}

Where it says 8, fuse.py takes that length for the bar in place of the one the staves show; a whole note alone in it is then a breve (rules: breve,
breve-answered). 4 is an answer too: ordinary whole notes are printed, the bar stays as it is and is not asked about again."""
import re
from fractions import Fraction as F
import bars as BAR
import playing_order, rules

LONG = 8            # quarters: the only length an answer can give a bar
READ = 4            # what the user says of a bar that is as long as it is read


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
    """the bars the user gave the length n, by number. at: the bars of the piece (playing_order.slots)"""
    return sorted(at.index(k) + 1 for k, v in (lengths or {}).items() if v == n and k in at)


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
    here += [sign, f'The files take {these(all_)} to be 4 beats long' + (': the notes of the staff that moves run on into the next bar.' if ns and not xs else '.')]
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
_SAID = [re.compile(r'(?i)(?<![A-Za-z])bars?\s+' + _LIST + r'\s+(?:is|are)\s+(?P<n>\d+)\s+beats\s+long(?![A-Za-z])'),
         re.compile(r'第\s*' + _LIST + r'\s*小節\s*(?:都)?是\s*(?P<n>\d+)\s*拍長?')]


def take(said, systems, out):
    """what the user wrote about the length of bars:
        bars 12-13, 20 are 8 beats long       (第 12-13、20 小節是 8 拍)
    8 is the only length that can be given. 4 says that a bar is as long as read: one that is asked about, or one that was given 8.
    -> ([understood], [what could not be placed], the answer without them)"""
    told, bad, at = [], [], playing_order.slots(systems)

    def one(m):
        what = ' '.join(m.group(0).split()); n = int(m.group('n')); ns = []
        for a, b in re.findall(r'(\d+)(?:\s*(?:-|–|to|到|至)\s*(\d+))?', m.group('bars')):
            ns += range(int(a), int(b or a) + 1) if int(b or a) >= int(a) else [0]
        gone = [x for x in ns if not 1 <= x <= len(at)]; put_in = [x for x in ns if x not in gone and re.search('[<>]', at[x - 1])]; have = out.get('lengths') or {}; no = playing_order.numbers(systems)
        open_ = {no[i][c] for i, c in found(systems) + alone(systems)} if n == READ else set(); known = lambda x: at[x - 1] in have or x in open_
        why = (f'no such bar in this piece (it has {len(at)} bars as counted here)' if gone else f'bar {put_in[0]} is itself a bar of rest an answer put in' if put_in else
               f'a bar can be made {LONG} beats long, and no other length' if n not in (READ, LONG) else
               'these bars were not asked about, and no length was given for them before, so there is nothing to change' if n == READ and not any(known(x) for x in ns) else None)
        if why:
            bad.append(f'{what}: {why}'); return ' '
        off = [x for x in ns if n == READ and not known(x)]; ns = [x for x in ns if x not in off]
        for x in ns:
            out.setdefault('lengths', {})[at[x - 1]] = n
        by = lambda v: by_number(out['lengths'], at, v)
        notes = (not_filled(ns, systems), beside(by(LONG), systems, by(READ))) if n == LONG else (f'nothing changes for bar{"s" * (len(off) > 1)} {listed(off)}, not asked about and given no length before' if off else '',)
        told.append(f'bar{"s" * (len(ns) > 1)} {listed(ns)}: ' + (f'{LONG} beats long' if n == LONG else 'as long as read, and not asked about again') + ''.join(f'. NOTE: {x}' for x in notes if x))
        return ' '
    for pat in _SAID:
        said = pat.sub(one, said)
    return told, bad, said


def changed(before, after, systems):
    """what an answer changes, for the reply (was_is.py): it gives lengths or changes them, and removes none"""
    a, b = (x.get('lengths') or {} for x in (before, after)); at = playing_order.slots(systems); out = []; word = {LONG: f'{LONG} beats long', READ: 'as read, not asked about again', None: 'as read'}
    for x, y in ((None, LONG), (READ, LONG), (LONG, READ), (None, READ)):
        ns = [at.index(k) + 1 for k in {**a, **b} if (a.get(k), b.get(k)) == (x, y)]
        out += [f'bar{"s" * (len(ns) > 1)} {listed(ns)}, length: {word[x]} -> {word[y]}'] if ns else []
    return out


def reported(lengths, at, systems):
    """the lines of report.md about them; at: the bars of the piece (playing_order.slots)"""
    ns, left = by_number(lengths, at, LONG), by_number(lengths, at, READ); name = lambda z: f'bar{"s" * (len(z) > 1)} {listed(z)}'
    out = [f'- {name(ns)}: {LONG} beats. "bar {ns[0]} is {READ} beats long" takes it back for bar {ns[0]}.'] if ns else []
    out += [f'- {name(left)}: as long as read. "bar {left[0]} is {LONG} beats long" changes it for bar {left[0]}.'] if left else []
    return out + [f'- {x[0].upper()}{x[1:]}.' for x in (not_filled(ns, systems), beside(ns, systems, left)) if x]


# the form of such an answer for the local model (answer.in_forms): shown to it only where the question was asked
FORM = '''  bars A-B, C are 8 beats long               double whole notes (breves) are printed in these bars. Only where the user says so: "yes" to the question
                                             about them means every bar of the line it gives to answer with, and with "except bar C" every one but C
  bars A-B, C are 4 beats long               ordinary whole notes are printed in these bars. "no" to the question about them means every bar it names
'''


def said_of(answers, page, system):
    """the bars of a system the user says are eight beats long, from 0"""
    m = [re.fullmatch(r'p(\d+)\.s(\d+)\.b(\d+)', k) for k, v in ((answers or {}).get('lengths') or {}).items() if v == LONG]
    return {int(x.group(3)) for x in m if (int(x.group(1)), int(x.group(2))) == (page, system)}
