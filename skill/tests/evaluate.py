"""Compare recognised pitches against a ground-truth MusicXML, per staff, slot by slot.

usage:
  evaluate.py TRUTH.musicxml --cv work/notes_auto.json --map "Piano|1|0=1:1,..."   (CV notes: sid -> part:staff)
  evaluate.py TRUTH.musicxml --score work/score.json [--map "P4:1=1:1"] [--measures 0-3]
  --truth-parts / --measures restrict the truth.  Output: JSON metrics + mismatches.

A slot = all notes sounding-onset together on one staff (chord tones of every voice). Truth and prediction
slot sequences are aligned by edit distance (insert/delete/substitute), then
  notehead precision/recall   multiset match on (letter, octave)  - "did we find the head on that line/space"
  pitch spelling accuracy     among matched heads: alteration equal too
  chord exact                 slots whose full spelled pitch set is identical
  onset/duration (score.json only): matched slots with equal measure onset and equal duration
"""
import argparse, json, sys, os
from collections import Counter
from fractions import Fraction as Fr
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))


def truth_slots(path, measures=None):
    from music21 import converter, stream
    s = converter.parse(path)
    out = {}
    for pi, p in enumerate(s.parts):
        slots = {}
        for mi, m in enumerate(p.getElementsByClass(stream.Measure)):
            if measures and not (measures[0] <= mi <= measures[1]):
                continue
            for el in m.recurse().notes:
                if el.duration.isGrace:
                    continue
                on = Fr(el.getOffsetInHierarchy(m)).limit_denominator(64)
                k = (mi, on)
                for n in (el.notes if el.isChord else [el]):
                    if n.tie is not None and n.tie.type in ('stop', 'continue'):
                        tied = True
                    else:
                        tied = False
                    slots.setdefault(k, []).append((n.pitch.step, int(n.pitch.alter), int(n.pitch.octave),
                                                    Fr(el.duration.quarterLength).limit_denominator(64), tied))
        out[pi + 1] = [dict(key=k, notes=v) for k, v in sorted(slots.items())]
    return out


def pred_from_score(path, measures=None):
    from score import load, F
    sc = load(path)
    out = {}
    k = 0
    for p in sc['parts']:
        for st in range(1, p['staves'] + 1):
            k += 1
            slots = {}
            for e in sc['events']:
                if e['part'] != p['id'] or e['staff'] != st or e['rest'] or e['grace']:
                    continue
                if measures and not measures[0] <= e['measure'] <= measures[1]:
                    continue
                key = (e['measure'] - (measures[0] if measures else 0), F(e['onset']))
                for n in e['notes']:
                    slots.setdefault(key, []).append((n['step'], n['alter'], n['octave'], F(e['dur']),
                                                      n.get('tie') in ('stop', 'continue')))
            out[f'{p["id"]}:{st}'] = [dict(key=kk, notes=v) for kk, v in sorted(slots.items())]
    return out


def pred_from_cv(path):
    recs = json.load(open(path))
    out = {}
    for r in recs:
        s = r['s']
        groups = []
        for n in sorted(r['notes'], key=lambda n: n['x']):
            if groups and abs(n['x'] - groups[-1]['x']) < 1.6 * s:
                groups[-1]['notes'].append((n['letter'], n['alter'], n['octave'], None, bool(n.get('tie_prev'))))
            else:
                groups.append(dict(x=n['x'], notes=[(n['letter'], n['alter'], n['octave'], None, bool(n.get('tie_prev')))]))
        out.setdefault(r['sid'], [])
        out[r['sid']] += [dict(key=(None, g['x']), notes=g['notes']) for g in groups]
    return out


