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


def test_decisions_written_with_mark_stay_for_a_merge_to_read_and_are_not_written_again():
    s = system()
    fuse.decide(s)
    first = decisions.collect([s], fuse.to_json, mark=True)
    assert [r['rule'] for r in first] == ['length', 'prefer-homr'] and decisions.KEY in s['staves'][0]['bars'][1]
    assert [r['rule'] for r in decisions.kept(s['staves'][0]['bars'][1], lambda r: True)] == ['length']    # still there
    decisions.note(s['staves'][0]['bars'][0], 'tie-union', 'ties', [False], [True], ('audiveris', 'homr'), onset='0')
    assert [r['rule'] for r in decisions.collect([s], fuse.to_json, mark=True)] == ['tie-union']           # only the new
    assert decisions.collect([s], fuse.to_json) == [] and decisions.KEY not in json.dumps(s, default=fuse.to_json)
    assert all(decisions.WRITTEN not in r for r in first)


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


def merged(main, alt):
    """as fuse.main: each fusion written, then the merge -> what the merge decided"""
    decisions.collect(main['systems'], mark=True); decisions.collect(alt['systems'], mark=True)
    out = fuse.merge(main, alt, variants=('-rect', ''))
    return out, decisions.collect(out['systems'], mark=True)


def test_a_bar_taken_from_the_second_fusion_notes_the_clef_and_octave_its_staff_had_there():
    # the main fusion read the staff in F4 with no shift; the second read it in G2, and its octave rule moved homr's
    # reading up. A bar taken from the second notes the difference; what that fusion decided is its own, not copied
    def fusion(clef, shift, status):
        st = dict(clef=clef, shift=shift, a_oct=None, kind='single',
                  bars=[dict(status=status, L=F(4), events=[]), dict(status='agree', L=F(4), events=[])])
        if shift:
            decisions.note(st, 'octave-vote', 'h.octave', 0, shift, ('homr', 'other-systems'))
            decisions.note(st, 'clef-vote', 'clef', ('F', 4, 0), clef, ('audiveris', 'homr', 'other-systems'))
        return dict(systems=[dict(page=1, system=0, ncol=2, staves=[st])])
    out, got = merged(fusion(('F', 4, 0), 0, 'homr'), fusion(('G', 2, 0), 1, 'agree'))
    at = lambda r: (r['at'].get('col'), r['rule'], r['field'], r['before'], r['after'])
    assert sorted(map(at, got), key=str) == sorted([(0, 'second-reading', 'a', 'audiveris-rect', 'audiveris'),
                                                   (0, 'second-reading', 'clef', ['F', 4, 0], ['G', 2, 0]),
                                                   (0, 'second-reading', 'h.octave', 0, 1)], key=str)
    assert decisions.collect(out['systems']) == []                  # nothing of either fusion is written again


def test_a_bar_taken_from_the_second_fusion_takes_none_of_its_decisions_along():
    st = lambda status: dict(clef=('G', 2, 0), shift=0, a_oct=None, kind='single',
                             bars=[dict(status=status, L=F(4), events=[]), dict(status='homr', L=F(4), events=[])])
    alt = dict(systems=[dict(page=1, system=0, ncol=2, staves=[st('agree')])])
    decisions.note(alt['systems'][0], 'usual-length', 'length', F(3), F(4), (), col=0)
    decisions.note(alt['systems'][0]['staves'][0]['bars'][0], 'length', 'source', None, 'audiveris', ())
    out, got = merged(dict(systems=[dict(page=1, system=0, ncol=2, staves=[st('homr')])]), alt)
    assert [(r['rule'], r['field'], r['at'].get('col')) for r in got] == [('second-reading', 'a', 0)]


def test_a_bar_taken_from_a_second_fusion_with_the_same_clef_and_octave_notes_neither():
    st = lambda status: dict(clef=('G', 2, 0), shift=0, a_oct=None, kind='single', bars=[dict(status=status, L=F(4), events=[])])
    out, got = merged(dict(systems=[dict(page=1, system=0, ncol=1, staves=[st('homr')])]),
                      dict(systems=[dict(page=1, system=0, ncol=1, staves=[st('agree')])]))
    assert [r['field'] for r in got] == ['a']


def test_a_page_taken_whole_from_the_second_fusion_notes_it_on_each_system_and_one_kept_from_the_main_notes_nothing():
    st = lambda status, n: dict(clef=('G', 2, 0), shift=0, a_oct=None, kind='single', bars=[dict(status=status, L=F(4), events=[]) for _ in range(n)])
    sysm = lambda p, k, n, status: dict(page=p, system=k, ncol=n, staves=[st(status, n)])
    main = dict(systems=[sysm(1, 0, 1, 'single'), sysm(2, 0, 1, 'agree')])
    alt = dict(systems=[sysm(1, 0, 2, 'agree'), sysm(2, 0, 2, 'single')])
    decisions.note(alt['systems'][0], 'bar-count', 'ncol', 1, 2, ())
    out, got = merged(main, alt)
    assert sorted((r['at']['page'], r['at']['system'], r['field'], r['after']) for r in got) == [
        (1, 0, 'a', 'audiveris'), (1, 0, 'agreeing_bars', 2)]      # page 2 stays the main fusion's: no decision


