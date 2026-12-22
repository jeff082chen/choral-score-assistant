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
    systems = [dict(page=1, system=k, ncol=2, extents=[(100, 500), (500, 900)],
                    staves=[dict(top=t, bottom=t + 80, spacing=SP, bars=[{}, {}])]) for k, t in ((0, 500), (1, 1500))]
    between = dict(y=1000, left=100, items=[dict(x=200, y=1000, rest=False, top=1, place=0, id='h', dot=False)])
    under = dict(y=2000, left=100, items=[dict(x=200, y=2000, rest=False, top=1, place=0, id='g', dot=False)])
    monkeypatch.setattr(common, 'load_job', lambda j: {}); monkeypatch.setattr(common, 'wpath', lambda j: str(work))
    monkeypatch.setattr(percussion.BAR, 'rules', lambda w: dict(systems=systems))
    monkeypatch.setattr(percussion, 'marks', lambda b: ([between, under], []))
    monkeypatch.setattr(percussion, 'read_text', lambda *a, **k: '')
    monkeypatch.setattr(percussion, 'anchors', lambda *a: ([], 4))
    monkeypatch.setattr(percussion, 'solve', lambda its, A, L: [(0, 4, False)])
    monkeypatch.setattr(sys, 'argv', ['percussion.py', 'job.json'])
    percussion.main()
    out = json.load(open(work / 'percussion.json'))
    assert out['empty_bars'] == [dict(page=1, system=1, staff='Percussion 1', bar=3)]
    assert [(u['y'], u['why'][0].split(':')[0]) for u in out['unsure_lines']] == [(2000, 'not placed')]
    assert list(out['instruments'][0]['bars']) == ['2']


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
