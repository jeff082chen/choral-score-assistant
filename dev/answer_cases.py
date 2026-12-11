#!/usr/bin/env python3
"""Score answer.py on a set of answers with known meaning, so that a change of its prompt is judged on all of
them at once and not on the sentence that prompted the change.

usage: answer_cases.py CASES.json [--repo DIR] [--only N]
CASES.json (kept outside the repository: it names the user's scores):
  [{"job": "path/to/job.json", "steps": [{"say": "...", "expect": {"unpitched": ["T"], "timbres": {"S": "violin"},
    "groups": [["A1", "T1", "B1"]], "options": ["tremolos"], "confirmed": false}}]}]
Each sequence starts without answers.json (one that is there is set aside and put back); its steps are said one
after the other. Of "expect" only the keys given are checked: "unpitched" and "options" as sets, "timbres" as the
whole table, "groups" as groups that must exist with exactly these voices, "confirmed" as it is. Whether "unclear"
was empty is counted apart. --repo: the copy of the repository whose pipeline/answer.py is run (default: this one).
"""
import argparse, json, os, subprocess, sys


def check(ans, exp):
    got = dict(unpitched=sorted(i.partition(':')[0] for i in (ans.get('unpitched') or '').split(',') if i),
               timbres=ans.get('timbres') or {}, groups=sorted(sorted(v) for v in (ans.get('groups') or {}).values()),
               options=sorted(ans.get('reading_options') or []), confirmed=bool(ans.get('confirmed')))
    bad = []
    for k, want in exp.items():
        ok = (all(sorted(g) in got['groups'] for g in want) if k == 'groups' else got[k] == want if k in ('timbres', 'confirmed')
              else got[k] == sorted(want))
        if not ok:
            bad.append(f'{k}: wanted {json.dumps(want, ensure_ascii=False)}, got {json.dumps(got[k], ensure_ascii=False)}')
    return bad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cases'); ap.add_argument('--repo', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
    ap.add_argument('--only', type=int)
    a = ap.parse_args()
    cases = json.load(open(a.cases)); base = os.path.dirname(os.path.abspath(a.cases))
    steps = passed = clear = 0
    for n, c in enumerate(cases, 1):
        if a.only and n != a.only:
            continue
        job = os.path.join(base, c['job']); apath = os.path.join(os.path.dirname(job), 'answers.json')
        kept = apath + '.kept'
        if os.path.exists(apath):
            os.replace(apath, kept)
        try:
            for k, s in enumerate(c['steps'], 1):
                r = subprocess.run([sys.executable, os.path.join(a.repo, 'pipeline', 'answer.py'), job, s['say']], capture_output=True, text=True)
                ans = json.load(open(apath)) if os.path.exists(apath) else {}
                bad = [f'exit {r.returncode}: {r.stderr.strip()[-200:]}'] if r.returncode else check(ans, s['expect'])
                steps += 1; passed += not bad; clear += not ans.get('unclear')
                print(f'{n}.{k} {"ok  " if not bad else "FAIL"} {s["say"][:40]!r}' + ''.join(f'\n      {b}' for b in bad)
                      + (f'\n      unclear: {json.dumps(ans.get("unclear"), ensure_ascii=False)}' if ans.get('unclear') else ''), flush=True)
        finally:
            if os.path.exists(apath):
                os.remove(apath)
            if os.path.exists(kept):
                os.replace(kept, apath)
    print(json.dumps(dict(steps=steps, passed=passed, nothing_unclear=clear)))


if __name__ == '__main__':
    main()
