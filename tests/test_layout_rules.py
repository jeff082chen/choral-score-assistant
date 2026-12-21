"""The layout rules of fuse.py (staff-from-engine, join-groups, bar-count, image-bar-lines), each where
it acts and where it does not, on staves and pages made up here: no score."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import fuse, rules  # noqa: E402

SP = 10                     # staff spacing
X0, X1 = 100, 1000          # where every staff starts and ends


def staff(top):
    return dict(lines=[top + k * SP for k in range(5)], spacing=SP, x0=X0, x1=X1)


def page(staves, bar_lines, height=None):
    """a white page with, on each staff (or on the staves of bar_lines[k], a list per staff), bar lines at these x"""
    img = np.full((height or int(max(s['lines'][4] for s in staves)) + 50, X1 + 50), 255, np.uint8)
    for k, s in enumerate(staves):
        for x in (bar_lines[k] if isinstance(bar_lines, dict) else bar_lines):
            img[int(s['lines'][0]):int(s['lines'][4]) + 1, x:x + 2] = 0
    return img


def homr(bars, y=0):
    """homr's reading of one staff: one note in the middle of each of these bars (x extents)"""
    return dict(events=[dict(bar=k, pos=((a + b) / 2, y)) for k, (a, b) in enumerate(bars)])


THREE = [(X0, 400), (400, 700), (700, X1)]      # three bars, their bar lines at 400 and 700 and the end at 1000
TWO = [(X0, 550), (550, X1)]


# staff-from-engine

def test_a_staff_an_engine_measured_where_the_image_shows_none_is_added():
    image = [staff(100), staff(300)]
    extra = staff(200)
    got, added = fuse.with_engine_staves(image, [extra])
    assert [s['lines'][0] for s in got] == [100, 200, 300] and added == [id(extra)]


def test_a_staff_an_engine_measured_over_one_the_image_shows_is_not_added_twice():
    image = [staff(100), staff(300)]
    got, added = fuse.with_engine_staves(image, [staff(100 + 2 * SP)])        # 2 spacings off: the same staff
    assert len(got) == 2 and added == []


def test_staff_from_engine_off_adds_none(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'staff-from-engine'})
    assert fuse.with_engine_staves([staff(100)], [staff(300)])[1] == []


# join-groups

def test_two_groups_with_their_bar_lines_at_the_same_places_and_as_close_as_staves_inside_are_one_system():
    sts = [staff(100), staff(160), staff(220), staff(280)]       # 20 between staves everywhere
    img = page(sts, [300, 500, 700, 900, X1 - 1])
    merged, joins = fuse.joined_groups([[0, 1], [2, 3]], sts, img)
    assert merged == [[0, 1, 2, 3]] and joins == {(0, 1, 2, 3): [2, 2]}


def test_two_groups_with_bar_lines_at_other_places_stay_two_systems():
    sts = [staff(100), staff(160), staff(220), staff(280)]
    img = page(sts, {0: [300, 500, 700, 900, X1 - 1], 1: [300, 500, 700, 900, X1 - 1],
                     2: [250, 450, 650, 850, X1 - 1], 3: [250, 450, 650, 850, X1 - 1]})
    assert fuse.joined_groups([[0, 1], [2, 3]], sts, img) == ([[0, 1], [2, 3]], {})


def test_two_groups_further_apart_than_staves_inside_a_system_stay_two_systems():
    sts = [staff(100), staff(160), staff(400), staff(460)]       # 20 inside, 200 between the groups
    img = page(sts, [300, 500, 700, 900, X1 - 1])
    assert fuse.joined_groups([[0, 1], [2, 3]], sts, img) == ([[0, 1], [2, 3]], {})


def test_join_groups_off_joins_none(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'join-groups'})
    sts = [staff(100), staff(160), staff(220), staff(280)]
    img = page(sts, [300, 500, 700, 900, X1 - 1])
    assert fuse.joined_groups([[0, 1], [2, 3]], sts, img) == ([[0, 1], [2, 3]], {})


def test_every_join_of_groups_is_recorded_on_the_system_that_holds_it():
    image = [[0], [1, 2], [3, 4], [5], [6, 7]]
    joins = {(1, 2, 3, 4): [2, 2], (5, 6, 7): [1, 2]}
    rec = lambda before, after: ('join-groups', 'joined', before, after, ('image:barlines', 'image:staves'))
    assert fuse.joins_held(joins, image, [1, 2, 3, 4]) == [rec([1, 2], [2, 2])]           # the system is the join
    # the user joined it further (with the staff above, and with the next join): each join is still recorded
    assert fuse.joins_held(joins, image, [0, 1, 2, 3, 4]) == [rec([1, 2], [2, 2])]
    assert fuse.joins_held(joins, image, [1, 2, 3, 4, 5, 6, 7]) == [rec([1, 2], [2, 2]), rec([3, 4], [1, 2])]
    assert fuse.joins_held(joins, image, [0]) == []


