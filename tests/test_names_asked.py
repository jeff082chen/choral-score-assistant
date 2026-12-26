"""The questions that ask for the names of the staves (questions.py: why_asked, open_rows): every staff with what was seen beside it and no
name put forward; and an answer that names only some of them (answer.py, questions.clashes, kept.py)."""
import json, os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, answer_form, kept, names_over, places, questions, run, voices as V  # noqa: E402

COUNT = "3 voice staves of 4 without printed names: assumed [['S'], ['A'], ['T']]"
TEXT = 'text beside the staves read as voice names that cannot be right there: passed over, the staves are named by position'
CLEFS = [['G', 2, 0], ['G', 2, -1], ['F', 4, 0]]


def role(name):
    return questions.role_of(name)


def piece(tmp_path, rows=(('S', 'A', 'T'), ('S', 'A', 'T'), ('S', 'A', 'T', 'B')), flags=(), listed=('S', 'A', 'T', 'B'), labels=('Sop.', '', 'x | y')):
    """a piece of one system a page, as the steps before the questions leave it"""
    import cv2, numpy as np
    work = tmp_path / 'work'; (work / 'pages').mkdir(parents=True, exist_ok=True); fused, vs = [], []
    for p, row in enumerate(rows, 1):
        cv2.imwrite(str(work / 'pages' / f'p-{p:03d}.png'), np.full((900, 1200), 255, np.uint8))
        fused.append(dict(page=p, system=0, ncol=2, lengths=['4', '4'], conflicts=[], staves=[dict(staff=k, top=100 + 120 * k, bottom=140 + 120 * k, spacing=10, bars=[dict(events=[], L='4')] * 2) for k in range(len(row))]))
        staves = [role(n) for n in row]
        vs.append(dict(page=p, system=0, staves=staves, layout_read=questions.layout_key(staves),
                       evidence=dict(staves=[dict(label=labels[k] if k < len(labels) else '', clef=CLEFS[k] if k < 3 else None, lyrics=3) for k in range(len(row))])))
    shapes = places.numbered({places.slot(s): places.shape(s, v['layout_read']) for s, v in zip(fused, vs)}, fused)
    for name, d in (('job.json', dict(pdf='x.pdf', source=dict(kind='pdf'), work='work')), ('work/fused.json', dict(pages=[1], systems=fused)), ('work/staves.json', {}), ('work/' + places.FILE, shapes),
                    ('work/voices.json', dict(voices=list(listed), tempos=[[1, 0, 0, 96]], flags=list(flags), systems=vs)), ('work/questions.json', [])):
        (tmp_path / name).write_text(json.dumps(d))
    return json.load(open(work / 'voices.json')), dict(systems=fused)


def flag(note=COUNT, **more):
    return dict(system=0, page=1, note=note, **more)


def asked(tmp_path, monkeypatch, **kw):
    piece(tmp_path, **kw); monkeypatch.setattr(sys, 'argv', ['questions.py', str(tmp_path / 'job.json'), '--out', str(tmp_path / 'out')])
    with pytest.raises(SystemExit):
        questions.main()
    return ' '.join((tmp_path / 'out' / 'questions.md').read_text().split()), json.load(open(tmp_path / 'work' / 'questions.json'))


def said(tmp_path, monkeypatch, text, model=None, **kw):
    """answers.json after an answer; model: what the model makes of it, where it is asked"""
    if not (tmp_path / 'job.json').exists():
        piece(tmp_path, **kw)
    def ask(*_):
        assert model is not None, 'the model is not to be asked'
        return dict(voices=[], reading_options=[], settings={}, confirmed=False, unclear=[], renames=model)
    monkeypatch.setattr(answer.guide, 'ask', ask); monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), text]); answer.main()
    return json.load(open(tmp_path / 'answers.json'))


def applied(tmp_path, answers):
    """voices.json as voices.py writes it with these answers"""
    p = tmp_path / 'work' / 'voices.json'; v = json.load(open(p)); f = json.load(open(tmp_path / 'work' / 'fused.json')); rows = [x['staves'] for x in v['systems']]
    questions.apply_answers(rows, f['systems'], answers); p.write_text(json.dumps(v)); return v


# ---- the question
@pytest.mark.parametrize('note, uncertain, tendency', [(COUNT, True, 'most often wrong'), (TEXT, False, 'wrong about half of the time')])
def test_every_staff_is_listed_with_what_was_seen_and_no_name(tmp_path, monkeypatch, note, uncertain, tendency):
    md, qs = asked(tmp_path, monkeypatch, flags=[flag(note, **(dict(uncertain=True) if uncertain else {}))]); part = md.split('## 1.')[1]
    assert '- Staff 1: treble clef, printed beside it: Sop. -' in part and '- Staff 2: treble clef with an 8 below, nothing read beside it -' in part and '- Staff 3: bass clef, printed beside it: x' in part
    assert '```text L1: 1=?, 2=?, 3=? ```' in part and 'Taken as' not in part and 'assumed' not in part
    assert 'Without an answer the staves are taken like this: 1 S, 2 A, 3 T.' in part and f'this was {tendency}.' in part and 'no suggestion' in part
    assert 'for one system alone put its page and its number on the page behind "L1"' in part and 'They are: page 1: 1; page 2: 1.' in part         # each system of the layout, and how to answer for one
    assert qs[0]['note'] == note and '{' not in part


def test_a_layout_of_one_system_is_not_offered_system_by_system(tmp_path, monkeypatch):
    md, _ = asked(tmp_path, monkeypatch, rows=(('S', 'A', 'T'), ('S', 'A', 'T', 'B')), flags=[flag(uncertain=True)])
    assert 'need not all be the same' not in md


def test_a_reading_guessed_by_position_keeps_its_names_and_says_it_is_guessed(tmp_path, monkeypatch):
    md, qs = asked(tmp_path, monkeypatch, flags=[flag(f"{questions.BY_POSITION}['S', 'A', 'T'] by position")])
    assert 'Taken as (guessed by position, not read from the page): v:S v:A v:T (layout L1).' in md and '```text L1: 1=?, 2=?, 3=? ```' in md and 'rows' not in qs[0]


