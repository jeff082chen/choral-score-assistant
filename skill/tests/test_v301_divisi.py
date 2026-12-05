"""3.0.1 P0-01: divisi sub-parts - a voice that only rests, logical voice identity across bars, uncertain spans, and
a validator that checks EACH sub-part (pitch, onset, duration, rests, ties), not the union of all sub-parts.
Fail-first: run with CSA_SCRIPTS pointing at the 3.0.0 scripts folder."""
import copy, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts'))
import pytest


def _n(step, octave, alter=0, tie=None):
    return dict(id=f'{step}{octave}', step=step, octave=octave, alter=alter, tie=tie)


def _e(eid, m, onset, dur, notes, voice='1', rest=False):
    return dict(id=eid, part='P1', staff=1, voice=voice, measure=m, onset=onset, dur=dur, rest=rest, grace=False,
                notes=[dict(x, id=f'{eid}.{x["id"]}') for x in notes], lyrics=[])


def _r(eid, m, onset, dur, voice):
    return _e(eid, m, onset, dur, [], voice=voice, rest=True)


def _sc(events, bars=3):
    return dict(parts=[dict(id='P1', name='S', staves=1, role='voice')],
                measures=[dict(i=k, number=str(k + 1), time='4/4', length='4') for k in range(bars)],
                attrs=[], tempos=[], events=events)


def _line(sc2, pid, m=None):
    return sorted((e['measure'], e['onset'], tuple(f'{n["step"]}{n["octave"]}' for n in e['notes']) or ('r',))
                  for e in sc2['events'] if e['part'] == pid and (m is None or e['measure'] == m))


def _divided_bar():
    return [_e('a1', 0, '0', '4', [_n('E', 5)], '1'), _e('b1', 0, '0', '4', [_n('C', 5)], '2')]


# ----------------------------------------------------------------------------- splitting
def test_a_voice_that_only_rests_keeps_its_sub_part_silent():
    """3.0.0: only SOUNDING voices made a bar divided, so S2's whole-bar rest was ignored and S2 got S1's notes"""
    import divisi as DV
    sc = _sc(_divided_bar() + [_e('a2', 1, '0', '2', [_n('G', 5)], '1'), _e('a3', 1, '2', '2', [_n('F', 5)], '1'),
                               _r('b2', 1, '0', '4', '2')])
    sc2, rep = DV.split(sc, ['P1'])
    assert _line(sc2, 'P1d2', 1) == [(1, '0', ('r',))]
    assert _line(sc2, 'P1d1', 1) == [(1, '0', ('G5',)), (1, '2', ('F5',))]
    assert rep['parts']['P1']['one_rests']


def test_the_upper_voice_resting_leaves_the_lower_line_to_sub_part_two():
    import divisi as DV
    sc = _sc(_divided_bar() + [_r('a2', 1, '0', '4', '1'), _e('b2', 1, '0', '4', [_n('A', 4)], '2')])
    sc2, _ = DV.split(sc, ['P1'])
    assert _line(sc2, 'P1d1', 1) == [(1, '0', ('r',))]
    assert _line(sc2, 'P1d2', 1) == [(1, '0', ('A4',))]


def test_a_partial_rest_silences_only_its_span():
    """S2 rests for beats 1-2 and prints nothing else; S1 sings all bar: S2 must not get S1's first half"""
    import divisi as DV
    sc = _sc(_divided_bar() + [_e('a2', 1, '0', '2', [_n('G', 5)], '1'), _e('a3', 1, '2', '2', [_n('F', 5)], '1'),
                               _r('b2', 1, '0', '2', '2')])
    sc2, rep = DV.split(sc, ['P1'])
    assert (1, '0', ('G5',)) not in _line(sc2, 'P1d2', 1) and (1, '0', ('r',)) in _line(sc2, 'P1d2', 1)
    # beats 3-4: S2 prints nothing - the print does not say, so it is reported as uncertain
    assert any(u['measure'] == 1 for u in rep['parts']['P1']['uncertain'])


def test_a_bar_written_only_in_the_second_voice_keeps_its_identity():
    """3.0.0 ranked voices per bar: a bar with only voice 2 made voice 2 sub-part 1 - and copied it to both lines"""
    import divisi as DV
    sc = _sc(_divided_bar() + [_e('b2', 1, '0', '4', [_n('A', 4)], '2')])
    sc2, rep = DV.split(sc, ['P1'], uncertain='rest')
    assert _line(sc2, 'P1d2', 1) == [(1, '0', ('A4',))] and _line(sc2, 'P1d1', 1) == []
    assert rep['parts']['P1']['identity'] == {'1': {'1': 0, '2': 1}}
    _, rep0 = DV.split(sc, ['P1'])                                    # no decision: reported, release problem
    assert rep0['parts']['P1']['uncertain'] and DV.verify_uncertain(rep0)
    assert DV.verify_uncertain(rep) == []


