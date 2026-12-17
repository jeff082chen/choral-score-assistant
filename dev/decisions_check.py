"""Is every difference between what an engine read and what was adopted the recorded decision of a named rule?

    python dev/decisions_check.py WORK_DIR [WORK_DIR ...] [--list N]

WORK_DIR holds fused.json and decisions.json (stage 2B), and adopted.json when the model ran. For every bar the
adopted events are compared with the reading they were taken from (the bar's "source"), event by event and field by
field, and each difference must have a decision at the same place for the same field:

  a bar chosen by a rule (any status but agree, single, single-invalid, missing)
                                   -> a decision with field "source" at the bar
  an event whose field differs     -> a decision with that field at the bar, with the event's onset
  events that are not the reading's events one for one (other onsets, another number of them)
                                   -> a decision with field "events" at the bar

Printed: the differences that have no decision, counted by kind, and the first N of them (--list). Exit code 1 when
there is any. While the rules are being registered the count goes down with every rule that writes its decisions;
at the end of stage 2B it is 0.

Only this direction is checked: a decision whose change a later rule undid is no fault.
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


def check(work):
    """-> [(kind, place, detail)] for every difference without a decision"""
    fused, made = load(work)
    have = collections.defaultdict(set)         # (page, system, staff, col) -> {(field, onset or None)}
    for d in made:
        at = d['at']
        if 'col' in at and 'staff' in at:       # of one bar; one of a staff, a system or a column of a system explains no event
            have[at['page'], at['system'], at['staff'], at['col']].add((d['field'], onset(at['onset']) if 'onset' in at else None))
    missing = []
    for s in fused['systems']:
        for k, st in enumerate(s['staves']):
            for c, b in enumerate(st['bars']):
                place = (s['page'], s['system'], k, c)
                got = have[place]
                if b.get('status') not in NO_CHOICE and not any(f == 'source' for f, _ in got) and b.get('status') != 'repeat-sign':
                    missing.append(('choice', place, b.get('status')))
                ev, src = b.get('events'), b.get(ENGINE.get(b.get('source'), ''))
                if ev is None or src is None:
                    if ev and not any(f == 'events' for f, _ in got):       # events with no reading behind them
                        missing.append(('events', place, f'no reading of {b.get("source")}'))
                    continue
                if [onset(e['onset']) for e in ev] != [onset(e['onset']) for e in src]:
                    if not any(f == 'events' for f, _ in got):
                        missing.append(('events', place, f'{len(src)} events read, {len(ev)} adopted'))
                    continue
                for e, r in zip(ev, src):
                    for field in sorted(set(e) | set(r)):
                        if e.get(field) != r.get(field) and (field, onset(e['onset'])) not in got \
                                and not any(f == 'events' for f, _ in got):
                            missing.append((field, place + (onset(e['onset']),), f'{r.get(field)!r} -> {e.get(field)!r}'))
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
    sys.exit(1 if total else 0)


if __name__ == '__main__':
    main()