def test_the_note_of_voices_py_is_the_one_known_as_a_guess():
    s = dict(page=1, system=0, ncol=1, staves=[dict(bars=[], spacing=10)] * 2); r = dict(label='', kind='', lyrics=3, clef=['G', 2, 0])
    flags = V.assign(dict(systems=[s]), [dict(staves=[dict(r), dict(r)])])[2]
    assert [questions.why_asked(f) for f in flags] == ['guess']


# ---- the answer
def test_the_line_filled_in_is_read_without_the_model(tmp_path, monkeypatch):
    got = said(tmp_path, monkeypatch, 'L1: 1=T1, 2=T2, 3=Bar+B')
    assert got['systems'] == {f'p{p}.s0': dict(staves=['T1', 'T2', 'Bar+B'], every='v:S v:A v:T') for p in (1, 2)}


@pytest.mark.parametrize('text', ['L1: 1=T, 2=?, 3=B', 'L1: 1=T, 2=, 3=B', 'L1: 1=T, 3=B', 'L1: 3=B, 1=T', 'L1: T, ?, B', 'L1: T, , B', 'L1：1=T、2=？、3=B'])
def test_a_staff_left_open_stays_and_is_said_so(tmp_path, monkeypatch, capsys, text):
    got = said(tmp_path, monkeypatch, text)
    assert got['systems']['p1.s0'] == dict(staves=['T', None, 'B'], every='v:S v:A v:T', blank=[1]) and not got['unclear']
    out = capsys.readouterr().out
    assert '-> T | A | B' in out and 'staff 2: not named in the answer, it stays as it was taken: A' in out and out.count('not named in the answer') == 1
    assert answer_form.split(got)[1] == []                                 # and is a form the program reads


def test_a_comma_at_the_end_is_no_staff(tmp_path, monkeypatch):
    assert said(tmp_path, monkeypatch, 'L1: T, Bar, B,')['systems']['p1.s0']['staves'] == ['T', 'Bar', 'B']


def test_a_line_copied_and_not_filled_in_changes_nothing(tmp_path, monkeypatch, capsys):
    got = said(tmp_path, monkeypatch, 'L1: 1=?, 2=?, 3=?')
    assert not got.get('systems') and not got['unclear'] and 'no staff is named in the answer, all stay as they were taken: S | A | T' in capsys.readouterr().out


@pytest.mark.parametrize('text', ['L1: 1=T, 4=B', 'L1: 1=T, 1=B'])
def test_a_staff_that_is_not_there_or_named_twice_is_not_taken(tmp_path, monkeypatch, text):
    voices, _ = piece(tmp_path)
    assert answer.written_out(text, voices) == ([], text)


@pytest.mark.parametrize('text', ['L1: 1=T, 2=Bar, 3=B; L1 p2 s1: 1=Bar', 'L1 p2 s1: 1=Bar; L1: 1=T, 2=Bar, 3=B'])
def test_one_system_can_be_answered_otherwise_in_any_order(tmp_path, monkeypatch, capsys, text):
    got = said(tmp_path, monkeypatch, text)['systems']
    assert got['p1.s0']['staves'] == ['T', 'Bar', 'B'] and got['p2.s0'] == dict(staves=['Bar', 'Bar', 'B'])
    out = capsys.readouterr().out; assert 'staff 3: T -> B' in out and 'not named' not in out       # the other line names it


def test_an_earlier_answer_stands_where_a_later_one_leaves_a_staff_open(tmp_path, monkeypatch):
    said(tmp_path, monkeypatch, 'L1: 1=T, 2=Bar, 3=B')
    applied(tmp_path, json.load(open(tmp_path / 'answers.json')))
    assert said(tmp_path, monkeypatch, 'L1: 1=T1')['systems']['p1.s0'] == dict(staves=['T1', 'Bar', 'B'], every='v:S v:A v:T', blank=[1, 2])


def test_a_staff_named_later_on_its_own_is_not_open_any_more(tmp_path, monkeypatch):
    said(tmp_path, monkeypatch, 'L1: 1=T')
    assert said(tmp_path, monkeypatch, 'page 1 system 1 staff 2 is Bar')['systems']['p1.s0'] == dict(staves=['T', 'Bar', None], blank=[2])


def test_in_the_user_s_own_words_what_they_say_nothing_of_is_said_too(tmp_path, monkeypatch, capsys):
    model = [dict(layout='L1', staves_now='', names=['S', 'A', 'B'], pages='', systems='')]
    got = said(tmp_path, monkeypatch, '三行的系統，第一行是女高音，第三行是男低音', model)
    assert got['systems']['p1.s0'] == dict(staves=['S', 'A', 'B'], every='v:S v:A v:T', blank=[1])
    assert 'staff 2: not named in the answer, it stays as it was taken: A' in capsys.readouterr().out


# ---- a system that contradicts itself
def partly(tmp_path, staves, blank, **kw):
    piece(tmp_path, **kw); look(tmp_path, {}); a = dict(systems={'p1.s0': dict(staves=staves, **(dict(blank=blank) if blank else {}))}); return a, applied(tmp_path, a)


@pytest.mark.parametrize('staves, blank, says', [
    (['A', None, 'T'], [1], 'A is on staves 1 and 2; S of the voices of the piece has no staff. Taken as: 1 A, 2 A (not named in your answer), 3 T'),
    (['S', 'A', None], [2], None),         # three staves for S A T B: B had none before the answer either
    (['S', 'T2', None], [2], 'A of the voices of the piece has no staff. Taken as: 1 S, 2 T2, 3 T (not named in your answer)'),
    (['S', None, 'T+B'], [1], None), (['S1', None, 'T+B'], [1], None),
    (['A', 'A', 'T'], [], None)])          # all of it said by the user: as before
def test_what_a_partly_named_system_contradicts_itself_in(tmp_path, staves, blank, says):
    a, v = partly(tmp_path, staves, blank)
    assert questions.clashes(a, v) == ([f'page 1 system 1: {says}'] if says else [])


