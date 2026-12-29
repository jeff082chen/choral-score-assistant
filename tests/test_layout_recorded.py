"""What a rule changed in what a staff is taken for is a decision, kept with the fusion it was made for (decisions.json) and, for the last time, in voices.json."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import decisions, fuse, rules, voices as V  # noqa: E402
from test_keyboard_braced import STAVES, SUNG, page  # noqa: E402
import cv2, pytest  # noqa: E402

KB = [dict(rule='keyboard-braced', step='voices', field='kind', before='single', after='keyboard', at=dict(page=1, system=0, staff=k), **{'from': ['page-text', 'image:brace']}) for k in (2, 3)]

braced = lambda made: [d for d in made if d['rule'] == 'keyboard-braced']


def job(tmp, monkeypatch):
    os.makedirs(tmp / 'work' / 'pages'); cv2.imwrite(str(tmp / 'work' / 'pages' / 'p-001.png'), page())
    (tmp / 'job.json').write_text(json.dumps(dict(name='x', pdf='x.pdf', pages=[1], work=str(tmp / 'work'), out=str(tmp / 'out'))))
    monkeypatch.setattr(V, 'ocr_words', lambda *a, **k: SUNG); monkeypatch.setattr(V, 'margin_name', lambda *a, **k: ''); return str(tmp / 'job.json')


def system(**kw):
    return dict(page=1, system=0, ncol=1, extents=[[160, 900]], staves=[dict(s, slot=(1, 0, k), clef=[s['clef'], 2, 0], clef_h=None, a_oct=None, bars=[]) for k, s in enumerate(STAVES)], **kw)


def test_the_brace_is_written_with_the_voices(tmp_path, monkeypatch):
    j = job(tmp_path, monkeypatch); (tmp_path / 'work' / 'fused.json').write_text(json.dumps(dict(systems=[system()])))
    out = tmp_path / 'v.json'; monkeypatch.setattr(sys, 'argv', ['voices.py', j, '--fused', str(tmp_path / 'work' / 'fused.json'), '--out', str(out)])
    V.main(); v = json.loads(out.read_text()); assert braced(v['decisions']) == KB and decisions.KEY not in json.dumps(v['systems'])
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'keyboard-braced'}); V.main(); assert braced(json.loads(out.read_text())['decisions']) == []


def test_each_fusion_has_its_own(tmp_path, monkeypatch):
    j = job(tmp_path, monkeypatch); (tmp_path / 'work' / 'staves.json').write_text(json.dumps({'1': [1]})); import lyric_text
    monkeypatch.setattr(fuse, 'fuse_page', lambda *a, **k: [system(lengths=[], repeats=[])]); monkeypatch.setattr(lyric_text, 'read', lambda *a, **k: {}); monkeypatch.setattr(fuse, 'decide', lambda s: None)
    res, _ = fuse.run(j); assert braced(d for d in decisions.collect(res['systems']) if d['step'] == 'voices') == KB


def test_a_page_is_made_with_the_answers_in_force_only(tmp_path, monkeypatch):
    import lyric_text
    j = job(tmp_path, monkeypatch); (tmp_path / 'work' / 'staves.json').write_text(json.dumps({'1': [1]})); got = []; kept = dict(lengths={'p1.s0.b0': 8})
    monkeypatch.setattr(fuse, 'fuse_page', lambda *a, **k: got.append(a[-1]) or [system(lengths=[], repeats=[])]); monkeypatch.setattr(lyric_text, 'read', lambda *a, **k: {}); monkeypatch.setattr(fuse, 'decide', lambda s: None)
    monkeypatch.setattr(fuse.places, 'in_force', lambda *a, **k: (kept, {})); fuse.run(j); assert got[-1] is kept


def test_a_system_left_out_of_the_piece_is_among_the_decisions_with_its_rule(tmp_path, monkeypatch):
    """in every fusion: no staff of fused.json is there to keep the record"""
    import lyric_text
    j = job(tmp_path, monkeypatch); (tmp_path / 'work' / 'staves.json').write_text(json.dumps({'1': [1]})); short = lambda: dict(page=1, system=1, ncol=1, extents=[[160, 400]], lengths=['4'], repeats=[None], endings=[None], conflicts=[], staves=[dict(STAVES[0], slot=(1, 1, 0), clef=['G', 2, 0], clef_h=None, a_oct=None, bars=[])])
    for v in ('-rect', ''):
        os.makedirs(tmp_path / 'work' / 'omr' / ('audiveris' + v) / 'p-001'); (tmp_path / 'work' / 'omr' / ('audiveris' + v) / 'p-001' / 'x.mxl').write_text('')
    monkeypatch.setattr(fuse, 'fuse_page', lambda *a, **k: [system(lengths=['4'], repeats=[None], endings=[None], conflicts=[]), short()]); monkeypatch.setattr(lyric_text, 'read', lambda *a, **k: {}); monkeypatch.setattr(fuse, 'decide', lambda s: None)
    for name in ('fermatas', 'tidy', 'other_side', 'page_ties', 'ottavas', 'settle', 'crowded', 'tied_without_a_curve'):
        monkeypatch.setattr(fuse, name, (lambda *a, **k: __import__('collections').Counter()) if name in ('tidy', 'settle') else lambda *a, **k: 0)
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'read-again', 'system-key', 'repeat-sign'}); monkeypatch.setattr(sys, 'argv', ['fuse.py', j]); fuse.main()
    f, d = (json.load(open(tmp_path / 'work' / n)) for n in ('fused.json', 'decisions.json')); assert [s['system'] for s in f['systems']] == [0] and [x['system'] for x in f['set_aside']] == [1] and 'left_out' not in f
    assert len(d['fusions']) == 2 and all([(x['rule'], x['before'], x['after']) for x in p['decisions'] if x['at'] == dict(page=1, system=1, staff=0)] == [('one-staff-aside', 'single', 'skip')] for p in d['fusions'])


def test_only_what_changed_is_a_decision_and_it_is_taken_off_once():
    rows = [[{}, {}]]; V.layout_note(rows[0][0], 'keyboard-braced', 'kind', 'keyboard', 'keyboard'); V.layout_note(rows[0][1], 'keyboard-braced', 'kind', 'single', 'keyboard')
    at = [dict(page=2, system=3, staves=[])]; made = decisions.of_rows(at, rows)
    assert [(d['at'], d['before'], d['after']) for d in made] == [(dict(page=2, system=3, staff=1), 'single', 'keyboard')] and decisions.of_rows(at, rows) == []


def test_what_is_kept_on_a_record_goes_to_its_staff_after_what_the_staff_has():
    st, r = {}, {}; decisions.note(st, 'a', 'x', 0, 1); decisions.note(r, 'b', 'y', 0, 1)
    decisions.handed_on([dict(staves=[st, {}])], [[r, {}]]); assert [d['rule'] for d in st[decisions.KEY]] == ['a', 'b'] and r == {}


def told(systems, info):
    """assign's result, and what the records alone say each staff was taken for in the end; each record has to start where the one before it left the staff"""
    info = json.loads(json.dumps(info)); kinds = [[r['kind'] for r in i['staves']] for i in info]; rows, _, _ = V.assign(dict(systems=systems), info); rules_seen = set(); end = []
    for i, ks in zip(info, kinds):
        end.append([])
        for r, kind in zip(i['staves'], ks):
            label = r.get('label_before', r['label']); now = dict(kind=kind, role=None, voices=None if V.voice_beside(label) else [V.solo_name(label)] if V.solo_name(label) else V.label_voices(label) or None)
            for d in r.get(decisions.KEY, []):
                rules_seen.add(d['rule']); f = d['field']
                if f == 'piece_voices':
                    continue
                if d['rule'] == 'name-printed':          # the name as it was read, no change
                    assert d['before'] is None and d['after'] == now['voices'] and d['read'] == r['label'] and sum(x['field'] == 'voices' for x in r[decisions.KEY]) == 1; continue
                was = now[f] if f != 'role' or now[f] else d['before'] if d['before'] in (None, now['kind']) else 'other'
                assert d['before'] == was, (d, now); now[f] = d['after']
            end[-1].append((now['role'] or now['kind'], now['voices'] if now['role'] == 'voice' else None))
    return rows, end, rules_seen


