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
