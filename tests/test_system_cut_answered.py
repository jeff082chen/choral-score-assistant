"""One system that is two, as the user says it (pipeline/system_cuts.py; rules: cut-answered)"""
import copy, json, os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import answer, answer_form, fuse, kept, places, questions, rules, system_cuts as Y, was_is  # noqa: E402
from test_forms_take_effect import drawn  # noqa: E402,F401


def system(page, tops, **more):
    return dict(page=page, staves=[dict(top=t, bottom=t + 40) for t in tops], conflicts=[], **more)


EIGHT = [100 * k for k in range(1, 9)]
PIECE = [system(1, EIGHT[:4]), system(1, EIGHT[4:]), system(2, EIGHT)]
TOPS = {1: EIGHT, 2: EIGHT}


def say(said, out=None, systems=PIECE, tops=TOPS):
    out = {} if out is None else out; told, bad, rest = Y.take(said, dict(systems=systems), out, tops); return out, told, bad, rest.strip()


@pytest.mark.parametrize('said', ['page 2 system 1 is two systems, the first has 4 staves', 'p2 s1 is two systems; the upper one has 4 staves', 'Page 2, system 1 is two systems and the first has 4 staves',
                                  '第 2 頁第 1 系統是兩個系統，上面的有 4 行', '第2頁第1個系統其實是兩個系統，第一個有4行譜'])
def test_it_is_kept_by_the_staff_the_lower_one_begins_with(said):
    out, told, bad, rest = say(said); assert out == dict(cuts=['p2.st4']) and not bad and not rest
    assert told[0].startswith('page 2: system 1 is two systems, the first with 4 staves and the second with 4.') and Y.NAMES_LATER in told[0]


@pytest.mark.parametrize('said', ['page 2 system 1 is two systems', 'page 2 system 1 is two systems, the first has N staves', 'page 2 systems 1+2 are one system', 'system 1 is two systems, the first has 4 staves'])
def test_other_words_are_not_read_as_one(said):
    out, told, bad, rest = say(said); assert not out and not told and not bad and rest == said


@pytest.mark.parametrize('said, why', [('page 2 system 2 is two systems, the first has 4 staves', 'page 2 has 1 systems'), ('page 2 system 1 is two systems, the first has 8 staves', 'the first can have 1 to 7'),
                                       ('page 2 system 1 is two systems, the first has 0 staves', 'the first can have 1 to 7')])
def test_what_cannot_be_is_told(said, why):
    out, told, bad, _ = say(said); assert not out and not told and why in bad[0]


def test_a_staff_the_picture_does_not_have_cannot_be_kept():
    out, told, bad, _ = say('page 2 system 1 is two systems, the first has 4 staves', tops={2: EIGHT[:4]}); assert not out and not told and 'was not found in the picture' in bad[0]


def test_between_the_staves_of_a_piano_it_is_done_and_noted():
    s = system(2, EIGHT); s['staves'][3]['role'] = s['staves'][4]['role'] = 'keyboard'
    assert 'NOTE: this is between the two staves of a piano' in say('page 2 system 1 is two systems, the first has 4 staves', systems=[s])[1][0]
    assert 'NOTE' not in say('page 2 system 1 is two systems, the first has 3 staves', systems=[s])[1][0]


def test_what_was_said_about_the_page_stays_and_is_counted():
    was = dict(systems={'p2.s0': 'x', 'p1.s0': 'y'}, lengths={'p2.s0.b1': 3}, counts={'p2.s0': 5}, order=dict(times=[{'from': 'p2.s0.b0', 'to': 'p2.s0.b1', 'times': 3}, {'from': 'p1.s0.b0', 'to': 'p1.s0.b1', 'times': 2}]))
    was['systems'] = {k: dict(staves=['S']) for k in was['systems']}; out, told, _, _ = say('page 2 system 1 is two systems, the first has 4 staves', json.loads(json.dumps(was)))
    assert out.pop('cuts') and out == was
    shown = {k: dict(staves=[[0, 1]], bars=2) for k in ('p2.s0', 'p1.s0')}; at = places.entries(was); lines = places.counted_anew(out, at, dict(shown=shown), {2: 1}); assert out == was and len(lines) == 1 and 'the 4 earlier answers about places on this page go with the staves and bars they were given for' in lines[0]
    # nothing was noted of what they were given for: they are taken out, and named one by one
    lines = places.counted_anew(out, at, {}, {2: 1}); assert out['systems'] == {'p1.s0': dict(staves=['S'])} and not out['lengths'] and not out['counts'] and len(out['order']['times']) == 1
    assert len(lines) == 4 and all('page 2 system 1' in x and 'when this answer was given it was not noted which place on the page it is for' in x and 'its place is noted from then on' in x for x in lines) and not places.counted_anew(out, at, {}, {2: 1})



