"""Is every difference between what an engine read and what was adopted the recorded decision of a named rule?

    python dev/decisions_check.py WORK_DIR [WORK_DIR ...] [--list N]

WORK_DIR holds fused.json and decisions.json (stage 2B), and adopted.json when the model ran. For every bar the
adopted events are compared with the reading they were taken from (the bar's "source"), event by event and field by
field. Each difference must be the outcome of a decision, and each decision must agree with what stands:

  a bar chosen by a rule (any status but agree, single, single-invalid, missing)
                                   -> a decision with field "source" at the bar                          (choice)
  an event whose field differs     -> a decision with that field at the bar, with the event's onset, that left
                                      the value the event has                                            (<field>)
  events that are not the reading's events one for one (other onsets, another number of them)
                                   -> a decision with field "events" at the bar, made after the last choice
                                      of a reading                                                        (events)
  a bar of notes without pitch     -> a decision with field "unpitched" at the bar                    (unpitched)
  a bar whose length is not the length the system gives its column
                                   -> a decision with field "L" at the bar                                    (L)
  a decision about the bar (source, status, unpitched ...)
                                   -> the last one made left what the bar has                       (stale:<field>)
                                      and each found what the one before it left; the first found what a
                                      bar has before any decision (no source, or the engine's where its
                                      status was agree or single; notes with pitch; the length the system
                                      gives the column)                                    (gap:<field>)
  a decision about an event        -> it left what an event at that onset has, or what a later decision about
                                      the same value found                                          (stale:<field>)
                                      and found what was read there or what an earlier one left       (gap:<field>)

The decisions are read in the order made: those of fuse.py, then those of arbitrate.py. A decision that puts other
events in the bar (field source, events, or a: the bar taken from the second fusion) closes what went before:
decisions about single events before it were about the events it replaced and are not held against what stands.
A copy of a decision about a staff or a system (carried) explains no event.

Printed: the differences that have no decision and the decisions contradicted, counted by kind, and the first N of them (--list). Exit code 1 when
there is any. While the rules are being registered the count goes down with every rule that writes its decisions;
at the end of stage 2B it is 0.

A decision whose change a later rule undid is no fault where the later rule recorded it.
Not checked: the lengths the system gives its columns and the clef of a staff (fused.json holds no reading of
them to compare with); the status of a bar apart from its decisions; what the events are after a decision with field events (it records how many, not which); which of
several events at one onset a decision is about (the record has the onset only).
The files are read as they are described (pipeline/bars.py, pipeline/decisions.py), not through the pipeline.
"""
import argparse, collections, hashlib, json, os, sys
from fractions import Fraction as F

NO_CHOICE = {'agree', 'single', 'single-invalid', 'missing', None}
ENGINE = {'audiveris': 'a', 'homr': 'h'}


def load(work):
    """-> (the fusion with adopted.json laid over it, every decision)"""
    fused = json.load(open(os.path.join(work, 'fused.json')))
    made = list(json.load(open(os.path.join(work, 'decisions.json')))['decisions'])
    p = os.path.join(work, 'adopted.json')
    if os.path.exists(p):
        ad = json.load(open(p))
        sha = lambda name: hashlib.sha256(open(os.path.join(work, name), 'rb').read()).hexdigest()
        if ad.get('fused') != sha('fused.json') or ad.get('voices') != sha('voices.json'):
            sys.exit(f'{work}: adopted.json was made for another fused.json or voices.json')
        made += ad.get('decisions') or []
        fused.update(ad.get('top') or {})
        for s in fused['systems']:
            for k, st in enumerate(s['staves']):
                for c, b in enumerate(st['bars']):
                    for field, value in (ad.get('bars') or {}).get(f'{s["page"]}.{s["system"]}.{k}.{c}', {}).items():
                        b.pop(field, None) if value is None else b.__setitem__(field, value)
    return fused, made


def onset(x):
    return str(F(x))


def same(x, y):
    return json.dumps(x, sort_keys=True) == json.dumps(y, sort_keys=True)


# what a bar has before any decision about it (the fields that have such a value)
HEAD = {'source': lambda b, s, c: None, 'unpitched': lambda b, s, c: None,
        'L': lambda b, s, c: s['lengths'][c] if 'lengths' in s else None}
unheld = collections.Counter()      # decisions about a value the bar does not hold, by field: counted, not checked

WHOLE = ('source', 'events', 'a')       # decisions that put other events in the bar: what was decided about single
                                        # events before one of these was about the events it replaced


