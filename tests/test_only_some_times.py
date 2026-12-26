"""Bars a voice sings only some of the times they are played (answers.json order "only"): said in words, asked about where the page
prints it, played, reported."""
import json, os, sys
from fractions import Fraction as F
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, export, kept, places, playing_order as P, questions  # noqa: E402
from test_what_was_confirmed import look, score  # noqa: E402

SYSTEMS = [dict(page=1, system=0, ncol=4, lengths=['4'] * 4), dict(page=1, system=2, ncol=4, lengths=['4'] * 4)]
at = lambda a, b, vs, n: {'from': a, 'to': b, 'voices': vs, 'times': n}


# ---- said
@pytest.mark.parametrize('said, want', [
    ('S sings bars 2-6 only the 2nd time', at('p1.s0.b1', 'p1.s2.b1', ['S'], [2])),
    ('S Solo and A1 sing bar 3 only the last time.', at('p1.s0.b2', 'p1.s0.b2', ['S Solo', 'A1'], 'last')),
    ('S, A sing bars 2 to 3 only on the first and third times', at('p1.s0.b1', 'p1.s0.b2', ['S', 'A'], [1, 3])),
    ('S-solo sings bar 3 only the last time', at('p1.s0.b2', 'p1.s0.b2', ['S-solo'], 'last')),
    ('B sings page 1 system 2 bar 1 - page 1 system 2 bar 3 only the second time', at('p1.s2.b0', 'p1.s2.b2', ['B'], [2])),
    ('S 第 2-6 小節只在第 2 次唱', at('p1.s0.b1', 'p1.s2.b1', ['S'], [2])), ('S、A 唱第 3 小節，只在最後一次', at('p1.s0.b2', 'p1.s0.b2', ['S', 'A'], 'last')),
    ('S 第 2-3 小節只在第一、三次唱', at('p1.s0.b1', 'p1.s0.b2', ['S'], [1, 3]))])
def test_it_is_said_in_words(said, want):
    out = {}; told, bad, rest = P.take(said, SYSTEMS, out)
    assert out['order']['only'] == [want] and len(told) == 1 and not bad and not rest.strip(' .')


def test_every_time_takes_it_back_for_that_voice_alone():
    out = {}; P.take('S, A sing bars 2-6 only the 2nd time', SYSTEMS, out); P.take('A sings bars 3-4 every time', SYSTEMS, out)
    assert out['order']['only'] == [at('p1.s0.b1', 'p1.s2.b1', ['S'], [2])]
    P.take('S sings bars 6-8 only the last time', SYSTEMS, out); assert out['order']['only'] == [at('p1.s2.b1', 'p1.s2.b3', ['S'], 'last')]
    P.take('S sings bar 1 only the 2nd time', SYSTEMS, out); assert len(out['order']['only']) == 2
    P.take('S sings bars 2-3 only the 2nd time', SYSTEMS, out); P.take('S sings bars 3-4 only the 3rd time', SYSTEMS, out)       # they share bar 3
    assert [x['times'] for x in out['order']['only'] if x['from'] in ('p1.s0.b1', 'p1.s0.b2')] == [[3]]
    P.take('S 第 1-8 小節每次都唱', SYSTEMS, out); assert out['order']['only'] == []
    n = P.MOST_TIMES; assert P.take(f'S sings bar 1 only the {n}th time', SYSTEMS, {})[0] and P.take(f'S sings bar 1 only the {n + 1}th time', SYSTEMS, {})[1]
    assert 'S: bar 1 only' in P.take('S sings bar 1 only the 2nd time', SYSTEMS, {})[0][0] and 'S: bars 1-2 only' in P.take('S sings bars 1-2 only the 2nd time', SYSTEMS, {})[0][0]


@pytest.mark.parametrize('said, why', [('S sings bars 6-2 only the 2nd time', 'comes before'), ('S sings bars 2-60 only the 2nd time', 'no bar 60'), ('S sings bars 2-6 only the 0th time', 'from 1 to')])
def test_what_cannot_be_is_told(said, why):
    out = {}; told, bad, _ = P.take(said, SYSTEMS, out); assert not told and why in bad[0] and not (out.get('order') or {}).get('only')


