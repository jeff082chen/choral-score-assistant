"""What an answer says of the tie and of the length of a note, of all lengths of a bar, and of the two hands of a keyboard (note_edits.py): only what is named changes, the
reply says what was done, and what cannot be done is refused with the reason."""
import copy, os, random, re, sys
from fractions import Fraction as F
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, answer_form, export, note_edits, playing_order, questions  # noqa: E402
from test_sections import system  # noqa: E402

N = lambda on, dur, *ps, tie=(), **k: dict(onset=str(on), dur=str(dur), rest=not ps, pitches=[[p[0], 0, int(p[1])] for p in ps], ties=[p in tie for p in ps], fermata=False, **k)
ONE = [[N(0, 1, 'C5'), N(1, 1, 'D5'), N(2, 2, 'E5')], [N(0, 2, 'E5'), N(2, 1), N(3, 1, 'E5')], [N(0, 4, 'F5')]]
TWO = [[N(0, 1, 'C5'), N(0, 1, 'F4'), N(1, 1, 'D5'), N(1, 1, 'G4'), N(2, 2, 'E5'), N(2, 2, 'G4')], [N(0, 2, 'E5'), N(0, 2, 'G4'), N(2, 2, 'D5'), N(2, 2, 'A4')], [N(0, 4, 'F5'), N(0, 4, 'A4')]]


def piece(*staves, repeat=None):
    """staves: (its events bar by bar, its voices; none: a staff of a keyboard)"""
    s, v = system(1, [copy.deepcopy(ev) for ev, _ in staves], [list(vs) for _, vs in staves]); s['lengths'] = ['4'] * len(staves[0][0])
    for r, (_, vs) in zip(v['staves'], staves):
        r['role'] = 'voice' if vs else 'keyboard'
    return dict(systems=[s]), dict(voices=list(dict.fromkeys(x for _, vs in staves for x in vs)), systems=[v])


def say(p, *lines, out=None):
    out = {} if out is None else out; told, bad = [], []
    for x in lines:
        t, b, rest = answer.bar_changes(x, *p, out); assert not rest.strip(), rest; told += t; bad += b
    assert all(answer_form._edit(e) for es in (out.get('notes') or {}).values() for e in es); return told, bad, out


def heard(p, out):
    """{voice or piano: [(start, length, pitch)]} as played, and the same of the lines of the voices"""
    f, v = copy.deepcopy(p); questions.apply_answers([x['staves'] for x in v['systems']], f['systems'], out); said = playing_order.said_order(out.get('order'), f['systems'])[0]
    bars, per, _, acc = export.build(f, v, None, said); order = playing_order.bar_order(bars, said, []); parts = {u: export.sung(bars, order, ev)[0] for u, ev in per.items()}
    of, leaves = export.tracks_of(parts, per, bars, order, {}, True, {}, export.lines_read(f, v, said, None, True))[1:]
    plain = lambda ns: [(float(a), float(b), c) for a, b, c in sorted(ns)]
    return {**{u: plain(x) for u, x in parts.items()}, 'piano': plain(export.flatten(bars, order, acc['piano'])[0])}, {u: plain(x) for u, x in leaves}


S1 = piece((ONE, ['S']))
SA = piece((TWO, ['S', 'A']))


@pytest.mark.parametrize('line', ['bar 1 note 3 S tie', 'bar 1 beat 3 S tie E5', 'bar 1 note 3 S E5 tie', '第 1 小節第 3 個音 S 接連結線'])
def test_a_tie_goes_over_the_bar(line):
    told, bad, out = say(S1, line); assert not bad and 'is tied; it goes on in the next note' in told[0], (told, bad)
    parts, lines = heard(S1, out); assert parts['S'] == lines['S'] == [(0, 1, 72), (1, 1, 74), (2, 4, 76), (7, 1, 76), (8, 4, 77)]
    told, bad, out = say(S1, line.replace(' tie', ' untie').replace('接', '拿掉'), out=out); assert not bad and 'is taken away' in told[0]; assert heard(S1, out) == heard(S1, {})


@pytest.mark.parametrize('line, why', [('bar 1 note 1 S tie', 'there comes D5'), ('bar 2 note 1 S tie', 'there comes no note'), ('bar 2 note 2 S tie', 'bar 3 begins with F5'), ('bar 3 note 1 S tie', 'the piece ends there'),
                                       ('bar 1 note 3 S untie', 'has no tie'), ('bar 1 note 3 S tie D5', 'has no D5'), ('bar 1 note 2 S len 2.5', 'covers E5'), ('bar 1 note 3 S len 3', 'over the end of the bar'),
                                       ('bar 1 note 3 S len 0', 'no length'), ('bar 1 note 3 S len half', 'already'), ('bar 1 S lengths 1 1 1', '3 lengths are given, 3 quarter notes in all'), ('bar 1 S lengths 1 3', '1 (C5), 1 (D5), 2 (E5)'),
                                       ('bar 1 S lengths 1 1 2', 'already'), ('bar 1 S lengths 0 2 2', 'lengths are given'), ('bar 1 note 1 S lengths 1 2 1', 'no note is named'), ('bar 1 note 1 left hand tie', 'no staff of this system is read as a keyboard')])
def test_what_cannot_be_done_is_refused_and_nothing_is_kept(line, why):
    told, bad, out = say(S1, line); assert not told and len(bad) == 1 and why in bad[0], (told, bad); assert not any((out.get('notes') or {}).values())


def test_a_tie_there_already():
    _, _, out = say(S1, 'bar 1 note 3 S tie'); told, bad, _ = say(S1, 'bar 1 note 3 S tie', out=out); assert not told and 'already' in bad[0]


@pytest.mark.parametrize('line', ['bar 2 note 1 S len 1.5', 'bar 2 note 1 S E5 len dotted quarter', '第 2 小節第 1 個音 S 長度附點四分音符', 'bar 2 note 1 S length 3/2'])
def test_a_length_of_one_note(line):
    told, bad, out = say(S1, line); assert not bad and '1.5 quarter notes long (it was 2)' in told[0] and 'silent from beat 2.5 to beat 4' in told[0], (told, bad)
    a, b = heard(S1, {}), heard(S1, out); assert [x for x in b[0]['S'] if x not in a[0]['S']] == [(4, 1.5, 76)] and b[1]['S'] == b[0]['S']


