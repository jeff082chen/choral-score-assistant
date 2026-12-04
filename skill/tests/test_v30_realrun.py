"""Defects found by the first real end-to-end run (Birthday Madrigals scan, Audiveris 5.11.0, 2026-12-04).
Both made every page of the 600 dpi scan come back without a result:
- Audiveris refuses images over 20 Mpx ("Too large image: 34,811,337 pixels ... Sheet ignored"); render.py
  --dpi auto renders a 630 ppi scan at 600 dpi = 35 Mpx per A4 page.
- '-export -save' stored the book and then failed to load it back for the export on some pages
  (UnmarshalException); '-transcribe -export' in one run does not reload it."""
import os, stat, sys, tempfile
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import omr   # noqa: E402


def _fake_engine(d):
    exe = os.path.join(d, 'fake-audiveris')
    with open(exe, 'w') as f:
        f.write('#!/bin/sh\necho "$@" > "%s/args.txt"\n' % d)
    os.chmod(exe, os.stat(exe).st_mode | stat.S_IEXEC)
    return exe


def _args(size):
    with tempfile.TemporaryDirectory() as d:
        img = os.path.join(d, 'p-001.png')
        Image.new('1', size, 1).save(img)
        omr.run_page('audiveris', _fake_engine(d), img, os.path.join(d, 'out'), 60)
        return open(os.path.join(d, 'args.txt')).read().split()


def test_large_page_raises_the_engine_pixel_limit():
    a = _args((4961, 7017))                                  # A4 at 600 dpi
    k = a.index('-constant')
    assert a[k + 1] == 'org.audiveris.omr.step.LoadStep.maxPixelCount=%d' % (4961 * 7017 + 1)
    assert a.index('-constant') < a.index('--')


def test_small_page_keeps_the_default_limit():
    assert '-constant' not in _args((2480, 3508))           # A4 at 300 dpi = 8.7 Mpx


def test_transcribe_and_export_in_one_run():
    a = _args((100, 100))
    assert '-transcribe' in a and '-export' in a and '-save' not in a


# ----------------------------------------------------------------------------- plan scope: names vs ids
import plan as PL   # noqa: E402


def test_plan_names_parts_as_the_user_did_and_exporters_pass_ids():
    # answers: {"parts": ["S", "A", "T", "Bar", "B", "Pno"]}; the exporter asks for P1..P5 (S..B)
    d = dict(kind='names', parts=['S', 'A', 'T', 'Bar', 'B', 'Pno'], measures='all', release='checked')
    names = {'P1': 'S', 'P2': 'A', 'P3': 'T', 'P4': 'Bar', 'P5': 'B', 'P6': 'Pno', 'P7': 'Db'}
    assert PL.covers(d, ['P1', 'P2', 'P3', 'P4', 'P5'], None, names)
    assert not PL.covers(d, ['P7'], None, names)               # the double bass was not planned
    assert PL.covers(d, ['S', 'Pno'], None)                    # names still work without the map


# ----------------------------------------------------------------------------- lyrics: ties added after detect
from test_v22_tryerror import lyric_job, tied_score, run, SCRIPTS   # noqa: E402
import json   # noqa: E402


def test_by_notes_skips_tied_into_EVENTS_as_detect_stores_them(tmp_path):
    """detect writes the line's notes as EVENT ids; set compared them with NOTE ids, so the tie skip never fired.
    On the real run a tie added after detect (bar 67-68 S, 'Spring' melisma) left the tied-into whole note in
    the line and the typed '’cos the sun shines.' was refused as 4 of 5 notes."""
    sc, nx = tied_score()
    ev_ids = [nid.rsplit('.n', 1)[0] for _, nid in nx]
    jp, lp = lyric_job(tmp_path, sc, [(x, e) for (x, _), e in zip(nx, ev_ids)])
    r = run(os.path.join(SCRIPTS, 'lyrics.py'), 'set', str(jp), 'P1|3|s0', 'love the', '--by-notes', '--lyrics', 'lyr.json')
    assert r.returncode == 0, r.stdout + r.stderr
    syl = json.loads(lp.read_text())['P1|3|s0']['syllables']
    assert [(s['text'], s['note']) for s in syl] == [('love', ev_ids[0]), ('the', ev_ids[2])]


