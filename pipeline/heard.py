"""What sounds otherwise after the user put systems of a page together or cut one (answers.json "joins", "cuts"): the notes of every file that is made from the
staves themselves (a voice, a hand of the keyboard, an instrument, percussion), bar by bar, worked out by the program that writes the files, before the answer and after it.

kept.py comes to the same point of every run, also where the run stops there and has written no file yet. What sounds then is kept in work/kept.json, one short
mark for each bar of each file (of_files), and the octave each staff is taken at (of_staves); the next time what is there is compared with it (compare).
Told are the bars with other notes, and those with the same notes at another time (shifted).
Not in it: the grace notes that the local model lets stand, which come after this point, and the lines of a voice that divides (system_cuts.files_changed)."""
import hashlib, json, os, re


def of_files(files, bars, order, tick, ticks):
    """files: {name: [(start, duration, pitch)], as played} -> ({name: 'mark mark . mark'}, for each bar of the piece in the order they are printed: a mark of all that
    sounds in it, by its place in the bar, its length and its pitch, also of a note that began before it; '.' where nothing does. A bar played more than once
    has what sounds in it any of the times, {name: {bar: its mark by what sounds inside the bar alone}} where a note goes on over an end of the bar).
    tick, ticks: a time, and the notes, as they are written into a file (export.tick, export.ticks)"""
    spans, t = [], 0
    for i in order:
        spans.append((i, tick(t), tick(t + bars[i]['L']))); t += bars[i]['L']
    out, held = {}, {}; mark = lambda x: hashlib.sha256(repr(sorted(x)).encode()).hexdigest()[:8]
    for name, notes in files.items():
        at, inside = [set() for _ in bars], [set() for _ in bars]; rows = ticks(notes); k = 0; on = []
        for i, a, b in spans:
            while k < len(rows) and rows[k][0] < b:
                on.append(rows[k]); k += 1
            on = [n for n in on if n[1] > a]
            if on:
                at[i].add(tuple(sorted((s - a, e - s, p) for s, e, p in on))); inside[i].add(tuple(sorted((max(s, a) - a, min(e, b - 1) - max(s, a), p) for s, e, p in on)))
        out[name] = ' '.join(mark(x) if x else '.' for x in at)
        over = {str(i): mark(y) for i, (x, y) in enumerate(zip(at, inside)) if x != y}
        held.update({name: over} if over else {})
    return out, held


def of_staves(systems):
    """{'p3.s0': [[the height of a staff, the octave it is taken at (-1: an octave lower than it is written)], ...]}"""
    return {f'p{s["page"]}.s{s["system"]}': [[st.get('top'), st.get('shift') or 0] for st in s['staves']] for s in systems}


def named(slot):
    page, system = re.match(r'p(\d+)\.s(\d+)', slot).groups()
    return f'page {page} system {int(system) + 1}'


def bars_in(n):
    return f'{n} bar{"s" * (n != 1)}'


def related(a, b):
    """{a system of a: the systems of b on the same page that hold a staff of it}. a, b: of_staves"""
    tops = lambda x: {k: (k.split('.')[0], {t for t, _ in v}) for k, v in x.items()}
    a, b = tops(a), tops(b)
    return {k: [m for m, (q, u) in b.items() if q == p and t & u] for k, (p, t) in a.items()}


def places_of(slots, marks, held):
    """{system: {which bar of it: (its mark, its mark by what sounds inside the bar alone)}}. slots: the place of every bar (playing_order.slots); marks, held: of one file, None where there is no such file"""
    out = {}
    for i, (slot, m) in enumerate(zip(slots, marks.split() if marks else ['.'] * len(slots))):
        system, bar = re.match(r'(p\d+\.s\d+)\.(.*)', slot).groups(); out.setdefault(system, {})[bar] = (m, (held or {}).get(str(i), m))
    return out


