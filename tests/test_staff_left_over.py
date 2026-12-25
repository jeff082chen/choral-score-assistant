"""More staves of a clef than voices to sing them (voices.spread): a printed name stays on its staff, and a staff left over has a name of its own only where
a solo printed elsewhere says which one it is. The questions about layouts: one for staves with the same clefs."""
import os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import questions, rules, voices as V  # noqa: E402

G, T8, F = ['G', 2, 0], ['G', 2, -1], ['F', 4, 0]
SATB = [G, G, T8, F]
one = lambda *names: [[n] for n in names]


# ---- which staff gets which name
ABOVE_S = {('S', 'above')}


@pytest.mark.parametrize('clefs, beside, want', [
    ([G, G, G, T8, F], ABOVE_S, one("S'", 'S', 'A', 'T', 'B')), ([G, G, G, T8, F], {('S', 'below')}, one('S', "S'", 'A', 'T', 'B')),
    ([G, G, G, T8, F], {('A', 'below')}, one('S', 'A', "A'", 'T', 'B')), ([G, G, T8, F, F], {('B', 'above')}, one('S', 'A', 'T', "B'", 'B')),
    ([G, G, G, T8, F], (), one('S', 'S', 'A', 'T', 'B')),                               # the page does not say: as before
    ([G, G, T8, F, F], ABOVE_S, one('S', 'A', 'T', 'B', 'B')),                          # a solo next to a voice of another clef
    ([G, G, G, G, T8, F], ABOVE_S, one('S', 'S', 'A', 'A', 'T', 'B')),                  # two staves over
    ([G, G, G, T8, F], {('S', 'above'), ('A', 'below')}, one('S', 'S', 'A', 'T', 'B'))])        # it says two things
def test_the_names_of_the_staves(clefs, beside, want):
    assert V.spread(['S', 'A', 'T', 'B'], clefs, beside) == want


def test_a_name_that_is_taken_is_not_given_again():
    assert V.spread(['S', "S'", 'A', 'T', 'B'], [G, G, G, G, T8, F], ABOVE_S) == one("S''", 'S', "S'", 'A', 'T', 'B')


def test_fewer_staves_than_voices_and_a_clef_nobody_sings_in_are_as_before():
    assert V.spread(['S', 'A', 'T', 'B'], [G, F], ABOVE_S) == [['S', 'A'], ['T', 'B']] and V.spread(['S', 'A'], [G, G, F]) == [['S'], ['A'], []]


FOUR = ['S1', 'S2', 'A1', 'A2']


@pytest.mark.parametrize('voices, lab, clefs, want', [
    (FOUR, [['S1'], ['S2'], [], [], ['A2']], [G] * 5, one('S1', 'S2', 'A1', 'A1', 'A2')),             # the names stay; the voice between them has both staves
    (FOUR, [[], ['S2'], [], [], []], [G] * 5, one('S1', 'S2', 'A1', 'A1', 'A2')),
    (list('SATB'), [['T'], [], []], [G, G, F], [['T'], ['S', 'A'], ['B']]),                           # printed out of order: no voice is lost
    (list('SATB'), [['A'], ['S'], [], [], []], [G, G, T8, F, F], one('A', 'S', 'T', 'B', 'B')),
    (list('SATB'), [['A'], [], ['S'], []], [G, T8, G, F], one('A', 'T', 'S', 'B')),
    (['S', 'A'], [['S'], [], ['A']], [G] * 3, one('S', 'S', 'A')),                                    # no voice between two names: that of the staff above
    (['S', 'A'], [[], ['S'], ['A']], [G] * 3, one('S', 'S', 'A')),                                    # or of the one below
    (['S', 'A', 'B'], [['S'], [], ['A'], ['B']], [G, F, G, F], one('S', 'B', 'A', 'B')),              # of the same clef
    (['S', 'A'], [['X'], [], [], []], [G] * 4, one('X', 'S', 'S', 'A')),                              # a name the list does not have
    (['S', 'A'], [['S'], ['A'], []], [G, G, F], [['S'], ['A'], []])])
