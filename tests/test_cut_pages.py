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
    q, = [q for q in qs if q['kind'] == 'systems']; assert cv2.imread(str(tmp_path / 'out' / q['image'])).shape[:2] == (900, 1200) and f'![]({q["image"]})' in md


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
    text = questions.IN_LETTERS[q['rule']]; assert '"page P systems A+B are one system"' in text and 'scanning it again is the surest way' in text and 'nothing to do' in text


def test_the_question_is_not_put_where_the_user_has_dealt_with_the_page(tmp_path):
    s = page(tmp_path, 1, 4) + page(tmp_path, 2, 3, 1)
    assert asked(s, answered=(1, 2)) == [] == asked(s, joined=True) and len(asked(s, answered=(1,))) == 1 == len(asked(s, answered=(0,)))


@pytest.mark.parametrize('label', ['Perc.', 'Perc', 'Percussion', 'percussion'])
def test_percussion_is_an_instrument(label):
    assert V.label_voices(label) is None and V.label_voices('Percy') == []


# ---- it informs and asks nothing
def informed(tmp_path, monkeypatch, flags=(), cut=True):
    """questions.py on a piece with such a page -> (exit code, questions.md, questions.json)"""
    import json
    from test_names_asked import piece
    piece(tmp_path, flags=flags); p = tmp_path / 'work' / 'voices.json'; v = json.loads(p.read_text()); v['cut_pages'] = [dict(page=2, pairs=[[1, 2]])] * cut; p.write_text(json.dumps(v))
    monkeypatch.setattr(sys, 'argv', ['questions.py', str(tmp_path / 'job.json'), '--out', str(tmp_path / 'out')])
    with pytest.raises(SystemExit) as e:
        questions.main()
    return e.value.code, ' '.join((tmp_path / 'out' / 'questions.md').read_text().split()), json.loads((tmp_path / 'work' / 'questions.json').read_text())


def test_alone_it_is_no_question_and_is_said_with_its_picture_and_how_to_change_it(tmp_path, monkeypatch, capsys):
    import json
    code, md, qs = informed(tmp_path, monkeypatch); assert [q['kind'] for q in qs] == ['systems'] and code == 0
    assert 'Nothing to ask' in md and '## 1.' not in md; part = md.split('## For your information (no answer is needed)')[1]
    assert 'may be cut wrong' in part and '"page P systems A+B are one system"' in part and '![](questions/look1.png)' in part and json.loads(capsys.readouterr().out.splitlines()[-1])['questions'] == 0
    assert os.path.exists(tmp_path / 'out' / qs[0]['image'])


def test_beside_a_question_it_has_no_number(tmp_path, monkeypatch):
    from test_names_asked import flag
    code, md, qs = informed(tmp_path, monkeypatch, flags=[flag(uncertain=True)]); assert code == 3 and len(qs) == 2 and '## 1. layout' in md and '## 2.' not in md and md.index('## 1.') < md.index('## For your information') and 'Nothing to ask' not in md
    assert sorted(os.listdir(tmp_path / 'out' / 'questions')) == ['look1.png', 'q1.png']
    code, md, _ = informed(tmp_path, monkeypatch, cut=False); assert code == 0 and 'For your information' not in md and os.listdir(tmp_path / 'out' / 'questions') == []


def test_the_report_says_it_with_the_picture_and_not_among_the_questions(tmp_path):
    import json, run, test_run_report as R
    q = dict(kind='systems', rule='system-cut-doubt', page=2, pairs=[[1, 2]], note='The systems of page 2 may be cut wrong', image='questions/q1.png')
    R._piece(tmp_path); p = tmp_path / 'work' / 'questions.json'; p.write_text(json.dumps(json.loads(p.read_text()) + [q])); run.report(str(tmp_path)); text = (tmp_path / 'out' / 'report.md').read_text()
    look = text.split('## For your information')[1].split('\n## ')[0]; asked_ = text.split('## Questions')[1].split('\n## ')[0]
    assert 'may be cut wrong. Please look which staves' in look and '![](questions/q1.png)' in look and 'cut wrong' not in asked_ and 'which voice is on staff 2?' in asked_ and 'staff 2?' not in look


