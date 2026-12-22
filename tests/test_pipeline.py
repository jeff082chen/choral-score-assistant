"""Key behaviours of the local pipeline, on made-up bars and drawn images (no score, no engine, no model is needed).
Run:  python -m pytest -q tests
Each test names the behaviour it holds; when one fails after a change, that behaviour changed."""
import os, sys
from fractions import Fraction as F

import cv2
import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import corrections, export, fuse, page_image, rules   # noqa: E402


# ----------------------------------------------------------------------------- made-up bars
def note(onset, dur, *pitches, ties=None, **more):
    """pitches like 'C#5', 'Bb3', 'A4'"""
    ps = [(p[0], {'#': 1, 'b': -1}.get(p[1:-1], 0), int(p[-1])) for p in pitches]
    return dict(onset=F(onset), dur=F(dur), rest=False, pitches=ps, ties=list(ties or [False] * len(ps)), fermata=False, **more)


def rest(onset, dur, **more):
    return dict(onset=F(onset), dur=F(dur), rest=True, pitches=[], ties=[], fermata=False, **more)


def bar(events, L=4, **more):
    return dict(events=events, L=F(L), **more)


def staff(bars, line=None, top=100, spacing=10.0, **more):
    st = dict(bars=bars, top=top, bottom=top + 4 * spacing, spacing=spacing, **more)
    if line:
        st['line'] = line
    return st


def system(staves, page=1, extents=None):
    return dict(staves=staves, page=page, ncol=len(staves[0]['bars']), extents=extents or [(0, 100)] * len(staves[0]['bars']))


def two_readings(a, h, L=4):
    return dict(a=a, h=h, L=F(L))


# ----------------------------------------------------------------------------- which reading stands
def test_engines_agree():
    s = system([staff([two_readings([note(0, 4, 'C4')], [note(0, 4, 'C4')])])])
    fuse.decide(s)
    assert s['staves'][0]['bars'][0]['status'] == 'agree'


def test_reading_that_fills_the_bar_wins():
    s = system([staff([two_readings([note(0, 2, 'C4')], [note(0, 2, 'C4'), note(2, 2, 'D4')])])])
    fuse.decide(s)
    b = s['staves'][0]['bars'][0]
    assert (b['status'], b['source']) == ('rule-length', 'homr')


def test_one_engine_only_is_single_and_a_wrong_length_is_unsure():
    s = system([staff([two_readings([note(0, 4, 'C4')], None), two_readings(None, [note(0, 1, 'C4')])])])
    fuse.decide(s)
    b0, b1 = s['staves'][0]['bars']
    assert b0['status'] == 'single' and not b0['uncertain']
    assert b1['status'] == 'single-invalid' and b1['uncertain']


def test_note_doubled_on_another_staff_supports_its_reading():
    same = [note(0, 2, 'E4'), note(2, 2, 'G4')]
    s = system([staff([two_readings([note(0, 2, 'E4'), note(2, 2, 'F4')], [note(0, 2, 'E4'), note(2, 2, 'G4')])]),
                staff([two_readings(same, [dict(e) for e in same])], top=300)])
    fuse.decide(s)
    b = s['staves'][0]['bars'][0]
    assert (b['status'], b['source'], b['uncertain']) == ('rule-doubling', 'homr', True)


def doubled(a, h, other):
    s = system([staff([two_readings(a, h)]), staff([two_readings(other, [dict(e) for e in other])], top=300)])
    fuse.decide(s)
    b = s['staves'][0]['bars'][0]
    return b['status'], b['source'], b['uncertain']


def test_audiveris_stands_when_another_staff_has_every_note_it_alone_has():
    got = doubled([note(0, 2, 'E4'), note(2, 2, 'G4')], [note(0, 2, 'D4'), note(2, 2, 'F4')], [note(0, 2, 'E4'), note(2, 2, 'G4')])
    assert got == ('rule-doubling', 'audiveris', True)