# bar-count, image-bar-lines

def columns(sts, A, H, img):
    made = []
    ext, own, conflict = fuse.system_columns(list(range(len(sts))), sts, A, H, img, made)
    return ext, own, conflict, [(r[0], r[1]) for r in made]


def aud(bars, kind='single'):
    return dict(extents=[tuple(b) for b in bars], kind=kind)


def test_three_staves_homr_counts_alike_decide_the_count_of_bars_against_audiveris():
    sts = [staff(100), staff(160), staff(220)]
    A = {j: aud(TWO) for j in range(3)}
    H = {j: homr(THREE) for j in range(3)}
    ext, own, conflict, made = columns(sts, A, H, page(sts, []))           # the image shows no bar line
    assert len(ext) == 3 and own and made == [('bar-count', 'ncol'), ('bar-count', 'extents')]


def test_the_image_decides_the_count_where_fewer_staves_read_it():
    sts = [staff(100), staff(160)]
    A = {j: aud(TWO) for j in range(2)}
    H = {j: homr(THREE) for j in range(2)}
    ext, own, conflict, made = columns(sts, A, H, page(sts, [400, 700, X1 - 1]))
    assert len(ext) == 3 and ('bar-count', 'ncol') in made


def test_where_the_image_agrees_with_audiveris_its_count_stands_and_the_conflict_is_reported():
    sts = [staff(100), staff(160)]
    A = {j: aud(TWO) for j in range(2)}
    H = {j: homr(THREE) for j in range(2)}
    ext, own, conflict, made = columns(sts, A, H, page(sts, [550, X1 - 1]))
    assert [tuple(b) for b in ext] == TWO and not own and made == [] and 'kept 2' in conflict


def test_engines_that_count_alike_leave_nothing_to_decide():
    sts = [staff(100), staff(160)]
    ext, own, conflict, made = columns(sts, {j: aud(THREE) for j in range(2)}, {j: homr(THREE) for j in range(2)}, page(sts, []))
    assert len(ext) == 3 and not own and made == [] and conflict is None


def test_bar_count_off_keeps_audiveris_count(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'bar-count'})
    sts = [staff(100), staff(160), staff(220)]
    ext, own, conflict, made = columns(sts, {j: aud(TWO) for j in range(3)}, {j: homr(THREE) for j in range(3)}, page(sts, []))
    assert len(ext) == 2 and made == []


def test_homr_bars_take_the_bar_lines_the_image_shows_where_it_shows_as_many():
    sts = [staff(100), staff(160)]
    H = {j: homr(THREE) for j in range(2)}
    ext, own, conflict, made = columns(sts, {}, H, page(sts, [380, 720, X1 - 1]))
    assert own and [round(b) for _, b in ext][:2] == [380, 720] and made == [('image-bar-lines', 'extents')]


def test_bar_line_gap_off_keeps_homr_bar_lines_where_the_image_shows_another_count(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'bar-line-gap'})
    sts = [staff(100), staff(160)]
    H = {j: homr(THREE) for j in range(2)}
    ext, own, conflict, made = columns(sts, {}, H, page(sts, [550, X1 - 1]))
    assert own and len(ext) == 3 and made == []


# bar-line-gap: homr's bar lines onto the image's, where the image shows another count

def homr_at(xs_by_bar):
    """homr's reading of one staff: notes at these x, one list per bar"""
    return dict(events=[dict(bar=k, pos=(x, 0)) for k, xs in enumerate(xs_by_bar) for x in xs])


NOTES = [[150, 250, 330], [420, 520, 600], [740, 850, 950]]     # bar lines at 400 and 700 on the page; homr's at 375, 670


def test_homr_bar_lines_go_onto_the_one_image_bar_line_between_the_bars_notes():
    sts = [staff(100), staff(160)]
    H = {j: homr_at(NOTES) for j in range(2)}
    # the image shows a line more, near the start (a time signature, a repeat sign): it is between no two bars' notes
    ext, own, conflict, made = columns(sts, {}, H, page(sts, [130, 400, 700, X1 - 1]))
    assert own and [round(b) for _, b in ext][:2] == [400, 700] and conflict is None
    assert made == [('bar-line-gap', 'extents')]


