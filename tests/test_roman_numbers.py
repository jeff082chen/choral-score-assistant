"""A Roman number printed after a voice name with a space or a full stop between (voices.label_voices)."""
import os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import voices as V  # noqa: E402


@pytest.mark.parametrize('text, voices', [
    ('Soprano I', ['S1']), ('SOPRANO II', ['S2']), ('Tenor III', ['T3']), ('S.II', ['S2']), ('S. I.', ['S1']), ('A II.', ['A2']),
    ('Alto ll', ['A2']), ('Alto l', ['A1']), ('Bass ||', ['B2']), ('Tenor Il', ['T2']),                               # the strokes read as something else
    ('Baritone II Bass', ['Bar2', 'B']), ('Soprano I Alto I', ['S1', 'A1']), ('Soprano II, Alto', ['S2', 'A'])])
def test_a_roman_number_behind_a_name_is_its_number(text, voices):
    assert V.label_voices(text) == voices


@pytest.mark.parametrize('text, voices', [
    ('SI', ['S1']), ('Soprano 1', ['S1']), ('Tenor 2 Bass', ['T2', 'B']), ('Soprano Alto', ['S', 'A']), ('S A', ['S', 'A']),      # as before
    ('II', []), ('I Soprano', []), ('ee II', []), ('Soprano IIII', []), ('All', []), ('Violin I', None), ('', []),
    ('Solo Instrument', []), ('Tenor Insieme', []), ('Alto Illum', []), ('Bass long', []), ('S. leise', []), ('Alto IG', []), ('Alto Il coro', []),       # a word that begins with such a stroke
    ('Soprano |', []), ('Bass !', []), ('S. |', [])])                                                          # a single stroke by itself: the bracket, or a I
def test_what_is_no_such_number_is_read_as_before(text, voices):
    assert V.label_voices(text) == voices


def staff(label, clef=('G', 2, 0)):
    return dict(label=label, lyrics=3, clef=list(clef), kind='single', density=1, spacing=20)


@pytest.mark.parametrize('text', ['Solo Instrument', 'Tenor Insieme', 'Alto Illum', 'Bass long', 'S. leise', 'Alto IG', 'Soprano II-III', 'Soprano |', 'Bass !'])
def test_the_beginning_of_a_word_is_no_number(text):
    assert V.roman_numbers(text) == text


def test_only_the_strokes_that_stand_alone_are_a_number():
    assert V.roman_numbers('Alto Il coro') == 'Alto2 coro' and V.roman_numbers('Soprano I, Alto II') == 'Soprano1, Alto2'


@pytest.mark.parametrize('texts, names', [
    (['Soprano |', 'Soprano ll', 'Alto'], [['S1'], ['S2'], ['A']]), (['S. !', 'S 2'], [['S1'], ['S2']]),
    (['Soprano |', 'Alto |', 'Alto II'], [[], ['A1'], ['A2']]),                  # each name by itself
    (['Soprano |', 'Alto'], [[], ['A']]), (['Soprano |', 'Soprano'], [[], ['S']]), (['Soprano |', 'Violin II'], [[], None]),
    (['Soprano | Alto', 'Soprano II'], [[], ['S2']]), (['| Soprano', 'Soprano II'], [[], ['S2']])])
def test_a_single_stroke_is_a_one_only_beside_a_two(texts, names):
    assert V.read_names(texts) == names


def test_the_bracket_beside_a_name_is_as_if_nothing_were_read():
    """in a piece with S1 and S2, a system with one soprano staff and the edge of the bracket beside its name"""
    s = [dict(page=1, system=i, staves=[dict(kind='single', spacing=20) for _ in range(n)], extents=[[0, 900]]) for i, n in enumerate((3, 2))]
    piece = lambda text: V.assign(dict(systems=s), [dict(staves=[staff('Soprano |'), staff('Soprano ll'), staff('Alto')]), dict(staves=[staff(text), staff('Alto')])])
    assert piece('Soprano |') == piece('') and piece('')[0][0] == [dict(role='voice', voices=[v]) for v in ('S1', 'S2', 'A')]
