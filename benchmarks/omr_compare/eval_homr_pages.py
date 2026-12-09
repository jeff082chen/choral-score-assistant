#!/usr/bin/env python3
"""Score homr alone on pages for which there is no imported job (no staff geometry), e.g. pages the importer
rejected. Staves are taken from homr itself: lines are ordered top to bottom, grouped into systems of
--staves-per-system lines, and the first --voices lines of a system are the voice parts in reference order.
Bars are counted from --first-bar (index of the first bar of the first page in the reference).

usage: eval_homr_pages.py REFERENCE.musicxml HOMR_DIR --pages 9-12 --first-bar 44 --parts S,A,T,Bar,B --staves-per-system 8
"""
import argparse, collections, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, '..', 'reading_probe')]
import probe_lib as C
import compare_omr as M


def lines_of_page(path):
    segs = []
    for run in M.homr_runs(path):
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
                    bars.setdefault(e['bar'], []).append(M.tok(e['rest'], e['pitches'], e['type'], e['dots'], e['triplet'], e['tie']))
                split.append(list(bars.values())); counts.append(len(bars))
            nb = collections.Counter(counts).most_common(1)[0][0]
            info['systems'].append(dict(first_bar=bar0, bars=nb, bars_per_voice_line=counts))
            for part, bars in zip(parts, split):
                gt = ref[part][bar0:bar0 + nb]
                gflat = [t for b in gt for t in M.ref_tokens(b['events'])]
                hflat = [t for b in bars for t in b]
                # octave clef: try both readings of the line
                best = max((0, -1, 1), key=lambda k: sum(M.matched(M.view(gflat, 'pitch'), M.view(M.shift_oct(hflat, k), 'pitch'))))
                hflat = M.shift_oct(hflat, best); bars = [M.shift_oct(b, best) for b in bars]
                tot['ref_events'] += len(gflat)
                tot['ref_events_matched'] += sum(M.matched(M.view(gflat, 'no_tie'), M.view(hflat, 'no_tie')))
                for i, b in enumerate(gt):
                    g = M.ref_tokens(b['events'])
                    if not any(not t[0] for t in g) or b['voices'] > 1:
                        continue
                    tot['bars_with_notes'] += 1
                    if len(bars) == nb and M.view(bars[i], 'no_tie') == M.view(g, 'no_tie'):
                        tot['bar_exact'] += 1
            bar0 += nb
        per_page[page] = info
    print(json.dumps(dict(per_page=per_page, total=dict(tot), next_bar=bar0), indent=1))


if __name__ == '__main__':
    main()
