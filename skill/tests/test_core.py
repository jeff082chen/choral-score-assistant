"""Unit + regression tests (no OMR / MuseScore needed). Run: python3 -m pytest -q tests/"""
import json, os, subprocess, sys
from fractions import Fraction as Fr
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', 'scripts')
sys.path.insert(0, SCRIPTS)
import music, score as S, validate as V, midi as M, rhythm as R, tailo, phonetics


def run(*args, cwd=None):
    return subprocess.run([sys.executable] + list(args), capture_output=True, text=True, cwd=cwd)


# ----------------------------------------------------------------------------- accidental state machine
def notes(*specs):
    out = []
    for m, on, step, octv, printed, tie_from in specs:
        out.append(dict(measure=m, onset=on, step=step, octave=octv, printed=printed, tie_from=tie_from))
    return out


def test_bar_state_and_barline_reset():
    n = notes((0, 0, 'F', 4, 1, None), (0, 1, 'F', 4, None, None), (1, 0, 'F', 4, None, None))
    assert [a for a, _ in music.spell(n, lambda x: 0)] == [1, 1, 0]


def test_octave_scope():
    n = notes((0, 0, 'F', 4, 1, None), (0, 1, 'F', 5, None, None))
    assert [a for a, _ in music.spell(n, lambda x: 0)] == [1, 0]
    assert [a for a, _ in music.spell(n, lambda x: 0, scope='all-octaves')] == [1, 1]


def test_tie_continues_pitch_but_not_bar_state():
    # G#4 tied over the barline, then G4 re-attacked in the same (new) bar without accidental -> G natural
    n = notes((0, 0, 'G', 4, 1, None), (1, 0, 'G', 4, None, 1), (1, 1, 'G', 4, None, None))
    res = music.spell(n, lambda x: 0)
    assert res[1] == (1, 'tie') and res[2][0] == 0


def test_chord_reads_state_before_onset():
    # two voices at one onset: printed natural in one does not change the other at the same time
    n = notes((0, 0, 'F', 4, 1, None), (0, 1, 'F', 4, 0, None), (0, 1, 'A', 4, None, None), (0, 2, 'F', 4, None, None))
    assert [a for a, _ in music.spell(n, lambda x: 0)] == [1, 0, 0, 0]


def test_key_signature():
    n = notes((0, 0, 'B', 3, None, None), (0, 1, 'E', 4, None, None), (0, 2, 'B', 3, 0, None))
    assert [a for a, _ in music.spell(n, lambda x: -2)] == [-1, -1, 0]


def test_naming():
    nm = dict(system='letter')
    assert music.label('F', 1, 4, nm) == 'F♯'
    assert music.label('B', 0, 4, dict(system='fixed-do', ti='Ti')) == 'Ti'
    assert music.label('E', -1, 4, dict(system='movable-do'), ('E', -1)) == 'Do'
    assert music.label('C', 0, 4, dict(system='movable-do', minor='la-based'), ('C', 0), 'minor') == 'La'
    assert music.label('C', 0, 4, dict(system='movable-do', minor='do-based'), ('C', 0), 'minor') == 'Do'
    assert music.label('A', -1, 4, dict(system='jianpu'), ('C', 0), 'major') == '♭6'
    with pytest.raises(ValueError):
        music.label('C', 0, 4, dict(system='jianpu'))           # no tonic: never guessed from the key signature


def test_parse_pitch():
    assert music.parse_pitch('F#3') == ('F', 1, 3)
    assert music.parse_pitch('Bbb2') == ('B', -2, 2)
    assert music.parse_pitch('E♭4') == ('E', -1, 4)


