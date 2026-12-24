"""what an answer changes is shown place by place, as it was and as it is (was_is.py)"""
import copy, os, sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline"))
import was_is  # noqa: E402
from said import settings_said  # noqa: E402


def system(page, k, ncol=4, staves=3):
    return dict(page=page, system=k, ncol=ncol, staves=[{}] * staves, lengths=['4'] * ncol)


SYSTEMS = [system(1, 0), system(1, 1), system(2, 0)]
VOICES = dict(voices=['S', 'A', 'B'], systems=[dict(page=s['page'], system=s['system'], layout_read='v:S+A v:B k:',
              staves=[dict(role='voice', voices=['S', 'A']), dict(role='voice', voices=['B']), dict(role='keyboard', voices=[])]) for s in SYSTEMS])


def told(before, after):
    kept = copy.deepcopy((before, after, SYSTEMS, VOICES)); got = was_is.lines(before, after, SYSTEMS, VOICES)
    assert (before, after, SYSTEMS, VOICES) == kept
    return got




def test_nothing_said_changes_nothing():
    assert told({}, {}) == [] and told({}, dict(systems={'p1.s0': dict(staves=['S+A', None, 'piano'])})) == []


def test_a_staff_is_told_with_what_it_was_read_as():
    assert told({}, dict(systems={'p1.s1': dict(staves=[None, 'T', None])})) == ['page 1 system 2, staff 2: B -> T']


def test_what_an_earlier_answer_said_is_what_it_was():
    was = dict(systems={'p1.s1': dict(staves=[None, 'T', None])})
    assert told(was, dict(systems={'p1.s1': dict(staves=[None, 'Bar', None])})) == ['page 1 system 2, staff 2: T -> Bar']
    now = copy.deepcopy(VOICES); now['systems'][1]['staves'][1]['voices'] = ['T']           # voices.json holds the earlier answer too
    assert was_is.lines(was, {}, SYSTEMS, now) == ['page 1 system 2, staff 2: T -> B']         # taken back: as the page was read
    del now['systems'][1]['layout_read']
    assert was_is.lines({}, dict(systems={'p1.s1': dict(staves=[None, 'S', None])}), SYSTEMS, now) == ['page 1 system 2, staff 2: T -> S']


def test_two_staves_that_change_places_are_both_told_and_systems_changed_alike_in_one_line():
    row = dict(staves=['B', 'S+A', None])
    assert told({}, dict(systems={'p1.s0': row, 'p2.s0': row})) == ['page 1 system 1, page 2 system 1, staff 1: S+A -> B; staff 2: B -> S+A']


@pytest.mark.parametrize('change, says', [
    (dict(staff=0, voices='S Solo', **{'from': 'b1', 'to': 'b2'}), 'bars 6-7: S+A -> S Solo'),
    (dict(staff=0, voices='S Solo', **{'from': 'b1', 'to': 'b1'}), 'bar 6: S+A -> S Solo'),
    (dict(staff=0, voices='S Solo', **{'from': 'b2@1'}), 'bars 7-8 from beat 2: S+A -> S Solo'),
    (dict(staff=0, voices='skip', **{'from': 'b3'}), 'bar 8: S+A -> not music')])
def test_part_of_a_staff_is_told_with_its_bars(change, says):
    assert told({}, dict(systems={'p1.s1': dict(changes=[change])})) == ['page 1 system 2 staff 1, ' + says]


def test_a_change_that_is_taken_back_goes_back_to_what_was_read():
    was = dict(systems={'p1.s1': dict(changes=[dict(staff=0, voices='S Solo', **{'from': 'b1', 'to': 'b2'})])})
    assert told(was, {}) == ['page 1 system 2 staff 1, bars 6-7: S Solo -> S+A']


def test_a_change_that_ends_inside_a_bar_says_so():
    was = {'p1.s1': dict(changes=[dict(staff=0, voices='S Solo', **{'from': 'b1', 'to': 'b2'})])}
    now = {'p1.s1': dict(changes=[dict(staff=0, voices='S Solo', **{'from': 'b1', 'to': 'b2'}), dict(staff=0, voices='A', **{'from': 'b2@2', 'to': 'b2'})])}
    assert told(dict(systems=was), dict(systems=now)) == ['page 1 system 2 staff 1, bar 7 from beat 3: S Solo -> A']
    assert told(dict(systems=now), dict(systems={'p1.s1': dict(changes=[dict(staff=0, voices='A', **{'from': 'b1', 'to': 'b2'})])})) \
        == ['page 1 system 2 staff 1, bars 6-7 up to beat 3 of the last bar: S Solo -> A']


def test_who_sings_only_some_of_the_times_is_told_by_bars():
    only = lambda a, b, vs, n: {'from': a, 'to': b, 'voices': vs, 'times': n}
    a = dict(order=dict(only=[only('p1.s1.b0', 'p1.s1.b2', ['S'], [2])])); b = dict(order=dict(only=[only('p1.s1.b1', 'p1.s1.b3', ['S', 'B'], [2])]))
    assert told({}, a) == ['S, bars 5-7: sings every time -> only the 2nd time']
    assert told(a, b) == ['S, bar 5: sings only the 2nd time -> every time', 'S, bar 8: sings every time -> only the 2nd time', 'B, bars 6-8: sings every time -> only the 2nd time']


