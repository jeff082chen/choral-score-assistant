"""first-ending: which bars are the first ending of a repeat (export.first_endings), and how the piece is then played."""
import os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import export, playing_order as P  # noqa: E402


def read(n, starts=(), ends=(), **brackets):
    """n bars counted from 1, with the numbers of the brackets read at them: b4='1'. The brackets are what either engine
    saw or both (fuse.py joins them), so a 1 both engines report is the same here as the 1 of one"""
    return [dict(repeat_start=i in starts, repeat_end=i in ends, ending=None, ending_starts=list(brackets.get(f'b{i}', ''))) for i in range(1, n + 1)]


def played(b):
    export.first_endings(b)
    return P.spans(P.bar_order(b))


def test_the_bars_from_the_bracket_to_the_sign_are_played_once():
    assert played(read(8, [2], [5], b4='1')) == '1-5, 2-3, 6-8'
    assert played(read(8, [2], [5], b5='1', b6='2')) == '1-5, 2-4, 6-8'
    assert played(read(8, [], [5], b5='1')) == '1-5, 1-4, 6-8'


@pytest.mark.parametrize('starts, at', [([3], 3), ([1], 1), ([], 1)])
def test_a_repeat_of_one_bar_under_a_1_is_still_a_repeat(starts, at):
    """the whole repeat cannot be its first ending; at the first bar of the piece no sign is printed"""
    assert played(read(5, starts, [at], **{f'b{at}': '1'})) == {3: '1-3, 3-5', 1: '1, 1-5'}[at]


def test_a_longer_repeat_whose_first_bar_has_a_1_is_played_twice():
    assert played(read(6, [2], [4], b2='1')) == '1-4, 2-6'
    assert played(read(6, [], [3], b1='1')) == '1-3, 1-6'
    assert played(read(6, [2], [4], b2='1', b4='1')) == '1-4, 2-3, 5-6'          # and the bracket that is one still counts


def test_a_2_behind_the_sign_gives_the_first_ending_its_last_bar():
    assert played(read(9, [], [6], b7='2')) == '1-6, 1-5, 7-9'
    assert played(read(9, [], [6], b7='3')) == '1-6, 1-9'
    assert played(read(9, [6], [6], b7='2')) == '1-6, 6-9'          # but not where that bar is the whole repeat
    assert played(read(4, [], [1], b2='2')) == '1, 1-4'


def test_a_bracket_that_does_not_belong_to_the_sign_is_not_taken():
    assert played(read(9, [], [6], b2='1')) == '1-6, 1-9'              # five bars before the end: over the limit
    assert played(read(9, [], [6], b3='1')) == '1-6, 1-2, 7-9'         # four
    assert played(read(9, [5], [6], b4='1')) == '1-6, 5-9'             # before the repeat begins
    assert played(read(9, [], [4, 6], b4='1')) == '1-4, 1-3, 5-6, 1-3, 5-9'      # the bracket is the one of the repeat before
    b = read(9, [], [], b4='1')
    assert played(b) == '1-9' and not any(x['ending'] for x in b)       # no sign, no ending: none in the score file either


def test_it_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(export.rules, 'SKIP', {'first-ending'})
    assert played(read(8, [2], [5], b4='1')) == '1-5, 2-8'
