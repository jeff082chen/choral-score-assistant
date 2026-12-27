"""Bars of double whole notes read as whole notes (rules: breve-asked) are asked about, and get their length from the answer alone"""
import copy, json, os, sys
from fractions import Fraction as F

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import answer_form, breves as B, places, questions, rules, was_is  # noqa: E402


def ev(*durs, rest=False):
    out, t = [], 0
    for d in durs:
        out.append(dict(onset=str(t), dur=str(d), rest=rest, pitches=[] if rest else [60])); t += d
    return out


def bar(h, a=None, events=None):
    return dict(h=h, a=a, events=h if events is None else events)


MOVES, HOLDS = bar(ev(4, 2, 2)), bar(ev(4))


def piece(*cols, L='4'):
    """one system on each of two pages; cols: the bars of the first, each its staves top down; the second has one ordinary bar"""
    make = lambda page, cs, L: dict(page=page, system=0, ncol=len(cs), lengths=[L] * len(cs), staves=[dict(bars=[c[k] for c in cs]) for k in range(len(cs[0]))])
    return [make(1, cols, L), make(2, [(HOLDS, HOLDS, HOLDS)], '4')]


def test_a_bar_where_one_staff_fills_eight_and_the_others_hold_a_whole_note_is_found():
    assert B.found(piece((MOVES, HOLDS, HOLDS))) == [(0, 0)] == B.found(piece((MOVES, bar([], []), bar(ev(4, rest=True)))))      # an empty staff; a whole rest


@pytest.mark.parametrize('other', [bar(ev(2, 2)), bar(ev(4), a=ev(4)), bar(ev(4), a=ev(4, rest=True)), bar(ev(4), a=ev(8)), bar(ev(2)), bar(ev(4), events=ev(2)), bar([], a=ev(4), events=ev(4)), bar([], [])])
def test_a_staff_that_holds_anything_else_speaks_against_it(other):
    assert B.found(piece((MOVES, HOLDS, other) if other['events'] else (MOVES, other, other))) == []


def test_the_staff_that_moves_needs_two_notes_and_the_bar_four_quarters():
    assert B.found(piece((bar(ev(8)), HOLDS, HOLDS))) == [] == B.found(piece((MOVES, HOLDS, HOLDS), L='8')) and B.found(piece((bar(ev(4, 2, 1)), HOLDS, HOLDS))) == []
    assert B.found(piece((MOVES, HOLDS, bar(ev(4), a=ev(8, rest=True))))) == [(0, 0)]               # Audiveris reads the breve rest


@pytest.mark.parametrize('name', ['breve-asked', 'breve'])
def test_without_the_rule_or_the_one_the_answer_needs_nothing_is_asked(monkeypatch, name):
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {name}); assert B.asked(piece((MOVES, HOLDS, HOLDS))) == []


def test_one_question_lists_the_bars_and_its_line_is_understood():
    yes, no = (MOVES, HOLDS, HOLDS), (HOLDS, HOLDS, HOLDS); s = piece(no, yes, yes, no, yes); q, = B.asked(s); p = questions.asked_as(q, {}, {})
    assert p['copy'] == ['bars 2-3, 5 are 8 beats long'] and p['lines'] == ['?'] and 'Without an answer these bars stay 4 beats long' in q['note'] and (q['page'], q['system'], q['bar']) == (1, 0, 2)
    out = {}; told, bad, rest = B.take(p['copy'][0], s, out)
    assert out == dict(lengths={'p1.s0.b1': 8, 'p1.s0.b2': 8, 'p1.s0.b4': 8}) and told == ['bars 2-3, 5: 8 beats long'] and not bad and not rest.strip() and answer_form.split(out) == (out, [])
    q, = B.asked(piece(yes)); assert questions.asked_as(q, {}, {})['copy'] == ['bar 1 is 8 beats long'] and 'this bar stays 4 beats long' in q['note']
    assert B.asked(piece(no)) == []


