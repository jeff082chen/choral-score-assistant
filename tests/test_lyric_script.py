"""pipeline/lyric_script.py: the script of the sung words, asked of tesseract (osd) once for all the lyric strips"""
import io, json, os, sys

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import lyric_script as LS, lyrics_detect as LD, ocr  # noqa: E402


def job(tmp_path, pages=(1,)):
    work = tmp_path / 'work'; (work / 'pages').mkdir(parents=True)
    for p in pages:
        g = np.full((600, 400), 255, np.uint8); g[150:170, 100:380] = p        # the line under the staff at 100
        Image.fromarray(g).save(work / 'pages' / f'p-{p:03d}.png')
    (work / 'page_info.json').write_text(json.dumps({str(p): dict(kind='raster') for p in pages}))
    return dict(work=str(work), pdf='x.pdf')


def rec(p, top=100):
    return dict(sid=f'p{p}.s0.st0', page=p, x0=100, x1=380, s=10, segs=[[100, top, 10], [380, top, 10]])


def test_the_first_line_under_every_sung_staff_is_read_in_one_image(tmp_path, monkeypatch):
    monkeypatch.setattr(LD, 'text_bands', lambda b, st, next_top=None: [(150, 170), (180, 200)] if st['top'](200) < 300 else [])
    asked = []
    monkeypatch.setattr(ocr, 'script_of', lambda png, who: asked.append(np.array(Image.open(io.BytesIO(png)))) or ('Han', 1.5))
    got = LS.detect(job(tmp_path, (1, 2)), [rec(2), rec(1), rec(1, 400)])     # the third staff has no line under it
    assert got == dict(script='han', osd='Han', confidence=1.5, strips=2)
    h = 20 + 2 * 4                                                             # the line and its padding (band_crop)
    im, = asked
    assert im.shape == (2 * (h + LS.GAP), 280)
    assert [int(im[k * (h + LS.GAP) + 4:k * (h + LS.GAP) + 24].max()) for k in (0, 1)] == [1, 2]    # page 1, then page 2
    assert (im[h:h + LS.GAP] == 255).all()


@pytest.mark.parametrize('said, script', [('Latin', 'latin'), ('HanT', 'han'), ('Japanese', 'japanese'), ('Katakana', 'japanese'),
                                          ('Hangul', 'hangul'), ('Cyrillic', None), ('Greek', None), (None, None)])
def test_only_the_four_scripts_are_an_answer(tmp_path, monkeypatch, said, script):
    monkeypatch.setattr(LD, 'text_bands', lambda *a: [(150, 170)])
    monkeypatch.setattr(ocr, 'script_of', lambda png, who: (said, 0.1 if said else None))
    got = LS.detect(job(tmp_path), [rec(1)])
    assert got['script'] == script and got['osd'] == said and got['strips'] == 1
    assert script is None or script in LS.LANG


def test_a_piece_without_a_line_of_words_is_not_asked_about(tmp_path, monkeypatch):
    monkeypatch.setattr(LD, 'text_bands', lambda *a: [])
    monkeypatch.setattr(ocr, 'script_of', lambda *a: 1 / 0)
    assert LS.detect(job(tmp_path), [rec(1)]) == dict(script=None, osd=None, confidence=None, strips=0)
    assert LS.detect(job(tmp_path / 'b'), [])['strips'] == 0


def test_strips_too_tall_together_are_thinned_out_over_the_whole_piece():
    crops = [np.full((LS.TALLEST // 6, 3), k, np.uint8) for k in range(10)]
    im, n = LS.stacked(crops)
    assert n == 5 and im.shape[0] <= LS.TALLEST and sorted(set(im[:, 0].tolist())) == [0, 2, 4, 6, 8, 255]


def test_what_tesseract_says_of_an_image_without_words_is_no_failure(monkeypatch):
    class R:
        returncode, stdout, stderr = 1, b'', b'Too few characters. Skipping this page\nError during processing.\n'
    monkeypatch.setattr(ocr, 'installed', lambda: ['eng', 'osd'])
    monkeypatch.setattr(ocr.shutil, 'which', lambda x: x)
    monkeypatch.setattr(ocr.subprocess, 'run', lambda *a, **k: R())
    assert ocr.script_of(b'', 'test') == (None, None)
    R.stderr = b'Error in pixReadMemStream\n'
    with pytest.raises(SystemExit):
        ocr.script_of(b'', 'test')
    R.returncode, R.stdout = 0, b'Page number: 0\nOrientation in degrees: 0\nScript: Han\nScript confidence: 0.67\n'
    assert ocr.script_of(b'', 'test') == ('Han', 0.67)
    monkeypatch.setattr(ocr, 'installed', lambda: ['eng'])
    assert ocr.script_of(b'', 'test') is None


def test_the_command_says_one_line_a_job(tmp_path, monkeypatch, capsys):
    job(tmp_path); (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='x.pdf', work='work')))
    (tmp_path / 'work' / 'voices.json').write_text(json.dumps(dict(systems=[])))
    monkeypatch.setattr(LS.BAR, 'fusion', lambda w: dict(systems=[]))
    monkeypatch.setattr(sys, 'argv', ['lyric_script.py', str(tmp_path / 'job.json')])
    for got, line in ((dict(script=None, osd='Cyrillic', confidence=0.9, strips=3), 'undecided\tCyrillic\t0.9\t3'),
                      (dict(script=None, osd=None, confidence=None, strips=0), 'no words\t-\t-\t0'),
                      (dict(script='han', osd='Han', confidence=2.0, strips=3), 'han\tHan\t2.0\t3')):
        monkeypatch.setattr(LS, 'detect', lambda *a: got)
        with pytest.raises(SystemExit) as e:
            LS.main()
        assert e.value.code == 0 and capsys.readouterr().out == f'{tmp_path}\t{line}\n'


def test_without_the_osd_file_the_command_says_so_and_fails(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(LD, 'text_bands', lambda *a: [(150, 170)])
    monkeypatch.setattr(ocr, 'script_of', lambda *a: None)
    assert LS.detect(job(tmp_path), [rec(1)]) is None
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='x.pdf', work='work')))
    (tmp_path / 'work' / 'voices.json').write_text(json.dumps(dict(systems=[])))
    monkeypatch.setattr(LS.BAR, 'fusion', lambda w: dict(systems=[]))
    monkeypatch.setattr(LS.lyric_text, 'staff_records', lambda *a: [rec(1)])
    monkeypatch.setattr(sys, 'argv', ['lyric_script.py', str(tmp_path / 'job.json')])
    with pytest.raises(SystemExit) as e:
        LS.main()
    assert e.value.code == 1 and 'no osd file' in capsys.readouterr().out
