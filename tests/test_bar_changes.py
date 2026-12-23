"""what a staff is may change from one bar of a system on (answers.json "bars")"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import places, questions

SYSTEM = dict(page=3, system=0, ncol=5)


def said(at, *names, more=None, to=None):
    """every staff of the system is another from a moment on"""
    old = more['systems']['p3.s0']['changes'] if more else []
    return dict(systems={'p3.s0': dict(changes=old + [dict(staff=k, voices=v, **{'from': at}, **({'to': to} if to else {})) for k, v in enumerate(names)])})


def rows():
    return [[dict(role='voice', voices=['T']), dict(role='voice', voices=['B'])]]


def test_change_holds_from_its_bar_to_the_end_of_the_system():
    r = rows()
    questions.apply_answers(r, [SYSTEM], said('b2', 'T+B1', 'B2'))
    assert questions.role_at(r[0][0], 1)['voices'] == ['T']
    assert questions.role_at(r[0][0], 2)['voices'] == ['T', 'B1']
    assert questions.role_at(r[0][1], 4)['voices'] == ['B2']


def test_later_change_replaces_the_earlier_one():
    r = rows()
    questions.apply_answers(r, [SYSTEM], said('b3', 'T', 'B', more=said('b0', 'T+B1', 'B2')))
    assert [questions.role_at(r[0][1], c)['voices'] for c in range(5)] == [['B2']] * 3 + [['B']] * 2


def test_a_change_to_a_bar_ends_with_it_and_what_held_before_holds_again():
    r = rows()
    questions.apply_answers(r, [SYSTEM], dict(systems={'p3.s0': dict(changes=[
        {'staff': 0, 'from': 'b0', 'voices': 'S'}, {'staff': 0, 'from': 'b1@2', 'to': 'b2', 'voices': 'S Solo'}])}))
    assert [questions.role_at(r[0][0], c, on)['voices'] for c, on in ((0, 0), (1, '1'), (1, '2'), (2, '3'), (3, 0), (4, 0))] == [['S'], ['S'], ['S Solo'], ['S Solo'], ['S'], ['S']]
    assert 'changes' not in r[0][1] and not r[0][1].get('answered')


def test_a_change_to_the_last_bar_leaves_nothing_behind_it():
    r = rows(); questions.apply_answers(r, [SYSTEM], said('b3', 'S', 'A', to='b4'))
    assert r[0][0]['changes'] == [dict(col=3, onset='0', role='voice', voices=['S'])]
    r = rows(); questions.apply_answers(r, [SYSTEM], said('b3', 'S', 'A', to='b3'))
    assert r[0][0]['changes'][1:] == [dict(col=4, onset='0', role='voice', voices=['T'])]


def test_staves_named_one_by_one_leave_the_others_as_read():
    r = rows(); questions.apply_answers(r, [SYSTEM], dict(systems={'p3.s0': dict(staves=[None, 'piano'])}))
    assert (r[0][0]['voices'], r[0][1]['role'], r[0][0].get('answered'), r[0][1]['answered']) == (['T'], 'keyboard', None, True)


def test_change_from_a_moment_of_a_bar():
    r = rows()
    questions.apply_answers(r, [SYSTEM], said('b2@3/2', 'T+B1', 'B2'))
    assert questions.role_at(r[0][0], 2, '1')['voices'] == ['T']
    assert questions.role_at(r[0][0], 2, '3/2')['voices'] == ['T', 'B1']
    assert questions.role_at(r[0][0], 3)['voices'] == ['T', 'B1']


def test_swap_holds_from_its_moment_to_the_end_of_its_bar():
    r = rows()
    questions.apply_answers(r, [SYSTEM], dict(swaps={'p3.s0.b1@1': ['voice:B']}))
    assert not questions.swapped(r[0][1], 1, '0', 'voice:B') and questions.swapped(r[0][1], 1, '2', 'voice:B')
    assert not questions.swapped(r[0][1], 2, '0', 'voice:B')


def test_a_change_that_ends_while_a_later_one_holds_is_no_moment_of_its_own():
    r = rows(); questions.apply_answers(r, [SYSTEM], dict(systems={'p3.s0': dict(changes=[
        {'staff': 0, 'from': 'b1', 'to': 'b2', 'voices': 'S'}, {'staff': 0, 'from': 'b2', 'voices': 'A'}])}))
    assert [(c['col'], c['voices']) for c in r[0][0]['changes']] == [(1, ['S']), (2, ['A'])]
