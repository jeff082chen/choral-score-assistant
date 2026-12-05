"""2.3: piano and other accompaniment instruments as deliverables - instrument metadata, transposing instruments
(stored as written, played as sounding), ottava lines (stored sounding, printed shifted), unpitched percussion on the
drum channel, minus-one mixes, and risk bars that fit an accompaniment texture."""
import json, os, sys
from collections import Counter
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_p0 import ev, score, reviewed, save, build, SCRIPTS, EVID   # noqa: E402
import music, qa, score as S, midi as M, validate as V   # noqa: E402


@pytest.mark.parametrize('name,role,tr,perc', [
    ('Piano', 'accompaniment', (0, 0), False), ('Pno.', 'accompaniment', (0, 0), False),
    ('Bass', 'voice', (0, 0), False), ('B', 'voice', (0, 0), False), ('Double Bass', 'accompaniment', (-12, -7), False),
    ('Clarinet in Bb', 'accompaniment', (-2, -1), False), ('Clarinet in A', 'accompaniment', (-3, -2), False),
    ('Horn in F', 'accompaniment', (-7, -4), False), ('Organ', 'accompaniment', (0, 0), False),
    ('Tenor', 'voice', (0, 0), False), ('Tenor Sax', 'accompaniment', (-14, -8), False),
    ('Djembe', 'accompaniment', (0, 0), True), ('管風琴', 'accompaniment', (0, 0), False), ('女高音', 'voice', (0, 0), False),
    ('Guitar', 'accompaniment', (-12, -7), False), ('Score', 'unknown', (0, 0), False)])
def test_instrument_table(name, role, tr, perc):
    g = music.instrument_guess(name)
    assert (g['role'], g['transpose'], g['percussion']) == (role, tr, perc)


def test_transpose_pitch_spells_by_interval():
    assert music.transpose_pitch('D', 0, 5, -1, -2) == ('C', 0, 5)          # B-flat clarinet
    assert music.transpose_pitch('F', 1, 4, -1, -2) == ('E', 0, 4)
    assert music.transpose_pitch('C', 0, 5, -4, -7) == ('F', 0, 4)          # horn in F
    assert music.transpose_pitch('E', -1, 4, -1, -2) == ('D', -1, 4)


def _write_fixture(path, with_transpose=True):
    from music21 import stream, note, spanner, instrument, clef, meter
    s = stream.Score()
    p = stream.Part(); p.partName = 'Clarinet in Bb'; p.insert(0, instrument.Clarinet())
    m = stream.Measure(number=1); m.append(meter.TimeSignature('4/4'))
    n1, n2 = note.Note('C5', quarterLength=2), note.Note('D5', quarterLength=2)
    m.append([n1, n2]); p.append(m)
    m2 = stream.Measure(number=2); n3 = note.Note('E5', quarterLength=4); m2.append(n3); p.append(m2)
    p.insert(0, spanner.Ottava([n2, n3], type='8va'))
    s.insert(0, p)
    q = stream.Part(); q.partName = 'Tambourine'; q.insert(0, instrument.Tambourine())
    mm = stream.Measure(number=1); mm.append(clef.PercussionClef())
    mm.append(note.Unpitched(displayName='C5', quarterLength=4)); q.append(mm)
    mm2 = stream.Measure(number=2); mm2.append(note.Rest(quarterLength=4)); q.append(mm2)
    s.insert(0, q)
    s.write('musicxml', fp=path)
    if not with_transpose:
        import re
        txt = open(path).read()
        open(path, 'w').write(re.sub(r'<transpose>.*?</transpose>', '', txt, flags=re.S))


def test_import_instrument_ottava_percussion(tmp_path):
    f = str(tmp_path / 'acc.musicxml')
    _write_fixture(f)
    sc = S.import_musicxml(f)
    cl, tb = sc['parts']
    assert cl['role'] == 'accompaniment' and cl['transpose'] == dict(chromatic=-2, diatonic=-1, source='musicxml')
    assert tb.get('percussion') and tb['role'] == 'accompaniment'
    evs = [e for e in sc['events'] if e['part'] == cl['id']]
    assert [(e.get('ottava'), e['notes'][0]['octave']) for e in evs] == [(None, 5), (1, 6), (1, 6)]   # sounding
    perc = [n for e in sc['events'] if e['part'] == tb['id'] for n in e['notes']]
    assert perc and all(n['unpitched'] and n['perc_key'] == 54 for n in perc)


def test_transposition_never_from_a_name(tmp_path):
    f = str(tmp_path / 'acc.musicxml')
    _write_fixture(f, with_transpose=False)
    sc = S.import_musicxml(f)
    assert 'transpose' not in sc['parts'][0]
    d = V.validate(sc)
    assert any(x['code'] == 'E_TRANSPOSE_UNSET' and x['blocks'] == ['midi'] for x in d)
    errs, _ = S.apply_ops(sc, {'ops': [dict(op='set_transpose', part=sc['parts'][0]['id'], chromatic=-2, diatonic=-1)]})
    assert not errs and not any(x['code'] == 'E_TRANSPOSE_UNSET' for x in V.validate(sc))


