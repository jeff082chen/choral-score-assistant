"""The piece as it was read, beside the piece as the answers about single bars make it.

What a user says of one bar is not to change what the files hold elsewhere. Two things are taken from the piece as read, without the answers
about its bars (how long a bar is, notes written by hand, lines that cross, bars of rest put in, bars left out, the order they are played in):

- into how many lines a voice divides (export.split_divisi): that is judged by all of the piece (rules: lines-as-read);
- what is told of a bar whose length the user gave: the notes cut off at its end (rules: given-length-ends) and what became of the notes
  held over its bar lines (told).

fuse.py keeps, in a system with a bar whose length the user gave, the same system without these lengths: s["as_read"]."""
import collections
from fractions import Fraction as F
import playing_order

BY_BAR = ('edits', 'swaps')         # what voices.json holds of the answers about single bars, by staff


def keep(systems, read):
    """the systems of the fusion made without the lengths the user gave (read) put beside those that have such a bar, in place"""
    for s, r in zip(systems, read, strict=True):
        if 'answer' in s['length_by']:
            s['as_read'] = r


def of(fused, voices, said=None):
    """-> (fused, voices) without the answers about single bars; None where there is none. said: playing_order.said_order"""
    here = any(s.get('as_read') or s.get('rests') for s in fused['systems']) or any((said or {}).values()) or any(r.get(k) for v in voices['systems'] for r in v['staves'] for k in BY_BAR)
    if not here:
        return None
    return (dict(fused, systems=[{k: x for k, x in (s.get('as_read') or s).items() if k != 'rests'} for s in fused['systems']]),
            dict(voices, systems=[dict(v, staves=[{k: x for k, x in r.items() if k not in BY_BAR} for r in v['staves']]) for v in voices['systems']]))


def given(systems):
    """the bars whose length the user gave: {number: (system, bar of the system)}"""
    return {n: (si, c) for si, (s, row) in enumerate(zip(systems, playing_order.numbers(systems))) for c, n in enumerate(row) if (s.get('length_by') or [None] * s['ncol'])[c] == 'answer'}


def _beats(x):
    return f'{float(x):.3g} beat{"s" * (x != 1)}'


def _names(ps):
    import export
    return ' '.join(sorted({export.name_of(tuple(p)) for p in ps}))


def cut_off(systems, ns=None):
    """the notes cut off at the end of a bar whose length the user gave (export.within) -> sentences. ns: these bars only"""
    import bars as BAR
    out = []
    for n, (si, c) in given(systems).items():
        L = F(systems[si]['lengths'][c])
        for k, st in enumerate(systems[si]['staves']) if ns is None or n in ns else ():
            over = [(F(e['onset']), F(e['dur']), e['pitches']) for e in BAR.adopted(st['bars'][c]) or [] if not e['rest'] and e['pitches'] and F(e['onset']) + F(e['dur']) > L]
            said = [f'{_names(ps)} (beat {float(on) + 1:.4g}) ' + (f'is {_beats(on + d - L)} shorter than it was read' if on < L else 'begins behind the end and is left out') for on, d, ps in over]
            out += [f'bar {n}, staff {k + 1} from the top, cut off at the end of the bar: {"; ".join(said)}'] if said else []
    return out


def _sung(fused, voices, ns=(), without=()):
    """{voice: [(start, end, pitch)]} in the order the bars are printed, each once (but for the bars `without`), the accompaniment by its name; and
    of the bars ns the notes that begin behind the end of their own bar, by where they sound: {(voice, bar, beat, note): the bar they are of}. The beats a note begins at are those it is written at (export.beat_of)"""
    import export
    bars, per, _, acc = export.build(fused, voices, None); starts, t = [], F(0)
    every = [i for i in range(len(bars)) if i + 1 not in without]
    for i in every:
        starts.append(t); t += bars[i]['L']
    keys = [b.get('key') for b in bars]
    beats = export.as_written(bars, every, {**per, **acc}); lay = {**{v: export.sung(bars, every, ev)[0] for v, ev in per.items()}, **{k: export.flatten(bars, every, ev)[0] for k, ev in acc.items()}}

    def at(x):
        i = max((i for i, s in enumerate(starts) if s <= x), default=0); return every[i] + 1, x - starts[i]

    def last(x):            # the bar a note ends in, and where: the end of a bar is of that bar, not of the next
        i = max((i for i, s in enumerate(starts) if s < x), default=0); return every[i] + 1, x - starts[i]
    behind = {(v, *at(x), export.sounding(p, keys[at(x)[0] - 1])): n for v, ev in {**per, **acc}.items() for n in ns for e in ev[n - 1] if export.beat_of(e) >= bars[n - 1]['L'] for x in [starts[n - 1] + export.beat_of(e)] for p, _ in e['notes']}
    return {v: collections.Counter((*at(w), *last(s + d), export.sounding(p, keys[at(w)[0] - 1])) for s, d, p in notes for w in [beats.get((v, s, p), s)]) for v, notes in lay.items()}, behind


