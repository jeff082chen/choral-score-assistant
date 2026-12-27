"""What an answer says of the playing order and the bars do not come to is told in the reply itself, with the reason, and not only in the report of the run after it."""
import json, os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, playing_order  # noqa: E402
from test_forms_take_effect import drawn  # noqa: E402, F401  (16 bars, S and T, no repeat printed)


def said(drawn, capsys, *lines):  # noqa: F811
    """the answers, one after the other -> (what is kept of the playing order, the last reply, the changes it names)"""
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read()
    for x in lines:
        capsys.readouterr(); drawn.step(answer.main, x); told = capsys.readouterr().out
    order = json.loads((drawn.root / 'answers.json').read_text()).get('order') or {}
    return {k: v for k, v in order.items() if v}, told, told.split('What this answer changes (before -> now):\n')[1]


REFUSED = {
    'bars 3-4 are the first ending': 'no repeat ends with bar 4 ("repeat A-4 x2" says so, with A its first bar)',
    'bars 3-4 are no first ending': 'no repeat ends with bar 4, so it has no first ending',
    'S sings bars 3-4 only the 2nd time': 'these bars are played 1 time; the voices sing them each time. If they are repeated, say that with it in one answer: "repeat A-B xN"',
    'X sings bars 3-4 only the last time': 'there is no voice X (voices: S, T)',
}


@pytest.mark.parametrize('line', REFUSED)
def test_what_does_not_come_about_is_said_at_once_and_not_kept(drawn, capsys, line):  # noqa: F811
    order, told, changes = said(drawn, capsys, line)
    assert order == {} and 'NOT APPLIED' in told and REFUSED[line] in told and changes.startswith('  nothing\n'), told
    assert told.count('only the') <= 2 and 'left out the last time' not in told          # not also told as understood


@pytest.mark.parametrize('line', ['repeat 2-6 x2\nbars 5-6 are the first ending', 'bars 5-6 are the first ending\nrepeat 2-6 x2', 'S sings bars 3-4 only the 2nd time; repeat 2-6 x2', 'X, S sings bars 3-4 only the 2nd time; repeat 2-6 x2'])
def test_it_is_judged_with_all_of_the_answer_whatever_comes_first(drawn, capsys, line):  # noqa: F811
    order, told, changes = said(drawn, capsys, line)
    assert set(order) in ({'times', 'endings'}, {'times', 'only'}) and ('NOT ' in told) == line.startswith('X') and changes.count(' -> ') == 2, told
    assert all(x['voices'] == ['S'] for x in order.get('only') or [])


def test_what_was_said_before_stands_where_the_new_words_do_not_fit(drawn, capsys):  # noqa: F811
    first = 'repeat 2-6 x2\nbars 5-6 are the first ending\nS sings bars 3-4 only the 2nd time'; was = said(drawn, capsys, first)[0]
    for x, why in (('bars 1-6 are the first ending', 'the repeat goes back to bar 2'), ('S sings bars 3-4 only the 5th time', 'played 2 times')):
        order, told, changes = said(drawn, capsys, first, x); assert order == was and why in told and changes.startswith('  nothing\n'), told


def test_an_answer_that_undoes_an_earlier_one_says_so(drawn, capsys):  # noqa: F811
    order, told, _ = said(drawn, capsys, 'repeat 2-6 x2\nbars 5-6 are the first ending', 'repeat 2-6 x1')
    assert 'NOT APPLIED with this answer: bars 5-6 are not taken as a first ending' in told and order['endings']          # it is his; it holds again with the repeat
    order, told, _ = said(drawn, capsys, 'repeat 2-6 x2\nbars 5-6 are the first ending', 'repeat 2-6 x1', 'S sings bar 9 every time'); assert 'NOT ' not in told          # said once


def test_an_order_that_is_the_same_as_before_is_said_to_be(drawn, capsys):  # noqa: F811
    same = 'the bars are played in the same order as before'
    assert same in said(drawn, capsys, 'repeat 3-6 x1')[2] and same not in said(drawn, capsys, 'repeat 3-6 x2')[2]
    assert same in said(drawn, capsys, 'repeat 3-6 x2', 'bar 6 is no first ending')[2] and same not in said(drawn, capsys, 'repeat 3-6 x2', 'tempo half = 60')[2]


def test_jumps(drawn, capsys):  # noqa: F811
    order, told, _ = said(drawn, capsys, 'after bar 8 go back to bar 1, stop at bar 4; after bar 12 go back to bar 2')
    assert len(order['jumps']) == 1 and 'after bar 12 go back to bar 2: the jump after bar 12 is not taken: that bar is not played' in told and 'after bar 8 back to bar 1' in told, told
    order, told, _ = said(drawn, capsys, 'after bar 8 go back to bar 1, stop at bar 4'); assert order['jumps'][0]['stop'] and 'NOT ' not in told
    order, told, _ = said(drawn, capsys, 'repeat 2-6 x2\nbars 5-6 are the first ending\nafter bar 8 go back to bar 1, stop at bar 5')
    assert 'the end at bar 5 is not reached (it stands in a first ending' in told and 'jumps' not in order, told


def test_the_reply_and_the_report_go_by_the_same_words():
    ss = [dict(page=1, system=0, ncol=4, repeats=[(0, 0)] * 4, staves=[{}] * 2)]; at = playing_order.slots(ss)
    order = dict(endings=[{'from': at[1], 'to': at[2]}], only=[{'from': at[0], 'to': at[1], 'voices': ['S'], 'times': [2]}])
    a, b = playing_order.undone(ss, order, ['S']); assert a.startswith('bars 2-3 are not taken as a first ending') and b == 'S, bars 1-2 only the 2nd time: these bars are played 1 time; the voices sing them each time'
    assert playing_order.undone([dict(ss[0], repeats=None)], order, ['S']) == [] == playing_order.undone(ss, None, ['S'])
    gone = dict(endings=[{'from': 'p9.s0.b0', 'to': 'p9.s0.b1'}], left_out=[{'from': at[0], 'to': at[3]}]); a, b = playing_order.undone(ss, gone, ['S'])
    assert 'there is no such bar as the pages are read now' in a and b.startswith('bars 1-4 are not left out')


def test_bars_left_out_are_not_sung_at_all(drawn, capsys):  # noqa: F811
    order, told, _ = said(drawn, capsys, 'repeat 2-6 x2', 'leave out bars 9-10', 'S sings bars 9-10 only the last time')
    assert 'only' not in order and 'these bars are played 0 times' in told, told


def test_an_older_answer_of_a_voice_there_is_not_is_not_told_as_new(drawn, capsys):  # noqa: F811
    kept = said(drawn, capsys, 'repeat 2-6 x2; S sings bars 3-4 only the 2nd time')[0]; p = drawn.root / 'answers.json'; d = json.loads(p.read_text()); d['order']['only'][0]['voices'] = ['X']; p.write_text(json.dumps(d))
    capsys.readouterr(); drawn.step(answer.main, 'tempo half = 60'); assert 'NOT ' not in capsys.readouterr().out and json.loads(p.read_text())['order']['only'] == [dict(kept['only'][0], voices=['X'])]


def test_a_stop_a_later_jump_leads_past_is_not_reached(drawn, capsys):  # noqa: F811
    order, told, _ = said(drawn, capsys, 'after bar 8 go back to bar 1, stop at bar 12; after bar 10 go back to bar 2')
    assert [x['after'] for x in order['jumps']] == ['p2.s0.b1'] and 'the end at bar 12 is not reached' in told, told