@pytest.mark.parametrize('said, keys', [('第 2-3、5 小節是 8 拍', '124'), ('bars 2 to 3 and 5 are 8 beats long', '124'), ('bar 1 is 8 beats long', '0'), ('第 1 小節是 8 拍', '0')])
def test_the_ways_to_say_it(said, keys):
    out = {}; assert not B.take(said, piece(*[(HOLDS,) * 3] * 5), out)[1] and list(out['lengths']) == [f'p1.s0.b{k}' for k in keys]


@pytest.mark.parametrize('said', ['bar 9 is 8 beats long', 'bars 3-2 are 8 beats long', 'bar 0 is 8 beats long', 'bar 1 is 17 beats long', 'bar 1 is 0.25 beats long', 'bar 1 is 3.3 beats long', 'bar 1 is 0 beats long', 'bar 1 is 3/0 beats long',
                                  'bar 1 is 6 black notes long', '第 1 小節是 6 個黑音符長', 'bar 1 is as long as read', 'bar 1 is 3 beats long, bar 1 is 5 beats long', 'bar 1 is 3 beats long, bar 1 is as long as read', 'bar 1 is 4 beats long, bar 1 is as long as read', '第 1 小節照讀到的長度'])
def test_what_cannot_be_done_is_said_and_changes_nothing(said):
    out = {}; told, bad, _ = B.take(said, piece((HOLDS,) * 3), out); assert not told and len(bad) == (2 if ', ' in said else 1) and not out.get('lengths')


WHOLE_BY_A = bar([], ev(4), ev(4))       # Audiveris alone reads the whole note


@pytest.mark.parametrize('staff, stays', [(HOLDS, False), (bar(ev(8), events=ev(4)), False), (bar(ev(4), a=ev(4)), True), (WHOLE_BY_A, True), (bar(ev(4), a=ev(4, rest=True)), False), (bar(ev(2, 2), a=ev(4), events=ev(4)), True),
                                          (bar(ev(4, rest=True)), False), (bar([], ev(4, rest=True), ev(4, rest=True)), False), (bar([], [], ev(4, 4)[1:]), False), (MOVES, False), (bar([]), False), (bar(ev(4), a=ev(2, 2), events=ev(2, 2)), False)])
def test_which_whole_notes_stay_four_beats_long(staff, stays):
    assert B.stays(staff) is stays


@pytest.mark.parametrize('name', ['breve-answered', 'breve'])
def test_without_the_rule_every_whole_note_stays(monkeypatch, name):
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {name}); assert B.stays(HOLDS)


def test_the_user_is_told_where_a_whole_note_stays_four_beats_long():
    s = piece((MOVES, HOLDS, HOLDS), (HOLDS, WHOLE_BY_A, HOLDS), (HOLDS,) * 3, (WHOLE_BY_A, HOLDS, WHOLE_BY_A))
    told, _, _ = B.take('bars 1-4 are 8 beats long', s, {}); assert told[0].startswith('bars 1-4: 8 beats long. NOTE: in bar 2 (staff 2 from the top), bar 4 (staff 1, 3 from the top) the whole note stays 4 beats long')
    assert B.take('bars 1, 3 are 8 beats long', s, {})[0] == ['bars 1, 3: 8 beats long']
    at = B.playing_order.slots(s); assert len(B.reported({'p1.s0.b0': 8}, at, s)) == 1 and B.reported({'p1.s0.b1': 8}, at, s)[1].startswith('- In bar 2 (staff 2 from the top) the whole note stays')
    out = dict(lengths={'p1.s0.b1': 8}); assert 'NOTE' not in B.take('bar 2 is 4 beats long', s, out)[0][0]