def test_a_printed_name_holds(voices, lab, clefs, want):
    assert V.spread_between(voices, lab, clefs) == want


@pytest.mark.parametrize('solo, k, name, clefs, want', [
    ('Solo', 0, 'Solo', [G, G, G], {('S', 'above')}), ('S. Solo', 0, 'S-solo', [G, G, G], {('S', 'above')}), ('Solo2', 0, 'Solo2', [G, G, G], {('S', 'above')}),
    ('S. Solo', 1, 'S-solo', [G, G, G], {('S', 'below')}), ('Solo', 1, 'Solo', [G, G, G], {('A', 'above')}), ('A. Solo', 0, 'A-solo', [G, G, G], set()),
    ('Solo', 0, 'Solo', [F, G, G], set()), ('Solo', 2, 'Solo', [G, G, G], set())])
def test_the_side_a_solo_is_printed_on(solo, k, name, clefs, want):
    vst = [i for i in range(3) if i != k]; inf = dict(staves=[dict(label=solo if i == k else '', clef=c) for i, c in enumerate(clefs)])
    assert V.solos_beside(inf, {k: name}, vst, [clefs[i] for i in vst], [['S'], ['A']]) == want


def test_a_solo_that_goes_on_without_a_name_and_a_staff_of_two_voices_say_nothing():
    inf = dict(staves=[dict(label='', clef=G)] * 3); assert V.solos_beside(inf, {0: 'Solo'}, [1, 2], [G, G], [['S'], ['A']]) == set()
    inf = dict(staves=[dict(label='Solo', clef=G)] * 2); assert V.solos_beside(inf, {0: 'Solo'}, [1], [G], [['S', 'A']]) == set()


# ---- a whole piece
def staff(k, **kw):
    return dict(top=100 * k, bottom=100 * k + 40, spacing=10, x0=100, x1=900, clef=kw.pop('clef', G), kind='single', bars=[dict(status='missing', events=[])] * 2, **kw)


def fused(*systems):
    return dict(systems=[dict(page=1, system=i, ncol=2, extents=[[100, 500], [500, 900]], staves=[staff(k, clef=c) for k, c in enumerate(cs)]) for i, cs in enumerate(systems)])


def read(clefs, labels=(), lyrics=5):
    return dict(tempo=[], text_above='', staves=[dict(lyrics=lyrics, label=(list(labels) + [''] * 9)[k], clef=c, kind='single', ink=0, lyric_x=[]) for k, c in enumerate(clefs)])


def names(*reads):
    rows, seen, flags = V.assign(fused(*[[s['clef'] for s in r['staves']] for r in reads]), list(reads)); return [['+'.join(x['voices']) for x in r] for r in rows], seen, flags


FIRST = read(SATB, ['S', 'A', 'T', 'B']); OVER = read([G, G, G, T8, F]); ALONE = read([G, G, G, T8, F], ['Solo'])


def test_a_solo_printed_elsewhere_names_the_staff_left_over():
    # (the solo of the system before goes on where a system has as many staves, so the staff left over comes first)
    rows, seen, flags = names(FIRST, OVER, ALONE); assert rows[1] == ["S'", 'S', 'A', 'T', 'B'] and rows[2] == ['Solo', 'S', 'A', 'T', 'B'] and "S'" in seen
    assert flags[-1]['system'] == 1 and flags[-1]['uncertain'] and "More staves than voices to sing them: S' is only a name for a staff left over, where a solo is printed elsewhere" in flags[-1]['note']


def test_without_one_it_is_as_before_and_asked_about():
    rows, seen, flags = names(FIRST, OVER); assert rows[1] == ['S', 'S', 'A', 'T', 'B'] and flags[-1]['uncertain'] and 'left over' not in flags[-1]['note']


