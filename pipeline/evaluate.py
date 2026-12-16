#!/usr/bin/env python3
"""Compare fused.json with a reviewed MusicXML, bar by bar and voice by voice (notes = onset, duration, pitch).

usage: evaluate.py FUSED.json REFERENCE.musicxml --map "0=S,1=A,2=T,3=Bar,4=B"   (staff position in system = part)
Prints counts only."""
import argparse, collections, json, os, sys
from fractions import Fraction as F
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mxl
import bars as BAR  # noqa: E402


def notes(events, with_ties=False):
    out = set()
    for e in events or []:
        if e['rest']:
            continue
        for k, p in enumerate(e['pitches']):
            out.add((F(e['onset']), F(e['dur']), p[0], int(p[1]), int(p[2])) + ((bool(e['ties'][k]),) if with_ties else ()))
    return frozenset(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('fused'); ap.add_argument('reference'); ap.add_argument('--map', required=True)
    ap.add_argument('--first-bar', type=int, default=0); ap.add_argument('--voices', help='voices.json: then --map is voice=part, e.g. S=Soprano'); ap.add_argument('--show', type=int, default=0)
    a = ap.parse_args()
    d = json.load(open(a.fused))
    ref = {p['name'] or p['id']: p['measures'] for p in mxl.read(a.reference)}
    vj = json.load(open(a.voices)) if a.voices else None
    pmap = {(k if vj else int(k)): v for k, v in (kv.split('=') for kv in a.map.split(','))}
    tot = collections.Counter(); by = collections.defaultdict(collections.Counter); shown = 0
    bar0 = a.first_bar
    for si, s in enumerate(d['systems']):
        for pos, st in enumerate(s['staves']):
            if vj:
                vs = vj['systems'][si]['staves'][pos]['voices']
                if len(vs) != 1 or vs[0] not in pmap:
                    if vs:
                        tot['bars_on_shared_staves_not_scored'] += s['ncol']
                    continue
                pos = vs[0]
            if pos not in pmap:
                continue
            pname, _, pstaff = pmap[pos].partition(':')
            gm = ref[pname]
            if pstaff:
                gm = [dict(m, events=[e for e in m['events'] if e['staff'] == pstaff]) for m in gm]
            for c, b in enumerate(st['bars']):
                if bar0 + c >= len(gm):
                    tot['beyond_reference'] += 1; continue
                g = notes(gm[bar0 + c]['events'])
                if not g and not notes(BAR.adopted(b)):
                    tot['rest_bars_ok'] += 1; continue
                tot['bars'] += 1
                ok = notes(BAR.adopted(b)) == g
                tot['fused_ok'] += ok
                tot['fused_ok_with_ties'] += notes(BAR.adopted(b), True) == notes(gm[bar0 + c]['events'], True)
                by[b['status']]['n'] += 1; by[b['status']]['ok'] += ok
                for eng, k in (('audiveris', 'a'), ('homr', 'h')):
                    if BAR.reading(b, eng) is not None:
                        tot[k + '_n'] += 1; tot[k + '_ok'] += notes(BAR.reading(b, eng)) == g
                tot['either_ok'] += any(BAR.reading(b, e) is not None and notes(BAR.reading(b, e)) == g for e in ('audiveris', 'homr'))
                if not ok and shown < a.show:
                    shown += 1
                    print(f'p{s["page"]} sys{s["system"]} {pmap[pos]} bar {bar0 + c}: {b["status"]}/{b["source"]} L={b["L"]}',
                          '\n  missing', sorted((str(x[0]), str(x[1]), x[2], x[3], x[4]) for x in g - notes(BAR.adopted(b))),
                          '\n  extra  ', sorted((str(x[0]), str(x[1]), x[2], x[3], x[4]) for x in notes(BAR.adopted(b)) - g))
        bar0 += s['ncol']
    print(json.dumps(dict(total=dict(tot), by_status={k: dict(v) for k, v in by.items()}, bars_in_piece=bar0,
                          reference_bars=len(next(iter(ref.values())))), indent=None))


if __name__ == '__main__':
    main()
