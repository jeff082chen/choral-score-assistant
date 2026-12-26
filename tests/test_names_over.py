"""Names of voices printed over a staff in the middle of the music: read, asked about where the staff is given to others, answered
in words, applied from that note to that bar, refused where one voice would sing two staves."""
import json, os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, names_over as N, questions  # noqa: E402


# ---- read
@pytest.mark.parametrize('text, want', [
    ('Soprano', (['S'], False)), ('TENORS and 1st BASSES', (['T', 'B1'], False)), ("+ soprano 2's mp", (['S2'], True)), ("(+3 alto 2's)", (['A2'], True)),
    ('SOPR, 2/ALTO', (['S2', 'A'], False)), ('SOPRJALTO', (['S', 'A'], False)), ('SOP. e ALTO TUTTI', (['S', 'A'], False)), ('High Bariton Solo', (['Bar'], False)),
    ('MEZZO-SOPR. SOLO', (['Mz'], False)), ('Sop', (['S'], False)), ('Ten. Bass', (['T', 'B'], False)), ('Altos mf', (['A'], False)),
    ('ten.', None), ('Ten.', None), ('alto', None), ('Alt', None), ('men', None), ('String Bass', None), ('+VIn., Bass, Perc', None), ('Yes, altos, you have the', None), ('Setting for Soprano solos', None), ('', None)])
def test_what_names_voices_and_what_does_not(text, want):
    assert N.named(text) == want


@pytest.mark.parametrize('a, b, want', [('S', 'S1', True), ('S', 'S Solo', True), ('S1', 'S', True), ('S2', 'S1', False), ('B', 'Bar', False), ('Bar', 'Bar-solo', True), ('T', 'Tenor Solo', True), ('T', 'Trumpet', False), ('B', 'Baritone', False), ('S1', 'S12', False), ('S', 'Men', False)])
def test_a_printed_name_and_a_voice(a, b, want):
    assert N.same(a, b) == want


def note(o, x, pitch=60):
    return dict(onset=str(o), dur='1', pitches=[pitch], ties=[], rest=False, fermata=False, pos=[x, 0], whole_rest=False)


def bar(x0, notes=(0, 1, 2, 3)):
    ev = [note(o, x0 + 20 + 100 * o) for o in notes] or [dict(note(0, x0), pitches=[], rest=True, dur='4', whole_rest=True)]
    return dict(L='4', events=ev, a=ev, h=[], status='agree', source='audiveris')


def score(rows, silent=()):
    """systems of two bars 0-500 and 500-1000, a page each; rows: the voices of every staff; silent: (system, staff) with rests only"""
    systems, vs = [], []
    for i, row in enumerate(rows):
        systems.append(dict(page=i + 1, system=0, ncol=2, lengths=['4', '4'], extents=[(0, 500), (500, 1000)], repeats=[[0, 0]] * 2, conflicts=[],
                            staves=[dict(top=200 + 150 * k, bottom=240 + 150 * k, spacing=10, x0=0, kind='single', clef=['G', 2, 0],
                                         bars=[bar(500 * c, () if (i, k) in silent else (0, 1, 2, 3)) for c in range(2)]) for k in range(len(row))]))
        vs.append(dict(page=i + 1, system=0, evidence=dict(staves=[dict(label='') for _ in row], tempo=[]),
                       staves=[dict(role='voice', voices=v.split('+')) if v else dict(role='keyboard', voices=[]) for v in row]))
    return systems, dict(voices=[], systems=vs)


def words(text, x, y):
    out = []
    for w in text.split():
        out.append((w, 90, x, y, x + 9 * len(w), y + 12)); x += 9 * len(w) + 6
    return out


def find(sc, *printed):
    """printed: (system, staff, x, text)"""
    systems, v = sc; W = {}
    for i, k, x, text in printed:
        W.setdefault(i + 1, []).extend(words(text, x, 178 + 150 * k))
    return N.open_(N.printed(W, systems), systems, v)


def ask(sc, *printed):
    return [q['note'] for q in N.asked(find(sc, *printed), *sc)]


