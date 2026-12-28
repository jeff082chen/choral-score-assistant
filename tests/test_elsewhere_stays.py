"""What the user says of one bar changes no file and no note elsewhere (rules: lines-as-read, given-length-ends), and the reply names what does
change: what is cut off, the ties into and out of the bar, the note no line has room for."""
import json, os, re, sys
from fractions import Fraction as F
import mido, pytest
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline')]
import answer, as_read, export, fuse, playing_order, rules
from test_forms_take_effect import drawn  # noqa: F401  (the piece: S and A in chords, T and B one note at a time; 16 bars of 4 beats)


def sounds(data):
    """{(bar from 0, beat, pitch, how long)} of a MIDI file, by the clock of 4 beats a bar"""
    import io
    m = mido.MidiFile(file=io.BytesIO(data)); out, on, t = [], {}, 0
    for x in mido.merge_tracks(m.tracks):
        t += x.time
        if x.type == 'note_on' and x.velocity:
            on.setdefault(x.note, []).append(t)
        elif x.type in ('note_on', 'note_off') and on.get(x.note):
            a = on[x.note].pop(0); out.append((round(a / m.ticks_per_beat, 2), x.note, round((t - a) / m.ticks_per_beat, 1)))
    return sorted(out)


def moved(notes, after, by):
    return sorted((round(t + by, 2) if t >= after else t, p, d) for t, p, d in notes)


@pytest.fixture
def told(drawn, capsys):  # noqa: F811
    def say(line):
        (drawn.root / 'answers.json').unlink(missing_ok=True); before = drawn.files(); drawn.read(); capsys.readouterr(); drawn.step(answer.main, line)
        said = capsys.readouterr().out; assert 'NOT ' not in said, said
        return before, drawn.files(), said
    return say


@pytest.mark.parametrize('line, first, last, by', [('bar 12 is 3 beats long', 44, 48, -1), ('bar 12 is 8 beats long', 44, 48, 4), ('bar 12 note 3 T add E5', 44, 48, 0), ('bar 12 note 3 T set G4', 44, 48, 0),
                                                   ('bar 12 note 3 S drop', 44, 48, 0), ('bar 12 beat 2.5 T insert E5 len 0.5', 44, 48, 0), ('leave out bars 6-7', 20, 28, -8)])
def test_no_file_comes_or_goes_and_every_other_bar_stays(told, line, first, last, by):
    before, after, _ = told(line); assert before.keys() == after.keys() and after != before
    for name in before:
        rest = lambda notes, end: [n for n in notes if not first <= n[0] < end]
        assert moved(rest(sounds(before[name]), last), last, by) == rest(sounds(after[name]), last + by), name


def test_a_written_note_goes_into_a_line_that_is_free_and_else_the_reply_says_where_it_is(told):
    _, after, said = told('bar 12 note 3 T add E5'); there = lambda name: {p for t, p, _ in sounds(after[name]) if t == 46}
    assert re.search(r'bar 12, beat 3: E5 is in the file of T, but not in all.mid: T has 1 line, and it has a note at that moment', said), said
    assert 76 in there('T.mid') and 76 not in there('all.mid') and there('T.mid') - {76} <= there('all.mid')       # the note read there stays in all.mid
    _, after, said = told('bar 12 note 3 S add E6'); assert 'S has 2 lines, and all of them have a note' in said and there('S.mid') - {88} <= there('S-upper.mid') | there('S-lower.mid')


def test_the_same_bar_with_a_line_that_is_free(told):
    _, after, said = told('bar 12 note 3 S drop\nbar 12 beat 3 S insert E5 len 1'); assert 'not in the files of its lines' not in said
    assert 76 in {p for t, p, _ in sounds(after['S-upper.mid']) if t == 46}


