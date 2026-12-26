"""A note alone on a shared staff is not the voice's that rests there (rules: rest-beside)."""
import os, sys
from fractions import Fraction as F
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline')); sys.path.insert(0, os.path.dirname(__file__))
import export
from test_sections import system

NOTE = lambda y=120, on='0', voice='2', n='F': dict(onset=on, dur='1', rest=False, pitches=[[n, 0, 4]], ties=[False], voice=voice, pos=[50, y])
REST = lambda y=100, on='0', dur='1', voice='1', **k: dict(onset=on, dur=dur, rest=True, pitches=[], ties=[], voice=voice, pos=[50, y], **k)


def who(a, h, voices=('S', 'A'), used=None, **staff):
    """the voices that get a note, and what is noted for the report"""
    x = system(1, [[used or [e for e in h if not e['rest']]]], [list(voices)]); x[0]['staves'][0].update(top=100, bottom=140, spacing=10, clef=['G', 2, 0]); x[1]['staves'][0].update(staff)
    x[0]['staves'][0]['bars'][0].update(a=a, h=h)
    bars, per, _, _ = export.build(dict(systems=[x[0]]), dict(voices=list(voices), systems=[x[1]]), None)
    return [v for v in voices if any(per[v][0])], bars[0].get('beside_rest')


def test_the_voice_that_rests_does_not_get_the_note():
    assert who([NOTE(), REST()], [NOTE(120), REST(100)]) == (['A'], [dict(staff=0, voice='S', onset=F(0), name='F4', whole=False)])
    assert who([NOTE(), REST()], [NOTE(100), REST(120)]) == (['S'], [dict(staff=0, voice='A', onset=F(0), name='F4', whole=False)])


def test_a_rest_that_began_before_and_goes_on():
    assert who([NOTE(on='1'), REST(dur='2')], [NOTE(on='1'), REST(dur='2')])[0] == ['A']
    assert who([NOTE(on='1'), REST(dur='1')], [NOTE(on='1'), REST(dur='1')])[0] == ['S', 'A']         # over when the note begins


@pytest.mark.parametrize('a, h', [([NOTE()], [NOTE(), REST()]), ([NOTE(), REST()], [NOTE()]), ([], [NOTE(), REST()]), (None, [NOTE(), REST()]),      # one engine alone
                                  ([NOTE(), REST(voice='2')], [NOTE(), REST(voice='2')]),                                  # of the note's own line
                                  ([NOTE(n='G'), REST()], [NOTE(), REST()]),                                              # another note
                                  ([NOTE(), REST()], [NOTE(), REST(120)]), ([NOTE(), REST()], [dict(NOTE(), pos=None), REST()]), ([NOTE(), REST()], [NOTE(), dict(REST(), pos=None)])])
def test_without_both_engines_or_a_height_all_sing_it(a, h):
    assert who(a, h) == (['S', 'A'], None)


def test_two_notes_at_once_go_as_before():
    two = [NOTE(120), NOTE(100, voice='1', n='A')]
    assert who(two + [REST(80, voice='3')], two + [REST(80, voice='3')]) == (['S', 'A'], None)


def test_of_three_voices_only_the_outermost_rests():
    assert who([NOTE(), REST()], [NOTE(120), REST(100)], voices=('S', 'M', 'A'))[0] == ['M', 'A']
    assert who([NOTE(), REST()], [NOTE(100), REST(120)], voices=('S', 'M', 'A'))[0] == ['S', 'M']


def test_the_parts_of_a_section_rest_with_it_and_it_is_noted_once():
    x = system(1, [[[NOTE()]]], [['S', 'A']]); x[0]['staves'][0].update(top=100, bottom=140, spacing=10, clef=['G', 2, 0]); x[0]['staves'][0]['bars'][0].update(a=[NOTE(), REST()], h=[NOTE(), REST()])
    bars, per, _, _ = export.build(dict(systems=[x[0]]), dict(voices=['S', 'A', 'S1', 'S2'], systems=[x[1]]), None)
    assert [bool(per[v][0]) for v in ('S', 'S1', 'S2', 'A')] == [False, False, False, True] and [y['voice'] for y in bars[0]['beside_rest']] == ['S']


