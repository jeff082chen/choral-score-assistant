"""The lyric guide is drawn also where the words hold characters the text layout gives an error at, and one line or page that cannot be drawn stops no other."""
import json, os, sys
import pytest
from PIL import Image, ImageDraw
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import guide, run
from test_run_report import report_of
BREAKS = '\n\r\x1c\x1d\x1e\x85\u2029'
needs_font = pytest.mark.skipif(not guide.cjk_font(), reason='no font with Chinese characters')
same = lambda a, b: [Image.open(p).tobytes() for p in a] == [Image.open(p).tobytes() for p in b]


def test_only_the_characters_that_end_a_paragraph_are_left_out():
    assert guide.one_line('a'.join(BREAKS)) == 'a' * (len(BREAKS) - 1) and guide.one_line('字 e\u0301\t\x01\u200d') == '字 e\u0301\t\x01\u200d'


@needs_font
def test_the_words_are_drawn_without_them(tmp_path):
    got, missing = guide.pages('# T\n\n- 第 2 頁：' + 'x'.join(BREAKS[1:]) + '\nend', str(tmp_path / 'a')); want, none = guide.pages('# T\n\n- 第 2 頁：' + 'x' * 5 + '\nend', str(tmp_path / 'b'))
    assert missing == none == [] and len(got) == 1 and same(got, want)


@needs_font
@pytest.mark.parametrize('where', ['textlength', 'text'])
def test_a_line_that_cannot_be_drawn_is_told_and_the_others_stay(tmp_path, monkeypatch, where):
    real = getattr(ImageDraw.ImageDraw, where); mark = lambda t: 'Q' in t

    def fails(self, *a, **k):
        if any(isinstance(x, str) and mark(x) for x in a):
            raise RuntimeError('layout failed')
        return real(self, *a, **k)
    want, _ = guide.pages('one\ntwo', str(tmp_path / 'b')); monkeypatch.setattr(ImageDraw.ImageDraw, where, fails); got, missing = guide.pages('one\ntwo\nQ\nQ', str(tmp_path / 'a'))
    assert same(got, want) and missing == ['page 1 of the guide lacks 2 lines that could not be drawn (RuntimeError: layout failed)'] and guide.pages('Q', str(tmp_path / 'a'))[1] == ['page 1 of the guide lacks 1 line that could not be drawn (RuntimeError: layout failed)']


@needs_font
def test_a_page_that_cannot_be_written_is_told_and_the_others_stay(tmp_path, monkeypatch):
    real = Image.Image.save

    def fails(self, to, *a, **k):
        if to.endswith('g-01.png'):
            open(to, 'w').write('half'); raise OSError('no room')
        return real(self, to, *a, **k)
    monkeypatch.setattr(Image.Image, 'save', fails); got, missing = guide.pages('\n'.join('abc' * 5 for _ in range(60)), str(tmp_path / 'a'))
    assert os.listdir(tmp_path / 'a') == ['g-02.png'] == [os.path.basename(p) for p in got] and missing == ['page 1 of the guide was not drawn (OSError: no room)']


def test_without_a_font_it_is_told(tmp_path, monkeypatch):
    monkeypatch.setattr(guide, 'cjk_font', lambda: None); assert guide.pages('x', str(tmp_path)) == ([], ['no page was drawn: no font with Chinese characters was found'])


def made(tmp_path, monkeypatch, words):
    (tmp_path / 'work').mkdir(exist_ok=True); (tmp_path / 'job.json').write_text('{}'); (tmp_path / 'work' / 'lyrics.json').write_text('{}'); monkeypatch.setattr(guide, 'voice_text', lambda work: dict(S=[[1, words]]))
    monkeypatch.setattr('common.load_job', lambda p: {}); monkeypatch.setattr('common.wpath', lambda job, *a: str(tmp_path / 'work')); monkeypatch.setattr(sys, 'argv', ['guide.py', str(tmp_path / 'job.json'), '--no-model']); guide.main()
    return json.load(open(tmp_path / 'work' / 'guide.json'))


@needs_font
def test_the_report_has_it_and_only_where_something_is_missing(tmp_path, monkeypatch):
    base = report_of(tmp_path); assert 'not_drawn' not in made(tmp_path, monkeypatch, 'la\x1dla') and os.listdir(tmp_path / 'work' / 'guide') == ['g-01.png']
    run.report(str(tmp_path)); assert (tmp_path / 'out' / 'report.md').read_text() == base
    monkeypatch.setattr(guide, 'pages', lambda *a: 1 / 0); assert made(tmp_path, monkeypatch, 'la')['not_drawn'] == ['no page was drawn (ZeroDivisionError: division by zero)']
    run.report(str(tmp_path)); md = (tmp_path / 'out' / 'report.md').read_text()
    assert '## Pages of the lyric guide that could not be drawn\n\nThe words themselves are all in out/lyrics_guide.md.\n\n- no page was drawn (ZeroDivisionError: division by zero)\n' in md and 'la' in (tmp_path / 'out' / 'lyrics_guide.md').read_text()
