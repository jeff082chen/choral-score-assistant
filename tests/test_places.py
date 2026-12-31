"""An answer holds for the place it was given for (places.py): where the systems are not the same now it is not used, and that is said."""
import copy, json, os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), os.path.join(HERE, '..', 'dev'), HERE]
import answer, answers_by_place, kept, places, questions, run  # noqa: E402
from test_what_was_confirmed import look, score  # noqa: E402

SATB = [[0, 40], [100, 140], [200, 240], [300, 340]]


def sys_(top, staves=2, bars=4, read='v:S v:A', number=1):
    return dict(bars=bars, staves=[[top + a, top + b] for a, b in SATB[:staves]], read=read, number=number)


PAGE = {'p1.s0': sys_(0), 'p1.s1': sys_(500, number=2), 'p2.s0': sys_(0)}
WHO = dict(systems={'p1.s1': dict(staves=['T', 'B'])})


def why(now, answers=WHO, at=PAGE):
    (value, where), = places.entries(answers).values()
    said = places.misfit(value, where, now, {s: at[s] for s in map(places.system_of, where) if s in at}); assert not said or (places.OLD in said) == bool(at)          # these records have no bar lines
    return said and said.replace(places.OLD, '')


# ---- whether the place is the same
def test_the_same_systems_and_a_page_straightened_a_little_otherwise_are_the_same_place():
    moved = copy.deepcopy(PAGE); moved['p1.s1']['staves'] = [[a + 30, b + 30] for a, b in moved['p1.s1']['staves']]
    assert why(PAGE) is None and why(moved) is None


@pytest.mark.parametrize('now, words', [
    ({'p1.s0': PAGE['p1.s0']}, 'there is no page 1 system 2 now. Page 1 has system 1 (2 staves: v:S v:A) now'),
    (dict(PAGE, **{'p1.s1': sys_(500, 3, number=2)}), 'it was given for 2 staves, page 1 system 2 has 3'),
    # a system above it found since: the second is what was the first
    ({'p1.s0': sys_(-400), 'p1.s1': sys_(0, number=2), 'p1.s2': sys_(500, number=3)}, 'staff 1 of what was page 1 system 2 is staff 1 of page 1 system 3 now'),
    # cut otherwise: as many staves, the first of them is another
    (dict(PAGE, **{'p1.s1': sys_(400, number=2)}), 'staff 1 of what was page 1 system 2 is staff 2 of page 1 system 2 now'),
    (dict(PAGE, **{'p1.s1': sys_(2000, number=2)}), 'staff 1 of what was page 1 system 2 is no staff now')])
def test_another_system_under_the_same_name_is_not_the_place(now, words):
    assert words in why(now)


def test_where_the_place_is_not_known_only_what_is_certain_counts():
    assert why({'p1.s0': PAGE['p1.s0'], 'p1.s1': sys_(0)}, at={}) is None
    assert 'given for 2 staves' in why(dict(PAGE, **{'p1.s1': sys_(500, 3)}), at={}) and 'there is no' in why({}, at={})


@pytest.mark.parametrize('answers, bar', [
    (dict(systems={'p1.s1': dict(changes=[{'staff': 0, 'from': 'b4', 'voices': 'S Solo'}])}), 5),
    (dict(systems={'p1.s1': dict(changes=[{'staff': 0, 'from': 'b1@1/2', 'to': 'b6', 'voices': 'S Solo'}])}), 7),
    (dict(swaps={'p1.s1.b4@1': ['voice:B']}), 5), (dict(notes={'p1.s1.b4': []}), 5), (dict(rests={'p1.s1.b4': dict(before=2)}), 5),
    (dict(order=dict(times=[{'from': 'p1.s0.b0', 'to': 'p1.s1.b4', 'times': 3}])), 5), (dict(order=dict(jumps=[{'after': 'p1.s1.b9', 'to': 'p1.s0.b0', 'stop': None}])), 10)])
def test_a_bar_the_system_does_not_have_is_said_by_page_system_and_bar(answers, bar):
    assert why(PAGE, answers) == f'there is no page 1 system 2 bar {bar}: that system has 4 bars now'