def test_the_records_alone_tell_what_every_staff_was_taken_for():
    from test_assign_cases import CASES
    seen = set()
    for case in CASES:
        systems = [dict(s, staves=[dict(st, bars=[dict(events=[dict(onset=on, pitches=[0] * n) for on, n in b]) for b in st['bars']]) for st in s['staves']]) for s in case['systems']]
        rows, end, by = told(systems, case['info']); seen |= by
        assert end == [[(x['role'], x['voices'] or None) for x in r] for r in rows]
    assert seen >= {'name-by-layout', 'names-by-clef', 'names-of-the-piece', 'number-alone', 'role-by-place'}


def st(clef='G', label='', words=9, kind='single', spacing=20):
    return dict(clef=[clef, 2, 0], label=label, lyrics=words, kind=kind, spacing=spacing)


G, F, KG, KF = st(), st('F'), st(words=0, kind='keyboard'), st('F', words=0, kind='keyboard'); g, f = st(words=0), st('F', words=0)
PIECES = {     # rule: (the staves of every system, and the width of a system where it is not the usual one; system, staff, field, before, after)
    'keyboard-same-clefs': ([[G, F, KG, KF]] * 2 + [[G, F, g, f]], (2, 2, 'kind', 'single', 'keyboard')),
    'keyboard-same-count': ([[G, F, KG, KF]] * 5 + [[st(words=2), st('G', words=0), g, f]], (5, 3, 'kind', 'single', 'keyboard')),
    'keyboard-wordless': ([[G, F, g, f]] * 5 + [[KG, KF]], (4, 2, 'kind', 'single', 'keyboard')),
    'illustration-aside': ([[G, F]] * 3 + [([st(words=0, spacing=10), st(words=0, spacing=10)], 300)], (3, 1, 'role', 'single', 'skip')),
    'one-staff-aside': ([[G, F]] * 3 + [([G], 300)], (3, 0, 'role', 'single', 'skip')),
    'roles-carried': ([[G, KG, KF], [G, G, F]], (1, 2, 'role', None, 'keyboard')),
    'percussion-clef': ([[G, st('percussion', words=0)]], (0, 1, 'role', 'single', 'instrument')),
    'role-by-place': ([[G, KG, KF, st('F', words=0)]], (0, 3, 'role', None, 'instrument')),
    'instrument-named': ([[st(label='S'), st('F', 'B'), st(label='Flute')]], (0, 2, 'role', 'voice', 'instrument')),
    'voice-or-instrument': ([[st(label='S'), st('F', 'B'), st(label='A or Flute')]], (0, 2, 'voices', None, ['A'])),
    'solo-told-apart': ([[st(label='Solo'), st(label='S'), st(label='Solo'), st(label='A')]], (0, 0, 'voices', ['Solo'], ['S Solo'])),
    'solo-numbered': ([[st(label='Solo'), st(label='Solo'), st('F', 'B')]], (0, 1, 'voices', ['Solo'], ['Solo2'])),
    'number-alone': ([[st(label='S'), st('F', 'B1')]], (0, 1, 'voices', ['B1'], ['B'])),
    'name-by-layout': ([[st(label='S'), st('F', 'B')]] * 2 + [[st(label='S'), F]], (2, 1, 'voices', None, ['B'])),
    'name-not-credible': ([[st(label='S'), st(label='S'), st('F', 'B')]], (0, 1, 'voices', ['S'], None)),
    'names-completed': ([[st(label='S1'), G, st('F', 'B')], [st(label='S2'), st('F', 'B')]], (0, 1, 'piece_voices', None, ['S2'])),
    'names-by-clef': ([[G, F, F]], (0, 1, 'piece_voices', None, ['Bar'])),
    'name-without-number': ([[st(label='S1'), st(label='S2'), st('F', 'B')], [st(label='S'), st('F', 'B')]], (1, 0, 'voices', ['S'], None)),
    'name-printed': ([[st(label='S.'), st('F', 'B')]], (0, 0, 'voices', None, ['S'])),
    'names-of-the-piece': ([[G, F, F]], (0, 2, 'voices', None, ['B'])),
    'names-in-order': ([[st(label='S'), st(label='A'), st('F', 'B')], [st(label='S'), F]], (1, 1, 'voices', None, ['B'])),
    'names-spread': ([[G, G, F], [G, F]], (1, 0, 'voices', None, ['S', 'A'])),
}


