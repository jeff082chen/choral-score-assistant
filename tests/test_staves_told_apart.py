"""What the user counts on the page and what the program has there: systems next to a staff an engine added (fuse.hand_joined), an answer about systems that does not fit
the staves found now (fuse.laid_together, places.not_fitting, kept.check), the staves of a system named in the reply (answer.staves_there), and an A that is the alto (answer.without_article)"""
import collections, json, os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import answer, fuse, kept, questions, system_cuts, voices as V  # noqa: E402
from test_forms_take_effect import drawn  # noqa: E402,F401
from test_layout_rules import X0, X1, staff  # noqa: E402

STS = [staff(100 + 60 * k) for k in range(6)]
ADDED = staff(310)                                  # between staves 3 and 4 of the image, counted from 0


def joined(groups, *said, extra=(ADDED,)):
    staves = sorted([*STS, *extra], key=lambda x: x['lines'][0])
    return fuse.hand_joined(groups, fuse.joins_of({'joins': list(said)}, 1), staves, STS)[0]


def test_an_added_staff_at_the_edge_of_the_next_system_stops_no_answer():
    # staves of the page: 0-3 of the image, 4 the added one, 5 and 6 the last two of the image
    assert joined([[0, 1], [2, 3], [4, 5, 6]], 'p1.st0-3') == [[0, 1, 2, 3], [4, 5, 6]]                  # the first staff of the system below
    assert joined([[0, 1, 2, 3, 4], [5], [6]], 'p1.st4-5') == [[0, 1, 2, 3, 4], [5, 6]]                  # the last staff of the system above
    assert joined([[0, 1], [2, 3, 4], [5, 6]], 'p1.st2-5') == [[0, 1], [2, 3, 4, 5, 6]]                  # between the two that are one
    assert joined([[0, 1, 2, 3], [4], [5, 6]], 'p1.st0-3') == [[0, 1, 2, 3, 4], [5, 6]]                  # one alone goes with the staves over it, as before
    with pytest.raises(fuse.JoinAnswer):
        joined([[0, 1], [2, 3, 4, 5], [6]], 'p1.st0-3')                                                  # a staff the image found reaches out


def test_only_the_answers_that_do_not_fit_are_left_out():
    left = {}; told = fuse.joins_of({'joins': ['p1.st0-1', 'p1.st3-5']}, 1); groups = [[0], [1], [2, 3], [4, 5]]
    assert fuse.laid_together(groups, told, STS, STS, [], left)[0] == [[0, 1], [2, 3], [4, 5]] and left == {'p1.st3-5': [280, 340, 400]}
    left = {}; assert fuse.laid_together(groups, [], STS, STS, [('p1.st5', 5), ('p1.st6', 6), ('p1.st9', 9)], left)[0] == [[0], [1], [2, 3], [4], [5]] and left == {'p1.st6': [], 'p1.st9': []}


@pytest.fixture
def three(drawn, monkeypatch):
    """page 2 has three systems now, and the first staff of the last one was added by an engine"""
    read, groups = fuse.read_homr, fuse.group_systems; more = dict(staff(340))
    monkeypatch.setattr(fuse, 'audiveris_staves', lambda work, p: [more] if p == 2 else [])
    monkeypatch.setattr(fuse, 'read_homr', lambda work, p, staves: {k: read(work, p, staves)[j] for k, j in enumerate((0, 1, 0, 2, 3))} if p == 2 else read(work, p, staves))
    monkeypatch.setattr(fuse, 'group_systems', lambda img, st: ([[0], [1], [2, 3, 4]], img) if len(st) == 5 else groups(img, st)); monkeypatch.setattr(fuse, 'joined_groups', lambda g, st, img: (g, {}))
    monkeypatch.setattr(V, 'margin_name', lambda gray, st, *a: {100: 'S', 180: 'T', 340: 'S', 500: 'A', 580: 'T'}[st['lines'][0] if 'lines' in st else st['top']])
    (drawn.root / 'answers.json').unlink(missing_ok=True); (drawn.root / 'work' / 'kept.json').unlink(missing_ok=True); drawn.read(); return drawn