def test_text_gate_accepts_tied_into_note_left_in_the_line_without_a_syllable(tmp_path):
    """detect lists every event under the line; a tie added afterwards leaves the tied-into event in the line's
    note list. v2.3 blocked the whole text copy on that (E_LYRICS_ALIGNMENT on P1|12|s0 and P5|4|s1 of the real
    run) although set --by-notes had correctly kept every syllable off it. Only a SYLLABLE on a tied-into note is
    misaligned."""
    import textqa
    sc, nx = tied_score()
    ev_ids = [nid.rsplit('.n', 1)[0] for _, nid in nx]
    jp, lp = lyric_job(tmp_path, sc, [(x, e) for (x, _), e in zip(nx, ev_ids)])
    r = run(os.path.join(SCRIPTS, 'lyrics.py'), 'set', str(jp), 'P1|3|s0', 'love the', '--by-notes', '--lyrics', 'lyr.json')
    assert r.returncode == 0, r.stdout + r.stderr
    lyr = json.loads(lp.read_text())
    spec = dict(ipa=False, translation=False)
    codes = [b['code'] for b in textqa.text_blockers(sc, ['P1'], None, lyr, None, spec, None)]
    assert 'E_LYRICS_ALIGNMENT' not in codes, codes
    lyr['P1|3|s0']['syllables'][1]['note'] = ev_ids[1]        # a syllable ON the tied-into note is still caught
    codes = [b['code'] for b in textqa.text_blockers(sc, ['P1'], None, lyr, None, spec, None)]
    assert 'E_LYRICS_ALIGNMENT' in codes, codes


def test_text_phrases_keep_a_word_hyphenated_across_systems_in_its_own_part(tmp_path):
    """lyrics.py text walked the lines in file order (parts interleaved per page), so 'a-' at the end of the
    bass's system was glued to the NEXT PART's first word: the real run produced phrases 'aWith a hey ...' and
    'aIn Springtime,' (phonetics.py had this fix since 2.2, the phrase splitter not). Hyphenated words are shown
    with their hyphens ('ding-a-ding', not 'dingading') so the translator reads the printed word."""
    work = tmp_path / 'work'
    work.mkdir()
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='x.pdf', work=str(work))))
    lyr = {'P5|6|s1': dict(page=6, s=20, band=[0, 1], syllables=[dict(x=1, text='ding', hy=False),
                                                                  dict(x=2, text='a', hy=True)]),
           'P1|7|s0': dict(page=7, s=20, band=[0, 1], syllables=[dict(x=1, text='With', hy=False)]),
           'P5|7|s0': dict(page=7, s=20, band=[0, 1], syllables=[dict(x=1, text='ding,', hy=False)])}
    (work / 'l.json').write_text(json.dumps(lyr))
    r = run(os.path.join(SCRIPTS, 'lyrics.py'), 'text', str(tmp_path / 'job.json'), '--lyrics', 'l.json',
            '--target', 'zh-TW')
    assert r.returncode == 0, r.stdout + r.stderr
    ph = {p['anchor']: p['text'] for p in json.loads((work / 'translation.json').read_text())['phrases']}
    assert ph == {'P5|6|s1#0': 'ding a-ding,', 'P1|7|s0#0': 'With'}, ph


def test_translation_gate_accepts_phrases_from_lyrics_text_incl_a_word_over_the_system_break(tmp_path):
    """the gate rebuilt each phrase's source per line without hyphens, so every phrase written by lyrics.py text
    ('lov-ers', and 'ding a-ding,' running into the next system) was called stale (93 on the real run) and the
    line starting with '-ding,' was 'uncovered'. A phrase may finish its last word on the same part's next line."""
    import textqa
    lyr = {'P5|6|s1': dict(page=6, s=20, band=[0, 1], syllables=[dict(x=1, text='lov', hy=True), dict(x=2, text='ers', hy=False),
                                                                  dict(x=3, text='a', hy=True)]),
           'P1|7|s0': dict(page=7, s=20, band=[0, 1], syllables=[dict(x=1, text='With', hy=False)]),
           'P5|7|s0': dict(page=7, s=20, band=[0, 1], syllables=[dict(x=1, text='ding,', hy=False)])}
    tr = dict(phrases=[dict(anchor='P5|6|s1#0', text='lov-ers a-ding,', translation='x'),
                       dict(anchor='P1|7|s0#0', text='With', translation='y')])
    codes = [b['message'] for b in textqa.translation_blockers(lyr, tr, set(lyr))]
    assert codes == [], codes
    lyr['P5|7|s0']['syllables'][0]['text'] = 'dong,'                  # the continuation changed -> stale
    codes = [b['code'] for b in textqa.translation_blockers(lyr, tr, set(lyr))]
    assert codes == ['E_TRANSLATION_STALE'], codes


