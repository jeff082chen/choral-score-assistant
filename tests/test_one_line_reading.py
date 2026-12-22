"""One-line (percussion) staves are read in a reading of their own (omr.py run --one-line, work/omr/audiveris-lines),
for percussion.py alone: the reading every other step uses is made without that switch."""
import json, os, sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import omr, percussion, readings, review  # noqa: E402


@pytest.fixture
def job(tmp_path, monkeypatch):
    """three pages, of which page 2 has a one-line staff; run(*args) -> the pages read, each with its folder and the
    switch, and status.json of the reading"""
    w = tmp_path / 'work'; (w / 'pages').mkdir(parents=True)
    (w / 'page_info.json').write_text(json.dumps({'_pdf': dict(pages=3)}))
    (w / 'staves.json').write_text(json.dumps({str(p): [dict(page=p)] for p in (1, 2, 3)}))
    for p in (1, 2, 3):
        (w / 'pages' / f'p-{p:03d}.png').write_bytes(b'')
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='s.pdf', work=str(w))))
    lone = {2}
    monkeypatch.setattr(omr, 'find_audiveris', lambda: 'audiveris')
    monkeypatch.setattr(omr, 'image_pixels', lambda img: 1)
    monkeypatch.setattr(omr, 'lone_lines', lambda img, staves: len(lone & {s['page'] for s in staves or []}))
    ran = []

    def run_page(engine, exe, img, out, timeout, switches=(), one_line=False):
        ran.append((os.path.relpath(out, w / 'omr'), one_line)); os.makedirs(out)
        files = [os.path.join(out, 'p.mxl'), os.path.join(out, 'p.omr')]
        for f in files:
            open(f, 'w').close()
        return dict(code=0, musicxml=files[0], omr=files[1], why=None)
    monkeypatch.setattr(omr, 'run_page', run_page)

    def run(*args):
        ran.clear()
        monkeypatch.setattr(sys, 'argv', ['omr.py', 'run', str(tmp_path / 'job.json'), '--jobs', '1', *args])
        try:
            omr.main()
        except SystemExit as e:
            assert not e.code
        path = w / 'omr' / ('audiveris-lines' if '--one-line' in args else 'audiveris') / 'status.json'
        return list(ran), json.loads(path.read_text()) if path.exists() else None
    run.work, run.lone = w, lone
    return run


def test_the_usual_reading_never_has_the_switch_and_the_other_reads_only_the_pages_with_such_a_staff(job):
    ran, st = job()
    assert ran == [('audiveris/p-001', False), ('audiveris/p-002', False), ('audiveris/p-003', False)]
    assert [st[p]['one_line'] for p in '123'] == [False] * 3
    ran, st = job('--one-line')
    assert ran == [('audiveris-lines/p-002', True)] and list(st) == ['2'] and st['2']['one_line'] is True
    assert job()[0] == [] and job('--one-line')[0] == []            # both read before


def test_a_page_read_with_the_switch_on_before_there_were_two_readings_is_read_again(job):
    job()
    path = job.work / 'omr' / 'audiveris' / 'status.json'
    st = json.loads(path.read_text())
    for x in st.values():
        del x['one_line']
    path.write_text(json.dumps(st))
    ran, st = job()
    assert ran == [('audiveris/p-002', False)] and st['2']['one_line'] is False     # the others never had the switch
    assert job()[0] == []


@pytest.mark.parametrize('args, folder', [(('--engine', 'homr'), 'homr'), (('--source', 'rect'), 'audiveris-rect')])
def test_a_reading_that_never_had_the_switch_is_not_made_again(job, monkeypatch, args, folder):
    """homr has no such switch, and a straightened page was always read without it"""
    monkeypatch.setattr(omr, 'find_homr', lambda: 'homr')
    (job.work / 'rect').mkdir(); (job.work / 'rect' / 'p-002.png').write_bytes(b'')
    assert (f'{folder}/p-002', False) in job(*args)[0]
    path = job.work / 'omr' / folder / 'status.json'
    st = json.loads(path.read_text())
    for x in st.values():
        x.pop('one_line', None)
    path.write_text(json.dumps(st))
    assert job(*args)[0] == []