@pytest.mark.parametrize('line', ['bar 2 S lengths 1.5 0.5 2', 'bar 2 S lengths dotted quarter, eighth, half', '第 2 小節 S 各音長度 附點四分、八分、二分'])
def test_the_lengths_of_a_bar(line):
    told, bad, out = say(S1, line); assert not bad and '2 (E5), 1 (rest), 1 (E5) -> 1.5 (E5), 0.5 (rest), 2 (E5)' in told[0], (told, bad)
    assert [x for x in heard(S1, out)[1]['S'] if 4 <= x[0] < 8] == [(4, 1.5, 76), (6, 2, 76)]
    told, bad, out = say(S1, 'bar 2 S lengths 1 1 2', out=out); assert not bad and '1.5 (E5), 0.5 (rest), 2 (E5) -> 1 (E5), 1 (rest), 2 (E5)' in told[0] and len(out['notes']['p1.s0.b1@0']) == 1
    told, bad, out = say(S1, 'bar 2 note 2 S set G5', out=out); assert not bad; assert [x for x in heard(S1, out)[1]['S'] if 4 <= x[0] < 8] == [(4, 1, 76), (6, 2, 79)]           # still the second note, wherever it stands now
    told, bad, _ = say(S1, 'bar 2 note 2 S len 1', out=out); assert not told and 'lengths of all notes' in bad[0]
    told, bad, out = say(S1, 'bar 2 beat 3 S insert A5 len eighth', out=out); assert 'in this bar (1 1 2) no longer fit and are taken back: say them again with all its notes and rests. They are 4 now, in quarter notes: ' in told[0] and [x['op'] for e in out['notes'].values() for x in e] == ['set', 'insert']


def test_lengths_reach_into_ties():
    tied = copy.deepcopy(ONE); tied[0][2]['ties'] = [True]; p = piece((tied, ['S'])); assert (2, 4, 76) in heard(p, {})[1]['S']
    told, bad, out = say(p, 'bar 1 note 3 S len 1'); assert 'tie from E5 (bar 1, beat 3) is taken away' in told[0]; assert (2, 1, 76) in heard(p, out)[1]['S'] and (4, 2, 76) in heard(p, out)[1]['S']
    told, bad, out = say(p, 'bar 1 S lengths 0.5 0.5 3'); assert not bad and 'taken away' not in told[0]; assert (1, 5, 76) in heard(p, out)[1]['S']


def test_the_tie_stays_where_the_note_that_was_misread_is_put_right():
    wrong = copy.deepcopy(ONE); wrong[0][2].update(ties=[True]); wrong[1][0]['pitches'] = [['G', 0, 5]]; p = piece((wrong, ['S']))
    told, bad, out = say(p, 'bar 2 note 1 S set E5'); assert not bad and 'E5 (bar 1, beat 3) was read with a tie, which leads to the next note now' in told[0], told; assert (2, 4, 76) in heard(p, out)[1]['S']
    wrong = copy.deepcopy(ONE); wrong[0][2].update(ties=[True], pitches=[['G', 0, 5]]); p = piece((wrong, ['S']))
    for line in ('bar 1 note 3 S set E5', 'bar 1 note 3 S change G5 to E5'):
        told, bad, out = say(p, line); assert not bad and 'which leads to the next note now' in told[0], told; assert (2, 4, 76) in heard(p, out)[1]['S']


def test_a_tie_that_leads_nowhere_now_is_taken_away_and_no_note_is_lost():
    tied = copy.deepcopy(ONE); tied[0][2]['ties'] = [True]; p = piece((tied, ['S']))
    for line, new in (('bar 2 note 1 S set G5', (4, 2, 79)), ('bar 2 note 1 S drop', None), ('bar 1 note 3 S set G5', (4, 2, 76))):
        told, bad, out = say(p, line); assert not bad and 'the tie from E5 (bar 1, beat 3) is taken away' in told[0], told
        parts, lines = heard(p, out); assert parts == {'S': lines['S'], 'piano': []} and (2, 2, 79 if line.startswith('bar 1') else 76) in lines['S'] and (new is None or new in lines['S'])


def test_only_the_named_voice_of_a_staff_of_two():
    was = heard(SA, {})[0]
    for line, there in (('bar 1 note 3 S tie', (2, 4, 76)), ('bar 1 note 3 A tie', (2, 4, 67)), ('bar 1 note 3 S len 1', (2, 1, 76)), ('bar 1 A lengths 0.5 0.5 3', (1, 3, 67))):
        told, bad, out = say(SA, line); assert not bad, bad; now = heard(SA, out)[0]; u = line.split()[4 if 'note' in line else 2]; other = {'S': 'A', 'A': 'S'}[u]; assert now[other] == was[other] and there in now[u], line


def test_a_name_of_two_words():
    p = piece((ONE, ['Tenor Solo'])); was = heard(p, {})[0]
    for line in ('bar 1 note 3 Tenor Solo tie', 'bar 1 note 3 Tenor Solo len 1', 'bar 1 note 3 Tenor Solo add C5', 'bar 1 Tenor Solo lengths 0.5 0.5 3', 'bar 1 note 3 Tenor Solo change E5 to F5'):
        told, bad, out = say(p, line); assert told and not bad and heard(p, out)[0] != was, line
    assert say(p, 'bar 1 note 2 swap Tenor Solo')[2]['swaps'] == {'p1.s0.b0@1': ['voice:Tenor Solo']}


def test_the_other_notes_of_a_chord_keep_their_length_and_tie():
    p = piece(([[N(0, 2, 'C5', 'E5'), N(2, 2, 'D5')]] * 2, ['S'])); told, bad, out = say(p, 'bar 1 note 1 S len 1'); assert not told and 'Say which one' in bad[0] and 'E5 len 1' in bad[0] or 'C5 len 1' in bad[0]
    told, bad, out = say(p, 'bar 1 note 1 S E5 len 1'); assert not bad; assert [x for x in heard(p, out)[0]['S'] if x[0] < 2] == [(0, 1, 76), (0, 2, 72)]
    told, bad, out = say(p, 'bar 1 note 1 S tie'); assert not told and 'Say which one' in bad[0]


