"""The order the bars are played in (pipeline/playing_order.py): repeats played as often as the user says, D.S. and D.C.,
al Fine and al Coda, first endings among them; what the user writes; the words asked about; the score file read back."""
import os, sys
from fractions import Fraction as F
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import notation, playing_order as P, questions  # noqa: E402


def bars(n, starts=(), ends=(), first=()):
    """n bars, counted from 1 as in the score; first: the bars of first endings"""
    return [dict(repeat_start=i in starts, repeat_end=i in ends, ending=1 if i in first else None, L=F(4), metre=(4, 4), key=0, page=1, system=0)
            for i in range(1, n + 1)]


def played(b, *said):
    """how these bars are played after this answer, as '1-3, 2-4'"""
    system = [dict(page=1, system=0, ncol=len(b))]; out = {}
    for s in said:
        told, bad, rest = P.take(s, system, out)
        assert told and not bad and not rest.strip(' .,;，。；'), (told, bad, rest)
    order, gone = P.said_order(out.get('order'), system)
    assert not gone
    P.repeats_set(b, order)
    return P.spans(P.bar_order(b, order)), order


def test_without_an_answer_repeats_are_played_twice_and_first_endings_once():
    assert played(bars(6))[0] == '1-6'
    assert played(bars(6, [2], [4]))[0] == '1-4, 2-6'
    assert played(bars(6, [], [3]))[0] == '1-3, 1-6'
    assert played(bars(8, [2], [5], [4, 5]))[0] == '1-5, 2-3, 6-8'
    assert played(bars(8, [1, 5], [4, 8]))[0] == '1-4, 1-8, 5-8'


@pytest.mark.parametrize('said', ['repeat 3-5 x3', 'repeat bars 3-5 3 times', 'Repeat bar 3 to bar 5 x3', '第 3-5 小節奏 3 次', '第3到5小節唱三遍',
                                  'repeat p1 s1 b3 - p1 s1 b5 x3', 'repeat page 1 system 1 bar 3 to page 1 system 1 bar 5 x3',
                                  '第 1 頁第 1 系統第 3 小節到第 1 頁第 1 系統第 5 小節奏 3 次'])
def test_a_repeat_is_played_three_times_whether_it_was_read_or_not(said):
    for b in (bars(6, [3], [5]), bars(6)):
        assert played(b, said)[0] == '1-5, 3-5, 3-6'


def test_the_first_ending_is_played_every_time_but_the_last():
    assert played(bars(7, [2], [5], [5]), 'repeat 2-5 x3')[0] == '1-5, 2-5, 2-4, 6-7'


def test_a_repeat_the_user_names_goes_back_to_the_bar_named_and_not_to_a_sign_read_inside_it():
    assert played(bars(6, starts=[3]), 'repeat 2-5 x2')[0] == '1-5, 2-6'


def test_a_repeat_played_once_is_none():
    assert played(bars(6, [3], [5]), 'repeat 3-5 x1')[0] == '1-6'


def test_the_last_answer_about_a_repeat_or_a_jump_holds():
    assert played(bars(6, [3], [5]), 'repeat 3-5 x4', 'repeat 3-5 x2')[0] == '1-5, 3-6'
    assert played(bars(6), 'after bar 6 go back to bar 1, stop at bar 2', 'after bar 6 go back to bar 3, stop at bar 4')[0] == '1-6, 3-4'
    assert played(bars(6), 'after bar 6 go back to bar 1, stop at bar 2', 'after bar 6 no jump')[0] == '1-6'
    assert played(bars(6), 'after bar 6 go back to bar 1, stop at bar 2', '第 6 小節後不跳')[0] == '1-6'


@pytest.mark.parametrize('said', ['after bar 8 go back to bar 3, stop at bar 5', 'After 8 go back to 3 and stop after 5', '第 8 小節後回到第 3 小節，停在第 5 小節'])
def test_dal_segno_al_fine(said):
    assert played(bars(8), said)[0] == '1-8, 3-5'


def test_da_capo_al_fine_and_from_a_bar_with_the_piece_going_on():
    assert played(bars(8), 'after bar 8 go back to bar 1, stop at bar 4')[0] == '1-8, 1-4'
    assert played(bars(8), 'after bar 5 go back to bar 2')[0] == '1-5, 2-8'


@pytest.mark.parametrize('said', ['after bar 6 go back to bar 1, after bar 3 go to bar 7', '第 6 小節後回到第 1 小節，第 3 小節後跳到第 7 小節'])
def test_da_capo_al_coda(said):
    assert played(bars(9), said)[0] == '1-6, 1-3, 7-9'


