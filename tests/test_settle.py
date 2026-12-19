"""settle(): chord-tie and tied-pitch run again after the other corrections until neither changes anything."""
import os, sys
from fractions import Fraction as F
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import corrections  # noqa: E402


def chord(pitches, ties, on=0, dur=2):
    return dict(onset=F(on), dur=F(dur), rest=False, pitches=[list(p) for p in pitches], ties=list(ties), voice='1')


def system(*bars):
    return dict(page=1, system=0, conflicts=[], staves=[dict(staff=0, bars=[dict(events=list(b), L=F(2)) for b in bars])])


def test_an_accidental_carried_on_makes_the_chords_the_same_and_the_chord_is_then_tied_whole():
    # 032 p9: the chord D#3 A3 C#4 is tied on A3 and C#4; the next bar was read C4 by the key alone. tied-pitch makes it
    # C#4, and only then is it the same chord, which chord-tie ties whole
    s = system([chord([('D', 1, 3), ('A', 0, 3), ('C', 1, 4)], [False, True, True])],
               [chord([('D', 1, 3), ('A', 0, 3), ('C', 0, 4)], [False, False, False])])
    n = corrections.settle([s])
    first, second = (b['events'][0] for b in s['staves'][0]['bars'])
    assert [tuple(p) for p in second['pitches']] == [('D', 1, 3), ('A', 0, 3), ('C', 1, 4)]
    assert first['ties'] == [True, True, True]
    assert n['chord tie completed'] == 1 and n['accidental kept over a tie'] == 1
    assert s['conflicts'] == []


def test_a_system_still_changing_in_the_last_round_is_noted_as_a_conflict(monkeypatch):
    def flip(s, n):                                # a rule that never settles: it turns a tie over every time
        e = s['staves'][0]['bars'][0]['events'][0]
        if e['pitches'][0][0] != 'C':
            return
        s['staves'][0]['bars'][0]['events'][0] = dict(e, ties=[not e['ties'][0]]); n['flipped'] += 1
    monkeypatch.setattr(corrections, 'chord_tie', flip)
    s = system([chord([('C', 0, 4)], [False])])
    quiet = system([chord([('E', 0, 4)], [False])])
    corrections.settle([s, quiet])
    assert len(s['conflicts']) == 1 and 'round 3' in s['conflicts'][0]
    assert quiet['conflicts'] == []
