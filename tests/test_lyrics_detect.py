"""Tests of the lyric detection moved from the old skill (its tests/test_v22_tryerror.py and
tests/test_v30_musescore.py, tag skill-v3.0.1), unchanged but for the module they import."""
import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))


def test_text_band_rejects_note_slivers():
    """a 0.6-space band of note heads under the staff was taken as the lyric line"""
    import numpy as np
    import lyrics_detect as LY
    s = 20.0
    b = np.zeros((600, 800), np.uint8)
    b[130:142, 100:700:40] = 1                  # head-like blobs just under the staff (12 px = 0.6 s)
    for x in range(100, 700, 60):               # a text line 40 px tall (2 s)
        b[200:240, x:x + 30] = 1
    st = dict(s=s, x0=50, x1=750, top=lambda x: 20.0, bot=lambda x: 100.0)
    bands = LY.text_bands(b, st)
    assert bands and all(y1 - y0 >= 0.8 * s for y0, y1 in bands)
    assert bands[0][0] >= 195


def _staff_with_words(tilt=0.0, y=100):
    """five lines 20 px apart (falling by tilt a pixel to the right), notes under it on their stems, words lower down"""
    import numpy as np
    b = np.zeros((700, 800), np.uint8)
    at = lambda x: int(y + tilt * (x - 50))
    for x in range(50, 750):
        for k in range(5):
            b[at(x) + 20 * k:at(x) + 20 * k + 2, x] = 1
    for x in range(100, 700, 60):
        b[at(x) + 40:at(x) + 146, x:x + 2] = 1                      # a stem out of the staff
        b[at(x) + 126:at(x) + 146, x:x + 24] = 1                    # its head or flag, as tall as a letter
        b[at(x) + 176:at(x) + 206, x:x + 30] = 1                    # a word
    return b, dict(s=20.0, x0=50, x1=750, top=lambda x: y + tilt * (x - 50), bot=lambda x: y + 80.0 + tilt * (x - 50))


def test_what_hangs_from_the_staff_is_no_text_line():
    import lyrics_detect as LY
    b, st = _staff_with_words()
    before = b.copy()
    assert LY.text_bands(b, st) == [(276, 305)]                     # the words, not the heads at 226-245
    assert (b == before).all()                                      # the page itself is not changed


def test_the_same_ink_not_joined_to_the_staff_stays():
    import lyrics_detect as LY
    b, st = _staff_with_words()
    b[184:226, 50:750] = 0                                          # the stems cut under the staff
    assert LY.text_bands(b, st) == [(226, 245), (276, 305)]


def test_the_top_of_the_next_staff_joined_to_this_one_is_no_text_line():
    """a clef that rises over the next staff: its staff is joined to this one by the line down the left edge, lower
    than the rows a text line is looked for in"""
    import lyrics_detect as LY
    b, st = _staff_with_words()
    b[372:374, 50:750] = 1; b[100:374, 50:52] = 1                   # the next staff's top line, the line down the edge
    b[330:374, 80:104] = 1
    assert LY.text_bands(b, st, next_top=372) == [(276, 305)]
    b[362:374, 50:750] = 0                                          # not joined
    assert LY.text_bands(b, st, next_top=372) == [(276, 305), (330, 359)]


def test_what_hangs_from_a_staff_that_is_not_level():
    import lyrics_detect as LY
    b, st = _staff_with_words(tilt=0.02)
    (top, bottom), = LY.text_bands(b, st)
    assert 276 <= top <= 280 and 300 <= bottom <= 320


def test_a_word_close_under_the_staff_or_beside_its_lower_end_does_not_hang_from_it():
    import lyrics_detect as LY
    b, st = _staff_with_words(tilt=-0.2, y=300)                            # 140 px higher at the right end: words there are over the left end's bottom line
    b[396:416, 60:80] = 1                                           # a word 16 px under the bottom line
    y0, win = LY.clear_of_staff(b, st, 690)
    assert y0 == 160 and win[396 - y0:416 - y0, 10:30].all()
    right = int(300 - 0.2 * (640 - 50)) + 176
    assert right + 20 < st['bot'](50) and win[right - y0 + 6:right - y0 + 20, 591:619].all()


def test_ink_from_the_staff_above_that_ends_over_this_one_is_not_looked_at():
    import lyrics_detect as LY
    b, st = _staff_with_words()
    b[0:60, 50:750] = 1
    y0, win = LY.clear_of_staff(b, st, 400)
    assert y0 == 100 and win.shape == (300, 700) and not win[:80].any() and win[176:206].any()


def test_lyr1_melisma_syllable_is_left_aligned_to_its_note():
    import lyrics_detect as L
    s = 10
    notes = [dict(x=100, id='a'), dict(x=130, id='b'), dict(x=160, id='c'), dict(x=190, id='d')]
    # "Glo-" starts a two-note melisma: MuseScore left-aligns it with head a; its centre lies near head b
    syls = [dict(x0=94, x1=150, x=122, text='Glo'), dict(x0=152, x1=168, x=160, text='ri'),
            dict(x0=182, x1=198, x=190, text='a')]
    L.align(syls, notes, s)
    assert [(y['note'], y['anchor']) for y in syls] == [('a', 'left'), ('c', 'center'), ('d', 'center')]


def test_lyr1_left_anchor_cannot_excuse_an_ordinary_syllable():
    import lyrics_detect as L
    s = 10
    notes = [dict(x=100, id='a'), dict(x=130, id='b'), dict(x=160, id='c')]
    syls = [dict(x0=90, x1=110, x=100, text='one'), dict(x0=120, x1=140, x=130, text='two'),
            dict(x0=150, x1=170, x=160, text='three')]
    L.align(syls, notes, s)
    assert [(y['note'], y['anchor']) for y in syls] == [('a', 'center'), ('b', 'center'), ('c', 'center')]