def test_after_a_jump_repeats_are_left_out_and_first_endings_with_them_unless_the_user_says_so():
    b = lambda: bars(9, [2], [4], [4])
    assert played(b(), 'after bar 8 go back to bar 1, stop at bar 6')[0] == '1-4, 2-3, 5-8, 1-3, 5-6'
    for s in ('after bar 8 go back to bar 1, stop at bar 6, with repeats', '第 8 小節後回到第 1 小節，停在第 6 小節，照反覆'):
        assert played(b(), s)[0] == '1-4, 2-3, 5-8, 1-4, 2-3, 5-6'
    # back into the middle of a repeat, taken again: from the start of that repeat
    assert played(b(), 'after bar 8 go back to bar 3, stop at bar 6, with repeats')[0] == '1-4, 2-3, 5-8, 3-4, 2-3, 5-6'
    # ... also where another repeat has begun since
    assert played(bars(9, [2, 6], [4, 7]), 'after bar 9 go back to bar 3, stop at bar 5, with repeats')[0] == '1-4, 2-7, 6-9, 3-4, 2-5'


def test_the_jump_waits_for_the_repeat_that_ends_at_its_bar():
    assert played(bars(6, [4], [6]), 'after bar 6 go back to bar 1, stop at bar 2')[0] == '1-6, 4-6, 1-2'


def test_the_end_in_a_repeat_taken_again_is_its_last_time():
    assert played(bars(8, [2], [4]), 'after bar 8 go back to bar 1, stop at bar 4, with repeats')[0] == '1-4, 2-8, 1-4, 2-4'


def test_two_jumps_and_a_repeat_in_the_music_after_the_first():
    # the repeat 7-8 stands behind the bar the first jump leaves: it is new when the piece comes to it
    b = bars(10, [7], [8])
    assert played(b, 'after bar 5 go back to bar 2', 'after bar 10 go back to bar 1, stop at bar 3')[0] == '1-5, 2-8, 7-10, 1-3'


def test_a_repeat_in_the_coda_is_taken():
    assert played(bars(9, [8], [9]), 'after bar 6 go back to bar 1, after bar 3 go to bar 7')[0] == '1-6, 1-3, 7-9, 8-9'


def test_three_times_first_ending_and_dal_segno_in_one_answer():
    b = bars(12, [3], [6], [6])
    assert played(b, 'repeat 3-6 x3; after bar 12 go back to bar 2, stop at bar 8')[0] == '1-6, 3-6, 3-5, 7-12, 2-5, 7-8'


@pytest.mark.parametrize('said, why', [
    ('repeat 3-50 x3', 'no bar 50'), ('repeat 5-3 x3', 'comes before'), ('repeat 3-5 x11', '1 to 10'), ('repeat 3-5 x0', '1 to 10'),
    ('after bar 3 go back to bar 6', 'comes later'), ('after bar 8 go back to bar 5, stop at bar 2', 'before the bar it goes back to'),
    ('after bar 6 go back to bar 3, after bar 2 go to bar 7', 'not between'), ('after bar 6 go back to bar 1, after bar 3 go to bar 2', 'does not come after'),
    ('after bar 6 no jump', 'no jump was given'), ('repeat page 2 system 1 bar 1 to 4 x3', 'page 2 has 0 systems'), ('repeat page 1 system 1 bar 9 to 4 x3', 'has 8 bars')])
def test_an_answer_that_cannot_be_is_told_and_changes_nothing(said, why):
    out = {}
    told, bad, rest = P.take(said, [dict(page=1, system=0, ncol=8)], out)
    assert not told and len(bad) == 1 and why in bad[0] and not rest.strip() and not any((out.get('order') or {}).values())


def test_other_answers_are_left_as_they_are():
    for said in ('bar 29: T, B, piano, piano', 'bar 12 note 3 A add E4', 'L2 p8 s3: T, B', 'page 5 systems 1+2 are one system', 'tempo 72',
                 '第 29 小節：T, B', 'the repeats are fine', '反覆是對的'):
        out = {}
        assert P.take(said, [dict(page=1, system=0, ncol=40)], out) == ([], [], said) and not out