def test_unison_and_divided_bars_are_unchanged():
    import divisi as DV
    sc = _sc([_e('a', 0, '0', '2', [_n('C', 5)]), _e('b', 0, '2', '2', [_n('E', 5), _n('C', 5)])])
    sc2, rep = DV.split(sc, ['P1'])
    assert _line(sc2, 'P1d1') == [(0, '0', ('C5',)), (0, '2', ('E5',))]
    assert _line(sc2, 'P1d2') == [(0, '0', ('C5',)), (0, '2', ('C5',))]
    assert DV.verify_lanes(sc, sc2, ['P1']) == [] and DV.verify_uncertain(rep) == []


def test_crossed_voices_stay_on_their_lines_while_one_rests():
    import divisi as DV
    sc = _sc([_e('a1', 0, '0', '2', [_n('C', 5)], '1'), _r('a2', 0, '2', '2', '1'),
              _e('b1', 0, '0', '4', [_n('E', 5)], '2')])                    # lower voice written above, upper rests
    sc2, rep = DV.split(sc, ['P1'])
    assert _line(sc2, 'P1d1') == [(0, '0', ('C5',)), (0, '2', ('r',))]
    assert _line(sc2, 'P1d2') == [(0, '0', ('E5',))]
    assert rep['parts']['P1']['crossings'] and DV.verify_lanes(sc, sc2, ['P1']) == []


# ----------------------------------------------------------------------------- the per sub-part validator
def _good():
    import divisi as DV
    sc = _sc(_divided_bar() + [_e('a2', 1, '0', '2', [_n('G', 5)], '1'), _e('a3', 1, '2', '2', [_n('F', 5)], '1'),
                               _e('b2', 1, '0', '2', [_n('D', 5)], '2'), _r('b3', 1, '2', '2', '2')])
    sc2, _ = DV.split(sc, ['P1'])
    assert DV.verify_lanes(sc, sc2, ['P1']) == [] and DV.coverage(sc, sc2, ['P1']) == []
    return DV, sc, sc2


def _ev(sc2, pid, m, onset):
    return next(e for e in sc2['events'] if e['part'] == pid and e['measure'] == m and e['onset'] == onset)


def test_validator_catches_a_note_given_to_the_wrong_sub_part():
    """the union is unchanged (coverage() passes) - only a per sub-part check sees it"""
    DV, sc, sc2 = _good()
    up, low = _ev(sc2, 'P1d1', 1, '0'), _ev(sc2, 'P1d2', 1, '0')
    up['part'], low['part'] = 'P1d2', 'P1d1'
    assert DV.coverage(sc, sc2, ['P1']) == []
    assert DV.verify_lanes(sc, sc2, ['P1'])


def test_validator_catches_a_resting_sub_part_that_sings():
    DV, sc, sc2 = _good()
    x = copy.deepcopy(_ev(sc2, 'P1d1', 1, '2'))
    x['part'] = 'P1d2'
    sc2['events'].append(x)                                            # S2 sings F5 over its own rest
    assert DV.coverage(sc, sc2, ['P1']) == []
    probs = DV.verify_lanes(sc, sc2, ['P1'])
    assert any('does not sing' in p for p in probs) and any('sounds together' in p for p in probs)


def test_validator_catches_a_wrong_duration_and_a_lost_rest():
    DV, sc, sc2 = _good()
    _ev(sc2, 'P1d2', 1, '0')['dur'] = '4'
    assert DV.verify_lanes(sc, sc2, ['P1'])
    DV, sc, sc2 = _good()
    sc2['events'] = [e for e in sc2['events'] if not (e['part'] == 'P1d2' and e['rest'])]
    assert any('rests missing' in p for p in DV.verify_lanes(sc, sc2, ['P1']))


def test_validator_catches_a_cut_tie_and_a_dangling_tie():
    import divisi as DV
    sc = _sc([_e('a', 0, '0', '4', [_n('E', 5, tie='start'), _n('C', 5, tie='start')]),
              _e('b', 1, '0', '4', [_n('E', 5, tie='stop'), _n('C', 5, tie='stop')])])
    sc2, _ = DV.split(sc, ['P1'])
    assert DV.verify_lanes(sc, sc2, ['P1']) == []
    bad = copy.deepcopy(sc2)
    _ev(bad, 'P1d1', 0, '0')['notes'][0]['tie'] = None
    assert any('cut' in p for p in DV.verify_lanes(sc, bad, ['P1']))
    bad = copy.deepcopy(sc2)
    _ev(bad, 'P1d1', 1, '0')['notes'][0].update(step='F', id='x')
    assert any('no same-pitch continuation' in p for p in DV.verify_lanes(sc, bad, ['P1']))


def test_midi_build_blocks_uncertain_divisi_without_a_decision():
    import inspect, midi as M
    src = inspect.getsource(M)
    assert 'DV.verify_lanes(' in src and 'DV.verify_uncertain(' in src and '--divisi-uncertain' in src
