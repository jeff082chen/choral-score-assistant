#!/usr/bin/env python3
"""Compare two OMR engines (Audiveris, as imported into a job, and homr) with a reviewed reference, bar by bar,
and measure how well "the two engines disagree" works as a flag for "Audiveris is wrong here".

usage: compare_omr.py JOB.json REFERENCE.musicxml HOMR_DIR --map "P1=S,P2=A,..." [--pages 3-8] [--json OUT.json]

JOB.json: a choral-score-annotator job imported from Audiveris (staff geometry, bar boundaries, Audiveris notes).
HOMR_DIR: holds p-NNN.musicxml written by `homr p-NNN.png` for the same page images as the job.
Bars are matched by index to the reference (see ../reading_probe/build_items.py); homr notes are placed into
the job's bars by the image position homr writes next to every note.
Only single-voice bars of the mapped parts are compared. Nothing copyrighted is written: the output is counts.
"""
import argparse, collections, difflib, json, os, re, sys
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', '..', 'skill', 'scripts')
sys.path[:0] = [os.path.join(HERE, '..', 'reading_probe'), SCRIPTS, os.path.join(SCRIPTS, 'checks')]
import probe_lib as C
from fractions import Fraction as F

ACC = {0: '', 1: '#', -1: 'b', 2: '##', -2: 'bb'}


def tok(rest, pitches, typ, dots, triplet, tie):
    """one event -> comparable tuple; pitches = [(step, alter, octave)]"""
    return (bool(rest), tuple(sorted(pitches, key=lambda p: (p[2], 'CDEFGAB'.index(p[0])))), typ, int(dots),
            bool(triplet), bool(tie) and not rest)


def ref_tokens(events):
    out = []
    for e in events:
        ps = []
        for p in e['pitches']:
            m = re.match(r'([A-G])([#b]*)(-?\d+)$', p)
            ps.append((m.group(1), m.group(2).count('#') - m.group(2).count('b'), int(m.group(3))))
        out.append(tok(e['rest'], ps, e['type'], e['dots'], e['triplet'], e['tie']))
    return out


def audiveris_bars(ctx):
    bars = collections.defaultdict(list)
    for e in ctx.sc['events']:
        if e.get('grace'):
            continue
        ps = [(n['step'], int(n.get('alter') or 0), int(n['octave'])) for n in e['notes']]
        tie = any(n.get('tie') in ('start', 'continue', 'both', 'stop-start') for n in e['notes'])
        bars[(e['part'], e['measure'])].append((F(str(e['onset'])), tok(e['rest'], ps, e.get('type'), e.get('dots', 0),
                                                                        e.get('tuplet'), tie)))
    return {k: [t for _, t in sorted(v, key=lambda x: x[0])] for k, v in bars.items()}


