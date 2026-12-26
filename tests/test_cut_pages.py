"""Pages whose systems may be cut wrong (page_image.left_line, voices.cut_pages): asked about, and nothing is changed."""
import os, sys
import numpy as np, cv2, pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import page_image, questions, rules, voices as V  # noqa: E402

SP = 10


def page(tmp_path, n, *systems, x=200, says=200, lines=True, folder='pages'):
    """page n: staves of 40 pixels, 100 apart, in systems of so many staves; a line at the left end of those in `lines` (True: of all) -> its systems"""
    img = np.full((1400, 1000), 255, np.uint8); out, k = [], 0
    for i, size in enumerate(systems):
        staves = []
        for _ in range(size):
            top = 60 + 100 * k
            for j in range(5):
                cv2.line(img, (x, top + j * SP), (900, top + j * SP), 0, 1)
            if lines is True or k in lines:
                cv2.line(img, (x, top), (x, top + 40), 0, 2)
            staves.append(dict(top=float(top), bottom=float(top + 40), spacing=float(SP), x0=says)); k += 1
        out.append(dict(page=n, system=i, staves=staves))
    d = tmp_path / folder; d.mkdir(exist_ok=True); cv2.imwrite(str(d / f'p-{n:03d}.png'), img); return out


def cut(tmp_path, *pages):
    return V.cut_pages(dict(systems=[s for p in pages for s in p]), str(tmp_path))


def test_a_page_cut_off_at_the_left_is_named(tmp_path):
    good = page(tmp_path, 1, 4, 4); bad = page(tmp_path, 2, 1, 1, 1, 1, lines=())
    assert cut(tmp_path, good, good, bad) == [dict(page=2, pairs=[[1, 2], [2, 3], [3, 4]])]


def test_lines_at_the_left_end_or_the_usual_number_of_staves_speak_against_it(tmp_path):
    good = page(tmp_path, 1, 4, 4)
    assert cut(tmp_path, good, page(tmp_path, 2, 3, 1)) == []                      # with their lines
    assert cut(tmp_path, good, page(tmp_path, 2, 4, 4, lines=())) == []            # as many staves as everywhere
    assert cut(tmp_path, good, page(tmp_path, 2, 3, lines=())) == []               # one system alone
    assert cut(tmp_path, good, page(tmp_path, 2, 3, 1, lines=(2,))) == [] == cut(tmp_path, good, page(tmp_path, 2, 3, 1, lines=(3,)))       # one of the two has it
    assert cut(tmp_path, good, page(tmp_path, 2, 3, 1, lines=(0, 1))) == [dict(page=2, pairs=[[1, 2]])]


def test_a_staff_whose_beginning_is_not_found_has_no_line(tmp_path):
    good = page(tmp_path, 1, 4, 4); bad = page(tmp_path, 2, 3, 1); cv2.imwrite(str(tmp_path / 'pages' / 'p-002.png'), np.full((1400, 1000), 255, np.uint8))
    assert cut(tmp_path, good, bad) == [dict(page=2, pairs=[[1, 2]])]


def test_the_picture_of_the_question_is_the_whole_page(tmp_path, monkeypatch):
    import json
    from test_names_asked import asked as run, piece
    piece(tmp_path); p = tmp_path / 'work' / 'voices.json'; v = json.loads(p.read_text()); v['cut_pages'] = [dict(page=2, pairs=[[1, 2]])]
    monkeypatch.setattr('test_names_asked.piece', lambda *a, **kw: p.write_text(json.dumps(v))); md, qs = run(tmp_path, monkeypatch)
    n = next(i for i, q in enumerate(qs, 1) if q['kind'] == 'systems'); assert cv2.imread(str(tmp_path / 'out' / 'questions' / f'q{n}.png')).shape[:2] == (900, 1200) and f'## {n}. systems: page 2' in md


def test_the_straightened_page_is_the_one_looked_at(tmp_path):
    good = page(tmp_path, 1, 4, 4); bad = page(tmp_path, 2, 3, 1, lines=()); page(tmp_path, 2, 3, 1, folder='rect'); assert cut(tmp_path, good, bad) == []


def test_no_picture_no_system_and_the_rule_left_out(tmp_path, monkeypatch):
    good = page(tmp_path, 1, 4, 4); bad = page(tmp_path, 2, 3, 1, lines=()); assert cut(tmp_path) == [] and cut(tmp_path, good, bad)
    monkeypatch.setattr(rules, 'SKIP', {'system-cut-doubt'}); assert cut(tmp_path, good, bad) == []
    monkeypatch.setattr(rules, 'SKIP', set()); (tmp_path / 'pages' / 'p-002.png').unlink(); assert cut(tmp_path, good, bad) == []


@pytest.mark.parametrize('lines, x, says, low, high', [(True, 200, 200, .95, 1), ((), 200, 200, 0, .3), (True, 100, 200, .95, 1), (True, 200, 120, .95, 1)])
def test_how_much_of_the_staff_the_line_covers_wherever_the_staff_begins(tmp_path, lines, x, says, low, high):
    s, = page(tmp_path, 1, 1, lines=lines, x=x, says=says); img = cv2.imread(str(tmp_path / 'pages' / 'p-001.png'), 0)
    assert low <= page_image.left_line(img < 128, s['staves'][0]) <= high
    cv2.line(img, (90, 60), (190, 60), 0, 1); assert page_image.left_line(img < 128, s['staves'][0]) >= low          # a stroke before the staff is not where it begins
    assert page_image.left_line(np.zeros_like(img, bool), s['staves'][0]) is None


def asked(systems, answered=(), joined=False):
    systems = [dict(s, ncol=0, bars=[], staves=[dict(t, bars=[]) for t in s['staves']]) for s in systems]
    if joined:
        systems[-1]['joined_by_hand'] = True
    vs = [dict(page=s['page'], system=s['system'], staves=[dict(role='voice', voices=['S'], **(dict(answered=True) if i in answered else {})) for _ in s['staves']]) for i, s in enumerate(systems)]
    return [q for q in questions.find(dict(systems=systems), dict(systems=vs, tempos=[], cut_pages=[dict(page=2, pairs=[[1, 2]])]), {}) if q['kind'] == 'systems']


def test_the_question(tmp_path):
    s = page(tmp_path, 1, 4) + page(tmp_path, 2, 3, 1); q, = asked(s); assert q['system'] == 1 and q['page'] == 2 and q['whole']
    assert q['note'] == ('The systems of page 2 may be cut wrong. No line that joins the staves was found at the left end between system 1 and system 2, '
                         'and the systems of this page have 3, 1 staves, top to bottom')
    text = questions.advice(q, s[1], {})[0]; assert '"page 2 systems 1+2 are one system"' in text and 'scanning it again is the surest way' in text and 'no answer is needed' in text


def test_the_question_is_not_put_where_the_user_has_dealt_with_the_page(tmp_path):
    s = page(tmp_path, 1, 4) + page(tmp_path, 2, 3, 1)
    assert asked(s, answered=(1, 2)) == [] == asked(s, joined=True) and len(asked(s, answered=(1,))) == 1 == len(asked(s, answered=(0,)))


@pytest.mark.parametrize('label', ['Perc.', 'Perc', 'Percussion', 'percussion'])
def test_percussion_is_an_instrument(label):
    assert V.label_voices(label) is None and V.label_voices('Percy') == []