def _lengths_read(fused):
    """the piece with the lengths as read; the bars of rest the user put in are in both, so that a bar has one number"""
    return dict(fused, systems=[dict(s['as_read'], **({'rests': s['rests']} if s.get('rests') else {})) if s.get('as_read') else s for s in fused['systems']])


def elsewhere(fused, voices):
    """what differs, outside the bars whose length the user gave, between the piece as read and as those lengths make it
    what: 'home' is a note of such a bar itself, that stood behind the end of the bar as read and so sounded in the next one; `before` is then the bar it is of
    -> [(what: 'ends' | 'anew' | 'held' | 'home' | 'other', bar, beat, note, bar it ends in before, now, voice, (bar, beats of it) the note, or for 'anew' the one before it, sounds to; for 'home' where the note of its own that sounds there in that bar begins: (bar, beat))]"""
    ns = given(fused['systems'])
    if not ns:
        return []
    read = _lengths_read(fused); a, behind = _sung(read, voices, set(ns)); b, _ = _sung(fused, voices); out = []
    for v in b:
        old, new = a[v] - b[v], b[v] - a[v]; begins = lambda z: {(n, on, p): (m, end) for n, on, m, end, p in z if n not in ns}; sounds = {(m, p): end for _, _, m, end, p in sorted(b[v])}
        x, y = begins(old), begins(new); own = lambda n, on, p: max(((i, a) for i, a, m, end, q in b[v] if (i, a) <= (n, on) < (m, end) and q == p), default=None)
        for (n, on, p) in sorted({*x, *y}):
            now, was = y.get((n, on, p)), x.get((n, on, p))
            what = 'home' if was and not now and (v, n, on, p) in behind else 'ends' if now and was else 'anew' if now and on == 0 and n - 1 in ns else 'held' if was and on == 0 and n - 1 in ns else 'other'
            out.append((what, n, on, p, behind[v, n, on, p] if what == 'home' else was and was[0], now and now[0], v,
                        (n - 1, sounds.get((n - 1, p))) if what == 'anew' else own(n, on, p) if what == 'home' else now))
    return out


def told(fused, voices, ns=None):
    """for the reply and the report -> sentences. ns: these bars only"""
    return cut_off(fused['systems'], ns) + ties(fused, voices, ns) + lines_again(fused, voices, ns)


def lines_again(fused, voices, ns=None):
    """a note that stood where it does not belong took the room of others in the lines of its voice; it is gone, and they have it again (or another line) -> one sentence for a bar, and for all bars of which the same is to be said"""
    import export
    own = given(fused['systems'])
    if not own:
        return []

    def lines(f):
        bars, per, _, _ = export.build(f, voices, None); every = list(range(len(bars))); parts = {v: export.sung(bars, every, ev)[0] for v, ev in per.items()}
        numbered = export.sections(list(parts), export.together(voices))[0]; _, voice_of, leaves = export.tracks_of(parts, per, bars, every, numbered, count=export.lines_read(fused, voices, None)); starts, t = [], F(0)
        for b in bars:
            starts.append(t); t += b['L']
        at = lambda x: (lambda i: (i + 1, x - starts[i]))(max(i for i, s in enumerate(starts) if s <= x)); has = collections.defaultdict(set)
        for name, notes in leaves:
            for n in notes:
                has[(voice_of.get(name, name), *at(n[0]), n[2])].add((name, n[1]))
        return {(v, *at(n[0]), n[2], n[1]) for v, ns_ in parts.items() for n in ns_}, has
    (a, was), (b, now) = lines(_lengths_read(fused)), lines(fused); by = collections.Counter()
    for *k, _ in sorted(a & b):         # what became of the others, elsewhere() tells
        x, y = was.get(tuple(k), set()), now.get(tuple(k), set())
        if k[1] not in own and x != y and (ns is None or any(n < k[1] for n in ns)):
            by[k[1], k[0], 'again' if {n for n, _ in y} > {n for n, _ in x} else 'gone' if not y else 'other'] += 1
    say, told = dict(again='back in all.mid and in the files of the lines', other='in another line, or longer or shorter there', gone='in no line any more'), collections.defaultdict(list)
    for (n, v, what), k in sorted(by.items(), key=lambda x: (x[0][0], list(say).index(x[0][2]), x[0][1])):
        told[n, what].append(f'{k} of {v}')
    per = collections.defaultdict(list)
    for (n, what), x in told.items():
        per[n].append(f'{say[what]}: {", ".join(x)}')
    same = collections.defaultdict(list)
    for n, x in per.items():
        same['; '.join(x)].append(str(n))
    return [f'bar{"s" * (len(n) > 1)} {", ".join(n)}, notes that are {x} (as read, a note that does not belong there took their room, or their tie led nowhere)' for x, n in same.items()]


