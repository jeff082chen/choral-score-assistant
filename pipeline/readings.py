"""The two engines' readings of a page, placed on the staves the image shows (fuse.py puts them side by side).

- read_audiveris, read_homr: one engine's notes per staff, by position, so a staff one engine missed shifts nothing;
- homr_bars, own_extents: homr's notes sorted into the bar columns of the system;
- undot: a homr bar that overfills by the dots the image does not show;
- notes_of, fill_of: what two readings of a bar are compared by."""
import collections, glob, json, os, re, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bars as BAR
import mxl
from page_image import dot_seen


def mid_y(st):
    return st['lines'][2]


def nearest_staff(staves, y, tol=3.0):
    j = min(range(len(staves)), key=lambda k: abs(mid_y(staves[k]) - y))
    return j if abs(mid_y(staves[j]) - y) <= tol * staves[j]['spacing'] else None


def notes_of(events, shift=0):
    return frozenset((e['onset'], e['dur'], s, a, o + shift) for e in events if not e['rest'] for s, a, o in e['pitches'])


def fill_of(events):
    return max([e['onset'] + e['dur'] for e in events], default=F(0))


AUD_VARIANT = ''      # which Audiveris reading fuse_page uses: the directory work/omr/audiveris<AUD_VARIANT>


def aud_dir(job_work, page):
    """Audiveris may have read a page several times: as it is (omr/audiveris), straightened (omr/audiveris-rect,
    only for pages staves.py found bent) and looking for cross noteheads (omr/audiveris-heads). AUD_VARIANT says
    which one this pass uses; a page that reading does not have is taken from the usual ones. The reading of a
    straightened page counts only while that page is there (work/rect): staves.py takes the image away when it no
    longer straightens the page, and the staves are then measured on the page as it is."""
    rect = os.path.exists(os.path.join(job_work, 'rect', f'p-{page:03d}.png'))
    for v in (AUD_VARIANT, '', '-rect'):
        d = os.path.join(job_work, 'omr', 'audiveris' + v, f'p-{page:03d}')
        if glob.glob(os.path.join(d, '*.mxl')) and (v != '-rect' or rect):
            break
    else:
        if glob.glob(os.path.join(d, '*.mxl')):         # only a reading of a straightened page that is gone: no reading
            d = os.path.join(job_work, 'omr', 'audiveris', f'p-{page:03d}')
    return d


READINGS = {'': 'the page as it is', '-rect': 'the straightened page', '-heads': 'the page read for cross noteheads'}


def engines_missing(job_work, page, systems):
    """what an engine did not give of a page: [dict(engine, one_engine, readings=[dict(reading, why)])], an engine that
    gave all it tried left out. systems: the page's systems as fused, for what counts is what reached the bars:
    one_engine is true where no bar of the page holds a reading of that engine and some hold one of the other, so that
    the bars have nothing to be checked against. readings: each way of reading the page that left none, why as omr.py
    wrote it in that reading's status.json when it ran the engine (omr.why_unread; 'unknown' where it wrote none);
    where no bar holds a reading of the engine, also each that left one of which nothing could be placed.
    Audiveris may read a page in several ways (READINGS, as fuse uses them). A reading of a straightened page that is
    gone was not tried on the page as it now is (see aud_dir)"""
    rect = os.path.exists(os.path.join(job_work, 'rect', f'p-{page:03d}.png'))
    def why(d):
        st = os.path.join(os.path.dirname(d), 'status.json')
        return ((json.load(open(st)).get(str(page)) or {}).get('why') if os.path.exists(st) else None) or 'unknown'
    n = bars_read(systems)
    out = []
    for engine, other, tried in (
            ('Audiveris', 'homr', [(READINGS[v], os.path.join(job_work, 'omr', 'audiveris' + v, f'p-{page:03d}'), '*.mxl')
                                   for v in READINGS if v != '-rect' or rect]),
            ('homr', 'Audiveris', [(READINGS[''], os.path.join(job_work, 'omr', 'homr', f'p-{page:03d}'), '*.musicxml')])):
        tried = [(r, d, pat) for r, d, pat in tried if os.path.isdir(d)] or tried[:1]
        left = [(r, d, bool(glob.glob(os.path.join(d, pat)))) for r, d, pat in tried]
        none = [dict(reading=r, why='it was read, but none of it could be placed in the bars of the page' if there else why(d))
                for r, d, there in left if not there or not n[engine]]
        if none:
            out.append(dict(engine=engine, one_engine=not n[engine] and bool(n[other]), readings=none))
    return out


