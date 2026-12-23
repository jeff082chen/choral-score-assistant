"""Stage 1 (d), before run.py is rewritten as a table of steps: which steps run.py runs, with which arguments, exit
codes it accepts and environment it adds, in each case that changes them, and what it does when a step fails. The
lists in tests/data/run_plans.json were taken from run.py as it was before the rewrite (python
tests/test_run_plan.py writes them anew); the rewrite must give the same lists.

No step is run: run.DRY is given each step instead. It gives the exit code the case sets for the step (0 otherwise),
or raises what the case says, and plays the part of those steps whose result decides what comes next (the answer
step writes answers.json, the step that finds the pieces writes pieces.json). Nothing is kept in work/steps.json, so
no step is skipped as unchanged: these are the steps of a run in a folder where none ran before (test_run_steps.py
tests the skipping)."""
import json, os, sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
EXPECTED = os.path.join(HERE, 'data', 'run_plans.json')

TWO_PIECES = dict(pieces=[dict(index=1, first=1, last=2, slug='01-a', title='A'), dict(index=2, first=3, last=5, slug='02-b', title=None)],
                  notes=['page 6: no music'])


def case(args=(), has=None, model=False, answer=None, codes=None, env=None, pages='1-3'):
    """args: after run.py PDF OUT; has: what the output folder holds; model: the server answers; answer: what the
    answer step writes into answers.json; codes: {step: exit code, or an exception to raise}; env: variables set"""
    return dict(args=list(args), has=has or {}, model=model, answer=answer, codes=codes or {}, env=env or {}, pages=pages)