def test_in_other_words_the_bars_and_the_times_must_be_the_user_s_or_the_question_s():
    q = dict(kind='playing order', note='If S should sing them only then, answer "S sings bars 2-6 only the 2nd time". Please look where it ends: bar 6 ')
    def forms(said, form, qs=()):
        out = {}; answer.in_forms([said], said, list(qs), SYSTEMS, dict(systems=[dict(staves=[]) for _ in SYSTEMS]), out, lambda *_: dict(forms=[dict(part=1, form=form)])); return (out.get('order') or {}).get('only')
    form = 'S sings bars 2-6 only the 2nd time'
    assert forms('女高音第二到第六小節反覆那一次才唱，也就是第二次', form) and forms('the sopranos join when it is repeated', form, [q])
    assert not forms('the sopranos sing 2 to 6 on the repeat', 'S sings bars 2-6 only the 3rd time') and not forms('the sopranos, second time', form)
    assert not forms('yes', 'S sings bars 2-7 only the 2nd time', [q]) and not forms('yes', 'S sings bars 2-6 only the 3rd time', [q])


# ---- played
def test_the_times_are_those_the_passage_is_come_into():
    assert P.passes([0, 1, 2, 1, 2, 3], 1, 2) == [(1, 1), (2, 1), (3, 2), (4, 2)]
    assert P.passes([0, 1, 2, 3, 1, 2, 4], 1, 4) == [(1, 1), (2, 1), (3, 1), (4, 2), (5, 2), (6, 2)]        # gone back inside it, a first ending left out
    assert P.passes([0, 1, 1, 2], 1, 1) == [(1, 1), (2, 2)] and P.passes([5, 6], 1, 2) == []


def test_a_first_ending_is_not_sung_the_last_time_because_it_is_played_only_once():
    """the bars 0-3, bar 2 the first ending: sung only the last time, the voice is silent in it. Counted bar by bar it would sing it"""
    order = [0, 1, 2, 0, 1, 3]; off, bad = P.resting(order, dict(only=[at(0, 3, ['Solo'], 'last')]), ['Solo', 'S'])
    assert off == {'Solo': {0, 1, 2}} and not bad


def bars(n):
    return [dict(L=F(4), swaps=[]) for _ in range(n)]


def events(*notes):
    """a bar each: (pitch, tied on)"""
    return [[dict(onset=F(0), dur=F(4), fermata=False, notes=[n])] for n in notes]


def test_the_voice_rests_the_other_times_and_a_tie_into_them_ends_there():
    ev = events((60, True), (60, True), (60, False)); order = [0, 1, 2, 0, 1, 2]
    off = P.resting(order, dict(only=[at(1, 1, ['S'], [2])]), ['S'])[0]['S']; assert off == {1}
    notes, _, total = export.sung(bars(3), order, ev, off)
    assert notes == [(0, 4, 60), (8, 4, 60), (12, 12, 60)] and total == 24


def test_the_lines_of_a_divided_voice_rest_with_it():
    ev = [[dict(onset=F(k), dur=F(1), fermata=False, notes=[(60, False), (64, False), (67, False)], added={67}, unsure=set()) for k in range(4)] for _ in range(3)]
    order = [0, 1, 0, 1, 2]; off = P.resting(order, dict(only=[at(0, 1, ['S'], [2])]), ['S'])[0]
    parts = {'S': export.sung(bars(3), order, ev, off['S'])[0]}
    tracks, _, leaves = export.tracks_of(parts, {'S': ev}, bars(3), order, {}, off=off)
    assert len(leaves) > 1 and all(n and min(x[0] for x in n) == 8 for _, n in leaves) and all(min(x[0] for x in n) == 8 for n in tracks.values())


def test_a_name_stands_for_its_numbered_parts_and_what_does_not_come_about_is_told():
    order = [0, 1, 0, 1]
    assert P.resting(order, dict(only=[at(0, 0, ['S'], [2])]), ['S1', 'S2', 'S Solo', 'A'])[0] == {'S1': {0}, 'S2': {0}}
    off, bad = P.resting(order, dict(only=[at(0, 0, ['T'], [2]), at(0, 0, ['A'], [3]), at(7, 7, ['A'], 'last')]), ['A'])
    assert off == {} and 'there is no voice T (voices: A)' in bad[0] and 'played 2 times; the voices sing them each time' in bad[1] and 'played 0 times' in bad[2]


# ---- asked
def staves(*tops):
    return [dict(top=t, bottom=t + 40, spacing=10, role='voice', voices=['S']) for t in tops]


def words(text, x, y):
    out = []
    for w in text.split():
        out.append((w, 90, x, y, x + 9 * len(w), y + 12)); x += 9 * len(w) + 6
    return out