def test_a_repeat_ties_the_times_it_can():
    p = piece(([[N(0, 4, 'E5')], [N(0, 4, 'G5')], [N(0, 4, 'E5')], [N(0, 4, 'F5')]], ['S'])); out = {}; assert not playing_order.take('repeat 1-2 x2\nbar 2 is the first ending', p[0]['systems'], out)[1]
    told, bad, out = say(p, 'bar 1 note 1 S tie', out=out); assert not bad and 'but not time 1 the bar is played (bar 2 begins with G5)' in told[0], (told, bad)
    parts, lines = heard(p, out); assert parts['S'] == lines['S'] == [(0, 4, 76), (4, 4, 79), (8, 8, 76), (16, 4, 77)]


HANDS = piece((ONE, ['S']), ([[N(0, 2, 'C5', 'E5'), N(2, 2, 'D5')], [N(0, 4, 'D5')], [N(0, 4, 'C5')]], []), ([[N(0, 4, 'C3'), N(0, 2, 'G3'), N(2, 2, 'A3')], [N(0, 4, 'C3')], [N(0, 4, 'C3')]], []))


@pytest.mark.parametrize('line, gone, new', [('bar 1 note 1 right hand change E5 to F5', (0, 2, 76), (0, 2, 77)), ('bar 1 note 1 RH drop E5', (0, 2, 76), None), ('bar 1 note 2 the right hand tie', (2, 2, 74), (2, 6, 74)),
                                             ('第 1 小節第 1 個音左手把 G3 改成 F3', (0, 2, 55), (0, 2, 53)), ('bar 1 note 1 left hand G3 len 1.5', (0, 2, 55), (0, 1.5, 55)), ('bar 1 beat 2 LH insert E3 len 1', None, (1, 1, 52)),
                                             ('bar 1 note 1 left hand C3 len 3', (0, 4, 48), (0, 3, 48)), ('bar 1 right hand lengths 3 1', (2, 2, 74), (3, 1, 74)), ('bar 1 note 2 left hand add C4', None, (2, 2, 60))])
def test_the_hands_of_a_keyboard(line, gone, new):
    told, bad, out = say(HANDS, line); assert not bad, bad; was, now = heard(HANDS, {})[0], heard(HANDS, out)[0]; assert was['S'] == now['S'] and re.search('(right|left) hand', told[0])
    assert (gone is None or gone in was['piano'] and gone not in now['piano']) and (new is None or new in now['piano'] and new not in was['piano'])


def test_a_longer_note_of_one_hand_says_which_others_it_covers():
    """a voice sings one note at a time and such an answer is refused there; a hand may hold it, and the reply says over what"""
    told, bad, out = say(HANDS, 'bar 1 note 1 left hand G3 len 3'); assert not bad and 'A3' not in told[0].split('; ')[0] and 'it sounds on over A3 (beat 3) of the same hand' in told[0], (told, bad)
    assert {(0, 3, 55), (2, 2, 57)} <= set(heard(HANDS, out)[0]['piano'])
    p = piece((ONE, ['S']), ([[N(0, 4, 'C5')]] * 3, []), ([[N(0, 1, 'C3', 'G3'), N(1, 1, 'D3'), N(2, 1, 'E3'), N(3, 1, 'F3')]] + [[N(0, 4, 'C3')]] * 2, []))
    assert 'over D3 (beat 2), E3 (beat 3) of the same hand' in say(p, 'bar 1 note 1 left hand C3 len 3')[0][0]
    for line in ('bar 1 note 1 left hand C3 len 1/2', 'bar 1 note 4 left hand len 1/2'):
        assert 'sounds on over' not in say(p, line)[0][0]


def test_a_tie_of_one_hand_is_not_broken_off_by_the_other():
    p = piece((ONE, ['S']), ([[N(0, 1, 'C5'), N(1, 1, 'E4'), N(2, 2, 'C5')], [N(0, 4, 'D5')], [N(0, 4, 'C5')]], []), ([[N(0, 4, 'E4')], [N(0, 4, 'E4')], [N(0, 4, 'C3')]], [])); told, bad, out = say(p, 'bar 1 note 1 left hand tie')
    assert not bad; assert (0, 8, 64) in heard(p, out)[0]['piano'] and (1, 1, 64) in heard(p, out)[0]['piano']


def test_a_hand_with_more_notes_needs_the_name_and_a_keyboard_two_staves():
    for line, why in (('bar 1 note 1 right hand drop', 'Say which one'), ('bar 1 note 1 left hand tie', 'Say which one'), ('bar 1 left hand lengths 2 2', 'no single row'), ('bar 1 note 3 right hand drop', 'has 2 notes there, not 3')):
        told, bad, out = say(HANDS, line); assert not told and why in bad[0], (told, bad)
    for n, word in ((1, 'one staff'), (3, '3 staves')):
        p = piece((ONE, ['S']), *[(ONE, [])] * n); told, bad, _ = say(p, 'bar 1 note 1 right hand drop'); assert not told and word in bad[0], bad


def test_the_report_names_the_hand():
    f, v = copy.deepcopy(HANDS); out = say(HANDS, 'bar 1 note 2 right hand set E5')[2]; questions.apply_answers([x['staves'] for x in v['systems']], f['systems'], out); assert export.build(f, v, None)[0][0]['by_hand'] == ['piano (right hand)']


def test_a_tie_before_a_grace_note_is_none():
    p = piece(([[N(0, 2, 'E5'), N(2, 2, 'E5', grace=[['F', 0, 5]])]], ['S'])); told, bad, _ = say(p, 'bar 1 note 1 S tie'); assert not told and 'there comes F5' in bad[0]
    told, bad, out = say(p, 'bar 1 S lengths 1 3'); assert not bad; assert heard(p, out)[1]['S'] == [(0, 1, 76), (1, 0.125, 77), (1.125, 2.875, 76)]
    told, bad, out = say(p, 'bar 1 note 2 S len 1'); assert not bad; assert heard(p, out)[1]['S'] == [(0, 2, 76), (2, 0.125, 77), (2.125, 0.875, 76)]


def test_swap_takes_both_ways_of_writing_it():
    for line in ('bar 1 note 2 swap S', 'bar 1 from staff note 2 swap S', '第 1 小節從整行第 2 個音起對調 S'):
        told, bad, out = say(SA, line); assert not bad and out == dict(swaps={'p1.s0.b0@1': ['staff:0']}) and 'from staff note 2 of staff 1' in told[0], (line, told, bad)