def test_audiveris_does_not_stand_on_some_of_its_notes():
    # one of its two notes is on the other staff, none of homr's: the other one has nothing to say for it
    got = doubled([note(0, 2, 'E4'), note(2, 2, 'G4')], [note(0, 2, 'D4'), note(2, 2, 'F4')], [note(0, 2, 'E4'), note(2, 2, 'A4')])
    assert got == ('prior', 'homr', True)


def test_homr_stands_on_some_of_its_notes():
    got = doubled([note(0, 2, 'D4'), note(2, 2, 'F4')], [note(0, 2, 'E4'), note(2, 2, 'G4')], [note(0, 2, 'E4'), note(2, 2, 'A4')])
    assert got == ('rule-doubling', 'homr', True)


def test_notes_both_readings_have_ask_for_no_support():
    got = doubled([note(0, 2, 'C4'), note(2, 2, 'G4')], [note(0, 2, 'C4'), note(2, 2, 'F4')], [note(0, 2, 'A4'), note(2, 2, 'G4')])
    assert got == ('rule-doubling', 'audiveris', True)


def test_no_evidence_either_way_is_marked_unsure():
    s = system([staff([two_readings([note(0, 4, 'C4')], [note(0, 4, 'D4')])])])
    fuse.decide(s)
    b = s['staves'][0]['bars'][0]
    assert b['status'] == 'prior' and b['uncertain']


def test_unread_bar_is_missing_not_silent():
    s = system([staff([two_readings(None, None)])])
    fuse.decide(s)
    assert s['staves'][0]['bars'][0]['status'] == 'missing'


# ----------------------------------------------------------------------------- rules can be left out
def test_unknown_rule_name_is_refused():
    with pytest.raises(AssertionError):
        rules.on('no-such-rule')


def test_rule_left_out(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'length'})
    s = system([staff([two_readings([note(0, 2, 'C4')], [note(0, 2, 'C4'), note(2, 2, 'D4')])])])
    fuse.decide(s)
    assert s['staves'][0]['bars'][0]['status'] != 'rule-length'


# ----------------------------------------------------------------------------- one system
def test_fermata_on_a_minority_of_staves_is_dropped():
    f = lambda on: staff([bar([dict(note(0, 4, 'C4'), fermata=on)])])
    s = system([f(True), f(False), f(False)])
    corrections.tidy(s)
    assert not any(e['fermata'] for st in s['staves'] for e in st['bars'][0]['events'])
    s = system([f(True), f(True), f(False)])
    corrections.tidy(s)
    assert s['staves'][0]['bars'][0]['events'][0]['fermata']


def test_bar_of_rests_is_silent_for_its_whole_length():
    s = system([staff([bar([rest(0, 1), rest(1, 1)], L=3)])])
    corrections.tidy(s)
    evs = s['staves'][0]['bars'][0]['events']
    assert len(evs) == 1 and evs[0]['dur'] == 3


# ----------------------------------------------------------------------------- over the line break: voice lines
def two_systems(first_lines, second_lines, first_bars, second_bars, page2=1):
    a = system([staff([b], line=l, top=100 + 100 * i) for i, (l, b) in enumerate(zip(first_lines, first_bars))])
    b = system([staff([b], line=l, top=100 + 100 * i) for i, (l, b) in enumerate(zip(second_lines, second_bars))], page=page2)
    return [a, b]


def test_lines_follow_the_voice_when_the_staves_change():
    rows = [[dict(role='voice', voices=['S']), dict(role='voice', voices=['A']), dict(role='keyboard', voices=[]), dict(role='keyboard', voices=[])],
            [dict(role='voice', voices=['A']), dict(role='keyboard', voices=[]), dict(role='keyboard', voices=[])]]
    systems = [system([staff([bar([])]) for _ in r]) for r in rows]
    corrections.name_lines(systems, rows)
    came = corrections.before(systems)
    assert [st['line'] for st in systems[1]['staves']] == [['A'], ['keyboard 1 of 2'], ['keyboard 2 of 2']]
    assert came[1][0] == [systems[0]['staves'][1]]            # the alto comes from the second staff, not the first
    assert came[1][1] == [systems[0]['staves'][2]]