def test_a_voice_that_is_nowhere_since_the_answer_is_still_one_of_the_piece(tmp_path):
    a, v = partly(tmp_path, ['S', 'T', None], [2], rows=(('S', 'A', 'B'),), listed=('S', 'T', 'B')); v['systems'][0]['layout_read'] = 'v:S v:A v:B'
    assert questions.clashes(a, v) == ['page 1 system 1: A of the voices of the piece has no staff. Taken as: 1 S, 2 T, 3 B (not named in your answer)']


def look(tmp_path, a, **kw):
    return kept.check(str(tmp_path), '1-3', a, kw.pop('go', False), kw.pop('answered', False), **kw)


def test_the_run_stops_for_it_once_also_with_go(tmp_path):
    a, _ = partly(tmp_path, ['A', None, 'T'], [1])
    yes, told = look(tmp_path, a, go=True)
    assert not yes and any('A is on staves 1 and 2' in x for x in told) and any('contradicts itself' in x for x in told)
    assert look(tmp_path, a, go=True) == (True, []) and look(tmp_path, a, go=True) == (True, [])
    assert look(tmp_path, dict(a, confirmed=True)) == (True, [])


def test_once_shown_a_yes_lets_it_pass_and_another_answer_stops_again(tmp_path):
    a, _ = partly(tmp_path, ['A', None, 'T'], [1])
    assert not look(tmp_path, a, answered=True)[0]
    assert look(tmp_path, dict(a, confirmed=True), answered=True) == (True, [])
    b = dict(systems={'p1.s0': dict(staves=['T', None, None], blank=[1, 2])}); applied(tmp_path, b)
    assert not look(tmp_path, b, go=True)[0]


def test_staves_left_open_without_a_contradiction_do_not_stop(tmp_path):
    a, _ = partly(tmp_path, ['S', None, 'T+B'], [1])
    assert look(tmp_path, a, go=True) == (True, [])


def test_the_report_names_each_staff_left_open(tmp_path):
    a, v = partly(tmp_path, ['S', None, 'T+B'], [1]); a['systems']['p2.s0'] = dict(staves=['S', None, 'T+B'], blank=[1])
    assert questions.blanks_said(a, v) == ['page 1 system 1, page 2 system 1: staff 2 was not named in your answer, it stays as it was taken: A']
    assert questions.blanks_said(dict(systems={'p1.s0': dict(staves=['S', None, 'T'])}), v) == []


# ---- answers of the form before
def test_an_answer_of_the_form_before_is_read_as_before(tmp_path):
    old = dict(systems={'p1.s0': dict(staves=['A', None, 'T']), 'p2.s0': dict(staves=['T', 'Bar', 'B'], every='v:S v:A v:T')})
    assert answer_form.split(old) == (old, [])
    piece(tmp_path); look(tmp_path, {}); v = applied(tmp_path, old)
    assert [questions.now_named(x) for x in v['systems'][0]['staves']] == ['A', 'A', 'T'] and [questions.now_named(x) for x in v['systems'][1]['staves']] == ['T', 'Bar', 'B']
    assert questions.clashes(old, v) == [] and look(tmp_path, old, go=True) == (True, [])
    odd = dict(layouts={'v:S v:A v:T': ['T', 'Bar', 'B']}, systems={'p1.s0': dict(staves=['S'], blank='2')})
    assert [x[0] for x in answer_form.split(odd)[1]] == [('layouts', 'v:S v:A v:T'), ('systems', 'p1.s0')]


def test_the_report_of_a_run_lists_them_and_says_nothing_where_there_are_none(tmp_path):
    from test_run_report import _piece as reported
    reported(tmp_path); p = tmp_path / 'work' / 'voices.json'; v = json.load(open(p)); f = tmp_path / 'answers.json'
    v['systems'] = [dict(x, page=n, system=0) for n, x in enumerate(v['systems'], 1)]; p.write_text(json.dumps(v)); s = v['systems'][0]
    f.write_text(json.dumps(dict(systems={places.slot(s): dict(staves=[None] * len(s['staves']), blank=[0])}))); run.report(str(tmp_path))
    text = (tmp_path / 'out' / 'report.md').read_text()
    assert '## Staves you did not name' in text and f'staff 1 was not named in your answer, it stays as it was taken: {questions.now_named(s["staves"][0])}' in text
    f.write_text('{}'); run.report(str(tmp_path)); assert 'did not name' not in (tmp_path / 'out' / 'report.md').read_text()


# ---- names of two words
def of(body, n, own=()):
    return answer.rows_named(body, n, own)


@pytest.mark.parametrize('name', ['Tenor Solo', 'S Solo', 'A Solo 1', 'Solo', 'Bass II', 'Tenor 1', 'double bass', 'Ensemble Women', 'Men', 'Tenor', 'cello', 'piano', 'skip', 'S+A'])
def test_one_name_is_one_staff_in_the_table_and_in_a_line(name):
    assert of(name, 1) == ([name], None) and of(f'1={name}', 1) == ([name], None) and of(f'1=S 2={name} 3=B', 3) == (['S', name, 'B'], None)


@pytest.mark.parametrize('body, n', [('S A T B', 4), ('Tenor Bass', 2), ('S A piano piano', 4), ('Solo S A T B piano piano', 7), ('S+A T+B', 2), ('S ? B', 3)])
def test_names_without_commas_are_one_for_each_staff(body, n):
    assert of(body, n) == ([None if x == '?' else x for x in body.split()], None)


@pytest.mark.parametrize('body, n', [('S A', 1), ('the tenor', 1), ('the tenor', 2), ('S A T', 4), ('Tenor Solo', 3), ('Bass II', 2), ('1=S, A', 2), ('1=S 1=A', 2), ('S wrong', 2)])
def test_what_is_neither_is_left_to_the_model(body, n):
    assert of(body, n) == (None, None)


def test_a_name_of_the_piece_is_known():
    assert of('Coro grande', 1) == (None, None) and of('Coro grande', 1, {'Coro grande'}) == (['Coro grande'], None)