@pytest.mark.parametrize('text, q', [('1.5', F(3, 2)), ('3/2', F(3, 2)), ('dotted quarter', F(3, 2)), ('附點四分音符', F(3, 2)), ('16th', F(1, 4)), ('8th notes', F(1, 2)), ('十六分', F(1, 4)), ('whole note', 4), ('全音符', 4), ('dotted-half', 3), ('2', 2)])
def test_lengths_in_words(text, q):
    assert re.fullmatch(note_edits.LONG, text) and note_edits.long(text) == q


@pytest.mark.parametrize('e, good', [(dict(op='len', dur='1'), True), (dict(op='len'), False), (dict(op='lengths', durs=['1', '3'], **{'from': ['0', '2']}), True), (dict(op='lengths', durs=['1'], **{'from': ['0', '2']}), False), (dict(op='lengths'), False), (dict(op='tie', of=['E', 0, 5]), True), (dict(op='held'), False)])
def test_what_is_kept_is_checked(e, good):
    assert bool(answer_form._edit(dict(staff=0, voice='S', **e))) == good


def test_a_shared_staff_and_a_staff_of_one_do_the_same():
    """what is done in the staff (export.by_hand) and in what one voice got of it (note_edits.change), on the same music"""
    rnd = random.Random(7)
    for _ in range(300):
        up = [[] for _ in range(3)]
        for b in up:
            t = 0
            while t < 4:
                d = min(rnd.choice([1, 1, 2, 3]), 4 - t); b.append(N(t, d, *(['CDE'[rnd.randrange(3)] + '5'] if rnd.random() < .85 else []))); t += d
                b[-1]['ties'] = [rnd.random() < .3 for _ in b[-1]['pitches']]
        alone = piece((up, ['S'])); both = piece(([b + [N(x['onset'], x['dur'], *(['C4'] if not x['rest'] else [])) for x in b] for b in up], ['S', 'A']))
        n = rnd.randrange(3) + 1; line = f'bar {n} ' + rnd.choice([f'note {rnd.randrange(3) + 1} S ' + rnd.choice(['tie', 'untie', 'set D5', 'drop', 'len 1', 'len 0.5', 'len 2']), 'S lengths ' + ' '.join(['0.5'] * (len(up[n - 1]) - 1) + [str(4 - 0.5 * (len(up[n - 1]) - 1))])])
        a, b = say(alone, line), say(both, line); assert bool(a[1]) == bool(b[1]), (line, a[1], b[1])
        if not a[1]:
            assert heard(alone, a[2])[0]['S'] == heard(both, b[2])[0]['S'], (line, up)
            assert heard(both, b[2])[0]['A'] == heard(both, {})[0]['A']


def test_a_tie_back_to_the_beginning_of_a_repeat():
    """the bar before in the playing order is another one than the bar before on the page"""
    music = [[N(0, 4, 'E5')], [N(0, 2, 'D5'), N(2, 2, 'E5', tie=['E5'])], [N(0, 4, 'F5')], [N(0, 4, 'E5')]]
    for vs, other in ((['S'], ()), (['S', 'A'], ('C4',))):
        p = piece(([b + [N(x['onset'], x['dur'], *other) for x in b if other] for b in music], vs)); out = {}; assert not playing_order.take('repeat 1-2 x2', p[0]['systems'], out)[1]
        for line, joined in (('bar 2 note 2 S add C5', True), ('bar 2 S lengths 1 3', True), ('bar 1 note 1 S set G5', False), ('bar 1 note 1 S add C5', True)):
            told, bad, o = say(p, line, out=copy.deepcopy(out)); assert not bad; assert any('taken away' in x for x in told) != joined, (line, told); parts, lines = heard(p, o)
            e5 = [x for x in parts['S'] if x[2] == 76]; assert e5 == ([(0, 4, 76), (5, 7, 76), (13, 3, 76)] if 'lengths' in line else [(0, 4, 76), (6, 6, 76), (14, 2, 76)] if joined else [(6, 2, 76), (14, 2, 76)]) + [(20, 4, 76)], (line, e5)
            assert vs != ['S'] or [x for x in lines['S'] if x[2] == 76] == e5 or 'add' in line


def flags(p, out, u, bar):
    """[(staff, note, tied)] of a voice in a bar, as built"""
    f, v = copy.deepcopy(p); questions.apply_answers([x['staves'] for x in v['systems']], f['systems'], out); return [(e['staff'], q, t) for e in export.build(f, v, None)[1][u][bar] for q, t in e['notes']]


def test_ties_elsewhere_stay_as_they_were_read():
    """a tie read that leads nowhere is left alone where nothing was changed: in the middle of the bar before, on another staff, of another voice"""
    loose = copy.deepcopy(ONE); loose[0][0]['ties'] = [True]; p = piece((loose, ['S']))
    for line, left in (('bar 2 note 1 S set G5', True), ('bar 1 note 3 S set G5', True), ('bar 1 note 2 S set E5', False), ('bar 1 note 2 S set C5', True), ('bar 1 note 1 S len 0.5', False), ('bar 1 S lengths 1 2 1', False)):
        told, bad, out = say(p, line); assert not bad and (0, 72, left) in flags(p, out, 'S', 0), line; assert ('taken away' in told[0]) != left, told
    ends = copy.deepcopy(ONE); ends[0][2].update(ties=[True], pitches=[['A', 0, 5]]); p = piece((ONE, ['S']), (ends, ['S'])); assert (1, 81, True) in flags(p, say(p, 'bar 2 note 1 S set G5')[2], 'S', 0)
    two = copy.deepcopy(TWO); two[0][5]['ties'] = [True]; two[1][1]['pitches'] = [['A', 0, 4]]; p = piece((two, ['S', 'A']))
    for u, left in (('S', True), ('A', False)):
        assert (0, 67, left) in flags(p, say(p, f'bar 2 note 1 {u} set B4')[2], 'A', 0), u


