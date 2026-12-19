"""arbitrate.rerun_corrections: only the bars the model moved to another engine take the second run of the corrections."""
import os, sys
from fractions import Fraction as F
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import arbitrate, decisions, frozen  # noqa: E402


def note(on, tie=False, step='C'):
    return dict(onset=F(on), dur=F(1), rest=False, pitches=[[step, 0, 4]], ties=[tie], voice=1)


def bar(a, h, events, source):
    return dict(a=frozen.freeze(a), h=frozen.freeze(h), events=events, source=source, status='agree', L=F(2),
                heads=(0, 0), again=False, sign=None)


def system():
    # bar 0: not moved; its last note tied over the line break by page-tie (neither engine saw that tie)
    # bar 1: moved by the model to homr, whose reading has a tie Audiveris missed: tie-union adds it on the rerun
    b0 = bar([note(0), note(1)], [note(0), note(1)], [note(0), note(1, tie=True)], 'audiveris')
    b1 = bar([note(0), note(1)], [note(0, tie=True), note(1)], [note(0), note(1)], 'homr')
    return dict(page=1, system=0, ncol=2, staves=[dict(bars=[b0, b1], kind='single', lyric_x=[], spacing=10)])


def test_an_unmoved_bar_keeps_what_another_rule_set_and_a_moved_bar_takes_the_rerun():
    s = system()
    arbitrate.rerun_corrections([s], moved={(1, 0, 0, 1)})
    b0, b1 = s['staves'][0]['bars']
    assert [e['ties'] for e in b0['events']] == [[False], [True]]
    assert [e['ties'] for e in b1['events']] == [[True], [False]]


def test_the_rerun_leaves_no_decision_on_an_unmoved_bar():
    s = system()
    b0 = s['staves'][0]['bars'][0]
    b0['events'][0] = note(0)          # a tie Audiveris saw would be added there on a rerun...
    s['staves'][0]['bars'][0]['a'] = frozen.freeze([note(0, tie=True), note(1)])
    arbitrate.rerun_corrections([s], moved={(1, 0, 0, 1)})
    made = decisions.collect([s])
    assert [e['ties'] for e in b0['events']] == [[False], [True]]     # ...but the bar was not moved
    assert {(r['at']['col'], r['rule']) for r in made} == {(1, 'tie-union')}


def test_a_tie_the_rerun_adds_carries_its_accidental_on():
    # 072 p1 with the model: Audiveris read B flat tied, homr B; the next bar was read B by the key alone. The tie
    # tie-union adds on the rerun takes the flat over the bar line (tied-pitch, run again by corrections.settle)
    def b(acc, tie=False, on=0):
        return dict(onset=F(on), dur=F(2), rest=False, pitches=[['B', acc, 3]], ties=[tie], voice=1)
    b1 = bar([b(-1, tie=True)], [b(0)], [b(-1)], 'audiveris')
    b2 = bar([b(0)], [b(0)], [b(0)], 'homr')
    s = dict(page=1, system=0, ncol=2, conflicts=[], staves=[dict(bars=[b1, b2], kind='single', lyric_x=[], spacing=10)])
    arbitrate.rerun_corrections([s], moved={(1, 0, 0, 0), (1, 0, 0, 1)})
    assert b1['events'][0]['ties'] == [True]
    assert [tuple(p) for p in b2['events'][0]['pitches']] == [('B', -1, 3)]
    assert {r['rule'] for r in decisions.collect([s])} == {'tie-union', 'tied-pitch'}


def test_a_tie_the_rerun_adds_carries_its_accidental_into_a_bar_the_model_left():
    # the same, with the next bar not moved: it is put back as it was, and then takes the flat over the bar line
    def b(acc, tie=False):
        return dict(onset=F(0), dur=F(2), rest=False, pitches=[['B', acc, 3]], ties=[tie], voice=1)
    b1 = bar([b(-1, tie=True)], [b(0)], [b(-1)], 'audiveris')
    b2 = bar([b(0)], [b(0)], [b(0)], 'homr')
    s = dict(page=1, system=0, ncol=2, conflicts=[], staves=[dict(bars=[b1, b2], kind='single', lyric_x=[], spacing=10)])
    arbitrate.rerun_corrections([s], moved={(1, 0, 0, 0)})
    assert b1['events'][0]['ties'] == [True]
    assert [tuple(p) for p in b2['events'][0]['pitches']] == [('B', -1, 3)]
    assert {(r['at']['col'], r['rule']) for r in decisions.collect([s])} == {(0, 'tie-union'), (1, 'tied-pitch')}


def test_an_accidental_carried_on_in_the_rerun_makes_the_chords_the_same_and_the_chord_is_tied_whole():
    # 032 p9 with the model: the chord D#3 A3 C#4 is tied on A3 and C#4, the next bar read C4 by the key. tied-pitch
    # makes it C#4 and only then is it the same chord: chord-tie must run again after it (corrections.settle)
    def ch(ps, ties):
        return dict(onset=F(0), dur=F(2), rest=False, pitches=[list(p) for p in ps], ties=list(ties), voice=1)
    tied, read = [('D', 1, 3), ('A', 0, 3), ('C', 1, 4)], [('D', 1, 3), ('A', 0, 3), ('C', 0, 4)]
    b1 = bar([ch(tied, [False, True, True])], [ch(tied, [False, True, True])], [ch(tied, [False, True, True])], 'homr')
    b2 = bar([ch(read, [False] * 3)], [ch(read, [False] * 3)], [ch(read, [False] * 3)], 'homr')
    s = dict(page=1, system=0, ncol=2, conflicts=[], staves=[dict(bars=[b1, b2], kind='single', lyric_x=[], spacing=10)])
    arbitrate.rerun_corrections([s], moved={(1, 0, 0, 0), (1, 0, 0, 1)})
    assert [tuple(p) for p in b2['events'][0]['pitches']] == tied
    assert b1['events'][0]['ties'] == [True, True, True]
