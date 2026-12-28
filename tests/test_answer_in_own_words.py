"""Sentences about the playing order and bars of rest in the user's own words (answer.in_forms): the model only rewrites them in
the forms the user could have written; what it writes is read and checked like those, and what is not used stays open."""
import json, os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
sys.path.insert(0, os.path.dirname(__file__))
import answer, playing_order as P, said as WORDS  # noqa: E402

SYSTEMS = [dict(page=1, system=0, ncol=20), dict(page=2, system=0, ncol=20)]
TIMES = dict(kind='playing order', note='The repeat of bars 13-20 is played twice. If 3 times is meant for it, answer "repeat 13-20 x3". ' + P.COUNTED)


def forms(said, *form, qs=(), parts=None, out=None):
    out = {} if out is None else out; seen = []
    def ask(prompt, schema):
        seen.append(prompt)
        return dict(forms=[dict(part=i, form=f) for i, f in enumerate(form, 1)])
    told, left = answer.in_forms(parts or [said], said, list(qs), SYSTEMS, dict(systems=[dict(staves=[]) for _ in SYSTEMS]), out, ask)
    return out, told, left, seen[0]


def test_a_sentence_put_in_a_form_is_taken_like_the_form_and_shown_with_the_words_it_came_from():
    out, told, left, prompt = forms('bars 5 to 8 three times please', 'repeat 5-8 x3')
    assert out['order']['times'] == [{'from': 'p1.s0.b4', 'to': 'p1.s0.b7', 'times': 3}] and left == []
    assert told == ['"bars 5 to 8 three times please" -> bars 5-8 are played 3 times in all'] and '1. bars 5 to 8 three times please' in prompt
    assert forms('開頭空十一小節，在第一小節前', 'before bar 1 rest 11 bars')[0]['rests'] == {'p1.s0.b0': {'before': 11}}


def test_a_number_may_come_from_the_question_but_not_from_nowhere():
    out, _, left, prompt = forms('three times', 'repeat 13-20 x3', qs=[TIMES])
    assert out['order']['times'][0]['to'] == 'p1.s0.b19' and left == [] and 'answer "repeat 13-20 x3"' in prompt
    assert forms('three times', 'repeat 13-20 x3')[0::2][:2] == ({}, ['three times'])            # no question names them
    assert forms('back to the sign, then to the Fine', 'after bar 30 go back to bar 4, stop at bar 12')[0] == {}
    assert forms('eleven bars before we come in', 'before bar 1 rest 12 bars', qs=[TIMES])[0] == {}
    # the example of how a bar can be named, in every question, is no number the question names
    assert forms('three times', 'repeat 2-3 x3', qs=[TIMES])[0] == {}
    assert forms('three times', 'repeat 1-1 x3', qs=[TIMES])[0] == {} and forms('bar 1 three times', 'repeat 1-1 x3')[0]


PLAIN = ('repeat 8-5 x3', 'repeat 5-8 x3, after bar 8 no jump')           # understood, and cannot be done: the reason is said


@pytest.mark.parametrize('form', ['', 'play it three times', 'repeat 5-8 x3 and softly', 'repeat 8-5 x3', 'repeat 5-8 x3, after bar 8 no jump'])
def test_what_is_not_wholly_a_form_changes_nothing_and_stays_open(form):
    out, told, left, _ = forms('5 8', form, out=dict(tempo=1))
    assert out == dict(tempo=1) and told == [] and len(left) == 1 and left[0].startswith('5 8') and (left == ['5 8']) == (form not in PLAIN)


def test_a_part_with_one_half_that_cannot_be_placed_is_not_taken_by_halves():
    for form in ('before bar 99 rest 8 bars, repeat 5-8 x3', 'before bar 11 rest 8 bars, repeat 5-99 x3'):
        out, told, left, _ = forms('5 8 11 99', form)
        assert out == {} and told == [] and len(left) == 1 and left[0].startswith(f'5 8 11 99 (read as "{form}": '), form