def test_a_name_in_two_lines_is_one_and_words_far_apart_are_not():
    assert [r[0] for r in N.runs(words('TENORS', 100, 100) + words('and BASSES', 104, 118))] == ['TENORS and BASSES']
    assert len(N.runs(words('TENORS', 100, 100) + words('BASSES', 400, 100))) == 2 and len(N.runs(words('TENORS', 100, 100) + words('BASSES', 104, 200))) == 2


def test_it_begins_at_the_first_note_behind_the_name_and_ends_before_the_next_one():
    f, g = find(score([['T'], ['T'], ['T']]), (0, 0, 210, 'Soprano'), (2, 0, 600, 'Alto'))
    assert (f['voices'], f['now'], f['first'], f['last']) == (['S'], ['T'], (0, 0, 2), (2, 0)) and g['last'] is None
    assert find(score([['T'], ['T']]), (0, 0, 10, 'Soprano'), (1, 0, 480, 'Alto'))[0]['last'] == (1, 0)      # the next name stands behind the last note of a bar
    assert find(score([['T'], ['T']]), (0, 0, 480, 'Soprano'))[0]['first'] == (0, 1, 0)          # behind the last note of the bar
    assert find(score([['T']], silent=[(0, 0)]), (0, 0, 210, 'Soprano')) == []                       # nothing to sing there


def test_the_end_is_also_a_name_at_the_left_end_or_a_system_without_that_staff_or_where_the_voice_is_elsewhere():
    sc = score([['T'], ['T'], ['T']]); sc[1]['systems'][2]['evidence']['staves'][0]['label'] = 'Ten.'
    assert find(sc, (0, 0, 10, 'Soprano'))[0]['last'] == (1, 1)
    sc[1]['systems'][2]['evidence']['staves'][0]['label'] = '12'; assert find(sc, (0, 0, 10, 'Soprano'))[0]['last'] is None
    assert find(score([['T'], ['T'], ['B']]), (0, 0, 10, 'Soprano'))[0]['last'] == (1, 1)
    both = [['T'], ['S', 'T']]; assert find(score(both), (0, 0, 10, 'Soprano'))[0]['last'] == (0, 1)
    assert find(score(both, silent=[(1, 0)]), (0, 0, 10, 'Soprano'))[0]['last'] is None


def test_who_is_meant():
    who = lambda now, text: [f['voices'] for f in find(score([[now, '']]), (0, 0, 10, text))]
    assert who('T', '+ alto 2') == [['T', 'A2']] and who('Bar-solo', 'Soprano') == [['S Solo']] and who('A', 'Soprano Solo') == [['S Solo']] and who('A', 'Sopr. / Alto') == [['S', 'A']]
    assert who('S', 'Soprano') == [] == who('S', 'Sopranos Solo') == who('S1+S2', '+ soprano 2') and who('', 'Soprano') == []


def test_names_over_the_top_staff_that_each_have_their_own_staff_are_no_question():
    assert ask(score([['S', 'A']]), (0, 0, 10, 'Sopr. / Alti')) == [] and len(ask(score([['S', 'A']]), (0, 1, 10, 'Sopr. / Alti'))) == 1
    assert len(ask(score([['S', 'A']]), (0, 0, 10, 'Altos'))) == 1


def test_the_question_can_be_copied_and_says_the_end_is_only_suggested():
    sc = score([['T', 'B'], ['T', 'B']]); q, = ask(sc, (0, 0, 210, 'Soprano'), (1, 0, 600, 'Ten.  Bass')) [:1]
    assert 'printed over staff 1 of page 1 system 1, before bar 1 (page 1 system 1 bar 1), note 3. The files give these notes to T.' in q
    assert 'answer "page 1 system 1 staff 1 bars 1-3 from note 3 are S"' in q and 'bar 3 (page 2 system 1 bar 1) is only a suggestion' in q and 'nothing is changed' in q
    assert say(q.split('answer "')[1].split('"')[0], sc)[0] == {'p1.s0': dict(changes=[{'staff': 0, 'from': 'b0@2', 'to': 'b1', 'voices': 'S'}]), 'p2.s0': dict(changes=[{'staff': 0, 'from': 'b0', 'to': 'b0', 'voices': 'S'}])}
    q, = ask(score([['T']]), (0, 0, 510, 'Soprano')); assert 'staff 1 bars 2-M are S", with M the last bar' in q


