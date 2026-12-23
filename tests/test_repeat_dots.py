"""A bar line read as a repeat sign on one side only (corrections.other_side): the other side is one too where the
image shows its dots; a line no engine read as a repeat sign stays a plain line."""
import os, sys

import cv2
import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import corrections  # noqa: E402
import decisions  # noqa: E402
import page_image  # noqa: E402

SP, LINE = 16, 400          # staff spacing; where the bar line between the two bars stands
TOPS = (100, 300)


def page(work, left=(), right=(), down=0):
    """a page of one system of two staves and two bars; left, right: the staves with dots left / right of the line;
    down: how far below the middle of the staff the dots stand, in pixels"""
    img = np.full((500, 800), 255, np.uint8)
    for k, top in enumerate(TOPS):
        for i in range(5):
            cv2.line(img, (40, top + i * SP), (760, top + i * SP), 0, 2)
        for x in (40, LINE, 760):
            cv2.line(img, (x, top), (x, top + 4 * SP), 0, 4)
        for on, x in ((left, LINE - SP), (right, LINE + SP)):
            if k in on:
                for y in (top + 1.5 * SP, top + 2.5 * SP):
                    cv2.circle(img, (x, int(y) + down), 4, 0, -1)
    os.makedirs(work / 'pages', exist_ok=True)
    cv2.imwrite(str(work / 'pages' / 'p-001.png'), img)
    return img


def system(repeats):
    return dict(page=1, system=0, extents=[(40, LINE), (LINE, 760)], repeats=list(repeats),
                staves=[dict(top=t, bottom=t + 4 * SP, spacing=SP, bars=[{}, {}]) for t in TOPS])


BOTH = (0, 1)


@pytest.mark.parametrize('read, made, side', [
    ([(0, 0), (4, 0)], [(0, 4), (4, 0)], 0),          # the start was read, the end before it was not
    ([(0, 4), (0, 0)], [(0, 4), (4, 0)], 1)])         # the end was read, the start after it was not
def test_dots_on_both_sides_make_the_line_a_repeat_on_both(tmp_path, read, made, side):
    page(tmp_path, left=BOTH, right=BOTH)
    s = system(read)
    assert corrections.other_side(str(tmp_path), [s]) == 1
    assert s['repeats'] == made
    got = decisions.collect([s])
    assert [(d['rule'], d['field'], d['before'], d['after'], d['at']) for d in got] == \
        [('repeat-other-side', 'repeats', list(read[side]), list(made[side]), dict(page=1, system=0, col=side))]


@pytest.mark.parametrize('read, dots', [
    ([(0, 0), (4, 0)], dict(right=BOTH)),                     # dots on the side read alone
    ([(0, 4), (0, 0)], dict(left=BOTH)),
    ([(0, 0), (4, 0)], dict(right=BOTH, left=(0,))),          # on the other side in one staff only
    ([(0, 0), (0, 0)], dict(left=BOTH, right=BOTH)),          # a line no engine read as a repeat sign
    ([(0, 3), (4, 0)], dict(left=BOTH, right=BOTH))])         # read on both sides: the votes stay as they are
def test_nothing_is_added_elsewhere(tmp_path, read, dots):
    page(tmp_path, **dots)
    s = system(read)
    assert corrections.other_side(str(tmp_path), [s]) == 0
    assert s['repeats'] == read and decisions.collect([s]) == []


def test_a_line_at_the_end_of_a_system_is_left(tmp_path):
    page(tmp_path)
    s = system([(4, 0), (0, 4)])
    assert corrections.other_side(str(tmp_path), [s]) == 0 and s['repeats'] == [(4, 0), (0, 4)]


def test_a_missing_page_adds_nothing(tmp_path):
    s = system([(0, 0), (4, 0)])
    assert corrections.other_side(str(tmp_path), [s]) == 0 and s['repeats'] == [(0, 0), (4, 0)]


def dots(img, x=LINE):
    return page_image.repeat_dots(img, TOPS[0], TOPS[0] + 4 * SP, x, SP)


def test_the_dots_are_told_by_their_side_of_the_line(tmp_path):
    assert dots(page(tmp_path)) == (False, False)
    assert dots(page(tmp_path, left=BOTH)) == (True, False)
    assert dots(page(tmp_path, right=BOTH)) == (False, True)
    assert dots(page(tmp_path, left=BOTH, right=BOTH)) == (True, True)


def test_dots_that_touch_a_staff_line_are_seen(tmp_path):
    assert dots(page(tmp_path, left=BOTH, down=4)) == (True, False)


def test_dots_off_the_middle_of_the_staff_are_no_repeat(tmp_path):
    # those of a bass clef stand about its second line from the top
    assert dots(page(tmp_path, left=BOTH, down=-SP)) == (False, False)


def test_the_dots_of_another_line_are_not_this_ones(tmp_path):
    assert dots(page(tmp_path, left=BOTH, right=BOTH), x=LINE + 7 * SP) == (False, False)
