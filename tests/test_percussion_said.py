"""One-line percussion staves that are not read as they stand are said (percussion.unsure_lines, the empty bars),
and the review lists them (review.percussion_items): nothing about them is passed over in silence."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import percussion, review

SP = 20


def staff(top):
    return dict(top=top, bottom=top + 4 * SP, spacing=SP)


def system(n, *tops):
    return dict(page=1, system=n, staves=[staff(t) for t in tops])


def line(y, strokes=0, rests=0):
    return dict(y=y, left=100, items=[dict(rest=False)] * strokes + [dict(rest=True)] * rests)


SYSTEMS = [system(0, 500, 700), system(1, 1500, 1700)]


def test_a_line_under_the_last_system_is_said_not_placed():
    lines = [line(1000, 4), line(2000, 4)]          # under system 0 (placed with system 1), under system 1 (no system under it)
    said = percussion.unsure_lines(lines, SYSTEMS, {id(lines[0])})
    assert said == [dict(y=2000, strokes=4, rests=0, near=1, why=[said[0]['why'][0]])]
    assert said[0]['why'][0].startswith('not placed')


def test_a_line_inside_a_five_line_staff_and_one_found_twice_are_said():
    lines = [line(740), line(1200, 2), line(1200 + 1.5 * SP, 1), line(1300)]
    said = percussion.unsure_lines(lines, SYSTEMS, {id(x) for x in lines})
    assert [(u['y'], [w.split(':')[0] for w in u['why']]) for u in said] == [
        (740, ['inside a five-line staff']), (1200, ['next to another one-line staff']), (1230, ['next to another one-line staff'])]
    # a line on the top or the bottom line of a staff (a line of that staff taken for a one-line staff) is inside it
    for y in (500, 500 + 4 * SP):
        lines = [line(y)]
        assert [w.split(':')[0] for u in percussion.unsure_lines(lines, SYSTEMS, {id(lines[0])}) for w in u['why']] == ['inside a five-line staff']
    # lines further apart than 1.5 spacings, outside every staff and placed: nothing said
    lines = [line(1200), line(1200 + 1.5 * SP + 1)]
    assert percussion.unsure_lines(lines, SYSTEMS, {id(x) for x in lines}) == []


def test_the_review_lists_unsolved_empty_and_unsure(tmp_path):
    work = tmp_path / 'work'; work.mkdir()
    fused = dict(systems=[dict(page=3, system=0), dict(page=3, system=1)])
    (work / 'percussion.json').write_text(json.dumps(dict(
        instruments=[], unsolved=[dict(page=3, system=1, staff='Drum', bar=6, note='1 notes and 0 rests found do not fill a bar of 4 quarters')],
        empty_bars=[dict(page=3, system=0, staff='Drum', bar=1), dict(page=3, system=0, staff='Drum', bar=2)],
        unsure_lines=[dict(page=3, y=900, strokes=4, rests=0, near=1, why=['not placed: no system is under it'])])))
    items, notes = review.percussion_items(str(work), fused)
    assert [(i['system'], i['bar'], i['part'], i['why'].split(':')[0]) for i in items] == [
        (2, 7, 'Drum', 'the strokes read do not fill the bar'),
        (1, 2, 'Drum', 'nothing was read in bars 2, 3 of this staff, not even a rest'),
        (2, None, 'one-line staff', 'a one-line staff at y 900 (4 strokes, 0 rests found on it)')]
    assert all(i['reason'] == 'percussion' for i in items)
    assert [(n['system'], n['note'].split(':')[0]) for n in notes] == [(1, 'one-line staff Drum'), (2, 'a one-line staff at y 900 (4 strokes, 0 rests found on it)')]


def test_no_percussion_file_no_items(tmp_path):
    assert review.percussion_items(str(tmp_path), dict(systems=[])) == ([], [])


def test_a_run_records_empty_bars_and_the_line_under_the_last_system(tmp_path, monkeypatch):
    """percussion.main on a page of two systems: a line between them (given to system 1) with strokes in its first
    bar only, and a line under system 1 (given to none)"""
    import common
    work = tmp_path / 'work'; (work / 'omr' / 'audiveris' / 'p-001').mkdir(parents=True)
    (work / 'omr' / 'audiveris' / 'p-001' / 'p.omr').write_text('')
    import cv2
    (work / 'pages').mkdir(); cv2.imwrite(str(work / 'pages' / 'p-001.png'), np.full((2500, 1000), 255, np.uint8))
    systems = [dict(page=1, system=k, ncol=2, extents=[(100, 500), (500, 900)],
                    staves=[dict(top=t, bottom=t + 80, spacing=SP, bars=[{}, {}])]) for k, t in ((0, 500), (1, 1500))]
    between = dict(y=700, left=100, items=[dict(x=200, y=700, rest=False, top=1, place=0, id='h', dot=False)])
    under = dict(y=2000, left=100, items=[dict(x=200, y=2000, rest=False, top=1, place=0, id='g', dot=False)])
    monkeypatch.setattr(common, 'load_job', lambda j: {}); monkeypatch.setattr(common, 'wpath', lambda j: str(work))
    monkeypatch.setattr(percussion.BAR, 'rules', lambda w: dict(systems=systems))
    monkeypatch.setattr(percussion, 'marks', lambda b: ([between, under], []))
    made = [dict(rule='percussion-system', at=dict(page=1, system=0))]     # the line between the systems is system 0's
    monkeypatch.setattr(percussion, 'place', lambda lines, ss, im, img: ({0: [between]}, {id(under): 'not placed: neither'}, made))
    # the text left of it reads as a number and a name: a number is that of a system's first bar only over its top
    # staff, so read under system 0 it is none
    asked = []
    monkeypatch.setattr(percussion, 'read_text', lambda g, x0, y0, x1, y1, *a: asked.append((y0, y1)) or '12 Djembe')
    monkeypatch.setattr(percussion, 'anchors', lambda *a: ([], 4))
    monkeypatch.setattr(percussion, 'solve', lambda its, A, L: [(0, 4, False)])
    monkeypatch.setattr(sys, 'argv', ['percussion.py', 'job.json'])
    percussion.main()
    out = json.load(open(work / 'percussion.json'))
    assert out['empty_bars'] == [dict(page=1, system=0, staff='Djembe', bar=1)]
    assert [(u['y'], u['why'][0].split(':')[0]) for u in out['unsure_lines']] == [(2000, 'not placed')]
    assert list(out['instruments'][0]['bars']) == ['0']
    assert out['unsure_lines'][0]['why'] == ['not placed: neither'] and out['decisions'] == made
    assert out['first_bar_number'] == 1
    # what is read over a line under a system starts under the system's bottom staff (580), not higher
    assert min(y0 for y0, y1 in asked if y1 < 700) == 580 + 1.2 * SP


def test_review_json_holds_the_percussion_items_and_notes(tmp_path, monkeypatch):
    work = tmp_path / 'work'; work.mkdir()
    (work / 'voices.json').write_text(json.dumps(dict(systems=[])))
    (work / 'percussion.json').write_text(json.dumps(dict(instruments=[], unsolved=[], empty_bars=[],
                                                          unsure_lines=[dict(page=1, y=900, strokes=1, rests=0, near=None, why=['not placed'])])))
    monkeypatch.setattr(review.BAR, 'fusion', lambda w: dict(systems=[]))
    monkeypatch.setattr(sys, 'argv', ['review.py', str(tmp_path)])
    review.main()
    out = json.load(open(tmp_path / 'out' / 'review' / 'review.json'))
    assert [i['reason'] for i in out['items']] == ['percussion'] and len(out['system_notes']) == 1
    assert 'percussion' in open(tmp_path / 'out' / 'review' / 'review.html').read()


# --- percussion-system: the system a one-line staff belongs to, by the print (percussion.place) ---
import numpy as np


def page(systems, left_lines=(), height=1600):
    """a white page; staves of five lines from x 100 to 900 with bar lines at 300, 500, 700, 900; left_lines: (y0, y1)
    of a line down the left edge at x 100"""
    img = np.full((height, 1000), 255, np.uint8)
    for tops in systems:
        for t in tops:
            for i in range(5):
                img[t + i * SP - 1:t + i * SP + 2, 100:901] = 0
            for x in (300, 500, 700, 900):
                img[t:t + 4 * SP + 1, x - 1:x + 2] = 0
    for y0, y1 in left_lines:
        img[y0:y1, 99:102] = 0
    return img


def image_staves(systems):
    return [dict(lines=[t + i * SP for i in range(5)], x0=100, x1=900, spacing=SP) for tops in systems for t in tops]


def fused_systems(systems):
    return [dict(page=1, system=k, staves=[dict(top=t, bottom=t + 4 * SP, spacing=SP) for t in tops]) for k, tops in enumerate(systems)]


def one_line(y, bars=()):
    return dict(y=y, left=100, items=[], bars=list(bars))


TOPS = [[200, 400], [1000, 1200]]


def placed(lines, left_lines=(), tops=TOPS):
    given, why, made = percussion.place(lines, fused_systems(tops), image_staves(tops), page(tops, left_lines))
    return {round(l['y']): k for k, ls in given.items() for l in ls}, {round(l['y']): why[id(l)].split(':')[0] for l in lines if id(l) in why}, made


def test_a_line_down_the_left_edge_gives_the_staff_to_its_system():
    under = one_line(700)                        # under system 0, joined to its lowest staff by the line down the left edge
    got, why, made = placed([under], left_lines=[(400, 701)])
    assert got == {700: 0} and why == {}
    assert made == [dict(rule='percussion-system', step='percussion', at=dict(page=1, system=0), field='staves', before=None,
                         after=dict(one_line_staff_y=700, side='above'), **{'from': ['image:systems']})]
    over = one_line(900)                         # over system 1, joined to it
    assert placed([over], left_lines=[(900, 1201)])[0] == {900: 1}


def test_bar_lines_standing_where_a_system_has_them_give_the_staff_to_it():
    line = one_line(800, bars=(300, 500, 700))      # its bar lines inside it; both systems have theirs there: no side
    got, why, made = placed([line])
    assert got == {} and why == {800: 'not placed'}
    tops = [[200, 400], [1000, 1200]]
    img = page(tops); img[1000:1300, 499:502] = 255   # system 1 has two bar lines inside it (300 700), fewer than bar_lines
    given, why, made = percussion.place([line], fused_systems(tops), image_staves(tops), img)
    assert {round(l['y']): k for k, ls in given.items() for l in ls} == {800: 0}
    assert made[0]['from'] == ['image:barlines', 'audiveris']


def moved_bar_line(tops, left_lines=()):
    img = page(tops, left_lines)                       # system 0's bar lines inside it at 300 600 700, system 1's at 300 500 700
    img[200:500, 499:502] = 255; img[200:281, 599:602] = 0; img[400:481, 599:602] = 0
    return img


def test_where_the_line_and_the_bar_lines_name_different_systems_the_staff_is_read_with_none():
    tops = [[200, 400], [1000, 1200]]
    img = moved_bar_line(tops, left_lines=[(200, 801)])                   # a line down the left edge joins it to system 0
    line = one_line(800, bars=(300, 600, 700))                           # and its bar lines stand where system 0's do
    given, why, made = percussion.place([line], fused_systems(tops), image_staves(tops), img)
    assert {round(l['y']): k for k, ls in given.items() for l in ls} == {800: 0}
    assert made[0]['from'] == ['image:systems', 'image:barlines', 'audiveris']
    line = one_line(800, bars=(300, 500, 700))                           # where system 1's do
    given, why, made = percussion.place([line], fused_systems(tops), image_staves(tops), img)
    assert given == {} and made == [] and why[id(line)].startswith('not placed: the line down the left edge and the bar lines name different')


def test_a_line_inside_a_five_line_staff_is_not_read():
    lines = [one_line(200 + 2 * SP), one_line(200 + 4 * SP + SP / 2 - 1), one_line(200 + 4 * SP + SP / 2 + 1)]
    got, why, made = placed(lines, left_lines=[(200, 701)])
    assert why[240] == 'not read' and why[289] == 'not read' and why[291] != 'not read'   # half a spacing under the bottom line: outside


def test_with_the_rule_off_no_staff_is_placed(monkeypatch):
    monkeypatch.setattr(percussion.rules, 'SKIP', {'percussion-system'})
    assert placed([one_line(700)], left_lines=[(200, 701)])[0] == {}


def test_the_bar_lines_of_a_one_line_staff_are_those_inside_it(tmp_path):
    import zipfile
    xml = """<sheet><one-line-staff id="6" left="100"><lines><line><point x="100" y="800"/><point x="900" y="800"/></line></lines></one-line-staff>