def test_a_note_put_in_place_of_several_has_no_tie():
    chord = [[N(0, 2, 'D5'), N(2, 2, 'C5', 'G5', tie=['C5'])], [N(0, 4, 'D5')]]
    for line in ('bar 1 note 2 S set D5', 'bar 1 note 2 S add D5'):
        p = piece((chord, ['S'])); told, bad, out = say(p, line); assert not bad; assert (2, 2, 74) in heard(p, out)[0]['S'], line
    one = [[N(0, 2, 'D5'), N(2, 2, 'C5', tie=['C5'])], [N(0, 4, 'D5')]]; p = piece((one, ['S'])); assert (2, 2, 74) in heard(p, say(p, 'bar 1 note 2 S add D5')[2])[0]['S']
    e = dict(written=F(2), onset=F(2), dur=F(2), grace=False, notes=[(79, False), (72, True)], hand=set(), spell={}, unsure=set(), added=set())
    for x, tied in ((dict(op='set', pitches=[['D', 0, 5]]), False), (dict(op='set', of=['C', 0, 5], pitches=[['D', 0, 5]]), True), (dict(op='set', of=['G', 0, 5], pitches=[['D', 0, 5]]), False)):
        assert dict(note_edits.change([copy.deepcopy(e)], dict(x, onset='2'))[0]['notes'])[74] == tied


def test_a_length_of_one_note_of_a_chord_in_what_a_voice_got():
    small = dict(written=F(0), onset=F(0), dur=F(1, 8), grace=True, notes=[(77, False)]); e = dict(written=F(0), onset=F(1, 8), dur=F(15, 8), grace=False, notes=[(76, True), (72, False)], spell={}); go = lambda **x: note_edits.change([dict(small), dict(e)], dict(op='len', onset='0', **x))
    assert [(x['dur'], x['notes']) for x in go(dur='1', of=['E', 0, 5])] == [(F(1, 8), [(77, False)]), (F(7, 8), [(76, True)]), (F(15, 8), [(72, False)])]
    assert [x['dur'] for x in go(dur='1')] == [F(1, 8), F(7, 8)] and [x['dur'] for x in go(dur='1/8', of=['C', 0, 5])][1] == F(1, 16)
    a, b, c = note_edits.change([dict(small), dict(small, onset=F(1, 8)), dict(e, onset=F(1, 4), dur=F(7, 4))], dict(op='lengths', onset='0', **{'from': ['0'], 'durs': ['1']})); assert [(x['onset'], x['dur'], x['place']) for x in (a, b, c)] == [(0, F(1, 8), 0), (F(1, 8), F(1, 8), 0), (F(1, 4), F(3, 4), 0)]


def test_a_note_is_still_called_as_it_was_read_after_the_lengths_were_given():
    for p in (S1, SA):
        out = say(p, 'bar 1 S lengths 2 1 1')[2]; told, bad, out = say(p, 'bar 1 beat 2 S set G5', out=out); assert not bad; assert [x for x in heard(p, out)[0]['S'] if x[0] < 4] == [(0, 2, 72), (2, 1, 79), (3, 1, 76)]
        told, bad, out = say(p, 'bar 1 S lengths 1 2 1', out=out); assert not bad and '2 (C5), 1 (G5), 1 (E5) -> 1 (C5), 2 (G5), 1 (E5)' in told[0]; assert [x for x in heard(p, out)[0]['S'] if x[0] < 4] == [(0, 1, 72), (1, 2, 79), (3, 1, 76)]


def test_joined_on_the_same_staff_or_from_another_number_of_staves():
    at = lambda row: dict(notes=[(76, False)], row=row)
    assert note_edits.goes_on(at((0, 2)), 76, [at((0, 2))]) and not note_edits.goes_on(at((0, 2)), 76, [at((1, 2))]) and note_edits.goes_on(at((1, 2)), 76, [at((0, 1))]) and not note_edits.goes_on(at((0, 1)), 77, [at((0, 1))])


def test_what_stands_behind_a_note_of_a_hand_is_told_of_that_hand():
    told, bad, _ = say(HANDS, 'bar 1 note 1 right hand tie C5'); assert 'there comes D5' in bad[0] and 'A3' not in bad[0]


def test_a_rest_is_kept_in_the_lengths_and_two_rests_are_two():
    p = piece(([[N(0, 1), N(1, 1), N(2, 2, 'E5')]], ['S'])); told, bad, out = say(p, 'bar 1 S lengths 0.5 0.5 3'); assert not bad and '1 (rest), 1 (rest), 2 (E5) -> 0.5 (rest), 0.5 (rest), 3 (E5)' in told[0]; assert heard(p, out)[0]['S'] == [(1, 3, 76)]
    told, bad, _ = say(p, 'bar 1 S lengths 1 3'); assert '3 notes and rests' in bad[0]


def test_lengths_given_again_and_refused_leave_the_earlier_ones():
    out = say(S1, 'bar 1 S lengths 2 1 1')[2]; was = copy.deepcopy(out); told, bad, out = say(S1, 'bar 1 S lengths 2 1', out=out); assert bad and out == was


def test_a_note_of_a_chord_dropped_keeps_the_lengths():
    p = piece(([[N(0, 2, 'C5', 'E5'), N(2, 2, 'D5')]], ['S'])); out = say(p, 'bar 1 S lengths 3 1')[2]; told, bad, out = say(p, 'bar 1 note 1 S drop C5', out=out); assert not bad and 'taken back' not in told[0]; assert heard(p, out)[0]['S'] == [(0, 3, 76), (3, 1, 74)]
    told, bad, out = say(p, 'bar 1 note 2 S drop', out=out); assert not bad and 'taken back' in told[0]


def test_a_note_put_in_without_length_and_one_without_pitch():
    told, bad, out = say(S1, 'bar 2 beat 3 S insert D5 len 0'); assert not told and 'is no length' in bad[0] and not any((out.get('notes') or {}).values())
    p = copy.deepcopy(S1); p[0]['systems'][0]['staves'][0]['bars'][0]['unpitched'] = True
    for what in ('tie', 'len 0.5'):
        told, bad, _ = say(p, f'bar 1 note 1 S {what}'); assert not told and 'without pitch' in bad[0], bad