def sizes(d):
    return [len(s['staves']) for s in json.loads((d.root / 'work' / 'fused.json').read_text())['systems'] if s['page'] == 2]


@pytest.mark.parametrize('said', ['page 2 systems 1+2 are one system', '第 2 頁第 1、2 系統是同一個系統'])
def test_two_systems_over_one_that_begins_with_an_added_staff_are_put_together(three, said):
    assert sizes(three) == [1, 1, 3]; three.step(answer.main, said); three.read(); assert sizes(three) == [2, 3] and 'answers_not_fitting' not in json.loads((three.root / 'work' / 'fused.json').read_text())


@pytest.mark.parametrize('said', ['page 2 systems 1+2 are one system', '第 2 頁第 1、2 系統是同一個系統'])
def test_the_reply_says_which_added_staves_go_in_too(three, monkeypatch, capsys, said):
    """a system of nothing but an added staff, right under the two that are put together, is put in with them: the reply says so and names the staves"""
    groups = fuse.group_systems; monkeypatch.setattr(fuse, 'group_systems', lambda img, st: ([[0], [1], [2], [3, 4]], img) if len(st) == 5 else groups(img, st)); three.read(); assert sizes(three) == [1, 1, 1, 2]
    capsys.readouterr(); three.step(answer.main, said); told = capsys.readouterr().out
    assert ('page 2: systems 1 and 2 are one system (joined by your answer). As read here, these staves go into it, from the top: staff 1 of system 1; staff 1 of system 2; staff 1 of system 3. '
            'Not found in the picture, but added by a reading program: staff 1 of system 3. System 3 goes in too, though you did not name it: it has no staff that was found in the picture, '
            'and it stands next to them. Please check on the page that it belongs there. The names of the staves') in told, told
    three.read(); assert sizes(three) == [3, 2]


def test_the_reply_names_no_staves_where_none_was_added(three, capsys):
    capsys.readouterr(); three.step(answer.main, 'page 2 systems 1+2 are one system'); assert 'go into it' not in capsys.readouterr().out


def test_what_the_reply_says_goes_in_is_what_fusion_puts_in():
    """every way to divide six staves of the picture and up to three added ones into systems, any two neighbours put together"""
    import itertools, random
    seen = collections.Counter(); r = random.Random(5); tops = [x['lines'][0] for x in STS]
    for _ in range(4000):
        page = sorted([*STS, *(staff(y) for y in r.sample([70, 130, 190, 250, 310, 370, 430, 460], r.randint(0, 3)))], key=lambda x: x['lines'][0]); n = len(page)
        cut = sorted(r.sample(range(1, n), r.randint(1, n - 1))); groups = [list(range(a, b)) for a, b in itertools.pairwise([0, *cut, n])]
        here = [dict(page=1, staves=[dict(top=page[j]['lines'][0], y=page[j]['lines'][2], spacing=10) for j in g]) for g in groups]; a = r.randint(1, len(here) - 1); joins = questions.staves_joined(here[a - 1], here[a], {1: tops})
        if not joins:
            continue
        said = answer.put_in_with(here, a, a + 1, tops); got = fuse.hand_joined(groups, fuse.joins_of({'joins': [joins]}, 1), page, STS)[0]; whole = next(g for g in got if set(groups[a - 1]) <= set(g))
        if not set(groups[a]) <= set(whole):          # nothing but an added staff was named, and it stands somewhere else than between them
            seen['apart'] += 1; continue
        named = {j for k, g in enumerate(groups, 1) if k in (a, a + 1) or f'System {k} goes in too' in said for j in g}; assert named == set(whole), (groups, a, joins, said, got)
        added = [j for j in whole if page[j]['lines'][0] not in tops]; assert bool(said) == bool(added); seen['too' if 'goes in too' in said else 'added' if said else 'none'] += 1
    assert min(seen[k] for k in ('too', 'added', 'none')) > 50 and not seen['apart'], seen


