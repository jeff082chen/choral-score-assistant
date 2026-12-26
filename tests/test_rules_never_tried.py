"""Four rules no real page has tried yet (rules.py, keyboard-wordless): what happens without each, which is why it stays in use, and the question the
user gets where it decides (voices.untried)."""
import os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import rules, voices as V  # noqa: E402
from test_layout_recorded import F, G, KF, KG, f, g, of_piece, st  # noqa: E402
from test_names_asked import asked, flag  # noqa: E402

NAMED = [[st(label='S'), st('F', 'B'), g, f]] * 5 + [[KG, KF]]
DIVIDED = [[st(label='S1'), st(label='S2'), st('F', 'B')], [st(label='S'), st('F', 'B')]]
PIANO = 'staves 3 and 4, a treble over a bass clef, have no words in nearly all systems of this kind while the staves above have some: taken as the piano, not as voices'
FLUTE = 'staff 3 has the name of an instrument printed beside it ("Flute"): taken as an instrument, not as a voice'
SOLOS = 'staves 1 and 2 are solos, more than one with the same name: numbered from the top, Solo, Solo2'
PLAIN = 'staff 1 is read as "S", without a number, in a piece where S is divided into numbered parts: taken as S1'


def assign(rows):
    systems, info = of_piece(rows); return V.assign(dict(systems=systems), info)


def told(rows):
    return [(x['system'], x['note']) for x in assign(rows)[2] if x.get('told')]


@pytest.mark.parametrize('rows, notes', [
    (NAMED, [(i, PIANO) for i in range(5)]), ([[st(label='S'), st('F', 'B'), st(label='Flute')]], [(0, FLUTE)]),
    ([[st(label='Solo'), st(label='Solo'), st('F', 'B')]], [(0, SOLOS)]), (DIVIDED, [(1, PLAIN)])])
def test_the_user_is_asked_where_one_of_them_decides(rows, notes):
    assert told(rows) == notes


@pytest.mark.parametrize('rows', [
    [[G, F, KG, KF]] * 5, [[st(label='S'), st('F', 'B')]], [[st(label='Solo'), st('F', 'B')]], [[st(label='S. Solo'), st(label='A. Solo'), st('F', 'B')]],
    [[st(label='S1'), st(label='S2'), st('F', 'B')], [st(label='S'), G, st('F', 'B')]],       # the rule after it gives the same names without it
    [[st(label='S1'), st(label='S2'), st('F', 'B')], [st(label='S'), F]]])
def test_nothing_is_asked_where_none_of_them_makes_a_difference(rows):
    assert told(rows) == []


def test_a_solo_beside_the_piano_is_not_counted_with_the_solos():
    assert told([[st(label='Solo'), st(label='Solo'), st(label='Solo', words=0, kind='keyboard'), KF]])[0] == (0, SOLOS)


@pytest.mark.parametrize('rule, rows, system, before', [('keyboard-wordless', NAMED, 0, [['S'], ['B'], ['A'], ["B'"]]), ('name-without-number', DIVIDED, 1, [['S'], ['B']])])
def test_without_it_the_names_are_wrong_and_nothing_says_so(rule, rows, system, before, monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {rule}); got, _, flags = assign(rows)
    assert [x['voices'] for x in got[system]] == before and flags == []


def test_the_question_stands_by_itself_beside_another_about_the_same_staves(tmp_path, monkeypatch):
    text, qs = asked(tmp_path, monkeypatch, flags=[flag(uncertain=True), flag(SOLOS, told=True), dict(flag(SOLOS, told=True), system=1, page=2), dict(flag(uncertain=True), system=1, page=2)])
    assert [(q['asked_for'], q['systems']) for q in qs if 'asked_for' in q] == [('count', 2), ('told', 2)]
    text = ' '.join(text.split()); assert SOLOS + ' (the same in 2 systems)' in text and 'Taken as: ' in text and 'If that is right, no answer is needed' in text
