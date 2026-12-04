"""Engrave the rule fixtures with a real MuseScore Studio 4 and check the rules of references/musescore-research.md
against MuseScore's own layout (SVG export). Printed <accidental> elements are stripped first, so MuseScore decides
every sign itself instead of copying the fixture's.

    python3 tests/musescore_check.py --mscore /path/to/mscore4portable-or-AppRun [--keep DIR]

Headless Linux: run under xvfb-run (Qt's xcb plugin needs a display). Exit status 0 = every rule confirmed.
Also used by tests/test_v30_musescore_real.py when the environment variable MSCORE is set."""
import argparse, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, '..', 'assets', 'fixtures', 'musescore')
NUM = re.compile(r'-?\d+(?:\.\d+)?(?:e-?\d+)?')


def boxes(svg):
    """Bounding boxes of the classed glyphs of a MuseScore SVG page (control points included, so slightly loose)."""
    out = []
    for m in re.finditer(r'<(path|polyline)\b([^>]*)/?>', svg):
        a = m.group(2)
        c = re.search(r'class="(\w+)"', a)
        d = re.search(r'\b(?:d|points)="([^"]*)"', a)
        if not c or not d:
            continue
        t = re.search(r'transform="matrix\(([^)]*)\)"', a)
        k = [float(v) for v in t.group(1).split(',')] if t else [1, 0, 0, 1, 0, 0]
        n = [float(v) for v in NUM.findall(d.group(1))]
        pts = [(k[0] * x + k[2] * y + k[4], k[1] * x + k[3] * y + k[5]) for x, y in zip(n[0::2], n[1::2])]
        if pts:
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            out.append(dict(cls=c.group(1), x0=min(xs), x1=max(xs), y0=min(ys), y1=max(ys), scale=k[0],
                            pts=pts))
    return out


def spatium(bx):
    ys = sorted({round(b['y0'], 1) for b in bx if b['cls'] == 'StaffLines'})
    return (ys[-1] - ys[0]) / (len(ys) - 1)


def engrave(mscore, src, work):
    name = os.path.splitext(os.path.basename(src))[0]
    text = re.sub(r'<accidental[^>]*>[^<]*</accidental>', '', open(src, encoding='utf-8').read())
    xml = os.path.join(work, name + '.musicxml')
    open(xml, 'w', encoding='utf-8').write(text)
    svg = os.path.join(work, name + '.svg')
    r = subprocess.run([mscore, '-o', svg, xml], capture_output=True, text=True, timeout=300)
    page = os.path.join(work, name + '-1.svg')
    if not os.path.exists(page):
        raise RuntimeError('%s: MuseScore wrote no SVG (rc %s)\n%s' % (name, r.returncode, r.stderr[-800:]))
    return boxes(open(page, encoding='utf-8').read())


def cls(bx, c):
    return sorted((b for b in bx if b['cls'] == c), key=lambda b: (b['x0'], b['y0']))


def columns(notes, tol):
    cols = []
    for n in notes:
        if cols and abs(n['x0'] - cols[-1][0]['x0']) < tol:
            cols[-1].append(n)
        else:
            cols.append([n])
    return cols


def acc_before(accs, col, sp):
    """Accidentals whose right edge lies within 1.5 sp left of a note column."""
    x = min(n['x0'] for n in col)
    return [a for a in accs if x - 1.5 * sp <= a['x1'] <= x + 0.2 * sp]


def check_acc2(bx):
    sp, notes, accs = spatium(bx), cls(bx, 'Note'), cls(bx, 'Accidental')
    big = max(n['scale'] for n in notes)
    grace = [n for n in notes if n['scale'] < 0.85 * big]           # grace heads are drawn at a reduced scale
    main = [n for n in notes if n['scale'] >= 0.85 * big]
    if len(grace) != 1 or len(main) != 3:
        return False, 'expected 1 grace and 3 main heads, found %d and %d' % (len(grace), len(main))
    ok = (len(grace) == 1 and len(main) == 3 and len(acc_before(accs, grace, sp)) == 1
          and not acc_before(accs, [main[0]], sp) and len(acc_before(accs, [main[2]], sp)) == 1)
    return ok, 'grace F#4 sign: %d, main F#4 sign: %d, last F natural sign: %d' % (
        len(acc_before(accs, grace, sp)), len(acc_before(accs, [main[0]], sp)), len(acc_before(accs, [main[2]], sp)))


