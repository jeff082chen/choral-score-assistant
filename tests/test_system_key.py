"""system-key: the staves of a system decide its key together, both engines alike, and a sung staff is never a
transposing instrument."""
import os, sys
from fractions import Fraction as F
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import decisions, frozen  # noqa: E402
from fuse import system_key  # noqa: E402


def ev(step, alter, key=None):
    e = dict(onset=F(0), dur=F(1), rest=False, pitches=[[step, alter, 4]], ties=[False], voice=1)
    if key is not None:
        e['key'] = key
    return e


def staff(ka, kh, role='voice', clef=('G', 2, 0), step='B'):
    """one staff of one bar: Audiveris read key ka, homr key kh; the adopted reading is Audiveris' (a plain note)"""
    a = [ev(step, 0)] if ka is not None else None
    h = [ev(step, -1 if kh is not None and kh < 0 else 0, kh)] if kh is not None else None
    b = dict(a=frozen.freeze(a) if a else None, h=frozen.freeze(h) if h else None, events=[ev(step, 0)] if a else [ev(step, h[0]['pitches'][0][1], kh)],
             source='audiveris' if a else 'homr', L=F(1))
    return dict(clef=list(clef), key=ka if ka is not None else kh, key_a=ka, key_h=kh, role=role, bars=[b])


def system(*staves):
    return dict(page=1, system=0, ncol=1, staves=list(staves), conflicts=[])


def keys(sy):
    return [st['key'] for st in sy['staves']]


def test_the_key_most_readings_show_wins_whichever_engine_read_it():
    sy = system(staff(0, -1), staff(0, -1), staff(-1, -1))      # Audiveris read no flat on two staves
    system_key([sy])
    assert keys(sy) == [-1, -1, -1]
    assert 'key_by' not in sy
    # the staff key changed is one decision of field key, from the key as read
    recs = [r for r in sy['staves'][0][decisions.KEY] if r['field'] == 'key']
    assert [(r['rule'], r['before'], r['after']) for r in recs] == [('system-key', 0, -1)]
    assert decisions.KEY not in sy['staves'][2] or not any(r['field'] == 'key' for r in sy['staves'][2][decisions.KEY])


def test_a_tie_goes_to_homr_and_is_marked_for_the_user():
    # four votes, two for each key: homr's own votes all say -1
    sy = system(staff(0, -1), staff(0, -1))
    system_key([sy])
    assert keys(sy) == [-1, -1]
    assert sy['key_by'] == 'tie'
    assert any('homr' in c for c in sy['conflicts'])


def test_two_staves_whose_engines_agree_on_one_key_and_differ_on_the_other():
    # two staves with pitches: four votes; 3 of 4 for 0 is a majority of at least 3 votes
    sy = system(staff(0, 0), staff(0, -1))
    system_key([sy])
    assert keys(sy) == [0, 0] and 'key_by' not in sy


def test_a_single_staff_has_two_votes_and_only_homr_can_settle_it():
    # one staff: two votes, under the 3 needed; where the engines differ, homr's is taken and marked
    sy = system(staff(0, -1))
    system_key([sy])
    assert keys(sy) == [-1] and sy['key_by'] == 'tie'
    # where they agree, nothing changes and nothing is marked
    sy = system(staff(2, 2))
    system_key([sy])
    assert keys(sy) == [2] and 'key_by' not in sy and not sy['conflicts']


def test_homr_split_on_a_tie_decides_nothing():
    sy = system(staff(0, -1), staff(-1, 0))
    system_key([sy])
    assert keys(sy) == [0, -1] and 'key_by' not in sy


def test_percussion_staves_do_not_vote():
    sy = system(staff(0, -1), staff(0, -1), staff(-1, -1), staff(0, 0, role='percussion', clef=('percussion', 0, 0)), staff(0, 0, role='percussion', clef=('percussion', 0, 0)))
    system_key([sy])
    assert keys(sy)[:3] == [-1, -1, -1]