def acc_score():
    parts = [dict(id='P1', name='Soprano', staves=1, group=None),
             dict(id='P2', name='Clarinet in Bb', staves=1, group=None, role='accompaniment',
                  transpose=dict(chromatic=-2, diatonic=-1, source='user')),
             dict(id='P3', name='Tambourine', staves=1, group=None, role='accompaniment', percussion=True)]
    evs = [ev('P1', m, '1', 0, 4, ['C5']) for m in range(2)] + [ev('P2', m, '1', 0, 4, ['D5']) for m in range(2)] + \
          [ev('P3', m, '1', 0, 4, ['C5']) for m in range(2)]
    for e in evs:
        if e['part'] == 'P3':
            for n in e['notes']:
                n['unpitched'] = True; n['perc_key'] = 54
    sc = reviewed(score(evs, n=2, parts=parts))
    # 3.0: transposition and drum keys are playback semantics confirmed from the print (E_REVIEW_PLAYBACK)
    errs, _ = S.apply_ops(sc, {'ops': [dict(op='confirm_playback', part='P2', evidence=EVID),
                                       dict(op='confirm_playback', part='P3', evidence=EVID)]})
    assert not errs, errs
    return sc


def test_unconfirmed_transposition_blocks_midi_and_a_later_change_voids_it():
    sc = acc_score()
    assert qa.release_gate(sc, 'midi')['ok']
    errs, _ = S.apply_ops(sc, {'ops': [dict(op='set_transpose', part='P2', chromatic=-3, diatonic=-2)]})
    assert not errs
    g = qa.release_gate(sc, 'midi')
    assert [b['part'] for b in g['blockers'] if b['code'] == 'E_REVIEW_PLAYBACK'] == ['P2']
    assert not any(b['code'] == 'E_REVIEW_PLAYBACK' for b in qa.release_gate(sc, 'names')['blockers'])


def test_midi_plays_sounding_pitch_and_drums(tmp_path):
    scp = save(acc_score(), tmp_path)
    out = str(tmp_path / 'acc.mid')
    r = build(scp, out, '--count-in', '2')
    assert r.returncode == 0, r.stdout + r.stderr
    got, probs = M.read_midi(out)
    assert not probs
    keys = Counter((c, p) for c, p, a, b in got)
    assert keys[(9, 54)] == 2                          # tambourine on the drum channel
    assert keys[(9, 77)] == 1 and keys[(9, 76)] == 1   # count-in is compared too
    assert 72 in [p for c, p, a, b in got if c != 9]   # soprano C5
    assert sum(1 for c, p, a, b in got if c != 9 and p == 72) == 4   # + clarinet written D5 = sounding C5


def test_set_ottava_moves_pitches_and_marks_events():
    sc = score([ev('P1', m, '1', 0, 4, ['C5']) for m in range(3)], n=3)
    errs, _ = S.apply_ops(sc, {'ops': [dict(op='set_ottava', part='P1', measure=1, to_measure=2, shift=1)]})
    assert not errs
    assert [(e['notes'][0]['octave'], e.get('ottava')) for e in sc['events']] == [(5, None), (6, 1), (6, 1)]
    errs, _ = S.apply_ops(sc, {'ops': [dict(op='set_ottava', part='P1', measure=2, shift=0)]})
    assert [(e['notes'][0]['octave'], e.get('ottava')) for e in sc['events']] == [(5, None), (6, 1), (5, None)]
    assert any(d['code'] == 'R_OTTAVA' for d in V.validate(sc))


def test_each_minus_mutes_one_sung_part(tmp_path):
    scp = save(acc_score(), tmp_path)
    r = build(scp, str(tmp_path / 'all.mid'), '--each-minus', str(tmp_path / 'minus'))
    assert r.returncode == 0, r.stdout + r.stderr
    files = sorted(os.listdir(tmp_path / 'minus'))
    assert files == ['Soprano minus.mid']               # accompaniment parts get no minus-one file
    info = M.midi_info(str(tmp_path / 'minus' / 'Soprano minus.mid'))
    assert 0 in info['volume'].values()


def test_accompaniment_chords_are_risk_bars_too(tmp_path):
    # 3.0 (changed on purpose): 2.3 exempted ordinary accompaniment triads from the risk bars. A three-note piano
    # chord holds the same reading hazards (seconds, stacked accidentals) as a divisi chord and the exemption had
    # no error data behind it; the risk definition is now one rule for every part (references/sampling.md).
    import sampling
    parts = [dict(id='P1', name='Soprano', staves=1, group=None), dict(id='P2', name='Piano', staves=1, group=None)]
    evs = [ev('P1', 0, '1', 0, 4, ['C4', 'E4', 'G4']), ev('P1', 1, '1', 0, 4, ['C4']),
           ev('P2', 0, '1', 0, 4, ['C4', 'E4', 'G4']), ev('P2', 1, '1', 0, 4, ['C3', 'E3', 'G3', 'C4', 'E4'])]
    sc = score(evs, n=2, parts=parts)
    r = sampling.risk_units(sc, ['P1', 'P2'], None)
    assert ('P1', 0) in r and ('P2', 0) in r and ('P2', 1) in r and ('P1', 1) not in r


def test_default_programs_for_accompaniment():
    assert M.default_program(dict(name='Organ')) == 19
    assert M.default_program(dict(name='Harp')) == 46
    assert M.default_program(dict(name='Soprano')) == 0              # 3.0.1: sung parts default to piano (was 52)
    assert M.default_program(dict(name='Piano')) == 0


def test_transposing_labels_written_by_default_sounding_on_request():
    import overlay as O
    part = dict(id='P2', name='Clarinet in Bb', transpose=dict(chromatic=-2, diatonic=-1))
    assert O.sounding_shift(dict(naming=dict(system='letter')), part) is None
    assert O.sounding_shift(dict(naming=dict(system='letter', transposing='sounding')), part) == (-2, -1)
    with pytest.raises(SystemExit):
        O.sounding_shift(dict(naming=dict(transposing='sounding')), dict(id='P9', name='Horn in F'))
