"""page_image.image_barlines and stems that cross every staff of a small system: a notehead grows out of its stem,
nothing grows out of a bar line. Made-up pages, no score."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import page_image  # noqa: E402

SP = 10
X0, X1 = 100, 1000
TWO = [dict(lines=[top + k * SP for k in range(5)], spacing=SP, x0=X0, x1=X1) for top in (100, 180)]


def page(lines, heads=(), apart=0, wide=12):
    """staff lines, upright lines 3 pixels wide at x; for each (x, staff) in heads a notehead wide x 9 pixels on the
    right of the line at the bottom line of that staff, apart pixels from it"""
    img = np.full((300, X1 + 50), 255, np.uint8)
    for s in TWO:
        for y in s['lines']:
            img[int(y), X0:X1 + 1] = 0
        for x in lines:
            img[int(s['lines'][0]):int(s['lines'][4]) + 1, x:x + 3] = 0
    for x, n in heads:
        y = int(TWO[n]['lines'][4])
        img[y - 5:y + 4, x + 3 + apart:x + 3 + wide + apart] = 0
    return img


def lines_of(img):
    return [round(b) for _, b in (page_image.image_barlines(img, TWO) or [])][:-1]


def test_a_stem_on_every_staff_is_no_bar_line():
    assert lines_of(page([400, 600], heads=[(600, 0), (600, 1)])) == [401]


def test_without_the_check_the_stem_is_taken_for_a_bar_line(monkeypatch):
    monkeypatch.setattr(page_image, 'GROWN', 1.0)
    assert lines_of(page([400, 600], heads=[(600, 0), (600, 1)])) == [401, 601]


def test_ink_that_stands_apart_from_the_line_leaves_it_a_bar_line():
    # a time signature, a note or a clef after a bar line: a gap between
    assert lines_of(page([400, 600], heads=[(600, 0), (600, 1)], apart=2)) == [401, 601]


def test_a_line_a_note_touches_on_one_staff_only_stays():
    assert lines_of(page([400, 600], heads=[(600, 1)])) == [401, 601]


def test_ink_touching_the_line_less_far_than_a_head_leaves_it_a_bar_line():
    # 3 pixels (0.3 staff spacing) on every staff: the end of a slur, a thick staff line, not a head
    assert lines_of(page([400, 600], heads=[(600, 0), (600, 1)], wide=3)) == [401, 601]


def test_a_thick_bar_line_is_no_stem():
    # the end of a piece: the line's own width is not ink grown out of it
    img = page([400])
    for st in TWO:
        img[int(st['lines'][0]):int(st['lines'][4]) + 1, 600:609] = 0
    assert lines_of(img) == [401, 604]


def test_on_a_leaning_system_the_stem_goes_and_the_bar_line_stays():
    # six staves, lines leaning 0.03 (the top and bottom staves 6.6 pixels either side of the middle, k is 3): the
    # stem is looked at where the lean puts it on each staff
    six = [dict(lines=[top + k * SP for k in range(5)], spacing=SP, x0=X0, x1=X1) for top in range(100, 581, 80)]
    img = np.full((700, X1 + 50), 255, np.uint8)
    ym = (six[0]['lines'][0] + six[-1]['lines'][4]) / 2
    for s in six:
        for y in s['lines']:
            img[int(y), X0:X1 + 1] = 0
        for y in range(int(s['lines'][0]), int(s['lines'][4]) + 1):
            for x in (400, 600):
                xx = int(round(x + 0.03 * (y - ym)))
                img[y, xx:xx + 3] = 0
        for y in range(int(s['lines'][4]) - 5, int(s['lines'][4]) + 4):        # the head, joined to the stem on each row
            xx = int(round(600 + 0.03 * (y - ym)))
            img[y, xx + 3:xx + 15] = 0
    got = [round(b) for _, b in (page_image.image_barlines(img, six) or [])][:-1]
    assert len(got) == 1 and abs(got[0] - 400) <= SP


def test_thick_staff_lines_are_not_ink_grown_out_of_a_bar_line():
    # staff lines 3 pixels thick (0.3 staff spacing, a heavy scan) run on either side of every bar line
    img = page([400, 600])
    for st in TWO:
        for y in st['lines']:
            img[int(y) - 1:int(y) + 2, X0:X1 + 1] = 0
    assert lines_of(img) == [401, 601]
