"""The end of a repeat that one engine alone reads and the image shows no dots of (rules: repeat-end-unseen) is not used and is asked about"""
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


@pytest.mark.parametrize('read, kept', [
    (dict(), False), (dict(homr=(0, 0, 0), aud=(1, 1, 1)), False),                    # one engine, no dots
    (dict(dots=(1,)), True), (dict(aud=(1, 0, 0)), True)])                            # dots in one staff; both engines
def test_an_end_read_by_one_engine_needs_the_dots_of_one_staff(tmp_path, monkeypatch, read, kept):
    s = fused(tmp_path, monkeypatch, **read); made = [d for d in decisions.collect([s]) if d['rule'] == 'repeat-end-unseen']
    assert questions.repeat_votes(s, 0)[1] == kept and s.get('ends_unseen') == (None if kept else [0]) and len(made) == (not kept)
    if made:
        assert (made[0]['before'], made[0]['after'], made[0]['at']) == ([0, 3], [0, 0], dict(page=1, system=0, col=0))


def test_an_end_with_too_few_votes_is_left_as_it_was_and_so_is_every_end_without_the_rule(tmp_path, monkeypatch):
    s = fused(tmp_path, monkeypatch, homr=(1, 0, 0)); assert s['repeats'][0] == (0, 1) and 'ends_unseen' not in s
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'repeat-end-unseen'}); s = fused(tmp_path, monkeypatch); assert s['repeats'][0] == (0, 3) and 'ends_unseen' not in s


def test_the_votes_needed():
    assert [bars.repeat_needed(n) for n in (1, 2, 4, 5, 6)] == [2, 2, 2, 2.5, 3]


def piece(starts=(), ends=(), unseen=()):
    out = []
    for i in range(2):
        out.append(dict(page=1, system=i, ncol=4, lengths=['4'] * 4, staves=[dict(bars=[])] * 2, conflicts=[], repeats=[(4 * (4 * i + c + 1 in starts), 4 * (4 * i + c + 1 in ends)) for c in range(4)]))
        at = [c for c in range(4) if 4 * i + c + 1 in unseen]; out[-1].update(dict(ends_unseen=at) if at else {})
    return out


def test_it_is_asked_about_with_the_repeat_it_would_make_until_it_is_answered():
    s = piece(starts=[3], unseen=[6]); q, = questions.ends_asked(s, None)
    assert (q['kind'], q['system'], q['page']) == ('playing order', 1, 1) and 'behind bar 6 (page 1 system 2 bar 2)' in q['note'] and '"repeat A-6 x2", with A the first bar that is played again' in q['note'] and 'that would be bar 3, which is wrong where one was missed' in q['note'] and 'It is not used' in q['note']
    assert not playing_order.take('repeat A-6 x2', s, {})[0]                                    # copied as it stands it changes nothing
    out = {}; told, bad, _ = playing_order.take('repeat 3-6 x2', s, out); assert told and not bad and questions.ends_asked(s, out['order']) == []
    assert questions.repeats_read(s) == [] and questions.ends_asked(piece(starts=[3], ends=[6]), None) == []
    q, = questions.ends_asked(piece(ends=[2], unseen=[6]), None); assert 'that would be bar 3,' in q['note']          # from behind the end before it
    assert [x for x in questions.find(dict(systems=s), dict(systems=[dict(page=1, system=k, staves=[dict(role='voice', voices=[v]) for v in 'SA']) for k in range(2)], voices=['S', 'A'], tempos=[[1, 0, 0, 60]]), {}) if 'end of a repeat' in x['note']]
