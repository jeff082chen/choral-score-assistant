#!/usr/bin/env python3
"""Build benchmark items from a finished pipeline job and a reviewed MusicXML of the same piece.

usage: build_from_job.py JOB_DIR REFERENCE.musicxml OUT_DIR --name m5 --map "S=Soprano,A=Alto,T=Tenor,B=Bass"
                         [--bars 60] [--seed 1]

JOB_DIR is an output folder of pipeline/run.py (job.json, work/fused.json, work/voices.json, work/pages).
The items are cut exactly as the pipeline cuts them when it asks a model, so the benchmark measures the task the
pipeline really poses. Written under OUT_DIR:
  arb_NAME/    kind arbitrate: every bar of a single-voice staff where the two engines differ; the reference says
               which reading is right (A, B or NEITHER). Order of A and B from a hash of the item id.
  lyr_NAME/    kind lyrics (only when the reference carries lyrics): one image per single-voice staff of a system,
               from above the staff down to the next staff, with the reference syllables of those bars in order.
  bars_NAME/   a random sample of single-voice bars with the reference reading, for the tasks transcribe (image ->
               events) and verify (image + candidate with or without one planted error -> verdict).
Bars are matched by index (bar i of the job = measure i of the reference), so the job must have found every bar:
the script stops when the bar counts differ. OUT_DIR holds copyrighted material when the score is: keep it out of git.
"""
import argparse, hashlib, json, os, random, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'pipeline'))
import mxl
sys.path.insert(0, os.path.join(HERE, '..', 'reading_probe'))
from arbitrate_prompt import as_probe_events  # noqa: E402
from evaluate import notes


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job_dir'); ap.add_argument('reference'); ap.add_argument('out'); ap.add_argument('--name', required=True)
    ap.add_argument('--map', required=True); ap.add_argument('--bars', type=int, default=60); ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    import cv2
    work = os.path.join(a.job_dir, 'work')
    fused = json.load(open(os.path.join(work, 'fused.json'))); vj = json.load(open(os.path.join(work, 'voices.json')))
    ref = {p['name'] or p['id']: p['measures'] for p in mxl.read(a.reference)}
    pmap = dict(kv.split('=') for kv in a.map.split(','))
    nref = len(next(iter(ref.values()))); njob = sum(s['ncol'] for s in fused['systems'])
    if nref != njob:
        sys.exit(f'the job has {njob} bars, the reference {nref}: bars cannot be matched by index')
    pages = {}
    arb, bars = [], []
    bar0 = 0
    for si, s in enumerate(fused['systems']):
        for k, st in enumerate(s['staves']):
            vs = vj['systems'][si]['staves'][k]['voices']
            if vj['systems'][si]['staves'][k]['role'] != 'voice' or len(vs) != 1 or vs[0] not in pmap:
                continue
            clef = st['clef'] or ['G', 2, 0]
            up = 1 if clef[0] == 'G' and st.get('shift') == -1 else 0
            for c, b in enumerate(st['bars']):
                gm = ref[pmap[vs[0]]][bar0 + c]
                g = notes(gm['events'])
                L = F(b['L']) if b.get('L') else F(4)
                base = dict(part=vs[0], measure=bar0 + c, page=s['page'], key=st.get('key') or 0,
                            clef='bass' if clef[0] == 'F' else 'treble8' if up else 'treble',
                            time=f'{L.numerator}/{4 * L.denominator}', geom=(si, k, c))
                iid = f'{a.name}.p{s["page"]}.s{s["system"]}.st{k}.b{c}'
                if b.get('a') is not None and b.get('h') is not None and notes(b['a']) != notes(b['h']):
                    swap = int(hashlib.sha1(iid.encode()).hexdigest(), 16) % 2 == 1
                    cand = {'A': b['h'] if swap else b['a'], 'B': b['a'] if swap else b['h']}
                    ans = next((x for x in 'AB' if notes(cand[x]) == g), 'NEITHER')
                    arb.append(dict(base, id=iid, candidates={x: as_probe_events(v, up) for x, v in cand.items()},
                                    engines={'A': 'homr' if swap else 'audiveris', 'B': 'audiveris' if swap else 'homr'},
                                    answer=ans, pipeline_status=b.get('status')))
                if g:
                    bars.append(dict(base, id=iid, reference=as_probe_events(gm['events'], up),
                                     engines_agree=b.get('a') is not None and b.get('h') is not None and notes(b['a']) == notes(b['h'])))
        bar0 += s['ncol']
    random.Random(a.seed).shuffle(bars)
    bars = bars[:a.bars]
    lyr = []
    bar0 = 0
    for si, s in enumerate(fused['systems']):
        for k, st in enumerate(s['staves']):
            vs = vj['systems'][si]['staves'][k]['voices']
            if vj['systems'][si]['staves'][k]['role'] != 'voice' or len(vs) != 1 or vs[0] not in pmap:
                continue
            syl = [e['lyric'] for m in ref[pmap[vs[0]]][bar0:bar0 + s['ncol']] for e in m['events'] if e.get('lyric')]
            if syl:
                nxt = s['staves'][k + 1]['top'] if k + 1 < len(s['staves']) else st['bottom'] + 9 * st['spacing']
                lyr.append(dict(id=f'{a.name}.p{s["page"]}.s{s["system"]}.st{k}', part=vs[0], page=s['page'], clef='',
                                syllables=syl, box=(si, k, float(nxt))))
        bar0 += s['ncol']

    def write(kind, items, sub):
        d = os.path.join(a.out, f'{sub}_{a.name}'); os.makedirs(os.path.join(d, 'images'), exist_ok=True)
        for it in items:
            si, k, c = it.pop('geom')
            s = fused['systems'][si]; st = s['staves'][k]
            if s['page'] not in pages:
                pages[s['page']] = cv2.imread(os.path.join(work, 'pages', f'p-{s["page"]:03d}.png'), 0)
            g = pages[s['page']]
            xa, xb = s['extents'][c]; sp = st['spacing']
            crop = g[int(max(0, st['top'] - 4.5 * sp)):int(st['bottom'] + 4.5 * sp), int(max(0, xa - 1.2 * sp)):int(xb + 0.8 * sp)]
            kk = 1568 / max(crop.shape)
            if kk < 1:
                crop = cv2.resize(crop, None, fx=kk, fy=kk, interpolation=cv2.INTER_AREA)
            it['image'] = f'images/{it["id"]}.png'
            cv2.imwrite(os.path.join(d, it['image']), crop)
        data = dict(items=items, source=a.name)
        if kind:
            data['kind'] = kind
        json.dump(data, open(os.path.join(d, 'items.json'), 'w'), ensure_ascii=False)
        return d

    if lyr:
        d = os.path.join(a.out, f'lyr_{a.name}'); os.makedirs(os.path.join(d, 'images'), exist_ok=True)
        for it in lyr:
            si, k, nxt = it.pop('box')
            s = fused['systems'][si]; st = s['staves'][k]; sp = st['spacing']
            if s['page'] not in pages:
                pages[s['page']] = cv2.imread(os.path.join(work, 'pages', f'p-{s["page"]:03d}.png'), 0)
            g = pages[s['page']]
            crop = g[int(max(0, st['top'] - 2 * sp)):int(nxt - 0.5 * sp), int(max(0, st['x0'] - 2 * sp)):int(s['extents'][-1][1] + sp)]
            kk = 2000 / max(crop.shape)
            if kk < 1:
                crop = cv2.resize(crop, None, fx=kk, fy=kk, interpolation=cv2.INTER_AREA)
            it['image'] = f'images/{it["id"]}.png'
            cv2.imwrite(os.path.join(d, it['image']), crop)
        json.dump(dict(items=lyr, source=a.name, kind='lyrics'), open(os.path.join(d, 'items.json'), 'w'), ensure_ascii=False)
        print(d, len(lyr), sum(len(i['syllables']) for i in lyr), 'syllables')
    import collections
    print(write('arbitrate', arb, 'arb'), len(arb), dict(collections.Counter(i['answer'] for i in arb)))
    print(write(None, bars, 'bars'), len(bars))


if __name__ == '__main__':
    main()
