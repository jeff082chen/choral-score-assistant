"""dev/decisions_check.py: every difference between a reading and what was adopted needs a decision at its place."""
import json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dev'))
import decisions_check  # noqa: E402

E = lambda onset, **more: dict(dict(onset=onset, dur='1', rest=False, pitches=[['C', 0, 4]], ties=[False]), **more)


def PARTS(made, second=None, merge=None, after=()):
    """decisions.json: what the main fusion decided, and with a second fusion what that one and the merge did"""
    return dict(fusions=[dict(reading='audiveris-rect', decisions=made)] + ([dict(reading='audiveris', decisions=second)] if second is not None else []),
                merges=[dict(reading='audiveris', decisions=merge)] if merge is not None else [], decisions=list(after))


def _work(tmp, bar, made):
    fused = dict(systems=[dict(page=1, system=0, staves=[dict(bars=[bar])])])
    (tmp / 'fused.json').write_text(json.dumps(fused)); (tmp / 'decisions.json').write_text(json.dumps(PARTS(made)))
    return str(tmp)


AT = dict(page=1, system=0, staff=0, col=0)


def test_a_bar_adopted_as_read_needs_nothing(tmp_path):
    bar = dict(a=[E('0')], h=[E('0')], events=[E('0')], status='agree', source='audiveris')
    assert decisions_check.check(_work(tmp_path, bar, [])) == []


R = lambda rule, field, before, after, **at: dict(rule=rule, field=field, before=before, after=after, at=dict(AT, **at))
kinds = lambda tmp, bar, made: sorted(m[0] for m in decisions_check.check(_work(tmp, bar, made)))


def test_a_choice_and_a_changed_field_each_need_their_decision(tmp_path):
    bar = dict(a=[E('0')], h=[E('0'), E('1')], events=[E('0'), E('1', ties=[True])], status='rule-length', source='homr')
    assert kinds(tmp_path, bar, []) == ['choice', 'ties']
    choice = R('length', 'source', None, 'homr')
    assert kinds(tmp_path, bar, [choice]) == ['ties']
    assert kinds(tmp_path, bar, [choice, R('tie-union', 'ties', [False], [True], onset='0')]) == ['stale:ties', 'ties']     # another event
    assert kinds(tmp_path, bar, [choice, R('tie-union', 'ties', [False], [True], onset='1')]) == []


def test_events_that_are_not_the_readings_need_a_decision_for_the_whole_bar(tmp_path):
    bar = dict(a=[E('0'), E('1')], h=None, events=[E('0', dur='2', rest=True, pitches=[])], status='single', source='audiveris')
    assert kinds(tmp_path, bar, []) == ['events']
    assert kinds(tmp_path, bar, [R('silent-bar', 'events', 2, 1)]) == []
    assert kinds(tmp_path, bar, [R('silent-bar', 'events', 2, 3)]) == ['stale:events']      # it says three, the bar has one


MOVED = dict(a=[E('0')], h=[E('0', pitches=[['D', 0, 4]])], events=[E('0')], status='rule-doubling', source='audiveris')
FIRST = R('prefer-homr', 'source', None, 'homr')


def test_the_last_choice_recorded_is_the_reading_the_bar_has(tmp_path):
    """a later rule moved the bar from homr to Audiveris (external review 2026-12-19, case 1: then the model's choice)"""
    assert kinds(tmp_path, MOVED, []) == ['choice']
    assert kinds(tmp_path, MOVED, [FIRST, R('doubling', 'source', 'homr', 'audiveris')]) == []
    assert kinds(tmp_path, MOVED, [FIRST]) == ['stale:source']                                                # the move left no record
    assert kinds(tmp_path, MOVED, [FIRST, R('doubling', 'source', 'homr', 'homr')]) == ['stale:source']     # its record says homr
    assert kinds(tmp_path, MOVED, [FIRST, R('doubling', 'source', 'audiveris', 'audiveris')]) == ['gap:source']