@pytest.mark.parametrize('first, then', [('bar 12 swap S', 'bar 12 note 3 S add E6'), ('bar 12 note 3 S add E6', 'bar 12 swap S'), ('bar 12 swap S', 'bar 12 is 3 beats long')])
def test_lines_that_cross_and_an_answer_about_the_same_bar_both_hold(drawn, capsys, first, then):  # noqa: F811
    def files(*lines):
        (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read()
        for x in lines:
            capsys.readouterr(); drawn.step(answer.main, x); out = capsys.readouterr().out; assert 'NOT ' not in out, out
            now = drawn.files()
        return now, out
    here = lambda f, name, a=44, b=47: [x[:2] for x in sounds(f[name]) if a <= x[0] < b]
    (both, said), (plain, _) = files(first, then), files(then if 'swap' in first else first)
    assert here(both, 'S.mid') == here(plain, 'S.mid') and here(both, 'S-upper.mid') != here(plain, 'S-upper.mid')          # the notes as the one answer says, in the lines the other way round
    assert ('all of them have a note' in said) == ('add' in then)
    assert {k: here(both, k, 0, 44) for k in both} == {k: here(plain, k, 0, 44) for k in plain}


# one staff, by hand: what notes held over the bar lines come to
def note(on, dur, p, tie=False):
    return dict(onset=str(on), dur=str(dur), rest=False, pitches=[p], ties=[tie], fermata=False)


def system(lengths, bars, given=()):
    st = dict(bars=[dict(events=e, status='agree', src='homr') for e in bars])
    return dict(page=1, system=0, ncol=len(bars), lengths=[str(x) for x in lengths], length_by=['answer' if c in given else 'agree' for c in range(len(bars))], staves=[st], keys=[0] * len(bars), repeats=[[0, 0]] * len(bars), metre_a=[[4, 4]] * len(bars), extents=[[100 * c, 100 * c + 100] for c in range(len(bars))], conflicts=[])


VOICES = dict(voices=['S'], systems=[dict(page=1, system=0, staves=[dict(role='voice', voices=['S'])], evidence={})])
C, D, E = ('C', 0, 4), ('D', 0, 4), ('E', 0, 4)


def told_of(was, now, bars, more=None):
    new = system(now, more or bars, [c for c in range(len(now)) if now[c] != was[c]]); fused = dict(systems=[new]); as_read.keep(fused['systems'], [system(was, bars)])
    return as_read.cut_off(fused['systems']), as_read.ties(fused, VOICES), as_read.elsewhere(fused, VOICES)


def test_a_tie_out_of_a_bar_made_longer_breaks():
    cut, ties, _ = told_of([4, 4, 4], [4, 6, 4], [[note(0, 4, C)], [note(0, 4, D, True)], [note(0, 4, D)]])
    assert cut == [] and ties == ['S: the tie into bar 3 breaks: D4 begins anew there; before that it sounds for the first 4 beats of bar 2']


def test_a_tie_that_finds_its_partner_with_the_new_length():
    _, ties, _ = told_of([5, 4], [4, 4], [[note(0, 4, D, True)], [note(0, 4, D)]]); assert ties == ['S: D4 at the beginning of bar 2 is held on from bar 1 now, not begun anew']


def test_a_note_from_before_that_ends_in_another_bar():
    _, ties, _ = told_of([4, 4, 4], [4, 6, 4], [[note(0, 4, D, True)], [note(0, 4, D, True)], [note(0, 4, D)]])
    assert 'S: D4 of bar 1 (beat 1) ends in bar 2 now: the tie breaks there, and it sounds for the first 4 beats of bar 2 (as read: held on to bar 3)' in ties and any('the tie into bar 3 breaks: D4 begins anew there' in x for x in ties)


def test_what_sounds_past_the_end_is_cut_and_named():
    bars = [[note(0, 2, C), note(2, 2, D)], [note(0, 4, E)]]; cut, ties, there = told_of([4, 4], [F(5, 2), 4], bars)
    assert cut == ['bar 1, staff 1 from the top, cut off at the end of the bar: D4 (beat 3) is 1.5 beats shorter than it was read'] and ties == [] and there == []
    cut = told_of([4, 4], [2, 4], bars)[0]; assert cut[0].endswith('D4 (beat 3) begins behind the end and is left out')


def test_a_note_that_stood_behind_the_end_of_its_own_bar_is_back_in_it():
    _, ties, there = told_of([2, 4], [4, 4], [[note(0, 2, C), note(2, 2, D)], [note(0, 4, E)]])
    assert ties == ['S: D4 on beat 1 of bar 2 is a note of bar 1: as read it stood behind the end of that bar and sounded in bar 2. It is not in bar 2 now'] and there[0][0] == 'home'


@pytest.mark.parametrize('own, bar, still', [([note(0, 2, C)], [note(0, 4, D)], ' at that moment'), ([note(0, 2, C)], [note(0, 1, D), note(1, 3, E)], ' at that moment'), ([note(0, 2, C)], [note(1, 3, D)], ''), ([note(0, 2, C)], [note(0, 4, E)], ''),
                                             ([note(0, 3, C)], [note(0, 4, D)], ', from beat 1 on,'), ([note(0, 3, C)], [note(0, F(1, 2), E), note(F(1, 2), 3, D)], ', from beat 1.5 on,'), ([note(0, 3, C)], [note(0, 1, D), note(1, 3, D)], ' at that moment'),
                                             ([note(0, 3, C)], [note(0, 1, D), note(1, 3, E)], ''), ([note(0, 3, C)], [note(0, 4, D), note(1, 3, D)], ' at that moment')])
def test_where_that_bar_has_the_same_note_itself_the_reply_says_that_it_stays_and_from_when_it_sounds(own, bar, still):
    at = own[-1]['dur']; _, ties, _ = told_of([2, 4], [4, 4], [[*own, note(at, 4 - int(at), D)], bar]); line, = [x for x in ties if 'is a note of bar 1' in x]
    assert line.endswith('It is not in bar 2 now' + f'. The D4 bar 2 has of its own{still} is still there' * bool(still))


def test_the_note_that_sounds_there_may_be_held_on_from_the_bar_before():
    _, ties, _ = told_of([2, 4], [4, 4], [[note(0, 2, C), note(2, 2, D, True)], [note(0, 4, D)]]); line, = ties
    assert line.endswith('It is not in bar 2 now. A D4 held on from bar 1 still sounds there')


def test_a_note_cut_at_the_end_keeps_its_tie():
    _, ties, _ = told_of([4, 4], [3, 4], [[note(0, 4, D, True)], [note(0, 4, D)]]); assert ties == []


def test_without_an_answer_about_a_bar_nothing_is_reckoned_twice():
    fused = dict(systems=[system([4], [[note(0, 4, C)]])]); assert as_read.of(fused, VOICES, playing_order.said_order({}, fused['systems'])[0]) is None and as_read.elsewhere(fused, VOICES) == []
    assert export.lines_read(fused, VOICES, {}) is None


@pytest.mark.parametrize('answered', ['length', 'edits', 'swaps', 'rests', 'order'])
def test_each_kind_of_answer_about_a_bar_leaves_the_lines_as_read(answered):
    """in how many lines: by the piece without that answer. Three chords both engines read alike are enough to divide"""
    two = [dict(note(q, 1, C), pitches=[C, E], ties=[False, False]) for q in range(4)]; one = [note(q, 1, C) for q in range(4)]
    s = system([4, 4], [one, two if answered == 'length' else one], [1] if answered == 'length' else []); v = json.loads(json.dumps(VOICES)); said = {}
    if answered == 'length':
        s['as_read'] = system([4, 4], [one, one])
    elif answered == 'rests':
        s['rests'] = {1: dict(before=2)}
    elif answered == 'order':
        said = dict(left_out=[(0, 0)])
    else:
        v['systems'][0]['staves'][0][answered] = [dict(col=1, onset=str(q), staff=0, op='add', pitches=[E]) if answered == 'edits' else dict(col=1, onset='0', voice='voice:S') for q in range(4)]
    assert export.lines_read(dict(systems=[s]), v, said) == {'S': 1}


def test_an_answer_about_who_sings_a_staff_is_none_about_a_bar():
    v = json.loads(json.dumps(VOICES)); v['systems'][0]['staves'][0]['answered'] = True
    assert as_read.of(dict(systems=[system([4], [[note(0, 4, C)]])]), v, {}) is None


def test_switched_off_the_lines_go_by_the_piece_as_it_is_now(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'lines-as-read'}); s = system([4], [[note(0, 4, C)]], [0]); s['as_read'] = system([5], [[note(0, 5, C)]]); assert export.lines_read(dict(systems=[s]), VOICES, {}) is None


