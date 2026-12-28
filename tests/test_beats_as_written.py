"""Where a note stands in its bar is said, and looked up, by where it is written. A note behind a grace note is played a little later (export.sounded):
the reports named that later moment, and of a note in no line of either voice only one of the two voices was told."""
import json, os, subprocess, sys
from fractions import Fraction as F
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import as_read, export, review  # noqa: E402
from test_only_the_voice_named import N  # noqa: E402
from test_sections import system  # noqa: E402

B = ['B', 0, 4]


def built(*bars, voices=('S', 'A'), lengths=None, **staff):
    s, v = system(1, [[list(b) for b in bars]], [list(voices)]); s['lengths'] = [str(x) for x in lengths or [4] * len(bars)]; v['staves'][0].update(staff)
    fused, vj = dict(systems=[s]), dict(voices=list(voices), systems=[v]); bars, per, _, _ = export.build(fused, vj, None); return fused, vj, bars, per


def lines(bars, per, count=None):
    order = list(range(len(bars))); parts = {v: export.sung(bars, order, ev)[0] for v, ev in per.items()}
    return order, parts, *export.tracks_of(parts, per, bars, order, {}, True, None, count)[1:]


@pytest.mark.parametrize('grace', [[], [B], [B, ['A', 0, 4]]])
@pytest.mark.parametrize('on', [0, 1])
def test_a_note_with_no_line_free_is_told_of_both_voices(grace, on):
    # E4 G4 E5 on one staff of S and A: the G4 is given to both, and neither has a line for it
    _, _, bars, per = built([*([N(0, 1, 'C4', 'C5')] if on else []), N(on, 4 - on, 'E4', 'G4', 'E5', **({'grace': grace} if grace else {}))], *[[N(0, 4, 'C4', 'C5')]] * 3)
    order, parts, of, leaves = lines(bars, per); export.mark_left_out(bars, order, parts, of, leaves, per)
    x, = bars[0]['between']; assert (x['onset'], x['note'], x['left_out']) == (on, 67, ['S', 'A'])
    why = export.between_listed(bars)[0]['why']; assert 'S in bars 1; A in bars 1' in why
    assert export.in_no_line(bars, order, parts, of, leaves, None, {}, export.answered_bars(bars, per), per) == []          # told once


def test_the_beat_of_a_note_in_no_line_is_the_one_it_is_written_at():
    two = N(0, 1, 'C5', 'E5'); three = N(2, 2, 'C5', 'E5', 'G5', grace=[B]); _, _, bars, per = built([two, N(1, 1, 'C5', 'E5'), three], voices=('S',))
    order, parts, _, _ = lines(bars, per); kept = [(F(0), F(4), 72)]
    got = export.in_no_line(bars, order, parts, {'S-upper': 'S'}, [('S-upper', kept)], None, {}, None, per); assert {(x['onset'], x['note']) for x in got if x['note'] == 'G5'} == {('2', 'G5')}
    # tied on to nothing: found by the moment it is played at, told by the one it is written at
    late = {'S': [(F(17, 8), F(15, 8), 79)]}; got = export.in_no_line(bars, order, parts, {}, [('S', kept)], late, {}, None, per); assert [(x['onset'], x['note'], x['tied']) for x in got] == [('2', 'G5', True)]


def test_a_note_the_user_wrote_behind_a_grace_note_is_told_at_its_beat():
    fused, vj, _, _ = built([N(0, 1, 'C5'), N(1, 3, 'E5', grace=[B])], voices=('S',), edits=[dict(col=0, staff=0, onset='1', op='add', pitches=[['G', 0, 4]])])
    assert [(x['onset'], x['note']) for x, _ in export.written_in_no_line(fused, vj, {})] == [('1', 'G4')]


def test_a_note_past_the_end_is_said_as_it_is_written():
    plain, small = (export.past_end(*built([N(0, 2, 'C5'), N(2, 3, 'D5', **more)], voices=('S',))[2:]) for more in ({}, dict(grace=[B])))
    assert plain == small == {0: {0: (['S'], [(F(2), F(3), (('D', 0, 5),))])}} and review.past_end_notes(small[0][0][1])[0]['at_beat'] == '3'