def test_a_system_with_its_solo_printed_has_no_other_one():
    both = read([G, G, G, G, T8, F], ['Solo']); assert names(FIRST, both, ALONE)[0][1] == ['Solo', 'S', 'S', 'A', 'T', 'B']


def test_a_name_read_in_this_system_stays_on_its_staff():
    full = read([G] * 4, FOUR); more = read([G] * 5, ['S1', 'S2', '', '', 'A2']); assert names(full, more)[0][1] == ['S1', 'S2', 'A1', 'A1', 'A2']


def test_a_name_taken_from_other_systems_is_none_printed_here():
    # S and A alone, in a piece of S1 S2 A1 A2: both sopranos on the one staff, both altos on the other
    full = read([G] * 4 + [F], FOUR + ['B']); four = read([G] * 4, FOUR); less = read([G, G, F, F], ['S', 'A'])
    assert names(full, four, four, less)[0][3] == ['S1+S2', 'A1+A2', 'B', 'B']
    assert names(four, read([G, G], ['S', 'A']))[0][1] == ['S1+S2', 'A1+A2']                # (and S without a number is no name of the list)


def test_a_printed_name_the_list_does_not_have_is_no_staff_left_over():
    rows, _, flags = names(FIRST, read([G, G, G, G, T8, F], ['Mezzo'])); assert rows[1] == ['Mz', 'S', 'S', 'A', 'T', 'B'] and flags[-1]['uncertain'] and 'left over' not in flags[-1]['note']


def test_names_the_others_follow_from_are_not_asked_about():
    rows, _, flags = names(FIRST, read([G, G, T8], ['S', '', 'T'])); assert rows[1] == ['S', 'A', 'T'] and not flags


def test_switched_off_it_is_as_before(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'staff-left-over'}); rows, _, flags = names(FIRST, OVER, ALONE); assert rows[1] == ['S', 'S', 'A', 'T', 'B'] and 'left over' not in flags[-1]['note']


# ---- the questions
def asked(*systems, piano=()):
    """systems: the clefs of each; piano: the staves that are no voice's"""
    f = fused(*systems)
    vs = [dict(page=1, system=i, staves=[dict(role='keyboard', voices=[]) if k in piano else dict(role='voice', voices=[v]) for k, v in enumerate('SATB'[:len(c)])], evidence=read(c)) for i, c in enumerate(systems)]
    v = dict(voices=list('SAT'), systems=vs, flags=[dict(system=i, page=1, uncertain=True, note='assumed') for i in range(len(systems))], tempos=[])
    return [q for q in questions.find(f, v, {}) if q['kind'] == 'layout'], v


def test_systems_with_other_clefs_are_asked_about_by_themselves():
    qs, v = asked([G, G], [G, F], [G, G]); assert [q['systems'] for q in qs] == [2, 1] and [q['here'] for q in qs] == [['p1 s1', 'p1 s3'], ['p1 s2']]
    text = questions.advice(qs[0], v['systems'][0], questions.layout_ids(v)[0])[0]
    assert '(the same in 2 systems)' in qs[0]['note'] and 'by its place: L1 p1 s1, L1 p1 s3. Other systems of this layout have other clefs' in text and 'for all systems' not in text


def test_a_clef_not_read_fits_any_and_the_same_clefs_are_one_question():
    qs, _ = asked([G, G], [None, G], [G, G]); assert len(qs) == 1 and qs[0]['systems'] == 3 and 'here' not in qs[0]
    text = questions.advice(qs[0], None, {})[0]; assert 'for all systems of the layout' in text


def test_the_clefs_of_a_piano_make_no_question_of_their_own():
    qs, _ = asked([G, F], [G, G], [G, F], piano=(1,)); assert len(qs) == 1 and qs[0]['systems'] == 3 and 'here' not in qs[0]
    qs, _ = asked([G, F], [F, F], piano=(1,)); assert len(qs) == 2                # the voice's own still do