def bars_read(systems):
    """how many bars of these fused systems hold a reading of each engine, and of both; a staff that is no part of the
    piece (skip) is not counted: nothing of it is played"""
    bars = [(BAR.reading(b, 'audiveris') is not None, BAR.reading(b, 'homr') is not None) for s in systems for st in s['staves']
            if st.get('role') != 'skip' for b in st['bars']]
    return dict(bars=len(bars), Audiveris=sum(a for a, _ in bars), homr=sum(h for _, h in bars), both=sum(a and h for a, h in bars))


def said_missing(m):
    """an entry of engines_missing in words"""
    each = '; '.join(f'{r["reading"]}: {r["why"]}' for r in m['readings'])
    return (f'read by one engine only, no bar has a reading of {m["engine"]} ({each})' if m['one_engine'] else
            f'{m["engine"]} did not read the page every way it tried ({each})')


def movement_files(d):
    """the MusicXML files of a book of one page, by the number Audiveris gives the movement: it starts a new movement,
    and writes a file of its own for it, where it takes a system to begin a piece (an indented first system, say).
    p-012.mxl is a page of one movement; p-012.mvt2.mxl comes before p-012.mvt10.mxl -> {number from 1: path}"""
    out = {}
    for f in glob.glob(os.path.join(d, '*.mxl')):
        m = re.search(r'\.mvt(\d+)\.mxl$', f)
        out[int(m.group(1)) if m else 1] = f
    return dict(sorted(out.items()))


def movement_trouble(job_work, page):
    """what does not fit together in the readings of a page Audiveris cut into movements -> [text], for every way it
    read the page: a movement of the sheet with no file, a file with no movement on the sheet, another number of
    systems in the file than on the sheet, systems that do not come one under the other"""
    import omr
    out = []
    rect = os.path.exists(os.path.join(job_work, 'rect', f'p-{page:03d}.png'))
    for v in READINGS:
        if v == '-rect' and not rect:
            continue                                    # a reading of a straightened page that is gone (see aud_dir)
        d = os.path.join(job_work, 'omr', 'audiveris' + v, f'p-{page:03d}')
        files = movement_files(d); om = glob.glob(os.path.join(d, '*.omr'))
        if not om or not files:
            continue
        sheet = omr.read_omr_sheet(om[0]); told = []
        on_sheet = collections.Counter(m + 1 for m, _ in sheet['movements'])
        if set(files) == set(on_sheet) == {1}:
            continue                                    # a page of one movement
        for n in sorted(set(files) | set(on_sheet)):
            if n not in files or n not in on_sheet:
                told.append(f'movement {n} has ' + ('no file: its systems are not read' if n in on_sheet else 'no system on the sheet'))
                continue
            got = max((1 + sum(1 for m in p['measures'][1:] if m['new_system']) for p in mxl.read(files[n]) if p['measures']), default=0)
            if got != on_sheet[n]:
                told.append(f'movement {n} has {got} systems in its file and {on_sheet[n]} on the sheet')
        tops = [min(omr.staff_line_y(sheet['staves'][k]['lines'], sheet['staves'][k]['left'])[0] for k in ks) for ks in sheet['systems'] if ks]
        if any(b <= a for a, b in zip(tops, tops[1:])):
            told.append('its systems do not come one under the other')
        out += [f'Audiveris read {READINGS[v]} as {len(on_sheet)} movements: {t}' for t in told]
    return out


