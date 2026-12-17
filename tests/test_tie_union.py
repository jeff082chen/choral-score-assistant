"""tie-union acts on what the engines saw, and only on that: a tie another rule found stays when the rules run again."""
import collections, os, sys
from fractions import Fraction as F
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import corrections, frozen  # noqa: E402


def note(on, tie=False):
    return dict(onset=F(on), dur=F(1), rest=False, pitches=[['C', 0, 4]], ties=[tie], voice=1)


def bar(a_ties, h_ties, ev_ties, unpitched=False):
    b = dict(a=frozen.freeze([note(0, a_ties[0]), note(1, a_ties[1])]), h=frozen.freeze([note(0, h_ties[0]), note(1, h_ties[1])]),
             events=[note(0, ev_ties[0]), note(1, ev_ties[1])], source='audiveris', L=F(2))
    if unpitched:
        b['unpitched'] = True
    return b


def ties(b):
    corrections.tie_union(dict(staves=[dict(bars=[b])]), collections.Counter())
    return [e['ties'][0] for e in b['events']]


def test_a_tie_one_engine_saw_is_added():
    assert ties(bar((False, False), (True, False), (False, False))) == [True, False]


def test_a_tie_neither_engine_saw_but_another_rule_set_stays():
    # the last note tied over the line break by page-tie: neither engine sees it; arbitrate.py runs tidy again
    assert ties(bar((False, False), (False, False), (False, True))) == [False, True]


def test_without_pitch_a_tie_only_one_engine_saw_goes_and_one_both_saw_stays():
    assert ties(bar((True, True), (False, True), (True, True), unpitched=True)) == [False, True]