def test_switched_off_a_note_sounds_past_the_given_end(monkeypatch):
    fused = dict(systems=[system([2, 4], [[note(0, 4, C)], [note(0, 4, D)]], [0])]); f = lambda: export.build(fused, VOICES, None)[1]['S'][0][0]['dur']
    assert f() == 2; monkeypatch.setattr(rules, 'SKIP', {'given-length-ends'}); assert f() == 4


def test_the_fusion_without_the_lengths_is_kept_only_with_a_bar_that_has_one(drawn):  # noqa: F811
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); drawn.step(answer.main, 'bar 12 is 3 beats long'); drawn.step(fuse.main)
    ss = json.loads((drawn.root / 'work' / 'fused.json').read_text())['systems']; assert [i for i, s in enumerate(ss) if s.get('as_read')] == [2]
    assert ss[2]['lengths'][3] == '3' and ss[2]['as_read']['lengths'][3] == '4' and 'as_read' not in ss[2]['as_read']
    (drawn.root / 'answers.json').unlink(missing_ok=True)


# what a written note counts as
def in_lines(events, k, order=None, bars=1):
    """the lines of a voice of k lines, one bar played over and over: [[(start, pitch)]]"""
    per = [[dict(onset=F(on), dur=F(d), notes=[(p, False) for p in ps], fermata=False, hand=set(hand)) for on, d, ps, hand in events]] + [[]] * (bars - 1); bs = [dict(L=F(4))] * bars; order = order or [0]
    return [[(int(n[0]), n[2]) for n in l] for l in export.voice_lines(export.flatten(bs, order, per)[0], bs, order, per, count=k)]


