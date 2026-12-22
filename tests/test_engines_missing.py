"""a page an engine left no reading of is said, with why: omr.py reads it from what the engine printed and keeps it
in status.json (omr.why_unread); readings.engines_missing gives it for each page"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import omr, readings


def test_each_reason_is_read_from_what_the_engine_printed():
    assert omr.why_unread('WARN | too low interline value of 9 pixels, either this sheet ...', 1) == \
        'refused: staff lines 9 pixels apart, too close for it'
    assert omr.why_unread('java.util.concurrent.ExecutionException: java.lang.RuntimeException: x\n'
                          'Caused by: java.lang.NegativeArraySizeException: -1', 1) == 'crashed: NegativeArraySizeException'
    assert omr.why_unread('Traceback ...\nMemoryError', 1) == 'crashed: MemoryError'
    assert omr.why_unread('', 'timeout') == 'timed out'
    assert omr.why_unread('nothing said', 1) == 'unknown'
    # homr prints what its exception says and not its name
    assert omr.why_unread('An error occurred while processing /a/p-004.png: No staffs found\n', 1) == 'crashed: No staffs found'
    # its own refusal is what it says even if the run then ran out of time; time before an exception it printed on the way
    assert omr.why_unread('too low interline value of 10 pixels', 'timeout').startswith('refused: staff lines 10')
    assert omr.why_unread('SomeException got over', 'timeout') == 'timed out'


def test_the_four_pages_of_001_to_121_homr_left_unread_say_what_it_failed_on():
    # the last lines of the four real logs (tests/data/homr_failures.txt; the folder of the image cut from the path)
    logs = open(os.path.join(os.path.dirname(__file__), 'data', 'homr_failures.txt')).read().split('# ')[1:]
    assert [x.split('\n')[0] for x in logs] == ['067/01 p-004', '109/03 p-023', '110/01 p-003', '110/01 p-009']
    assert {omr.why_unread(x, 1) for x in logs} == {"crashed: (-215:Assertion failed) inv_scale_x > 0 in function 'resize'"}
    # the folder of the image may be named anything
    assert omr.why_unread(logs[0].replace('p-004.png', '/a b/KeyError/p-004.png'), 1).startswith('crashed: (-215:')


def page(work, engine, n, out=None, why=None):
    d = work / 'omr' / engine / f'p-{n:03d}'; d.mkdir(parents=True)
    if out:
        (d / out).write_text('x')
    st = work / 'omr' / engine / 'status.json'
    s = json.loads(st.read_text()) if st.exists() else {}
    s[str(n)] = dict(code=0 if out else 1, why=why); st.write_text(json.dumps(s))


def straightened(work, *pages):
    (work / 'rect').mkdir(exist_ok=True)
    for n in pages:
        (work / 'rect' / f'p-{n:03d}.png').write_bytes(b'')


NO_FIT = 'it was read, but none of it could be placed in the bars of the page'
AS_IS, STRAIGHT, HEADS = 'the page as it is', 'the straightened page', 'the page read for cross noteheads'


def fused(a=1, h=1, bars=2):
    """a page's systems of which `a` bars hold a reading of Audiveris and `h` one of homr"""
    return [dict(page=1, system=0, staves=[dict(bars=[dict(a=[] if i < a else None, h=[] if i < h else None) for i in range(bars)])])]


def one(engine, *readings_, one_engine=True):
    return dict(engine=engine, one_engine=one_engine, readings=[dict(reading=r, why=w) for r, w in readings_])


def test_the_pages_an_engine_left_unread_are_given_with_why(tmp_path):
    page(tmp_path, 'audiveris', 1, 'p-001.mxl'); page(tmp_path, 'homr', 1, 'p-001.musicxml')
    page(tmp_path, 'audiveris', 2, why='crashed: IllegalArgumentException'); page(tmp_path, 'homr', 2, 'p-002.musicxml')
    page(tmp_path, 'audiveris', 3, 'p-003.mxl'); page(tmp_path, 'homr', 3, why='timed out')
    page(tmp_path, 'audiveris', 4); page(tmp_path, 'homr', 4)            # read before the reason was kept: unknown
    got = lambda n, a, h: readings.engines_missing(str(tmp_path), n, fused(a, h))
    assert got(1, 1, 1) == []
    assert got(2, 0, 2) == [one('Audiveris', (AS_IS, 'crashed: IllegalArgumentException'))]
    assert got(3, 2, 0) == [one('homr', (AS_IS, 'timed out'))]
    assert got(4, 0, 0) == [one(e, (AS_IS, 'unknown'), one_engine=False) for e in ('Audiveris', 'homr')]      # no engine, not one


