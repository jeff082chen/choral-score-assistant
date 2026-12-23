"""tie-no-curve: a tie Audiveris alone read, no curve on the page, a word under the second note (corrections.tied_without_a_curve)."""
import json, os, sys
import cv2
import numpy as np
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corrections as K, lyrics_detect as LD, rules  # noqa: E402
from test_pipeline import bar, note, staff, system  # noqa: E402

SP, TOP, Y = 20, 200, 240                 # the staff, and the row of the notes (its middle line)


def page(curve=False, words=(), hang=()):
    g = np.full((800, 1000), 255, np.uint8)
    for k in range(5):
        g[TOP + k * SP: TOP + k * SP + 2, 50:950] = 0
    for x in (200, 300):
        cv2.ellipse(g, (x, Y), (12, 9), 0, 0, 360, 0, -1)
    if curve:
        cv2.ellipse(g, (250, Y + 16), (36, 9), 0, 20, 160, 0, 3)
    for x in words:                       # a word: letters 24 high, 6 apart
        for k in range(3):
            g[340:364, x + 14 * k: x + 14 * k + 9] = 0
    for x in hang:                        # a stem down from the staff to a flag among the words
        g[TOP:346, x:x + 3] = 0; g[336:346, x:x + 16] = 0
    return g


def dropped(tmp_path, img, second=300, first=200, audiveris=True, homr=False, role='voice', sung=True, chord='C5', evs=None, kind='pixels', words=None, monkeypatch=None):
    """the ties left on the first note after the rule (and what it counted)"""
    (tmp_path / 'pages').mkdir(exist_ok=True); cv2.imwrite(str(tmp_path / 'pages' / 'p-001.png'), img)
    json.dump({'1': dict(kind=kind)}, open(tmp_path / 'page_info.json', 'w'))
    evs = evs or [note(0, 2, chord, ties=[True]), note(2, 2, chord)]
    read = lambda t: [dict(evs[0], ties=[t] * len(evs[0]['pitches']))] + [dict(e) for e in evs[1:]]
    h = [dict(e, pos=p and (p, Y)) for e, p in zip(read(homr), (first, second))]
    b = bar([dict(e) for e in evs], a=read(audiveris), h=h)
    st = staff([b], top=TOP, spacing=float(SP), role=role); st.update(bottom=TOP + 4 * SP, x0=50, x1=950)
    if sung:
        st['lyric_text'] = dict(bands=[], lines=[])
    s = system([st], extents=[(60, 940)]); s.update(page=1, system=0)
    n = K.tied_without_a_curve(dict(work=str(tmp_path), pdf='none.pdf'), [s])
    assert n == sum(evs[0]['ties']) - sum(b['events'][0]['ties'])
    return n


def test_it_takes_both_no_curve_and_a_new_word(tmp_path):
    assert dropped(tmp_path, page(words=[190, 290])) == 1
    assert dropped(tmp_path, page(words=[190])) == 0                              # no word under the second note
    assert dropped(tmp_path, page(curve=True, words=[190, 290])) == 0             # a curve
    assert dropped(tmp_path, page(curve=True, words=[190])) == 0
    assert dropped(tmp_path, page()) == 0                                         # no text line at all: not told


def test_only_a_tie_audiveris_alone_read_on_a_sung_staff(tmp_path):
    img = page(words=[190, 290])
    assert dropped(tmp_path, img, homr=True) == 0
    assert dropped(tmp_path, img, audiveris=False) == 0                           # neither: another rule put it there
    assert dropped(tmp_path, img, role='keyboard') == 0 and dropped(tmp_path, img, sung=False) == 0


def test_where_a_note_has_no_place_or_stands_too_near_the_tie_stays(tmp_path):
    img = page(words=[190, 290])
    assert dropped(tmp_path, img, second=None) == 0 and dropped(tmp_path, img, first=None) == 0
    assert dropped(tmp_path, img, first=300) == 0
    assert dropped(tmp_path, img, first=300 - 2 * SP + 1) == 0 and dropped(tmp_path, img, first=300 - 2 * SP) == 1
    near = lambda x1, y1: K.no_curve(page(), 200, y1, x1, SP, [('C', 0, 5)])
    assert near(300, Y) is True and near(300, 2 * SP - 1) is None and near(300, 800 - 2 * SP + 1) is None and near(1000 - 3 * SP + 1, Y) is None
    # the reach of a chord counts: an octave more on each side
    assert K.no_curve(page(), 200, 100, 300, SP, [('C', 0, 4), ('C', 0, 5)]) is None and near(300, 100) is True


def test_the_notes_must_follow_each_other(tmp_path):
    img = page(words=[190, 290])
    assert dropped(tmp_path, img, evs=[note(0, 1, 'C5', ties=[True]), note(2, 2, 'C5')]) == 0