def align(T, P):
    def cost(a, b):
        A = Counter((x[0], x[2]) for x in a['notes']); B = Counter((x[0], x[2]) for x in b['notes'])
        inter = sum((A & B).values())
        return 1 - inter / max(1, max(sum(A.values()), sum(B.values())))
    n, m = len(T), len(P)
    D = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        D[i][0] = i
    for j in range(1, m + 1):
        D[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            D[i][j] = min(D[i - 1][j] + 1, D[i][j - 1] + 1, D[i - 1][j - 1] + 1.6 * cost(T[i - 1], P[j - 1]))
    i, j, pairs = n, m, []
    while i > 0 and j > 0:
        if abs(D[i][j] - (D[i - 1][j - 1] + 1.6 * cost(T[i - 1], P[j - 1]))) < 1e-9:
            pairs.append((i - 1, j - 1)); i -= 1; j -= 1
        elif abs(D[i][j] - (D[i - 1][j] + 1)) < 1e-9:
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def score_pair(T, P, timing=False):
    pairs = align(T, P)
    tp_head = tp_pitch = 0
    chord_exact = onset_ok = dur_ok = 0
    mism = []
    for i, j in pairs:
        A = Counter((x[0], x[2]) for x in T[i]['notes']); B = Counter((x[0], x[2]) for x in P[j]['notes'])
        tp_head += sum((A & B).values())
        Ap = Counter((x[0], x[1], x[2]) for x in T[i]['notes']); Bp = Counter((x[0], x[1], x[2]) for x in P[j]['notes'])
        tp_pitch += sum((Ap & Bp).values())
        if Ap == Bp:
            chord_exact += 1
        else:
            mism.append(dict(truth=[f'{s}{a:+d}{o}' for s, a, o, *_ in T[i]['notes']],
                             pred=[f'{s}{a:+d}{o}' for s, a, o, *_ in P[j]['notes']], at=str(T[i]['key'])))
        if timing:
            if T[i]['key'] == P[j]['key']:
                onset_ok += 1
            if sorted(x[3] for x in T[i]['notes'])[:1] == sorted(x[3] for x in P[j]['notes'])[:1]:
                dur_ok += 1
    nt = sum(len(t['notes']) for t in T)
    npd = sum(len(p['notes']) for p in P)
    res = dict(truth_heads=nt, pred_heads=npd, head_recall=round(tp_head / max(1, nt), 4),
               head_precision=round(tp_head / max(1, npd), 4), pitch_accuracy_on_found=round(tp_pitch / max(1, tp_head), 4),
               pitch_recall=round(tp_pitch / max(1, nt), 4), slots=len(T), chord_exact=round(chord_exact / max(1, len(T)), 4))
    if timing:
        res.update(onset_exact=round(onset_ok / max(1, len(T)), 4), duration_exact=round(dur_ok / max(1, len(T)), 4))
    return res, mism


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('truth'); ap.add_argument('--cv', default=''); ap.add_argument('--score', default='')
    ap.add_argument('--map', required=True, help='pred_key=truth_staff_number, comma separated')
    ap.add_argument('--measures', default=''); ap.add_argument('--truth-measures', default='')
    ap.add_argument('--out', default='')
    a = ap.parse_args()
    mr = tuple(int(x) for x in a.measures.split('-')) if a.measures else None
    tmr = tuple(int(x) for x in a.truth_measures.split('-')) if a.truth_measures else None
    T = truth_slots(a.truth, tmr)
    P = pred_from_cv(a.cv) if a.cv else pred_from_score(a.score, mr)
    report = {}
    tot = Counter()
    for item in a.map.split(','):
        pk, tk = item.rsplit('=', 1)
        tl = T[int(tk)]
        pl = []
        for k_ in pk.split('+'):                 # several staves (systems) of one part in a row
            if k_ not in P:
                print(f'no prediction for {k_!r}; have {list(P)[:8]}')
            pl += P.get(k_, [])
        res, mism = score_pair(tl, pl, timing=bool(a.score))
        report[pk] = dict(res, mismatches=mism[:30])
        for k in ('truth_heads', 'pred_heads'):
            tot[k] += res[k]
        tot['tp_head'] += round(res['head_recall'] * res['truth_heads'])
        tot['tp_pitch'] += round(res['pitch_recall'] * res['truth_heads'])
        tot['slots'] += res['slots']
        tot['chord_exact'] += round(res['chord_exact'] * res['slots'])
    report['_total'] = dict(truth_heads=tot['truth_heads'], pred_heads=tot['pred_heads'],
                            head_recall=round(tot['tp_head'] / max(1, tot['truth_heads']), 4),
                            head_precision=round(tot['tp_head'] / max(1, tot['pred_heads']), 4),
                            pitch_recall=round(tot['tp_pitch'] / max(1, tot['truth_heads']), 4),
                            chord_exact=round(tot['chord_exact'] / max(1, tot['slots']), 4), slots=tot['slots'])
    txt = json.dumps(report, indent=1, ensure_ascii=False, default=str)
    if a.out:
        open(a.out, 'w').write(txt)
    print(json.dumps(report['_total']))
    for k, v in report.items():
        if k != '_total':
            print(k, {kk: vv for kk, vv in v.items() if kk != 'mismatches'})
            for mm in v['mismatches'][:8]:
                print('    ', mm)


if __name__ == '__main__':
    main()
