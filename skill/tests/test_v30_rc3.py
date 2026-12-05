"""3.0.0-rc3 regressions found in the real piano run (Birthday Madrigals mvt 1, P6).
Fail-first against 3.0.0-rc2: run with CSA_SCRIPTS pointing at the rc2 scripts folder."""
import copy, json, os, shutil, sys
import pytest
from types import SimpleNamespace
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts'))
sys.path.insert(0, os.path.join(sys.path[0], 'checks'))
import pagechecks as PC


def _sc(events, n_measures=3):
    return dict(measures=[dict(number=str(i + 1), length='4') for i in range(n_measures)], events=events, attrs=[])


def _ev(part, m, staff, voice, onset, dur, notes, **kw):
    eid = f'{part}.m{m}.s{staff}.v{voice}.o{onset}'
    ns = []
    for i, (step, alter, octave, tie, bbox) in enumerate(notes):
        n = dict(id=f'{eid}.n{i}', step=step, alter=alter, octave=octave)
        if tie:
            n['tie'] = tie
        if bbox:
            n['src'] = dict(bbox=list(bbox), **({'auto': True} if kw.get('auto') else {}))
        ns.append(n)
    return dict(id=eid, part=part, measure=m, staff=staff, voice=voice, onset=str(onset), dur=str(dur),
                rest=False, notes=ns, **{k: v for k, v in kw.items() if k != 'auto'})


class _Ctx(SimpleNamespace):
    """just enough of headlib.Ctx for pairing logic: one page, one system, no image needed (arc is stubbed)"""
    def page_of(self, e):
        return 1

    def staff_of(self, e):
        return self.st

    def page(self, pg, sp=None):
        return self.img

    def local_lines(self, pg, st, x):
        return [100, 110, 120, 130, 140]


def _tiecheck(events, arc=1.0, monkeypatch=None):
    ctx = _Ctx(sc=_sc(events), st=dict(system=1, measures=[(0, 0, 900)]), img={'b': None})
    monkeypatch.setattr(PC, '_arc', lambda *a, **k: arc)
    rep = PC.run_tiecheck(ctx, {})
    return {i['note']: i for i in rep['items']}


# ----------------------------------------------------------------------------- tiecheck coverage (P0-08)
def test_tie_into_another_voice_at_the_barline_is_measured(monkeypatch):
    """P6 m69: B3 (voice 2, last event of that voice) tied into voice 1 of the next bar. rc2 never paired it,
    so the MIDI gate reported a coverage gap; the arc must be measured between those two heads."""
    a = _ev('P6', 0, 1, 2, 2, 2, [('B', 0, 3, 'start', (500, 115, 12, 10))])
    b = _ev('P6', 1, 1, 1, 0, 4, [('B', 0, 3, 'stop', (560, 115, 12, 10))])
    it = _tiecheck([a, b], monkeypatch=monkeypatch)
    assert 'P6.m0.s1.v2.o2.n0' in it, 'cross-voice tie of the last event of a voice was not checked'
    assert it['P6.m0.s1.v2.o2.n0']['state'] == 'PASS'
    assert it['P6.m0.s1.v2.o2.n0']['to'] == 'P6.m1.s1.v1.o0.n0'


def test_tie_into_another_voice_when_own_voice_continues_with_another_pitch(monkeypatch):
    """voice 6 D3 tied into voice 1 while voice 6 itself goes on with E3: rc2 flagged TIE-without-same-pitch-next"""
    a = _ev('P6', 0, 2, 6, 2, 2, [('D', 0, 3, 'start', (500, 115, 12, 10))])
    a2 = _ev('P6', 1, 2, 6, 2, 2, [('E', 0, 3, None, (600, 112, 12, 10))])
    b = _ev('P6', 1, 2, 1, 0, 4, [('D', 0, 3, 'stop', (560, 115, 12, 10))])
    it = _tiecheck([a, a2, b], monkeypatch=monkeypatch)
    assert it['P6.m0.s2.v6.o2.n0']['state'] == 'PASS'
    assert it['P6.m0.s2.v6.o2.n0']['to'] == 'P6.m1.s2.v1.o0.n0'


def test_cross_voice_tie_still_needs_an_arc_on_the_page(monkeypatch):
    """negative control: the cross-voice pairing must not wave the tie through - no arc is still a flag"""
    a = _ev('P6', 0, 1, 2, 2, 2, [('B', 0, 3, 'start', (500, 115, 12, 10))])
    b = _ev('P6', 1, 1, 1, 0, 4, [('B', 0, 3, 'stop', (560, 115, 12, 10))])
    it = _tiecheck([a, b], arc=0.1, monkeypatch=monkeypatch)
    assert it['P6.m0.s1.v2.o2.n0']['state'] == 'FLAGGED'
    assert it['P6.m0.s1.v2.o2.n0']['kind'] == 'TIE-in-data-no-arc'


def test_tie_with_no_target_anywhere_is_flagged(monkeypatch):
    """negative control: a target must start exactly where the note ends and carry a tie stop"""
    a = _ev('P6', 0, 1, 2, 2, 2, [('B', 0, 3, 'start', (500, 115, 12, 10))])
    late = _ev('P6', 1, 1, 1, 1, 3, [('B', 0, 3, 'stop', (560, 115, 12, 10))])      # starts a beat late
    other_staff = _ev('P6', 1, 2, 5, 0, 4, [('B', 0, 3, 'stop', (560, 215, 12, 10))])
    it = _tiecheck([a, late, other_staff], monkeypatch=monkeypatch)
    assert it['P6.m0.s1.v2.o2.n0']['state'] == 'FLAGGED'
    assert it['P6.m0.s1.v2.o2.n0']['kind'] == 'TIE-without-same-pitch-next'


def test_untied_last_event_of_a_voice_is_not_reported(monkeypatch):
    a = _ev('P6', 0, 1, 2, 2, 2, [('B', 0, 3, None, (500, 115, 12, 10))])
    b = _ev('P6', 1, 1, 1, 0, 4, [('B', 0, 3, None, (560, 115, 12, 10))])
    it = _tiecheck([a, b], monkeypatch=monkeypatch)
    assert 'P6.m0.s1.v2.o2.n0' not in it