def test_the_order_said_in_the_same_answer_counts():
    out = {}; line = 'bar 2 note 2 S tie'; p = piece(([[N(0, 4, 'E5')], [N(0, 2, 'D5'), N(2, 2, 'E5')], [N(0, 4, 'F5')]], ['S'])); assert say(p, line, out=out)[1]
    assert not playing_order.take('repeat 1-2 x2', p[0]['systems'], out)[1]; told, bad, _ = say(p, line, out=out); assert not bad and 'but not time 2 the bar is played' in told[0]


def test_a_tie_said_again_where_what_follows_changed():
    out = say(S1, 'bar 1 note 3 S tie')[2]; told, bad, out = say(S1, 'bar 2 note 1 S set D5', out=out); assert 'tie from E5 (bar 1, beat 3) is taken away' in told[0]; assert (2, 2, 76) in heard(S1, out)[1]['S']
    told, bad, _ = say(S1, 'bar 1 note 3 S tie', out=out); assert not told and 'bar 2 begins with D5' in bad[0]
    told, bad, _ = say(S1, 'bar 1 note 3 S len 1', out=out); assert not bad and 'tie' not in told[0]


def test_one_note_of_a_chord_with_a_grace_note_before_it():
    p = piece((ONE, ['S']), ([[N(0, 2, 'C5', 'E5', tie=['E5'], grace=[['F', 0, 5]]), N(2, 2, 'E5')], *ONE[1:]], []), ([[N(0, 4, 'C3')]] * 3, []))
    told, bad, out = say(p, 'bar 1 note 1 right hand E5 len 1'); assert not bad; now = heard(p, out)[0]['piano']; assert now.count((0, 0.125, 77)) == 1 and (0, 2, 76) not in now and (0.125, 0.875, 76) in now and (0.125, 1.875, 72) in now
    short = [[N(0, 1, 'C5', 'E5', tie=['E5']), N(2, 2, 'E5')]]; p = piece((short, ['S'])); told, bad, out = say(p, 'bar 1 note 1 S E5 len 2'); assert not bad and 'E5 (bar 1, beat 1) was read with a tie, which leads to the next note now' in told[0]; assert (0, 4, 76) in heard(p, out)[0]['S']
    told, bad, _ = say(p, 'bar 1 note 1 S E5 tie'); assert not told and 'cannot be tied' in bad[0] and 'there comes no note' in bad[0]


def test_the_numbered_parts_of_a_voice_follow():
    """over two systems with another number of staves: S is one staff first, S1 and S2 have one each then"""
    a = system(1, [[[N(0, 4, 'E5', tie=['E5'])]]], [['S']]); b = system(2, [[[N(0, 4, 'E5')]], [[N(0, 4, 'E5')]]], [['S1'], ['S2']])
    for s, _ in (a, b):
        s['lengths'] = ['4']
    p = dict(systems=[a[0], b[0]]), dict(voices=['S', 'S1', 'S2'], systems=[a[1], b[1]]); was = heard(p, {})[0]; assert was['S1'] == was['S2'] == [(0, 8, 76)]
    told, bad, out = say(p, 'bar 1 note 1 S set D5'); assert not bad; now = heard(p, out)[0]; assert now['S1'] == now['S2'] == [(0, 4, 74), (4, 4, 76)]
    told, bad, out = say(p, 'bar 2 note 1 S2 set D5'); assert not bad; assert 'taken away' in told[0]; f, v = copy.deepcopy(p); questions.apply_answers([x['staves'] for x in v['systems']], f['systems'], out); per = export.build(f, v, None)[1]
    assert per['S2'][0][0]['notes'] == [(76, False)] and per['S1'][0][0]['notes'] == [(76, True)]


def test_the_report_names_the_voice_of_a_staff_of_one():
    f, v = copy.deepcopy(S1); out = say(S1, 'bar 1 note 2 S set E5')[2]; questions.apply_answers([x['staves'] for x in v['systems']], f['systems'], out); assert export.build(f, v, None)[0][0]['by_hand'] == ['S']


def test_a_tie_from_a_note_that_reaches_over_the_end_of_its_bar():
    long = copy.deepcopy(ONE); long[0][2]['dur'] = '3'; told, bad, _ = say(piece((long, ['S'])), 'bar 1 note 3 S tie'); assert not told and 'cannot be tied' in bad[0]


def test_ties_into_a_bar_are_looked_at_only_where_its_beginning_is_changed():
    ends = copy.deepcopy(ONE); ends[0][2].update(ties=[True], pitches=[['A', 0, 5]]); p = piece((ends, ['S']))
    assert (0, 81, True) in flags(p, say(p, 'bar 2 note 2 S set G5')[2], 'S', 0) and (0, 81, False) in flags(p, say(p, 'bar 2 note 1 S set G5')[2], 'S', 0)


def test_a_change_in_a_bar_that_is_the_sign_for_rests_later():
    out = say(S1, 'bar 2 note 1 S set G5')[2]; f = playing_order.with_rests(copy.deepcopy(S1[0]), dict(rests={'p1.s0.b1': {'is': 3}})); v = copy.deepcopy(S1[1]); questions.apply_answers([x['staves'] for x in v['systems']], f['systems'], out)
    bars, per, *_ = export.build(f, v, None); assert len(bars) == 5 and [bool(x) for x in per['S']] == [True, False, False, False, True]


def test_a_note_that_may_be_of_another_voice_has_to_be_named():
    p = piece(([[N(0, 1, 'C5'), N(0, 2, 'A4'), N(0, 1, 'F4')], *TWO[1:]], ['S', 'A'])); out = say(p, 'bar 1 note 1 S drop C5')[2]
    for what in ('tie', 'len 1'):
        told, bad, _ = say(p, f'bar 1 note 1 S {what}', out=copy.deepcopy(out)); assert not told and 'not certain that A4 is a note of S' in bad[0], (told, bad)


def test_the_notes_of_a_chord_one_after_another():
    """each keeps what the answer before said of it, and its place in the count"""
    p = piece(([[N(0, 2, 'C5', 'E5', grace=[['F', 0, 5]]), N(2, 2, 'D5')]], ['S'])); out = {}
    for line in ('bar 1 note 1 S E5 len 1', 'bar 1 note 1 S C5 len 0.5', 'bar 1 note 1 S change C5 to B4', 'bar 1 note 2 S set G5'):
        told, bad, out = say(p, line, out=out); assert told and not bad, (line, bad)
    assert heard(p, out)[0]['S'] == [(0, 0.125, 77), (0.125, 0.375, 71), (0.125, 0.875, 76), (2, 2, 79)]


