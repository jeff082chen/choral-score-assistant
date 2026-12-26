"""dev/mutate.py: a change the tests let pass is told, and the tree itself is never touched."""
import os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dev'))
import mutate  # noqa: E402

CODE = 'def f(x):\n    y = x + 1\n    return y if x < 9 else 0\n'


@pytest.fixture
def tree(tmp_path):
    (tmp_path / 'm.py').write_text(CODE); (tmp_path / 'test_m.py').write_text('import m\n\n\ndef test_it():\n    assert m.f(1) == 2\n'); return tmp_path


def test_only_what_the_tests_let_pass_comes_back(tree, capsys):
    a, b = ['m.py', 'x + 1', 'x + 2'], ['m.py', 'x < 9', 'x < 8']
    assert mutate.main([a, b, a], ['test_m.py'], str(tree)) == [b]          # each change by itself: the last is noticed as the first was
    assert [l.split(' |')[0] for l in capsys.readouterr().out.splitlines()] == ['noticed', 'NOT NOTICED', 'noticed'] and (tree / 'm.py').read_text() == CODE


@pytest.mark.parametrize('kept', ['beside the source', 'in a folder of its own', 'by a test'])
def test_a_change_of_the_same_size_in_the_same_second_is_run(tree, monkeypatch, tmp_path_factory, kept):
    """Python tells by time and size alone whether a compiled file is that of the source: every file here has the same time"""
    monkeypatch.delenv('PYTHONDONTWRITEBYTECODE', raising=False); monkeypatch.delenv('PYTHONPYCACHEPREFIX', raising=False)
    if kept == 'in a folder of its own':
        monkeypatch.setenv('PYTHONPYCACHEPREFIX', str(tmp_path_factory.mktemp('compiled')))
    if kept == 'by a test':
        with open(tree / 'test_m.py', 'a') as f:
            f.write('\n\ndef test_first():\n    pass\n\n\nimport py_compile\npy_compile.compile(m.__file__)\n')
    run = mutate.passes

    def at_one_time(root, tests):
        for d, _, fs in os.walk(root):
            for f in fs:
                if f.endswith('.py'):
                    os.utime(os.path.join(d, f), (10 ** 9, 10 ** 9))
        return run(root, tests)
    monkeypatch.setattr(mutate, 'passes', at_one_time)
    a, b = ['m.py', 'x + 1', 'x + 2'], ['m.py', 'x < 9', 'x < 8']
    assert mutate.main([a, b, a, b], ['test_m.py'], str(tree)) == [b, b]


@pytest.mark.parametrize('change, tests, says', [
    (['m.py', 'z', 'q'], ['test_m.py'], 'found 0 times'), (['m.py', 'x', 'q'], ['test_m.py'], 'not once'), (['m.py', 'x + 1', 'x'], ['test_none.py'], 'did not run')])
def test_a_change_or_a_test_that_is_not_there_is_an_error(tree, change, tests, says):
    with pytest.raises(SystemExit) as e:
        mutate.main([change], tests, str(tree))
    assert says in str(e.value)


def test_tests_that_fail_already_say_nothing(tree):
    (tree / 'm.py').write_text(CODE.replace('+ 1', '+ 5'))
    with pytest.raises(SystemExit, match='without any change'):
        mutate.main([], ['test_m.py'], str(tree))
