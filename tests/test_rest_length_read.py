"""A system in which every part rests: its bar is as long as the time signature Audiveris read says, not the one homr works out from its own bars (rules: rest-length)"""
import os, sys
from fractions import Fraction as F

import cv2, pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import fuse  # noqa: E402
from test_layout_rules import X0, X1, page, staff  # noqa: E402
from test_set_aside import note  # noqa: E402


@pytest.mark.parametrize('read, works_out, long', [((4, 4), (3, 4), 4), ((3, 4), (4, 4), 3), ((6, 8), (4, 4), 3), (None, (3, 4), 3), ((4, 4), None, 4)])
def test_the_signature_read_comes_first(tmp_path, monkeypatch, read, works_out, long):
    sts = [staff(100 + 80 * k) for k in range(2)]; (tmp_path / 'pages').mkdir(); cv2.imwrite(str(tmp_path / 'pages' / 'p-001.png'), page(sts, [X1 - 1]))
    rest = lambda k: dict(note(500, (k, 0)), onset=F(0), dur=F(3), rest=True, pitches=[], ties=[], whole_rest=True, clef=None, key=0, time=works_out, repeat=(0, 0), endings=[], staff=1, mlen=F(3))
    monkeypatch.setattr(fuse, 'read_homr', lambda *a: {k: dict(events=[rest(k)], clef=None, kind=None) for k in (0, 1)})
    monkeypatch.setattr(fuse, 'read_audiveris', lambda *a: {k: dict(bars=[[]], extents=[(X0, X1)], repeats=[(0, 0, [])], clef=None, time=[read], kind='single', keys=[0], again=[None], key=0) for k in (0, 1)})
    monkeypatch.setattr(fuse, 'audiveris_staves', lambda *a: []); monkeypatch.setattr(fuse, 'system_columns', lambda *a: ([(X0, X1)], False, None))
    monkeypatch.setattr(fuse, 'group_systems', lambda img, st: ([list(range(len(st)))], img))
    s, = fuse.fuse_page(str(tmp_path), 1, sts, None, None); assert F(s['lengths'][0]) == long and s['length_by'] == ['rest-length']