def test_what_was_decided_about_the_events_of_a_reading_that_was_replaced_is_not_held_against_the_bar(tmp_path):
    tie = R('tie-union', 'ties', [False], [True], onset='0')
    assert kinds(tmp_path, MOVED, [FIRST, tie, R('doubling', 'source', 'homr', 'audiveris')]) == []
    assert kinds(tmp_path, MOVED, [FIRST, R('doubling', 'source', 'homr', 'audiveris'), tie]) == ['stale:ties']


def test_a_decision_about_an_event_left_what_the_event_has_or_what_a_later_one_found(tmp_path):
    bar = dict(a=[E('0')], h=[E('0')], events=[E('0', ties=[True])], status='agree', source='audiveris')
    tie = lambda before, after: R('tie-union', 'ties', before, after, onset='0')
    assert kinds(tmp_path, bar, [tie([False], [True])]) == []
    assert kinds(tmp_path, bar, [tie([False], [False])]) == ['stale:ties', 'ties']           # says it left no tie
    assert kinds(tmp_path, bar, [tie([True], [True])]) == ['gap:ties']                       # says it found one: none was read
    assert kinds(tmp_path, bar, [tie([False], ['x']), tie(['x'], [True])]) == []             # changed twice, each recorded
    assert kinds(tmp_path, bar, [tie([False], [True]), tie([True], [False])]) == ['stale:ties']       # undone, yet the bar has it
    plain = dict(bar, events=[E('0')])
    assert kinds(tmp_path, plain, [tie([False], [True]), tie([True], [False])]) == []        # set and undone, both recorded
    assert kinds(tmp_path, plain, [tie([False], [True])]) == ['stale:ties']                  # set, and the bar does not have it


def test_two_events_at_one_onset_are_not_told_apart(tmp_path):
    two = lambda t: [E('0', ties=[t]), E('0', pitches=[['E', 0, 4]])]
    bar = dict(a=two(False), h=two(False), events=two(True), status='agree', source='audiveris')
    assert kinds(tmp_path, bar, [R('tie-union', 'ties', [False], [True], onset='0')]) == []


def test_notes_without_pitch_and_a_length_of_its_own_need_a_decision(tmp_path):
    bar = dict(a=[E('0')], h=[E('0')], events=[E('0')], status='agree', source='audiveris', unpitched=True, L='3')
    def run(made):
        fused = dict(systems=[dict(page=1, system=0, lengths=['4'], staves=[dict(bars=[bar])])])
        (tmp_path / 'fused.json').write_text(json.dumps(fused)); (tmp_path / 'decisions.json').write_text(json.dumps(PARTS(made)))
        return sorted(m[0] for m in decisions_check.check(str(tmp_path)))
    assert run([]) == ['L', 'unpitched']
    assert run([R('cross-heads', 'unpitched', None, True), R('second-reading', 'L', '4', '3')]) == []


def test_the_history_of_a_bar_is_that_of_the_fusion_it_comes_from(tmp_path):
    bar = dict(a=[E('0')], h=[E('0')], events=[E('0')], status='prior', source='homr', audiveris_page='alt')
    took = [R('second-reading', 'a', 'audiveris-rect', 'audiveris')]
    def run(main, second, merge, bar=bar):
        fused = dict(systems=[dict(page=1, system=0, staves=[dict(bars=[bar])])])
        (tmp_path / 'fused.json').write_text(json.dumps(fused)); (tmp_path / 'decisions.json').write_text(json.dumps(PARTS(main, second, merge)))
        return sorted(m[0] for m in decisions_check.check(str(tmp_path)))
    choice = R('prefer-homr', 'source', None, 'homr')
    assert run([], [choice], took) == []
    assert run([choice], [], took) == ['choice']                 # the main fusion chose there; the bar is the second's, which did not
    assert run([R('length', 'source', None, 'audiveris')], [choice], took) == []       # what the main fusion chose there is not held against it
    assert run([choice], [], []) == ['origin']                   # marked as taken, and no merge took it
    assert run([choice], [], took, dict(bar, audiveris_page=None)) == ['choice', 'origin']
    # the decision of the merge made to name the main fusion: the bar would read the main fusion's history
    assert run([], [choice], [R('second-reading', 'a', 'audiveris-rect', 'audiveris-rect')]) == ['choice', 'origin']
    assert run([], [choice], [R('second-reading', 'a', 'audiveris', 'audiveris')]) == ['origin']      # it was not the second's before
    whole = [dict(rule='second-reading', field='a', before='audiveris-rect', after='audiveris', at=dict(page=1, system=0))]
    assert run([], [choice], whole, dict(bar, audiveris_page=None)) == []        # a page taken whole: its bars are the second fusion's, unmarked