def test_which_answers_the_reply_counts_when_a_page_is_counted_anew():
    count = lambda out, earlier, pages, places_of={}: places.counted_anew(out, places.entries(earlier), dict(shown={k: dict(staves=[[0, 1]], bars=2) for k in places_of}), dict.fromkeys(pages, 1))
    two = dict(lengths={'p1.s0.b0': 3, 'p1.s1.b0': 3})
    assert 'the 2 earlier answers' in count(copy.deepcopy(two), two, [1], ('p1.s0', 'p1.s1'))[0]
    # one given in this same reply, or given another way in it, is none of the earlier ones: it is read by the numbers of now, and stays
    for out in (dict(lengths={'p1.s0.b0': 3}), dict(lengths={'p1.s0.b0': 4})):
        now = copy.deepcopy(out); assert not count(now, {} if out['lengths']['p1.s0.b0'] == 3 else dict(lengths={'p1.s0.b0': 3}), [1]) and now == out
    # page 12 is not page 1, and every page is told of
    out = dict(lengths={'p12.s0.b0': 3}); assert not count(out, copy.deepcopy(out), [1]) and out['lengths']
    out = dict(lengths={'p1.s0.b0': 3, 'p12.s0.b0': 3}); lines = count(out, copy.deepcopy(out), [12, 1]); assert ['page 1 ' in lines[0], 'page 12 ' in lines[1], len(lines), out['lengths']] == [True, True, 2, {}]
    # bars from one system to another, of which only one was noted: it can go with nothing
    out = dict(order=dict(times=[{'from': 'p1.s0.b0', 'to': 'p1.s1.b1', 'times': 3}])); lines = count(out, copy.deepcopy(out), [1], ('p1.s0',)); assert len(lines) == 1 and 'It is taken back' in lines[0] and out['order'] == dict(times=[])

# ---- the cut itself (fuse.fuse_page)
def test_the_groups_are_cut_where_it_was_said():
    st = [dict(n=k) for k in range(6)]
    assert Y.cut([[0, 1], [2, 3, 4, 5]], [0, 1], [1, 1], [('p1.st4', 4)], st, st) == ([[0, 1], [2, 3], [4, 5]], [0, 1, 1], [1, 1, 1], {4})
    assert Y.cut([[0, 1], [2, 3]], [0, 1], [1, 1], [('p1.st2', 2)], st, st) == ([[0, 1], [2, 3]], [0, 1], [1, 1], set())          # they are two already


def test_the_form_in_answers_json():
    assert answer_form.FORMS['cuts'][1]('p7.st4') and not any(answer_form.FORMS['cuts'][1](x) for x in ('p7.st0', 'p7.s4', 'st4', 4))


def test_one_that_is_cut_and_put_together_again_is_as_it_was(drawn, capsys):
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); first = drawn.files(); fused = lambda: json.loads((drawn.root / 'work' / 'fused.json').read_text())['systems']; n = len(fused())
    drawn.step(answer.main, 'page 2 system 2 is two systems, the first has 1 staff'); assert drawn.files() != first and len(fused()) == n + 1 and fused()[-1]['cut_by_hand']
    capsys.readouterr(); drawn.step(answer.main, 'page 2 systems 2+3 are one system'); told = capsys.readouterr().out; a = json.loads((drawn.root / 'answers.json').read_text())
    assert not a.get('cuts') and not a.get('joins') and 'two systems -> one system' in told and drawn.files() == first and len(fused()) == n


