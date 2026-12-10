#!/usr/bin/env python3
"""Run every item set of a suite folder against several local models with one command.

usage: run_suite.py SUITE_DIR --models qwen3.8:27b-q4_K_M,openbmb/minicpm-v4.7:35b-a3b-q4_K_M
                    [--think false,low] [--limit 60] [--limit-think 15] [--host http://localhost:11434]

SUITE_DIR holds item folders (items.json + images/) made by build_from_job.py or the older builders:
arb_* (task arbitrate), structure* (task structure), bars_* (tasks transcribe and verify).
Every (model, think level, item, task) is one stateless request through ../reading_probe/run_probe.py, so all models
get the same prompts, the same images and the same scoring. Answers go to SUITE_DIR/results/<item folder>.jsonl
(finished requests are skipped on a re-run). --limit-think caps the items per set for think levels other than
false, which take about ten times longer. After a model's first set its memory use is read from Ollama
(/api/ps) into SUITE_DIR/results/models.json. Summarise with summary.py.
"""
import argparse, json, os, subprocess, sys, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
PROBE = os.path.join(HERE, '..', 'reading_probe', 'run_probe.py')


def get(host, path, body=None):
    req = urllib.request.Request(host.rstrip('/') + path, json.dumps(body).encode() if body else None,
                                 {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('suite'); ap.add_argument('--models', required=True); ap.add_argument('--think', default='false,low')
    ap.add_argument('--limit', type=int, default=60); ap.add_argument('--limit-think', type=int, default=15)
    ap.add_argument('--host', default='http://localhost:11434'); ap.add_argument('--sets', help='only these item folders')
    ap.add_argument('--num-predict-think', type=int, default=6000)
    a = ap.parse_args()
    res = os.path.join(a.suite, 'results'); os.makedirs(res, exist_ok=True)
    sets = sorted(d for d in os.listdir(a.suite) if os.path.exists(os.path.join(a.suite, d, 'items.json')))
    if a.sets:
        sets = [d for d in sets if d in a.sets.split(',')]
    mpath = os.path.join(res, 'models.json')
    models = json.load(open(mpath)) if os.path.exists(mpath) else {}
    for model in a.models.split(','):
        for think in a.think.split(','):
            for k, d in enumerate(sets):
                cmd = [sys.executable, PROBE, os.path.join(a.suite, d), '--model', model, '--think', think,
                       '--limit', str(a.limit if think == 'false' else a.limit_think), '--host', a.host,
                       '--out', os.path.join(res, d + '.jsonl'),
                       '--num-predict', str(1500 if think == 'false' else a.num_predict_think)]
                if d.startswith('bars'):
                    cmd += ['--tasks', 'transcribe,verify']
                print('####', model, 'think=' + think, d, flush=True)
                rc = subprocess.run(cmd).returncode
                if rc:
                    print(f'#### {model} think={think} {d}: stopped ({rc}); going on with the next model', flush=True)
                    break
                if k == 0:
                    try:
                        ps = next((m for m in get(a.host, '/api/ps')['models'] if m['name'] == model or m['model'] == model), None)
                        show = get(a.host, '/api/show', dict(model=model))
                        models.setdefault(model, {}).update(
                            memory_gb=round(ps['size'] / 1e9, 1) if ps else None,
                            gpu_gb=round(ps.get('size_vram', 0) / 1e9, 1) if ps else None,
                            details=show.get('details'), capabilities=show.get('capabilities'))
                        json.dump(models, open(mpath, 'w'), indent=1)
                    except Exception as e:
                        print('could not read model memory:', e)


if __name__ == '__main__':
    main()