def test_a_voice_that_sings_another_staff_then_is_named_in_the_question():
    q, = ask(score([['S', 'A']]), (0, 1, 10, 'Sopr. / Alto')); assert 'S has notes on staff 1 at the same time' in q and '"page 1 system 1 staff 1 bars 1-M are NAME"' in q
    q, = ask(score([['S', 'A']], silent=[(0, 0)]), (0, 1, 10, 'Sopr. / Alto')); assert 'at the same time' not in q


def test_what_was_answered_is_not_asked_again():
    sc = score([['T']]); name = (0, 0, 10, 'Soprano'); row = sc[1]['systems'][0]['staves'][0]
    questions.apply_answers([[row]], sc[0], dict(systems={'p1.s0': dict(changes=[{'staff': 0, 'from': 'b0', 'to': 'b0', 'voices': 'S'}])})); assert ask(sc, name) == []
    assert len(ask(sc, (0, 0, 510, 'Alto'))) == 1                                       # another place of that staff
    sc = score([['T']]); sc[1]['systems'][0]['staves'][0]['answered'] = True; assert ask(sc, name) == []


def test_the_question_is_among_those_of_the_piece():
    s, v = score([['T', 'B']]); v.update(directions=N.printed({1: words('Soprano', 10, 178)}, s), tempos=[[1, 0, 0, 60]])
    assert [q['kind'] for q in questions.find(dict(systems=s), v, {}) if 'Soprano' in q['note']] == ['who sings']


def test_the_words_of_a_line_are_put_together_and_those_of_another_staff_are_not():
    w = lambda t, x, y, h=12: (t, 90, x, y, x + 9 * len(t), y + h)
    assert [r[1:] for r in N.runs([w('Tenors', 100, 100), w('and', 160, 98, 16), w('Basses', 195, 101)])] == [(100, 98, 249, 114)]
    assert len(N.runs([w('Tenors', 100, 100), w('Basses', 120, 100)])) == 2 and len(N.runs([w('Tenors', 100, 100), w('Basses', 160, 108)])) == 2       # one over the other; not on one line
    two = N.runs([w('SOPRANOS', 100, 100), w('and', 100, 118), w('ALTOS', 133, 118)]); assert [r[1:] for r in two] == [(100, 100, 178, 130)]
    systems, _ = score([['T', 'B']]); at = lambda x, y, st=systems: [(d['staff'], d['col']) for d in N.printed({1: [w('Soprano', x, y)]}, st)]
    assert at(10, 178) == [(0, 0)] and at(700, 178) == [(0, 1)] and at(495, 178) == [(0, 1)] and at(10, 325) == [(1, 0)]
    assert at(-90, 178) == at(10, 244) == at(10, 90) == at(10, 215) == []                         # left of the staff, nearer to the staff above, too far up, on the staff


def test_only_notes_at_the_same_time_count_as_sung_twice():
    s, v = score([['S', 'A']]); row = v['systems'][0]['staves']; whole = ((0, 0), (2, 0))
    assert N.together(s[0], row, 1, 'S', *whole) == 0 and N.together(s[0], row, 1, 'T', *whole) is None and N.together(s[0], row, 0, 'S', *whole) is None
    s[0]['staves'][0]['bars'] = [bar(0, (0, 1)), bar(500, ())]; s[0]['staves'][1]['bars'] = [bar(0, (2, 3)), bar(500, (0, 1))]
    assert N.together(s[0], row, 1, 'S', *whole) is None                                             # one after the other, and in another bar
    s[0]['staves'][1]['bars'] = [bar(0, (0, 3)), bar(500, ())]; assert N.together(s[0], row, 1, 'S', *whole) == 0
    assert N.together(s[0], row, 1, 'S', (0, 2), (2, 0)) is None and N.together(s[0], row, 1, 'S', (0, 0), (0, 0)) is None