SHARED = {'keyboard-same-clefs', 'keyboard-same-count', 'name-by-layout'}       # in these cases a later rule finds the same without it


def of_piece(rows):
    rows = [r if isinstance(r, tuple) else (r, 1000) for r in rows]
    return [dict(page=1, system=i, extents=[[0, w]], staves=[dict(bars=[], spacing=x['spacing']) for x in r]) for i, (r, w) in enumerate(rows)], [dict(staves=[dict(x) for x in r]) for r, _ in rows]


@pytest.mark.parametrize('rule', PIECES)
def test_each_rule_is_recorded_where_it_changed_a_staff(rule, monkeypatch):
    rows, (si, k, field, before, after) = PIECES[rule]; systems, info = of_piece(rows); got, end, _ = told(systems, info); V.assign(dict(systems=systems), info)
    assert end == [[(x['role'], x['voices'] or None) for x in r] for r in got]
    assert [(d['field'], d['before'], d['after']) for d in info[si]['staves'][k].get(decisions.KEY, []) if d['rule'] == rule] == [(field, before, after)]
    assert all(d['before'] != d['after'] for i in info for r in i['staves'] for d in r.get(decisions.KEY, []))
    if 'cannot be left out' not in (rules.REGISTRY[rule].departs or ''):
        monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {rule}); info = of_piece(rows)[1]; again = V.assign(dict(systems=systems), info)[0]
        assert (again != got or rule in SHARED) and all(d['rule'] != rule for i in info for r in i['staves'] for d in r.get(decisions.KEY, []))


