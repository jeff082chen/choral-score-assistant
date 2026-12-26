"""export.py: every note that goes in is heard, or there is a reason that is named here: tied to the one before, sounding already on the same pitch,
or silent by the user's word (playing_order.resting)."""
import os, random, sys
from fractions import Fraction as F
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import export

BAR4 = lambda n: [dict(L=F(4)) for _ in range(n)]
ev = lambda on, dur, *notes, **k: dict(onset=F(on), dur=F(dur), notes=[(p, t) for p, t in notes], fermata=False, **k)


def unheard(bars, order, events, off=()):
    """the notes of the events, as played, at whose beginning nothing of their pitch sounds in what flatten gives, but for the ones that go on
    from one that is tied to them: those are no beginning"""
    notes, _, _ = export.flatten(bars, order, events, off); given, t = [], F(0)
    for k, i in enumerate(order):
        given += [(t + e['onset'], e['dur'], p, tie) for e in (events[i] if k not in off else ()) for p, tie in e['notes']]; t += bars[i]['L']
    begins = [n for n in given if not any(tie and p == n[2] and on + d == n[0] for on, d, p, tie in given)]
    return [n for n in begins if not any(m[2] == n[2] and m[0] <= n[0] < m[0] + m[1] for m in notes)]


def test_a_tie_that_finds_no_partner_ends_where_it_was_written_also_when_the_pitch_comes_again():
    events = [[ev(0, 2, (61, True)), ev(2, 2, (63, False))], [ev(0, 2, (65, False)), ev(2, 2, (61, False))]]
    assert export.flatten(BAR4(2), [0, 1], events)[0] == [(0, 2, 61), (2, 2, 63), (4, 2, 65), (6, 2, 61)]


def test_a_tied_note_longer_than_the_time_to_the_next_of_its_pitch_ends_there():
    events = [[ev(0, 4, (65, True)), ev(3, 1, (65, False))]]
    assert export.flatten(BAR4(1), [0], events)[0] == [(0, 3, 65), (3, 1, 65)]


def test_what_sounds_already_is_not_written_a_second_time():
    events = [[ev(0, 2, (65, True)), ev(0, 2, (65, False)), ev(2, 2, (60, False))]]
    assert export.flatten(BAR4(1), [0], events)[0] == [(0, 2, 65), (2, 2, 60)]
    events = [[ev(0, 2, (65, True)), ev(0, 3, (65, True)), ev(3, 1, (60, False))], [ev(1, 1, (65, False))]]        # two of them and neither is heard: the longer
    assert export.flatten(BAR4(2), [0, 1], events)[0] == [(0, 3, 65), (3, 1, 60), (5, 1, 65)]


def test_a_tie_that_finds_its_partner_is_one_note():
    events = [[ev(0, 4, (65, True))], [ev(0, 4, (65, True))], [ev(0, 1, (65, False)), ev(2, 1, (65, False))]]
    assert export.flatten(BAR4(3), [0, 1, 2], events)[0] == [(0, 9, 65), (10, 1, 65)]


@pytest.mark.parametrize('seed', range(60))
def test_no_note_is_lost_whatever_the_ties_say(seed):
    r = random.Random(seed); bars = BAR4(5); order = [0, 1, 2, 1, 2, 3, 4]; off = {3} if seed % 3 == 0 else set()
    events = [[ev(F(r.randrange(8), 2), F(r.randint(1, 8), 2), *[(p, r.random() < .5) for p in r.sample((60, 62, 64), r.randint(1, 2))]) for _ in range(r.randint(0, 6))] for _ in bars]
    assert unheard(bars, order, events, off) == []
    assert all(d > 0 for _, d, _ in export.flatten(bars, order, events, off)[0])
    notes, _, _ = export.sung(bars, order, events, off); assert notes == export.flatten(bars, order, events, off)[0]


# --- not in the single lines (rules: tied-note-no-line)

def all_mid(events, n=2, off=(), bars=None, order=None):
    """-> ({line: notes} of all.mid for a voice S, what the report says is in no line)"""
    per = dict(S=[[dict(dict(added=[], unsure=[], sure=True), **e) for e in b] for b in events]); bars = bars or [dict(b, page=1, system=0) for b in BAR4(n)]
    order = order or list(range(n)); silent = dict(S=off); parts = {'S': export.sung(bars, order, per['S'], off)[0]}; _, of, leaves = export.tracks_of(parts, per, bars, order, {}, off=silent)
    return dict(leaves), [(x['bar'], x['onset'], x['note'], x.get('tied', False)) for x in export.in_no_line(bars, order, parts, of, leaves, export.late_notes(bars, order, per, silent))]


