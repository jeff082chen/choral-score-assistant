#!/usr/bin/env python3
"""One-line percussion staves (drum, shaker, hand claps): when each stroke falls.

usage: percussion.py JOB.json [--lang eng]
needs: work/fused.json, the Audiveris books work/omr/audiveris/p-NNN/*.omr (run with one-line staves switched on)
writes: work/percussion.json  {instruments: [{name, bars: {bar index: [[onset, length, place]]}, printed, continued}],
                               unsolved: [...]}

Neither engine gives the rhythm of such a staff reliably (Audiveris finds the line, the heads, the rests, flags and
dots, but misses beams, and there is no second reading), so the lengths are worked out here from what is sure:
- the bar is as long as the bar of the voice staves under it;
- a rest has its printed length; a note is at most as long as its head, flags and found beams allow, dotted if dotted;
- a stroke stands under or over the voice notes sounding with it: the voice notes both engines agree on give places
  for times, and each stroke's time is the one, among the fillings of the bar, nearest to its place.
A staff is named by the words printed at its start (Djembe, Hand claps); an unnamed one is the staff at the same
place, counted from the bottom, of the system before. "continue ... until m. 113, beat 1" printed over a staff
repeats the bar it stands over up to that bar; bars printed later stand as printed.
"""
import argparse, collections, io, json, os, re, subprocess, sys, zipfile
import xml.etree.ElementTree as ET
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'skill', 'scripts')]
REST = {'WHOLE_REST': None, 'HALF_REST': F(2), 'QUARTER_REST': F(1), 'EIGHTH_REST': F(1, 2), 'ONE_16TH_REST': F(1, 4), 'ONE_32ND_REST': F(1, 8)}
PLAIN = 0.05            # what a change of note length, or a note under a sixteenth, costs against nearness (in quarters)
DIRECTIONS = {'ad', 'lib', 'lib.', 'simile', 'sim.', 'cont.', 'continue', 'pattern', 'opt.', 'optional'}