def test_a_reading_that_failed_where_another_of_the_engine_is_used_is_said_but_is_not_one_engine(tmp_path):
    straightened(tmp_path, 1, 2)
    page(tmp_path, 'homr', 1, 'a.musicxml'); page(tmp_path, 'homr', 2, 'a.musicxml')
    page(tmp_path, 'audiveris', 1, why='crashed: NullPointerException'); page(tmp_path, 'audiveris-rect', 1, 'a.mxl')
    assert readings.engines_missing(str(tmp_path), 1, fused()) == [
        one('Audiveris', (AS_IS, 'crashed: NullPointerException'), one_engine=False)]
    page(tmp_path, 'audiveris', 2, 'a.mxl'); page(tmp_path, 'audiveris-rect', 2, why='timed out')
    page(tmp_path, 'audiveris-heads', 2, why='crashed: MemoryError')
    assert readings.engines_missing(str(tmp_path), 2, fused()) == [
        one('Audiveris', (STRAIGHT, 'timed out'), (HEADS, 'crashed: MemoryError'), one_engine=False)]


def test_a_page_whose_reading_is_there_but_reaches_no_bar_is_read_by_one_engine(tmp_path):
    # the file exists, yet none of what it holds could be placed: the bars have one engine, and that is what counts
    page(tmp_path, 'audiveris', 1, 'a.mxl'); page(tmp_path, 'audiveris-heads', 1, why='timed out'); page(tmp_path, 'homr', 1, 'a.musicxml')
    assert readings.engines_missing(str(tmp_path), 1, fused(0, 2)) == [one('Audiveris', (AS_IS, NO_FIT), (HEADS, 'timed out'))]
    assert readings.engines_missing(str(tmp_path), 1, fused(1, 0)) == [
        one('Audiveris', (HEADS, 'timed out'), one_engine=False), one('homr', (AS_IS, NO_FIT))]


def test_where_every_reading_failed_each_is_said_with_its_own_reason_and_it_is_one_engine(tmp_path):
    straightened(tmp_path, 1)
    page(tmp_path, 'homr', 1, 'a.musicxml')
    for v, why in (('', 'crashed: A1Exception'), ('-rect', 'crashed: B1Exception'), ('-heads', 'timed out')):
        page(tmp_path, 'audiveris' + v, 1, why=why)
    assert readings.engines_missing(str(tmp_path), 1, fused(0, 2)) == [
        one('Audiveris', (AS_IS, 'crashed: A1Exception'), (STRAIGHT, 'crashed: B1Exception'), (HEADS, 'timed out'))]


def test_a_reading_of_a_straightened_page_that_is_gone_does_not_count(tmp_path):
    page(tmp_path, 'homr', 1, 'a.musicxml'); page(tmp_path, 'homr', 2, 'a.musicxml')
    page(tmp_path, 'audiveris', 1, why='timed out'); page(tmp_path, 'audiveris-rect', 1, 'a.mxl')
    page(tmp_path, 'audiveris', 2, 'a.mxl'); page(tmp_path, 'audiveris-rect', 2, why='timed out')
    assert readings.engines_missing(str(tmp_path), 1, fused(0, 2)) == [one('Audiveris', (AS_IS, 'timed out'))]
    assert readings.engines_missing(str(tmp_path), 2, fused()) == []


def test_an_engine_that_never_tried_the_page_is_said_too(tmp_path):
    page(tmp_path, 'audiveris', 1, 'a.mxl')
    assert readings.engines_missing(str(tmp_path), 1, fused(2, 0)) == [one('homr', (AS_IS, 'unknown'))]


def test_the_bars_each_engine_read_are_counted_over_every_staff_and_system():
    a = fused(2, 1, 3) + fused(0, 2, 2)
    a[0]['staves'] += fused(1, 1, 1)[0]['staves']
    assert readings.bars_read(a) == dict(bars=6, Audiveris=3, homr=4, both=2)
    a[0]['staves'].append(dict(fused(0, 3, 3)[0]['staves'][0], role='skip'))            # no part of the piece
    assert readings.bars_read(a) == dict(bars=6, Audiveris=3, homr=4, both=2)


def test_run_page_keeps_what_the_engine_printed_and_why(tmp_path, monkeypatch):
    import subprocess

    class R:
        returncode, stdout = 1, b'INFO start\nCaused by: java.lang.NullPointerException: x\n'
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: R())
    monkeypatch.setattr(omr, 'tessdata', lambda: None)
    img = tmp_path / 'p.png'; img.write_bytes(b'')
    r = omr.run_page('homr', 'homr', str(img), str(tmp_path / 'out'), 10)
    assert r['why'] == 'crashed: NullPointerException' and r['musicxml'] is None
    assert (tmp_path / 'out' / 'run.log').read_text() == R.stdout.decode()
    R.returncode, R.stdout = 0, b'Exception seen and got over\n'               # a reading made: no reason, whatever it printed
    monkeypatch.setattr(subprocess, 'run', lambda cmd, *a, **k: (open(os.path.join(os.path.dirname(cmd[-1]), 'p.musicxml'), 'w').close(), R())[1])
    r = omr.run_page('homr', 'homr', str(img), str(tmp_path / 'out2'), 10)
    assert r['musicxml'] and r['why'] is None