# ----------------------------------------------------------------------------- boxes: idempotence and rebox
def _boxes(events, W):
    ctx = _Ctx(sc=_sc(events), st=None, img=None, W=W, revision='r1')
    ctx.written_pos = lambda e, n: 0
    return ctx, PC.run_boxes(ctx, {})


def test_a_second_boxes_run_keeps_estimated_boxes():
    """rc2 re-estimated every auto box on each run: 19 reviewed boxes drifted (P5 m19 onto the time signature).
    An estimated box is kept; only box-less notes are estimated (no layout here -> UNAVAILABLE item)."""
    kept = _ev('P6', 0, 1, 1, 0, 1, [('C', 0, 4, None, (500, 115, 12, 10))], auto=True)
    new = _ev('P6', 0, 1, 1, 1, 1, [('D', 0, 4, None, None)])
    ctx, rep = _boxes([kept, new], dict(rebox=[], bbox_fix={}))
    notes = {i['note'] for i in rep['items']} | {p['note'] for p in rep['proposal']['patch']}
    assert 'P6.m0.s1.v1.o1.n0' in notes
    assert 'P6.m0.s1.v1.o0.n0' not in notes, 'an existing estimated box was proposed again'


def test_rebox_is_honoured_once_per_note_state():
    """overrides.rebox was documented but never read (rc2). It re-estimates the listed notes; once a box was
    re-estimated for the note as it is now, later runs keep it; a change of pitch/onset re-arms it."""
    ev = _ev('P6', 0, 1, 1, 0, 1, [('C', 0, 4, None, (500, 115, 12, 10))])
    W = dict(rebox=['P6.m0.s1.v1'], bbox_fix={})
    ctx, rep = _boxes([ev], W)
    assert 'P6.m0.s1.v1.o0.n0' in {i['note'] for i in rep['items']}
    assert not ev['notes'][0]['src'].get('auto'), 'the temporary auto mark leaked into the score'
    ev['notes'][0]['src']['rebox_sig'] = PC.rebox_sig(ev, ev['notes'][0])     # as apply_boxes records it
    ctx, rep = _boxes([ev], W)
    assert 'P6.m0.s1.v1.o0.n0' not in {i['note'] for i in rep['items']}
    ev['notes'][0]['step'] = 'D'
    ctx, rep = _boxes([ev], W)
    assert 'P6.m0.s1.v1.o0.n0' in {i['note'] for i in rep['items']}


def test_apply_boxes_records_the_rebox_signature(monkeypatch):
    ev = _ev('P6', 0, 1, 1, 0, 1, [('C', 0, 4, None, (500, 115, 12, 10))])
    ctx = _Ctx(sc=_sc([ev]), revision='r1', save_score=lambda: None)
    rep = dict(proposal=dict(base_revision='r1', patch=[dict(note='P6.m0.s1.v1.o0.n0', new=[1, 2, 3, 4], method='estimated',
                                                               page=1, rebox_sig=PC.rebox_sig(ev, ev['notes'][0]))]))
    PC.apply_boxes(ctx, rep)
    assert ev['notes'][0]['src']['rebox_sig'] == PC.rebox_sig(ev, ev['notes'][0])
    assert ev['notes'][0]['src']['auto'] is True


# ----------------------------------------------------------------------------- MIDI / audio (P0-08)
import midi as MI


def _pl(notes, end=4 * 960):
    return dict(tempo=[(0, 500000)], meters=[(0, '4/4')], end_tick=end, count_in=0, beat_ticks=960,
                lanes=[dict(channel=0, name='Pno', program=0, volume=100, pan=64)],
                lane_notes=[[(0, p, a, b, None) for p, a, b in notes]])


def test_shared_head_of_two_voices_is_one_note_not_a_zero_length_one(tmp_path):
    """P6 m44: D4 struck by voice 1 (quarter) and voice 2 (7/16) at the same onset. rc2 wrote note_off+note_on
    on one tick; the strict readback found a zero-length extra note and blocked the piano MIDI."""
    path = str(tmp_path / 'x.mid')
    MI.write_midi(_pl([(62, 0, 960), (62, 0, 1680), (64, 960, 1920)]), path)
    got, _ = MI.read_midi(path)
    assert all(b > a for c, p, a, b in got), got
    assert sorted((p, a, b) for c, p, a, b in got) == [(62, 0, 1680), (64, 960, 1920)]
    exp, _ = MI.reattack([(0, 62, 0, 960), (0, 62, 0, 1680), (0, 64, 960, 1920)])
    assert MI.compare([(0, 62, 0, 960), (0, 62, 0, 1680), (0, 64, 960, 1920)], got)['ok']


def test_later_onset_of_a_held_pitch_still_reattacks(tmp_path):
    path = str(tmp_path / 'x.mid')
    MI.write_midi(_pl([(62, 0, 1920), (62, 960, 1440)]), path)
    got, _ = MI.read_midi(path)
    assert sorted((p, a, b) for c, p, a, b in got) == [(62, 0, 960), (62, 960, 1920)]


def _click_track(path, times, total, shift=0.0, sr=8000):
    import numpy as np, wave
    x = np.zeros(int(sr * total))
    for t in times:
        k = int((t + shift) * sr)
        if 0 <= k < len(x) - 400:
            x[k:k + 400] += 8000 * np.exp(-np.arange(400) / 80.0) * np.sin(np.arange(400) * 0.6)
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(np.clip(x, -32767, 32767).astype('<i2').tobytes())


def _irregular_midi(tmp_path):
    ticks = [0, 960, 1440, 2880, 3120, 4800, 5280, 6720, 7680, 8160, 9600]
    path = str(tmp_path / 'r.mid')
    MI.write_midi(_pl([(60 + i % 5, t, t + 200) for i, t in enumerate(ticks)], end=10560), path)
    return path, [t / 960 * 0.5 for t in ticks]


def test_audio_in_time_with_its_midi_passes(tmp_path):
    mid, secs = _irregular_midi(tmp_path)
    wav = str(tmp_path / 'a.wav')
    _click_track(wav, secs, 6.5)
    s = MI.audio_sync(mid, wav)
    assert s and abs(s['lag_ms']) <= MI.SYNC_TOL_MS


