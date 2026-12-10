#!/usr/bin/env python3
"""One table for every model and task of a suite.   usage: summary.py SUITE_DIR [> summary.md]

Columns (the same definitions for every model):
  correct     arbitrate: the choice equals the reference (A, B or NEITHER)
              structure: kinds of all staves and clefs of the voice staves right (treble8 counted as treble)
              transcribe: every event of the bar right (pitch with octave, duration, dots, triplet)
              verify: MATCH for an untouched reference, MISMATCH for one with a planted error
              lyrics: the whole syllable sequence of the staff right (see the per-syllable table below)
  abstained   the model used the answer the task offers for "cannot tell": NEITHER (arbitrate), UNSURE (verify)
  abstained rightly   of the items where abstaining is the right answer (arbitrate: reference NEITHER), how many
  valid       the answer is JSON that satisfies the task's schema (required keys, types, allowed values)
  failed      no answer at all (timeout, HTTP error, empty)
Per-task detail tables: ../reading_probe/report.py on a results file.
"""
import json, os, statistics, sys
from collections import defaultdict
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'reading_probe'))
import probe_lib as C
import run_probe as RP

SCHEMAS = dict(arbitrate=RP.ARBITRATE_SCHEMA, structure=RP.STRUCTURE_SCHEMA, transcribe=C.TRANSCRIBE_SCHEMA,
               verify=C.VERIFY_SCHEMA, lyrics=RP.LYRICS_SCHEMA)
TYPES = dict(object=dict, array=list, string=str, boolean=bool, integer=int, number=(int, float))


def valid(x, schema):
    t = schema.get('type')
    if isinstance(t, list):
        if x is None and 'null' in t:
            return True
        t = next((y for y in t if y != 'null'), None)
    if t and (not isinstance(x, TYPES[t]) or (t in ('integer', 'number') and isinstance(x, bool))):
        return False
    if 'enum' in schema and x not in schema['enum']:
        return False
    if t == 'object':
        if any(k not in x for k in schema.get('required', [])):
            return False
        return all(valid(x[k], s) for k, s in schema.get('properties', {}).items() if k in x)
    if t == 'array' and 'items' in schema:
        return all(valid(y, schema['items']) for y in x)
    return True


def score(r):
    """(correct, abstained, abstaining was right) for one answered row"""
    a = r['answer']; t = r['task']
    if t == 'arbitrate':
        ch = a.get('choice')
        return ch == r['reference_choice'], ch == 'NEITHER', r['reference_choice'] == 'NEITHER'
    if t == 'structure':
        g = r['reference_staves']; s = a.get('staves') or []
        gv = [x['clef'].replace('8', '') for x in g if x['kind'] == 'voice']
        sv = [str(x.get('clef')).replace('8', '') for x in s if isinstance(x, dict) and x.get('kind') == 'voice']
        return ([x.get('kind') for x in s if isinstance(x, dict)] == [x['kind'] for x in g] and sv == gv), False, False
    if t == 'transcribe':
        return bool(C.compare(r['reference'], a.get('events') or [])['exact']), False, False
    if t == 'lyrics':
        return lyr_match(r['reference_syllables'], a.get('syllables') or [])[0] == len(r['reference_syllables']) == len(a.get('syllables') or []), False, False
    if t == 'verify':
        v = a.get('verdict')
        return v == ('MISMATCH' if r.get('planted') else 'MATCH'), v == 'UNSURE', False
    return False, False, False


def lyr_norm(t):
    import re, unicodedata
    return re.sub(r"[^\w']", '', unicodedata.normalize('NFC', str(t)).lower().replace('’', "'")).replace('_', '')