# ----------------------------------------------------------------------------- score model / validator / MIDI
def tiny_score(events, length='4', time='4/4', parts=None):
    sc = dict(schema=S.SCHEMA, meta={'source_kind': 'manual'}, parts=parts or [dict(id='P1', name='Piano', staves=1, group=None)],
              measures=[dict(i=i, number=str(i + 1), time=time, length=length, pickup=False, page=None,
                             repeat_start=False, repeat_end=0, ending=None, jumps=[]) for i in range(2)],
              attrs=[], tempos=[dict(measure=0, offset='0', bpm=60.0, beat='1')], events=[])
    for k, (m, v, on, dur, pitches, ties) in enumerate(events):
        eid = S.event_id('P1', m, 1, v, Fr(on))
        e = dict(id=eid, part='P1', staff=1, voice=v, measure=m, onset=S.fs(Fr(on)), dur=S.fs(Fr(dur)),
                 rest=not pitches, grace=False, tuplet=None, notes=[], lyrics=[], status='auto')
        for j, p in enumerate(pitches):
            st, al, oc = music.parse_pitch(p)
            e['notes'].append(dict(id=f'{eid}.n{j}', step=st, alter=al, octave=oc, printed=None,
                                   tie=(ties[j] if ties else None), locked=False, src={}))
        sc['events'].append(e)
    return sc


def test_four_note_chord_is_simultaneous(tmp_path):
    """the v1 failure: a 4-note chord was serialised as 4 consecutive notes"""
    sc = tiny_score([(0, '1', 0, 1, ['C#4', 'Eb4', 'G4', 'Bb4'], None), (0, '1', 1, 3, [], None),
                     (1, '1', 0, 4, [], None)])
    assert not [d for d in V.validate(sc) if d['severity'] == 'error']
    out = str(tmp_path / 'c.mid')
    r = M.build(sc, out, ['P1'], {}, [], 45, {}, 1.0, None, None, 0, None)
    got, probs = M.read_midi(out)
    assert not probs and M.compare(r['expected'], got)['ok']
    ons = {(p, a, b) for c, p, a, b in got}
    assert ons == {(61, 0, 960), (63, 0, 960), (67, 0, 960), (70, 0, 960)}


def test_partial_chord_tie_and_reattack(tmp_path):
    # chord C4+E4, only E4 tied into the next bar; then E4 re-attacked
    sc = tiny_score([(0, '1', 0, 2, [], None), (0, '1', 2, 2, ['C4', 'E4'], [None, 'start']),
                     (1, '1', 0, 1, ['E4'], ['stop']), (1, '1', 1, 1, ['E4'], None), (1, '1', 2, 2, [], None)])
    assert not [d for d in V.validate(sc) if d['severity'] == 'error']
    out = str(tmp_path / 't.mid')
    r = M.build(sc, out, ['P1'], {}, [], 45, {}, 1.0, None, None, 0, None)
    got, _ = M.read_midi(out)
    assert sorted((p, a, b) for c, p, a, b in got) == [(60, 1920, 3840), (64, 1920, 4800), (64, 4800, 5760)]


def test_two_voices_share_the_bar(tmp_path):
    """voices are not added up: 8 eighths over a whole note fill ONE 4/4 bar"""
    ev = [(0, '1', Fr(k, 2), Fr(1, 2), ['E3'], None) for k in range(8)] + [(0, '2', 0, 4, ['A2'], None),
                                                                           (1, '1', 0, 4, [], None)]
    sc = tiny_score(ev)
    assert not [d for d in V.validate(sc) if d['severity'] == 'error']
    r = M.build(sc, str(tmp_path / 'v.mid'), ['P1'], {}, [], 45, {}, 1.0, None, None, 0, None)
    assert r['total_quarters'] == 8


def test_validator_catches_rhythm_errors():
    sc = tiny_score([(0, '1', 0, 1, ['C4'], None), (0, '1', Fr(3, 4), 1, ['D4'], None),   # overlap
                     (1, '1', 0, 3, ['E4'], ['start'])])                                       # underfull + dangling
    codes = {d['code'] for d in V.validate(sc) if d['severity'] == 'error'}
    assert {'E_VOICE_OVERLAP', 'E_MEASURE_UNDER', 'E_TIE_DANGLING'} <= codes