def test_only_the_answers_without_a_place_are_left_out(tmp_path):
    a = dict(WHO, rests={'p1.s0.b0': dict(before=2), 'p3.s0.b0': dict(before=1)}, settings=dict(tempo='80'),
             order=dict(times=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b1', 'times': 3}, {'from': 'p3.s0.b0', 'to': 'p3.s0.b1', 'times': 2}]))
    was = copy.deepcopy(a); good, lost = places.in_force(a, str(tmp_path), PAGE)
    assert good == dict(WHO, rests={'p1.s0.b0': dict(before=2)}, settings=dict(tempo='80'), order=dict(times=a['order']['times'][:1])) and a == was
    assert sorted(x.split(' - ')[0] for x in lost.values()) == ['bars of rest, page 3 system 1 bar 1', 'how often bars are played, page 3 system 1 bar 1, page 3 system 1 bar 2']
    assert places.in_force(a, str(tmp_path)) == (a, {})          # the fusion wrote no systems down: nothing to go by


def test_a_system_is_numbered_as_the_user_counts_without_those_left_out_of_the_piece():
    s = [dict(page=4, system=k, ncol=2, staves=[dict(top=0, bottom=40)]) for k in range(3)]
    g = places.numbered({places.slot(x): places.shape(x) for x in s}, [s[0], s[2]])
    assert [places.said(f'p4.s{k}.b1', g) for k in range(3)] == ['page 4 system 1 bar 2', 'the system left out of page 4 (p4.s1) bar 2', 'page 4 system 2 bar 2']


def test_the_systems_are_written_down_in_the_order_of_the_pages_and_down_the_page():
    """page 2 was taken from another reading than page 1 and is put in first, and of it the system lower down before the one above; a tenth page comes after the second"""
    s = {(p, k): dict(page=p, system=k, ncol=2, staves=[dict(top=300 * k, bottom=300 * k + 40)]) for p in (1, 2, 10) for k in (0, 1)}
    mixed = [s[2, 1], s[10, 0], s[2, 0], s[10, 1], s[1, 0], s[1, 1]]; g = places.numbered({places.slot(x): places.shape(x) for x in mixed}, [s[k] for k in sorted(s) if k != (2, 0)])
    assert list(g) == ['p1.s0', 'p1.s1', 'p2.s0', 'p2.s1', 'p10.s0', 'p10.s1'] and [x['number'] for x in g.values()] == [1, 2, None, 1, 1, 2]
    at = lambda k, top: places.shape(dict(page=1, system=k, ncol=2, staves=[dict(top=top, bottom=top + 40)]))
    assert list(places.numbered({'p1.s2': at(2, 300), 'p1.s0': at(0, 600), 'p1.s1': at(1, 300)}, [])) == ['p1.s1', 'p1.s2', 'p1.s0']          # by where they are; two at one place by their names


# ---- the run stops for it once
def systems(out, now):
    (out / 'work' / places.FILE).write_text(json.dumps(now))


def test_an_answer_that_lost_its_place_stops_once_and_with_go_the_run_goes_on_without_it(tmp_path):
    score(tmp_path); systems(tmp_path, PAGE); look(tmp_path)
    assert look(tmp_path, WHO, go=True) == (True, [])
    gone = {k: v for k, v in PAGE.items() if k != 'p1.s1'}; systems(tmp_path, gone)
    yes, said = look(tmp_path, WHO, go=True); text = '\n'.join(said)
    assert not yes and 'NOT used' in text and '- page 1 system 2: T, B - there is no page 1 system 2 now' in text
    assert not look(tmp_path, WHO)[0]                                     # without --go it goes on stopping
    assert look(tmp_path, WHO, go=True) == (True, []) and look(tmp_path, WHO, go=True) == (True, [])
    assert places.in_force(WHO, str(tmp_path / 'work'))[0] == dict(systems={})
    systems(tmp_path, {k: v for k, v in PAGE.items() if k == 'p1.s0'})    # other systems again: said again
    assert not look(tmp_path, WHO, go=True)[0]


def test_an_answer_whose_system_comes_back_is_used_again(tmp_path):
    score(tmp_path); systems(tmp_path, PAGE); look(tmp_path); look(tmp_path, WHO, go=True)
    systems(tmp_path, {'p1.s0': PAGE['p1.s0']}); look(tmp_path, WHO, go=True); look(tmp_path, WHO, go=True)
    systems(tmp_path, PAGE)
    assert places.in_force(WHO, str(tmp_path / 'work')) == (WHO, {}) and look(tmp_path, WHO, go=True) == (True, [])


def test_an_answer_of_which_nobody_knows_the_reading_is_used_and_shown_once(tmp_path):
    score(tmp_path); systems(tmp_path, PAGE)
    yes, said = look(tmp_path, WHO, go=True)
    assert not yes and any('it is not known which reading' in x and x.startswith('- page 1 system 2') for x in said)
    assert places.in_force(WHO, str(tmp_path / 'work')) == (WHO, {})
    assert look(tmp_path, WHO, go=True) == (True, []) and look(tmp_path, WHO, go=True) == (True, [])
    systems(tmp_path, {**PAGE, 'p1.s1': sys_(2000)})                      # from then on it is known
    assert places.in_force(WHO, str(tmp_path / 'work'))[1]


def test_given_again_in_the_same_words_it_is_for_the_systems_shown_last(tmp_path):
    score(tmp_path); systems(tmp_path, PAGE); look(tmp_path); look(tmp_path, WHO, go=True)
    systems(tmp_path, dict(PAGE, **{'p1.s1': sys_(2000, number=2)})); look(tmp_path, WHO)
    work = str(tmp_path / 'work')
    assert places.in_force(WHO, work)[1]
    places.given_again(work, ['systems p1.s1'])
    assert places.in_force(WHO, work) == (WHO, {}) and look(tmp_path, WHO, go=True) == (True, [])


def test_the_report_says_first_which_answers_were_not_used(tmp_path):
    from test_run_report import _piece
    _piece(tmp_path); systems(tmp_path, {'p1.s0': PAGE['p1.s0']}); (tmp_path / 'answers.json').write_text(json.dumps(WHO))
    run.report(str(tmp_path)); lines = (tmp_path / 'out' / 'report.md').read_text().split('\n')
    assert lines[2] == '## ANSWERS OF YOURS THAT WERE NOT USED' and lines[6].startswith('- page 1 system 2: T, B - there is no')
    (tmp_path / 'answers.json').write_text('{}'); run.report(str(tmp_path))
    assert 'NOT USED' not in (tmp_path / 'out' / 'report.md').read_text()


# ---- a system that turns up later
def reading(n):
    vs = [dict(page=1, system=k, layout_read='v:S v:A', staves=[dict(role='voice', voices=[v]) for v in 'SA']) for k in range(n)]
    return dict(systems=[dict(page=1, system=k, ncol=1, lengths=['4'], staves=[], conflicts=[]) for k in range(n)]), dict(voices=['S', 'A'], systems=vs, tempos=[[1, 0, 0, 60]])


def test_a_system_read_like_those_the_user_spoke_of_is_asked_about_with_that_answer_to_copy():
    f, v = reading(3); said = dict(staves=['T', 'B'], every='v:S v:A')
    asked = lambda a: [q['note'] for q in questions.find(f, v, a) if 'You said' in q['note']]
    note, = asked(dict(systems={'p1.s0': said}))
    assert 'These were not among them' in note and '"L1 p1 s2: T, B"; "L1 p1 s3: T, B"' in note
    assert asked(dict(systems={f'p1.s{k}': said for k in range(3)})) == [] and asked(dict(systems={'p1.s0': dict(staves=['T', 'B'])})) == []


def test_said_of_a_whole_layout_it_is_kept_for_each_of_its_systems_and_for_one_system_it_is_not():
    f, v = reading(2); out = {}
    answer.place_rename(dict(layout='L1', names=['T', 'B'], pages='', systems=''), v, out)
    assert out['systems'] == {f'p1.s{k}': dict(staves=['T', 'B'], every='v:S v:A') for k in range(2)}
    answer.place_rename(dict(layout='L1', names=['A', 'B'], pages='1', systems='2'), v, out)
    assert out['systems']['p1.s1'] == dict(staves=['A', 'B']) and out['systems']['p1.s0']['every']


# ---- who is on one staff, in words
SCORE = dict(systems=[dict(page=8, system=k, ncol=3, staves=[{}] * 3) for k in (0, 2)])         # the one between is left out of the piece

VOICES = dict(systems=[dict(staves=[dict(role='voice', voices=[v]) for v in 'SAT']) for _ in range(2)])


@pytest.mark.parametrize('said', ['page 8 system 2 staff 3 is T', 'p8 s2 staff 3: tenor.', '第 8 頁第 2 系統第 3 行是 T', '第8頁的第2個系統，第3行譜表是Tenor。'])
def test_one_staff_is_named_by_page_system_and_staff(said):
    out = {}; told, bad, rest = answer.one_staff(said, SCORE, out)
    assert out == dict(systems={'p8.s2': dict(staves=[None, None, 'T'])}) and told == ['page 8 system 2 staff 3 -> T'] and not bad and not rest.strip(' .。')


def test_one_staff_after_another_and_a_staff_that_is_not_there():
    out = {}; answer.one_staff('page 8 system 2 staff 3 is T. page 8 system 2 staff 1 is an instrument', SCORE, out)
    assert out['systems']['p8.s2']['staves'] == ['instrument', None, 'T']
    for said, words in (('page 8 system 1 staff 4 is T', 'has 3 staves, not 4'), ('page 8 system 3 staff 1 is T', 'has 2 systems')):
        out = {}; told, bad, _ = answer.one_staff(said, SCORE, out); assert not told and out == {} and words in bad[0]


def test_what_is_no_name_is_left_to_be_read_otherwise():
    for said in ('page 8 system 2 staff 3 is wrong', '第 8 頁第 2 系統第 3 行是男高音'):
        assert answer.one_staff(said, SCORE, {}) == ([], [], said)


def test_a_sentence_about_one_staff_is_put_in_the_form_and_its_numbers_must_be_the_user_s():
    ask = lambda form: lambda *_: dict(forms=[dict(part=1, form=form)])
    for said, form, taken in (('在第八頁第二個系統，由上數來第三行是男高音', 'page 8 system 2 staff 3 is T', True), ('the third staff there is the tenor', 'page 8 system 2 staff 3 is T', False)):
        out = {}; told, left = answer.in_forms([said], said, [], SCORE["systems"], VOICES, out, ask(form))
        assert bool(told) == taken == bool(out) and (left == []) == taken


def test_a_new_answer_is_not_laid_over_one_that_has_lost_its_place(tmp_path, monkeypatch):
    out = tmp_path; (out / 'work').mkdir()
    old = dict(systems={'p8.s2': dict(staves=['S', 'A']), 'p9.s0': dict(staves=['S'])})
    now = {'p8.s0': sys_(0, 3), 'p8.s2': sys_(500, 3, number=2)}
    for name, d in (('job.json', dict(pdf='x.pdf', mode='midi')), ('work/fused.json', SCORE), ('work/voices.json', dict(voices=['S'], systems=[dict(page=s['page'], staves=[dict(role='voice', voices=['S'])] * len(s['staves'])) for s in SCORE['systems']])), ('work/staves.json', {}),
                    ('answers.json', old), ('work/systems.json', now)):
        (out / name).write_text(json.dumps(d))
    monkeypatch.setattr(sys, 'argv', ['answer.py', str(out / 'job.json'), 'page 8 system 2 staff 3 is T']); answer.main()
    got = json.loads((out / 'answers.json').read_text())['systems']
    assert got == {'p8.s2': dict(staves=[None, None, 'T']), 'p9.s0': dict(staves=['S'])}         # the other one is kept, and still said to be lost


# ---- the old answers written anew
def test_the_old_answers_are_written_by_place():
    shapes = {'p1.s0': sys_(0), 'p1.s1': sys_(500), 'p2.s0': sys_(0, read='v:B v:B')}
    new, done, lost = answers_by_place.convert(dict(said=['x'], layouts={'v:S v:A': ['T', 'B'], 'v:X': ['S']}, staves={'p1.s1.st1': 'piano', 'p2.s0.st0': 'A'},
                                                    bars={'p2.s0.b1@1': ['S', 'A'], 'p2.s0.b2': ['S']}), shapes, {})
    assert new == dict(said=['x'], systems={'p1.s0': dict(staves=['T', 'B'], every='v:S v:A'), 'p1.s1': dict(staves=['T', 'piano']),
                                            'p2.s0': dict(staves=['A', None], changes=[{'staff': 0, 'from': 'b1@1', 'voices': 'S'}, {'staff': 1, 'from': 'b1@1', 'voices': 'A'}])})
    assert len(done) == 4 and [x.split(' ->')[0].split(':')[0] for x in lost] == ['layout "v', 'from bar p2.s0.b2']


# ---- a step that ran with an answer runs again without it
def test_the_steps_run_again_where_an_answer_has_lost_its_place_since(tmp_path, monkeypatch):
    from test_run_steps import _piece, run_once
    out = _piece(tmp_path); (out / 'answers.json').write_text(json.dumps(WHO)); (out / 'work').mkdir(exist_ok=True); systems(out, PAGE)
    run_once(out, monkeypatch); run_once(out, monkeypatch)
    assert run_once(out, monkeypatch) == []
    f = out / 'work' / kept.FILE; was = json.loads(f.read_text())
    assert was['places']['systems p1.s1']['at'] == {'p1.s1': PAGE['p1.s1']}
    was['places']['systems p1.s1']['at']['p1.s1'] = sys_(2000); f.write_text(json.dumps(was))
    assert run_once(out, monkeypatch)[:3] == ['5 fuse', '5b percussion staves', '6 voices']


# ---- the steps themselves go by the answers in force
def test_the_fusion_writes_its_systems_down_and_leaves_out_an_answer_without_a_place(tmp_path, monkeypatch):
    import cv2
    from fractions import Fraction as F
    import fuse, voices as V
    from test_layout_rules import X0, X1, page, staff
    from test_set_aside import note
    sts = [staff(100), staff(400)]; work = tmp_path / 'work'; (work / 'pages').mkdir(parents=True)
    cv2.imwrite(str(work / 'pages' / 'p-001.png'), page(sts, [550, X1 - 1]))
    for name, d in (('../job.json', dict(pdf='x.pdf', work='work', pages='1')), ('staves.json', {'1': sts}), ('page_info.json', {'1': dict(w=1200, h=600)}),
                    ('../answers.json', dict(systems={'p1.s0': dict(staves=['piano', 'piano']), 'p1.s1': dict(staves=['skip'])}))):
        (work / name).write_text(json.dumps(d))
    ev = [dict(note(x, b), clef=['G', 2, 0], key=0, time=None, repeat=(0, 0), endings=[], voice=1, staff=1, mlen=F(1)) for x, b in ((300, 0), (700, 1))]
    monkeypatch.setattr(fuse, 'read_homr', lambda *a: {k: dict(events=ev, clef=['G', 2, 0], kind=None) for k in (0, 1)})
    monkeypatch.setattr(fuse, 'read_audiveris', lambda *a: {}); monkeypatch.setattr(fuse, 'audiveris_staves', lambda *a: [])
    monkeypatch.setattr(fuse, 'group_systems', lambda img, st: ([[0], [1]], img)); monkeypatch.setattr(V, 'ocr_words', lambda *a, **k: [])
    monkeypatch.setattr(V, 'margin_name', lambda *a: 'S')
    import lyric_text
    monkeypatch.setattr(lyric_text, 'read', lambda *a, **k: {})
    monkeypatch.setattr(sys, 'argv', ['fuse.py', str(tmp_path / 'job.json')]); fuse.main()
    got = json.loads((work / places.FILE).read_text())
    assert {k: (g['number'], len(g['staves']), g['bars']) for k, g in got.items()} == {'p1.s0': (1, 1, 2), 'p1.s1': (None, 1, 2)}
    assert got['p1.s1']['staves'] == [[sts[1]['lines'][0], sts[1]['lines'][-1]]] and got['p1.s0']['read'] == 'i:'
    assert [st['role'] for s in json.loads((work / 'fused.json').read_text())['systems'] for st in s['staves']] == ['instrument']


@pytest.mark.parametrize('answers', [dict(systems={'p1.s0': dict(staves=['piano', 'piano'])}), dict(rests={'p1.s0.b1': dict(before=16)})])
def test_voices_and_export_go_without_an_answer_that_has_lost_its_place(tmp_path, monkeypatch, answers):
    from test_rest_signs import run_all
    import voices as V
    main, (name, (value, _)) = V.main, *places.entries(answers).items()

    def with_places():                      # what the fusion and the run before it left: the system stood elsewhere then
        systems(tmp_path / 'a', {'p1.s0': sys_(0, 1, 2)})
        (tmp_path / 'a' / 'work' / kept.FILE).write_text(json.dumps(dict(places={name: dict(said=value, at={'p1.s0': sys_(900, 1, 2)})})))
        main()
    monkeypatch.setattr(V, 'main', with_places)
    _, exp, report = run_all(tmp_path / 'a', monkeypatch, answers=answers)
    assert exp['bars'] == 2 and 'ANSWERS OF YOURS THAT WERE NOT USED' in report
    assert [x['role'] for x in json.loads((tmp_path / 'a' / 'work' / 'voices.json').read_text())['systems'][0]['staves']] == ['instrument']


# ---- cases that tell the rules from the like
def test_a_staff_that_lies_over_two_is_the_one_it_lies_over_most():
    now = {'p1.s0': dict(sys_(0), staves=[[0, 40], [65, 105]]), 'p1.s1': dict(sys_(0), staves=[[41, 64], [106, 146]])}
    assert places.where_now(dict(staves=[[30, 70]]), 0, now, 'p1') == ('p1.s1', 0)
    assert places.where_now(dict(staves=[[15, 55]]), 0, now, 'p1') == ('p1.s0', 0)


def test_an_answer_that_was_changed_is_for_the_systems_shown_last():
    was = dict(places={'systems p1.s1': dict(said=dict(staves=['S', 'A']), at={'p1.s1': sys_(9000)})}, shown=PAGE)
    (value, where), = places.entries(WHO).values()
    assert places.given_for(was, 'systems p1.s1', value, where) == {'p1.s1': PAGE['p1.s1']}


def test_a_staff_more_under_the_same_ones_is_another_system():
    changes = dict(systems={'p1.s1': dict(changes=[{'staff': 1, 'from': 'b1', 'voices': 'S Solo'}])})
    assert 'given for 2 staves, page 1 system 2 has 3' in why(dict(PAGE, **{'p1.s1': sys_(500, 3, number=2)}), changes)


def test_the_systems_of_the_page_are_told_without_those_left_out():
    assert why({'p1.s0': PAGE['p1.s0'], 'p1.s2': sys_(900, 1, number=None)}).endswith('Page 1 has system 1 (2 staves: v:S v:A) now')


def test_go_lets_pass_only_what_was_said_before_and_without_it_a_confirmed_answer_goes_on_stopping(tmp_path):
    lost = dict(systems={'p5.s0': dict(staves=['S'])}, confirmed=True)
    score(tmp_path); systems(tmp_path, PAGE); look(tmp_path)
    assert not look(tmp_path, lost, go=True)[0] and not look(tmp_path, lost)[0] and look(tmp_path, lost, go=True) == (True, [])
    assert look(tmp_path, lost) == (True, [])                    # let go once, it is not said at every run
    other = tmp_path / 'b'; mine = dict(WHO, confirmed=True); score(other); systems(other, PAGE)
    assert not look(other, mine)[0] and not look(other, mine)[0] and look(other, mine, go=True)[0] and look(other, mine)[0]


def test_answers_about_one_system_after_another_do_not_undo_each_other():
    f, v = reading(2); out = dict(systems={'p1.s1': dict(staves=['T', 'B'], every='v:S v:A')})
    for x in f['systems']:
        x['staves'] = [{}, {}]
    answer.one_staff('page 1 system 2 staff 1 is A', f, out)
    assert out['systems']['p1.s1'] == dict(staves=['A', 'B'])
    for said in ('bar 2: S, A', 'bar 2: S, T'):
        answer.bar_changes(said, dict(systems=[dict(x, extents=[(0, 9)]) for x in f['systems']]), v, out)
    assert [c['voices'] for c in out['systems']['p1.s1']['changes']] == ['S', 'T']


def test_a_form_that_names_a_staff_that_is_not_there_is_not_taken_by_halves():
    form = 'page 8 system 2 staff 3 is T, page 8 system 2 staff 7 is B'; out = {}
    told, left = answer.in_forms([form], form, [], SCORE["systems"], VOICES, out, lambda *_: dict(forms=[dict(part=1, form=form)]))
    assert told == [] and left[0].startswith(form + ' (read as ') and 'has 3 staves, not 7' in left[0] and out == {}


def test_only_answers_given_anew_lose_what_was_kept_of_them(tmp_path, monkeypatch):
    (tmp_path / 'work').mkdir(); fused = dict(systems=[dict(page=1, system=k, ncol=3, staves=[{}, {}]) for k in (0, 1)])
    at = {name: dict(said=v, at={'p1.s0': PAGE['p1.s0']}) for name, (v, _) in places.entries(dict(systems={'p1.s0': dict(staves=['S', 'A'])})).items()}
    for name, d in (('job.json', dict(pdf='x.pdf', mode='midi')), ('work/fused.json', fused), ('work/voices.json', dict(voices=['S'], systems=[dict(page=s['page'], staves=[dict(role='voice', voices=['S'])] * len(s['staves'])) for s in fused['systems']])), ('work/staves.json', {}),
                    ('answers.json', dict(systems={'p1.s0': dict(staves=['S', 'A'])})), ('work/systems.json', PAGE), ('work/kept.json', dict(places=at, shown=PAGE))):
        (tmp_path / name).write_text(json.dumps(d))
    monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), 'page 1 system 2 staff 1 is T']); answer.main()
    assert json.loads((tmp_path / 'work' / 'kept.json').read_text())['places'] == at


