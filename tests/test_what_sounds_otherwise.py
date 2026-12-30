"""What sounds otherwise after an answer about the systems of a page (heard.py, kept.py): the notes of the files before the answer against those after it"""
import json, os, sys
from fractions import Fraction as F
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, export, fuse, heard, kept, questions  # noqa: E402
from test_forms_take_effect import drawn  # noqa: E402,F401
from test_layout_rules import staff  # noqa: E402

UNKNOWN = 'Which bars sound otherwise after your answer about the systems of page 2 is not known: '


def piece(*systems, played=None, who=None, held=None):
    """systems: (page, number on it, {height of a staff: octave}, {file: a word of marks, one letter a bar}); every file has the bars it is not told for silent.
    who: {system: what is on its staves}, the files it has where not told; held: {file: {bar: its mark by what sounds inside the bar}}"""
    slots = [f'p{p}.s{k}.b{c}' for p, k, _, marks in systems for c in range(max(map(len, marks.values())))]; names = dict.fromkeys(n for *_, m in systems for n in m)
    files = {n: ' '.join(x for *_, m in systems for x in m.get(n, '.' * max(map(len, m.values())))) for n in names}
    return dict(slots=slots, staves={f'p{p}.s{k}': [[t, o] for t, o in sts.items()] for p, k, sts, _ in systems}, heard=dict(bars=len(slots), played=played or len(slots), files=files, held=held or {}),
                systems={f'page {p} system {k + 1}': [0, (who or {}).get((p, k), [['voice', *marks]])] for p, k, _, marks in systems})


def moves(name, n, where, by, beside=None):
    return (f'{name}: {n} bar{"s have" if n > 1 else " has"} the same notes, '.replace(' ha', f' of {where} ha', 1) + f'{by} than before (counted from the first bar of the systems that were put together or cut); '
            + (f'in the same bars there now: {beside}' if beside else 'no other staff is in the same bars there now'))


A, B, C, D = {100: 0}, {200: 0}, {300: 0}, {400: 0}


def test_after_a_join_the_systems_under_it_are_found_where_they_are_counted_now():
    was = piece((1, 0, A, dict(S='abcd')), (1, 1, B, dict(T='efgh')), (1, 2, C, dict(S='ijkl')), (1, 3, D, dict(S='mnop')), (2, 0, A, dict(S='qrst')))
    now = piece((1, 0, {**A, **B}, dict(S='abcd', T='efgh')), (1, 1, C, dict(S='ijkl')), (1, 2, D, dict(S='mnop')), (2, 0, A, dict(S='qrst')))
    assert heard.compare(was, now) == ['the piece has 16 bars now, 20 before', moves('T', 4, 'page 1 system 1', '4 bars earlier')]          # not S there, and nothing under it


def test_what_the_second_system_had_in_the_same_voice_is_told_as_gone():
    was = piece((1, 0, A, dict(S='abcd')), (1, 1, B, dict(S='efgh')), (1, 2, C, dict(S='ijkl'))); now = piece((1, 0, {**A, **B}, dict(S='abcx')), (1, 1, C, dict(S='ijky')))
    assert heard.compare(was, now) == ['the piece has 8 bars now, 12 before', 'S: 1 bar sounds otherwise: 1 of page 1 system 1',
                                       'S: what it had in 5 bars is not there any more: 1 of page 1 system 1, 4 of page 1 system 2, as the systems were counted before', 'S: 1 bar sounds otherwise elsewhere: 1 of page 1 system 2']


def test_a_cut_goes_by_the_same_rule():
    was = piece((1, 0, {**A, **B}, dict(S='abcd', T='efgh')), (1, 1, C, dict(S='ijkl'))); now = piece((1, 0, A, dict(S='abcd')), (1, 1, B, dict(T='efgh')), (1, 2, C, dict(S='ijkl')))
    assert heard.compare(was, now) == ['the piece has 12 bars now, 8 before', 'S: 4 bars sound otherwise: 4 of page 1 system 2', 'T: 4 bars sound otherwise: 4 of page 1 system 1', moves('T', 4, 'page 1 system 2', '4 bars later')]       # they rest there
    now = piece((1, 0, A, dict(S='abcd')), (1, 1, B, dict(T='efgx')), (1, 2, C, dict(S='ijkl'))); assert 'T: what it had in 1 bar is not there any more: 1 of page 1 system 1, as the systems were counted before' in heard.compare(was, now)