def read_audiveris(job_work, page, staves):
    """every movement of the page (movement_files) -> {staff index: dict(clef, system_key, bars=[events], extents=[(xa, xb)] | None, kind)}"""
    import omr
    d = aud_dir(job_work, page)
    files = movement_files(d); om = glob.glob(os.path.join(d, '*.omr'))
    if not files or not om:
        return {}
    sheet = omr.read_omr_sheet(om[0])
    out = {}
    movements = {}                    # number -> (parts, per part: measures split at system breaks)
    for n, f in files.items():
        parts, per_sys = mxl.read(f), []
        for p in parts:
            runs, cur = [], []
            for m in p['measures']:
                if m['new_system'] and cur:
                    runs.append(cur); cur = []
                cur.append(m)
            runs.append(cur); per_sys.append(runs)
        movements[n] = parts, per_sys
    for sid, st in sheet['staves'].items():
        xm = (st['left'] + st['right']) / 2
        ys = omr.staff_line_y(st['lines'], xm)
        j = nearest_staff(staves, ys[2], 1.5)
        pi = st['logical'] - 1
        movement, nth = sheet['movements'][st['system']]          # the parts and the systems are counted anew in each
        parts, per_sys = movements.get(movement + 1, ((), ()))
        if j is None or pi >= len(parts) or nth >= len(per_sys[pi]):
            continue
        ms = per_sys[pi][nth]
        if not ms:                     # a part without a bar in this system (a page the engine gave up on half-way)
            continue
        stacks = sheet['stacks'][st['system']]
        k = str(st['staff'])
        bars = [[e for e in m['events'] if e['staff'] == k] for m in ms]
        clef = ms[0]['clefs'].get(k)
        out[j] = dict(clef=clef, bars=bars, lengths=[m['length'] for m in ms], system=st['system'],
                      extents=[(s['left'], s['right']) for s in stacks] if len(stacks) == len(ms) else None,
                      kind='keyboard' if parts[pi]['staves'] > 1 else 'single',
                      repeats=[(m['repeat_start'], m['repeat_end'], m['endings']) for m in ms],
                      time=[m['time'] for m in ms], tempo=[m['tempo'] for m in ms], key=ms[0]['key'], keys=[m['key'] for m in ms],
                      again=[m['again'] for m in ms])
    # a bracket of an ending is one for the whole system, over whichever staff it is printed: also over one that is no staff
    # here (a one-line staff of percussion)
    for k, (movement, nth) in enumerate(sheet['movements']):
        rows = [p[nth] for p in movements.get(movement + 1, ((), ()))[1] if nth < len(p)]
        for a in out.values():
            if a['system'] == k:
                a['system_endings'] = [[e for ms in rows if len(ms) == len(a['bars']) for e in ms[c]['endings']] for c in range(len(a['bars']))]
    return out


def read_homr(job_work, page, staves):
    """-> {staff index: dict(clef, events=[event with pos, bar id], kind)}"""
    return homr_in(os.path.join(job_work, 'omr', 'homr', f'p-{page:03d}'), staves)