def test_a_grace_note_of_a_hand_is_no_note_to_name():
    p = piece((ONE, ['S']), ([[N(0, 2, 'C5'), N(2, 2, 'D5', grace=[['F', 0, 5]])], [N(0, 4, 'D5')], [N(0, 4, 'C5')]], []), ([[N(0, 4, 'C3')]] * 3, [])); told, bad, out = say(p, 'bar 1 note 2 right hand tie'); assert not bad and (2.125, 5.875, 74) in heard(p, out)[0]['piano']
    told, bad, out = say(piece(([[N(0, 2, 'C5', 'E5', grace=[['F', 0, 5]])]], ['S'])), 'bar 1 note 1 S C5 len 0.5\nbar 1 note 1 S E5 len 1\nbar 1 note 1 S E5 len 0.125'); assert len(told) == 3 and not bad
    q = piece(([[N(0, 2, 'C5', 'E5', grace=[['F', 0, 5]])]], ['S'])); ends = heard(q, say(q, 'bar 1 note 1 S C5 len 1\nbar 1 note 1 S E5 len 0.125')[2])[0]['S']; assert all(d > 0 for _, d, _ in ends) and (0.0625, 0.0625, 76) in ends


def test_the_parts_of_a_voice_named_on_a_shared_staff_follow():
    a = system(1, [[[N(0, 4, 'E5'), N(0, 4, 'C4', tie=['C4'])]]], [['S', 'A']]); b = system(2, [[[N(0, 4, 'E5')]], [[N(0, 4, 'C4')]], [[N(0, 4, 'C4')]]], [['S'], ['A1'], ['A2']])
    for s, _ in (a, b):
        s['lengths'] = ['4']
    p = dict(systems=[a[0], b[0]]), dict(voices=['S', 'A', 'A1', 'A2'], systems=[a[1], b[1]]); assert heard(p, {})[0]['A1'] == [(0, 8, 60)]
    f, v = copy.deepcopy(p); out = say(p, 'bar 1 note 1 A set D4')[2]; questions.apply_answers([x['staves'] for x in v['systems']], f['systems'], out); per = export.build(f, v, None)[1]; assert per['A'][0][0]['notes'] == per['A1'][0][0]['notes'] == [(62, False)]


def test_a_change_of_a_voice_leaves_the_ties_of_the_keyboard():
    """over the end of a system, where the staves have other numbers"""
    a = system(1, [[[N(0, 4, 'E5', tie=['E5'])]], [[N(0, 4, 'F4', 'B4', tie=['F4', 'B4'])]], [[N(0, 2, 'C3'), N(2, 2, 'A2', tie=['A2'])]]], [['S'], [], []]); b = system(2, [[[N(0, 4, 'E5')]], [[N(0, 4, 'E5')]], [[N(0, 4, 'F4')]], [[N(0, 4, 'C3')]]], [['S'], ['A'], [], []])
    for s, v in (a, b):
        s['lengths'] = ['4']; [r.update(role='keyboard') for r in v['staves'] if not r['voices']]
    p = dict(systems=[a[0], b[0]]), dict(voices=['S', 'A'], systems=[a[1], b[1]])
    ties = lambda out: (lambda f, v: (questions.apply_answers([x['staves'] for x in v['systems']], f['systems'], out), {(q, t) for e in export.build(f, v, None)[3]['piano'][0] for q, t in e['notes']})[1])(*copy.deepcopy(p))
    was = ties({}); assert was == {(65, True), (71, True), (48, False), (45, True)}
    assert ties(say(p, 'bar 2 note 1 S set D5')[2]) == was and ties(say(p, 'bar 2 note 1 left hand set D3')[2]) == {(65, True), (71, True), (48, False), (45, False)} and ties(say(p, 'bar 2 note 1 right hand add D5')[2]) == was \
        and ties(say(p, 'bar 2 note 1 right hand set F4 D5')[2]) == {(65, True), (71, False), (48, False), (45, True)}


def test_a_note_tied_to_one_whose_own_tie_leads_nowhere_is_in_the_lines():
    p = piece(([[N(0, 1, 'D5'), N(1, 1, 'A4'), N(2, 2, 'A4', tie=['A4'])], [N(0, 2, 'C5'), N(2, 2, 'A4')]], ['S'])); assert (2, 2, 69) not in heard(p, {})[1]['S']
    told, bad, out = say(p, 'bar 1 note 2 S tie'); assert not bad; assert (1, 3, 69) in heard(p, out)[1]['S']


def test_the_other_notes_of_a_hand_go_on_as_they_were_read():
    p = piece((ONE, ['S']), ([[N(0, 3, 'E5'), N(3, 1, 'C5', tie=['C5'])], [N(0, 1, 'C5'), N(1, 3, 'E5')], [N(0, 4, 'C5')]], []), ([[N(0, 4, 'C5', tie=['C5'])], [N(0, 4, 'C5', 'A4')], [N(0, 4, 'C3')]], [])); was = heard(p, {})[0]['piano']
    now = heard(p, say(p, 'bar 2 note 1 left hand A4 len 1')[2])[0]['piano']; assert set(was) - set(now) == {(4, 4, 69)} and set(now) - set(was) == {(4, 1, 69)}


def test_a_name_with_a_mark():
    """S' beside S: the name was not read, and every line about one bar with it was passed over"""
    p = piece((ONE, ["S'"]), (ONE, ['S']))
    for x in ("bar 1 note 1 S' set A5", "bar 1 note 1 S' change C5 to A5", "第 1 小節第 1 個音 S' 改成 A5"):
        told, bad, out = say(p, x); now = heard(p, out)[0]; assert told and not bad and (0.0, 1.0, 81) in now["S'"] and (0.0, 1.0, 72) in now['S'], x
    for x in ("bar 1 note 1 S' len 0.5", "bar 1 S' lengths 2 1 1", "bar 2 note 1 S' drop"):
        told, bad, out = say(p, x); now = heard(p, out)[0]; assert told and not bad and now["S'"] != now['S'] == heard(p, {})[0]['S'], x


