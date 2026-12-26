"""The solo of a voice has one name, the one scores print ("S Solo"), on the page of the questions, in an answer and in the names of the files."""
import os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import answer, questions, voices, was_is  # noqa: E402
from test_names_asked import flag, partly, piece, said  # noqa: E402
from test_questions_page import page  # noqa: E402

SOLO = dict(rows=[('S Solo', 'S', 'A')] * 2, listed=('S Solo', 'S', 'A'))


@pytest.mark.parametrize('text, name', [('S. Solo', 'S Solo'), ('Tenor Solo', 'T Solo'), ('Bar. Solo', 'Bar Solo'), ('Solo', 'Solo'), ('Lead', 'Solo')])
def test_a_staff_printed_as_a_solo_has_the_printed_form_of_the_name(text, name):
    assert voices.solo_name(text) == name


@pytest.mark.parametrize('said, name', [('S-solo', 'S Solo'), ('S Solo', 'S Solo'), ('S-Solo', 'S Solo'), ('S-solo+A', 'S Solo+A'), ('Tenor Solo', 'Tenor Solo'), ('Solo', 'Solo')])
def test_an_answer_with_a_hyphen_means_the_same_voice(said, name):
    assert answer.staff_name(said) == name and questions.role_of(said)['voices'] == name.split('+') and (('+' in said) or answer.one_name(said))


def test_the_staves_of_a_layout_are_counted_where_a_name_has_a_space():
    rows = [dict(role='voice', voices=['S Solo']), dict(role='voice', voices=['S', 'A']), dict(role='keyboard', voices=[]), dict(role='instrument', voices=[])]
    key = questions.layout_key(rows); assert questions.layout_staves(key) == ['v:S Solo', 'v:S+A', 'k:', 'i:'] and questions.layout_staves('') == []
    assert [x['voices'] for x in was_is.as_read(dict(layout_read=key))] == [['S Solo'], ['S', 'A'], [], []]


def test_a_line_for_a_layout_with_a_solo_is_filled_in_by_its_staves():
    v = dict(voices=['S Solo', 'S', 'A', 'T', 'B'], systems=[dict(page=1, staves=[dict(role='voice', voices=x.split('+')) for x in ('S Solo', 'S+A', 'T+B')])])
    got, left = answer.written_out('L1: S Solo, S+A, T+B', v)
    assert [[answer.staff_name(n) for n in r['names']] for r in got] == [['S Solo', 'S+A', 'T+B']] and not left.strip()
    got, left = answer.written_out('"v:S Solo v:S+A v:T+B" is S-solo, S+A, T+B', v); assert [[answer.staff_name(n) for n in r['names']] for r in got] == [['S Solo', 'S+A', 'T+B']] and not left.strip()


def test_the_page_asks_of_as_many_staves_as_the_system_has_and_takes_the_line_back(tmp_path, monkeypatch, capsys):
    md = page(tmp_path, monkeypatch, flags=[flag(uncertain=True)], **SOLO); assert '\nL1: 1=?, 2=?, 3=?\n' in md
    got = said(tmp_path, monkeypatch, md.replace('\nL1: 1=?, 2=?, 3=?\n', '\nL1: 1=S-solo, 2=S, 3=T\n')); out = capsys.readouterr().out
    assert [x['staves'] for x in got['systems'].values()] == [['S Solo', 'S', 'T']] * 2 and 'staff 3: A -> T' in ' '.join(out.split()), out


def test_too_few_names_are_told_with_the_number_of_staves(tmp_path):
    v, _ = piece(tmp_path, **SOLO); ok, why = answer.place_rename(dict(layout='L1', names=['S', 'A'], pages='', systems=''), v, {})
    assert ok is None and 'has 3 staves, the answer names 2' in why


def test_a_soloist_and_a_voice_on_the_wrong_staff_are_noticed(tmp_path):
    a, v = partly(tmp_path, ['S', None, 'A'], [1], **SOLO); assert questions.clashes(a, v) == ['page 1 system 1: S is on staves 1 and 2; S Solo of the voices of the piece has no staff. Taken as: 1 S, 2 S (not named in your answer), 3 A']


def test_the_model_is_told_the_number_of_staves(tmp_path):
    v, f = piece(tmp_path, **SOLO); assert '"v:S Solo v:S v:A" (3 staves, 2 systems)' in answer.reading(f, v, [])


def test_names_one_under_another_end_with_the_last_staff():
    v = dict(voices=['S Solo', 'S', 'A'], systems=[dict(page=1, staves=[dict(role='voice', voices=[x]) for x in ('S Solo', 'S', 'A')])])
    got, left = answer.written_out('L1:\nS Solo\nS\nT\nB', v); assert [r['names'] for r in got] == [['S Solo', 'S', 'T']] and left.split() == ['B']