def test_a_place_that_is_no_longer_there_is_told():
    order, gone = P.said_order(dict(times=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b9', 'times': 3}]), [dict(page=1, system=0, ncol=4)])
    assert order == dict(times=[], jumps=[], endings=[], only=[], left_out=[]) and 'p1.s0.b9' in gone[0]


def test_an_end_the_bars_never_come_to_is_told():
    b = bars(8, [2], [4], [4])
    order = dict(times=[], jumps=[dict(after=7, to=0, stop=3, repeats=False)])
    assert 'bar 4 is not reached' in P.not_done(P.bar_order(b, order), order)[0]
    order['jumps'][0]['stop'] = 4
    assert P.not_done(P.bar_order(b, order), order) == []


# ---- the words on the pages

def line(text, x, y, h=20):
    out = []
    for t in text.split():
        out.append((t, 90, x, y, x + 12 * len(t), y + h)); x += 12 * len(t) + 8
    return out


def system(page, k, top, ncol=4):
    return dict(page=page, system=k, ncol=ncol, extents=[(100 + 200 * c, 300 + 200 * c) for c in range(ncol)],
                staves=[dict(top=top, bottom=top + 80, spacing=20), dict(top=top + 200, bottom=top + 280, spacing=20)])


@pytest.mark.parametrize('text, n', [('*Sing the repeated section three times through.', 3), ('(decresc. and fade third time)', 3), ('repeat 2 times', 2), ('3rd time: p', 3)])
def test_how_often_is_read(text, n):
    assert [(d['kind'], d['times']) for d in P.printed({1: line(text, 100, 900)}, [])] == [('times', n)]


@pytest.mark.parametrize('text', ['2nd time only', 'x 4', '3x', 'many times', 'one time', 'sometimes', 'dS al', 'D.S.', 'poco rit. al fine', 'ad.s. al fines', 'C.', 'c al fine', 'A.C. al Fine', 'etc. al fine', 'Capo', 'segno'])
def test_what_does_not_say_how_often_or_where_to_is_not_read(text):
    assert P.printed({1: line(text, 100, 900)}, []) == []


def test_words_on_two_lines_are_not_one_direction():
    assert P.printed({1: line('three', 100, 900) + line('times', 100, 960) + line('D.S. al', 100, 990) + line('Fine', 100, 1100)}, []) == []


@pytest.mark.parametrize('text, to, then', [('D.S. al Fine', 'sign', 'fine'), ('D. S. al Coda', 'sign', 'coda'), ('D.C. al Fine', 'start', 'fine'),
                                            ('Da Capo al Coda', 'start', 'coda'), ('dal segno al fine', 'sign', 'fine'),
                                            ('C. al Fine.', 'start', 'fine'), ('S. al Coda', 'sign', 'coda'), ('Da Capo. Imo.', 'start', None), ('Dal Segno', 'sign', None)])
def test_a_jump_is_read_with_the_bar_it_stands_over(text, to, then):
    d = P.printed({1: line(text, 700, 300)}, [system(1, 0, 400)])
    assert [(x['kind'], x['to'], x['then'], x['system'], x['col']) for x in d if x['kind'] == 'jump'] == [('jump', to, then, 0, 3)]


def test_fine_is_a_direction_over_a_system_and_no_word_of_the_lyrics():
    systems = [system(1, 0, 400), system(1, 1, 1000)]; jump = line('D.S. al Fine', 700, 900)
    fine = lambda extra: [(d['system'], d['col']) for d in P.printed({1: jump + extra}, systems) if d['kind'] == 'fine']
    assert fine(line('Fine', 400, 340)) == [(0, 1)]
    assert fine(line('Fine =56', 400, 340)) == [(0, 1)]                       # a tempo behind it
    assert fine(line('a fine day', 400, 340)) == [] and fine(line('fine', 400, 720)) == []      # words; under the last staff of a system
    assert P.printed({1: line('Fine', 400, 340)}, systems) == []             # no jump in the piece


def asked(words, answers=None, starts=(), ends=()):
    systems = [system(1, 0, 400), system(1, 1, 1000), system(2, 0, 400)]
    for i, s in enumerate(systems):
        s['repeats'] = [(4 * (4 * i + c + 1 in starts), 4 * (4 * i + c + 1 in ends)) for c in range(4)]
    return P.asked(P.printed(words, systems), systems, questions.repeats_read(systems), (answers or {}).get('order'))


def test_the_question_about_how_often_names_the_repeat_and_is_not_asked_again():
    words = {1: line('three times', 100, 1500)}
    q, = asked(words, starts=[6], ends=[9])
    assert '"three times"' in q['note'] and 'bars 6-9 is played twice' in q['note'] and '"repeat 6-9 x3"' in q['note'] and 'counted by this program' in q['note']
    assert (q['system'], q['page']) == (1, 1) and 'otherwise no answer is needed' in q['note'] and questions.asked_as(q, {}, {})['copy'] == ['repeat 6-9 x3']
    q, = asked(words); assert questions.asked_as(q, {}, {})['copy'] == [] and questions.asked_as(q, {}, {})['lines'] == ['repeat A-B x3']
    assert 'No repeat was read there' in q['note'] and '"repeat A-B x3"' in q['note']
    assert asked(words, dict(order=dict(times=[1]))) == [] and len(asked(words, dict(order=dict(jumps=[1])))) == 1


def test_repeat_n_times_has_two_meanings_and_both_are_put_to_the_user():
    q, = asked({1: line('repeat 2 times', 100, 1500)}, starts=[6], ends=[9])
    assert '"repeat 2 times"' in q['note'] and 'answer "repeat 6-9 xN"' in q['note'] and 'If this is meant for it' in q['note'] and '"repeat 2 times" can mean 2 times in all, or 2 times more after the first, which is 3' in q['note']
    assert q['parts']['copy'] == [] and q['parts']['lines'] == ['repeat 6-9 xN']            # how often is not known: no line to copy
    q, = asked({1: line('repeat four times', 100, 1500)})
    assert '"repeat four times" can mean 4 times in all' in q['note'] and 'which is 5' in q['note'] and q['parts']['lines'] == ['repeat A-B xN']
    for words in (line('three times', 100, 1500), line('Sing the repeated section three times', 100, 1500), line('repeat third time', 100, 1500),
                  line('repeat', 100, 1400) + line('2 times', 100, 1500)):
        q, = asked({1: words}, starts=[6], ends=[9])
        assert 'can mean' not in q['note'] and '"repeat 6-9 x' in q['note'] and len(q['parts']['copy']) == 1 and '"repeat ' not in q['note'].split('.')[0]


def test_the_question_about_a_jump_gives_what_was_read_and_leaves_open_what_was_not():
    words = {1: line('Fine', 400, 340), 2: line('D.S. al Fine', 700, 340)}
    q, = asked(words)
    assert '"D.S. al Fine" is printed over bar 12' in q['note'] and '"Fine" was read over bar 2 (page 1)' in q['note']
    assert '"after bar 12 go back to bar N, stop at bar 2", with N the bar of the sign' in q['note'] and (q['system'], q['page']) == (2, 2)
    q, = asked({2: line('D.C. al Coda', 700, 340)})
    assert '"after bar 12 go back to bar 1, after bar X go to bar Y"' in q['note'] and 'N the bar' not in q['note']
    q, = asked({2: line('D.S. al Fine', 700, 340)})
    assert 'stop at bar M"' in q['note'] and 'M the bar where Fine stands' in q['note']
    assert asked(words, dict(order=dict(jumps=[1]))) == []


def test_a_jump_whose_end_was_not_read_asks_for_the_end():
    q, = asked({2: line('Da Capo. Imo.', 700, 340)}); note = q['note']
    assert '"Da Capo" is printed over bar 12' in note and 'Where it ends was not read. ' in note
    assert '"after bar 12 go back to bar 1, stop at bar M", M the bar where it ends then (where Fine stands, or the last bar)' in note
    q, = asked({1: line('Fine', 400, 340), 2: line('Dal Segno', 700, 340)}); note = q['note']
    assert '"Fine" was read over bar 2 (page 1)' in note and 'go back to bar N, stop at bar 2", with N the bar of the sign' in note
    q, = asked({2: line('D.C. al Fine', 700, 340)}); assert 'was not read' not in q['note']


def test_the_bar_of_a_jump_is_left_open_where_the_words_do_not_stand_over_the_last_bar_of_the_line():
    for x, first in ((700, '12'), (400, 'A')):
        q, = asked({2: line('Da Capo. Imo.', x, 340)}); assert f'"after bar {first} go back to bar 1, stop at bar M"' in q['note']
    assert '"Da Capo" is printed over bar 10' in q['note'] and 'with A the last bar before it goes back' in q['note']
    q, = asked({1: line('Fine', 400, 340), 2: line('D.C. al Fine', 400, 340)}); p = questions.asked_as(q, {}, {})
    assert p['copy'] == [] and p['lines'] == ['after bar A go back to bar 1, stop at bar 2']
    q, = asked({1: line('Fine', 400, 340), 2: line('D.C. al Fine', 700, 340)}); assert questions.asked_as(q, {}, {})['copy'] == ['after bar 12 go back to bar 1, stop at bar 2']


# ---- the score file, read by another program (music21) and played out

def write(tmp_path, b, order):
    """the score file of these bars, every bar holding one note of its own -> (the file, {pitch: bar})"""
    keys = [('CDEFGAB'[i % 7], 0, 3 + i // 7) for i in range(len(b))]
    pitch = lambda k: 12 * (k[2] + 1) + dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)[k[0]]
    f = str(tmp_path / 'x.musicxml')
    notation.write(f, 'x', ['S'], b, {'S': [[dict(onset=F(0), dur=F(4), notes=[(pitch(k), False)], spell={pitch(k): k}, fermata=False)] for k in keys]},
                   dict(systems=[]), dict(systems=[]), jumps=order['jumps'])
    return f, {pitch(k): i for i, k in enumerate(keys)}


def by_music21(tmp_path, b, order):
    from music21 import converter
    f, bar = write(tmp_path, b, order)
    return P.spans([bar[n.pitch.midi] for n in converter.parse(f).parts[0].expandRepeats().recurse().notes])


def by_the_signs(tmp_path, b, order):
    """the file played out by what it says alone (repeat, its times, ending, sound), one bar after the other. music21 takes a first
    ending every time in a piece that also has a jump"""
    import xml.etree.ElementTree as ET
    ms = ET.parse(write(tmp_path, b, order)[0]).findall('.//measure'); sound = [{k: v for s in m.iter('sound') for k, v in s.attrib.items()} for m in ms]
    where = lambda k, v: next(i for i, s in enumerate(sound) if s.get(k) == v)
    under, now = [], None
    for m in ms:                                # the times each bar is played under a bracket
        for e in m.iter('ending'):
            now = e.get('number') if e.get('type') == 'start' else now
        under.append(now)
        now = None if any(e.get('type') != 'start' for e in m.iter('ending')) else now
    out, i, start, time, jumped, free, words = [], 0, 0, 1, None, True, lambda m: ' '.join(w.text for w in m.iter('words'))
    while i < len(ms):
        rep = {r.get('direction'): int(r.get('times', 2)) for r in ms[i].iter('repeat')}
        if 'forward' in rep and start != i:
            start, time = i, 1
        last = max([int(n) for u in under[i:i + 6] if u for n in u.split(', ')] or [0])
        if under[i] and str(time if free else last) not in under[i].split(', '):
            i += 1; continue
        out.append(i)
        if free and time < rep.get('backward', 1):
            time += 1; i = start; continue
        if jumped and 'fine' in sound[i]:
            break
        if jumped and 'tocoda' in sound[i]:
            i = where('coda', sound[i]['tocoda']); free = True; continue
        if not jumped and ('dacapo' in sound[i] or 'dalsegno' in sound[i]):
            jumped, free = True, 'with repeats' in words(ms[i]); i = 0 if 'dacapo' in sound[i] else where('segno', sound[i]['dalsegno']); start, time = -1, 1
            continue
        i += 1
    return P.spans(out)


ALONE = [(lambda: bars(6, [3], [5]), 'repeat 3-5 x3'), (lambda: bars(7, [2], [5], [5]), 'repeat 2-5 x3'),
         (lambda: bars(8), 'after bar 8 go back to bar 3, stop at bar 5'), (lambda: bars(8), 'after bar 8 go back to bar 1, stop at bar 4'),
         (lambda: bars(9), 'after bar 6 go back to bar 1, after bar 3 go to bar 7'), (lambda: bars(9), 'after bar 6 go back to bar 2, after bar 3 go to bar 7'),
         (lambda: bars(7, [2], [5], [5]), None), (lambda: bars(7, [2], [5], [4, 5]), None)]
TOGETHER = [(lambda: bars(9, [2], [4], [4]), 'after bar 8 go back to bar 1, stop at bar 6'), (lambda: bars(9, [2], [4], [4]), 'after bar 8 go back to bar 2, stop at bar 6, with repeats'),
            (lambda: bars(12, [3], [6], [6]), 'repeat 3-6 x3; after bar 12 go back to bar 2, stop at bar 8')]


@pytest.mark.parametrize('b, said', ALONE)
def test_music21_plays_the_score_file_as_the_practice_files_are_played(tmp_path, b, said):
    b = b(); order, said_ = played(b, *([said] if said else []))
    assert by_music21(tmp_path, b, said_) == order


@pytest.mark.parametrize('b, said', ALONE + TOGETHER)
def test_the_signs_of_the_score_file_say_the_same_order(tmp_path, b, said):
    b = b(); order, said_ = played(b, *([said] if said else []))
    assert by_the_signs(tmp_path, b, said_) == order


def test_no_bar_is_left_out_of_two_first_endings_side_by_side():
    assert P.spans(P.bar_order(bars(6, [], [3, 4], [3, 4]))) == '1-3, 1-2, 4, 1-2, 5-6'
