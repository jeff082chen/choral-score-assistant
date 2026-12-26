"""The end of a repeat that one engine alone reads and the image shows no dots of (rules: repeat-end-unseen) is played as read and is asked about"""
import os, sys
from fractions import Fraction as F

import cv2, pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import bars, decisions, fuse, playing_order, questions, rules  # noqa: E402
from test_layout_rules import SP, X0, X1, page, staff  # noqa: E402
from test_set_aside import note  # noqa: E402

LINE = 550


def fused(tmp_path, monkeypatch, homr=(1, 1, 1), aud=(0, 0, 0), dots=()):
    """a system of a staff for each, of two bars; homr, aud: the staves in which the engine reads the end of a repeat at the first line, dots: those that show its dots"""
    sts = [staff(100 + 80 * k) for k in range(len(homr))]; img = page(sts, [LINE, X1 - 1])
    for k in dots:
        for y in (1.5, 2.5):
            cv2.circle(img, (LINE - SP, int(sts[k]['lines'][0] + y * SP)), 2, 0, -1)
    (tmp_path / 'pages').mkdir(exist_ok=True); cv2.imwrite(str(tmp_path / 'pages' / 'p-001.png'), img)
    ev = lambda k, end: [dict(note(x, (k, b)), clef=None, key=0, time=None, repeat=(0, end and not b), endings=[], staff=1, mlen=F(4)) for x, b in ((300, 0), (700, 1))]
    monkeypatch.setattr(fuse, 'read_homr', lambda *a: {k: dict(events=ev(k, e), clef=None, kind=None) for k, e in enumerate(homr)})
    monkeypatch.setattr(fuse, 'read_audiveris', lambda *a: {k: dict(bars=[[], []], extents=[(X0, LINE), (LINE, X1)], repeats=[(0, e, []), (0, 0, [])], clef=None, time=[], kind='single', keys=[0, 0], again=[None, None], key=0)
                                                            for k, e in enumerate(aud)} if any(aud) else {})
    monkeypatch.setattr(fuse, 'audiveris_staves', lambda *a: []); monkeypatch.setattr(fuse, 'system_columns', lambda *a: ([(X0, LINE), (LINE, X1)], False, None))
    monkeypatch.setattr(fuse, 'group_systems', lambda img, st: ([list(range(len(st)))], img))
    s, = fuse.fuse_page(str(tmp_path), 1, sts, None, None); return s


@pytest.mark.parametrize('read, seen', [
    (dict(), False), (dict(homr=(0, 0, 0), aud=(1, 1, 1)), False),                    # one engine, no dots
    (dict(dots=(1,)), True), (dict(aud=(1, 0, 0)), True)])                            # dots in one staff; both engines
def test_an_end_read_by_one_engine_is_played_and_asked_about_where_no_staff_shows_the_dots(tmp_path, monkeypatch, read, seen):
    s = fused(tmp_path, monkeypatch, **read)
    assert questions.repeat_votes(s, 0)[1] and s.get('ends_unseen') == (None if seen else [0])
    assert not [d for d in decisions.collect([s]) if d['field'] == 'repeats']          # it decides nothing


def test_an_end_with_too_few_votes_is_left_as_it_was_and_so_is_every_end_without_the_rule(tmp_path, monkeypatch):
    s = fused(tmp_path, monkeypatch, homr=(1, 0, 0)); assert s['repeats'][0] == (0, 1) and 'ends_unseen' not in s
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'repeat-end-unseen'}); s = fused(tmp_path, monkeypatch); assert s['repeats'][0] == (0, 3) and 'ends_unseen' not in s


def test_the_votes_needed():
    assert [bars.repeat_needed(n) for n in (1, 2, 4, 5, 6)] == [2, 2, 2, 2.5, 3]


def piece(starts=(), ends=(), unseen=()):
    """two systems of four bars; unseen: ends read by one engine without dots"""
    out = []
    for i in range(2):
        out.append(dict(page=1, system=i, ncol=4, lengths=['4'] * 4, staves=[dict(bars=[])] * 2, conflicts=[], repeats=[(4 * (4 * i + c + 1 in starts), 4 * (4 * i + c + 1 in {*ends, *unseen})) for c in range(4)]))
        at = [c for c in range(4) if 4 * i + c + 1 in unseen]; out[-1].update(dict(ends_unseen=at) if at else {})
    return out


def test_the_question_says_what_is_played_and_how_to_leave_it_out():
    s = piece(starts=[3], unseen=[6]); q, = questions.ends_asked(s, None); note = q['note']
    assert (q['kind'], q['system'], q['page']) == ('playing order', 1, 1) and 'behind bar 6 (page 1 system 2 bar 2)' in note
    assert 'did not find them, which does not mean that there are none' in note and 'Without an answer the repeat is played as it was read: from bar 6 back to bar 3.' in note and '"repeat 3-6 x1"' in note
    assert questions.ends_asked(piece(starts=[3], ends=[6]), None) == []
    assert [x for x in questions.find(dict(systems=s), dict(systems=[dict(page=1, system=k, staves=[dict(role='voice', voices=[v]) for v in 'SA']) for k in range(2)], voices=['S', 'A'], tempos=[[1, 0, 0, 60]]), {}) if 'end of a repeat' in x['note']]


@pytest.mark.parametrize('starts, ends', [([3], []), ([], []), ([], [2]), ([2], [3])])          # a sign before it; none; an end before it, from which no repeat begins; both
def test_the_bar_named_is_the_one_the_files_go_back_to_and_the_answer_copied_leaves_the_repeat_out(starts, ends):
    s = piece(starts, ends, [6]); q, = questions.ends_asked(s, None); a = q['note'].split('"')[1]
    bars = [dict(L=F(4), repeat_start=k + 1 in starts, repeat_end=k + 1 in {*ends, 6}, ending=None) for k in range(8)]
    assert a == f'repeat {playing_order.goes_back_to(bars, 5) + 1}-6 x1'
    out = {}; told, bad, _ = playing_order.take(a, s, out); assert told and not bad and questions.ends_asked(s, out['order']) == []
    playing_order.repeats_set(bars, dict(times=[(playing_order.slots(s).index(x['from']), playing_order.slots(s).index(x['to']), x['times']) for x in out['order']['times']]))
    assert not bars[5]['repeat_end'] and [b['repeat_end'] for b in bars[:5]] == [k + 1 in ends for k in range(5)]


def test_a_start_the_user_named_is_where_it_goes_back_to():
    s = piece(ends=[4], unseen=[6]); out = {}; assert playing_order.take('repeat 2-4 x2', s, out)[0]
    q, = questions.ends_asked(s, out['order']); assert 'back to bar 2.' in q['note']
    out = {}; assert playing_order.take('repeat 2-4 x1', s, out)[0]; q, = questions.ends_asked(s, out['order']); assert 'back to bar 1.' in q['note']