def test_a_name_ends_only_what_is_on_its_own_staff():
    three = score([['T', 'B'], ['T', 'B'], ['B', 'T']]); last = lambda *p: find(three, (0, 0, 10, 'Soprano'), *p)[0]['last']
    assert last((1, 1, 10, 'Alto')) is None and last((2, 0, 10, 'Alto')) is None and last((2, 1, 510, 'Alto')) == (2, 0) and last((1, 0, 510, 'Alto'), (2, 1, 10, 'Alto')) == (1, 0)
    assert last((0, 1, 510, 'Alto')) is None and last((0, 0, 510, 'Alto')) == (0, 0)
    sc = score([['T'], ['T'], ['S', 'T']]); assert find(sc, (0, 0, 10, 'Soprano'), (1, 0, 510, 'Alto'))[0]['last'] == (1, 0) and find(sc, (0, 0, 10, 'Soprano / Alto'))[0]['last'] == (1, 1)


def test_two_names_of_which_one_is_not_on_the_staff():
    who = lambda rows, k, text: [f['voices'] for f in find(score([rows]), (0, k, 10, text))]
    assert who(['S'], 0, 'Sopr. / Alti') == [['S', 'A']] and who(['S', 'A'], 0, 'Sopr. / Alti / Tenors') == [['S', 'A', 'T']]        # not each has its own staff
    assert who(['S Solo+A'], 0, 'Tenors') == [['T']] and who(['S', 'A'], 1, '+ altos') == []


def test_the_question_counts_the_notes_of_its_own_bar_and_looks_no_further_than_its_end():
    s, v = score([['S', 'T']]); s[0]['staves'][0]['bars'][0] = bar(0, ()); s[0]['staves'][1]['bars'][0] = bar(0, (0, 2))
    q, r = ask((s, v), (0, 1, 210, 'Sopranos'), (0, 1, 510, 'Altos')); assert 'note 2. The files' in q and 'at the same time' not in q and 'bar 1 from note 2 is S"' in q
    assert 'at the same time' in ask((s, v), (0, 1, 210, 'Sopranos'))[0] and 'staff 2 bars 2-M' in r


# ---- answered
def say(said, sc, out=None):
    out = {} if out is None else out; told, bad, rest = N.take(said, sc[0], sc[1], out, answer.staff_name, answer.NAME.match)
    return out.get('systems'), told, bad, rest.strip(' .。,')


THREE = [['T', 'B'], ['B', 'T'], ['T', 'B']]


@pytest.mark.parametrize('said', ['page 1 system 1 staff 1 bars 2-3 are S Solo', 'p1 s1 staff 1, bars 2 to 3: S Solo.', '第 1 頁第 1 系統第 1 行第 2-3 小節是 S Solo', '第1頁的第1個系統，第1行，第2到第3小節由S Solo唱。'])
def test_it_is_said_in_words_and_goes_on_in_the_staff_with_the_same_voices(said):
    got, told, bad, rest = say(said, score(THREE))
    assert got == {'p1.s0': dict(changes=[{'staff': 0, 'from': 'b1', 'to': 'b1', 'voices': 'S Solo'}]), 'p2.s0': dict(changes=[{'staff': 1, 'from': 'b0', 'to': 'b0', 'voices': 'S Solo'}])}
    assert len(told) == 1 and not bad and not rest


def test_from_a_note_on():
    for said in ('page 1 system 1 staff 1 bar 2 from note 3 is S', '第 1 頁第 1 系統第 1 行第 2 小節從第 3 個音起是 S'):
        assert say(said, score(THREE))[0]['p1.s0']['changes'] == [{'staff': 0, 'from': 'b1@2', 'to': 'b1', 'voices': 'S'}]


@pytest.mark.parametrize('said, why', [
    ('page 1 system 2 staff 1 bar 1 is S', 'has 1 systems'), ('page 1 system 1 staff 3 bar 1 is S', 'has 2 staves, not 3'), ('page 1 system 1 staff 1 bar 3 is S', 'has the bars 1-2'),
    ('page 1 system 1 staff 1 bars 2-9 are S', 'no bar 9'), ('page 1 system 1 staff 1 bars 2-1 are S', 'comes before'), ('page 1 system 1 staff 1 bar 1 from note 5 is S', 'has 4 notes'), ('page 1 system 1 staff 1 bar 1 from note 0 is S', 'has 4 notes'), ('page 1 system 2 staff 1 bar 1 is S', 'has 1 systems')])