@pytest.mark.parametrize('line', ['L1: Tenor Solo', 'L1: 1=Tenor Solo', 'L1:\nTenor Solo'])
def test_a_layout_of_one_staff_takes_a_name_of_two_words_without_the_model(tmp_path, monkeypatch, capsys, line):
    piece(tmp_path, rows=(('S',), ('S', 'A')), listed=('S', 'A'))
    got = said(tmp_path, monkeypatch, line)
    assert got['systems']['p1.s0']['staves'] == ['Tenor Solo'] and 'staff 1: S -> Tenor Solo' in capsys.readouterr().out


def test_two_readings_are_told_and_none_is_taken(tmp_path, monkeypatch, capsys):
    piece(tmp_path, rows=(('S', 'A'),), listed=('S', 'A'))
    got = said(tmp_path, monkeypatch, 'L1: Tenor Solo'); out = capsys.readouterr().out
    assert not got.get('systems') and not got['confirmed'] and len(got['unclear']) == 1
    assert '"L1: Tenor, Solo"' in out and '"L1: 1=Tenor Solo"' in out and 'NOT APPLIED' in out
    assert said(tmp_path, monkeypatch, 'L1: Tenor, Solo')['systems']['p1.s0']['staves'] == ['T', 'Solo']
    assert said(tmp_path, monkeypatch, 'L1: 1=Tenor Solo')['systems']['p1.s0'] == dict(staves=['Tenor Solo', 'Solo'], every='v:S v:A', blank=[1])


@pytest.mark.parametrize('text', ['L1:\nT\nTenor Solo\nB', 'L1: T\nTenor Solo\nB', 'L1:\n1=T\n2=Tenor Solo\n3=B', 'L1: T,\nTenor Solo,\nB\nL2: S, A, T, B'])
def test_a_new_line_stands_between_staves_like_a_comma(tmp_path, monkeypatch, text):
    assert said(tmp_path, monkeypatch, text)['systems']['p1.s0']['staves'] == ['T', 'Tenor Solo', 'B']


def test_a_line_about_something_else_is_no_staff():
    assert answer.on_one_line('L1: S, A\ntempo 80\nL2: S\nA\nT\nyes', {'L1': 3, 'L2': 3}) == 'L1: S, A\ntempo 80\nL2: S, A, T\nyes'
    assert answer.on_one_line('L1: S, A, T\nB', {'L1': 3}) == 'L1: S, A, T\nB'
    assert answer.on_one_line('L1: S\nthat is all\nA\nT', {'L1': 3}) == 'L1: S\nthat is all\nA\nT'


def test_the_reply_goes_through_every_staff_also_where_the_model_read_it(tmp_path, monkeypatch, capsys):
    said(tmp_path, monkeypatch, '三行的系統是女高音、男高音、男高音', [dict(layout='L1', staves_now='', names=['S', 'T1', 'T'], pages='', systems='')])
    out = capsys.readouterr().out
    assert 'staff 1: S, as before' in out and 'staff 2: A -> T1' in out and 'staff 3: T, as before' in out


# ---- what was so before the answer, and one system said on its own
def test_a_contradiction_from_before_the_answer_is_told_and_does_not_stop(tmp_path, monkeypatch, capsys):
    a, v = partly(tmp_path, ['S', 'A', None], [2])
    assert questions.clashes(a, v) == [] and look(tmp_path, a, go=True) == (True, [])
    assert questions.clashes(a, v, stood=True) == ['page 1 system 1: B of the voices of the piece has no staff. Taken as: 1 S, 2 A, 3 T (not named in your answer)']
    said(tmp_path, monkeypatch, 'L1: 1=S, 2=A'); out = capsys.readouterr().out
    assert 'B of the voices of the piece has no staff' in out and 'was so before the answer too: the run does not stop' in out and 'came with the answer' not in out


def test_the_reply_says_what_the_run_will_stop_for(tmp_path, monkeypatch, capsys):
    said(tmp_path, monkeypatch, 'L1: 1=A'); out = capsys.readouterr().out
    assert 'page 1 system 1, page 2 system 1: A is on staves 1 and 2; S of the voices of the piece has no staff' in out and 'the run stops for it once' in out
    assert 'page 1 system 1, page 2 system 1: B of the voices of the piece has no staff' in out


def test_a_voice_twice_before_is_new_where_it_is_on_another_staff(tmp_path):
    a, v = partly(tmp_path, ['T', None, None], [1, 2], rows=(('S', 'S', 'T'),), listed=('S', 'T'))
    assert questions.clashes(a, v) == ['page 1 system 1: T is on staves 1 and 3. Taken as: 1 T, 2 S (not named in your answer), 3 T (not named in your answer)']
    a, v = partly(tmp_path, [None, None, 'S'], [0, 1], rows=(('S', 'S', 'T'),), listed=('S', 'T'))
    assert questions.clashes(a, v)[0].startswith('page 1 system 1: S is on staves 1 and 2 and 3; T of')
    a, v = partly(tmp_path, [None, None, 'B'], [0, 1], rows=(('S', 'S', 'T'),), listed=('S', 'T', 'B'))
    assert 'S is on' not in questions.clashes(a, v)[0] and 'S is on staves 1 and 2' in questions.clashes(a, v, stood=True)[0]


def test_a_voice_the_answer_brought_is_missed_in_another_system(tmp_path):
    a, _ = partly(tmp_path, ['S', None, 'Solo'], [1]); a['systems']['p2.s0'] = dict(staves=['S', None, 'T'], blank=[1]); v = applied(tmp_path, a)
    assert any(x.startswith('page 2 system 1: Solo of the voices') for x in questions.clashes(a, v))


def test_how_the_pages_were_read_is_not_known_everything_stops(tmp_path):
    a, v = partly(tmp_path, ['S', 'A', None], [2]); v['systems'][0].pop('layout_read')
    assert len(questions.clashes(a, v)) == 1 and questions.clashes(a, v, stood=True) == []


