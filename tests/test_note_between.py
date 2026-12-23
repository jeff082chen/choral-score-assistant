"""More notes at once than voices on a shared staff (rules: note-between): the notes between go to the voice whose chord they stand
in; where the chord does not say it both voices get them. All of them are listed."""
import collections, json, os, sys
from fractions import Fraction as F
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
sys.path.insert(0, os.path.dirname(__file__))
import export
from test_sections import system


def chord(notes, onset='0', dur='1'):
    ps = [[n[0], -1 if 'b' in n else 0, int(n[-1])] for n in notes.split()]
    return dict(onset=onset, dur=dur, rest=False, pitches=ps, ties=[False] * len(ps))


def built(*events, voices=('S', 'A'), **staff):
    a = system(1, [[list(events)]], [list(voices)]); a[0]['staves'][0].update(top=100, bottom=140, spacing=10, clef=['G', 2, 0]); a[1]['staves'][0].update(staff)
    bars, per, _, _ = export.build(dict(systems=[a[0]]), dict(voices=list(voices), systems=[a[1]]), None)
    names = {export.midi_pitch(p): export.name_of(p) for e in events for p in e['pitches']}
    return {v: [(str(e['onset']), ' '.join(names[n] for n, _ in e['notes'])) for e in per[v][0]] for v in voices}, bars


def heard(*events, **k):
    return {v: [x for _, x in xs] for v, xs in built(*events, **k)[0].items()}


def test_all_on_one_stem_goes_to_both_and_is_listed():
    got, bars = built(chord('C4 F4 A4'))
    assert got == dict(S=[('0', 'A4 F4')], A=[('0', 'C4 F4')])
    x, = export.between_listed(bars)
    assert (x['page'], x['system'], x['staff'], x['voices'], x['first']) == (1, 0, 0, ['S', 'A'], 0) and 'bar 1 beat 1: F4' in x['why'] and 'S and A both have it' in x['why']
    assert bars[0]['between'] == [dict(staff=0, voices=['S', 'A'], onset=F(0), note=65, to=['S', 'A'], by='both', name='F4')]


def test_stems_up_and_down_say_whose_the_note_is():
    assert heard(chord('A4'), chord('C4 F4')) == dict(S=['A4'], A=['C4 F4'])
    assert heard(chord('F4 A4'), chord('C4')) == dict(S=['A4 F4'], A=['C4'])
    bars = built(chord('F4 A4'), chord('C4'))[1]
    x, = export.between_listed(bars)
    assert [(b['by'], b['to']) for b in bars[0]['between']] == [('chord', ['S'])] and (x['stem'], x['both']) == (1, 0)
    assert '1 went to the voice whose stem it is on (bar 1 beat 1: ' in x['why'] and ' to S)' in x['why'] and 'both have' not in x['why'] and 'answer "bar 1 swap S"' in x['why']


def test_four_notes_two_on_each_stem():
    got, bars = built(chord('A4 C5'), chord('C4 F4'))
    assert got == dict(S=[('0', 'C5 A4')], A=[('0', 'C4 F4')]) and len(bars[0]['between']) == 2 and [(x['stem'], x['both']) for x in export.between_listed(bars)] == [(2, 0)]


def test_crossed_stems_leave_the_notes_given_and_give_the_one_between_to_both():
    got, bars = built(chord('F4'), chord('C4 A4'))       # stem up in the middle, the chord round it
    assert got['S'] == [('0', 'F4'), ('0', 'A4')] and got['A'] == [('0', 'F4'), ('0', 'C4')] and len(export.between_listed(bars)) == 1


def test_a_note_that_comes_in_while_another_is_held():
    got, bars = built(chord('C4', dur='4'), chord('F4 A4', '2', '2'))
    assert got == dict(S=[('0', 'C4'), ('2', 'A4 F4')], A=[('0', 'C4')]) and len(export.between_listed(bars)) == 1
    got, bars = built(chord('C4', dur='4'), chord('A4', dur='4'), chord('F4', '2'))
    assert got == dict(S=[('0', 'A4'), ('2', 'F4')], A=[('0', 'C4'), ('2', 'F4')])
    assert [(x['name'], x['onset']) for x in bars[0]['between']] == [('F4', 2)]
    # the note between is given when it begins, and not once more when the outer ones move on
    got, bars = built(chord('C4'), chord('F4', dur='2'), chord('A4'), chord('C4', '1'), chord('A4', '1'))
    assert sum('F4' == n for _, n in got['S']) == 1 and len(bars[0]['between']) == 1


