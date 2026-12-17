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
  field    the value changed (ties, pitches, fermata, ...; events for a bar filled whole, source for a choice of reading)
Only a change is a decision: a rule that looks and leaves every value as it was records nothing, and the counts of
the rules are counts of these records."""

KEY = '_why'


def path_beside(out, default):
    """where the decisions of a fusion written to out go: work/decisions.json beside work/fused.json; beside any other
    out, its name with .decisions (x.json: x.decisions.json), so that fusions written to one folder keep their own"""
    import os
    d, f = os.path.split(os.path.abspath(out))
    return os.path.join(d, 'decisions.json' if default else os.path.splitext(f)[0] + '.decisions.json')


def note(obj, rule, field, before, after, origin=(), onset=None, step='fuse'):
    """a decision about obj (a bar, a staff of a system, a system)"""
    rec = dict(rule=rule, step=step, field=field, before=before, after=after, **{'from': list(origin)})
    if onset is not None:
        rec['onset'] = onset
    obj.setdefault(KEY, []).append(rec)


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
            if 'onset' in rec:
                where['onset'] = rec.pop('onset')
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
