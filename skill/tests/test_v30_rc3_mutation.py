"""3.0.0-rc3 P1-03: mutation testing with a baseline, location- and type-matched detection, more mutation kinds and
a false-positive count. Fail-first against 3.0.0-rc2: run with CSA_SCRIPTS pointing at the rc2 scripts folder."""
import os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts')
sys.path[:0] = [SCRIPTS, os.path.join(SCRIPTS, 'checks')]
import mutation_test as MT


def _f(check, part='P1', staff=1, measure=3, note=None, event=None, kind='K', key=None, advisory=False):
    return dict(check=check, part=part, staff=staff, measure=measure, note=note, event=event, kind=kind,
                key=key or f'{check}|{part}|{measure}|{note}|{event}|{kind}', advisory=advisory)


M_PITCH = dict(kind='pitch', part='P1', staff=1, measures=[3], events=['P1.m3.s1.v1.o0'], notes=['P1.m3.s1.v1.o0.n0'])


def test_a_flag_already_in_the_baseline_is_not_a_detection():
    f = _f('verify', note='P1.m3.s1.v1.o0.n0')
    rows, fp, _ = MT.evaluate([f], [f], [M_PITCH])
    assert not rows[0]['caught'] and fp == []


def test_detection_needs_the_right_place_and_the_right_kind_of_check():
    on_note = _f('verify', note='P1.m3.s1.v1.o0.n0')
    rows, _, _ = MT.evaluate([], [on_note], [M_PITCH])
    assert rows[0]['caught']
    other_note = _f('verify', note='P1.m3.s1.v1.o1.n0')                  # same bar, another note
    rows, fp, same = MT.evaluate([], [other_note], [M_PITCH])
    assert not rows[0]['caught'] and fp == [] and same == [other_note]
    wrong_check = _f('tiecheck', note='P1.m3.s1.v1.o0.n0')               # right place, a tie check
    rows, _, _ = MT.evaluate([], [wrong_check], [M_PITCH])
    assert not rows[0]['caught'] and rows[0]['other_check'] == ['tiecheck:K']


def test_a_new_flag_where_nothing_was_changed_is_a_false_positive():
    far = _f('accrules', measure=9, note='P1.m9.s1.v1.o0.n0')
    rows, fp, _ = MT.evaluate([], [far], [M_PITCH])
    assert fp == [far]
    nxt = _f('validate', staff=None, measure=4, kind='E_TIE_DANGLING')   # carried over the barline: a consequence
    rows, fp, same = MT.evaluate([], [nxt], [M_PITCH])
    assert fp == [] and same == [nxt]


def test_bar_level_and_advisory_flags():
    m = dict(kind='rest', part='P1', staff=1, measures=[3], events=['P1.m3.s1.v1.o0'], notes=['P1.m3.s1.v1.o0.n0'])
    blob = _f('extraheads', advisory=True)
    rows, _, _ = MT.evaluate([], [blob], [m])
    assert rows[0]['caught'] and rows[0]['advisory_only']


def _score():
    evs = []
    for mi in range(16):
        for k, (st, oc) in enumerate([('C', 5), ('D', 5), ('E', 5), ('E', 5)]):
            evs.append(dict(id=f'P1.m{mi}.s1.v1.o{k}', part='P1', staff=1, voice='1', measure=mi, onset=str(k),
                            dur='1', rest=False, grace=False, tuplet=None, lyrics=[],
                            notes=[dict(id=f'P1.m{mi}.s1.v1.o{k}.n0', step=st, alter=0, octave=oc, printed=None,
                                        tie=None, src=dict(page=1, bbox=[100 + 50 * k, 100, 12, 10]))]))
        evs.append(dict(id=f'P1.m{mi}.s1.v1.o4', part='P1', staff=1, voice='1', measure=mi, onset='4', dur='2',
                        rest=False, grace=False, tuplet=None, lyrics=[],
                        notes=[dict(id=f'P1.m{mi}.s1.v1.o4.n{j}', step=s_, alter=0, octave=5, printed=None, tie=None,
                                    src=dict(page=1, bbox=[300, 100 - 5 * j, 12, 10])) for j, s_ in enumerate('CEG')]))
    return dict(parts=[dict(id='P1', name='S')], events=evs)


def test_every_mutation_kind_of_the_brief_is_generated_with_its_location():
    """rc2 had pitch, duration, alter and ties only, with no baseline and no location / type matching"""
    sc = _score()
    lyr = {f'P1|{mi}|s0': dict(notes=[dict(id=f'P1.m{mi}.s1.v1.o{k}', x=100 + 50 * k) for k in range(4)],
                               syllables=[dict(text='la', note=f'P1.m{mi}.s1.v1.o0', x=100)]) for mi in range(16)}
    muts = MT.mutate(sc, lyr, {'P1'}, MT.KINDS, 1, random.Random(1))
    got = {m['kind'] for m in muts}
    for k in ('pitch', 'alter', 'duration', 'rhythm', 'rest', 'missing_note', 'extra_note', 'voice', 'tie_added', 'lyric'):
        assert k in got, k
    units = [(m['part'], m['staff'], mm) for m in muts for mm in m['measures']]
    assert len(units) == len(set(units)), 'one mutation per staff-bar'
    assert all(m['events'] for m in muts)


def test_lyric_position_check_exists():
    import pagechecks as PC
    assert 'lyricpos' in PC.CHECKS