def sung_on(who, name):
    """the staves of a system that a file is made from: 'staff 2 (T+B)'. who: what is on each staff, as kept.py notes it: [role, *voices, *[bar, moment, role, *voices]]"""
    rows = []
    for k, (role, *more) in enumerate(who, 1):
        here = [x for x in more if isinstance(x, str)]; of = [here if role == 'voice' else [role], *([*x[3:]] if x[2] == 'voice' else [x[2]] for x in more if not isinstance(x, str))]
        rows += [f'staff {k} ({", from some bar on ".join("+".join(x) for x in of)})'] if any(name in x for x in of) else []
    return ' and '.join(rows) or 'no staff'


def beside(who, name):
    """the staves of a system that are not of the file, for what sounds in the same bars: 'staff 1 (S), staff 2 (A)'; '' where there is none. who: as sung_on has it"""
    kind = lambda role: 'piano' if role == 'keyboard' else role; rows = []
    for k, (role, *more) in enumerate(who, 1):
        of = [x for x in more if isinstance(x, str)] or [kind(role)]
        if name not in of and not any(name in (x[3:] if x[2] == 'voice' else [kind(x[2])]) for x in more if not isinstance(x, str)):
            rows.append(f'staff {k} ({"+".join(of)})')
    return ', '.join(rows)


def begins(slots_was, slots_now, back, on, touched):
    """{a system that was put together or cut: (the place of its first bar, the same place before)}, of all the systems that hang together with it: from there on its bars are counted, so that what
    another answer moved further up does not count"""
    first = lambda slots: {s: k for k, s in reversed([(k, x.rsplit('.', 1)[0]) for k, x in enumerate(slots)])}; f, g = first(slots_was), first(slots_now); out = {}
    for s in touched:
        new, old = {s}, set()
        while (more := ({r for x in new for r in back[x]}, {x for r in old for x in on[r]} | new)) != (old, new):
            old, new = more
        out[s] = (min((g[x] for x in new if x in g), default=0), min((f[x] for x in old if x in f), default=0))
    return out


def shifted(name, was, now, a, b, other, back, start):
    """[a line for the bars of a file that have the notes they had, at another time], in the systems that were put together or cut (start: begins). a, b: the marks of its bars before and now (places_of);
    other: the bars that sound otherwise, which are told of elsewhere. A bar that is at its old time in one of the systems it can come from has not moved"""
    x, y = ({k: i for i, k in enumerate(z['slots'])} for z in (was, now)); out = []
    for s, (at, before) in start.items():
        by = {}
        for bar, m in b.get(s, {}).items():
            if m[0] == '.' or bar in other[s]:
                continue
            from_ = [(y[f'{s}.{bar}'] - at) - (x[f'{r}.{bar}'] - before) for r in back[s] if a.get(r, {}).get(bar, ('.', '.'))[0] == m[0]]
            n = min(from_, key=abs); by[n] = by.get(n, 0) + 1
        with_ = beside(now['systems'][named(s)][1], name)
        out += [f'{name}: {bars_in(c)} of {named(s)} {"has" if c == 1 else "have"} the same notes, {bars_in(abs(n))} {"later" if n > 0 else "earlier"} than before (counted from the first bar of the systems that were put together or cut); '
                + (f'in the same bars there now: {with_}' if with_ else 'no other staff is in the same bars there now') for n, c in by.items() if n]
    return out


def held_over(slots, marks, before, touched):
    """the bars of a file that sound otherwise by the length of a note alone that goes on over the end of the bar, up to a system that was put together or cut -> {bar: that system}.
    marks, before: {bar: (mark, mark inside the bar)} of the bar, and of the one it is held against"""
    alone = lambda k: k in before and marks[k] != before[k] and marks[k][1] == before[k][1]; system = lambda k: slots[k].rsplit('.', 1)[0]; out = {}
    for way in (1, -1):
        for k in range(len(slots))[::-way]:             # from the end that way, so the next bar is settled first
            n = k + way
            if alone(k) and 0 <= n < len(slots):
                to = system(n) if system(n) in touched else out.get((n, way))
                if to:
                    out[k, way] = to
    return {k: to for (k, _), to in out.items()}


