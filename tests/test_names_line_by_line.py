"""The names of a shared staff stand under each other in the margin: they are read line by line, not by where each begins."""
import json, os, sys
import cv2, numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import pytest
import voices  # noqa: E402

# text, left, top, right, bottom
UNDER = [('Soprano,', 40, 300, 110, 316), ('Alto', 60, 322, 100, 338)]
UNDER_FIRST_FURTHER_IN = [('Soprano,', 60, 300, 130, 316), ('Alto', 40, 322, 80, 338)]
SIDE_BY_SIDE = [('BASS', 100, 308, 140, 324), ('TENOR', 40, 310, 90, 326)]
# the second word of the first line stands lower than the first, and still on its line
TWO_AND_ONE = [('Bass', 45, 323, 85, 339), ('II', 125, 303, 140, 315), ('Baritone', 50, 300, 120, 316)]

CLOSE = [('Soprano,', 60, 300, 130, 318), ('Alto', 40, 316, 80, 334)]                              # the boxes of two lines overlap
SLOPING = [('BASS', 125, 300, 158, 316), ('and', 100, 306, 120, 322), ('TENOR', 40, 313, 90, 329)]   # a page scanned askew: the ends of a line far apart
TALL_AND_LOW = [('TENOR', 100, 300, 150, 330), ('1', 60, 318, 66, 326)]                            # a tall and a small box on one line
HIGH_AND_TALL = [('1', 152, 300, 158, 308), ('TENOR', 100, 302, 150, 332)]


@pytest.fixture
def label(tmp_path, monkeypatch):
    """the name analyse finds beside a staff with these words in the margin"""
    def of(words):
        job = tmp_path / 'job.json'; job.write_text(json.dumps(dict(pdf='x.pdf', pages=[1], work=str(tmp_path / 'work'))))
        os.makedirs(tmp_path / 'work' / 'pages', exist_ok=True); cv2.imwrite(str(tmp_path / 'work' / 'pages' / 'p-001.png'), np.full((600, 1000), 255, np.uint8))
        monkeypatch.setattr(voices, 'ocr_words', lambda *a, **k: [(t, 90, *box) for t, *box in words])
        monkeypatch.setattr(voices, 'margin_name', lambda *a, **k: '')      # the margin read alone, where the page gives no name
        staff = dict(top=300, bottom=340, x0=160, x1=900, spacing=10, clef='G', kind='voice', bars=[dict(events=[])])
        info, _ = voices.analyse(str(job), dict(systems=[dict(page=1, system=0, ncol=1, staves=[staff], extents=[[160, 900]])]))
        return info[0]['staves'][0]['label']
    return of


@pytest.mark.parametrize('words, name, who', [
    (UNDER, 'Soprano, Alto', ['S', 'A']),
    (UNDER_FIRST_FURTHER_IN, 'Soprano, Alto', ['S', 'A']),
    (SIDE_BY_SIDE, 'TENOR BASS', ['T', 'B']),
    (CLOSE, 'Soprano, Alto', ['S', 'A']),
    (SLOPING, 'TENOR and BASS', ['T', 'B']),
    (TALL_AND_LOW, '1 TENOR', None),
    (HIGH_AND_TALL, 'TENOR 1', ['T1']),
    (TWO_AND_ONE, 'Baritone II Bass', None)])
def test_the_lines_from_the_top_each_from_the_left(label, words, name, who):
    for given in (words, words[::-1]):
        got = label(given)
        assert got == name
        if who:
            assert voices.label_voices(got) == who