def test_what_was_read_stays_in_the_lines_and_what_was_written_goes_where_one_is_free():
    assert in_lines([(0, 1, [60, 67], [60]), (1, 1, [65], [])], 1) == [[(0, 67), (1, 65)]]
    assert in_lines([(0, 1, [60, 67], [60]), (1, 1, [62, 65, 69], [62])], 2) == [[(0, 67), (1, 69)], [(0, 60), (1, 65)]]           # one has room, the other not: each by itself
    assert in_lines([(0, 1, [60, 67], [60])], 1, [0, 0]) == [[(0, 67), (4, 67)]]


@pytest.mark.parametrize('edits, hand', [([dict(op='add', pitches=[E])], {E}), ([dict(op='add', pitches=[E]), dict(op='add', pitches=[D])], {E, D}), ([dict(op='set', pitches=[C, E])], {E}),
                                         ([dict(op='set', pitches=[D, E])], set()), ([dict(op='insert', pitches=[E], dur='1')], {E})])
def test_a_note_written_in_the_place_of_a_read_one_is_no_added_one(edits, hand):
    assert {p for e in export.by_hand([note(0, 4, C)], [dict(e, onset='0') for e in edits]) for p in e.get('hand') or []} == hand


def test_a_note_too_many_in_a_bar_with_a_given_length_is_listed_also_of_a_voice_of_one_line():
    chord = dict(note(0, 4, C), pitches=[C, E], ties=[False, False])
    for given in ([], [0]):
        fused = dict(systems=[system([4], [[chord]], given)]); bars, per, _, _ = export.build(fused, VOICES, None); parts = {'S': export.sung(bars, [0], per['S'])[0]}
        _, of, leaves = export.tracks_of(parts, per, bars, [0], {}, True, None, {'S': 1}); assert [x['note'] for x in export.in_no_line(bars, [0], parts, of, leaves, None, {}, export.answered_bars(bars, per))] == ['E4'] * bool(given)


def test_a_sign_of_rests_counts_for_the_lines_as_it_was_read():
    two = [dict(note(q, 1, C), pitches=[C, E], ties=[False, False]) for q in range(4)]; s = system([4, 4], [two, [note(0, 4, C)]]); s['rests'] = {0: {'is': 3}}
    assert export.lines_read(dict(systems=[s]), VOICES, {}) == {'S': 2}


