"""dev/midi_notes.py: the times of a snapshot are taken as they are."""
import json, os, subprocess, sys
import mido
import pytest
DEV = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dev'); sys.path.insert(0, DEV)
import midi_notes as M  # noqa: E402
import snapshot  # noqa: E402


def written(path, ns):
    """a MIDI file with the notes (start, end, pitch), as the snapshot keeps it"""
    f = mido.MidiFile(ticks_per_beat=480); tr = mido.MidiTrack(); f.tracks.append(tr); last = 0
    for t, on, p in sorted([(a, 1, p) for a, _, p in ns] + [(b, 0, p) for _, b, p in ns]):
        tr.append(mido.Message('note_on' if on else 'note_off', note=p, velocity=80 if on else 0, time=t - last)); last = t
    f.save(path); return snapshot.midi(path)


def test_the_times_of_a_snapshot_are_not_added_up(tmp_path):
    ns = [(0, 480, 60), (480, 960, 62), (1920, 2400, 64)]
    assert M.notes(written(tmp_path / 'a.mid', ns)) == [(a, b, p, 80) for a, b, p in ns]


def test_times_that_are_steps_are_refused():
    on = lambda p: dict(type='note_on', note=p, velocity=80, channel=0); off = lambda p: dict(type='note_off', note=p, velocity=0, channel=0)
    with pytest.raises(ValueError, match='from the beginning'):
        M.notes(dict(tracks=[[[0, on(60)], [480, off(60)], [0, on(62)], [480, off(62)]]]))
    with pytest.raises(ValueError, match='never end'):
        M.notes(dict(tracks=[[[0, on(60)]]]))


def test_a_note_struck_again_ends_there_and_a_strike_without_force_is_an_end():
    m = lambda kind, v, ch=0: dict(type=kind, note=60, velocity=v, channel=ch)
    assert M.notes(dict(tracks=[[[0, m('note_on', 80)], [100, m('note_on', 70)], [200, m('note_on', 0)]]])) == [(0, 100, 60, 80), (100, 200, 60, 70)]
    assert M.notes(dict(tracks=[[[0, m('note_on', 80)], [100, m('note_on', 70, 1)], [150, m('note_off', 0)], [200, m('note_off', 0, 1)]]])) == [(0, 150, 60, 80), (100, 200, 60, 70)]


def test_what_is_lost_and_gained_and_whether_it_sounds_alike():
    held, twice = [(0, 960, 60, 80)], [(0, 480, 60, 80), (480, 960, 60, 80)]
    assert M.differ(twice, held) == dict(lost=[(480, 60, 1)], gained=[], sounding=True, same=False)
    assert M.differ(held, held + held) == dict(lost=[], gained=[(0, 60, 1)], sounding=True, same=False)
    assert M.differ(held, [(0, 480, 60, 80)]) == dict(lost=[], gained=[], sounding=False, same=False)
    assert M.differ(held, list(held))['same']
    assert M.sounding([(0, 960, 60, 80), (240, 480, 60, 80)]) == {60: [(0, 960)]}


def test_a_stretch_taken_out():
    ns = [(0, 100, 60, 80), (100, 200, 62, 80), (200, 300, 64, 80)]
    assert M.without(ns, 100, 100) == [(0, 100, 60, 80), (100, 200, 64, 80)]
    assert M.without(ns, 150, 50) is None and M.without(ns, 100, 150) is None


def test_two_folders_with_a_voice_called_otherwise(tmp_path):
    for d, names in (('old', 'AB'), ('new', ('A1', 'B'))):
        (tmp_path / d).mkdir()
        for n in names:
            (tmp_path / d / f'out__midi__{n}.mid.json').write_text(json.dumps(written(tmp_path / 'x.mid', [(0, 480, 60)])))
    run = lambda *a: subprocess.run([sys.executable, os.path.join(DEV, 'midi_notes.py'), tmp_path / 'old', tmp_path / 'new', *a], capture_output=True, text=True)
    r = run('--as', 'A=A1'); assert r.returncode == 0 and 'A -> A1: the same' in r.stdout
    r = run(); assert r.returncode == 1 and 'A: only in the old one' in r.stdout and 'A1: only in the new one' in r.stdout
