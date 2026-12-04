"""Regression tests for the defects found by running 2.2 on a real score (Rutter, "It was a lover and his lass").

Each test names the failure it pins down; tests/REPORT.md has the numbers from the real score.
Run: python3 -m pytest -q tests/test_v22_tryerror.py
"""
import json, os, subprocess, sys
from fractions import Fraction as Fr

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, '..', 'scripts')
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, HERE)
import music, score as S, validate as V, midi as M, playcheck as PC  # noqa: E402
from test_p0 import ev, score  # noqa: E402


def run(*args, cwd=None):
    return subprocess.run([sys.executable] + list(args), capture_output=True, text=True, cwd=cwd)


# --------------------------------------------------------------------------- printed value vs duration
def test_stale_printed_type_is_reported_and_set_dur_clears_it():
    """a correction left the engine's <type> behind (quarter on a 16th): the head checks then judged the page
    against the wrong value. 2.2: W_TYPE_DUR, and set_dur drops the stale value."""
    sc = score([ev('P1', 0, '1', 0, Fr(1, 4), ['C3']), ev('P1', 0, '1', Fr(1, 4), Fr(15, 4), ['D3'])], n=1)
    sc['events'][0]['type'], sc['events'][0]['dots'] = 'quarter', 0
    assert any(d['code'] == 'W_TYPE_DUR' for d in V.validate(sc))
    errs, _ = S.apply_ops(sc, {'ops': [dict(op='set_dur', event=sc['events'][0]['id'], dur='1/4')]})
    assert not errs
    assert 'type' not in sc['events'][0]
    assert not any(d['code'] == 'W_TYPE_DUR' for d in V.validate(sc))


def test_set_type_op():
    sc = score([ev('P1', 0, '1', 0, 4, ['C3'])], n=1)
    errs, _ = S.apply_ops(sc, {'ops': [dict(op='set_type', event=sc['events'][0]['id'], type='whole')]})
    assert not errs and sc['events'][0]['type'] == 'whole'
    errs, _ = S.apply_ops(sc, {'ops': [dict(op='set_type', event=sc['events'][0]['id'], type=None)]})
    assert not errs and 'type' not in sc['events'][0]


# --------------------------------------------------------------------------- grace notes sound
def grace_score():
    main = ev('P1', 0, '1', 0, 4, ['E3'])
    g = ev('P1', 0, '1', 0, 0, ['D#3'])
    g['id'] += '.g0'
    g['notes'][0]['id'] = g['id'] + '.n0'
    g['grace'] = True
    return score([main, g], n=1)


def test_grace_note_is_played_on_the_beat_and_expectation_agrees():
    """2.1 dropped grace notes from MIDI silently. 2.2 plays them on the beat (1/8 quarter each) and the
    independent expectation (playcheck) states the same rule, so the strict compare still holds."""
    sc = grace_score()
    notes, occ, total, problems, info = M.playback_notes(sc, {'P1'})
    assert not problems
    ons = sorted((n['on'], n['pitch']) for n in notes)
    assert ons[0] == (Fr(0), music.midi_number('D', 3, 1))
    assert ons[1] == (Fr(1, 8), music.midi_number('E', 3, 0))
    pl = dict(parts=['P1'], order=[0], count_in=0, beat_ticks=960, swing=None)
    exp = PC.expected_by_part(sc, pl)
    assert (('P1', music.midi_number('D', 3, 1), 0, 120) in exp) and (('P1', music.midi_number('E', 3, 0), 120, 3840) in exp)


# --------------------------------------------------------------------------- lyrics typed by notes
def lyric_job(tmp_path, sc, notes_x):
    work = tmp_path / 'work'
    work.mkdir()
    S.save(sc, str(work / 'score.json'))
    job = dict(pdf=str(tmp_path / 'x.pdf'), work=str(work))
    (tmp_path / 'job.json').write_text(json.dumps(job))
    lyr = {'P1|3|s0': dict(page=3, s=20, band=[100, 140], bands=[[100, 140]], x0=0, x1=1000,
                           syllables=[], notes=[dict(x=x, id=nid) for x, nid in notes_x])}
    (work / 'lyr.json').write_text(json.dumps(lyr))
    return tmp_path / 'job.json', work / 'lyr.json'


def tied_score():
    a = ev('P1', 0, '1', 0, 2, ['C3'], ties=['start'])
    b = ev('P1', 0, '1', 2, 1, ['C3'], ties=['stop'])
    c = ev('P1', 0, '1', 3, 1, ['D3'])
    return score([a, b, c], n=1), [(100, a['notes'][0]['id']), (300, b['notes'][0]['id']), (500, c['notes'][0]['id'])]


def test_by_notes_skips_tied_into_notes(tmp_path):
    """every tie needed a hand-typed '_' and one missing marker shifted the rest of the line"""
    sc, nx = tied_score()
    jp, lp = lyric_job(tmp_path, sc, nx)
    r = run(os.path.join(SCRIPTS, 'lyrics.py'), 'set', str(jp), 'P1|3|s0', 'love the', '--by-notes', '--lyrics', 'lyr.json')
    assert r.returncode == 0, r.stdout + r.stderr
    syl = json.loads(lp.read_text())['P1|3|s0']['syllables']
    assert [(s['text'], s['note']) for s in syl] == [('love', nx[0][1]), ('the', nx[2][1])]