def test_as_many_notes_as_voices_or_a_pitch_a_voice_has_already_changes_nothing():
    for ev in ([chord('C4 A4')], [chord('C4'), chord('A4')], [chord('A4')], [chord('A4'), chord('C4 A4')]):
        assert 'between' not in built(*ev)[1][0]
    assert heard(chord('A4'), chord('C4 A4')) == dict(S=['A4'], A=['C4'])
    assert heard(chord('C4 E4 G4'), voices=('S', 'A', 'T')) == dict(S=['G4'], A=['E4'], T=['C4'])


def test_three_voices():
    assert heard(chord('A4 C5'), chord('F4'), chord('C4'), voices=('S', 'A', 'T')) == dict(S=['C5'], A=['A4', 'F4'], T=['F4', 'C4'])
    assert heard(chord('C5'), chord('A4'), chord('C4 F4'), voices=('S', 'A', 'T')) == dict(S=['C5'], A=['A4'], T=['C4 F4'])


def test_where_the_user_says_the_lines_cross_the_chord_still_counts():
    assert heard(chord('A4'), chord('C4 F4'), swaps=[dict(voice='staff:0', col=0, onset='0')]) == dict(S=['C4 F4'], A=['A4'])


def test_a_part_of_a_section_gets_what_the_section_gets_and_the_note_is_noted_once():
    a = system(1, [[[chord('A4'), chord('C4 F4')]]], [['S', 'A']])
    _, per, _, _ = r = export.build(dict(systems=[a[0]]), dict(voices=['S', 'A', 'A1', 'A2', 'S1', 'S2'], systems=[a[1]]), None)
    assert all(len(per[v][0][0]['notes']) == 2 for v in ('A', 'A1', 'A2')) and len(r[0][0]['between']) == 1


def test_switched_off_it_is_as_before(monkeypatch):
    monkeypatch.setattr(export.rules, 'SKIP', {'note-between'})
    assert heard(chord('C4 F4 A4')) == dict(S=['A4'], A=['C4'])


