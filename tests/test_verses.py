"""Numbered verses under a staff with no repeat sign (rules: verses-numbered) are asked about and change nothing by themselves"""
import os, sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import playing_order as P, questions, rules  # noqa: E402

SP = 10


def systems(n=2, **kw):
    """n systems of a page, each a voice (bottom 140) over a keyboard staff, four bars"""
    return [dict(dict(page=1, system=2 * i, ncol=4, lengths=['4'] * 4, repeats=[(0, 0)] * 4, conflicts=[],
                      staves=[dict(top=100 + 400 * i, bottom=140 + 400 * i, spacing=SP, bars=[]), dict(top=300 + 400 * i, bottom=340 + 400 * i, spacing=SP, bars=[])]), **kw) for i in range(n)]


def voices(n=2):
    return dict(voices=['S'], tempos=[[1, 0, 0, 60]], systems=[dict(page=1, system=2 * i, staves=[dict(role='voice', voices=['S']), dict(role='keyboard', voices=[])]) for i in range(n)])


def words(*rows):
    """(text, left edge, middle)"""
    return {1: [(t, 90, x, y - 5, x + 12, y + 5) for t, x, y in rows]}


def under(*numbers, x=200, top=160, step=20):
    return [(f'{n}.', x, top + step * i) for i, n in enumerate(numbers)]


found = lambda w, s=None: [(d['system'], d['staff'], d['numbers']) for d in P.printed(w, s or systems()) if d['kind'] == 'verses']


@pytest.mark.parametrize('numbers, yes', [((1, 2), True), ((1, 2, 4), True), ((2, 4, 6), True), ((1, 3, 5), True), ((1,), False), ((3, 4), False), ((1, 4), False), ((2, 1), False), ((1, 2, 5, 3), False)])
def test_numbers_that_rise_from_the_first_or_the_second_verse(numbers, yes):
    assert found(words(*under(*numbers))) == ([(0, 0, list(numbers))] if yes else [])


def test_they_stand_under_each_other_between_their_staff_and_the_next():
    assert found(words(('1.', 200, 160), ('2.', 209, 180))) and not found(words(('1.', 200, 160), ('2.', 211, 180)))
    assert not found(words(('1.', 200, 120), ('2.', 200, 180))) and not found(words(('1.', 200, 280), ('2.', 200, 320)))         # on the staff; on both sides of the next one
    assert found(words(*under(1, 2, top=560))) == [(1, 0, [1, 2])] and found(words(*under(1, 2, top=440))) == [(0, 1, [1, 2])]      # under the last staff: down to the next system
    assert not found(words(('1', 200, 160), ('2', 200, 180))) and not found(words(('1.', 200, 160), ('2.5', 200, 180)))


def test_the_lyrics_of_the_staff_are_looked_at_too_and_one_number_read_twice_is_one():
    s = systems(); s[0]['staves'][0]['lyric_text'] = dict(bands=[(155, 165), (175, 185)], lines=[[dict(text='1.', x0=201)], [dict(text='2.', x0=201), dict(text='Oh', x0=230)]])
    assert found(words(), s) == [(0, 0, [1, 2])] == found(words(('1.', 200, 161)), s)
    assert found(words(('1.', 200, 168)), s) == [(0, 0, [1, 2])]                                # not measured at quite the same height


def test_the_longest_row_of_numbers_is_taken():
    assert found(words(*under(1, 2), *under(1, 2, 3, x=300))) == [(0, 0, [1, 2, 3])] == found(words(*under(1, 2, 3), *under(1, 2, x=300)))


def test_the_rule_can_be_left_out(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'verses-numbered'}); assert not found(words(*under(1, 2)))


def open_(w, s=None, order=None, v=None):
    s = s or systems(); return P.verses_open(P.printed(w, s), s, v or voices(), questions.repeats_read(s), order)


def test_only_a_voice_with_no_repeat_read_and_nothing_said_is_asked_about():
    w = words(*under(1, 2)); assert [d['system'] for d in open_(w)] == [0] and open_(words(*under(1, 2, top=360))) == []           # the keyboard staff
    s = systems(); s[0]['repeats'] = [(0, 0), (4, 0), (0, 0), (0, 4)]; assert open_(w, s) == []                                      # the repeat begins in the second bar
    s = systems(); s[1]['repeats'] = [(4, 0), (0, 0), (0, 0), (0, 4)]; assert len(open_(w, s)) == 1
    said = lambda a, b: dict(times=[{'from': a, 'to': b, 'times': 2}]); assert open_(w, order=said('p1.s0.b1', 'p1.s2.b0')) == [] and len(open_(w, order=said('p1.s2.b0', 'p1.s2.b3'))) == 1


def test_one_question_names_every_place_and_leaves_the_bars_open():
    s = systems(); d = open_(words(*under(1, 3), *under(2, 4, 6, top=560)), s); q, = P.verses_asked(d, s)
    assert (q['kind'], q['system'], q['page']) == ('playing order', 0, 1) and 'page 1 system 1, which begins with bar 1: 1. 3.; page 1 system 2, which begins with bar 5: 2. 4. 6.' in q['note']
    assert '"repeat A-B xN"' in q['note'] and 'one answer for each such passage' in q['note'] and 'Without an answer they are played once' in q['note'] and P.verses_asked([], s) == []
    v = dict(voices(), directions=P.printed(words(*under(1, 2)), s)); q, = [x for x in questions.find(dict(systems=s), v, {}) if 'Numbered verses' in x['note']]
    assert 'one answer for each' not in q['note'] and not P.take('repeat A-B xN', s, {})[0]


def test_the_staff_with_more_numbers_stands_for_its_system():
    s = systems(); v = voices(); v['systems'][0]['staves'][1] = dict(role='voice', voices=['A'])
    for a, b in (((1, 2), (1, 2, 3)), ((1, 2, 3), (1, 2))):
        d, = open_(words(*under(*a), *under(*b, top=360)), s, v=v); assert d['numbers'] == [1, 2, 3]