def test_a_sung_staff_both_engines_read_in_another_key_takes_the_systems_and_the_conflict_is_noted():
    # in every system the alto is read with no flat by both engines, the other staves with one: a transposing
    # instrument would be left alone, a sung staff is not one
    sys_ = [system(staff(-1, -1), staff(0, 0), staff(-1, -1), staff(-1, -1)) for _ in range(3)]
    system_key(sys_)
    for sy in sys_:
        assert keys(sy) == [-1, -1, -1, -1]
        assert any('both engines read 0 on staff 2' in c for c in sy['conflicts'])


def test_an_instrument_both_engines_read_in_another_key_is_left_alone():
    sys_ = [system(staff(-1, -1), staff(1, 1, role='instrument'), staff(-1, -1), staff(-1, -1)) for _ in range(3)]
    system_key(sys_)
    for sy in sys_:
        assert keys(sy) == [-1, 1, -1, -1] and not sy['conflicts']


def test_a_staff_only_audiveris_reads_in_another_key_is_no_transposing_instrument():
    # before, a staff Audiveris misread throughout was taken for one and never set right
    sys_ = [system(staff(-1, -1), staff(0, -1, role='keyboard'), staff(-1, -1), staff(-1, -1)) for _ in range(3)]
    system_key(sys_)
    for sy in sys_:
        assert keys(sy) == [-1, -1, -1, -1]


def test_a_plain_note_takes_the_flat_the_other_engine_read():
    sy = system(staff(0, -1), staff(-1, -1), staff(-1, -1))
    system_key([sy])
    b = sy['staves'][0]['bars'][0]
    assert b['events'][0]['pitches'][0][:2] == ['B', -1] and b['key_set'] == [0, -1]


def test_a_drum_staff_read_with_a_treble_clef_does_not_vote():
    # three drum staves with no key would outvote two staves with one flat: one homr read a percussion clef on
    # (Audiveris a treble clef), two whose bars have cross noteheads
    drums = [staff(0, 0) for _ in range(3)]
    drums[0]['clef_h'] = ['percussion', 0, 0]
    for d in drums[1:]:
        d['bars'][0]['unpitched'] = True
    sy = system(staff(-1, -1), staff(-1, -1), *drums)
    system_key([sy])
    assert keys(sy) == [-1, -1, 0, 0, 0]
    assert all(decisions.KEY not in d for d in drums)


def test_a_staff_set_aside_as_no_music_does_not_vote_and_keeps_its_key():
    # drums on five lines with no clef printed, the noteheads not crosses: one engine read a clef, the other none;
    # voices.py gave the staves the role skip; their six votes for no key would outweigh the four for one flat
    skipped = [staff(0, 0, role='skip'), staff(0, 0, role='skip'), staff(0, None, role='skip'), staff(None, 0, role='skip')]
    sy = system(staff(-1, -1), staff(-1, -1), *skipped)
    system_key([sy])
    assert keys(sy) == [-1, -1, 0, 0, 0, 0] and 'key_by' not in sy
    assert all(decisions.KEY not in d for d in skipped)


def test_a_staff_of_cross_noteheads_does_not_vote_and_keeps_its_key():
    # three staves of cross noteheads (both engines read a treble clef and no key) would outvote two staves with
    # one flat; outvoted, they would be set to one flat themselves
    drums = [staff(0, 0) for _ in range(3)]
    for d in drums:
        d['bars'][0]['unpitched'] = True
    sy = system(staff(-1, -1), staff(-1, -1), *drums)
    system_key([sy])
    assert keys(sy) == [-1, -1, 0, 0, 0]
    sy = system(staff(-1, -1), staff(-1, -1), staff(-1, -1), *[dict(d, bars=[dict(d['bars'][0])]) for d in drums[:1]])
    system_key([sy])
    assert keys(sy) == [-1, -1, -1, 0]