def test_a_place_that_is_not_there_is_told(said, why):
    got, told, bad, _ = say(said, score(THREE)); assert not got and not told and why in bad[0] and len(bad) == 1
    sc = score(THREE); sc[0][0]['staves'][0]['bars'][0] = bar(0, (0, 1)); assert say('page 1 system 1 staff 1 bar 1 from note 2 is S', sc)[1] and not say('page 1 system 1 staff 1 bar 1 from note 3 is S', sc)[1]
    assert say('page 2 system 1 staff 1 bar 2 is S', sc)[2] and say('page 1 system 1 staff 1 bar 1 is S', sc)[1] == ['page 1 system 1 staff 1 bar 1 -> S']


def test_a_system_without_such_a_staff_is_to_be_said_by_itself():
    got, told, bad, _ = say('page 1 system 1 staff 1 bars 1-3 are S', score([['T'], ['A']])); assert not got and 'no staff of page 2 system 1 (bars 3-4)' in bad[0]


def test_other_words_are_left_to_be_read_otherwise():
    for said in ('page 1 system 1 staff 1 bars 1-2 are wrong', 'page 1 system 1 staff 1 is T'):
        assert say(said, score(THREE)) == (None, [], [], said)


def test_one_voice_on_two_staves_at_once_is_refused_unless_the_other_staff_is_said_too():
    sc = score([['S', 'A']]); two = 'page 1 system 1 staff 2 bars 1-2 are S+A'
    out = dict(systems={'p1.s0': dict(staves=['S', None], every='x')}); got, told, bad, _ = say(two, sc, out)
    assert got == {'p1.s0': dict(staves=['S', None], every='x')} and not told and 'S has notes on staff 1 of page 1 system 1 at the same time' in bad[0]
    got, told, bad, _ = say(two + '. page 1 system 1 staff 1 bars 1-2 are S Solo', sc); assert len(told) == 2 and not bad and len(got['p1.s0']['changes']) == 2
    assert say(two, score([['S', 'A']], silent=[(0, 0)]))[1]                                    # that staff rests
    assert say('page 1 system 1 staff 2 bar 2 is S+A. page 1 system 1 staff 1 bar 2 is S Solo', sc)[1]


def test_nothing_of_an_answer_is_kept_where_a_part_of_it_was_refused():
    got, told, bad, _ = say('page 1 system 1 staff 1 bar 1 is T. page 1 system 1 staff 2 bar 2 is S+A', score([['S', 'A']])); assert not got and not told and len(bad) == 2


def test_the_last_answer_holds_for_its_bars_and_the_one_before_for_the_rest():
    sc = score([['T']]); out = {}
    at = lambda: [questions.role_at(r, c, 0)['voices'] for r in [dict(role='voice', voices=['T'])] for _ in [questions.apply_answers([[r]], sc[0], out)] for c in (0, 1)]
    say('page 1 system 1 staff 1 bars 1-2 are S', sc, out); assert at() == [['S'], ['S']]
    say('page 1 system 1 staff 1 bar 1 is A', sc, out); assert at() == [['A'], ['S']]
    say('page 1 system 1 staff 1 bar 2 is B', sc, out); assert at() == [['A'], ['B']] and len(out['systems']['p1.s0']['changes']) == 2
    say('page 1 system 1 staff 1 bars 1-2 are S', sc, out); assert at() == [['S'], ['S']] and len(out['systems']['p1.s0']['changes']) == 1
    say('page 1 system 1 staff 1 bar 2 is A', sc, out); assert at() == [['S'], ['A']]