def test_notes_that_come_at_another_time_after_a_join_are_told_with_the_staves_beside_them():
    """T has the notes it had, and now sounds with S and the piano of the system above it"""
    top, low = [['voice', 'S'], ['keyboard']], [['voice', 'T'], ['voice', 'B1', 'B2']]; who = {(1, 0): top, (1, 1): low, (1, 2): [['voice', 'S']]}
    was = piece((1, 0, A, dict(S='abcd', piano='.m.n')), (1, 1, B, dict(T='ef.h', B1='...k')), (1, 2, C, dict(S='ijkl')), who=who)
    now = piece((1, 0, {**A, **B}, dict(S='abcd', piano='.m.n', T='ef.h', B1='...k')), (1, 1, C, dict(S='ijkl')), who={(1, 0): top + low, (1, 1): who[1, 2]})
    assert heard.compare(was, now)[1:] == [moves('T', 3, 'page 1 system 1', '4 bars earlier', 'staff 1 (S), staff 2 (piano), staff 4 (B1+B2)'), moves('B1', 1, 'page 1 system 1', '4 bars earlier', 'staff 1 (S), staff 2 (piano), staff 3 (T)')]
    assert heard.compare(now, was)[1:] == ['S: 4 bars sound otherwise: 4 of page 1 system 2', 'piano: 2 bars sound otherwise: 2 of page 1 system 2', 'T: 3 bars sound otherwise: 3 of page 1 system 1', moves('T', 3, 'page 1 system 2', '4 bars later', 'staff 2 (B1+B2)'),
                                           'B1: 1 bar sounds otherwise: 1 of page 1 system 1', moves('B1', 1, 'page 1 system 2', '4 bars later', 'staff 1 (T)')]


def test_what_neither_changes_nor_moves_is_not_told():
    """a system put together with one in which nothing sounds: S is where it was. What another answer moved up does not count, nor a bar that is at its old time in one of its systems"""
    was = piece((1, 0, A, dict(S='abcd')), (1, 1, B, dict(S='....')), (1, 2, C, dict(S='ijkl'))); now = piece((1, 0, {**A, **B}, dict(S='abcd')), (1, 1, C, dict(S='ijkl'))); assert heard.compare(was, now) == ['the piece has 8 bars now, 12 before']
    was = piece((1, 0, A, dict(S='abcd')), (1, 1, B, dict(T='....')), (2, 0, A, dict(S='efgh')), (2, 1, B, dict(T='ijkl')))
    now = piece((1, 0, {**A, **B}, dict(S='abcd', T='....')), (2, 0, {**A, **B}, dict(S='efgh', T='ijkl'))); assert heard.compare(was, now)[1:] == [moves('T', 4, 'page 2 system 1', '4 bars earlier')]
    was = piece((1, 0, A, dict(S='ab')), (1, 1, B, dict(S='ac'))); now = piece((1, 0, {**A, **B}, dict(S='ac'))); assert heard.compare(was, now)[1:] == [
        'S: what it had in 1 bar is not there any more: 1 of page 1 system 1, as the systems were counted before', moves('S', 1, 'page 1 system 1', '2 bars earlier')]


def test_the_staves_beside_a_file():
    who = [['voice', 'S', ['3', '0', 'keyboard']], ['keyboard'], ['instrument', ['2', '0', 'voice', 'T']]]
    assert [heard.beside(who, x) for x in ('S', 'T', 'piano', 'instrument')] == ['staff 2 (piano), staff 3 (instrument)', 'staff 1 (S), staff 2 (piano)', 'staff 3 (instrument)', 'staff 1 (S), staff 2 (piano)'] and heard.beside([['voice', 'S']], 'S') == ''
    assert heard.beside([['voice', 'S'], ['voice']], 'S') == 'staff 2 (voice)'          # one that has no name yet


def test_a_bar_that_moves_by_another_count_than_the_rest_is_a_line_of_its_own_and_a_system_without_bars_is_no_error():
    was = piece((1, 0, A, dict(S='abc')), (1, 1, B, dict(T='de')), (1, 2, C, dict(T='xf'))); now = piece((1, 0, {**A, **B, **C}, dict(S='abc', T='df.')))
    assert heard.compare(was, now)[1:] == ['T: what it had in 2 bars is not there any more: 1 of page 1 system 2, 1 of page 1 system 3, as the systems were counted before',
                                           moves('T', 1, 'page 1 system 1', '3 bars earlier'), moves('T', 1, 'page 1 system 1', '5 bars earlier')]
    was = piece((1, 0, A, dict(S='')), (1, 1, B, dict(S='', T='de'))); now = piece((1, 0, {**A, **B}, dict(S='', T='de'))); assert heard.compare(was, now) == []
    was = piece((1, 0, A, dict(S='')), (1, 1, B, dict(S=''))); now = piece((1, 0, {**A, **B}, dict(S=''))); assert heard.compare(was, now) == []