def test_a_bar_taken_by_two_merges_notes_in_the_second_the_fusion_the_first_took_it_from():
    # three readings: the first merge takes the bar from audiveris (the main fusion is audiveris-rect), the second
    # takes it again, from audiveris-heads. Its before is what the bar was then: audiveris, read in G2 (not the main
    # fusion's F4), shifted an octave by the octave rule of that fusion
    def fusion(clef, shift, status):
        st = dict(clef=clef, shift=shift, a_oct=None, kind='single', bars=[dict(status=status, L=F(4), events=[])])
        if shift:
            decisions.note(st, 'octave-vote', 'h.octave', 0, shift, ('homr', 'other-systems'))
        return dict(systems=[dict(page=1, system=0, ncol=1, staves=[st])])
    main, alt, heads = fusion(('F', 4, 0), 0, 'single'), fusion(('G', 2, 0), 1, 'rule-length'), fusion(('G', 2, -1), 0, 'agree')
    for f in (main, alt, heads):
        decisions.collect(f['systems'], mark=True)
    first = fuse.merge(main, alt, variants=('-rect', ''))
    got1 = decisions.collect(first['systems'], mark=True)
    second = fuse.merge(first, heads, variants=('-rect', '-heads'))
    got2 = decisions.collect(second['systems'], mark=True)
    at = lambda r: (r['field'], r['before'], r['after'], r['from'])
    one, two = ['audiveris-rect', 'audiveris'], ['audiveris', 'audiveris-heads']
    assert sorted(map(at, got1), key=str) == sorted([('a', 'audiveris-rect', 'audiveris', one), ('clef', ['F', 4, 0], ['G', 2, 0], one),
                                                     ('h.octave', 0, 1, one)], key=str)
    assert sorted(map(at, got2), key=str) == sorted([('a', 'audiveris', 'audiveris-heads', two), ('clef', ['G', 2, 0], ['G', 2, -1], two),
                                                     ('h.octave', 1, 0, two)], key=str)


def test_one_engine_alone_does_not_replace_a_bar_the_two_engines_differ_in():
    # the second Audiveris reading has nothing in the bar, so its fusion holds homr alone: that settles nothing, and the
    # bar stays disputed and uncertain (on the review list). The other way round the dispute is brought to light
    def fusion(status):
        bar = dict(status=status, L=F(4), events=[], uncertain=status == 'prior')
        return dict(systems=[dict(page=1, system=0, ncol=1, staves=[dict(clef=('G', 2, 0), shift=0, a_oct=None, kind='single', bars=[bar])])])
    bar = lambda f: f['systems'][0]['staves'][0]['bars'][0]
    kept, got = merged(fusion('prior'), fusion('single'))
    assert (bar(kept)['status'], bar(kept)['uncertain'], got) == ('prior', True, [])
    shown, got = merged(fusion('single'), fusion('prior'))
    assert (bar(shown)['status'], bar(shown)['uncertain'], [r['field'] for r in got]) == ('prior', True, ['a'])
    assert merged(fusion('single'), fusion('single'))[1] == merged(fusion('prior'), fusion('prior'))[1] == []
    # nor does a dispute replace what a rule decided, a bar of cross heads included (there a tie goes to the second reading)
    assert not fuse.better_evidence(dict(status='prior', L=F(4)), dict(status='rule-doubling', L=F(4)), heads_win=True)


def test_a_page_taken_whole_by_a_second_merge_notes_the_fusion_the_first_took_it_from():
    st = lambda status, n: dict(clef=('G', 2, 0), shift=0, a_oct=None, kind='single', bars=[dict(status=status, L=F(4), events=[]) for _ in range(n)])
    fusion = lambda n, status: dict(systems=[dict(page=1, system=0, ncol=n, staves=[st(status, n)])])
    main, alt, heads = fusion(1, 'single'), fusion(2, 'agree'), fusion(3, 'agree')
    heads['systems'][0]['staves'][0]['bars'][1]['status'] = 'agree'
    for f in (main, alt, heads):
        decisions.collect(f['systems'], mark=True)
    first = fuse.merge(main, alt, variants=('-rect', ''))
    decisions.collect(first['systems'], mark=True)
    second = fuse.merge(first, heads, variants=('-rect', '-heads'))
    got = decisions.collect(second['systems'], mark=True)
    assert sorted((r['field'], r['before'], r['after'], r['from']) for r in got) == [
        ('a', 'audiveris', 'audiveris-heads', ['audiveris', 'audiveris-heads']),
        ('agreeing_bars', 2, 3, ['audiveris', 'audiveris-heads'])]


def taken(main_status, alt_status, main_L=F(4), alt_L=F(4)):
    """the status of the bar the merge keeps when the main fusion decided it by main_status and the other by alt_status"""
    st = lambda status, L: dict(clef=('G', 2, 0), shift=0, a_oct=None, kind='single', bars=[dict(status=status, L=L, events=[])])
    out, _ = merged(dict(systems=[dict(page=1, system=0, ncol=1, staves=[st(main_status, main_L)])]),
                    dict(systems=[dict(page=1, system=0, ncol=1, staves=[st(alt_status, alt_L)])]))
    return out['systems'][0]['staves'][0]['bars'][0]['status']


def test_a_bar_the_doubling_rule_decided_in_the_second_fusion_replaces_nothing():
    assert taken('prior', 'rule-doubling') == 'prior'
    assert taken('single', 'rule-doubling') == 'single'


def test_a_bar_the_doubling_rule_decided_in_the_main_fusion_gives_way_to_a_length_or_to_both_engines():
    assert taken('rule-doubling', 'rule-length') == 'rule-length'
    assert taken('rule-doubling', 'agree') == 'agree'


def test_a_length_counts_only_where_both_fusions_give_the_bar_the_same_length_and_agreement_counts_anyway():
    assert taken('single', 'rule-length') == 'rule-length'
    assert taken('single', 'rule-length', alt_L=F(3)) == 'single'
    assert taken('rule-length', 'agree', alt_L=F(3)) == 'agree'