@pytest.mark.parametrize('old', [dict(joins=['p2.st1-2']), dict(cuts=['p2.st7']), dict(joins=['p2.st0-9'])])
def test_an_answer_that_does_not_fit_stops_the_run_once_and_another_takes_its_place(three, capsys, old):
    path = three.root / 'answers.json'; path.write_text(json.dumps(old)); three.read(); assert sizes(three) == [1, 1, 3]; name = next(f'{k} {v[0]}' for k, v in old.items()); root = str(three.root)
    look = lambda **k: kept.check(root, None, json.loads(path.read_text()), **k)
    on, told = look(go=True); text = '\n'.join(told); assert not on and 'The program reads there now: system 1: staff 1; system 2: staff 2; system 3: staves 3-5.' in text and 'page 2 systems A+B are one system' in text
    assert look(go=True)[0] and name in json.loads((three.root / 'work' / 'kept.json').read_text())['passed_over'] and look(go=True)[0]          # seen, and let go
    three.step(answer.main, 'page 2 systems 1+2 are one system'); three.read(); a = json.loads(path.read_text()); assert a['joins'] == ['p2.st0-1'] and not a.get('cuts') and sizes(three) == [2, 3]
    assert 'NOT used' not in '\n'.join(look(go=True)[1])


def test_an_answer_about_another_page_stays(three):
    path = three.root / 'answers.json'; path.write_text(json.dumps(dict(joins=['p1.st0-9', 'p2.st1-2']))); three.read(); three.step(answer.main, 'page 2 systems 1+2 are one system'); assert json.loads(path.read_text())['joins'] == ['p1.st0-9', 'p2.st0-1']


def test_one_that_is_cut_takes_its_place_too(three):
    path = three.root / 'answers.json'; path.write_text(json.dumps(dict(joins=['p2.st1-2']))); three.read(); three.step(answer.main, '第 2 頁第 3 系統是兩個系統，上面的有 2 行'); a = json.loads(path.read_text())
    assert not a.get('joins') and a['cuts'] == ['p2.st3']; three.read(); assert sizes(three) == [1, 1, 2, 1]


@pytest.mark.parametrize('said, now', [('page 2 system 2 staff 1 is A', 'staff 1 is A; staff 2 is T'), ('page 2 system 2 staff 1 sounds an octave lower', 'staff 1 is S, an octave lower than written; staff 2 is T'),
                                       ('第 2 頁第 2 系統第 1 行低八度', 'staff 1 is S, an octave lower than written; staff 2 is T'), ('第 2 頁第 2 系統第 2 行是 A solo', 'staff 1 is S; staff 2 is A Solo'),
                                       ('page 2 system 2 staff 1 bars 14-15 are A solo', 'staff 1 is S (in some bars A Solo); staff 2 is T')])
def test_the_reply_names_every_staff_of_the_system(drawn, capsys, said, now):
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); capsys.readouterr(); drawn.step(answer.main, said); told = capsys.readouterr().out
    assert told.count('as the program reads it, from the top') == 1 and f'page 2 system 2 has 2 staves as the program reads it, from the top: {now}\n' in told


def test_an_answer_that_names_no_staff_by_number_gets_no_such_list(drawn, capsys):
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); capsys.readouterr(); drawn.step(answer.main, 'tempo 72\nbar 12 is 3 beats long'); assert 'as the program reads it' not in capsys.readouterr().out


TAKEN = {'A Solo': 'A Solo', 'A solo': 'A Solo', 'A soloist': 'A Solo', 'A-solo': 'A Solo', 'A Lead': 'A Lead', 'A 1': 'A1', 'A II': 'A2', 'A div.': 'A', 'A unis.': 'A', 'A (div.)': 'A', 'T (unis.)': 'T', 'T div.': 'T', 'A': 'A', 'A and T': 'A+T', 'A & T': 'A+T', 'A / S': 'A+S',
         'an Alto': 'A', 'an alto': 'A', 'a tenor': 'T', 'a Tenor Solo': 'Tenor Solo', 'a flute': 'instrument:flute', 'A flute': 'instrument:flute', 'a piano': 'piano', 'an instrument': 'instrument'}