def test_the_report_and_the_review_list_have_one_item_for_a_staff_of_a_system(tmp_path, monkeypatch):
    import review, run
    from test_export_twice import _job
    def files(root, *bars):
        job = _job(root, 0, (4, 4), 4); f = json.load(open(root / 'work' / 'fused.json')); v = json.load(open(root / 'work' / 'voices.json'))
        s = f['systems'][0]; n = len(bars)
        s.update(ncol=n, lengths=['4'] * n, repeats=[[0, 0]] * n, metre_a=[[4, 4]] * n, extents=[[100 * c, 100 * c + 100] for c in range(n)])
        s['staves'][0].update(top=100, bottom=140, spacing=10, clef=['G', 2, 0], bars=[dict(events=b, status='agree', L='4', a=None, h=None) for b in bars])
        v.update(voices=['S', 'A'], flags=[]); v['systems'][0]['staves'][0].update(voices=['S', 'A'], name='S+A')
        json.dump(f, open(root / 'work' / 'fused.json', 'w')); json.dump(v, open(root / 'work' / 'voices.json', 'w'))
        for main, args in ((export.main, [job, '--no-audio', '--tempo', '96']), (review.main, [str(root)])):
            monkeypatch.setattr(sys, 'argv', ['x'] + args)
            try:
                main()
            except SystemExit as e:
                assert e.code in (0, 3)
        run.report(str(root))
        return (json.load(open(root / 'out' / 'export_report.json')), (root / 'out' / 'report.md').read_text(),
                [i for i in json.load(open(root / 'out' / 'review' / 'review.json'))['items'] if i['reason'] == 'note-between'])
    one, two = [chord('C4 F4 A4', dur='4')], [chord('Bb3 F4', dur='4'), chord('A4', dur='4')]
    exp, md, items = files(tmp_path / 'a', two, one, one)
    assert [(x['bar'], x['by'], x['onset']) for x in exp['notes_between']] == [(1, 'chord', '0'), (2, 'both', '0'), (3, 'both', '0')]
    i, = items; x, = exp['notes_between_listed']; assert (x['page'], x['system'], x['bar'], x['stem'], x['both']) == (1, 1, 1, 1, 2)
    assert (i['bar'], i['bar_in_system'], i['page'], i['system'], i['staff'], i['part']) == (1, 1, 1, 1, 1, 'S+A')
    # the stem of bar 1 divides A; the notes of bars 2 and 3, which both have, are in no line, not in those of A either
    assert ': S in bars 2, 3; A in bars 2, 3. ' in x['why'] and [y['left_out'] for y in exp['notes_between']] == [[], ['S', 'A'], ['S', 'A']]
    assert 'bar 2 beat 1: F4; bar 3 beat 1: F4' in x['why'] and x['why'] in i['why'] and x['why'] in md and '## Notes between two voices of one staff' in md
    exp, md, items = files(tmp_path / 'b', two)
    assert len(items) == len(exp['notes_between_listed']) == 1 and '1 went to the voice whose stem' in items[0]['why'] and items[0]['why'].count('both') == 0 and 'Notes between' in md
    assert 'notes_between' not in files(tmp_path / 'c', [chord('A4', dur='4')])[0]
    # the A4 of S is held over the bar line, and one from a chord comes in between: the file of S has it whole, and both steps take the notes so
    import mido
    held = [dict(chord('A4', dur='4'), ties=[True]), chord('C4', dur='4')]; asked = []
    real = export.sung; monkeypatch.setattr(export, 'sung', lambda *a: asked.append(sys.argv[1]) or real(*a))
    files(tmp_path / 'tied', held + [chord('A4 C5', '1')], [chord('A4', dur='4'), chord('C4', dur='4')])
    t = 0; on = {}; spans = []; m = mido.MidiFile(str(tmp_path / 'tied' / 'out' / 'midi' / 'S.mid'))
    for x in m.tracks[1]:
        t += x.time
        if x.type == 'note_on' and x.velocity:
            on[x.note] = t
        elif x.type in ('note_on', 'note_off') and x.note in on:
            spans.append((round(on.pop(x.note) / m.ticks_per_beat, 1), round(t / m.ticks_per_beat, 1), x.note))
    assert (0.0, 8.0, 69) in spans, spans
    assert len(set(asked)) == 2                 # export and the review list