def compare(was, now):
    """[what sounds otherwise], a line each; [] where nothing does. was, now: dict(slots, staves, heard=dict(bars, played, files, held), systems=who is on the staves).
    A bar is held against the bar with the same number in its system in each system its own comes from (or went to): one for a system the answer left as it was,
    whatever its number on the page is now. Each way: a bar whose notes the file had in none of them sounds otherwise, and where systems were put together or cut, notes that are in none of them now
    are no longer in the file. The systems that were put together or cut come first. In one that was not, it is said why where that is known: the file is made from other staves there,
    or a note goes on into one that was. In one that was, the bars that have the same notes at another time are told too, with the staves they are together with now (shifted)"""
    x, y = was['heard'], now['heard']; out = []; count = lambda k: f'{y[k]} now, {x[k]} before'
    if x['bars'] != y['bars'] or x['played'] != y['played']:
        out.append(f'the piece has {bars_in(y["bars"])} now, {x["bars"]} before' + (f'; played, with what is repeated and left out: {count("played")}' if (x['bars'], y['bars']) != (x['played'], y['played']) else ''))
    back, on = related(now['staves'], was['staves']), related(was['staves'], now['staves'])
    single = lambda s, there, here: len(there[s]) == 1 and len(here[there[s][0]]) == 1
    touched = [s for s in back if not single(s, back, on)]; start = begins(was['slots'], now['slots'], back, on, touched); otherwise = lambda n: f'{bars_in(n)} sound{"s" * (n == 1)} otherwise'; listed = lambda c: ', '.join(f'{n} of {named(s)}' for s, n in c.items())
    for name in [*y['files'], *(f for f in x['files'] if f not in y['files'])]:
        a, b = (places_of(z['slots'], z['heard']['files'].get(name), z['heard']['held'].get(name)) for z in (was, now)); none = ('.', '.')
        other = {s: [bar for bar, m in here.items() if all(a.get(r, {}).get(bar, none)[0] != m[0] for r in back[s] or [''])] for s, here in b.items()}
        gone = {s: sum(m != none and all(b.get(r, {}).get(bar, none)[0] != m[0] for r in on[s] or ['']) for bar, m in here.items() if not (single(s, on, back) and bar in b.get(on[s][0], ()))) for s, here in a.items()}
        first = {s: len(bars) for s, bars in other.items() if bars and s in touched}; there = {s: n for s, n in gone.items() if n}
        out += [f'{name}: {otherwise(sum(first.values()))}: {listed(first)}'] if first else []
        out += [f'{name}: what it had in {bars_in(sum(there.values()))} is not there any more: {listed(there)}, as the systems were counted before'] if there else []
        out += shifted(name, was, now, a, b, other, back, start)
        rest = {s: bars for s, bars in other.items() if bars and s not in touched}; moved, long, bare = {}, {}, {}
        now_at = [b[s][c] for s, c in (re.match(r'(p\d+\.s\d+)\.(.*)', k).groups() for k in now['slots'])]
        then = {k: a.get(back[s][0], {}).get(c, none) for k, (s, c) in enumerate(re.match(r'(p\d+\.s\d+)\.(.*)', z).groups() for z in now['slots']) if back[s]}
        over = {now['slots'][k]: to for k, to in held_over(now['slots'], now_at, then, touched).items()}
        for s, bars in rest.items():
            p, q = sung_on(now['systems'][named(s)][1], name), sung_on(was['systems'][named(back[s][0])][1], name)
            if p != q:
                moved.setdefault((p, q), {})[s] = len(bars); continue
            for bar in bars:
                to = over.get(f'{s}.{bar}'); d = long.setdefault(to, {}) if to else bare; d[s] = d.get(s, 0) + 1
        out += [f'{name}: {otherwise(sum(c.values()))} in {len(c)} other system{"s" * (len(c) > 1)} ({pages_of(c)}): it is taken from {p} there now, and was from {q} before' for (p, q), c in moved.items()]
        out += [f'{name}: {otherwise(sum(c.values()))}: {listed(c)}: a note that goes on from there into {named(to)}, or from that one, has another length now' for to, c in long.items()]
        out += [f'{name}: {otherwise(sum(bare.values()))} elsewhere: {listed(bare)}'] if bare else []
    old = {(s.split('.')[0], t): o for s, sts in was['staves'].items() for t, o in sts}
    for s, sts in now['staves'].items():
        for k, (t, o) in enumerate(sts, 1):
            b = old.get((s.split('.')[0], t), o)
            if b != o:
                out.append(f'{named(s)} staff {k} ' + ('sounds an octave lower now, and did not before' if o == -1 else 'no longer sounds an octave lower' if (b, o) == (-1, 0) else f'sounds {o:+d} octaves from what is written now, {b:+d} before'))
    return out


