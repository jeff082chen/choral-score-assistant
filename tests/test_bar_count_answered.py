"""How many bars a system has, as the user says it (pipeline/bar_counts.py; rules: count-answered)"""
import copy, json, os, subprocess, sys
from fractions import Fraction as F
import cv2
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import answer, answer_form, bar_counts as B, bars as BAR, fuse, kept, places, playing_order, questions, rules, was_is  # noqa: E402
from test_layout_rules import X0, X1, page, staff  # noqa: E402
from test_set_aside import note  # noqa: E402


def system(p, k, n, top=100, tag='', status='one'):
    return dict(page=p, system=k, ncol=n, lengths=[4] * n, conflicts=[], staves=[dict(top=top, bottom=top + 40, bars=[dict(status=status, L=4, tag=tag) for _ in range(n)])])


PIECE = [system(1, 0, 4), system(1, 1, 3, 300), system(2, 0, 5)]


def lay(said, out=None, systems=PIECE):
    out = {} if out is None else out; found, rest = B.take(said); told, bad = B.lay_down(found, systems, out); return out, told, bad, rest.strip()


@pytest.mark.parametrize('said', ['page 1 system 2 has 5 bars', 'Page 1, system 2 has 5 measures', 'p1 s2 has 5 bars', 'p1s2 has 5 bars', '第 1 頁第 2 系統有 5 小節', '第1頁第2個系統有5個小節'])
def test_it_is_kept_by_the_place_of_the_system(said):
    out, told, bad, rest = lay(said); assert out == dict(counts={'p1.s1': 5}) and not bad and not rest
    assert told == ['page 1 system 2: you say it has 5 bars']          # what comes of it only the fusion shows


@pytest.mark.parametrize('said', ['page 1 system 2 has 5 bars of rest', 'system 2 has 5 bars', 'page 1 system 2 has 5 barsful', '第 1 頁第 2 系統有 5 小節休止', 'page 1 system 2 has N bars'])
def test_other_words_are_not_read_as_one(said):
    assert B.take(said) == ([], said)


def came(was, now, given, new=None, **more):
    """the reply on the piece with these numbers of bars before and after"""
    piece = lambda ns: [dict(s, ncol=n) for s, n in zip(PIECE, ns)]; now = piece(now); now[1].update(more); return B.came_to(piece(was), now, given, set(new or given))


NEXT = 'all of this answer was read by the numbers of the bars as they were; the next one goes by the new list in questions.md'


def test_the_reply_says_what_becomes_of_the_numbers():
    assert lay('page 1 system 1 has 4 bars')[1] == ['page 1 system 1: 4 bars, as it has now']
    assert came((4, 3, 5), (4, 5, 5), {'p1.s1': 5}, count_from='homr', count_anew=True) == ['page 1 system 2: it has 5 bars now and had 3. Every bar after it is counted 2 higher from now on.' + B.anew(dict(count_from='homr', count_anew=True))[:-1], NEXT]
    assert came((4, 3, 5), (4, 2, 5), {'p1.s1': 2}) == ['page 1 system 2: it has 2 bars now and had 3. Every bar after it is counted 1 lower from now on', NEXT]
    assert came((4, 3, 5), (4, 3, 6), {'p2.s0': 6}) == ['page 2 system 1: it has 6 bars now and had 5', NEXT]            # the last system
    assert came((4, 3, 5), (4, 3, 5), {'p1.s1': 3}) == []


def test_a_number_no_reading_has_is_said_at_once():
    read = {'audiveris': [3], 'homr': [3, 4], 'image:barlines': []}; whose = '(Audiveris has 3, homr 3 or 4, the bar lines counted in the picture none)'
    assert came((4, 3, 5), (4, 3, 5), {'p1.s1': 7}, count_read=read) == [f'page 1 system 2: NOT USED, no reading that can be taken has 7 bars there {whose}. It stays at 3 bars, and the bars after it keep their numbers']
    assert came((4, 3, 5), (4, 3, 5), {'p2.s0': 1}) == ['page 2 system 1: NOT USED, no reading that can be taken has 1 bar there. It stays at 5 bars']
    assert came((4, 5, 5), (4, 3, 5), {'p1.s1': 7}, count_read=read)[0].endswith(f'{whose}. It has 3 bars again, as read; before this answer it had 5. Every bar after it is counted 2 lower from now on')          # another number was in force
    two = came((4, 3, 5), (6, 3, 5), {'p1.s0': 6, 'p1.s1': 7, 'p2.s0': 9}, ('p1.s0', 'p1.s1')); assert len(two) == 3 and 'NOT USED' in two[1] and two[2] == NEXT
    lines = ['page 1 system 2, number of bars: as read -> 7', 'page 1 system 1, number of bars: as read -> 6', 'tempo']
    assert B.not_used(lines, two) == [lines[0] + ' (not used, see above)', *lines[1:]]