@pytest.mark.parametrize('form', ['page 2 system 2 staff 2 is {}', 'page 2 system 2 staff 2: {}', '第 2 頁第 2 系統第 2 行是 {}'])
def test_an_a_before_a_name(form):
    fused = dict(systems=[dict(page=2, system=k, ncol=4, lengths=['4'] * 4, staves=[{}, {}]) for k in range(2)])
    for name, is_ in TAKEN.items():
        out = {}; told, bad, rest = answer.one_staff(form.format(name), fused, out); assert out['systems'] == {'p2.s1': dict(staves=[None, is_])} and not bad and told and not rest.strip(), name
    for name in ('A Tenor', 'A Men'):          # one or two
        out = {}; told, bad, rest = answer.one_staff(form.format(name), fused, out); assert not told and not out and 'on one staff. Please write' in bad[0], name
    for name in ('A only', 'A (small notes)', 'A (div.) and more', 'a solo'):            # for the model
        out = {}; told, bad, rest = answer.one_staff(form.format(name), fused, out); assert not told and not bad and not out and name in rest, name


def test_the_stop_behind_a_name_is_read_with_it():
    """in every form that names who sings: nothing but the next sentence is left"""
    row = lambda n: dict(role='voice', voices=[n], name=n); voices = dict(voices=['S', 'A'], systems=[dict(page=2, system=0, staves=[row('S'), row('A')])]); f = dict(systems=[dict(page=2, system=0, ncol=4, lengths=['4'] * 4, staves=[dict(bars=[dict(events=[])] * 4)] * 2)])
    for name in ('A div.', 'A unis.', 'T.'):
        for end in ('', ' tempo 80', '\ntempo 80'):
            for form, read in (('bar 2: S, {}', lambda x: answer.bar_changes(x, f, voices, {})[2]), ('L1: S, {}', lambda x: answer.written_out(x, voices)[1]), ('p3.s0: S, {}', lambda x: answer.set_aside(x, dict(set_aside=[dict(page=3, system=0, staves=[{}, {}])]), {})[2]),
                               ('page 2 system 1 staff 2 bars 2-3 are {}', lambda x: answer.names_over.take(x, f['systems'], voices, {}, answer.staff_name, answer.NAME.match)[2])):
                assert read(form.format(name) + end).strip() == end.strip(), (form, name, end)


def test_a_staff_that_is_no_music_still_ends_what_goes_in():
    """the staff of the picture under the two systems was set aside, so no system has it: an added one behind it is not put in"""
    at = lambda *ys: [dict(top=y, y=y + 20, spacing=10) for y in ys]; tops = [100, 160, 220]
    say = lambda y: answer.put_in_with([dict(page=1, staves=at(100)), dict(page=1, staves=at(160)), dict(page=1, staves=at(y))], 1, 2, tops); assert 'System 3 goes in too' in say(190) and say(270) == ''


def test_a_cut_taken_back_tells_of_no_added_staves(drawn):
    f = dict(systems=[dict(page=1, ncol=4, system=k, staves=[dict(top=y, y=y + 20, spacing=10)]) for k, y in enumerate((100, 160, 190))]); out = dict(cuts=['p1.st1'])
    told = answer.joined_systems('page 1 systems 1+2 are one system', f, out, {1: [100, 160, 220]})[0]; assert not out.get('cuts') and 'joins' not in out and '(joined by your answer). The names' in told[0]


def test_what_is_proposed_for_two_ways_can_be_copied():
    fused = dict(systems=[dict(page=2, system=0, ncol=4, lengths=['4'] * 4, staves=[{}, {}])]); bad = answer.one_staff('page 2 system 1 staff 2 is A Tenor', fused, {})[1]
    for name, is_ in zip(bad[0].split('"')[3::2], ('T', 'A+T')):
        out = {}; answer.one_staff(f'page 2 system 1 staff 2 is {name}', fused, out); assert out['systems']['p2.s0']['staves'][1] == is_