def test_bars_that_have_none_to_be_held_against():
    was = piece((1, 0, A, dict(S='abcd')), (1, 1, B, dict(T='efg'))); now = piece((1, 0, {**A, **B}, dict(S='abc', T='efg')))
    assert heard.compare(was, now) == ['the piece has 3 bars now, 7 before', 'S: what it had in 1 bar is not there any more: 1 of page 1 system 1, as the systems were counted before', moves('T', 3, 'page 1 system 1', '4 bars earlier')]
    was, now = piece((1, 0, A, dict(S='abcd'))), piece((1, 0, A, dict(S='abc'))); assert heard.compare(was, now)[1:] == ['S: what it had in 1 bar is not there any more: 1 of page 1 system 1, as the systems were counted before']
    assert heard.compare(now, was)[1:] == ['S: 1 bar sounds otherwise elsewhere: 1 of page 1 system 1']
    was, now = piece((1, 0, A, dict(S='ab'))), piece((1, 0, A, dict(T='ab')))                    # a file that was not there, and one that is not there now
    assert heard.compare(was, now) == [
        'T: 2 bars sound otherwise in 1 other system (page 1): it is taken from staff 1 (T) there now, and was from no staff before', 'S: 2 bars sound otherwise in 1 other system (page 1): it is taken from no staff there now, and was from staff 1 (S) before']


def test_a_voice_taken_from_another_staff_in_other_systems_is_one_line():
    both, one, up = [['voice', 'T', 'B']], [['voice', 'B']], [['voice', 'S'], ['voice', 'S', ['3', '0', 'voice', 'B']]]; other = lambda x: [(p, k, {100 * k + 700: 0}, dict(B=x)) for p, k in ((1, 2), (2, 0), (3, 0), (5, 0))]
    top = (1, 0, A, dict(B='ab')), (1, 1, B, dict(B='cd')); was = piece(*top, *other('efg'), who={(p, k): both for p, k in ((1, 2), (2, 0), (3, 0), (5, 0))})
    now = piece((1, 0, {**A, **B}, dict(B='xb')), *[(p, k - (p == 1), sts, m) for p, k, sts, m in other('efy')], who={(1, 1): one, (2, 0): one, (3, 0): one, (5, 0): up})
    assert heard.compare(was, now)[1:] == ['B: 1 bar sounds otherwise: 1 of page 1 system 1', 'B: what it had in 3 bars is not there any more: 1 of page 1 system 1, 2 of page 1 system 2, as the systems were counted before',
                                           'B: 3 bars sound otherwise in 3 other systems (pages 1-3): it is taken from staff 1 (B) there now, and was from staff 1 (T+B) before',
                                           'B: 1 bar sounds otherwise in 1 other system (page 5): it is taken from staff 2 (S, from some bar on B) there now, and was from staff 1 (T+B) before']
    assert heard.sung_on([['piano'], ['voice', 'S', [1, '0', 'piano']]], 'piano') == 'staff 1 (piano) and staff 2 (S, from some bar on piano)'


def test_a_note_that_goes_on_into_a_system_put_together_is_named_as_the_reason():
    """over the end of the bar alone, bar by bar up to that system; not where something else is other too, nor where no such system follows"""
    three = lambda w, x, y, z, last, **k: piece((1, 0, A, dict(S=w + x)), *([(1, 1, B, dict(S='mn')), (1, 2, C, dict(S='op'))] if y == '' else [(1, 1, {**B, **C}, dict(S='mn'))]), (2, 0, A, dict(S=z)), (3, 0, A, dict(S=last)), held=k)
    was = three('ab', 'c', '', 'qrs', 'tu', S={'1': 'i', '2': 'j', '7': 'k', '8': 'l'}); now = three('aB', 'C', 'x', 'QrS', 'tu', S={'1': 'i', '2': 'j', '5': 'k', '7': 'v'})
    assert [x for x in heard.compare(was, now) if 'length' in x or 'elsewhere' in x] == ['S: 3 bars sound otherwise: 2 of page 1 system 1, 1 of page 2 system 1: a note that goes on from there into page 1 system 2, or from that one, has another length now',
                                                                                         'S: 1 bar sounds otherwise elsewhere: 1 of page 2 system 1']
    now = three('aB', 'c', 'x', 'qrS', 'tu', S={'1': 'i', '2': 'j', '7': 'l'}); assert [x for x in heard.compare(was, now) if 'length' in x or 'elsewhere' in x] == ['S: 2 bars sound otherwise elsewhere: 1 of page 1 system 1, 1 of page 2 system 1']