def test_a_section_alone_on_its_staff_keeps_its_note_in_all_its_parts():
    x = system(1, [[[NOTE()]]], [['S']]); x[0]['staves'][0].update(top=100, bottom=140, spacing=10, clef=['G', 2, 0]); x[0]['staves'][0]['bars'][0].update(a=[NOTE(), REST()], h=[NOTE(), REST()])
    bars, per, _, _ = export.build(dict(systems=[x[0]]), dict(voices=['S', 'S1', 'S2'], systems=[x[1]]), None)
    assert all(per[v][0] for v in ('S', 'S1', 'S2')) and 'beside_rest' not in bars[0]


def test_what_the_user_wrote_by_hand_goes_to_all():
    """the note the user put in stands; the readings say nothing about it"""
    assert who([NOTE(), REST()], [NOTE(), REST()], edits=[dict(col=0, op='set', onset='0', pitches=[['F', 0, 4]])]) == (['S', 'A'], None)


def test_a_voice_alone_on_its_staff_keeps_its_note():
    assert who([NOTE(), REST()], [NOTE(), REST()], voices=('S',)) == (['S'], None)


def test_where_the_user_says_the_lines_cross_the_other_one_rests():
    assert who([NOTE(), REST()], [NOTE(120), REST(100)], swaps=[dict(col=0, onset='0', voice='staff:0')])[0] == ['S']


def test_switched_off_all_sing_it(monkeypatch):
    monkeypatch.setattr(export.rules, 'SKIP', {'rest-beside'})
    assert who([NOTE(), REST()], [NOTE(), REST()]) == (['S', 'A'], None)


def test_a_rest_outside_the_five_lines():
    assert who([NOTE(), REST()], [NOTE(105), REST(80)])[0] == ['A']
    assert who([NOTE(), REST()], [NOTE(135), REST(160)])[0] == ['S']


def test_the_voice_numbers_of_the_engines_do_not_say_whose_rest_it_is():
    assert who([NOTE(voice='1'), REST(voice='2')], [NOTE(120), REST(100)])[0] == ['A']


def test_crossed_lines_are_told_by_the_user_only():
    """the note of A stands above the rest of S: the heights give it to S (a known limit); the answer that the lines cross puts it right"""
    a, h = [NOTE(), REST()], [NOTE(100), REST(120)]
    assert who(a, h)[0] == ['S'] and who(a, h, swaps=[dict(col=0, onset='0', voice='staff:0')])[0] == ['A']


def written(root, a, h, monkeypatch):
    """export and the report of a job of one bar -> (export_report.json, report.md)"""
    import json, run
    from test_export_twice import _job
    job = _job(root, 0, (4, 4), 4); f = json.load(open(root / 'work' / 'fused.json')); v = json.load(open(root / 'work' / 'voices.json'))
    f['systems'][0].update(ncol=1, lengths=['4'], repeats=[[0, 0]], metre_a=[[4, 4]], extents=[[0, 100]])
    f['systems'][0]['staves'][0].update(top=100, bottom=140, spacing=10, clef=['G', 2, 0], bars=[dict(events=[e for e in h if not e['rest']], status='agree', L='4', a=a, h=h)])
    v.update(voices=['S', 'A'], flags=[]); v['systems'][0]['staves'][0].update(voices=['S', 'A'], name='S+A')
    json.dump(f, open(root / 'work' / 'fused.json', 'w')); json.dump(v, open(root / 'work' / 'voices.json', 'w'))
    monkeypatch.setattr(sys, 'argv', ['x', job, '--no-audio', '--tempo', '96'])
    try:
        export.main()
    except SystemExit as e:
        assert e.code in (0, 3)
    run.report(str(root))
    return json.load(open(root / 'out' / 'export_report.json')), (root / 'out' / 'report.md').read_text()


