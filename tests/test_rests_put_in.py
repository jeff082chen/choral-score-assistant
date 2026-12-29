"""Bars of rest the user puts in where one sign stands for several bars (playing_order.take_rests, export.put_rests_in):
what is written, where the bars go, and that every count of bars goes by them."""
import copy, json, os, re, sys
from fractions import Fraction as F
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import answer, corrections, export, playing_order as P, questions, review  # noqa: E402


def note(p, L=4):
    return dict(onset='0', dur=str(L), rest=False, pitches=[(p, 0, 4)], ties=[False], fermata=False)


def system(page, k, names, lengths=None, metres=None, starts=(), ends=(), endings=None):
    """a system of one staff, a whole-bar note in each bar: names 'CDE' = three bars"""
    n = len(names); Ls = lengths or [4] * n
    bars = [dict(L=str(L), events=[note(p, L)] if p != '-' else [], a=None, h=None, status='agree') for p, L in zip(names, Ls)]
    return dict(page=page, system=k, ncol=n, lengths=[str(L) for L in Ls], metre_a=metres or [None] * n, metre_h=[None] * n, extents=[(100 * c, 100 * c + 100) for c in range(n)],
                repeats=[(4 * (c in starts), 4 * (c in ends)) for c in range(n)], endings=endings or [[] for _ in range(n)],
                staves=[dict(bars=bars, clef=['G', 2, 0], key=0, top=100, bottom=180, spacing=20)])


def piece(*systems, tempo=()):
    fused = dict(systems=list(systems))
    row = lambda: dict(role='voice', voices=['S'], changes=[], swaps=[], edits=[])
    return fused, dict(voices=['S'], systems=[dict(page=s['page'], system=s['system'], staves=[row()],
                                                   evidence=dict(tempo=[dict(kind=k, bpm=b, col=c) for i, c, k, b in tempo if i == si])) for si, s in enumerate(systems)])


def built(fused, voices, *said):
    """-> (what is sung bar by bar in the order played, the bars, the tempo marks, the answers)"""
    out = {}
    for s in said:
        P.with_rests(fused, out)
        t1, b1, rest = P.take_rests(s, fused['systems'], out); t2, b2, rest = P.take(rest, fused['systems'], out)
        assert not b1 + b2 and not rest.strip(' .,;，。；'), (b1, b2, rest)
        P.rests_done(fused, out)
    P.with_rests(fused, out)
    order, gone = P.said_order(out.get('order'), fused['systems']); assert not gone
    bars, per, marks, _ = export.build(fused, voices, None, order)
    name = lambda i: 'CDEFGAB'[[0, 2, 4, 5, 7, 9, 11].index(per['S'][i][0]['notes'][0][0] % 12)] if per['S'][i] else '-'
    return ''.join(name(i) for i in P.bar_order(bars, order)), bars, marks, out


TWO = lambda: piece(system(1, 0, 'CDE'), system(2, 0, 'FGAB'))


@pytest.mark.parametrize('said, sung', [
    ('before bar 5 rest 3 bars', 'CDEF---GAB'), ('before bar 5, 3 bars of rest', 'CDEF---GAB'), ('Before page 2 system 1 bar 2 rest for 3 bars', 'CDEF---GAB'),
    ('第 5 小節前休 3 小節', 'CDEF---GAB'), ('第 2 頁第 1 系統第 2 小節前休 3 小節', 'CDEF---GAB'), ('before bar 1 rest 2 bars', '--CDEFGAB'),
    ('after bar 7 rest 2 bars', 'CDEFGAB--'), ('第 7 小節後休 2 小節', 'CDEFGAB--'), ('bar 4 is 3 bars of rest', 'CDE---GAB'), ('第 4 小節是 3 小節休止', 'CDE---GAB'),
    ('bar 4 is 1 bar of rest', 'CDE-GAB'), ('before bar 4 rest 1 bar; after bar 7 rest 1 bar', 'CDE-FGAB-')])
def test_the_bars_of_rest_go_where_the_user_says(said, sung):
    assert built(*TWO(), said)[0] == sung


def test_an_answer_holds_until_another_about_the_same_place():
    assert built(*TWO(), 'before bar 5 rest 3 bars', 'before bar 8 rest 1 bar')[0] == 'CDEF-GAB'       # bar 5 is counted as 8 now
    assert built(*TWO(), 'before bar 5 rest 3 bars', 'before bar 8 rest 0 bars')[0] == 'CDEFGAB'
    assert built(*TWO(), 'bar 4 is 3 bars of rest', 'bar 4 is 0 bars of rest')[0] == 'CDEFGAB'


@pytest.mark.parametrize('said, why', [('before bar 9 rest 3 bars', 'no bar 9'), ('before bar 5 rest 201 bars', '0 to 200'), ('before page 2 system 1 bar 5 rest 2 bars', 'has 4 bars')])
def test_rests_that_cannot_be_put_in_are_told(said, why):
    out = {}; told, bad, rest = P.take_rests(said, TWO()[0]['systems'], out)
    assert not told and why in bad[0] and not rest.strip() and not out.get('rests')