def test_the_user_is_told_of_a_bar_beside_it_that_was_asked_about_and_not_answered():
    yes, no = (MOVES, HOLDS, HOLDS), (HOLDS,) * 3; s = piece(yes, no, yes, yes, no); out = {}; told, _, _ = B.take('bar 2 is 8 beats long', s, out)
    assert told[0].startswith('bar 2: 8 beats long. NOTE: bars 1, 3, next to it, were asked about too and stay 4 beats long')
    assert B.take('bar 1 is 8 beats long', s, out)[0][0].startswith('bar 1: 8 beats long. NOTE: bar 3, next to them, was asked about too and stays') and B.take('bars 3-4 are 8 beats long', s, out)[0] == ['bars 3-4: 8 beats long']
    assert B.beside([5], s).startswith('bar 4,') and B.beside([6], s) == '' and 'next to' not in B.take('bar 1 is 4 beats long', s, out)[0][0]
    at = B.playing_order.slots(s); assert B.reported({'p1.s0.b1': 8}, at, s)[1].startswith('- Bars 1, 3, next to it, were asked')


def signed(s, *metres, key='metre_a'):
    """the time signature the engine has in force at each bar of the first system"""
    s[0][key] = list(metres); return s


@pytest.mark.parametrize('col, L, metre, want', [
    ((HOLDS,) * 3, '4', [4, 2], True), ((HOLDS, bar([]), bar(ev(4, rest=True))), '4', [4, 2], True), ((HOLDS,) * 3, '4', [2, 1], True),
    ((HOLDS,) * 3, '4', [4, 4], False), ((HOLDS,) * 3, '4', None, False), ((HOLDS,) * 3, '8', [4, 2], False), ((HOLDS, HOLDS, bar(ev(2, 2))), '4', [4, 2], False), ((HOLDS, HOLDS, bar(ev(2))), '4', [4, 2], False),
    ((bar(ev(4, rest=True)),) * 3, '4', [4, 2], False), ((HOLDS, HOLDS, bar([], events=[dict(ev(4)[0], onset='4')])), '4', [4, 2], False), ((MOVES, HOLDS, HOLDS), '4', [4, 2], False), ((bar(ev(2)),) * 3, '2', [4, 2], False)])
def test_a_bar_of_whole_notes_alone_is_looked_at_under_a_signature_of_eight(col, L, metre, want):
    assert ((0, 0) in B.alone(signed(piece(col, L=L), metre))) is want


def test_the_signature_holds_until_another_is_read():
    s = signed(piece(*[(HOLDS,) * 3] * 4), None, [4, 2], None, [4, 4]); assert B.alone(s) == [(0, 1), (0, 2)]
    assert B.alone(signed(piece(*[(HOLDS,) * 3] * 2), [4, 2], None, key='metre_h')) == [(0, 0), (0, 1), (1, 0)]          # into the next system


@pytest.mark.parametrize('name', ['breve-alone', 'breve'])
def test_without_the_rule_they_are_not_listed(monkeypatch, name):
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {name}); assert B.alone(signed(piece((HOLDS,) * 3), [4, 2])) == []


def test_these_bars_are_in_no_line_to_copy():
    s = signed(piece((HOLDS,) * 3, (HOLDS,) * 3), [4, 2], [4, 4]); q, = B.asked(s); p = questions.asked_as(q, {}, {})
    assert (p['copy'], p['lines'], q['look'], q['bar']) == ([], ['bar N is 8 beats long'], [1], 1) and 'look at bar 1 on the page' in q['note'] and not B.take('bar N is 8 beats long', s, {})[0]
    s = signed(piece((HOLDS,) * 3, (MOVES, HOLDS, HOLDS)), [4, 2], [4, 4]); q, = B.asked(s); p = q['parts']
    assert (p['copy'], p['lines'], q['look'], q['bar']) == (['bar 2 is 8 beats long'], ['?'], [1], 1) and 'the bar it names, this is the line' in p['filling'][0] and 'look at bar 1 on the page' in p['filling'][1] and 'printed in bar 2, answer "bar 2 is' in q['note']
    assert 'look' not in B.asked(piece((MOVES, HOLDS, HOLDS)))[0]


