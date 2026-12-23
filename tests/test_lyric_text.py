"""pipeline/lyric_text.py: which staves carry lyrics, the one reading of the lyric text, and the word starts
slur-new-word keeps (those the lyric text has a syllable at)"""
import json, os, sys
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import lyric_text  # noqa: E402
import lyrics_detect as LD  # noqa: E402


def test_a_sung_staff_is_a_voice_with_a_name():
    assert lyric_text.sung_staff(dict(role='voice', voices=['S']))
    assert not lyric_text.sung_staff(dict(role='voice', voices=[]))
    assert not lyric_text.sung_staff(dict(role='keyboard', voices=[]))
    assert not lyric_text.sung_staff(dict(role='instrument', voices=['Vln']))


def test_only_sung_staves_are_read():
    s = dict(page=2, system=1, extents=[[100, 900]],
             staves=[dict(x0=100, top=200, spacing=20), dict(x0=100, top=400, spacing=20), dict(x0=100, top=600, spacing=20)])
    roles = [[dict(role='voice', voices=['S']), dict(role='keyboard', voices=[]), dict(role='voice', voices=['B'])]]
    recs = lyric_text.staff_records([s], roles)
    assert [r['sid'] for r in recs] == ['p2.s1.st0', 'p2.s1.st2']
    assert recs[1]['segs'] == [[100, 600, 20], [900, 600, 20]] and recs[1]['part'] == 'B'