def test_what_the_readings_have_instead_is_noted_on_that_system():
    s = lambda slot, n, top, **read: dict(system(1, slot, n, top), count_read=dict({k: [] for k in B.WHOSE}, **read)); ss = copy.deepcopy(PIECE)
    steps = [({}, [s(0, 4, 300, homr=[8]), s(1, 3, 330, homr=[9]), s(1, 3, 300, homr=[4], audiveris=[3]), dict(PIECE[2], count_read=dict(audiveris=[9], homr=[], **{'image:barlines': []}))], None), ({}, [s(1, 3, 300, homr=[3, 4])], None)]
    assert B.put_in(ss, {'p1.s1': 7}, steps) == [] and ss[1]['count_read'] == {'audiveris': [3], 'homr': [3, 4], 'image:barlines': []} and ss[0] == PIECE[0] and ss[2] == PIECE[2]


def test_a_staff_without_bar_lines_counts_for_nothing(monkeypatch):
    monkeypatch.setattr(fuse, 'image_barlines', lambda *a: None); A = {0: dict(extents=None), 1: dict(extents=[(0, 1), (1, 2)])}
    assert fuse.bars_counted([0, 1], [{}, {}], A, {}, None) == {'audiveris': [2], 'homr': [], 'image:barlines': []}


def test_a_number_that_was_not_used_said_again_or_taken_back():
    assert lay('page 1 system 2 has 3 bars', dict(counts={'p1.s1': 3}))[1] == ['page 1 system 2: 3 bars, as it has now']
    was = dict(counts={'p1.s1': 7}); assert lay('page 1 system 2 has 7 bars', copy.deepcopy(was))[:2] == (was, ['page 1 system 2: NOT USED, you gave 7 bars before, and no reading that can be taken has that many there. It stays at 3 bars'])
    assert lay('page 1 system 2 has as many bars as read', copy.deepcopy(was))[1] == ['page 1 system 2: as many bars as read, as it has now: the number you gave was not used']
    assert 'Where that is another number' in lay('page 1 system 2 has as many bars as read', dict(counts={'p1.s1': 3}))[1][0]


@pytest.mark.parametrize('said,why', [('page 1 system 3 has 5 bars', 'page 1 has 2 systems'), ('page 1 system 0 has 5 bars', 'has 2 systems'), ('page 1 system 1 has 0 bars', '1 to 40'), ('page 1 system 1 has 41 bars', '1 to 40'),
                                      ('page 1 system 1 has as many bars as read', 'nothing to take back'), ('page 1 system 1 has 5 bars\npage 1 system 1 has 6 bars', 'two numbers')])
def test_what_cannot_be_is_told(said, why):
    out, told, bad, _ = lay(said); assert out.get('counts') in (None, {}) and not told and bad and all(why in x for x in bad)


def test_it_is_taken_back():
    for said in ('page 1 system 2 has as many bars as read', '第 1 頁第 2 系統的小節數照讀到的'):
        out, told, bad, rest = lay(said, dict(counts={'p1.s1': 3})); assert out == {} and told and not bad and not rest


# ---- answers that name bars of that system by number
@pytest.mark.parametrize('was,words', [(dict(lengths={'p1.s1.b2': 3}), 'how long a bar is (bar 7)'), (dict(notes={'p1.s1.b0@1': [dict(staff=0, op='drop')]}), 'notes written by hand (bar 5)'),
                                       (dict(order=dict(times=[{'from': 'p1.s0.b0', 'to': 'p1.s1.b1', 'times': 3}])), 'how often bars are played (bar 6)'),
                                       (dict(systems={'p1.s1': dict(changes=[{'staff': 0, 'from': 'b1', 'to': None, 'voices': 'S'}])}), 'who sings from a bar on (bar 6)')])
