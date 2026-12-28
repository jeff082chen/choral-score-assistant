"""A voice on two staves: a tie is joined on its own staff (rules: tie-own-staff; export.flatten, export.build)"""
import os, random, sys
from fractions import Fraction as F
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import export, rules


def played(*bars, L=4, late=True):
    """bars: [(onset, duration, pitch, tied, staff, of how many)] of each -> the notes as played"""
    evs = [[dict(onset=F(o), dur=F(d), fermata=False, notes=[(p, t)], row=(row, of)) for o, d, p, t, row, of in sorted(b, key=lambda x: x[4])] for b in bars]
    return export.flatten([dict(L=F(L)) for _ in bars], range(len(bars)), evs, late=late)[0]


@pytest.fixture
def off(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'tie-own-staff'})


UNISON = [(0, 4, 60, True, 0, 2), (0, 4, 60, True, 1, 2)], [(0, 2, 60, False, 0, 2), (0, 2, 60, False, 1, 2)]
HELD = [(0, 4, 60, True, 0, 2), (2, 1, 60, False, 1, 2)], [(0, 4, 60, False, 0, 2)]


def test_both_staves_hold_one_pitch_over_the_bar_line_and_neither_is_struck_again():
    assert set(played(*UNISON)) == {(0, 6, 60)}


def test_one_staff_holds_while_the_other_repeats_the_pitch():
    assert played(*HELD) == [(0, 8, 60), (2, 1, 60)]


def test_without_the_rule_the_other_staff_takes_the_tie(off):
    assert (4, 2, 60) in played(*UNISON) and played(*HELD) == [(0, 2, 60), (2, 1, 60), (4, 4, 60)]


@pytest.mark.parametrize('low', [0, 1])
def test_where_the_staves_cross_each_tie_stays_on_its_staff(low):
    """the staff that held the low note goes on to the high one, and the other way round: neither tie finds its note on its own staff, and a
    note is not joined to that of the other staff. Both are struck, as written"""
    high = 1 - low
    got = played([(0, 4, 60, True, low, 2), (0, 4, 64, True, high, 2)], [(0, 4, 64, False, low, 2), (0, 4, 60, False, high, 2)])
    assert got == [(0, 4, 60), (0, 4, 64), (4, 4, 60), (4, 4, 64)]


@pytest.mark.parametrize('before,after', [((1, 2), (0, 1)), ((0, 1), (1, 2)), ((0, 2), (2, 3))])
def test_where_the_number_of_staves_changes_the_pitch_decides_as_before(before, after):
    assert played([(0, 4, 60, True, *before)], [(0, 4, 60, False, *after)]) == [(0, 8, 60)]


def test_there_the_same_staff_goes_first():
    got = played([(0, 4, 60, True, 0, 2), (0, 4, 60, True, 1, 2)], [(0, 1, 60, False, 1, 3)])
    assert got == [(0, 4, 60), (0, 5, 60)]
    got = played([(0, 4, 60, True, 0, 2), (2, 2, 60, True, 1, 2)], [(0, 1, 60, False, 1, 3)])
    assert got == [(0, 4, 60), (2, 3, 60)]


LATE = [(0, 3, 60, False, 0, 2), (2, 2, 60, True, 1, 2)], [(0, 2, 60, True, 1, 2)], [(1, 1, 60, False, 1, 2)]


def test_a_tie_without_a_partner_that_outlasts_the_other_staff_is_heard():
    assert played(*LATE) == [(0, 3, 60), (2, 4, 60), (9, 1, 60)]
    assert played(*LATE, late=False) == [(0, 3, 60), (9, 1, 60)]                       # in no single line: tied-note-no-line


def test_one_that_the_other_staff_covers_to_its_end_is_not_written_again():
    assert played([(0, 4, 60, False, 0, 2), (1, 2, 60, True, 1, 2)], [(1, 1, 60, False, 1, 2)]) == [(0, 4, 60), (5, 1, 60)]
    assert played([(0, 4, 60, False, 0, 2), (1, 3, 60, True, 1, 2)], [(1, 1, 60, False, 1, 2)]) == [(0, 4, 60), (5, 1, 60)]


def test_a_voice_of_one_staff_keeps_the_old_way_of_that():
    assert played([(0, 3, 60, False, 0, 1), (2, 2, 60, True, 0, 1)], [(1, 1, 60, False, 0, 1)]) == [(0, 3, 60), (5, 1, 60)]


@pytest.mark.parametrize('seed', range(80))
def test_a_voice_of_one_staff_is_as_without_the_rule(seed, monkeypatch):
    r = random.Random(seed); bars = [[(F(r.randrange(8), 2), F(r.randint(1, 8), 2), r.choice((60, 62)), r.random() < .5, 0, 1) for _ in range(r.randint(0, 6))] for _ in range(5)]
    on = played(*bars); monkeypatch.setattr(rules, 'SKIP', {'tie-own-staff'}); assert played(*bars) == on