def test_staves_without_names_go_by_position():
    systems = [system([staff([bar([])]), staff([bar([])])]), system([staff([bar([])]), staff([bar([])])])]
    came = corrections.before(systems)
    assert came[1][1] == [systems[0]['staves'][1]]


def test_accidental_is_kept_over_a_tie_across_systems_on_the_voice_line():
    # the alto stands on staff 2, then on staff 1: its tied C#5 arrives read as C5; the tie runs on inside the bar
    systems = two_systems([['S'], ['A']], [['A']],
                          [bar([note(0, 4, 'G5')]), bar([note(0, 4, 'C#5', ties=[True])])],
                          [bar([note(0, 1, 'C5', ties=[True]), note(1, 1, 'C5'), note(2, 2, 'C5')])])
    assert corrections.tied_pitch(systems) == 1
    alters = [e['pitches'][0][1] for e in systems[1]['staves'][0]['bars'][0]['events']]
    assert alters == [1, 1, 0]


def test_repeat_sign_plays_the_bar_before_on_its_line():
    systems = two_systems([['S'], ['A']], [['A']],
                          [bar([note(0, 4, 'G5')]), bar([note(0, 4, 'E4')])],
                          [bar([], again=True, sign=True)])
    assert corrections.repeat_signs(systems) == 1
    assert systems[1]['staves'][0]['bars'][0]['events'][0]['pitches'][0][0] == 'E'


# ----------------------------------------------------------------------------- what the image shows
def blank(h=400, w=600):
    return np.full((h, w), 255, np.uint8)


def draw_8va(img, x, y, sp=20, dashes=0):
    r = int(0.45 * sp)
    cv2.circle(img, (x + r + 2, y + r + 2), r, 0, 4)
    cv2.circle(img, (x + r + 2, y + 3 * r), r, 0, 4)
    b, vx = y + r + 8, x + 2 * r + 10                                   # 'va' in italic strokes, beside the upper ring
    cv2.line(img, (vx, b - 12), (vx + 3, b), 0, 2); cv2.line(img, (vx + 3, b), (vx + 9, b - 12), 0, 2)
    cv2.ellipse(img, (vx + 16, b - 5), (4, 6), 20, 0, 360, 0, 2); cv2.line(img, (vx + 21, b - 11), (vx + 19, b), 0, 2)
    for k in range(dashes):
        cv2.line(img, (x + 3 * sp + 14 * k, y + 5), (x + 3 * sp + 14 * k + 7, y + 5), 0, 2)


def test_8va_is_found_outside_the_staves_with_the_end_of_its_line():
    img = blank(); draw_8va(img, 100, 100); draw_8va(img, 300, 100, dashes=8)
    marks = sorted(page_image.ottava_marks(img, 20, [(200, 280)]))
    assert len(marks) == 2
    assert marks[0][4] == marks[0][2]                   # no line
    assert marks[1][4] > marks[1][2] + 80               # the dashes
    assert page_image.ottava_marks(img, 20, [(90, 170)]) == []      # the same shapes on a staff are noteheads


def test_letters_are_not_an_8va():
    img = blank()
    cv2.putText(img, 'Bass good 8 88', (40, 130), cv2.FONT_HERSHEY_TRIPLEX, 1.3, 0, 2)
    assert page_image.ottava_marks(img, 20, [(200, 280)]) == []


def draw_dashes(img, x_from, x_to, y, dash=10, gap=10):
    """a dashed line at row y, from x_from to its last dash before x_to -> where it ends"""
    x = x_from
    while x + dash <= x_to:
        cv2.rectangle(img, (x, y - 1), (x + dash - 1, y + 1), 0, -1); end = x + dash; x += dash + gap
    return end


