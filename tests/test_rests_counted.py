"""Bars of rest the user put in: every step that names or keeps a bar goes by the count with them (what test_rests_put_in.py leaves open)."""
import json, os, sys
from fractions import Fraction as F
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
sys.path.insert(0, os.path.dirname(__file__))
import answer, export, playing_order as P, review, run  # noqa: E402
from test_rests_put_in import TWO, built, piece, system  # noqa: E402


def test_a_range_that_ended_at_a_rest_taken_back_ends_at_the_bar_it_stood_by():
    f, _ = TWO(); out = dict(rests={'p2.s0.b1': dict(before=3)}, unpitched='T2:2-6'); P.with_rests(f, out)
    P.take_rests('before bar 8 rest 0 bars', f['systems'], out); P.rests_done(f, out)       # bars 5-7 were the rest, bar 8 the bar read as 5
    assert out['unpitched'] == 'T2:2-5'


def test_a_rest_behind_a_bar_has_the_time_signature_of_that_bar_also_where_it_is_new():
    p = piece(system(1, 0, 'CDEF', [3, 3, 2, 2], [(3, 4), (3, 4), (2, 4), (2, 4)]))
    _, bars, _, _ = built(*p, 'after bar 3 rest 2 bars')
    assert [b['L'] for b in bars] == [3, 3, 2, 2, 2, 2]


def test_the_length_of_the_sign_of_a_rest_is_not_doubted_once_the_user_said_what_it_is():
    f, _ = piece(system(1, 0, 'CDEFG', [4, 4, F(5, 2), 4, 4]))
    assert [x['bar'] for x in export.doubtful_lengths(f)] == [3]
    P.with_rests(f, dict(rests={'p1.s0.b2': {'is': 3}})); assert export.doubtful_lengths(f) == []


def strokes_of(root, monkeypatch, answers):
    """where (in quarter notes) a drum with one stroke in each of the two bars read is heard"""
    import mido
    from test_export_twice import _job
    job = _job(root, 0, (4, 4), 4)
    json.dump(dict(instruments=[dict(name='Triangle', bars={str(b): [['0', '1', 0]] for b in (0, 1)})]), open(root / 'work' / 'percussion.json', 'w'))
    json.dump(answers, open(root / 'answers.json', 'w'))
    monkeypatch.setattr(sys, 'argv', ['export.py', job, '--no-audio', '--tempo', '96'])
    try:
        export.main()
    except SystemExit as e:
        assert not e.code, e.code
    file, = [x for x in (root / 'out' / 'midi').iterdir() if 'triangle' in x.name.lower()]
    midi = mido.MidiFile(file); at = []
    for t in midi.tracks:
        now = 0
        for m in t:
            now += m.time
            if m.type == 'note_on' and m.velocity:
                at.append(now / midi.ticks_per_beat)
    return at


def test_the_strokes_of_a_drum_stay_with_their_bars_and_the_sign_of_a_rest_has_none(tmp_path, monkeypatch):
    assert strokes_of(tmp_path / 'a', monkeypatch, {}) == [0, 4]
    assert strokes_of(tmp_path / 'b', monkeypatch, dict(rests={'p1.s0.b1': dict(before=2)})) == [0, 12]
    assert strokes_of(tmp_path / 'c', monkeypatch, dict(rests={'p1.s0.b1': {'is': 3}})) == [0]


def answered(root, monkeypatch, said, **before):
    """answers.json after an answer to a piece of two systems on one page"""
    f, v = piece(system(1, 0, 'CDE'), system(1, 1, 'FGAB')); (root / 'work').mkdir(parents=True)
    for name, d in (('job.json', dict(pdf='x.pdf', mode='midi')), ('work/fused.json', f), ('work/voices.json', v), ('work/staves.json', {}), ('answers.json', before)):
        json.dump(d, open(root / name, 'w'))
    monkeypatch.setattr(answer.guide, 'ask', lambda *a: dict(voices=[], renames=[], reading_options=[], settings={}, confirmed=False, unclear=[]))
    monkeypatch.setattr(answer.questions, 'staves_joined', lambda *a: 'p1.st0-1')
    monkeypatch.setattr(sys, 'argv', ['answer.py', str(root / 'job.json'), said]); answer.main()
    return json.load(open(root / 'answers.json'))


