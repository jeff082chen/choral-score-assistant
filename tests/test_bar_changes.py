"""what a staff is may change from one bar of a system on (answers.json "bars")"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import questions


def rows():
    return [[dict(role='voice', voices=['T']), dict(role='voice', voices=['B'])]]


def test_change_holds_from_its_bar_to_the_end_of_the_system():
    r = rows()
    questions.apply_answers(r, [dict(page=3, system=0)], dict(bars={'p3.s0.b2': ['T+B1', 'B2']}))
    assert questions.role_at(r[0][0], 1)['voices'] == ['T']
    assert questions.role_at(r[0][0], 2)['voices'] == ['T', 'B1']
    assert questions.role_at(r[0][1], 4)['voices'] == ['B2']


def test_later_change_replaces_the_earlier_one():
    r = rows()
    questions.apply_answers(r, [dict(page=3, system=0)], dict(bars={'p3.s0.b3': ['T', 'B'], 'p3.s0.b0': ['T+B1', 'B2']}))
    assert [questions.role_at(r[0][1], c)['voices'] for c in range(5)] == [['B2']] * 3 + [['B']] * 2


def test_change_for_another_number_of_staves_is_not_applied():
    r = rows()
    questions.apply_answers(r, [dict(page=3, system=0)], dict(bars={'p3.s0.b1': ['T']}))
    assert 'changes' not in r[0][0]


def test_change_from_a_moment_of_a_bar():
    r = rows()
    questions.apply_answers(r, [dict(page=3, system=0)], dict(bars={'p3.s0.b2@3/2': ['T+B1', 'B2']}))
    assert questions.role_at(r[0][0], 2, '1')['voices'] == ['T']
    assert questions.role_at(r[0][0], 2, '3/2')['voices'] == ['T', 'B1']
    assert questions.role_at(r[0][0], 3)['voices'] == ['T', 'B1']


def test_swap_holds_from_its_moment_to_the_end_of_its_bar():
    r = rows()
    questions.apply_answers(r, [dict(page=3, system=0)], dict(swaps={'p3.s0.b1@1': ['voice:B']}))
    assert not questions.swapped(r[0][1], 1, '0', 'voice:B') and questions.swapped(r[0][1], 1, '2', 'voice:B')
    assert not questions.swapped(r[0][1], 2, '0', 'voice:B')