def homr_in(d, staves):
    """what homr wrote into folder d, on these staves (read_homr)"""
    mx = sorted(glob.glob(os.path.join(d, '*.musicxml')))
    if not mx:
        return {}
    out = {}
    for pi, p in enumerate(mxl.read(mx[0])):
        lines = collections.defaultdict(list)            # staff number -> segments
        for mi, m in enumerate(p['measures']):
            for e in m['events']:
                if e['pos'] is None:
                    continue
                e = dict(e, bar=(pi, mi), clef=m['clefs'].get(e['staff']), repeat=(m['repeat_start'], m['repeat_end']), endings=m['endings'], key=m['key'],
                         mlen=m['length'], time=m['time'])
                segs = lines[e['staff']]
                if not segs or e['pos'][0] < max(x['pos'][0] for x in segs[-1]) - 0.2 * (staves[0]['x1'] - staves[0]['x0']):
                    segs.append([])
                segs[-1].append(e)
        for k, segs in lines.items():
            for seg in segs:
                ys = sorted(e['pos'][1] for e in seg)
                j = nearest_staff(staves, ys[len(ys) // 2], 4.5)
                if j is None:
                    continue
                o = out.setdefault(j, dict(events=[], clef=None, kind=None))
                o['events'] += seg
                o['clef'] = o['clef'] or seg[0]['clef']
    return out


def homr_bars(events, extents, own=False):
    """events of one staff -> one list per bar column, by x; onsets are homr's own when the column holds exactly one
    homr measure, else rebuilt by adding durations per voice"""
    cols = [[] for _ in extents]
    ids = sorted({e['bar'] for e in events})

    def column(x):
        return next((i for i, (xa, xb) in enumerate(extents) if xa <= x < xb), None)
    if len(ids) == len(extents):
        # homr counts the same bars: a note belongs to the measure homr put it in, and positions only say which
        # column a measure is (one note's position can be far off, or fall on either side of a bar line)
        # The positions decide against the count only through measures with three notes or more: homr's place for a
        # single long note can be a whole bar off, and one or two such places are no evidence against an equal count.
        xs = {i: sorted(e['pos'][0] for e in events if e['bar'] == i) for i in ids}
        if own or all(column(xs[i][len(xs[i]) // 2]) == k for k, i in enumerate(ids) if len(xs[i]) >= 3):
            for e in events:
                cols[ids.index(e['bar'])].append(e)
            return cols
    for e in events:
        for i, (xa, xb) in enumerate(extents):
            if xa <= e['pos'][0] < xb:
                cols[i].append(e); break
    out = []
    for evs in cols:
        if len({e['bar'] for e in evs}) > 1:
            t = collections.defaultdict(F); fixed = []
            for e in sorted(evs, key=lambda e: e['pos'][0]):
                fixed.append(dict(e, onset=t[e['voice']])); t[e['voice']] += e['dur']
            evs = fixed
        out.append(evs)
    return out


def own_extents(events, st):
    """bar extents from homr's own measures (used when Audiveris gives none for the system): cut between its notes,
    from the x0 to the x1 of st, the system's span (not one staff's: a staff measured short would cut its bars
    inside the others' first or last bar)"""
    by = collections.OrderedDict()
    for e in sorted(events, key=lambda e: e['pos'][0]):
        by.setdefault(e['bar'], []).append(e['pos'][0])
    xs = list(by.values())
    cuts = [st['x0']] + [(max(xs[i]) + min(xs[i + 1])) / 2 for i in range(len(xs) - 1)] + [st['x1'] + 1]
    return list(zip(cuts[:-1], cuts[1:]))


def out_of_order(ext, sp):
    """what is wrong with the bar extents of a system, or None: each bar runs left to right, and the next one starts
    where it ends (bar extents share the bar line between them, up to rules bar-order 'overlap')"""
    import rules
    for c, (xa, xb) in enumerate(ext):
        if not xa < xb:
            return f'bar {c + 1} ends before it starts ({xa:.0f}, {xb:.0f})'
    for c in range(len(ext) - 1):
        if ext[c + 1][0] < ext[c][1] - rules.value('bar-order', 'overlap') * sp:
            return f'bar {c + 2} starts inside bar {c + 1} ({ext[c + 1][0]:.0f} < {ext[c][1]:.0f})'
    return None


def audiveris_staves(job_work, page):
    """the staves Audiveris found, as staves.json records (to add a staff the image detector missed)"""
    import omr
    om = glob.glob(os.path.join(aud_dir(job_work, page), '*.omr'))
    if not om:
        return []
    try:
        sheet = omr.read_omr_sheet(om[0])
    except Exception:
        return []
    out = []
    for st in sheet['staves'].values():
        ys = omr.staff_line_y(st['lines'], (st['left'] + st['right']) / 2)
        out.append(dict(lines=ys, x0=st['left'], x1=st['right'], spacing=(ys[4] - ys[0]) / 4, added_from='audiveris'))
    return out


def undot(gray, events, L, sp):
    """A reading that overfills its bar and fills it exactly once the dots the image does not show are taken off
    is read without them (homr gives a dot to some notes that have none, cross noteheads above all).
    -> the events, changed or as they were"""
    if not events or len({e.get('voice') for e in events}) > 1 or sum(e['dur'] for e in events) <= L:
        return events
    out, t = [], F(0)
    for e in sorted(events, key=lambda e: e['onset']):
        d = e['dur']
        if not e['rest'] and e.get('pos') and d.numerator == 3 and d.denominator & (d.denominator - 1) == 0 \
                and dot_seen(gray, e['pos'][0], e['pos'][1], sp) is False:
            d = d * 2 / 3
        out.append(dict(e, onset=t, dur=d)); t += d
    return out if t == L else events
