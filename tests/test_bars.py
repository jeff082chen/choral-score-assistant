"""Stage 2A: a bar's readings and adopted events are read through pipeline/bars.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import bars  # noqa: E402


def test_reading_and_adopted_give_what_the_bar_holds():
    ev = [dict(onset='0', dur='1', rest=False, pitches=[['C', 0, 4]])]
    b = dict(a=ev, h=None, events=ev)
    assert bars.reading(b, 'audiveris') is ev and bars.reading(b, 'homr') is None and bars.adopted(b) is ev
    assert bars.adopted({}) is None and bars.reading({}, 'homr') is None


def test_an_unknown_engine_is_an_error():
    import pytest
    with pytest.raises(KeyError):
        bars.reading({}, 'other')


def fusion_of(events, **bar):
    return dict(pages=[1], systems=[dict(page=1, system=0, ncol=1, staves=[dict(bars=[dict(a=events, h=None, events=events,
                                                                                            status='agree', source='audiveris', **bar)])])])


def test_the_record_written_and_read_back_and_merged_gives_what_grace_check_left():
    import copy, json, fuse
    from fractions import Fraction as F
    before = fusion_of([dict(onset='0', dur='1', rest=False, pitches=[['C', 0, 4]])], not_arbitrated='no picture')
    after = copy.deepcopy(before)
    b = after['systems'][0]['staves'][0]['bars'][0]
    b.update(events=[dict(onset=F(0), dur=F(1), rest=False, pitches=[['C', 0, 4]], grace=[['D', 0, 4]], grace_mark='seen')])
    b.pop('not_arbitrated'); after['grace_checks'] = dict(asked=1, seen=0)
    rec = json.loads(json.dumps(bars.record(before, after, fuse.to_json)))
    assert rec['bars']['1.0.0.0']['not_arbitrated'] is None and 'a' not in rec['bars']['1.0.0.0']
    merged = bars.merge(json.loads(json.dumps(before, default=fuse.to_json)), rec)
    assert merged == json.loads(json.dumps(after, default=fuse.to_json))
    assert list(merged['systems'][0]['staves'][0]['bars'][0]) == ['a', 'h', 'events', 'status', 'source']


def test_a_record_of_other_files_is_not_merged(tmp_path, capsys):
    import json
    fused = fusion_of([])
    (tmp_path / 'fused.json').write_text(json.dumps(fused)); (tmp_path / 'voices.json').write_text('{}')
    assert bars.state(str(tmp_path)) == 'none'
    staff = lambda role, name: json.dumps(dict(systems=[dict(staves=[dict(role=role, voices=[name])])]))
    (tmp_path / 'voices.json').write_text(staff('voice', 'S'))
    rec = dict(bars.made_from(str(tmp_path)), top={'grace_checks': {'asked': 0}}, bars={})
    (tmp_path / 'adopted.json').write_text(json.dumps(rec))
    assert bars.state(str(tmp_path)) == 'merged' and bars.fusion(str(tmp_path))['grace_checks'] == {'asked': 0}
    (tmp_path / 'voices.json').write_text(staff('voice', 'A'))         # any change of the file
    assert bars.state(str(tmp_path)) == 'stale' and 'grace_checks' not in bars.fusion(str(tmp_path))
    assert 'not used' in capsys.readouterr().err
    assert bars.rules(str(tmp_path)) == fused


def test_a_key_set_to_none_cannot_be_recorded():
    import copy, pytest, fuse
    before = fusion_of([]); after = copy.deepcopy(before)
    after['systems'][0]['staves'][0]['bars'][0]['source'] = None
    with pytest.raises(ValueError):
        bars.record(before, after, fuse.to_json)
