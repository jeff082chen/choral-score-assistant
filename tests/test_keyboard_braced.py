"""A brace at the left of two staves with no voice's name and no words makes them a keyboard's, also where no engine reads it."""
import json, os, sys
import cv2, numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import pytest
import rules, voices  # noqa: E402
from page_image import SWING, braces  # noqa: E402
from common import binarize  # noqa: E402

SP = 10
STAVES = [dict(top=100 + 100 * k, bottom=140 + 100 * k, x0=160, x1=900, spacing=SP, clef=c, kind='single', bars=[dict(events=[])]) for k, c in enumerate('GGGF')]
word = lambda t, y, x=100: (t, 90, x, y - 8, x + 40, y + 8)


def page(k=2, tip=8, line=True, thick=5, gone=()):
    """a page with a brace before staves k and k + 1 (its tip so many pixels left of its arms), and the line of the system"""
    g = np.full((600, 1000), 255, np.uint8)
    for s in STAVES:
        for i in range(5):
            cv2.line(g, (160, s['top'] + i * SP), (900, s['top'] + i * SP), 0, 1)
    if line:
        cv2.line(g, (160, 100), (160, 440), 0, 1)
    if k is not None:
        y0, y1 = STAVES[k]['top'], STAVES[k + 1]['bottom']
        for y in range(y0, y1):
            t = abs(y - (y0 + y1) / 2) / ((STAVES[k + 1]['top'] - STAVES[k]['bottom']) / 2)
            x = 145 - tip * max(0, 1 - t)
            if y not in gone:
                g[y, int(x):int(x) + thick] = 0
    return g


@pytest.mark.parametrize('k', [0, 1, 2])
def test_a_brace_is_found_where_it_stands(k):
    assert braces(binarize(page(k)), STAVES) == [k]


def test_a_straight_line_is_none_and_the_tip_must_stand_out():
    assert braces(binarize(page(None)), STAVES) == [] == braces(binarize(page(2, tip=0)), STAVES)          # the system's line alone; a bracket
    assert braces(binarize(page(2, tip=-8)), STAVES) == []                                                 # bent the other way
    assert braces(binarize(page(2, tip=1)), STAVES) == [] and braces(binarize(page(2, tip=5)), STAVES) == [2] and 1 < SWING * SP < 5


def test_a_stroke_broken_by_the_scan_is_closed_and_a_stroke_half_as_long_is_none():
    assert braces(binarize(page(2, gone=range(355, 357))), STAVES) == [2]
    assert braces(binarize(page(2, gone=range(300, 372))), STAVES) == []


def test_a_stroke_too_wide_or_too_far_left_is_none():
    assert braces(binarize(page(2, thick=1)), STAVES) in ([], [2])          # (a hair's width may be lost in the binarisation)
    g = page(None); cv2.rectangle(g, (128, 330), (156, 410), 0, -1)
    assert braces(binarize(g), STAVES) == []
    far = np.roll(page(2, line=False), -40, axis=1)
    assert braces(binarize(far), STAVES) == []


def roles(tmp_path, monkeypatch, words, k=2, off=()):
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | set(off))
    job = tmp_path / 'job.json'; job.write_text(json.dumps(dict(pdf='x.pdf', pages=[1], work=str(tmp_path / 'work')))); os.makedirs(tmp_path / 'work' / 'pages', exist_ok=True)
    cv2.imwrite(str(tmp_path / 'work' / 'pages' / 'p-001.png'), page(k))
    monkeypatch.setattr(voices, 'ocr_words', lambda *a, **kw: words); monkeypatch.setattr(voices, 'margin_name', lambda *a, **kw: '')
    info, _ = voices.analyse(str(job), dict(systems=[dict(page=1, system=0, ncol=1, staves=[dict(s) for s in STAVES], extents=[[160, 900]])]))
    return [r['kind'] for r in info[0]['staves']]


SUNG = [word('la', 170 + 100 * k, x) for k in (0, 1) for x in (300, 400, 500)]


def test_two_braced_staves_without_words_or_names_are_a_keyboard(tmp_path, monkeypatch):
    assert roles(tmp_path, monkeypatch, SUNG) == ['single', 'single', 'keyboard', 'keyboard']
    assert roles(tmp_path, monkeypatch, SUNG, off=['keyboard-braced']) == ['single'] * 4


@pytest.mark.parametrize('more', [
    [word('Tenor', 320)], [word('Bass', 420)], [word('Solo', 320)],                         # the name of a voice before either
    [word('la', 370, x) for x in (300, 400)], [word('la', 470, x) for x in (300, 400)]])    # words under either
def test_a_name_or_words_speak_against_it(tmp_path, monkeypatch, more):
    assert roles(tmp_path, monkeypatch, SUNG + more) == ['single'] * 4


def test_one_word_under_it_does_not(tmp_path, monkeypatch):
    assert roles(tmp_path, monkeypatch, SUNG + [word('la', 470, 300)])[2:] == ['keyboard'] * 2


def test_two_braced_parts_with_words_stay_voices(tmp_path, monkeypatch):
    assert roles(tmp_path, monkeypatch, SUNG, k=0) == ['single'] * 4


@pytest.mark.parametrize('more, told', [([word('la', 470, x) for x in (300, 400)], [2]), ([word('Tenor', 320)], []), ([word('Tenor', 320)] + [word('la', 470, x) for x in (300, 400)], []), ([], [])])
def test_a_brace_only_words_speak_against_is_kept_for_the_question(tmp_path, monkeypatch, more, told):
    seen = []; kept = voices.analyse; monkeypatch.setattr(voices, 'analyse', lambda *a: seen.append(kept(*a)) or seen[-1])
    roles(tmp_path, monkeypatch, SUNG + more); assert [k for k, r in enumerate(seen[0][0][0]['staves']) if r.get('braced')] == told