@pytest.mark.parametrize('text', ['L1: T, Bar, B; L1 p2 s1: Bar, T, B', 'L1 p2 s1: Bar, T, B; L1: T, Bar, B'])
def test_the_reply_says_which_line_holds(tmp_path, monkeypatch, capsys, text):
    got = said(tmp_path, monkeypatch, text)['systems']; out = capsys.readouterr().out
    assert got['p1.s0']['staves'] == ['T', 'Bar', 'B'] and got['p2.s0']['staves'] == ['Bar', 'T', 'B']
    assert '(1 of its 2 systems; EXCEPT page 2 system 1, see below) -> T | Bar | B' in out and '"L1 p2 s1: Bar, T, B" is used for page 2 system 1; other lines' in out
    assert 'page 2 system 1, with all lines about it -> Bar | T | B\n    staff 1: S -> Bar, by "L1 p2 s1: Bar, T, B", which holds over "L1: T, Bar, B"' in out


@pytest.mark.parametrize('first, second, one, other', [
    ('L1: T, Bar, B', 'L1: S, Bar, B', '"L1: T, Bar, B"', '"L1: S, Bar, B"'), ('L1 p2 s1: T, Bar, B', 'L1 p2: S, Bar, B', '"L1 p2 s1: T, Bar, B"', '"L1 p2: S, Bar, B"'),
    ('page 1 system 1 staff 2 is T2', 'page 1 system 1 staff 2 is Bar', '"page 1 system 1 staff 2: T2"', '"page 1 system 1 staff 2: Bar"'),
    ('L1 p1-2 s1: T, Bar, B', 'L1 p2-3: S, Bar, B', '"L1 p1-2 s1: T, Bar, B"', '"L1 p2-3: S, Bar, B"')])
def test_two_lines_about_the_same_place_that_differ_are_put_to_the_user(tmp_path, monkeypatch, capsys, first, second, one, other):
    rows = (('S', 'A', 'T'),) * 3
    for n, text in enumerate((f'{first}; {second}', f'{second}; {first}')):
        d = tmp_path / str(n); d.mkdir(); got = said(d, monkeypatch, text, rows=rows); out = capsys.readouterr().out
        assert not got.get('systems') and not got['confirmed'] and len(got['unclear']) == 1 and one in got['unclear'][0] and other in got['unclear'][0] and ' -> ' not in out.split('before -> now')[0]


def test_two_lines_at_odds_leave_the_rest_of_the_answer_and_what_was_there(tmp_path, monkeypatch, capsys):
    said(tmp_path, monkeypatch, 'L1: T1, Bar, B'); got = said(tmp_path, monkeypatch, 'L1: T, Bar, B; L1: S, Bar, B; L2: S1, A, T, B; page 1 system 1 staff 3 is B2; page 2 system 1 staff 1 is T; page 2 system 1 staff 1 is A')
    assert [got['systems'][f'p{p}.s0']['staves'] for p in (1, 2, 3)] == [['T1', 'Bar', 'B2'], ['T1', 'Bar', 'B'], ['S1', 'A', 'T', 'B']] and len(got['unclear']) == 2


@pytest.mark.parametrize('text', ['L1: T, Bar, B; L1: T, Bar, B', 'L1: 1=T, 2=Bar; L1: 3=B, 2=Bar', 'L1: 1=T, 2=Bar; L1: 3=B'])
def test_two_lines_about_the_same_place_that_agree_are_both_taken(tmp_path, monkeypatch, text):
    got = said(tmp_path, monkeypatch, text); assert got['systems']['p1.s0']['staves'] == ['T', 'Bar', 'B'] and 'blank' not in got['systems']['p1.s0'] and not got['unclear']


def test_a_line_about_a_page_holds_over_the_layout_and_one_about_a_system_over_the_page(tmp_path, monkeypatch, capsys):
    piece(tmp_path, rows=(('S', 'A', 'T'),) * 3)
    got = said(tmp_path, monkeypatch, 'L1 p2 s1: Bar, T1, B; L1 p2-3: S, T, B; L1: T, Bar, B')['systems']; out = capsys.readouterr().out
    assert [got[f'p{p}.s0']['staves'] for p in (1, 2, 3)] == [['T', 'Bar', 'B'], ['Bar', 'T1', 'B'], ['S', 'T', 'B']]
    assert '"L1 p2-3: S, T, B" is used for page 3 system 1, and NOT for page 2 system 1; other lines' in out


def test_a_line_wholly_laid_over_is_said_not_to_be_used(tmp_path, monkeypatch, capsys):
    for text in ('L1 p2 s1: 2=T1; page 2 system 1 staff 2 is T2', 'page 2 system 1 staff 2 is T2; L1 p2 s1: 2=T1'):
        said(tmp_path, monkeypatch, text); out = capsys.readouterr().out
        assert '"L1 p2 s1: ?, T1, ?" is NOT USED, because every staff it names is named by "page 2 system 1 staff 2: T2"' in out and out.count('T1') == 2


def test_lines_about_different_systems_hold_over_nothing(tmp_path, monkeypatch, capsys):
    said(tmp_path, monkeypatch, 'L1 p1 s1: T, Bar, B; L1 p2 s1: Bar, T, B; L2: S, A, T, B'); out = capsys.readouterr().out; assert 'holds over' not in out and 'EXCEPT' not in out and 'see below' not in out


def test_a_line_that_names_nothing_holds_over_nothing(tmp_path, monkeypatch, capsys):
    said(tmp_path, monkeypatch, 'L1: T, Bar, B; L1 p2 s1: 1=?, 2=?, 3=?'); out = capsys.readouterr().out; assert 'holds over' not in out and 'EXCEPT' not in out and 'see below' not in out


