"""reading-gap: a bar whose length chose the reading taken, and that reading has a time no note and no rest covers, is listed with
the beats; the notes stay as they are (review.reading_gap)."""
import json, os, subprocess, sys
from fractions import Fraction as F
import pytest
from test_cut_short import HALVES, bar, n, rest
from test_not_filled import FULL, items
from test_review_copied import HERE, job
sys.path.insert(0, HERE)
import review

INNER = [n(0, 1), n(2, 2, 'D')]          # nothing from beat 2 to beat 3
START = [n(1, 3)]


def gap(ev, status='rule-length', others=(), roles=('voice',), k=0, length='4'):
    s = dict(lengths=[F(length)], staves=[dict(bars=[bar(e, e, st)]) for e, st in ((ev, status), *((o, 'agree') for o in others))])
    return review.reading_gap(s, 0, k, list(roles))


@pytest.mark.parametrize('ev, gaps', [(INNER, [['1', '2']]), (START, [['0', '1']]), ([n(1, 1), n(3, 1)], [['0', '1'], ['2', '3']])])
def test_a_time_nothing_covers_is_a_gap_also_at_the_start(ev, gaps):
    was = json.dumps(ev)
    assert gap(ev) == dict(gaps=gaps, other_staff_sounds=False) and json.dumps(ev) == was


def test_a_rest_covers_and_so_does_another_voice_and_a_chord_counts_once():
    second = dict(n(0, 4, 'E'), voice=2)
    chord = [dict(n(0, 2), pitches=[['C', 0, 4], ['E', 0, 4]]), n(0, 2, 'G'), n(2, 2)]
    assert [gap(x) for x in ([n(0, 1), rest(1, 1), n(2, 2)], INNER + [second], chord, HALVES)] == [None] * 4


def test_a_long_note_covers_what_a_shorter_one_that_begins_later_leaves():
    assert gap([n(0, 3), n(1, 1, 'E'), n(3, 1)]) is None


@pytest.mark.parametrize('status', ['agree', 'rule-double', 'single', 'prior'])
def test_only_a_bar_its_length_decided(status):
    assert gap(INNER, status) is None


def test_a_reading_that_does_not_end_with_the_bar_and_one_of_rests_are_not_named():
    assert gap(INNER, length='5') is None and gap(INNER, length='3') is None
    assert gap([rest(0, 1), rest(2, 2)]) is None


def test_the_other_staff_of_the_instrument_has_to_sound_in_every_gap():
    two = [n(1, 1), n(3, 1)]
    keys = ('keyboard', 'keyboard')
    assert gap(two, others=[[n(0, 4)]], roles=keys)['other_staff_sounds'] is True
    assert gap(two, others=[[n(0, 1), rest(1, 3)]], roles=keys)['other_staff_sounds'] is False
    assert gap(two, others=[[n(1, 1), n(3, 1)]], roles=keys)['other_staff_sounds'] is False
    assert gap(two, others=[[n(0, 4)]], roles=('voice', 'voice'))['other_staff_sounds'] is False


def test_the_list_says_the_beats_and_those_the_other_staff_may_explain_come_last(tmp_path):
    g = bar(INNER, INNER, 'rule-length')
    got = items(tmp_path, [g, g, FULL], second=[FULL, bar([rest(0, 4)], [rest(0, 4)], 'agree'), FULL], role='keyboard')
    assert [(i['bar'], i['reason'], i['reading_gap']['other_staff_sounds']) for i in got] == [(5, 'reading-gap', False), (4, 'reading-gap', True)]
    assert got[0]['why'].endswith('from beat 2 to beat 3') and 'the other staff of the same instrument has notes there' in got[1]['why'].lower()


def test_where_the_whole_bar_is_listed_for_its_length_it_is_not_listed_again(tmp_path):
    job(tmp_path, 'agree', more=[[bar(INNER, INNER, 'rule-length')], [FULL]])
    p = tmp_path / 'work' / 'fused.json'; f = json.load(open(p)); f['systems'][1]['length_other'] = ['3']; json.dump(f, open(p, 'w'))
    subprocess.run([sys.executable, os.path.join(HERE, 'review.py'), str(tmp_path)], check=True, capture_output=True)
    assert [i['reason'] for i in json.load(open(tmp_path / 'out' / 'review' / 'review.json'))['items']] == ['length-other']


def test_without_the_rule_it_is_not_listed(tmp_path):
    assert items(tmp_path, [bar(INNER, INNER, 'rule-length'), FULL], CSA_SKIP_RULES='reading-gap') == []


def test_it_stands_after_every_reason_a_bar_of_a_voice_is_listed_for():
    assert review.ORDER[-2:] == ['reading-gap', 'percussion']
