"""A grace note the local model saw, and an answer about a bar of the same system. The answer has nothing to do with the grace note: the report
is written and does not speak of it, the lines and the files are those of the piece without the answer, and with the answer the only thing
the model's word changes is the grace note itself. And where the report cannot be written, what lies in its place says so."""
import json, os, sys
import numpy as np, pytest
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline')]
import answer, as_read, bars, export, fuse, grace_check, run
from test_elsewhere_stays import sounds
from test_forms_take_effect import drawn  # noqa: F401
from test_run_report import _piece

BAR, BEAT = 10, 2           # where homr reads the grace note: the system of bars 9-12, staff 3 (T) or 1 (S)


@pytest.fixture(params=['T', 'S'])
def seen(drawn, monkeypatch, request):  # noqa: F811
    """-> a function: the answers -> {file: its notes}, the report. with_model: the model saw the grace note"""
    staff, real = {'S': 0, 'T': 1}[request.param], fuse.read_homr

    def read(work, p, staves):
        got = real(work, p, staves)
        if p == 2:
            e = [x for x in got[staff]['events'] if x['bar'][1] % 5 == (BAR - 9) % 4] if 'bar' in got[staff]['events'][0] else got[staff]['events'][4:8]
            e[BEAT - 1]['grace'] = [['A', 0, 5]]
        return got
    monkeypatch.setattr(fuse, 'read_homr', read); monkeypatch.setattr(grace_check, 'crop_of', lambda *x: (np.zeros((9, 9), 'uint8'), None)); monkeypatch.setattr(grace_check, 'grace_seen', lambda *x: 'yes')

    def go(*lines, with_model=True, gone=False):
        (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read()
        if gone:                # asked before the answer; from then on what it said is taken from work/arbitration.jsonl
            drawn.step(grace_check.main)
        for x in lines:
            drawn.step(answer.main, x); drawn.read()
        drawn.step(grace_check.main, *(['--without', 'unreachable'] if gone else [] if with_model else ['--without', 'no-model'])); midi = drawn.root / 'out' / 'midi'
        for f in midi.glob('*') if midi.exists() else ():
            f.unlink()
        drawn.step(export.main, '--no-audio', '--tempo', '96'); run.report(str(drawn.root))
        assert (bars.fusion(str(drawn.root / 'work'))['grace_checks'].get('seen') == 1) == with_model
        return {f.name: sounds(f.read_bytes()) for f in midi.iterdir()}, (drawn.root / 'out' / 'report.md').read_text()
    yield go
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.known.clear()


def elsewhere(files, *without):
    """the notes of each file outside these bars (from 1; of four beats each up to the last of them)"""
    return {k: [n for n in v if not any(4 * (b - 1) <= n[0] < 4 * b for b in without)] for k, v in files.items()}


@pytest.mark.parametrize('line', ['bar 12 is 3 beats long', 'bar 10 is 3 beats long', 'bar 9 is 3 beats long', 'bar 11 is 5 beats long', 'bar 12 note 3 T add E5', 'bar 10 note 2 S add E6', 'bar 10 note 2 T set G4', 'leave out bars 11-12', 'leave out bar 10'])
def test_the_report_is_written_and_only_the_grace_note_is_more(seen, line):
    plain, _ = seen(); (files, report), (without, said) = seen(line), seen(line, with_model=False)
    assert files.keys() == plain.keys() == without.keys()                       # as many lines as the piece has without the answer
    part = lambda text: text.split('## Bars whose length you gave')[1].split('\n## ')[0] if 'is' in line.split() else ''
    assert part(report) == part(said) and 'not as it was read' not in report
    assert elsewhere(files, 10) == elsewhere(without, 10)
    if 'leave out bar 10' not in line:
        assert files != without


def test_the_same_where_the_model_is_gone_by_then(seen):
    assert seen('bar 12 is 3 beats long', gone=True)[0] == seen('bar 12 is 3 beats long')[0]


def test_the_piece_as_read_has_the_grace_note_too(seen, drawn):  # noqa: F811
    seen('bar 12 is 3 beats long'); s = [x for x in bars.fusion(str(drawn.root / 'work'))['systems'] if x.get('as_read')]; assert len(s) == 1
    now, was = ([[e.get('grace') for e in b['events']] for st in x['staves'] for b in st['bars'][:3]] for x in (s[0], s[0]['as_read']))
    assert now == was and sum(g is not None for b in now for g in b) == 1


def ev(on, p, **more):
    return dict(onset=on, rest=False, pitches=[p], **more)


def test_it_goes_to_the_note_of_that_moment_in_the_octave_of_that_reading():
    saw = [ev('0', ['C', 0, 4]), ev('1', ['D', 0, 4], grace=[['E', 0, 4]], grace_mark='seen'), ev('2', ['D', 0, 4], grace=[['F', 0, 4]])]
    put = lambda *was: [e.get('grace') for e in bars._seen_too(list(was), saw)]
    assert put(ev('0', ['C', 0, 4]), ev('1', ['D', 0, 5]), ev('2', ['D', 0, 4])) == [None, [['E', 0, 5]], None]       # an octave higher; one the model did not see is left as it is
    assert put(ev('1', ['G', 0, 5])) == [[['E', 0, 4]]]                         # another note
    assert put(ev('0', ['C', 0, 4]), dict(ev('1', ['D', 0, 4]), rest=True), ev('3/2', ['D', 0, 4])) == [None] * 3        # no note begins there


def test_a_bar_without_a_reading_stays_without_one():
    was = dict(bars=[dict(events=None, a=None, h=None)]); saw = dict(events=[ev('0', ['C', 0, 4], grace=[['E', 0, 4]], grace_mark='seen')])
    fused = dict(systems=[dict(page=1, system=0, staves=[dict(bars=[dict(events=[], a=None, h=None)])], as_read=dict(staves=[was]))])
    bars.merge(fused, dict(bars={'1.0.0.0': saw})); assert was['bars'][0]['events'] is None and fused['systems'][0]['staves'][0]['bars'][0]['events'] == saw['events']


@pytest.mark.parametrize('was, now', [(None, 5), (5, None), (5, 6)])
def test_a_note_that_is_there_only_before_or_only_now_is_told(monkeypatch, was, now):
    """which it is, nobody knows a case of (elsewhere: 'other'): it is said, and no run stops at it"""
    monkeypatch.setattr(as_read, 'elsewhere', lambda *a: [('other', 5, 1, 'C4', was, now, 'S', now and (now, 2))])
    assert as_read.ties({}, {}) == ['S: C4 of bar 5 (beat 2) is not as it was read'] == as_read.ties({}, {}, {5}) and as_read.ties({}, {}, {4}) == []


@pytest.mark.parametrize('was, now', [(None, 1), (1, None)])
def test_the_same_in_the_first_bar(monkeypatch, was, now):
    monkeypatch.setattr(as_read, 'elsewhere', lambda *a: [('other', 1, 0, 'C4', was, now, 'S', now and (now, 2))])
    assert as_read.ties({}, {}, {1}) == ['S: C4 of bar 1 (beat 1) is not as it was read'] and as_read.ties({}, {}, {2}) == []


@pytest.fixture
def folder(tmp_path):
    _piece(tmp_path); run.report(str(tmp_path)); return tmp_path, tmp_path / 'out' / 'report.md'


def test_a_report_that_cannot_be_written_leaves_no_old_one(folder, monkeypatch, capsys):
    root, f = folder; old = f.read_text(); monkeypatch.setattr(run, 'report', lambda *a: max(1, None))
    with pytest.raises(TypeError):
        run.finish(str(root), 0)
    text = f.read_text(); assert text != old and 'THIS REPORT IS NOT WRITTEN' in text and 'TypeError' in text and '- Voices' not in text
    assert 'THE REPORT WAS NOT WRITTEN' in capsys.readouterr().err


def test_from_the_export_on_the_old_report_is_gone(folder):
    root, f = folder; run.report_not_yet(str(root)); assert 'did not come to its end' in f.read_text() and '- Voices' not in f.read_text()
    run.finish(str(root), 0); assert 'NOT WRITTEN' not in f.read_text() and '- Voices' in f.read_text()


def test_a_run_stopped_in_the_export_says_so(tmp_path, monkeypatch):
    """the whole of run.py, its steps played: the last one is broken off while the files are written"""
    import tools, urllib.request
    from test_run_steps import _piece as piece, run_once
    out = piece(tmp_path); run_once(out, monkeypatch); f = out / 'out' / 'report.md'; f.write_text('- Voices: of the last run'); (out / 'work' / 'steps.json').unlink(); at = []

    def program(cmd, **k):
        if 'export.py' in cmd[1]:
            at.append(f.read_text()); return type('R', (), dict(returncode=9))
        return type('R', (), dict(returncode=0, stdout='', stderr=''))
    monkeypatch.setattr(run, 'DRY', None); monkeypatch.setattr(run.subprocess, 'run', program)
    with pytest.raises(SystemExit, match='step failed .9.: 8 export'):
        run.main()
    assert len(at) == 1 and 'did not come to its end' in at[0] and f.read_text() == at[0]