def test_with_answers_by_bar_in_that_system_it_waits_and_says_which(was, words):
    out, told, bad, _ = lay('page 1 system 2 has 5 bars', copy.deepcopy(was)); assert out == was and not told and words in bad[0] and 'Take these back first' in bad[0]
    assert not lay('page 1 system 2 has 3 bars', copy.deepcopy(was))[2]                  # as many as now: no number changes
    assert not lay('page 2 system 1 has 6 bars', copy.deepcopy(was))[2]                  # another system
    assert 'Take these back first' in lay('page 1 system 2 has as many bars as read', dict(copy.deepcopy(was), counts={'p1.s1': 3}))[2][0]


def test_what_changes_is_told():
    assert B.take('bar 2 is 3 beats long\npage 1 system 2 has 5 bars')[1].strip() == 'bar 2 is 3 beats long'
    before, after = dict(counts={'p1.s1': 3}), dict(counts={'p1.s1': 5, 'p2.s0': 6})
    assert B.changed(before, after, PIECE) == ['page 1 system 2, number of bars: 3 -> 5', 'page 2 system 1, number of bars: as read -> 6']


# ---- the file, and whether the place is still there
def test_the_form_in_the_file():
    good, bad = answer_form.split(dict(counts={'p1.s1': 5, 'p1.s0': 0, 'p1.s0.b1': 5, 'p2.s0': 41, 'p3.s0': '5', 'p4.s0': True})); assert good['counts'] == {'p1.s1': 5} and len(bad) == 5


def test_a_number_no_reading_has_is_told_and_not_in_force(tmp_path):
    now = {places.slot(s): places.shape(s) for s in PIECE}; places.numbered(now, PIECE)
    given = dict(counts={'p1.s1': 5, 'p2.s0': 5}); held, lost = places.in_force(given, str(tmp_path), now)
    assert held['counts'] == {'p2.s0': 5} and lost['counts p1.s1'].endswith(' - no reading that can be taken has 5 bars there. It has 3 bars')
    assert B.wanted(given, str(tmp_path), now) == given['counts']                      # what fuse.py goes by: the number itself is no reason
    (tmp_path / kept.FILE).write_text(json.dumps(dict(shown={'p1.s1': dict(now['p1.s1'], staves=[[900, 940]])})))
    assert B.wanted(given, str(tmp_path), now) == {'p2.s0': 5}                         # given for other staves
    assert B.reported(given['counts'], PIECE) == ['- page 1 system 2: you said 5 bars, and no reading that can be taken has 5 bars there. It has 3 bars.',
                                                  '- page 2 system 1: 5 bars. "page 2 system 1 has as many bars as read" takes it back.']


# ---- which reading the system is taken from
def test_a_system_is_put_in_from_the_reading_its_page_was_taken_from():
    both = lambda x, y: dict(x, tag='both'); new = lambda tag, n=5, top=300, whose='homr': [dict(system(1, 1, n, top), tag=tag, count_from=whose)]; at = {'p1.s1': 5}
    def put(*steps):
        ss = copy.deepcopy(PIECE); done = B.put_in(ss, at, steps); assert ss[0] == PIECE[0] and ss[2] == PIECE[2]; return done, ss[1].get('tag')
    a, b = new('a'), new('b')
    assert put(({}, a, None), ({1: None}, b, both)) == (['p1.s1'], 'both')
    assert put(({}, a, None), ({1: 'alt'}, b, both)) == (['p1.s1'], 'b') and put(({}, a, None), ({1: 'main'}, b, both)) == (['p1.s1'], 'a')
    assert put(({}, a, None), ({1: 'alt'}, new('b', 4), both)) == (['p1.s1'], 'a') and put(({}, new('a', 4), None), ({1: 'main'}, b, both)) == (['p1.s1'], 'b')   # the other, where only it has that number
    assert put(({}, new('a', 4), None), ({1: None}, new('b', 3), both)) == ([], None) and put(({}, new('a', 5, 330), None)) == ([], None)                     # none; other staves
    assert put(({}, [], None), ({1: None}, b, both)) == (['p1.s1'], 'b')
    aud, img = (lambda t: new(t, whose='audiveris')), (lambda t: new(t, whose='image:barlines'))          # whose number it is goes before which reading the page is from
    for whole in (None, 'alt', 'main'):
        assert put(({}, aud('a'), None), ({1: whole}, b, both))[1] == 'a' and put(({}, a, None), ({1: whole}, aud('b'), both))[1] == 'b' and put(({}, a, None), ({1: whole}, img('b'), both))[1] == 'a'
    assert put(({}, aud('a'), None), ({1: None}, aud('b'), both))[1] == 'both' and put(({}, aud('a'), None), ({1: 'alt'}, aud('b'), both))[1] == 'b'



