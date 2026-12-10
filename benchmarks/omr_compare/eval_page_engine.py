#!/usr/bin/env python3
"""Score one more OMR engine that writes one MusicXML per page, against a reviewed MusicXML, and say what it would
add to the two engines of the pipeline. Prints counts only.

usage: eval_page_engine.py JOB_DIR REFERENCE.musicxml ENGINE_DIR --map "S=Soprano,A=Alto" [--pattern "p-{page:03d}.musicxml"]
                           [--per-system "p-{page:03d}.s{k}.musicxml"]

With --per-system the engine wrote one file per system (k counts the systems of a page from 1, top to bottom); the
unit of matching is then the system instead of the page, which is more generous still.

JOB_DIR is a finished pipeline job (work/fused.json, work/voices.json): it tells which bars are on which page and
how the pipeline decided each of them. ENGINE_DIR holds the engine's file for every page.
Matching is generous to the engine, so the result is an upper bound of what it could contribute:
  - bars are matched by their index on the page (a page where the engine's bar count differs is reported and
    counted as unread)
  - for every voice the engine part that agrees best with the reference on that page is taken (part names and
    part order of the engine are ignored), and its octave may be shifted as a whole per page
A bar is right when every note has the reference onset, duration and pitch.

Second question, answered without that generosity: could the engine serve as a tie-breaker? For every voice the
engine part is chosen WITHOUT the reference, as the part that agrees best with the bars on which the two pipeline
engines already agree (same unit, whole-octave shift allowed). On the bars where the two engines differ, the
engine "votes" for the reading it equals. Counted under "vote": bars where the two differ, votes for the reading
that is right, votes for the one that is wrong, and no vote (equal to neither, or no part found).
"""
import argparse, collections, glob, json, os, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'pipeline'))
import mxl
from evaluate import notes


def shifted(ns, k):
    return frozenset((o, d, s, a, octv + k) for o, d, s, a, octv in ns)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job_dir'); ap.add_argument('reference'); ap.add_argument('engine_dir'); ap.add_argument('--map', required=True)
    ap.add_argument('--pattern', default='p-{page:03d}.musicxml'); ap.add_argument('--per-system')
    a = ap.parse_args()
    fused = json.load(open(os.path.join(a.job_dir, 'work', 'fused.json')))
    vj = json.load(open(os.path.join(a.job_dir, 'work', 'voices.json')))
    ref = {p['name'] or p['id']: p['measures'] for p in mxl.read(a.reference)}
    pmap = dict(kv.split('=') for kv in a.map.split(','))
    # bars of every page, and the pipeline's own result per (voice, bar)
    page_bars = collections.OrderedDict(); pipe = {}
    bar0 = 0; kpage = collections.Counter()
    for si, s in enumerate(fused['systems']):
        if a.per_system:
            kpage[s['page']] += 1
            page_bars[(s['page'], kpage[s['page']])] = list(range(bar0, bar0 + s['ncol']))
        else:
            page_bars.setdefault(s['page'], []).extend(range(bar0, bar0 + s['ncol']))
        for k, st in enumerate(s['staves']):
            vs = vj['systems'][si]['staves'][k]['voices']
            if vj['systems'][si]['staves'][k]['role'] == 'voice' and len(vs) == 1 and vs[0] in pmap:
                for c, b in enumerate(st['bars']):
                    g = notes(ref[pmap[vs[0]]][bar0 + c]['events'])
                    pipe[(vs[0], bar0 + c)] = dict(
                        a=notes(b['a']) if b.get('a') is not None else None, h=notes(b['h']) if b.get('h') is not None else None,
                        ok=notes(b['events']) == g,
                        either=any(b.get(e) is not None and notes(b[e]) == g for e in 'ah'))
        bar0 += s['ncol']
    tot = collections.Counter(); vote = collections.Counter(); pages = []
    for page, bars in page_bars.items():
        if a.per_system:
            path = os.path.join(a.engine_dir, a.per_system.format(page=page[0], k=page[1])); page = f'{page[0]}.s{page[1]}'
        else:
            path = os.path.join(a.engine_dir, a.pattern.format(page=page))
        parts = None
        if os.path.exists(path):
            try:
                parts = [p['measures'] for p in mxl.read(path)]
            except Exception as e:
                pages.append(f'p{page}: unreadable file ({type(e).__name__})')
        else:
            pages.append(f'p{page}: no file')
        usable = [m for m in (parts or []) if len(m) == len(bars)]
        if parts and not usable:
            pages.append(f'p{page}: {len(bars)} bars on the page, engine parts have {sorted({len(m) for m in parts})}')
        for voice in pmap:
            cells = [(voice, bi) for bi in bars if (voice, bi) in pipe]
            gs = [notes(ref[pmap[voice]][bi]['events']) for _, bi in cells]
            sung = [i for i, g in enumerate(gs) if g]
            best = (0, None)
            for m in usable:
                for k in (0, -1, 1):
                    e = [shifted(notes(m[bars.index(bi)]['events']), -k) for _, bi in cells]
                    n = sum(e[i] == gs[i] for i in sung)
                    if n > best[0]:
                        best = (n, e)
            # tie-breaker: part chosen from the bars where the two engines agree, no reference involved
            agree = [i for i, c in enumerate(cells) if pipe[c]['a'] is not None and pipe[c]['a'] == pipe[c]['h'] and pipe[c]['a']]
            differ = [i for i, c in enumerate(cells) if pipe[c]['a'] is not None and pipe[c]['h'] is not None and pipe[c]['a'] != pipe[c]['h']]
            pick = (0, None)
            for m in usable:
                for k in (0, -1, 1):
                    e = [shifted(notes(m[bars.index(bi)]['events']), -k) for _, bi in cells]
                    n = sum(e[i] == pipe[cells[i]]['a'] for i in agree)
                    if n > pick[0]:
                        pick = (n, e)
            for i in differ:
                c = pipe[cells[i]]; g = gs[i]
                vote['bars'] += 1
                vote['one_reading_right'] += (c['a'] == g) != (c['h'] == g)
                if pick[1] is None or len(agree) < 2 or pick[0] < 0.5 * len(agree):
                    vote['no_vote_no_reliable_part'] += 1
                elif pick[1][i] == c['a'] or pick[1][i] == c['h']:
                    side = c['a'] if pick[1][i] == c['a'] else c['h']
                    vote['voted_right' if side == g else 'voted_wrong'] += 1
                else:
                    vote['no_vote_equals_neither'] += 1
                    vote['equals_neither_but_right'] += pick[1][i] == g
            for i in sung:
                cell = cells[i]; ok = best[1] is not None and best[1][i] == gs[i]
                tot['bars'] += 1; tot['engine_ok'] += ok
                tot['pipeline_ok'] += pipe[cell]['ok']; tot['two_engines_either_ok'] += pipe[cell]['either']
                tot['engine_ok_where_pipeline_wrong'] += ok and not pipe[cell]['ok']
                tot['engine_ok_where_both_engines_wrong'] += ok and not pipe[cell]['either']
                tot['pipeline_wrong'] += not pipe[cell]['ok']; tot['both_engines_wrong'] += not pipe[cell]['either']
                tot['engine_wrong_where_pipeline_ok'] += (not ok) and pipe[cell]['ok']
    print(json.dumps(dict(total=dict(tot), vote=dict(vote), units=len(page_bars), unit_notes=pages), ensure_ascii=False))


if __name__ == '__main__':
    main()
