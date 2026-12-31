"""One rule for every answer (places.py): it goes with the bars it was given for, found where they stood on the page, and stops where one of them is not found."""
import copy, json, os, subprocess, sys
import cv2, numpy as np, pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import bar_counts, kept, places, playing_order, run  # noqa: E402
from test_what_was_confirmed import look, score  # noqa: E402

SPACE = 10


def laid(rows, **more):
    """the systems of page 1: rows: [(top, the bar lines)], two staves each -> what fuse.py writes down (places.shape), numbered"""
    out = {}
    for k, (top, x) in enumerate(rows):
        at = dict(staves=[[top, top + 40], [top + 100, top + 140]], bars=[list(b) for b in zip(x, x[1:])], space=SPACE, picture='pages/p-001.png', sha='a', pdf='x', rotate=0, **more)
        out[f'p1.s{k}'] = dict(bars=len(x) - 1, staves=[[2 * v for v in s] for s in at['staves']], read='v:S v:A', number=k + 1, on_page=at)
    return out


X = [100, 200, 300, 400, 500]
THEN = laid([(0, X), (300, X)])
ABOVE = laid([(-300, X), (0, X), (300, X)])          # a system over them that was not found then
SPLIT = laid([(0, X), (300, [100, 200, 250, 300, 400, 500])])          # a bar line more in bar 2 of the second
FEWER = laid([(0, X), (300, [100, 200, 400, 500])])


def follow(answers, now, then=THEN):
    before = copy.deepcopy(answers); out = places.follow(answers, dict(shown=then), now); assert answers == before
    return out