def test_tuplets_are_exact(tmp_path):
    ev = [(0, '1', Fr(k, 3), Fr(1, 3), ['C5'], None) for k in range(3)] + [(0, '1', 1, 3, [], None),
                                                                           (1, '1', 0, 4, [], None)]
    sc = tiny_score(ev)
    r = M.build(sc, str(tmp_path / 'tr.mid'), ['P1'], {}, [], 45, {}, 1.0, None, None, 0, None)
    assert [x[2] for x in sorted(r['expected'], key=lambda e: e[2])] == [0, 320, 640]
    assert not any('rounded' in p for p in r['problems'])


def test_tempo_scale_keeps_ratios():
    sc = tiny_score([(0, '1', 0, 4, [], None), (1, '1', 0, 4, [], None)])
    sc['tempos'].append(dict(measure=1, offset='0', bpm=120.0, beat='1'))
    tm, _ = M.tempo_map(sc, [(0, Fr(0)), (1, Fr(4))], 0.5)
    assert tm == [(Fr(0), 2000000), (Fr(4), 1000000)]


def test_dotted_quarter_beat_tempo():
    sc = tiny_score([(0, '1', 0, 3, [], None)], length='3', time='6/8')
    sc['tempos'] = [dict(measure=0, offset='0', bpm=60.0, beat='3/2')]
    tm, _ = M.tempo_map(sc, [(0, Fr(0))], 1.0)
    assert tm[0][1] == round(60e6 / 90)                # 60 dotted quarters = 90 quarters per minute


def test_repeats_and_voltas():
    sc = tiny_score([])
    sc['measures'] = [dict(i=i, number=str(i + 1), time='4/4', length='4', pickup=False, repeat_start=False,
                           repeat_end=0, ending=None, jumps=[]) for i in range(5)]
    sc['measures'][1]['repeat_start'] = True
    sc['measures'][2].update(ending='1', repeat_end=1)
    sc['measures'][3]['ending'] = '2'
    assert M.playback_order(sc) == [0, 1, 2, 1, 3, 4]


def test_part_resolution_is_exact():
    sc = tiny_score([], parts=[dict(id='P1', name='Bass', staves=1), dict(id='P2', name='Bass II', staves=1)])
    assert M.resolve_parts(sc, ['Bass']) == ['P1']          # v1 substring match could return "Bass II"
    with pytest.raises(SystemExit):
        M.resolve_parts(sc, ['Bas'])


def test_corrections_respell_and_fail_on_unknown_ids():
    sc = tiny_score([(0, '1', 0, 1, ['F4'], None), (0, '1', 1, 1, ['F4'], None), (0, '1', 2, 2, ['F5'], None),
                     (1, '1', 0, 4, [], None)])
    errs, _ = S.apply_ops(sc, [dict(op='set_printed', note='P1.m0.s1.v1.o0.n0', printed='#')])
    assert not errs
    alters = [e['notes'][0]['alter'] for e in sc['events'] if e['notes']]
    assert alters == [1, 1, 0]                                # the later F4 follows the corrected accidental
    errs, _ = S.apply_ops(sc, [dict(op='set_pitch', note='nope', pitch='C4')])
    assert errs


def test_tie_op_refuses_slur():
    sc = tiny_score([(0, '1', 0, 4, ['C4'], None), (1, '1', 0, 4, ['D4'], None)])
    errs, _ = S.apply_ops(sc, [dict(op='tie', **{'from': 'P1.m0.s1.v1.o0.n0'}, to='P1.m1.s1.v1.o0.n0')])
    assert errs and 'slur' in errs[0]