def syl(text, x0, x1):
    return dict(text=text, x0=x0, x1=x1, x=(x0 + x1) // 2)


def test_a_word_start_stays_where_the_lyric_text_has_a_syllable():
    # 079 p19: the page OCR read an extender line as a word at 2281; the lyric text has nothing there
    assert lyric_text.starts_read([syl('me', 1290, 1340)], [1299, 2281], 20) == [1299]


def test_the_syllable_covers_the_word_from_a_spacing_before_to_half_a_spacing_after():
    assert lyric_text.starts_read([syl('la', 100, 140)], [80, 79, 150, 151], 20) == [80, 150]


def test_a_syllable_without_a_letter_is_not_a_word():
    # a text layer draws an extender with a glyph of the private area (063, 075, 112)
    for t in ('\ue0a4', '-', '...', ',-..,', '12'):
        assert lyric_text.starts_read([syl(t, 100, 140)], [110], 20) == []
    assert lyric_text.starts_read([syl('望', 100, 140)], [110], 20) == [110]


def job_with_page(tmp_path, kind):
    work = tmp_path / 'work'
    (work / 'pages').mkdir(parents=True)
    Image.fromarray(np.full((300, 400), 255, np.uint8)).save(work / 'pages' / 'p-001.png')
    (work / 'page_info.json').write_text(json.dumps({'1': dict(kind=kind)}))
    return dict(work=str(work), pdf='x.pdf')


def test_a_page_of_pixels_reads_the_first_line_once_and_keeps_it(tmp_path, monkeypatch):
    job = job_with_page(tmp_path, 'raster')
    monkeypatch.setattr(LD, 'text_bands', lambda b, st, next_top=None: [(150, 170), (180, 200)])
    calls = []
    ocr = lambda gray, x0, x1, yt, yb, s, lang: calls.append((yt, yb, lang)) or [syl('la', 110, 130)]
    recs = [dict(sid='p1.s0.st0', page=1, x0=100, x1=380, s=10, segs=[[100, 100, 10], [380, 100, 10]])]
    got = lyric_text.read(job, recs, 'eng', ocr=ocr)['p1.s0.st0']
    assert got['bands'] == [[150, 170], [180, 200]] and got['lines'] == [[syl('la', 110, 130)], None] and got['lang'] == 'eng'
    assert calls == [(150, 170, 'eng')]                        # the second line is not read: one more OCR call
    lyric_text.read(job, recs, 'eng', ocr=ocr)
    assert len(calls) == 1                                     # the second reading comes from work/ocr


def lines_found(monkeypatch, *bands):
    monkeypatch.setattr(LD, 'text_bands', lambda b, st, next_top=None: list(bands))
    return [dict(sid='p1.s0.st0', page=1, x0=100, x1=380, s=20, segs=[[100, 100, 20], [380, 100, 20]])]


def test_a_low_line_over_another_is_passed_over_and_said(tmp_path, monkeypatch):
    """notes on ledger lines or a curve between the staff and the lyrics: the lyrics are read, on the line under it"""
    job = job_with_page(tmp_path, 'raster')
    recs = lines_found(monkeypatch, (190, 207), (220, 250))                 # 0.85 spacings, and a line of words
    got = lyric_text.read(job, recs, 'eng', ocr=lambda g, x0, x1, yt, yb, s, lang: [syl(f'at {yt}', 110, 130)])['p1.s0.st0']
    assert got['bands'] == [[220, 250]] and got['lines'] == [[syl('at 220', 110, 130)]] and got['passed_over'] == [190, 207]
    fused = dict(systems=[dict(page=1, system=0, ncol=4, staves=[dict(spacing=20)]),
                          dict(page=1, system=1, ncol=3, staves=[dict(spacing=20, lyric_text=got)])])
    voices = dict(systems=[dict(staves=[dict(role='voice', voices=['S'])])] * 2)
    said, = lyric_text.said_passed_over(fused, voices)
    assert said.startswith('- bars 5-7 S (page 1, system 2): ') and '(0.85 staff spacings)' in said


def test_a_low_line_with_none_under_it_is_read(tmp_path, monkeypatch):
    """a small word, a hum: however low the only line is, it is not thrown away"""
    job = job_with_page(tmp_path, 'raster')
    recs = lines_found(monkeypatch, (190, 207))
    got = lyric_text.read(job, recs, 'eng', ocr=lambda *a: [syl('m', 110, 130)])['p1.s0.st0']
    assert got == dict(bands=[[190, 207]], lines=[[syl('m', 110, 130)]], lang='eng')


def test_known_a_low_line_of_one_real_word_over_another_line_is_passed_over_too(tmp_path, monkeypatch):
    """KNOWN, not wanted: a line of one small character, its romanisation on the line under it. The character is lost,
    the romanisation is read as the lyrics, and all that is left of it is what the report says"""
    job = job_with_page(tmp_path, 'raster')
    recs = lines_found(monkeypatch, (190, 207), (220, 237))
    words = {190: '山', 220: 'san'}
    got = lyric_text.read(job, recs, 'eng', ocr=lambda g, x0, x1, yt, yb, s, lang: [syl(words[yt], 110, 130)])['p1.s0.st0']
    assert [t['text'] for t in got['lines'][0]] == ['san'] and got['passed_over'] == [190, 207]
    fused = dict(systems=[dict(page=1, system=0, ncol=4, staves=[dict(spacing=20, lyric_text=got)])])
    said, = lyric_text.said_passed_over(fused, dict(systems=[dict(staves=[dict(role='voice', voices=['S'])])]))
    assert 'the first text line under the staff is lower than a line of lyrics usually is' in said and 'the line under it was read' in said


def test_only_the_first_line_is_passed_over_and_only_under_the_height():
    st = dict(s=18, x0=0, x1=100)
    assert LD.lyric_lines([(0, 15), (40, 55), (80, 120)], st, []) == ([(40, 55), (80, 120)], (0, 15))
    assert LD.lyric_lines([(0, 16), (40, 80)], st, []) == ([(0, 16), (40, 80)], None)          # as low as the measured lines are, not lower
    assert LD.lyric_lines([], st, []) == ([], None)


def test_a_low_line_the_text_layer_has_words_on_is_read(tmp_path, monkeypatch):
    """the text layer says there are words: the height is no evidence against them"""
    job = job_with_page(tmp_path, 'vector')
    recs = lines_found(monkeypatch, (190, 207), (220, 250))
    word = lambda y, text: dict(x0=110, x1=130, y0=y, y1=y + 15, text=text)
    layer = lambda *w: monkeypatch.setattr(LD, 'pdf_words', lambda job, p, info: list(w))
    read = lambda: lyric_text.read(job, recs, 'eng', ocr=lambda *a: 1 / 0)['p1.s0.st0']
    layer(word(191, 'a'), word(227, 'mp'))
    got = read()
    assert got['bands'] == [[190, 207], [220, 250]] and 'passed_over' not in got
    assert [[t['text'] for t in line] for line in got['lines']] == [['a'], ['mp']]
    for none in ([], [word(191, '3')], [word(191, '\ue4c1')]):                # nothing there, a triplet's digit, a sign of a music font
        layer(word(227, 'dla'), *none)
        got = read()
        assert got['bands'] == [[220, 250]] and got['passed_over'] == [190, 207], none
    import argparse
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='x.pdf', work='work')))      # the lyrics step, where it reads for itself
    (tmp_path / 'work' / 'notes.json').write_text(json.dumps([dict(recs[0], part='S', notes=[dict(id='n', x=120.0)])]))
    a = argparse.Namespace(job=str(tmp_path / 'job.json'), notes='notes.json', parts='', pages='', lang='eng', verse=0,
                           source='auto', roman_band=None, roman_lang='vie', out='out.json')
    for text, band in (('a', [190, 207]), ('3', [220, 250])):
        layer(word(191, text), word(227, 'dla'))
        LD.cmd_detect(a)
        assert json.load(open(tmp_path / 'work' / 'out.json'))['p1.s0.st0']['band'] == band


