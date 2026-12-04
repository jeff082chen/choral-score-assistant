"""MuseScore 4 ground truth for dense-chord accidentals (3.0 rc3, P1-01). Our own measuring tool: it does not
contain or copy MuseScore code; MuseScore is only RUN to engrave random test chords, and its SVG tells where
every sign really is. See references/musescore-research.md (ACC-5) for the findings.

usage:
  python3 tests/musescore_accidental_gt.py OUT_DIR [--files 5] [--per 80] [--seed 0] [--mscore PATH]
      -> OUT_DIR/gt_result.json and a printed summary

What is measured (the skill's functions are the subjects, the engraving is the truth):
  columns      music.acc_columns (stacking order model) vs the printed columns, exact per chord + pairwise order
  attribution  music.attribute_accidentals from each sign's outline (+-0.1 / 0.2 sp noise) vs the note it belongs to
  order check  music.acc_order_consistent on CORRECT readings = its false-alarm rate (why it is not a gate)
  window       how far left of the leftmost head the leftmost sign reaches (pagechecks.ACC_WINDOW_SP must cover it)
  classifier   pagechecks._classify (3.0) and _classify_rc2 on the 300-dpi raster of the same pages, labels from SVG

Requires MuseScore 4 (`mscore`), numpy, scipy, opencv, Pillow. Nothing of a user's score is used.
"""
import argparse, collections, glob, json, os, random, re, shutil, statistics, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts')
sys.path[:0] = [SCRIPTS, os.path.join(SCRIPTS, 'checks')]

STEPS = 'CDEFGAB'
ACC = {1: 'sharp', -1: 'flat', 0: 'natural', 2: 'double-sharp', -2: 'flat-flat'}
ATTRS = ('<attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>4</beats>'
         '<beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>')


# ----------------------------------------------------------------------------- test material
def _note(step, octv, alt, chord):
    return ('<note>%s<pitch><step>%s</step>%s<octave>%d</octave></pitch><duration>4</duration><voice>1</voice>'
            '<type>whole</type><accidental>%s</accidental></note>' % (
                '<chord/>' if chord else '', step, ('<alter>%d</alter>' % alt) if alt else '', octv, ACC[alt]))


def _doc(measures):
    return ('<?xml version="1.0" encoding="UTF-8"?><score-partwise version="3.1"><part-list><score-part id="P1">'
            '<part-name>T</part-name></score-part></part-list><part id="P1">%s</part></score-partwise>' % ''.join(measures))


