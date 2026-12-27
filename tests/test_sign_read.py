"""The sign a D.S. goes back to (rules: sign-read): read by Audiveris, put into the answer where there is one, with a picture"""
import json, os, sys, zipfile
import cv2, numpy as np, pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import playing_order as P, questions, rules, voices  # noqa: E402
from test_playing_order import line, system  # noqa: E402

SYSTEMS = lambda: [dict(s, repeats=[(0, 0)] * 4) for s in (system(1, 0, 400), system(1, 1, 1000), system(2, 0, 400))]
WORDS = {1: line('Fine', 400, 940), 2: line('D.S. al Fine', 700, 340)}
OPEN = 'after bar 12 go back to bar N, stop at bar 6'


def asked(boxes, words=WORDS):
    s = SYSTEMS(); q, = P.asked(P.printed(words, s) + P.signs(boxes, s), s, questions.repeats_read(s), None); p = questions.asked_as(q, {}, {})
    return q, p


def test_one_sign_fills_in_the_bar_and_both_places_are_shown():
    q, p = asked({1: [(310, 340, 340, 380)]})
    assert p['copy'] == ['after bar 12 go back to bar 2, stop at bar 6'] and p['lines'] == ['?'] and not any(x.startswith('N:') for x in p['filling'])
    assert 'The sign (\U0001d10b) was read over bar 2 (page 1).' in p['here'] and any('compare them with the page' in x for x in p['here'])
    assert [(l['name'], l['page']) for l in q['looks']] == [('The sign: page 1, bar 2', 1), ('Fine: page 1, bar 6', 1)] and q['looks'][0]['box'] == [310, 340, 340, 380]


@pytest.mark.parametrize('boxes, says', [
    ({}, []),
    ({1: [(310, 340, 340, 380), (310, 940, 340, 980)]}, ['over bar 2 (page 1)', 'over bar 6 (page 1)']),           # two: which one is not guessed
    ({1: [(310, 1600, 340, 1640)]}, ['on page 1, over no bar'])])
def test_none_two_or_one_over_no_bar_is_left_to_the_user(boxes, says):
    q, p = asked(boxes)
    assert p['copy'] == [] and p['lines'] == [OPEN] and 'looks' not in q and any(x.startswith('N:') for x in p['filling'])
    assert [x for x in p['here'] if 'The sign' in x] == [f'The sign (\U0001d10b) was read {x}.' for x in says]


def test_a_sign_behind_the_jump_is_left_to_the_user_and_one_at_its_own_bar_is_not():
    words = {1: line('Fine', 400, 340) + line('D.S. al Fine', 700, 940)}
    assert asked({2: [(310, 340, 340, 380)]}, words)[1]['lines'] == ['after bar 8 go back to bar N, stop at bar 2']
    assert asked({1: [(710, 940, 740, 980)]}, words)[1]['copy'] == ['after bar 8 go back to bar 8, stop at bar 2']


def test_a_jump_to_the_beginning_or_one_whose_own_bar_is_open():
    q, p = asked({1: [(310, 340, 340, 380)]}, {1: line('Fine', 400, 940), 2: line('D.C. al Fine', 700, 340)})
    assert p['copy'] == ['after bar 12 go back to bar 1, stop at bar 6'] and 'looks' not in q and not any('sign' in x for x in p['here'])
    _, p = asked({1: [(310, 340, 340, 380)]}, {1: line('Fine', 400, 940), 2: line('D.S. al Fine', 400, 340)})
    assert p['copy'] == [] and p['lines'] == ['after bar A go back to bar 2, stop at bar 6']


def test_without_fine_the_sign_is_filled_in_and_the_end_is_not():
    q, p = asked({1: [(310, 340, 340, 380)]}, {2: line('D.S. al Fine', 700, 340)})
    assert p['copy'] == [] and p['lines'] == ['after bar 12 go back to bar 2, stop at bar M'] and [l['name'] for l in q['looks']] == ['The sign: page 1, bar 2']