def test_every_place_is_in_the_report(tmp_path, monkeypatch):
    exp, md = written(tmp_path / 'a', [NOTE(), REST()], [NOTE(), REST()], monkeypatch)
    x, = exp['notes_beside_a_rest']; assert (x['bar'], x['page'], x['system'], x['staff'], x['voice'], x['onset'], x['note']) == (1, 1, 1, 1, 'S', '0', 'F4')
    y, = exp['notes_beside_a_rest_listed']; assert '## Notes a voice does not sing because it rests' in md and f'- page 1, system 1: {y["why"]}' in md
    assert x['whole'] is False and written(tmp_path / 'c', [NOTE(), WHOLE()], [NOTE(), WHOLE()], monkeypatch)[0]['notes_beside_a_rest'][0]['whole'] is True
    exp, md = written(tmp_path / 'b', [NOTE()], [NOTE(), REST()], monkeypatch)
    assert 'notes_beside_a_rest' not in exp and 'because it rests' not in md


def test_the_report_has_one_line_for_a_voice_on_a_system():
    x = dict(page=1, system=2, staff=1, voice='S', note='F4')
    got = export.beside_listed([dict(x, bar=3, onset='0'), dict(x, bar=3, onset='3/2'), dict(x, bar=4, onset='0'), dict(x, bar=4, onset='0', voice='T', staff=2)])
    assert [(g['bar'], g['voice']) for g in got] == [(3, 'S'), (4, 'T')]
    assert got[0]['why'] == 'staff 1: S does not sing bar 3: beat 1 F4, beat 5/2 F4; bar 4: beat 1 F4: a rest is printed for it there, as both engines read it'


# --- a rest of the whole bar (rules: bar-rest-beside)

WHOLE = lambda y=100, voice='1': REST(y, dur='4', voice=voice, whole_rest=True)
TUNE = lambda y=120: [NOTE(y), NOTE(y + 3, on='1', n='E'), NOTE(y, on='2')]


def test_the_voice_that_rests_the_whole_bar_sings_none_of_it():
    sung, noted = who(TUNE() + [WHOLE()], TUNE() + [WHOLE()])
    assert sung == ['A'] and [(x['voice'], x['onset'], x['name'], x['whole']) for x in noted] == [('S', F(0), 'F4', True), ('S', F(1), 'E4', True), ('S', F(2), 'F4', True)]
    assert who(TUNE(105) + [WHOLE(130)], TUNE(105) + [WHOLE(130)])[0] == ['S']
    assert who([WHOLE()] + TUNE()[::-1], [WHOLE()] + TUNE()[::-1])[0] == ['A']          # in whatever order they are written


TWO = [NOTE(), NOTE(122, n='D')]
HELD = [dict(NOTE(), dur='2'), NOTE(on='1', n='E')]
CHORD = [dict(NOTE(), pitches=[['F', 0, 4], ['D', 0, 4]], ties=[False, False])]


@pytest.mark.parametrize('a, h', [(TUNE() + [WHOLE()], TUNE()), (TUNE(), TUNE() + [WHOLE()]),                       # one engine alone
                                  (TUNE() + [WHOLE()], TUNE() + [REST(dur='3', on='1')]),                         # not the whole bar as one of them reads it
                                  (TUNE() + [WHOLE(voice='2')], TUNE() + [WHOLE(voice='2')]),                     # a rest in the line that has the notes
                                  (TUNE() + [WHOLE()], TUNE(95) + [WHOLE(96)]),                                   # notes on both sides
                                  (TUNE() + [WHOLE()], TUNE() + [dict(WHOLE(), pos=None)]), (TUNE() + [WHOLE()], [dict(n, pos=None) for n in TUNE()] + [WHOLE()]),
                                  ([WHOLE()], [WHOLE()] + TUNE()),
                                  (TUNE() + [WHOLE(), WHOLE(80, voice='3')], TUNE() + [WHOLE(), WHOLE(160, voice='3')])])
def test_else_all_sing_the_bar_as_before(a, h):
    assert who(a, h) == (['S', 'A'], None)