def test_audio_shifted_against_its_midi_is_caught(tmp_path):
    """negative control: 200 ms of renderer delay must be measured, not averaged away"""
    mid, secs = _irregular_midi(tmp_path)
    wav = str(tmp_path / 'a.wav')
    _click_track(wav, secs, 6.5, shift=0.2)
    s = MI.audio_sync(mid, wav)
    assert s and abs(s['lag_ms'] - 200) <= 10 and abs(s['lag_ms']) > MI.SYNC_TOL_MS


def _two_lane_midi(path, loud, silent, end=8.0):
    """channel 1 at volume 127 (heard), channel 0 at volume 0 (a 'minus' lane: note-ons but no sound)"""
    import mido
    mf = mido.MidiFile(ticks_per_beat=960)
    tr = mido.MidiTrack(); mf.tracks.append(tr)
    tr.append(mido.MetaMessage('set_tempo', tempo=500000, time=0))
    tr.append(mido.Message('control_change', channel=0, control=7, value=0, time=0))
    tr.append(mido.Message('control_change', channel=1, control=7, value=127, time=0))
    ev = sorted([(t, 1, 72) for t in loud] + [(t, 0, 60) for t in silent] +
                [(t + 0.1, -1, 72) for t in loud] + [(t + 0.1, -2, 60) for t in silent])
    last = 0
    for t, kind, p in ev:
        dt = int(round((t - last) * 1920)); last = t
        if kind >= 0:
            tr.append(mido.Message('note_on', channel=kind, note=p, velocity=100, time=dt))
        else:
            tr.append(mido.Message('note_off', channel=-kind - 1, note=p, velocity=0, time=dt))
    tr.append(mido.MetaMessage('end_of_track', time=int(round((end - last) * 1920))))
    mf.save(path)


def test_audio_sync_ignores_note_ons_of_silent_parts(tmp_path):
    """rc3 regression: in a focus / minus mix the quiet or muted parts still send note-ons; weighted equally they
    pulled the best lag onto a neighbouring subdivision (320 / -220 ms reported for mixes rendered in time)"""
    loud = [0.0, 1.0, 1.75, 3.0, 4.5, 5.0, 6.25]
    silent = [t + 0.25 for t in [i * 0.5 for i in range(14)]]          # many more note-ons, 250 ms later
    mid = str(tmp_path / 'm.mid'); wav = str(tmp_path / 'a.wav')
    _two_lane_midi(mid, loud, silent)
    _click_track(wav, loud, 8.5)
    s = MI.audio_sync(mid, wav)
    assert s and abs(s['lag_ms']) <= MI.SYNC_TOL_MS and s.get('drift_ms', 0) <= MI.SYNC_TOL_MS