def test_the_report_tells_what_was_so_before(tmp_path):
    from test_run_report import _piece as reported
    reported(tmp_path); p = tmp_path / 'work' / 'voices.json'; v = json.load(open(p)); v['voices'].append('Mz')
    v['systems'] = [dict(x, page=n, system=0, layout_read=questions.layout_key(x['staves'])) for n, x in enumerate(v['systems'], 1)]; p.write_text(json.dumps(v)); s = v['systems'][0]
    (tmp_path / 'answers.json').write_text(json.dumps(dict(systems={places.slot(s): dict(staves=[None] * len(s['staves']), blank=[0])}))); run.report(str(tmp_path))
    text = (tmp_path / 'out' / 'report.md').read_text()
    assert 'Mz of the voices of the piece has no staff' in text and 'This was so before your answer too' in text


# ---- one staff, one system, every system: the more certain the place, the later it is laid down; and the reply tells what is there
ONE, SYS, ALL = 'page 2 system 1 staff 2 is T2', 'L1 p2 s1: Bar, T1, B', 'L1: T, Bar, B'


@pytest.mark.parametrize('text', ['; '.join(x) for x in __import__('itertools').permutations((ONE, SYS, ALL))])
def test_what_is_said_of_one_staff_holds_over_its_system_and_its_layout(tmp_path, monkeypatch, capsys, text):
    got = said(tmp_path, monkeypatch, text)['systems']; out = capsys.readouterr().out
    assert got == {'p1.s0': dict(staves=['T', 'Bar', 'B'], every='v:S v:A v:T'), 'p2.s0': dict(staves=['Bar', 'T2', 'B'])}
    assert '(1 of its 2 systems; EXCEPT page 2 system 1, see below) -> T | Bar | B\n' in out and '"L1 p2 s1: Bar, T1, B" is used for page 2 system 1 EXCEPT staff 2; other lines' in out
    assert 'page 2 system 1, with all lines about it -> Bar | T2 | B\n' in out and 'staff 2: A -> T2, by "page 2 system 1 staff 2: T2", which holds over "L1: T, Bar, B" and "L1 p2 s1: Bar, T1, B"' in out


def test_one_staff_holds_over_what_the_model_makes_of_the_rest(tmp_path, monkeypatch, capsys):
    got = said(tmp_path, monkeypatch, 'page 1 system 1 staff 2 is T2. 三行的系統是男高音、男中音、男低音', [dict(layout='L1', staves_now='', names=['T', 'Bar', 'B'], pages='', systems='')])
    assert got['systems']['p1.s0']['staves'] == ['T', 'T2', 'B'] and got['systems']['p2.s0']['staves'] == ['T', 'Bar', 'B']


def test_a_staff_another_line_names_is_not_open(tmp_path, monkeypatch, capsys):
    got = said(tmp_path, monkeypatch, 'L1: 1=T; page 1 system 1 staff 3 is B')['systems']; out = capsys.readouterr().out
    assert got['p1.s0'] == dict(staves=['T', None, 'B'], blank=[1]) and got['p2.s0'] == dict(staves=['T', None, None], every='v:S v:A v:T', blank=[1, 2])
    assert '(1 of its 2 systems; EXCEPT page 1 system 1, see below) -> T | A | T' in out and 'staff 3: T -> B, by "page 1 system 1 staff 3: B"' in out


def test_a_name_the_model_repeats_does_not_undo_another_line(tmp_path, monkeypatch):
    voices, fused = piece(tmp_path); out = {}
    lines = answer.lines_of([dict(layout='L1', names=['T', 'Bar', 'B'], pages='', systems=''), dict(layout='L1', names=['Bar', 'A', 'B'], pages='2', systems='', unnamed=[1])], [], fused, voices)
    answer.lay_down(lines, {}, fused, voices, out); assert out['systems']['p2.s0'] == dict(staves=['Bar', 'Bar', 'B'])


def test_a_line_that_names_nothing_beside_one_that_does_tells_what_is_there(tmp_path, monkeypatch, capsys):
    said(tmp_path, monkeypatch, 'L1: 1=?, 2=?, 3=?; page 1 system 1 staff 2 is T2'); out = capsys.readouterr().out
    assert 'no staff is named in this line, it changes nothing' in out and 'staff 2 -> T2' in out


def test_a_part_of_a_line_is_checked_against_the_names_said_with_it(tmp_path, monkeypatch, capsys):
    piece(tmp_path); p = tmp_path / 'work' / 'fused.json'; f = json.load(open(p))
    for s in f['systems']:
        for x in s['staves']:
            x['bars'] = [dict(events=[dict(onset='0', dur='4', rest=False, pitches=[['C', 0, 4]], ties=[], voice='1', heads=1)], adopted='homr', h=[], a=None, L='4', status='agree', source='both') for _ in range(2)]
    p.write_text(json.dumps(f))
    got = said(tmp_path, monkeypatch, 'L1: T, Bar, B; page 1 system 1 staff 1 bars 1-2 are Bar')
    assert 'changes' not in got['systems']['p1.s0'] and any('Bar has notes on staff 2' in x for x in got['unclear'])


def test_a_line_about_bars_that_another_holds_over_is_told_so(tmp_path, monkeypatch, capsys):
    said(tmp_path, monkeypatch, 'page 1 system 1 staff 1 bars 1-2 are Mz; page 1 system 1 staff 1 bar 2 is Ct; bar 3: Bar, T1, T2; bar 4: S, T1, T2'); out = capsys.readouterr().out
    assert 'bars 1-2 -> Mz: only in part, "page 1 system 1 staff 1 bar 2 -> Ct", which is about less, holds over it' in out and 'bar 2 -> Ct\n' in out
    assert '-> Bar | T1 | T2: only in part' in out and '-> S | T1 | T2\n' in out


WIDE, IN, PART = 'page 1 system 1 staff 1 bars 1-4 are Mz', 'page 1 system 1 staff 1 bars 2-3 are Ct', 'page 2 system 1 staff 1 bars 3-5 are Ct'
ROWS = dict(rows=(('S', 'A', 'T'),) * 3)


def sung(tmp_path, got, k=0):
    """who sings staff k in every bar, with the stored answer applied"""
    return [questions.now_named(questions.role_at(v['staves'][k], c)) for v in applied(tmp_path, got)['systems'] for c in range(2)]


