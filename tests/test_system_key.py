"""system-key: the staves of a system decide its key together, both engines alike, and a sung staff is never a
transposing instrument."""
import os, sys
from fractions import Fraction as F
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import decisions, frozen  # noqa: E402
import fuse  # noqa: E402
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
    b = dict(a=frozen.freeze(a) if a else None, h=frozen.freeze(h) if h else None, a_key=ka, events=[ev(step, 0)] if a else [ev(step, h[0]['pitches'][0][1], kh)],
             source='audiveris' if a else 'homr', L=F(1))
    return dict(clef=list(clef), key=ka if ka is not None else kh, key_h=kh, role=role, bars=[b])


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


# keys that change inside a system: a staff over several bar columns, each engine's key bar by bar
def long_staff(a_keys, h_keys, role='voice', a_steps=None, h_steps=None):
    """a_keys, h_keys: the key each engine read in each bar (None: not read); the adopted reading is Audiveris'"""
    bars = []
    for c, (ka, kh) in enumerate(zip(a_keys, h_keys)):
        a = [ev((a_steps or 'B' * len(a_keys))[c], 0)] if ka is not None else None
        h = [ev(*((h_steps[c] if h_steps else ('B', 0)) + (kh,)))] if kh is not None else None
        bars.append(dict(a=frozen.freeze(a) if a else None, h=frozen.freeze(h) if h else None, a_key=ka,
                         events=[dict(e) for e in (a or h)], source='audiveris' if a else 'homr', L=F(1)))
    ka0 = next((k for k in a_keys if k is not None), None)
    return dict(clef=['G', 2, 0], key=ka0, key_h=kh, role=role, bars=bars)


def long_system(*staves, page=1):
    return dict(page=page, system=0, ncol=len(staves[0]['bars']), staves=list(staves), conflicts=[])


def bar_keys(sy):
    return [[b.get('key') for b in st['bars']] for st in sy['staves']]


def test_a_change_most_readings_show_holds_from_its_bar():
    sy = long_system(*[long_staff([-1, -1, 0, 0], [-1, -1, 0, 0]) for _ in range(3)])
    system_key([sy])
    assert bar_keys(sy) == [[None, None, 0, 0]] * 3 and 'key_by' not in sy
    assert [st['key'] for st in sy['staves']] == [-1, -1, -1]


def test_a_change_only_homr_read_is_taken_on_a_tie_and_marked():
    # Audiveris keeps the old key through the system, homr reads the new one: six votes to six
    sy = long_system(*[long_staff([-1, -1, -1, -1], [-1, -1, 0, 0]) for _ in range(3)])
    system_key([sy])
    assert bar_keys(sy) == [[None, None, 0, 0]] * 3
    assert sy['key_by'] == 'tie' and any('from bar 3' in c for c in sy['conflicts'])


def test_a_change_the_next_system_does_not_open_in_is_no_change():
    # the last bar read in another key, the next system in the old one: a courtesy signature at the end of the line
    # is no bar of it, and a misread last bar is no change
    one = long_system(*[long_staff([2, 2, 2, 0], [2, 2, 2, 0]) for _ in range(3)])
    two = long_system(*[long_staff([2, 2], [2, 2]) for _ in range(3)], page=2)
    system_key([one, two])
    assert bar_keys(one) == [[None] * 4] * 3 and bar_keys(two) == [[None] * 2] * 3


def test_a_change_the_next_system_opens_in_is_taken():
    one = long_system(*[long_staff([2, 2, 0, 0], [2, 2, 0, 0]) for _ in range(3)])
    two = long_system(*[long_staff([0, 0], [0, 0]) for _ in range(3)], page=2)
    system_key([one, two])
    assert bar_keys(one) == [[None, None, 0, 0]] * 3


def test_a_bar_that_goes_back_on_its_own_does_not_take_the_key_back():
    sy = long_system(*[long_staff([-1, -1, 0, -1, 0], [-1, -1, 0, -1, 0]) for _ in range(3)])
    system_key([sy])
    assert bar_keys(sy) == [[None, None, 0, 0, 0]] * 3


