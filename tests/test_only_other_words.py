"""The other ways to print that a voice sings a passage some of the times only (rules.py, direction-only): in six languages, as the
text reading gives them, word by word with their places. They are asked about and nothing is changed."""
import os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import playing_order as P, run  # noqa: E402

STAFF = lambda top: dict(top=top, bottom=top + 40, spacing=10)
SYSTEMS = [dict(page=1, system=0, ncol=4, lengths=['4'] * 4, staves=[STAFF(200), STAFF(400)], extents=[(0, 100), (100, 200), (200, 300), (300, 400)])]
VOICES = dict(systems=[dict(staves=[dict(role='voice', voices=['S']), dict(role='voice', voices=['A'])])])


def line(text, x=110, y=350):
    """a line of print as the words read: the height of a letter is 12, its width 6"""
    out = []
    for w in text.split(' '):
        out.append((w, 90.0, x, y, x + 6 * len(w), y + 12)); x += 6 * len(w) + 6
    return out


def read(*lines):
    return [d for d in P.printed({1: [w for l in lines for w in l]}, SYSTEMS) if d['kind'] == 'only']


@pytest.mark.parametrize('text, times', [
    ('play 2nd time', 2), ('sing the third time', 3), ('on 2nd time', 2), ('2nd time', 2), ('last time', 'last'), ('on the repeat', 2), ('enter on repeat', 2), ('repeat only', 2),
    ('on D.S.', 'last'), ('D.C. only', 'last'), ('both times', 'every'),
    ('2a volta', 2), ('2ª volta', 2), ('1 a volta', 1), ('la seconda volta', 2), ('solo la 2ª volta', 2), ('ultima volta sola', 'last'),
    ('beim 2. Mal', 2), ('nur beim zweiten Mal', 2), ('bei der Wiederholung', 2),
    ('2e fois', 2), ('la 2e fois seulement', 2), ('la première fois', 1), ('à la reprise', 2),
    ('第二次才唱', 2), ('第 二 遍 才 唱', 2), ('反覆時加入', 2), ('僅第二次', 2), ('只在第二次唱', 2),
    ('2回目のみ', 2), ('２ 回 目 の み', 2), ('2回目だけ', 2), ('繰り返し時', 2), ('くり返しのときのみ', 2)])
def test_each_way_to_print_it_is_read_with_the_time_it_names(text, times):
    d, = read(line(text)); assert (d['system'], d['staff'], d['col'], d['times']) == (0, 1, 1, times) and 'rests' not in d


@pytest.mark.parametrize('text, rests, sings', [
    ('tacet 1st time', 1, 2), ('1st time tacet', 1, 2), ('2nd time tacet', 2, 1), ('1x tacet', 1, 2), ('Tacet 2 x', 2, 1), ('3x tacet', 3, None), ('tacet the last time', 'last', None),
    ('tacet la prima volta', 1, 2), ('1ª volta tacet', 1, 2), ('1. Mal tacet', 1, 2), ('tacet beim ersten Mal', 1, 2), ('tacet la 1re fois', 1, 2), ('1re fois tacet', 1, 2),
    ('第一遍不唱', 1, 2), ('第一次休息', 1, 2), ('1回目は休み', 1, 2)])
def test_where_it_names_the_time_of_rest_the_other_one_of_two_is_sung(text, rests, sings):
    d, = read(line(text)); assert (d['rests'], d['times']) == (rests, sings)


@pytest.mark.parametrize('text', ['1st time', '3rd time', 'three times', 'no repeats on D.S.', 'D.S. al Fine', '第三遍奏完再往下', 'at this time', 'once upon a time', 'for rehearsal only', 'the repeat sign', 'Volta', 'tacet al fine', '第二首', '反覆'])
def test_other_words_are_none(text):
    assert not read(line(text))


def test_second_time_alone_counts_only_with_no_word_beside_it():
    assert read(line('second time')) and not read(line('the second time around')) and not read(line('Love'), line('second time', x=140))
    assert read(line('Love', x=10), line('second time', x=140)) and read(line('Love', y=300), line('second time'))
    assert read(line('the second time only'))           # with "only" it was read before


def test_words_on_two_lines_are_none():
    assert not read(line('on the'), line('repeat', y=380)) and not read(line('2nd time', x=110, y=350)[:1] + line('time tacet', y=380))


def test_a_way_with_only_is_read_once_and_as_before():
    d, = read(line('only the last time')); assert d['times'] == 'last' and d['text'] == 'only the last time'
    d, = read(line('play 2nd time only')); assert d['text'] == '2nd time only' and d['times'] == 2


def asked(*lines, repeats=((1, 3),)):
    return P.only_asked(P.only_open(read(*lines), SYSTEMS, VOICES, list(repeats), None), SYSTEMS)


def test_the_question_can_be_answered_with_the_last_bar_put_in():
    q, = asked(line('2回目のみ')); assert q['note'].startswith('"2回目のみ" is printed over the staff of A at bar 2 ') and 'answer "A sings bars 2-M only the 2nd time"' in q['note']
    out = {}; P.take('A sings bars 2-4 only the 2nd time', SYSTEMS, out); assert out['order']['only']
    assert not P.only_open(read(line('2回目のみ')), SYSTEMS, VOICES, [(1, 3)], out['order'])


def test_the_brackets_of_other_languages_close_a_passage_too():
    q, = asked(line('2回目のみ'), line('（2回目のみ）', x=310)); assert q['parts']['copy'] == ['A sings bars 2-4 only the 2nd time'] and 'bracket' not in read(line('2回目のみ'))[0]


def test_a_rest_is_asked_about_as_a_rest():
    q, = asked(line('tacet 1st time')); assert 'If A should rest there the 1st time and the bars are played twice, answer "A sings bars 2-M only the 2nd time"' in q['note']
    q, = asked(line('tacet last time')); assert 'If A should rest there that time, answer "A sings bars 2-M only the Nth time", with N the times it does sing' in q['note']


def test_both_times_ends_a_passage_and_asks_nothing():
    (_, vs, a, b, _), = P.only_open(read(line('beim 2. Mal'), line('both times', x=310)), SYSTEMS, VOICES, [(1, 3)], None); assert (vs, a, b) == (['A'], 1, 2)
    assert not asked(line('both times'))


def test_the_report_says_which_language_they_are_read_in():
    assert '--lang eng+jpn' in run.HAN_WORDS and 'HAN_WORDS' in open(run.__file__).read().split("## Questions (out/questions.md")[1][:80]