@pytest.mark.parametrize('text', [f'{WIDE}; {IN}', f'{IN}; {WIDE}'])
def test_the_line_about_fewer_bars_holds_whichever_was_written_first(tmp_path, monkeypatch, capsys, text):
    got = said(tmp_path, monkeypatch, text, **ROWS); out = capsys.readouterr().out
    assert not got['unclear'] and sung(tmp_path, got) == ['Mz', 'Ct', 'Ct', 'Mz', 'S', 'S']
    assert 'bars 1-4 -> Mz: only in part, "page 1 system 1 staff 1 bars 2-3 -> Ct", which is about less, holds over it' in out and 'bars 2-3 -> Ct\n' in out


@pytest.mark.parametrize('one, two', [(WIDE, PART), (WIDE, WIDE.replace('Mz', 'Ct')), ('bar 1: Mz, A, T', 'bar 1: Ct, A, T'), ('bar 1: Mz, A, T', 'page 1 system 1 staff 1 bars 2-3 are Ct')])
def test_two_lines_that_share_some_bars_and_differ_are_put_to_the_user(tmp_path, monkeypatch, one, two):
    for n, text in enumerate((f'{one}; {two}', f'{two}; {one}')):
        d = tmp_path / str(n); d.mkdir(); got = said(d, monkeypatch, text, **ROWS)
        assert not got.get('systems') and not got['confirmed'] and len(got['unclear']) == 1 and 'Neither is used' in got['unclear'][0] and 'Mz' in got['unclear'][0] and 'Ct' in got['unclear'][0]


def test_lines_that_are_not_used_are_not_told_as_understood(tmp_path, monkeypatch, capsys):
    said(tmp_path, monkeypatch, f'{WIDE}; {PART}; page 1 system 1 staff 2 bar 2 is Bar', **ROWS); understood = capsys.readouterr().out.split('NOT understood')[0]
    assert 'staff 2 bar 2 -> Bar' in understood and '-> Mz' not in understood and '-> Ct' not in understood


def test_lines_at_odds_about_bars_leave_the_other_lines_and_what_was_there(tmp_path, monkeypatch):
    said(tmp_path, monkeypatch, 'page 1 system 1 staff 1 bars 1-2 are S1', **ROWS); got = said(tmp_path, monkeypatch, f'{WIDE}; {PART}; page 1 system 1 staff 2 bar 2 is Bar; page 1 system 1 staff 3: B')
    assert len(got['unclear']) == 1 and sung(tmp_path, got) == ['S1', 'S1', 'S', 'S', 'S', 'S'] and sung(tmp_path, got, 1)[:2] == ['A', 'Bar'] and sung(tmp_path, got, 2)[0] == 'B'


@pytest.mark.parametrize('two', [PART.replace('Ct', 'Mz'), PART.replace('page 2', 'page 3').replace('3-5', '5-6')])
def test_lines_about_bars_that_agree_or_do_not_meet_are_both_taken(tmp_path, monkeypatch, two):
    got = said(tmp_path, monkeypatch, f'{WIDE}; {two}', **ROWS); assert not got['unclear'] and sung(tmp_path, got)[:4] == ['Mz'] * 4 and sung(tmp_path, got)[4] != 'S'


def test_a_line_that_begins_inside_a_bar_lies_inside_the_one_about_the_bar(tmp_path):
    line = lambda *b: places.Told('x', bars=[b]); whole, half, cross = line(0, 0, 0, 1, 'Mz', 0), line(0, 0, 0, 1, 'Ct', 2), line(0, 0, 0, 0, 'S', 1)
    assert (answer.overlap(half, whole), answer.overlap(whole, half), answer.overlap(half, line(0, 0, 0, 0, 'S', 0)), answer.overlap(cross, half)) == ('inside', 'around', 'odds', 'odds')
    assert answer.overlap(line(0, 0, 0, 0, 'S', 0), line(0, 0, 1, 1, 'A', 0)) is None


def test_a_line_that_goes_on_in_the_next_system_is_checked_there_too(tmp_path, monkeypatch, capsys):
    said(tmp_path, monkeypatch, f'{WIDE}; page 2 system 1 staff 1 bar 4 is Ct', **ROWS); out = capsys.readouterr().out
    assert 'bars 1-4 -> Mz: only in part, "page 2 system 1 staff 1 bar 4 -> Ct"' in out


LINES = [ALL, 'L1: 1=T1, 3=B', SYS, 'L1 p1: S, T, B', 'L1 p2 s1: 2=T', ONE, 'page 1 system 1 staff 2 is Mz', 'page 2 system 1 staff 2 is Ct', 'L1: 1=?, 2=?, 3=?']