TWO = [ev(0, 1, (72, False), (65, False)), ev(1, 1, (71, False), (64, False))]           # a bar in which the voice divides


def test_the_late_note_is_in_no_line_and_told():
    assert all_mid([[ev(0, 2, (60, True))], [ev(1, 1, (60, False))]]) == ({'S': [(5, 1, 60)]}, [(1, '0', 'C4', True)])
    lines, told = all_mid([[*TWO, ev(2, 2, (69, True))], [*TWO, ev(2, 1, (69, False))]])
    assert told == [(1, '2', 'A4', True)] and all((2, 2, 69) not in ns and (6, 1, 69) in ns for ns in lines.values()) and list(lines) == ['S-upper', 'S-lower']


def test_it_does_not_make_a_voice_divide(monkeypatch):
    events = [[ev(b, 1, (72, False)) for b in range(4)] + [ev(b, 1, (60 + b, True)) for b in range(3)], [ev(b + 1, 1, (60 + b, False)) for b in range(3)]]
    lines, told = all_mid(events); assert lines == {'S': [(b, 1, 72) for b in range(4)] + [(5 + b, 1, 60 + b) for b in range(3)]} and [x[1] for x in told] == ['0', '1', '2']
    monkeypatch.setattr(export.rules, 'SKIP', {'tied-note-no-line'}); lines, told = all_mid(events); assert len(lines) > 1 and not any(x[3] for x in told)


def test_with_a_note_given_from_a_chord_too():
    events = [[ev(0, 2, (60, True), sure=True), ev(2, 1, (69, False), added=[69], unsure=[])], [ev(1, 1, (60, False))]]
    assert all_mid(events) == ({'S': [(2, 1, 69), (5, 1, 60)]}, [(1, '0', 'C4', True)])


def test_by_the_order_the_bars_are_played_in_and_told_once_and_not_where_the_voice_rests():
    events = [[ev(0, 2, (60, True))], [ev(1, 1, (60, False))]]; order = [0, 1, 0, 1]
    assert all_mid(events, order=order) == ({'S': [(5, 1, 60), (13, 1, 60)]}, [(1, '0', 'C4', True)])
    assert all_mid(events, order=order, off=(0,))[1] == [(1, '0', 'C4', True)] and all_mid(events, order=order, off=(0, 2))[1] == []


def test_of_a_voice_only_the_late_notes_are_marked_and_of_one_that_does_not_divide_only_they_are_told():
    """a voice that divides with a note there is no room for and a late one; one that does not divide, with two notes at once (told elsewhere) and a late one"""
    four = [ev(b, 1, (72, False), (60, False)) for b in range(1, 4)]
    lines, told = all_mid([[ev(0, 1, (72, False), (69, False), (60, False), sure=False), *four], [*TWO, ev(2, 2, (67, True))], [ev(0, 1, (72, False), (60, False)), ev(1, 1, (67, False))]], 3)
    assert len(lines) == 2 and told == [(1, '0', 'A4', False), (2, '2', 'G4', True)]
    lines, told = all_mid([[ev(0, 1, (72, False), (69, False), sure=False), ev(2, 2, (60, True))], [ev(1, 1, (60, False))]]); assert list(lines) == ['S'] and told == [(1, '2', 'C4', True)]


def test_what_is_late_only_one_of_the_times_the_bar_is_played_keeps_its_mark():
    bars = [dict(b, page=1, system=0) for b in BAR4(1)]; parts = dict(S=[(F(0), F(2), 60), (F(4), F(2), 60)]); got = export.in_no_line(bars, [0, 0], parts, {'S-upper': 'S'}, [('S-upper', [])], dict(S=parts['S'][:1]))
    assert len(got) == 1 and got[0]['tied']


def test_the_lines_rest_where_the_voice_does():
    events = [[ev(0, 2, (60, False))], [ev(1, 1, (62, False))]]; assert all_mid(events, off=(0,))[0] == {'S': [(5, 1, 62)]}


