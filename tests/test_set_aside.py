"""One staff alone over part of the line, in a piece whose systems have more staves: left out of the piece until the user
says it is music of it, asked about and said on the review list (voices.assign, fuse.py, questions.py, answer.py); the
first bar of a system begins where the system does, and notes that stand in no bar are said (fuse.py). Made-up systems."""
import json, os, sys
from fractions import Fraction as F
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import answer, fuse, questions, readings, rules, voices  # noqa: E402
from test_layout_rules import X0, X1, page, staff  # noqa: E402


def system(n, k, x1=1000, y=1):
    return dict(page=y, system=k, ncol=1, extents=[(0, x1)], staves=[dict(spacing=10, bars=[]) for _ in range(n)])


def info(n, lyrics=5):
    return dict(staves=[dict(kind='voice', lyrics=lyrics, clef=['G', 2], label='', x0=0) for _ in range(n)], tempo=[])


def roles(systems, monkeypatch=None):
    try:
        rows, _, _ = voices.assign(dict(systems=systems), [info(len(s['staves'])) for s in systems])
    except KeyError as e:
        pytest.fail(f'the made-up system lacks {e}')
    return [[x['role'] for x in r] for r in rows]


def test_one_staff_over_part_of_the_line_among_systems_of_several_is_set_aside():
    assert roles([system(2, 0), system(2, 1), system(1, 2, 300)])[2] == ['skip']


@pytest.mark.parametrize('case', [
    [system(2, 0), system(2, 1), system(1, 2, 1000)],       # a whole line
    [system(2, 0), system(2, 1), system(1, 2, 700)],        # a little short: not under NARROW
    [system(2, 0), system(2, 1), system(2, 2, 300)],        # a short last line with all its staves
    [system(1, 0), system(1, 1), system(1, 2, 300)]])       # a piece for one staff
def test_other_systems_stay_in_the_piece(case):
    assert all('skip' not in r for r in roles(case))


ASIDE = dict(page=4, system=1, ncol=1, staves=[dict(top=0, bottom=40, spacing=10, holds=['C4 quarter'])])


def test_the_user_is_asked_and_told_what_was_read_there():
    fused = dict(systems=[system(2, 0)], set_aside=[ASIDE])
    vs = dict(systems=[dict(page=1, staves=[dict(role='voice', voices=['S']), dict(role='voice', voices=['A'])])], tempos=[[1, 0, 0, 60]])
    q, = [q for q in questions.find(fused, vs, {}) if q['kind'] == 'set aside']
    assert q['page'] == 4 and q['slot'] == 'p4.s1' and 'not in the output' in q['note'] and 'C4 quarter' in q['note']
    assert 'p4.s1: S"' in questions.advice(q, ASIDE, {})[0] and 'p4.s1: skip"' in questions.advice(q, ASIDE, {})[0]


def test_the_answer_goes_to_the_staves_of_that_system():
    out = {}
    told, bad, rest = answer.set_aside('p4.s1: Soprano; go on', dict(set_aside=[ASIDE]), out)
    assert out == {'staves': {'p4.s1.st0': 'S'}} and told and not bad and 'go on' in rest and 'p4' not in rest
    rows = [[dict(role='skip', voices=[])]]
    questions.apply_answers(rows, [dict(page=4, system=1)], out)
    assert rows[0][0]['role'] == 'voice' and rows[0][0]['answered']


def test_skip_said_by_the_user_is_kept_as_an_answer():
    out = {}
    answer.set_aside('p4.s1: skip', dict(set_aside=[ASIDE]), out)
    assert out['staves'] == {'p4.s1.st0': 'skip'}


@pytest.mark.parametrize('said', ['p4.s2: S', 'p4.s1: S, A'])
def test_an_answer_that_does_not_fit_is_told_and_changes_nothing(said):
    out = {}
    told, bad, rest = answer.set_aside(said, dict(set_aside=[ASIDE]), out)
    assert not told and len(bad) == 1 and out == {}


def test_an_answer_about_something_else_is_left_as_it_was_written():
    assert answer.set_aside('L2 p4 s1: S, A', dict(set_aside=[ASIDE]), {}) == ([], [], 'L2 p4 s1: S, A')


def test_the_merge_keeps_what_either_fusion_set_aside_unless_the_page_taken_has_it():
    s = lambda k: dict(page=4, system=k, ncol=0, staves=[], decisions=[])
    a, b = dict(systems=[s(0)], set_aside=[ASIDE]), dict(systems=[s(0)], set_aside=[])
    assert fuse.merge(a, b)['set_aside'] == [ASIDE] == fuse.merge(b, a)['set_aside']
    both = dict(systems=[s(0), s(1)], set_aside=[])
    assert fuse.merge(both, a)['set_aside'] == []


# the first bar

def note(x, bar=0, rest=False):
    return dict(bar=bar, pos=(x, 0), rest=rest, onset=F(0), dur=F(1), pitches=[('C', 0, 4)], ties=[False], voice=1)


def columns(x, rest=False):
    sts = [dict(staff(100), x0=200), dict(staff(160), x0=X0)]
    A = {0: dict(extents=[(200, 550), (550, X1)], kind=None)}
    H = {1: dict(events=[note(x, 0, rest), note(400, 0), note(700, 1)])}
    made = []
    return fuse.system_columns([0, 1], sts, A, H, page(sts, [550, X1 - 1]), made)[0], [m[:2] for m in made]


def test_the_first_bar_begins_where_the_system_does_when_a_note_stands_before_it():
    ext, made = columns(150)
    assert ext == [(X0, 550), (550, X1)] and made == [('first-column', 'extents')]


@pytest.mark.parametrize('x, rest', [(300, False), (150, True), (X0 - 20, False)])     # inside; a rest; left of the system
def test_the_first_bar_stays_as_measured_otherwise(x, rest):
    assert columns(x, rest) == ([(200, 550), (550, X1)], [])


def test_first_column_off_leaves_it(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'first-column'})
    assert columns(150) == ([(200, 550), (550, X1)], [])


def test_notes_in_no_bar_are_said_and_rests_are_not():
    ev = [note(90), note(95, rest=True), note(400), note(700, 1), note(800, 2)]
    ext = [(100, 550), (550, 1000)]
    said, = fuse.in_no_bar(ev, readings.homr_bars(ev, ext), ext, 1)
    assert said.startswith('staff 2:') and '(1): C4 quarter' in said
    assert fuse.in_no_bar(ev[1:], readings.homr_bars(ev[1:], ext), ext, 1) == []


def test_a_note_homr_s_own_measure_puts_in_a_bar_is_not_lost():
    ev = [note(90), note(400), note(700, 1)]                  # as many measures as bars: the place decides nothing
    ext = [(100, 550), (550, 1000)]
    assert sum(map(len, readings.homr_bars(ev, ext))) == 3 and fuse.in_no_bar(ev, readings.homr_bars(ev, ext), ext, 0) == []