def test_switched_off_nothing_is_cut(drawn, monkeypatch):
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); n = len(json.loads((drawn.root / 'work' / 'fused.json').read_text())['systems']); drawn.step(answer.main, 'page 2 system 2 is two systems, the first has 1 staff')
    on = rules.on; monkeypatch.setattr(rules, 'on', lambda r: r != 'cut-answered' and on(r)); drawn.step(fuse.main); assert len(json.loads((drawn.root / 'work' / 'fused.json').read_text())['systems']) == n


@pytest.mark.parametrize('said', ['page 2 system 2 is two systems, the first has 1 staff\nbar 3 is 3 beats long', 'page 1 systems 1+2 are one system\nbar 12 is 3 beats long'])
def test_with_a_length_in_the_same_answer_the_reply_does_not_work_out_the_notes(drawn, capsys, monkeypatch, said):
    """the piece that is shown and the one to come do not have the same systems"""
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); monkeypatch.setattr(fuse, 'main', lambda: pytest.fail('fused again for the reply')); capsys.readouterr(); drawn.step(answer.main, said)
    assert 'is not worked out here' in capsys.readouterr().out and json.loads((drawn.root / 'answers.json').read_text())['lengths']


# ---- what is said about it
def test_every_other_name_a_staff_has_inside_the_system_is_told_once():
    who = lambda *more: ['voice', 'S', *([c, '0', 'voice', *v] for c, v in more)]
    assert Y.called(who((1, ['A']), (2, ['T']), (3, ['S']), (4, ['A']))) == 'S (in some bars A, T)' and Y.called(who()) == Y.called(who((2, ['S']))) == 'S'


def test_what_the_change_is_called():
    assert was_is.of_the_rest({}, dict(cuts=['p7.st4'])) == ['page 7, at staff 4 counted from 0: one system -> two systems'] and was_is.of_the_rest(dict(cuts=['p7.st4']), {}) == ['page 7, at staff 4 counted from 0: two systems -> one system']


def shown(rows, voices=()):
    v = lambda *names: ['voice', *names]; return dict(voices=list(voices), files=dict(lines={x: [] for x in voices}, percussion=[], beside=[], groups=[]), systems={f'page {p} system {n}': [4, [v(*x) if isinstance(x, tuple) else x for x in names]] for p, n, names in rows})


SATB = [('S',), ('A',), ('Bar', 'B'), ['keyboard'], ['keyboard']]


def test_the_systems_on_other_pages_whose_names_changed_and_from_what_to_what():
    now = [*SATB[:2], ('B',), *SATB[3:]]; one = [('S',)]
    was, then = [(1, 1, SATB), (2, 1, SATB), (2, 2, SATB), (2, 3, SATB), (2, 5, SATB), (3, 1, SATB), (3, 2, one), (4, 1, one)], [(1, 1, now), (2, 1, now), (2, 2, now), (2, 3, now), (2, 5, now), (3, 1, now), (3, 2, one), (4, 1, [('S', 'A')]), (5, 1, now)]
    assert Y.names_changed(shown(was), shown(then), {1}) == ['page 2 systems 1-3, 5; page 3 system 1: staff 3: Bar+B -> B', 'page 4 system 1: staff 1: S -> S+A']


def test_what_a_staff_was_called_and_is_called_now():
    v = ['voice', 'S']; at = lambda col, *names: ['voice', 'S', [col, '0', 'voice', *names]]
    assert Y.from_to([v, ['keyboard'], ['voice', 'Bar'], ['instrument']], [v, ['voice', 'A'], ['voice', 'B'], ['skip']]) == 'staff 2: piano -> A; staff 3: Bar -> B; staff 4: instrument -> skip'
    assert Y.from_to([v], [at(2, 'S', 'A')]) == 'staff 1: S -> S (in some bars S+A)'
    assert Y.from_to([at(2, 'T')], [at(3, 'T')]) == 'staff 1: S (in some bars T), but the names change at another place in the system'
    assert Y.from_to([at(2, 'S')], [v]) == 'staff 1: S, but the names change at another place in the system'


