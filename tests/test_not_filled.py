"""not-filled: a settled bar whose kept notes and rests do not end with the bar is listed; on an instrument of two staves the
item says where the other staff fills the bar, and such items come last. The notes stay as they are."""
import json, os, subprocess, sys
import pytest
from test_cut_short import HALVES, bar, n, rest
from test_past_end import LONG
from test_review_copied import HERE, job
sys.path.insert(0, HERE)
import review

SHORT, EMPTY, SILENT = [n(0, 2)], [], [rest(0, 2)]
FULL = bar(HALVES, HALVES, 'agree')


def items(tmp, bars, second=None, role='voice', **env):
    """a system before (one bar) and after (one bar) the bars looked at, which are bars 4 and on; second: a second staff"""
    job(tmp, 'agree', more=[bars, [FULL]])
    f, v = (json.load(open(tmp / 'work' / x)) for x in ('fused.json', 'voices.json'))
    if second:
        f['systems'][1]['staves'].append(dict(f['systems'][1]['staves'][0], bars=json.loads(json.dumps(second, default=str))))
        v['systems'][1]['staves'] = [dict(role=role, voices=['S'] if role == 'voice' else [])] * 2
    json.dump(f, open(tmp / 'work' / 'fused.json', 'w')); json.dump(v, open(tmp / 'work' / 'voices.json', 'w'))
    subprocess.run([sys.executable, os.path.join(HERE, 'review.py'), str(tmp)], check=True, capture_output=True, env=dict(os.environ, **env))
    return json.load(open(tmp / 'out' / 'review' / 'review.json'))['items']


def test_a_settled_bar_that_is_too_short_is_listed_with_both_lengths(tmp_path):
    it, = items(tmp_path, [bar(SHORT, SHORT, 'agree'), FULL])
    assert (it['bar'], it['reason'], it['not_filled']) == (4, 'not-filled', dict(ends='2', length='4', other_staff_fills=False))
    assert it['why'].endswith('they last 2 quarter notes and the bar is taken to be 4')


@pytest.mark.parametrize('b', [FULL, bar(SILENT, SILENT, 'agree'), bar(HALVES, HALVES + [], 'rule-length')])
def test_a_full_bar_and_one_without_notes_are_not(tmp_path, b):
    assert items(tmp_path, [b, FULL]) == []


def test_a_bar_listed_for_another_reason_keeps_that_reason(tmp_path):
    got = items(tmp_path, [bar(SHORT, HALVES, 'prior'), bar(LONG, LONG, 'agree'), FULL])
    assert [(i['bar'], i['reason']) for i in got] == [(4, 'prior'), (5, 'past-end')]


def test_the_first_and_the_last_bar_of_the_piece_may_be_short(tmp_path):
    job(tmp_path, 'agree', more=[[FULL], [bar(SHORT, SHORT, 'agree')]])
    f = json.load(open(tmp_path / 'work' / 'fused.json'))
    f['systems'][0]['staves'][0]['bars'][0] = json.loads(json.dumps(bar(SHORT, SHORT, 'agree'), default=str))
    json.dump(f, open(tmp_path / 'work' / 'fused.json', 'w'))
    subprocess.run([sys.executable, os.path.join(HERE, 'review.py'), str(tmp_path)], check=True, capture_output=True)
    assert [i['bar'] for i in json.load(open(tmp_path / 'out' / 'review' / 'review.json'))['items'] if i['reason'] == 'not-filled'] == []


def test_a_line_that_may_go_over_to_the_other_staff_comes_last_and_says_so(tmp_path):
    s = bar(SHORT, SHORT, 'agree')
    got = items(tmp_path, [s, s, FULL], second=[FULL, s, FULL], role='keyboard')
    assert [(i['bar'], i['staff'], i['not_filled']['other_staff_fills']) for i in got] == [(5, 1, False), (5, 2, False), (4, 1, True)]
    assert 'the other staff of the same instrument does' in got[-1]['why'] and 'other staff' not in got[0]['why']


def test_two_voices_are_not_one_instrument(tmp_path):
    it, = items(tmp_path, [bar(SHORT, SHORT, 'agree'), FULL], second=[FULL, FULL])
    assert not it['not_filled']['other_staff_fills']


def test_a_bar_that_is_too_long_does_not_go_over_to_the_other_staff(tmp_path):
    it, = items(tmp_path, [bar(LONG, LONG, 'agree'), FULL], second=[FULL, FULL], role='keyboard')
    assert it['reason'] == 'not-filled' and not it['not_filled']['other_staff_fills']


def test_a_bar_filled_by_a_repeat_sign_is_listed_as_the_copy_it_is(tmp_path):
    sign = dict(bar(SHORT, []), status='repeat-sign', again=True, sign=True)
    assert [(i['bar'], i['reason']) for i in items(tmp_path, [bar(SHORT, SHORT, 'agree'), sign])] == [(4, 'not-filled'), (5, 'copied')]


def test_without_the_rule_it_is_not_listed(tmp_path):
    assert items(tmp_path, [bar(SHORT, SHORT, 'agree'), FULL], CSA_SKIP_RULES='not-filled') == []


def test_with_two_instruments_only_the_other_staff_of_the_same_one_counts():
    s = dict(ncol=1, lengths=['4'], staves=[dict(bars=[json.loads(json.dumps(b, default=str))]) for b in
                                           (bar(SHORT, SHORT, 'agree'), bar(SHORT, SHORT, 'agree'), FULL, bar(SHORT, SHORT, 'agree'))])
    assert [review.not_filled(s, 0, k, ['keyboard'] * 4)['other_staff_fills'] for k in (0, 1, 3)] == [False, False, True]
