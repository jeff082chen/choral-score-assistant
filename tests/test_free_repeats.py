"""Printed words that leave open how often something is repeated (free_repeats.py): asked about, or only pointed out; nothing is changed by them"""
import json, os, sys
import cv2, numpy as np, pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import free_repeats as FR, playing_order as P, questions, rules  # noqa: E402
from test_playing_order import line, system  # noqa: E402

S = lambda: [system(1, 0, 400), system(1, 1, 1000), system(2, 0, 400), system(3, 0, 400)]
FREE, OWN = 'can be repeated as many times as desired. It is', 'enter and repeat individually'
read = lambda text, page=1: FR.printed({page: line(text, 100, 1400)}, S())
ask = lambda ds, repeats=(), order=None, s=None: FR.asked(ds, s or S(), list(repeats), order)


@pytest.mark.parametrize('text, kind', [
    (FREE, 'free count'), ('*X = unspecified number of repeats. (Around three', 'free count'), ('sing any number of times', 'free count'), ('repeat ad lib.', 'free count'), ('repeat as often as necessary', 'free count'),
    (OWN, 'on its own'), ('then all repeating individually', 'on its own'), ('repeat until line ends', 'on its own'), ('Iterari "ad lib." (ca. 5")', 'on its own'), ('repeat in your own time', 'on its own'),
    ('ad lib', None), ('breathe as often as necessary', None), ('hold as long as desired', None), ('three times', None), ('many times', None), ('repeat', None), ('until the line ends', None), ('repeat individuallyx', None)])
def test_the_words(text, kind):
    assert [d['kind'] for d in read(text)] == [kind] * bool(kind)


def test_words_of_one_direction_stand_on_one_line_and_on_a_page_with_music():
    assert not FR.printed({1: line('repeat', 100, 1300) + line('individually', 100, 1400)}, S()) and not read(OWN, page=9)


def test_the_words_have_their_place():
    d, = read('We repeat individually now'); assert d['box'] == [132, 1400, 356, 1420] and d['page'] == 1 and d['text'] == 'repeat individually'


@pytest.mark.parametrize('rule, text', [('count-left-open', FREE), ('repeat-on-its-own', OWN)])
def test_each_rule_can_be_left_out(monkeypatch, rule, text):
    monkeypatch.setattr(rules, 'SKIP', {rule}); assert not read(text) and len(read(FREE)) + len(read(OWN)) == 1


def test_the_question_names_the_repeat_and_gives_no_line_to_copy():
    q, = ask(read(FREE), [(5, 9)]); p = q['parts']
    assert not rules.informs(q) and 'The repeat of bars 6-10 is played twice.' in q['note'] and '"repeat 6-10 xN"' in q['note'] and p['copy'] == [] and p['lines'] == ['?'] and (q['system'], q['page']) == (1, 1)
    assert [(l['page'], l['box']) for l in q['looks']] == [(1, read(FREE)[0]['box'])] and 'files stay as they are' in q['note']
    out = {}; told, bad, _ = P.take('repeat 6-10 x4', S(), out); assert told and not bad and [x['times'] for x in out['order']['times']] == [4]


def test_a_repeat_of_one_bar():
    q, = ask(read(FREE), [(4, 4)]); assert 'The repeat of bar 5 is played twice.' in q['note'] and '"repeat 5-5 xN"' in q['note']
    out = {}; told, bad, _ = P.take('repeat 5-5 x3', S(), out); assert told and not bad


def test_the_repeats_of_the_page_come_before_those_of_the_next_and_without_one_the_bars_are_left_open():
    two, = ask(read(FREE), [(1, 2), (4, 6), (9, 10)]); assert 'repeats of bars 2-3, 5-7 are played twice' in two['note'] and '"repeat A-B xN"' in two['note'] and 'A and B:' in two['note']
    nxt, = ask(read(FREE), [(9, 10), (13, 14)]); assert 'bars 10-11 is' in nxt['note'] and nxt['page'] == 2
    none, = ask(read(FREE), [(13, 14)]); assert 'No repeat was read there: the files play these bars once.' in none['note'] and '"repeat A-B xN"' in none['note'] and none['page'] == 1


