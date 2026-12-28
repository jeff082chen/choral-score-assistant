"""What the user counts on the page and what the program has there: systems next to a staff an engine added (fuse.hand_joined), an answer about systems that does not fit
the staves found now (fuse.laid_together, places.not_fitting, kept.check), the staves of a system named in the reply (answer.staves_there), and an A that is the alto (answer.without_article)"""
import json, os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import answer, fuse, kept, questions, voices as V  # noqa: E402
from test_forms_take_effect import drawn  # noqa: E402,F401
from test_layout_rules import staff  # noqa: E402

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


TAKEN = {'A Solo': 'A Solo', 'A solo': 'A Solo', 'A soloist': 'A Solo', 'A-solo': 'A Solo', 'A Lead': 'A Lead', 'A 1': 'A1', 'A II': 'A2', 'A div.': 'A', 'A unis.': 'A', 'T div.': 'T', 'A': 'A', 'A and T': 'A+T', 'A & T': 'A+T', 'A / S': 'A+S',
         'an Alto': 'A', 'an alto': 'A', 'a tenor': 'T', 'a Tenor Solo': 'Tenor Solo', 'a flute': 'instrument:flute', 'A flute': 'instrument:flute', 'a piano': 'piano', 'an instrument': 'instrument'}


@pytest.mark.parametrize('form', ['page 2 system 2 staff 2 is {}', 'page 2 system 2 staff 2: {}', '第 2 頁第 2 系統第 2 行是 {}'])
def test_an_a_before_a_name(form):
    fused = dict(systems=[dict(page=2, system=k, ncol=4, lengths=['4'] * 4, staves=[{}, {}]) for k in range(2)])
    for name, is_ in TAKEN.items():
        out = {}; told, bad, _ = answer.one_staff(form.format(name), fused, out); assert out['systems'] == {'p2.s1': dict(staves=[None, is_])} and not bad and told, name
    for name in ('A Tenor', 'A Men'):          # one or two
        out = {}; told, bad, rest = answer.one_staff(form.format(name), fused, out); assert not told and not out and 'on one staff. Please write' in bad[0], name
    for name in ('A only', 'A (small notes)', 'a solo'):            # for the model
        out = {}; told, bad, rest = answer.one_staff(form.format(name), fused, out); assert not told and not bad and not out and name in rest, name


def test_what_is_proposed_for_two_ways_can_be_copied():
    fused = dict(systems=[dict(page=2, system=0, ncol=4, lengths=['4'] * 4, staves=[{}, {}])]); bad = answer.one_staff('page 2 system 1 staff 2 is A Tenor', fused, {})[1]
    for name, is_ in zip(bad[0].split('"')[3::2], ('T', 'A+T')):
        out = {}; answer.one_staff(f'page 2 system 1 staff 2 is {name}', fused, out); assert out['systems']['p2.s0']['staves'][1] == is_


def test_a_solo_has_one_name_in_every_form():
    assert [questions.solo_as_printed(x) for x in ('A solo', 'S-solo', "S' soloist", 'T1 SOLO', 'A solo+T', 'Solo', 'a solo tenor')] == ['A Solo', 'S Solo', "S' Solo", 'T1 Solo', 'A Solo+T', 'Solo', 'a solo tenor']