def test_a_yes_to_the_reading_is_no_go_for_an_answer_without_its_place(tmp_path):
    for k, answer_ in enumerate((dict(systems={'p5.s0': dict(staves=['S'])}, confirmed=True), dict(WHO, confirmed=True))):
        out = tmp_path / str(k); score(out); systems(out, PAGE)
        assert not look(out, answer_, go=True)[0] and not look(out, answer_, answered=True)[0] and look(out, answer_, go=True)[0]


def test_an_answer_that_lost_its_place_given_again_in_the_same_words_is_used_again(tmp_path, monkeypatch):
    (tmp_path / 'work').mkdir(); fused = dict(systems=[dict(page=1, system=k, ncol=3, staves=[{}, {}]) for k in (0, 1)])
    mine = dict(systems={'p1.s1': dict(staves=[None, 'T'])}); work = tmp_path / 'work'
    at = {'systems p1.s1': dict(said=mine['systems']['p1.s1'], at={'p1.s1': sys_(5000)})}
    for name, d in (('job.json', dict(pdf='x.pdf', mode='midi')), ('work/fused.json', fused), ('work/voices.json', dict(voices=['S'], systems=[dict(page=s['page'], staves=[dict(role='voice', voices=['S'])] * len(s['staves'])) for s in fused['systems']])), ('work/staves.json', {}),
                    ('answers.json', mine), ('work/systems.json', PAGE), ('work/kept.json', dict(places=at, shown=PAGE))):
        (tmp_path / name).write_text(json.dumps(d))
    assert places.in_force(mine, str(work))[1]
    monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), 'page 1 system 2 staff 2 is T']); answer.main()
    assert json.loads((tmp_path / 'answers.json').read_text())['systems'] == mine['systems'] and places.in_force(mine, str(work))[1] == {}


