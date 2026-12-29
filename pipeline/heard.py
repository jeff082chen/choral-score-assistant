"""What sounds otherwise after the user put systems of a page together or cut one (answers.json "joins", "cuts"): the notes of every file that is made from the
staves themselves (a voice, a hand of the keyboard, an instrument, percussion), bar by bar, worked out by the program that writes the files, before the answer and after it.

kept.py comes to the same point of every run, also where the run stops there and has written no file yet. What sounds then is kept in work/kept.json, one short
mark for each bar of each file (of_files), and the octave each staff is taken at (of_staves); the next time what is there is compared with it (compare).
Not in it: the grace notes that the local model lets stand, which come after this point, and the lines of a voice that divides (system_cuts.files_changed)."""
import hashlib, json, os, re


def of_files(files, bars, order, tick, ticks):
    """files: {name: [(start, duration, pitch)], as played} -> {name: 'mark mark . mark'}, for each bar of the piece in the order they are printed: a mark of all that
    sounds in it, by its place in the bar, its length and its pitch, also of a note that began before it; '.' where nothing does. A bar played more than once
    has what sounds in it any of the times. tick, ticks: a time, and the notes, as they are written into a file (export.tick, export.ticks)"""
    spans, t = [], 0
    for i in order:
        spans.append((i, tick(t), tick(t + bars[i]['L']))); t += bars[i]['L']
    out = {}
    for name, notes in files.items():
        at = [set() for _ in bars]; rows = ticks(notes); k = 0; on = []
        for i, a, b in spans:
            while k < len(rows) and rows[k][0] < b:
                on.append(rows[k]); k += 1
            on = [n for n in on if n[1] > a]
            now = tuple(sorted((s - a, e - s, p) for s, e, p in on))
            if now:
                at[i].add(now)
        out[name] = ' '.join(hashlib.sha256(repr(sorted(x)).encode()).hexdigest()[:8] if x else '.' for x in at)
    return out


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


def places_of(slots, marks):
    """{system: {which bar of it: its mark}}. slots: the place of every bar (playing_order.slots); marks: of one file, None where there is no such file"""
    out = {}
    for slot, m in zip(slots, marks.split() if marks else ['.'] * len(slots)):
        system, bar = re.match(r'(p\d+\.s\d+)\.(.*)', slot).groups(); out.setdefault(system, {})[bar] = m
    return out


def compare(was, now):
    """[what sounds otherwise], a line each; [] where nothing does. was, now: dict(slots, staves, heard=dict(bars, played, files)).
    A bar is held against the bar with the same number in its system in each system its own comes from (or went to): one for a system the answer left as it was,
    whatever its number on the page is now. Each way: a bar whose notes the file had in none of them sounds otherwise, and where systems were put together or cut, notes that are in none of them now
    are no longer in the file"""
    x, y = was['heard'], now['heard']; out = []; count = lambda k: f'{y[k]} now, {x[k]} before'
    if x['bars'] != y['bars'] or x['played'] != y['played']:
        out.append(f'the piece has {bars_in(y["bars"])} now, {x["bars"]} before' + (f'; played, with what is repeated and left out: {count("played")}' if (x['bars'], y['bars']) != (x['played'], y['played']) else ''))
    back, on = related(now['staves'], was['staves']), related(was['staves'], now['staves'])
    single = lambda s, there, here: len(there[s]) == 1 and len(here[there[s][0]]) == 1
    for name in [*y['files'], *(f for f in x['files'] if f not in y['files'])]:
        a, b = places_of(was['slots'], x['files'].get(name)), places_of(now['slots'], y['files'].get(name)); other, gone = [], []
        for s, here in b.items():
            n = sum(all(a.get(r, {}).get(bar, '.') != m for r in back[s] or ['']) for bar, m in here.items()); other += [f'{n} of {named(s)}'] if n else []
        for s, here in a.items():
            n = sum(m != '.' and all(b.get(r, {}).get(bar, '.') != m for r in on[s] or ['']) for bar, m in here.items() if not (single(s, on, back) and bar in b.get(on[s][0], ()))); gone += [f'{n} of {named(s)}'] if n else []
        total = lambda xs: bars_in(sum(int(t.split()[0]) for t in xs))
        out += [f'{name}: {total(other)} sound{"s" * (total(other) == "1 bar")} otherwise: {", ".join(other)}'] if other else []
        out += [f'{name}: what it had in {total(gone)} is not there any more: {", ".join(gone)}, as the systems were counted before'] if gone else []
    old = {(s.split('.')[0], t): o for s, sts in was['staves'].items() for t, o in sts}
    for s, sts in now['staves'].items():
        for k, (t, o) in enumerate(sts, 1):
            b = old.get((s.split('.')[0], t), o)
            if b != o:
                out.append(f'{named(s)} staff {k} ' + ('sounds an octave lower now, and did not before' if o == -1 else 'no longer sounds an octave lower' if (b, o) == (-1, 0) else f'sounds {o:+d} octaves from what is written now, {b:+d} before'))
    return out


def after(answers, was, now, unfit=()):
    """what is kept and told of the answers about systems that are in force -> [dict(of=[the answers], pages, known, said=[lines])]. An answer keeps what was found when it was given, for
    as long as it is there: the time after that, what was kept last has the answer in it already, and would show no change. One that was taken back is told of until the run has gone on
    to the files once. was: what kept.py noted last, or None; now: as compare has it; unfit: the answers that are not used (places.not_fitting)"""
    of = lambda x: {f'{kind} {a}' for kind in ('joins', 'cuts') for a in x.get(kind) or []} - set(unfit); page = lambda xs: sorted({int(re.search(r' p(\d+)', x).group(1)) for x in xs})
    was = was or {}; there, had = of(answers), of(was); out = [e for e in was.get('sounds') or [] if set(e['of']) <= there and (e['of'] or not was['passed'])]; read = was.get('reading') or {}
    if was and there != had:
        known = bool(read.get('heard') and now['heard'])
        out.append(dict(of=sorted(there - had), pages=page(there ^ had), known=known, said=compare(dict(slots=was['slots'], staves=read['staves'], heard=read['heard']), now) if known else [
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