def test_the_bar_a_note_ends_in_is_the_one_whose_end_it_reaches():
    _, ties, _ = told_of([4, 4, 4, 4], [4, 6, 4, 4], [[note(0, 4, D, True)], [note(0, 4, D, True)], [note(0, 4, D)], [note(0, 4, C)]]); assert 'as read: held on to bar 3' in ties[0]


def test_only_what_the_named_bars_do_is_told():
    bars = [[note(0, 4, D, True)], [note(0, 4, D)], [note(0, 4, E, True)], [note(0, 4, E, True)], [note(0, 4, E)], [note(0, 2, C), note(2, 2, D)], [note(0, 4, C)]]; was, now = [4, 4, 4, 4, 4, 2, 4], [6, 4, 4, 6, 4, 4, 4]
    fused = dict(systems=[system(now, bars, [0, 3, 5])]); as_read.keep(fused['systems'], [system(was, bars)]); f = lambda *ns: as_read.ties(fused, VOICES, set(ns))
    assert [x[:30] for x in f(1)] == ['S: the tie into bar 2 breaks: '] and len(f(4)) == 2 and any('E4 of bar 3' in x for x in f(4)) and [x[:20] for x in f(6)] == ['S: D4 on beat 1 of b'] and len(f(1, 4, 6)) == 4 == len(as_read.ties(fused, VOICES))


def test_bars_of_rest_put_in_keep_the_numbers():
    new = system([4, 6, 4], [[note(0, 4, C)], [note(0, 4, D, True)], [note(0, 4, D)]], [1]); new['rests'] = {0: dict(before=3)}; fused = dict(systems=[new])
    as_read.keep(fused['systems'], [system([4, 4, 4], [[note(0, 4, C)], [note(0, 4, D, True)], [note(0, 4, D)]])]); assert as_read.ties(fused, VOICES, {5}) == ['S: the tie into bar 6 breaks: D4 begins anew there; before that it sounds for the first 4 beats of bar 5']


def test_the_reply_goes_by_the_answers_before_too_and_tells_what_is_new(drawn, capsys):  # noqa: F811
    def say(*lines):
        (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read()
        for x in lines:
            capsys.readouterr(); drawn.step(answer.main, x); drawn.read()
        return capsys.readouterr().out
    first = 'bar 12 note 3 T add E5'; there = 'is in the file of T, but not'
    assert there not in say(first, 'bar 10 is 3 beats long') and say(first, 'bar 13 note 1 T add E5').count(there) == 1
    assert 'bar 13, beat 1: E5 ' + there in say('before bar 10 rest 2 bars', 'bar 13 note 1 T add E5') and 'bar 14, beat 2' not in say(first)
    assert 'bar 14, staff 2 from the top, cut off' in say('before bar 10 rest 2 bars', 'bar 14 is 3 beats long')
    assert there not in say(first + '\nbar 12: B, T')          # who sings it is another now: the voices are read anew first
    (drawn.root / 'answers.json').unlink(missing_ok=True)


def test_the_report_names_what_is_cut_and_what_becomes_of_the_ties():
    s = system([3, 4], [[note(0, 4, D, True)], [note(0, 4, D)]], [0]); s['as_read'] = system([4, 4], [[note(0, 4, D)], [note(0, 4, D)]]); got = as_read.told(dict(systems=[s]), VOICES)
    assert len(got) == 2 and 'cut off at the end' in got[0] and 'held on from bar 1' in got[1]


def test_of_several_answers_about_lengths_the_new_one_is_told(drawn, capsys):  # noqa: F811
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); drawn.step(answer.main, 'bar 10 is 3 beats long'); drawn.read(); capsys.readouterr(); drawn.step(answer.main, 'bar 12 is 3 beats long')
    said = capsys.readouterr().out; assert 'bar 12, staff 1' in said and 'bar 10, staff' not in said
    (drawn.root / 'answers.json').unlink(); drawn.read(); capsys.readouterr(); drawn.step(answer.main, 'before bar 10 rest 2 bars\nbar 13 note 1 T add E5')
    assert 'bar 13, beat 1: E5 is in the file of T, but not' in capsys.readouterr().out          # in the numbers the answer was given in
    (drawn.root / 'answers.json').unlink()