def test_a_bar_of_rest_an_answer_put_in_has_no_length_to_give():
    s = piece((HOLDS,) * 3); s[0]['rests'] = {0: dict(before=2)}; assert B.take('bar 1 is 8 beats long', s, {})[1] and B.take('bar 3 is 8 beats long', s, {})[0]


def test_it_is_taken_back_kept_by_place_and_shown_before_and_after():
    s = piece((HOLDS,) * 3, (HOLDS,) * 3); out = {}; B.take('bars 1-2 are 8 beats long', s, out); before = copy.deepcopy(out)
    v = dict(voices=[], systems=[dict(staves=[]) for _ in s])
    assert was_is.lines({}, out, s, v) == ['bars 1-2, length: as read -> 8 beats long'] and B.said_of(out, 1, 0) == {0: 8, 1: 8} and B.said_of(out, 2, 0) == {} == B.said_of(None, 1, 0)
    B.take('bar 2 is 4 beats long', s, out); assert out['lengths'] == {'p1.s0.b0': 8, 'p1.s0.b1': 4} and was_is.lines(before, out, s, v) == ['bar 2, length: 8 beats long -> 4 beats long']
    now = {'p1.s0': dict(bars=2, staves=[[0, 1]], read='', number=1)}
    assert places.misfit(8, ['p1.s0.b1'], now, {}) is None and 'there is no page 1 system 1 bar 3' in places.misfit(8, ['p1.s0.b2'], now, {})
    assert places.without(before, {'lengths p1.s0.b1'})['lengths'] == {'p1.s0.b0': 8}


def test_that_a_bar_is_as_long_as_read_is_an_answer():
    yes, whole, other = (MOVES, HOLDS, HOLDS), (HOLDS,) * 3, (bar(ev(2, 2)),) * 3; s = signed(piece(yes, whole, yes, other), [4, 2], [4, 2], [4, 2], [4, 4]); at = B.playing_order.slots(s); v = dict(voices=[], systems=[dict(staves=[]) for _ in s])
    now = lambda out: [dict(s[0], lengths=[str(B.said_of(out, 1, 0).get(c, 4)) for c in range(4)]), s[1]]         # as fuse.py makes them
    lines = lambda out: [(q['parts']['copy'], q.get('look')) for q in B.asked(now(out), out.get('lengths'))]; assert lines({}) == [(['bars 1, 3 are 8 beats long'], [2])]
    assert '"bar N is 4 beats long" says so' in B.asked(s)[0]['note'] and '"bar N is 4 beats long" says so' in ' '.join(B.asked(s)[0]['parts']['filling'])
    out = {}; told, bad, _ = B.take('bar 2 is 4 beats long', s, out); assert told == ['bar 2: 4 beats long, and not asked about again'] and not bad and out == dict(lengths={'p1.s0.b1': 4}) and answer_form.split(out) == (out, [])
    assert lines(out) == [(['bars 1, 3 are 8 beats long'], None)] and B.said_of(out, 1, 0) == {1: 4} and was_is.lines({}, out, s, v) == ['bar 2, length: as read -> 4 beats long']
    assert B.reported(out['lengths'], at, s) == ['- bar 2: 4 beats. "bar 2 is as long as read" takes it back for bar 2.']
    told, _, _ = B.take('第 1 小節是 8 拍，第 3 小節是 4 拍', s, out); assert out['lengths'] == {'p1.s0.b0': 8, 'p1.s0.b1': 4, 'p1.s0.b2': 4} and len(told) == 2 and lines(out) == [] and B.said_of(out, 1, 0) == {0: 8, 1: 4, 2: 4}
    assert B.reported(out['lengths'], at, s) == ['- bar 1: 8 beats. "bar 1 is as long as read" takes it back for bar 1.', '- bars 2-3: 4 beats. "bar 2 is as long as read" takes it back for bar 2.',
                                                  '- In bar 3 (staff 1 from the top) the notes that were read do not end where the bar ends now: please look at them on the page.']
    before = copy.deepcopy(out); B.take('bar 1 is 4 beats long', s, out); B.take('bars 2-3 are 8 beats long', s, out); assert out['lengths'] == {'p1.s0.b0': 4, 'p1.s0.b1': 8, 'p1.s0.b2': 8} and lines(out) == []        # said otherwise later
    assert was_is.lines(before, out, s, v) == ['bar 1, length: 8 beats long -> 4 beats long', 'bars 2-3, length: 4 beats long -> 8 beats long']