def test_the_voices_that_are_gone_and_new():
    was, now = shown([(2, 1, SATB)], ['S', 'A', 'Bar', 'B']), shown([(2, 1, SATB)], ['S', 'A', 'B', 'T'])
    assert Y.told_of_names(was, now, {1}) == ['No longer a voice of the piece, so it has no files any more: Bar', 'New as a voice of the piece: T', ''] and Y.told_of_names(was, now, set()) == [] and Y.told_of_names(was, was, {1}) == []


def test_the_pages_that_were_counted_anew():
    assert Y.counted_anew(dict(cuts=['p2.st4'], joins=['p5.st0-5', 'p12.st0-3']), dict(cuts=[], joins=['p5.st0-5'])) == {2, 12} and Y.counted_anew({}, dict(cuts=['p2.st4'])) == {2} and Y.counted_anew({}, {}) == set()


@pytest.mark.parametrize('line', ['page 2 system 2 is two systems, the first has 1 staff', 'page 1 systems 1+2 are one system'])
def test_the_reply_says_that_names_on_other_pages_may_change(drawn, capsys, line):
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); capsys.readouterr(); drawn.step(answer.main, line); assert Y.NAMES_LATER in capsys.readouterr().out


def test_the_usual_number_of_staves_and_a_system_with_twice_as_many():
    four = [system(1, EIGHT[:4])] * 3; assert Y.usual(four + [system(2, EIGHT)]) == 4 and Y.usual([system(1, EIGHT[:4]), system(2, EIGHT)]) == 0 and Y.usual([]) == 0
    assert Y.many(system(2, EIGHT), 4) and not Y.many(system(2, EIGHT[:7]), 4) and not Y.many(system(2, EIGHT), 0)


def test_a_question_about_such_a_system_says_how_and_gives_no_line_to_copy():
    q = dict(kind='layout', two=[7, 2]); how = Y.how(*q['two']); assert how == '"page 7 system 2 is two systems, the first has N staves", with N the number of staves of the upper one'
    assert not say(how.split('"')[1])[0]           # the letter is no number: handed in as it is it does nothing


def test_the_report_names_what_was_cut():
    assert Y.reported([system(7, EIGHT[:4]), system(7, EIGHT[4:], cut_by_hand=True)]) == ['- page 7 system 2 was cut off the one above it. "page 7 systems 1+2 are one system" takes it back.']


def test_only_the_question_about_that_system_says_it(tmp_path, monkeypatch):
    import test_names_asked as N
    four = "4 voice staves without printed names: assumed [['S'], ['A'], ['T'], ['B']]"; rows = (('S', 'A'), ('S', 'A'), ('S', 'A', 'T', 'B'))
    md, qs = N.asked(tmp_path, monkeypatch, rows=rows, flags=[N.flag(), dict(system=2, page=3, note=four)])
    here = [q for q in qs if q.get('two')]; assert [q['two'] for q in here] == [[3, 1]] and any(q['page'] == 1 for q in qs if q['kind'] in ('layout', 'names'))
    assert md.count('is two systems, the first has N staves') == 1 and 'page 3 system 1 is two systems' in md and 'say that first and nothing else about this page' in md


def test_where_most_systems_are_one_staff_it_is_not_said(tmp_path, monkeypatch):
    import test_names_asked as N
    _, qs = N.asked(tmp_path, monkeypatch, rows=(('S',), ('S',), ('S', 'A', 'T')), flags=[dict(system=2, page=3, note=N.COUNT)]); assert qs and not any(q.get('two') for q in qs)


def test_with_a_yes_beside_it_the_reading_is_shown_again_first(drawn, monkeypatch):
    monkeypatch.setattr(answer.guide, 'ask', lambda *a, **k: dict(voices=[], renames=[], reading_options=[], settings={}, confirmed=True, unclear=[]))
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); drawn.step(answer.main, 'page 2 system 2 is two systems, the first has 1 staff, and yes, go on')
    a = json.loads((drawn.root / 'answers.json').read_text()); assert a['cuts'] and not a['confirmed']