def test_a_section_with_numbered_parts_has_as_many_lines_as_parts():
    chord = dict(note(0, 4, C), pitches=[C, E], ties=[False, False]); v = json.loads(json.dumps(VOICES)); v['voices'] = ['S', 'S1', 'S2']
    v['systems'][0]['staves'][0]['edits'] = [dict(col=0, onset='0', staff=0, op='add', pitches=[D])]; got = export.written_in_no_line(dict(systems=[system([4], [[chord]])]), v, {})
    assert [(x['voice'], x['note'], k) for x, k in got] == [('S', 'D4', 2)]


def test_the_review_list_goes_by_the_lines_as_read(drawn, monkeypatch):  # noqa: F811
    import review
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); drawn.step(answer.main, 'bar 12 is 3 beats long'); drawn.files(); drawn.read(); got = []; f = export.tracks_of
    monkeypatch.setattr(export, 'tracks_of', lambda *a, **k: (got.append(k.get('count')), f(*a, **k))[1]); monkeypatch.setattr(sys, 'argv', ['review.py', str(drawn.root)]); review.main(); (drawn.root / 'answers.json').unlink()
    assert got[-1] == {'S': 2, 'T': 1}, got


def test_the_report_has_it_under_the_lengths(tmp_path, monkeypatch):
    import run
    from test_run_report import _piece
    _piece(tmp_path); (tmp_path / 'answers.json').write_text(json.dumps(dict(lengths={'p1.s0.b1': 3}))); monkeypatch.setattr(run.breves, 'reported', lambda *a: ['- the length']); monkeypatch.setattr(run.as_read, 'told', lambda *a: ['bar 2 is cut'])
    run.report(str(tmp_path)); assert '## Bars whose length you gave\n\n- the length\n- Bar 2 is cut.\n' in (tmp_path / 'out' / 'report.md').read_text()


def test_a_long_note_whose_tie_breaks_in_a_bar_made_longer_stays_in_the_lines(monkeypatch):
    """044: the user is right about the bar, the notes read do not fill it. As a tied note without a partner all of the long note was in no line (tied-note-no-line)"""
    bars = [[note(0, 4, D, True)], [note(0, 2, D, True), note(2, 2, D, True)], [note(0, 4, D)]]; fused = dict(systems=[system([4, 6, 4], bars, [1])]); f = lambda x: export.build(x, VOICES, None)
    def lines(x):
        bs, per, _, _ = f(x); order = [0, 1, 2]; return [[(int(n[0]), int(n[1])) for n in l] for l in export.voice_lines(export.sung(bs, order, per['S'])[0], bs, order, per['S'], count=1)]
    assert lines(fused) == [[(0, 8), (10, 4)]]                                                     # the tie inside the bar holds, the one out of it does not
    assert lines(dict(systems=[system([4, 4, 4], bars, [1])])) == [[(0, 12)]]                      # it reaches the end of the bar: nothing breaks
    assert lines(dict(systems=[system([4, 6, 4], bars)])) == [[(10, 4)]]                           # no answer about the bar: as it was
    monkeypatch.setattr(rules, 'SKIP', {'given-length-ends'}); assert lines(fused) == [[(10, 4)]]


def test_a_note_of_a_chord_that_is_not_tied_stays_untied():
    two = [dict(note(0, 4, C), pitches=[C, D], ties=[True, False])]; b = [two, [dict(note(0, 4, C), pitches=[C, D], ties=[False, False])]]
    assert export.build(dict(systems=[system([4, 4], b, [0])]), VOICES, None)[1]['S'][0][0]['notes'] == [(62, False), (60, True)]


def test_the_reply_says_what_a_bar_left_out_does_to_the_notes_held_into_it_and_out_of_it():
    bars = [[note(0, 4, C, True)], [note(0, 4, C, True)], [note(0, 4, C)], [note(0, 4, D)]]; s = system([4] * 4, bars); f = lambda gone: as_read.left_out(dict(systems=[s]), VOICES, gone)
    assert f({1}) == ['S: the tie into bar 2 breaks: C4 begins anew there, for the bar it was held from is left out']
    assert f({3}) == ['S: C4 of bar 1 (beat 1) sounds to beat 5 of bar 2 now: it was held into a bar that is left out'] and f({4}) == []
    s['staves'][0]['bars'][1]['events'] = [note(0, 4, D)]; s['staves'][0]['bars'][2]['events'] = [note(0, 4, E)]; assert f({3}) == []