def test_on_many_systems_the_same_voices_are_one_item_and_every_note_stays_noted():
    def of(n, low):
        ss = [system(1 + i // 4, [[[chord('C4 F4 A4')]], [[chord('C3 F3 A3' if i < low else 'C3 A3')]]], [['S', 'A'], ['T', 'B']]) for i in range(n)]
        for i, x in enumerate(ss):
            x[0]['system'] = i % 4
        bars = export.build(dict(systems=[x[0] for x in ss]), dict(voices=['S', 'A', 'T', 'B'], systems=[x[1] for x in ss]), None)[0]
        return bars, export.between_listed(bars)
    _, xs = of(9, 3)
    assert [x['voices'] for x in xs].count(['S', 'A']) == 9 and len(xs) == 12
    assert [x['first'] for x in xs if x['voices'] == ['S', 'A']] == list(range(9))              # each at its own bar
    bars, xs = of(12, 3)
    x, = [x for x in xs if x['voices'] == ['S', 'A']]
    assert len(xs) == 4 and (x['page'], x['system'], x['staff'], x['first']) == (1, 0, 0, 0)
    assert 'on 12 systems' in x['why'] and '(bars 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12)' in x['why'] and 'questions.md' in x['why']
    assert sum(len(b['between']) for b in bars) == 15
    assert len(of(10, 0)[1]) == 1


def test_lines_that_cross():
    """the outer notes are given from the top as before, whatever the stems say; the note between follows its chord. Right where the
    lines interleave; where the first voice stands under the whole chord of the other, it goes with the outer note that was given wrongly"""
    assert heard(chord('D4 A4'), chord('C4 F4')) == dict(S=['A4 D4'], A=['C4 F4'])
    under = [chord('C4'), chord('F4 A4')]                    # the first voice sings C4
    assert heard(*under) == dict(S=['A4 F4'], A=['C4'])
    assert heard(*under, swaps=[dict(voice='staff:0', col=0, onset='0')]) == dict(S=['C4'], A=['A4 F4'])      # the user's answer turns all of it


def test_a_pitch_both_chords_have_between_goes_to_both_and_once():
    got, bars = built(chord('F4 A4'), chord('C4 F4'))
    assert {v: sorted(' '.join(n for _, n in xs).split()) for v, xs in got.items()} == dict(S=['A4', 'F4'], A=['C4', 'F4'])
    assert [x['by'] for x in bars[0]['between']] == ['chord', 'chord']
    got, bars = built(chord('A4'), chord('F4'), chord('F4'), chord('C4'))
    assert all(' '.join(n for _, n in got[v]).split().count('F4') == 1 for v in 'SA') and len(bars[0]['between']) == 1


def test_a_section_that_divides_into_its_parts_is_no_shared_staff():
    a = system(1, [[[chord('C4 F4 A4')]]], [['A']])
    bars, per, _, _ = export.build(dict(systems=[a[0]]), dict(voices=['A', 'A1', 'A2'], systems=[a[1]]), None)
    assert [len(per[v][0][0]['notes']) for v in ('A', 'A1', 'A2')] == [3, 1, 1] and 'between' not in bars[0]


def test_names_of_notes():
    assert [export.name_of(p) for p in (['B', -1, 3], ['F', 2, 4], ['C', 0, 5])] == ['Bb3', 'F##4', 'C5']


def single(who, *events, voices=('S', 'A'), order=(0,), **staff):
    """the line of a voice in all.mid"""
    a = system(1, [[list(events)]], [list(voices)]); a[1]['staves'][0].update(staff); n = len(order)
    bars, per, _, _ = export.build(dict(systems=[a[0]]), dict(voices=list(voices), systems=[a[1]]), None)
    return [(str(t), str(d), m) for t, d, m in export.voice_lines(export.flatten(bars, order, per[who])[0], bars, order, per[who], divide=False)[0]]


def test_in_a_single_line_the_voices_own_note_stands_before_one_it_got_besides(monkeypatch):
    all_ = chord('C4 F4 A4')
    assert single('S', all_) == [('0', '1', 69)] and single('A', all_) == [('0', '1', 60)]           # the upper voice, the lower voice
    turned = dict(swaps=[dict(voice='staff:0', col=0, onset='0')])                                   # the lines cross: each has the other end
    assert single('S', all_, **turned) == [('0', '1', 60)] and single('A', all_, **turned) == [('0', '1', 69)]
    # the own note is not cut short by one that comes in between, nor by a pitch tied to it
    assert single('S', chord('C4', dur='4'), chord('A4', dur='4'), chord('F4', '2', '1')) == [('0', '4', 69)]
    monkeypatch.setattr(export.rules, 'SKIP', {'own-note-first'})
    assert single('S', all_) == [('0', '1', 65)]


def test_of_two_own_notes_the_lowest_stays_in_a_single_line():
    assert single('S', chord('F4 A4'), voices=('S',)) == [('0', '1', 65)]
    assert single('S', chord('A4'), voices=('S',)) == [('0', '1', 69)]


def test_all_mid_keeps_the_own_note_and_the_file_of_the_voice_has_both(tmp_path, monkeypatch):
    from test_export_twice import _job
    import mido
    job = _job(tmp_path, 0, (4, 4), 4); f = json.load(open(tmp_path / 'work' / 'fused.json')); v = json.load(open(tmp_path / 'work' / 'voices.json')); s = f['systems'][0]; n = 60
    s.update(ncol=n, lengths=['4'] * n, repeats=[[0, 0]] * n, metre_a=[[4, 4]] * n, extents=[[100 * c, 100 * c + 100] for c in range(n)])
    s['staves'][0].update(top=100, bottom=140, spacing=10, clef=['G', 2, 0], bars=[dict(events=[chord('C4 F4 A4' if c == 3 else 'C4 A4', dur='4')], status='x', L='4', a=None, h=None) for c in range(n)])
    v.update(voices=['S', 'A'], flags=[]); v['systems'][0]['staves'][0].update(voices=['S', 'A'], name='S+A')
    json.dump(f, open(tmp_path / 'work' / 'fused.json', 'w')); json.dump(v, open(tmp_path / 'work' / 'voices.json', 'w'))
    monkeypatch.setattr(sys, 'argv', ['x', job, '--no-audio', '--tempo', '96']); export.main()
    heard_in = lambda name: [m.note for t in mido.MidiFile(str(tmp_path / 'out' / 'midi' / name)).tracks for m in t if m.type == 'note_on' and m.velocity]
    assert sorted(set(heard_in('S.mid'))) == [65, 69] and sorted(set(heard_in('all.mid'))) == [60, 69] and len(heard_in('all.mid')) == 2 * n


def test_notes_told_by_their_stem_are_never_drawn_together_over_the_systems():
    """on many systems too each system keeps its item: only notes that both voices got say that the staff may be none of voices"""
    def of(stem_only, both):
        ss = [system(1 + i, [[[chord('F4 A4'), chord('C4')] if i < stem_only else [chord('C4 F4 A4')]]], [['S', 'A']]) for i in range(stem_only + both)]
        return export.between_listed(export.build(dict(systems=[x[0] for x in ss]), dict(voices=['S', 'A'], systems=[x[1] for x in ss]), None)[0])
    assert [(x['stem'], x['both'], x['systems']) for x in of(12, 0)] == [(1, 0, 1)] * 12
    assert [(x['stem'], x['both'], x['systems']) for x in of(2, 10)] == [(1, 0, 1)] * 2 + [(0, 10, 10)]
    assert '(bars 3, 4, 5, 6, 7, 8, 9, 10, 11, 12)' in of(2, 10)[-1]['why'] and 'whose stem' not in of(2, 10)[-1]['why']


def lines_and_words(*per_bar, voices=('S', 'A'), status='agree', **staff):
    """-> ({voice: how many lines}, what is said of the notes between, the bars) of a piece of one bar per argument"""
    s = system(1, [[list(b) for b in per_bar]], [list(voices)]); s[1]['staves'][0].update(staff)
    for b in s[0]['staves'][0]['bars']:
        b['status'] = status
    bars, per, _, _ = export.build(dict(systems=[s[0]]), dict(voices=list(voices), systems=[s[1]]), None)
    order = list(range(len(bars))); parts = {v: export.flatten(bars, order, per[v])[0] for v in per}
    tracks, voice_of, leaves = export.tracks_of(parts, per, bars, order, {})
    export.mark_left_out(bars, order, parts, voice_of, leaves)
    n = collections.Counter(voice_of.get(name, name) for name, _ in leaves)
    return dict(n), ' '.join(x['why'] for x in export.between_listed(bars)), bars


def test_a_note_both_voices_have_is_no_sign_that_either_divides_and_is_said_to_be_in_its_own_file_only():
    n, why, bars = lines_and_words(*[[chord('C4 F4 A4')]] * 4)
    assert n == dict(S=1, A=1)
    assert 'In the file of the voice only, not in all.mid nor in the files of its lines' in why and 'S in bars 1, 2, 3, 4; A in bars 1, 2, 3, 4' in why
    assert all(x['left_out'] == ['S', 'A'] for b in bars for x in b['between'])


def test_a_note_told_by_its_stem_divides_the_voice_and_is_in_its_lines():
    n, why, bars = lines_and_words(*[[chord('F4 A4'), chord('C4')]] * 4)
    assert n == dict(S=2, A=1) and 'only, not in all.mid' not in why
    assert all(x['left_out'] == [] for b in bars for x in b['between'])


def test_a_note_told_by_its_stem_in_a_bar_the_engines_do_not_read_alike_is_in_no_line():
    own = [chord('F4 A4'), chord('C4')]
    for status in ('prior', 'single', 'rule-length'):
        n, why, bars = lines_and_words(*[own] * 4, status=status)
        assert n == dict(S=1, A=1) and '4 went to the voice whose stem' in why and ': S in bars 1, 2, 3, 4. ' in why
        assert all(x['by'] == 'chord' and x['to'] == x['left_out'] == ['S'] for b in bars for x in b['between'])
    # what the user wrote for the bar is no reading of one engine
    n, why, _ = lines_and_words(*[own] * 4, status='prior', edits=[dict(col=c, onset='0', op='add', pitches=[]) for c in range(4)])
    assert n == dict(S=2, A=1) and 'only, not in all.mid' not in why


def test_a_note_both_have_is_in_no_line_of_a_voice_that_divides_anyway():
    own = [chord('F4 A4'), chord('C4')]
    for more in ('C4 F4 A4', 'C4 E4 F4 A4'):
        n, why, bars = lines_and_words(*[own] * 4, *[[chord(more)]] * 4)
        assert n == dict(S=2, A=1) and 'S in bars 5, 6, 7, 8' in why and 'A in bars 5, 6, 7, 8' in why


def test_which_notes_are_in_the_own_file_only():
    def left(parts, lines, order=(0,)):
        bars = [dict(L=F(4), between=[dict(onset=F(1), note=65, to=['S'])])]
        export.mark_left_out(bars, list(order), dict(S=parts), {'S-upper': 'S'}, [('S-upper', lines)])
        return bars[0]['between'][0]['left_out']
    note = (F(1), F(1), 65, 'x'); held = (F(0), F(4), 65, 'x'); other = (F(1), F(1), 69, 'x')
    assert left([note], []) == ['S'] and left([note], [other]) == ['S'] and left([note], [note]) == []
    assert left([held], [held]) == [] and left([held], [other]) == ['S']   # it sounds on from before
    assert left([other], [other]) == []                                   # the file of the voice does not have it either (a bar without pitch)
    later = (F(5), F(1), 65, 'x')
    assert left([note, later], [later], (0, 0)) == ['S'] and left([note, later], [note], (0, 0)) == ['S']      # in one playing of the bar only


def test_a_pitch_told_by_one_chord_and_not_by_another_counts_as_told():
    # the F4 is on the stem of S and once more by itself: S divides by it
    n, _, _ = lines_and_words(*[[chord('F4 A4'), chord('F4'), chord('C4')]] * 4)
    assert n['S'] == 2


def test_one_moment_divides_a_voice_only_where_both_engines_read_it():
    piece = [[chord('F4 A4', dur='4')], *[[chord('A4', dur='4')]] * 9]
    assert lines_and_words(*piece, voices=('S',))[0] == dict(S=2) and lines_and_words(*piece, voices=('S',), status='prior')[0] == dict(S=1)


def test_on_many_systems_too_it_is_said_which_are_in_the_own_file_only():
    ss = [system(1 + i // 4, [[[chord('C4 F4 A4')]]], [['S', 'A']]) for i in range(12)]
    for i, x in enumerate(ss):
        x[0]['system'] = i % 4
    bars, per, _, _ = export.build(dict(systems=[x[0] for x in ss]), dict(voices=['S', 'A'], systems=[x[1] for x in ss]), None)
    order = [0, 0, *range(1, 11)]                              # bar 1 is played twice, bar 12 never
    parts = {v: export.flatten(bars, order, per[v])[0] for v in per}
    export.mark_left_out(bars, order, parts, *export.tracks_of(parts, per, bars, order, {})[1:])
    x, = export.between_listed(bars)
    assert x['systems'] == 12 and 'S in bars 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11; A in bars 1,' in x['why'] and '12)' in x['why'] and x['both'] == 12
