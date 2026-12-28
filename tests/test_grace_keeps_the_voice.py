"""The time a grace note takes from the note it stands before does not make that note another voice's (the A4 of S went to A, and S had the grace note alone), and a
line that leads over a grace note is no tie (the first note waited for a partner and was in no file of a line)."""
import pytest
from fractions import Fraction as F
from test_only_the_voice_named import APART, CHORD, N, build, sung
from test_sections import system
import export, rules
G = lambda e, *g: dict(e, grace=[[x[0], 0, int(x[1])] for x in g])
TWO = [N(0, '1/2', 'F4'), N(0, '1/2', 'A4'), N('1/2', '3/2', 'F4', 'A4')]
mains = lambda ev: [(e['written'], sorted(p for p, _ in e['notes'])) for e in ev if not e['grace']]


@pytest.mark.parametrize('events', [TWO, CHORD, APART])
@pytest.mark.parametrize('g', [('G4',), ('G5',), ('C4',), ('G5', 'A5')])
def test_every_written_note_stays_with_its_voice(events, g):
    was = build(events)[1]
    for n in range(len(events)):
        now = build(events[:n] + [G(events[n], *g)] + events[n + 1:])[1]; assert {v: mains(ev) for v, ev in now.items()} == {v: mains(ev) for v, ev in was.items()}
        on = F(events[n]['onset']); own = {v for v, ev in was.items() if any(e['written'] == on and p in map(export.midi_pitch, events[n]['pitches']) and e['dur'] == F(events[n]['dur']) for e in ev for p, _ in e['notes'])}
        assert {v for v, ev in now.items() if any(e['grace'] for e in ev)} == own          # and the grace note is sung by who sings that note
        for v in own:
            small = [e for e in now[v] if e['grace']]; main = next(e for e in now[v] if e['written'] == on and not e['grace'] and e['dur'] < F(events[n]['dur']))
            assert [[p for p, _ in e['notes']] for e in small] == [[export.midi_pitch([x[0], 0, int(x[1])])] for x in g] and small[-1]['onset'] + small[-1]['dur'] == main['onset'] and main['onset'] + main['dur'] == on + F(events[n]['dur'])


def test_an_accompaniment_plays_it_too():
    s, v = system(1, [[[G(N(0, 1, 'F4'), 'G4')]]], [[]]); v['staves'][0]['role'] = 'keyboard'
    acc = export.build(dict(systems=[s]), dict(voices=[], systems=[v]), None)[3]['piano'][0]; assert [(str(e['onset']), str(e['dur']), e['notes']) for e in acc] == [('0', '1/8', [(67, False)]), ('1/8', '7/8', [(65, False)])]


def test_a_grace_note_on_a_cross_head_has_no_pitch():
    assert all(e['notes'] == [(export.UNPITCHED, False)] for e in build([G(N(0, 1, 'F4'), 'G4')], voices=['S'], bar=dict(unpitched=True))[1]['S'])


def tied(e): return dict(e, ties=[True] * len(e['pitches']))


def lines(events, **k):
    bar, per = build(events, voices=['S'], **k); return export.flatten([bar], [0], [per['S']], late=False)[0]


@pytest.mark.parametrize('on', [True, False])
def test_a_line_over_a_grace_note_is_no_tie(monkeypatch, on):
    real = rules.on; monkeypatch.setattr(rules, 'on', lambda x: real(x) and (on or x != 'tie-over-grace'))
    ev = [tied(N(0, 1, 'E4')), G(N(1, 1, 'E4'), 'D4'), N(2, 2, 'F4')]; got = [(str(a), str(d), p) for a, d, p in lines(ev)]
    assert (('0', '1', 64) in got) == on and [x for x in got if x[0] != '0'] == [('1', '1/8', 62), ('9/8', '7/8', 64), ('2', '2', 65)]


def test_other_ties_stay():
    assert (F(0), F(2), 64) in lines([tied(N(0, 1, 'E4')), N(1, 1, 'E4'), N(2, 2, 'F4')])
    two = [dict(N(0, 1, 'E4', 'C5'), ties=[True, True]), N(1, 1, 'C5'), G(N(1, 1, 'E4'), 'D4')]; ev = build(two, voices=['S'])[1]['S']; assert dict(ev[0]['notes']) == {72: True, 64: False}


def test_over_the_bar_line_too():
    s, v = system(1, [[[tied(N(0, 4, 'E4'))], [G(N(0, 4, 'E4'), 'D4')], [N(0, 4, 'E4')]]], [['S']]); s['lengths'] = ['4'] * 3; per = export.build(dict(systems=[s]), dict(voices=['S'], systems=[v]), None)[1]
    assert per['S'][0][0]['notes'] == [(64, False)]


def test_only_the_line_that_ends_there_and_on_that_staff():
    ev = build([tied(N(0, 1, 'E4')), N(1, 1, 'E4'), G(N(2, 2, 'E4'), 'D4')], voices=['S'])[1]['S']; assert ev[0]['notes'] == [(64, True)]
    s, v = system(1, [[[tied(N(0, 1, 'E4')), N(1, 3, 'E4')]], [[N(0, 1, 'C4'), G(N(1, 3, 'E4'), 'D4')]]], [['S'], ['S']]); s['lengths'] = ['4']
    per = export.build(dict(systems=[s]), dict(voices=['S'], systems=[v]), None)[1]; assert next(e for e in per['S'][0] if e['staff'] == 0 and e['onset'] == 0)['notes'] == [(64, True)]


def test_a_grace_note_is_named_as_it_is_read_and_is_nobody_s_note_between():
    ev = build([dict(N(0, 4, 'F4', 'A4', 'C5'), grace=[['A', 0, 4], ['B', -1, 4]])])[1]['S']; small = [e for e in ev if e['grace']]
    assert any(e['unsure'] for e in ev if not e['grace']) and [(e['spell'], e['added'], e['unsure']) for e in small] == [({69: ['A', 0, 4]}, set(), set()), ({70: ['B', -1, 4]}, set(), set())]