def test_the_reply_to_leaving_a_bar_out_tells_it_once(drawn, capsys):  # noqa: F811
    (drawn.root / 'answers.json').unlink(missing_ok=True); drawn.read(); f = drawn.root / 'work' / 'fused.json'; d = json.loads(f.read_text()); n = 0
    for s in d['systems']:
        for c in range(s['ncol']):
            n += 1
            if n in (11, 12):
                for x in ('events', 'a', 'h'):
                    if s['staves'][-1]['bars'][c].get(x) is not None:
                        s['staves'][-1]['bars'][c][x] = [note(0, 4, C, n == 11)]
    f.write_text(json.dumps(d)); capsys.readouterr(); drawn.step(answer.main, 'leave out bar 11'); assert ': the tie into bar 12 breaks: C4 begins anew there, for the bar it was held from is left out' in capsys.readouterr().out
    drawn.step(answer.main, 'tempo 90'); assert 'breaks' not in capsys.readouterr().out


def test_the_notes_that_have_their_line_again_are_told_in_one_sentence_a_bar():
    """182: the F4 of a bar said to be longer stood in the next one and took the room of its C4 and E4"""
    chord = lambda on, dur, *ps: dict(note(on, dur, C), pitches=list(ps), ties=[False] * len(ps))
    was = [[chord(0, 4, C, E)], [note(0, 4, D), chord(4, 4, ('F', 0, 4), ('B', 0, 3))], [chord(0, 4, C, E)]]; new = system([4, 8, 4], was, [1]); fused = dict(systems=[new]); as_read.keep(fused['systems'], [system([4, 4, 4], was)])
    said = as_read.lines_again(fused, VOICES); assert said == ['bar 3, notes that are back in all.mid and in the files of the lines: 1 of S; in another line, or longer or shorter there: 1 of S (as read, a note that does not belong there took their room, or their tie led nowhere)']
    assert as_read.lines_again(fused, VOICES, {3}) == [] and as_read.lines_again(fused, VOICES, {2}) == said and said[0] in as_read.told(fused, VOICES)
    assert as_read.lines_again(dict(systems=[system([4, 4, 4], was)]), VOICES) == []


def test_a_tie_that_is_told_by_itself_is_not_told_again_by_the_lines():
    was = [[note(0, 4, C, True)], [note(0, 4, C, True)], [note(0, 4, C)]]; new = system([4, 6, 4], was, [1]); fused = dict(systems=[new]); as_read.keep(fused['systems'], [system([4, 4, 4], was)])
    assert as_read.ties(fused, VOICES) and as_read.lines_again(fused, VOICES) == []


def test_the_bar_the_user_named_is_not_counted_among_the_others():
    chord = lambda on, dur, *ps: dict(note(on, dur, C), pitches=list(ps), ties=[False] * len(ps)); F4, B3 = ('F', 0, 4), ('B', 0, 3)
    was = [[note(0, 4, D), chord(4, 4, F4, B3)], [chord(0, 4, C, E), chord(4, 4, F4, B3)], [chord(0, 4, C, E)]]; new = system([8, 8, 4], was, [0, 1]); fused = dict(systems=[new]); as_read.keep(fused['systems'], [system([4, 4, 4], was)])
    said = as_read.lines_again(fused, VOICES); assert said and all(x.startswith('bar 3,') for x in said)


def test_bars_of_which_the_same_is_said_are_told_together():
    chord = lambda on, dur, *ps: dict(note(on, dur, C), pitches=list(ps), ties=[False] * len(ps)); late = [note(0, 4, D), chord(4, 4, ('F', 0, 4), ('B', 0, 3))]
    was = [late, [chord(0, 4, C, E)], late, [chord(0, 4, C, E)]]; new = system([8, 4, 8, 4], was, [0, 2]); fused = dict(systems=[new]); as_read.keep(fused['systems'], [system([4] * 4, was)])
    said = as_read.lines_again(fused, VOICES); assert len(said) == 1 and said[0].startswith('bars 2, 4, notes that are back')