def test_the_line_of_an_8va_runs_on_past_what_crosses_it():
    img = blank(w=900); draw_8va(img, 100, 100)
    end = draw_dashes(img, 140, 700, 110)
    cv2.line(img, (300, 60), (300, 180), 0, 2)                          # a stem across it
    cv2.ellipse(img, (450, 140), (60, 30), 0, 180, 360, 0, 2)          # a slur across it
    [m] = page_image.ottava_marks(img, 20, [(250, 330)])
    assert m[4] == end


def test_a_long_line_of_an_8va_is_followed_to_its_end():
    img = blank(w=2200); draw_8va(img, 100, 100)
    end = draw_dashes(img, 140, 2100, 110)                              # nearly 100 staff spacings
    [m] = page_image.ottava_marks(img, 20, [(250, 330)])
    assert m[4] == end


def test_the_hook_ends_the_line_of_an_8va():
    img = blank(w=900); draw_8va(img, 100, 100)
    end = draw_dashes(img, 140, 400, 110)
    cv2.rectangle(img, (end + 8, 109), (end + 9, 130), 0, -1)          # its hook, down
    draw_dashes(img, end + 20, 700, 110)                               # dashes of something else after it
    [m] = page_image.ottava_marks(img, 20, [(250, 330)])
    assert m[4] == end + 10


def test_the_line_of_an_8va_ends_at_a_blank():
    img = blank(w=900); draw_8va(img, 100, 100)
    end = draw_dashes(img, 140, 400, 110)
    cv2.line(img, (end + 8, 80), (end + 8, 140), 0, 2)                   # a stem at its end
    draw_dashes(img, end + 70, 800, 110)                               # 3 staff spacings on, other dashes: a word's hyphens
    [m] = page_image.ottava_marks(img, 20, [(250, 330)])
    assert m[4] == end


def test_the_line_of_an_8va_ends_before_the_next_8_on_its_row():
    img = blank(w=1000); draw_8va(img, 100, 100)
    end = draw_dashes(img, 140, 400, 110)
    draw_8va(img, end + 30, 100); draw_dashes(img, end + 70, 800, 110)    # 1.5 staff spacings on, the next 8va
    first, second = sorted(page_image.ottava_marks(img, 20, [(250, 330)]))
    assert first[4] < second[0] and second[4] > second[2] + 300


def test_one_dash_after_an_8va_is_no_line():
    img = blank(); draw_8va(img, 100, 100)
    draw_dashes(img, 160, 171, 101)                                    # above the letters
    [m] = page_image.ottava_marks(img, 20, [(250, 330)])
    assert m[4] == m[2]


def draw_fermata(img, x, y, sp=20):
    cv2.ellipse(img, (x, y), (int(1.1 * sp), int(0.9 * sp)), 0, 180, 360, 0, 3)
    cv2.circle(img, (x, y - 3), int(0.2 * sp), 0, -1)


def test_fermata_is_an_arc_with_a_dot():
    img = blank(); draw_fermata(img, 150, 100)
    cv2.ellipse(img, (400, 100), (22, 18), 0, 180, 360, 0, 3)            # an arc without a dot: a slur
    cv2.circle(img, (500, 100), 4, 0, -1)                               # a dot without an arc: staccato
    marks = page_image.fermata_marks(img, 20, [(200, 280)])
    assert len(marks) == 1 and abs(marks[0][0] - 150) < 3


def with_page(tmp_path, img, page=1):
    os.makedirs(tmp_path / 'pages', exist_ok=True)
    cv2.imwrite(str(tmp_path / 'pages' / f'p-{page:03d}.png'), img)
    return str(tmp_path)


def test_notes_under_an_8va_sound_an_octave_higher(tmp_path):
    img = blank(); draw_8va(img, 300, 140)
    evs = [note(0, 2, 'C3'), note(2, 2, 'E4', 'G4')]
    homr = [dict(e, pos=(x, 230)) for e, x in zip(evs, (120, 320))]
    s = system([staff([bar([dict(e) for e in evs], h=homr)], top=200, spacing=20.0)], extents=[(60, 560)])
    assert corrections.ottavas(with_page(tmp_path, img), [s]) == 1
    got = [[p[2] for p in e['pitches']] for e in s['staves'][0]['bars'][0]['events']]
    assert got == [[3], [5, 5]]