def lyr_match(ref, got):
    """(reference syllables matched in order, reference syllables, answered syllables)"""
    import difflib
    a = [lyr_norm(x) for x in ref]; b = [x for x in (lyr_norm(y) for y in got) if x]
    m = sum(blk.size for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return m, len(a), len(b)


def pct(a, b):
    return f'{100 * a / b:.0f}% ({a}/{b})' if b else 'n/a'


def main():
    suite = sys.argv[1]; res = os.path.join(suite, 'results')
    mpath = os.path.join(res, 'models.json')
    models = json.load(open(mpath)) if os.path.exists(mpath) else {}
    groups = defaultdict(dict)
    for f in sorted(os.listdir(res)):
        if not f.endswith('.jsonl'):
            continue
        for line in open(os.path.join(res, f)):
            r = json.loads(line)
            groups[(r['task'], f[:-6], r['model'], r['think'])][r['id']] = r      # a re-run replaces a failed request
    print('# Model comparison\n')
    print('| task | item set | model | think | items | correct | abstained | abstained rightly | valid | failed | '
          'median s | median output tokens |')
    print('|---|---|---|---|---|---|---|---|---|---|---|---|')
    tot = defaultdict(lambda: defaultdict(int))
    for (task, name, model, think), rs in sorted(groups.items()):
        rs = list(rs.values())
        ans = [r for r in rs if isinstance(r.get('answer'), dict)]
        ok = [r for r in ans if valid(r['answer'], SCHEMAS.get(task, {}))]
        sc = [score(r) for r in ans]
        should = sum(s[2] for s in sc)
        secs = [r['seconds'] for r in rs if r.get('seconds') is not None]
        print(f'| {task} | {name} | {model} | {think} | {len(rs)} | {pct(sum(s[0] for s in sc), len(rs))} | '
              f'{pct(sum(s[1] for s in sc), len(rs))} | {pct(sum(s[1] and s[2] for s in sc), should)} | '
              f'{pct(len(ok), len(rs))} | {len(rs) - len(ans)} | {statistics.median(secs) if secs else 0:.0f} | '
              f'{statistics.median([r.get("output_tokens") or 0 for r in rs]):.0f} |')
        t = tot[(task, model, think)]
        t['n'] += len(rs); t['c'] += sum(s[0] for s in sc); t['v'] += len(ok); t['s'] += sum(secs)
    print('\n## By task, item sets pooled\n')
    print('| task | model | think | items | correct | valid | mean s |'); print('|---|---|---|---|---|---|---|')
    for (task, model, think), t in sorted(tot.items()):
        print(f'| {task} | {model} | {think} | {t["n"]} | {pct(t["c"], t["n"])} | {pct(t["v"], t["n"])} | {t["s"] / max(1, t["n"]):.0f} |')
    ly = {k: v for k, v in groups.items() if k[0] == 'lyrics'}
    if ly:
        print('\n## Lyrics, per syllable\n')
        print('A reference syllable counts as read when the same text appears at the matching place of the answered '
              'sequence (longest common subsequence after normalising case and punctuation).\n')
        print('| item set | model | think | reference syllables | read | answered syllables | of which not in the reference |')
        print('|---|---|---|---|---|---|---|')
        for (task, name, model, think), rs in sorted(ly.items()):
            m = n = g = 0
            for r in rs.values():
                x = lyr_match(r['reference_syllables'], (r.get('answer') or {}).get('syllables') or [] if isinstance(r.get('answer'), dict) else [])
                m += x[0]; n += x[1]; g += x[2]
            print(f'| {name} | {model} | {think} | {n} | {pct(m, n)} | {g} | {pct(g - m, g)} |')
    if models:
        print('\n## Models\n')
        print('| model | parameters | quantisation | memory while loaded (GB) | of which on GPU (GB) |'); print('|---|---|---|---|---|')
        for m, d in sorted(models.items()):
            det = d.get('details') or {}
            print(f'| {m} | {det.get("parameter_size", "")} | {det.get("quantization_level", "")} | {d.get("memory_gb")} | {d.get("gpu_gb")} |')
    print('\nThe percentages of small item sets move by several points per item; read them with the counts.')


if __name__ == '__main__':
    main()
