"""A bar the user says is eight beats long, read as whole notes on every staff: their notes sound eight beats (rules: breve-answered)"""
import os, sys
from fractions import Fraction as F

import cv2, pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import bars, decisions, fuse, rules  # noqa: E402
from test_layout_rules import X0, X1, page, staff  # noqa: E402
from test_set_aside import note  # noqa: E402

LINE = 550
SAID = dict(lengths={'p1.s0.b0': 8})


def fused(tmp_path, monkeypatch, answers, a_note=None, other=4, long=(2,)):
    """a system of three staves of two bars, a whole note read by homr in each; a_note: the staff on which Audiveris reads it too; other: how long the first note of the staves of long is read"""
    sts = [staff(100 + 80 * k) for k in range(3)]; img = page(sts, [LINE, X1 - 1])
    (tmp_path / 'pages').mkdir(exist_ok=True); cv2.imwrite(str(tmp_path / 'pages' / 'p-001.png'), img)
    ev = lambda k, x, b: dict(note(x, (k, b)), onset=F(0), dur=F(other if k in long and b == 0 else 4), clef=None, key=0, time=None, repeat=(0, 0), endings=[], staff=1, mlen=F(4))
    monkeypatch.setattr(fuse, 'read_homr', lambda *a: {k: dict(events=[ev(k, 300, 0), ev(k, 700, 1)], clef=None, kind=None) for k in range(3)})
    monkeypatch.setattr(fuse, 'read_audiveris', lambda *a: {} if a_note is None else {a_note: dict(bars=[[ev(a_note, 300, 0)], []], extents=[(X0, LINE), (LINE, X1)], repeats=[(0, 0, [])] * 2, clef=None, time=[], kind='single', keys=[0, 0], again=[None, None], key=0)})
    monkeypatch.setattr(fuse, 'audiveris_staves', lambda *a: []); monkeypatch.setattr(fuse, 'system_columns', lambda *a: ([(X0, LINE), (LINE, X1)], False, None))
    monkeypatch.setattr(fuse, 'group_systems', lambda img, st: ([list(range(len(st)))], img))
    s, = fuse.fuse_page(str(tmp_path), 1, sts, None, None, answers=answers); return s


held = lambda s, c: [F(bars.reading(st['bars'][c], 'homr')[0]['dur']) for st in s['staves']]


def test_the_whole_notes_of_the_bar_named_become_breves_and_no_others(tmp_path, monkeypatch):
    s = fused(tmp_path, monkeypatch, SAID); assert held(s, 0) == [8, 8, 8] and held(s, 1) == [4, 4, 4] and [F(L) for L in s['lengths']] == [8, 4]


def test_without_the_answer_or_the_rule_they_stay(tmp_path, monkeypatch):
    s = fused(tmp_path, monkeypatch, None); assert held(s, 0) == [4, 4, 4] and [F(L) for L in s['lengths']] == [4, 4]
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'breve-answered'}); s = fused(tmp_path, monkeypatch, SAID); assert held(s, 0) == [4, 4, 4] and F(s['lengths'][0]) == 8


@pytest.mark.parametrize('how, want', [(dict(a_note=1), [8, 4, 8]), (dict(other=2), [8, 8, 2])])
def test_a_staff_where_audiveris_reads_a_note_or_homr_no_whole_note_is_left_alone(tmp_path, monkeypatch, how, want):
    assert held(fused(tmp_path, monkeypatch, SAID, **how), 0) == want


def why(s):
    return [(d['rule'], tuple(d['from'])) for d in decisions.collect([s]) if d['rule'].startswith('breve')]


def test_a_bar_read_as_eight_beats_long_gets_no_breve_without_the_answer(tmp_path, monkeypatch):
    s = fused(tmp_path, monkeypatch, None, other=8, long=(1, 2)); assert F(s['lengths'][0]) == 8 and held(s, 0) == [4, 8, 8] and not why(s)


def test_the_record_names_the_answer_as_the_evidence(tmp_path, monkeypatch):
    assert why(fused(tmp_path, monkeypatch, SAID)) == [('breve-answered', ('homr', 'audiveris', 'answers'))] * 3
