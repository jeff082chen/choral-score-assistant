"""The bar a tempo direction belongs to (voices.tempo_words, voices.tempo_col)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import voices

BARS = [(100, 500), (500, 900), (900, 1300)]
SP = 20


def word(text, x0, x1, y=50):
    return [text, 90, x0, y, x1, y + 20]


def cols(words):
    return [(kind, voices.tempo_col(BARS, x, x1, SP)) for x, x1, kind in voices.tempo_words(words)]


def test_a_word_that_starts_before_the_bar_line_belongs_to_the_bar_its_middle_stands_over():
    assert cols([word('rit.', 470, 540)]) == [('slower', 1)]


def test_a_word_that_only_reaches_over_the_bar_line_stays_in_its_bar():
    assert cols([word('rit.', 440, 520)]) == [('slower', 0)]
    assert cols([word('rit.', 484, 514)]) == [('slower', 0)]       # within a staff space of the line: no allowance for words


def test_the_middle_of_two_words_is_that_of_both():
    assert voices.tempo_words([word('a', 460, 470), word('tempo', 480, 560)]) == [(460, 560, 'a tempo')]
    assert cols([word('a', 460, 470), word('tempo', 480, 560)]) == [('a tempo', 1)]


def test_a_word_beside_the_direction_does_not_move_its_middle():
    assert voices.tempo_words([word('rit.', 440, 490), word('dolce', 500, 600)]) == [(440, 490, 'slower')]
    assert cols([word('poco', 400, 460), word('rit.', 470, 540)]) == [('slower', 1)]


def test_a_metronome_mark_has_its_left_edge_only_and_may_start_a_space_before_its_bar():
    assert voices.tempo_col(BARS, 485, None, SP) == 1
    assert voices.tempo_col(BARS, 475, None, SP) == 0


def test_a_direction_left_of_the_first_bar_is_in_the_first():
    assert voices.tempo_col(BARS, 10, 40, SP) == 0 and voices.tempo_col(BARS, 10, None, SP) == 0


def test_marks_and_words_come_left_to_right_each_at_its_own_bar():
    from fractions import Fraction as F
    got = voices.tempo_events([word('rit.', 470, 540), word('dolce', 600, 700)], [(885, 60, F(3, 2), True), (110, 72, F(1), True)], BARS, SP)
    assert got == [dict(x=110, kind='mark', bpm=72.0, printed=72, unit='1', col=0), dict(x=470, kind='slower', col=1),
                   dict(x=885, kind='mark', bpm=90.0, printed=60, unit='3/2', col=2)]


def test_an_abbreviation_that_is_an_ordinary_word_is_a_direction_only_with_its_full_stop():
    kinds = lambda *ws: [k for _, _, k in voices.tempo_words([word(t, 100 + 100 * i, 180 + 100 * i) for i, t in enumerate(ws)])]
    assert kinds('String', 'Bass') == kinds('string') == []
    assert kinds('string.') == kinds('stringendo') == ['faster']
    assert kinds('rit') == kinds('rit.') == kinds('rall') == ['slower'] and kinds('accel') == ['faster']      # no such words: the OCR loses many stops
