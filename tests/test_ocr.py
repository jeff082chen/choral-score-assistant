"""tesseract is called one way (ocr.py): not there, or failing, stops the step and says why, never an empty text; a
language pack asked for and not installed leaves the text unread (None), says so, and keeps nothing for it. The
other steps' programs say what is missing too (pdftoppm, a font). tesseract is faked on a PATH of its own."""
import os, stat, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import ocr  # noqa: E402


def fake(bin_dir, langs=('eng', 'osd'), code=0, out='text\n', err=''):
    """a tesseract that lists langs, writes out (stdout) and err and ends with code, and notes each call"""
    p = bin_dir / 'tesseract'
    p.write_text(f"#!{sys.executable}\nimport sys\na = sys.argv[1:]\nopen({str(bin_dir / 'calls')!r}, 'a').write(' '.join(a) + '\\n')\n"
                 f"if a[-1:] == ['--list-langs']:\n    print('List of available languages in \"/x/tessdata/\" ({len(langs)}):')\n"
                 f"    print('\\n'.join({list(langs)!r}))\n    sys.exit(0)\n"
                 f"sys.stdin.buffer.read()\nsys.stdout.write({out!r})\nsys.stderr.write({err!r})\nsys.exit({code})\n")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def path(tmp_path, monkeypatch):
    b = tmp_path / 'bin'
    b.mkdir()
    monkeypatch.setenv('PATH', str(b))
    monkeypatch.delenv('CSA_TESSDATA', raising=False)
    monkeypatch.setattr(ocr, '_LANGS', {})
    monkeypatch.setattr(ocr, '_SAID', set())
    return b


def calls(b):
    return (b / 'calls').read_text().splitlines() if (b / 'calls').exists() else []


def test_tesseract_not_there_stops_the_step(path, capsys):
    with pytest.raises(SystemExit):
        ocr.tesseract(['stdin', 'stdout', '-l', 'eng'], 'voices.py (x)', b'png')
    assert 'voices.py (x): tesseract not found' in capsys.readouterr().err


def test_tesseract_failing_stops_the_step_with_its_code_and_last_line(path, capsys):
    fake(path, code=1, err='Tesseract Open Source OCR Engine\nError during processing.\n')
    with pytest.raises(SystemExit):
        ocr.tesseract(['stdin', 'stdout', '-l', 'eng'], 'segment.py (a title)', b'png')
    assert 'segment.py (a title): tesseract failed (1): Error during processing.' in capsys.readouterr().err


def test_a_missing_language_pack_reads_nothing_says_so_once_and_runs_no_tesseract(path, capsys):
    fake(path)
    assert ocr.installed() == ['eng', 'osd'] and ocr.lacking('chi_tra+eng') == ['chi_tra'] and ocr.lacking('eng') == []
    assert ocr.tesseract(['stdin', 'stdout', '-l', 'chi_tra'], 'voices.py (x)', b'png') is None
    assert ocr.tesseract(['stdin', 'stdout', '-l', 'chi_tra'], 'voices.py (y)', b'png') is None
    err = capsys.readouterr().err
    assert err.count('TEXT NOT READ: tesseract has no language pack chi_tra (voices.py (x); installed: eng, osd; '
                     'to add it: python dev/tessdata.py add chi_tra --dir FOLDER, then run with CSA_TESSDATA=FOLDER)') == 1
    assert calls(path) == ['--list-langs']


def test_tesseract_gives_its_text_and_eng_is_the_language_where_none_is_named(path):
    fake(path, langs=('osd',))
    assert ocr.tesseract(['stdin', 'stdout', '--psm', '7'], 'x', b'png') is None          # tesseract's default: eng
    fake(path)
    ocr._LANGS.clear()
    assert ocr.tesseract(['stdin', 'stdout', '-l', 'eng', '--psm', '7'], 'x', b'png') == b'text\n'


def test_the_words_of_a_page_not_read_are_kept_in_no_cache(path, tmp_path):
    import cv2, numpy as np, voices
    fake(path, langs=('eng',))
    img = str(tmp_path / 'p.png'); cv2.imwrite(img, np.full((50, 50), 255, np.uint8))
    cache = str(tmp_path / 'ocr' / 'p-001.chi_tra.json')
    assert voices.ocr_words(img, 'chi_tra', cache=cache) == [] and not os.path.exists(cache)
    assert voices.margin_name(np.full((400, 400), 0, np.uint8), dict(x0=200, top=100, bottom=180, spacing=20), 'chi_tra') is None


def test_the_tempo_number_is_read_in_the_language_of_the_run():
    """it was read in tesseract's default (eng) whatever --lang said"""
    import inspect, voices
    assert "'-l', lang" in inspect.getsource(voices.metronome_marks)
    assert inspect.signature(voices.metronome_marks).parameters['lang'].default == 'eng'


