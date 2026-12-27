"""A Fine the reading of the whole page lost, looked for once more over the systems (rules: fine-again)"""
import json, os, sys
import cv2, numpy as np, pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import playing_order as P, questions, rules, voices  # noqa: E402
from test_playing_order import line, system  # noqa: E402

JUMP = line('D.C. al Fine', 700, 940)


def analysed(tmp_path, monkeypatch, page, strips):
    """page: the words of the whole page; strips: {system: words, in the coordinates of the page} -> (the directions, the strips that were read, (top, bottom) of each)"""
    w = tmp_path / 'work'; (w / 'pages').mkdir(parents=True, exist_ok=True); cv2.imwrite(str(w / 'pages' / 'p-001.png'), np.full((1500, 1000, 3), 255, np.uint8))
    json.dump(dict(pdf='x.pdf'), open(tmp_path / 'job.json', 'w')); read = []; S = [system(1, 0, 400), system(1, 1, 1000)]

    def words(image, lang='eng', max_side=3000, cache=None):
        if isinstance(image, str):
            return page
        k = int(os.path.basename(cache).split('.')[0].split('-')[-1]); read.append((k, image.shape)); y0 = S[k]['staves'][0]['top'] - 120
        return [(t, c, a, b - y0, x, y - y0) for t, c, a, b, x, y in strips.get(k, [])]
    monkeypatch.setattr(voices, 'ocr_words', words); monkeypatch.setattr(voices, 'margin_name', lambda *a: ''); monkeypatch.setattr(voices, 'marks_over', lambda *a: [])
    for s in S:
        for st in s['staves']:
            st.update(x0=100, x1=900, clef=['G', 2, 0], kind='voice', bars=[])
    return voices.analyse(str(tmp_path / 'job.json'), dict(systems=S))[1], read


fine = lambda found: [(d['system'], d['col'], d['box'], d.get('again', False)) for d in found if d['kind'] == 'fine']


def test_a_fine_the_page_lost_is_found_over_its_system(tmp_path, monkeypatch):
    word = line('Fine', 400, 340); found, read = analysed(tmp_path, monkeypatch, JUMP, {0: word, 1: JUMP})
    assert fine(found) == [(0, 1, [round(v) for v in word[0][2:6]], True)] and read == [(0, (116, 1000)), (1, (116, 1000))]


def test_a_fine_the_page_has_is_kept_and_no_strip_is_read_even_where_the_strips_miss_it(tmp_path, monkeypatch):
    """one development score is so: the page has its Fine, the strip has not. The strips may never take the place of the page"""
    found, read = analysed(tmp_path, monkeypatch, line('Fine', 400, 340) + JUMP, {})
    assert [x[:2] + x[3:] for x in fine(found)] == [(0, 1, False)] and read == []


@pytest.mark.parametrize('page, skip', [([], ()), (line('three times', 700, 940), ()), (line('D.C. al Coda', 700, 940), ()), (JUMP, ('fine-again',))])
def test_nothing_is_read_again_without_a_jump_to_a_fine(tmp_path, monkeypatch, page, skip):
    monkeypatch.setattr(rules, 'SKIP', set(skip)); found, read = analysed(tmp_path, monkeypatch, page, {0: line('Fine', 400, 340)}); assert fine(found) == [] and read == []


def test_a_jump_of_which_the_end_was_not_read_is_looked_for_too(tmp_path, monkeypatch):
    found, read = analysed(tmp_path, monkeypatch, line('Da Capo', 700, 940), {0: line('Fine', 400, 340)}); assert len(fine(found)) == 1 and len(read) == 2


@pytest.mark.parametrize('strip', [line('a fine day', 400, 340), JUMP])
def test_a_word_of_the_lyrics_or_of_the_jump_itself_is_none(tmp_path, monkeypatch, strip):
    assert fine(analysed(tmp_path, monkeypatch, JUMP, {0: strip, 1: strip})[0]) == []


def question(directions):
    s = [dict(x, repeats=[(0, 0)] * 4) for x in (system(1, 0, 400), system(1, 1, 1000))]; q, = P.asked(P.printed({1: JUMP}, s) + directions(s), s, questions.repeats_read(s), None)
    return q, questions.asked_as(q, {}, {})


def test_it_is_put_into_the_line_with_its_picture():
    q, p = question(lambda s: [dict(d, again=True) for d in P.fines({1: line('Fine', 400, 340)}, s)])
    assert p['copy'] == ['after bar 8 go back to bar 1, stop at bar 2'] and [l['name'] for l in q['looks']] == ['Fine: page 1, bar 2'] and any('the picture shows it. Please compare it' in x for x in p['here'])
    q, p = question(lambda s: [dict(d, again=True) for d in P.fines({1: line('Fine', 400, 340) + line('Fine', 400, 940)}, s)])
    assert p['copy'] == [] and p['lines'] == ['after bar 8 go back to bar 1, stop at bar M']         # two: which one is not guessed


def test_the_strip_is_cut_and_its_words_put_back_where_they_are(tmp_path, monkeypatch):
    page = np.full((900, 1000), 255, np.uint8); page[285:300] = 7; seen = []
    monkeypatch.setattr(voices, 'ocr_words', lambda img, lang, cache: seen.append((img.shape, int(img.min()), os.path.basename(cache))) or [('Fine', 90, 10, 20, 50, 40)])
    assert voices.words_over(str(tmp_path), page, system(1, 3, 400), 'eng') == [('Fine', 90, 10, 300, 50, 320)] and seen == [((116, 1000), 7, 'over-p-001-3.eng.json')]
    assert voices.words_over(str(tmp_path), page, system(1, 0, 10), 'eng') == [] == voices.words_over(str(tmp_path), None, system(1, 0, 400), 'eng') and len(seen) == 1


def test_pixels_are_read_as_a_file_is(tmp_path):
    img = np.full((120, 500), 255, np.uint8); cv2.putText(img, 'Fine', (150, 80), cv2.FONT_HERSHEY_SIMPLEX, 2, 0, 4); cv2.imwrite(str(tmp_path / 'a.png'), img)
    assert voices.ocr_words(img) == voices.ocr_words(str(tmp_path / 'a.png'))