def test_every_part_stands_for_itself():
    out, told, left, _ = forms('5 8 11 and x', 'repeat 5-8 x3', '', 'before bar 11 rest 8 bars', parts=['a', 'b', 'c'])
    assert left == ['b'] and out['order']['times'] and out['rests'] and len(told) == 2
    assert answer.in_forms(['a'], 'a', [], SYSTEMS, dict(systems=[dict(staves=[]) for _ in SYSTEMS]), {}, lambda *_: dict(forms=[]))[1] == ['a']      # the model left it out


def test_number_words():
    assert answer.number_words('bar 72, twelve, 第十一小節, 二十, 三十二, 一百二十, 兩次') == {72, 12, 11, 20, 32, 120, 2}
    assert answer.number_words('the second system, Third staff from the top') == {2, 3, 1} and answer.number_words('最上面那行') == {1} == answer.number_words('topmost')
    assert answer.number_words('stop, seconds, firstly') == set()


@pytest.mark.parametrize('said, form, ok', [
    ('女高音跟女低音第一次都不唱', 'S, A sing bars 7-7 only the 2nd time', True), ('女高音跟女低音第一次都不唱', 'S, B sing bars 7-7 only the 2nd time', False),
    ('第四行其實是男中音', 'page 5 system 1 staff 4 is Bar', True), ('第四行其實是男中音', 'page 5 system 1 staff 4 is B', False), ('the baritone', 'page 5 system 1 staff 4 is B', False),
    ('次女高音', 'page 5 system 1 staff 4 is S', False), ('次女高音', 'page 5 system 1 staff 4 is Mz', True), ('男聲', 'page 5 system 1 staff 4 is T+B', True),
    ('third staff is the tenor and bass', 'page 5 system 1 staff 3 is T1+B2', True), ('third staff is the tenor and bass', 'page 5 system 1 staff 3 is S+B', False),
    ('低音', 'page 5 system 1 staff 4 is B', True), ('T2', 'page 5 system 1 staff 4 is T2', True), ('everybody', 'S, A, T, B sing bar 3 only the 2nd time', True),
    ('S 第 7 小節', 'S sings bars 7-7 every time', False), ('S 第 7 小節每次都唱', 'S sings bars 7-7 every time', True), ('S sings bar 7 each time', 'S sings bars 7-7 every time', True),
    ('repeat it twice', 'repeat 3-8 x2', True)])
def test_a_form_that_speaks_of_others_than_the_user_is_not_taken(said, form, ok):
    assert answer.as_said(form, said, ['bars 3-7']) == ok
    assert answer.as_said('S sings bar 3 only the 2nd time', 'the altos do', ['If S should sing bar 3 only then']) and not answer.as_said('S sings bar 3 only the 2nd time', 'the altos do', [])


@pytest.mark.parametrize('said, one', [
    ('第 5 頁第一系統的第二行應該是女高音，不是女低音', True), ('第五頁第一個系統最下面那行是男中音', True), ('page 5 system 1, the bottom staff is a baritone', True), ('page 5 system 1 staff 2 is S', True),
    ('第 5 頁第一系統第一行是女高音，第二行是女低音', False), ('第 5 頁第一系統是 S A T B', False), ('第二行應該是女高音', False), ('第 5 頁第二行是女高音', False), ('第一系統第二行是女高音', False), ('四行的那種版面，由上到下是 S A T B', False)])
def test_an_answer_about_one_staff_is_told_from_one_about_a_system(said, one):
    assert answer.one_row(said) == one


@pytest.mark.parametrize('said, form, ok', [
    ('反覆時女低音才加入第 5 小節', 'A sings bars 5-5 only the 2nd time', True), ('Tenors: bar 5 on the repeat', 'T sings bars 5-5 only the 2nd time', True), ('女低音第 5 小節才加入', 'A sings bars 5-5 only the 2nd time', False)])