def random_chords(n_chords, seed, path, kinds=(1, -1, 0), maxn=6):
    """one whole-note chord per bar, 2..maxn notes E4..A5 (some ledger), every note with an explicit sign"""
    rnd = random.Random(seed)
    meas = []
    for i in range(n_chords):
        idx = sorted(rnd.sample(range(27, 43), rnd.randint(2, maxn)))
        notes = [(STEPS[d % 7], d // 7, rnd.choice(kinds)) for d in idx]
        brk = '<print new-system="yes"/>' if i and i % 4 == 0 else ''
        meas.append('<measure number="%d">%s%s%s</measure>' % (
            i + 1, brk, ATTRS if i == 0 else '', ''.join(_note(s, o, a, k) for k, (s, o, a) in enumerate(notes))))
    open(path, 'w').write(_doc(meas))


def single_signs(path):
    """calibration: each sign type alone on G4, B4, D5"""
    meas = []
    for i, alt in enumerate([1, -1, 0, 2, -2] * 3):
        step, octv = ['G', 'B', 'D'][i // 5], [4, 4, 5][i // 5]
        meas.append('<measure number="%d">%s%s</measure>' % (i + 1, ATTRS if i == 0 else '', _note(step, octv, alt, False)))
    open(path, 'w').write(_doc(meas))


# ----------------------------------------------------------------------------- SVG reading
NUM = re.compile(r'-?\d+(?:\.\d+)?(?:e-?\d+)?')


def elems(svg_path):
    """MuseScore 4 SVG: every path/polyline with its class, absolute bbox and a translation-free outline
    signature (the first coordinates relative to the start point) - the signature tells the glyph"""
    svg = open(svg_path).read()
    out = []
    for m in re.finditer(r'<(path|polyline)\b([^>]*)/?>', svg):
        a = m.group(2)
        c = re.search(r'class="(\w+)"', a)
        d = re.search(r'\b(?:d|points)="([^"]*)"', a)
        if not c or not d:
            continue
        n = [float(v) for v in NUM.findall(d.group(1))]
        xs, ys = n[0::2], n[1::2]
        out.append(dict(cls=c.group(1), x0=min(xs), x1=max(xs), y0=min(ys), y1=max(ys),
                        sig=tuple(round(v - n[i % 2], 0) for i, v in enumerate(n[:12]))))
    return out


def spatium(el):
    ys = sorted({round(e['y0'], 1) for e in el if e['cls'] == 'StaffLines'})
    return min(g for g in (b - a for a, b in zip(ys, ys[1:])) if g > 1)


def engrave(mscore, src, out_base, png=False):
    subprocess.run([mscore, '-o', out_base + '.svg', src], capture_output=True, timeout=900)
    if png:
        subprocess.run([mscore, '-r', '300', '-o', out_base + '.png', src], capture_output=True, timeout=900)
    return sorted(glob.glob(out_base + '-*.svg'))


def calibrate(mscore, d):
    src = os.path.join(d, 'single.musicxml')
    single_signs(src)
    el = elems(engrave(mscore, src, os.path.join(d, 'single'))[0])
    sp = spatium(el)
    lines = sorted({round(e['y0'], 1) for e in el if e['cls'] == 'StaffLines'})
    centres = [(lines[i] + lines[i + 4]) / 2 for i in range(0, len(lines) - 4, 5)]
    key = lambda e: (min(range(len(centres)), key=lambda i: abs(centres[i] - (e['y0'] + e['y1']) / 2)), e['x0'])
    accs = sorted((e for e in el if e['cls'] == 'Accidental'), key=key)
    notes = sorted((e for e in el if e['cls'] == 'Note'), key=key)
    if len(accs) != 15 or len(notes) != 15:
        raise SystemExit(f'calibration page: {len(accs)} signs / {len(notes)} notes, expected 15 each')
    cal = {}
    for k, (a, n) in enumerate(zip(accs, notes)):
        typ = ACC[[1, -1, 0, 2, -2][k % 5]]
        ncy = (n['y0'] + n['y1']) / 2
        c = cal.setdefault(typ, dict(sig=list(a['sig']), top=[], bot=[], w=[]))
        if tuple(c['sig']) != a['sig']:
            raise SystemExit(f'calibration: {typ} drawn with two outlines')
        c['top'].append((a['y0'] - ncy) / sp); c['bot'].append((a['y1'] - ncy) / sp); c['w'].append((a['x1'] - a['x0']) / sp)
    for v in cal.values():
        for k in ('top', 'bot', 'w'):
            v[k] = round(statistics.mean(v[k]), 3)
    return dict(sp=sp, types=cal)


# ----------------------------------------------------------------------------- measurements
def chord_rows(pages, cal):
    sig = {}
    for t in ('flat-flat', 'double-sharp', 'natural', 'sharp', 'flat'):     # flat last: wins a shared signature
        sig[tuple(cal['types'][t]['sig'])] = 'double-flat' if t == 'flat-flat' else t
    rows = []
    for pg in pages:
        el = elems(pg)
        sp = spatium(el)
        lines = sorted({round(e['y0'], 1) for e in el if e['cls'] == 'StaffLines'})
        staves = [lines[i:i + 5] for i in range(0, len(lines), 5)]
        notes = [e for e in el if e['cls'] == 'Note']
        for n in notes:
            cy = (n['y0'] + n['y1']) / 2
            st = min(staves, key=lambda s: abs((s[0] + s[-1]) / 2 - cy))
            n['pos'] = round((st[-1] - cy) / (sp / 2)); n['staff'] = st[0]
        # by staff, then left to right (a y-band key split chords that straddle a band edge, and their signs
        # were counted twice with a false depth - rc3 first run)
        notes.sort(key=lambda e: (e['staff'], e['x0']))
        accs = [e for e in el if e['cls'] == 'Accidental']
        chords = []
        for n in notes:
            if chords and chords[-1][0]['staff'] == n['staff'] and abs(chords[-1][0]['x0'] - n['x0']) < 2.5 * sp:
                chords[-1].append(n)
            else:
                chords.append([n])
        for ch in chords:
            xl = min(n['x0'] for n in ch)
            st = next(s for s in staves if s[0] == ch[0]['staff'])
            signs = []
            for a in accs:
                if not (xl - 8 * sp < a['x1'] <= xl + 0.2 * sp and st[0] - 4 * sp < a['y0'] < st[-1] + 4 * sp):
                    continue
                typ = sig.get(a['sig'])
                if typ is None:
                    continue
                c = cal['types']['flat-flat' if typ == 'double-flat' else typ]
                off = (c['top'] + c['bot']) / 2 * sp
                acy = (a['y0'] + a['y1']) / 2
                tn = min(ch, key=lambda n: abs(acy - off - (n['y0'] + n['y1']) / 2))
                if abs(acy - off - (tn['y0'] + tn['y1']) / 2) > 0.1 * sp:
                    continue
                signs.append(dict(type=typ, true_pos=tn['pos'], x0=a['x0'], x1=a['x1'],
                                  top=(st[-1] - a['y0']) / sp, bottom=(st[-1] - a['y1']) / sp))
            if len(signs) >= 2:
                rows.append(dict(sp=sp, xl=xl, notes=sorted({n['pos'] for n in ch}), signs=signs))
    return rows


def measure_layout(rows, seed=7):
    import music as M
    exact = pairs_ok = pairs = 0
    by_n = collections.defaultdict(lambda: [0, 0])
    depth = []
    for r in rows:
        sp = r['sp']
        pred = M.acc_columns([dict(pos=s['true_pos'], type=s['type']) for s in r['signs']])
        edges = sorted((s['x1'] for s in r['signs']), reverse=True)
        cols, cur = {}, 0
        for k, e in enumerate(edges):
            if k and edges[k - 1] - e > 0.3 * sp:
                cur += 1
            cols.setdefault(e, cur)
        obs = [cols[s['x1']] for s in r['signs']]
        exact += obs == pred
        by_n[len(r['signs'])][0] += obs == pred; by_n[len(r['signs'])][1] += 1
        for i in range(len(pred)):
            for j in range(len(pred)):
                if pred[i] < pred[j]:
                    pairs += 1
                    pairs_ok += r['signs'][i]['x1'] > r['signs'][j]['x1'] + 0.05 * sp
        depth.append((r['xl'] - min(s['x0'] for s in r['signs'])) / sp)
    rnd = random.Random(seed)
    attribution = {}
    for noise in (0.0, 0.1, 0.2):
        ok = tot = 0
        for r in rows:
            sg = [dict(type=s['type'], top=s['top'] + rnd.uniform(-noise, noise),
                       bottom=s['bottom'] + rnd.uniform(-noise, noise)) for s in r['signs']]
            for s, k in zip(r['signs'], M.attribute_accidentals(sg, r['notes'])):
                tot += 1; ok += k is not None and r['notes'][k] == s['true_pos']
        attribution[str(noise)] = [ok, tot]
    fa = sum(not M.acc_order_consistent([(s['true_pos'], s['type']) for s in r['signs']],
                                        [s['x1'] for s in r['signs']], r['sp']) for r in rows)
    return dict(chords=len(rows), signs=sum(len(r['signs']) for r in rows), columns_exact=[exact, len(rows)],
                columns_by_n={k: v for k, v in sorted(by_n.items())}, pairwise_order=[pairs_ok, pairs],
                attribution=attribution, order_check_false_alarms=[fa, len(rows)],
                window_depth_sp=dict(median=round(statistics.median(depth), 2) if depth else None,
                                     max=round(max(depth), 2) if depth else None))


def measure_classifier(pages, cal):
    """crop every sharp / natural / flat of the 300-dpi PNG, take lines out as accrules does, classify"""
    import numpy as np, cv2
    from PIL import Image
    import pagechecks as PC
    sig = {}
    for t in ('flat-flat', 'double-sharp', 'natural', 'sharp', 'flat'):
        sig[tuple(cal['types'][t]['sig'])] = t
    res = collections.Counter()
    for svgp in pages:
        pngp = svgp[:-4] + '.png'
        if not os.path.exists(pngp):
            continue
        el = elems(svgp)
        im = np.array(Image.open(pngp).convert('L'))
        svg_w = float(re.search(r'width="([\d.]+)', open(svgp).read()).group(1))
        vb = re.search(r'viewBox="[\d.\s-]+?([\d.]+)\s+([\d.]+)"', open(svgp).read())
        k = im.shape[1] / (float(vb.group(1)) if vb else svg_w)
        b = im < 128
        sp = spatium(el) * k
        lines = sorted({round(e['y0'], 1) for e in el if e['cls'] == 'StaffLines'})
        for a in el:
            t = sig.get(a['sig']) if a['cls'] == 'Accidental' else None
            if t not in ('sharp', 'natural', 'flat'):
                continue
            x0, x1 = int(a['x0'] * k) - 1, int(np.ceil(a['x1'] * k)) + 1
            y0, y1 = int(a['y0'] * k) - 1, int(np.ceil(a['y1'] * k)) + 1
            A = b[y0:y1, x0:x1]
            if not A.size:
                continue
            up = A.astype(int).copy(); dn = up.copy()
            for r in range(1, A.shape[0]):
                up[r] = A[r] * (up[r - 1] + 1)
            for r in range(A.shape[0] - 2, -1, -1):
                dn[r] = A[r] * (dn[r + 1] + 1)
            run = up + dn - 1
            near = np.zeros(A.shape[0], bool)
            for ly in lines:
                for kk in range(-5, 6):
                    r0 = int(round(ly * k + kk * sp - y0))
                    if 0 <= r0 < A.shape[0]:
                        near[max(0, r0 - 3):r0 + 4] = True
            g = A & ~((run <= max(4, int(0.22 * sp))) & near[:, None])
            nc, lab, stt, _ = cv2.connectedComponentsWithStats(cv2.dilate(g.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=2))   # as accrules
            if nc < 2:
                continue
            g = g & (lab == 1 + int(np.argmax(stt[1:, cv2.CC_STAT_AREA])))
            rows_, cols_ = np.where(g.any(1))[0], np.where(g.any(0))[0]
            if not len(rows_):
                continue
            g = g[rows_[0]:rows_[-1] + 1, cols_[0]:cols_[-1] + 1]
            res[(t, 'rc3', PC._classify(g, sp))] += 1
            if hasattr(PC, '_classify_rc2'):
                res[(t, 'rc2', PC._classify_rc2(g, sp))] += 1
    out = {}
    for t in ('sharp', 'natural', 'flat'):
        for v in ('rc3', 'rc2'):
            got = {c: x for (a, b_, c), x in res.items() if a == t and b_ == v}
            if got:
                out[f'{t}/{v}'] = dict(correct=got.get(t, 0), total=sum(got.values()), readings=got)
    return out


def run(out_dir, files=5, per=80, seed=0, mscore=None, kinds=(1, -1, 0)):
    mscore = mscore or os.environ.get('MSCORE') or shutil.which('mscore') or '/usr/local/bin/mscore'
    os.makedirs(out_dir, exist_ok=True)
    cal = calibrate(mscore, out_dir)
    pages = []
    for f in range(files):
        src = os.path.join(out_dir, f'r{f}.musicxml')
        random_chords(per, seed + f, src, kinds=kinds)
        pages += engrave(mscore, src, os.path.join(out_dir, f'r{f}'), png=True)
    ver = (subprocess.run([mscore, '--version'], capture_output=True, text=True).stdout.strip().splitlines() or [''])[-1]
    res = dict(mscore=ver, files=files, per=per, seed=seed, calibration=cal,
               layout=measure_layout(chord_rows(pages, cal)), classifier=measure_classifier(pages, cal))
    json.dump(res, open(os.path.join(out_dir, 'gt_result.json'), 'w'), indent=1)
    return res


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('out'); ap.add_argument('--files', type=int, default=5); ap.add_argument('--per', type=int, default=80)
    ap.add_argument('--seed', type=int, default=0); ap.add_argument('--mscore', default=None)
    a = ap.parse_args()
    r = run(a.out, a.files, a.per, a.seed, a.mscore)
    print(json.dumps({k: v for k, v in r.items() if k != 'calibration'}, indent=1))