def test_omr_keeps_why_in_status_json(tmp_path, monkeypatch):
    w = tmp_path / 'work'; (w / 'pages').mkdir(parents=True)
    (w / 'page_info.json').write_text(json.dumps({'_pdf': dict(pages=1)}))
    (w / 'pages' / 'p-001.png').write_bytes(b'')
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='s.pdf', work=str(w))))
    monkeypatch.setattr(omr, 'find_homr', lambda: 'homr')
    monkeypatch.setattr(omr, 'run_page', lambda *a, **k: dict(code=1, musicxml=None, omr=None, why='crashed: MemoryError'))
    monkeypatch.setattr(sys, 'argv', ['omr.py', 'run', str(tmp_path / 'job.json'), '--engine', 'homr', '--retries', '0'])
    try:
        omr.main()
    except SystemExit:
        pass
    assert json.load(open(w / 'omr' / 'homr' / 'status.json'))['1']['why'] == 'crashed: MemoryError'


def test_the_run_report_and_the_run_log_say_the_pages(tmp_path, capsys):
    import run
    w = tmp_path / 'work'; (tmp_path / 'out').mkdir(); w.mkdir()
    (w / 'fused.json').write_text(json.dumps(dict(systems=[])))
    (w / 'voices.json').write_text(json.dumps(dict(voices=['S'], systems=[], flags=[])))
    exp = dict(bars=0, bars_played=0, tempo=100, tempo_source='printed', tempo_marks={}, fermatas=0, repeats=[], midi_files=0,
               audio_files=0, audio=dict(asked=False, made=0, of=0, lacks=[], failed=[]),
               engines_missing=[dict(page=3, **one('Audiveris', (AS_IS, 'crashed: NullPointerException'), (HEADS, 'timed out'))),
                                dict(page=4, **one('Audiveris', (STRAIGHT, 'timed out'), one_engine=False))],
               bars_read={'3': dict(bars=8, Audiveris=0, homr=8, both=0), '4': dict(bars=8, Audiveris=8, homr=8, both=8),
                          '5': dict(bars=8, Audiveris=7, homr=6, both=5)})
    (tmp_path / 'out' / 'export_report.json').write_text(json.dumps(exp))
    run.report(str(tmp_path))
    md, log = (tmp_path / 'out' / 'report.md').read_text(), capsys.readouterr().out
    for line in ('page 3: read by one engine only, no bar has a reading of Audiveris (the page as it is: crashed: NullPointerException; '
                 'the page read for cross noteheads: timed out)',
                 'page 4: Audiveris did not read the page every way it tried (the straightened page: timed out)'):
        assert '- ' + line in md and line in log
    assert '## Pages an engine did not read' in md
    assert '| 3 | 8 | 0 (0%) | 0 | 8 |\n| 5 | 8 | 5 (62%) | 7 | 6 |\n' in md and '| 4 |' not in md


def test_the_review_says_it_once_on_the_first_system_of_the_page(tmp_path, monkeypatch):
    import review
    w = tmp_path / 'work'; w.mkdir()
    systems = [dict(page=p, system=k, ncol=0, lengths=[], repeats=[], staves=[], conflicts=[]) for p, k in ((1, 0), (2, 0), (2, 1))]
    monkeypatch.setattr(review.BAR, 'fusion', lambda work: dict(systems=systems))
    (w / 'voices.json').write_text(json.dumps(dict(voices=[], systems=[dict(evidence={}, staves=[])] * 3)))
    two = [one('Audiveris', (STRAIGHT, 'unknown'), one_engine=False), one('homr', (AS_IS, 'timed out'))]
    monkeypatch.setattr(review.readings, 'engines_missing', lambda work, p, ss: two if p == 2 and ss == systems[1:] else [])
    monkeypatch.setattr(sys, 'argv', ['review.py', str(tmp_path)])
    review.main()
    notes = json.load(open(tmp_path / 'out' / 'review' / 'review.json'))['system_notes']
    assert notes == [dict(page=2, system=1, note='the whole page: ' + n) for n in (
        'Audiveris did not read the page every way it tried (the straightened page: unknown)',
        'read by one engine only, no bar has a reading of homr (the page as it is: timed out)')]


def test_export_report_lists_them_by_page(tmp_path, monkeypatch):
    import export
    sys.path.insert(0, os.path.dirname(__file__))
    from test_export_twice import _job
    job = _job(tmp_path / 'p', 0, (4, 4), 4)
    for f in ('fused.json', 'voices.json'):               # the system once more, on a second page
        d = json.load(open(tmp_path / 'p' / 'work' / f)); d['systems'].append(dict(d['systems'][0], page=2))
        json.dump(d, open(tmp_path / 'p' / 'work' / f, 'w'))
    seen = {}
    monkeypatch.setattr(export.readings, 'engines_missing', lambda work, p, ss: seen.update({p: ss}) or [one('Audiveris', (AS_IS, 'unknown'))])
    monkeypatch.setattr('sys.argv', ['export.py', job, '--tempo', '96', '--no-audio'])
    export.main()
    rep = json.load(open(tmp_path / 'p' / 'out' / 'export_report.json'))
    assert list(seen) == [1, 2] and all(s['page'] == p for p, ss in seen.items() for s in ss)
    assert rep['engines_missing'] == [dict(page=p, **one('Audiveris', (AS_IS, 'unknown'))) for p in sorted(seen)]
    assert rep['bars_read'] == {str(p): readings.bars_read(ss) for p, ss in seen.items()}
