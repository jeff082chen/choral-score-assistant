#!/usr/bin/env python3
"""Cut every bar of the single-voice staves of a finished job for review by an outside reader (a person, or a
stronger model than the ones the pipeline may use). No reference is needed, so this also covers pieces that have none.

usage: build_review.py JOB_DIR OUT_DIR --name m2 [--pages DIR] [--status prior,model,single,...] [--sample-agree 40]
                       [--reference REF.musicxml --map "S=Soprano,..."]

Written under OUT_DIR/review_NAME/: images/<id>.png and items.json, each item with the reading the pipeline kept
(`reading`, one line of text), its status, part, page, clef, key and time. With --reference a second file truth.json
says for each id whether the kept reading equals the reference; the reviewer must not be shown it. It is there to
measure how reliable the reviewer is before its verdicts are trusted on pieces without a reference.
--pages gives a folder with the page images (p-NNN.png or p-NN.png) when the job folder was copied without them; they
must have the resolution of the job. Bars with status agree are sampled (--sample-agree), all others are taken.
OUT_DIR holds copyrighted material when the score is: keep it out of git.
"""
import argparse, glob, json, os, random, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'pipeline'))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'skill', 'scripts'))

NAMES = {F(4): 'whole', F(2): 'half', F(1): 'quarter', F(1, 2): 'eighth', F(1, 4): '16th', F(1, 8): '32nd'}
ACC = {-2: 'bb', -1: 'b', 0: '', 1: '#', 2: '##'}


def dur_name(d):
    d = F(d)
    best = None
    for base, n in NAMES.items():
        for mul, dots in ((F(1), ''), (F(3, 2), ' dotted'), (F(7, 4), ' double-dotted')):
            for k, t in ((F(1), ''), (F(2, 3), ' (triplet)')):
                if d == base * mul * k:
                    c = (bool(t), len(dots), f'{n}{dots}{t}')
                    best = c if best is None or c < best else best
    return best[2] if best else f'{d} quarters'


def text(events):
    out = []
    evs = events or []
    end, multi = F(0), False
    for e in evs:      # more than one voice in the bar: say where each event starts
        multi |= F(e['onset']) < end; end = max(end, F(e['onset']) + F(e['dur']))
    for e in evs:
        if e.get('rest'):
            out.append(f'rest {dur_name(e["dur"])}')
        else:
            ps = '+'.join(f'{s}{ACC.get(a, "")}{o}' + ('~' if t else '') for (s, a, o), t in zip(e['pitches'], e.get('ties') or [False] * len(e['pitches'])))
            out.append(f'{ps} {dur_name(e["dur"])}' + (' fermata' if e.get('fermata') else ''))
        if multi:
            out[-1] = f'[beat {float(F(e["onset"])) + 1:g}] ' + out[-1]
    return '; '.join(out) if out else '(empty bar)'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job_dir'); ap.add_argument('out'); ap.add_argument('--name', required=True)
    ap.add_argument('--pages'); ap.add_argument('--status'); ap.add_argument('--sample-agree', type=int, default=40)
    ap.add_argument('--reference'); ap.add_argument('--map'); ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    import cv2
    work = os.path.join(a.job_dir, 'work')
    fused = json.load(open(os.path.join(work, 'fused.json'))); vj = json.load(open(os.path.join(work, 'voices.json')))
    want = set(a.status.split(',')) if a.status else None
    ref = None
    if a.reference:
        import mxl
        from evaluate import notes
        ref = {p['name'] or p['id']: p['measures'] for p in mxl.read(a.reference)}
        pmap = dict(kv.split('=') for kv in a.map.split(','))
        if len(next(iter(ref.values()))) != sum(s['ncol'] for s in fused['systems']):
            sys.exit('bar counts differ: bars cannot be matched by index')
    pdir = a.pages or os.path.join(work, 'pages')

    def page(n):
        for f in (f'p-{n:03d}.png', f'p-{n:02d}.png', f'p-{n}.png'):
            if os.path.exists(os.path.join(pdir, f)):
                return cv2.imread(os.path.join(pdir, f), 0)
        sys.exit(f'no image of page {n} in {pdir}')
    items, truth, bar0 = [], {}, 0
    for si, s in enumerate(fused['systems']):
        for k, st in enumerate(s['staves']):
            sv = vj['systems'][si]['staves'][k]
            if sv['role'] != 'voice' or len(sv['voices']) != 1:
                continue
            clef = st['clef'] or ['G', 2, 0]
            up = clef[0] == 'G' and st.get('shift') == -1
            for c, b in enumerate(st['bars']):
                status = b.get('status') or 'none'
                if want and status not in want and status != 'agree':
                    continue
                L = F(b['L']) if b.get('L') else F(4)
                iid = f'{a.name}.p{s["page"]}.s{s["system"]}.st{k}.b{c}'
                items.append(dict(id=iid, part=sv['voices'][0], page=s['page'], measure=bar0 + c + 1, status=status,
                                  clef='bass' if clef[0] == 'F' else 'treble sounding an octave lower' if up else 'treble',
                                  key_fifths=b.get('key', st.get('key')) or 0, time=f'{L.numerator}/{4 * L.denominator}',
                                  reading=text(b.get('events')), geom=(si, k, c)))
                if ref and sv['voices'][0] in pmap:
                    truth[iid] = notes(b.get('events') or []) == notes(ref[pmap[sv['voices'][0]]][bar0 + c]['events'])
        bar0 += s['ncol']
    rnd = random.Random(a.seed)
    agree = [i for i in items if i['status'] == 'agree']; rnd.shuffle(agree)
    items = [i for i in items if i['status'] != 'agree'] + agree[:a.sample_agree]
    d = os.path.join(a.out, f'review_{a.name}'); os.makedirs(os.path.join(d, 'images'), exist_ok=True)
    pages = {}
    for it in items:
        si, k, c = it.pop('geom')
        s = fused['systems'][si]; st = s['staves'][k]
        if s['page'] not in pages:
            pages[s['page']] = page(s['page'])
        g = pages[s['page']]
        xa, xb = s['extents'][c]; sp = st['spacing']
        crop = g[int(max(0, st['top'] - 4.5 * sp)):int(st['bottom'] + 4.5 * sp), int(max(0, xa - 1.2 * sp)):int(xb + 0.8 * sp)]
        kk = 1568 / max(crop.shape)
        if kk < 1:
            crop = cv2.resize(crop, None, fx=kk, fy=kk, interpolation=cv2.INTER_AREA)
        it['image'] = f'images/{it["id"]}.png'
        cv2.imwrite(os.path.join(d, it['image']), crop)
    json.dump(dict(items=items, source=a.name, kind='review'), open(os.path.join(d, 'items.json'), 'w'), ensure_ascii=False, indent=1)
    if ref:
        json.dump({i['id']: truth[i['id']] for i in items if i['id'] in truth}, open(os.path.join(d, 'truth.json'), 'w'))
    import collections
    print(d, len(items), dict(collections.Counter(i['status'] for i in items)),
          'kept reading right: %d of %d' % (sum(truth[i['id']] for i in items if i['id'] in truth), sum(i['id'] in truth for i in items)) if ref else '')


if __name__ == '__main__':
    main()