def test_in_other_words_the_places_must_be_the_user_s_or_the_question_s():
    sc = score([['T', 'B']]); q = dict(kind='who sings', note=ask(sc, (0, 0, 510, 'Soprano'))[0])
    def forms(said, form, qs=()):
        out = {}; answer.in_forms([said], said, list(qs), sc[0], sc[1], out, lambda *_: dict(forms=[dict(part=1, form=form)])); return out.get('systems')
    form = 'page 1 system 1 staff 1 bar 2 is S'
    assert forms('第一頁第一個系統最上面第一行，第二小節是女高音唱的', form) and forms('yes, the sopranos there', form, [q]) and not forms('the sopranos sing bar 2 of the top staff', 'page 1 system 1 staff 2 bar 3 is S')


def test_an_answer_before_is_left_alone_where_the_new_one_does_not_reach():
    c = lambda a, b, k=0, v='S': {'staff': k, 'from': a, 'to': b, 'voices': v}
    assert N.laid_over([c('b0', 'b0'), c('b2', 'b2'), c('b1', 'b1', 1), c('b1', 'b1')], c('b1', 'b1'), 4) == [c('b0', 'b0'), c('b2', 'b2'), c('b1', 'b1', 1)]
    assert N.laid_over([c('b1', 'b3'), c('b0', 'b3')], c('b1', 'b1'), 4) == [c('b2', 'b3'), c('b0', 'b3')]


def answered(tmp_path, monkeypatch, first, form, said='第一頁第一個系統最上面那行，第 2 小節是女高音獨唱'):
    """answers.json after an answer of which the model first makes `first`, and `form` when it is asked for a form of words"""
    import places
    s, v = score(THREE); (tmp_path / 'work').mkdir(); v['voices'] = ['T', 'B']
    shapes = places.numbered({places.slot(x): places.shape(x) for x in s}, s)
    for name, d in (('job.json', dict(pdf='x.pdf', mode='midi')), ('work/fused.json', dict(systems=s)), ('work/voices.json', v), ('work/staves.json', {}), ('work/' + places.FILE, shapes)):
        (tmp_path / name).write_text(json.dumps(d))
    monkeypatch.setattr(answer.guide, 'ask', lambda h, m, prompt, t, schema, *_: dict(forms=[dict(part=1, form=form)] if form else []) if 'forms' in schema['properties'] else json.loads(json.dumps(first)))
    monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), said]); answer.main()
    return json.load(open(tmp_path / 'answers.json'))


@pytest.mark.parametrize('kind, part', [('sung', True), ('not mentioned', True), ('rhythm without pitch', False)])
def test_a_part_the_model_takes_for_the_whole_system_is_read_once_more(tmp_path, monkeypatch, kind, part):
    """it names bars; what the model made of it names none for the staff, and the bars would be lost without a word"""
    first = dict(voices=[dict(voice='T', kind=kind, bars='2')], renames=[dict(layout='L1', names=['S Solo', 'B'], pages='1', systems='1')], reading_options=[], settings={}, confirmed=False, unclear=[])
    got = answered(tmp_path, monkeypatch, first, 'page 1 system 1 staff 1 bar 2 is S Solo')
    assert got['systems']['p1.s0'] == (dict(changes=[{'staff': 0, 'from': 'b1', 'to': 'b1', 'voices': 'S Solo'}]) if part else dict(staves=['S Solo', 'B'], blank=[1]))       # B was not spoken of
    assert (not got['voices']) == part