def pages_of(systems):
    """'page 1; pages 2-4'"""
    ps = sorted({int(re.match(r'p(\d+)', s).group(1)) for s in systems}); runs = []
    for p in ps:
        if runs and runs[-1][1] == p - 1:
            runs[-1][1] = p
        else:
            runs.append([p, p])
    return 'page' + 's' * (len(ps) > 1) + ' ' + ', '.join(f'{a}-{b}' if a < b else str(a) for a, b in runs)


def after(answers, was, now, unfit=()):
    """what is kept and told of the answers about systems that are in force -> [dict(of=[the answers], pages, known, said=[lines])]. An answer keeps what was found when it was given, for
    as long as it is there: the time after that, what was kept last has the answer in it already, and would show no change. One that was taken back is told of until the run has gone on
    to the files once. was: what kept.py noted last, or None; now: as compare has it; unfit: the answers that are not used (places.not_fitting)"""
    of = lambda x: {f'{kind} {a}' for kind in ('joins', 'cuts') for a in x.get(kind) or []} - set(unfit); page = lambda xs: sorted({int(re.search(r' p(\d+)', x).group(1)) for x in xs})
    was = was or {}; there, had = of(answers), of(was); out = [e for e in was.get('sounds') or [] if set(e['of']) <= there and (e['of'] or not was['passed'])]; read = was.get('reading') or {}
    if was and there != had:
        known = bool(read.get('heard') and now['heard'])
        out.append(dict(of=sorted(there - had), pages=page(there ^ had), known=known, said=compare(dict(read, slots=was['slots']), now) if known else [
            'the notes could not be worked out from the reading as it is now' if not now['heard'] else 'the notes could not be worked out from the reading before this one' if 'heard' in read else 'the reading before this one was kept by an earlier version of the program']))
    left = there - {x for e in out for x in e['of']}
    if left:
        out.append(dict(of=sorted(left), pages=page(left), known=False, said=['what was there before it is not kept' if was else 'no reading from before it is kept']))
    return out


def kept(out):
    """what kept.py keeps of it for the folder of this run (after), for report.md"""
    p = os.path.join(out, 'work', 'kept.json')
    return (json.load(open(p)).get('sounds') or []) if os.path.exists(p) else []


def told(entries):
    """the lines for the run and for report.md"""
    out = []
    for e in entries:
        whose = 'your answer about the systems of page ' + ', '.join(map(str, e['pages']))
        if not e['known']:
            out.append(f'Which bars sound otherwise after {whose} is not known: {e["said"][0]}.')
        elif not e['said']:
            out.append(f'Nothing sounds otherwise after {whose}: the piece has as many bars as before, and every file has the same notes in them.')
        else:
            out += [f'After {whose} this sounds otherwise (with all else you answered at that time):', *(f'- {x}' for x in e['said'])]
    return out