def check(work):
    """-> [(kind, place, detail)] for every difference without a decision, and every decision that what stands
    contradicts"""
    fused, made = load(work)
    at_bar = collections.defaultdict(list)      # (page, system, staff, col) -> its decisions, in the order made
    for d in made:
        at = d['at']
        # of one bar; one of a staff, a system or a column of a system explains no event, and neither does a copy
        # of such a one (carried)
        if 'col' in at and 'staff' in at and not d.get('carried'):
            at_bar[at['page'], at['system'], at['staff'], at['col']].append(d)
    missing = []
    for s in fused['systems']:
        for k, st in enumerate(s['staves']):
            for c, b in enumerate(st['bars']):
                place = (s['page'], s['system'], k, c)
                recs = at_bar[place]
                # 1. what a decision says about the bar itself (its source, status, length ...) and nothing changed
                #    after: the last one made says what stands
                of_bar = collections.defaultdict(list)
                for r in recs:
                    f = r['field']
                    if 'onset' not in r['at'] and f not in ('a', 'h', 'events') and f[:2] not in ('a.', 'h.'):
                        of_bar[f].append(r)
                for f, rs in of_bar.items():
                    if f not in b and rs[-1]['after'] is not None:
                        # a value the bar does not hold (the clef a bar of the second fusion was read in, which is
                        # its staff's there): nothing to hold the decision against
                        unheld[f] += 1
                    elif not same(rs[-1]['after'], b.get(f)):
                        missing.append(('stale:' + f, place, f'{rs[-1]["rule"]} left {rs[-1]["after"]!r}, the bar has {b.get(f)!r}'))
                    # what the first decision found is what a bar has before any: no reading chosen, notes with
                    # pitch, the length the system gives its column
                    first = HEAD.get(f, lambda b, s, c: None)(b, s, c)
                    # a bar both engines read alike, or only one read, has its source without a decision: the
                    # first decision about its status says it was such a bar
                    plain = f == 'source' and rs[0]['before'] in ENGINE and 'status' in of_bar and of_bar['status'][0]['before'] in NO_CHOICE - {None, 'missing'}
                    if f in HEAD and not plain and not same(rs[0]['before'], first) and not (f == 'L' and F(rs[0]['before']) == F(first)):
                        missing.append(('gap:' + f, place, f'{rs[0]["rule"]} found {rs[0]["before"]!r}, before any decision it is {first!r}'))
                    for x, y in zip(rs, rs[1:]):
                        if not same(x['after'], y['before']):
                            missing.append(('gap:' + f, place, f'{x["rule"]} left {x["after"]!r}, {y["rule"]} found {y["before"]!r}'))
                if b.get('status') not in NO_CHOICE and 'source' not in of_bar:
                    missing.append(('choice', place, b.get('status')))
                # what a bar has only by a decision: notes without pitch, a length that is not the length the
                # system gives its column
                if b.get('unpitched') and 'unpitched' not in of_bar:
                    missing.append(('unpitched', place, 'no decision'))
                if 'L' in b and 'lengths' in s and F(b['L']) != F(s['lengths'][c]) and 'L' not in of_bar:
                    missing.append(('L', place, f'the system gives the column {s["lengths"][c]}, the bar has {b["L"]}'))
                # 2. the events. Decisions about single events count from the last decision that put other events
                #    in the bar
                last = max([i for i, r in enumerate(recs) if r['field'] in WHOLE] + [-1])
                whole = recs[last] if last >= 0 else None
                filled = whole is not None and whole['field'] == 'events'
                single = collections.defaultdict(list)          # (field, onset) -> decisions, in order
                for r in recs[last + 1:]:
                    if 'onset' in r['at'] and r['field'][:2] not in ('a.', 'h.'):
                        single[r['field'], onset(r['at']['onset'])].append(r)
                ev, src = b.get('events'), b.get(ENGINE.get(b.get('source'), ''))
                if filled and whole['after'] != len(ev or []):
                    missing.append(('stale:events', place, f'{whole["rule"]} left {whole["after"]} events, the bar has {len(ev or [])}'))
                # a decision about an event: what it left is what an event at that onset has now, or what a later
                # decision about the same value found (onsets do not tell the voices of a bar apart: any event there)
                for (f, on), rs in single.items():
                    now = [e.get(f) for e in ev or [] if onset(e['onset']) == on]
                    for i, r in enumerate(rs):
                        if not any(same(r['after'], v) for v in now) and not any(same(r['after'], y['before']) for y in rs[i + 1:]):
                            missing.append(('stale:' + f, place + (on,), f'{r["rule"]} left {r["after"]!r}, the events there have {now!r}'))
                if ev is None or src is None:
                    if ev and not filled:       # events with no reading behind them
                        missing.append(('events', place, f'no reading of {b.get("source")}'))
                    continue
                if [onset(e['onset']) for e in ev] != [onset(e['onset']) for e in src]:
                    if not filled:
                        missing.append(('events', place, f'{len(src)} events read, {len(ev)} adopted'))
                    continue
                if filled:
                    continue
                for e, r in zip(ev, src):
                    for field in sorted(set(e) | set(r)):
                        if e.get(field) != r.get(field):
                            rs = single.get((field, onset(e['onset'])), [])
                            if not any(same(x['after'], e.get(field)) for x in rs):
                                missing.append((field, place + (onset(e['onset']),), f'{r.get(field)!r} -> {e.get(field)!r}'))
                # what a decision found is what was read there, or what an earlier decision left
                for (f, on), rs in single.items():
                    read = [r.get(f) for r in src if onset(r['onset']) == on]
                    for i, r in enumerate(rs):
                        if not any(same(r['before'], v) for v in read) and not any(same(r['before'], x['after']) for x in rs[:i]):
                            missing.append(('gap:' + f, place + (on,), f'{r["rule"]} found {r["before"]!r}, read there: {read!r}'))
    return missing


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('work', nargs='+'); ap.add_argument('--list', type=int, default=10)
    a = ap.parse_args()
    total = collections.Counter(); shown = 0
    for work in a.work:
        missing = check(work)
        kinds = collections.Counter(m[0] for m in missing)
        total.update(kinds)
        print(f'{work}: {len(missing)} differences without a decision' + (f' {dict(kinds)}' if missing else ''))
        for kind, place, detail in missing[:max(0, a.list - shown)]:
            print(f'    {kind} at {".".join(map(str, place))}: {detail}')
        shown += min(len(missing), max(0, a.list - shown))
    print(f'{sum(total.values())} in all' + (f': {dict(total)}' if total else ''))
    if unheld:
        print(f'not checked, the bar does not hold the value: {dict(unheld)}')
    sys.exit(1 if total else 0)


if __name__ == '__main__':
    main()
