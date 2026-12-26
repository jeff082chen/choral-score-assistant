"""A Roman number printed after a voice name with a space or a full stop between (voices.label_voices)."""
import os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import voices as V  # noqa: E402


@pytest.mark.parametrize('text, voices', [
    ('Soprano I', ['S1']), ('SOPRANO II', ['S2']), ('Tenor III', ['T3']), ('S.II', ['S2']), ('S. I.', ['S1']), ('A II.', ['A2']),
    ('Soprano |', ['S1']), ('Alto ll', ['A2']), ('Bass !', ['B1']),                               # the strokes read as something else
    ('Baritone II Bass', ['Bar2', 'B']), ('Soprano I Alto I', ['S1', 'A1']), ('Soprano II, Alto', ['S2', 'A'])])
def test_a_roman_number_behind_a_name_is_its_number(text, voices):
    assert V.label_voices(text) == voices


@pytest.mark.parametrize('text, voices', [
    ('SI', ['S1']), ('Soprano 1', ['S1']), ('Tenor 2 Bass', ['T2', 'B']), ('Soprano Alto', ['S', 'A']), ('S A', ['S', 'A']),      # as before
    ('II', []), ('I Soprano', []), ('ee II', []), ('Soprano IIII', []), ('All', []), ('Violin I', None), ('', [])])
def test_what_is_no_such_number_is_read_as_before(text, voices):
    assert V.label_voices(text) == voices


def staff(label, clef=('G', 2, 0)):
    return dict(label=label, lyrics=3, clef=list(clef), kind='single', density=1, spacing=20)


def test_a_stroke_beside_one_name_alone_is_taken_off_again():
    """the edge of a bracket reads as a stroke too: a number no other staff of that voice answers is none (number-alone)"""
    s = [dict(page=1, system=0, staves=[dict(kind='single', spacing=20) for _ in range(2)], extents=[[0, 900]])]
    rows, names, _ = V.assign(dict(systems=s), [dict(staves=[staff('Soprano |'), staff('Alto')])])
    assert names == ['S', 'A'] and [r['voices'] for r in rows[0]] == [['S'], ['A']]
    rows, names, _ = V.assign(dict(systems=s), [dict(staves=[staff('Soprano |'), staff('Soprano ll')])])
    assert names == ['S1', 'S2']