CASES = {
    'first run, waits for the user': case(),
    'with --go, no model': case(['--go']),
    'with --go and the model': case(['--go'], model=True),
    'with --no-model': case(['--go', '--no-model'], model=True),
    'confirmed in answers.json': case(has={'answers': dict(confirmed=True)}),
    'straightened pages': case(['--go'], has={'rect': True}),
    'cross noteheads': case(['--go'], has={'crosses': True}),
    'cross noteheads already looked for': case(['--go'], has={'crosses': True, 'answers': dict(reading_options=['crossHeads'])}),
    'reading options in answers.json': case(['--go'], has={'answers': dict(reading_options=['smallHeads', 'crossHeads'])}),
    'answer that names voices': case(['--answer', 'S A T B', '--go'], model=True, answer=dict(confirmed=True)),
    'answer that names notation to look for': case(['--answer', 'look for small notes'], model=True,
                                                   answer=dict(reading_options=['smallHeads'])),
    'answer that names notation to look for, with --go': case(['--answer', 'look for small notes', '--go'], model=True,
                                                              answer=dict(reading_options=['smallHeads'])),
    'answer while the model server is down': case(['--answer', 'S A T B', '--go'], answer=dict(confirmed=True)),
    'tempo on the command line': case(['--go', '--tempo', '84']),
    'tempo in the answer': case(['--go'], has={'answers': dict(settings=dict(tempo=72))}),
    'command line tempo wins': case(['--go', '--tempo', '84'], has={'answers': dict(settings=dict(tempo=72))}),
    'export options': case(['--go', '--soundfont', 'sf.sf2', '--unpitched', 'T2:1-8', '--programs', 'S=52', '--program', '19']),
    'homr named': case(['--go', '--homr', '/opt/homr/bin/homr']),
    'homr from the environment': case(['--go'], env={'CSA_HOMR': '/env/homr'}),
    'lyrics read, no model': case(['--go'], has={'lyrics': True}),
    'language of the lyrics in the answers': case(['--go'], has={'answers': dict(settings=dict(lyrics_language='客語'))}),
    'language of the lyrics in this answer': case(['--answer', 'the lyrics are Japanese', '--go'], model=True, answer=dict(settings=dict(lyrics_language='Japanese'))),
    'language in the answers and another on the command line': case(['--go', '--lang', 'deu'], has={'answers': dict(settings=dict(lyrics_language='French'))}),
    'romanise asked, guide read': case(['--go', '--romanise'], has={'guide_read': True}, model=True),
    'romanise asked, no guide read': case(['--go', '--romanise'], model=True),
    'romanise by a dictionary in the environment': case(['--go'], has={'guide_read': True}, model=True, env={'CSA_TWBLG': '/d/twblg'}),
    'romanise by the Hakka dictionary': case(['--go'], has={'guide_read': True}, model=True, env={'CSA_HAKKA': '/d/hakka'}),
    'romanise in the answer': case(['--go'], has={'guide_read': True, 'answers': dict(settings=dict(romanise='on'))}, model=True),
    'romanise off in the answer': case(['--go', '--romanise'], has={'guide_read': True, 'answers': dict(settings=dict(romanise='off'))}, model=True),
    'note names in the answer': case(['--go'], has={'answers': dict(settings=dict(note_names='movable'))}),
    'no note names': case(['--go', '--names', 'none']),
    'other model and host': case(['--go', '--model', 'm:1', '--host', 'http://h:1', '--lang', 'chi_tra', '--jobs', '4'], model=True),
    # what a step's failure does
    'fuse fails: the run stops': case(['--go'], codes={'5 fuse': 1}),
    'audiveris cannot read a page: the run goes on': case(['--go'], codes={'3 audiveris': 1, '4 homr': 1}),
    'questions asked: the run goes on with --go': case(['--go'], codes={'6b questions': 3}),
    'lyrics and the guide fail: the run goes on': case(['--go'], has={'lyrics': True}, codes={'9 lyrics': 2, '10 lyric guide': 1}),
    'note names fail for a voice: the run goes on': case(['--go'], codes={'11 note names S': 1}),
    'export fails: the run stops': case(['--go'], codes={'8 export': 1}),
    'grace check fails: the run stops': case(['--go'], model=True, codes={'7 grace check': 1}),
    # known: any exception in the arbitration step is taken for 'no server' and skipped (kept as it is; see the log)
    'grace check raises: taken for no server': case(['--go'], model=True, codes={'7 grace check': RuntimeError('broken')}),
    # the whole PDF
    'whole PDF, pieces found': case(['--go', '--tempo', '90', '--romanise', '--no-model', '--names', 'jianpu', '--homr', 'h',
                                     '--soundfont', 's', '--unpitched', 'T2', '--programs', 'S=52'], pages=None),
    'whole PDF, plain': case([], pages=None),
    'whole PDF, language on the command line': case(['--lang', 'deu'], pages=None),
    'whole PDF, an answer': case(['--answer', 'piece 1 is Latin'], pages=None),
    'whole PDF, the language is open': case([], pages=None, codes={'0e ask for the language of the words': 3}),
    'whole PDF, the language is open, with --go': case(['--go'], pages=None, codes={'0e ask for the language of the words': 3}),
    'whole PDF, the language is open and a piece fails': case([], pages=None, codes={'0e ask for the language of the words': 3, 'piece 1': 1}),
    'whole PDF, one piece, an answer': case(['--answer', 'the lyrics are Latin'], pages=None, has={'one_piece': True}),
    'whole PDF, a piece waits and one fails': case([], pages=None, codes={'piece 1': 3, 'piece 2': 1}),
    'whole PDF, a piece without its audio': case([], pages=None, codes={'piece 2': 4}),
    'whole PDF, a piece without its audio and one fails': case([], pages=None, codes={'piece 1': 1, 'piece 2': 4}),
    'whole PDF, no music': case([], pages=None, has={'no_pieces': True}),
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


def plan(tmp, c, monkeypatch):
    """-> dict(steps=[[step, its arguments, exit codes it accepts, environment it adds]], exit=..., output=...)
    with the folders and the interpreter written as OUT, PIPE and PY"""
    import run, urllib.request
    out = tmp / 'piece'
    _folder(out, c['has'])
    pipe = os.path.dirname(os.path.abspath(run.__file__))
    name_of = lambda x: str(x).replace(str(out), 'OUT').replace(str(tmp), 'TMP').replace(pipe, 'PIPE').replace(sys.executable, 'PY')
    steps = []
    base = dict(os.environ)
    for k in ('CSA_HOMR', 'CSA_TWBLG', 'CSA_HAKKA'):
        monkeypatch.delenv(k, raising=False); base.pop(k, None)
    for k, v in c['env'].items():
        monkeypatch.setenv(k, v)

    def dry(name, cmd, env, ok_codes):
        ok = 'any' if ok_codes == range(256) else list(ok_codes)
        extra = sorted([k, name_of(v)] for k, v in (env or {}).items() if base.get(k) != v)
        steps.append([name, [name_of(x) for x in cmd], ok, extra])
        if name == '6a answer' and c['answer'] is not None:
            json.dump(c['answer'], open(out / 'answers.json', 'w'))
        if name == '0c find the pieces':
            os.makedirs(out / '_scan' / 'work', exist_ok=True)
            json.dump(dict(pieces=[], notes=[]) if c['has'].get('no_pieces') else dict(TWO_PIECES, pieces=TWO_PIECES['pieces'][:1]) if c['has'].get('one_piece') else TWO_PIECES,
                      open(out / '_scan' / 'work' / 'pieces.json', 'w'))
        code = c['codes'].get(name, 0)
        if isinstance(code, Exception):
            raise code
        return code

    def urlopen(url, timeout=None):
        if not c['model']:
            raise OSError('no server')
        class R:
            def read(self):
                return b'{}'
        return R()
    monkeypatch.setattr(run, 'DRY', dry)
    monkeypatch.setattr(run, 'RECORD', False)       # no work/steps.json: every step as if never run (the skips: test_run_steps.py)
    monkeypatch.setattr(urllib.request, 'urlopen', urlopen)
    monkeypatch.setattr(run.shutil, 'which', lambda name: None)
    monkeypatch.setattr(sys, 'argv', ['run.py', str(tmp / 'score.pdf'), str(out)] + (['--pages', c['pages']] if c['pages'] else []) + c['args'])
    code = 0
    import io, contextlib
    printed = io.StringIO()
    try:
        with contextlib.redirect_stdout(printed):
            run.main()
    except SystemExit as e:
        code = e.code
    lines = [name_of(x) for x in printed.getvalue().splitlines() if not x.startswith('== ') or 'skipped' in x]
    return dict(steps=steps, exit=name_of(code) if isinstance(code, str) else code, output=lines)


def _case(name):
    c = dict(CASES[name]); c['codes'] = {k: (repr(v) if isinstance(v, Exception) else v) for k, v in c['codes'].items()}
    return c


@pytest.mark.parametrize('name', sorted(CASES))
def test_run_plan_is_as_before(name, tmp_path, monkeypatch):
    expected = json.load(open(EXPECTED))
    assert plan(tmp_path, CASES[name], monkeypatch) == expected[name]


def test_every_case_has_an_expectation():
    assert sorted(json.load(open(EXPECTED))) == sorted(CASES)


def test_dry_run_without_an_earlier_run_says_so(tmp_path):
    import subprocess
    r = subprocess.run([sys.executable, os.path.join(HERE, '..', 'pipeline', 'run.py'), str(tmp_path / 'x.pdf'), str(tmp_path / 'o'),
                        '--pages', '1-2', '--dry-run'], capture_output=True, text=True)
    assert r.returncode == 1 and 'results of an earlier run' in r.stderr and 'Traceback' not in r.stderr
    assert not os.path.exists(tmp_path / 'o')


if __name__ == '__main__':          # writes the expectations from run.py as it is now
    import tempfile, pathlib
    mp = pytest.MonkeyPatch()
    res = {}
    for name in sorted(CASES):
        with tempfile.TemporaryDirectory() as d:
            res[name] = plan(pathlib.Path(d), CASES[name], mp)
            mp.undo()
    json.dump(res, open(EXPECTED, 'w'), indent=1, ensure_ascii=False)
    print(f'{len(res)} cases -> {EXPECTED}')
