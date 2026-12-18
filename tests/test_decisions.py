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


def test_a_bar_taken_from_the_second_fusion_notes_the_clef_and_octave_its_staff_had_there():
    # the main fusion read the staff in F4 with no shift; the second read it in G2, and its octave rule moved homr's
    # reading up. A bar taken from the second notes the difference and carries the second fusion's staff decisions
    def fusion(clef, shift, status):
        st = dict(clef=clef, shift=shift, a_oct=None, kind='single',
                  bars=[dict(status=status, L=F(4), events=[]), dict(status='agree', L=F(4), events=[])])
        if shift:
            decisions.note(st, 'octave-vote', 'h.octave', 0, shift, ('homr', 'other-systems'))
            decisions.note(st, 'clef-vote', 'clef', ('F', 4, 0), clef, ('audiveris', 'homr', 'other-systems'))
        return dict(systems=[dict(page=1, system=0, ncol=2, staves=[st])])
    main, alt = fusion(('F', 4, 0), 0, 'homr'), fusion(('G', 2, 0), 1, 'agree')
    out = fuse.merge(main, alt, variants=('-rect', ''))
    got = decisions.collect(out['systems'])
    at = lambda r: (r['at'].get('col'), r['rule'], r['field'], r['before'], r['after'])
    found = sorted(map(at, got), key=str)
    assert (0, 'second-reading', 'clef', ['F', 4, 0], ['G', 2, 0]) in found
    assert (0, 'second-reading', 'h.octave', 0, 1) in found
    assert (0, 'octave-vote', 'h.octave', 0, 1) in found and (0, 'clef-vote', 'clef', ['F', 4, 0], ['G', 2, 0]) in found
    assert not any(r[0] == 1 for r in found)                         # the bar kept from the main fusion notes nothing
    carried = [(r['rule'], r['field']) for r in got if r.get('carried')]
    assert sorted(carried) == [('clef-vote', 'clef'), ('octave-vote', 'h.octave')]     # copies, marked as such


def test_a_bar_taken_from_the_second_fusion_carries_what_that_fusion_decided_about_its_column_and_system():
    st = lambda status: dict(clef=('G', 2, 0), shift=0, a_oct=None, kind='single',
                             bars=[dict(status=status, L=F(4), events=[]), dict(status='homr', L=F(4), events=[])])
    alt = dict(systems=[dict(page=1, system=0, ncol=2, staves=[st('agree')])])
    decisions.note(alt['systems'][0], 'usual-length', 'length', F(3), F(4), (), col=0)
    decisions.note(alt['systems'][0], 'usual-length', 'length', F(3), F(4), (), col=1)
    decisions.note(alt['systems'][0], 'usual-carried', 'length', F(3), F(4), ())
    out = fuse.merge(dict(systems=[dict(page=1, system=0, ncol=2, staves=[st('homr')])]), alt, variants=('-rect', ''))
    got = [(r['rule'], r['at'].get('col'), r.get('carried')) for r in decisions.collect(out['systems']) if r['rule'] != 'second-reading']
    assert sorted(got, key=str) == [('usual-carried', 0, True), ('usual-length', 0, True)]   # column 1 stayed the main fusion's


def test_a_bar_taken_from_a_second_fusion_with_the_same_clef_and_octave_notes_neither():
    st = lambda status: dict(clef=('G', 2, 0), shift=0, a_oct=None, kind='single', bars=[dict(status=status, L=F(4), events=[])])
    out = fuse.merge(dict(systems=[dict(page=1, system=0, ncol=1, staves=[st('homr')])]),
                     dict(systems=[dict(page=1, system=0, ncol=1, staves=[st('agree')])]), variants=('-rect', ''))
    assert [r['field'] for r in decisions.collect(out['systems'])] == ['a']


def test_a_page_taken_bar_by_bar_carries_the_second_fusions_bar_count_decisions_of_each_system():
    # the second fusion counted the bars of system 1 anew (bar-count); none of its bars is taken, but the page goes bar
    # by bar only because its count now matches the main fusion's
    st = lambda status: dict(clef=('G', 2, 0), shift=0, a_oct=None, kind='single', bars=[dict(status=status, L=F(4), events=[])])
    sysm = lambda k, status: dict(page=1, system=k, ncol=1, staves=[st(status)])
    main, alt = dict(systems=[sysm(0, 'agree'), sysm(1, 'agree')]), dict(systems=[sysm(0, 'agree'), sysm(1, 'agree')])
    decisions.note(alt['systems'][1], 'bar-count', 'ncol', 2, 1, ())
    decisions.note(alt['systems'][1], 'bar-count', 'extents', [[0, 5], [5, 9]], [[0, 9]], ())
    decisions.note(alt['systems'][1], 'usual-carried', 'length', F(3), F(4), ())          # not a count of bars: stays
    decisions.note(main['systems'][0], 'bar-count', 'ncol', 2, 1, ())
    decisions.note(alt['systems'][0], 'bar-count', 'ncol', 2, 1, ())                     # the main fusion decided it too
    out = fuse.merge(main, alt, variants=('-rect', ''))
    got = sorted((r['at']['system'], r['at'].get('col'), r['rule'], r['field'], bool(r.get('carried'))) for r in decisions.collect(out['systems']))
    assert got == [(0, None, 'bar-count', 'ncol', False), (1, None, 'bar-count', 'extents', True), (1, None, 'bar-count', 'ncol', True)]
