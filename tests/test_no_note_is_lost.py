"""export.py: every note that goes in is heard, or there is a reason that is named here: tied to the one before, sounding already on the same pitch,
or silent by the user's word (playing_order.resting)."""
import os, random, sys
from fractions import Fraction as F
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import export

BAR4 = lambda n: [dict(L=F(4)) for _ in range(n)]
ev = lambda on, dur, *notes, **k: dict(onset=F(on), dur=F(dur), notes=[(p, t) for p, t in notes], fermata=False, **k)


def unheard(bars, order, events, off=()):
    """the notes of the events, as played, at whose beginning nothing of their pitch sounds in what flatten gives, but for the ones that go on
    from one that is tied to them: those are no beginning"""
    notes, _, _ = export.flatten(bars, order, events, off); given, t = [], F(0)
    for k, i in enumerate(order):
        given += [(t + e['onset'], e['dur'], p, tie) for e in (events[i] if k not in off else ()) for p, tie in e['notes']]; t += bars[i]['L']
    begins = [n for n in given if not any(tie and p == n[2] and on + d == n[0] for on, d, p, tie in given)]
    return [n for n in begins if not any(m[2] == n[2] and m[0] <= n[0] < m[0] + m[1] for m in notes)]


def test_a_tie_that_finds_no_partner_ends_where_it_was_written_also_when_the_pitch_comes_again():
    events = [[ev(0, 2, (61, True)), ev(2, 2, (63, False))], [ev(0, 2, (65, False)), ev(2, 2, (61, False))]]
    assert export.flatten(BAR4(2), [0, 1], events)[0] == [(0, 2, 61), (2, 2, 63), (4, 2, 65), (6, 2, 61)]


def test_a_tied_note_longer_than_the_time_to_the_next_of_its_pitch_ends_there():
    events = [[ev(0, 4, (65, True)), ev(3, 1, (65, False))]]
    assert export.flatten(BAR4(1), [0], events)[0] == [(0, 3, 65), (3, 1, 65)]


def test_what_sounds_already_is_not_written_a_second_time():
    events = [[ev(0, 2, (65, True)), ev(0, 2, (65, False)), ev(2, 2, (60, False))]]
    assert export.flatten(BAR4(1), [0], events)[0] == [(0, 2, 65), (2, 2, 60)]
    events = [[ev(0, 2, (65, True)), ev(0, 3, (65, True)), ev(3, 1, (60, False))], [ev(1, 1, (65, False))]]        # two of them and neither is heard: the longer
    assert export.flatten(BAR4(2), [0, 1], events)[0] == [(0, 3, 65), (3, 1, 60), (5, 1, 65)]


def test_a_tie_that_finds_its_partner_is_one_note():
    events = [[ev(0, 4, (65, True))], [ev(0, 4, (65, True))], [ev(0, 1, (65, False)), ev(2, 1, (65, False))]]
    assert export.flatten(BAR4(3), [0, 1, 2], events)[0] == [(0, 9, 65), (10, 1, 65)]


@pytest.mark.parametrize('seed', range(60))
def test_no_note_is_lost_whatever_the_ties_say(seed):
    r = random.Random(seed); bars = BAR4(5); order = [0, 1, 2, 1, 2, 3, 4]; off = {3} if seed % 3 == 0 else set()
    events = [[ev(F(r.randrange(8), 2), F(r.randint(1, 8), 2), *[(p, r.random() < .5) for p in r.sample((60, 62, 64), r.randint(1, 2))]) for _ in range(r.randint(0, 6))] for _ in bars]
    assert unheard(bars, order, events, off) == []
    assert all(d > 0 for _, d, _ in export.flatten(bars, order, events, off)[0])
    notes, _, _ = export.sung(bars, order, events, off); assert notes == export.flatten(bars, order, events, off)[0]


# --- in the single lines (rules: tied-note-empty-line)

def lines(events, n=2, **k):
    """{line: notes} of all.mid for a voice S"""
    per = dict(S=[[dict(dict(added=[], unsure=[]), **dict(e, sure=True)) for e in b] for b in events]); bars = BAR4(n)
    for i, x in (k.pop('swaps', None) or {}).items():
        bars[i]['swaps'] = x
    order = list(range(n)); return dict(export.tracks_of({'S': export.sung(bars, order, per['S'])[0]}, per, bars, order, {})[2])


TWO = [ev(0, 1, (72, False), (65, False)), ev(1, 1, (71, False), (64, False))]           # a bar in which the voice divides