def test_mark_between_two_staves_belongs_to_the_lower_one(tmp_path):
    img = blank(); draw_8va(img, 300, 150)
    mk = lambda top: staff([bar([note(0, 4, 'C4')], h=[dict(note(0, 4, 'C4'), pos=(320, top + 20))])], top=top, spacing=20.0)
    s = system([mk(40), mk(230)], extents=[(60, 560)])
    corrections.ottavas(with_page(tmp_path, img), [s])
    assert [st['bars'][0]['events'][0]['pitches'][0][2] for st in s['staves']] == [4, 5]


def test_an_8va_without_a_line_holds_the_notes_at_it_half_a_notehead_either_side(tmp_path):
    img = blank(); draw_8va(img, 300, 140)                              # the 8 at x 300..323
    evs = [note(0, 1, 'C4'), note(1, 1, 'D4'), note(2, 1, 'E4'), note(3, 1, 'F4')]
    xs = (284, 293, 330, 342)                                           # 0.8 and 0.35 staff spacing before it, 0.35 and 0.95 after
    s = system([staff([bar([dict(e) for e in evs], h=[dict(e, pos=(x, 230)) for e, x in zip(evs, xs)])], top=200, spacing=20.0)],
               extents=[(60, 560)])
    corrections.ottavas(with_page(tmp_path, img), [s])
    assert [e['pitches'][0][2] for e in s['staves'][0]['bars'][0]['events']] == [4, 5, 5, 4]


def test_an_8va_on_a_sung_staff_is_not_taken(tmp_path):
    img = blank(); draw_8va(img, 300, 140)
    mk = lambda role: staff([bar([note(0, 4, 'C4')], h=[dict(note(0, 4, 'C4'), pos=(310, 230))])], top=200, spacing=20.0, role=role)
    for role, octave in (('voice', 4), ('instrument', 5), ('keyboard', 5)):
        s = system([mk(role)], extents=[(60, 560)])
        corrections.ottavas(with_page(tmp_path, img), [s])
        assert s['staves'][0]['bars'][0]['events'][0]['pitches'][0][2] == octave, role


def test_fermata_over_a_bar_line_holds_the_end_of_the_bar_before(tmp_path):
    img = blank(); draw_fermata(img, 300, 170)
    evs = lambda: [note(0, 2, 'C4'), note(2, 2, 'D4')]
    s = system([staff([bar(evs(), h=[]), bar(evs(), h=[])], top=200, spacing=20.0)], extents=[(60, 300), (300, 560)])
    assert corrections.fermatas(with_page(tmp_path, img), [s]) == 1
    first, second = s['staves'][0]['bars']
    assert [e['fermata'] for e in first['events']] == [False, 'seen']
    corrections.tidy(system([s['staves'][0], staff([bar(evs()), bar(evs())]), staff([bar(evs()), bar(evs())])]))
    assert first['events'][1]['fermata']                 # one staff of three, but seen in the image: it stands
    assert not any(e['fermata'] for e in second['events'])


# ----------------------------------------------------------------------------- the played notes
def test_ties_are_joined_into_one_note_and_repeats_are_played_out():
    ev = lambda *notes, fermata=False: dict(onset=F(0), dur=F(4), fermata=fermata, notes=list(notes))
    bars = [dict(L=F(4)), dict(L=F(4))]
    notes, ferm, total = export.flatten(bars, [0, 1, 0, 1], [[ev((60, True))], [ev((60, False), fermata=True)]])
    assert notes == [(F(0), F(8), 60), (F(8), F(8), 60)]
    assert total == 16 and ferm == [(F(4), F(8)), (F(12), F(16))]


# ----------------------------------------------------------------------------- grace notes
def test_grace_note_stands_only_where_both_engines_read_it():
    g = lambda: dict(note(0, 4, 'D4'), grace=[('C', 0, 4)])
    s = system([staff([dict(bar([g()]), a=[g()], h=[g()]), dict(bar([g()]), a=[g()], h=[note(0, 4, 'D4')])])])
    corrections.tidy(s)
    first, second = s['staves'][0]['bars']
    assert first['events'][0].get('grace') and not second['events'][0].get('grace')