def test_on_the_repeat_is_the_second_time(said, form, ok):
    assert (forms(said, form)[2] == []) == ok


def test_an_answer_about_certain_bars_of_which_only_sung_is_left_is_nothing():
    v = dict(voices=[dict(voice='T', kind='sung', bars='8-9')], renames=[], reading_options=[], settings={}, confirmed=False, unclear=[])
    assert answer.nothing_of(v, [], True) and not answer.nothing_of(v, [], False) and not answer.nothing_of(dict(v, voices=[dict(voice='T', kind='sung', timbre='flute')]), [], True)


@pytest.mark.parametrize('names, said, bad', [
    (['S1', 'S2', 'A', 'B'], '第一女高音、第二女高音、女低音、男聲', True), (['S1', 'S2', 'A', 'Men'], '第一女高音、第二女高音、女低音、男聲', False), (['S1', 'S2', 'A', 'T+B'], '第一女高音、第二女高音、女低音、男聲', False),
    (['S', 'A', 'T', 'S'], '最底下那行其實是女聲不是男低音', True), (['S', 'A', 'T', 'Women'], 'the women, not the bass', False), (['S', 'A', 'T', 'B'], '女聲 S A，男聲 T B', False), (['S', 'A', 'T', 'B'], 'S A T B', False),
    (['S', 'A', 'B'], 'sopranos, altos, and all the men', True)])
def test_one_voice_is_not_the_men_or_the_women_together(names, said, bad):
    assert WORDS.one_for_all(names, said) == bad


@pytest.mark.parametrize('names, said, lost', [
    (['S', 'S', 'A', 'T', 'B'], '五行的版面，最上面那行其實是女高音獨唱', True), (['S Solo', 'S', 'A', 'T', 'B'], '五行的版面，最上面那行其實是女高音獨唱', False), (['Solo', 'S'], 'the top staff is the soloist', False),
    (['S', 'A'], 'the top staff is the soloist', True), (['S', 'A'], 'the top staff is not a solo, it is the sopranos', False), (['S', 'A'], '第一行不是獨唱，是女高音', False),
    (['S', 'A'], '第一行不是女低音，是獨唱', True), (['S', 'A'], '女高音、女低音', False)])
def test_a_soloist_is_not_made_one_of_the_choir(names, said, lost):
    assert WORDS.solo_lost(names, said) == lost


@pytest.mark.parametrize('said, form, voices', [('the lowest staff is for a mezzo-soprano', 'page 1 system 1 staff 1 is Mz', True), ('the lowest staff is for a mezzo-soprano', 'page 1 system 1 staff 1 is S', False),
                                                ('次女高音', 'page 1 system 1 staff 1 is A', False), ('it is the second tenor', 'page 1 system 1 staff 1 is T', False), ('it is the second tenor', 'page 1 system 1 staff 1 is T2', True), ('a soprano', 'page 1 system 1 staff 1 is S', True)])
def test_a_mezzo_is_neither_soprano_nor_alto(said, form, voices):
    assert answer.as_said(form, said, []) == voices


@pytest.mark.parametrize('names, said, lost', [
    (['S'], 'that is the second sopranos', True), (['S2'], 'that is the second sopranos', False), (['S'], '第二行是第二女高音', True), (['S', 'S2', 'A'], '第二行是第二部女高音', False), (['T'], 'it is Tenor II', True),
    (['T2+B'], 'it is Tenor 2 and the basses', False), (['S1'], '是第一女高音，不是第二女高音', False), (['T'], '男高音二', True),
    (['A'], '第二行是女低音', False), (['S1', 'A2', 'T', 'Men'], '由上到下是第一女高音、第二女高音、女低音、男聲', True), (['A2'], '第二女高音應該是第二女低音', False), (['S', 'A'], '女低音和女高音一起唱', False), (['T2'], 'T2', False), (['T'], 'T2', True), (['A'], 'the second line is the altos', False), (['Mz'], '第二次女高音才唱', False), (['T'], '男高音第二次才唱', False), (['S'], 'sopranos bar 12, not the second time', False), (['A'], '女低音 12 小節', False), (['S', 'A'], '女高音一行、女低音一行', False)])
