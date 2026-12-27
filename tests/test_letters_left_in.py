"""A line that says how to write an answer holds letters for the numbers (bars A-B) and NAME for a name. None of them is in a line offered to be
copied, and an answer that still holds one is not used, and that is told (said.stand_in)."""
import glob, json, os, re, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
import answer, answer_form, names_over, playing_order, questions
from said import NAME_HERE, stand_in, without_stand_ins
from test_names_asked import piece


def heard(tmp_path, monkeypatch, capsys, text, model=None):
    piece(tmp_path); asked = []
    empty = dict(voices=[], renames=[], reading_options=[], settings={}, confirmed=False, unclear=[], forms=[])
    monkeypatch.setattr(answer.guide, 'ask', lambda h, m, prompt, *a, **k: asked.append(prompt) or dict(empty, **(model or {}))); monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), text]); answer.main()
    return json.load(open(tmp_path / 'answers.json')), capsys.readouterr().out, asked


FORMS = [m.group(1) for m in re.finditer(r'(?m)^  (\S.*?)(?: {2,}|$)', answer.FORMS.split('The questions the user')[0]) if re.search(r'\b[A-Z]\b|NAME', m.group(1))]
LINES = ['tempo N', 'tempo quarter = N', 'tempo = N', 'repeat A-B x2', 'repeat 3-6 xN', 'repeat 3-B x2', 'repeat 3-6 x N', 'after bar 3 go back to bar N, stop at bar 5', 'after bar 3 go back to bar 1, stop at bar M', 'after bar 3 go back to bar 1, after bar X go to bar Y',
         'bar 4 is N bars of rest', 'page 1 system 2 has N bars', 'page 1 system 2 is two systems, the first has N staves', 'before bar 4 rest N bars', 'S sings bars 1-2 only the Nth time', 'page P systems 1+2 are one system', 'page 1 systems A+B are one system', 'page 1 systems 1+B are one system',
         'page P system 1 staff 1 is T', 'page 1 system S staff 1 is T', 'page 1 system 1 staff K is T', 'page 1 system 1 staff 1 is NAME', 'page 1 system 1 staff 1 bars 1-2 are NAME', 'page 1 system 1 staff 1 bars 1-M are T',
         'L1: NAME, A, T', 'L1: 1=S+NAME, 2=A, 3=T', 'bar 2: S, NAME, T', '第 P 頁第 1 系統第 1 行是 T', '第 1 頁第 S 系統第 1 行是 T', '第 1 頁第 1 系統第 K 行是 T']


@pytest.mark.parametrize('line', FORMS + LINES)
def test_a_line_with_a_letter_left_in_is_not_used_and_that_is_told(tmp_path, monkeypatch, capsys, line):
    got, out, asked = heard(tmp_path, monkeypatch, capsys, line); x = stand_in(line)
    assert x and not asked and not any(got.get(k) for k in ('systems', 'order', 'rests', 'joins', 'settings', 'notes')) and not got['confirmed']
    assert f'NOT understood: NOT APPLIED: "{line}" {"has NAME where a name belongs" if x == NAME_HERE else f"has the letter {x} where a number is needed"}' in out and ('Rehearsal letters' in out) == (x != NAME_HERE) and 'nothing' in out.split('What this answer changes')[1]


def test_the_forms_the_model_is_given_are_all_looked_at():
    assert len(FORMS) >= 12 and any(NAME_HERE in x for x in FORMS) and '{name}' not in answer.FORMS and '{name}' not in '\n'.join(questions.GENERAL)


def test_the_question_is_still_open_after_a_line_that_was_not_used(tmp_path, monkeypatch, capsys):
    from test_names_asked import flag
    from test_questions_page import page
    md = page(tmp_path, monkeypatch, flags=[flag(uncertain=True)]); monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), 'L1: NAME, A, T\nbar A is N bars of rest']); capsys.readouterr(); answer.main()
    out = capsys.readouterr().out; assert out.count('NOT understood: NOT APPLIED') == 2
    monkeypatch.setattr(sys, 'argv', ['questions.py', str(tmp_path / 'job.json'), '--out', str(tmp_path / 'out')])
    with pytest.raises(SystemExit) as end:
        questions.main()
    assert end.value.code == 3 and '## 1. layout: page 1, system 1' in (tmp_path / 'out' / 'questions.md').read_text()


def test_the_other_lines_are_used(tmp_path, monkeypatch, capsys):
    got, out, asked = heard(tmp_path, monkeypatch, capsys, 'L1: T1, T2, B\npage 1 system 1 staff 1 is NAME')
    assert not asked and got['systems']['p1.s0']['staves'] == ['T1', 'T2', 'B'] and out.count('NOT APPLIED') == 1 and not got['confirmed']


