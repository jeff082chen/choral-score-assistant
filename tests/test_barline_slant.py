"""page_image.image_barlines on a system whose bar lines lean (a page scanned askew): made-up pages, no score."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import page_image  # noqa: E402

SP = 10
X0, X1 = 100, 1000


def staff(top):
    return dict(lines=[top + k * SP for k in range(5)], spacing=SP, x0=X0, x1=X1)


def page(staves, lines, lean=0.0):
    """bar lines 4 pixels wide at x (at the system's middle), leaning by lean (x per y)"""
    img = np.full((int(staves[-1]['lines'][4]) + 50, X1 + 50), 255, np.uint8)
    ym = (staves[0]['lines'][0] + staves[-1]['lines'][4]) / 2
    for s in staves:
        for y in range(int(s['lines'][0]), int(s['lines'][4]) + 1):
            for x in lines:
                xx = int(round(x + lean * (y - ym)))
                img[y, xx:xx + 4] = 0
    return img


def lines_of(staves, img):
    return [round(b) for _, b in (page_image.image_barlines(img, staves) or [])][:-1]


SIX = [staff(100 + 80 * i) for i in range(6)]          # 6 staves, 440 pixels from the top one to the bottom one


def test_upright_bar_lines_are_found_as_before():
    assert lines_of(SIX, page(SIX, [400, 700])) == [402, 702]        # the middle of a line 4 pixels wide


def test_bar_lines_leaning_further_than_the_window_are_found():
    img = page(SIX, [400, 700], lean=0.03)           # the top and bottom staves 6.6 pixels either side: k is 3
    assert page_image.image_barlines(img, SIX) is not None
    got = lines_of(SIX, img)
    assert len(got) == 2 and all(abs(g - x) <= SP for g, x in zip(got, [400, 700]))


def test_without_the_lean_the_same_page_shows_no_bar_line(monkeypatch):
    monkeypatch.setattr(page_image, 'SLANT', 0)
    assert lines_of(SIX, page(SIX, [400, 700], lean=0.03)) == []


def test_a_leaning_line_on_fewer_than_every_staff_is_not_added():
    # 5 of 6 staves is enough for an upright line, not for one only a lean shows
    img = page(SIX, [400, 700], lean=0.03)
    img[SIX[2]['lines'][0]:SIX[2]['lines'][4] + 1, 690:720] = 255        # the line at 700 gone from the third staff
    got = lines_of(SIX, img)
    assert len(got) == 1 and abs(got[0] - 400) <= SP


def test_a_lean_either_way_that_does_equally_well_is_not_taken():
    # one line leaning one way, one the other: neither slant is taken, and neither line is found
    img = page(SIX, [400], lean=0.03)
    other = page(SIX, [700], lean=-0.03)
    img = np.minimum(img, other)
    assert lines_of(SIX, img) == []


def test_a_slant_the_window_already_covers_does_not_stand_in_for_a_lean_it_cannot_reach():
    # a line leaning a little (the window finds it upright) and one leaning further: a slight slant would count the
    # most columns, find nothing new and keep the second line out
    img = np.minimum(page(SIX, [200], lean=0.008), page(SIX, [800], lean=0.03))
    assert lines_of(SIX, img) == [202, 802]


def test_an_upright_line_on_most_staves_stays_when_a_lean_is_taken():
    # leaning lines at 400 and 700; an upright one at 550 on 5 staves of 6: it is a bar line upright, and the lean
    # taken for the others does not lose it
    img = np.minimum(page(SIX, [400, 700], lean=0.03), page(SIX, [550]))
    img[SIX[2]['lines'][0]:SIX[2]['lines'][4] + 1, 540:570] = 255
    got = lines_of(SIX, img)
    assert len(got) == 3 and abs(got[1] - 552) <= 1


def test_a_lean_is_taken_only_where_it_shows_more_than_upright_does():
    # three upright lines and one leaning: one slant stands for the whole system, and upright shows more
    img = np.minimum(page(SIX, [300, 500, 700]), page(SIX, [850], lean=0.03))
    assert lines_of(SIX, img) == [302, 502, 702]


def test_bar_lines_leaning_as_far_as_is_looked_for_are_noted(monkeypatch):
    # the lean found is the largest tried: the lines may lean further, and the caller is told so
    monkeypatch.setattr(page_image, 'SLANT', 0.02)
    said = []
    got = page_image.image_barlines(page(SIX, [400, 700], lean=0.03), SIX, said)
    assert got is not None and len(said) == 1 and 'as far as the image is looked at (0.02)' in said[0]
    said = []
    monkeypatch.setattr(page_image, 'SLANT', 0.04)
    page_image.image_barlines(page(SIX, [400, 700], lean=0.03), SIX, said)
    assert said == []


def test_a_system_says_its_bar_lines_lean_as_far_as_is_looked_for(monkeypatch):
    import fuse
    monkeypatch.setattr(page_image, 'SLANT', 0.02)
    img = page(SIX, [400, 700], lean=0.03)
    homr = lambda bars: dict(events=[dict(bar=k, pos=((a + b) / 2, 0), onset='0', dur='1', pitches=[], rest=True)
                                     for k, (a, b) in enumerate(bars)])
    H = {j: homr([(X0, 400), (400, 700), (700, X1)]) for j in range(len(SIX))}
    made = []
    ext, own, conflict, = fuse.system_columns(list(range(len(SIX))), SIX, {}, H, img, made)
    assert conflict and 'as far as the image is looked at' in conflict