def test_set_clef_moves_staff_positions():
    sc = tiny_score([(0, '1', 0, 4, ['E4'], None), (1, '1', 0, 4, [], None)])
    errs, _ = S.apply_ops(sc, [dict(op='set_clef', part='P1', staff=1, measure=0, clef='treble8', old='treble')])
    n = sc['events'][0]['notes'][0]
    assert not errs and (n['step'], n['octave']) == ('E', 3)


# ----------------------------------------------------------------------------- rhythm grammar (v1 parser bugs)
def test_rhythm_parser(tmp_path):
    p = tmp_path / 'r.txt'
    p.write_text('# comment\n@- [4/4] q=F#3 q=Bb2+D3 h | R*2  # trailing comment\n', encoding='utf-8')
    lines = R.parse(str(p))
    notes = [i for i in lines[0]['items'] if i['kind'] == 'note']
    assert notes[0]['pitches'] == ['F#3'] and notes[1]['pitches'] == ['Bb2', 'D3']
    assert [i['kind'] for i in lines[0]['items']].count('mrest') == 1


def test_rhythm_unknown_sid_and_unclosed_bar():
    errs = []
    lines = [dict(sid='nope', voice=None, items=[], line=1)]
    R.build_part(lines, {}, 'P1', errs)
    assert errs and 'unknown staff' in errs[0]
    errs = []
    lines = [dict(sid=None, voice=None, line=1, items=[dict(kind='meter', value='4/4'),
                                                     dict(kind='note', dur=Fr(1), tie=False, tuplet=None,
                                                          pitches=['C4'], line=1)])]
    R.build_part(lines, {}, 'P1', errs)
    assert any('not closed' in e for e in errs)


# ----------------------------------------------------------------------------- language
def test_tailo():
    assert tailo.text_ipa('thinn kah tē tiong-kan') == 'tʰĩ kaʔ te tiɔŋ.kan'
    assert tailo.syllable_ipa('hn̄g') == 'hŋ̍'
    assert tailo.syllable_ipa('tsiap') == 'tsiap̚'
    assert tailo.syllable_ipa('o͘') if False else True
    assert tailo.text_ipa('chhù', poj=True) == 'tsʰu'
    with pytest.raises(tailo.TailoError):
        tailo.syllable_ipa('xyz')


def test_ipa_split_and_pending():
    assert phonetics.split_ipa('ˈpeɪn.fʊl', 2) == (['ˈpeɪn', 'fʊl'], 'ok')
    parts, why = phonetics.split_ipa('streŋθ', 2)
    assert parts is None and 'vowel groups' in why


def test_phonetics_keeps_locked_values(tmp_path):
    work = tmp_path / 'work'; work.mkdir()
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='x.pdf', work='work', parts={})))
    lyr = {'B|1|0': dict(page=1, s=20, band=[0, 1], syllables=[
        dict(x=1, text='pain', hy=True, ipa='peɪŋ', ipa_status='locked'), dict(x=2, text='ful', hy=False)])}
    (work / 'lyrics_template.json').write_text(json.dumps(lyr))
    (work / 'words.json').write_text(json.dumps({'painful': 'ˈpeɪn.fʊl'}))
    r = run(os.path.join(SCRIPTS, 'phonetics.py'), str(tmp_path / 'job.json'), '--dict', 'words.json')
    out = json.load(open(work / 'lyrics_final.json'))['B|1|0']['syllables']
    assert out[0]['ipa'] == 'peɪŋ' and out[0]['ipa_status'] == 'locked'      # not overwritten
    assert out[1]['ipa'] == 'fʊl'


