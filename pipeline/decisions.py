"""The decisions of the rules (stage 2B): every time a rule changes a value, one record of it.

While fuse.py and grace_check.py run, a record is kept on what it is about (a bar, a staff, a system) under one hidden
key, so that it goes where that object goes: fuse.py makes every page twice (the first pass only to find the voices)
and, with a second Audiveris reading, the whole fusion twice, then merge() takes each bar from one of them. Only this
module touches the key; collect() takes the records off before anything is written, so the key is never in
fused.json or adopted.json.

A record: {"rule", "step", "at": {"page", "system", "staff", "col", "onset"}, "from": [...], "field", "before", "after"}
  at       where (the same place as in adopted.json: page, system, staff and bar column counted from 0); onset for a
           change to one event; staff and col are left out for a decision about the whole system
  from     the readings and evidence it rests on, by reference: audiveris, homr, adopted, staff:<k>, image:<detector>
  read     only of name-printed: the words before the staff as they were read
  field    the value changed (ties, pitches, fermata, ...; events for a bar filled whole, source for a choice of reading;
           length about a whole system, with no col, is the system's usual length: the vote of every column of the
           system starts from it, so it bears on the length of each)
What stands where no rule decided is recorded too, under the name no-rule (prefer-homr off: Audiveris' reading),
which is no registered rule and cannot be switched off.
Only a change is a decision: a rule that looks and leaves every value as it was records nothing, and the counts of
the rules are counts of these records.
The rule named is the first that held. Another may hold for the same value too, so switching the named one off need not
change the result: the other then makes the change, under its own name.

work/decisions.json holds the decisions of fuse.py in three parts:
  {"fusions": [{"reading": "audiveris-rect", "decisions": [...]}, {"reading": "audiveris", "decisions": [...]}, ...],
   "merges": [{"reading": "audiveris", "decisions": [...]}, ...],
   "decisions": [...]}
  fusions    one entry per fusion of the whole score, in the order they were made; the first is the main one. With a
             single Audiveris reading (second-reading off, or only one reading made) there is one. Its decisions are
             all that fusion's rules decided, written before merge() takes anything from it, so a decision of a
             fusion whose page or bar was not taken still shows. "at" is a place in that fusion; a page taken bar by
             bar has the same systems and columns in every fusion, a page taken whole is as that fusion found it.
  merges     one entry per merge(), in the order they were made, named by the reading of the fusion merged in: all
             that merge decided (second-reading: a bar or a whole page taken from that fusion, and what a bar so
             taken had otherwise there, its staff's clef and octave). Written when the merge is made, and not taken
             back by a later merge; with a single reading there is none.
  decisions  every step after the last merge (tidy and the rules of fuse.main), about the score as written to
             fused.json.
What a staff was taken for (voice, keyboard, which voice) is found once for each fusion, by the rules of voices.py. Where one of them
changed it, the record (step voices, field kind, role or voices, or piece_voices: a voice of the piece found at this staff;
before null: what the staff is taken for first) is among the decisions of that fusion, at its system and
staff; so are those about a system left out of the piece (set_aside in fused.json, or called no music by the user), which has no staff there. The last time, on fused.json itself, is written in voices.json under decisions.
Where a bar of fused.json comes from: going through the merges in order, the fusion the last second-reading
decision of field a names, at the bar or, for a page taken whole, at its system (after: the fusion's reading, as
written in fusions); with none, the main fusion. Its history is that fusion's decisions at its place, then the
merges', then those of the decisions part. A decision is never copied from one part to another, and every part is
counted on its own (the trigger counts of the rules have one column for each).
The first pass over the pages (only to find the voices) is not written: its systems are made again.
work/adopted.json holds those of grace_check.py under decisions (pipeline/bars.py): the grace notes the model saw
(grace-seen). Read them after fuse.py's."""

KEY = '_why'
WRITTEN = '_written'     # on a record kept under KEY: written already (collect(mark=True)); never itself written
NO_RULE = 'no-rule'     # the name of what stands where no rule decided (prefer-homr off: Audiveris' reading); no rule
OWN = {KEY, 'a', 'h', 'events'}       # what watch() does not compare as a field of the bar: the readings, the events


def path_beside(out, default):
    """where the decisions of a fusion written to out go: work/decisions.json beside work/fused.json; beside any other
    out, its name with .decisions (x.json: x.decisions.json), so that fusions written to one folder keep their own"""
    import os
    d, f = os.path.split(os.path.abspath(out))
    return os.path.join(d, 'decisions.json' if default else os.path.splitext(f)[0] + '.decisions.json')


def note(obj, rule, field, before, after, origin=(), onset=None, step='fuse', col=None, read=None):
    """a decision about obj (a bar, a staff of a system, a system; col: the bar column a decision about a system is
    about, such as its length); read: the words it rests on, as they were read"""
    rec = dict(rule=rule, step=step, field=field, before=before, after=after, **{'from': list(origin)})
    if onset is not None:
        rec['onset'] = onset
    if col is not None:
        rec['col'] = col
    if read is not None:
        rec['read'] = read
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


def collect(systems, to_json=str, mark=False):
    """every decision kept on these systems, their staves and bars, with where it is, but those written before
    (mark). mark=False: the hidden key taken off. mark=True: the decisions stay where they are (a merge still reads
    them) and are marked written, so that none is written twice"""
    import json
    plain = lambda x: json.loads(json.dumps(x, default=to_json, ensure_ascii=False))
    out = []

    def take(obj, at):
        recs = obj.get(KEY) or [] if mark else obj.pop(KEY, None) or []
        for rec in recs:
            if rec.get(WRITTEN):
                continue
            where, rec2 = dict(at), dict(rec)
            for k in ('col', 'onset'):
                if k in rec2:
                    where[k] = rec2.pop(k)
            out.append(plain(dict(rec2, at=where)))
            if mark:
                rec[WRITTEN] = True
    for s in systems:
        take(s, dict(page=s['page'], system=s['system']))
        for k, st in enumerate(s['staves']):
            take(st, dict(page=s['page'], system=s['system'], staff=k))
            for c, b in enumerate(st['bars']):
                take(b, dict(page=s['page'], system=s['system'], staff=k, col=c))
    return out


def handed_on(systems, rows):
    """the decisions kept on the records of the staves (rows, per system; voices.layout_note) are from here on kept on the staves"""
    for s, row in zip(systems, rows):
        for st, r in zip(s['staves'], row):
            if r.get(KEY):
                st.setdefault(KEY, []).extend(r.pop(KEY))


def of_rows(systems, rows):
    """the decisions kept on the records of the staves, taken off, with where they are"""
    return collect([dict(page=s['page'], system=s['system'], staves=[dict({KEY: r.pop(KEY, [])}, bars=[]) for r in row]) for s, row in zip(systems, rows)])


def clear(systems):
    collect(systems)


class watch:
    """with watch(rule, systems): every value of an event the rule changes in these systems is one decision of it,
    noted on its bar with the onset of the event. A bar whose events the rule replaces by others (not the same onsets
    in the same order: a bar filled whole) is one decision about the bar: field events, the number of events before
    and after. What the rule leaves as it was is no decision."""
    def __init__(self, rule, systems):
        import rules
        self.rule, self.systems = rule, systems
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
                    note(b, self.rule, f, was.get(f), b.get(f), self.origin)
            for f, x, y, on in changes(old, bars.adopted(b) or []):
                note(b, self.rule, f or 'events', x, y, self.origin, onset=on)
        return False