def test_four_beats_can_be_given_to_any_bar():
    s = piece((MOVES, HOLDS, HOLDS), (bar(ev(2, 1)),) * 3); out = {}; told, bad, _ = B.take('bars 1-2 are 4 beats long', s, out)
    assert out['lengths'] == {'p1.s0.b0': 4, 'p1.s0.b1': 4} and told[0].startswith('bars 1-2: 4 beats long. NOTE: in bar 1 (staff 1 from the top), bar 2 (staff 1-3 from the top) the notes') and not bad


@pytest.mark.parametrize('said, want', [
    ('bar 2 is 3 beats long', 3), ('bar 2 is 2.5 beats long', '5/2'), ('bar 2 is 5/2 beats long', '5/2'), ('bar 2 is 1 beat long', 1), ('Bar 2 is 6 eighth notes long', 3), ('bar 2 is 2 dotted quarter notes long', 3), ('bar 2 is 1 half note long', 2),
    ('第 2 小節是 3 拍', 3), ('第 2 小節是 2.5 拍長', '5/2'), ('第 2 小節是 6 個八分音符長', 3), ('第 2 小節是 2 個附點四分音符', 3), ('bar 2 is 16 beats long', 16), ('bar 2 is 1/2 beats long', '1/2'), ('bar 2 is 3.125 beats long', '25/8')])
def test_any_length_can_be_given(said, want):
    s = piece((HOLDS,) * 3, (HOLDS,) * 3); out = {}; told, bad, rest = B.take(said, s, out)
    assert out == dict(lengths={'p1.s0.b1': want}) and len(told) == 1 and not bad and not rest.strip() and answer_form.split(json.loads(json.dumps(out))) == (out, []) and B.said_of(out, 1, 0) == {1: F(want)}


@pytest.mark.parametrize('said', ['第 2 小節是 3 拍子', '第 2 小節是 3 拍的休止', 'bar 2 is 3 bars too long', 'bar 2 is 3 beats too long', 'bar 2 is 16 bars of rest'])
def test_other_words_about_a_bar_are_left_alone(said):
    out = {}; assert B.take(said, piece((HOLDS,) * 3, (HOLDS,) * 3), out) == ([], [], said) and out == {}


def test_two_lengths_for_one_bar_in_one_answer_leave_what_was_said_before():
    s = piece(*[(HOLDS,) * 3] * 3); out = dict(lengths={'p1.s0.b1': 3}); told, bad, _ = B.take('bars 1-2 are 5 beats long\nbar 2 is 6 beats long\nbar 3 is 2 beats long\nbar 3 is 2 beats long', s, out)
    assert out == dict(lengths={'p1.s0.b1': 3, 'p1.s0.b2': 2}) and len(bad) == 2 and all('bar 2 is given two lengths' in x for x in bad) and len(told) == 2


def test_it_is_taken_back_by_saying_the_bar_is_as_long_as_read():
    yes = (MOVES, HOLDS, HOLDS); s = piece(yes, (HOLDS,) * 3, (HOLDS,) * 3); out = dict(lengths={'p1.s0.b1': '5/2', 'p1.s0.b2': 8}); before = copy.deepcopy(out); v = dict(voices=[], systems=[dict(staves=[]) for _ in s])
    told, bad, _ = B.take('bar 2 is as long as read', s, out); assert out == dict(lengths={'p1.s0.b2': 8}) and told == ['bar 2: as long as read'] and not bad and was_is.lines(before, out, s, v) == ['bar 2, length: 2.5 beats long -> as read']
    told, _, _ = B.take('第 1 小節照讀到的長度', s, out); assert out['lengths'] == {'p1.s0.b2': 8, 'p1.s0.b0': 4} and told == ['bar 1: as long as read, and not asked about again'] and B.asked(s, out['lengths']) == []