<barline staff-end="LEFT" staff="6" id="1"><bounds x="98" y="780" w="4" h="40"/></barline>
<barline staff="6" id="2"><bounds x="298" y="780" w="4" h="40"/></barline>
<barline staff="6" id="3"><bounds x="498" y="780" w="4" h="40"/></barline>
<barline staff-end="RIGHT" staff="6" id="4"><bounds x="898" y="780" w="4" h="40"/></barline>
<barline staff="7" id="5"><bounds x="398" y="80" w="4" h="40"/></barline></sheet>"""
    with zipfile.ZipFile(tmp_path / 'p.omr', 'w') as z:
        z.writestr('sheet#1/sheet#1.xml', xml)
    lines, heads = percussion.marks(str(tmp_path / 'p.omr'))
    assert [(l['y'], l['bars']) for l in lines] == [(800.0, [300.0, 500.0])]


def test_bar_lines_stand_together_only_with_counts_near_enough():
    # all three of the fewer stand among the others, but six against three: count_apart allows max(1, 1)
    assert percussion.same_bar_lines([300, 500, 700], [300, 500, 700], SP)
    assert percussion.same_bar_lines([300, 500, 700], [300, 400, 500, 700], SP)
    assert not percussion.same_bar_lines([300, 500, 700], [300, 400, 500, 600, 700], SP)
    assert not percussion.same_bar_lines([300, 500], [300, 500], SP)            # fewer than bar_lines
    assert not percussion.same_bar_lines([300, 520 + SP, 700], [300, 500, 700], SP)


def test_the_start_of_a_system_is_no_bar_line_of_it():
    """the system's bar lines are those image_barlines finds after its start: with its start counted, system 0
    (300 500 700 800 and the start at 100) would stand five against the line's three"""
    tops = [[200, 400], [1000, 1200]]
    img = page(tops); img[200:500, 799:802] = 0; img[1000:1300, 499:502] = 255
    line = one_line(800, bars=(300, 500, 700))
    given, why, made = percussion.place([line], fused_systems(tops), image_staves(tops), img)
    assert {round(l['y']): k for k, ls in given.items() for l in ls} == {800: 0}
