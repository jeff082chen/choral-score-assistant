#!/usr/bin/env python3
"""Summarise a results.jsonl of run_probe.py as Markdown.   usage: report.py RESULTS.jsonl [> report.md]"""
import json, statistics, sys, os
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe_lib as C


def pct(a, b):
    return f'{100 * a / b:.0f}% ({a}/{b})' if b else 'n/a'


def extra(groups):
    """arbitrate and structure tasks"""
    arb = {k: v for k, v in groups.items() if k[1] == 'arbitrate'}
    if arb:
        print('\n## Arbitrate (image + two readings -> A / B / NEITHER)\n')
        print('| model | think | bars | correct | correct when one reading is right | picked the wrong engine | '
              'said NEITHER wrongly | NEITHER cases caught | answers A/B/NEITHER | failed | median s |')
        print('|---|---|---|---|---|---|---|---|---|---|---|')
        for (model, task, think), rs in sorted(arb.items()):
            ok = [r for r in rs if isinstance(r.get('answer'), dict)]
            ch = [(r['reference_choice'], r['answer'].get('choice')) for r in ok]
            one = [(g, c) for g, c in ch if g != 'NEITHER']; nei = [(g, c) for g, c in ch if g == 'NEITHER']
            dist = '/'.join(str(sum(c == x for _, c in ch)) for x in ('A', 'B', 'NEITHER'))
            print(f'| {model} | {think} | {len(rs)} | {pct(sum(g == c for g, c in ch), len(rs))} | '
                  f'{pct(sum(g == c for g, c in one), len(one))} | {pct(sum(c in "AB" and g != c for g, c in one), len(one))} | '
                  f'{pct(sum(c == "NEITHER" for g, c in one), len(one))} | {pct(sum(c == "NEITHER" for g, c in nei), len(nei))} | '
                  f'{dist} | {len(rs) - len(ok)} | {statistics.median([r["seconds"] for r in rs]):.0f} |')
            for eng in ('audiveris', 'homr'):
                sub = [r for r in ok if r['reference_choice'] != 'NEITHER' and r['engines'][r['reference_choice']] == eng]
                print(f'\n{model} think={think}: when {eng} is the right one, chosen '
                      f'{pct(sum(r["answer"].get("choice") == r["reference_choice"] for r in sub), len(sub))}')
            print()
    st = {k: v for k, v in groups.items() if k[1] == 'structure'}
    if st:
        print('\n## Structure (image of one system -> its staves)\n')
        print('| model | think | systems | staff count right | kinds right (voice/keyboard/instrument) | '
              'number of voice staves right | clefs of the voice staves right (treble8 = treble) | '
              'same, treble8 told apart | count too low / too high | failed | median s |')
        print('|---|---|---|---|---|---|---|---|---|---|---|')
        for (model, task, think), rs in sorted(st.items()):
            ok = [r for r in rs if isinstance(r.get('answer'), dict)]
            n = dict(count=0, kinds=0, nv=0, clef=0, clef8=0, low=0, high=0)
            for r in ok:
                g = r['reference_staves']; a = r['answer'].get('staves') or []
                n['count'] += len(a) == len(g); n['low'] += len(a) < len(g); n['high'] += len(a) > len(g)
                n['kinds'] += [x['kind'] for x in a] == [x['kind'] for x in g]
                gv = [x['clef'] for x in g if x['kind'] == 'voice']; av = [x.get('clef') for x in a if x.get('kind') == 'voice']
                n['nv'] += len(av) == len(gv)
                n['clef8'] += av == gv
                n['clef'] += [c.replace('8', '') for c in av] == [c.replace('8', '') for c in gv]
            print(f'| {model} | {think} | {len(rs)} | {pct(n["count"], len(rs))} | {pct(n["kinds"], len(rs))} | '
                  f'{pct(n["nv"], len(rs))} | {pct(n["clef"], len(rs))} | {pct(n["clef8"], len(rs))} | '
                  f'{n["low"]} / {n["high"]} | {len(rs) - len(ok)} | {statistics.median([r["seconds"] for r in rs]):.0f} |')