def test_by_notes_short_line_is_an_error_and_trailing_hyphen_joins(tmp_path):
    """a line covering fewer notes than the staff has was accepted silently; 'lov- _ ers' lost its hyphen"""
    sc, nx = tied_score()
    jp, lp = lyric_job(tmp_path, sc, nx)
    r = run(os.path.join(SCRIPTS, 'lyrics.py'), 'set', str(jp), 'P1|3|s0', 'love', '--by-notes', '--lyrics', 'lyr.json')
    assert r.returncode != 0 and 'covers 1 of 2' in (r.stdout + r.stderr)
    r = run(os.path.join(SCRIPTS, 'lyrics.py'), 'set', str(jp), 'P1|3|s0', 'lov- ers', '--by-notes', '--lyrics', 'lyr.json')
    assert r.returncode == 0, r.stdout + r.stderr
    syl = json.loads(lp.read_text())['P1|3|s0']['syllables']
    assert syl[0]['hy'] is True and syl[1]['hy'] is False


def test_text_band_rejects_note_slivers():
    """a 0.6-space band of note heads under the staff was taken as the lyric line"""
    import numpy as np
    import lyrics as LY
    s = 20.0
    b = np.zeros((600, 800), np.uint8)
    b[130:142, 100:700:40] = 1                  # head-like blobs just under the staff (12 px = 0.6 s)
    for x in range(100, 700, 60):               # a text line 40 px tall (2 s)
        b[200:240, x:x + 30] = 1
    st = dict(s=s, x0=50, x1=750, bot=lambda x: 100.0)
    bands = LY.text_bands(b, st)
    assert bands and all(y1 - y0 >= 0.8 * s for y0, y1 in bands)
    assert bands[0][0] >= 195


# --------------------------------------------------------------------------- IPA word assembly
def test_hyphenated_word_across_systems_is_one_word(tmp_path):
    """sids are interleaved per page (P1 s0, P2 s0, ...); 'a- | ding' at a system break became two words"""
    work = tmp_path / 'work'
    work.mkdir()
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='x.pdf', work=str(work))))
    lyr = {'P5|6|s1': dict(page=6, s=20, band=[0, 1], syllables=[dict(x=1, text='a', hy=True)]),
           'P1|7|s0': dict(page=7, s=20, band=[0, 1], syllables=[dict(x=1, text='the', hy=False)]),
           'P5|7|s0': dict(page=7, s=20, band=[0, 1], syllables=[dict(x=1, text='ding', hy=False)])}
    (work / 'l.json').write_text(json.dumps(lyr))
    (work / 'd.json').write_text(json.dumps({'ading': 'ə.ˈdɪŋ', 'the': 'ðə'}))
    r = run(os.path.join(SCRIPTS, 'phonetics.py'), str(tmp_path / 'job.json'), '--lyrics', 'l.json', '--out', 'l.json',
            '--dict', 'd.json', '--lang', 'en-GB')
    assert r.returncode == 0, r.stdout + r.stderr
    out = json.loads((work / 'l.json').read_text())
    assert out['P5|6|s1']['syllables'][0]['ipa'] == 'ə' and out['P5|7|s0']['syllables'][0]['ipa'] == 'ˈdɪŋ'


def test_english_the_before_vowel(tmp_path):
    work = tmp_path / 'work'
    work.mkdir()
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='x.pdf', work=str(work))))
    lyr = {'P1|3|s0': dict(page=3, s=20, band=[0, 1], syllables=[dict(x=1, text='the', hy=False), dict(x=2, text='on', hy=True),
                                                                 dict(x=3, text='ly', hy=False), dict(x=4, text='the', hy=False),
                                                                 dict(x=5, text='sun', hy=False)])}
    (work / 'l.json').write_text(json.dumps(lyr))
    (work / 'd.json').write_text(json.dumps({'the': 'ðə', 'only': 'ˈoʊn.lɪ', 'sun': 'sʌn'}))
    r = run(os.path.join(SCRIPTS, 'phonetics.py'), str(tmp_path / 'job.json'), '--lyrics', 'l.json', '--out', 'l.json',
            '--dict', 'd.json', '--lang', 'en-GB')
    assert r.returncode == 0, r.stdout + r.stderr
    ipa = [s['ipa'] for s in json.loads((work / 'l.json').read_text())['P1|3|s0']['syllables']]
    assert ipa[0] == 'ðɪ' and ipa[3] == 'ðə'


# --------------------------------------------------------------------------- appendix
def test_appendix_font_coverage_ignores_ipa_column():
    """IPA + CJK in one coverage set matched no installed font, so guide.py refused to write the appendix"""
    src = open(os.path.join(SCRIPTS, 'guide.py')).read()
    assert "lines=[ln[-1:]" in src