def test_a_late_note_goes_to_every_line_that_is_empty_and_two_of_them_by_their_height():
    assert lines([[*TWO, ev(2, 2, (69, True))], [*TWO, ev(2, 1, (69, False))]])['S-upper'][2] == (2, 2, 69) == lines([[*TWO, ev(2, 2, (69, True))], [*TWO, ev(2, 1, (69, False))]])['S-lower'][2]
    got = lines([[*TWO, ev(2, 2, (69, True)), ev(2, 2, (62, True))], [*TWO, ev(2, 1, (69, False)), ev(3, 1, (62, False))]])
    assert got['S-upper'][2] == (2, 2, 69) and got['S-lower'][2] == (2, 2, 62)


def test_the_lines_the_user_says_cross_take_two_late_notes_the_other_way_round():
    events = [[*TWO, ev(2, 2, (69, True)), ev(2, 2, (62, True))], [*TWO, ev(2, 1, (69, False)), ev(3, 1, (62, False))]]
    got = lines(events, swaps={0: [('voice:S', '2')]}); assert got['S-upper'][2] == (2, 2, 62) and got['S-lower'][2] == (2, 2, 69)


@pytest.mark.parametrize('own', [ev(3, 1, (67, False)), ev(1, 3, (67, False)), ev(2, 1, (67, False))])
def test_it_pushes_nothing_out_and_is_not_cut(own):
    """a note of the line that begins while the late one would last, that still sounds, that begins with it"""
    events = [[ev(2, 2, (60, True)), own], [ev(2, 1, (60, False))]]; assert lines(events) == {'S': [(own['onset'], own['dur'], 67), (6, 1, 60)]}


def test_it_does_not_make_a_voice_divide(monkeypatch):
    events = [[ev(b, 1, (72, False)) for b in range(4)] + [ev(b, 1, (60 + b, True)) for b in range(3)], [ev(b + 1, 1, (60 + b, False)) for b in range(3)]]
    assert lines(events) == {'S': [(b, 1, 72) for b in range(4)] + [(5 + b, 1, 60 + b) for b in range(3)]}
    monkeypatch.setattr(export.rules, 'SKIP', {'tied-note-empty-line'}); assert len(lines(events)) > 1


def test_a_voice_of_one_line_takes_it_where_it_is_silent():
    assert lines([[ev(0, 2, (60, True))], [ev(1, 1, (60, False))]]) == {'S': [(0, 2, 60), (5, 1, 60)]}


@pytest.mark.parametrize('seed', range(80))
def test_what_the_lines_had_without_the_late_notes_is_all_there(seed, monkeypatch):
    r = random.Random(seed); bars = BAR4(4); order = [0, 1, 0, 1, 2, 3]
    events = [[ev(F(r.randrange(8), 2), F(r.randint(1, 4), 2), *[(p, r.random() < .4) for p in r.sample((60, 62, 64, 67), r.randint(1, 3))], sure=True) for _ in range(r.randint(0, 6))] for _ in bars]
    whole = lambda late: export.flatten(bars, order, events, late=late)[0]; real = export.flatten
    got = export.voice_lines(whole(True), bars, order, events)
    monkeypatch.setattr(export, 'flatten', lambda *a, **k: real(*a, **dict(k, late=False))); before = export.voice_lines(whole(False), bars, order, events)
    assert len(got) == len(before) and all(set(b) <= set(g) for b, g in zip(before, got)) and not any(export.overlaps(g) for g in got)
    monkeypatch.undo(); late = set(whole(True)) - set(whole(False)); assert all(set(g) - set(b) <= late for b, g in zip(before, got))


def test_a_note_given_from_a_chord_does_not_keep_a_late_one_of_its_own_out():
    """69 is not the voice's outer note but was given to it (added): where it stands in the way of a late own note, it goes"""
    events = [[ev(0, 2, (60, True), sure=True), ev(0, 1, (69, False), added=[69], unsure=[])], [ev(1, 1, (60, False))]]
    assert lines(events)['S'][0] == (0, 2, 60) and (0, 1, 69) not in lines(events)['S']
    unsure = [[ev(0, 2, (69, True), added=[69], unsure=[69])], [ev(1, 1, (69, False), added=[], unsure=[])]]
    assert lines(unsure) == {'S': [(5, 1, 69)]} and export.sung(BAR4(2), [0, 1], unsure)[0] == [(0, 2, 69), (5, 1, 69)]


def test_it_is_heard_by_the_order_the_bars_are_played_in_and_not_where_the_voice_rests():
    events = [[ev(0, 2, (60, True))], [ev(1, 1, (60, False))]]; bars = BAR4(2); per = dict(S=events)
    def leaf(off): return export.tracks_of({'S': export.sung(bars, [0, 1, 0, 1], events, off)[0]}, per, bars, [0, 1, 0, 1], {}, off=dict(S=off))[2]
    assert leaf(()) == [('S', [(0, 2, 60), (5, 1, 60), (8, 2, 60), (13, 1, 60)])] and leaf((2, 3)) == [('S', [(0, 2, 60), (5, 1, 60)])]