def test_release_without_a_score_object_still_maps_part_ids_to_the_plans_names(tmp_path):
    """guide.py calls preflight(None): the id->name map came from the score object only, so the planned guide
    for S..B was refused E_PLAN_SCOPE on the real run (the same defect as the exporters', one path later)."""
    import release as REL, score as S
    from test_v22_tryerror import tied_score
    sc, _ = tied_score()
    sc['parts'][0]['name'] = 'S'
    root = tmp_path; (root / 'work').mkdir()
    S.save(sc, str(root / 'work' / 'score.json'))
    job = dict(pdf=str(root / 'x.pdf'), work=str(root / 'work'), _path=str(root / 'job.json'))
    r = REL.Release(str(root), job, 'guide', [str(root / 'g.pdf')], parts=['P1'], level='final', kind='guide')
    assert r._part_names().get('P1') == 'S'


def test_tiecheck_items_on_untied_notes_are_not_misattributed(tmp_path):
    """tiecheck looks at every arc, so it also reports notes WITHOUT a tie (an arc there would be a missed tie);
    the gate counted those as items 'about another score' - on the real run 290 of 490 items, blocking the MIDI
    of a fully reviewed choir score. Only notes that are not in the score are foreign."""
    from test_v30_p0 import clean_pdf_job, build
    import qa as Q
    root, sc = clean_pdf_job(tmp_path)
    p = root / 'work' / 'checks' / 'tiecheck.json'
    rep = json.load(open(p))
    plain = next(n['id'] for e in sc['events'] for n in e['notes'] if not n.get('tie'))
    rep['items'].append(Q.item('tiecheck', 'PASS', note=plain))
    json.dump(rep, open(p, 'w'))
    r = build(root, root / 'out' / 'a.mid')
    assert 'E_CHECK_MISATTRIBUTED' not in r.stdout, r.stdout
    rep['items'].append(Q.item('tiecheck', 'PASS', note='P9.m0.s1.v1.o0.n0'))      # still caught
    json.dump(rep, open(p, 'w'))
    assert 'E_CHECK_MISATTRIBUTED' in build(root, root / 'out' / 'b.mid').stdout


def test_audio_named_like_its_midi_does_not_overwrite_the_midi_manifest(tmp_path):
    """midi.py build x.mid then midi.py audio x.mid x.mp3: both releases wrote x.manifest.json, the audio's
    replaced the MIDI's and the MIDI release (and through it every audio made from it) became STALE."""
    import release as REL
    root = tmp_path; (root / 'work').mkdir(); (root / 'out').mkdir()
    job = dict(pdf=str(root / 'x.pdf'), work=str(root / 'work'), _path=str(root / 'job.json'))

    def rel_one(kind, name):
        R = REL.Release(str(root), job, kind, [str(root / 'out' / name)], level='final', kind=kind)
        with R:
            R.gate = dict(ok=True, blockers=[])
            open(R.candidate(str(root / 'out' / name)), 'w').write(kind)
            R.verified(str(root / 'out' / name), True, {})
            return R.commit(dict(kind=kind))
    rel_one('midi', 'x.mid')
    rel_one('audio', 'x.mp3')
    st = {r['kind']: r for r in REL.load_index(str(root))['records']}
    assert st['midi']['manifest'] != st['audio']['manifest']
    assert json.load(open(root / st['midi']['manifest']))['kind'] == 'midi'


def test_formal_musicxml_carries_the_reviewed_lyrics_not_the_omr_text(tmp_path):
    """the formal MusicXML wrote score.json's lyrics, i.e. Audiveris' OCR ('D00', 'h0>'), although every line had
    been retyped and reviewed in lyrics_final.json. The export takes the reviewed lines (syllabic from the hyphens,
    by event or note id) and never ships unreviewed OMR text."""
    import score as S
    sc, nx = tied_score()                       # C3 (tie start) - C3 (tie stop) - D3
    ev = [nid.rsplit('.n', 1)[0] for _, nid in nx]
    for e in sc['events']:
        e['lyrics'] = [dict(verse=1, text='D00', syllabic='single')]
    lyr = {'P1|3|s0': dict(page=3, syllables=[dict(text='lov', hy=True, note=ev[0], status='checked'),
                                               dict(text='ers', hy=False, note=nx[2][1], status='checked')])}
    out = S.with_reviewed_lyrics(sc, lyr)
    got = {e['id']: e['lyrics'] for e in out['events']}
    assert got[ev[0]] == [dict(verse=1, text='lov', syllabic='begin')]
    assert got[ev[1]] == []                                   # the tied-into note: no OCR leftovers
    assert got[ev[2]] == [dict(verse=1, text='ers', syllabic='end')]