REAL = ['L1: S, A, T', 'L1: S, A, B', 'L1: 1=N, 2=A, 3=T', 'page 1 system 1 staff 1 is N', 'page 1 system 1 staff 2 is A', 'page 1 system 1 staff 1 is S+A', 'page 1 system 1 staff 1 bars 1-2 are B', 'bar 2: S, A, B', 'S sings bars 1-2 only the 2nd time',
        'staff S is sung by the tenors', 'bar 2 swap A', 'bar 2 S set C4', 'bar 1 A drop', 'The name of the top staff is Solo', 'the rest S sings', 'S, A and T are sung', '第 1 頁第 1 系統第 1 行是 T', 'repeat 3-6 x3', 'tempo 72', 'I am in bar 3 a tenor', 'in this bar I rest', 'in every bar Tenors sing', 'after the bar a rest', 'L1: UNNAMED Voice, A, T', 'page 5 systems 1+2 are one system']


@pytest.mark.parametrize('line', REAL + [re.search('`(.*?)`', x).group(1) for x in questions.GENERAL if re.match('- `', x)])
def test_names_of_one_letter_and_the_examples_stay(line):
    assert stand_in(line) is None and without_stand_ins(line) == ([], line)


@pytest.mark.parametrize('name', ['S', 'A', 'T', 'B', 'N', 'K', 'P'])
def test_a_voice_of_one_letter_is_given_to_the_staff(tmp_path, monkeypatch, capsys, name):
    got, out, _ = heard(tmp_path, monkeypatch, capsys, f'page 1 system 1 staff 1 is {name}'); assert got['systems']['p1.s0']['staves'][0].endswith(name) and 'NOT APPLIED' not in out


def test_a_form_of_the_model_with_a_letter_in_it_is_not_used(tmp_path, monkeypatch, capsys):
    got, out, asked = heard(tmp_path, monkeypatch, capsys, 'page one system one: the first staff is somebody else', dict(unclear=['the first staff'], forms=[dict(part=1, form='page 1 system 1 staff 1 is NAME')]))
    assert len(asked) == 2 and not got.get('systems') and 'NOT understood' in out


def test_a_name_left_open_in_answers_json_is_told_and_not_used():
    raw = {'systems': {'p1.s0': {'staves': ['NAME', None]}, 'p1.s1': {'every': 'S+NAME'}, 'p1.s2': {'changes': [{'staff': 0, 'from': 'b1', 'voices': 'NAME'}]}, 'p1.s3': {'staves': ['N', 'NAMED']}}}
    good, bad = answer_form.split(raw); assert list(good['systems']) == ['p1.s3'] and [at[1] for at, _, _ in bad] == ['p1.s0', 'p1.s1', 'p1.s2']


# ---- the page
def copied(md):
    return [x for part in re.findall(r'(?s)### This score\n(.*?)### Answer', md) for block in re.findall(r'(?s)```text\n(.*?)\n```', part) for x in block.split('\n')]


def test_a_line_that_wants_a_name_or_a_number_is_not_offered_whatever_the_question():
    lines = ['repeat 6-9 x3', 'page 1 system 1 staff 2 bars 1-2 are NAME', 'repeat A-B x3', 'L1: 1=?, 2=piano']
    q = dict(kind='playing order', image='q1.png', parts=playing_order.parts('How often?', ['There.'], lines, whole=True)); assert copied('\n'.join(questions.shown(q, None, {}))) == ['repeat 6-9 x3', 'L1: 1=?, 2=piano']
    q['parts'] = playing_order.parts('How often?', ['There.'], lines[1:3], whole=True); assert questions.COPY not in '\n'.join(questions.shown(q, None, {}))


def test_who_else_sings_is_told_as_a_form_and_not_offered():
    import test_names_over as T
    sc = T.score([['S', 'A']]); found = T.find(sc, (0, 1, 10, 'Sopr. / Alto'), (0, 1, 600, 'Alto')); q = names_over.asked(found, *sc[:2])[0]
    p = q['parts']; assert p['copy'] == [] and p['lines'] == ['?'] and any('write two lines: "page 1 system 1 staff 2 bar 1 is S+A" for these notes and "page 1 system 1 staff 1 bar 1 is NAME" for those of staff 1' in x for x in p['filling']) and any('has notes on staff 1 at the same time' in x and 'without the other is not used' in x for x in p['filling'])