def book(path, *shapes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('book.xml', '<book/>')
        z.writestr('sheet#1/sheet#1.xml', '<sheet><inters>' + ''.join(f'<x shape="{s}"><bounds x="{x}" y="20" w="30" h="40"/></x>' for s, x in shapes) + '<x shape="SEGNO"/></inters></sheet>')


def test_the_boxes_come_from_the_reading_of_the_image_the_bars_are_measured_on(tmp_path):
    w = str(tmp_path); book(f'{w}/omr/audiveris/p-001/p-001.omr', ('SEGNO', 100), ('CODA', 300)); assert voices.sign_boxes(w, 1) == [(100, 20, 130, 60)] and voices.sign_boxes(w, 2) == []
    os.makedirs(f'{w}/rect'); open(f'{w}/rect/p-001.png', 'w').close(); assert voices.sign_boxes(w, 1) == []          # straightened, and not read again: not known where it is
    book(f'{w}/omr/audiveris-rect/p-001/p-001.omr', ('SEGNO', 105)); assert voices.sign_boxes(w, 1) == [(105, 20, 135, 60)]


@pytest.mark.parametrize('text, skip, n', [('D.S. al Fine', (), 1), ('D.C. al Fine', (), 0), ('three times', (), 0), ('D.S. al Fine', ('sign-read',), 0)])
def test_the_books_are_opened_only_for_a_jump_to_a_sign(tmp_path, monkeypatch, text, skip, n):
    monkeypatch.setattr(rules, 'SKIP', set(skip)); w = tmp_path / 'work'; (w / 'pages').mkdir(parents=True); cv2.imwrite(str(w / 'pages' / 'p-001.png'), np.full((900, 1000, 3), 255, np.uint8))
    book(str(w / 'omr' / 'audiveris' / 'p-001' / 'p-001.omr'), ('SEGNO', 110)); json.dump(dict(pdf='x.pdf'), open(tmp_path / 'job.json', 'w'))
    monkeypatch.setattr(voices, 'ocr_words', lambda *a, **k: line(text, 700, 340)); monkeypatch.setattr(voices, 'margin_name', lambda *a: ''); monkeypatch.setattr(voices, 'marks_over', lambda *a: [])
    s = system(1, 0, 400)
    for st in s['staves']:
        st.update(x0=100, x1=900, clef=['G', 2, 0], kind='voice', bars=[])
    _, found = voices.analyse(str(tmp_path / 'job.json'), dict(systems=[s])); assert len([d for d in found if d['kind'] == 'sign']) == n


def test_the_picture_shows_the_place_in_a_frame_and_the_staff_under_it(tmp_path):
    (tmp_path / 'pages').mkdir(); cv2.imwrite(str(tmp_path / 'pages' / 'p-001.png'), np.full((1500, 1000, 3), 255, np.uint8)); s = SYSTEMS()
    img = questions.place_shown(str(tmp_path), s, dict(page=1, box=[310, 940, 340, 980])); red = np.argwhere((img[:, :, 2] > 180) & (img[:, :, 0] < 80))
    assert img.shape[0] == 1080 + 60 - (940 - 60) and img.shape[1] <= 900 and len(red) and red[:, 0].min() < 60 < red[:, 0].max()


def test_the_list_shows_a_picture_for_each_place_before_the_answer():
    q, _ = asked({1: [(310, 340, 340, 380)]}); q['image'] = 'questions/q1.png'
    for i, l in enumerate(q['looks'], 1):
        l['image'] = f'questions/q1-{i}.png'
    L = questions.shown(q, {}, {}); at = [L.index(x) for x in ('![](questions/q1.png)', 'The sign: page 1, bar 2:', '![](questions/q1-1.png)', 'Fine: page 1, bar 6:', '![](questions/q1-2.png)', '### Answer')]
    assert at == sorted(at)


def test_a_coda_shows_the_sign_and_no_fine():
    q, p = asked({1: [(310, 340, 340, 380)]}, {1: line('Fine', 400, 940), 2: line('D.S. al Coda', 700, 340)})
    assert p['lines'] == ['after bar 12 go back to bar 2, after bar X go to bar Y'] and [l['name'] for l in q['looks']] == ['The sign: page 1, bar 2']


def test_the_step_that_reads_the_books_is_run_again_when_they_change():
    import run
    assert 'work/omr' in run.IO['voices'][0]


def test_the_pictures_are_written_beside_the_list(tmp_path, monkeypatch):
    s = SYSTEMS()
    for x in s:
        x.update(lengths=['4'] * 4)
        for st in x['staves']:
            st.update(bars=[dict(events=[])] * 4)
    q, _ = asked({1: [(310, 340, 340, 380)]}); w = tmp_path / 'work'; (w / 'pages').mkdir(parents=True)
    for p in (1, 2):
        cv2.imwrite(str(w / 'pages' / f'p-{p:03d}.png'), np.full((1500, 1000, 3), 255, np.uint8))
    json.dump(dict(pdf='x.pdf'), open(tmp_path / 'job.json', 'w')); json.dump(dict(voices=['S'], systems=[]), open(w / 'voices.json', 'w'))
    monkeypatch.setattr(questions.BAR, 'rules', lambda work: dict(systems=s)); monkeypatch.setattr(questions, 'find', lambda *a: [q]); monkeypatch.setattr(questions, 'percussion_questions', lambda *a: ([], []))
    monkeypatch.setattr(questions, 'layout_ids', lambda v: ({}, {})); monkeypatch.setattr(questions, 'what_was_read', lambda *a: []); monkeypatch.setattr(sys, 'argv', ['questions.py', str(tmp_path / 'job.json')])
    with pytest.raises(SystemExit):
        questions.main()
    md = open(tmp_path / 'out' / 'questions.md').read()
    for name in ('q1', 'q1-1', 'q1-2'):
        assert f'![](questions/{name}.png)' in md and cv2.imread(str(tmp_path / 'out' / 'questions' / f'{name}.png')) is not None