def test_the_mark_of_what_sounds_inside_the_bar():
    bars = [dict(L=F(4))] * 3; of = lambda *notes: heard.of_files({'S': notes}, bars, (0, 1, 2), export.tick, export.ticks); (_, a), (_, b) = of((F(2), F(4), 60)), of((F(2), F(7), 60))
    assert set(a['S']) == {'0', '1'} and set(b['S']) == {'0', '1', '2'} and a['S']['0'] == b['S']['0'] and a['S']['1'] != b['S']['1'] and of((F(1), F(5), 60))[1]['S']['1'] == a['S']['1'] and of((F(0), F(4), 60))[1] == {} and of((F(2), F(2), 60))[0]['S'].split()[0] == a['S']['0']


def test_the_pages_in_words():
    assert [heard.pages_of(x) for x in (['p4.s0', 'p4.s1'], ['p1.s0', 'p2.s0', 'p4.s2', 'p12.s0', 'p13.s0'])] == ['page 4', 'pages 1-2, 4, 12-13']


def test_a_staff_that_is_taken_at_another_octave_is_named():
    was = piece((1, 0, {100: 0}, dict(S='ab')), (1, 1, {200: 0, 300: -1, 400: -1}, dict(S='cd')))
    now = piece((1, 0, {100: 0, 200: -1, 300: 0, 400: -1}, dict(S='ab', T='cd')))
    assert heard.compare(was, now)[-2:] == ['page 1 system 1 staff 2 sounds an octave lower now, and did not before', 'page 1 system 1 staff 3 no longer sounds an octave lower']


def test_nothing_else_than_before():
    was = piece((1, 0, A, dict(S='ab')), (1, 1, B, dict(S='cd'))); assert heard.compare(was, was) == []
    assert heard.told([dict(of=['joins p1.st0-1'], pages=[1], known=True, said=[])]) == ['Nothing sounds otherwise after your answer about the systems of page 1: the piece has as many bars as before, and every file has the same notes in them.']


def test_what_is_played_more_often_is_told_where_the_bars_are_as_many():
    was, now = piece((1, 0, A, dict(S='ab'))), piece((1, 0, A, dict(S='ab')), played=4); assert heard.compare(was, now) == ['the piece has 2 bars now, 2 before; played, with what is repeated and left out: 4 now, 2 before']
    was, now = piece((1, 0, A, dict(S='....')), played=4), piece((1, 0, A, dict(S='..')), played=4); assert heard.compare(was, now) == ['the piece has 2 bars now, 4 before; played, with what is repeated and left out: 4 now, 4 before']


def test_a_system_at_the_same_height_on_another_page_is_another():
    was, now = (piece((1, 0, A, dict(S='abcd')), (2, 0, A, dict(S=x))) for x in ('efgh', 'abcd')); assert heard.compare(was, now) == ['S: 4 bars sound otherwise elsewhere: 4 of page 2 system 1']


def test_the_marks_of_a_bar():
    """by the place in the bar, the length and the pitch; of a note that goes on from the bar before too; in a bar that is played twice, of both times"""
    bars = [dict(L=F(4))] * 3; of = lambda notes, order=(0, 1, 2): heard.of_files({'S': notes}, bars, order, export.tick, export.ticks)[0]['S'].split()
    a = of([(F(0), F(4), 60), (F(4), F(4), 60)]); assert a[0] == a[1] and a[2] == '.' and len(a) == 3
    for other in [(F(4), F(4), 62)], [(F(4), F(3), 60)], [(F(5), F(3), 60)], [(F(5), F(4), 60)], [(F(4), F(4), 60), (F(4), F(4), 64)]:
        assert of([(F(0), F(4), 60), *other])[1] != a[1]
    held = of([(F(0), F(8), 60)]); assert '.' not in held[:2] and held[1] != a[1] and held[0] != a[0]
    twice = of([(F(0), F(4), 60), (F(4), F(4), 60)], (0, 0, 1)); assert twice == [a[0], '.', '.'] and of([(F(0), F(4), 60), (F(4), F(4), 62)], (0, 0, 1))[0] != a[0] != of([(F(0), F(4), 62), (F(4), F(4), 60)], (0, 0, 1))[0]


# ---- the run
def fresh(d):
    for f in ('answers.json', 'work/kept.json'):
        (d.root / f).unlink(missing_ok=True)
    d.read(); assert not at(d)[1]; return d


def at(d, go=False):
    """the point of the run where the reading is shown -> (what is kept of it, the lines that are said)"""
    said = kept.check(str(d.root), '1-2', questions.load_answers(d.job), go)[1]; return heard.kept(str(d.root)), [x for x in said if 'sound' in x or x.startswith('- the piece has')]