@pytest.mark.parametrize('pair', list(__import__('itertools').permutations(LINES, 2)), ids=' / '.join)
def test_every_line_of_the_reply_is_what_the_answer_came_to(tmp_path, monkeypatch, capsys, pair):
    """whatever was written: each "staff N: was -> is" of the reply against the staves with the stored answer applied"""
    import re
    voices, _ = piece(tmp_path); before = [[questions.now_named(x) for x in v['staves']] for v in voices['systems']]
    got = said(tmp_path, monkeypatch, '; '.join(pair)); out = capsys.readouterr().out
    after = [[questions.now_named(x) for x in v['staves']] for v in applied(tmp_path, got)['systems']]
    scope, seen = [], 0
    for line in out.split('\n'):
        head = re.match(r'  layout L1 .*?\((every system|page [^;]*?|\d of its \d systems)(?:: \d)?(?:; EXCEPT (.*?), see below)?\) -> (.*)', line); both = re.match(r'  page (\d) system 1, with all lines about it -> (.*)', line); one = re.fullmatch(r'  page (\d) system 1 staff (\d) -> (\S+)', line); row = re.match(r'    staff (\d)(?: \((.*?)\))?: (.*)', line)
        if head:
            scope = [int(p) - 1 for p in re.findall(r'page (\d)', head.group(1))] or [i for i in (0, 1) if f'page {i + 1}' not in (head.group(2) or '')]
            assert not head.group(1)[0].isdigit() or int(head.group(1)[0]) == len(scope)
            for i in scope:
                assert all(n in cell.split(' / ') for n, cell in zip(after[i], head.group(3).split(' | ')))
        elif both:
            scope = [int(both.group(1)) - 1]; assert after[scope[0]] == both.group(2).split(' | ')
        elif one:
            seen += 1; assert after[int(one.group(1)) - 1][int(one.group(2)) - 1] == one.group(3)
        elif row:
            k = int(row.group(1)) - 1; what = row.group(3).partition(', by "')[0]; seen += 1
            for i in [int(p) - 1 for p in re.findall(r'page (\d)', row.group(2))] if row.group(2) else scope:
                was, _, now = what.partition(' -> ')
                assert (was, now) == (before[i][k], after[i][k]) if now else what in (f'{after[i][k]}, as before', f'not named in the answer, it stays as it was taken: {after[i][k]}') and before[i][k] == after[i][k]
        elif 'is used for' in line:
            m = re.match(r'  "L1(?: p\d)?(?: s1)?: (.*?)" is used for (.*?)(?:, and NOT.*)?; other', line); names = m.group(1).split(', '); seen += 1
            for i, ks in re.findall(r'page (\d) system 1(?: EXCEPT sta(?:ff|ves) ([\d, ]*\d))?', m.group(2)):
                assert all(n == '?' or str(k + 1) in ks or after[int(i) - 1][k] == n for k, n in enumerate(names)) and '2' * ('EXCEPT' in line) in ks
    assert seen or 'no staff is named' in out or 'Neither is used' in out and after == before


@pytest.mark.parametrize('text', ['L2: S, A, T, B; L2 p3 s1: S1, A, T, B', 'L2 p3 s1: S1, A, T, B; L2: S, A, T, B'])
def test_a_line_about_the_only_system_of_a_layout_still_is_the_more_exact(tmp_path, monkeypatch, capsys, text):
    got = said(tmp_path, monkeypatch, text); assert got['systems']['p3.s0']['staves'] == ['S1', 'A', 'T', 'B'] and not got['unclear']
    assert '"L2: S, A, T, B" is NOT USED, because every staff it names is named by "L2 p3 s1: S1, A, T, B"' in capsys.readouterr().out


def test_what_a_line_is_about_is_taken_from_its_record_and_not_from_its_words(tmp_path):
    voices, fused = piece(tmp_path); told = [places.Told('any other words', staff=(1, 1, 'T2')), 'words about no staff']
    assert [(x['hit'], x['names'], x['at'], x['text']) for x in answer.lines_of([], told, fused, voices)] == [([1], {1: 'T2'}, 0, '"page 2 system 1 staff 2: T2"')]
    out = {'systems': {'p2.s0': dict(staves=[None, 'T2', None])}}; n = fused['systems'][1]['ncol']
    told = [places.Told('in other words', bars=[(1, 1, 0, n - 1, who, 0)]) for who in ('T2', 'Mz')] + ['words about no staff']
    got = answer.parts_hold(told, fused, voices, out); assert got[0] == 'in other words' and got[1].startswith('in other words: only in part') and got[2] == told[2]


def test_a_line_the_model_put_in_the_form_keeps_its_record(tmp_path):
    voices, fused = piece(tmp_path); part = 'page 2 system 1 staff 2 belongs to T2'
    ask = lambda prompt, schema: dict(forms=[dict(part=1, form='page 2 system 1 staff 2 is T2')])
    told, left = answer.in_forms([part], part, [], fused['systems'], voices, {}, ask)
    assert not left and told[0].startswith('"') and told[0].staff == (1, 1, 'T2')


def test_a_line_about_a_staff_without_its_record_is_a_fault_of_the_program(tmp_path):
    voices, fused = piece(tmp_path)
    for said in ('page 2 system 1 staff 2 is T2', 'page 1 system 1 staff 2 bar 2 is Ct', 'page 1 system 1 staff 2 bars 1-4 are Mz', 'bar 2: T, Bar, B'):
        out = {}; told = answer.one_staff(said, fused, out)[0] or names_over.take(said, fused['systems'], voices, out, answer.staff_name, answer.NAME.match)[0] or answer.bar_changes(said, fused, voices, out)[0]
        assert told and places.with_places(told) == told
        for lost in (told[0].strip() + ' ', f'"{said}" -> {told[0]}'):
            for use in (lambda t: answer.lines_of([], t, fused, voices), lambda t: answer.parts_hold(t, fused, voices, out)):
                with pytest.raises(AssertionError, match='lost the place'):
                    use([lost])
    assert places.with_places(['"from bar 2 to the end of its system (please)" -> tempo 60', 'tempo 60'])


def test_a_system_with_two_notes_is_counted_once():
    row = lambda: [dict(role='voice', voices=['T']), dict(role='voice', voices=['B'])]; flag = lambda k, **kw: dict(note='x', page=1, system=k, **kw)
    s = [dict(page=1, system=k, ncol=1, lengths=['4'], repeats=[(0, 0)], conflicts=[], staves=[dict(bars=[])] * 2) for k in range(3)]
    asked = lambda *f: next(q for q in questions.find(dict(systems=s), dict(systems=[dict(page=1, system=k, staves=row()) for k in range(3)], voices=['T', 'B'], tempos=[[1, 0, 0, 60]], flags=list(f)), {}) if q['kind'] in ('names', 'layout'))
    q = asked(flag(0), flag(0, uncertain=True)); assert q['systems'] == 1 and 'the same in' not in q['note']
    text = lambda q: '\n'.join(questions.asked_as(q, None, {q['layout']: 'L1'})['here']); assert '3 systems have this layout; what is said at the top was noticed in 1 of them. They need not' in text(q)
    q = asked(flag(0), flag(1), flag(2)); assert 'The 3 systems of this layout need not all be the same. They are' in text(q) and 'noticed' not in text(q)
    q = asked(flag(0), flag(0, uncertain=True), flag(2, uncertain=True), flag(2)); assert q['systems'] == 2 and 'the same in 2 systems' in q['note']