def test_the_number_of_a_voice_is_not_dropped(names, said, lost):
    assert WORDS.number_lost(names, said) == lost


@pytest.mark.parametrize('said, page, system, staff, time, bar', [
    ('5 頁 3 系統的第二行和第三行寫反了', {5}, {3}, {2, 3}, set(), set()), ('第五頁到第七頁，每個系統第 2 行', {5, 6, 7}, set(), {2}, set(), set()), ('p5 s2 staff 3', {5}, {2}, {3}, set(), set()),
    ('In system 2 of pages 5 and 6', {5, 6}, {2}, set(), set(), set()), ('the second page, first system: bars twelve to 14', {2}, {1}, set(), set(), {12, 13, 14}), ('這一頁有三個系統', set(), set(), set(), set(), set()),
    ('13 小節第一遍不唱', set(), set(), set(), {1, 2}, {13}), ('bar 12, not the second time', set(), set(), set(), {1, 2}, {12}), ('12 小節第三遍才唱', set(), set(), set(), {3}, {12}), ('反覆時才唱第十一小節', set(), set(), set(), {2}, {11}),
    ('S2 在 12 小節一起唱', set(), set(), set(), set(), {12}), ('第二女高音在第 5、7 到 9 小節', set(), set(), set(), set(), {5, 7, 8, 9})])
def test_a_number_counts_for_what_it_stands_beside(said, page, system, staff, time, bar):
    got = WORDS.places(said); assert (got['page'], got['system'], got['staff'], got['time'], got['bar']) == (page, system, staff, time, bar)


@pytest.mark.parametrize('pages, systems, said, other', [
    ({3}, {1}, '5 頁 3 系統的第二行和第三行寫反了', True), ({5}, {3}, '5 頁 3 系統的第二行和第三行寫反了', False), ({5}, {2}, '5 頁 3 系統', True), (None, None, '5 頁 3 系統', True), ({5}, None, '5 頁 3 系統', True),
    ({5}, None, '第 5 頁是 S A T B', False), (None, None, 'S A T B', False), ({8}, None, 'S A T B', False), (None, None, '第 5 頁是 S A T B，五行的版面都是 S A T B B', False)])
def test_a_correction_holds_where_the_user_says(pages, systems, said, other):
    assert WORDS.elsewhere(pages, systems, said) == other


@pytest.mark.parametrize('said, form, ok', [
    ('page 8 system 2 staff 1 is the baritone solo', 'page 8 system 2 staff 1 is Bar', False), ('page 8 system 2 staff 1 is the baritone solo', 'page 8 system 2 staff 1 is Bar Solo', True),
    ('13 小節：女低音第一遍不唱', 'A sings bars 1-13 only the 2nd time', False), ('13 小節：女低音第一遍不唱', 'A sings bar 13 only the 2nd time', True), ('第 5 頁第 3 系統第 2 行是男高音', 'page 3 system 5 staff 2 is T', False),
    ('第 5 頁第 3 系統第 2 行是男高音', 'page 5 system 3 staff 2 is T', True), ('第 5 頁第 3 系統第 2 行 7 小節是男高音', 'page 5 system 3 staff 2 bars 2-7 are T', False), ('第 5 頁第 3 系統最下面那行 7 小節是男高音', 'page 5 system 3 staff last bar 7 is T', True)])
def test_a_form_keeps_each_number_in_its_place(said, form, ok):
    assert answer.as_said(form, said, []) == ok


@pytest.mark.parametrize('said, form, ok', [('sopranos do not sing bar 5 the second time', 'S sings bar 5 only the 1st time', True), ('第 5 小節女低音第一遍不唱', 'A sings bar 5 only the 2nd time', True),
                                            ('第 5 小節女低音第一遍才唱', 'A sings bar 5 only the 2nd time', False), ('第 5 小節女低音第三遍不唱', 'A sings bar 5 only the 2nd time', False)])
