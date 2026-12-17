"""dev/snapshot.py lays work/adopted.json (stage 2A, step 3) over the fusion before it compares."""
import hashlib, json, os, sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dev'))
import snapshot  # noqa: E402


def _work(tmp, adopted):
    fused = dict(pages=[1], systems=[dict(page=1, system=0, staves=[dict(bars=[
        dict(a=[1], h=[2], events=[1], status='prior', source='audiveris', uncertain=True),
        dict(a=[3], h=[3], events=[3], status='agree', source='audiveris')])])])
    (tmp / 'fused.json').write_text(json.dumps(fused)); (tmp / 'voices.json').write_text('{"voices": ["S"]}')
    sha = lambda n: hashlib.sha256((tmp / n).read_bytes()).hexdigest()
    (tmp / 'adopted.json').write_text(json.dumps(dict(dict(fused=sha('fused.json'), voices=sha('voices.json')), **adopted)))
    return fused


def test_adopted_fields_are_laid_over_the_bars_and_the_top(tmp_path):
    fused = _work(tmp_path, dict(top=dict(grace_checks=dict(asked=1, seen=0)),
                                 bars={'1.0.0.0': dict(events=[2], status='model', source='homr', decided_from='prior', uncertain=None)}))
    got = snapshot.with_adopted(str(tmp_path), fused)
    b0, b1 = got['systems'][0]['staves'][0]['bars']
    assert b0 == dict(a=[1], h=[2], events=[2], status='model', source='homr', decided_from='prior')
    assert b1 == dict(a=[3], h=[3], events=[3], status='agree', source='audiveris')
    assert got['grace_checks'] == dict(asked=1, seen=0)


def test_nothing_adopted_leaves_the_fusion_as_it_is(tmp_path):
    fused = _work(tmp_path, dict(top={}, bars={}))
    assert snapshot.with_adopted(str(tmp_path), json.loads(json.dumps(fused))) == fused


def test_a_file_made_for_another_fusion_fails(tmp_path):
    fused = _work(tmp_path, dict(top={}, bars={}))
    (tmp_path / 'fused.json').write_text(json.dumps(dict(fused, pages=[2])))
    with pytest.raises(SystemExit):
        snapshot.with_adopted(str(tmp_path), fused)


def test_a_bar_the_fusion_does_not_have_fails(tmp_path):
    fused = _work(tmp_path, dict(top={}, bars={'9.0.0.0': dict(status='model')}))
    with pytest.raises(SystemExit):
        snapshot.with_adopted(str(tmp_path), fused)