def test_with_the_rule_off_the_first_line_is_read_as_before(monkeypatch):
    import rules
    monkeypatch.setattr(rules, 'SKIP', {'low-line'})
    assert LD.lyric_lines([(0, 15), (40, 80)], dict(s=18, x0=0, x1=100), []) == ([(0, 15), (40, 80)], None)


def test_a_page_with_a_text_layer_reads_every_line_from_it(tmp_path, monkeypatch):
    job = job_with_page(tmp_path, 'vector')
    monkeypatch.setattr(LD, 'text_bands', lambda b, st, next_top=None: [(150, 170), (180, 200)])
    monkeypatch.setattr(LD, 'pdf_words', lambda job, p, info: [dict(x0=110, x1=130, y0=152, y1=168, text='la'),
                                                               dict(x0=110, x1=130, y0=182, y1=198, text='lo')])
    recs = [dict(sid='p1.s0.st0', page=1, x0=100, x1=380, s=10, segs=[[100, 100, 10], [380, 100, 10]])]
    got = lyric_text.read(job, recs, 'eng', ocr=lambda *a: 1 / 0)['p1.s0.st0']
    assert [[t['text'] for t in line] for line in got['lines']] == [['la'], ['lo']]


def test_the_lyrics_step_takes_the_text_fuse_read(tmp_path, monkeypatch):
    import argparse
    job = job_with_page(tmp_path, 'raster')
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='x.pdf', work='work')))
    read = dict(bands=[[150, 170]], lines=[[dict(syl('la', 110, 130), status='ocr')]], lang='eng')
    rec = dict(sid='p1.s0.st0', part='S', page=1, x0=100, x1=380, s=10, segs=[[100, 100, 10], [380, 100, 10]],
               notes=[dict(id='p1.s0.st0.b0.e0', x=120.0)], read=read)
    (tmp_path / 'work' / 'notes.json').write_text(json.dumps([rec]))
    monkeypatch.setattr(LD, 'ocr_band', lambda *a: 1 / 0)
    monkeypatch.setattr(LD, 'text_bands', lambda *a, **k: 1 / 0)
    a = argparse.Namespace(job=str(tmp_path / 'job.json'), notes='notes.json', parts='', pages='', lang='eng', verse=0,
                           source='auto', roman_band=None, roman_lang='vie', out='out.json')
    LD.cmd_detect(a)
    got = json.load(open(tmp_path / 'work' / 'out.json'))['p1.s0.st0']
    assert got['band'] == [150, 170] and [t['text'] for t in got['syllables']] == ['la']
    assert got['syllables'][0]['note'] == 'p1.s0.st0.b0.e0'
    a.lang = 'chi_tra'                                     # read in another language: read again, here by OCR
    monkeypatch.setattr(LD, 'text_bands', lambda *a, **k: [(150, 170)])
    monkeypatch.setattr(LD, 'ocr_band', lambda *a: [dict(syl('啦', 110, 130), status='ocr')])
    LD.cmd_detect(a)
    assert [t['text'] for t in json.load(open(tmp_path / 'work' / 'out.json'))['p1.s0.st0']['syllables']] == ['啦']
    monkeypatch.setattr(LD, 'text_bands', lambda *a, **k: [(150, 158), (170, 190)])       # and by the same choice of line
    LD.cmd_detect(a)
    assert json.load(open(tmp_path / 'work' / 'out.json'))['p1.s0.st0']['band'] == [170, 190]
