#!/usr/bin/env python3
"""Score homr alone on pages for which there is no imported job (no staff geometry), e.g. pages the importer
rejected. Staves are taken from homr itself: lines are ordered top to bottom, grouped into systems of
--staves-per-system lines, and the first --voices lines of a system are the voice parts in reference order.
Bars are counted from --first-bar (index of the first bar of the first page in the reference).

usage: eval_homr_pages.py REFERENCE.musicxml HOMR_DIR --pages 9-12 --first-bar 44 --parts S,A,T,Bar,B --staves-per-system 8
"""
import argparse, collections, difflib, json, os, re, sys
import xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'reading_probe')]
import probe_lib as C


# from compare_omr.py (removed with the old skill, whose job it read; see git history)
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



def lines_of_page(path):
    segs = []
    for run in homr_runs(path):
        for sub in ('1', '2'):
            cur = []
            for e in run:
                if e['staff'] != sub:
                    continue
                if cur and e['x'] < cur[-1]['x'] - 250:
                    segs.append(cur); cur = []
                cur.append(e)
            if cur:
                segs.append(cur)
    def ymed(s):
        ys = sorted(e['y'] for e in s); return ys[len(ys) // 2]
    return sorted(segs, key=ymed)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('reference'); ap.add_argument('homr_dir'); ap.add_argument('--pages', required=True)
    ap.add_argument('--first-bar', type=int, required=True); ap.add_argument('--parts', required=True)
    ap.add_argument('--staves-per-system', type=int, required=True)
    a = ap.parse_args()
    ref = C.gt_measures(a.reference); parts = a.parts.split(',')
    lo, _, hi = a.pages.partition('-')
    bar0 = a.first_bar
    tot = collections.Counter(); per_page = {}
    for page in range(int(lo), int(hi or lo) + 1):
        lines = lines_of_page(os.path.join(a.homr_dir, f'p-{page:03d}.musicxml'))
        info = dict(lines=len(lines), systems=[])
        for s0 in range(0, len(lines) - len(lines) % a.staves_per_system or len(lines), a.staves_per_system):
            sys_lines = lines[s0:s0 + a.staves_per_system]
            counts = []
            split = []
            for ln in sys_lines[:len(parts)]:
                bars = collections.OrderedDict()
                for e in ln:
                    bars.setdefault(e['bar'], []).append(tok(e['rest'], e['pitches'], e['type'], e['dots'], e['triplet'], e['tie']))
                split.append(list(bars.values())); counts.append(len(bars))
            nb = collections.Counter(counts).most_common(1)[0][0]
            info['systems'].append(dict(first_bar=bar0, bars=nb, bars_per_voice_line=counts))
            for part, bars in zip(parts, split):
                gt = ref[part][bar0:bar0 + nb]
                gflat = [t for b in gt for t in ref_tokens(b['events'])]
                hflat = [t for b in bars for t in b]
                # octave clef: try both readings of the line
                best = max((0, -1, 1), key=lambda k: sum(matched(view(gflat, 'pitch'), view(shift_oct(hflat, k), 'pitch'))))
                hflat = shift_oct(hflat, best); bars = [shift_oct(b, best) for b in bars]
                tot['ref_events'] += len(gflat)
                tot['ref_events_matched'] += sum(matched(view(gflat, 'no_tie'), view(hflat, 'no_tie')))
                for i, b in enumerate(gt):
                    g = ref_tokens(b['events'])
                    if not any(not t[0] for t in g) or b['voices'] > 1:
                        continue
                    tot['bars_with_notes'] += 1
                    if len(bars) == nb and view(bars[i], 'no_tie') == view(g, 'no_tie'):
                        tot['bar_exact'] += 1
            bar0 += nb
        per_page[page] = info
    print(json.dumps(dict(per_page=per_page, total=dict(tot), next_bar=bar0), indent=1))


if __name__ == '__main__':
    main()