def left_out(fused, voices, gone):
    """what becomes of the notes held over the bar lines of bars that are left out -> sentences. gone: their numbers"""
    a, b, by = _sung(fused, voices)[0], _sung(fused, voices, without=gone)[0], collections.defaultdict(list)
    for v in b:
        x, y = ({(n, on, p): (m, end) for n, on, m, end, p in z if n not in gone} for z in (a[v], b[v]))
        for k in sorted(y):
            if x.get(k) != y[k]:
                by[(*k, y[k], k in x)].append(v)
    return [f'{", ".join(vs)}: ' + (f'{note} of bar {n} (beat {float(on) + 1:.4g}) sounds to beat {float(end) + 1:.4g} of bar {m} now: it was held into a bar that is left out' if there else f'the tie into bar {n} breaks: {note} begins anew there, for the bar it was held from is left out')
            for (n, on, note, (m, end), there), vs in by.items()]


def _stays(note, begins, n, on):
    """the sentence on a note of the same pitch that sounds at this moment (bar n, on) as before; '' for none. begins: the (bar, beat) it begins at, or None"""
    if not begins or begins[0] != n:
        return f'. A {note} held on from bar {begins[0]} still sounds there' if begins else ''
    return f'. The {note} bar {n} has of its own' + (' at that moment' if begins[1] == on else f', from beat {float(begins[1]) + 1:.4g} on,') + ' is still there'


def ties(fused, voices, ns=None):
    """what became of the notes held over the bar lines of a bar whose length the user gave -> sentences"""
    by = collections.defaultdict(list)
    for what, n, on, note, was, now, v, to in elsewhere(fused, voices):
        near = {n - 1} if what in ('anew', 'held') else {was} if what == 'home' else set(range(n, max(x for x in (n, was, now) if x is not None) + 1))
        if ns is None or near & set(ns):
            by[what, n, on, was, now, note, to].append(v)
    out = []
    for (what, n, on, was, now, note, to), vs in by.items():
        who = ', '.join(vs); beat = f'beat {float(on) + 1:.4g}'
        far = f'it sounds for the first {_beats(to[1])} of bar {to[0]}' if to and to[1] is not None else ''
        if what == 'anew':
            out.append(f'{who}: the tie into bar {n} breaks: {note} begins anew there' + (f'; before that {far}' if far else ''))
        elif what == 'held':
            out.append(f'{who}: {note} at the beginning of bar {n} is held on from bar {n - 1} now, not begun anew')
        elif what == 'home':
            out.append(f'{who}: {note} on {beat} of bar {n} is a note of bar {was}: as read it stood behind the end of that bar and sounded in bar {n}. It is not in bar {n} now{_stays(note, to, n, on)}')
        elif what == 'ends':
            out.append(f'{who}: {note} of bar {n} ({beat}) ' + (f'is held on to bar {now} now (as read: to bar {was})' if now > was else f'ends in bar {now} now: the tie breaks there, and {far} (as read: held on to bar {was})'
                                                                if now < was else f'ends in bar {now} as before, at another beat'))
        else:
            out.append(f'{who}: {note} of bar {n} ({beat}) is not as it was read')
    return out
