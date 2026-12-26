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
    assert who([NOTE(), REST()], [NOTE(120), REST(100)]) == (['A'], [dict(staff=0, voice='S', onset=F(0), name='F4')])
    assert who([NOTE(), REST()], [NOTE(100), REST(120)]) == (['S'], [dict(staff=0, voice='A', onset=F(0), name='F4')])


def test_a_rest_that_began_before_and_goes_on():
    assert who([NOTE(on='1'), REST(dur='2')], [NOTE(on='1'), REST(dur='2')])[0] == ['A']
    assert who([NOTE(on='1'), REST(dur='1')], [NOTE(on='1'), REST(dur='1')])[0] == ['S', 'A']         # over when the note begins


@pytest.mark.parametrize('a, h', [([NOTE()], [NOTE(), REST()]), ([NOTE(), REST()], [NOTE()]), ([], [NOTE(), REST()]), (None, [NOTE(), REST()]),      # one engine alone
                                  ([NOTE(), REST(whole_rest=True)], [NOTE(), REST(whole_rest=True)]),
                                  ([NOTE(), REST(voice='2')], [NOTE(), REST(voice='2')]),                                  # of the note's own line
                                  ([NOTE(n='G'), REST()], [NOTE(), REST()]),                                              # another note
                                  ([NOTE(), REST()], [NOTE(), REST(120)]), ([NOTE(), REST()], [dict(NOTE(), pos=None), REST()]), ([NOTE(), REST()], [NOTE(), dict(REST(), pos=None)])])
def test_without_both_engines_or_a_height_all_sing_it(a, h):
    assert who(a, h) == (['S', 'A'], None)


def test_two_notes_at_once_go_as_before():
    two = [NOTE(120), NOTE(100, voice='1', n='A')]
    assert who(two + [REST(voice='3')], two + [REST(voice='3')]) == (['S', 'A'], None)


def test_of_three_voices_only_the_outermost_rests():
    assert who([NOTE(), REST()], [NOTE(120), REST(100)], voices=('S', 'M', 'A'))[0] == ['M', 'A']
    assert who([NOTE(), REST()], [NOTE(100), REST(120)], voices=('S', 'M', 'A'))[0] == ['S', 'M']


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


def test_the_report_has_one_line_for_a_voice_on_a_system():
    x = dict(page=1, system=2, staff=1, voice='S', note='F4')
    got = export.beside_listed([dict(x, bar=3, onset='0'), dict(x, bar=3, onset='3/2'), dict(x, bar=4, onset='0'), dict(x, bar=4, onset='0', voice='T', staff=2)])
    assert [(g['bar'], g['voice']) for g in got] == [(3, 'S'), (4, 'T')]
    assert got[0]['why'] == 'staff 1: S does not sing bar 3: beat 1 F4, beat 5/2 F4; bar 4: beat 1 F4: a rest is printed for it there, as both engines read it'