@pytest.mark.parametrize('seed', range(80))
def test_no_note_of_two_staves_is_lost(seed):
    """whatever the ties say, where a note is struck its pitch sounds: one that a tied note of its pitch leads to is not struck. (Not to its end
    always: one whose tie finds no partner ends where the pitch is struck again, on either staff, as before)"""
    r = random.Random(seed); bars = []
    for _ in range(5):
        b = []
        for row in (0, 1):
            t = F(0)
            while t < 4:
                d = min(F(r.randint(1, 6), 2), 4 - t); b.append((t, d, r.choice((60, 62)), r.random() < .5, row, 2)); t += d
        bars.append(b)
    got = played(*bars); given = [(4 * i + o, d, p, tied, row) for i, b in enumerate(bars) for o, d, p, tied, row, _ in b]
    struck = [n for n in given if not any(tied and p == n[2] and row == n[4] and o + d == n[0] for o, d, p, tied, row in given)]
    assert [n for n in struck if not any(m[2] == n[2] and m[0] <= n[0] < m[0] + m[1] for m in got)] == []


def test_the_note_that_outlasts_the_other_staff_is_told_as_in_no_line():
    bars = [dict(L=F(4), page=1, system=0) for _ in range(3)]; own = played(*LATE); line = played(*LATE, late=False)
    got = export.in_no_line(bars, [0, 1, 2], dict(A=own), {}, [('A', line)], dict(A=[(F(2), F(4), 60)]))
    assert [(x['bar'], x['onset'], x['tied']) for x in got] == [(1, '2', True)]


def test_a_note_without_a_tie_is_told_by_its_beginning_only():
    bars = [dict(L=F(4), page=1, system=0)]; of = {'A-upper': 'A'}
    assert export.in_no_line(bars, [0], dict(A=[(F(0), F(4), 60)]), of, [('A-upper', [(F(0), F(2), 60)])]) == []


def test_a_tie_still_open_on_the_staff_is_kept_where_the_note_goes_on_from_another():
    got = played([(0, 3, 60, True, 0, 2), (3, 1, 60, True, 1, 2)], [(0, 4, 60, True, 0, 1)], [(0, 1, 62, False, 0, 1)])
    assert got == [(0, 3, 60), (3, 5, 60), (8, 1, 62)]


def rows(*systems, names):
    """systems: the staves of each, (role, voices, changes); one bar with a note at 0 and at 2 -> {voice: the rows of its notes, by bar}"""
    note = lambda o: dict(onset=o, dur='2', rest=False, pitches=[['C', 0, 4]], ties=[False])
    fused = [dict(page=1, system=i, ncol=1, lengths=['4'], repeats=[[0, 0]], staves=[dict(bars=[dict(events=[note('0'), note('2')])]) for _ in s]) for i, s in enumerate(systems)]
    voices = [dict(page=1, system=i, evidence={}, staves=[dict(role=r, voices=v, changes=c) for r, v, c in s]) for i, s in enumerate(systems)]
    _, per, *_ = export.build(dict(systems=fused), dict(voices=names, systems=voices), None)
    return {v: [[e['row'] for e in b] for b in per[v]] for v in names}


V = lambda *names, changes=(): ('voice', list(names), list(changes))
KEYS = ('keyboard', [], [])


def test_the_staves_are_counted_among_those_of_the_voice():
    got = rows([V('T'), V('B1'), V('B2'), KEYS], [V('S'), KEYS, V('T'), V('B')], names=['S', 'T', 'B', 'B1', 'B2'])
    assert got['T'] == [[(0, 1)] * 2] * 2 and got['B1'] == got['B2'] == [[(0, 1)] * 2] * 2
    assert sorted(got['B'][0]) == [(0, 2)] * 2 + [(1, 2)] * 2 and got['B'][1] == [(0, 1)] * 2


def test_a_staff_a_voice_moves_to_inside_a_system_counts():
    got = rows([V('S'), V('A', changes=[dict(col=0, onset='2', role='voice', voices=['S', 'A'])])], names=['S', 'A'])
    assert sorted(got['S'][0]) == [(0, 2), (0, 2), (1, 2)] and got['A'][0] == [(0, 1)] * 2


def test_a_tie_an_answer_gave_and_that_finds_no_partner_keeps_its_note_in_a_single_line():
    """what the page gives is left out there (late=False, tied-note-no-line); what the user said is not"""
    of = lambda said: export.flatten([dict(L=F(4))], [0], [[dict(onset=F(on), dur=F(1), fermata=False, notes=[(60, True)], staff=0, tied={60} if said else set()) for on in (0, 2)]], late=False)[0]
    assert of(False) == [(2, 1, 60)] and of(True) == [(0, 1, 60), (2, 1, 60)]