def test_a_bar_line_the_image_misses_stays_between_homr_bars_notes():
    sts = [staff(100), staff(160)]
    H = {j: homr_at(NOTES) for j in range(2)}
    ext, own, conflict, made = columns(sts, {}, H, page(sts, [700, X1 - 1]))       # the dashed one at 400 not seen
    assert [round(b) for _, b in ext][:2] == [375, 700] and readings_ok(ext)


def test_two_image_bar_lines_between_the_notes_of_two_bars_take_neither_and_say_so():
    sts = [staff(100), staff(160)]
    H = {j: homr_at(NOTES) for j in range(2)}
    ext, own, conflict, made = columns(sts, {}, H, page(sts, [360, 400, 700, 880, X1 - 1]))   # a double bar line?
    assert [round(b) for _, b in ext][:2] == [375, 700]
    assert conflict == "bar line 1: 2 image bar lines between homr's bars (360, 400), none taken"


def test_where_homr_puts_a_bar_s_first_note_left_of_the_bar_before_it_ends_no_image_line_is_taken_and_it_is_said():
    sts = [staff(100), staff(160)]
    crossed = [[150, 250, 450], [420, 520, 600], [740, 850, 950]]          # the last note of bar 1 at 450, right of 420
    H = {j: homr_at(crossed) for j in range(2)}
    ext, own, conflict, made = columns(sts, {}, H, page(sts, [130, 400, 700, X1 - 1]))
    assert round(ext[0][1]) == 435 and round(ext[1][1]) == 700
    assert conflict == "bar line 1: homr's bar 2 starts left of the end of bar 1 (420 < 450), no image bar line taken"


def test_the_gap_is_over_every_staff_that_counts_the_bars():
    sts = [staff(100), staff(160)]
    other = [[150, 250, 390], [420, 520, 600], [740, 850, 950]]            # this staff's bar 1 ends at 390
    H = {0: homr_at(NOTES), 1: homr_at(other)}
    ext, own, conflict, made = columns(sts, {}, H, page(sts, [130, 380, 700, X1 - 1]))   # 380 is inside staff 0's gap only
    assert round(ext[0][1]) != 380 and round(ext[1][1]) == 700


def test_a_staff_homr_read_with_a_bar_fewer_has_no_say_in_the_gap():
    sts = [staff(100), staff(160), staff(220)]
    short = [[150, 250, 330, 420, 520], [740, 850, 950]]                  # its bars 1 and 2 read as one, up to 520
    H = {0: homr_at(NOTES), 1: homr_at(NOTES), 2: homr_at(short)}
    ext, own, conflict, made = columns(sts, {}, H, page(sts, [130, 400, 700, X1 - 1]))
    assert [round(b) for _, b in ext][:2] == [400, 700] and conflict is None and made == [('bar-line-gap', 'extents')]


def test_a_bar_line_note_is_said_after_the_bar_count_note_of_the_system():
    sts = [staff(100), staff(160), staff(220)]
    crossed = [[150, 250, 450], [420, 520, 600], [740, 850, 950]]
    ext, own, conflict, made = columns(sts, {j: aud(TWO) for j in range(3)}, {j: homr_at(crossed) for j in range(3)},
                                       page(sts, [130, 400, 700, X1 - 1]))
    assert conflict == ("bar count: audiveris 2, homr 3, image 4 -> kept 3; "
                        "bar line 1: homr's bar 2 starts left of the end of bar 1 (420 < 450), no image bar line taken")


def readings_ok(ext):
    import readings
    return readings.out_of_order(ext, SP) is None


def test_image_bar_lines_off_keeps_homr_bar_lines(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'image-bar-lines'})
    sts = [staff(100), staff(160)]
    H = {j: homr(THREE) for j in range(2)}
    ext, own, conflict, made = columns(sts, {}, H, page(sts, [380, 720, X1 - 1]))
    assert made == [] and [round(b) for _, b in ext][:2] != [380, 720]


def test_a_system_no_engine_read_is_left_out_whatever_the_image_shows():
    sts = [staff(100), staff(160)]
    for lines in ([400, 700, X1 - 1], []):
        assert columns(sts, {}, {}, page(sts, lines)) == (None, False, None, [])


# the system's span; bar-order; bars out of order are reported, not made right

def test_homr_bars_run_over_the_system_where_the_staff_homr_counts_on_was_measured_short():
    sts = [dict(staff(100), x0=600), staff(160)]                  # the first staff measured from 600 only
    H = {j: homr(THREE) for j in range(2)}
    ext, own, conflict, made = columns(sts, {}, H, page(sts, [550, X1 - 1]))
    assert own and ext[0][0] == X0 and ext[-1][1] == X1 + 1 and conflict is None


