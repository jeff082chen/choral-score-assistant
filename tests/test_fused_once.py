"""An answer that gives a bar a length has the piece fused again for the reply (answer.done_now). run.py takes that fusion for the step that comes
next instead of making it a second time; nothing else ever takes it."""
import json, os, sys
import pytest
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline')]
import answer, fuse, run
from test_forms_take_effect import drawn  # noqa: F401

MADE = ('fused.json', 'decisions.json', 'systems.json')


def work_files(root):
    return {os.path.relpath(os.path.join(d, f), root): open(os.path.join(d, f), 'rb').read() for d, _, fs in os.walk(root / 'work') for f in fs if f != 'steps.json'}


@pytest.fixture
def stage(drawn, capsys, monkeypatch):  # noqa: F811
    """the piece read, and run.py set on its folder; a step that starts a program says so in `started`"""
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); (drawn.root / 'work' / 'steps.json').unlink(missing_ok=True)
    started, real = [], run.subprocess.run
    for k, v in dict(OUT=str(drawn.root), KEEP=True, DRY=None).items():
        monkeypatch.setattr(run, k, v)
    run._SEEN.clear()

    def program(cmd, **k):
        if 'fuse.py' not in cmd[1]:
            return real(cmd, **k)
        started.append(cmd); drawn.step(fuse.main, *cmd[3:]); return type('R', (), dict(returncode=0))
    monkeypatch.setattr(run.subprocess, 'run', program)
    drawn.started = started; drawn.ahead = str(drawn.root / run.AHEAD)
    drawn.fuse = lambda **k: run.step('5 fuse (with the answer)', [sys.executable, fuse.__file__, drawn.job, '--lang', 'eng', '--pages', '1-2'], key='fuse', **k)
    yield drawn
    run.shutil.rmtree(drawn.ahead, ignore_errors=True)


def answered(stage, line):
    stage.step(answer.main, line, '--ahead', stage.ahead, '--lang', 'eng', '--pages', '1-2')


def test_the_fusion_of_the_reply_is_the_one_the_step_would_make(stage, capsys):
    before = work_files(stage.root); answered(stage, 'bar 12 is 3 beats long'); made = {n: open(os.path.join(stage.ahead, n), 'rb').read() for n in MADE}
    now = {k: v for k, v in work_files(stage.root).items() if not k.startswith(run.AHEAD)}
    assert {k: v for k, v in now.items() if k in before and 'given_again' not in k} == {k: v for k, v in before.items() if k in now}          # the reply changes nothing in work/
    capsys.readouterr(); assert stage.fuse() == 0 and len(stage.started) == 1; by_step = capsys.readouterr().out
    assert made == {n: (stage.root / 'work' / n).read_bytes() for n in MADE} and made['fused.json'] != before['work/fused.json']
    assert by_step.endswith(open(os.path.join(stage.ahead, 'said.txt')).read()) and 'systems on' in by_step


def test_the_next_step_takes_it_and_counts_as_run(stage, capsys):
    answered(stage, 'bar 12 is 3 beats long'); made = {n: open(os.path.join(stage.ahead, n), 'rb').read() for n in MADE}; said = open(os.path.join(stage.ahead, 'said.txt')).read()
    capsys.readouterr(); assert stage.fuse(ahead=True) == 0 and stage.started == []; assert capsys.readouterr().out == '== 5 fuse (with the answer)\n' + said
    assert made == {n: (stage.root / 'work' / n).read_bytes() for n in MADE}
    stage.fuse(); assert stage.started == [] and 'skipped' in capsys.readouterr().out          # the record is that of a step that ran


@pytest.mark.parametrize('gone', [*MADE, 'said.txt', None])
def test_where_anything_of_it_is_missing_the_step_runs(stage, gone):
    answered(stage, 'bar 12 is 3 beats long')
    os.remove(os.path.join(stage.ahead, gone)) if gone else run.shutil.rmtree(stage.ahead)
    stage.fuse(ahead=True); assert len(stage.started) == 1 and '"3"' in (stage.root / 'work' / 'fused.json').read_text()


def test_only_an_answer_with_a_new_length_makes_it_and_says_that_it_takes_time(stage, capsys):
    notice = 'The piece is put together again with the length you gave'
    capsys.readouterr(); answered(stage, 'bar 12 note 3 T set G4'); assert notice not in capsys.readouterr().out and not os.path.exists(stage.ahead)
    answered(stage, 'bar 12 is 3 beats long'); out = capsys.readouterr().out; assert out.index(notice) < out.index('Understood from your answer')
    run.shutil.rmtree(stage.ahead); stage.step(answer.main, 'bar 11 is 3 beats long'); assert not os.path.exists(stage.ahead)          # answer.py by itself leaves nothing


@pytest.mark.parametrize('reads_again', [False, True])
def test_the_whole_run_takes_it_once_and_leaves_no_folder(tmp_path, monkeypatch, reads_again):
    """run.py's main with its programs played: answer.py leaves a fusion, and says in one case that the pages are to be read another way"""
    from test_run_steps import _piece as piece, run_once
    out = piece(tmp_path); run_once(out, monkeypatch, ()); fused = (out / 'work' / 'fused.json').read_text(); left = out / 'work' / 'ahead'; left.mkdir(); (left / 'said.txt').write_text('of a run that was broken off'); names = []

    def program(cmd, **k):
        name = os.path.basename(cmd[1]); names.append(name)
        if name == 'answer.py':
            to = cmd[cmd.index('--ahead') + 1]; os.makedirs(to)          # not there any more
            for n in MADE:
                open(os.path.join(to, n), 'w').write(fused if n == 'fused.json' else '{}')
            open(os.path.join(to, 'said.txt'), 'w').write('fused for the reply\n'); (out / 'answers.json').write_text(json.dumps(dict(lengths={'p1.s0.b1': 3}, reading_options=['smallHeads'] if reads_again else [])))
        return type('R', (), dict(returncode=0, stdout='', stderr=''))
    monkeypatch.setattr(run, 'DRY', None); monkeypatch.setattr(run.subprocess, 'run', program); monkeypatch.setattr(sys, 'argv', sys.argv + ['--answer', 'bar 1 is 3 beats long'])
    with pytest.raises(SystemExit):
        run.main()
    after = names[names.index('answer.py') + 1:]
    assert ('fuse.py' in after) == reads_again and 'voices.py' in after and not left.exists()


def test_it_is_said_before_the_work_and_the_work_is_done_with_the_options_of_the_step(stage, monkeypatch):
    import io
    real, at, out = fuse.main, [], io.BytesIO(); monkeypatch.setattr(fuse, 'main', lambda: (at.append((sys.argv[3:], out.getvalue().decode())), real()))
    monkeypatch.setattr(sys, 'stdout', io.TextIOWrapper(out)); answered(stage, 'bar 12 is 3 beats long')
    (args, said), = at; assert args[0] != stage.ahead and args[1:] == ['--lang', 'eng', '--pages', '1-2'] and said.startswith('The piece is put together again')          # not held back in a buffer