def test_one_staff_read_by_homr_alone_keeps_its_keys():
    # one vote a bar: too few to decide a change
    sy = long_system(long_staff([None, None, None], [1, -2, -2]))
    system_key([sy])
    assert bar_keys(sy) == [[None, None, None]]


def test_after_a_change_a_plain_note_takes_the_sign_of_the_new_key():
    # the key changes to one sharp from the third bar: Audiveris read the change and a plain F (its reading is the
    # adopted one), homr F sharp
    staves = [long_staff([0, 0, 1], [0, 0, 1], a_steps='BBF', h_steps=[('B', 0), ('B', 0), ('F', 1)]) for _ in range(3)]
    for st in staves:
        st['bars'][2]['a_key'] = 0               # Audiveris missed the change on its own reading of the bar
    staves[1]['bars'][2]['a_key'] = 1; staves[2]['bars'][2]['a_key'] = 1
    sy = long_system(*staves)
    system_key([sy])
    b = sy['staves'][0]['bars'][2]
    assert b['key'] == 1 and b['events'][0]['pitches'][0][:2] == ['F', 1] and b['key_set'] == [0, 1]


def test_a_bar_taken_from_the_other_reading_brings_the_key_that_reading_read_it_under():
    # the two Audiveris readings read the staff in different keys; the bar the merge takes is looked up under the
    # key of the reading it comes from
    def fusion(a_key, status):
        st = dict(clef=('G', 2, 0), shift=0, a_oct=None, kind='single',
                  bars=[dict(status=status, L=F(1), events=[], a_key=a_key)])
        return dict(systems=[dict(page=1, system=0, ncol=1, staves=[st])])
    main, alt = fusion(0, 'single'), fusion(-1, 'agree')
    for f in (main, alt):
        decisions.collect(f['systems'], mark=True)
    out = fuse.merge(main, alt, variants=('-rect', ''))
    st = out['systems'][0]['staves'][0]
    assert st['bars'][0]['a_key'] == -1


def unplaced(*ks):
    """staves whose Audiveris reading was not placed in bars: homr's keys ks alone vote"""
    out = [staff(0, k) for k in ks]
    for st in out:
        st['bars'][0]['a_key'] = None
    return out


def test_a_reading_audiveris_could_not_place_in_bars_has_no_vote():
    # Audiveris read no sharps on three staves but its bars were not taken (a bar count the others do not share):
    # homr's three sharps are the key by the votes, not by a preference; homr reads it on every staff, so it is
    # not noted
    sy = system(*unplaced(3, 3, 3))
    system_key([sy])
    assert keys(sy) == [3, 3, 3] and 'key_by' not in sy and not sy['conflicts']


def test_a_key_one_engine_alone_decides_and_reads_differently_on_its_staves_is_noted():
    sy = system(*unplaced(3, 3, 3, 3, 0))
    system_key([sy])
    assert keys(sy) == [3, 3, 3, 3, 3] and sy['key_by'] == 'one-engine'
    assert sy['conflicts'] == ['key: 3 is read by one engine only, and not on every staff; no reading of the other bears it out']
    both = system(staff(3, 3), staff(3, 3), staff(3, 3), staff(0, 3))     # both engines vote: nothing to note
    system_key([both])
    assert keys(both) == [3, 3, 3, 3] and 'key_by' not in both


def test_a_change_of_key_one_engine_alone_reads_and_not_on_every_staff_is_noted():
    # the system opens in no sharps by both engines; from the second bar on homr alone reads two, on four staves of
    # five (Audiveris' reading of the staves has no key there)
    sy = long_system(*[long_staff([0, None, None], [0, 2, 2]) for _ in range(4)], long_staff([0, None, None], [0, 0, 0]))
    system_key([sy])
    assert [b.get('key') for b in sy['staves'][0]['bars']] == [None, 2, 2]
    assert sy['key_by'] == 'one-engine'
    assert sy['conflicts'] == ['key: from bar 2, 2 is read by one engine only, and not on every staff; no reading of the other bears it out']
    same = long_system(*[long_staff([0, None, None], [0, 2, 2]) for _ in range(3)])    # on every staff: not noted
    system_key([same])
    assert [b.get('key') for b in same['staves'][0]['bars']] == [None, 2, 2] and 'key_by' not in same


