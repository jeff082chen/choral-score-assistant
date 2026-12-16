"""Stage 1 (a): the pipeline runs without the old skill (skill/) and without the benchmarks: no module they hold is
loaded when any module of the pipeline is imported."""
import glob, json, os, subprocess, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def test_importing_the_pipeline_loads_nothing_from_skill_or_benchmarks():
    names = sorted(os.path.basename(p)[:-3] for p in glob.glob(os.path.join(ROOT, 'pipeline', '*.py')))
    code = ('import json, sys\nsys.path.insert(0, %r)\nfor n in %r:\n    __import__(n)\n'
            'print(json.dumps(sorted(getattr(m, "__file__", None) or "" for m in list(sys.modules.values()))))'
            % (os.path.join(ROOT, 'pipeline'), names))
    r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, cwd=os.path.join(ROOT, 'pipeline'))
    assert r.returncode == 0, r.stderr[-2000:]
    files = [os.path.abspath(f) for f in json.loads(r.stdout.strip().splitlines()[-1]) if f]
    old = [f for f in files if f.startswith(os.path.join(ROOT, 'skill') + os.sep) or f.startswith(os.path.join(ROOT, 'benchmarks') + os.sep)]
    assert not old, old


def test_no_import_in_the_pipeline_names_a_module_of_skill_or_benchmarks():
    """imports inside functions too, which importing the modules does not run"""
    import ast
    here = {os.path.basename(p)[:-3] for p in glob.glob(os.path.join(ROOT, 'pipeline', '*.py'))}
    old = {os.path.basename(p)[:-3] for d in ('skill/scripts', 'benchmarks/*') for p in glob.glob(os.path.join(ROOT, d, '*.py'))}
    bad = []
    for p in sorted(glob.glob(os.path.join(ROOT, 'pipeline', '*.py'))):
        for n in ast.walk(ast.parse(open(p).read())):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) and n.module and not n.level else []
            bad += [f'{os.path.basename(p)}:{n.lineno} {m}' for m in mods if m.split('.')[0] in old - here]
        bad += [f'{os.path.basename(p)}: path {s}' for s in ("'skill'", "'benchmarks'") if s in open(p).read()]
    assert not bad, bad


def test_the_review_list_loads_neither_arbitration_nor_old_modules():
    """review.py takes the crop from page_image; arbitration (and with it the model client) is not loaded"""
    code = ('import json, sys\nsys.path.insert(0, %r)\nimport review\n'
            'print(json.dumps(sorted([n for n in sys.modules] + [getattr(m, "__file__", None) or "" for m in list(sys.modules.values())])))'
            % os.path.join(ROOT, 'pipeline'))
    r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, cwd=os.path.join(ROOT, 'pipeline'))
    assert r.returncode == 0, r.stderr[-2000:]
    loaded = json.loads(r.stdout.strip().splitlines()[-1])
    assert 'arbitrate' not in loaded and 'arbitrate_prompt' not in loaded
    assert not [f for f in loaded if f.startswith(os.path.join(ROOT, 'skill') + os.sep) or f.startswith(os.path.join(ROOT, 'benchmarks') + os.sep)]
