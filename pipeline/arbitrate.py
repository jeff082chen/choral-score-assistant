#!/usr/bin/env python3
"""Let a local vision model (Ollama) choose between the two readings of the bars no rule could settle.

usage: arbitrate.py JOB.json [--model qwen3.8:27b-q4_K_M] [--status prior] [--host http://localhost:11434] [--limit N]

Only bars whose status is in --status (default: prior = both readings have the right length and nothing else
decides) are sent: the image of the bar and the two readings, order decided by a hash. The answer A / B replaces
the reading; NEITHER leaves it and marks the bar. Measured on the benchmark (benchmarks/omr_compare): the model
picks the right reading in about nine of ten such bars without thinking, in under ten seconds each.
Every answer is kept in work/arbitration.jsonl; a re-run reuses them.
"""
import argparse, hashlib, json, os, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'skill', 'scripts'), os.path.join(HERE, '..', 'benchmarks', 'reading_probe')]

TYPES = {F(4): 'whole', F(2): 'half', F(1): 'quarter', F(1, 2): 'eighth', F(1, 4): '16th', F(1, 8): '32nd'}
ACC = {0: '', 1: '#', -1: 'b', 2: '##', -2: 'bb'}


def as_probe_events(events, octave_up):
    """pipeline events -> the event format the benchmark prompt was measured with (rests between notes included)"""
    out = []
    for e in sorted(events, key=lambda e: F(e['onset'])):
        d = F(e['dur'])
        # the plainest spelling of the length: no triplet before a triplet, fewer dots before more
        # (a quarter is also "a dotted quarter under a triplet": 3/2 x 2/3)
        cands = [(trip, dd, name) for base, name in TYPES.items() for dd, mul in ((0, F(1)), (1, F(3, 2)), (2, F(7, 4)))
                 for trip, k in ((False, F(1)), (True, F(2, 3))) if d == base * mul * k]
        trip, dots, typ = min(cands) if cands else (False, 0, None)
        out.append(dict(rest=bool(e['rest']), type=typ or 'quarter', dots=dots, triplet=trip,
                        pitches=[f'{s}{ACC.get(int(a), "")}{int(o) + octave_up}' for s, a, o in e['pitches']],
                        tie=any(e['ties']) if e['ties'] else False))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('--model', default='qwen3.8:27b-q4_K_M'); ap.add_argument('--status', default='prior')
    ap.add_argument('--host', default='http://localhost:11434'); ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--think', default='false'); ap.add_argument('--num-predict', type=int, default=1500)
    a = ap.parse_args()
    import cv2
    import run_probe as RP
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    path = os.path.join(work, 'fused.json')
    fused = json.load(open(path))
    log_path = os.path.join(work, 'arbitration.jsonl')
    cache = {}
    if os.path.exists(log_path):
        for line in open(log_path):
            r = json.loads(line)
            if 'choice' in r:
                cache[r['key']] = r
    wanted = set(a.status.split(','))
    vpath = os.path.join(work, 'voices.json')
    roles = json.load(open(vpath))['systems'] if os.path.exists(vpath) else None
    crops = os.path.join(work, 'arbitration'); os.makedirs(crops, exist_ok=True)
    pages = {}
    n = changed = 0
    bar0 = 0
    think = False if a.think == 'false' else a.think
    with open(log_path, 'a') as log:
        for si, s in enumerate(fused['systems']):
            for k, st in enumerate(s['staves']):
                if roles and roles[si]['staves'][k]['role'] != 'voice':
                    continue          # only sung staves are worth a model call
                for c, b in enumerate(st['bars']):
                    if b.get('status') not in wanted or b.get('a') is None or b.get('h') is None:
                        continue
                    if a.limit and n >= a.limit:
                        continue
                    n += 1
                    iid = f'p{s["page"]}.s{s["system"]}.st{k}.b{c}'
                    clef = st['clef'] or ['G', 2, 0]
                    up = 1 if clef[0] == 'G' and st.get('shift') == -1 else 0
                    swap = int(hashlib.sha1(iid.encode()).hexdigest(), 16) % 2 == 1
                    cand = {'A': b['h'] if swap else b['a'], 'B': b['a'] if swap else b['h']}
                    key = hashlib.sha1(json.dumps([iid, a.model, cand], sort_keys=True, default=str).encode()).hexdigest()
                    if key in cache:
                        choice = cache[key]['choice']
                    else:
                        if s['page'] not in pages:
                            pages[s['page']] = cv2.imread(os.path.join(work, 'pages', f'p-{s["page"]:03d}.png'), 0)
                        g = pages[s['page']]
                        xa, xb = s['extents'][c]; sp = st['spacing']
                        crop = g[int(max(0, st['top'] - 4.5 * sp)):int(st['bottom'] + 4.5 * sp),
                                 int(max(0, xa - 1.2 * sp)):int(xb + 0.8 * sp)]
                        kk = 1568 / max(crop.shape)
                        if kk < 1:
                            crop = cv2.resize(crop, None, fx=kk, fy=kk, interpolation=cv2.INTER_AREA)
                        img = os.path.join(crops, iid + '.png'); cv2.imwrite(img, crop)
                        L = F(b['L'])
                        it = dict(clef='bass' if clef[0] == 'F' else 'treble8' if up else 'treble', key=b.get('key', st.get('key')) or 0,
                                  time=f'{L.numerator}/{4 * L.denominator}' if L else '4/4',
                                  candidates={x: as_probe_events(v, up) for x, v in cand.items()})
                        r = RP.ask(a.host, a.model, RP.prompt_arbitrate(it), img, RP.ARBITRATE_SCHEMA, think, 8192, 900,
                                   a.num_predict)
                        choice = (r.get('answer') or {}).get('choice')
                        rec = dict(key=key, id=iid, model=a.model, seconds=r.get('seconds'), error=r.get('error'))
                        if choice:
                            rec['choice'] = choice
                        log.write(json.dumps(rec) + '\n'); log.flush()
                        print(f'{iid}: {choice or r.get("error")} ({r.get("seconds")}s)', flush=True)
                        if n == 1 and not choice:
                            sys.exit(f'first request failed: {r.get("error")}')
                    if choice in ('A', 'B'):
                        src = ('homr' if swap else 'audiveris') if choice == 'A' else ('audiveris' if swap else 'homr')
                        if src != b['source']:
                            changed += 1
                        b.update(events=b['h'] if src == 'homr' else b['a'], source=src, status='model', decided_from=b['status'])
                    elif choice == 'NEITHER':
                        b['model_says_neither'] = True
    import corrections, fuse
    for s in fused['systems']:
        corrections.tidy(s)                 # a reading taken over from an engine brings its own marks and ties
    corrections.sung_anew(fused['systems'])
    corrections.repeat_signs(fused['systems'])
    tmp = path + '.tmp'                   # written beside and moved, so a failure cannot leave half a file
    json.dump(fused, open(tmp, 'w'), ensure_ascii=False, default=fuse.to_json)
    os.replace(tmp, path)
    print(f'{n} bars sent or reused, {changed} readings changed')


if __name__ == '__main__':
    main()
