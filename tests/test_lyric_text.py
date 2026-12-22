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


def test_the_lines_of_a_staff_end_at_the_next_sung_staff(monkeypatch):
    monkeypatch.setattr(LD, 'text_bands', lambda b, st, next_top=None: next_top)
    st = lambda y: dict(x0=100, x1=380, s=10, top=lambda x: y, bot=lambda x: y + 40)
    assert [n for _, n in lyric_text.page_lines(None, [st(100), st(500), st(300)])] == [300, None, 500]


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