def test_the_whole_way_to_the_files_and_the_report(tmp_path, monkeypatch):
    """S sings two notes at once and divides, A does not; each has a late note. Both are in the file of the voice and in the report, and in no line"""
    import json, mido
    from test_notes_in_no_line import piece, run
    job = piece(tmp_path, stacks=((72, 65),) * 4 + ((69,), (72, 65), (69,))); w = tmp_path / 'work'; f = json.load(open(w / 'fused.json')); v = json.load(open(w / 'voices.json')); s = f['systems'][0]
    s['staves'][0]['bars'][4]['events'][0]['ties'] = [True]; s['staves'].append(json.loads(json.dumps(s['staves'][0]))); s['staves'][1].update(top=300, bottom=340)
    for c, b in enumerate(s['staves'][1]['bars']):
        b['events'][0].update(pitches=[['D' if c in (4, 6) else 'E', 0, 4]], ties=[c == 4])
    v['voices'] = ['S', 'A']; v['systems'][0]['staves'].append(dict(v['systems'][0]['staves'][0], voices=['A'], name='A')); json.dump(f, open(w / 'fused.json', 'w')); json.dump(v, open(w / 'voices.json', 'w'))
    json.dump(dict(groups={'choir': ['S', 'A']}), open(tmp_path / 'answers.json', 'w'))
    seen = {}; real, late = export.in_no_line, export.late_notes
    monkeypatch.setattr(export, 'in_no_line', lambda *a: seen.update(numbered=a[6]) or real(*a)); monkeypatch.setattr(export, 'late_notes', lambda *a: seen.update(off=a[3]) or late(*a)); run(job, monkeypatch)
    rep = json.load(open(tmp_path / 'out' / 'export_report.json')); assert [(x['voice'], x['bar'], x['note'], x['tied']) for x in rep['notes_in_no_line']] == [('S', 5, 'A4', True), ('A', 5, 'D4', True)]
    count = lambda name, p: sum(m.type == 'note_on' and m.velocity > 0 and m.note == p for t in mido.MidiFile(tmp_path / 'out' / 'midi' / f'{name}.mid').tracks for m in t)
    assert [count(n, 69) for n in ('S', 'S-upper', 'S-lower', 'all')] == [2, 1, 1, 2] and [count(n, 62) for n in ('A', 'all')] == [2, 1]
    assert [count('group_choir', p) for p in (69, 62)] == [2, 2] and [count(f'{n}_guide', 69) for n in ('S', 'S-upper', 'A')] == [2, 1, 2]        # a group is made of the voices' own files
    assert seen == dict(numbered={}, off={})


def test_a_section_is_told_by_the_lines_of_its_parts():
    bars = [dict(b, page=1, system=0) for b in BAR4(1)]; parts = dict(S=[(F(0), F(2), 60), (F(2), F(1), 62)], S1=[(F(0), F(2), 60)], S2=[(F(2), F(1), 62)]); late = dict(S=[(F(0), F(2), 60), (F(2), F(1), 62)])
    got = export.in_no_line(bars, [0], parts, {}, [('S1', []), ('S2', parts['S2'])], late, dict(S=['S1', 'S2'])); assert [(x['voice'], x['note']) for x in got] == [('S', 'C4')]


def test_a_late_note_between_is_told_also_where_it_is_named_as_left_out():
    bars = [dict(b, page=1, system=0) for b in BAR4(1)]; bars[0]['between'] = [dict(note=60, onset=F(0), to=['S'], left_out=['S'])]; parts = dict(S=[(F(0), F(2), 60)])
    assert len(export.in_no_line(bars, [0], parts, {}, [('S', [])], dict(S=parts['S']))) == 1


@pytest.mark.parametrize('seed', range(80))
def test_the_lines_are_those_of_a_voice_without_the_late_notes(seed, monkeypatch):
    r = random.Random(seed); order = [0, 1, 0, 1, 2, 3]
    events = [[ev(F(r.randrange(8), 2), F(r.randint(1, 4), 2), *[(p, r.random() < .4) for p in r.sample((60, 62, 64, 67), r.randint(1, 3))]) for _ in range(r.randint(0, 6))] for _ in range(4)]
    got, told = all_mid(events, 4, order=order); real = export.flatten; bars = BAR4(4); late = set(real(bars, order, events)[0]) - set(real(bars, order, events, late=False)[0])
    assert {x[:2] for x in told if x[3]} == {(order[int(n[0] // 4)] + 1, str(n[0] % 4)) for n in late}
    monkeypatch.setattr(export, 'flatten', lambda *a, **k: real(*a[:4], late=False)); assert all_mid(events, 4, order=order)[0] == got


def test_a_late_note_whose_beginning_falls_where_the_voice_rests_is_told_from_where_it_is_sung():
    events = [[ev(0, 4, (60, True))], [ev(0, 2, (60, True))], [ev(1, 1, (60, False))]]
    assert all_mid(events, 3)[1] == [(1, '0', 'C4', True)] and all_mid(events, 3, off=(0,)) == ({'S': [(9, 1, 60)]}, [(2, '0', 'C4', True)])
