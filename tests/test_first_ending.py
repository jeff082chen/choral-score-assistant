"""first-ending: which bars are the first ending of a repeat (export.first_endings), and how the piece is then played."""
import os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import export, playing_order as P  # noqa: E402


def read(n, starts=(), ends=(), **brackets):
    """n bars counted from 1, with the numbers of the brackets read at them: b4='1'. The brackets are what either engine
    saw or both (fuse.py joins them), so a 1 both engines report is the same here as the 1 of one"""
    return [dict(page=1, system=0, repeat_start=i in starts, repeat_end=i in ends, ending=None, ending_starts=list(brackets.get(f'b{i}', ''))) for i in range(1, n + 1)]


def played(b):
    export.first_endings(b)
    return P.spans(P.bar_order(b))


def test_the_bars_from_the_bracket_to_the_sign_are_played_once():
    assert played(read(8, [2], [5], b4='1')) == '1-5, 2-3, 6-8'
    assert played(read(8, [2], [5], b5='1', b6='2')) == '1-5, 2-4, 6-8'
    assert played(read(8, [], [5], b5='1')) == '1-5, 1-4, 6-8'


@pytest.mark.parametrize('starts, at', [([3], 3), ([1], 1), ([], 1)])
def test_a_repeat_of_one_bar_under_a_1_is_still_a_repeat(starts, at):
    """the whole repeat cannot be its first ending; at the first bar of the piece no sign is printed"""
    assert played(read(5, starts, [at], **{f'b{at}': '1'})) == {3: '1-3, 3-5', 1: '1, 1-5'}[at]


def test_a_longer_repeat_whose_first_bar_has_a_1_is_played_twice():
    assert played(read(6, [2], [4], b2='1')) == '1-4, 2-6'
    assert played(read(6, [], [3], b1='1')) == '1-3, 1-6'
    assert played(read(6, [2], [4], b2='1', b4='1')) == '1-4, 2-3, 5-6'          # and the bracket that is one still counts


def test_a_2_behind_the_sign_gives_the_first_ending_its_last_bar():
    assert played(read(9, [], [6], b7='2')) == '1-6, 1-5, 7-9'
    assert played(read(9, [], [6], b7='3')) == '1-6, 1-9'
    assert played(read(9, [6], [6], b7='2')) == '1-6, 6-9'          # but not where that bar is the whole repeat
    assert played(read(4, [], [1], b2='2')) == '1, 1-4'


def test_a_bracket_that_does_not_belong_to_the_sign_is_not_taken():
    assert played(read(9, [], [6], b2='1')) == '1-6, 1-9'              # five bars before the end: over the limit
    assert played(read(9, [], [6], b3='1')) == '1-6, 1-2, 7-9'         # four
    assert played(read(9, [5], [6], b4='1')) == '1-6, 5-9'             # before the repeat begins
    assert played(read(9, [], [4, 6], b4='1')) == '1-4, 1-3, 5-6, 1-3, 5-9'      # the bracket is the one of the repeat before
    b = read(9, [], [], b4='1')
    assert played(b) == '1-9' and not any(x['ending'] for x in b)       # no sign, no ending: none in the score file either


def test_it_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(export.rules, 'SKIP', {'first-ending'})
    assert played(read(8, [2], [5], b4='1')) == '1-5, 2-8'


# ---- what the user says about it, and where it may be longer than taken

