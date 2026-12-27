"""The sign for several bars of rest (page_image.rest_signs), where it stands among the bars read, and the question about it
(playing_order.rest_places, rests_asked)."""
import os, sys
import numpy as np
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import page_image, playing_order as P, questions, rules  # noqa: E402

SP, TOP = 20, 200


def page():
    g = np.full((500, 1000), 255, np.uint8)
    for k in range(5):
        g[TOP + k * SP: TOP + k * SP + 2, 50:950] = 0
    return g


def sign(g, a, b, thick=12, end=SP * 2, y=TOP + 2 * SP + 1):
    g[y - thick // 2: y + thick // 2, a:b] = 0
    for x in (a, b - 3):
        g[y - end // 2: y + end // 2, x: x + 3] = 0
    return g


def found(g):
    return page_image.rest_signs(g, TOP, TOP + 4 * SP, 50, 950, SP)


def test_a_thick_line_with_a_stroke_at_both_ends_is_the_sign():
    (a, b), = found(sign(page(), 300, 600))
    assert abs(a - 300) <= 2 and abs(b - 600) <= 2
    assert len(found(sign(sign(page(), 100, 300), 500, 800))) == 2 and found(page()) == []


@pytest.mark.parametrize('what', [dict(b=370), dict(thick=5), dict(thick=36, end=48), dict(end=12), dict(thick=10, end=18), dict(y=TOP + SP), dict(y=TOP + 2 * SP + 10), dict(end=90)])
def test_what_is_too_short_thin_thick_bare_ended_or_off_the_middle_is_not(what):
    assert found(sign(page(), **{**dict(a=300, b=600), **what})) == []


def test_the_least_thickness_goes_by_the_spacing_and_not_by_whole_pixels():
    g = sign(page(), 300, 600, thick=8)
    assert page_image.rest_signs(g, TOP, TOP + 4 * SP, 50, 950, 19.9) == [] and len(page_image.rest_signs(sign(page(), 300, 600, thick=10), TOP, TOP + 4 * SP, 50, 950, 19.9)) == 1


@pytest.mark.parametrize('stems', [1, -1])
def test_a_beam_between_notes_whose_heads_stand_outside_the_staff_is_not(stems):
    import cv2
    g = page(); y = TOP + 2 * SP - 2 * stems; g[y - 7: y + 7, 300:600] = 0           # the beam lies along the middle of the staff
    head = y + stems * int(3.4 * SP)                                         # the heads: past the last line, under or over it
    for x in (300, 597):
        g[min(y, head): max(y, head), x: x + 3] = 0
        cv2.ellipse(g, (x, head), (13, 9), 0, 0, 360, 0, -1)
    assert found(g) == []
    # what it looks like with the staff alone cut out: the sign
    alone = g.copy(); alone[:TOP] = 255; alone[TOP + 4 * SP + 1:] = 255
    assert len(found(alone)) == 1
    # with the strokes of a sign as well at its ends (a staccato, an accent joined to it): the joined heads still tell
    assert found(sign(g, 300, 600)) == []


def test_strokes_on_one_side_of_the_line_only_are_not_a_sign():
    g = page(); y = TOP + 2 * SP + 1; g[y - 6: y + 6, 300:600] = 0
    for x in (300, 597):
        g[y - 25: y, x: x + 3] = 0
    assert found(g) == []


def test_a_beam_with_a_third_stem_or_a_note_joined_to_it_is_not():
    g = sign(page(), 300, 600); g[TOP + 2 * SP: TOP + 5 * SP, 450:453] = 0
    assert found(g) == []
    g = sign(page(), 300, 600); g[TOP + 2 * SP - 5: TOP + 2 * SP + 8, 600:640] = 0; g[TOP + SP: TOP + 3 * SP, 625:640] = 0
    assert found(g) == [] or found(g)[0][1] > 630


def system(*bars, staves=1):
    """bars: the places of the notes of each bar"""
    n = len(bars)
    return dict(page=2, system=0, ncol=n, extents=[(100 * c, 100 * c + 100) for c in range(n)], repeats=[(0, 0)] * n,
                staves=[dict(spacing=SP, top=TOP, bottom=TOP + 80, bars=[dict(events=[dict(pos=[x, 0], rest=False) for x in b]) for b in bars]) for _ in range(staves)])


def places(found, s):
    return [(r['col'], r['side'], r['signs'], r['staves']) for r in P.rest_places(found, s)]


def test_the_sign_stands_before_the_bar_whose_notes_come_after_it():
    s = system([120, 180], [520, 580], [620, 680])
    assert places([(0, 200, 500)], s) == [(1, 'before', 1, 1)]
    assert places([(0, 20, 100)], s) == [(0, 'before', 1, 1)] and places([(0, 700, 900)], s) == [(2, 'after', 1, 1)]


def test_a_bar_whose_every_note_stands_at_the_sign_is_the_sign():
    s = system([120, 180], [330, 350], [620, 680])                    # its number read as notes
    assert places([(0, 200, 500)], s) == [(1, 'is', 1, 1)]
    assert places([(0, 200, 500)], system([120], [330, 560], [620])) == [(2, 'before', 1, 1)]


def test_signs_on_several_staves_are_one_and_two_in_a_row_are_two():
    s = system([120, 180], [820, 880], staves=3)
    assert places([(0, 200, 500), (1, 201, 500), (2, 199, 502)], s) == [(1, 'before', 1, 3)]
    assert places([(0, 200, 400), (0, 500, 700), (1, 201, 400)], s) == [(1, 'before', 2, 2)]


def asked(rests=None, **sign):
    s = [system([120, 180], [820, 880], staves=2), system([120, 180], [820, 880], staves=2)]; s[1]['system'] = 1
    r = dict(col=1, side='before', signs=1, staves=2); r.update(sign)
    P.with_rests(dict(systems=s), dict(rests=rests or {}))
    return P.rests_asked(dict(systems=[dict(), dict(evidence=dict(rest_signs=[r]))]), s, rests)


def test_the_question_gives_the_answer_to_copy_and_says_the_count_changes():
    q, = asked()
    assert (q['kind'], q['page'], q['system']) == ('bars of rest', 2, 1)
    assert 'stands before bar 4.' in q['note'] and '"before bar 4 rest N bars"' in q['note'] and 'not in the files' in q['note']
    assert 'counted N higher' in q['note'] and 'counted by this program' in q['note'] and 'staves' not in q['note']
    assert '"bar 4 is N bars of rest"' in asked(side='is')[0]['note'] and 'N - 1 higher' in asked(side='is')[0]['note']
    assert '2 signs' in asked(signs=2)[0]['note'] and 'Add the numbers up' in asked(signs=2)[0]['note']
    assert 'on 1 of 2 staves' in asked(staves=1)[0]['note']
    assert 'If there is no such sign' in ' '.join(questions.asked_as(q, dict(page=2, system=1), {})['filling'])


def test_an_answered_sign_is_not_asked_about_again_and_the_answer_in_the_question_is_understood():
    assert asked({'p2.s1.b1': dict(before=16)}) == []
    q, = asked({'p2.s0.b0': dict(before=16)})                          # another place: the bars are counted on
    assert 'stands before bar 20.' in q['note']
    assert len(asked({'p2.s1.b1': {'is': 2}})) == 1                     # the bar is one sign, before it stands another
    s = [system([1], [2]), system([1], [2])]; s[1]['system'] = 1
    for side in ('before', 'after', 'is'):
        text = asked(side=side)[0]['note'].split('nswer "')[1].split('"')[0].replace(' N ', ' 16 ')
        out = {}; told, bad, rest = P.take_rests(text, s, out)
        assert out['rests'] == {'p2.s1.b1': {side: 16}} and not bad and not rest.strip()


# ---- the steps themselves: the page is looked at, the question asked, the report written

def run_all(root, monkeypatch, words=(), answers=None, answer=None):
    """voices, questions, export and report on a drawn page of one staff with the sign between its two bars -> (questions.md, the
    export report, report.md)"""
    import json, cv2
    import export, run, voices as V
    from test_export_twice import _job
    job = _job(root, 0, (4, 4), 4); work = root / 'work'
    f = json.load(open(work / 'fused.json')); s = f['systems'][0]
    s.update(extents=[[50, 500], [500, 950]], repeats=[[0, 0], [4, 4]])
    s['staves'][0].update(top=TOP, bottom=TOP + 4 * SP, spacing=SP, x0=50, x1=950, clef=['G', 2, 0], kind='single')
    for b, x in zip(s['staves'][0]['bars'], (100, 800)):
        b.update(status='agree', L='4', a=None, h=None); b['events'][0]['pos'] = [x, TOP]
    json.dump(f, open(work / 'fused.json', 'w'))
    if answers:
        json.dump(answers, open(root / 'answers.json', 'w'))
    (work / 'pages').mkdir(); cv2.imwrite(str(work / 'pages' / 'p-001.png'), sign(page(), 300, 600))
    monkeypatch.setattr(V, 'ocr_words', lambda *a, **k: list(words)); monkeypatch.setattr(V, 'margin_name', lambda *a: 'S')
    for main, args in ((V.main, []), (questions.main, []), (export.main, ['--no-audio', '--tempo', '96'])):
        monkeypatch.setattr(sys, 'argv', ['x', job] + args)
        try:
            main()
        except SystemExit as e:
            assert e.code in (0, 3)
    run.report(str(root))
    return ((root / 'out' / 'questions.md').read_text(), json.load(open(root / 'out' / 'export_report.json')), (root / 'out' / 'report.md').read_text())


def test_a_sign_on_the_page_is_asked_about_and_listed_as_missing_until_it_is_answered(tmp_path, monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', set())
    md, exp, report = run_all(tmp_path / 'a', monkeypatch)
    assert '\nbefore bar 2 rest N bars\n' in md and exp['rests_missing'] == [dict(page=1, system=1, side='before', signs=1, bar=2)]
    assert exp['bars'] == 2 and '- page 1, system 1: a sign before bar 2' in report and 'rests_put_in' not in exp
    md, exp, report = run_all(tmp_path / 'b', monkeypatch, answers=dict(rests={'p1.s0.b1': dict(before=16)}))
    assert 'rest N bars' not in md and 'rests_missing' not in exp and '16 before bar 18' in md
    assert exp['bars'] == 18 and exp['rests_put_in'] == [dict(first=2, last=17, bars=16, page=1, length='4', then=None)]
    assert '- bars 2-17 (page 1): 16 bars of 4 quarter notes' in report and 'are missing' not in report


def test_as_it_ships_the_page_is_not_looked_at_and_what_the_user_says_is_done_all_the_same(tmp_path, monkeypatch):
    import json, voices
    monkeypatch.setattr(rules, 'SKIP', rules.not_in_use({})); monkeypatch.setattr(voices, 'rest_signs', lambda *a: 1 / 0)
    md, exp, report = run_all(tmp_path / 'a', monkeypatch)
    assert 'rest N bars' not in md.split('## ')[0] and '. bars of rest' not in md and 'rests_missing' not in exp and 'are missing' not in report
    assert 'rest_signs' not in (tmp_path / 'a' / 'work' / 'voices.json').read_text()
    s = json.load(open(tmp_path / 'a' / 'work' / 'fused.json'))['systems']
    for text, first in (('before bar 2 rest 16 bars', 2), ('after bar 2 rest 16 bars', 3), ('bar 2 is 16 bars of rest', 2)):
        said = {}; told, bad, rest = P.take_rests(text, s, said)
        assert told and not bad and not rest.strip()
        md, exp, report = run_all(tmp_path / text.replace(' ', '-'), monkeypatch, answers=said)
        assert [(x['first'], x['bars']) for x in exp['rests_put_in']] == [(first, 16)] and '16 bars of 4 quarter notes' in report


def test_words_about_the_playing_order_are_asked_about_and_said_in_the_report(tmp_path, monkeypatch):
    words = [('three', 90, 600, 150, 660, 170), ('times', 90, 670, 150, 730, 170)]
    md, exp, report = run_all(tmp_path / 'a', monkeypatch, words)
    assert '\nrepeat 2-2 x3\n' in md and '"three times" is printed and not followed' in report and 'in this order: 1-2, 2.' in report
    order = dict(times=[{'from': 'p1.s0.b1', 'to': 'p1.s0.b1', 'times': 3}], jumps=[dict(after='p1.s0.b1', to='p1.s0.b0', stop='p1.s0.b0', repeats=False)])
    md, exp, report = run_all(tmp_path / 'b', monkeypatch, words, dict(order=order))
    assert 'were read' not in md and 'in this order: 1-2, 2, 2, 1.' in report and 'not taken (the convention)' in report and 'not followed' not in report
    # three verses under the repeat
    md, exp, report = run_all(tmp_path / 'd', monkeypatch, [(f'{n}.', 90, 560, 290 + 20 * n, 575, 300 + 20 * n) for n in (1, 2, 3)], dict(systems={'p1.s0': dict(staves=['S'])}))
    assert '\nrepeat 2-2 x3\n' in md and '"1. 2. 3." is printed and not followed' in report
    # a length the user gave
    assert '- bar 2: 8 beats. "bar 2 is as long as read" takes it back' in run_all(tmp_path / 'e', monkeypatch, answers=dict(lengths={'p1.s0.b1': 8}))[2]
    # no words, no answer: nothing is said
    assert 'playing_order' not in run_all(tmp_path / 'c', monkeypatch)[1]
