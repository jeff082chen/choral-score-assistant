"""questions.md: what is asked, what was read in this score and the line to fill in stand apart, what holds for every score once at the end;
and the page handed in as an answer (answer.filled_in)."""
import json, os, re, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import answer, playing_order, questions
from test_names_asked import applied, flag, piece, said
from test_sections import _ask, _question_job

GUESS = flag(f"{questions.BY_POSITION}['S', 'A', 'T'] by position")


def page(tmp_path, monkeypatch, **kw):
    piece(tmp_path, **kw); monkeypatch.setattr(sys, 'argv', ['questions.py', str(tmp_path / 'job.json'), '--out', str(tmp_path / 'out')])
    with pytest.raises(SystemExit):
        questions.main()
    return (tmp_path / 'out' / 'questions.md').read_text()


# ---- the page
def test_a_question_is_three_blocks_in_one_order(tmp_path, monkeypatch):
    md = page(tmp_path, monkeypatch, flags=[flag(uncertain=True)]); parts = re.split(r'(?m)^## ', md)
    assert [p.split('\n')[0] for p in parts] == ['# ' + questions.TITLE, '1. layout: page 1, system 1', 'What was read', 'How to answer']
    q = parts[1]; assert re.findall(r'(?m)^### (.*)$', q) == ['Question', 'This score', 'Answer']
    ask, score, fill = re.split(r'(?m)^### .*$', q)[1:]
    assert ask.strip() == 'What is each staff, top to bottom?' and '![](questions/q1.png)' in score
    assert fill.count('```') == 2 and '`' not in q.replace('```', '') and questions.HOW in fill          # one line to copy, and no other
    assert len(parts[0].split('\n\n')[1].splitlines()) == 3


def test_no_line_is_much_wider_than_a_telephone_but_the_one_to_copy(tmp_path, monkeypatch):
    md = page(tmp_path, monkeypatch, flags=[flag(uncertain=True)]); assert '|---' not in md
    assert max(len(x) for x in md.splitlines() if '](' not in x and x.count('`') < 2) <= questions.WIDE


@pytest.mark.parametrize('x', ['- ' + 'word ' * 40, 'a `line that is not to be broken because it is copied` ' + 'word ' * 20, '- `' + 'word ' * 11 + 'word`, a line to copy' + ' word' * 9])
def test_long_lines_are_told_apart_and_no_word_is_lost(x):
    got = questions.told_apart(x); assert len(got) > 1 and ' '.join(' '.join(got).split()) == ' '.join(x.split())
    assert all(y.count('`') % 2 == 0 for y in got) and got[0].strip() != '-' and all(len(y) <= questions.WIDE or '`' in y for y in got)


def test_the_parts_are_not_kept_and_the_note_says_all_of_it(tmp_path, monkeypatch):
    _, md, qs = _ask(_question_job(tmp_path), tmp_path, monkeypatch); q, = qs
    assert 'parts' not in q and 'as "tempo half = 60"; otherwise no answer is needed' in q['note'] and '\ntempo quarter = N\n' in md
    assert 'Where a range is printed, as 60-66, one number of it is enough' in ' '.join(md.split()) and questions.HEAD in ' '.join(md.split())


# ---- handed in as a whole
def joined(md):             # as a program that shows the page gives it back: a line told apart is one again, the lines to copy stay
    return '```'.join(x if k % 2 else re.sub(r'(?<=[^\n])\n(?=[^\n#`!-])', ' ', x) for k, x in enumerate(md.split('```')))


@pytest.mark.parametrize('flags', [[], [flag(uncertain=True)], [GUESS]])
@pytest.mark.parametrize('shown', [lambda x: x, lambda x: re.sub(r'(?m)^(#+ |- |```.*$)|`', '', x), joined])
def test_the_page_as_it_was_printed_is_no_answer(tmp_path, monkeypatch, capsys, flags, shown):
    md = page(tmp_path, monkeypatch, flags=flags); capsys.readouterr()
    monkeypatch.setattr(answer.guide, 'ask', lambda *_: pytest.fail('the model is not to be asked')); monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), shown(md)]); answer.main()
    assert not (tmp_path / 'answers.json').exists() and 'nothing is changed' in capsys.readouterr().out