def test_as_many_bars_as_read_leaves_it_as_it_is(monkeypatch):
    ss = [dict(copy.deepcopy(PIECE[1]), count_from='homr')]; B.put_in(ss, {'p1.s1': 3}, [({}, copy.deepcopy(ss), None)]); assert B.decisions.KEY not in ss[0]
    # homr's three staves carried it against Audiveris, one staff of which has as many bars too: that one is not looked for
    sts = [staff(100), staff(160), staff(220)]; ext = lambda n: [(X0 + k * 90, X0 + (k + 1) * 90) for k in range(n)]; monkeypatch.setattr(fuse, 'image_barlines', lambda *a: None)
    A = {j: dict(extents=ext(n), kind='voice') for j, n in enumerate((4, 4, 5))}; H = {j: dict(events=[note(X0 + 60 + 100 * k, k) for k in range(5)]) for j in range(3)}
    was, now = (fuse.system_columns([0, 1, 2], sts, A, H, None, [], c) for c in (None, 5)); assert was[:2] == now[:2] and was[1] is True


def test_the_report_names_what_is_not_sure():
    check = [dict(bar=n) for n in (1, 6, 6, 7, 9)]; one, two = B.reported({'p1.s1': 3, 'p2.s0': 5}, [*PIECE[:1], dict(PIECE[1], count_from='audiveris'), dict(PIECE[2], count_from='image:barlines', count_anew=True)], check)
    assert 'The length of bars 6-7 is not sure (see "Bar lengths to check"): if it is wrong on the page, say how long it is, as "bar 6 is 3 beats long".' in one and 'Audiveris' not in one and 'listen' not in one          # as it was read: nothing was taken anew
    assert B.FROM['image:barlines'] in two and 'The length of bar 9 is' in two and 'not sure' not in B.reported({'p1.s1': 3}, PIECE, [dict(bar=1)])[0]


@pytest.mark.parametrize('whose,words', [('audiveris', 'as Audiveris read it now'), ('homr', 'as homr read it now'), ('image:barlines', 'at the bar lines counted in the picture now')])
def test_a_system_read_anew_says_from_whom(whose, words):
    ss = [*PIECE[:1], dict(PIECE[1], count_from=whose, count_anew=True), PIECE[2]]; line, = B.reported({'p1.s1': 3}, ss); told = B.came_to(PIECE, ss, {'p1.s1': 3, 'p2.s0': 5}, {'p1.s1', 'p2.s0'})
    assert line.startswith('- page 1 system 2: 3 bars. ') and words in line and 'every bar of this system were taken anew: please listen to it once with the page before you. "page 1 system 2 has as many' in line
    assert len(told) == 1 and told[0].startswith('page 1 system 2: ') and words in told[0] and 'please listen' in told[0] and B.came_to(PIECE, ss, {'p2.s0': 5}, {'p2.s0'}) == []


def test_only_what_was_read_otherwise_is_marked():
    e = lambda p: [dict(status='one', events=[dict(pitches=[p])])]; s = lambda p, n=1: dict(system(1, 1, n, 300), count_from='homr', staves=[dict(top=300, bottom=340, bars=e(p) * n)])
    for new, n, marked in ((s('C'), 1, False), (s('D'), 1, True), (s('C', 2), 2, True)):
        ss = [s('C')]; B.put_in(ss, {'p1.s1': n}, [({}, [copy.deepcopy(new)], None)]); assert ss[0].get('count_anew', False) is marked


def test_how_a_page_is_taken():
    a, b = ([system(1, 0, 3, status=x), system(1, 1, 3, 300, status=y)] for x, y in (('one', 'agree'), ('agree', 'agree')))
    assert fuse.taken_whole(a, b) is None and fuse.taken_whole(a, b[:1]) == 'main' and fuse.taken_whole(a[:1], b) == 'alt'


