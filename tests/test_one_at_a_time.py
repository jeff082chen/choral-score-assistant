"""Two notes of one pitch on one track: the end of one silences the other, so the file never has both."""
import random

import mido

import export


def sounding(notes):
    """{(pitch, tick)} for every tick some note of the pitch sounds"""
    return {(p, t) for s, e, p in notes for t in range(s, e + 1)}


def test_a_long_note_goes_on_after_a_short_one_inside_it():
    assert export.one_at_a_time([(0, 7, 60), (2, 3, 60)]) == [(0, 2, 60), (2, 7, 60)]


def test_the_later_of_two_is_not_cut_where_the_first_ends():
    assert export.one_at_a_time([(0, 3, 60), (2, 7, 60)]) == [(0, 2, 60), (2, 7, 60)]


def test_two_that_begin_together_are_one_as_long_as_the_longer():
    assert export.one_at_a_time([(0, 1, 60), (0, 7, 60)]) == [(0, 7, 60)]


def test_a_note_that_begins_where_the_last_ended_is_struck_again():
    assert export.one_at_a_time([(0, 479, 60), (480, 959, 60)]) == [(0, 479, 60), (480, 959, 60)]


def test_another_pitch_is_left_alone():
    assert sorted(export.one_at_a_time([(0, 7, 60), (2, 3, 64)])) == [(0, 7, 60), (2, 3, 64)]


def test_the_same_time_sounds_and_every_start_is_there():
    for seed in range(300):
        r = random.Random(seed)
        notes = [(s, s + r.randint(1, 12), r.choice((60, 62))) for s in (r.randint(0, 30) for _ in range(r.randint(1, 12)))]
        out = export.one_at_a_time(notes)
        assert sounding(out) == sounding(notes), seed
        assert {(s, p) for s, _, p in out} == {(s, p) for s, _, p in notes}, seed
        for p in (60, 62):
            line = [x for x in out if x[2] == p]
            assert all(a[1] <= b[0] for a, b in zip(line, line[1:])), seed


def test_the_file_has_one_at_a_time(tmp_path):
    p = str(tmp_path / 'x.mid')
    export.write_midi(p, [('S', [(0, 8, 60), (2, 1, 60), (8, 1, 60)], 90)], [(0, 96)], 9, [(0, (4, 4))], [(0, 0)])
    tick, got = 0, []
    for m in mido.MidiFile(p).tracks[1]:
        tick += m.time
        if m.type in ('note_on', 'note_off'):
            got.append((tick, m.type))
    assert got == [(0, 'note_on'), (960, 'note_off'), (960, 'note_on'), (3839, 'note_off'), (3840, 'note_on'), (4319, 'note_off')]
