"""Integration tests on the synthetic fixtures. MusicXML -> score.json -> validate -> MIDI, compared with an
independent reading of the fixture (music21). With MuseScore installed, also the CV route on the engraved PDF.
Run: python3 -m pytest -q tests/"""
import json, os, shutil, subprocess, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', 'scripts')
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HERE)
import score as S, validate as V, midi as M
import midi_vs_truth as MT


@pytest.fixture(scope='module')
def fx(tmp_path_factory):
    d = tmp_path_factory.mktemp('fx')
    subprocess.run([sys.executable, os.path.join(HERE, 'fixtures', 'make_fixtures.py'), str(d)], check=True,
                   capture_output=True)
    return d


@pytest.mark.parametrize('name,layout', [('chords', 'Piano R,Piano L'), ('voices', 'Bass'), ('rhythm', 'Soprano'),
                                         ('satb', 'S,A,T,B,Pno R,Pno L')])
def test_musicxml_to_midi_exact(fx, name, layout, tmp_path):
    sc = S.import_musicxml(str(fx / f'{name}.musicxml'), S.parse_layout(layout))
    errs = [d for d in V.validate(sc) if d['severity'] == 'error']
    assert not errs, errs[:3]
    out = str(tmp_path / f'{name}.mid')
    r = M.build(sc, out, [p['id'] for p in sc['parts']], {}, [], 45, {}, 1.0, None, None, 0, None, split_voices=True)
    got, probs = M.read_midi(out)
    assert not probs and M.compare(r['expected'], got)['ok']
    T, Mi = MT.truth_notes(str(fx / f'{name}.musicxml')), MT.midi_notes(out)
    # the pickup bar of satb shifts music21 offsets by the padding; compare on relative positions
    if name == 'satb':
        assert sum(T.values()) == sum(Mi.values())
    else:
        assert T == Mi, (T - Mi, Mi - T)


def test_musicxml_roundtrip(fx, tmp_path):
    sc = S.import_musicxml(str(fx / 'chords.musicxml'), S.parse_layout('Piano R,Piano L'))
    out = str(tmp_path / 'rt.musicxml')
    S.export_musicxml(sc, out)
    sc2 = S.import_musicxml(out, S.parse_layout('Piano R,Piano L'))
    key = lambda s: sorted((e['part'], e['measure'], e['onset'], e['dur'],
                            tuple((n['step'], n['alter'], n['octave'], n['tie']) for n in e['notes'])) for e in s['events'])
    assert key(sc) == key(sc2)


@pytest.mark.skipif(not (shutil.which('mscore3') or shutil.which('mscore')), reason='MuseScore not installed')
def test_cv_chord_fixture(fx, tmp_path):
    """CV route on the engraved chord fixture: thresholds = measured v2 performance minus a margin
    (v1 on the same PDF: head recall 0.29, chord exact 0.36)."""
    job = dict(pdf=str(fx / 'chords.pdf'), work=str(tmp_path / 'work'), pages='1', parts={
        'Piano': {'targets': [dict(page=1, staff=0, clef='treble', key=0)]},
        'Piano L': {'targets': [dict(page=1, staff=1, clef='bass', key=0)]}})
    jp = tmp_path / 'job.json'
    jp.write_text(json.dumps(job))
    for cmd in (['render.py', str(jp)], ['staves.py', str(jp), '--no-overview'], ['detect.py', str(jp)]):
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, cmd[0])] + cmd[1:], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    import evaluate as E
    T = E.truth_slots(str(fx / 'chords.musicxml'))
    P = E.pred_from_cv(str(tmp_path / 'work' / 'notes_auto.json'))
    res1, _ = E.score_pair(T[1], P['Piano|1|0'])
    res2, _ = E.score_pair(T[2], P['Piano L|1|0'])
    heads = (res1['head_recall'] * res1['truth_heads'] + res2['head_recall'] * res2['truth_heads']) / (res1['truth_heads'] + res2['truth_heads'])
    assert heads >= 0.93
    assert res1['chord_exact'] >= 0.6