def say(d, line):
    d.step(answer.main, line); d.read()


def test_it_is_told_for_as_long_as_the_answer_is_there(drawn, capsys):
    fresh(drawn); say(drawn, 'page 2 systems 1+2 are one system'); entries, first = at(drawn); assert len(entries) == 1 and entries[0]['known'] and entries[0]['of'] == ['joins p2.st0-3']
    assert first[0] == 'After your answer about the systems of page 2 this sounds otherwise (with all else you answered at that time):' and first[1] == '- the piece has 12 bars now, 16 before' and len(first) > 2, first
    assert at(drawn) == (entries, first) and at(drawn, go=True) == (entries, first) and at(drawn, go=True) == (entries, first)          # what was kept last has the answer in it by now
    say(drawn, 'bar 1 note 1 S set C5'); assert at(drawn) == (entries, first)                                                           # another answer: what this one changed stays as it was
    say(drawn, 'page 1 systems 1+2 are one system'); both, said = at(drawn); assert both[0] == entries[0] and both[1]['of'] == ['joins p1.st0-3'] and '- the piece has 8 bars now, 12 before' in said and set(first) < set(said)


def test_it_is_gone_with_the_answer(drawn):
    fresh(drawn); say(drawn, 'page 2 system 2 is two systems, the first has 1 staff'); entries, first = at(drawn); assert entries[0]['of'] == ['cuts p2.st3'] and '- the piece has 21 bars now, 16 before' in first
    say(drawn, 'page 2 systems 2+3 are one system'); entries, said = at(drawn); assert '- the piece has 16 bars now, 21 before' in said and [e['of'] for e in entries] == [[]]
    assert at(drawn) == (entries, said) and at(drawn, go=True) == (entries, said) and at(drawn, go=True) == ([], [])                    # until the files are made: there is no answer left to tell it of


def test_what_was_told_of_two_answers_is_not_kept_for_one_of_them():
    now = dict(slots=[], staves={}, heard=dict(bars=0, played=0, files={})); was = dict(passed=True, joins=['p1.st0-3', 'p2.st0-3'], sounds=[dict(of=['joins p1.st0-3', 'joins p2.st0-3'], pages=[1, 2], known=True, said=['x'])], slots=[], reading=now)
    assert [(e['of'], e['pages'], e['known']) for e in heard.after(dict(joins=['p1.st0-3']), was, now)] == [([], [2], True), (['joins p1.st0-3'], [1], False)]
    assert heard.after(dict(joins=['p1.st0-3', 'p2.st0-3']), was, now) == was['sounds'] and heard.after(dict(joins=['p1.st0-3'], cuts=['p3.st2']), dict(was, joins=['p1.st0-3'], sounds=[]), now, {'cuts p3.st2': '', 'joins p1.st0-3': ''}) == []


def test_where_there_is_nothing_to_compare_with_it_is_not_known(drawn):
    fresh(drawn); path = drawn.root / 'work' / 'kept.json'; before = json.loads(path.read_text()); say(drawn, 'page 2 systems 1+2 are one system')
    for change, why in ((lambda k: [k['reading'].pop(x) for x in ('heard', 'staves')], 'the reading before this one was kept by an earlier version of the program'), (lambda k: k['reading'].update(heard=None), 'the notes could not be worked out from the reading before this one')):
        k = json.loads(json.dumps(before)); change(k); path.write_text(json.dumps(k)); entries, said = at(drawn); assert said == [UNKNOWN + why + '.'] and not entries[0]['known']
        assert at(drawn, go=True)[1] == said
    path.unlink(); assert at(drawn)[1] == [UNKNOWN + 'no reading from before it is kept.'] == at(drawn, go=True)[1]
    k = json.loads(path.read_text()); del k['sounds']; path.write_text(json.dumps(k)); assert at(drawn)[1] == [UNKNOWN + 'what was there before it is not kept.']          # kept by the version before this one, the answer in it


def test_where_the_notes_cannot_be_worked_out_now(drawn, monkeypatch):
    fresh(drawn); say(drawn, 'page 2 systems 1+2 are one system'); monkeypatch.setattr(kept.export, 'files_to_come', lambda *a, **k: None); assert at(drawn)[1] == [UNKNOWN + 'the notes could not be worked out from the reading as it is now.']


def test_no_word_of_it_without_such_an_answer(drawn):
    fresh(drawn); say(drawn, 'bar 1 note 1 S set C5'); assert at(drawn) == ([], []) and 'sounds' not in json.loads((drawn.root / 'work' / 'kept.json').read_text())