# ---- played: the notes of the added voice are those of the staff
def test_an_added_voice_sings_the_notes_of_that_staff(tmp_path, monkeypatch):
    from test_rest_signs import run_all
    import mido
    def played(root, v):
        f = root / 'out' / 'midi' / f'{v}.mid'; t, on = 0, []
        for m in mido.MidiFile(f).tracks[1] if f.exists() else ():
            t += m.time; on += [(t // 480, m.note)] if m.type == 'note_on' and m.velocity else []
        return on
    whole = tmp_path / 'a'; part = tmp_path / 'b'
    run_all(whole, monkeypatch, answers=dict(systems={'p1.s0': dict(staves=['A'])}))
    run_all(part, monkeypatch, answers=dict(systems={'p1.s0': dict(staves=['A'], changes=[{'staff': 0, 'from': 'b1', 'to': 'b1', 'voices': 'A+S2'}])}))
    every = played(whole, 'A'); assert every and played(part, 'A') == every and played(part, 'S2') == [n for n in every if n[0] >= 4] != []


EMPTY = dict(voices=[dict(voice='S', kind='not mentioned', group='')], renames=[], reading_options=[], settings=dict(tempo=''), confirmed=False, unclear=[])


@pytest.mark.parametrize('part, nothing', [
    ({}, True), (dict(confirmed=True), False), (dict(unclear=['x']), False), (dict(renames=[{}]), False), (dict(percussion=[dict(staff='a', sound='')]), True),
    (dict(percussion=[dict(staff='a', sound='clap')]), False), (dict(settings=dict(tempo='90')), False), (dict(reading_options=['drumNotation']), False),
    (dict(voices=[dict(voice='S', kind='sung', group='')]), False), (dict(voices=[dict(voice='S', kind='not mentioned', group='', timbre='violin')]), False),
    (dict(voices=[dict(voice='S', kind='not mentioned', group='high')]), False), (dict(voices=[dict(voice='S', kind='not mentioned', group='', bars='3-4')]), False)])
def test_an_answer_the_model_makes_nothing_of(part, nothing):
    assert answer.nothing_of(dict(EMPTY, **part), []) == nothing
    assert not answer.nothing_of(EMPTY, ['drumNotation'])             # it takes an option back


@pytest.mark.parametrize('form, done', [('page 1 system 1 staff 1 bar 2 is S Solo', True), ('', False)])
def test_such_an_answer_is_read_once_more_and_else_said_to_be_not_understood(tmp_path, monkeypatch, capsys, form, done):
    out = answered(tmp_path, monkeypatch, EMPTY, form); told = capsys.readouterr().out
    assert bool(out.get('systems')) == done and ('NOT understood' in told) == (not done) and bool(out['unclear']) == (not done)


@pytest.mark.parametrize('said, form, want', [
    ('第一頁第一個系統最下面那行是男中音', 'page 1 system 1 staff last is Bar', [None, 'Bar']), ('第一頁第一個系統第二行是男中音', 'page 1 system 1 staff last is Bar', None),
    ('page 1 system 1, the lowest staff is a baritone', 'page 1 system 1 staff last is Bar', [None, 'Bar']),
    # the model counted the staves itself: right, and one too few
    ('In the first system of page 1 the lowest staff is a baritone', 'page 1 system 1 staff 2 is Bar', [None, 'Bar']), ('第一頁第二個系統最下面那行是男中音', 'page 1 system 2 staff 1 is Bar', None)])
def test_the_bottom_staff_has_the_number_the_page_gives_it(tmp_path, monkeypatch, said, form, want):
    got = answered(tmp_path, monkeypatch, dict(EMPTY, renames=[dict(layout='L1', names=['S', 'S'], pages='1', systems='1')]), form, said)
    assert ((got.get('systems') or {}).get('p1.s0') or {}).get('staves') == want or want is None and got['unclear']


@pytest.mark.parametrize('said, names', [('最上面那行是女高音獨唱', ['S', 'S']), ('最下面那行是女聲', ['S', 'A']), ('最下面那行是第二女高音', ['S', 'S']), ('第 7 頁最下面那行是女低音', ['S', 'A'])])
def test_a_whole_layout_that_says_less_than_the_user_is_not_taken(tmp_path, monkeypatch, said, names):
    got = answered(tmp_path, monkeypatch, dict(EMPTY, renames=[dict(layout='L1', names=names)]), '', said)
    assert not got.get('systems') and got['unclear'] == [said]


@pytest.mark.parametrize('form, done', [('page 1 system 1 staff 1 is S Solo', True), ('', False)])
def test_a_layout_that_is_not_there_may_be_one_staff_said_in_other_words(tmp_path, monkeypatch, capsys, form, done):
    out = answered(tmp_path, monkeypatch, dict(EMPTY, renames=[dict(layout='L1', names=['S', 'A', 'B'], pages='1', systems='1')]), form, '第一頁第一個系統最上面那行是女高音獨唱'); told = capsys.readouterr().out
    assert bool(out.get('systems')) == done and len(out['unclear']) == (not done) and ('has 2 staves, the answer names 3' in told) == (not done)