def test_the_answer_step_counts_anew_what_it_keeps_as_numbers_and_says_so(tmp_path, monkeypatch, capsys):
    a = answered(tmp_path, monkeypatch, 'before bar 5 rest 3 bars', voices=dict(S=dict(kind='rhythm without pitch', group='', bars='2-6', timbre='')))
    assert a['unpitched'] == 'S:2-9' and a['voices']['S']['bars'] == '2-9' and 'now has 10 bars (before: 7)' in capsys.readouterr().out


def test_two_systems_said_to_be_one_take_back_what_was_said_by_their_bars(tmp_path, monkeypatch, capsys):
    times = lambda page: {'from': f'p{page}.s0.b0', 'to': f'p{page}.s0.b1', 'times': 3}
    a = answered(tmp_path, monkeypatch, 'page 1 systems 1+2 are one system', rests={'p1.s1.b0': dict(before=2), 'p2.s0.b0': dict(before=1)},
                 order=dict(times=[times(1), times(2)]))
    assert a['joins'] == ['p1.st0-1'] and a['rests'] == {'p2.s0.b0': dict(before=1)} and a['order']['times'] == [times(2)]          # nothing was noted of the systems they were given for
    assert capsys.readouterr().out.count('it was not noted which place on the page it is for') == 2


def test_the_review_names_bars_by_the_count_with_the_rests(tmp_path, monkeypatch):
    from test_export_twice import _job
    _job(tmp_path, 0, (4, 4), 4); work = tmp_path / 'work'
    f = json.load(open(work / 'fused.json')); s = f['systems'][0]; s.update(extents=[[50, 500], [500, 950]])
    s['staves'][0].update(top=100, bottom=180, spacing=20, clef=['G', 2, 0], shift=0)
    for b, status in zip(s['staves'][0]['bars'], ('agree', 'missing')):
        b.update(status=status, L='4', a=None, h=None)
    json.dump(f, open(work / 'fused.json', 'w'))
    json.dump(dict(instruments=[], unsolved=[dict(page=1, system=0, staff='Drum', bar=1, note='x')], empty_bars=[], unsure_lines=[]), open(work / 'percussion.json', 'w'))
    json.dump(dict(rests={'p1.s0.b1': dict(before=5)}), open(tmp_path / 'answers.json', 'w'))
    import cv2, numpy as np
    (work / 'pages').mkdir(); cv2.imwrite(str(work / 'pages' / 'p-001.png'), np.full((400, 1000), 255, np.uint8))
    monkeypatch.setattr(sys, 'argv', ['review.py', str(tmp_path)]); review.main()
    items = json.load(open(tmp_path / 'out' / 'review' / 'review.json'))['items']
    assert {(i['reason'], i['bar']) for i in items} == {('missing', 7), ('percussion', 7)}


def test_the_report_names_bars_by_the_count_with_the_rests(tmp_path):
    from test_run_report import _piece
    _piece(tmp_path); json.dump(dict(rests={'p1.s0.b1': dict(before=5)}), open(tmp_path / 'answers.json', 'w'))
    run.report(str(tmp_path)); text = (tmp_path / 'out' / 'report.md').read_text()
    assert '- bar 10 (page 2, system 1, staff 2), grace note' in text and '- bar 5 (page 2' not in text


@pytest.mark.parametrize('step', ['questions', 'export', 'review'])
def test_a_step_that_counts_bars_runs_again_when_the_answers_change(step):
    assert 'answers.json' in run.IO[step][0]