def test_what_becomes_of_a_note_with_a_given_length_names_the_written_beats():
    def told(**more):
        two = lambda: [[N(0, 4, 'C5'), N(5, 1, 'D5', **more)], [N(F(1, 2), F(7, 2), 'D5', **more)]]; fused, vj, _, _ = built(*two(), voices=('S',), lengths=[6, 4])
        s = fused['systems'][0]; s['length_by'] = ['answer', None]; was = system(1, [two()], [['S']])[0]; was['lengths'] = ['4', '4']; as_read.keep([s], [was]); return as_read.ties(fused, vj)
    plain, small = told(), told(grace=[B]); assert 'D5 on beat 2 of bar 2 is a note of bar 1' in plain[0] and 'has of its own, from beat 1.5 on, is still there' in plain[0]
    assert [x for x in small if 'B4' not in x] == plain


@pytest.mark.parametrize('grace', [[B], [B, ['A', 0, 4]]])
def test_a_fermata_behind_grace_notes_is_one(grace):
    n = [dict(N(0, 4, 'C5', **more), fermata=True) for more in ({}, dict(grace=grace))]; _, _, bars, per = built([n[0]], [n[1]], voices=('S',))
    assert len(export.pauses(bars, [0, 1], per)) == 2 and len(export.pauses(bars, [0, 1, 1], per)) == 3


def test_a_grace_note_of_the_same_pitch_is_not_the_note():
    e = dict(staff=0, written=F(1), notes=[(65, False)]); per = {'S': [[dict(e, onset=F(1), dur=F(1, 8), grace=True), dict(e, onset=F(9, 8), dur=F(7, 8), grace=False)]]}
    bars = [dict(L=F(4), between=[dict(onset=F(1), staff=0, note=65, to=['S'])])]; whole = [(F(1), F(1, 8), 65), (F(9, 8), F(7, 8), 65)]
    for line, left in ((whole[1:], []), (whole[:1], ['S'])):
        export.mark_left_out(bars, [0], dict(S=whole), {'S-upper': 'S'}, [('S-upper', line)], per); assert bars[0]['between'][0]['left_out'] == left


def test_a_grace_note_itself_past_the_end_keeps_its_own_length():
    got = export.past_end(*built([N(0, 4, 'C5'), N(4, 1, 'D5', grace=[B, ['A', 0, 4]])], voices=('S',))[2:])
    assert got[0][0][1] == [(F(4), F(1, 8), (('A', 0, 4),)), (F(4), F(1, 8), (('B', 0, 4),)), (F(4), F(1), (('D', 0, 5),))]


@pytest.fixture
def job(tmp_path):
    from test_notes_in_no_line import piece
    def make(voices, notes, more=()):
        d = tmp_path / ('g' if more else 'p'); d.mkdir(); path = piece(d, staff_voices=voices, stacks=((72, 65),) * 4); f = json.load(open(d / 'work' / 'fused.json'))
        f['systems'][0]['staves'][0]['bars'][2].update(events=[dict(N(1, 3, *notes, **more), fermata=True)], status='prior'); json.dump(f, open(d / 'work' / 'fused.json', 'w'))
        v = json.load(open(d / 'work' / 'voices.json')); v['voices'] = list(voices); json.dump(v, open(d / 'work' / 'voices.json', 'w')); return d, path
    return make


@pytest.mark.parametrize('voices, notes, key', [(('S', 'A'), ('E4', 'G4', 'E5'), 'notes_between_listed'), (('S',), ('F4', 'A4', 'C5'), 'notes_in_no_line')])
def test_the_report_says_the_same_with_a_grace_note_as_without(job, monkeypatch, voices, notes, key):
    from test_notes_in_no_line import run
    got = []
    for more in ({}, dict(grace=[B])):
        d, path = job(voices, notes, more); run(path, monkeypatch); rep = json.load(open(d / 'out' / 'export_report.json')); got.append({k: rep.get(k) for k in (key, 'notes_between', 'fermatas')})
    assert got[0] == got[1] and got[0][key] and got[0]['fermatas'] == 1


def test_the_review_list_says_the_same_with_a_grace_note_as_without(job):
    import numpy as np
    from PIL import Image
    got = []
    for more in ({}, dict(grace=[B])):
        d, _ = job(('S', 'A'), ('E4', 'G4', 'E5'), more); (d / 'work' / 'pages').mkdir(exist_ok=True); Image.fromarray(np.full((400, 1200), 255, np.uint8)).save(d / 'work' / 'pages' / 'p-001.png')
        subprocess.run([sys.executable, os.path.join(HERE, '..', 'pipeline', 'review.py'), str(d)], check=True, capture_output=True)
        got.append([x['why'] for x in json.load(open(d / 'out' / 'review' / 'review.json'))['items'] if 'stem' in x['why'] or 'own file' in x['why'] or 'voice only' in x['why']])
    assert got[0] == got[1] and 'S in bars 3; A in bars 3' in got[0][0]