def test_not_the_first_time_is_the_second(said, form, ok):
    assert (forms(said, form)[2] == []) == ok


@pytest.mark.parametrize('form', ['A+B sings bar 13 only the 2nd time', 'A B sings bar 13 only the 2nd time', 'A, B sings bar 13 only the 2nd time'])
def test_voices_the_model_writes_without_a_comma_are_several(form):
    out, told, left, _ = forms('13 小節：女低音跟男低音第一遍不唱', form)
    assert left == [] and [sorted(x['voices']) for x in out['order']['only']] == [['A', 'B']]


def test_the_answer_step_asks_again_only_about_what_was_unclear(tmp_path, monkeypatch, capsys):
    calls = []
    def run(said, *replies):
        (tmp_path / 'work').mkdir(exist_ok=True); left = list(replies)
        for name, d in (('job.json', dict(pdf='x.pdf', mode='midi')), ('work/fused.json', dict(systems=[dict(s, staves=[], lengths=['4'] * 20) for s in SYSTEMS])),
                        ('work/voices.json', dict(voices=[], systems=[dict(page=s['page'], system=s['system'], staves=[]) for s in SYSTEMS])), ('work/staves.json', {}), ('work/questions.json', [dict(TIMES, page=1)])):
            json.dump(d, open(tmp_path / name, 'w'))
        monkeypatch.setattr(answer.guide, 'ask', lambda *a: (calls.append(a[2]), left.pop(0))[1]); monkeypatch.setattr(answer, 'done_now', lambda *a: [])         # there are no pages here to put together
        monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), said]); calls.clear(); answer.main()
        return json.load(open(tmp_path / 'answers.json')), capsys.readouterr().out
    first = dict(voices=[], renames=[], reading_options=[], settings={}, confirmed=True, unclear=['the last part three times'])
    a, out = run('the last part three times', first, dict(forms=[dict(part=1, form='')]))
    assert 'NOT understood: the last part three times' in out and not a.get('order') and not a['confirmed'] and len(calls) == 2
    a, out = run('the last part three times', first, dict(forms=[dict(part=1, form='repeat 13-20 x3')]))
    assert '"the last part three times" -> bars 13-20 are played 3 times' in out and 'NOT understood' not in out
    assert a['order']['times'][0]['times'] == 3 and not a['confirmed'] and a['unclear'] == []
    # the numbers of the whole answer count, not only those of the part
    a, out = run('bars 5 to 8 three times', dict(first, unclear=['three times']), dict(forms=[dict(part=1, form='repeat 5-8 x3')]))
    assert a['order']['times'][-1]['from'] == 'p1.s0.b4' and 'The whole answer: "bars 5 to 8 three times"' in calls[1]
    run('yes', dict(first, unclear=[])); assert len(calls) == 1
    # what the answer changes is told with what stood there before; it is shown, and not gone on with
    a, out = run('bars 13 to 20 five times', dict(first, confirmed=False, unclear=['bars 13 to 20 five times']), dict(forms=[dict(part=1, form='repeat 13-20 x5')]))
    assert 'What this answer changes (before -> now):\n  bars 13-20: bars 13-20 played 3 times -> bars 13-20 played 5 times\n' in out and not a['confirmed']
    a, out = run('yes', dict(first, unclear=[])); assert '(before -> now):\n  nothing\n' in out and a['confirmed']
    a, out = run('bar 3 is 8 beats long, and yes, go on', dict(first, unclear=[])); assert 'bar 3, length: as read -> 8 beats long' in out and a['lengths'] and not a['confirmed']
    a, out = run('bar 4 has no fermata, and yes, go on', dict(first, unclear=[])); assert 'bar 4, fermatas: as read -> no fermata' in out and a['fermatas'] and not a['confirmed']
    a, out = run('staff 2 is a mezzo', dict(first, unclear=[], settings=dict(lyrics_language='hakka', romanise='auto')))
    assert 'NOT APPLIED: lyrics_language = hakka, which the answer does not speak of' in out and 'romanise = ' not in out and not a.get('settings') and not a['confirmed']