def test_a_decision_about_a_system_a_staff_or_a_column_is_read_and_explains_no_event(tmp_path):
    bar = dict(a=[E('0')], h=[E('0')], events=[E('0', ties=[True])], status='agree', source='audiveris')
    wider = [dict(rule='bar-count', field='ncol', before=1, after=2, at=dict(page=1, system=0)),
             dict(rule='clef-vote', field='clef', before='G2', after='F4', at=dict(page=1, system=0, staff=0)),
             dict(rule='usual-length', field='ties', before=[False], after=[True], at=dict(page=1, system=0, col=0))]
    assert [m[0] for m in decisions_check.check(_work(tmp_path, bar, wider))] == ['ties']


def test_the_first_choice_recorded_found_no_reading_chosen(tmp_path):
    """the first choice deleted, the later move left (independent verification 2026-12-19)"""
    assert kinds(tmp_path, MOVED, [R('doubling', 'source', 'homr', 'audiveris')]) == ['gap:source']


def test_a_decision_about_a_value_the_bar_does_not_hold_is_counted_not_checked(tmp_path):
    bar = dict(a=[E('0')], h=[E('0')], events=[E('0')], status='agree', source='audiveris')
    decisions_check.unheld.clear()
    assert kinds(tmp_path, bar, [R('second-reading', 'clef', 'G2', 'F4')]) == [] and decisions_check.unheld == {'clef': 1}


def test_a_bar_read_alike_by_both_has_its_source_before_any_decision(tmp_path):
    bar = dict(a=[E('0')], h=[E('0')], events=[E('0')], status='repeat-sign', source='homr')
    move = R('repeat-sign', 'source', 'audiveris', 'homr')
    assert kinds(tmp_path, bar, [move, R('repeat-sign', 'status', 'agree', 'repeat-sign')]) == []
    assert kinds(tmp_path, bar, [move, R('repeat-sign', 'status', 'prior', 'repeat-sign')]) == ['gap:source']      # a bar a rule chose
    assert kinds(tmp_path, bar, [move]) == ['gap:source']


def test_a_bar_with_a_key_of_its_own_needs_the_decision_that_gave_it(tmp_path):
    """the key changed inside the system (system-key): from the change on every bar carries the new key"""
    bar = dict(a=[E('0')], h=[E('0')], events=[E('0')], status='agree', source='audiveris', key=-3)
    assert kinds(tmp_path, bar, []) == ['key']
    assert kinds(tmp_path, bar, [R('system-key', 'key', None, -3)]) == []
    assert kinds(tmp_path, bar, [R('system-key', 'key', None, -2)]) == ['stale:key']       # it says two flats, the bar has three
    assert kinds(tmp_path, bar, [R('system-key', 'key', 0, -3)]) == ['gap:key']            # a bar has no key before one is decided