def test_a_tie_changes_no_other_note_of_that_moment():
    """a note read with a tie that leads nowhere, and longer than the bar, stays as it was read"""
    p = piece(([[N(0, 2, 'C5'), N(0, 6, 'E4', tie=['E4']), N(2, 2, 'C5')], [N(0, 1, 'E4'), N(1, 3, 'F4')]], ['A'])); was = heard(p, {})[0]['A']
    told, bad, out = say(p, 'bar 1 note 1 A tie C5'); now = heard(p, out)[0]['A']; assert not bad and [n for n in now if n[2] != 72] == [n for n in was if n[2] != 72] and (0.0, 4.0, 72) in now
    told, bad, out = say(p, 'bar 1 note 1 A C5 len 1'); now = heard(p, out)[0]['A']; assert not bad and [n for n in now if n[2] != 72] == [n for n in was if n[2] != 72]


def test_a_tie_to_a_note_that_is_there_twice():
    p = piece(([[N(0, 4, 'C5')], [N(0, 1, 'C5'), N(0, 2, 'C5'), N(2, 2, 'D5')]], ['A'])); told, bad, out = say(p, 'bar 1 note 1 A tie')
    assert not told and not out.get('notes') and 'has C5 more than once where the tie ends (bar 2, beat 1)' in bad[0]
    line = bad[0].split('"')[1]; assert line == 'bar 2 beat 1 A set C5'; told, bad, out = say(p, line, 'bar 1 note 1 A tie'); assert len(told) == 2 and not bad and (0.0, 6.0, 72) in heard(p, out)[0]['A']


def test_two_notes_of_one_moment_tied_one_after_the_other():
    p = piece(([[N(0, 4, 'C5', 'E5')], [N(0, 4, 'C5', 'E5')]], ['A'])); told, bad, out = say(p, 'bar 1 note 1 A tie C5', 'bar 1 note 1 A tie E5'); assert len(told) == 2 and not bad
    f, v = copy.deepcopy(p); questions.apply_answers([x['staves'] for x in v['systems']], f['systems'], out); e, = export.build(f, v, None)[1]['A'][0]; assert e['tied'] == {72, 76} and {q for q, t in e['notes'] if t} == {72, 76}


def test_the_new_note_of_a_chord_does_not_keep_a_tie_that_leads_nowhere():
    p = piece(([[N(0, 4, 'C5', 'E5', tie=['E5'])], [N(0, 4, 'C5', 'E5')]], ['A'])); told, bad, out = say(p, 'bar 1 note 1 A change E5 to D5'); f, v = copy.deepcopy(p)
    questions.apply_answers([x['staves'] for x in v['systems']], f['systems'], out); assert {n for e in export.build(f, v, None)[1]['A'][0] for n in e['notes']} == {(72, False), (74, False)} and 'the tie from E5' in told[0]


def test_the_other_hand_with_the_same_note_is_no_second_one():
    p = piece((ONE, ['S']), ([[N(0, 4, 'C4')], [N(0, 4, 'C4')], [N(0, 4, 'C5')]], []), ([[N(0, 4, 'C3')], [N(0, 4, 'C4')], [N(0, 4, 'C3')]], [])); told, bad, out = say(p, 'bar 1 note 1 right hand tie'); assert told and not bad


def test_notes_read_apart_are_still_told_after_the_lengths_were_given():
    p = piece(([[N(0, 1, 'C5'), N(0, 1, 'E5'), N(1, 3, 'D5'), N(1, 3, 'F5')]], ['A'])); told, bad, out = say(p, 'bar 1 A lengths 2 2', 'bar 1 note 2 A set F5'); assert not bad and 'the program had 2 separate notes there, F5 (2 quarter notes) and D5 (2 quarter notes): F5 (2 quarter notes) stays as read' in told[1]


@pytest.mark.parametrize('line, way, then', [('bar 1 note 1 A change D5 to F5', 'set F5 A4', [69, 77]), ('bar 1 note 1 A change D5 to E', 'set E5 A4', [69, 76]), ('bar 1 note 1 A drop D5', 'set A4', [69]), ('bar 1 note 1 A D5 len 1', 'set D5 A4', [69, 74]),
                                             ('bar 1 note 1 A tie D5', 'set D5 A4', [69, 74])])
def test_one_of_two_notes_of_the_same_pitch_cannot_be_named(line, way, then):
    """the line in the reply says the moment anew; copied, it is taken, and what needed one note goes on behind it"""
    p = piece(([[N(0, 2, 'D5'), N(0, 2, 'D5', 'A4'), N(2, 2, 'D5')]], ['A'])); told, bad, out = say(p, line)
    assert not told and not out.get('notes') and 'has D5 of A 2 times there' in bad[0]; copy_ = bad[0].split('"')[1]; assert copy_ == f'bar 1 beat 1 A {way}'
    more = ('len' in line or 'tie' in line); assert ('give this line again behind it' in bad[0]) == more; told, bad, out = say(p, *([copy_, line] if more else [copy_])); assert not bad and len(told) == 1 + more
    assert sorted(q for a, _, q in heard(p, out)[0]['A'] if a == 0) == then


def test_a_note_read_twice_alone_is_dropped_by_its_moment():
    p = piece(([[N(0, 2, 'D5'), N(0, 2, 'D5'), N(2, 2, 'E5')]], ['A'])); bad = say(p, 'bar 1 note 1 A drop D5')[1]; copy_ = bad[0].split('"')[1]; assert copy_ == 'bar 1 beat 1 A drop'
    told, bad, out = say(p, copy_); assert not bad and [q for a, _, q in heard(p, out)[0]['A']] == [76]


def test_a_bar_is_held_from_the_fermata_that_says_a_beat():
    """over a rest of the whole bar the sign says none (fermata.py)"""
    half = [N(0, 2, 'C5'), dict(N(2, 2, 'D5'), fermata=True)]; rest = [dict(N(0, 4, 'C4'), rest=True, whole_rest=True, pitches=[], ties=[], fermata=True)]
    f, v = piece(([half, [N(0, 4, 'C5')]], ['S']), ([copy.deepcopy(rest), copy.deepcopy(rest)], ['A'])); bars, per = export.build(f, v, None, None)[:2]
    assert [b['ferm'] for b in bars] == [[(2, 2)], [(0, 4)]] and export.pauses(bars, [0, 1], per) == {(2, 4), (4, 8)}
