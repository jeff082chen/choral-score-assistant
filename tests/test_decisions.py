"""Stage 2B: the decisions of the rules are kept on what they are about while fuse.py runs (pipeline/decisions.py)
and written to work/decisions.json; the hidden key never reaches fused.json or adopted.json."""
import json, os, sys
from fractions import Fraction as F
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import decisions, frozen, fuse, bars  # noqa: E402


def note(on, dur, step='C'):
    return dict(onset=F(on), dur=F(dur), rest=False, pitches=[[step, 0, 4]], ties=[False], voice=1)


def system():
    # bar 0: both fill the bar alike (agree, no decision); bar 1: only Audiveris fills it (length);
    # bar 2: neither fills it and nothing else decides (prefer-homr)
    mk = lambda a, h: dict(a=frozen.freeze(a), h=frozen.freeze(h), L=F(2))
    return dict(page=3, system=1, ncol=3, staves=[dict(bars=[
        mk([note(0, 1), note(1, 1)], [note(0, 1), note(1, 1)]),
        mk([note(0, 1), note(1, 1)], [note(0, 1)]),
        mk([note(0, 1, 'D')], [note(0, 1, 'E')])])])


def test_decide_records_the_rule_of_each_choice_and_none_for_agreement():
    s = system()
    fuse.decide(s)
    got = decisions.collect([s], fuse.to_json)
    assert [(r['rule'], r['at'], r['after']) for r in got] == [
        ('length', dict(page=3, system=1, staff=0, col=1), 'audiveris'),
        ('prefer-homr', dict(page=3, system=1, staff=0, col=2), 'homr')]
    assert decisions.KEY not in json.dumps(s, default=fuse.to_json)


def test_the_decisions_go_where_the_bar_goes_and_nowhere_else():
    s, t = system(), system()
    fuse.decide(s); fuse.decide(t)
    b = dict(t['staves'][0]['bars'][2], audiveris_page='alt')       # as merge() takes a bar of the other fusion
    decisions.follow(b, t['staves'][0]['bars'][2])
    s['staves'][0]['bars'][2] = b
    decisions.note(t['staves'][0]['bars'][2], 'doubling', 'source', None, 'audiveris')   # stays with t
    assert [r['rule'] for r in decisions.collect([s])] == ['length', 'prefer-homr']


def test_a_record_of_the_model_or_a_fusion_written_holds_no_hidden_key():
    s = system()
    fuse.decide(s)
    before = dict(systems=[frozen.copied(s)])
    decisions.note(s['staves'][0]['bars'][0], 'tie-union', 'ties', [False], [True], ('audiveris', 'homr'), onset='0')
    decisions.clear(before['systems'])
    after = dict(systems=[s])
    decisions.clear(after['systems'])
    for x in (before, after, bars.record(before, after, fuse.to_json)):
        assert decisions.KEY not in json.dumps(x, default=fuse.to_json)


def test_the_onset_goes_into_where():
    s = system()
    decisions.note(s['staves'][0]['bars'][1], 'tie-union', 'ties', [False], [True], ('audiveris', 'homr'), onset=F(1))
    assert decisions.collect([s], fuse.to_json)[0]['at'] == dict(page=3, system=1, staff=0, col=1, onset='1')


def test_decisions_beside_a_named_fusion_carry_its_name():
    assert decisions.path_beside('/w/work/fused.json', True) == '/w/work/decisions.json'
    assert decisions.path_beside('/tmp/x/without-doubling.json', False) == '/tmp/x/without-doubling.decisions.json'


def test_a_watched_rule_leaves_a_decision_for_each_value_it_changes_and_none_for_the_rest():
    s = system()
    fuse.decide(s)
    decisions.clear([s])
    bars_ = s['staves'][0]['bars']
    with decisions.watch('tie-union', [s]):
        bars_[0]['events'][1] = dict(bars_[0]['events'][1], ties=[True])
    with decisions.watch('silent-bar', [s]):
        bars_[1]['events'] = [dict(onset=F(0), dur=F(2), rest=True, pitches=[], voice=1)]
    with decisions.watch('chord-tie', [s]):
        bars_[2]['events'] = [dict(e) for e in bars_[2]['events']]          # the same values: no decision
    got = decisions.collect([s], fuse.to_json)
    assert [(r['rule'], r['field'], r['at'].get('col'), r['at'].get('onset'), r['before'], r['after']) for r in got] == [
        ('tie-union', 'ties', 0, '1', [False], [True]), ('silent-bar', 'events', 1, None, 2, 1)]
    assert got[0]['from'] == ['audiveris', 'homr', 'adopted', 'unpitched']


def test_a_watched_rule_leaves_a_decision_for_each_field_of_the_bar_it_changes():
    s = system()
    fuse.decide(s)
    decisions.clear([s])
    b = s['staves'][0]['bars'][2]
    with decisions.watch('repeat-sign', [s]):
        b.update(events=[dict(e) for e in s['staves'][0]['bars'][1]['events']], status='repeat-sign', unpitched=False)
    got = [(r['field'], r['before'], r['after']) for r in decisions.collect([s], fuse.to_json)]
    assert got == [('status', 'prior', 'repeat-sign'), ('unpitched', None, False), ('events', 1, 2)]