def test_a_bar_of_rest_put_in_is_no_place_for_more():
    f, _ = TWO(); out = dict(rests={'p2.s0.b1': dict(before=3)}); P.with_rests(f, out)
    told, bad, _ = P.take_rests('before bar 6 rest 2 bars', f['systems'], out)
    assert not told and 'itself a bar of rest' in bad[0] and out['rests'] == {'p2.s0.b1': dict(before=3)}


def test_other_answers_about_rests_are_left_alone():
    for said in ('the rests are fine', 'bar 5: S', 'bar 5 note 2 S add E4', '第 5 小節的休止符不對'):
        out = {}; assert P.take_rests(said, TWO()[0]['systems'], out) == ([], [], said) and not out


def test_the_rest_is_as_long_as_the_time_signature_before_it_says():
    p = piece(system(1, 0, 'CDEF', [3, 3, 2, 2], [(3, 4), (3, 4), (2, 4), (2, 4)]))
    _, bars, _, _ = built(*p, 'before bar 3 rest 2 bars')
    assert [(b['L'], b['metre']) for b in bars] == [(3, (3, 4))] * 4 + [(2, (2, 4))] * 2
    # the sign read as a bar of a length of its own
    p = piece(system(1, 0, 'CDEF', [3, 3, F(1, 2), 3], [(3, 4), (3, 4), None, (3, 4)]))
    assert [b['L'] for b in built(*p, 'bar 3 is 2 bars of rest')[1]] == [3] * 5
    # at the beginning: the bar behind it
    p = piece(system(1, 0, 'CD', [3, 3], [(3, 4), (3, 4)]))
    assert [b['L'] for b in built(*p, 'before bar 1 rest 2 bars')[1]] == [3] * 4


def test_repeats_and_first_endings_around_a_rest():
    p = lambda: piece(system(1, 0, 'CDEF', starts=[1], ends=[2]))
    assert built(*p())[0] == 'CDEDEF'
    assert built(*p(), 'before bar 3 rest 2 bars')[0] == 'CD--ED--EF'
    assert built(*p(), 'bar 3 is 2 bars of rest')[0] == 'CD--D--F'         # the repeat ends behind the whole rest
    # a first ending of four bars with a rest put in: still found, and left out the second time
    p = piece(system(1, 0, 'CDEFGA', ends=[4], endings=[[], ['1'], [], [], [], []]))
    assert built(*copy.deepcopy(p))[0] == 'CDEFGCA' and built(*p, 'before bar 4 rest 2 bars')[0] == 'CDE--FGCA'


def test_rests_a_repeat_three_times_and_a_jump_in_one_answer_all_by_the_old_numbers():
    # C D E F G A B: 2 bars of rest before bar 3 (E), bars 4-5 (F G) three times, after bar 7 (B) back to 2 (D), the end at 5 (G)
    said = 'before bar 3 rest 2 bars. repeat 4-5 x3. after bar 7 go back to bar 2, stop at bar 5'
    sung, bars, _, out = built(*TWO(), said)
    assert sung == 'CD--EFGFGFGABD--EFG' and len(bars) == 9
    zh = '第 3 小節前休 2 小節，第 4-5 小節奏 3 次，第 7 小節後回到第 2 小節，停在第 5 小節'
    pages = 'before page 1 system 1 bar 3 rest 2 bars; repeat page 2 system 1 bar 1 to page 2 system 1 bar 2 x3; after page 2 system 1 bar 4 go back to page 1 system 1 bar 2, stop at page 2 system 1 bar 2'
    for other in (zh, pages):
        assert built(*TWO(), other)[0] == sung and built(*TWO(), other)[3] == out
    # the same said afterwards goes by the new numbers
    assert built(*TWO(), 'before bar 3 rest 2 bars', 'repeat 6-7 x3; after bar 9 go back to bar 2, stop at bar 7')[0] == sung


def test_a_range_that_ends_at_the_sign_of_a_rest_ends_with_its_last_bar():
    assert built(*TWO(), 'bar 4 is 3 bars of rest; repeat 3-4 x2')[0] == 'CDE---E---GAB'
    assert built(*TWO(), 'bar 4 is 3 bars of rest; after bar 7 go back to bar 3, stop at bar 4')[0] == 'CDE---GABE---'
    assert built(*TWO(), 'bar 4 is 3 bars of rest', 'after bar 9 go back to bar 1, stop at bar 5')[0] == 'CDE---GABCDE--'