def test_grace_note_is_short_and_takes_its_time_from_the_note():
    assert export.sounded(dict(note(1, 2, 'D4'), grace=[('C', 0, 4)])) == \
        [(F(1), F(1, 8), [('C', 0, 4)], [False]), (F(9, 8), F(15, 8), [('D', 0, 4)], [False])]


def test_reader_keeps_grace_notes_for_the_note_after(tmp_path):
    import mxl
    n = lambda step, extra: f'<note>{extra}<pitch><step>{step}</step><octave>4</octave></pitch><voice>1</voice></note>'
    xml = ('<score-partwise><part-list><score-part id="P1"/></part-list><part id="P1"><measure number="1">'
           '<attributes><divisions>1</divisions></attributes>' + n('C', '<grace/>') + n('D', '<duration>4</duration>')
           + '</measure></part></score-partwise>')
    p = tmp_path / 'x.musicxml'; p.write_text(xml)
    events = [e for part in mxl.read(str(p)) for m in part['measures'] for e in m['events']]
    assert len(events) == 1 and events[0]['grace'] == [('C', 0, 4)]


def test_tie_to_a_note_with_a_new_word_is_a_slur():
    evs = [note(0, 2, 'D4', ties=[True]), note(2, 2, 'D4', ties=[True]), ]
    nxt = [note(0, 4, 'D4')]
    pos = lambda es, xs: [dict(e, pos=(x, 120)) for e, x in zip(es, xs)]
    s = system([staff([bar([dict(e) for e in evs], h=pos(evs, (100, 200))), bar([dict(e) for e in nxt], h=pos(nxt, (300,)))],
                      lyric_x=[95, 198])])           # words under the first two notes, none under the third
    assert corrections.sung_anew([s]) == 1
    first = s['staves'][0]['bars'][0]['events']
    assert first[0]['ties'] == [False] and first[1]['ties'] == [True]


@pytest.mark.parametrize('audiveris, homr, dropped', [((True, 'A4', 0), (True, 'A4', 0), 0), ((True, 'A4', 0), (False, 'A4', 0), 1), ((False, 'A4', 0), (True, 'A4', 0), 1),
                                                      ((True, 'A4', 0), (True, 'C5', 0), 1), ((True, 'C5', 0), (True, 'A4', 0), 1), (None, (True, 'A4', 0), 1)])
def test_a_tie_both_engines_read_is_kept_over_a_new_word(audiveris, homr, dropped):
    # the adopted notes are those of homr, which places them; the reading of Audiveris is compared by moment, letter and octave
    places = [dict(pos=(20, 110)), dict(pos=(60, 110))]
    read = lambda said: said and [note(said[2], 2, said[1], ties=[said[0]]), note(2, 2, 'A4')]
    events = [note(0, 2, 'A4', ties=[True], **places[0]), note(2, 2, 'A4', **places[1])]
    b = bar(events, a=read(audiveris), h=[dict(e, pos=p['pos']) for e, p in zip(read(homr), places)], source='homr')
    s = system([staff([b], lyric_x=[58])])
    assert corrections.sung_anew([s]) == dropped
    assert b['events'][0]['ties'] == [not dropped]


def test_a_tie_the_engines_read_from_different_notes_is_not_read_by_both():
    early, late = note(0, 1, 'A4', ties=[True]), note(1, 1, 'A4', ties=[True])
    plain = lambda e: dict(e, ties=[False])
    assert corrections.both_tied(bar([], a=[early], h=[early]), early, {('A', 4)})
    assert not corrections.both_tied(bar([], a=[early, plain(late)], h=[plain(early), late]), early, {('A', 4)})
    assert not corrections.both_tied(bar([], a=[early], h=[early]), early, {('A', 3)})


