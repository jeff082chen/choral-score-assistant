"""The words printed about order and voices: each rule can be left out by itself, and each of its numbers decides where it says (pipeline/rules.py)"""
import os, sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import names_over as N
import playing_order as P
import rules


def w(text, x, y, h=10):
    return (text, 90, x, y, x + 10 * len(text), y + h)


def systems(tops=(300,), sp=10):
    staves = [dict(top=t, bottom=t + 4 * sp, spacing=sp, x0=0) for t in tops]
    return [dict(page=1, system=0, ncol=2, extents=[(0, 500), (500, 1000)], staves=staves)]


def read(*words, tops=(300,)):
    W = {1: list(words)}; return [d['kind'] for d in P.printed(W, systems(tops)) + N.printed(W, systems(tops))]


ALL = [w('3', 600, 260), w('times', 620, 260), w('D.S.', 700, 260), w('al', 745, 260), w('Fine', 770, 260), w('Fine', 200, 260), w('2x', 300, 260), w('only', 330, 260), w('Soprano', 400, 275)]


def test_each_rule_is_left_out_by_itself(monkeypatch):
    assert read(*ALL) == ['times', 'jump', 'only', 'fine', 'who']
    for name, left in (('direction-order', ['only', 'who']), ('direction-only', ['times', 'jump', 'fine', 'who']), ('direction-who', ['times', 'jump', 'only', 'fine'])):
        monkeypatch.setattr(rules, 'SKIP', {name}); assert read(*ALL) == left


@pytest.mark.parametrize('words, kind, yes', [
    ([w('3', 600, 100), w('times', 620, 109)], 'times', True), ([w('3', 600, 100), w('times', 620, 111)], 'times', False),             # line
    ([w('2x', 600, 270), w('only', 630, 279)], 'only', True), ([w('2x', 600, 270), w('only', 630, 281)], 'only', False),
    ([w('2x', 600, 206), w('only', 630, 206)], 'only', True), ([w('2x', 600, 204), w('only', 630, 204)], 'only', False)])              # over
def test_the_numbers_of_the_order_of_playing(words, kind, yes):
    assert (kind in read(*words)) == yes


@pytest.mark.parametrize('fine, beside, yes', [(206, None, True), (204, None, False), (284, None, True), (286, None, False),             # over, clear
                                               (260, 261, True), (260, 259, False)])                                                      # alone
def test_where_fine_stands(fine, beside, yes):
    words = [w('D.S.', 700, 100), w('al', 745, 100), w('Fine', 770, 100), w('Fine', 200, fine)] + ([w('day', beside, fine)] if beside else [])
    assert ('fine' in read(*words)) == yes


@pytest.mark.parametrize('second, lines', [((168, 100), 1), ((166, 100), 2), ((181, 100), 1), ((183, 100), 2),                     # join_back, join
                                           ((175, 104), 1), ((175, 106), 2)])                                                             # line
def test_what_is_one_text(second, lines):
    assert len(N.runs([w('Soprano', 100, 100), w('x', *second)])) == lines


@pytest.mark.parametrize('second, lines', [((100, 119), 1), ((100, 121), 2), ((119, 115), 1), ((121, 115), 2)])                       # two_lines
def test_what_is_one_name_in_two_lines(second, lines):
    assert len(N.runs([w('SOPRANOS', 100, 100), w('ALTOS', *second)])) == lines


@pytest.mark.parametrize('y, yes', [(196, True), (194, False)])                                                                          # above
def test_how_far_up_a_name_is_looked_for(y, yes):
    assert ('who' in read(w('Soprano', 400, y))) == yes


def test_how_far_a_name_may_stand_from_its_bar_and_its_note():                                                                         # slack
    col = lambda x: N.printed({1: [w('Soprano', x, 275)]}, systems())[0]['col']
    assert (col(491), col(489)) == (1, 0)
    ev = [dict(onset=str(o), dur='1', pitches=[60], rest=False, pos=[x, 0]) for o, x in ((0, 100), (1, 200))]
    s = systems()[0]; s['staves'][0]['bars'] = [dict(events=ev, h=[], a=ev, source='audiveris', status='agree', L='4')]
    assert [N.first_note(s, 0, 0, x)[1] for x in (109, 111)] == [0, 1]