def test_audiveris_bars_that_run_into_each_other_are_no_reading_of_the_bar_lines():
    sts = [staff(100), staff(160)]
    A = {j: aud([(X0, 550), (300, 800), (700, X1)]) for j in range(2)}       # each bar starts inside the one before
    H = {j: homr(THREE) for j in range(2)}
    ext, own, conflict, made = columns(sts, A, H, page(sts, [400, 700, X1 - 1]))
    assert own and [round(b) for _, b in ext][:2] == [400, 700]
    assert made == [('bar-order', 'extents'), ('image-bar-lines', 'extents')]
    # the reading left out is said in the system's note: a source not taken is not dropped silently
    assert conflict == ("bar extents: audiveris's bars of this system are out of order (bar 2 starts inside bar 1 "
                        "(300 < 550)), not taken: check the bars against the page")


def test_a_dropped_reading_is_said_before_the_bar_count_note():
    sts = [staff(100), staff(160), staff(220)]
    A = {0: aud([(X0, 550), (300, 800), (700, X1)]), 1: aud(TWO), 2: aud(TWO)}   # one staff's bars run into each other
    H = {j: homr(THREE) for j in range(3)}
    ext, own, conflict, made = columns(sts, A, H, page(sts, [400, 700, X1 - 1]))
    assert own and len(ext) == 3
    assert conflict.startswith("bar extents: audiveris's bars of this system are out of order (bar 2 starts inside bar 1")
    assert conflict.endswith('; bar count: audiveris 2, homr 3, image 3 -> kept 3')


def test_audiveris_bars_sharing_their_bar_line_are_in_order():
    sts = [staff(100), staff(160)]
    A = {j: aud([(X0, 555), (545, X1)]) for j in range(2)}                   # 1 staff spacing shared
    ext, own, conflict, made = columns(sts, A, {j: homr(TWO) for j in range(2)}, page(sts, []))
    assert [tuple(b) for b in ext] == [(X0, 555), (545, X1)] and made == [] and conflict is None


def test_bar_order_off_takes_audiveris_bars_as_they_are_and_the_system_reports_them(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'bar-order'})
    sts = [staff(100), staff(160)]
    bad = [(X0, 550), (300, 800), (700, X1)]
    ext, own, conflict, made = columns(sts, {j: aud(bad) for j in range(2)}, {j: homr(THREE) for j in range(2)}, page(sts, []))
    assert [tuple(b) for b in ext] == bad and made == [] and conflict == 'bar extents: bar 2 starts inside bar 1 (300 < 550)'


def test_a_bar_that_ends_before_it_starts_is_reported():
    import readings
    assert readings.out_of_order([(X0, 550), (550, 500)], SP) == 'bar 2 ends before it starts (550, 500)'
    assert readings.out_of_order(THREE, SP) is None


# a system with twice the usual staves is noted for review, and nothing in it is changed

def test_a_system_with_twice_the_usual_staves_is_noted_and_left_as_it_is():
    def system(n):
        return dict(staves=[dict(bars=[]) for _ in range(n)], conflicts=[])
    sy = [system(4), system(4), system(8), system(4), system(6)]
    before = [len(s['staves']) for s in sy]
    assert fuse.crowded(sy) == 1
    assert [bool(s['conflicts']) for s in sy] == [False, False, True, False, False]
    assert sy[2]['conflicts'][0].startswith('8 staves, twice or more the 4 of most systems')
    assert [len(s['staves']) for s in sy] == before


def test_no_note_where_two_staff_counts_are_as_common():
    for counts in ([3, 6, 3, 6], [6, 3, 6, 3]):                       # the order the systems come in decides nothing
        sy = [dict(staves=[{}] * n, conflicts=[]) for n in counts]
        assert fuse.crowded(sy) == 0 and all(not s['conflicts'] for s in sy)
    sy = [dict(staves=[{}] * n, conflicts=[]) for n in (3, 6, 3)]  # 3 is the usual count: the 6 is noted
    assert fuse.crowded(sy) == 1 and bool(sy[1]['conflicts'])


def test_a_score_whose_systems_are_alike_gets_no_note():
    sy = [dict(staves=[{}] * 6, conflicts=[]) for _ in range(3)]
    assert fuse.crowded(sy) == 0 and fuse.crowded([]) == 0 and all(not s['conflicts'] for s in sy)
# a tie among homr's staves is no majority

def homr_n(n):
    """homr's reading of one staff with n bars over the staff"""
    w = (X1 - X0) / n
    return homr([(X0 + k * w, X0 + (k + 1) * w) for k in range(n)])


