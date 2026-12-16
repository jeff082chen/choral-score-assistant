"""Stage 1 (b): export keeps no state between two scores exported in one process (the key and time signatures of
one score were kept in module lists and written into the next score's files too)."""
import json, os, sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))


def _job(root, key, metre, L):
    """a piece of one system, one voice, two bars of one note each, key and time signature as given"""
    work = root / 'work'; work.mkdir(parents=True)
    bar = lambda: dict(events=[dict(onset='0', dur=str(L), rest=False, pitches=[['C', 0, 4]], ties=[False])])
    fused = dict(pages=[1], systems=[dict(page=1, system=0, ncol=2, lengths=[str(L)] * 2, repeats=[[0, 0]] * 2,
                                          metre_a=[list(metre)] * 2, conflicts=[],
                                          staves=[dict(staff=0, key=key, bars=[bar(), bar()])])])
    voices = dict(voices=['S'], systems=[dict(page=1, system=0, evidence={}, staves=[dict(role='voice', voices=['S'], name='S')])])
    json.dump(fused, open(work / 'fused.json', 'w')); json.dump(voices, open(work / 'voices.json', 'w'))
    json.dump(dict(pdf='x.pdf', work='work'), open(root / 'job.json', 'w'))
    return str(root / 'job.json')


def _signatures(path):
    import mido
    meta = mido.MidiFile(path).tracks[0]
    return ([m.key for m in meta if m.type == 'key_signature'],
            [(m.numerator, m.denominator) for m in meta if m.type == 'time_signature'])


def test_two_scores_exported_in_one_process_keep_their_own_signatures(tmp_path, monkeypatch):
    import export
    first = _job(tmp_path / 'one', 2, (3, 4), 3)          # D major, 3/4
    second = _job(tmp_path / 'two', -3, (6, 8), 3)        # E flat major, 6/8: as long a bar
    for job in (first, second):
        monkeypatch.setattr('sys.argv', ['export.py', job, '--no-audio', '--tempo', '96'])
        try:
            export.main()
        except SystemExit as e:
            assert not e.code, e.code
    assert _signatures(str(tmp_path / 'one' / 'out' / 'midi' / 'all.mid')) == (['D'], [(3, 4)])
    assert _signatures(str(tmp_path / 'two' / 'out' / 'midi' / 'all.mid')) == (['Eb'], [(6, 8)])
    assert _signatures(str(tmp_path / 'two' / 'out' / 'midi' / 'S.mid')) == (['Eb'], [(6, 8)])