# ---- in the fusion itself: two pages of two systems, homr reads two bars; Audiveris reads three in its other reading
def job(tmp_path, monkeypatch, answers, second=(3, 2)):
    import lyric_text, voices as V
    sts = [staff(100), staff(400)]; work = tmp_path / 'work'; (work / 'pages').mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(work / 'pages' / 'p-001.png'), page(sts, [550, X1 - 1]))
    for v in ('', '-rect'):
        d = work / 'omr' / ('audiveris' + v) / 'p-001'; d.mkdir(parents=True, exist_ok=True); (d / 'x.mxl').write_text('')
    for name, d in (('../job.json', dict(pdf='x.pdf', work='work', pages='1')), ('staves.json', {'1': sts}), ('page_info.json', {'1': dict(w=1200, h=600)}), ('../answers.json', answers)):
        (work / name).write_text(json.dumps(d))
    ev = lambda n: [dict(note(X0 + (k + .5) * (X1 - X0) / n, k), clef=['G', 2, 0], key=0, time=None, repeat=(0, 0), endings=[], voice=1, staff=1, mlen=F(1)) for k in range(n)]
    def homr(*a):
        ns = second if fuse.readings.AUD_VARIANT == '' else (2, 2); return {k: dict(events=ev(n), clef=['G', 2, 0], kind=None) for k, n in enumerate(ns)}
    monkeypatch.setattr(fuse, 'read_homr', homr); monkeypatch.setattr(fuse, 'read_audiveris', lambda *a: {}); monkeypatch.setattr(fuse, 'audiveris_staves', lambda *a: [])
    monkeypatch.setattr(fuse, 'group_systems', lambda img, st: ([[0], [1]], img)); monkeypatch.setattr(V, 'ocr_words', lambda *a, **k: []); monkeypatch.setattr(V, 'margin_name', lambda *a: 'S')
    monkeypatch.setattr(lyric_text, 'read', lambda *a, **k: {}); monkeypatch.setattr(sys, 'argv', ['fuse.py', str(tmp_path / 'job.json')]); fuse.main()
    d = json.loads((work / 'fused.json').read_text()); return d['systems'], json.loads((work / places.FILE).read_text()), json.loads((work / 'decisions.json').read_text())


def test_only_the_system_spoken_of_changes(tmp_path, monkeypatch):
    was, _, _ = job(tmp_path, monkeypatch, {}); assert [s['ncol'] for s in was] == [2, 2]
    now, there, made = job(tmp_path, monkeypatch, dict(counts={'p1.s0': 3})); assert [s['ncol'] for s in now] == [3, 2] and now[1] == was[1] and 'count_read' not in now[0]
    assert there['p1.s0']['bars'] == 3 and [(d['before'], d['after']) for d in made['decisions'] if d['rule'] == 'count-answered' and d['field'] == 'ncol'] == [(2, 3)]


def test_without_a_reading_of_that_many_bars_nothing_changes(tmp_path, monkeypatch):
    was, _, _ = job(tmp_path, monkeypatch, {}); now, there, _ = job(tmp_path, monkeypatch, dict(counts={'p1.s0': 7})); assert now[0].pop('count_read') == {'audiveris': [], 'homr': [2, 3], 'image:barlines': [2]} and now == was and there['p1.s0']['bars'] == 2


def test_the_rule_turned_off(tmp_path, monkeypatch):
    was, _, _ = job(tmp_path, monkeypatch, {}); monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'count-answered'}); assert job(tmp_path, monkeypatch, dict(counts={'p1.s0': 3}))[0] == was


def test_a_page_with_an_answer_is_taken_from_the_reading_it_was_taken_from_without(tmp_path, monkeypatch):
    """the other reading has the system the user spoke of in as many bars, and more bars that agree: the page stays with the first"""
    taken = []; real = fuse.taken_whole; monkeypatch.setattr(fuse, 'taken_whole', lambda m, a: taken.append([[s['ncol'] for s in x] for x in (m, a)]) or real(m, a))
    job(tmp_path, monkeypatch, dict(counts={'p1.s0': 3})); assert taken and all(x == [[2, 2], [3, 2]] or x[0] == x[1] for x in taken[:2])