@pytest.mark.parametrize('text, times', [('2nd time only', 2), ('*Ist time only', 1), ('(2x only)', 2), ('r-2xonly>', 2), ('(ox only)', None), ('Solo sung only for the last time', 'last'), ('last time only', 'last'),
                                         ('for rehearsal only', 0), ('the only time', 0), ('only 2 times', 0), ('my on-ly love', 0)])
def test_the_printed_words_and_the_staff_they_stand_over(text, times):
    s = [dict(page=1, system=0, ncol=2, lengths=['4', '4'], extents=[(0, 500), (500, 1000)], staves=staves(200, 320))]
    got = [d for d in P.printed({1: words(text, 520, 295)}, s) if d['kind'] == 'only']
    assert [(d['times'], d['system'], d['staff'], d['col']) for d in got] == ([] if times == 0 else [(times, 0, 1, 1)])


def reading(*marks):
    """two systems of two staves (S, A), the bars 2-7 repeated; marks: (staff, bar from 0, times)"""
    systems = [dict(page=1, system=k, ncol=4, lengths=['4'] * 4, staves=staves(200 + 400 * i, 320 + 400 * i)) for i, k in enumerate((0, 2))]
    v = dict(voices=['S', 'A'], systems=[dict(page=1, system=k, staves=[dict(role='voice', voices=[x]) for x in 'SA']) for k in (0, 2)])
    d = [dict(kind='only', page=1, text='2nd time only', system=b // 4, staff=k, col=b % 4, times=n) for k, b, n in marks]
    return d, systems, v, [(1, 6)]


def ask(*marks, order=None):
    d, s, v, r = reading(*marks); return P.only_open(d, s, v, r, order), s


def test_the_question_leaves_the_end_open_and_says_what_happens_without_an_answer():
    open_, s = ask((0, 2, 2)); q, = P.only_asked(open_, s); note = q['note']
    assert 'answer "S sings bars 3-M only the 2nd time"' in note and 'at bar 3 (page 1 system 1 bar 3)' in note
    assert 'suggestion' not in note and 'bar 7' not in note and 'Without an answer S sings these bars every time they are played' in note and 'only' not in q
    form = note.split('answer "')[1].split('"')[0]; assert not P.take(form, s, {})[0]           # copied as it stands it changes nothing
    out = {}; told, bad, _ = P.take(form.replace('M', '7'), s, out); assert out['order']['only'] == [at('p1.s0.b2', 'p1.s2.b2', ['S'], [2])] and not bad


def test_the_end_is_the_next_mark_of_the_same_voice_or_the_repeat_or_not_known():
    ends = lambda *m: [(v, a, b) for _, v, a, b, _ in ask(*m)[0]]
    assert ends((0, 1, 2), (0, 4, 2)) == [(['S'], 1, 4)] == ends((0, 1, 2), (0, 4, None))           # the same words again: they stand where it ends
    assert ends((0, 1, 2), (0, 3, 2), (0, 5, 2)) == [(['S'], 1, 3), (['S'], 5, 6)]
    assert ends((0, 1, 2), (0, 4, 2), (1, 1, 2), (1, 4, 2)) == [(['S', 'A'], 1, 4)] and ends((0, 1, 2), (1, 1, 1)) == [(['S'], 1, 6), (['A'], 1, 6)]
    assert ends((0, 1, 1), (0, 4, 2), (1, 2, 2)) == [(['S'], 1, 3), (['S'], 4, 6), (['A'], 2, 6)] and ends((0, 7, 2)) == [(['S'], 7, None)]
    assert ends((0, 2, 2), (0, 7, 2))[0] == (['S'], 2, 6)                                    # the next one is behind the repeat
    q, = P.only_asked(*ask((0, 7, None))); assert 'S sings bars 8-M only the Nth time", with N the number printed, with M the last bar that is meant' in q['note']


def ending(*marks, **more):
    """what is printed at the end of each passage; marks as in reading, with what else was seen of the words"""
    d, s, v, r = reading(*[m[:3] for m in marks]); [x.update(m[3]) for x, m in zip(d, marks)]; open_ = P.only_open(d, s, v, r, None); return [(vs, a, b, shown) for _, vs, a, b, shown in open_], open_, s


ALONE, CLOSES = dict(alone=True), dict(alone=True, bracket=True)


@pytest.mark.parametrize('marks, want', [
    ([(0, 1, 2, ALONE), (0, 4, 2, CLOSES)], 'words'), ([(0, 1, 2, ALONE), (0, 4, None, CLOSES)], 'words'), ([(0, 6, 2, ALONE)], 'repeat'),
    ([(0, 1, 2, ALONE), (0, 4, 2, ALONE)], None), ([(0, 1, 2, CLOSES), (0, 4, 2, CLOSES)], None),            # no brackets, or both in brackets: two passages it may be
    ([(0, 1, 1, ALONE), (0, 4, 2, CLOSES)], None), ([(0, 1, 2, {}), (0, 4, 2, CLOSES)], None), ([(0, 6, 2, {})], None),     # another time; a word beside them
    ([(0, 1, None, ALONE), (0, 4, None, CLOSES)], None), ([(0, 2, 2, ALONE)], None), ([(0, 7, 2, ALONE)], None), ([(0, 6, 2, dict(ALONE, rests=1))], None),
    ([(0, 1, 2, ALONE), (0, 4, 2, CLOSES), (1, 1, 2, ALONE), (1, 4, 2, CLOSES)], 'words'), ([(0, 1, 2, ALONE), (0, 4, 2, CLOSES), (1, 1, 2, {}), (1, 4, 2, CLOSES)], None)])
def test_an_end_is_known_only_where_it_is_printed(marks, want):
    assert ending(*marks)[0][0][3] == want


def test_a_printed_end_is_put_into_the_line_to_copy():
    _, o, s = ending((0, 1, 2, ALONE), (0, 4, 2, CLOSES)); q, = P.only_asked(o, s); line, = q['parts']['copy']
    assert line == 'S sings bars 2-5 only the 2nd time' and f'answer "{line}"' in q['note'] and 'in brackets, at bar 5 (page 1 system 2 bar 1)' in q['note'] and 'M' not in line and q['parts']['lines'] == ['?']
    out = {}; assert not P.take(line, s, out)[1] and out['order']['only'] == [at('p1.s0.b1', 'p1.s2.b0', ['S'], [2])]
    _, o, s = ending((0, 6, 1, ALONE), (1, 6, 1, ALONE)); q, = P.only_asked(o, s)
    assert q['parts']['copy'] == ['S, A sing bar 7 only the 1st time'] and 'Bar 7 is the last bar of the repeat' in q['note'] and 'sing this bar every time it is played' in q['note']


def test_without_the_rule_every_end_is_left_open(monkeypatch):
    monkeypatch.setattr(P.rules, 'SKIP', P.rules.SKIP | {'only-end'}); assert ending((0, 6, 2, ALONE))[0] == [(['S'], 6, 6, None)]


@pytest.mark.parametrize('text, alone, bracket', [('2nd time only', True, False), ('(2x only)', True, True), ('r-2xonly>', True, False), ('gliss. on 2nd time only', False, False), ('mp 2nd time only', False, False), ('*Ist time only', True, False)])
def test_whether_the_words_stand_alone_and_in_brackets(text, alone, bracket):
    s = [dict(page=1, system=0, ncol=2, lengths=['4', '4'], extents=[(0, 500), (500, 1000)], staves=staves(200, 320))]
    d, = [d for d in P.printed({1: words(text, 520, 295)}, s) if d['kind'] == 'only']; assert (d.get('alone', False), d.get('bracket', False)) == (alone, bracket)


def test_what_was_answered_is_not_asked_again_and_a_staff_without_a_voice_is_not_asked_about():
    assert ask((0, 2, 2), order=dict(only=[at('p1.s0.b1', 'p1.s0.b3', ['S'], [2])]))[0] == []
    assert len(ask((0, 2, 2), order=dict(only=[at('p1.s0.b1', 'p1.s0.b3', ['A'], [2])]))[0]) == 1 and len(ask((0, 2, 2), order=dict(only=[at('p1.s0.b3', 'p1.s0.b3', ['S'], [2])]))[0]) == 1
    d, s, v, r = reading((0, 2, 2)); v['systems'][0]['staves'][0] = dict(role='keyboard', voices=[]); assert P.only_open(d, s, v, r, None) == []
    d, s, v, r = reading((0, 2, 2), (0, 2, 2)); assert len(P.only_open(d, s, v, r, None)) == 1


def test_the_question_is_among_those_of_the_piece():
    d, s, v, _ = reading((0, 2, 2))
    for x in s:
        x.update(repeats=[[0, 0]] * 4, conflicts=[])
    v.update(directions=d, tempos=[[1, 0, 0, 60]])
    assert [q['kind'] for q in questions.find(dict(systems=s), v, {}) if '2nd time only' in q['note']] == ['playing order']


# ---- a voice that is no longer there
def test_a_voice_the_reading_no_longer_has_stops_the_run_once(tmp_path):
    a = dict(order=dict(only=[at('p1.s0.b0', 'p1.s0.b1', ['T'], [2])])); score(tmp_path, roles=('S', 'T'))
    (tmp_path / 'work' / places.FILE).write_text(json.dumps({'p1.s0': dict(bars=4, staves=[[0, 40], [100, 140]], read='x', number=1)}))
    look(tmp_path); assert look(tmp_path, a, go=True) == (True, [])
    score(tmp_path, roles=('S', 'A')); yes, said = look(tmp_path, a, go=True)
    assert not yes and any('(T: the 2nd time), page 1 system 1 bar 1, page 1 system 1 bar 2 - there is no voice T now. The voices are S, A' in x for x in said)
    assert look(tmp_path, a, go=True) == (True, []) and look(tmp_path, a, go=True) == (True, [])


# ---- the steps themselves
def test_the_files_and_the_report_follow_the_answer_and_the_score_file_does_not(tmp_path, monkeypatch):
    from test_rest_signs import run_all
    import mido
    def played(root):
        t, on = 0, []
        for m in mido.MidiFile(root / 'out' / 'midi' / 'S.mid').tracks[1]:
            t += m.time; on += [t // 480] if m.type == 'note_on' and m.velocity else []
        return on
    a, b = tmp_path / 'a', tmp_path / 'b'; who = dict(systems={'p1.s0': dict(staves=['S'])})
    _, exp, report = run_all(a, monkeypatch, answers=who); assert 'only' not in (exp.get('playing_order') or {}) and 'are sung only' not in report and min(played(a)) == 0
    _, exp, report = run_all(b, monkeypatch, answers=dict(who, order=dict(only=[at('p1.s0.b0', 'p1.s0.b0', ['S'], [2])], times=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b1', 'times': 2}])))
    assert exp['bars_played'] == 4 and min(played(b)) == 4 and exp['playing_order']['only'] == [dict(voices=['S'], first=1, last=1, times='the 2nd time')]
    assert '- S: bar 1 is sung only the 2nd time they are played' in report and 'score.musicxml) prints them once' in report


@pytest.mark.parametrize('ramp', [False, True])       # a tempo that changes inside its bars, or one for the whole piece
@pytest.mark.parametrize('answered', [False, True])
def test_the_whole_export_with_a_divided_voice_and_a_change_of_tempo(tmp_path, monkeypatch, ramp, answered):
    import mido
    work = tmp_path / 'work'; work.mkdir()
    bar = lambda: dict(events=[dict(onset=str(q), dur='1', rest=False, pitches=[['G', 0, 4], ['C', 0, 5]], ties=[False, False]) for q in range(4)])
    fused = dict(pages=[1], systems=[dict(page=1, system=0, ncol=2, lengths=['4'] * 2, repeats=[[0, 0]] * 2, metre_a=[[4, 4]] * 2, conflicts=[],
                                          staves=[dict(staff=0, key=0, bars=[bar(), bar()])])])
    tempo = [dict(col=0, kind='mark', bpm=60, text='60')] + ([dict(col=1, kind='slower', text='rit.')] if ramp else [])
    said = dict(times=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b1', 'times': 2}], **(dict(only=[at('p1.s0.b1', 'p1.s0.b1', ['S'], [2])]) if answered else {}))
    json.dump(fused, open(work / 'fused.json', 'w')); json.dump(dict(order=said), open(tmp_path / 'answers.json', 'w'))
    json.dump(dict(voices=['S'], systems=[dict(page=1, system=0, evidence=dict(tempo=tempo), staves=[dict(role='voice', voices=['S'], name='S')])]), open(work / 'voices.json', 'w'))
    json.dump(dict(pdf='x.pdf', work='work'), open(tmp_path / 'job.json', 'w'))
    monkeypatch.setattr('sys.argv', ['export.py', str(tmp_path / 'job.json'), '--no-audio'])
    export.main()
    files = [f.name for f in (tmp_path / 'out' / 'midi').iterdir()]
    for name in files:
        mid = mido.MidiFile(tmp_path / 'out' / 'midi' / name)
        for t in mid.tracks[1:]:
            now, on = 0, set()
            for m in t:
                now += m.time; on |= {now // 1920} if m.type == 'note_on' and m.velocity else set()
            assert not on or on == ({0, 2, 3} if answered else {0, 1, 2, 3}), (name, t.name)
    tempi = [m for m in mido.MidiFile(tmp_path / 'out' / 'midi' / 'all.mid').tracks[0] if m.type == 'set_tempo']
    assert len(files) >= 3 and (len({m.tempo for m in tempi}) > 1) == ramp
