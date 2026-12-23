"""An output folder belongs to one score: run.py stops where the PDF given is not the one whose results the folder
holds, as every step reads the copy in the folder. The content is compared, not the name or the time."""
import json, os, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
import run  # noqa: E402

A, B = b'%PDF one score', b'%PDF another score'


def go(monkeypatch, *args):
    """runs run.py as far as its first step -> the names of the steps that began"""
    began = []

    class Began(Exception):
        pass

    def step(name, *x, **k):
        began.append(name)
        raise Began
    monkeypatch.setattr(run, 'DRY', None)
    monkeypatch.setattr(run, 'step', step)
    import tools
    monkeypatch.setattr(tools, 'block', lambda *x: '')
    monkeypatch.setattr(sys, 'argv', ['run.py'] + [str(x) for x in args])
    try:
        run.main()
    except Began:
        pass
    return began


@pytest.fixture
def two(tmp_path):
    (tmp_path / 'a.pdf').write_bytes(A); (tmp_path / 'b.pdf').write_bytes(B)
    return tmp_path


def content(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob('*') if p.is_file()}


@pytest.mark.parametrize('first, then', [(['--pages', '1'], ['--pages', '1']), ([], []), ([], ['--pages', '1']), (['--pages', '1'], [])])
def test_another_pdf_stops_before_any_step_and_names_both(two, monkeypatch, first, then):
    out = two / 'out'
    assert go(monkeypatch, two / 'a.pdf', out, *first)
    was = content(out)
    with pytest.raises(SystemExit) as e:
        go(monkeypatch, two / 'b.pdf', out, *then)
    said = str(e.value.code)
    held = next(p for p in out.rglob('score.pdf'))
    for f in (held, two / 'b.pdf'):
        assert str(f) in said and run.file_digest(str(f))[:12] in said and f'{f.stat().st_size} bytes' in said
    assert '--start-over' in said and 'another folder' in said
    assert content(out) == was                          # nothing written, nothing taken away


def test_the_same_content_under_another_name_and_time_goes_on(two, monkeypatch):
    out = two / 'out'
    go(monkeypatch, two / 'a.pdf', out, '--pages', '1')
    (two / 'renamed.pdf').write_bytes(A); os.utime(two / 'renamed.pdf', (1, 1))
    assert go(monkeypatch, two / 'renamed.pdf', out, '--pages', '1') == ['1 render']


def test_another_pdf_of_the_same_name_time_and_size_stops(two, monkeypatch):
    out = two / 'out'
    go(monkeypatch, two / 'a.pdf', out, '--pages', '1')
    st = os.stat(two / 'a.pdf')
    (two / 'a.pdf').write_bytes(A[::-1]); os.utime(two / 'a.pdf', ns=(st.st_atime_ns, st.st_mtime_ns))
    with pytest.raises(SystemExit, match='another PDF'):
        go(monkeypatch, two / 'a.pdf', out, '--pages', '1')


def test_a_pdf_that_is_not_there_is_said_where_the_folder_has_results(two, monkeypatch):
    out = two / 'out'
    go(monkeypatch, two / 'a.pdf', out, '--pages', '1')
    with pytest.raises(SystemExit, match='PDF not found'):
        go(monkeypatch, two / 'mistyped.pdf', out, '--pages', '1')
    assert go(monkeypatch, out / 'score.pdf', out, '--pages', '1') == ['1 render']      # as the message says to


def test_the_pdf_job_json_names_is_the_one_compared(two, monkeypatch):
    out = two / 'out'; out.mkdir()
    (out / 'job.json').write_text(json.dumps(dict(pdf=str(two / 'a.pdf'))))
    with pytest.raises(SystemExit, match='another PDF'):
        go(monkeypatch, two / 'b.pdf', out, '--pages', '1')


def test_a_dry_run_stops_too(two, monkeypatch):
    out = two / 'out'
    go(monkeypatch, two / 'a.pdf', out, '--pages', '1')
    with pytest.raises(SystemExit, match='another PDF'):
        go(monkeypatch, two / 'b.pdf', out, '--pages', '1', '--dry-run')


@pytest.mark.parametrize('pages', [['--pages', '1'], []])
def test_start_over_sets_the_folder_aside_whole_and_begins_anew(two, monkeypatch, pages):
    out = two / 'out'
    go(monkeypatch, two / 'a.pdf', out, *pages)
    (out / 'answers.json').write_text('{"settings": {"tempo": 60}}')
    was = content(out)
    assert go(monkeypatch, two / 'b.pdf', out, '--start-over', *pages)
    assert content(two / 'out-earlier-1') == was
    assert next(p for p in out.rglob('score.pdf')).read_bytes() == B and not (out / 'answers.json').exists()
    go(monkeypatch, two / 'a.pdf', str(out) + '/', '--start-over', *pages)       # a second time, and with a slash at the end
    assert content(two / 'out-earlier-1') == was and next(p for p in (two / 'out-earlier-2').rglob('score.pdf')).read_bytes() == B


def test_start_over_moves_nothing_it_should_not(two, monkeypatch):
    out = two / 'out'
    go(monkeypatch, two / 'a.pdf', out, '--pages', '1')
    (out / 'b.pdf').write_bytes(B)
    mine = two / 'mine'; mine.mkdir(); (mine / 'letter.txt').write_text('x')
    for args, why in (((out / 'b.pdf', out), 'Copy it out'), ((two / 'mistyped.pdf', out), 'PDF not found'),
                      ((two / 'b.pdf', out, '--dry-run'), 'give one of the two'), ((two / 'b.pdf', mine), 'holds none')):
        with pytest.raises(SystemExit, match=why):
            go(monkeypatch, *args, '--pages', '1', '--start-over')
    assert out.is_dir() and mine.is_dir() and not list(two.glob('*-earlier-*'))
    assert go(monkeypatch, two / 'a.pdf', two / 'new', '--pages', '1', '--start-over') == ['1 render']      # nothing there: as without it


def test_a_copy_broken_off_leaves_no_score_pdf(two, monkeypatch):
    out = two / 'out'

    def broken(src, to):
        open(to, 'wb').write(A[:4])
        raise OSError('no space left')
    with monkeypatch.context() as m:
        m.setattr(run.shutil, 'copy', broken)
        with pytest.raises(OSError):
            go(m, two / 'a.pdf', out, '--pages', '1')
    assert go(monkeypatch, two / 'a.pdf', out, '--pages', '1') == ['1 render']


def test_the_runs_of_the_pieces_do_not_start_over():
    import argparse
    a = argparse.Namespace(pdf='s.pdf', out='o', model='m', host='h', lang='eng', program='0', jobs=2, names=None, romanise=False, go=False,
                           tempo=None, homr=None, soundfont=None, unpitched=None, programs=None, no_model=False, start_over=True)
    assert '--start-over' not in run.of_piece(a, dict(slug='01', first=1, last=2))