def test_a_system_whose_votes_settle_no_key_notes_staves_left_in_different_keys():
    # Audiveris read four sharps on one staff and its reading of the other was not placed; homr read none on both:
    # two votes each way are too few, and the staves keep 0 and 4
    one, two = staff(None, 0), staff(4, 0)
    two['bars'][0]['a_key'] = None
    sy = system(one, two)
    system_key([sy])
    assert keys(sy) == [0, 4] and 'key_by' not in sy
    assert sy['conflicts'] == ['key: the votes settle no key and the staves keep the keys they read, which differ: staff 1 0, staff 2 4']
    same = system(staff(-1, -1), staff(-1, -1))           # too few votes, but the staves agree: nothing to note
    system_key([same])
    assert not same['conflicts']


def test_a_transposing_instrument_left_in_its_own_key_is_no_disagreement_to_note():
    # the instrument reads two sharps where the voices read none, in a system the votes settle; in the next the
    # votes settle nothing, and only the instrument is in another key
    settled = system(staff(0, 0), staff(0, 0), staff(2, 2, role='instrument'))
    unsettled = system(staff(None, 0), staff(0, None), staff(None, 2, role='instrument'))
    system_key([settled, unsettled])
    assert keys(unsettled) == [0, 0, 2] and not unsettled['conflicts']


def test_an_audiveris_reading_not_placed_in_bars_makes_no_transposing_instrument_and_no_shared_reading():
    # Audiveris and homr both read two sharps on the third staff, but Audiveris' bars of it were not placed: homr
    # alone read the other key, so it is no instrument that transposes and no reading both engines share
    inst = staff(2, 2, role='instrument'); inst['bars'][0]['a_key'] = None
    sy = system(staff(0, 0), staff(0, 0), inst)
    system_key([sy])
    assert keys(sy) == [0, 0, 0]
    sung = staff(2, 2); sung['bars'][0]['a_key'] = None
    sy = system(staff(0, 0), staff(0, 0), sung)
    system_key([sy])
    assert keys(sy) == [0, 0, 0] and not sy['conflicts']


def kb_bar(a_key=1, h_key=2, h_octave=4, h_onset=F(0)):
    """a keyboard staff whose bar is Audiveris' plain C4, read under a_key; homr read the bar under h_key, with C#"""
    st = staff(1, 2, role='keyboard', step='C')
    b = st['bars'][0]
    b['a_key'] = a_key
    h = [dict(onset=h_onset, dur=F(1), rest=False, pitches=[['C', 1, h_octave]], ties=[False], voice=1, key=h_key)] if h_key is not None else None
    b['h'] = frozen.freeze(h) if h else None
    return st


def filled(st):
    sy = system(staff(2, 2), staff(2, 2), st)
    system_key([sy])
    b = sy['staves'][2]['bars'][0]
    return b['events'][0]['pitches'][0][:2] == ['C', 1], b.get('key_set')


def test_a_plain_note_takes_the_sharp_only_where_the_other_engine_read_it_in_the_key_in_force():
    assert filled(kb_bar()) == (True, [1, 2])
    assert filled(kb_bar(a_key=None)) == (False, None)        # Audiveris' reading was not placed: no key it was read under
    assert filled(kb_bar(a_key=2)) == (False, None)           # read under the key in force: the C stands as read
    assert filled(kb_bar(h_key=None)) == (False, None)        # homr has no reading of the bar
    assert filled(kb_bar(h_octave=5)) == (False, None)        # homr's C# is another note
    assert filled(kb_bar(h_onset=F(1, 2))) == (False, None)
