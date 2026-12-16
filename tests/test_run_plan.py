"""Stage 1 (d), before run.py is rewritten as a table of steps: which steps run.py runs, with which arguments, in
each case that changes them. The lists in tests/data/run_plans.json were taken from run.py as it was before the
rewrite (python tests/test_run_plan.py writes them anew); the rewrite must give the same lists.

A step is not run: run.DRY is given each step instead, and plays the part of those steps whose result decides what
comes next (the answer that names notation to look for)."""
import json, os, sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
EXPECTED = os.path.join(HERE, 'data', 'run_plans.json')

# name -> (command line after run.py PDF OUT, what the output folder holds, the model server answers,
#          what the answer step writes into answers.json)
CASES = {
    'first run, waits for the user': ([], {}, False, None),
    'with --go, no model': (['--go'], {}, False, None),
    'with --go and the model': (['--go'], {}, True, None),
    'with --no-model': (['--go', '--no-model'], {}, True, None),
    'confirmed in answers.json': ([], {'answers': dict(confirmed=True)}, False, None),
    'straightened pages': (['--go'], {'rect': True}, False, None),
    'cross noteheads': (['--go'], {'crosses': True}, False, None),
    'cross noteheads already looked for': (['--go'], {'crosses': True, 'answers': dict(reading_options=['crossHeads'])}, False, None),
    'reading options in answers.json': (['--go'], {'answers': dict(reading_options=['smallHeads', 'crossHeads'])}, False, None),
    'answer that names voices': (['--answer', 'S A T B', '--go'], {}, True, dict(confirmed=True)),
    'answer that names notation to look for': (['--answer', 'look for small notes'], {}, True,
                                                dict(reading_options=['smallHeads'])),
    'tempo on the command line': (['--go', '--tempo', '84'], {}, False, None),
    'tempo in the answer': (['--go'], {'answers': dict(settings=dict(tempo=72))}, False, None),
    'command line tempo wins': (['--go', '--tempo', '84'], {'answers': dict(settings=dict(tempo=72))}, False, None),
    'export options': (['--go', '--soundfont', 'sf.sf2', '--unpitched', 'T2:1-8', '--programs', 'S=52', '--program', '19'],
                       {}, False, None),
    'lyrics read, no model': (['--go'], {'lyrics': True}, False, None),
    'romanise asked, guide read': (['--go', '--romanise'], {'guide_read': True}, True, None),
    'romanise in the answer': (['--go'], {'guide_read': True, 'answers': dict(settings=dict(romanise='on'))}, True, None),
    'romanise off in the answer': (['--go', '--romanise'], {'guide_read': True, 'answers': dict(settings=dict(romanise='off'))}, True, None),
    'note names in the answer': (['--go'], {'answers': dict(settings=dict(note_names='movable'))}, False, None),
    'no note names': (['--go', '--names', 'none'], {}, False, None),
    'other model and host': (['--go', '--model', 'm:1', '--host', 'http://h:1', '--lang', 'chi_tra', '--jobs', '4'], {}, True, None),
}


def _folder(out, has):
    work = out / 'work'; (work / 'rect').mkdir(parents=True); (out / 'out').mkdir()
    bar = dict(unpitched=True) if has.get('crosses') else {}
    json.dump(dict(systems=[dict(page=1, staves=[dict(bars=[bar])]), dict(page=3, staves=[dict(bars=[bar])])]),
              open(work / 'fused.json', 'w'))
    json.dump(dict(voices=['S', 'A']), open(work / 'voices.json', 'w'))
    if has.get('rect'):
        (work / 'rect' / 'p-001.png').write_bytes(b'')
    for k in ('lyrics', 'guide_read'):
        if has.get(k):
            json.dump({}, open(work / f'{k}.json', 'w'))
    if has.get('answers'):
        json.dump(has['answers'], open(out / 'answers.json', 'w'))
    (out / 'out' / 'questions.md').write_text('')


def plan(tmp, args, has, model_up, answer_writes, monkeypatch):
    """-> [(step, its arguments)] with the folders and the interpreter written as OUT, PIPE and PY, and the exit code"""
    import run, urllib.request
    out = tmp / 'piece'
    _folder(out, has)
    steps = []

    def dry(name, cmd):
        steps.append([name, [x.replace(str(out), 'OUT').replace(os.path.dirname(os.path.abspath(run.__file__)), 'PIPE')
                             .replace(sys.executable, 'PY') for x in cmd]])
        if name == '6a answer' and answer_writes is not None:
            json.dump(answer_writes, open(out / 'answers.json', 'w'))
        return 0

    def urlopen(url, timeout=None):
        if not model_up:
            raise OSError('no server')
        class R:
            def read(self):
                return b'{}'
        return R()
    monkeypatch.setattr(run, 'DRY', dry)
    monkeypatch.setattr(urllib.request, 'urlopen', urlopen)
    monkeypatch.setattr(run.shutil, 'which', lambda name: None)
    monkeypatch.delenv('CSA_HOMR', raising=False); monkeypatch.delenv('CSA_TWBLG', raising=False); monkeypatch.delenv('CSA_HAKKA', raising=False)
    monkeypatch.setattr(sys, 'argv', ['run.py', str(tmp / 'score.pdf'), str(out), '--pages', '1-3'] + args)
    code = 0
    try:
        run.main()
    except SystemExit as e:
        code = e.code
    return dict(steps=steps, exit=code)


@pytest.mark.parametrize('name', sorted(CASES))
def test_run_plan_is_as_before(name, tmp_path, monkeypatch):
    expected = json.load(open(EXPECTED))
    assert plan(tmp_path, *CASES[name], monkeypatch) == expected[name]


def test_every_case_has_an_expectation():
    assert sorted(json.load(open(EXPECTED))) == sorted(CASES)


if __name__ == '__main__':          # writes the expectations from run.py as it is now
    import tempfile, pathlib
    mp = pytest.MonkeyPatch()
    res = {}
    for name in sorted(CASES):
        with tempfile.TemporaryDirectory() as d:
            res[name] = plan(pathlib.Path(d), *CASES[name], mp)
            mp.undo()
    json.dump(res, open(EXPECTED, 'w'), indent=1, ensure_ascii=False)
    print(f'{len(res)} cases -> {EXPECTED}')