def test_the_bars_are_counted_with_the_rests_an_answer_put_in():
    s = S(); s[0]['rests'] = {0: dict(before=2)}; assert P.put_in(s[0], 0)[:2] == (2, 0)
    q, = ask(read(FREE, 2), [(10, 11)], s=s); assert 'repeat 11-12 xN' in q['note'] and q['page'] == 2
    assert 'No repeat' in ask(read(FREE, 2), [(8, 9)], s=s)[0]['note']         # still on page 1


def test_an_answer_about_that_repeat_ends_the_question_and_one_about_another_does_not():
    order = lambda a, b: dict(times=[{'from': a, 'to': b, 'times': 3}])
    assert not ask(read(FREE), [(5, 7)], order('p1.s1.b1', 'p1.s1.b3')) and ask(read(FREE), [(5, 7)], order('p2.s0.b0', 'p2.s0.b1')) and ask(read(FREE), [(5, 7)], dict(jumps=[1]))
    assert not ask(read(FREE), [], order('p2.s0.b0', 'p2.s0.b1'))


def test_what_each_sings_on_its_own_is_only_pointed_out_once_for_a_piece():
    q, = ask(read(OWN) + read('repeat until line ends', 2) + read(OWN)); assert rules.informs(q) and 'parts' not in q and q['page'] == 1
    assert q['note'].count('repeat individually') == 1 and 'page 2: "repeat until line ends"' in q['note'] and 'differ from a performance' in q['note']
    q.update(image='questions/look1.png'); text = '\n'.join(questions.look_at([q])); assert 'There is nothing to answer.' in text and 'look1.png' in text
    assert [rules.informs(q) for q in ask(read(FREE) + read(OWN))] == [False, True]


def test_words_under_the_last_staff_have_a_picture_too(tmp_path):
    (tmp_path / 'pages').mkdir(); page = np.full((1500, 1000, 3), 255, np.uint8); page[1400:1420, 300:320] = 0; cv2.imwrite(str(tmp_path / 'pages' / 'p-001.png'), page)
    got = questions.place_shown(str(tmp_path), S(), dict(page=1, box=[300, 1400, 320, 1420])); assert got.shape[0] == 1420 + 60 - 1340 and (got < 50).all(axis=2).any()
    up = questions.place_shown(str(tmp_path), S(), dict(page=1, box=[300, 900, 320, 920])); assert up.shape[0] == 1080 + 60 - 840        # down to the staff under it


def test_from_the_page_to_the_question_the_notice_and_the_report(tmp_path, monkeypatch):
    from test_rest_signs import run_all
    monkeypatch.setattr(rules, 'SKIP', {'rest-asked'}); words = line('as many times as desired', 100, 330) + line('repeat individually', 500, 330)
    md, exp, report = run_all(tmp_path / 'a', monkeypatch, words); out = tmp_path / 'a' / 'out' / 'questions'
    assert 'How often should the files play these bars?' in md and 'There is nothing to answer.' in md.split('## For your information')[1]
    assert exp['playing_order'] == dict(bars='1-2, 2', not_applied=[], repeats_after_a_jump=[], printed_not_followed=[dict(page=1, text='as many times as desired')])
    assert '"as many times as desired" is printed and not followed' in report and 'repeat individually' in report.split('For your information')[1]
    assert cv2.imread(str(out / 'look1.png')).shape[1] < 1000 and any(n.endswith('-1.png') for n in os.listdir(out))        # the words, not the whole page
    md, exp, report = run_all(tmp_path / 'b', monkeypatch, words, answers=dict(order=dict(times=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b1', 'times': 4}])))
    assert 'How often should' not in md and exp['playing_order']['bars'] == '1-2, 1-2, 1-2, 1-2' and exp['playing_order']['printed_not_followed'] == [] and 'There is nothing to answer.' in md
