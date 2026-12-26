"""A note that no line of a divided voice has room for is told (export.in_no_line, run.py's report); what cannot be given to a file at all stops the export."""
import json, os, sys
from fractions import Fraction as F
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import export  # noqa: E402

BARS = lambda n, **k: [dict(L=F(4), page=2, system=i, key=0, **k) for i in range(n)]
LINES = [('S-upper', [(F(0), F(4), 72), (F(4), F(4), 72)]), ('S-lower', [(F(0), F(4), 65), (F(4), F(4), 65)])]; OF = {'S-upper': 'S', 'S-lower': 'S'}


def told(sung, bars=None, order=(0, 1), leaves=LINES, of=OF, **more):
    return [(x['bar'], x['system'], x['voice'], x['onset'], x['note']) for x in export.in_no_line(bars or BARS(2), list(order), dict(S=sung, **more), of, leaves)]


def test_the_note_in_the_middle_is_told_and_those_the_lines_have_are_not():
    assert told([(F(0), F(4), 72), (F(0), F(4), 65), (F(1), F(1), 69), (F(4), F(4), 65), (F(6), F(2), 70)]) == [(1, 1, 'S', '1', 'A4'), (2, 2, 'S', '2', 'A#4')]


def test_what_sounds_on_in_a_line_is_not_told_and_what_has_ended_there_is():
    assert told([(F(3), F(1), 72)]) == [] and told([(F(0), F(1), 60), (F(2), F(1), 60)], leaves=[('S-upper', [(F(0), F(2), 60)])], of={'S-upper': 'S'}) == [(1, 1, 'S', '2', 'C4')]


def test_a_bar_played_twice_is_told_once_and_by_its_own_number():
    assert told([(F(8), F(1), 69), (F(0), F(1), 69)], order=(1, 0, 1)) == [(2, 2, 'S', '0', 'A4')]


def test_they_stand_in_the_order_of_the_page_whatever_is_played_first():
    assert [x[0] for x in told([(F(0), F(1), 69), (F(4), F(1), 69)], order=(1, 0))] == [1, 2]


def test_a_voice_that_does_not_divide_is_told_elsewhere():
    assert told([(F(0), F(4), 72)], A=[(F(0), F(4), 50)]) == [] and told([(F(1), F(1), 69)], leaves=[('S', [(F(0), F(4), 72)])], of={}) == []


def test_a_note_between_that_is_named_already_is_not_told_again():
    bars = BARS(2); x = dict(note=69, onset=F(1), to=['S', 'A'], left_out=['S']); bars[0]['between'] = [x]; sung = [(F(1), F(1), 69)]
    assert told(sung, bars) == []
    for change in (dict(left_out=['A']), dict(note=68), dict(onset=F(2))):
        bars[0]['between'] = [dict(x, **change)]; assert told(sung, bars) == [(1, 1, 'S', '1', 'A4')]


@pytest.mark.parametrize('p, key, name', [(60, 0, 'C4'), (61, 2, 'C#4'), (61, -1, 'Db4'), (59, None, 'B3'), (70, None, 'A#4'), (-1, 0, 'a note without pitch')])
def test_the_name(p, key, name):
    assert export.sounding(p, key) == name


def piece(tmp_path, staff_voices=('S',), stacks=((72, 65),) * 4, percussion=None):
    from test_export_twice import _job
    from test_note_between import chord
    job = _job(tmp_path, 0, (4, 4), 4); w = tmp_path / 'work'; f = json.load(open(w / 'fused.json')); v = json.load(open(w / 'voices.json')); s = f['systems'][0]; n = len(stacks)
    s.update(ncol=n, lengths=['4'] * n, repeats=[[0, 0]] * n, metre_a=[[4, 4]] * n, extents=[[100 * c, 100 * c + 100] for c in range(n)])
    s['staves'][0].update(top=100, bottom=140, spacing=10, clef=['G', 2, 0], bars=[dict(events=[chord(' '.join({72: 'C5', 69: 'A4', 65: 'F4'}[p] for p in ps), dur='4')], status='agree' if len(ps) < 3 else 'x', L='4', a=None, h=None) for ps in stacks])
    v.update(voices=['S'], flags=[]); v['systems'][0]['staves'][0].update(voices=list(staff_voices), name='S'); json.dump(f, open(w / 'fused.json', 'w')); json.dump(v, open(w / 'voices.json', 'w'))
    if percussion:
        json.dump(dict(instruments=[dict(name='Claps', bars=percussion)]), open(w / 'percussion.json', 'w'))
    return job


def run(job, monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['x', job, '--no-audio', '--tempo', '96']); export.main()


def test_a_staff_of_a_voice_the_piece_does_not_have_stops_the_export(tmp_path, monkeypatch):
    with pytest.raises(SystemExit, match='page 1, system 1, staff 1 is sung by Q'):
        run(piece(tmp_path, staff_voices=('S', 'Q')), monkeypatch)


@pytest.mark.parametrize('bar, stops', [(3, False), (4, True), (-1, True)])
def test_strokes_in_a_bar_the_score_does_not_have_stop_it(tmp_path, monkeypatch, bar, stops):
    job = piece(tmp_path, percussion={str(bar): [['0', '1', 0]]})
    if stops:
        with pytest.raises(SystemExit, match='Claps has strokes in bar'):
            run(job, monkeypatch)
    else:
        run(job, monkeypatch)


def test_the_whole_way_to_the_report(tmp_path, monkeypatch, capsys):
    job = piece(tmp_path, stacks=((72, 65), (72, 65), (72, 69, 65), (72, 65), (72, 65))); run(job, monkeypatch)
    rep = json.load(open(tmp_path / 'out' / 'export_report.json')); assert (tmp_path / 'out' / 'midi' / 'S-lower.mid').exists()
    assert rep['notes_in_no_line'] == [dict(bar=3, page=1, system=1, voice='S', onset='0', note='A4')] and 'A4 on beat 1 is in the file of the voice only' in capsys.readouterr().err


def test_the_report_names_them(tmp_path):
    import run as R
    from test_run_report import _piece
    _piece(tmp_path); p = tmp_path / 'out' / 'export_report.json'; exp = json.load(open(p)); R.report(str(tmp_path)); assert 'Notes in the file of a voice only' not in (tmp_path / 'out' / 'report.md').read_text()
    exp['notes_in_no_line'] = [dict(bar=3, page=1, system=2, voice='S', onset='3/2', note='A4')]; json.dump(exp, open(p, 'w')); R.report(str(tmp_path))
    assert '- bar 3 (page 1, system 2): S, beat 5/2, A4\n' in (tmp_path / 'out' / 'report.md').read_text()
    exp['notes_in_no_line'][0]['tied'] = True; json.dump(exp, open(p, 'w')); R.report(str(tmp_path)); assert 'beat 5/2, A4, tied to a note that does not follow on' in (tmp_path / 'out' / 'report.md').read_text()