def answered(b, *said, width=5):
    """the bars in systems of `width`, after these answers -> (how they are played, what is not applied, the prompts)"""
    systems = [dict(page=1, system=k, ncol=len(b[a:a + width])) for k, a in enumerate(range(0, len(b), width))]; out = {}
    for i, x in enumerate(b):
        x.update(page=1, system=i // width)
    for s in said:
        told, bad, rest = P.take(s, systems, out)
        assert told and not bad and not rest.strip(' .,;，。；'), (told, bad, rest)
    order, gone = P.said_order(out.get('order'), systems)
    assert not gone
    P.repeats_set(b, order); export.first_endings(b, order)
    return P.spans(P.bar_order(b, order)), P.endings_not_done(b, order), P.longer_endings(b, order)


@pytest.mark.parametrize('said', ['bars 3-9 are the first ending', 'bar 3 to bar 9 is the 1st ending', 'Bars 3 - 9 are a first ending', '第 3-9 小節是第一結尾',
                                  '第3到9小節是第1個結尾', 'p1 s1 b3 - p1 s2 b4 are the first ending', '第 1 頁第 1 系統第 3 小節到第 1 頁第 2 系統第 4 小節是第一結尾'])
def test_the_bars_the_user_names_are_the_first_ending_whatever_was_read(said):
    for brackets in (dict(b9='1'), dict(b3='1', b9='1'), {}, dict(b10='2')):
        assert answered(read(12, [2], [9], **brackets), said) == ('1-9, 2, 10-12', [], [])


def test_one_bar_none_and_the_last_answer():
    assert answered(read(8, [2], [5]), 'bar 5 is the first ending')[0] == '1-5, 2-4, 6-8'
    assert answered(read(8, [2], [5]), '第 5 小節是第一結尾')[0] == '1-5, 2-4, 6-8'
    for no in ('bars 4-5 are no first ending', 'bar 5 is not the first ending', '第 4-5 小節不是第一結尾'):
        assert answered(read(8, [2], [5], b4='1', b6='2'), no) == ('1-5, 2-8', [], [])
    assert answered(read(8, [2], [5], b4='1'), 'bars 4-5 are no first ending', 'bars 3-5 are the first ending')[0] == '1-5, 2, 6-8'
    assert answered(read(9, [1, 5], [4, 8]), 'bar 4 is the first ending', 'bar 8 is the first ending')[0] == '1-4, 1-3, 5-8, 5-7, 9'


def test_with_how_often_and_a_repeat_that_was_not_read():
    assert answered(read(8), 'repeat 2-5 x3, bars 4-5 are the first ending')[0] == '1-5, 2-5, 2-3, 6-8'
    # the bar the user names is where it goes back to, not a sign read inside it
    assert answered(read(12, [5], [9]), 'repeat 2-9 x2, bars 3-9 are the first ending')[:2] == ('1-9, 2, 10-12', [])


def test_one_answer_is_kept_for_a_repeat():
    out = {}; systems = [dict(page=1, system=0, ncol=8)]
    P.take('bars 4-5 are the first ending', systems, out); P.take('bar 5 is no first ending', systems, out)
    assert out['order']['endings'] == [{'from': None, 'to': 'p1.s0.b4'}]


@pytest.mark.parametrize('said, why', [('bars 4-6 are the first ending', 'no repeat ends with bar 6'), ('bars 2-5 are the first ending', 'goes back to bar 2'),
                                       ('bars 1-5 are the first ending', 'goes back to bar 2'), ('bars 4-9 are the first ending', 'another repeat ends inside'),
                                       ('bar 6 is no first ending', 'no repeat ends with bar 6')])
def test_an_ending_that_does_not_fit_the_bars_is_said_and_what_was_read_stands(said, why):
    b = lambda: read(12, [2], [5, 9], b5='1')
    order, gone, _ = answered(b(), said)
    assert order == answered(b())[0] and len(gone) == 1 and why in gone[0]


def test_an_answer_the_wrong_way_round_or_of_no_bar_is_told():
    for said, why in (('bars 5-4 are the first ending', 'bar 4 comes before bar 5'), ('bars 4-50 are the first ending', 'no bar 50')):
        out = {}; told, bad, _ = P.take(said, [dict(page=1, system=0, ncol=8)], out)
        assert not told and why in bad[0] and not out.get('order')


def test_a_bracket_read_in_two_pieces_is_one_ending_and_that_is_said():
    order, _, longer = answered(read(12, [2], [9], b4='1', b9='1'))
    assert order == '1-9, 2-3, 10-12' and longer == [dict(first=8, last=8, others=[3], taken=3)]
    said = P.said_longer(longer[0])
    assert 'bars 4-9 are played as the first ending' in said and 'read at bar 4 and another at bar 9' in said
    assert '"bar 9 is the first ending" (the bars from 4 to 8 are then played every time) or "bar 9 is no first ending"' in said
    # two endings side by side: the bracket belongs to the first of them alone
    order, _, longer = answered(read(12, [2], [8, 9], b4='1', b8='1', b9='1'))
    assert longer == [dict(first=7, last=7, others=[3], taken=3)] and order.startswith('1-8, 2-3, 9')
    # two repeats, each with its own
    order, _, longer = answered(read(15, [2, 8], [5, 13], b3='1', b5='1', b10='1', b12='1'))
    assert order == '1-5, 2, 6-13, 8-9, 14-15' and [(x['taken'], x['first'], x['last']) for x in longer] == [(2, 4, 4), (9, 11, 12)]


def test_the_answers_in_the_report_undo_it():
    import re
    b = lambda: read(12, [2], [9], b4='1', b8='1')
    back, none = re.findall('"(.*?)"', P.said_longer(answered(b())[2][0]))
    assert (back, none) == ('bars 8-9 are the first ending', 'bars 8-9 are no first ending')
    assert answered(b(), back) == ('1-9, 2-7, 10-12', [], []) and answered(b(), none) == ('1-9, 2-12', [], [])


def test_where_several_other_brackets_were_read_nothing_is_changed():
    order, _, longer = answered(read(12, [2], [9], b3='1', b5='1', b9='1'))
    assert order == '1-9, 2-8, 10-12' and longer == [dict(first=8, last=8, others=[4, 2])]
    said = P.said_longer(longer[0])
    assert 'bar 9 is taken as the first ending' in said and 'read at bar 5 and at bar 3' in said and 'from there to bar 8 are played once too often' in said
    assert '"bars 5-9 are the first ending" or "bars 3-9 are the first ending"' in said


def test_it_can_be_switched_off_alone(monkeypatch):
    monkeypatch.setattr(P.rules, 'SKIP', {'ending-longer'})
    assert answered(read(12, [2], [9], b4='1', b9='1')) == ('1-9, 2-8, 10-12', [], [])


def test_where_no_longer_ending_is_said():
    prompts = lambda b, *said: answered(b, *said)[2]
    assert not prompts(read(12, [2], [9], b9='1'))
    assert not prompts(read(12, [2], [9], b6='1', b9='1'))                        # the first bar of a system
    assert not prompts(read(12, [4], [9], b4='1', b9='1'))                        # where the repeat begins
    assert not prompts(read(12, [4], [9], b3='1', b9='1')) and not prompts(read(12, [], [9], b1='1', b9='1'))
    assert not prompts(read(12, [], [4, 9], b4='1', b9='1'))                      # the ending of the repeat before
    assert not prompts(read(12, [2], [9], b4='2', b9='1')) and not prompts(read(14, [2], [9], b3='1'))      # no ending taken
    assert not prompts(read(12, [2], [9], b4='1', b9='1'), 'bar 9 is the first ending')                     # answered
    assert not prompts(read(12, [2], [9], b4='1', b9='1'), 'bar 9 is no first ending')


def test_the_first_bar_read_of_a_system_is_its_first_also_behind_bars_put_in():
    b = read(12, [2], [9], b7='1', b9='1')
    for i, x in enumerate(b):
        x.update(page=1, system=i // 5)
    export.first_endings(b)
    for x in b:
        x['ending'] = None; x.pop('lengthened', None)
    b[8]['ending'] = 1
    assert [x['others'] for x in P.longer_endings(b)] == [[6]]
    b[5]['put_in'] = True
    assert not P.longer_endings(b)


def test_it_is_listed_and_reported_and_goes_when_answered(tmp_path, monkeypatch):
    import json
    import review, run
    from test_export_twice import _job
    def files(root, order=None, end=4):
        job = _job(root, 0, (4, 4), 4); f = json.load(open(root / 'work' / 'fused.json')); v = json.load(open(root / 'work' / 'voices.json'))
        s = f['systems'][0]; bars = s['staves'][0]['bars']
        s.update(ncol=6, lengths=['4'] * 6, metre_a=[[4, 4]] * 6, endings=[[], [], ['1'], [], [], ['1']], extents=[[100 * c, 100 * c + 100] for c in range(6)])
        s['staves'][0].update(top=100, bottom=140, spacing=10, clef=['G', 2, 0], bars=[dict(bars[0], status='agree', L='4', a=None, h=None) for _ in range(6)])
        s['repeats'] = [[0, 0], [0, 0], [0, 0], [0, 0], [0, 0], [0, end]]
        json.dump(f, open(root / 'work' / 'fused.json', 'w')); v['flags'] = []; json.dump(v, open(root / 'work' / 'voices.json', 'w'))
        if order:
            json.dump(dict(order=order), open(root / 'answers.json', 'w'))
        for main, args in ((export.main, [job, '--no-audio', '--tempo', '96']), (review.main, [str(root)])):
            monkeypatch.setattr(sys, 'argv', ['x'] + args)
            try:
                main()
            except SystemExit as e:
                assert e.code in (0, 3)
        run.report(str(root))
        return (json.load(open(root / 'out' / 'export_report.json')), (root / 'out' / 'report.md').read_text(),
                [i for i in json.load(open(root / 'out' / 'review' / 'review.json'))['items'] if i['reason'] == 'ending-longer'])
    exp, md, items = files(tmp_path / 'a')
    x, = exp['first_endings_unsure']; i, = items
    assert (x['bar'], x['last'], x['others'], x['page'], x['taken']) == (6, 6, [3], 1, 3) and 'bars 3-6 are played as the first ending' in x['why']
    assert exp['first_endings'] == [2, 3, 4, 5] and exp['bars_played'] == 8
    assert '## First endings of more bars than one bracket shows' in md and x['why'] in md and 'NOT APPLIED' not in md
    assert (i['bar'], i['page'], i['system'], i['bar_in_system'], i['unit']) == (3, 1, 1, 3, 'bar') and x['why'] in i['why']
    exp, md, items = files(tmp_path / 'b', dict(endings=[{'from': 'p1.s0.b2', 'to': 'p1.s0.b5'}]))
    assert 'first_endings_unsure' not in exp and 'more bars than one bracket' not in md and not items and 'in this order: 1-6, 1-2.' in md
    exp, md, _ = files(tmp_path / 'c', dict(endings=[{'from': 'p1.s0.b1', 'to': 'p1.s0.b3'}]))
    assert '- NOT APPLIED: bars 2-4 are not taken as a first ending: no repeat ends with bar 4' in md
    exp, md, items = files(tmp_path / 'd', dict(endings=[{'from': 'p1.s0.b5', 'to': 'p1.s0.b5'}]))         # it is as it was taken
    assert 'first_endings_unsure' not in exp and not items
    # a repeat only the user knows of: the review list goes by the same bars as the report
    exp, md, items = files(tmp_path / 'e', dict(times=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b5', 'times': 2}]), end=0)
    assert len(exp['first_endings_unsure']) == len(items) == 1


# ---- a bracket at the first bar of a system: asked about, never taken

def systems_of(widths, ends, brackets, starts=(), rests=None):
    """systems of so many bars, two staves each; ends, starts: bars with the sign of a repeat; brackets: {bar: numbers read}, all from 1"""
    out, n = [], 0
    for k, w in enumerate(widths):
        no = range(n + 1, n + w + 1); n += w
        out.append(dict(page=1 + k // 2, system=k % 2, ncol=w, staves=[{}, {}], repeats=[[8 * (b in starts), 8 * (b in ends)] for b in no], endings=[list(brackets.get(b, '')) for b in no]))
    for at, r in (rests or {}).items():
        out[at[0]].setdefault('rests', {})[at[1]] = r
    return out


def asked(s, order=None):
    import questions
    return questions.endings_asked(s, order)


def test_a_bracket_at_the_first_bar_of_a_system_is_asked_about_and_its_answer_is_played():
    import questions
    s = systems_of([4, 6, 4], [10], {5: '1', 11: '2'}); q, = asked(s); p = questions.asked_as(q, {}, {})
    assert (q['page'], q['system'], q['bar']) == (1, 1, 5) and p['lines'] == ['bars A-10 are the first ending'] and p['copy'] == [] and 'at bar 5 (page 1 system 2, its first bar)' in q['note'] and 'A bracket' in q['note']
    out = {}; assert P.take('bars 5-10 are the first ending', s, out)[0] and asked(s, out['order']) == []
    out = {}; assert P.take('bar 10 is the first ending', s, out)[0] and asked(s, out['order']) == []          # it is as it was taken
    out = {}; assert P.take('bars 10 is no first ending'.replace('bars', 'bar'), s, out)[0] and asked(s, out['order']) == []
    out = {}; assert P.take('repeat 1-10 x1', s, out)[0] and asked(s, out['order']) == []                      # no repeat, no ending


def test_all_brackets_of_the_repeat_are_named_and_the_picture_is_that_of_the_nearest():
    q, = asked(systems_of([4, 4, 4, 6], [18], {5: '1', 9: '1', 18: '1'}))
    assert 'Brackets numbered 1 were' in q['note'] and 'at bar 5 (page 1 system 2, its first bar) and bar 9 (page 2 system 1, its first bar)' in q['note'] and (q['page'], q['system'], q['bar']) == (2, 2, 9)


@pytest.mark.parametrize('widths, ends, brackets, starts', [
    ([4, 6, 4], [10], {6: '1', 11: '2'}, []),           # not the first bar of its system: ending-longer takes it
    ([4, 6, 4], [10], {5: '2', 11: '2'}, []),           # a 2
    ([4, 6, 4], [10], {5: '1'}, []),                    # no first ending is taken at all
    ([4, 6, 4], [], {5: '1', 11: '2'}, []),             # no repeat
    ([4, 6, 4], [10], {5: '1', 11: '2'}, [5]),          # the repeat begins there
    ([4, 6, 4], [10], {1: '1', 11: '2'}, []),           # at the first bar of the piece
    ([4, 6, 4], [7, 10], {5: '1', 11: '2'}, []),        # another repeat ends between them
    ([4, 10, 4], [7, 14], {5: '1', 15: '2'}, []),
    ([4, 10, 4], [14], {6: '1', 8: '1', 15: '2'}, []),  # two inside the system: ending-longer lists them
    ([4, 6, 4], [10], {5: '1', 9: '1', 11: '2'}, []),   # more than the last bar is taken
    ([4, 3, 4], [7], {5: '1', 8: '2'}, [])])            # near enough: taken
def test_where_nothing_is_asked(widths, ends, brackets, starts):
    assert asked(systems_of(widths, ends, brackets, starts)) == []


def test_bars_of_rest_put_in_are_counted_and_the_switch_holds(monkeypatch):
    s = systems_of([4, 6, 4], [10], {5: '1', 11: '2'}, rests={(1, 0): dict(before=3), (1, 2): dict(after=2)}); q, = asked(s)
    assert 'at bar 8 (page 1 system 2' in q['note'] and 'bars A-15 are the first ending' in q['note']
    s = systems_of([4, 6, 4], [10], {5: '1', 11: '2'}, rests={(1, 5): {'is': 4}}); q, = asked(s); assert 'bars A-13 are the first ending' in q['note']
    monkeypatch.setattr(P.rules, 'SKIP', {'ending-start-asked'}); assert asked(s) == []


def test_it_is_among_the_questions_of_the_piece():
    import questions
    from test_repeat_end_unseen import piece
    s = piece(starts=[2], ends=[8]); s[0]['endings'] = [[]] * 4; s[1]['endings'] = [['1'], [], [], []]; v = dict(systems=[dict(page=1, system=k, staves=[dict(role='voice', voices=[x]) for x in 'SA']) for k in range(2)], voices=['S', 'A'], tempos=[[1, 0, 0, 60]])
    find = lambda a: [x for x in questions.find(dict(systems=s), v, a) if 'begin' in x['parts']['ask'] and 'ending' in x['parts']['ask']]
    assert find({}) == []                        # four bars from the sign: taken
    s[0]['ncol'] = 3; s[1]['ncol'] = 5; r = s[0]['repeats'].pop(); s[1]['repeats'].insert(0, r); s[0]['endings'].pop(); s[1]['endings'] = [['1'], [], [], [], ['1']]
    x, = find({}); assert 'bars A-8 are the first ending' in x['note'] and find(dict(order=dict(endings=[{'from': 'p1.s1.b0', 'to': 'p1.s1.b4'}]))) == []
