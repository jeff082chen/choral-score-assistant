"""page_image.repeat_glyph: the sign 'repeat the bar before' is a slanted stroke with its dots beside it; a rest and a
dot elsewhere in the bar are not that sign"""
import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import cv2
import numpy as np
import pytest
from page_image import repeat_glyph

SP = 20; TOP = 100; BOTTOM = TOP + 4 * SP; LEFT, RIGHT = 50, 450; MID = (TOP + BOTTOM) // 2; X = (LEFT + RIGHT) // 2


def bar(stroke, dots):
    """a bar with one stroke rising to the right (width and height in staff spacings) and dots (from its middle)"""
    im = np.full((300, 500), 255, np.uint8)
    for k in range(5):
        cv2.line(im, (0, TOP + k * SP), (499, TOP + k * SP), 0, 2)
    w, h = stroke[0] * SP / 2, stroke[1] * SP / 2
    cv2.line(im, (int(X - w), int(MID + h)), (int(X + w), int(MID - h)), 0, 6)
    for dx, dy in dots:
        cv2.circle(im, (int(X + dx * SP), int(MID + dy * SP)), 5, 0, -1)
    return repeat_glyph(im, TOP, BOTTOM, LEFT, RIGHT, SP)


SIGN = (1.9, 1.7); REST = (0.8, 2.6)


@pytest.mark.parametrize('dots', [[(-0.6, -0.5), (0.6, 0.5)], [(-0.6, -0.5)], [(0.6, 0.5)]])
def test_the_sign_with_its_dots_or_one_of_them(dots):
    assert bar(SIGN, dots)


@pytest.mark.parametrize('dots', [
    [(-6, -0.5)],                       # the dot of a held note at the start of the bar
    [(-6, -0.5), (1, -0.5)],            # and the dot of the rest
    [(6, 0.5)]])
def test_a_dot_far_from_the_stroke_is_not_the_signs(dots):
    assert not bar(REST, dots)
    assert not bar(SIGN, dots)


def test_the_dot_of_a_fermata_over_the_stroke_is_not_the_signs():
    assert not bar(SIGN, [(-0.4, -2.6)])


def test_a_dot_above_the_right_half_or_below_the_left_is_not_the_signs():
    assert not bar(SIGN, [(0.6, -0.5)])
    assert not bar(SIGN, [(-0.6, 0.5)])
