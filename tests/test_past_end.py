"""past-end: a note of a voice that ends after the end of its bar. The review list and the export's lengths to check name
the same bars, from one function (export.past_end); nothing of the music changes."""
import json, os, sys
from fractions import Fraction as F
from test_cut_short import HALVES, MORE, bar, n, rest
from test_review_copied import HERE, job
sys.path.insert(0, HERE)
import export, rules

LONG = [n(0, 2), n(2, 3, 'D')]


def fused_of(tmp):
    return json.load(open(tmp / 'work' / 'fused.json')), json.load(open(tmp / 'work' / 'voices.json'))


def test_a_bar_with_a_note_past_its_end_is_listed_and_the_note_is_said(tmp_path):
    items = job(tmp_path, 'agree', more=[[bar(HALVES, HALVES, 'agree'), bar(LONG, LONG, 'agree'), bar(HALVES, HALVES, 'agree')]])
    assert [(i['bar'], i['reason']) for i in items] == [(5, 'past-end')]
    assert items[0]['past_end'] == [dict(at_beat='3', reading='D4 half dotted')]
    assert '4 quarter notes long' in items[0]['why'] and 'end after that: beat 3: D4' in items[0]['why']
    fused, voices = fused_of(tmp_path)
    gbars, per, _, _ = export.build(fused, voices, None)
    assert [x['bar'] for x in export.odd_lengths(gbars, per)] == [5]


def test_a_note_that_ends_with_the_bar_and_a_rest_that_does_not_are_not_listed(tmp_path):
    assert job(tmp_path, 'agree', more=[[bar(HALVES, HALVES, 'agree'), bar([n(0, 4), rest(4, 2)], [n(0, 4)], 'agree')]]) == []


def test_a_bar_listed_for_another_reason_keeps_it_and_is_told_this_as_well(tmp_path):
    long = bar(LONG, LONG + [n(5, 1, 'E')])
    items = job(tmp_path, 'agree', more=[[bar(LONG, [], 'single-invalid'), bar(LONG, HALVES, 'prior'), long]])
    assert [(i['bar'], i['reason']) for i in items] == [(4, 'single-invalid'), (5, 'prior'), (6, 'cut-short')]
    assert all(i['past_end'] and '; the bar is taken to be 4 quarter notes long' in i['why'] for i in items)


def test_the_bar_a_sign_plays_again_is_listed_with_the_bar_it_plays(tmp_path):
    sign = dict(bar(LONG, []), status='repeat-sign', again=True, sign=True)
    items = job(tmp_path, 'agree', more=[[bar(LONG, LONG, 'agree'), sign]])
    assert [(i['bar'], i['reason']) for i in items] == [(4, 'past-end'), (5, 'copied')] and items[1]['copied_from'] == dict(bar=4, reason='past-end')


def test_the_length_is_the_one_of_the_system_and_the_staff_is_the_right_one(tmp_path):
    """the length the output counts by, also where the staff's own bar holds another (it came from a second reading)"""
    job(tmp_path, 'agree')
    fused, voices = fused_of(tmp_path)
    s = fused['systems'][0]
    s['staves'].append(dict(s['staves'][0], bars=[dict(bar([n(0, 2)], [n(0, 2)], 'agree'), L='2')] + s['staves'][0]['bars'][1:]))
    voices['voices'].append('A'); voices['systems'][0]['staves'].append(dict(role='voice', voices=['A']))
    gbars, per, _, _ = export.build(fused, voices, None)
    assert export.past_end(gbars, per) == {0: {1: (['A'], [(F(0), F(2), (('C', 0, 4),))])}}
    voices['systems'][0]['staves'][1]['role'] = 'keyboard'
    gbars, per, _, _ = export.build(fused, voices, None)
    assert export.past_end(gbars, per) == {}                                                   # voices only


def test_the_length_said_is_the_one_the_output_counts_by(tmp_path, monkeypatch):
    import review
    job(tmp_path, 'agree', more=[[dict(bar(LONG, LONG, 'agree'), L='3')]])
    f = tmp_path / 'work' / 'fused.json'; d = json.load(open(f)); d['systems'][1]['lengths'] = ['4']; json.dump(d, open(f, 'w'))
    monkeypatch.setattr(sys, 'argv', ['review.py', str(tmp_path)])
    review.main()
    item, = json.load(open(tmp_path / 'out' / 'review' / 'review.json'))['items']
    assert item['reason'] == 'past-end' and 'taken to be 4 quarter notes long' in item['why']


def test_without_the_rule_the_list_does_not_hold_it(tmp_path, monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'past-end'})
    import review
    job(tmp_path, 'agree', more=[[bar(LONG, LONG, 'agree')]])
    monkeypatch.setattr(sys, 'argv', ['review.py', str(tmp_path)])
    review.main()
    assert json.load(open(tmp_path / 'out' / 'review' / 'review.json'))['items'] == []


def test_the_export_plays_the_same_and_reports_the_bar(tmp_path, monkeypatch):
    from test_export_twice import _job
    path = _job(tmp_path / 'p', 0, (4, 4), 4)
    f = tmp_path / 'p' / 'work' / 'fused.json'
    d = json.load(open(f)); d['systems'][0]['staves'][0]['bars'][1] = bar(LONG, LONG, 'agree'); json.dump(d, open(f, 'w'))
    monkeypatch.setattr('sys.argv', ['export.py', path, '--tempo', '96', '--no-audio'])
    export.main()
    rep = json.load(open(tmp_path / 'p' / 'out' / 'export_report.json'))
    assert [x['bar'] for x in rep['bar_lengths_to_check'] if 'run past its end (4 quarter notes)' in x['why']] == [2]