def test_audio_sync_follows_legato_pitch_changes(tmp_path):
    """rc3 regression: a sustained voice (choir aahs) changes pitch without a rise in total energy, and a slow
    tremolo adds energy bumps that are not notes. The rc3 energy-flux cross-correlation reported 190 ms for this
    track rendered exactly in time (the focus mixes of the sung parts: 320 / -220 ms)"""
    import numpy as np, wave
    times = [0, 0.75, 1.25, 2.5, 3.0, 3.75, 5.0, 5.5, 6.75, 7.25, 8.5, 9.0]
    pitches = [60, 64, 62, 67, 65, 69, 64, 60, 62, 67, 71, 65]
    notes = [(p, int(t * 1920), int((times[i + 1] if i + 1 < len(times) else 10) * 1920))
             for i, (t, p) in enumerate(zip(times, pitches))]
    mid = str(tmp_path / 'leg.mid'); wav = str(tmp_path / 'leg.wav')
    MI.write_midi(_pl(notes, end=int(10 * 1920)), mid)
    sr = 8000
    n = int(sr * 10.5)
    f = np.zeros(n)
    for t, p in zip(times, pitches):
        f[int(t * sr):] = 440 * 2 ** ((p - 69) / 12)
    f[int(10 * sr):] = 0
    tt = np.arange(n) / sr
    amp = 6000 * (1 + 0.3 * np.sin(2 * np.pi * 5.3 * tt)) * (f > 0)
    ph = np.cumsum(2 * np.pi * f / sr)
    x = amp * np.sin(ph) + 0.3 * amp * np.sin(2 * ph)
    with wave.open(wav, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(x.astype('<i2').tobytes())
    s = MI.audio_sync(mid, wav)
    assert s and abs(s['lag_ms']) <= MI.SYNC_TOL_MS and s.get('drift_ms', 0) <= MI.SYNC_TOL_MS


def test_audio_sync_catches_tempo_drift(tmp_path):
    """negative control: the start is in time but the audio runs 3 % slow - the later segments drift"""
    mid, secs = _irregular_midi(tmp_path)
    secs = secs + [5.25 + 0.5 * i for i in range(6)]
    path = str(tmp_path / 'long.mid')
    MI.write_midi(_pl([(60 + i % 5, int(t * 1920), int(t * 1920) + 200) for i, t in enumerate(secs)],
                      end=int(9 * 1920)), path)
    wav = str(tmp_path / 'a.wav')
    _click_track(wav, [t * 1.03 for t in secs], 10.0)
    s = MI.audio_sync(path, wav)
    assert s and abs(s['lag_ms']) <= MI.SYNC_TOL_MS
    assert s['drift_ms'] > MI.SYNC_TOL_MS or s['at_edge']


# ----------------------------------------------------------------------------- MusicXML (P0-05, P0-06)
import score as SC

_MXL = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="3.1"><part-list>
<score-part id="P1"><part-name>S</part-name></score-part>
<score-part id="P2"><part-name>Pno</part-name></score-part></part-list>
<part id="P1">
 <measure number="1"><attributes><divisions>4</divisions><key><fifths>1</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>
  <note><pitch><step>G</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice><type>quarter</type><lyric number="1"><syllabic>begin</syllabic><text>Hap</text></lyric></note>
  <note><grace slash="yes"/><pitch><step>C</step><alter>1</alter><octave>5</octave></pitch><voice>1</voice><type>eighth</type><accidental>sharp</accidental></note>
  <note><pitch><step>D</step><octave>5</octave></pitch><duration>4</duration><tie type="start"/><voice>1</voice><type>quarter</type><lyric number="1"><syllabic>end</syllabic><text>py</text></lyric></note>
  <note><pitch><step>D</step><octave>5</octave></pitch><duration>4</duration><tie type="stop"/><voice>1</voice><type>quarter</type></note>
  <note><rest/><duration>4</duration><voice>1</voice><type>quarter</type></note>
 </measure>
 <measure number="2">
  <note><pitch><step>C</step><octave>5</octave></pitch><duration>8</duration><voice>1</voice><type>half</type><accidental>natural</accidental></note>
  <note><grace/><pitch><step>A</step><octave>4</octave></pitch><voice>1</voice><type>16th</type></note>
  <note><grace/><pitch><step>B</step><octave>4</octave></pitch><voice>1</voice><type>16th</type></note>
  <note><pitch><step>C</step><octave>5</octave></pitch><duration>8</duration><voice>1</voice><type>half</type></note>
 </measure>
</part>
<part id="P2">
 <measure number="1"><attributes><divisions>4</divisions><key><fifths>1</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><staves>2</staves><clef number="1"><sign>G</sign><line>2</line></clef><clef number="2"><sign>F</sign><line>4</line></clef></attributes>
  <note><pitch><step>B</step><octave>4</octave></pitch><duration>8</duration><voice>1</voice><type>half</type><staff>1</staff></note>
  <note><chord/><pitch><step>D</step><octave>5</octave></pitch><duration>8</duration><voice>1</voice><type>half</type><staff>1</staff></note>
  <note><pitch><step>C</step><octave>5</octave></pitch><duration>8</duration><voice>1</voice><type>half</type><staff>1</staff></note>
  <backup><duration>16</duration></backup>
  <note><pitch><step>G</step><octave>4</octave></pitch><duration>16</duration><voice>2</voice><type>whole</type><staff>1</staff></note>
  <backup><duration>16</duration></backup>
  <note><pitch><step>G</step><octave>2</octave></pitch><duration>8</duration><voice>5</voice><type>half</type><staff>2</staff></note>
  <note><grace slash="yes"/><pitch><step>E</step><alter>-1</alter><octave>3</octave></pitch><voice>5</voice><type>eighth</type><staff>2</staff><accidental>flat</accidental></note>
  <note><pitch><step>D</step><octave>3</octave></pitch><duration>8</duration><voice>5</voice><type>half</type><staff>2</staff></note>
 </measure>
 <measure number="2">
  <note><pitch><step>G</step><octave>4</octave></pitch><duration>16</duration><voice>1</voice><type>whole</type><staff>1</staff></note>
  <backup><duration>16</duration></backup>
  <note><pitch><step>G</step><octave>2</octave></pitch><duration>16</duration><voice>5</voice><type>whole</type><staff>2</staff></note>
 </measure>
</part></score-partwise>"""


def _mini(tmp_path):
    src = tmp_path / 'in.musicxml'
    src.write_text(_MXL)
    sc = SC.import_musicxml(str(src), SC.parse_layout('S,Pno:2'))
    return sc


def test_grace_notes_are_exported_with_order_value_slash_and_accidental(tmp_path):
    """P0-05: rc2's exporter skipped every grace event (7 lost in the real run)"""
    import mxlcheck as X
    sc = _mini(tmp_path)
    assert sum(1 for e in sc['events'] if e.get('grace')) == 4
    out = str(tmp_path / 'out.musicxml')
    SC.export_musicxml(sc, out)
    parts = X.read_xml(out)
    g = [(p['name'], e['measure'], e['onset'], e['gk'], e['type'], e['slash'], [n[:3] for n in e['notes']])
         for p in parts for e in p['events'] if e['grace']]
    assert ('S', 0, 1, 0, 'eighth', True, [('C', 1, 5)]) in g
    assert ('S', 1, 2, 0, '16th', False, [('A', 0, 4)]) in g and ('S', 1, 2, 1, '16th', False, [('B', 0, 4)]) in g
    assert ('Pno', 0, 2, 0, 'eighth', True, [('E', -1, 3)]) in g
    # a grace takes no time: the bar still adds up and the next note keeps its onset
    s_ev = [e for e in parts[0]['events'] if e['measure'] == 0 and not e['grace']]
    assert [e['onset'] for e in s_ev] == [0, 1, 2, 3]


def test_piano_is_one_part_with_two_staves_and_voices_numbered_per_staff(tmp_path):
    import xml.etree.ElementTree as ET
    sc = _mini(tmp_path)
    out = str(tmp_path / 'out.musicxml')
    SC.export_musicxml(sc, out)
    r = ET.parse(out).getroot()
    assert [p.findtext('part-name') for p in r.iter('score-part')] == ['S', 'Pno']
    pno = r.findall('part')[1]
    assert pno.find('measure/attributes/staves').text == '2'
    for n in pno.iter('note'):
        st, v = int(n.findtext('staff')), int(n.findtext('voice'))
        assert 4 * (st - 1) < v <= 4 * st, (st, v)


def test_independent_readback_finds_no_difference_on_a_faithful_export(tmp_path):
    import mxlcheck as X
    sc = _mini(tmp_path)
    out = str(tmp_path / 'out.musicxml')
    SC.export_musicxml(sc, out)
    assert X.check(sc, out, [p['id'] for p in sc['parts']]) == []


def test_independent_readback_catches_every_mutation_class(tmp_path):
    """P0-06 negative controls: each injected class must be reported AS that class"""
    import mxlcheck as X
    sc = _mini(tmp_path)
    out = str(tmp_path / 'out.musicxml')
    SC.export_musicxml(sc, out)
    res = X.selftest(sc, out, [p['id'] for p in sc['parts']])
    assert res['baseline'] == []
    rc3 = ('pitch', 'onset', 'duration', 'chord', 'rest', 'grace', 'grace_slash', 'tie', 'staff', 'voice', 'lyric',
           'accidental')        # the rc4 classes (time, key, ... ) are tested on a score that has them: test_v30_rc4.py
    missed = {k: v for k, v in res['controls'].items() if (k in rc3 and v is None) or (v is not None and not v['caught'])}
    assert not missed, missed


def test_readback_signature_includes_grace_notes():
    sc = dict(parts=[dict(id='P1', name='S', staves=1)], events=[
        dict(id='P1.m0.s1.v1.o1.g0', part='P1', measure=0, staff=1, voice='1', onset='1', dur='0', rest=False,
             grace=True, notes=[dict(step='C', alter=1, octave=5)])])
    assert sum(SC._sig(sc).values()) == 1


# ----------------------------------------------------------------------------- accrules: printed not recorded
def test_printed_accidental_seen_on_the_page_but_not_in_the_data_is_proposed_and_applied():
    """23 accidentals of the real run were on the page and matched by glyph, but never recorded as printed
    (rc2 compared glyphs with pitches only): the MusicXML showed C#3 without its sharp"""
    ev = _ev('P5', 0, 1, 1, 0, 1, [('C', 1, 3, None, (500, 115, 12, 10))])
    n = ev['notes'][0]
    n['printed'] = None
    items, prop = [], []
    ctx = _Ctx(sc=_sc([ev]), revision='r1', save_score=lambda: None)
    PC._printed_gap(ctx, items, prop, dict(n=n, e=ev, alter=1, printed=None))
    assert items[0]['kind'] == 'PRINTED-not-recorded' and items[0]['must_resolve']
    assert PC.apply_printed(ctx, dict(proposal=dict(base_revision='r1', patch=prop))) == 1
    assert n['printed'] == 1
    items2 = []
    PC._printed_gap(ctx, items2, [], dict(n=n, e=ev, alter=1, printed=1))
    assert items2 == []


# ----------------------------------------------------------------------------- lyrics bound to timing (P0-03)
import textqa as TQ


def _lyr_case():
    evs = [_ev('P1', 0, 1, 1, 0, 1, [('G', 0, 4, None, None)]), _ev('P1', 0, 1, 1, 1, 1, [('A', 0, 4, None, None)]),
           _ev('P1', 0, 1, 1, 2, 2, [('B', 0, 4, None, None)]), _ev('P2', 0, 1, 1, 0, 4, [('C', 0, 4, None, None)])]
    sc = _sc(evs, 1)
    sc['parts'] = [dict(id='P1', name='S', staves=1), dict(id='P2', name='A', staves=1)]
    rec = dict(notes=[dict(id=e['id']) for e in evs[:3]],
               syllables=[dict(text='Hap', hy=True, note=evs[0]['id'], status='checked', ipa='hæp', ipa_status='locked'),
                          dict(text='py', hy=False, note=evs[1]['id'], status='checked', ipa='pi', ipa_status='locked')])
    return sc, rec, evs


def test_lyric_review_goes_stale_when_the_timing_of_its_notes_changes():
    """rc2 bound a reviewed line to its texts and note ids only: re-timing a note kept the review valid"""
    sc, rec, evs = _lyr_case()
    h0 = TQ.line_hash(rec, sc)
    for field, val in (('onset', '1/2'), ('dur', '1/2'), ('voice', '2')):
        sc2 = copy.deepcopy(sc)
        sc2['events'][1][field] = val
        assert TQ.line_hash(rec, sc2) != h0, field
    sc2 = copy.deepcopy(sc); sc2['events'][1]['notes'][0]['tie'] = 'start'
    assert TQ.line_hash(rec, sc2) != h0, 'tie'
    rec2 = copy.deepcopy(rec); rec2['syllables'][1]['note'] = evs[2]['id']        # melisma moved
    assert TQ.line_hash(rec2, sc) != h0, 'melisma'
    sc2 = copy.deepcopy(sc); sc2['events'][3]['dur'] = '2'                        # another part: no effect
    assert TQ.line_hash(rec, sc2) == h0


def test_a_sung_note_added_to_the_bars_of_a_line_is_reported():
    sc, rec, evs = _lyr_case()
    assert TQ.unlisted_sung_events(rec, sc, 'P1') == []
    sc['events'].append(_ev('P1', 0, 1, 1, 3, 1, [('C', 0, 5, None, None)]))
    assert TQ.unlisted_sung_events(rec, sc, 'P1') == ['P1.m0.s1.v1.o3']
    sc['events'][-1]['notes'][0]['tie'] = 'stop'           # a tied-into note carries no syllable: not expected
    assert TQ.unlisted_sung_events(rec, sc, 'P1') == []


def test_text_gate_blocks_a_line_reviewed_before_its_notes_were_re_timed():
    sc, rec, evs = _lyr_case()
    rec['review'] = dict(hash=TQ.line_hash(rec, sc), evidence=dict(kind='visual', ref='inline'))
    lyr = {'P1|1|s0': rec}
    spec = dict(ipa=False, translation=False)
    codes = lambda: {b['code'] for b in TQ.text_blockers(sc, ['P1'], None, lyr, None, spec, None, None)}
    assert 'E_LYRICS_UNREVIEWED' not in codes() and 'E_LYRICS_EVENTS' not in codes()
    sc['events'][1]['dur'] = '1/2'
    assert 'E_LYRICS_UNREVIEWED' in codes()
    sc['events'][1]['dur'] = '1'
    sc['events'].append(_ev('P1', 0, 1, 1, 3, 1, [('C', 0, 5, None, None)]))
    assert 'E_LYRICS_EVENTS' in codes()


# ----------------------------------------------------------------------------- source inventory vs the PDF (P0-02)
import inventory as INV


def _scan_pdf(path, shades):
    """a 'scanned' PDF: one image per page, identical content streams (only the image bytes differ)"""
    from PIL import Image, ImageDraw
    ims = []
    for k, s in enumerate(shades):
        im = Image.new('L', (200, 280), 255)
        ImageDraw.Draw(im).rectangle((20 + 10 * k, 30, 120, 60 + s), fill=0)
        ims.append(im.convert('RGB'))
    ims[0].save(path, save_all=True, append_images=ims[1:])
    return path


def _inv_for(pdf, n=None, classes=None):
    fp = INV.page_fingerprints(pdf)
    n = len(fp) if n is None else n
    pages = {}
    for k in range(n):
        pages[str(k + 1)] = dict(**{'class': (classes or {}).get(k + 1, 'music')}, page_id=fp[k] if k < len(fp) else None)
    return dict(source=dict(pdf=pdf, sha=QA.file_sha(pdf), kind='pdf', pages=len(fp)), pages=pages)


import qa as QA


def _codes(inv):
    return [b['code'] for b in INV.source_blockers(inv)]


def test_page_ids_of_a_scan_differ_although_content_streams_are_identical(tmp_path):
    pdf = _scan_pdf(str(tmp_path / 's.pdf'), [0, 20, 40])
    fp = INV.page_fingerprints(pdf)
    assert len(fp) == 3 and len(set(fp)) == 3


def test_an_inventory_matching_its_pdf_passes(tmp_path):
    pdf = _scan_pdf(str(tmp_path / 's.pdf'), [0, 20, 40])
    assert _codes(_inv_for(pdf)) == []


def test_missing_extra_changed_unconfirmed_and_duplicate_pages_block(tmp_path):
    pdf = _scan_pdf(str(tmp_path / 's.pdf'), [0, 20, 40])
    inv = _inv_for(pdf)
    del inv['pages']['2']
    assert 'E_INVENTORY_PAGES' in _codes(inv)                                 # a PDF page not inventoried
    inv = _inv_for(pdf); inv['pages']['4'] = {'class': 'music', 'page_id': 'x'}
    assert 'E_INVENTORY_PAGES' in _codes(inv)                                 # an inventory page the PDF lacks
    inv = _inv_for(pdf); inv['source']['pages'] = 4
    assert 'E_INVENTORY_PAGES' in _codes(inv)                                 # recorded count wrong
    inv = _inv_for(pdf); inv['pages']['3'].pop('page_id')
    assert 'E_INVENTORY_PAGE_UNCONFIRMED' in _codes(inv)
    # the same file name, pages re-scanned / reordered: ids no longer match, and the file hash changed
    inv = _inv_for(pdf)
    _scan_pdf(pdf, [0, 40, 20])
    c = _codes(inv)
    assert 'E_INVENTORY_PAGE_CHANGED' in c and 'E_INVENTORY_SOURCE' in c
    pdf2 = str(tmp_path / 'd.pdf')
    from PIL import Image
    a = Image.new('RGB', (200, 280), 'white')
    a.save(pdf2, save_all=True, append_images=[a.copy(), Image.new('RGB', (200, 280), 'black')])
    inv = _inv_for(pdf2)
    assert 'E_INVENTORY_DUPLICATE' in _codes(inv)                             # one page scanned twice
    inv['pages']['1']['duplicate_ok'] = inv['pages']['2']['duplicate_ok'] = True
    assert 'E_INVENTORY_DUPLICATE' not in _codes(inv)
    inv = _inv_for(pdf2, classes={1: 'blank', 2: 'blank'})
    assert 'E_INVENTORY_DUPLICATE' not in _codes(inv)                         # two blank pages are fine


def test_a_missing_source_pdf_blocks(tmp_path):
    pdf = _scan_pdf(str(tmp_path / 's.pdf'), [0, 20])
    inv = _inv_for(pdf)
    os.remove(pdf)
    assert _codes(inv) == ['E_INVENTORY_SOURCE']


def test_recording_page_ids_does_not_undo_the_confirmed_facts_but_a_fact_change_does():
    inv = dict(source=dict(pdf='x.pdf', sha='1', pages=1), pages={'1': {'class': 'music', 'viewed': {'image': 'a', 'sha': 'b', 'at': 't1'}}})
    f0 = INV.facts_sha(inv)
    inv['pages']['1']['page_id'] = 'abc'; inv['pages']['1']['viewed']['at'] = 't2'; inv['source']['pages_in_pdf'] = 1
    assert INV.facts_sha(inv) == f0
    inv['pages']['1']['class'] = 'text'
    assert INV.facts_sha(inv) != f0


# ----------------------------------------------------------------------------- CHECKED sample binding (P0-01)
import sampling as SM
from test_p0 import score as p0_score, full_bars, reviewed as p0_reviewed, EVID as P0_EVID


def _bars(n):
    return p0_score(full_bars(n), n=n)


def _codes_of(sc, cdir, sel=('P1',)):
    return [b['code'] for b in SM.state(sc, list(sel), None, cdir)['blockers']]


def test_sample_plan_has_an_id_and_results_carry_it(tmp_path):
    sc = _bars(60); cdir = str(tmp_path / 'c')
    plan = SM.create_plan(sc, ['P1'], None, cdir)
    assert plan['id'] and plan['parts']['P1']['population_sha']
    k = plan['parts']['P1']['drawn'][0]
    r = SM.record_result(cdir, k, 'correct', dict(P0_EVID), 't', sc=sc)
    assert r['plan_id'] == plan['id'] and r['unit_hash']


def test_an_edited_plan_file_is_not_trusted(tmp_path):
    sc = _bars(60); cdir = str(tmp_path / 'c')
    plan = SM.create_plan(sc, ['P1'], None, cdir)
    pp = os.path.join(cdir, 'sample_plan.json')
    d = json.load(open(pp))
    d['parts']['P1']['drawn'] = d['parts']['P1']['drawn'][1:] + [next(k for k in d['parts']['P1']['population']
                                                                     if k not in d['parts']['P1']['drawn'])]
    json.dump(d, open(pp, 'w'))
    assert 'E_SAMPLE_PLAN_ID' in _codes_of(sc, cdir)


def test_no_redraw_while_the_current_draw_is_unfinished(tmp_path):
    """rc2 allowed a new plan with any --reason: look at the drawn bars, dislike them, draw again"""
    sc = _bars(60); cdir = str(tmp_path / 'c')
    plan = SM.create_plan(sc, ['P1'], None, cdir)
    SM.record_result(cdir, plan['parts']['P1']['drawn'][0], 'correct', dict(P0_EVID), 't', sc=sc)
    with pytest.raises(ValueError):
        SM.create_plan(sc, ['P1'], None, cdir, reason='new draw')


def test_a_result_of_an_older_plan_does_not_count_for_a_new_one(tmp_path):
    sc = _bars(60); cdir = str(tmp_path / 'c')
    old = SM.create_plan(sc, ['P1'], None, cdir)
    for k in old['parts']['P1']['drawn']:
        SM.record_result(cdir, k, 'correct', dict(P0_EVID), 't', sc=sc)
    sc['measures'].append(dict(sc['measures'][-1], i=60, number='61'))          # the population changes
    sc['events'] += [e for e in full_bars(61) if e['measure'] == 60]
    new = SM.create_plan(sc, ['P1'], None, cdir, reason='bar 61 added')
    assert new['id'] != old['id']
    st = SM.state(sc, ['P1'], None, cdir)
    shared = set(old['parts']['P1']['drawn']) & set(new['parts']['P1']['drawn'])
    if shared:
        assert any(b['code'] == 'E_SAMPLE_FOREIGN_RESULT' for b in st['blockers'])
    assert any(b['code'] == 'E_SAMPLE_UNREVIEWED' for b in st['blockers'])


def test_a_failed_sample_falls_back_to_full_review_and_no_redraw_escapes_it(tmp_path):
    sc = _bars(60); cdir = str(tmp_path / 'c')
    plan = SM.create_plan(sc, ['P1'], None, cdir)
    dr = plan['parts']['P1']['drawn']
    for i, k in enumerate(dr):
        SM.record_result(cdir, k, 'error' if i < 3 else 'correct', dict(P0_EVID), 't', sc=sc,
                         errors=[dict(aspect='pitch', what='x')] if i < 3 else None)
    st = SM.state(sc, ['P1'], None, cdir)
    assert st['summary']['parts']['P1']['full_review']
    assert {u for u in st['required'] if u[0] == 'P1'} == {('P1', m) for m in range(60)}
    again = SM.create_plan(sc, ['P1'], None, cdir, reason='fresh draw')
    assert again['parts']['P1']['fallback'] and again['parts']['P1']['n'] == again['parts']['P1']['N']
    st = SM.state(sc, ['P1'], None, cdir)
    assert {u for u in st['required'] if u[0] == 'P1'} == {('P1', m) for m in range(60)}


def test_a_drawn_bar_corrected_without_a_result_counts_as_an_error(tmp_path):
    sc = _bars(60); cdir = str(tmp_path / 'c')
    plan = SM.create_plan(sc, ['P1'], None, cdir)
    m = SM.unkey(plan['parts']['P1']['drawn'][0])[1]
    e = next(e for e in sc['events'] if e['measure'] == m)
    e['notes'][0]['step'] = 'D' if e['notes'][0]['step'] != 'D' else 'E'
    err, unrev = SM.part_outcome(SM.load(cdir)[0], SM.load(cdir)[1], sc, 'P1')
    assert err == 1
    again = SM.create_plan(sc, ['P1'], None, cdir, reason='after a correction')
    assert again['parts']['P1']['fallback']


def test_changed_goals_void_the_sample(tmp_path):
    from helpers30 import write_plan
    sc = _bars(60)
    write_plan(tmp_path)
    cdir = str(tmp_path / 'work' / 'checks')
    SM.create_plan(sc, ['P1'], None, cdir)
    assert 'E_SAMPLE_INVALIDATED' not in _codes_of(sc, cdir)
    write_plan(tmp_path, deliverables=[dict(kind='midi', release='checked')])
    assert 'E_SAMPLE_INVALIDATED' in _codes_of(sc, cdir)


# ----------------------------------------------------------------------------- CV route gate (P0-04)
def _cv_job(tmp_path, staves_on_page=2):
    import cvqa  # noqa: F401  (fails on rc2: no CV gate there)
    from test_v30_p0 import make_pdf
    work = tmp_path / 'work'; work.mkdir()
    make_pdf(tmp_path / 'x.pdf', 1)
    job = dict(pdf=str(tmp_path / 'x.pdf'), work=str(work), _path=str(tmp_path / 'job.json'))
    img = work / 'ov.png'; img.write_bytes(b'img')
    inv = dict(schema='csa-inventory/1', source=dict(pdf=str(tmp_path / 'x.pdf'), sha=QA.file_sha(str(tmp_path / 'x.pdf')),
                                                     kind='pdf', pages=1),
               pages={'1': {'class': 'music', 'viewed': dict(image='work/ov.png', sha=QA.file_sha(str(img))),
                            'page_id': INV.page_fingerprints(str(tmp_path / 'x.pdf'))[0],
                            'systems': [dict(bars=[1, 4], parts=[dict(name='Bass', staves=1)])
                                        for _ in range(staves_on_page)]}}, parts=[dict(name='Bass')])
    json.dump(inv, open(work / 'score_inventory.json', 'w'))
    recs = []
    for k in range(staves_on_page):
        r = dict(sid=f'Bass|1|{k}', part='Bass', page=1, notes=[dict(letter='C', alter=0, octave=3, x=100 + 50 * j)
                                                                for j in range(3)])
        r['review'] = dict(hash=QA.cv_hash(r), evidence=dict(P0_EVID))
        recs.append(r)
    (work / 'notes_auto.json').write_text('[]')
    np_ = work / 'notes_final.json'
    np_.write_text(json.dumps(recs))
    json.dump(dict(base_file='notes_auto.json', base_sha=QA.file_sha(str(work / 'notes_auto.json')),
                   out_sha=QA.file_sha(str(np_))), open(str(np_) + '.meta.json', 'w'))
    return job, recs, str(np_)


def _cv_codes(job, recs, np_, tmp_path):
    import cvqa
    return [b['code'] for b in cvqa.blockers(job, recs, ['Bass'], str(tmp_path), np_)]


def test_cv_route_release_passes_only_with_inventory_scope_review_and_binding(tmp_path):
    job, recs, np_ = _cv_job(tmp_path)
    assert _cv_codes(job, recs, np_, tmp_path) == []


def test_cv_route_without_inventory_is_blocked(tmp_path):
    job, recs, np_ = _cv_job(tmp_path)
    os.remove(os.path.join(job['work'], 'score_inventory.json'))
    assert _cv_codes(job, recs, np_, tmp_path) == ['E_INVENTORY_INCOMPLETE']


def test_cv_route_staff_the_print_shows_but_cv_did_not_read_blocks(tmp_path):
    job, recs, np_ = _cv_job(tmp_path)
    assert 'E_CV_SCOPE_MISSING' in _cv_codes(job, recs[:1], np_, tmp_path)
    assert 'E_CV_SCOPE_EXTRA' in _cv_codes(job, recs + [dict(recs[0], sid='Bass|1|9')], np_, tmp_path)


def test_cv_route_unreviewed_or_changed_staff_blocks(tmp_path):
    job, recs, np_ = _cv_job(tmp_path)
    recs[1]['notes'][0]['octave'] = 2                  # changed after the review
    assert 'E_CV_UNREVIEWED' in _cv_codes(job, recs, np_, tmp_path)
    job, recs, np_ = _cv_job(tmp_path / 'b') if (tmp_path / 'b').mkdir() is None else None
    recs[0].pop('review')
    assert 'E_CV_UNREVIEWED' in _cv_codes(job, recs, np_, tmp_path / 'b')


def test_cv_route_notes_from_an_older_detection_block(tmp_path):
    job, recs, np_ = _cv_job(tmp_path)
    open(os.path.join(job['work'], 'notes_auto.json'), 'w').write('[{"re": "detected"}]')
    assert 'E_CV_STALE' in _cv_codes(job, recs, np_, tmp_path)
    job, recs, np_ = _cv_job(tmp_path / 'c') if (tmp_path / 'c').mkdir() is None else None
    os.remove(np_ + '.meta.json')
    assert 'E_CV_STALE' in _cv_codes(job, recs, np_, tmp_path / 'c')


def test_overlay_cv_route_goes_through_the_cv_gate():
    src = open(os.path.join(HERE, '..', 'scripts', 'overlay.py')).read()
    assert 'cvqa.blockers(' in src and 'extra_blockers=cvb' in src


# ----------------------------------------------------------------------------- guide readback (P0-07 follow-up)
def test_guide_readback_finds_a_missing_translation_and_accepts_a_wrapped_cell():
    """rc2 / rc3-first: the guide's readback only counted pages; a dropped row or a font without the glyphs
    passed as FINAL"""
    import guide as GD
    tr = dict(title='Birthday', sections=[dict(title='1. It was a lover', lines=[
        ['It was a lover and his lass', '一個情郎和他的姑娘'], ['With a hey', '嘿呀']])])
    full = 'Birthday\n1. It was a lover\nIt was a lover and his 一個情郎和他的\nlass 姑娘\nWith a hey 嘿呀'
    want, missing = GD.guide_text_missing(tr, full)
    assert missing == [] and len(want) == 6
    want, missing = GD.guide_text_missing(tr, full.replace('嘿呀', ''))
    assert missing == ['嘿呀']


@pytest.mark.skipif(not (shutil.which('mscore') or os.path.exists('/usr/local/bin/mscore')), reason='MuseScore not installed')
def test_overlay_cv_route_formal_release_reaches_the_gate_on_an_engraved_page(tmp_path):
    """rc3-first: found on the second real score - overlay.py --notes --release crashed (UnboundLocalError: the
    measure range was only set on the score route) before the CV gate could run"""
    import subprocess
    sp = os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts')
    fx = tmp_path / 'fx'; fx.mkdir()
    subprocess.run([sys.executable, os.path.join(HERE, 'fixtures', 'make_fixtures.py'), str(fx)], check=True,
                   capture_output=True)
    job = dict(pdf=str(fx / 'chords.pdf'), work=str(tmp_path / 'work'), pages='1', parts={
        'Piano': {'targets': [dict(page=1, staff=0, clef='treble', key=0)]}})
    jp = tmp_path / 'job.json'; jp.write_text(json.dumps(job))
    for cmd in (['render.py', str(jp)], ['staves.py', str(jp), '--no-overview'], ['detect.py', str(jp)],
                ['apply.py', str(jp)]):
        r = subprocess.run([sys.executable, os.path.join(sp, cmd[0])] + cmd[1:], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-800:]
    r = subprocess.run([sys.executable, os.path.join(sp, 'overlay.py'), str(jp), str(tmp_path / 'out.pdf'),
                        '--parts', 'Piano', '--notes', 'notes_final.json', '--release', 'final'],
                       capture_output=True, text=True)
    out = r.stdout + r.stderr
    assert 'Traceback' not in out, out[-800:]
    assert r.returncode != 0 and 'E_INVENTORY' in out      # no inventory, unreviewed staff: blocked by the gate


def test_pdf_review_of_a_cv_route_copy_expects_the_cv_notes(tmp_path):
    """rc3-first: found on the second real score - the final-PDF review rebuilt its expected labels from
    score.json only, so on the CV route every printed name was 'spurious' and no CV copy could be released"""
    import pdfreview as PRV
    job = dict(work=str(tmp_path), ties='first', naming=dict(system='letter', accidentals='unicode', octave=False))
    n = lambda x, letter, octave, midi, **kw: dict(x=x, y=110.0, l=x - 6, letter=letter, alter=0, octave=octave,
                                                     midi=midi, id=f'S|1|0@x{x}', voice=1, **kw)
    recs = [dict(sid='S|1|0', part='S', page=1, staff=0, s=10.0, x0=50, segs=[(50, 100.0, 10.0), (900, 100.0, 10.0)],
                 notes=[n(100, 'D', 4, 62), n(300, 'D', 4, 62, tie_prev=True), n(500, 'C', 5, 72)]),
            dict(sid='A|1|1', part='A', page=1, staff=1, s=10.0, x0=50, segs=[(50, 200.0, 10.0), (900, 200.0, 10.0)],
                 notes=[n(100, 'A', 3, 57)])]
    pages, nopos = PRV.expected_labels_cv(job, recs, ['S'], job['naming'], 'first')
    got = [(round(c['x']), [nm for nm, _, _ in c['notes']]) for c in pages[1]]
    assert sorted(got) == [(100, ['D']), (500, ['C'])] and nopos == []      # tie continuation and other part left out
    pages, _ = PRV.expected_labels_cv(job, recs, ['S'], job['naming'], 'all')
    assert len(pages[1]) == 3