# ---- the bar lines of a reading with that many bars
def test_whose_bar_lines_are_taken(monkeypatch):
    sts = [staff(100), staff(160)]; ext = lambda n: [(X0 + k * 100, X0 + (k + 1) * 100) for k in range(n)]; A = {0: dict(extents=ext(4)), 1: dict(extents=ext(3))}; span = dict(x0=X0, x1=X1)
    H = {0: dict(events=[note(X0 + 60 + 100 * k, k) for k in range(5)])}; monkeypatch.setattr(fuse, 'image_barlines', lambda *a: ext(6))
    got = lambda n: fuse.columns_of(n, [0, 1], sts, A, H, None, span, sts[0]['spacing'])
    assert got(3) == (ext(3), False, 'audiveris') and got(4)[2] == 'audiveris' and got(5)[1:] == (True, 'homr') and len(got(5)[0]) == 5 and got(6) == (ext(6), False, 'image:barlines') and got(7) is None
    monkeypatch.setattr(fuse, 'out_of_order', lambda e, sp: '1 and 2' if len(e) == 3 else ''); assert got(3) is None           # bars that run into each other are no reading


@pytest.mark.parametrize('audiveris,homr,count,whose', [(4, 5, 4, 'audiveris'), (None, 5, 5, 'homr'), (4, 5, 5, 'homr'), (4, 5, 6, 'image:barlines')])
def test_a_count_the_user_gave_settles_it(monkeypatch, audiveris, homr, count, whose):
    sts = [staff(100), staff(160)]; ext = lambda n: [(X0 + k * 100, X0 + (k + 1) * 100) for k in range(n)]; monkeypatch.setattr(fuse, 'image_barlines', lambda *a: ext(6))
    A = {j: dict(extents=ext(audiveris), kind='voice') for j in (0, 1)} if audiveris else {}; H = {0: dict(events=[note(X0 + 60 + 100 * k, k) for k in range(homr)])}
    columns = lambda c: (lambda made: (*fuse.system_columns([0, 1], sts, A, H, None, made, c), [m[3] for m in made if m[:2] == ('count-answered', 'from')]))([])
    was, now = columns(None), columns(count); assert len(now[0]) == count and now[2] is None and now[3] == [whose] and was[3] == []
    assert not audiveris or 'bar count' in was[2]                          # the line of the report is there without the answer


def test_an_answer_about_a_bar_the_system_has_only_now(tmp_path, monkeypatch):
    lines = lambda *a: [(X0 + k * 100, X0 + (k + 1) * 100) for k in range(3)]; monkeypatch.setattr(fuse, 'image_barlines', lines)          # only the image has three
    now, _, _ = job(tmp_path, monkeypatch, dict(counts={'p1.s0': 3}, lengths={'p1.s0.b2': '5/2'}), second=(2, 2)); assert now[0]['count_from'] == 'image:barlines' and [F(L) for L in now[0]['lengths']][2] == F(5, 2)


# ---- the report
def test_the_line_about_the_bar_count_says_how_to_answer():
    ss = copy.deepcopy(PIECE); assert B.how(ss)['p1.s1'] == '. Where the page shows another number of bars, say it: "page 1 system 2 has N bars"'
    assert B.COUNTED.search('bar count: audiveris 4, homr 5, image 5 -> kept 4') and B.COUNTED.search('bar extents: x; bar count: y') and not B.COUNTED.search('key: the bar count: no')