def test_the_title_of_a_piece_is_not_silently_lost_where_tesseract_is_not_there(path, tmp_path, capsys):
    import cv2, numpy as np, segment
    img = str(tmp_path / 'p.png'); cv2.imwrite(img, np.full((400, 400), 255, np.uint8))
    with pytest.raises(SystemExit):
        segment.title_above(img, 300, 20, 'eng')
    assert 'segment.py (the title of a piece): tesseract not found' in capsys.readouterr().err


def test_tools_record_the_installed_language_packs(path, monkeypatch):
    import omr, tools, export
    fake(path, langs=('eng', 'snum'))
    monkeypatch.setattr(omr, 'find_audiveris', lambda: None); monkeypatch.setattr(omr, 'find_homr', lambda: None)
    monkeypatch.setattr(export, 'find_soundfont', lambda given=None: None)
    assert dict(tools.versions())['tesseract languages'] == "from tesseract's own folder: eng, snum"


def test_pdftoppm_not_there_or_failing_says_so(path, capsys):
    import render
    with pytest.raises(SystemExit):
        render.pdftoppm(['-f', '1', 'score.pdf', 'out'], 1)
    assert 'render.py: pdftoppm not found (poppler)' in capsys.readouterr().err
    p = path / 'pdftoppm'
    p.write_text(f"#!{sys.executable}\nimport sys\nsys.stderr.write('Syntax Error: broken')\nsys.exit(99)\n")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    with pytest.raises(SystemExit):
        render.pdftoppm(['-f', '2', 'score.pdf', 'out'], 2)
    assert 'render.py: pdftoppm failed on page 2 (99): Syntax Error: broken' in capsys.readouterr().err


def test_no_font_for_the_overview_says_so(monkeypatch, capsys):
    import staves
    monkeypatch.setattr(staves, 'find_font', lambda preferred: None)
    with pytest.raises(SystemExit):
        staves.overview(None, [], {})
    assert 'staves.py: no font for the overview sheets' in capsys.readouterr().err


# CSA_TESSDATA: the language files in a folder of their own

def test_the_folder_of_language_files_is_given_to_every_call(path, tmp_path, monkeypatch):
    d = tmp_path / 'tessdata'; d.mkdir()
    monkeypatch.setenv('CSA_TESSDATA', str(d))
    fake(path)
    assert ocr.tesseract(['stdin', 'stdout', '-l', 'eng'], 'x', b'png') == b'text\n'
    assert calls(path) == [f'--tessdata-dir {d} --list-langs', f'--tessdata-dir {d} stdin stdout -l eng']


def test_a_folder_of_language_files_that_is_not_there_stops_the_step(path, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('CSA_TESSDATA', str(tmp_path / 'none'))
    fake(path)
    with pytest.raises(SystemExit):
        ocr.tesseract(['stdin', 'stdout', '-l', 'eng'], 'voices.py (x)', b'png')
    assert f'voices.py (x): CSA_TESSDATA={tmp_path / "none"} is no folder' in capsys.readouterr().err


def test_the_record_tells_each_pack_by_where_it_comes_from_and_a_file_not_the_manifests(path, tmp_path, monkeypatch):
    import hashlib, json
    d = tmp_path / 'tessdata'; d.mkdir()
    (d / 'eng.traineddata').write_bytes(b'eng as installed'); (d / 'chi_tra.traineddata').write_bytes(b'something else')
    m = tmp_path / 'tessdata.json'
    m.write_text(json.dumps(dict(files=dict(
        eng={'sha256': hashlib.sha256(b'eng as installed').hexdigest(), 'from': 'tesseract 5.5.0_1 (Homebrew)'},
        chi_tra={'sha256': hashlib.sha256(b'the pinned file').hexdigest(), 'from': 'tessdata_best'}))))
    monkeypatch.setattr(ocr, 'MANIFEST', str(m)); monkeypatch.setenv('CSA_TESSDATA', str(d))
    fake(path, langs=('chi_tra', 'eng', 'jpn'))
    assert ocr.described() == (f'from {d} (CSA_TESSDATA): chi_tra (NOT the file dev/tessdata.json names), '
                               'eng (tesseract 5.5.0_1 (Homebrew)), jpn (not in dev/tessdata.json)')


def test_the_steps_that_read_text_run_again_when_the_folder_of_language_files_changes():
    import run
    assert all('CSA_TESSDATA' in run.IO[k][2] for k in run.OCR_KEYS)


def test_a_config_tesseract_does_not_find_stops_the_step(path, tmp_path, monkeypatch, capsys):
    # without configs/tsv tesseract writes plain text, not tsv, and ends with 0: read as words, it would be wrong
    d = tmp_path / 'tessdata'; d.mkdir()
    monkeypatch.setenv('CSA_TESSDATA', str(d))
    fake(path, err="read_params_file: Can't open tsv\nEstimating resolution as 304\n")
    with pytest.raises(SystemExit):
        ocr.tesseract(['stdin', 'stdout', '-l', 'eng', '--psm', '11', 'tsv'], 'voices.py (x)', b'png')
    assert f'voices.py (x): tesseract has no config tsv in its folder ({d})' in capsys.readouterr().err
