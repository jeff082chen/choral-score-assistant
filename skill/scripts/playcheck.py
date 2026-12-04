"""Independent expectation for MIDI verification (v2.2).

Recomputes, from score.json alone, which notes a practice MIDI must contain - per part, as (part, pitch,
on_tick, off_tick) - WITHOUT using midi.py's playback_notes / tie merging / swing code, so a bug in the writer
cannot confirm itself. Shares only the decisions that are inputs (playback order, measure range, count-in,
swing rule name, parts), which are recorded in the manifest and checked elsewhere (validate.check_order).
"""
from collections import Counter, defaultdict
from fractions import Fraction as Fr


def _f(x):
    return Fr(x)


def expected_by_part(sc, pl):
    parts = set(pl['parts'])
    parts_meta = {p['id']: p for p in sc['parts']}
    order = list(pl['order'])
    if pl.get('mrange'):
        lo, hi = pl['mrange']
        order = [i for i in order if lo <= i <= hi]
    shift_ticks = pl['count_in'] * pl['beat_ticks']
    # occurrence start of every played bar
    occ, t = [], Fr(0)
    for i in order:
        occ.append((i, t))
        t += _f(sc['measures'][i]['length'])
    evs_by_m = defaultdict(list)
    for e in sc['events']:
        if e['part'] in parts and not e['rest'] and not e.get('grace'):
            evs_by_m[e['measure']].append(e)
    # swing: per occurrence / voice / quarter beat, event boundaries (not note copies) decide
    swing = set()
    if pl.get('swing') == 'dotted8':
        bounds = defaultdict(set)
        for k, (mi, t0) in enumerate(occ):
            a, b = sc['measures'][mi]['time'].split('/')
            if int(b) == 8 and int(a) % 3 == 0 and int(a) > 3 or Fr(4, int(b)) != 1:
                continue
            for e in evs_by_m.get(mi, []):
                v = e.get('lv') or e['voice']
                for x in (_f(e['onset']), _f(e['onset']) + _f(e['dur'])):
                    if x % 1:
                        bounds[(k, e['part'], e['staff'], v, x - x % 1)].add(x % 1)
        swing = {key for key, fr in bounds.items() if fr == {Fr(3, 4)}}

    def place(k, e, x):
        v = e.get('lv') or e['voice']
        if x % 1 == Fr(3, 4) and (k, e['part'], e['staff'], v, x - x % 1) in swing:
            x = x - x % 1 + Fr(2, 3)
        return occ[k][1] + x

    # every sounding note instance: (k, event, note, start, end)
    inst = []
    for k, (mi, t0) in enumerate(occ):
        for e in evs_by_m.get(mi, []):
            on = _f(e['onset'])
            for n in e['notes']:
                inst.append(dict(k=k, e=e, n=n, a=place(k, e, on), b=place(k, e, on + _f(n.get('dur', e['dur'])))))
    # grace notes (independent restatement of the rule): on the beat, each min(1/8 quarter, main/(2(n+1))) long,
    # the main note starts after them
    gq = Fr(1, 8)
    graces = defaultdict(list)
    for e in sc['events']:
        if e['part'] in parts and e.get('grace') and not e['rest']:
            graces[(e['measure'], e['part'], e['staff'], e.get('lv') or e['voice'], _f(e['onset']))].append(e)
    for (mi, part, staff, v, on_), ges in graces.items():
        ges = sorted(ges, key=lambda e: e['id'])
        for k, (mi2, t0) in enumerate(occ):
            if mi2 != mi:
                continue
            mains = [x for x in inst if x['k'] == k and x['e']['part'] == part and x['e']['staff'] == staff
                     and (x['e'].get('lv') or x['e']['voice']) == v and _f(x['e']['onset']) == on_]
            if not mains:
                continue
            a0 = mains[0]['a']
            g = min(gq, (min(x['b'] for x in mains) - a0) / (2 * (len(ges) + 1)))
            for i, e in enumerate(ges):
                for n in e['notes']:
                    inst.append(dict(k=k, e=e, n=dict(n, tie=None), a=a0 + i * g, b=a0 + (i + 1) * g))
            for x in mains:
                x['a'] = a0 + len(ges) * g
    # chain ties: a start/continue note grows by the stop/continue note of the same staff position starting where
    # it ends; same voice preferred
    starts_at = defaultdict(list)
    for x in inst:
        if x['n'].get('tie') in ('stop', 'continue'):
            starts_at[(x['e']['part'], x['e']['staff'], x['n']['step'], x['n']['octave'], x['n']['alter'], x['a'])].append(x)
    claimed = set()
    out = Counter()
    for x in sorted(inst, key=lambda x: x['a']):
        if id(x) in claimed:
            continue
        end = x['b']
        cur = x
        while cur['n'].get('tie') in ('start', 'continue'):
            c = [y for y in starts_at.get((cur['e']['part'], cur['e']['staff'], cur['n']['step'], cur['n']['octave'],
                                           cur['n']['alter'], end), []) if id(y) not in claimed]
            same = [y for y in c if (y['e'].get('lv') or y['e']['voice']) == (cur['e'].get('lv') or cur['e']['voice'])]
            nxt = (same or c or [None])[0]
            if nxt is None:
                break
            claimed.add(id(nxt))
            end = nxt['b']
            cur = nxt
        part_ = parts_meta[x['e']['part']]
        if x['n'].get('unpitched'):          # 2.3: drum key, restated (not music.sounding_key)
            p = int(x['n'].get('perc_key') or part_.get('perc_key') or 38)
        else:                                # written pitch + the part's transposition (stored as written)
            p = 12 * (x['n']['octave'] + 1) + {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}[x['n']['step']] \
                + x['n']['alter'] + int((part_.get('transpose') or {}).get('chromatic', 0))
        on_t = int(round(x['a'] * 960)) + shift_ticks
        off_t = int(round(end * 960)) + shift_ticks
        if off_t > on_t:
            out[(x['e']['part'], p, on_t, off_t)] += 1
    return out