def homr_runs(path):
    """homr MusicXML -> list of staff runs; a run = list of events dict(x, y, token) in reading order.
    homr writes all staves of a page one after the other in one part; <print new-system> starts the next staff."""
    tree = ET.parse(path, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    runs, cur, bar = [], [], -1
    for meas in tree.getroot().iter('measure'):
        bar += 1
        if meas.find('print') is not None and cur:
            runs.append(cur); cur = []
        for n in meas.findall('note'):
            pos = None
            for c in n:
                if c.tag is ET.Comment and 'imgpos' in (c.text or ''):
                    a, b = re.findall(r'-?\d+', c.text)[:2]
                    pos = (int(a), int(b))
            if pos is None:
                continue
            rest = n.find('rest') is not None
            p = n.find('pitch')
            pit = None if p is None else (p.findtext('step'), int(float(p.findtext('alter') or 0)), int(p.findtext('octave')))
            tie = any(t.get('type') == 'start' for t in n.findall('tie'))
            ev = dict(x=pos[0], y=pos[1], rest=rest, pitches=[] if pit is None else [pit], type=n.findtext('type'),
                      dots=len(n.findall('dot')), triplet=n.find('time-modification') is not None, tie=tie,
                      staff=n.findtext('staff') or '1', voice=n.findtext('voice') or '1', bar=bar)
            if n.find('chord') is not None and cur and not rest:
                cur[-1]['pitches'].append(pit); cur[-1]['tie'] = cur[-1]['tie'] or tie
            else:
                cur.append(ev)
    if cur:
        runs.append(cur)
    return runs


def homr_bars(ctx, homr_dir, pages, HL):
    """{(part, measure): [tokens]} for every layout staff homr produced a run for, plus the set of staves covered"""
    bars, covered = {}, set()
    for page in pages:
        fn = os.path.join(homr_dir, f'p-{page:03d}.musicxml')
        if not os.path.exists(fn):
            continue
        staves = [s for s in ctx.lay if s['page'] == page]
        segs = []
        for run in homr_runs(fn):
            for sub in ('1', '2'):   # a grand staff run carries two staves
                cur = []
                for e in run:
                    if e['staff'] != sub:
                        continue
                    # homr can write the same voice of two systems into one run: x jumping back = next line
                    if cur and e['x'] < cur[-1]['x'] - 250:
                        segs.append(cur); cur = []
                    cur.append(e)
                if cur:
                    segs.append(cur)
        per_staff = collections.defaultdict(list)
        for evs in segs:
            ys = sorted(e['y'] for e in evs); xm = sorted(e['x'] for e in evs)[len(evs) // 2]
            ymed = ys[len(ys) // 2]

            def dist(s):
                top, bot = HL.ly(s['lines'][0], xm), HL.ly(s['lines'][4], xm)
                return abs((top + bot) / 2 - ymed), (bot - top) / 4
            st = min(staves, key=lambda s: dist(s)[0])
            d, sp = dist(st)
            if d <= 4 * sp:
                per_staff[(st['page'], st.get('system'), st['part'], st['staff'])].extend(evs)
        for st in staves:
            key = (st['page'], st.get('system'), st['part'], st['staff'])
            if key not in per_staff:
                continue
            covered.add(key)
            for m, xa, xb in st['measures']:
                bars[(st['part'], m)] = [tok(e['rest'], e['pitches'], e['type'], e['dots'], e['triplet'], e['tie'])
                                         for e in per_staff[key] if xa <= e['x'] < xb]
    return bars, covered


def shift_oct(tokens, k):
    return [(t[0], tuple((s, a, o + k) for s, a, o in t[1]), *t[2:]) for t in tokens]


VIEWS = {
    'full': lambda t: t,
    'no_tie': lambda t: t[:5],
    'pitch': lambda t: (t[0], t[1]),
    'staff_pos': lambda t: (t[0], tuple((s, o) for s, a, o in t[1])),
    'rhythm': lambda t: (t[0], t[2], t[3], t[4]),
}


def view(tokens, name):
    return [VIEWS[name](t) for t in tokens]


def matched(a, b):
    """number of events of a that sit in an equal block of the alignment with b, and the per-event flags"""
    flags = [False] * len(a)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for i in range(blk.a, blk.a + blk.size):
            flags[i] = True
    return flags


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('reference'); ap.add_argument('homr_dir')
    ap.add_argument('--map', required=True); ap.add_argument('--pages'); ap.add_argument('--json')
    a = ap.parse_args()
    import headlib as HL
    ctx = HL.Ctx(a.job)
    ref = C.gt_measures(a.reference)
    pmap = dict(kv.split('=') for kv in a.map.split(','))
    all_pages = sorted({s['page'] for s in ctx.lay})
    if a.pages:
        lo, _, hi = a.pages.partition('-')
        all_pages = [p for p in all_pages if int(lo) <= p <= int(hi or lo)]
    A = audiveris_bars(ctx)
    H, covered = homr_bars(ctx, a.homr_dir, all_pages, HL)

    rows = []   # (part, m, ref tokens, audiveris tokens, homr tokens or None)
    for st in ctx.lay:
        if st['part'] not in pmap or st['page'] not in all_pages:
            continue
        bars = ref[pmap[st['part']]]
        for m, xa, xb in st['measures']:
            if m >= len(bars):
                continue
            b = bars[m]
            if not b['events'] or any(e.get('unsupported') for e in b['events']) or b['voices'] > 1:
                continue
            hk = (st['page'], st.get('system'), st['part'], st['staff'])
            rows.append((st['part'], m, ref_tokens(b['events']), A.get((st['part'], m), []),
                         H.get((st['part'], m)) if hk in covered else None))

    # an octave clef is read differently by each engine: choose one octave shift per (engine, part)
    def best_shift(idx, part):
        def score(k):
            return sum(view(shift_oct(r[idx], k), 'staff_pos') == view(r[2], 'staff_pos')
                       for r in rows if r[0] == part and r[idx] is not None)
        return max((0, -1, 1), key=score)
    shifts = {}
    for part in pmap:
        for idx, eng in ((3, 'audiveris'), (4, 'homr')):
            shifts[(eng, part)] = best_shift(idx, part)
    rows = [(p, m, r, shift_oct(av, shifts[('audiveris', p)]),
             None if hv is None else shift_oct(hv, shifts[('homr', p)])) for p, m, r, av, hv in rows]

    out = dict(job=os.path.basename(os.path.dirname(os.path.abspath(a.job))), pages=all_pages,
               octave_shift={f'{e}/{pmap[p]}': k for (e, p), k in shifts.items() if k})
    note_rows = [r for r in rows if any(not t[0] for t in r[2])]
    out['bars'] = dict(all=len(rows), with_notes=len(note_rows),
                       homr_staff_missing=sum(r[4] is None for r in rows))
    both = [r for r in note_rows if r[4] is not None]
    out['bars']['with_notes_both_engines'] = len(both)

    acc = {}
    for eng, idx in (('audiveris', 3), ('homr', 4)):
        d = {}
        for v in VIEWS:
            d[f'bar_exact_{v}'] = sum(view(r[idx], v) == view(r[2], v) for r in both)
        n_ref = sum(len(r[2]) for r in both)
        d['ref_events'] = n_ref
        for v in ('no_tie', 'pitch', 'rhythm'):
            d[f'ref_events_matched_{v}'] = sum(sum(matched(view(r[2], v), view(r[idx], v))) for r in both)
        acc[eng] = d
    out['accuracy_on_bars_with_notes'] = acc
    out['either_engine_exact_no_tie'] = sum(view(r[3], 'no_tie') == view(r[2], 'no_tie') or
                                            view(r[4], 'no_tie') == view(r[2], 'no_tie') for r in both)

    flag = {}
    for v in ('no_tie', 'pitch', 'rhythm', 'full'):
        t = collections.Counter()
        for r in both:
            wrong = view(r[3], v) != view(r[2], v)
            dis = view(r[3], v) != view(r[4], v)
            t[('wrong' if wrong else 'right') + '_' + ('flagged' if dis else 'unflagged')] += 1
        flag[v] = dict(t)
        w = t['wrong_flagged'] + t['wrong_unflagged']; f = t['wrong_flagged'] + t['right_flagged']
        flag[v]['recall'] = round(t['wrong_flagged'] / w, 3) if w else None
        flag[v]['precision'] = round(t['wrong_flagged'] / f, 3) if f else None
        flag[v]['flag_rate'] = round(f / len(both), 3) if both else None
    out['bar_level_disagreement_flag'] = flag

    # event level: an Audiveris event is wrong when the alignment with the reference leaves it unmatched,
    # flagged when the alignment with homr leaves it unmatched.
    ev = collections.Counter()
    for r in both:
        av = view(r[3], 'no_tie')
        ok = matched(av, view(r[2], 'no_tie')); agree = matched(av, view(r[4], 'no_tie'))
        for o, g in zip(ok, agree):
            ev[('right' if o else 'wrong') + '_' + ('unflagged' if g else 'flagged')] += 1
        # reference events Audiveris has no counterpart for at all (missed notes) cannot be flagged per event
        ev['ref_events_unmatched_by_audiveris'] += sum(not x for x in matched(view(r[2], 'no_tie'), av))
    w = ev['wrong_flagged'] + ev['wrong_unflagged']; f = ev['wrong_flagged'] + ev['right_flagged']
    out['event_level_disagreement_flag'] = dict(ev, recall=round(ev['wrong_flagged'] / w, 3) if w else None,
                                                precision=round(ev['wrong_flagged'] / f, 3) if f else None)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if a.json:
        json.dump(out, open(a.json, 'w'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
