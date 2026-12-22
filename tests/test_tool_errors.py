"""An external program that is not there, or fails, stops the step that needs it and says which: its empty output is
never taken as an answer about the page (render.image_ppi, render.pdftotext, lyrics_detect.pdf_words). And the
versions of the programs are recorded (tools.py). The programs are faked on a PATH of their own."""
import os, stat, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import render, lyrics_detect, tools  # noqa: E402


def fake(bin_dir, name, out='', code=0, err=''):
    """a program that prints out and err and ends with code, written in this Python (its absolute path: the PATH
    of the test holds nothing else)"""
    p = bin_dir / name
    p.write_text(f"#!{sys.executable}\nimport sys\nsys.stdout.write({out!r})\nsys.stderr.write({err!r})\nsys.exit({code})\n")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def path(tmp_path, monkeypatch):
    """a PATH holding only the programs a test fakes: whatever the machine has installed (poppler in /usr/bin on
    Linux, in Homebrew's folder on a Mac) is out of it"""
    b = tmp_path / 'bin'
    b.mkdir()
    monkeypatch.setenv('PATH', str(b))
    return b


# image_ppi: pdfimages not there or failing is an error; None is only a page without images

def test_image_ppi_stops_where_pdfimages_is_not_there(path, capsys):
    with pytest.raises(SystemExit):
        render.image_ppi('score.pdf', 1)
    assert 'pdfimages not found' in capsys.readouterr().err


def test_image_ppi_stops_where_pdfimages_fails(path, capsys):
    fake(path, 'pdfimages', code=1, err='Syntax Error: broken')
    with pytest.raises(SystemExit):
        render.image_ppi('score.pdf', 1)
    assert 'pdfimages failed on page 1 (1): Syntax Error: broken' in capsys.readouterr().err


def test_image_ppi_is_none_for_a_page_without_images(path):
    fake(path, 'pdfimages', out='page num type width height color comp bpc enc interp object ID x-ppi y-ppi size ratio\n'
                                 '---------------------------------------------------------------------\n')
    assert render.image_ppi('score.pdf', 1) is None


# pdftotext: not there or failing is an error, never an empty text

def test_pdftotext_stops_where_it_is_not_there(path, capsys):
    with pytest.raises(SystemExit):
        render.pdftotext(['-f', '1', '-l', '1', 'score.pdf', '-'], 'render.py', 1)
    assert 'render.py: pdftotext not found' in capsys.readouterr().err


def test_pdftotext_stops_where_it_fails(path, capsys):
    fake(path, 'pdftotext', code=3, err='Permission Error')
    with pytest.raises(SystemExit):
        render.pdftotext(['score.pdf', '-'], 'render.py', 2)
    assert 'pdftotext failed on page 2 (3): Permission Error' in capsys.readouterr().err


def test_pdftotext_gives_its_text(path):
    fake(path, 'pdftotext', out='Kyrie eleison')
    assert render.pdftotext(['score.pdf', '-'], 'render.py', 1) == 'Kyrie eleison'


def test_the_text_layer_stops_where_pdftotext_is_not_there(path, capsys, tmp_path):
    from pypdf import PdfWriter
    w = PdfWriter(); w.add_blank_page(600, 800); w.write(str(tmp_path / 'score.pdf'))
    info = dict(crop=[0, 0, 600, 800], rotate=0, img_w=1200)
    with pytest.raises(SystemExit):
        lyrics_detect.pdf_words(dict(pdf=str(tmp_path / 'score.pdf')), 1, info, 'eng')
    assert 'the text layer: pdftotext not found' in capsys.readouterr().err


# the versions of the programs, for run.log and a baseline's README

def test_versions_say_each_program_or_that_it_is_missing(path, monkeypatch):
    fake(path, 'pdftotext', err='pdftotext version 24.02.0')
    fake(path, 'tesseract', out='tesseract 5.5.0')
    import omr
    monkeypatch.setattr(omr, 'find_audiveris', lambda: None)
    monkeypatch.setattr(omr, 'find_homr', lambda: None)
    fake(path, 'fluidsynth', out='FluidSynth runtime version 2.6.3\nCopyright')
    import export
    monkeypatch.setattr(export, 'find_soundfont', lambda given=None: None)
    got = dict(tools.versions('qwen3.8:27b-q4_K_M', None))
    assert got['fluidsynth'] == 'FluidSynth runtime version 2.6.3' and got['ffmpeg'] == 'missing' and got['sound font'] == 'missing'
    bank = path / 'bank.sf2'
    bank.write_bytes(b'sfbk')
    monkeypatch.setattr(export, 'find_soundfont', lambda given=None: given)
    assert dict(tools.versions(sf=str(bank)))['sound font'] == f'{bank} (4 bytes)'
    assert dict(tools.versions(homr=str(path / 'given_homr')))['homr'] == f'homr at {path / "given_homr"}'    # run.py's --homr

    assert got['poppler (pdftotext)'] == 'pdftotext version 24.02.0' and got['poppler (pdfimages)'] == 'missing'
    assert got['tesseract'] == 'tesseract 5.5.0' and got['audiveris'] == 'missing' and got['homr'] == 'missing'
    assert got['ollama model'] == 'qwen3.8:27b-q4_K_M' and got['ollama grace model'] == '(none: --no-model)'
    assert tools.block('m', 'g').startswith('external programs:\n  poppler (pdftotext): pdftotext version 24.02.0\n')


def test_versions_never_fail_and_are_quick_where_nothing_is_installed(path, monkeypatch):
    import time
    monkeypatch.delenv('CSA_HOMR', raising=False)
    t = time.time()
    got = dict(tools.versions())
    assert time.time() - t < 10 and got['poppler (pdftotext)'] == 'missing' and got['tesseract'] == 'missing'
    assert got['homr'] in ('missing',) or got['homr'].startswith('homr')       # ~/.local/bin/homr is looked for too