LONG = dict(kind='bar length', note='In bars 3, 5-6 one staff fills 8 beats. If double whole notes are printed there, answer "bars 3, 5-6 are 8 beats long". ' + P.COUNTED)


def test_the_bars_of_double_whole_notes_may_come_from_the_question_and_from_nowhere_else():
    out, told, left, prompt = forms('yes, those are breves', 'bars 3, 5-6 are 8 beats long', qs=[LONG]); assert 'bars A-B, C are 8 beats long' in prompt and '8 beats' not in forms('x', '')[3]
    assert list(out['lengths']) == ['p1.s0.b2', 'p1.s0.b4', 'p1.s0.b5'] and not left and told
    assert forms('yes, those are breves', 'bars 3, 5-7 are 8 beats long', qs=[LONG])[0] == {} == forms('yes, those are breves', 'bars 3, 5-6 are 8 beats long')[0]
    look = [dict(LONG, look=[6])]; assert forms('yes, those are breves', 'bars 3, 5-6 are 8 beats long', qs=look)[0] == {} and list(forms('yes, those are breves', 'bar 3 is 8 beats long', qs=look)[0]['lengths']) == ['p1.s0.b2']
    assert list(forms('bar 6 has breves too', 'bar 6 is 8 beats long', qs=look)[0]['lengths']) == ['p1.s0.b5'] and forms('repeat those three times', 'repeat 3-6 x3', qs=look)[0]      # a bar to look at: from the user's words alone


@pytest.mark.parametrize('said, form, took', [
    ('bar 6 has 6 beats', 'bar 6 is 6 beats long', 6), ('bar 6 should have three beats', 'bar 6 is 3 beats long', 3), ('第 6 小節應該有三拍', 'bar 6 is 3 beats long', 3), ('第 6 小節有 2.5 拍', 'bar 6 is 2.5 beats long', '5/2'),
    ('bar 6 should have six beats', 'bar 6 is 5 beats long', None), ('bar 6 is too short', 'bar 6 is 6 beats long', None), ('yes', 'bar 6 is 5 beats long', None), ('bar 6 is wrong', 'bar 6 is as long as read', None), ('bar 6 has 6 of them', 'bar 6 is 6 eighth notes long', None)])
def test_a_length_of_a_bar_is_only_taken_from_the_model_where_the_user_said_it(said, form, took):
    assert forms(said, form, qs=[LONG])[0] == ({} if took is None else dict(lengths={'p1.s0.b5': took}))


def test_no_to_that_question_is_an_answer_for_every_bar_it_names(monkeypatch):
    monkeypatch.setattr(answer.breves, 'found', lambda systems: [(0, 2), (0, 4)]); monkeypatch.setattr(answer.breves, 'alone', lambda systems: [(0, 5)])
    look = [dict(LONG, note='In bars 3, 5 one staff fills 8 beats. If they are, answer "bars 3, 5 are 8 beats long". ' + P.COUNTED, look=[6])]
    out, told, left, _ = forms('no, those are ordinary whole notes', 'bars 3, 5-6 are 4 beats long', qs=look); assert out['lengths'] == {'p1.s0.b2': 4, 'p1.s0.b4': 4, 'p1.s0.b5': 4} and told and not left
    assert forms('no, those are ordinary whole notes', 'bars 3, 5-7 are 4 beats long', qs=look)[0] == {}
    for n in (4, 8):          # the length is no bar the question names
        assert forms('yes', f'bars 3-{n} are 8 beats long', qs=look)[0] == {} == forms('no', f'bars 3, {n} are 4 beats long', qs=look)[0]