@pytest.mark.parametrize('notes', [TWO, HELD, HELD[::-1], CHORD, CHORD + [NOTE(on='1')]])
def test_two_notes_at_once_leave_the_bar_as_it_was(notes):
    got = who(notes + [WHOLE()], notes + [WHOLE()])
    assert got == (['S', 'A'], None)


def test_a_note_by_hand_in_such_a_bar_goes_to_all():
    a = TUNE() + [WHOLE()]
    assert who(a, a, edits=[dict(col=0, op='set', onset='0', pitches=[['F', 0, 4]])]) == (['S', 'A'], None)


def test_each_of_the_two_rules_is_switched_off_alone(monkeypatch):
    bar, beat = TUNE() + [WHOLE()], [NOTE(), REST()]
    monkeypatch.setattr(export.rules, 'SKIP', {'bar-rest-beside'}); assert who(bar, bar)[0] == ['S', 'A'] and who(beat, beat)[0] == ['A']
    monkeypatch.setattr(export.rules, 'SKIP', {'rest-beside'}); assert who(bar, bar)[0] == ['A'] and who(beat, beat)[0] == ['S', 'A']


TIED = lambda e: dict(e, ties=[True])


def tied(first, second, voices=('S', 'A'), lengths=('4', '4')):
    """two bars as both engines read them -> {voice: what it sings, as played}"""
    s, v = system(1, [[[e for e in b if not e['rest']] for b in (first, second)]], [list(voices)]); s['lengths'] = list(lengths)
    s['staves'][0].update(top=100, bottom=140, spacing=10, clef=['G', 2, 0])
    for b, x in zip(s['staves'][0]['bars'], (first, second)):
        b.update(a=x, h=x)
    bars, per, _, _ = export.build(dict(systems=[s]), dict(voices=list(voices), systems=[v]), None)
    return {n: export.sung(bars, [0, 1], per[n])[0] for n in voices}


def test_a_note_tied_to_one_the_voice_does_not_get_stays_as_long_as_it_is_written():
    got = tied([TIED(NOTE(on='3'))], [NOTE(), REST(100), NOTE(on='2')])
    assert got['A'] == [(3, 2, 65), (6, 1, 65)] and got['S'] == [(3, 1, 65), (6, 1, 65)]
    got = tied([TIED(NOTE(on='1')), NOTE(on='2'), REST(100, on='2')], [NOTE(on='3')])                     # inside a bar
    assert got['A'] == [(1, 2, 65), (7, 1, 65)] and got['S'] == [(1, 1, 65), (7, 1, 65)]


def test_the_pieces_before_it_stay_joined():
    got = tied([TIED(NOTE(on='2')), TIED(NOTE(on='3'))], [NOTE(), REST(100), NOTE(on='2')]); assert got['S'] == [(2, 2, 65), (6, 1, 65)] and got['A'] == [(2, 3, 65), (6, 1, 65)]


def test_before_a_bar_the_voice_rests_through_too():
    whole = dict(REST(100, dur='4'), whole_rest=True); got = tied([TIED(NOTE(on='3'))], [NOTE(), NOTE(on='2'), whole])
    assert got['S'] == [(3, 1, 65)] and got['A'] == [(3, 2, 65), (6, 1, 65)]


def test_only_that_tie_is_ended():
    """another pitch that is held on, and a tie that does not reach the note: as before"""
    bars = [dict(L=F(4))] * 2
    event = lambda on, *ns, dur=1: dict(onset=F(on), dur=F(dur), notes=list(ns))
    per = dict(S=[[event(3, (69, True), (65, True)), event(0, (65, True))], [event(2, (65, True))]]); export.end_ties(bars, per, [('S', 1, F(0), 65)])
    assert per['S'][0][0]['notes'] == [(69, True), (65, False)] and per['S'][0][1]['notes'] == [(65, True)] and per['S'][1][0]['notes'] == [(65, True)]
    last = dict(S=[[], [event(3, (65, True))]]); export.end_ties(bars, last, [('S', 0, F(0), 65)]); assert last['S'][1][0]['notes'] == [(65, True)]          # nothing is before the first bar