@pytest.mark.parametrize('rule', PIECES)
def test_every_sung_staff_has_a_record_of_where_its_name_is_from(rule):
    systems, info = of_piece(PIECES[rule][0]); rows = V.assign(dict(systems=systems), info)[0]
    for i, r in zip(info, rows):
        for x, y in zip(i['staves'], r):
            last = [d for d in x.get(decisions.KEY, []) if d['field'] == 'voices'][-1:]
            assert y['role'] != 'voice' or (last and last[0]['after'] == y['voices'])


def test_a_sung_staff_no_voice_is_found_for_leaves_the_records_of_other_rules_as_they_were():
    systems, info = of_piece([[st(label='S'), st(label='A')], [G, G, F]]); row = info[1]['staves'][2]          # a bass staff in a piece of S and A
    rows = V.assign(dict(systems=systems), info)[0]
    assert rows[1][2] == dict(role='voice', voices=[]) and [(d['rule'], 'read' in d) for d in row[decisions.KEY]] == [('role-by-place', False)]
    assert [d['read'] for d in info[0]['staves'][0][decisions.KEY] if d['rule'] == 'name-printed'] == ['S']


def test_every_rule_of_the_layout_has_a_case():
    assert {n for n, r in rules.REGISTRY.items() if r.makes == 'layout' and n in open(V.__file__, encoding='utf-8').read()} == set(PIECES) | {'keyboard-braced', 'stacked-names'}        # these two are of analyse