@pytest.mark.parametrize('form, done', [('page 8 system 2 staff 1 is A, page 8 system 2 staff 2 is S', True), ('page 8 system 2 staff 2 is S', False), ('page 8 system 2 staff 1 is A', False)])
def test_two_staves_that_change_places_are_not_put_right_by_halves(form, done):
    said = '第 8 頁第 2 系統的第一行和第二行寫反了，應該是女低音在上、女高音在下'; out = {}
    told, left = answer.in_forms([said], said, [], SCORE['systems'], VOICES, out, lambda *_: dict(forms=[dict(part=1, form=form)]))
    assert bool(told) == done == bool(out) and bool(left) != done


def test_two_staves_told_in_two_parts_are_taken_together():
    said = '第 8 頁第 2 系統第 1 行是女低音，第 8 頁第 2 系統第 2 行是女高音'; out = {}
    told, left = answer.in_forms(said.split('，'), said, [], SCORE['systems'], VOICES, out, lambda *_: dict(forms=[dict(part=1, form='page 8 system 2 staff 1 is A'), dict(part=2, form='page 8 system 2 staff 2 is S')]))
    assert len(told) == 2 and left == []


def test_the_bottom_staff_may_be_named_behind_another():
    said = 'page 8 system 2: the top staff is a mezzo, the bottom staff a baritone'; out = {}
    told, left = answer.in_forms([said], said, [], SCORE['systems'], VOICES, out, lambda *_: dict(forms=[dict(part=1, form='page 8 system 2 staff 1 is Mz, page 8 system 2 staff last is Bar')]))
    row = next(iter(out['systems'].values()))['staves']
    assert left == [] and len(out['systems']) == 1 and row[0] == 'Mz' and row[-1] == 'Bar' and not any(row[1:-1])