ALL = dict(systems={'p1.s1': dict(staves=['S', 'A'], changes=[{'staff': 0, 'from': 'b1@1/2', 'to': 'b2', 'voices': 'S Solo'}, {'staff': 1, 'from': 'b3', 'voices': 'A Solo'}])},
           swaps={'p1.s1.b0@1': ['voice:S']}, notes={'p1.s1.b0@7/3': [1]}, rests={'p1.s1.b0': dict(before=2)}, octaves={'p1.s1': {'0': -1}}, lengths={'p1.s1.b3': '3'}, counts={'p1.s1': 4}, fermatas={'p1.s1.b2': [1]},
           order=dict(times=[{'from': 'p1.s0.b0', 'to': 'p1.s1.b3', 'times': 3}], jumps=[{'after': 'p1.s1.b0', 'to': 'p1.s0.b0', 'stop': None}], endings=[{'from': None, 'to': 'p1.s1.b3'}],
                      only=[{'from': 'p1.s1.b0', 'to': 'p1.s1.b1', 'voices': ['S'], 'times': [2]}], left_out=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b1'}]), settings=dict(tempo='80'))


def test_every_kind_of_answer_goes_with_its_bars():
    assert follow(ALL, THEN) == (ALL, {})
    assert follow(ALL, ABOVE) == (json.loads(json.dumps(ALL).replace('p1.s1', 'p1.s2').replace('p1.s0', 'p1.s1')), {})


@pytest.mark.parametrize('by, same', [(1.9, True), (2.1, False), (-1.9, True), (-2.1, False)])
@pytest.mark.parametrize('what', ['left', 'right', 'staff'])
def test_both_bar_lines_and_every_staff_are_where_they_were(what, by, same):
    now = copy.deepcopy(THEN); g = now['p1.s1']['on_page']; one = dict(lengths={'p1.s1.b1': '3'})
    if what == 'staff':
        g['staves'][1] = [v + by * SPACE for v in g['staves'][1]]
    else:
        g['bars'][1][what == 'right'] += by * SPACE
    good, lost = follow(one, now); assert (good == one and not lost) is same and (good['lengths'] == {} and bool(lost)) is not same
    if not same:
        assert ('staves of what was page 1 system 2 are not where they were' if what == 'staff' else 'what was page 1 system 2 bar 2 has no bar with its bar lines at the same places now') in list(lost.values())[0]


def test_a_bar_cut_in_two_stops_what_is_about_it_and_moves_what_is_behind_it():
    said = dict(lengths={'p1.s1.b0': '3', 'p1.s1.b1': '3', 'p1.s1.b2': '3'}); good, lost = follow(said, SPLIT)
    assert good['lengths'] == {'p1.s1.b0': '3', 'p1.s1.b3': '3'} and list(lost) == ['lengths p1.s1.b1']
    good, lost = follow(dict(systems={'p1.s1': dict(staves=['S', 'A'])}, octaves={'p1.s1': {'0': -1}}), SPLIT); assert not lost and good['systems']          # who is on the staves is not about bars
    _, lost = follow(dict(systems={'p1.s1': dict(changes=[{'staff': 0, 'from': 'b0', 'voices': 'S Solo'}])}), SPLIT); assert lost          # to the end of the system: over the bar that is gone
    good, lost = follow(dict(systems={'p1.s1': dict(changes=[{'staff': 0, 'from': 'b2', 'voices': 'S Solo'}])}), SPLIT); assert not lost and good['systems']['p1.s1']['changes'][0]['from'] == 'b3'


@pytest.mark.parametrize('now, words', [(SPLIT, 'what was page 1 system 2 bar 2 has no bar'), (FEWER, 'nor have 1 more of its bars'), (laid([(0, X), (150, X), (300, X)]), 'page 1 system 2 bar 1 stands between its bars now, and 3 more, and was not there then'),
                                        (laid([(0, X), (300, X + [600])]), None)])
def test_of_a_range_every_bar_between_counts(now, words):
    said = dict(order=dict(times=[{'from': 'p1.s0.b2', 'to': 'p1.s1.b3', 'times': 3}])); good, lost = follow(said, now)
    assert (good == said and not lost) if words is None else (good['order']['times'] == [] and words in list(lost.values())[0])


def test_a_bar_more_at_the_end_of_a_system_is_one_nobody_spoke_of():
    said = dict(systems={'p1.s1': dict(changes=[{'staff': 0, 'from': 'b1', 'voices': 'S Solo'}])}); _, lost = follow(said, laid([(0, X), (300, X + [600])]))
    assert 'page 1 system 2 bar 5 stands between its bars now, and was not there then' in list(lost.values())[0]


def test_the_number_of_bars_of_a_system_holds_whatever_its_bar_lines_are_but_not_for_other_staves():
    said = dict(counts={'p1.s1': 5}); assert follow(said, SPLIT) == (said, {})
    assert 'no reading that can be taken has 5 bars' in list(follow(said, FEWER)[1].values())[0]
    assert 'staves of what was' in list(follow(said, laid([(0, X), (330, X)]))[1].values())[0]


def test_another_picture_of_the_page_is_the_same_page_and_another_pdf_is_not():
    said = dict(lengths={'p1.s1.b1': '3'}); other = lambda **k: {s: dict(g, on_page=dict(g['on_page'], **k)) for s, g in THEN.items()}
    assert follow(said, other(sha='b', picture='rect/p-001.png'))[1] == {} and follow(said, other(sha='b', pdf='y'))[1] and follow(said, other(pdf='y'))[1] == {} and follow(said, other(sha='b', rotate=90))[1]


def test_a_place_on_the_page_is_the_same_for_every_size_of_the_picture_and_for_the_straightened_one(tmp_path):
    def at(name, dpi, bent):
        work = tmp_path / name; (work / 'pages').mkdir(parents=True); (work / 'rect').mkdir(); h, w = 4 * dpi, 5 * dpi; cv2.imwrite(str(work / 'pages' / 'p-001.png'), np.full((h, w), 255, np.uint8))
        (work / 'page_info.json').write_text(json.dumps({'1': dict(img_w=w, img_h=h, dpi=dpi, rotate=0, pdf_sha='x')})); up = dpi / 10 if bent else 0
        if bent:          # the straightened page is a tenth of an inch higher everywhere
            cv2.imwrite(str(work / 'rect' / 'p-001.png'), np.full((h, w), 255, np.uint8)); T = np.array([0., h]); np.savez(work / 'rect' / 'p-001.npz', gx=np.array([0., w]), T=T, Y=np.array([[t + up] * 2 for t in T]))
        s = dict(page=1, system=0, ncol=2, extents=[(dpi, 2 * dpi), (2 * dpi, 3 * dpi)], staves=[dict(top=dpi - up, bottom=1.5 * dpi - up, spacing=dpi / 8)])
        return {'p1.s0': dict(places.shape(s, '', places.frames(str(work))), number=1)}
    a = at('a', 200, False); g = a['p1.s0']['on_page']; assert g['bars'] == [[72, 144], [144, 216]] and g['staves'] == [[72, 108]] and g['space'] == 9 and g['pdf'] == 'x' and g['picture'] == 'pages/p-001.png' and g['sha']
    for name, dpi, bent in (('b', 300, False), ('c', 200, True)):
        b = at(name, dpi, bent); assert b['p1.s0']['on_page']['sha'] != g['sha'] or bent; assert places.bar_now('p1.s0.b1', a, b) == 'p1.s0.b1'
        assert b['p1.s0']['on_page']['staves'] == [[72, 108]]
    assert b['p1.s0']['on_page']['picture'] == 'rect/p-001.png'


def test_a_staff_more_or_fewer_is_another_system():
    now = copy.deepcopy(THEN); now['p1.s1']['on_page']['staves'].append([500, 540]); now['p1.s1']['staves'].append([1000, 1080])
    for said in (dict(octaves={'p1.s1': {'0': -1}}), dict(lengths={'p1.s1.b1': 3})):
        assert follow(said, now)[1] and follow(said, THEN, now)[1]
    assert 'it was given for 3 staves, and that system has 2' in list(follow(dict(systems={'p1.s1': dict(staves=['S', 'A', 'T'])}), THEN)[1].values())[0]


def test_a_range_over_a_system_between_and_one_left_out_of_the_piece():
    three = laid([(0, X), (300, X), (600, X)]); said = dict(order=dict(times=[{'from': 'p1.s0.b2', 'to': 'p1.s2.b1', 'times': 3}])); assert follow(said, three, three) == (said, {})
    cut = laid([(0, X), (300, [100, 200, 250, 300, 400, 500]), (600, X)]); assert 'what was page 1 system 2 bar 2 has no bar' in list(follow(said, cut, three)[1].values())[0]
    out = copy.deepcopy(three); out['p1.s1']['number'] = None; assert follow(dict(order=dict(times=[{'from': 'p1.s0.b2', 'to': 'p1.s1.b1', 'times': 3}])), out, laid([(0, X), (600, X)])) == (said, {})          # a table found since, called no music


def twice(shapes, left_out_first):
    """the second system written down once more, left out of the piece, as fuse.py has it where one reading of the page found a system more"""
    again = {'p1.s2': dict(copy.deepcopy(shapes['p1.s1']), number=None)}
    return {**again, **shapes} if left_out_first else {**shapes, **again}


@pytest.mark.parametrize('first', [True, False])
def test_an_answer_goes_with_the_system_of_the_piece_where_it_is_written_down_twice(first):
    two = twice(THEN, first); assert follow(ALL, two, two) == (ALL, {}) == follow(ALL, two) == follow(ALL, THEN, two)
    old = {s: {k: v for k, v in g.items() if k != 'on_page'} for s, g in two.items()}; assert follow(ALL, two, old) == (ALL, {}) == follow(ALL, old, old)          # a record of an older version
    left = {'p1.s0': THEN['p1.s0'], 'p1.s2': two['p1.s2']}; assert follow(dict(octaves={'p1.s2': {'0': -1}}), left, left) == (dict(octaves={'p1.s2': {'0': -1}}), {})          # said of one left out, as the question names it


with open(os.path.join(HERE, 'data', 'systems_written_twice.json')) as f:          # one page each of two pieces, as a version before this one wrote them down: its second system is there twice
    WRITTEN = json.load(f)


@pytest.mark.parametrize('first', [False, True])
@pytest.mark.parametrize('page', sorted(WRITTEN))
def test_an_answer_goes_with_its_system_in_what_an_older_version_wrote_down_twice(page, first):
    was = WRITTEN[page]; a, b, c = (f'{page}.s{k}' for k in range(3)); n = was[b]['bars']; assert was[b]['number'] == 2 and was[c]['number'] is None and was[b]['staves'] == was[c]['staves']
    then = {c: was[c], a: was[a], b: was[b]} if first else was; one = {k: was[k] for k in (a, b)}
    said = dict(json.loads(json.dumps({k: v for k, v in ALL.items() if k != 'systems'}).replace('p1.s', page + '.s')), counts={b: n}, systems={b: dict(staves=['S', 'A', 'T', 'B', 'piano', 'piano'], changes=[{'staff': 0, 'from': 'b0', 'to': 'b1', 'voices': 'S Solo'}])})
    said['order']['times'][0]['from'] = f'{a}.b0'
    for now in (one, then):          # this version writes it down once; a folder the older one left has it twice
        assert follow(said, now, then) == (said, {})


def test_a_staff_two_systems_were_read_with():
    """the third staff of a page that is not straight, read as the last of one system and the first of the next: what is said of each goes with its own, and stops where they are read as one"""
    def page(*systems):
        return {f'p1.s{k}': dict(bars=4, staves=[[2 * v for v in s] for s in st], read='', number=k + 1, on_page=dict(THEN['p1.s0']['on_page'], staves=st)) for k, st in enumerate(systems)}
    then = page([[0, 40], [100, 140], [200, 240]], [[225, 265], [300, 340], [400, 440]]); said = dict(octaves={'p1.s0': {'2': -1}, 'p1.s1': {'0': 0}}, lengths={'p1.s0.b1': '3', 'p1.s1.b1': '3'})
    old = {s: {k: v for k, v in g.items() if k != 'on_page'} for s, g in then.items()}; assert follow(said, then, then) == (said, {}) == follow(said, old, old)
    one = page([[0, 40], [100, 140], [210, 250], [300, 340], [400, 440]]); good, lost = follow(said, one, then); assert not good['octaves'] and not good['lengths'] and len(lost) == 4 and all('are not where they were' in x for x in lost.values())
    near = page(then['p1.s0']['on_page']['staves'], [[x + 15 for x in t] for t in then['p1.s0']['on_page']['staves']]); good, lost = follow(dict(lengths={'p1.s0.b1': '3'}), near, page([[x + 7 for x in t] for t in then['p1.s0']['on_page']['staves']]))
    assert good == dict(lengths={}) and len(lost) == 1          # two could be it: neither is taken


@pytest.mark.parametrize('crop, turn, x, y', [([0, 0, 400, 600], 0, 100, 100), ([30, 40, 380, 560], 0, 70, 60), ([0, 0, 400, 600], 90, 200, 100), ([30, 40, 380, 560], 90, 160, 70), ([30, 40, 380, 560], 270, 160, 240)])
def test_the_places_are_those_of_the_page_as_it_is_seen_cut_and_turned(tmp_path, crop, turn, x, y):
    """five lines on a page of a PDF that shows a part of itself, or itself turned: the picture made of it (render.py) has them, and the place written down is counted, from the
    upper left corner of what is seen (x, y: where the upper line begins there), at every size of the picture"""
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, FloatObject, NameObject, NumberObject
    lines = [(100, 500 - 10 * k, 300, 500 - 10 * k) if turn == 0 else (100 + 10 * k, 200, 100 + 10 * k, 400) for k in range(5)]
    w = PdfWriter(); page = w.add_blank_page(400, 600); ink = DecodedStreamObject(); ink.set_data(''.join(f'1 w {a} {b} m {c} {d} l S\n' for a, b, c, d in lines).encode())
    page[NameObject('/Contents')] = w._add_object(ink); page[NameObject('/CropBox')] = ArrayObject(map(FloatObject, crop)); page[NameObject('/Rotate')] = NumberObject(turn); pdf = tmp_path / 'a.pdf'; w.write(str(pdf))

    def read(dpi):
        root = tmp_path / str(dpi); root.mkdir(); (root / 'job.json').write_text(json.dumps(dict(pdf=str(pdf), pages='1', dpi=dpi))); r = subprocess.run([sys.executable, os.path.join(HERE, '..', 'pipeline', 'render.py'), str(root / 'job.json')], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        ink = cv2.imread(str(root / 'work' / 'pages' / 'p-001.png'), 0) < 128; rows, cols = np.where(ink.any(1))[0], np.where(ink.any(0))[0]; a, b, half = cols[0], cols[-1], (cols[0] + cols[-1]) / 2
        s = dict(page=1, system=0, ncol=2, extents=[(a, half), (half, b)], staves=[dict(top=rows[0], bottom=rows[-1], spacing=dpi / 7.2)]); return {'p1.s0': dict(places.shape(s, '', places.frames(str(root / 'work'))), number=1)}
    one, two = read(150), read(300)
    for g in (one['p1.s0']['on_page'], two['p1.s0']['on_page']):
        assert g['staves'][0] == pytest.approx([y, y + 40], abs=1) and [g['bars'][0][0], g['bars'][1][1]] == pytest.approx([x, x + 200], abs=1) and g['rotate'] == turn
    assert places.bar_now('p1.s0.b1', one, two) == 'p1.s0.b1' == places.bar_now('p1.s0.b1', two, one)


def test_in_a_fusion_that_is_not_the_last_word_a_bar_is_also_the_one_of_its_number():
    off = copy.deepcopy(THEN); off['p1.s1']['on_page']['bars'][1][1] = off['p1.s1']['on_page']['bars'][2][0] = 340; one = dict(lengths={'p1.s1.b1': 3}, systems={'p1.s1': dict(staves=['S', 'A'], changes=[{'staff': 0, 'from': 'b1@1', 'voices': 'S Solo'}])})
    assert places.follow(one, dict(shown=THEN), off, rough=True) == (one, {}) and len(follow(one, off)[1]) == 2
    good, lost = places.follow(one, dict(shown=THEN), SPLIT, rough=True); assert good == dict(lengths={}, systems={'p1.s1': dict(staves=['S', 'A'], changes=[])}) and list(lost) == ['lengths p1.s1.b1']


# ---- bars by number
def piece(out, now, answers=None, **k):
    score(out, systems=[(1, g['bars']) for g in now.values()]); (out / 'work' / places.FILE).write_text(json.dumps(now)); return look(out, answers, pages='1', **k)


def spoken(bars):
    return dict(voices={'S': dict(kind='sung', bars=bars)}, unpitched=f'A:{bars}')


def given(out, bars):
    piece(out, THEN); piece(out, THEN, spoken(bars)); assert piece(out, THEN, spoken(bars), go=True) == (True, [])


def test_a_range_by_number_goes_with_its_bars_and_the_new_numbers_are_said_until_they_are_written_down(tmp_path):
    given(tmp_path, '3-6')
    for _ in range(2):
        yes, said = piece(tmp_path, ABOVE, spoken('3-6'), go=True)
        assert yes and [x for x in said if x] == [f'{w}: your answer said bars 3-6. The same bars are counted 7-10 now, and the answer is used for them' for w in ('voice S', 'unpitched A')]
    good = places.in_force(spoken('3-6'), str(tmp_path / 'work'))[0]; assert good == spoken('7-10') and places.counted_now(spoken('3-6'), str(tmp_path / 'work')) == {'voice S': ('3-6', '7-10'), 'unpitched A': ('3-6', '7-10')}
    assert piece(tmp_path, THEN, spoken('3-6'), go=True) == (True, []) and places.counted_now(spoken('3-6'), str(tmp_path / 'work')) == {}          # as they were: nothing is said
    piece(tmp_path, ABOVE, spoken('3-6'), go=True); assert piece(tmp_path, ABOVE, spoken('7-10'), go=True) == (True, [])


@pytest.mark.parametrize('now, words', [(SPLIT, 'What was bar 6 (page 1 system 2 bar 2) is not found where it was on the page. '), (FEWER, 'nor are 1 more of them'), (laid([(0, X), (150, X), (300, X)]), '4 bars that were not there then stand between them now, the first on page 1 system 2 bar 1. ')])
def test_a_range_by_number_stops_once_where_a_bar_is_gone_or_one_nobody_spoke_of_is_there_and_no_number_is_given(tmp_path, now, words):
    given(tmp_path, '3-7'); yes, said = piece(tmp_path, now, spoken('3-7'), go=True); line = next(x for x in said if x.startswith('- voice S'))
    assert not yes and words in line and line.endswith('Please look at the numbers of the bars and say it again with them') and 'counted' not in line
    assert piece(tmp_path, now, spoken('3-7'), go=True) == (True, []) and places.in_force(spoken('3-7'), str(tmp_path / 'work'))[0] == spoken('3-7')          # seen, it is let stand as written
    assert piece(tmp_path, now, spoken('3-7'), go=True) == (True, [])


def test_the_bars_after_the_one_that_was_cut_go_on(tmp_path):
    given(tmp_path, '7-8'); yes, said = piece(tmp_path, SPLIT, spoken('7-8'), go=True); assert yes and 'counted 8-9 now' in said[0]


def test_single_bars_and_several_ranges_in_one_text():
    slots = lambda g: playing_order.slots(places.systems_of(g, {})); one = lambda text: places.recounted(text, dict(at=places.bars_at(text, slots(THEN)), of=THEN), ABOVE, slots(ABOVE))
    assert one('3') == ('7', None) and one('1-2, 4, 6 - 8') == ('5-6, 8, 10-12', None) and one('7-9')[0] is None


def test_bars_of_rest_the_user_put_in_between_are_the_users_own():
    slots = lambda g, r: playing_order.slots(places.systems_of(g, dict(rests=r))); old = dict(at=places.bars_at('3-6', slots(THEN, {})), of=THEN)
    assert places.recounted('3-6', old, ABOVE, slots(ABOVE, {'p1.s2.b0': dict(before=2)})) == ('7-12', None)


def test_a_range_written_anew_is_not_read_as_the_one_before_it(tmp_path):
    given(tmp_path, '3-6'); (tmp_path / 'work' / places.FILE).write_text(json.dumps(ABOVE)); assert places.in_force(spoken('5-6'), str(tmp_path / 'work'))[0] == spoken('5-6')


def test_what_is_shown_is_counted_with_the_bars_of_rest_where_they_are_now(tmp_path):
    said = dict(rests={'p1.s1.b0': dict(before=2)}); piece(tmp_path, THEN); piece(tmp_path, THEN, said, go=True); assert piece(tmp_path, ABOVE, said, go=True) == (True, [])
    slots = json.loads((tmp_path / 'work' / kept.FILE).read_text())['slots']; assert len(slots) == 14 and slots[8:11] == ['p1.s2.b0<1', 'p1.s2.b0<2', 'p1.s2.b0']


# ---- a record of an older version
def older(out):
    p = out / 'work' / kept.FILE; d = json.loads(p.read_text()); bare = lambda shapes: {s: {k: v for k, v in g.items() if k != 'on_page'} for s, g in shapes.items()}
    d['shown'] = bare(d['shown']); d['places'] = {k: dict(x, at=bare(x['at'])) for k, x in d['places'].items()}
    d['ranges'] = {k: dict(bars=x['bars'], at=[x['at'][0], x['at'][-1]], of=bare(x['of'])) for k, x in d['ranges'].items()}; p.write_text(json.dumps(d))


def test_an_older_record_is_compared_as_it_was_and_says_so_where_it_stops(tmp_path):
    said = dict(spoken('3-6'), lengths={'p1.s1.b3': '3'}); piece(tmp_path, THEN); piece(tmp_path, THEN, said); piece(tmp_path, THEN, said, go=True); older(tmp_path); keep = (tmp_path / 'work' / kept.FILE).read_text()
    yes, told = piece(tmp_path, ABOVE, said, go=True); assert not yes and any('voice S: bars 3-6. ' in x and x.endswith(places.OLD) for x in told) and any(x.startswith('- how long a bar is') and x.endswith(places.OLD) for x in told)
    (tmp_path / 'work' / kept.FILE).write_text(keep); assert piece(tmp_path, THEN, said, go=True) == (True, [])          # nothing moved: it passes, and from now on the bars are known
    yes, told = piece(tmp_path, ABOVE, said, go=True); assert yes and 'counted 7-10 now' in told[0] and places.in_force(said, str(tmp_path / 'work'))[0]['lengths'] == {'p1.s2.b3': '3'}


# ---- how many bars a system has
def test_the_number_of_bars_waits_for_the_ranges_by_number_too():
    s = [dict(page=1, system=k, ncol=4) for k in range(2)]; found, _ = bar_counts.take('page 1 system 2 has 5 bars')
    told, bad = bar_counts.lay_down(found, s, spoken('3-6')); assert not told and 'voice S, bars 3-6; unpitched A, bars 3-6' in bad[0]
    out = spoken('1-4'); told, bad = bar_counts.lay_down(found, s, out); assert not bad and out['counts'] == {'p1.s1': 5}


# ---- through the steps
from test_forms_take_effect import drawn  # noqa: E402,F401
import answer, fuse, questions  # noqa: E402


def lower_only(drawn, mp, both):  # noqa: F811
    """the pages as they are found with the upper system of each missing, or with both"""
    mp.setattr(fuse, 'group_systems', lambda img, st: ([[0, 1], [2, 3]] if both else [[2, 3]], img))


def go(drawn, *said):  # noqa: F811
    for x in said:
        drawn.step(answer.main, x)
    drawn.read(); return kept.check(str(drawn.root), '1-2', questions.load_answers(drawn.job), go=True, answered=bool(said))


def test_a_system_more_above_and_the_answers_go_down_with_theirs(drawn, monkeypatch, capsys):  # noqa: F811
    for x in ('answers.json', 'work/' + kept.FILE):
        (drawn.root / x).unlink(missing_ok=True)
    lower_only(drawn, monkeypatch, False); go(drawn); assert go(drawn, 'page 2 system 1 has 5 bars')[0]
    assert go(drawn, 'bar 3 is 3 beats long\nbar 6 beat 3 has a fermata\npage 1 system 1 staff 2 bars 2-3 are S Solo')[0]
    f = json.loads((drawn.root / 'work' / 'fused.json').read_text()); assert [s['ncol'] for s in f['systems']] == [4, 5]
    file = (drawn.root / 'answers.json').read_text(); old = json.loads(file); lower_only(drawn, monkeypatch, True); yes, said = go(drawn); assert (yes, said) == (True, [])
    f = json.loads((drawn.root / 'work' / 'fused.json').read_text()); assert [s['ncol'] for s in f['systems']] == [4, 4, 4, 5] and (drawn.root / 'answers.json').read_text() == file
    assert f['systems'][1]['lengths'][2] == '3' and f['systems'][0]['lengths'][2] == '4'
    now = questions.answers_in_force(drawn.job, str(drawn.root / 'work')); assert now['counts'] == {'p2.s1': 5} and now['lengths'] == {'p1.s1.b2': 3} and list(now['fermatas']) == ['p2.s1.b1'] and list(now['systems']) == ['p1.s1']
    # the next answer writes them down by the names of now, and they are for the systems of now
    capsys.readouterr(); assert go(drawn, 'bar 1 is 2 beats long')[0]; new = json.loads((drawn.root / 'answers.json').read_text())
    assert new['counts'] == now['counts'] and new['lengths'] == {'p1.s0.b0': 2, 'p1.s1.b2': 3} and new['systems'] == now['systems'] and new['fermatas'] == now['fermatas'] != old['fermatas']
    assert questions.answers_in_force(drawn.job, str(drawn.root / 'work'))['lengths'] == new['lengths']


def test_one_that_lost_its_place_and_its_name_too_is_not_dropped_without_a_word(drawn, monkeypatch, capsys):  # noqa: F811
    for x in ('answers.json', 'work/' + kept.FILE):
        (drawn.root / x).unlink(missing_ok=True)
    lower_only(drawn, monkeypatch, True); go(drawn); assert go(drawn, 'bar 3 is 3 beats long\nbar 7 is 2 beats long')[0]; lower_only(drawn, monkeypatch, False); assert not go(drawn)[0]          # the upper system is gone, bar 7 is bar 3
    capsys.readouterr(); drawn.step(answer.main, 'tempo 90'); told = capsys.readouterr().out; new = json.loads((drawn.root / 'answers.json').read_text())
    assert new['lengths'] == {'p1.s0.b2': 2} and 'It is not kept any longer: what you said of another place has its name now' in told and 'how long a bar is, page 1 system 1 bar 3' in told
    lower_only(drawn, monkeypatch, True); drawn.read()


def test_two_that_say_the_same_of_two_systems_are_not_taken_for_one_another_when_they_move(drawn, monkeypatch):  # noqa: F811
    for x in ('answers.json', 'work/' + kept.FILE):
        (drawn.root / x).unlink(missing_ok=True)
    three = lambda n: monkeypatch.setattr(fuse, 'group_systems', lambda img, st: ([[0], [1], [2], [3]][4 - n:], img)); three(3); go(drawn); assert go(drawn, 'bar 1 is 3 beats long\nbar 5 is 3 beats long')[0]
    three(4); assert go(drawn)[0] and go(drawn, 'tempo 90')[0]; new = json.loads((drawn.root / 'answers.json').read_text())['lengths']; assert new == {'p1.s1.b0': 3, 'p1.s2.b0': 3}
    assert questions.answers_in_force(drawn.job, str(drawn.root / 'work'))['lengths'] == new; lower_only(drawn, monkeypatch, True); drawn.read()


def test_the_first_look_at_the_pages_does_not_hold_the_bars_to_their_lines(drawn, monkeypatch):  # noqa: F811
    seen = []; real = places.in_force; monkeypatch.setattr(places, 'in_force', lambda *a, **k: seen.append(k.get('rough', False)) or real(*a, **k)); drawn.step(fuse.main); assert seen[0] is True


def test_the_report_says_the_numbers_a_range_has_now(tmp_path):
    given(tmp_path, '3-6'); piece(tmp_path, ABOVE, spoken('3-6'), go=True)
    assert places.told_of_numbers(places.counted_now(spoken('3-6'), str(tmp_path / 'work'))) == [f'{w}: your answer said bars 3-6. The same bars are counted 7-10 now, and the answer is used for them' for w in ('voice S', 'unpitched A')]


def test_with_the_rule_off_names_and_numbers_are_compared(tmp_path, monkeypatch):
    given(tmp_path, '3-6'); on = places.rules.on; monkeypatch.setattr(places.rules, 'on', lambda r: r != 'answer-same-bar' and on(r))
    assert piece(tmp_path, SPLIT, spoken('3-6'), go=True)[0] is False and follow(dict(lengths={'p1.s1.b1': 3}), SPLIT) == (dict(lengths={'p1.s1.b1': 3}), {})


def test_the_report_has_the_line_of_the_numbers(tmp_path, monkeypatch):
    from test_run_report import _piece
    _piece(tmp_path); (tmp_path / 'answers.json').write_text('{}'); text = lambda: (run.report(str(tmp_path)), (tmp_path / 'out' / 'report.md').read_text())[1]; plain = text()
    monkeypatch.setattr(places, 'counted_now', lambda *a: {'voice S': ('3-6', '7-10')}); line = '- voice S: your answer said bars 3-6. The same bars are counted 7-10 now, and the answer is used for them\n'
    assert line in text() and text().replace(line, '') == plain


SAID = 'bar {} is 3 beats long\nbar {} beat 3 has a fermata\nbar {} note 1 S set G5\npage 2 system {} staff 1 bars {}-{} are S Solo'


def test_what_was_said_of_a_page_goes_on_when_two_of_its_systems_are_said_to_be_others(drawn, capsys):  # noqa: F811
    """a system cut in two, and put together again: what was said of the one below it goes with it, as if it had been said after"""
    def start():
        for x in ('answers.json', 'work/' + kept.FILE):
            (drawn.root / x).unlink(missing_ok=True)
        go(drawn)
    cut = 'page 2 system 1 is two systems, the first has 1 staves'; force = lambda: {k: v for k, v in questions.answers_in_force(drawn.job, str(drawn.root / 'work')).items() if k != 'said'}
    start(); assert go(drawn, SAID.format(13, 14, 15, 2, 15, 16))[0]; first = drawn.files(); capsys.readouterr(); yes, _ = go(drawn, cut); told = capsys.readouterr().out
    assert yes and 'the 4 earlier answers about places on this page go with the staves and bars they were given for' in told and 'taken back' not in told; a, fa = force(), drawn.files(); assert list(a['lengths']) == ['p2.s2.b0']
    start(); assert go(drawn, cut)[0] and go(drawn, SAID.format(17, 18, 19, 3, 19, 20))[0]; b, fb = force(), drawn.files(); assert a == b and fa == fb != first
    start(); assert go(drawn, SAID.format(13, 14, 15, 2, 15, 16))[0] and go(drawn, cut)[0] and go(drawn, 'page 2 systems 1+2 are one system')[0] and drawn.files() == first


@pytest.mark.parametrize('answered', [True, False])
def test_what_was_said_of_the_system_that_is_cut_is_listed_once_one_by_one(drawn, answered):  # noqa: F811
    """answered: --go together with the answer that cuts it, or in a run after it"""
    for x in ('answers.json', 'work/' + kept.FILE):
        (drawn.root / x).unlink(missing_ok=True)
    go(drawn); assert go(drawn, SAID.format(9, 10, 11, 1, 11, 12))[0]; drawn.step(answer.main, 'page 2 system 1 is two systems, the first has 1 staves'); drawn.read(); look_ = lambda a=False: kept.check(str(drawn.root), '1-2', questions.load_answers(drawn.job), go=True, answered=a)
    yes, said = look_(answered); head = 'These answers of yours are NOT used, because the systems they were given for are not the same now:'; i = said.index(head); assert not yes
    assert [x.split(' - ')[0] for x in said[i + 1:i + 5]] == ['- page 2 system 1: staff 1 from bar 3 of the system on: S Solo', '- notes written by hand, page 2 system 1 bar 3', '- how long a bar is, page 2 system 1 bar 1', '- the fermatas of a bar, page 2 system 1 bar 2']
    assert all('the staves of what was page 2 system 1 are not where they were' in x for x in said[i + 1:i + 5]) and said[i + 5].startswith('Give them again')
    assert look_()[0] and not questions.answers_in_force(drawn.job, str(drawn.root / 'work')).get('lengths')
    drawn.step(answer.main, 'page 2 systems 1+2 are one system'); drawn.read(); assert look_()[0] and questions.answers_in_force(drawn.job, str(drawn.root / 'work'))['lengths'] == {'p2.s0.b0': 3}          # one again: they hold again


def test_what_nothing_was_noted_for_is_taken_back_once_and_said_again_it_goes_along(drawn, capsys):  # noqa: F811
    cut = 'page 2 system 1 is two systems, the first has 1 staves'; stored = lambda: questions.load_answers(drawn.job)
    for x in ('answers.json', 'work/' + kept.FILE):
        (drawn.root / x).unlink(missing_ok=True)
    drawn.read(); drawn.step(answer.main, 'bar 13 is 3 beats long'); capsys.readouterr(); assert not (drawn.root / 'work' / kept.FILE).exists()          # no run has noted anything
    assert go(drawn, cut)[0]; told = capsys.readouterr().out
    assert not stored().get('lengths') and '- how long a bar is, page 2 system 2 bar 1 - when this answer was given' in told.replace('  how long', '- how long') and 'say it again after the next run' in told
    assert go(drawn, 'bar 17 is 3 beats long')[0] and list(stored()['lengths']) == ['p2.s2.b0']; capsys.readouterr(); assert go(drawn, 'page 2 systems 1+2 are one system')[0]
    assert list(questions.answers_in_force(drawn.job, str(drawn.root / 'work'))['lengths']) == ['p2.s1.b0'] and 'It is taken back' not in capsys.readouterr().out