def _system(tmp, system, made, second=None, merge=None):
    fused = dict(systems=[dict(dict(page=1, system=0, staves=[dict(bars=[])] * 4), **system)])
    (tmp / 'fused.json').write_text(json.dumps(fused))
    (tmp / 'decisions.json').write_text(json.dumps(PARTS(made, second, merge)))
    return sorted(m[0] for m in decisions_check.check(str(tmp)))


J = lambda before, after, system=0: dict(rule='join-groups', field='joined', before=before, after=after, at=dict(page=1, system=system))


def test_a_system_put_together_from_groups_needs_the_decision_that_left_its_sizes(tmp_path):
    assert _system(tmp_path, dict(joined=[2, 2]), []) == ['join']
    assert _system(tmp_path, dict(joined=[2, 2]), [J([[0, 1], [2, 3]], [2, 2])]) == []
    assert _system(tmp_path, dict(joined=[2, 2]), [J([[0, 1], [2, 3]], [2, 2], system=1)]) == ['join']        # another system
    assert _system(tmp_path, dict(joined=[2, 2]), [J([[0, 0], [1, 3]], [1, 3])]) == ['join']                  # other sizes


def test_a_decision_of_join_groups_at_a_system_not_put_together_is_stale(tmp_path):
    assert _system(tmp_path, {}, [J([[0, 1], [2, 3]], [2, 2])]) == ['stale:join']
    assert _system(tmp_path, dict(joined_by_hand=1), [J([[0, 1], [2, 3]], [2, 2])]) == ['stale:join']
    # the user joined the system further: it holds the join without being that join alone
    assert _system(tmp_path, dict(joined_by_hand=2), [J([[0, 1], [2, 3]], [2, 2])]) == []


def test_a_decision_of_join_groups_names_one_group_for_every_size_each_within_it_and_apart(tmp_path):
    held = lambda before, after=[2, 2]: _system(tmp_path, dict(joined=after), [J(before, after)])
    assert held([[0, 1], [2, 3]]) == []
    assert held(None) == ['stale:join']                         # the groups not named
    assert held([[0, 1]]) == ['stale:join']                     # one group for two sizes
    assert held([[0, 3]], [4]) == ['stale:join']                # a join of one group is none
    assert held([[0, 2], [3, 3]]) == ['stale:join']             # three staves in a group of two
    assert held([[1, 0], [2, 3]]) == ['stale:join']             # first after last
    assert held([[0, 1], [1, 2]]) == ['stale:join']             # sharing a staff
    assert held([[2, 3], [0, 1]]) == ['stale:join']             # not from the top down
    assert held([[1, 1], [2, 3]]) == []                         # a staff an engine added has no number
    assert held([None, [0, 1]]) == []                           # a group of such staves alone


def test_the_join_of_a_page_taken_whole_is_read_in_the_fusion_it_comes_from(tmp_path):
    took = [dict(rule='second-reading', field='a', before='audiveris-rect', after='audiveris', at=dict(page=1, system=0))]
    join = [J([[0, 1], [2, 3]], [2, 2])]
    assert _system(tmp_path, dict(joined=[2, 2]), join, second=[], merge=took) == ['join']       # the main fusion's is not its history
    assert _system(tmp_path, dict(joined=[2, 2]), [], second=join, merge=took) == []
    assert _system(tmp_path, {}, join, second=[], merge=took) == []                               # nor held against it


def test_a_decision_of_join_groups_in_a_fusion_no_system_comes_from_is_held_against_itself(tmp_path):
    good, bad = [J([[0, 1], [2, 3]], [2, 2])], [J([[0, 1], [1, 3]], [2, 2])]
    assert _system(tmp_path, dict(joined=[2, 2]), good, second=good, merge=[]) == []
    assert _system(tmp_path, dict(joined=[2, 2]), good, second=bad, merge=[]) == ['stale:join']
    assert _system(tmp_path, {}, [], second=bad, merge=[]) == ['stale:join']                   # at a system the main fusion did not join
    assert _system(tmp_path, {}, [], second=good, merge=[]) == []