OFFERED = f'''# {questions.TITLE}

### This score

- {questions.COPY}

```text
repeat 3-6 x1
```

### Answer

```text
?
```

- If so, this is the line.

## How to answer

- `repeat 113-120 x3`: three times
'''


def test_what_is_offered_counts_once_it_stands_under_answer():
    of = lambda x: answer.filled_in(x, OFFERED); put = lambda x: OFFERED.replace('\n?\n', f'\n{x}\n')
    assert of(OFFERED) == [] and of('repeat 3-6 x1') is None
    assert of(put('repeat 3-6 x1')) == ['repeat 3-6 x1'] == of(put('? repeat 3-6 x1')) == of(put('repeat 3-6 x1 ?')) == of(put('?\nrepeat 3-6 x1'))
    assert of(put('repeat 3-6 x1').replace('```text\nrepeat 3-6 x1\n```\n\n### Answer', '### Answer')) == ['repeat 3-6 x1']       # moved, not copied
    assert of(OFFERED + '\nrepeat 3-6 x1\n') == ['repeat 3-6 x1'] and of(put('"Solo" and "T"')) == ['"Solo" and "T"']                    # printed once, taken away once
    assert of(put('repeat 113-120 x3')) == ['repeat 113-120 x3']                                                                       # an example from the end
    assert of(OFFERED.replace('repeat 3-6 x1', 'repeat 3-6 x4')) == ['repeat 3-6 x4'] and of(put('repeat 3-6')) == ['repeat 3-6']      # changed in place


@pytest.mark.parametrize('sent', [lambda x: x.replace('\n', '\r\n'), lambda x: x.replace('\n', ' \u00a0\n\n'), lambda x: re.sub(r'(?m)^', '> ', x), lambda x: re.sub(r'(?m)^', '\u3000 ', x)])
@pytest.mark.parametrize('put', ['repeat 3-6 x1', '“repeat 3-6 x1”', '"repeat 3-6 x1"', '「repeat 3-6 x1」', '`repeat 3-6  x1`', 'repeat\u00a03-6 x1'])
def test_what_a_telephone_does_to_the_lines_changes_no_answer(sent, put):
    assert answer.filled_in(sent(OFFERED), OFFERED) == [] and answer.filled_in(sent(OFFERED.replace('\n?\n', f'\n{put}\n')), OFFERED) == ['repeat 3-6 x1']


def test_an_offered_line_stands_above_and_the_line_to_fill_in_is_empty():
    q = dict(kind='playing order', image='q1.png', parts=dict(playing_order.parts('How often?', ['There it is.'], ['repeat 6-9 x3'], ['If so.'], whole=True)))
    score, fill = '\n'.join(questions.shown(q, None, {})).split('### Answer')
    assert f'- {questions.COPY}\n\n```text\nrepeat 6-9 x3\n```' in score and '```text\n?\n```' in fill and 'repeat' not in fill
    q['parts'] = playing_order.parts('How often?', [], ['repeat A-B x3']); score, fill = '\n'.join(questions.shown(q, None, {})).split('### Answer')
    assert questions.COPY not in score and '```' not in score and 'repeat A-B x3' in fill


def test_a_copied_line_is_applied_and_other_words_still_go_to_the_model(tmp_path, monkeypatch, capsys):
    q = dict(kind='layout', layout='v:S v:A v:T', systems=1, asked_for='count', note='x', rows=[dict(clef=None, label='', taken=n) for n in 'SAT'], at=[[1, 1]], hints=[['A brace. If so', {1: 'piano'}, '']])
    got = questions.asked_as(q, None, {'v:S v:A v:T': 'L1'}); assert got['copy'] == [] and got['lines'] == ['L1: 1=?, 2=?, 3=?'] and any('staff 2 is piano' in x for x in got['here'])         # a staff left open is taken as it was: no line to copy
    got = questions.asked_as(dict(q, hints=[['All of it. If so', {0: 'S', 1: 'piano', 2: 'piano'}, '']]), None, {'v:S v:A v:T': 'L1'}); assert got['copy'] == ['L1: 1=S, 2=piano, 3=piano']
    md = page(tmp_path, monkeypatch, flags=[flag(uncertain=True)]); asked = []
    monkeypatch.setattr(answer.guide, 'ask', lambda h, m, prompt, *a, **k: asked.append(prompt) or dict(voices=[], renames=[], reading_options=[], settings={}, confirmed=False, unclear=[], forms=[]))
    monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), md.replace('\nL1: 1=?, 2=?, 3=?\n', '\nthe top staff is a flute\n')]); answer.main()
    assert len(asked) >= 1 and 'the top staff is a flute' in asked[0] and '### Question' not in asked[0] and '  the top staff is a flute\n' in capsys.readouterr().out