def test_the_staves_whose_notes_do_not_end_with_the_bar_are_named():
    three, four = bar(ev(1, 2)), bar(ev(2, 2)); s = piece((three, four, bar(ev(2, 2), a=ev(2, 1)), bar(ev(4, rest=True)), bar([], []))); told, _, _ = B.take('bar 1 is 3 beats long', s, {})
    assert told == ['bar 1: 3 beats long. NOTE: in bar 1 (staff 2 from the top) the notes that were read do not end where the bar ends now: please look at them on the page']          # one reading of staff 3 does
    at = B.playing_order.slots(s); assert B.reported({'p1.s0.b0': 3}, at, s)[1].startswith('- In bar 1 (staff 2-3 from the top) the notes')                                  # the fusion kept the other one
    silent = piece((bar(ev(1, rest=True), a=ev(2), events=ev(2)),)); assert B.unfilled([1], silent, {'p1.s0.b0': 1}) == ''          # a rest that fills the bar is a reading too (scores 068)
    assert B.unfilled([1], piece((HOLDS, bar(ev(8)))), {'p1.s0.b0': 8}) == ''        # a whole note in a bar of eight has its own words


def test_a_bar_the_user_says_is_as_long_as_read_is_not_warned_of():
    yes = (MOVES, HOLDS, HOLDS); s = piece(yes, yes, yes); out = {}; B.take('bar 1 is 4 beats long', s, out); told, _, _ = B.take('bar 2 is 8 beats long', s, out)
    assert 'NOTE: bar 3, next to it,' in told[0] and B.reported(out['lengths'], B.playing_order.slots(s), s)[2].startswith('- Bar 3, next to it,') and B.beside([], s, [1]) == ''


def test_a_length_kept_for_a_place_that_is_gone_names_no_bar():
    s = piece((MOVES, HOLDS, HOLDS), (MOVES, HOLDS, HOLDS)); out = dict(lengths={'p9.s0.b0': 8, 'p9.s0.b1': 4}); assert B.asked(s, out['lengths'])
    assert B.take('bar 1 is 8 beats long', s, out)[0][0].startswith('bar 1: 8 beats long. NOTE: bar 2, next to it,') and out['lengths'] == {'p9.s0.b0': 8, 'p9.s0.b1': 4, 'p1.s0.b0': 8}


def test_the_question_is_put_with_what_was_said_before(monkeypatch):
    s = piece((MOVES, HOLDS, HOLDS)); got = []; monkeypatch.setattr(B, 'asked', lambda systems, lengths=None: got.append(lengths) or [])
    for x in s:
        x.update(repeats=[[0, 0]] * x['ncol'], extents=[[0, 1]] * x['ncol'])
        for t in x['staves']:
            t.update(role='voice', kind='single')
    v = dict(voices=['S'], systems=[dict(staves=[dict(role='voice', voices=['S'])] * 3, evidence=dict(staves=[{}] * 3)) for _ in s])
    questions.find(dict(systems=s), v, dict(lengths={'p1.s0.b0': 4})); assert got == [{'p1.s0.b0': 4}]


def test_what_is_no_length_in_the_file():
    for v in (0, 17, -1, '4', '8', '5/3', '1/4', '33/2', '1/0', 'x', None, True, 8.0):
        assert v is None or answer_form.split(dict(lengths={'p1.s0.b0': v}))[1], v


def test_the_local_model_takes_no_length_back():
    assert not B.in_words('bar 6 is as long as read', 'bar 6 is wrong') and B.in_words('bar 6 is 8 beats long', 'yes') and B.in_words('repeat 1-3 x2', 'twice')