def test_a_page_tried_once_more_is_read_with_the_switch_again(job, monkeypatch):
    seen = []

    def fails(*a):
        seen.append(a[-1]); os.makedirs(a[3], exist_ok=True)
        return dict(code=1, musicxml=None, omr=None, why='unknown')
    monkeypatch.setattr(omr, 'run_page', fails)
    with pytest.raises(AssertionError):             # exit 1: a page was not read
        job('--one-line')
    assert seen == [True, True]


def test_a_page_that_has_no_such_staff_any_more_keeps_no_reading_of_it(job):
    job('--one-line')
    job.lone.clear()
    ran, st = job('--one-line')
    assert ran == [] and st == {} and not (job.work / 'omr' / 'audiveris-lines' / 'p-002').exists()


def test_a_piece_without_such_a_staff_gets_no_file(job):
    job.lone.clear()
    assert job('--one-line') == ([], None) and not (job.work / 'omr' / 'audiveris-lines' / 'status.json').exists()


def test_the_switch_is_given_to_audiveris_in_that_reading_only(tmp_path, monkeypatch):
    import subprocess
    cmds = []

    class R:
        returncode, stdout = 0, b''
    monkeypatch.setattr(subprocess, 'run', lambda cmd, *a, **k: (cmds.append(' '.join(cmd)), R())[1])
    monkeypatch.setattr(omr, 'tessdata', lambda: None); monkeypatch.setattr(omr, 'image_pixels', lambda img: 1)
    img = tmp_path / 'p.png'; img.write_bytes(b'')
    for k, on in enumerate((False, True)):
        omr.run_page('audiveris', 'audiveris', str(img), str(tmp_path / str(k)), 10, (), on)
    assert ['oneLineStaves=true' in c for c in cmds] == [False, True]


@pytest.mark.parametrize('args', [('--engine', 'homr'), ('--tag', 'x'), ('--source', 'rect')])
def test_it_goes_with_no_other_way_of_reading(job, args, capsys):
    with pytest.raises(AssertionError):             # the command line is refused (exit 2)
        job('--one-line', *args)
    assert 'reading of its own' in capsys.readouterr().err


def percussion_run(work, monkeypatch):
    import common
    systems = [dict(page=p, system=0, ncol=1, extents=[(100, 900)],
                    staves=[dict(top=500, bottom=580, spacing=20, lines=[500, 520, 540, 560, 580], x0=100, x1=900, bars=[{}])]) for p in (1, 2)]
    monkeypatch.setattr(common, 'load_job', lambda j: {}); monkeypatch.setattr(common, 'wpath', lambda j: str(work))
    monkeypatch.setattr(percussion.BAR, 'rules', lambda w: dict(systems=systems))
    monkeypatch.setattr(sys, 'argv', ['percussion.py', 'job.json'])
    percussion.main()
    return json.load(open(work / 'percussion.json')), dict(systems=systems)


def test_a_page_whose_one_line_staves_could_not_be_read_is_said_and_not_as_a_page_of_one_engine(tmp_path, monkeypatch):
    lines = tmp_path / 'omr' / 'audiveris-lines'; (lines / 'p-002').mkdir(parents=True)
    usual = tmp_path / 'omr' / 'audiveris' / 'p-002'; usual.mkdir(parents=True); (usual / 'p.omr').write_text('not looked at')
    (lines / 'status.json').write_text(json.dumps({'2': dict(why='timed out')}))
    out, fused = percussion_run(tmp_path, monkeypatch)
    assert out['lines_not_read'] == [dict(page=2, why='timed out')]
    items, notes = review.percussion_items(str(tmp_path), fused)
    assert [(i['id'], i['page'], i['system'], i['reason']) for i in items] == [('perc.p2.lines', 2, 1, 'percussion')]
    assert [n['note'] for n in notes] == ['the whole page: the program found lines on this page that may be one-line staves, '
                                          'and Audiveris left no reading of them (timed out): nothing of them is in the output']
    assert 'audiveris-lines' not in ['audiveris' + v for v in readings.READINGS]


def test_no_such_page_no_word_of_it(tmp_path, monkeypatch):
    out, fused = percussion_run(tmp_path, monkeypatch)
    assert 'lines_not_read' not in out and review.percussion_items(str(tmp_path), fused) == ([], [])