def main():
    rows = [json.loads(l) for l in open(sys.argv[1])]
    latest = {}
    for r in rows:                                  # a re-run replaces an earlier failed request
        latest[(r['id'], r['task'], r['think'], r['model'])] = r
    rows = list(latest.values())
    groups = defaultdict(list)
    for r in rows:
        groups[(r['model'], r['task'], r['think'])].append(r)
    print('# Reading probe\n')
    print('One request per bar of one voice staff. The reference is a reviewed transcription, not an independent '
          'ground truth: a disagreement is usually, not always, the model\'s error.\n')
    print('## Transcribe (image -> events)\n')
    print('| model | think | bars | bar exact | same number of events | pitch (with octave) | pitch class | rhythm | '
          'tie flag | failed | median s | median output tokens |')
    print('|---|---|---|---|---|---|---|---|---|---|---|---|')
    for (model, task, think), rs in sorted(groups.items()):
        if task != 'transcribe':
            continue
        ok = [r for r in rs if 'answer' in r and isinstance(r['answer'], dict)]
        cmp_ = [C.compare(r['reference'], r['answer'].get('events') or []) for r in ok]
        n_ev = sum(c['n_gt'] for c in cmp_)
        print(f'| {model} | {think} | {len(rs)} | {pct(sum(c["exact"] for c in cmp_), len(rs))} | '
              f'{pct(sum(c["count_ok"] for c in cmp_), len(rs))} | {pct(sum(c["pitch_ok"] for c in cmp_), n_ev)} | '
              f'{pct(sum(c["pitch_class_ok"] for c in cmp_), n_ev)} | {pct(sum(c["rhythm_ok"] for c in cmp_), n_ev)} | '
              f'{pct(sum(c["tie_ok"] for c in cmp_), n_ev)} | {len(rs) - len(ok)} | '
              f'{statistics.median([r["seconds"] for r in rs]):.0f} | '
              f'{statistics.median([r.get("output_tokens") or 0 for r in rs]):.0f} |')
    print('\nPitch, rhythm and tie are counted per reference event, compared by position in the bar; an inserted or '
          'dropped event therefore also costs the events after it.\n')
    print('### Transcribe, bar exact by clef\n')
    print('| model | think | clef | bar exact |'); print('|---|---|---|---|')
    for (model, task, think), rs in sorted(groups.items()):
        if task != 'transcribe':
            continue
        by = defaultdict(list)
        for r in rs:
            a = r.get('answer') if isinstance(r.get('answer'), dict) else {}
            by[r['clef']].append(C.compare(r['reference'], a.get('events') or [])['exact'])
        for clef, v in sorted(by.items()):
            print(f'| {model} | {think} | {clef} | {pct(sum(v), len(v))} |')
    print('\n## Verify (image + candidate -> verdict)\n')
    print('Half of the candidates are the reference; the other half carry one planted error. Answering MATCH every '
          'time scores 50%.\n')
    print('| model | think | bars | correct verdict | planted error caught | correct bar accepted | UNSURE | '
          'error located (of caught) | failed | median s | median output tokens |')
    print('|---|---|---|---|---|---|---|---|---|---|---|')
    kinds = defaultdict(lambda: [0, 0])
    for (model, task, think), rs in sorted(groups.items()):
        if task != 'verify':
            continue
        ok = [r for r in rs if isinstance(r.get('answer'), dict)]
        bad = [r for r in ok if r['planted']]; good = [r for r in ok if not r['planted']]
        caught = [r for r in bad if r['answer'].get('verdict') == 'MISMATCH']
        acc = [r for r in good if r['answer'].get('verdict') == 'MATCH']
        loc = [r for r in caught if r['answer'].get('wrong_event') == r['planted']['index']]
        for r in bad:
            kinds[(model, think, r['planted']['kind'])][1] += 1
            kinds[(model, think, r['planted']['kind'])][0] += r['answer'].get('verdict') == 'MISMATCH'
        print(f'| {model} | {think} | {len(rs)} | {pct(len(caught) + len(acc), len(rs))} | {pct(len(caught), len(bad))} | '
              f'{pct(len(acc), len(good))} | {sum(r["answer"].get("verdict") == "UNSURE" for r in ok)} | '
              f'{pct(len(loc), len(caught))} | {len(rs) - len(ok)} | {statistics.median([r["seconds"] for r in rs]):.0f} | '
              f'{statistics.median([r.get("output_tokens") or 0 for r in rs]):.0f} |')
    if kinds:
        print('\n### Verify, planted errors caught by kind\n')
        print('| model | think | kind | caught |'); print('|---|---|---|---|')
        for (model, think, kind), (a, b) in sorted(kinds.items()):
            print(f'| {model} | {think} | {kind} | {pct(a, b)} |')
    pos = {k: v for k, v in groups.items() if k[1] == 'position'}
    if pos:
        print('\n## Position (one marked notehead -> line or space)\n')
        print('Steps are counted from the bottom line of the staff (0 = bottom line, 1 = first space ...).\n')
        print('| model | think | notes | exact | within one step | line vs space right | on the staff: exact | '
              'outside the staff: exact | failed | median s |')
        print('|---|---|---|---|---|---|---|---|---|---|')
        for (model, task, think), rs in sorted(pos.items()):
            ok = [r for r in rs if isinstance(r.get('answer'), dict) and isinstance(r['answer'].get('steps'), int)]
            ex = [r for r in ok if r['answer']['steps'] == r['reference_steps']]
            near = [r for r in ok if abs(r['answer']['steps'] - r['reference_steps']) <= 1]
            par = [r for r in ok if bool(r['answer'].get('on_line')) == (r['reference_steps'] % 2 == 0)]
            ins = [r for r in rs if 0 <= r['reference_steps'] <= 8]; out = [r for r in rs if not 0 <= r['reference_steps'] <= 8]
            print(f'| {model} | {think} | {len(rs)} | {pct(len(ex), len(rs))} | {pct(len(near), len(rs))} | '
                  f'{pct(len(par), len(rs))} | {pct(sum(r in ex for r in ins), len(ins))} | '
                  f'{pct(sum(r in ex for r in out), len(out))} | {len(rs) - len(ok)} | '
                  f'{statistics.median([r["seconds"] for r in rs]):.0f} |')
            off = defaultdict(int)
            for r in ok:
                off[r['answer']['steps'] - r['reference_steps']] += 1
            print(f'\nAnswer minus reference, {model} think={think}: ' + ', '.join(f'{k:+d}: {v}' for k, v in sorted(off.items())) + '\n')
        print('Guessing the most common position would score about 1 in 6 here; line vs space by chance is 50%.')
    errs = defaultdict(int)
    for r in rows:
        if r.get('error'):
            errs[r['error'][:120]] += 1
    if errs:
        print('\n## Request errors\n')
        for e, n in errs.items():
            print(f'- {n} x {e}')
    extra(groups)


if __name__ == '__main__':
    main()
