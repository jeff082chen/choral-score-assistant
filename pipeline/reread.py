#!/usr/bin/env python3
"""A system in which notes run past the end of a bar is read once more by homr, cut out of its page (rule read-again).

  reread.py JOB       reads each such system that has no such reading yet: work/omr/homr-again/<page and rows of the cut>/, status.json beside them

fuse.py takes from that reading the lengths of the notes of an over-long bar, and nothing else (fill), where it fills the bar exactly and has the
same notes in the same order. The other bars of the system are not touched: read alone, a system also loses notes the whole page gave
(docs/development-log.zh-TW.md). A system that could not be read again keeps what it has; which and why is kept in status.json and told in
the report (run.py)."""
import argparse, json, os, shutil, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bars as BAR  # noqa: E402
import readings, rules  # noqa: E402
from frozen import copied  # noqa: E402

FOLDER = 'homr-again'


def timed(events):
    """the notes of a bar as (onset, length, pitch), each once, in the order of onset, pitch, length"""
    return sorted({(F(e['onset']), F(e['dur']), tuple(p)) for e in events or [] if not e['rest'] for p in e['pitches']}, key=lambda x: (x[0], x[2], x[1]))


def over(s, c, bar):
    """a note of a bar of column c, as the bar is taken, ends after the end of the bar"""
    return any(o + d > F(s['lengths'][c]) for o, d, _ in timed(BAR.adopted(bar)))


def wanted(systems):
    """the systems with an over-long bar, those among them that were filled before (read_again) included: their reading is still needed"""
    return [s for s in systems if any(b.get('read_again') or over(s, c, b) for st in s['staves'] for c, b in enumerate(st['bars']))]


def cut(s, page):
    """the rows of the page a system is cut out by: to the middle between it and its neighbours, 8 staff spacings beyond its own staves at most.
    page: the systems of its page"""
    sp = s['staves'][0]['spacing']; far = rules.value('read-again', 'margin') * sp
    top = lambda x: min(st['top'] for st in x['staves']); bottom = lambda x: max(st['bottom'] for st in x['staves'])
    t, b = top(s), bottom(s)
    above, below = [(bottom(q) + t) / 2 for q in page if bottom(q) < t], [(top(q) + b) / 2 for q in page if top(q) > b]
    return int(max([0, t - far] + above)), int(min([b + far] + below))


def cuts(systems):
    return {id(s): (f'p-{s["page"]:03d}-{y0}-{y1}', y0, y1) for s in systems for y0, y1 in [cut(s, [q for q in systems if q['page'] == s['page']])]}


def status(work):
    p = os.path.join(work, 'omr', FOLDER, 'status.json')
    return json.load(open(p)) if os.path.exists(p) else {}


def again(work, s, name, y0):
    """the second reading of a system -> {staff: [the events of each bar]}, at the places of the page"""
    rows = [dict(lines=[(st['top'] + st['bottom']) / 2 + (i - 2) * st['spacing'] - y0 for i in range(5)], spacing=st['spacing'], x0=st['x0'],
                 x1=max(x for _, x in s['extents'])) for st in s['staves']]
    out = {}
    for k, r in readings.homr_in(os.path.join(work, 'omr', FOLDER, name), rows).items():
        evs = [dict(e, pos=e['pos'] and [e['pos'][0], e['pos'][1] + y0]) for e in r['events']]
        out[k] = readings.homr_bars(evs, s['extents'])
    return out


def filled(events, new, L):
    """the events of an over-long bar with the lengths and the rests of its second reading; None where that does not fill the bar exactly
    or does not have the same notes in the same order. All else about a note (tie, fermata, grace notes) stays as it was"""
    old, got = timed(events), timed(new)
    if not got or max(o + d for o, d, _ in got) != F(L) or [p for *_, p in got] != [p for *_, p in old]:
        return None
    place = {x: y[:2] for x, y in zip(old, got)}; out = []
    for e in events:
        if e['rest']:
            continue
        groups = {}
        for i, p in enumerate(e['pitches']):
            groups.setdefault(place[F(e['onset']), F(e['dur']), tuple(p)], []).append(i)
        for n, ((o, d), at) in enumerate(groups.items()):
            out.append(dict(copied(e), onset=o, dur=d, pitches=[e['pitches'][i] for i in at], ties=[e['ties'][i] for i in at],
                            **({'grace': []} if n and e.get('grace') else {})))
    return sorted(out + [dict(copied(e)) for e in new if e['rest']], key=lambda e: F(e['onset']))


def fill(work, systems):
    """read-again: the over-long bars of the systems that have a second reading. -> [dict(page, system, over, filled, why)], one for each system that
    was to be read again; why: what kept it from being read (None: it was read)"""
    todo = wanted(systems)
    if not todo:
        return []
    st, name, told = status(work), cuts(systems), []
    for s in todo:
        folder, y0, _ = name[id(s)]; was = st.get(folder)
        if was is None:         # not read yet: run.py has it read and fuses again
            continue
        rows = {} if was['why'] else again(work, s, folder, y0); n = long = 0
        for k, x in enumerate(s['staves']):
            for c, b in enumerate(x['bars']):
                if not over(s, c, b):
                    continue
                long += 1; ev = filled(BAR.adopted(b), rows[k][c], s['lengths'][c]) if k in rows else None
                if ev is not None:
                    b.update(events=ev, read_again=True); n += 1
        told.append(dict(page=s['page'], system=s['system'], over=long, filled=n, why=was['why']))
    return told


def main():
    import cv2
    import omr, tools
    from common import file_hash, load_job, wpath
    from jsonio import dump_atomic
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); a = ap.parse_args()
    work = wpath(load_job(a.job)); systems = BAR.rules(work)['systems']
    exe = omr.find_homr(); version = exe and tools.homr_number(exe); top = os.path.join(work, 'omr', FOLDER)
    st, name, late = status(work), cuts(systems), 0
    limit, give_up = rules.value('read-again', 'timeout'), rules.value('read-again', 'late')
    for s in wanted(systems):
        folder, y0, y1 = name[id(s)]; page = os.path.join(work, 'pages', f'p-{s["page"]:03d}.png'); made = dict(image_sha=file_hash(page), homr=version)
        if folder in st and st[folder]['why'] is None and {k: st[folder].get(k) for k in made} == made and os.path.isdir(os.path.join(top, folder)):
            continue
        out = os.path.join(top, folder); shutil.rmtree(out, ignore_errors=True); os.makedirs(out)
        if not exe or late >= give_up:
            why = 'homr is not installed' if not exe else f'not tried, as {late} systems before it took longer than {limit} seconds'
        else:
            img = cv2.imread(page, 0); png = os.path.join(out, 'cut.png'); cv2.imwrite(png, img[y0:y1])
            r = omr.run_page('homr', exe, png, os.path.join(out, 'read'), limit); why = r['why']; late += r['code'] == 'timeout'
            for f in r['musicxml'] or [] if why is None else []:
                shutil.move(f, out)
            shutil.rmtree(os.path.join(out, 'read')); os.remove(png)
        st[folder] = dict(made, why=why); dump_atomic(st, os.path.join(top, 'status.json'), indent=1)
        print(f'page {s["page"]} system {s["system"] + 1}: ' + ('read again' if why is None else f'not read again: {why}'), flush=True)


if __name__ == '__main__':
    main()
