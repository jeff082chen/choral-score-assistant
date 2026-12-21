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
    st = dict(s=s, x0=50, x1=750, bot=lambda x: 100.0)
    bands = LY.text_bands(b, st)
    assert bands and all(y1 - y0 >= 0.8 * s for y0, y1 in bands)
    assert bands[0][0] >= 195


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


def test_the_words_of_a_text_line_come_left_to_right_whatever_order_pdftotext_gives():
    import lyrics_detect as LD
    st = dict(x0=0, x1=1000, s=10)
    w = lambda x0, x1, t: dict(x0=x0, x1=x1, y0=200, y1=210, text=t)
    words = [w(590, 688, 'sang'), w(505, 530, 'ji-'), w(407, 507, 'Alto'), w(723, 760, 'ma')]
    for order in (words, words[::-1], words[2:] + words[:2]):
        got = LD.band_words(order, st, (195, 215))
        assert [x['text'] for x in got] == ['Alto', 'ji', 'sang', 'ma'] and got[1]['hy'] and got[1]['x'] == 518


def test_words_of_one_line_with_boxes_of_different_heights_are_not_split():
    # 085 p3: the runs of one printed line 0.5 staff spaces apart in height; 044 p7: 1.03 apart. Taken as two lines
    # the run on the right came first
    import lyrics_detect as LD
    st = dict(x0=0, x1=3000, s=20)
    w = lambda x0, y, t: dict(x0=x0, x1=x0 + 60, y0=y, y1=y + 45, text=t)
    for dy in (10.02, 20.6):
        words = [w(300, 2800 + dy, "n'a-"), w(420, 2800 + dy, 'man-'), w(560, 2800 + dy, 'dla!'),
                 w(1700, 2800, 'Wen-'), w(1800, 2800, 'hli-'), w(1900, 2800, 'zi-'), w(2050, 2800, 'yo')]
        for order in (words, words[::-1]):
            got = LD.band_words(order, st, (2790, 2860))
            assert [x['text'] for x in got] == ["n'a", 'man', 'dla!', 'Wen', 'hli', 'zi', 'yo']
