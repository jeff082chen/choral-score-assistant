"""dev/decisions_check.py: every difference between a reading and what was adopted needs a decision at its place."""
import json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dev'))
import decisions_check  # noqa: E402

E = lambda onset, **more: dict(dict(onset=onset, dur='1', rest=False, pitches=[['C', 0, 4]], ties=[False]), **more)


def _work(tmp, bar, made):
    fused = dict(systems=[dict(page=1, system=0, staves=[dict(bars=[bar])])])
    (tmp / 'fused.json').write_text(json.dumps(fused)); (tmp / 'decisions.json').write_text(json.dumps(dict(decisions=made)))
    return str(tmp)


AT = dict(page=1, system=0, staff=0, col=0)


def test_a_bar_adopted_as_read_needs_nothing(tmp_path):
    bar = dict(a=[E('0')], h=[E('0')], events=[E('0')], status='agree', source='audiveris')
    assert decisions_check.check(_work(tmp_path, bar, [])) == []


def test_a_choice_and_a_changed_field_each_need_their_decision(tmp_path):
    bar = dict(a=[E('0')], h=[E('0'), E('1')], events=[E('0'), E('1', ties=[True])], status='rule-length', source='homr')
    kinds = lambda made: sorted(m[0] for m in decisions_check.check(_work(tmp_path, bar, made)))
    assert kinds([]) == ['choice', 'ties']
    choice = dict(rule='length', field='source', at=AT)
    assert kinds([choice]) == ['ties']
    assert kinds([choice, dict(rule='tie-union', field='ties', at=dict(AT, onset='0'))]) == ['ties']       # another event
    assert kinds([choice, dict(rule='tie-union', field='ties', at=dict(AT, onset='1'))]) == []


def test_events_that_are_not_the_readings_need_a_decision_for_the_whole_bar(tmp_path):
    bar = dict(a=[E('0'), E('1')], h=None, events=[E('0', dur='2', rest=True, pitches=[])], status='single', source='audiveris')
    assert [m[0] for m in decisions_check.check(_work(tmp_path, bar, []))] == ['events']
    assert decisions_check.check(_work(tmp_path, bar, [dict(rule='silent-bar', field='events', at=AT)])) == []


def test_a_decision_about_a_system_a_staff_or_a_column_is_read_and_explains_no_event(tmp_path):
    bar = dict(a=[E('0')], h=[E('0')], events=[E('0', ties=[True])], status='agree', source='audiveris')
    wider = [dict(rule='bar-count', field='ncol', at=dict(page=1, system=0)),
             dict(rule='clef-vote', field='clef', at=dict(page=1, system=0, staff=0)),
             dict(rule='usual-length', field='ties', at=dict(page=1, system=0, col=0))]
    assert [m[0] for m in decisions_check.check(_work(tmp_path, bar, wider))] == ['ties']