def test_the_run_names_the_systems_on_other_pages_that_got_other_names(tmp_path):
    from test_what_was_confirmed import look, score
    one, two = ((1, 4), (2, 4), (3, 4)), ((1, 4), (1, 4), (2, 4), (3, 4)); score(tmp_path, one); look(tmp_path, pages='1-3'); score(tmp_path, two, ('S', 'B')); cut = dict(cuts=['p1.st1'])
    said = look(tmp_path, cut, pages='1-3')[1]; assert 'about the systems of page 1 the staves of these systems on other pages got other names too' in said[2] and said[:2] == ['After your answer about the systems of page 1 these staves are called otherwise (before -> now):', '- page 1: system 1: S, A -> system 1: S, B; system 2: S, B'] and said[3] == '- page 2 system 1; page 3 system 1: staff 2: A -> B'
    assert said[4:6] == ['No longer a voice of the piece, so it has no files any more: A', 'New as a voice of the piece: B']
    assert 'got other names too' not in ' '.join(look(tmp_path, cut, pages='1-3')[1])          # said once: it is what was shown now


@pytest.mark.parametrize('kind, at', [('cuts', 'p1.st1'), ('joins', 'p1.st0-1')])
def test_it_is_told_for_both_kinds_also_when_taken_back_and_with_go(tmp_path, kind, at):
    from test_what_was_confirmed import look, score
    one = ((1, 4), (2, 4)); told = lambda answers, **k: ' '.join(look(tmp_path, answers, **k)[1]); score(tmp_path, one); told({})
    score(tmp_path, one, ('S', 'B')); assert 'staff 2: A -> B' in told({kind: [at]}, go=True)          # nothing to wait for, and told all the same
    score(tmp_path, one, ('S', 'T')); assert 'staff 2' not in told({kind: [at], 'voices': {}})          # the systems are as they were shown last
    score(tmp_path, one); assert 'staff 2: T -> A' in told({})


def test_a_record_that_did_not_note_the_systems_put_together_is_no_new_answer(tmp_path):
    from test_what_was_confirmed import look, score
    said = dict(joins=['p1.st0-1']); score(tmp_path, ((1, 4), (2, 4))); look(tmp_path, said); f = tmp_path / 'work' / kept.FILE; d = json.loads(f.read_text()); del d['joins']; f.write_text(json.dumps(d))
    score(tmp_path, ((1, 4), (2, 4)), ('S', 'B')); assert 'staff 2' not in ' '.join(look(tmp_path, said)[1])          # the answers are those of last time: the names changed by something else


def test_a_run_that_goes_on_says_it_too(tmp_path, monkeypatch, capsys):
    from test_run_steps import _piece, run_once
    out = _piece(tmp_path); monkeypatch.setattr(kept, 'check', lambda *a, **k: (True, ['told of the names'])); run_once(out, monkeypatch); assert 'told of the names' in capsys.readouterr().out


def test_the_report_says_how_and_what_was_done(tmp_path):
    import run
    from test_run_report import _piece
    _piece(tmp_path); f = tmp_path / 'work' / 'fused.json'; d = json.load(open(f)); d['systems'][1]['conflicts'] = [f'8 staves, twice or more: {Y.CROWDED}; check its bars against the page', 'key: x']; json.dump(d, open(f, 'w')); run.report(str(tmp_path))
    md = (tmp_path / 'out' / 'report.md').read_text(); assert md.count(Y.how('P', 'K')) == 1 and 'check its bars against the page\n- page 2 system 1: key: x\n- If one of the systems' in md and 'cut in two' not in md
    d['systems'][1].update(page=1, system=1, cut_by_hand=True); json.dump(d, open(f, 'w')); run.report(str(tmp_path))
    d['systems'][1]['conflicts'] = []; json.dump(d, open(f, 'w')); run.report(str(tmp_path)); assert Y.how('P', 'K') not in (tmp_path / 'out' / 'report.md').read_text()
    assert '## Systems cut in two by your answer\n\n- page 1 system 2 was cut off the one above it.' in (tmp_path / 'out' / 'report.md').read_text()
