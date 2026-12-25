"""What a rule changed in what a staff is taken for is a decision, kept with the fusion it was made for (decisions.json) and, for the last time, in voices.json."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import decisions, fuse, rules, voices as V  # noqa: E402
from test_keyboard_braced import STAVES, SUNG, page  # noqa: E402
import cv2  # noqa: E402

KB = [dict(rule='keyboard-braced', step='voices', field='kind', before='single', after='keyboard', at=dict(page=1, system=0, staff=k), **{'from': ['page-text', 'image:brace']}) for k in (2, 3)]


def job(tmp, monkeypatch):
    os.makedirs(tmp / 'work' / 'pages'); cv2.imwrite(str(tmp / 'work' / 'pages' / 'p-001.png'), page())
    (tmp / 'job.json').write_text(json.dumps(dict(name='x', pdf='x.pdf', pages=[1], work=str(tmp / 'work'), out=str(tmp / 'out'))))
    monkeypatch.setattr(V, 'ocr_words', lambda *a, **k: SUNG); monkeypatch.setattr(V, 'margin_name', lambda *a, **k: ''); return str(tmp / 'job.json')


def system(**kw):
    return dict(page=1, system=0, ncol=1, extents=[[160, 900]], staves=[dict(s, slot=(1, 0, k), clef=[s['clef'], 2, 0], clef_h=None, a_oct=None, bars=[]) for k, s in enumerate(STAVES)], **kw)


def test_the_brace_is_written_with_the_voices(tmp_path, monkeypatch):
    j = job(tmp_path, monkeypatch); (tmp_path / 'work' / 'fused.json').write_text(json.dumps(dict(systems=[system()])))
    out = tmp_path / 'v.json'; monkeypatch.setattr(sys, 'argv', ['voices.py', j, '--fused', str(tmp_path / 'work' / 'fused.json'), '--out', str(out)])
    V.main(); v = json.loads(out.read_text()); assert v['decisions'] == KB and decisions.KEY not in json.dumps(v['systems'])
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'keyboard-braced'}); V.main(); assert 'decisions' not in json.loads(out.read_text())


def test_each_fusion_has_its_own(tmp_path, monkeypatch):
    j = job(tmp_path, monkeypatch); (tmp_path / 'work' / 'staves.json').write_text(json.dumps({'1': [1]})); import lyric_text
    monkeypatch.setattr(fuse, 'fuse_page', lambda *a, **k: [system(lengths=[], repeats=[])]); monkeypatch.setattr(lyric_text, 'read', lambda *a, **k: {}); monkeypatch.setattr(fuse, 'decide', lambda s: None)
    res, _ = fuse.run(j); assert [d for d in decisions.collect(res['systems']) if d['step'] == 'voices'] == KB


def test_only_what_changed_is_a_decision_and_it_is_taken_off_once():
    rows = [[{}, {}]]; V.layout_note(rows[0][0], 'keyboard-braced', 'kind', 'keyboard', 'keyboard'); V.layout_note(rows[0][1], 'keyboard-braced', 'kind', 'single', 'keyboard')
    at = [dict(page=2, system=3, staves=[])]; made = decisions.of_rows(at, rows)
    assert [(d['at'], d['before'], d['after']) for d in made] == [(dict(page=2, system=3, staff=1), 'single', 'keyboard')] and decisions.of_rows(at, rows) == []


def test_what_is_kept_on_a_record_goes_to_its_staff_after_what_the_staff_has():
    st, r = {}, {}; decisions.note(st, 'a', 'x', 0, 1); decisions.note(r, 'b', 'y', 0, 1)
    decisions.handed_on([dict(staves=[st, {}])], [[r, {}]]); assert [d['rule'] for d in st[decisions.KEY]] == ['a', 'b'] and r == {}