def marks(omr):
    """{y of the line: [notes and rests with their places]} for the one-line staves of one page"""
    z = zipfile.ZipFile(omr)
    name = next((n for n in z.namelist() if re.fullmatch(r'sheet#\d+/sheet#\d+\.xml', n)), None)
    if not name:
        return []
    r = ET.parse(io.BytesIO(z.read(name))).getroot()
    rel = collections.defaultdict(list)
    for x in r.iter('relation'):
        kind = x[0].tag if len(x) else '?'
        rel[x.get('source')].append((kind, x.get('target'))); rel[x.get('target')].append((kind, x.get('source')))

    def box(e):
        b = e.find('bounds')
        return [int(b.get(k)) for k in 'xywh'] if b is not None else None
    out = []
    for st in r.iter('one-line-staff'):
        sid = st.get('id'); items = []
        pts = [(float(p.get('x')), float(p.get('y'))) for p in st.iter('point')]
        for h in r.iter('head'):
            if h.get('staff') == sid and box(h):
                x, y, w, hh = box(h); stems = [t for k, t in rel[h.get('id')] if k == 'head-stem']
                n = sum(1 for s in stems for k, t in rel[s] if k in ('beam-stem', 'flag-stem'))
                shape = h.get('shape') or ''
                top = F(4) if 'WHOLE' in shape else F(2) if 'VOID' in shape else F(1) / 2 ** n
                items.append(dict(x=x + w / 2, y=y + hh / 2, rest=False, top=top, place=-int(round(float(h.get('pitch') or 0))),
                                  dot=any(k == 'augmentation' for k, t in rel[h.get('id')])))
        for e in r.iter('rest'):
            if e.get('staff') == sid and e.get('shape') in REST and box(e):
                x, y, w, hh = box(e)
                items.append(dict(x=x + w / 2, y=y + hh / 2, rest=True, dur=REST[e.get('shape')]))
        ys = [p[1] for p in pts] or [i['y'] for i in items]
        if ys:
            out.append(dict(y=sorted(ys)[len(ys) // 2], left=float(st.get('left') or 0), items=sorted(items, key=lambda i: i['x'])))
    return sorted(out, key=lambda s: s['y'])


def anchors(system, col):
    """(place, time) of the voice notes of one bar that both engines agree on, in order, then the bar's end; its length"""
    xa, xb = system['extents'][col]; got = collections.defaultdict(list); L = F(system['lengths'][col])
    for st in system['staves']:
        b = st['bars'][col]
        final = {(e['onset'], e['dur'], str(e['pitches'])) for e in b.get('events') or []}
        for e in b.get('h') or []:
            if e.get('pos') and not e['rest'] and (e['onset'], e['dur'], str(e['pitches'])) in final and F(e['onset']) < L:
                got[F(e['onset'])].append(e['pos'][0])
    A = []
    for t, v in sorted(got.items()):
        x = sorted(v)[len(v) // 2]
        if not A or x > A[-1][0] + 5:
            A.append((x, t))
    return A + [(xb, L)], L


def estimate(x, A):
    lo = max([a for a in A if a[0] <= x + 4] or [A[0]]); hi = min([a for a in A if a[0] > x + 4] or [A[-1]])
    return float(lo[1]) + (x - lo[0]) / (hi[0] - lo[0]) * float(hi[1] - lo[1]) if hi[0] > lo[0] else float(lo[1])


def solve(items, A, L):
    """[(onset, length, is a rest)] filling the bar, or None if the marks found cannot fill it. The whole bar may
    stand a little to one side of the voices: the best common shift is taken."""
    if all(it['rest'] for it in items):
        return []
    est = [None if it['rest'] else estimate(it['x'], A) for it in items]
    found = None
    for shift in (0, -0.04, 0.04, -0.08, 0.08, -0.12, 0.12, -0.16, 0.16):
        best = {(F(0), None): (0.0, [])}
        for it, e in zip(items, est):
            if it['rest']:
                cand = [it['dur'] if it['dur'] is not None else L]
            else:
                cand = [d * (F(3, 2) if it['dot'] else 1) for d in (F(4), F(2), F(1), F(1, 2), F(1, 4), F(1, 8)) if d <= it['top']]
            nxt = {}
            for (t, _), (cost, seq) in best.items():
                c = cost + (0 if it['rest'] else abs(float(t) - e + shift))
                for d in cand:
                    cc = c + (0 if it['rest'] else PLAIN * ((d < F(1, 4)) + bool(seq and not seq[-1][2] and seq[-1][1] != d)))
                    if t + d <= L and ((t + d, d) not in nxt or cc < nxt[t + d, d][0]):
                        nxt[t + d, d] = (cc, seq + [(t, d, it['rest'])])
            best = nxt
        for (t, _), (cost, seq) in best.items():
            if t == L and (found is None or cost + abs(shift) < found[0]):
                found = (cost + abs(shift), seq)
    return found and found[1]


def read_text(gray, x0, y0, x1, y1, lang, psm='6'):
    import cv2
    crop = gray[max(0, int(y0)):max(0, int(y1)), max(0, int(x0)):max(0, int(x1))]
    if crop.size == 0 or (crop < 140).mean() < 0.002:
        return ''
    k = 2.0 if crop.shape[0] < 400 else 1.0
    crop = cv2.copyMakeBorder(cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC), 10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255)
    r = subprocess.run(['tesseract', 'stdin', 'stdout', '-l', lang, '--psm', psm], input=cv2.imencode('.png', crop)[1].tobytes(), capture_output=True)
    return r.stdout.decode('utf-8', 'replace').strip()


def staff_name(text):
    """'ry Djembe | =.' -> 'Djembe'; 'Hand claps - (all voices)' -> 'Hand claps'; '' if no name is read"""
    m = re.search(r"(?<![A-Za-z])([A-Z][a-z]{2,})((?: [a-z]{3,}){0,2})", text)
    if not m:
        return ''
    more = []
    for w in m.group(2).split():
        if w in DIRECTIONS:
            break
        more.append(w)
    return ' '.join([m.group(1)] + more)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--lang', default='eng')
    a = ap.parse_args()
    import cv2, glob
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    fused = json.load(open(os.path.join(work, 'fused.json')))
    by_page = {}; first_bar = 0; rows = []; unsolved = []; numbers = []
    prev_page, prev_bottom, last = None, 0, []
    for si, s in enumerate(fused['systems']):
        p = s['page']
        if p not in by_page:
            books = glob.glob(os.path.join(work, 'omr', 'audiveris', f'p-{p:03d}', '*.omr'))
            rect = os.path.join(work, 'rect', f'p-{p:03d}.png')
            by_page[p] = (marks(books[0]) if books else [],
                          cv2.imread(rect if os.path.exists(rect) else os.path.join(work, 'pages', f'p-{p:03d}.png'), 0))
        lines, gray = by_page[p]
        if p != prev_page:
            prev_page, prev_bottom = p, 0
        top = s['staves'][0]['top']; sp = s['staves'][0]['spacing']
        mine = [l for l in lines if prev_bottom < l['y'] < top]
        named = []
        for k, l in enumerate(mine):
            above = mine[k - 1]['y'] if k else prev_bottom
            y0 = max(above + 1.2 * sp, l['y'] - 9 * sp)
            # the words at the start of the staff (its name; over the top staff also the number of the bar), and the
            # words over each bar (read bar by bar: beams and stems between them spoil a reading of the whole width)
            start = read_text(gray, l['left'] - 1 * sp, y0, l['left'] + 34 * sp, l['y'] - 1.0 * sp, a.lang) if gray is not None else ''
            side = read_text(gray, l['left'] - 9 * sp, l['y'] - 1.5 * sp, l['left'] - 0.6 * sp, l['y'] + 1.5 * sp, a.lang, '7') if gray is not None else ''
            over = [read_text(gray, max(xa, l['left'] + 34 * sp) if c == 0 else xa, y0, xb, l['y'] - 1.0 * sp, a.lang) if gray is not None else ''
                    for c, (xa, xb) in enumerate(s['extents'])]
            m = re.match(r'\s*(\d{1,3})\b', start)
            if k == 0 and m:
                numbers.append(int(m.group(1)) - first_bar)
            named.append((staff_name(side) or staff_name(start), over))
        for k, (l, (name, text)) in enumerate(zip(mine, named)):
            from_bottom = len(mine) - 1 - k
            name = name or next((n for fb, n in last if fb == from_bottom), '') or f'Percussion {from_bottom + 1}'
            until = [(c, int(m.group(2)), int(m.group(3) or 0), m.group(0)) for c, t in enumerate(text)
                     for m in re.finditer(r'((?:continue|repeat|same)[^|]{0,40}?)?until\s+(?:m+|bar|measure)\.?\s*(\d+)(?:\s*,?\s*beat\s*(\d+))?', ' '.join(t.split()), re.I)]
            for col, (xa, xb) in enumerate(s['extents']):
                its = [i for i in l['items'] if xa <= i['x'] < xb]
                if not its:
                    continue
                A, L = anchors(s, col)
                r = solve(its, A, L)
                if r is None:
                    unsolved.append(dict(page=p, system=si, staff=name, bar=first_bar + col,
                                         note=f'{sum(not i["rest"] for i in its)} notes and {sum(i["rest"] for i in its)} rests found do not fill a bar of {L} quarters'))
                    continue
                places = [i['place'] for i in its if not i['rest']]
                rows.append(dict(name=name, bar=first_bar + col, page=p,
                                 strokes=[[str(t), str(d), pl] for (t, d, _), pl in zip([x for x in r if not x[2]], places)]))
            for c, n, beat, said in until:
                rows.append(dict(name=name, until=(n, beat), after=first_bar + c, page=p, system=si, text=said))
            named[k] = (name, text)
        if mine:
            last = [(len(mine) - 1 - k, n) for k, (n, _) in enumerate(named)]
        prev_bottom = s['staves'][-1]['bottom']; first_bar += s['ncol']
    total = first_bar
    off = sorted(numbers)[len(numbers) // 2] if numbers else 1          # printed number of bar index 0
    inst = collections.OrderedDict()
    for r in rows:
        i = inst.setdefault(r['name'], dict(name=r['name'], bars={}, printed=[], continued=[]))
        if 'bar' in r:
            i['bars'][r['bar']] = r['strokes']; i['printed'].append(r['bar'])
    for r in rows:
        if 'until' in r:
            i = inst[r['name']]; src = max([b for b in i['printed'] if b <= r['after']], default=None)
            if src is None:
                continue
            n, beat = r['until']; stop = min(total, n - off)             # bar index of the bar named
            for b in range(r['after'] + 1, stop):
                i['bars'].setdefault(b, i['bars'][src])
            if beat and stop < total:
                i['bars'].setdefault(stop, [x for x in i['bars'][src] if F(x[0]) < beat])
            i['continued'].append(dict(from_bar=src, to_bar=stop, printed_number=n, beat=beat, page=r['page'], system=r['system'], text=r['text']))
    out = dict(instruments=[dict(i, bars={str(k): v for k, v in sorted(i['bars'].items())}) for i in inst.values()],
               unsolved=unsolved, first_bar_number=off)
    json.dump(out, open(os.path.join(work, 'percussion.json'), 'w'), ensure_ascii=False, indent=1)
    print(json.dumps(dict(staves={i['name']: dict(printed=len(i['printed']), bars=len(i['bars']), continued=[(c['from_bar'], c['to_bar']) for c in i['continued']])
                                  for i in inst.values()}, unsolved=len(unsolved), first_bar_number=off), ensure_ascii=False))


if __name__ == '__main__':
    main()
