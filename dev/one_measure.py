"""For every bar listed as cut-short (corrections.cut_short): does the longer reading put all its notes of the bar in one
measure of its own?

    python dev/one_measure.py FUSED_JSON [FUSED_JSON ...] [-o OUT.json]

A measurement only: no step of the pipeline reads it. It reads the fused.json as fuse.py wrote it, nothing else.

The value of a bar, from the notes (rests left out) of the longer reading, the one not taken, in that bar:
  holds           every note carries the measure the engine gave it (the event's "bar"), and all are of one measure
  does not hold   every note carries its measure, and they are of two measures or more: notes of another measure were put
                  in this bar by their place on the page (readings.homr_bars)
  no measures     a note does not carry its measure: nothing can be said (counted apart, neither of the two above)

Written: {"counts": {value: bars}, "bars": [{fused, id, page, system, staff, bar, taken, measures, value, plays}]}, page
as printed on the item, system, staff and bar counted from 1 as in the review list (id is the review item's), taken the
engine whose reading was taken, measures the measures found (null where a note has none), plays the id of the bar that a
bar filled by the sign 'repeat the bar before' plays (null elsewhere): such a copy has the value of the bar it plays,
and is left out of the counts."""
import argparse, collections, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import bars as BAR  # noqa: E402
from corrections import left_out, played  # noqa: E402


def measures(bar):
    """the engine's own measures that the notes of the reading not taken are of, None where a note does not say"""
    other = 'homr' if bar.get('source') == 'audiveris' else 'audiveris'
    of = [e.get('bar') for e in BAR.reading(bar, other) or [] if not e['rest']]
    return None if any(m is None for m in of) else sorted({tuple(m) for m in of})


def value(ms):
    return 'no measures' if ms is None else 'holds' if len(ms) == 1 else 'does not hold'


def rows(fused):
    systems, where, n = fused['systems'], {}, 0
    for s in systems:
        for k, st in enumerate(s['staves']):
            where.update({(id(st), c): (s, k, c, n + c + 1) for c in range(len(st['bars']))})
        n += len(s['staves'][0]['bars']) if s['staves'] else 0
    name = lambda s, k, c: f'p{s["page"]}.s{s["system"]}.st{k}.b{c}'
    origin, out = played(systems), []
    for (_, c), (s, k, _, number) in where.items():
        st = s['staves'][k]
        src, col = origin.get((id(st), c), (st, c))
        b = src['bars'][col]
        if not left_out(b):
            continue
        ms = measures(b)
        copy = (src, col) != (st, c)
        out.append(dict(id=name(s, k, c), page=s['page'], system=s['system'] + 1, staff=k + 1, bar=number, taken=b.get('source'),
                        measures=ms, value=value(ms), plays=name(*where[id(src), col][:3]) if copy else None))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('fused', nargs='+'); ap.add_argument('-o', '--out')
    a = ap.parse_args()
    got = [dict(fused=f, **r) for f in a.fused for r in rows(json.load(open(f)))]
    counts = collections.Counter(r['value'] for r in got if not r['plays'])
    text = json.dumps(dict(counts=dict(sorted(counts.items())), bars=got), indent=1)
    if a.out:
        open(a.out, 'w').write(text)
        print(dict(sorted(counts.items())), 'copies', sum(bool(r['plays']) for r in got))
    else:
        print(text)


if __name__ == '__main__':
    main()