def test_homr_staves_tied_three_to_three_do_not_overrule_audiveris_and_the_image():
    sts = [staff(100 + 60 * k) for k in range(6)]
    H = {j: homr_n(c) for j, c in enumerate([1, 2, 2, 2, 1, 1])}           # 1 and 2, three staves each
    ext, own, conflict, made = columns(sts, {j: aud(TWO) for j in range(6)}, H, page(sts, [550, X1 - 1]))
    assert [tuple(b) for b in ext] == TWO and not own and made == []
    # Audiveris' 2 is one of the tied counts; the staves still disagree, and the review says so
    assert conflict == "bar count: audiveris 2, homr's staves 1 and 2 as often -> kept 2"


def test_homr_staves_tied_one_to_one_leave_audiveris_and_say_so():
    sts = [staff(100), staff(160)]
    H = {0: homr_n(6), 1: homr(THREE)}
    ext, own, conflict, made = columns(sts, {j: aud(TWO) for j in range(2)}, H, page(sts, [400, 700, X1 - 1]))
    assert len(ext) == 2 and made == [] and conflict == "bar count: audiveris 2, homr's staves 6 and 3 as often -> kept 2"


def test_bar_count_off_leaves_a_tie_among_homr_staves_unsaid(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'bar-count'})
    sts = [staff(100), staff(160)]
    H = {0: homr_n(6), 1: homr(THREE)}
    ext, own, conflict, made = columns(sts, {j: aud(TWO) for j in range(2)}, H, page(sts, [400, 700, X1 - 1]))
    assert [tuple(b) for b in ext] == TWO and not own and made == [] and conflict is None


def test_without_audiveris_a_tie_among_homr_staves_is_reported():
    sts = [staff(100), staff(160)]
    ext, own, conflict, made = columns(sts, {}, {0: homr_n(2), 1: homr(THREE)}, page(sts, []))
    assert own and conflict == "bar count: homr's staves count 2 and 3 as often -> kept 2"


def test_homr_majority_of_three_staves_still_decides():
    sts = [staff(100 + 60 * k) for k in range(5)]
    H = {j: homr_n(c) for j, c in enumerate([3, 3, 3, 2, 2])}
    ext, own, conflict, made = columns(sts, {j: aud(TWO) for j in range(5)}, H, page(sts, []))
    assert len(ext) == 3 and own and ('bar-count', 'ncol') in made


def test_three_staves_of_a_count_tied_with_three_of_another_are_no_independent_majority():
    sts = [staff(100 + 60 * k) for k in range(8)]
    A = {j: aud(TWO, 'keyboard' if j >= 6 else 'single') for j in range(8)}
    H = {j: homr_n(c) for j, c in enumerate([1, 1, 1, 2, 2, 2, 1, 1])}       # the keyboard's two staves tip homr's count to 1
    ext, own, conflict, made = columns(sts, A, H, page(sts, [550, X1 - 1]))
    assert [tuple(b) for b in ext] == TWO and made == [] and 'kept 2' in conflict


def test_fuse_page_records_the_join_of_groups_in_its_decisions(tmp_path, monkeypatch):
    # the page as fuse_page makes it, with what the image and the engines give put in place: two groups of staves
    # the image shows (0, 1 and 2, 3) that join-groups puts together into one system
    import cv2, numpy as np, decisions
    (tmp_path / 'pages').mkdir()
    cv2.imwrite(str(tmp_path / 'pages' / 'p-001.png'), np.full((400, X1 + 50), 255, np.uint8))
    sts = [staff(100), staff(160), staff(220), staff(280)]
    monkeypatch.setattr(fuse, 'audiveris_staves', lambda work, page: [])
    monkeypatch.setattr(fuse, 'read_audiveris', lambda work, page, staves: {})
    monkeypatch.setattr(fuse, 'read_homr', lambda work, page, staves: {})
    monkeypatch.setattr(fuse, 'group_systems', lambda img, staves: ([[0, 1], [2, 3]], img))
    monkeypatch.setattr(fuse, 'joined_groups', lambda groups, staves, b: ([[0, 1, 2, 3]], {(0, 1, 2, 3): [2, 2]}))
    monkeypatch.setattr(fuse, 'system_columns', lambda idx, staves, A, H, b, made: ([(X0, 500), (500, X1)], False, None))
    systems = fuse.fuse_page(str(tmp_path), 1, sts, None, None)
    made = [d for d in decisions.collect(systems) if d['rule'] == 'join-groups']
    assert [(d['before'], d['after'], d['at']) for d in made] == [([0, 1], [2, 2], dict(page=1, system=0))]
