"""Under the tests the engines' readings are held so that any change to them fails (pipeline/frozen.py)."""
import os

os.environ['CSA_GUARD_READINGS'] = '1'

import argparse, json, sys
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))


def marks_of(midi, files, bars, order):
    """what heard.of_files makes of the notes that stand in the MIDI files themselves. files: the names"""
    import heard, mido
    from export import tick
    rows = {}
    for name in files:
        m = mido.MidiFile(os.path.join(midi, name + '.mid')); assert m.ticks_per_beat == 480 and len(m.tracks) == 2; at, on, rows[name] = 0, {}, []
        for x in m.tracks[1]:
            at += x.time
            if x.type in ('note_on', 'note_off'):
                p = -x.note if x.channel == 9 else x.note
                if x.type == 'note_on' and x.velocity:
                    on[p] = at
                else:
                    rows[name].append((on.pop(p), at, p))
        assert not on
    return heard.of_files(rows, bars, order, tick, sorted)


def names_of(files):
    """the names of the MIDI files that export.files_to_come tells of"""
    tracks = [x for v, lines in files['lines'].items() for x in (v, *lines)]; perc, beside = files['percussion'], files['beside']
    return ['all', *(x + end for x in tracks for end in ('', '_guide', *['_with_percussion'] * bool(perc))), *perc, *beside, *files['groups'],
            *['all_with_percussion'] * bool(perc), *['all_with_accompaniment'] * bool(beside)]


@pytest.fixture(autouse=True)
def the_files_are_those_foretold(monkeypatch, request):
    """whenever a test makes the files of a piece, they are the ones export.files_to_come tells of"""
    import export
    main = export.main

    def made():
        code = None
        try:
            main()
        except SystemExit as e:
            code = e
        ap = argparse.ArgumentParser(); ap.add_argument('job'); ap.add_argument('--out'); ap.add_argument('--unpitched'); a, more = ap.parse_known_args(sys.argv[1:])
        if (code is None or code.code in (0, export.NO_AUDIO)) and '--no-divisi' not in more:
            import bars, playing_order, questions
            from common import load_job, wpath
            work = wpath(load_job(a.job)); answers = questions.answers_in_force(a.job, work); fused = playing_order.with_rests(bars.fusion(work), answers)
            told = export.files_to_come(work, fused, json.load(open(os.path.join(work, 'voices.json'))), answers, a.unpitched)
            there = {f[:-4] for f in os.listdir(os.path.join(a.out or os.path.join(os.path.dirname(os.path.abspath(a.job)), 'out'), 'midi'))}
            assert there == set(names_of(told))
            assert set(told['heard']['files']) == {*told['lines'], *told['beside'], *told['percussion']}
            said = playing_order.said_order(answers.get('order'), fused['systems'])[0]; b = export.build(fused, json.load(open(os.path.join(work, 'voices.json'))), None, said)[0]
            assert marks_of(os.path.join(a.out or os.path.join(os.path.dirname(os.path.abspath(a.job)), 'out'), 'midi'), told['heard']['files'], b, playing_order.bar_order(b, said)) == (told['heard']['files'], told['heard']['held'])
            assert (told['heard']['bars'], told['heard']['played']) == (len(b), len(playing_order.bar_order(b, said)))
        if code:
            raise code
    monkeypatch.setattr(export, 'main', made)


@pytest.fixture(autouse=True)
def pieces_without_notes(monkeypatch):
    """many tests of the run and of what is kept have systems without what the files are made from (no "lengths", an empty percussion.json):
    no file comes of them. A piece as fuse.py writes it goes through export.files_to_come itself"""
    import export
    made = export.files_to_come

    def files(work, fused, voices, answers, unpitched=None):
        p = os.path.join(work, 'percussion.json')
        whole = all('lengths' in s and 'repeats' in s for s in fused['systems']) and (not os.path.exists(p) or 'instruments' in json.load(open(p)))
        return made(work, fused, voices, answers, unpitched) if whole else dict(lines={v: [] for v in voices['voices']}, percussion=[], beside=[], groups=[])
    monkeypatch.setattr(export, 'files_to_come', files)
