"""The length rules of fuse.py and readings.py not in test_bar_lengths (usual-carried, usual-length off, breve, undot)
and voice-lines, each where it acts and where it does not, on readings and pages made up here: no score."""
import collections, os, sys
from fractions import Fraction as F
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import corrections, decisions, fuse, readings, rules  # noqa: E402

U = F(4)


def votes(*lengths):
    return collections.Counter(lengths)


# usual-carried

def test_a_system_in_which_no_two_bars_have_the_same_length_takes_the_usual_length_of_the_one_before():
    made = []
    assert fuse.system_usual([votes(F(3)), votes(F(5))], [None, None], U, made) == U
    assert made == [('usual-carried', 'length', F(3), U, ('audiveris', 'homr', 'other-systems'))]


def test_a_system_no_staff_shows_a_length_in_takes_the_usual_length_of_the_one_before():
    made = []
    assert fuse.system_usual([collections.Counter(), collections.Counter()], [None, None], U, made) == U
    assert made == [('usual-carried', 'length', F(0), U, ('audiveris', 'homr', 'other-systems'))]


def test_a_system_with_two_bars_of_one_length_keeps_its_own_usual_length():
    made = []
    assert fuse.system_usual([votes(F(3)), votes(F(3)), votes(F(5))], [None] * 3, U, made) == F(3) and made == []


def test_usual_carried_off_keeps_the_systems_own_length(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'usual-carried'})
    made = []
    assert fuse.system_usual([votes(F(3)), votes(F(5))], [None, None], U, made) == F(3) and made == []    # the first of equals


# usual-length (where it acts: test_bar_lengths)

def test_usual_length_off_lets_the_staves_vote_where_two_show_the_usual_length(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'usual-length'})
    shows = lambda: collections.defaultdict(set, {U: {0, 1}, F(3): {2, 3, 4}})
    c = dict(votes=votes(U, U, F(3), F(3), F(3)), homr=F(3), a=shows(), h=shows(),
             in_force={U}, printed=None, rests=collections.Counter())
    assert fuse.bar_lengths([c], U, None)[0]['count'] == F(3)


# breve

def note(onset, dur, step='C'):
    return dict(onset=F(onset), dur=F(dur), rest=False, pitches=[(step, 0, 4)])


EIGHT = [note(0, 4), note(4, 4, 'D')]           # another part fills a bar of eight quarters with two notes


def test_a_whole_note_homr_reads_alone_in_a_bar_of_eight_quarters_is_a_breve():
    assert fuse.is_breve([note(0, 4)], None, F(8), [EIGHT])


def test_no_breve_where_audiveris_reads_a_note_in_the_bar():
    assert not fuse.is_breve([note(0, 4)], [note(0, 4)], F(8), [EIGHT])


def test_no_breve_where_no_other_part_fills_the_bar_with_several_notes():
    assert not fuse.is_breve([note(0, 4)], None, F(8), [[note(0, 8)]])
    assert not fuse.is_breve([note(0, 4)], None, F(8), [])


def test_no_breve_in_a_bar_of_another_length_or_for_another_note():
    assert not fuse.is_breve([note(0, 4)], None, F(4), [EIGHT[:1]])
    assert not fuse.is_breve([note(0, 2), note(2, 2)], None, F(8), [EIGHT])


def test_a_bar_the_user_says_is_eight_quarters_long_needs_no_other_part(monkeypatch):
    assert fuse.is_breve([note(0, 4)], None, F(8), [], said=True) and fuse.is_breve([note(0, 4)], None, F(8), [[note(0, 4)]], said=True)
    assert not fuse.is_breve([note(0, 4)], [note(0, 4)], F(8), [], said=True) and not fuse.is_breve([note(0, 2), note(2, 2)], None, F(8), [], said=True) and not fuse.is_breve([note(0, 4)], None, F(4), [], said=True)
    monkeypatch.setattr(rules, 'SKIP', {'breve-answered'})
    assert not fuse.is_breve([note(0, 4)], None, F(8), [], said=True) and fuse.is_breve([note(0, 4)], None, F(8), [EIGHT], said=True)


def test_breve_off_reads_no_breve(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'breve'})
    assert not fuse.is_breve([note(0, 4)], None, F(8), [EIGHT])


# undot (readings.undot; the switch is fuse_page's)

SP = 10


def dotted(x_dot=None):
    """a page with a note at (100, 100) and (200, 100), a dot right of the first where x_dot is given"""
    img = np.full((200, 400), 255, np.uint8)
    if x_dot:
        img[98:102, x_dot:x_dot + 4] = 0
    evs = [dict(note(0, 3), pos=(100, 100)), dict(note(3, 1, 'D'), pos=(200, 100))]
    return img, evs


def test_a_dot_the_image_does_not_show_is_taken_off_where_the_bar_then_fills_exactly():
    img, evs = dotted()
    evs = [dict(evs[0], dur=F(3)), dict(evs[1], onset=F(3), dur=F(2))]        # 3 + 2 > 4; 2 + 2 = 4
    got = readings.undot(img, evs, U, SP)
    assert [e['dur'] for e in got] == [F(2), F(2)] and [e['onset'] for e in got] == [0, 2]


def test_a_dot_the_image_shows_stays():
    img, evs = dotted(x_dot=110)
    evs = [dict(evs[0], dur=F(3)), dict(evs[1], onset=F(3), dur=F(2))]
    assert readings.undot(img, evs, U, SP) == evs


def test_a_reading_that_does_not_overfill_its_bar_is_left_as_it_is():
    img, evs = dotted()
    assert readings.undot(img, evs, U, SP) == evs


# voice-lines (corrections.name_lines; the switch is fuse.run's)

def systems_of(*names):
    return [dict(page=1, system=k, staves=[dict(bars=[]) for _ in staves]) for k, staves in enumerate(names)]


def rows_of(*names):
    return [[dict(role='voice', voices=list(v)) for v in staves] for staves in names]


def test_a_staff_that_carries_another_voice_than_the_one_at_its_place_before_follows_on_from_that_voice():
    names = ([['S'], ['A'], ['T'], ['B']], [['A'], ['T'], ['B']])      # the soprano rests: the second system has no S
    sy = systems_of(*names)
    corrections.name_lines(sy, rows_of(*names))
    got = [(r['field'], r['before'], r['after']) for r in decisions.collect(sy)]
    # by place, staves of systems with other counts of staves follow on from none; by voice, A, T and B from theirs
    assert got == [('line', [], [1]), ('line', [], [2]), ('line', [], [3])]


def test_systems_with_the_same_voices_at_the_same_places_leave_no_decision():
    names = ([['S'], ['A'], ['T'], ['B']], [['S'], ['A'], ['T'], ['B']])
    sy = systems_of(*names)
    corrections.name_lines(sy, rows_of(*names))
    assert decisions.collect(sy) == []