def test_a_solo_has_one_name_in_every_form():
    assert [questions.solo_as_printed(x) for x in ('A solo', 'S-solo', "S' soloist", 'T1 SOLO', 'A solo+T', 'Solo', 'a solo tenor')] == ['A Solo', 'S Solo', "S' Solo", 'T1 Solo', 'A Solo+T', 'Solo', 'a solo tenor']


@pytest.mark.parametrize('old', [dict(joins=['p2.st0-9']), dict(cuts=['p2.st7'])])
def test_the_report_says_every_time_that_an_answer_was_not_used(three, old):
    """the run stops once for such an answer and then goes on without it: every report made so names it, and none does when it is given anew"""
    import run
    path = three.root / 'answers.json'; path.write_text(json.dumps(old)); three.read(); root = str(three.root); look = lambda: kept.check(root, None, json.loads(path.read_text()), go=True)
    on, told = look(); line, = [x for x in told if 'counted down the page' in x]; assert not on
    for _ in range(2):
        assert look() == (True, []); three.files(); run.report(root); text = (three.root / 'out' / 'report.md').read_text()
        assert text.split('## ANSWERS OF YOURS THAT WERE NOT USED')[1].split('## The run')[0].strip().split('\n')[2:] == [line]          # word for word what was said when it stopped
    three.step(answer.main, 'page 2 systems 1+2 are one system'); three.read(); look(); three.files(); run.report(root); text = (three.root / 'out' / 'report.md').read_text(); assert 'NOT USED' not in text
    import heard
    told = text.split('## What sounds otherwise after your answers about the systems of a page')[1].split('\n## ')[0]; assert [x for x in told.split('\n') if x] == heard.told(heard.kept(root)) and len(heard.told(heard.kept(root))) > 1


UNEVEN = 'The staves of one system all have the same bars. So either these are not one system, or the bar lines of one of them were read wrong: please look at the page.'


@pytest.fixture
def uneven(drawn, monkeypatch):
    """two systems of page 2, four bars in the upper one; the lower one is read with as many bars as bars[0]"""
    read = fuse.read_homr; bars = [3]; few = lambda evs: [e for e in evs if len({x['bar'] for x in evs if x['bar'] < e['bar']}) < bars[0]]

    def homr(work, p, staves):
        got = read(work, p, staves)
        if p == 2:
            got = {k: dict(x, events=few(got[k - 1 if k == 3 else k]['events'] if k > 1 else x['events'])) if k > 1 else x for k, x in got.items()}
        return got
    monkeypatch.setattr(fuse, 'read_homr', homr); (drawn.root / 'answers.json').unlink(missing_ok=True); (drawn.root / 'work' / 'kept.json').unlink(missing_ok=True); drawn.bars = bars; drawn.read(); return drawn


def of_page_2(d):
    return [s for s in json.loads((d.root / 'work' / 'fused.json').read_text())['systems'] if s['page'] == 2]


def shown(d, capsys, go=False):
    """what the run says at the stop after the reading"""
    return '\n'.join(kept.check(str(d.root), '1-2', questions.load_answers(d.job), go)[1])


@pytest.mark.parametrize('said', ['page 2 systems 1+2 are one system', '第 2 頁第 1、2 系統是同一個系統'])
def test_two_systems_of_different_numbers_of_bars_put_together_are_told(uneven, capsys, said):
    assert [s['ncol'] for s in of_page_2(uneven)] == [4, 3]; shown(uneven, capsys); capsys.readouterr(); uneven.step(answer.main, said); told = capsys.readouterr().out
    assert f'(joined by your answer). As read here, system 1 has 4 bars and system 2 has 3 bars. {UNEVEN} The names of the staves' in told, told
    uneven.read(); one, = of_page_2(uneven); assert one['read_apart'] == [dict(staves=2, bars=4), dict(staves=2, bars=3)] and one['joined_by_hand'] == 2
    anew = {4: 'staves 3, 4', 3: 'staves 1, 2'}[one['ncol']]
    line = f'read as systems with different numbers of bars (staves 1-2 with 4 bars; staves 3-4 with 3 bars), put together as one of {one["ncol"]} bars. The notes of {anew} are put into these bars anew. {UNEVEN}'
    now = shown(uneven, capsys); assert f'- page 2 system 1: {line}' in now, now
    assert line not in shown(uneven, capsys)                      # said once, as what else the answer changes
    assert system_cuts.apart(one) == line


