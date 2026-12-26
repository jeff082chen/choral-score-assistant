"""Two names printed under each other beside one staff (S / A), read row by row (voices.stacked_names). Made-up margins."""
import json, os, sys
import cv2, numpy as np, pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import decisions, rules, voices as V  # noqa: E402
STAFF = dict(x0=300, x1=900, top=200, bottom=280, spacing=20)


def margin(*marks, bracket=False):
    """a page with one staff and letters left of it: (text, height of its foot)"""
    g = np.full((500, 1000), 255, np.uint8)
    for t, y in marks:
        cv2.putText(g, t, (200, y), cv2.FONT_HERSHEY_DUPLEX, 1.3, 0, 3)
    if bracket:
        cv2.rectangle(g, (270, 150), (278, 400), 0, -1)
    return g


def read(monkeypatch, g, texts, up=0, down=10 ** 6):
    left = list(texts); monkeypatch.setattr(V, 'read_line', lambda *a: left.pop(0)); return V.stacked_names(g, STAFF, up, down), left


def test_each_row_is_cut_out_by_itself_without_the_bracket():
    rows = V.margin_rows(margin(('S', 230), ('A', 290), bracket=True), STAFF); assert len(rows) == 2 and all(20 < r.shape[0] < 45 and r.shape[1] < 45 for r in rows)
    assert len(V.margin_rows(margin(('S', 250)), STAFF)) == 1 and V.margin_rows(margin(), STAFF) == []


def test_the_lower_letter_may_stand_below_the_staff_but_not_by_the_next_one():
    g = margin(('S', 250), ('A', 317)); assert len(V.margin_rows(g, STAFF)) == 2 and len(V.margin_rows(g, STAFF, down=285)) == 1
    assert len(V.margin_rows(margin(('S', 195), ('A', 250)), STAFF)) == 2 and len(V.margin_rows(margin(('S', 195), ('A', 250)), STAFF, up=200)) == 1


@pytest.mark.parametrize('texts, name', [(['S', 'A'], 'S A'), (['S)', '|A.'], 'S A.'), (['Tenor 1', 'Bass'], 'Tenor 1 Bass'), (['D', 'A'], None), (['B.', 'a'], None), (['a.', 'S'], None), (['soprano', 'alto'], 'soprano alto'), (['S', ''], None), (['S', None], None), (['4', 'S'], None), (['Violin', 'S'], None)])
def test_the_rows_are_used_where_every_one_is_a_voice(monkeypatch, texts, name):
    assert read(monkeypatch, margin(('S', 230), ('A', 290)), texts)[0] == name


def test_one_row_is_left_to_what_was_read_before(monkeypatch):
    assert read(monkeypatch, margin(('S', 250)), ['S']) == (None, ['S'])


def test_more_rows_than_names_beside_a_staff_are_not_read(monkeypatch):
    many = ['S'] * 5; g = margin(*[(t, 195 + 32 * i) for i, t in enumerate('SATBS')]); assert len(V.margin_rows(g, STAFF)) == 5 and read(monkeypatch, g, many) == (None, many)


def names(rows):
    info = [dict(staves=[dict(clef=[c, 2, 0], lyrics=9, kind='single', **(dict(label=n) if b is None else dict(label=n, label_before=b))) for c, n, b in r]) for r in rows]
    systems = [dict(page=1, system=i, extents=[[0, 1000]], staves=[dict(bars=[], spacing=20)] * len(r)) for i, r in enumerate(rows)]
    return [[x['voices'] for x in r] for r in V.assign(dict(systems=systems), info)[0]]


def test_most_systems_do_not_take_away_what_was_read_row_by_row():
    lone = [('G', 'S', None), ('F', 'B', None)]; both = [('G', 'S A', 'S'), ('F', 'T B', 'B')]
    assert names([both] + [lone] * 3)[0] == [['S', 'A'], ['T', 'B']] and names([[('G', 'S A', None), ('F', 'T B', None)]] + [lone] * 3)[0] == [['S'], ['B']]


def test_what_was_read_before_and_after_is_recorded_and_the_rule_can_be_left_out(tmp_path, monkeypatch):
    (tmp_path / 'work' / 'pages').mkdir(parents=True); cv2.imwrite(str(tmp_path / 'work' / 'pages' / 'p-001.png'), margin(('S', 230), ('A', 290)))
    (tmp_path / 'job.json').write_text(json.dumps(dict(name='x', pdf='x.pdf', pages=[1], work=str(tmp_path / 'work'), out=str(tmp_path / 'out'))))
    fused = dict(systems=[dict(page=1, system=0, ncol=1, extents=[[300, 900]], staves=[dict(STAFF, clef=['G', 2, 0], kind='single', bars=[])])]); monkeypatch.setattr(V, 'ocr_words', lambda *a, **k: [('S', 90, 200, 205, 225, 230)] + [('word', 90, 320 + 80 * i, 330, 370 + 80 * i, 350) for i in range(6)])
    texts = []; monkeypatch.setattr(V, 'read_line', lambda *a: texts.pop(0))
    texts[:] = ['S', 'A']; info, _ = V.analyse(str(tmp_path / 'job.json'), fused); r = info[0]['staves'][0]; assert (r['label'], r['label_before']) == ('S A', 'S')
    assert V.assign(fused, info)[0][0][0]['voices'] == ['S', 'A'] and [(d['before'], d['after']) for d in r[decisions.KEY] if d['rule'] == 'stacked-names'] == [(['S'], ['S', 'A'])]
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'stacked-names'}); r = V.analyse(str(tmp_path / 'job.json'), fused)[0][0]['staves'][0]; assert r['label'] == 'S' and 'label_before' not in r