def test_two_rests_side_by_side_the_second_repeated():
    said = 'bar 4 is 2 bars of rest; after bar 4 rest 3 bars'
    sung, bars, _, _ = built(*TWO(), said, 'repeat 6-8 x2')
    assert sung == 'CDE--------GAB' and len(bars) == 11
    p = lambda: piece(system(1, 0, 'CDEF', starts=[1], ends=[2]))           # the repeat read at the sign ends with it, not with the rest behind
    assert built(*p(), 'bar 3 is 2 bars of rest; after bar 3 rest 1 bar')[0] == 'CD--D---F'
    f, _ = p(); P.with_rests(f, dict(rests={'p1.s0.b2': {'is': 2, 'after': 1}})); assert questions.repeats_read(f['systems']) == [(1, 3)]


def test_tempo_marks_move_with_their_bars_and_a_tempo_behind_a_rest_begins_with_it():
    p = lambda: piece(system(1, 0, 'CDE'), system(2, 0, 'FGAB'), tempo=[(0, 0, 'mark', 60), (1, 1, 'mark', 90), (1, 2, 'slower', None)])
    marks = built(*p(), 'before bar 5 rest 3 bars; before bar 6 rest 1 bar')[2]
    assert {k: [e['kind'] for e in v] for k, v in marks.items()} == {0: ['mark'], 4: ['mark'], 9: ['slower']}
    assert {k: [e['kind'] for e in v] for k, v in built(*p())[2].items()} == {0: ['mark'], 4: ['mark'], 5: ['slower']}


def test_every_count_of_bars_goes_by_the_rests():
    f, v = TWO(); P.with_rests(f, dict(rests={'p1.s0.b1': dict(before=2), 'p2.s0.b0': {'is': 3}, 'p2.s0.b3': dict(after=1)}))
    assert P.numbers(f['systems']) == [[1, 4, 5], [6, 9, 10, 11]] and len(P.slots(f['systems'])) == 12
    assert questions.first_bars(f) == [1, 6]
    bars, per, _, _ = export.build(f, v, None)
    assert len(bars) == len(per['S']) == 12
    assert [i + 1 for i in range(12) if per['S'][i]] == [1, 4, 5, 9, 10, 11]      # numbers() names the bars build() plays
    f['systems'][1]['length_other'] = [None, None, '3', None]
    assert [i['bar'] for i, _, _ in review.length_items(f)] == [10]
    f['systems'][1].update(repeats=[(4, 0), (0, 0), (0, 4), (0, 0)])
    assert questions.repeats_read(f['systems']) == [(5, 9)]
    f['systems'][1].update(repeats=[(4, 4), (0, 0), (0, 0), (0, 0)])
    assert questions.repeats_read(f['systems']) == [(5, 7)]


def test_corrections_written_for_a_bar_find_it_behind_a_rest():
    f, v = TWO(); out = dict(rests={'p2.s0.b1': dict(before=3)}); P.with_rests(f, out)
    told, bad, _ = answer.bar_changes('bar 8: T', f, v, out)                      # the bar read as 5
    assert not bad and out['systems'] == {'p2.s0': dict(changes=[{'staff': 0, 'from': 'b1', 'voices': 'T'}])} and 'bars 4-10' in told[0]
    for said, why in (('bar 6: T', 'a bar of rest an answer put in'), ('bar 11: T', 'it has 10 bars')):
        _, bad, _ = answer.bar_changes(said, f, v, out); assert why in bad[0]


def test_ranges_kept_as_numbers_are_counted_anew():
    f, _ = TWO(); out = dict(rests={}, unpitched='T2:2-6,B', voices=dict(T2=dict(kind='rhythm without pitch', bars='2-6')))
    P.with_rests(f, out); P.take_rests('before bar 5 rest 3 bars', f['systems'], out)
    kept_ = json.dumps(out); assert P.rests_done(f, out, systems=True) is None and json.dumps(out) == kept_          # how many there are is known when the systems are read again
    other = json.loads(kept_); told = P.rests_done(copy.deepcopy(f), other, counts=True); assert not re.search(r'\d', told) and P.BY_THE_OLD in told
    assert 'now has 10 bars (before: 7)' in P.rests_done(f, out) and other == out
    assert out['unpitched'] == 'T2:2-9,B' and out['voices']['T2']['bars'] == '2-9'
    P.take_rests('before bar 8 rest 0 bars', f['systems'], out); P.rests_done(f, out)
    assert out['unpitched'] == 'T2:2-6,B' and P.rests_done(f, out) is None
    assert P.recount('2-6, 99', P.slots(f['systems']), P.slots(f['systems'])) == '2-6, 99'


def test_a_cut_short_bar_is_listed_by_its_number_with_the_rests():
    from test_cut_short import HALVES, MORE, bar as cut
    s = dict(page=1, system=0, ncol=2, staves=[dict(bars=[cut(HALVES, HALVES), cut(HALVES, MORE)], clef=['G', 2, 0])], lengths=['4', '4'])
    before = [x['bar'] for x in corrections.cut_short([s])]
    P.with_rests(dict(systems=[s]), dict(rests={'p1.s0.b0': dict(before=5)}))
    assert before and [x['bar'] for x in corrections.cut_short([s])] == [n + 5 for n in before]