def test_the_playing_order():
    a = dict(order=dict(times=[{'from': 'p1.s0.b1', 'to': 'p1.s0.b3', 'times': 3}])); b = dict(order=dict(times=[{'from': 'p1.s0.b1', 'to': 'p1.s0.b3', 'times': 1}]))
    assert told({}, a) == ['bars 2-4: as printed -> bars 2-4 played 3 times'] and told(a, b) == ['bars 2-4: bars 2-4 played 3 times -> bars 2-4 played 1 time']
    jump = dict(after='p2.s0.b3', to='p1.s0.b0', stop='p1.s1.b0', coda_from=None, coda_to=None, repeats=False)
    assert told({}, dict(order=dict(jumps=[jump]))) == ['after bar 12: no jump -> back to bar 1, ends with bar 5, without repeats']
    assert told(dict(order=dict(jumps=[jump])), dict(order=dict(jumps=[]))) == ['after bar 12: back to bar 1, ends with bar 5, without repeats -> no jump']
    coda = dict(jump, stop=None, coda_from='p1.s0.b2', coda_to='p2.s0.b0', repeats=True)
    assert told({}, dict(order=dict(jumps=[coda]))) == ['after bar 12: no jump -> back to bar 1, from bar 3 on to bar 9, with repeats']
    assert told({}, dict(order=dict(endings=[{'from': None, 'to': 'p1.s0.b3'}]))) == ['the repeat that ends with bar 4: as read -> no first ending']
    assert told({}, dict(order=dict(endings=[{'from': 'p1.s0.b3', 'to': 'p1.s0.b3'}]))) == ['the repeat that ends with bar 4: as read -> first ending bar 4']


def test_the_settings_and_the_voices():
    said = dict(kind='rhythm without pitch', group='', bars='3-4', timbre='')
    assert told({}, dict(voices=dict(B=said))) == ['B, kind: as read -> rhythm without pitch', 'B, bars: all bars -> 3-4']
    assert told(dict(settings=dict(tempo='80')), dict(settings=dict(tempo='90'))) == ['tempo: 80 -> 90']
    assert told({}, dict(timbres=dict(instrument='flute'))) == ['instrument, sound: default -> flute']
    v = dict(kind='sung', group='', bars='', timbre='flute')
    assert told({}, dict(voices=dict(B=v), timbres=dict(B='flute'))) == ['B, kind: as read -> sung', 'B, timbre: piano (default) -> flute']      # once
    assert told({}, dict(reading_options=['x'])) == ['x: not looked for -> looked for'] and told(dict(reading_options=['x']), {}) == ['x: looked for -> not looked for']


def test_what_is_written_by_hand():
    assert told({}, dict(rests={'p1.s0.b1': dict(before=16)})) == ['page 1 system 1 bar 2: as read -> 16 bars of rest (before)']
    assert told({}, dict(notes={'p1.s0.b1@0': [dict(staff=0)]})) == ['page 1 system 1 bar 2, notes written by hand: 0 -> 1']
    assert told(dict(swaps={'p1.s0.b1@0': ['staff:0']}), {}) == ['page 1 system 1 bar 2, lines that cross: 1 -> 0']
    assert told({}, dict(joins=['p5.st0-5'])) == ['page 5, staves 0-5 counted from 0: two systems -> one system']


@pytest.mark.parametrize('said, setting, value, kept', [
    ('5 頁的 1 系統，2 行：次女高音', 'lyrics_language', 'hakka', False), ('歌詞是客語', 'lyrics_language', 'hakka', True), ('這首是拉丁文', 'lyrics_language', 'latin', True),
    ("It's Latin", 'lyrics_language', 'latin', True), ('they sing in German', 'lyrics_language', 'de', True), ('用海陸腔', 'hakka_accent', 'hailu', True), ('第二行是男高音', 'hakka_accent', 'hailu', False),
    ('不要印羅馬拼音', 'romanise', 'off', True), ('bar 8 is wrong', 'romanise', 'off', False), ('音名改用簡譜', 'note_names', 'jianpu', True), ('movable do please', 'note_names', 'movable', True),
    ('第 9 頁女高音獨唱', 'note_names', 'fixed', False), ('速度 80', 'tempo', '80', True), ('a bit slower, 72', 'tempo', '72', True), ('♩=72', 'tempo', '72', True), ('第 80 小節是女高音', 'tempo', '80', False)])
def test_a_setting_is_taken_only_where_the_answer_speaks_of_it(said, setting, value, kept):
    assert settings_said({setting: value, 'romanise' if setting != 'romanise' else 'tempo': ''}, said) == (({setting: value}, {}) if kept else ({}, {setting: value}))
