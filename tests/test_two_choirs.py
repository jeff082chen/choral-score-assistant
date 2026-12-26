"""The names of two choirs beside the staves of one system (voices.two_choirs): no name is used, but the question says what it looks like."""
import os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import questions, voices as V  # noqa: E402
from test_layout_recorded import F, G, of_piece, st  # noqa: E402


def row(names):
    return [st('F' if n[0] == 'B' else 'G', n) for n in names.split()]


TWO = 'S1 S2 A T B S1 S2 A B'


@pytest.mark.parametrize('names, second', [
    (TWO, 5), ('S A T B S A T B', 4), ('S A B S A B', 3), ('S1 S2 A S1 S2 A', 3),
    ('S S A T B', None), ('S A T A', None), ('S A S A', None), ('S A T B', None), ('A1 T1 B1 S2 A2 T2 B2', None),       # one choir: a staff more, or numbered parts
    ('S A T B S A T B S A T B', None), ('S A T B S A T', 4)])
def test_the_same_names_twice_from_the_top_are_two_choirs(names, second):
    assert V.two_choirs([[n] for n in names.split()]) == second


def test_a_staff_without_a_name_or_with_two_says_nothing():
    assert V.two_choirs([['S'], ['A'], ['B'], [], ['S'], ['A'], ['B']]) is None and V.two_choirs([['S', 'A'], ['T'], ['B'], ['S'], ['T'], ['B']]) is None
    assert V.two_choirs([['Solo'], ['S'], ['A'], ['B'], ['S'], ['A'], ['B']]) is None


def notes(*rows):
    systems, info = of_piece(rows); rows, names, flags = V.assign(dict(systems=systems), info); return rows, [(f['system'], f['note']) for f in flags]


def test_the_question_says_it_and_which_choir_the_other_systems_look_like():
    _, got = notes(row(TWO), [G, G, G, G, F], [G, G, G, F], [G, F])
    assert [s for s, _ in got] == [0, 1, 2, 3]
    assert 'twice (S1, S2, A, T, B, then S1, S2, A, B): two choirs' in got[0][1] and '"A choir 2"' in got[0][1]
    assert 'as many and with the clefs of choir 1 on page 1 (S1, S2, A, T, B): assumed [' in got[1][1]
    assert 'as many and with the clefs of choir 2 on page 1 (S1, S2, A, B): assumed [' in got[2][1]
    assert 'choir' not in got[3][1]
    assert [questions.why_asked(dict(note=n, uncertain=i > 0)) for i, (_, n) in enumerate(got)] == ['text', 'count', 'count', 'count']


def test_where_both_choirs_are_alike_neither_is_named():
    _, got = notes(row('S A T B S A T B'), [G, G, G, F])
    assert 'two choirs' in got[0][1] and got[-1][0] == 1 and 'assumed [' in got[-1][1] and 'choir' not in got[-1][1]


def test_what_the_staves_are_taken_for_does_not_change(monkeypatch):
    rows = [row(TWO), [G, G, G, G, F], [G, G, G, F]]; now, _ = notes(*rows)
    monkeypatch.setattr(V, 'two_choirs', lambda lab: None); before, got = notes(*rows)
    assert now == before and 'cannot be right there' in got[0][1] and len(got) == 3


def test_another_system_with_text_that_is_no_name_is_still_asked_about():
    _, got = notes(row(TWO), row('S S A T B') + [G, G, G, F])
    assert any('two choirs' in n for _, n in got)
    _, got = notes(row(TWO), [st(label='S'), st(label='S'), st('F', 'B')])
    assert [('two choirs' in n, 'cannot be right there' in n) for _, n in got if 'assumed' not in n] == [(True, False), (False, True)]