def test_through_answer_py(tmp_path, monkeypatch, capsys):
    """what else the answer says goes by the bars as they are counted now, and holds the count back where it names a bar of that system; the model is not asked"""
    monkeypatch.setattr(answer.guide, 'ask', lambda *a: pytest.fail('the model is not to be asked')); (tmp_path / 'work').mkdir()
    ss = [dict(s, staves=[dict(s['staves'][0], clef=['G', 2, 0], bars=[{} for _ in range(s['ncol'])])], lengths=['4'] * s['ncol']) for s in PIECE]
    voices = dict(voices=['S'], flags=[], systems=[dict(page=s['page'], system=s['system'], layout_read='v:S', staves=[dict(role='voice', voices=['S'])]) for s in ss])
    def run(said, first=None):
        for name, d in (('job.json', dict(pdf='x.pdf', work='work')), ('work/fused.json', dict(systems=ss)), ('work/voices.json', voices), *([('answers.json', first)] if first is not None else [])):
            (tmp_path / name).write_text(json.dumps(d))
        monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), said]); answer.main(); return json.loads((tmp_path / 'answers.json').read_text()), capsys.readouterr().out
    asked = []; fused_so = dict(systems=[ss[0], dict(ss[1], ncol=5, count_from='homr', count_anew=True), ss[2]])          # there are no engine readings here to fuse again
    monkeypatch.setattr(answer, 'put_together', lambda job, work, ahead, how, given: asked.append(given) or fused_so)
    a, out = run('page 1 system 2 has 5 bars\\nbar 9 is 3 beats long'.replace('\\n', '\n'), {})
    assert a['counts'] == {'p1.s1': 5} and a['lengths'] == {'p2.s0.b1': 3} and not a['confirmed'] and not a['unclear'] and 'page 1 system 2, number of bars: as read -> 5' in out and 'it has 5 bars now and had 3. Every bar after it is counted 2 higher' in out and 'is not worked out here' in out
    assert 'as homr read it now' not in out.replace(B.FROM['homr'], '', 1) and out.count(B.FROM['homr']) == 1          # once, and with a length in the same answer too
    a, out = run('page 1 system 2 has 5 bars', {}); assert B.FROM['homr'] in out and 'is not worked out here' not in out and asked[-1] == 'the number of bars'
    n = len(asked); a, out = run('page 1 system 2 has as many bars as read', dict(counts={'p1.s1': 5})); assert len(asked) == n and 'taken anew' not in out
    a, out = run('page 1 system 2 has 5 bars', dict(counts={'p1.s1': 5})); assert len(asked) == n and 'taken anew' not in out          # said before: nothing new
    a, out = run('page 1 system 2 has as many bars as read\nbar 10 is 3 beats long', dict(counts={'p1.s1': 5})); assert a['lengths'] and len(asked) == n and 'is not worked out here' in out          # taken back: nothing to say of it
    now = lambda new, old: answer.done_now('job.json', str(tmp_path / 'work'), dict(systems=ss), voices, new, old); n = len(asked)
    told, = now(dict(counts={'p1.s1': 5}, joins=[['p1.st0', 'p1.st1']]), {}); assert told.startswith('whether a reading has the number of bars you gave') and len(asked) == n
    assert now(dict(joins=[['p1.st0', 'p1.st1']]), {}) == [] and now(dict(counts={'p1.s1': 5}, joins=[['p1.st0', 'p1.st1']]), dict(joins=[['p1.st0', 'p1.st1']])) == B.came_to(ss, fused_so['systems'], {'p1.s1': 5}, {'p1.s1'})
    for also in (dict(notes={'p2.s0.b0@1': [dict(staff=0, op='drop')]}), dict(order=dict(left_out=[{'from': 'p2.s0.b0', 'to': 'p2.s0.b1'}]))):          # what else the answer says of bars is not lost sight of
        told = now(dict(also, counts={'p1.s1': 5}), {}); assert len(told) == 3 and told[0].startswith('page 1 system 2: ') and 'is not worked out here' in told[2]
    monkeypatch.setattr(answer, 'done_now', lambda *a: [])          # there are no engine readings here to fuse again
    a, out = run('page 1 system 2 has 5 bars\nbar 6 is 3 beats long', {}); assert not a.get('counts') and a['lengths'] and 'NOT APPLIED: page 1 system 2 has 5 bars: answers of yours name bars' in out
    a, out = run('page 1 system 2 has 5 bars\nbar 6 is as long as read'); assert a['counts'] == {'p1.s1': 5} and not a.get('lengths')
    a, out = run('page 1 system 2 has 5 bars', {}); assert a['counts'] == {'p1.s1': 5}          # alone: no word is left for the model
    monkeypatch.setattr(answer.guide, 'ask', lambda *a: dict(voices=[], renames=[], reading_options=[], settings={}, confirmed=True, unclear=[]))
    a, out = run('page 1 system 2 has 5 bars, and yes, go on', {}); assert a['counts'] and not a['confirmed']          # it changes the reading, which is shown first