def test_grace_note_seen_by_the_model_stands():
    import collections, corrections
    ev = lambda **k: dict(onset='0', dur='1', rest=False, pitches=[['A', 0, 4]], ties=[False], grace=[['B', 0, 4]], **k)
    plain = dict(onset='0', dur='1', rest=False, pitches=[['A', 0, 4]], ties=[False])
    for mark, stands in (({}, False), (dict(grace_mark='seen'), True)):
        system = dict(staves=[dict(bars=[dict(a=[plain], h=[ev()], events=[ev(**mark)])])])
        corrections.grace_both(system, collections.Counter())
        assert ('grace' in system['staves'][0]['bars'][0]['events'][0]) is stands


def test_grace_answer_is_read_in_words_and_in_json():
    import grace_check
    for text, said in (('Yes.', 'yes'), ('no', 'no'), ('{"grace": "yes"}', 'yes'), ('{"grace": "no"}', 'no'), ('"yes"', 'yes'),
                       ('{"grace": true}', 'yes'), ('I cannot tell', 'no')):
        assert grace_check.grace_answer(text) == said


def test_length_of_an_unread_opening_comes_from_later_systems():
    import fuse
    bar = lambda L: dict(L=F(L))
    sys_ = lambda ls, rest=(): dict(lengths=[F(x) for x in ls], rest_lengths=list(rest), staves=[dict(bars=[bar(x) for x in ls])])
    a, b, c = sys_([0, 0], [0, 1]), sys_([3, 3, 2]), sys_([4, 4])
    assert fuse.lengths_from_later([a, b, c]) == 2
    assert a['lengths'] == [3, 3] and [x['L'] for x in a['staves'][0]['bars']] == [3, 3]
    alone = sys_([0], [0])
    fuse.lengths_from_later([alone])
    assert alone['lengths'] == [4]              # nothing in the piece shows a length


def test_cross_noteheads_are_not_looked_for_on_keyboard_staves():
    import corrections
    bars = [dict(heads=(2, 4)), dict(heads=(3, 3)), dict(heads=(0, 4))]
    assert corrections.cross(dict(kind='single', bars=bars)) == [True, True, False]
    assert corrections.cross(dict(kind='keyboard', bars=bars)) == [False, False, False]


def test_staff_lines_one_row_thicker_than_the_page_lines_still_make_a_staff():
    import numpy as np
    import staves                    # pipeline/staves.py
    def page(thick):
        hm = np.zeros((200, 300), bool)
        for k in range(5):
            hm[50 + 12 * k:50 + 12 * k + thick] = True
        return hm
    assert staves.strip_groups(page(3), 12, 84)                      # lines as thin as the rule expects
    assert not staves.strip_groups(page(4), 12, 84)                  # a row thicker: taken for beams
    assert staves.strip_groups(page(4), 12, 84, lt=3)                # ...unless the page's lines are 3 rows thick
    assert not staves.strip_groups(page(6), 12, 84, lt=3)            # half a space thick is a beam
    assert not staves.strip_groups(page(6), 12, 84, lt=7)            # however thick the page's lines are said to be
    thin = staves.strip_groups(page(3), 12, 84, lt=3)
    assert thin == staves.strip_groups(page(3), 12, 84)              # where thin lines give the staff, nothing changes


def test_a_staff_does_not_step_to_the_neighbouring_line_between_two_strips():
    import staves                    # pipeline/staves.py
    d, sw = 20, 140
    def group(y):
        return [y + d * k for k in range(5)]
    flat = [(70 * i, group(500)) for i in range(1, 7)]
    # 0.75 of a space up from one strip to the next: four of the lines and a ledger line, not this staff
    chains = staves.link(flat + [(70 * i, group(485)) for i in range(7, 11)], d, sw)
    assert sorted(len(c) for c in chains) == [4, 6]
    # a page that bends carries the lines up little by little
    chains = staves.link(flat + [(70 * i, group(500 - 4 * (i - 6))) for i in range(7, 11)], d, sw)
    assert [len(c) for c in chains] == [10]