def test_a_confirmed_reading_goes_on_when_it_is_new_and_stops_for_a_new_question(tmp_path, monkeypatch):
    import kept
    from test_names_asked import flag
    look = lambda **kw: (informed(tmp_path, monkeypatch, **kw), kept.check(str(tmp_path), None, dict(confirmed=True), **go))[1]
    go = dict(go=True); assert look(cut=False)[0]                          # confirmed without it
    go = {}; assert look()[0]                                              # now it is said: the run goes on
    yes, told = look(flags=[flag(uncertain=True)]); assert not yes and any('a new question: layout: page 1' in x for x in told)


def test_the_model_is_not_told_of_it_as_an_open_question():
    import answer
    text = answer.reading(dict(systems=[]), dict(voices=['S'], systems=[]), [dict(rule='system-cut-doubt', page=2, note='cut'), dict(page=1, note='who')]); assert 'who' in text and 'cut' not in text
    assert 'Open questions' not in answer.reading(dict(systems=[]), dict(voices=['S'], systems=[]), [dict(rule='system-cut-doubt', page=2, note='cut')])


def test_nothing_in_what_only_informs_can_be_copied_as_an_answer(tmp_path, monkeypatch, capsys):
    import json, answer
    code, md, qs = informed(tmp_path, monkeypatch); part = md.split('## For your information')[1].split('## What was read')[0]; assert 'system 1 and system 2' in part
    one = lambda x: ' '.join(x.split()); read = []; nothing = dict(voices=[], renames=[], reading_options=[], settings={}, confirmed=False, unclear=[], forms=[])
    monkeypatch.setattr(answer.guide, 'ask', lambda host, model, prompt, *a, **kw: read.append(prompt) or dict(nothing)); monkeypatch.setattr(answer.questions, 'image_tops', lambda work: {2: [0, 1, 2, 3]})
    def said(text):
        (tmp_path / 'answers.json').unlink(missing_ok=True); read.clear(); capsys.readouterr(); monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), text])
        try:
            answer.main()
        except SystemExit:
            pass
        got = json.loads((tmp_path / 'answers.json').read_text()) if (tmp_path / 'answers.json').exists() else {}
        return {k: v for k, v in got.items() if v and k in ('systems', 'joins', 'swaps', 'notes', 'rests', 'order', 'voices', 'aside')}, capsys.readouterr().out
    for text in [part, *part.splitlines()]:
        if text.strip():
            got, told = said(text); assert got == {}, text
            if 'page P' in text or 'systems A+B' in text:       # the lines with the letters are refused, and all the others are left to the model word for word
                assert 'where a number is needed' in told and all(one(x) in one(''.join(read)) for x in text.splitlines() if x.strip() and 'page P' not in x and 'systems A+B' not in x and x.strip() != 'A+B')
            else:
                assert one(text) in one(read[0]), text
    said('page 2 systems 1+2 are one system'); assert not any('systems 1+2' in x for x in read)         # and such a line would have been taken
    assert set(questions.IN_LETTERS) == {n for n, r in rules.REGISTRY.items() if r.informs}


def test_a_rule_that_informs_gives_letters_whatever_its_question_holds():
    for q in (dict(kind='systems', rule='system-cut-doubt', page=7, pairs=[[3, 4]]), dict(kind='systems', rule='system-cut-doubt')):
        q.update(note='x', image='y'); text = ' '.join(questions.look_at([q])).split('- x. ')[1]; assert 'page P systems A+B' in text and not any(c.isdigit() for c in text)


def test_only_a_prompt_can_be_one_that_informs():
    more = dict(why='a reason', thresholds=[], reads=[], evidence=['clef'])
    for bad in (dict(makes='layout', informs=True), dict(makes='prompt', informs='yes')):
        with pytest.raises(ValueError, match='only a prompt'):
            rules.register('test-informs', **more, **bad)
    assert [n for n, r in rules.REGISTRY.items() if r.informs] == ['fermata-alone-told', 'repeat-on-its-own', 'ossia-read', 'system-cut-doubt']
    assert rules.informs(dict(rule='system-cut-doubt')) and not rules.informs(dict(rule='solo-before')) and not rules.informs(dict(kind='x'))
