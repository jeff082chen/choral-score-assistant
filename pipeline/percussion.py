#!/usr/bin/env python3
"""One-line percussion staves (drum, shaker, hand claps): when each stroke falls.

usage: percussion.py JOB.json [--lang eng]
needs: work/fused.json, the Audiveris books work/omr/audiveris-lines/p-NNN/*.omr (omr.py run --one-line: the pages with a
       one-line staff, read with such staves switched on)
writes: work/percussion.json  {instruments: [{name, bars: {bar index: [[onset, length, place]]}, printed, continued}],
                               unsolved: [...], empty_bars: [...], unsure_lines: [...],
                               lines_not_read: [{page, why}], only where there is such a page}

Neither engine gives the rhythm of such a staff reliably (Audiveris finds the line, the heads, the rests, flags and
dots, but misses beams, and there is no second reading), so the lengths are worked out here from what is sure:
- the bar is as long as the bar of the voice staves under it;
- a rest has its printed length; a note is at most as long as its head, flags and found beams allow, dotted if dotted;
- a stroke stands under or over the voice notes sounding with it: the voice notes both engines agree on give places
  for times, and each stroke's time is the one, among the fillings of the bar, nearest to its place.
A staff of two lines or more is not read: Audiveris gives its lines as one-line staves, each with some of the strokes.
It is said, once for the staff (unsure_lines).
A staff is named by the words printed at its start (Djembe, Hand claps); an unnamed one is the staff at the same
place, counted from the bottom, of the system before. "continue ... until m. 113, beat 1" printed over a staff
repeats the bar it stands over up to that bar; bars printed later stand as printed.
"""
import argparse, collections, io, json, os, re, sys, zipfile
import xml.etree.ElementTree as ET
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from jsonio import dump_atomic  # noqa: E402
import bars as BAR  # noqa: E402
import rules  # noqa: E402
import ocr  # noqa: E402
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
    ends = collections.defaultdict(dict)             # slur -> {LEFT: head, RIGHT: head}
    for x in r.iter('relation'):
        if len(x) and x[0].tag == 'slur-head':
            ends[x.get('source')][x[0].get('side')] = x.get('target')
    tied_to = {e['RIGHT']: e['LEFT'] for e in ends.values() if 'LEFT' in e and 'RIGHT' in e}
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
                items.append(dict(x=x + w / 2, y=y + hh / 2, rest=False, top=top, place=-int(round(float(h.get('pitch') or 0))), id=h.get('id'),
                                  dot=any(k == 'augmentation' for k, t in rel[h.get('id')])))
        for e in r.iter('rest'):
            if e.get('staff') == sid and e.get('shape') in REST and box(e):
                x, y, w, hh = box(e)
                items.append(dict(x=x + w / 2, y=y + hh / 2, rest=True, dur=REST[e.get('shape')]))
        items.sort(key=lambda i: i['x'])
        notes = [i for i in items if not i['rest']]
        for a_, b_ in zip(notes, notes[1:]):         # a slur from one stroke to the next is a tie: no new stroke
            b_['tied'] = tied_to.get(b_['id']) == a_['id']
        ys = [p[1] for p in pts] or [i['y'] for i in items]
        if ys:
            # its bar lines inside the line, as Audiveris read them (not those at its two ends: as image_barlines gives
            # them to join-groups)
            bars = sorted(b[0] + b[2] / 2 for e in r.iter('barline') if e.get('staff') == sid and e.get('staff-end') not in ('LEFT', 'RIGHT')
                          for b in [box(e)] if b)
            out.append(dict(y=sorted(ys)[len(ys) // 2], left=float(st.get('left') or 0), items=sorted(items, key=lambda i: i['x']),
                            bars=bars))
    one = {st.get('id') for st in r.iter('one-line-staff')}
    heads = [(b[0] + b[2] / 2, b[1] + b[3] / 2) for h in r.iter('head') if h.get('staff') not in one for b in [box(h)] if b]
    return sorted(out, key=lambda s: s['y']), heads


def same_bar_lines(a, b, sp):
    """two rows of bar lines stand at the same places, as join-groups has it for two groups of staves: every bar line
    of the row with fewer within same_x spacings of one of the other, at least bar_lines of them, and the counts
    apart at most count_apart of the fewer (at least 1)"""
    b1, b2 = sorted((a, b), key=len)
    same = sum(any(abs(x - y) <= rules.value('join-groups', 'same_x') * sp for y in b2) for x in b1)
    return len(b1) >= rules.value('join-groups', 'bar_lines') and same == len(b1) \
        and len(b2) - len(b1) <= max(1, int(len(b1) * rules.value('join-groups', 'count_apart')))


def inside(y, image_staves):
    """a height is inside a five-line staff the image detector found: nearer its top or bottom line than `inside` spacings"""
    out = rules.value('percussion-system', 'inside')
    return any(st['lines'][0] - out * st['spacing'] < y < st['lines'][4] + out * st['spacing'] for st in image_staves)


def stroke_reach():
    """how far from its line a stroke may stand and still be the staff's own (in spacings)"""
    return rules.value('several-lines', 'apart')


def printed_staff(y, strips, d, sw, sp):
    """the lines printed with the one at height y: every line within stroke_reach() spacings of one of them, over or under it, that
    runs along beside it for as long as the staff detector asks of a staff (staves.link) -> [heights], itself included"""
    from staves import link
    found, todo = [y], [y]
    while todo:
        y0 = todo.pop()
        for side in (-1, 1):
            pairs = []
            for x, ys in strips:
                me = min((v for v in ys if abs(v - y0) <= 0.5 * sp), key=lambda v: abs(v - y0), default=None)
                near = [v for v in ys if me is not None and 0 < side * (v - me) <= stroke_reach() * sp]
                if near:
                    pairs.append((x, [min(near, key=lambda v: abs(v - me)), me]))
            chains = link(pairs, d, sw)
            if chains:
                new = float(sorted(o for _, (o, _) in max(chains, key=len))[len(max(chains, key=len)) // 2])
                if all(abs(new - v) > 0.5 * sp for v in found):
                    found.append(new); todo.append(new)
    return sorted(found)


def several_lines(lines, image_staves, img, sp=None):
    """the one-line staves of a page that are lines of a percussion staff of two lines or more (several-lines), put
    together by staff -> [dict(ys: the printed lines' heights, lines: [the lines (marks) on it])]. Those inside a
    five-line staff are left to place(); sp is the systems' spacing, else the page's own"""
    if not lines or img is None or not rules.on('several-lines'):
        return []
    from staves import thin_lines
    strips, d, sw = thin_lines(img); sp = sp or d
    out = []
    for l in lines:
        if inside(l['y'], image_staves):
            continue
        same = next((g for g in out if any(abs(l['y'] - y) <= 0.5 * sp for y in g['ys'])), None)
        if same:
            same['lines'].append(l); continue
        ys = printed_staff(l['y'], strips, d, sw, sp)
        if len(ys) > 1:
            out.append(dict(ys=ys, lines=[l]))
    return out


def place(lines, systems, image_staves, img):
    """the system each one-line staff of a page belongs to (percussion-system): the system above it or the one
    under it, by what the print shows of one system, as for staves of five lines (fuse: group_systems,
    join-groups):
    - a line down the left edge joins it to the nearest staff of that system (page_image.group_systems on the two);
    - its bar lines (Audiveris's, on the line) stand where the system's bar lines stand (page_image.image_barlines,
      same_bar_lines).
    Each that shows one side only names that side; where they name different sides, or neither names one, the staff
    is read with no system. A line lying between the top and bottom lines of a staff the image detector found is
    no staff of its own and is not read (also lying less than `inside` spacings over its top or under its bottom
    line). Nearness to a system is no evidence: it is not looked at.
    lines (marks), systems (the page's, fused), image_staves (staves.json of the page), img (the page, grey)
    -> ({index of the system among systems: [lines]}, {id of a line read with none: why}, [decisions])"""
    import cv2
    from page_image import group_systems, image_barlines
    given, why, made = collections.defaultdict(list), {}, []
    if not systems or img is None:
        return given, {id(l): 'not placed: the program found no system on the page, or had no image of it' for l in lines}, made
    _, binimg = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    def own(s):     # the staves of a system as the image detector found them
        return [st for st in image_staves if s['staves'][0]['top'] - st['spacing'] <= st['lines'][0] <= s['staves'][-1]['bottom']]
    bars = {}
    for l in lines:
        y = l['y']
        if inside(y, image_staves):
            why[id(l)] = 'not read: it lies inside a five-line staff the program found, so the program takes it for a line of that staff'
            continue
        up = max([k for k, s in enumerate(systems) if s['staves'][-1]['bottom'] < y], default=None)
        dn = min([k for k, s in enumerate(systems) if s['staves'][0]['top'] > y], default=None)
        sides = {}
        for side, k in (('above', up), ('under', dn)):
            if k is None or not rules.on('percussion-system'):
                continue
            sts = own(systems[k])
            if not sts:
                continue
            sp = sts[0]['spacing']
            me = dict(lines=[y] * 5, x0=l['left'], x1=sts[0]['x1'], spacing=sp)
            pair = [sts[-1], me] if side == 'above' else [me, sts[0]]
            joined = len(group_systems(img, pair)[0]) == 1
            if k not in bars:
                bars[k] = [a for a, _ in (image_barlines(binimg, sts) or [])[1:]]
            aligned = same_bar_lines(l.get('bars') or [], bars[k], sp)
            sides[side] = (joined, aligned)
        by_line = {s for s, (j, _) in sides.items() if j}
        by_bars = {s for s, (_, b) in sides.items() if b}
        named = [x for x in (by_line, by_bars) if len(x) == 1]
        if not named or len({next(iter(x)) for x in named}) > 1:
            why[id(l)] = ('not placed: the line the program found down the left edge joins it to one system, the bar lines read on it to another' if len(named) > 1 else
                          'not placed: the program found neither a line down the left edge nor bar lines at the same places that join it to '
                          'the system above or the one under it')
            continue
        side = next(iter(named[0])); k = up if side == 'above' else dn
        given[k].append(l)
        made.append(dict(rule='percussion-system', step='percussion', at=dict(page=systems[k]['page'], system=systems[k]['system']),
                         field='staves', before=None, after=dict(one_line_staff_y=round(y), side=side),
                         **{'from': (['image:systems'] if by_line == {side} else []) + (['image:barlines', 'audiveris'] if by_bars == {side} else [])}))
    return given, why, made


def system_near(y, systems):
    """the system a height on the page is said to be near: the one it lies in, from its top line to its bottom line,
    else the nearest above it, else None"""
    within = [s for s in systems if s['staves'][0]['top'] <= y <= s['staves'][-1]['bottom']]
    above = [s for s in systems if s['staves'][-1]['bottom'] < y]
    return within[0]['system'] if within else above[-1]['system'] if above else None


def unsure_lines(lines, systems, placed, why_not=None, several=()):
    """what is said about the one-line staves of a page that are not read as they stand (nothing here changes what is
    read): what the program found and did, never what the page has. lines, the one-line staves of the page (marks); systems, the page's systems (fused); placed, the ids of the
    lines given to a system; several, the staves of several lines (several_lines), whose lines are not among lines
    -> [dict(y, strokes, rests, near: the system it lies in, else the one above it on the page, or None, why: [...])]
    - not placed: a staff is given to the system under it; one under the last system of the page is given to none
    - inside a five-line staff: it lies between the top and bottom lines of a staff of a system (a line of that
      staff taken for a one-line staff)
    - next to another: within as far of another one-line staff as a stroke may stand from its own line (stroke_reach), so the two are one staff found twice"""
    count = lambda ls: dict(strokes=sum(not i['rest'] for l in ls for i in l['items']), rests=sum(i['rest'] for l in ls for i in l['items']))
    out = [dict(y=round(g['ys'][0]), printed_lines=len(g['ys']), **count(g['lines']), near=system_near(g['ys'][0], systems),
                why=[f'the program found {len(g["ys"])} lines close together, took them for one percussion staff and did not read it: '
                     'if they are a staff, nothing of it is in the output; if they are not, nothing is missing']) for g in several]
    for k, l in enumerate(lines):
        y = l['y']
        sp = systems[0]['staves'][0]['spacing'] if systems else 0
        why = []
        if id(l) not in placed:
            why.append((why_not or {}).get(id(l), 'not placed: the program found no system under it on the page, so no bar of it is read'))
        if any(st['top'] <= y <= st['bottom'] for s in systems for st in s['staves']):
            why.append('inside a five-line staff the program found: it may be a line of that staff, not a staff of its own')
        if any(abs(m['y'] - y) <= stroke_reach() * sp for j, m in enumerate(lines) if j != k):
            why.append('next to another line read as a one-line staff: it may be the same staff found twice')
        if why:
            out.append(dict(y=round(y), **count([l]), near=system_near(y, systems), why=why))
    return out


def anchors(system, col, heads):
    """(place, time) pairs of one bar, in order, then the bar's end; and its length. The places are Audiveris' note
    heads on the voice staves (homr's places are too rough); a staff's bar is used when it has as many columns of
    heads as its settled reading has different onsets, so that each column is one onset; bars the engines read
    alike come first, the others only where there are none."""
    xa, xb = system['extents'][col]; got = collections.defaultdict(list); L = F(system['lengths'][col])
    sure = [st for st in system['staves'] if st['bars'][col].get('status') == 'agree']    # read alike by both engines
    for st in sure or system['staves']:
        sp = st['spacing']
        onsets = sorted({F(e['onset']) for e in BAR.adopted(st['bars'][col]) or [] if not e['rest'] and F(e['onset']) < L})
        xs = sorted(x for x, y in heads if xa <= x < xb and st['top'] - 4 * sp < y < st['bottom'] + 4 * sp)
        cols = []
        for x in xs:
            if cols and x - cols[-1][-1] < 1.6 * sp:
                cols[-1].append(x)
            else:
                cols.append([x])
        if onsets and len(cols) == len(onsets):
            for t, c in zip(onsets, cols):
                got[t].append(min(c))               # in a chord with a second the left head is the one on the stem side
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
    got = ocr.tesseract(['stdin', 'stdout', '-l', lang, '--psm', psm], 'percussion.py (a staff name)', cv2.imencode('.png', crop)[1].tobytes())
    return '' if got is None else got.decode('utf-8', 'replace').strip()       # None: not read, no language pack


def staff_name(text):
    """the name printed at the start of a staff: 'Djembe ad lib (pattern 2)' -> 'Djembe', 'Hand Claps (second clap,
    ...)' -> 'Hand Claps', 'Hand claps - (all voices)' -> 'Hand claps'. A name is a short heading: a line of more
    than three words before any bracket is an instruction ('Keep clapping previous rhythm'), not a name."""
    for line in text.splitlines():
        head = re.split(r'\s[-–—]\s|\(|,|;', line.strip())[0].split()
        while head and not re.fullmatch(r"[A-Z][a-z]{2,}", head[0]) and (len(head[0]) <= 2 or head[0].isdigit()):
            head = head[1:]                      # the bar number, or a scrap of the bracket, read before the name
        if not head or not re.fullmatch(r"[A-Z][a-z]{2,}", head[0]) or len(head) > 3:
            continue
        keep = [head[0]]
        for w in head[1:]:
            if w.lower() in DIRECTIONS or not re.fullmatch(r"[A-Za-z][a-z]{2,}", w):
                break
            keep.append(w)
        if len(keep) == len(head) or head[len(keep)].lower() in DIRECTIONS:
            return ' '.join(keep)
    return ''


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--lang', default='eng')
    a = ap.parse_args()
    import cv2, glob
    from common import load_job, wpath
    from omr import LINES
    work = wpath(load_job(a.job))
    fused = BAR.rules(work)
    by_page = {}; first_bar = 0; rows = []; unsolved = []; numbers = []; unread = {}; placed = set(); empty = []
    why_not = {}; decided = []; given = {}; several = {}
    sp_path = os.path.join(work, 'staves.json')
    image_staves = json.load(open(sp_path)) if os.path.exists(sp_path) else {}
    tried_path = os.path.join(work, 'omr', LINES, 'status.json')
    tried = json.load(open(tried_path)) if os.path.exists(tried_path) else {}; not_read = []
    prev_page, prev_bottom, last = None, 0, []
    for si, s in enumerate(fused['systems']):
        p = s['page']
        if p not in by_page:
            books = glob.glob(os.path.join(work, 'omr', LINES, f'p-{p:03d}', '*.omr'))
            if not books and str(p) in tried:       # it has a one-line staff, and Audiveris gave nothing of it
                not_read.append(dict(page=p, why=tried[str(p)].get('why') or 'unknown'))
            rect = os.path.join(work, 'rect', f'p-{p:03d}.png')
            by_page[p] = (marks(books[0]) if books else ([], []),
                          cv2.imread(rect if os.path.exists(rect) else os.path.join(work, 'pages', f'p-{p:03d}.png'), 0))
            on_page = [x for x in fused['systems'] if x['page'] == p]
            (found, heads), img = by_page[p]; on_image = image_staves.get(str(p)) or []
            several[p] = several_lines(found, on_image, img, on_page[0]['staves'][0]['spacing'])
            of_several = {id(l) for g in several[p] for l in g['lines']}
            by_page[p] = (([l for l in found if id(l) not in of_several], heads), img)
            g, w, d = place(by_page[p][0][0], on_page, on_image, img)
            given.update({id(on_page[k]): v for k, v in g.items()}); why_not.update(w); decided += d
        (lines, heads), gray = by_page[p]
        if p != prev_page:
            prev_page, prev_bottom = p, 0
        top = s['staves'][0]['top']; sp = s['staves'][0]['spacing']; bottom = s['staves'][-1]['bottom']
        mine = sorted(given.get(id(s), []), key=lambda l: l['y'])
        placed |= {id(l) for l in mine}
        named = []
        for k, l in enumerate(mine):
            # what is over it: the staff before it, or the system before (a staff over the system), or the system
            above = mine[k - 1]['y'] if k and (mine[k - 1]['y'] > bottom or l['y'] < top) else bottom if l['y'] > bottom else prev_bottom
            y0 = max(above + 1.2 * sp, l['y'] - 9 * sp)
            # the words at the start of the staff (its name; over the top staff also the number of the bar), and the
            # words over each bar (read bar by bar: beams and stems between them spoil a reading of the whole width)
            start = read_text(gray, l['left'] - 1 * sp, y0, l['left'] + 34 * sp, l['y'] - 1.0 * sp, a.lang) if gray is not None else ''
            side = read_text(gray, l['left'] - 9 * sp, l['y'] - 1.5 * sp, l['left'] - 0.6 * sp, l['y'] + 1.5 * sp, a.lang, '7') if gray is not None else ''
            over = [read_text(gray, max(xa, l['left'] + 34 * sp) if c == 0 else xa, y0, xb, l['y'] - 1.0 * sp, a.lang) if gray is not None else ''
                    for c, (xa, xb) in enumerate(s['extents'])]
            m = re.match(r'\s*(\d{1,3})\b', start)
            if k == 0 and m and l['y'] < top:       # the number of the system's first bar stands over its top staff
                numbers.append(int(m.group(1)) - first_bar)
            named.append((staff_name(side) or staff_name(start), over))
        for k, (l, (name, text)) in enumerate(zip(mine, named)):
            from_bottom = len(mine) - 1 - k
            name = name or next((n for fb, n in last if fb == from_bottom), '') or f'Percussion {from_bottom + 1}'
            until = [(c, int(m.group(2)), int(m.group(3) or 0), m.group(0)) for c, t in enumerate(text)
                     for m in re.finditer(r'((?:continue|repeat|same)[^|]{0,40}?)?until\s+(?:m+|bar|measure)\.?\s*(\d+)(?:\s*,?\s*beat\s*(\d+))?', ' '.join(t.split()), re.I)]
            for col, (xa, xb) in enumerate(s['extents']):
                its = [i for i in l['items'] if xa <= i['x'] < xb]
                far = [i for i in its if abs(i['y'] - l['y']) > stroke_reach() * sp]
                if far and len(far) < len(its):      # a second voice written away from the line: not read
                    its = [i for i in its if i not in far]
                    unread.setdefault(name, set()).add(p)
                if not its:         # nothing read in the bar, not even a rest: said, not passed over
                    empty.append(dict(page=p, system=si, staff=name, bar=first_bar + col))
                    continue
                A, L = anchors(s, col, heads)
                r = solve(its, A, L)
                if r is None:
                    unsolved.append(dict(page=p, system=si, staff=name, bar=first_bar + col,
                                         note=f'{sum(not i["rest"] for i in its)} notes and {sum(i["rest"] for i in its)} rests found do not fill a bar of {L} quarters'))
                    continue
                struck = [i for i in its if not i['rest']]
                rows.append(dict(name=name, bar=first_bar + col, page=p, slot=from_bottom,
                                 strokes=[[str(t), str(d), i['place']] for (t, d, _), i in zip([x for x in r if not x[2]], struck) if not i.get('tied')]))
            for c, n, beat, said in until:
                rows.append(dict(name=name, until=(n, beat), after=first_bar + c, page=p, system=si, text=said, slot=from_bottom))
            named[k] = (name, text)
        if mine:
            last = [(len(mine) - 1 - k, n) for k, (n, _) in enumerate(named)]
        prev_bottom = s['staves'][-1]['bottom']; first_bar += s['ncol']
    total = first_bar
    unsure = [dict(page=p, **u) for p, ((lines, _), _) in sorted(by_page.items())
              for u in unsure_lines(lines, [s for s in fused['systems'] if s['page'] == p], placed, why_not, several[p])]
    # a staff that is named only further on (its first bars are rests) has that name from its first bar
    later = {}
    for r in rows:
        if not r['name'].startswith('Percussion ') and r.get('slot') is not None:
            later.setdefault(r['slot'], r['name'])
    for r in rows:
        if r['name'].startswith('Percussion ') and r.get('slot') in later:
            r['name'] = later[r['slot']]
    off = sorted(numbers)[len(numbers) // 2] if numbers else 1          # printed number of bar index 0
    inst = collections.OrderedDict()
    spelled = {}
    for r in rows:
        r['name'] = spelled.setdefault(r['name'].lower(), r['name'])      # 'Hand claps' and 'Hand Claps' are one staff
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
               unsolved=unsolved, empty_bars=empty, unsure_lines=unsure, decisions=decided, first_bar_number=off, second_voice_not_read={spelled.get(k.lower(), k): sorted(v) for k, v in unread.items()})
    if not_read:
        out['lines_not_read'] = not_read
    dump_atomic(out, os.path.join(work, 'percussion.json'), ensure_ascii=False, indent=1)
    print(json.dumps(dict(staves={i['name']: dict(printed=len(i['printed']), bars=len(i['bars']), continued=[(c['from_bar'], c['to_bar']) for c in i['continued']])
                                  for i in inst.values()}, unsolved=len(unsolved), empty_bars=len(empty), unsure_lines=len(unsure), lines_not_read=[x['page'] for x in not_read],
                      first_bar_number=off), ensure_ascii=False))


if __name__ == '__main__':
    main()