def test_two_voices_on_one_note(tmp_path):
    """the tie of a note that another event of the same moment has too is left"""
    a, b = note(0, 2, 'C5'), note(0, 2, 'C5', ties=[True]); c = note(2, 2, 'C5')
    st = staff([bar([a, b, c], a=[a, b, c], h=[dict(e, pos=(x, Y)) for e, x in zip((dict(a), dict(a), dict(c)), (200, 200, 300))])], role='voice')
    st['lyric_text'] = dict(bands=[])
    assert K.tie_places([system([st])]) == []
    st['bars'][0]['events'][0] = dict(a, pitches=[('A', 0, 4)]); st['bars'][0]['h'][0]['pitches'] = [('A', 0, 4)]
    assert len(K.tie_places([system([st])])) == 1


def test_of_two_events_with_the_same_tied_note_neither_is_judged():
    one, c = note(0, 2, 'C5', ties=[True]), note(2, 2, 'C5')
    def places(*first):
        evs = [dict(e) for e in first] + [c]
        st = staff([bar(evs, a=evs, h=[dict(e, ties=[False], pos=(200 + 50 * int(e['onset']), Y)) for e in evs])], role='voice'); st['lyric_text'] = dict(bands=[])
        return [(x[3], x[4]) for x in K.tie_places([system([st])])]
    assert places(one) == [(0, [0])]                                              # alone it is judged
    assert places(one, one) == []                                                 # not the first, not the second
    assert places(one, dict(one, ties=[False])) == places(dict(one, ties=[False]), one) == []


def test_a_tie_over_the_bar_line_and_a_chord_tied_in_part():
    two = lambda t: note(0, 4, 'C5', ties=[t]); st = staff([bar([two(True)], a=[two(True)], h=[dict(two(False), pos=(200, Y))]), bar([two(False)], a=[two(False)], h=[dict(two(False), pos=(300, Y))])], role='voice')
    st['lyric_text'] = dict(bands=[])
    (_, k, seq, n, alone), = K.tie_places([system([st, ])])
    assert (k, n, alone) == (0, 0, [0]) and [x for _, _, x, _ in seq] == [200, 300]
    e = dict(note(0, 2, 'C5'), pitches=[('A', 0, 4), ('C', 0, 5)], ties=[True, True]); f = dict(e, onset=2 + e['onset'], ties=[False, False])
    st = staff([bar([dict(e), dict(f)], a=[e, f], h=[dict(e, ties=[True, False], pos=(200, Y)), dict(f, pos=(300, Y))])], role='voice'); st['lyric_text'] = dict(bands=[])
    assert [x[4] for x in K.tie_places([system([st])])] == [[1]]                  # homr has the other one too


def test_what_hangs_from_the_staff_is_no_word(tmp_path):
    assert dropped(tmp_path, page(words=[190], hang=[290])) == 0
    geo = dict(x0=50, x1=950, s=SP, top=lambda x: TOP, bot=lambda x: TOP + 4 * SP); black = page(words=[190], hang=[290]) < 128
    assert K.words_begin(black, geo, None, list) == [190] and LD.text_bands(black, geo) == [(336, 363)]


@pytest.mark.parametrize('x, got', [(290, 1), (250, 1), (249, 0), (330, 1), (331, 0)])
def test_the_word_goes_to_the_nearest_note_close_by(tmp_path, x, got):
    """the second note stands at 300: a word begins at most 2.5 spacings before it and 1.5 past it"""
    img = page(words=[190]); img[340:364, x:x + 20] = 0
    assert dropped(tmp_path, img) == got


def test_letters_stand_closer_than_words():
    geo = dict(x0=50, x1=950, s=SP, top=lambda x: TOP, bot=lambda x: TOP + 4 * SP); b = page() < 128
    b[340:364, 100:110] = b[340:364, 116:126] = b[340:364, 133:143] = True        # 6 without ink, then 7
    assert K.words_begin(b, geo, None, list) == [100, 133]


def test_a_first_line_too_low_for_lyrics_is_passed_over_but_not_one_the_page_has_letters_on():
    geo = dict(x0=50, x1=950, s=SP, top=lambda x: TOP, bot=lambda x: TOP + 4 * SP); b = page(words=[290]) < 128
    low = b.copy(); low[305:322, 500:530] = True                                  # 17 rows: under 8/9 of a spacing, over 0.8
    letters = lambda t: lambda: [dict(x0=500, x1=530, y0=305, y1=322, text=t)]
    assert K.words_begin(low, geo, None, list) == [290] and K.words_begin(low, geo, None, letters('–')) == [290] and K.words_begin(low, geo, None, letters('12')) == [290]
    assert K.words_begin(low, geo, None, letters('oh')) == [500]
    high = b.copy(); high[305:324, 500:530] = True
    assert K.words_begin(high, geo, None, list) == [500]
    only = page() < 128; only[305:322, 500:530] = True
    assert K.words_begin(only, geo, None, list) == [500] and K.words_begin(page() < 128, geo, None, list) is None
    assert K.words_begin(b, geo, 345, list) is None                               # the next staff begins there


