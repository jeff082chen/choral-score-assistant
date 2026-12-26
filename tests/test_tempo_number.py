"""Finding the metronome mark over a system and reading its number (voices.marks_over, metronome_marks, read_number)."""
import os, sys
from fractions import Fraction as F
import cv2, numpy as np, pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import ocr, voices

SP = 27                       # the staff space the pictures are read at: a picture of this size is not scaled
TOP = dict(x0=6 * SP, top=30 * SP, spacing=SP)


def page():
    return np.full((40 * SP, 1000), 255, np.uint8)


def mark(im, y, x=300, stem=True, sign='bars'):
    """a quarter note, an equals sign and two digits (blocks), the sign at height y"""
    cv2.ellipse(im, (x, y), (14, 10), 0, 0, 360, 0, -1)
    if stem:
        cv2.rectangle(im, (x + 11, y - 65), (x + 14, y), 0, -1)
    ex = x + 40
    if sign in ('bars', 'three', 'dotted'):
        for dy in (-9, 5) + ((19,) if sign == 'three' else ()):
            cv2.rectangle(im, (ex, y + dy), (ex + 27, y + dy + 5), 0, -1)
        if sign == 'dotted':                                           # the dots joined to the bars
            cv2.rectangle(im, (ex + 10, y - 16), (ex + 16, y - 9), 0, -1); cv2.rectangle(im, (ex + 10, y + 10), (ex + 16, y + 17), 0, -1)
    elif sign == 'block':
        cv2.rectangle(im, (ex, y - 6), (ex + 20, y + 6), 0, -1)
    elif sign == 'dash':
        cv2.rectangle(im, (ex, y - 2), (ex + 20, y + 2), 0, -1)
    for k in (0, 30):
        cv2.rectangle(im, (ex + 60 + k, y - 18), (ex + 78 + k, y + 14), 0, -1)
    return im


@pytest.fixture
def always72(monkeypatch):
    monkeypatch.setattr(voices, 'read_number', lambda *a: 72)


def over(im, before=0):
    return [(n, u, sure) for _, n, u, sure in voices.marks_over(im, TOP, 1000, before)]


def test_a_mark_close_over_the_staff(always72):
    assert over(mark(page(), 25 * SP)) == [(72, F(1), True)]


def test_a_mark_higher_up_is_found_when_none_is_close(always72):
    assert over(mark(page(), 15 * SP)) == [(72, F(1), True)]
    assert over(mark(page(), 21 * SP)) == [(72, F(1), True)]             # its stem reaches out of the lower strip
    assert over(mark(page(), 5 * SP)) == []                              # further up than HIGHER
    both = mark(mark(page(), 25 * SP), 12 * SP, x=600)
    assert len(over(both)) == 1                                          # the close one is enough


def test_a_mark_of_the_system_before_is_not_taken(always72):
    assert over(mark(page(), 15 * SP), before=18 * SP) == []
    assert over(mark(page(), 15 * SP), before=22 * SP) == []


def test_signs_printed_small_or_with_dots(always72):
    assert over(mark(page(), 25 * SP, sign='dotted')) == over(mark(page(), 25 * SP, sign='block')) == [(72, F(1), True)]
    assert over(mark(page(), 25 * SP, sign='dash')) == []
    assert over(mark(page(), 25 * SP, sign='three')) == []               # the character for three


def test_a_head_without_a_stem_is_a_note_only_before_a_plain_sign_and_never_sure(always72):
    assert over(mark(page(), 25 * SP, stem=False)) == [(72, F(1), False)]
    assert over(mark(page(), 25 * SP, stem=False, sign='dotted')) == []
    assert over(mark(page(), 25 * SP, stem=False, sign='block')) == []


def test_a_digit_before_a_thick_dash_is_no_note(always72):
    im = page(); y = 25 * SP                                             # '0 -': a closed loop as high as a note
    cv2.ellipse(im, (300, y - 8), (15, 30), 0, 0, 360, 0, 6); cv2.rectangle(im, (340, y - 6), (360, y + 6), 0, -1)
    assert over(im) == []


def test_an_upright_stroke_before_a_block_is_no_note(always72):
    im = page(); y = 25 * SP
    cv2.rectangle(im, (300, y - 50), (305, y + 14), 0, -1); cv2.rectangle(im, (340, y - 6), (360, y + 6), 0, -1)
    assert over(im) == []


def number(monkeypatch, *said):
    """what read_number makes of a row, tesseract answering these in turn: native size, twice, 0.7, whole strip"""
    left = list(said); monkeypatch.setattr(ocr, 'tesseract', lambda *a, **k: left.pop(0).encode())
    roi = np.full((120, 400), 255, np.uint8); cv2.rectangle(roi, (80, 40), (110, 80), 0, -1)
    comps = [dict(i=1, x=80, y=40, w=31, h=41)]
    return voices.read_number(roi, comps, (roi == 0).astype(int), 60, 60, 'eng'), len(left)


def test_the_number_read_most_often_is_taken(monkeypatch):
    assert number(monkeypatch, 'ca 68', 'ca 63', 'ca 63') == (63, 0)
    assert number(monkeypatch, '132', '1382', '182') == (132, 0)         # one each: the one at its own size
    assert number(monkeypatch, '', '', 'cca 58-63') == (58, 0)
    assert number(monkeypatch, '', 'x', '', '144,') == (144, 0)          # the row unread: the whole strip
    assert number(monkeypatch, '', '', '', '7') == (None, 0)


def test_what_stands_over_and_under_the_row_is_left_out():
    roi = np.full((120, 400), 255, np.uint8); lab = np.zeros_like(roi, int); comps = []
    for i, (x, y, w, h) in enumerate([(80, 45, 20, 30), (110, 45, 20, 30), (105, 5, 40, 20), (300, 45, 20, 30)], 1):
        roi[y:y + h, x:x + w] = 0; lab[y:y + h, x:x + w] = i; comps.append(dict(i=i, x=x, y=y, w=w, h=h))
    row = voices.in_row(roi, comps, lab, 60, 60)
    assert row.shape == (36, 56) and (row == 0).sum() == 2 * 20 * 30      # neither the word above nor the thing far off
    assert voices.in_row(roi, comps[2:3], lab, 60, 60) is None
    tall = dict(i=5, x=140, y=10, w=3, h=100); roi[10:110, 140:143] = 0; lab[10:110, 140:143] = 5
    assert voices.in_row(roi, comps + [tall], lab, 60, 60).shape == (36, 56)      # a bar line


def test_a_note_makes_one_mark_though_a_bar_of_its_sign_looks_like_a_sign_too(always72):
    y = 25 * SP; im = mark(page(), y)
    cv2.rectangle(im, (340, y + 5), (367, y + 13), 0, -1)                       # the lower bar, printed thick: a full block
    cv2.rectangle(im, (225, y + 46), (255, y + 60), 0, -1)                      # beside the note, on the line of the lower bar only: the mark would begin there
    assert over(im) == [(72, F(1), True)]
    assert len(over(mark(im, y, x=700))) == 2                                   # another mark further on