def test_systems_of_the_same_number_of_bars_are_not(uneven, capsys):
    uneven.bars[0] = 4; uneven.read(); assert [s['ncol'] for s in of_page_2(uneven)] == [4, 4]; shown(uneven, capsys); capsys.readouterr()
    uneven.step(answer.main, 'page 2 systems 1+2 are one system'); assert 'As read here, system' not in (told := capsys.readouterr().out) and UNEVEN not in told
    uneven.read(); one, = of_page_2(uneven); assert 'read_apart' not in one and UNEVEN not in shown(uneven, capsys) and system_cuts.apart(one) == ''


def test_a_cut_taken_back_says_it_too(uneven, capsys):
    """the reply to the answer that puts them together says it whatever made them two; nothing is kept of it, for the system is as it was read"""
    out = dict(cuts=['p2.st2']); st = lambda y: dict(top=y); f = dict(systems=[dict(page=2, system=0, ncol=4, staves=[st(100), st(180)]), dict(page=2, system=1, ncol=1, staves=[st(500), st(580)])])
    told, bad, _ = answer.joined_systems('page 2 systems 1+2 are one system', f, out, {2: [100, 180, 500, 580]}); assert not bad and not out.get('cuts') and 'joins' not in out
    assert f'As read here, system 1 has 4 bars and system 2 has 1 bar. {UNEVEN}' in told[0]


def test_a_staff_that_only_audiveris_read_in_other_bars_is_left_without_notes_and_told(uneven, monkeypatch):
    homr = fuse.read_homr; L = lambda n: [(X0 + (X1 - X0) * k // n, X0 + (X1 - X0) * (k + 1) // n) for k in range(n)]
    ns = [4, 3, 3, 3]; monkeypatch.setattr(fuse, 'read_homr', lambda w, p, s: {k: x for k, x in homr(w, p, s).items() if p == 1 or k < 1})
    monkeypatch.setattr(fuse, 'read_audiveris', lambda w, p, s: {} if p == 1 else {k: dict(bars=[[] for _ in range(n)], extents=L(n), repeats=[(0, 0, [])] * n, clef=None, time=[None] * n, kind='single', keys=[0] * n, again=[None] * n, key=0, lengths=[None] * n, system=k // 2, system_key=0, endings=[[]] * n)
                                                                         for k, n in enumerate(ns)})
    none = lambda: not any('fits_no_bars' in st for s in of_page_2(uneven) for st in s['staves'])
    uneven.read(); assert of_page_2(uneven)[0]['ncol'] == 4 and none()          # staff 2 does not fit either, but no answer put it there
    ns[1] = 4; uneven.read(); assert [s['ncol'] for s in of_page_2(uneven)] == [4, 3] and none()
    uneven.step(answer.main, 'page 2 systems 1+2 are one system'); uneven.read(); one, = of_page_2(uneven); assert one['ncol'] == 4 and [st.get('fits_no_bars') for st in one['staves']] == [None, None, True, True]
    two = dict(one, page=3); told = system_cuts.told_of_apart([one, two], {2}); assert len(told) == 3 and told[1].startswith('- page 2 system 1: ') and 'No notes of staves 3, 4 are there' in told[1] and not system_cuts.told_of_apart([one], {1})


def test_a_staff_whose_one_reading_does_not_fit_is_told():
    s = dict(ncol=4, read_apart=[dict(staves=1, bars=4), dict(staves=3, bars=3), dict(staves=1, bars=None)], staves=[{}, {}, dict(fits_no_bars=True), {}, {}])
    assert system_cuts.apart(s) == ('read as systems with different numbers of bars (staff 1 with 4 bars; staves 2-4 with 3 bars; staff 5 with no bars), put together as one of 4 bars. '
                                    'The notes of staves 2, 4, 5 are put into these bars anew. No notes of staff 3 are there: they were read in other bars only. ' + UNEVEN)
