"""OCR readings are kept under everything they depend on (common.ocr_key): the pixels tesseract is given, the
language, its parameters, the folder of its language files, its version. A reading is made again where one of them
changes and taken from work/ocr where none does. No tesseract is run: a stand-in counts the calls."""
import json, os, sys, types
import numpy as np
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import common, voices, lyric_text  # noqa: E402
import lyrics_detect as LD  # noqa: E402

TSV = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n' \
      '5\t1\t1\t1\t1\t1\t10\t10\t20\t10\t90\tSoprano\n'


@pytest.fixture
def calls(monkeypatch):
    got = []
    monkeypatch.setattr(common, 'tesseract_version', lambda: 'tesseract 5.5.0')
    monkeypatch.delenv('TESSDATA_PREFIX', raising=False)

    def run(cmd, input=None, capture_output=True, **k):
        got.append(cmd)
        out = TSV if 'tsv' in cmd else 'S\n'
        return types.SimpleNamespace(stdout=out.encode(), stderr=b'', returncode=0)
    monkeypatch.setattr(voices.subprocess, 'run', run)
    return got


def page(tmp_path, dark=0):
    import cv2
    img = np.full((200, 300), 255, np.uint8)
    img[50:60, 40:80] = dark
    p = str(tmp_path / 'p-001.png'); cv2.imwrite(p, img)
    return p


def test_the_same_page_read_twice_is_read_once(tmp_path, calls):
    p, c = page(tmp_path), str(tmp_path / 'ocr' / 'p-001.eng.json')
    first = voices.ocr_words(p, 'eng', cache=c)
    assert voices.ocr_words(p, 'eng', cache=c) == first and len(calls) == 1


def test_a_page_whose_pixels_changed_is_read_again(tmp_path, calls):
    c = str(tmp_path / 'ocr' / 'p-001.eng.json')
    voices.ocr_words(page(tmp_path), 'eng', cache=c)
    voices.ocr_words(page(tmp_path, dark=60), 'eng', cache=c)        # same file name, other pixels
    assert len(calls) == 2


def test_another_language_folder_or_version_reads_again(tmp_path, calls, monkeypatch):
    p, c = page(tmp_path), str(tmp_path / 'ocr' / 'p-001.eng.json')
    voices.ocr_words(p, 'eng', cache=c)
    voices.ocr_words(p, 'eng+lat', cache=c)
    monkeypatch.setenv('TESSDATA_PREFIX', str(tmp_path / 'tessdata'))
    voices.ocr_words(p, 'eng+lat', cache=c)
    monkeypatch.setattr(common, 'tesseract_version', lambda: 'tesseract 5.5.6')
    voices.ocr_words(p, 'eng+lat', cache=c)
    assert len(calls) == 4


def test_a_cache_of_the_old_form_is_read_again(tmp_path, calls):
    p, c = page(tmp_path), tmp_path / 'ocr' / 'p-001.eng.json'
    c.parent.mkdir(); c.write_text(json.dumps([['Alto', 90, 0, 0, 1, 1]]))         # a list: no key to check
    assert voices.ocr_words(p, 'eng', cache=str(c))[0][0] == 'Soprano' and len(calls) == 1


def staff(x0):
    return dict(top=100, bottom=140, x0=x0, spacing=10)


def test_a_margin_is_read_again_where_the_staff_moved(calls):
    # 007 p5: the name of a staff was kept under page.system.staff, read when the staff began further right; the
    # staff moved and the old reading (none) stayed
    gray = np.full((300, 400), 255, np.uint8)
    gray[110:130, 150:162] = 0                                       # a letter left of the staff
    kept = {}
    assert voices.margin_name(gray, staff(250), 'eng', kept) == 'S'
    assert voices.margin_name(gray, staff(250), 'eng', kept) == 'S' and len(calls) == 1
    voices.margin_name(gray, staff(240), 'eng', kept)
    assert len(calls) == 2


def test_a_lyric_line_is_read_again_where_its_pixels_changed(tmp_path, monkeypatch):
    import test_lyric_text as T
    job = T.job_with_page(tmp_path, 'raster')
    monkeypatch.setattr(LD, 'text_bands', lambda b, st, next_top=None: [(150, 170)])
    monkeypatch.setattr(common, 'tesseract_version', lambda: 'tesseract 5.5.0')
    n = []
    ocr = lambda gray, x0, x1, yt, yb, s, lang: n.append(1) or [T.syl('la', 110, 130)]
    recs = [dict(sid='p1.s0.st0', page=1, x0=100, x1=380, s=10, segs=[[100, 100, 10], [380, 100, 10]])]
    lyric_text.read(job, recs, 'eng', ocr=ocr); lyric_text.read(job, recs, 'eng', ocr=ocr)
    assert len(n) == 1
    from PIL import Image
    pg = os.path.join(job['work'], 'pages', 'p-001.png')
    a = np.array(Image.open(pg).convert('L')); a[155:165, 200:220] = 0; Image.fromarray(a).save(pg)
    lyric_text.read(job, recs, 'eng', ocr=ocr)
    assert len(n) == 2