def test_the_text_layer_is_asked_only_on_a_page_that_has_one(tmp_path, monkeypatch):
    img = page(words=[190, 290]); img[305:322, 500:530] = 0; asked = []
    monkeypatch.setattr(LD, 'pdf_words', lambda job, p, info: asked.append(p) or [dict(x0=500, x1=530, y0=305, y1=322, text='oh')])
    assert dropped(tmp_path, img) == 1 and not asked
    assert dropped(tmp_path, img, kind='vector') == 0 and asked == [1]


def test_a_word_nearer_to_the_note_before_is_that_notes(tmp_path):
    img = page(); img[340:364, 270:290] = 0
    assert dropped(tmp_path, img, first=250) == 1                 # nearest counted from half a spacing left of a note: 290 or 240
    img = page(); img[340:364, 264:284] = 0
    assert dropped(tmp_path, img, first=250) == 0


def test_a_curve_that_goes_on_from_the_second_note_is_still_one_that_arrives(tmp_path):
    img = page(curve=True, words=[190, 290]); cv2.ellipse(img, (350, Y + 16), (36, 9), 0, 20, 160, 0, 3)
    assert dropped(tmp_path, img) == 0


def test_the_curve_is_looked_for_on_the_straightened_page(tmp_path):
    img = page(words=[190, 290]); assert dropped(tmp_path, img) == 1
    (tmp_path / 'rect').mkdir(); cv2.imwrite(str(tmp_path / 'rect' / 'p-001.png'), page(curve=True, words=[190, 290]))
    assert dropped(tmp_path, img) == 0


def test_of_a_chord_only_the_ties_audiveris_alone_read_go(tmp_path):
    img = page(words=[190, 290]); json.dump({'1': dict(kind='pixels')}, open(tmp_path / 'page_info.json', 'w'))
    (tmp_path / 'pages').mkdir(); cv2.imwrite(str(tmp_path / 'pages' / 'p-001.png'), img)
    for homr, left in (([True, False], [True, False]), ([False, False], [False, False])):
        e = dict(note(0, 2, 'A4', 'C5'), ties=[True, True]); f = note(2, 2, 'A4', 'C5')
        st = staff([bar([dict(e), dict(f)], a=[e, f], h=[dict(e, ties=homr, pos=(200, Y)), dict(f, pos=(300, Y))])], top=TOP, spacing=20.0, role='voice', x0=50, x1=950, lyric_text=dict(bands=[]))
        s = system([st], extents=[(60, 940)]); s['system'] = 0
        assert K.tied_without_a_curve(dict(work=str(tmp_path)), [s]) == 2 - sum(left) and st['bars'][0]['events'][0]['ties'] == left


def two_staves(tmp_path, img, low):
    """the rule on the upper of two sung staves, the lower with its top line at low"""
    (tmp_path / 'pages').mkdir(exist_ok=True); cv2.imwrite(str(tmp_path / 'pages' / 'p-001.png'), img); json.dump({'1': dict(kind='pixels')}, open(tmp_path / 'page_info.json', 'w'))
    evs = [note(0, 2, 'C5', ties=[True]), note(2, 2, 'C5')]; h = [dict(e, ties=[False], pos=(x, Y)) for e, x in zip(evs, (200, 300))]
    mk = lambda top, b: staff([b], top=top, spacing=20.0, role='voice', x0=50, x1=950, lyric_text=dict(bands=[]))
    s = system([mk(TOP, bar([dict(e) for e in evs], a=evs, h=h)), mk(low, bar([], a=[], h=[]))], extents=[(60, 940)]); s['system'] = 0
    return K.tied_without_a_curve(dict(work=str(tmp_path)), [s])


def test_the_words_under_the_next_staff_are_not_those_of_this_one(tmp_path):
    img = page(); img[480:504, 290:310] = 0
    assert two_staves(tmp_path, img, 360) == 0 and two_staves(tmp_path, img, 700) == 1


def test_what_stands_up_from_the_next_staff_is_no_word(tmp_path):
    img = page(words=[190]); img[TOP:480, 50:53] = 0                  # the line down the left edge joins the staves
    for k in range(5):
        img[400 + 20 * k: 402 + 20 * k, 50:950] = 0
    img[342:402, 290:293] = 0; img[342:356, 290:310] = 0
    assert two_staves(tmp_path, img, 400) == 0
    img[368:386, 290:310] = 255                                       # cut off from that staff it may be one
    assert two_staves(tmp_path, img, 400) == 1