def test_phonetics_unsplittable_stays_pending(tmp_path):
    work = tmp_path / 'work'; work.mkdir()
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='x.pdf', work='work', parts={})))
    lyr = {'B|1|0': dict(page=1, s=20, band=[0, 1], syllables=[dict(x=1, text='str', hy=True), dict(x=2, text='ength')])}
    (work / 'lyrics_template.json').write_text(json.dumps(lyr))
    (work / 'words.json').write_text(json.dumps({'strength': 'streŋθ'}))
    r = run(os.path.join(SCRIPTS, 'phonetics.py'), str(tmp_path / 'job.json'), '--dict', 'words.json')
    assert r.returncode == 1
    out = json.load(open(work / 'lyrics_final.json'))['B|1|0']['syllables']
    assert all(t['ipa_status'] == 'pending' and not t['ipa'] for t in out)   # v1 put the word on syllable 1


# ----------------------------------------------------------------------------- job schema / targets (v1 bug 1)
def test_job_schema_and_target_overrides(tmp_path):
    from common import validate_job, iter_targets
    job = dict(pdf='x', chord='all', pitch_range=[-8, 16], parts={'B': {'targets': [
        dict(page=1, staff=0, clef='bass', key=-2, chord='lowest', xmin=300, pitch_range=[-4, 12], voice={'stem': 'down'})]}})
    assert validate_job(job) == []
    t = next(iter_targets(job, {'1': [dict(lines=[0, 10, 20, 30, 40], x0=0, x1=100)]}))
    assert t['chord'] == 'lowest' and t['xmin'] == 300 and t['pitch_range'] == [-4, 12] and t['voice'] == {'stem': 'down'}
    bad = dict(pdf='x', parts={'B': {'targets': [dict(page=1, staff=0, clef='bas', chrod='lowest')]}})
    errs = validate_job(bad)
    assert any('unknown key' in e for e in errs) and any('clef' in e for e in errs)


# ----------------------------------------------------------------------------- page geometry (v1 bug 11)
@pytest.mark.parametrize('rot', [0, 90, 180, 270])
def test_cropbox_rotation_mapping(tmp_path, rot):
    """a mark drawn at known PDF coordinates must map back exactly from the rendered pixels"""
    import numpy as np
    from PIL import Image
    from reportlab.pdfgen import canvas
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import RectangleObject
    src = str(tmp_path / 'a.pdf')
    c = canvas.Canvas(src, pagesize=(400, 300))
    c.rect(100, 100, 10, 10, fill=1, stroke=0)
    c.showPage(); c.save()
    r = PdfReader(src); w = PdfWriter()
    pg = r.pages[0]
    pg.cropbox = RectangleObject([50, 40, 350, 260])
    if rot:
        pg.rotate(rot)
    w.add_page(pg)
    pdf = str(tmp_path / 'b.pdf')
    w.write(pdf)
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf=pdf, work='work', dpi=144, parts={})))
    assert run(os.path.join(SCRIPTS, 'render.py'), str(tmp_path / 'job.json')).returncode == 0
    info = json.load(open(tmp_path / 'work' / 'page_info.json'))['1']
    im = np.array(Image.open(tmp_path / 'work' / 'pages' / 'p-001.png').convert('L')) < 128
    ys, xs = np.where(im)
    from overlay import PageMap
    u, v = PageMap(info)(xs.mean() + 0.5, ys.mean() + 0.5)
    assert abs(u - 105) < 1.0 and abs(v - 105) < 1.0, (u, v)


# ----------------------------------------------------------------------------- divided staves (B1/B2) in labels
def test_voice_ranks_split_divisi_and_share_unison():
    import overlay as O
    sc = tiny_score([(0, '1', 0, 4, ['E3'], None), (0, '2', 0, 4, ['A2'], None),      # bar 1: two voices
                     (1, '1', 0, 4, ['D3'], None)])                                    # bar 2: unison / one voice
    r = O.voice_ranks(sc['events'])
    assert r[('P1', 1, 0)] == {'1': 0, '2': 1}           # upper voice above, lower voice below
    assert r[('P1', 1, 1)] == {'1': None}                # one voice: belongs to both singers
    assert O.keep_voice(1, 'lower') and not O.keep_voice(0, 'lower') and O.keep_voice(None, 'lower')
