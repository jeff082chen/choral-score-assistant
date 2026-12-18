"""The decisions of the rules (stage 2B): every time a rule changes a value, one record of it.

While fuse.py and arbitrate.py run, a record is kept on what it is about (a bar, a staff, a system) under one hidden
key, so that it goes where that object goes: fuse.py makes every page twice (the first pass only to find the voices)
and, with a second Audiveris reading, the whole fusion twice, then merge() takes each bar from one of them. Only this
module touches the key; collect() takes the records off before anything is written, so the key is never in
fused.json or adopted.json.

A record: {"rule", "step", "at": {"page", "system", "staff", "col", "onset"}, "from": [...], "field", "before", "after"}
  at       where (the same place as in adopted.json: page, system, staff and bar column counted from 0); onset for a
           change to one event; staff and col are left out for a decision about the whole system
  from     the readings and evidence it rests on, by reference: audiveris, homr, adopted, staff:<k>, image:<detector>
  field    the value changed (ties, pitches, fermata, ...; events for a bar filled whole, source for a choice of reading;
           length about a whole system, with no col, is the system's usual length: the vote of every column of the
           system starts from it, so it bears on the length of each)
  carried  (only where it is so) true: a copy of a decision made about another object, carried to this one because
           this one now stands for it in part (merge() taking a bar of the second fusion takes the decisions that
           fusion made about the bar's system and staff with it). A decision is counted once: copies are left out of
           the counts of the rules, and read as any other record of what changed there.
What stands where no rule decided is recorded too, under the name no-rule (prefer-homr off: Audiveris' reading),
which is no registered rule and cannot be switched off.
Only a change is a decision: a rule that looks and leaves every value as it was records nothing, and the counts of
the rules are counts of these records.

work/decisions.json holds the decisions of fuse.py; those of arbitrate.py are in work/adopted.json under decisions
(pipeline/bars.py). Read them in that order: where the model had a bar take the other engine's reading, the decisions
fuse.py left about that bar describe the version it replaced; what stands now is described by adopted.json's."""

KEY = '_why'
NO_RULE = 'no-rule'     # the name of what stands where no rule decided (prefer-homr off: Audiveris' reading); no rule
OWN = {KEY, 'a', 'h', 'events'}       # what watch() does not compare as a field of the bar: the readings, the events


def path_beside(out, default):
    """where the decisions of a fusion written to out go: work/decisions.json beside work/fused.json; beside any other
    out, its name with .decisions (x.json: x.decisions.json), so that fusions written to one folder keep their own"""
    import os
    d, f = os.path.split(os.path.abspath(out))
    return os.path.join(d, 'decisions.json' if default else os.path.splitext(f)[0] + '.decisions.json')


def note(obj, rule, field, before, after, origin=(), onset=None, step='fuse', col=None):
    """a decision about obj (a bar, a staff of a system, a system; col: the bar column a decision about a system is
    about, such as its length)"""
    rec = dict(rule=rule, step=step, field=field, before=before, after=after, **{'from': list(origin)})
    if onset is not None:
        rec['onset'] = onset
    if col is not None:
        rec['col'] = col
    obj.setdefault(KEY, []).append(rec)


def changes(old, new):
    """what differs between two lists of events: [(field, before, after, onset)]; where they are not the same events
    one for one (other onsets, another number), one change of field None: the counts of events"""
    if new == old:
        return []
    if len(new) != len(old) or any(x['onset'] != y['onset'] for x, y in zip(old, new)):
        return [(None, len(old), len(new), None)]
    return [(f, x.get(f), y.get(f), y['onset']) for x, y in zip(old, new) for f in sorted(set(x) | set(y)) if x.get(f) != y.get(f)]


def reading(obj, rule, engine, old, new, origin=None):
    """a rule changed an engine's reading of a bar before it was frozen (fuse.fuse_page): field 'a.dur', 'h.pitches'
    ...; 'a' or 'h' alone where it put other events in its place"""
    k = 'a' if engine == 'audiveris' else 'h'
    if old is not None and new is not None and len(old) == len(new) and [e['onset'] for e in old] != [e['onset'] for e in new]:
        # the same events, some made shorter or longer (undot): each change but that of the onsets after it, at the
        # event's onset as it was read
        found = [(f, x.get(f), y.get(f), x['onset']) for x, y in zip(old, new) for f in sorted(set(x) | set(y))
                 if f != 'onset' and x.get(f) != y.get(f)]
    else:
        found = changes(old or [], new or []) if (old is None) == (new is None) else [(None, len(old or []), new and len(new), None)]
    for f, x, y, on in found:
        note(obj, rule, k if f is None else f'{k}.{f}', x, y, [engine] if origin is None else origin, onset=on)


def kept(obj, keep):
    """the decisions kept on obj for which keep(decision) holds (copies)"""
    return [dict(r) for r in obj.get(KEY) or [] if keep(r)]


def carry(dst, recs):
    """dst takes these decisions too (those of kept() about another object, which dst now stands for in part); each
    copy is marked carried, so that a decision is still counted once"""
    if recs:
        dst.setdefault(KEY, []).extend(dict(r, carried=True) for r in recs)


def follow(dst, src):
    """dst takes the place of src (merge): the decisions about src are dst's"""
    if src.get(KEY):
        dst[KEY] = list(src[KEY])
    else:
        dst.pop(KEY, None)


def collect(systems, to_json=str):
    """every decision kept on these systems, their staves and bars, with where it is; the hidden key taken off"""
    import json
    plain = lambda x: json.loads(json.dumps(x, default=to_json, ensure_ascii=False))
    out = []

    def take(obj, at):
        for rec in obj.pop(KEY, None) or []:
            where = dict(at)
            for k in ('col', 'onset'):
                if k in rec:
                    where[k] = rec.pop(k)
            out.append(plain(dict(rec, at=where)))
    for s in systems:
        take(s, dict(page=s['page'], system=s['system']))
        for k, st in enumerate(s['staves']):
            take(st, dict(page=s['page'], system=s['system'], staff=k))
            for c, b in enumerate(st['bars']):
                take(b, dict(page=s['page'], system=s['system'], staff=k, col=c))
    return out


def clear(systems):
    collect(systems)


class watch:
    """with watch(rule, systems): every value of an event the rule changes in these systems is one decision of it,
    noted on its bar with the onset of the event. A bar whose events the rule replaces by others (not the same onsets
    in the same order: a bar filled whole) is one decision about the bar: field events, the number of events before
    and after. What the rule leaves as it was is no decision."""
    def __init__(self, rule, systems, step='fuse'):
        import rules
        self.rule, self.systems, self.step = rule, systems, step
        r = rules.REGISTRY[rule]
        self.origin = r.reads + r.evidence        # what it rests on, as registered

    def bars(self):
        return [b for s in self.systems for st in s['staves'] for b in st['bars']]

    def __enter__(self):
        import bars
        from frozen import copied
        self.before = [copied(bars.adopted(b) or []) for b in self.bars()]
        self.fields = [{k: copied(v) for k, v in b.items() if k not in OWN} for b in self.bars()]
        return self

    def __exit__(self, kind, *_):
        if kind is not None:
            return False
        import bars
        for b, old, was in zip(self.bars(), self.before, self.fields):
            for f in sorted(set(was) | {k for k in b if k not in OWN}):
                if was.get(f) != b.get(f):
                    note(b, self.rule, f, was.get(f), b.get(f), self.origin, step=self.step)
            for f, x, y, on in changes(old, bars.adopted(b) or []):
                note(b, self.rule, f or 'events', x, y, self.origin, onset=on, step=self.step)
        return False
