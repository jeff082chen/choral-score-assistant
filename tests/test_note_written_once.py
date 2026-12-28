"""A note written by hand at a moment where the engines read several notes of their own is written once, on one of them (note_edits.shared_out)."""
import os, sys
from fractions import Fraction as F
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline')]
import export, note_edits  # noqa: E402

C, D, E, G = ('C', 0, 5), ('D', 0, 5), ('E', 0, 5), ('G', 0, 5)


def ev(ps, dur='1', ties=None, on='0', **kw): return dict(onset=on, dur=dur, rest=False, pitches=[list(p) for p in ps], ties=ties or [False] * len(ps), fermata=False, **kw)
def edit(op, *ps, **kw): return dict(op=op, onset='0', pitches=[list(p) for p in ps], **kw)
def got(events, x): return [([tuple(p) for p in e['pitches']], e['dur'], e['ties']) for e in export.by_hand(events, [x])]


@pytest.mark.parametrize('x,want', [
    (edit('set', C), [([C], '1', [True])]),                                   # it was read there: that note stays as it is, with its tie and length
    (edit('set', D), [([D], '2', [False])]),                                  # one for two: the longer one, and whose tie it had is not known
    (edit('set', D, C), [([D], '2', [False]), ([C], '1', [True])]),           # the one that is new comes in place of the one that goes, with its tie
    (edit('set', C, E), [([E], '2', [False]), ([C], '1', [True])]),
    (edit('set', D, G), [([D, G], '2', [False, False])]),
    (edit('add', G), [([E, G], '2', [False, False]), ([C], '1', [True])]),
    (edit('add', C), [([E], '2', [False]), ([C], '1', [True])]),              # it is there already
    (edit('drop'), [])])
def test_in_a_staff(x, want):
    assert got([ev([E], '2'), ev([C], '1', [True])], x) == want


def test_the_tie_of_the_one_note_that_goes():
    assert got([ev([E], '2', [True]), ev([C])], edit('set', D, C)) == [([D], '2', [True]), ([C], '1', [False])]


def test_what_stands_with_the_note_that_goes_is_not_lost():
    a, = export.by_hand([ev([E], '1', grace=[['F', 0, 5]]) | dict(fermata=True), ev([C], '2')], [edit('set', C)]); assert a['grace'] == [['F', 0, 5]] and a['fermata'] and a['dur'] == '2'
    a, b = export.by_hand([ev([E], '2', grace=[['F', 0, 5]]), ev([C])], [edit('add', G)]); assert a['grace'] and not b.get('grace')


def test_other_moments_and_rests_stay():
    rest = dict(onset='0', dur='1', rest=True, pitches=[], ties=[], fermata=False); later = ev([E], on='1')
    out = export.by_hand([rest, ev([E]), ev([C]), later], [edit('set', G)]); assert [e['rest'] for e in out] == [True, False, False] and out[1]['pitches'] == [G] and out[2]['pitches'] == [list(E)]


def test_the_notes_marked_as_come_by_hand():
    a, b = export.by_hand([ev([E], '2'), ev([C])], [edit('add', G)]); assert a['hand'] == [G] and b['hand'] == []
    a, b = export.by_hand([ev([E], '2'), ev([C])], [edit('set', G, C)]); assert a['hand'] == [G] and b['hand'] == []
    a, = export.by_hand([ev([E], '2'), ev([C])], [edit('set', G)]); assert a['hand'] == []


def of_voice(p, dur, tie=False, **kw):
    m = note_edits.midi(p); return dict(onset=F(0), written=F(0), dur=F(dur), notes=[(m, tie)], spell={m: p}, unsure=set(), added=set(), hand=set(), grace=False, staff=0, **kw)


@pytest.mark.parametrize('x,want', [(edit('set', C), [(C, 1, True)]), (edit('set', D), [(D, 2, False)]), (edit('set', D, C), [(D, 2, False), (C, 1, True)]), (edit('add', C), [(E, 2, False), (C, 1, True)])])
def test_in_what_one_voice_of_a_shared_staff_has(x, want):
    out = note_edits.change([of_voice(E, 2), of_voice(C, 1, True)], x)
    assert [(p, t, e['dur']) for e in out for p, t in e['notes']] == [(note_edits.midi(p), t, d) for p, d, t in want]


def test_a_note_held_on_is_struck_once():
    """two lines of one voice tied over the bar line; the user leaves the lower one: it is held through, and nothing is struck again"""
    bars = [dict(L=F(4), page=1, system=0)] * 2; n = lambda p, tie: dict(of_voice(p, 4, tie), fermata=False)
    out = note_edits.change([n(E, False), n(C, False)], edit('set', C)); assert export.flatten(bars, [0, 1], [[n(E, False), n(C, True)], out])[0] == [(F(0), F(4), 76), (F(0), F(8), 72)]


@pytest.mark.parametrize('x,want', [
    (edit('set', D), [([D], '2', [False])]),
    (edit('set', D, C), [([D], '1', [True]), ([C], '2', [False])]),           # in place of the one that goes, though the other is longer
    (edit('add', C, G), [([E], '1', [True]), ([C, G], '2', [False, False])])])
def test_which_of_them_where_the_first_is_the_shorter(x, want):
    assert got([ev([E], '1', [True]), ev([C], '2')], x) == want


def test_a_pitch_read_twice_is_left_once():
    assert got([ev([C], '1'), ev([C], '2')], edit('set', C)) == [([C], '2', [False])]


def test_a_note_keeps_its_own_grace_note():
    a, = export.by_hand([ev([E], grace=[['F', 0, 5]]), ev([C], '2', grace=[['D', 0, 5]])], [edit('set', C)]); assert a['grace'] == [['D', 0, 5]]


def test_ties_and_marks_in_what_one_voice_has():
    c = lambda x, *es: [([p for p, _ in e['notes']], [t for _, t in e['notes']], e['hand'], e['dur']) for e in note_edits.change(list(es), x)]; m = note_edits.midi
    assert c(edit('set', D), of_voice(E, 1, True)) == [([m(D)], [True], set(), 1)]                                          # one for one: its tie
    assert c(edit('set', D, C), of_voice(E, 1, True), of_voice(C, 2)) == [([m(D)], [True], {m(D)}, 1), ([m(C)], [False], set(), 2)]
    assert c(edit('set', C, D), of_voice(E, 1), of_voice(C, 2, True)) == [([m(D)], [False], {m(D)}, 1), ([m(C)], [True], set(), 2)]
    assert c(edit('add', C, G), of_voice(E, 1), of_voice(C, 2)) == [([m(E)], [False], set(), 1), ([m(G), m(C)], [False, False], {m(G)}, 2)]


def test_the_same_note_read_twice_is_told_as_two():
    one = ([['C', 0, 5]], F(1)); more = ([['E', 0, 5]], F(1)); f = note_edits.several_told
    assert f([one, one], [one, one, more]) == ['the program had 2 separate notes there, C5 (1 quarter note) and C5 (1 quarter note): C5 (1 quarter note) and C5 (1 quarter note) stay as read; E5 (1 quarter note) written there']
    assert f([one, one], [one])[0].endswith(': C5 (1 quarter note) stays as read') and f([one], [more]) == []
