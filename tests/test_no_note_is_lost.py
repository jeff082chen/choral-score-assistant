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


def test_another_pitch_that_begins_meanwhile_does_not_end_it():
    events = [[ev(0, 3, (65, True)), ev(1, 1, (60, False))], [ev(0, 1, (65, False)), ev(2, 1, (65, False))]]
    assert export.flatten(BAR4(2), [0, 1], events)[0] == [(0, 3, 65), (1, 1, 60), (4, 1, 65), (6, 1, 65)]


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