def check_acc3(bx):
    sp, notes, accs = spatium(bx), cls(bx, 'Note'), cls(bx, 'Accidental')
    cols = columns(notes, 0.3 * sp)
    first = cols[0]
    same = len(first) == 2 and abs(first[0]['y0'] - first[1]['y0']) < 0.1 * sp
    ok = same and len(accs) == 1 and len(acc_before(accs, first, sp)) == 1
    return ok, 'beat-1 unison heads in one column: %s; accidentals in the bar: %d' % (same, len(accs))


def mirrored(col_notes, stem_x, up):
    """Return the heads bottom-to-top with True where the head sits on the 'wrong' side of the stem."""
    heads = sorted(col_notes, key=lambda n: -n['y0'])
    out = []
    for n in heads:
        cx = (n['x0'] + n['x1']) / 2
        out.append(cx > stem_x if up else cx < stem_x)
    return out


def check_chd1(bx):
    sp, notes, stems = spatium(bx), cls(bx, 'Note'), cls(bx, 'Stem')
    want = [([False, True], True), ([True, False], False), ([False, True, False], True),
            ([False, True, False, True], True)]
    got, used = [], set()
    for s in stems:
        x = s['x0']
        heads = [n for n in notes if id(n) not in used and n['x0'] - 0.3 * sp <= x <= n['x1'] + 0.3 * sp]
        for n in heads:
            used.add(id(n))
        top = min(p[1] for p in s['pts'])
        up = top < min(n['y0'] for n in heads)
        got.append((mirrored(heads, x, up), up))
    return got == want, 'chords (mirrored bottom-to-top, stem up): %s' % got


def check_lyr1(bx):
    sp, notes, ly = spatium(bx), cls(bx, 'Note'), cls(bx, 'Lyrics')
    left = abs(ly[0]['x0'] - notes[0]['x0']) < 0.1 * sp
    c = lambda b: (b['x0'] + b['x1']) / 2
    centred = [abs(c(ly[i]) - c(notes[j])) < 0.15 * sp for i, j in ((1, 2), (2, 3))]
    head = (notes[0]['x1'] - notes[0]['x0']) / sp
    return left and all(centred), 'melisma syllable left edge = head left edge: %s; others centred: %s; ' \
        'notehead width %.2f sp' % (left, centred, head)


CHECKS = [('ACC-2', 'acc2_grace', check_acc2), ('ACC-3', 'acc3_unison_voices', check_acc3),
          ('CHD-1', 'chd1_seconds', check_chd1), ('LYR-1', 'lyr1_melisma', check_lyr1)]


def run(mscore, keep=None):
    work = keep or tempfile.mkdtemp(prefix='mscheck-')
    os.makedirs(work, exist_ok=True)
    ver = subprocess.run([mscore, '--version'], capture_output=True, text=True, timeout=120)
    lines = ['MuseScore: ' + (ver.stdout.strip().splitlines() or ['?'])[-1]]
    ok_all = True
    try:
        for rule, name, fn in CHECKS:
            ok, why = fn(engrave(mscore, os.path.join(FIX, name + '.musicxml'), work))
            ok_all &= ok
            lines.append('%s %-6s %s: %s' % ('PASS' if ok else 'FAIL', rule, name, why))
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)
    return ok_all, lines


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--mscore', default=os.environ.get('MSCORE'), required=not os.environ.get('MSCORE'))
    ap.add_argument('--keep')
    a = ap.parse_args()
    ok, lines = run(a.mscore, a.keep)
    print('\n'.join(lines))
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
