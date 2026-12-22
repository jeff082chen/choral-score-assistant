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


def page(work, engine, n, out=None, why=None):
    d = work / 'omr' / engine / f'p-{n:03d}'; d.mkdir(parents=True)
    if out:
        (d / out).write_text('x')
    st = work / 'omr' / engine / 'status.json'
    s = json.loads(st.read_text()) if st.exists() else {}
    s[str(n)] = dict(code=0 if out else 1, why=why); st.write_text(json.dumps(s))


def test_the_pages_an_engine_left_unread_are_given_with_why(tmp_path):
    page(tmp_path, 'audiveris', 1, 'p-001.mxl'); page(tmp_path, 'homr', 1, 'p-001.musicxml')
    page(tmp_path, 'audiveris', 2, why='crashed: IllegalArgumentException'); page(tmp_path, 'homr', 2, 'p-002.musicxml')
    page(tmp_path, 'audiveris', 3, 'p-003.mxl'); page(tmp_path, 'homr', 3, why='timed out')
    page(tmp_path, 'audiveris', 4); page(tmp_path, 'homr', 4)            # read before the reason was kept: unknown
    got = {n: readings.engines_missing(str(tmp_path), n) for n in range(1, 5)}
    assert got[1] == []
    assert got[2] == [dict(engine='Audiveris', why='crashed: IllegalArgumentException')]
    assert got[3] == [dict(engine='homr', why='timed out')]
    assert got[4] == [dict(engine='Audiveris', why='unknown'), dict(engine='homr', why='unknown')]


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
               engines_missing=[dict(page=3, engine='Audiveris', why='crashed: NullPointerException')])
    (tmp_path / 'out' / 'export_report.json').write_text(json.dumps(exp))
    run.report(str(tmp_path))
    md = (tmp_path / 'out' / 'report.md').read_text()
    assert '## Pages read by one engine only' in md and '- page 3: Audiveris has no reading of it (crashed: NullPointerException)' in md
    assert 'page 3: read by one engine only, Audiveris has no reading of it (crashed: NullPointerException)' in capsys.readouterr().out


def test_the_review_says_it_for_each_system_of_the_page(tmp_path, monkeypatch):
    import review
    w = tmp_path / 'work'; w.mkdir()
    systems = [dict(page=p, system=k, ncol=0, staves=[], conflicts=[]) for p, k in ((1, 0), (2, 0), (2, 1))]
    monkeypatch.setattr(review.BAR, 'fusion', lambda work: dict(systems=systems))
    (w / 'voices.json').write_text(json.dumps(dict(systems=[dict(staves=[])] * 3)))
    two = [dict(engine='Audiveris', why='unknown'), dict(engine='homr', why='timed out')]
    monkeypatch.setattr(review.readings, 'engines_missing', lambda work, p: two if p == 2 else [])
    monkeypatch.setattr(sys, 'argv', ['review.py', str(tmp_path)])
    review.main()
    notes = json.load(open(tmp_path / 'out' / 'review' / 'review.json'))['system_notes']
    assert notes == [dict(page=2, system=s, note=f'this page has one engine only: {m["engine"]} has no reading of it ({m["why"]})')
                     for s in (1, 2) for m in two]


def test_export_report_lists_them_by_page(tmp_path, monkeypatch):
    import export
    sys.path.insert(0, os.path.dirname(__file__))
    from test_export_twice import _job
    job = _job(tmp_path / 'p', 0, (4, 4), 4)
    seen = []
    monkeypatch.setattr(export.readings, 'engines_missing',
                        lambda work, p: seen.append(p) or [dict(engine='Audiveris', why='unknown')])
    monkeypatch.setattr('sys.argv', ['export.py', job, '--tempo', '96', '--no-audio'])
    export.main()
    rep = json.load(open(tmp_path / 'p' / 'out' / 'export_report.json'))
    assert rep['engines_missing'] == [dict(page=p, engine='Audiveris', why='unknown') for p in sorted(set(seen))] and seen