def test_what_was_filled_in_on_the_page_is_read_as_if_given_alone(tmp_path, monkeypatch, capsys):
    md = page(tmp_path, monkeypatch, flags=[flag(uncertain=True)]).replace('\nL1: 1=?, 2=?, 3=?\n', '\nL1: 1=T1, 2=T2, 3=Bar+B\n')
    got = said(tmp_path, monkeypatch, md); assert got['said'] == ['L1: 1=T1, 2=T2, 3=Bar+B'] and '  L1: 1=T1, 2=T2, 3=Bar+B\n' in capsys.readouterr().out
    (tmp_path / 'answers.json').unlink(); alone = said(tmp_path, monkeypatch, 'L1: 1=T1, 2=T2, 3=Bar+B'); assert alone == got


# ---- the reply is about what stands afterwards
def test_a_voice_the_user_put_on_a_staff_is_not_said_to_be_unmentioned(tmp_path, monkeypatch, capsys):
    said(tmp_path, monkeypatch, 'L1: 1=Solo, 2=?, 3=T', rows=(('S', 'A', 'T'),) * 2); out = capsys.readouterr().out
    assert '  Solo: on the staves you named' in out and '  T: on the staves you named' in out and '  A: as read (not mentioned)' in out and '  S:' not in out and 'settings changed' in out


def test_an_answer_that_says_what_was_read_changes_nothing(tmp_path, monkeypatch, capsys):
    got = said(tmp_path, monkeypatch, 'L1: 1=S, 2=A, 3=T', rows=(('S', 'A', 'T'),) * 2); out = capsys.readouterr().out
    assert got['systems'] and not got['confirmed'] and 'nothing' in out.split('What this answer changes')[1] and 'settings changed' not in out and 'run with --go when this is right' in out
    assert out.count('on the staves you named') == 3 and '(not mentioned)' not in out


def test_a_line_to_copy_stays_in_one_piece_however_long():
    line = 'L1: ' + ', '.join(f'{k}=?' for k in range(1, 20)); held = 'word ' * 9 + '`bar 29 note 3: T, B, piano, piano` ' + 'word ' * 9
    assert questions.laid_out(['```text', line, '```', '- ' + 'word ' * 20])[:3] == ['```text', line, '```'] and len(line) > questions.WIDE
    assert any('`bar 29 note 3: T, B, piano, piano`' in x for x in questions.told_apart(held))


def test_a_line_offered_for_one_system_names_it_and_the_empty_one_holds_for_all():
    q = dict(kind='layout', layout='v:S v:A', systems=2, asked_for='count', note='x', rows=[dict(clef=None, label='', taken=n) for n in 'SA'], at=[[1, 1], [1, 2]], hints=[['A brace. If so', {0: 'piano', 1: 'piano'}, ' p1 s2']])
    got = questions.asked_as(q, None, {'v:S v:A': 'L1'}); assert got['copy'] == ['L1 p1 s2: 1=piano, 2=piano'] and got['lines'] == ['L1: 1=?, 2=?']
    got = questions.asked_as(dict(q, hints=[]), None, {'v:S v:A': 'L1'}); assert got['copy'] == [] and got['lines'] == ['L1: 1=?, 2=?'] and any('every system of layout L1' in x for x in got['filling'])


def test_a_system_left_out_that_stays_out_is_no_change():
    import was_is
    of = lambda *ns: {'systems': {'p4.s1': dict(staves=list(ns))}}
    assert was_is.of_left_out({}, of('skip'), []) == [] and was_is.of_left_out({}, of('S', None), []) == ['the system left out of page 4 (p4.s1): not in the piece -> S, ?']
