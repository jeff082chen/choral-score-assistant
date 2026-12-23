"""whole_language.py: a PDF of several pieces is asked the language of the words once, and each piece is told"""
import json, os, sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
import language, questions, whole_language as W  # noqa: E402

PIECES = [dict(index=1, first=1, last=2, slug='01-a', title='Kyrie'), dict(index=2, first=3, last=6, slug='02-b', title=None),
          dict(index=3, first=7, last=7, slug='03-c', title='C')]


def laid(said, kept=None):
    entries, rest = W.written_out(said)
    assert not rest.strip(' ;,，；\n'), rest
    return W.place(entries, PIECES, kept or {})


def test_what_is_written_out_is_laid_on_the_pieces():
    assert laid('language piece 1: Latin; language rest: 中文') == ({'1-2': 'Latin', '3-6': '中文', '7-7': '中文'}, [])
    assert laid('language p3-7: Hakka') == ({'3-6': 'Hakka', '7-7': 'Hakka'}, [])
    assert laid('language piece 2-3: German') == ({'3-6': 'German', '7-7': 'German'}, [])
    assert laid('language all: 客語') == ({'1-2': '客語', '3-6': '客語', '7-7': '客語'}, [])
    assert laid('language all: Latin; language piece 3: German') == ({'1-2': 'Latin', '3-6': 'Latin', '7-7': 'German'}, [])


def test_a_piece_nothing_is_said_of_stays_unsaid():
    assert laid('language piece 1: Latin') == ({'1-2': 'Latin'}, [])


def test_a_later_answer_stands_over_an_earlier_one_and_the_rest_is_what_was_not_said():
    kept = {'1-2': 'Latin'}
    assert laid('language piece 1: German', kept)[0] == {'1-2': 'German'}
    assert laid('language rest: 中文', kept)[0] == {'1-2': 'Latin', '3-6': '中文', '7-7': '中文'}
    assert laid('language all: 中文', kept)[0] == {'1-2': '中文', '3-6': '中文', '7-7': '中文'}
    assert laid('language piece 1: auto', kept) == ({}, [])


@pytest.mark.parametrize('said, why', [
    ('language piece 4: Latin', 'there is no piece 4 (there are 3)'),
    ('language piece 0: Latin', 'there is no piece 0'),
    ('language p9: Latin', 'no piece is on these pages'),
    ('language p4-6: Latin', 'hold only part of piece 2 (pages 3-6)'),
    ('language piece 1: Amis', 'piece 1: Amis: not a single language'),
    ('language all: Amis', 'all: Amis: not a single language'),
    ('language piece 1: Latin; language p1-2: German', 'two languages were said for it: "Latin" and "German"')])
def test_what_cannot_be_taken_is_said_and_changes_nothing(said, why):
    for kept in ({}, {'1-2': 'French'}):
        got, (bad,) = laid(said, kept)
        assert got == kept and why in bad


def test_the_rest_does_not_cover_a_piece_whose_own_statement_could_not_be_taken():
    for first in ('language piece 2: Amis', 'language p3-4: Latin', 'language piece 2: Latin; language piece 2: German'):
        got, bad = laid(first + '; language rest: 中文')
        assert got == {'1-2': '中文', '7-7': '中文'} and len(bad) == 1


def test_the_same_language_said_twice_is_no_contradiction():
    assert laid('language piece 1: Latin; language p1-2: 拉丁文') == ({'1-2': '拉丁文'}, [])


def test_each_piece_is_told_and_the_question_stands_here_until_an_answer_comes(tmp_path):
    of = lambda pc, *a: language.of(str(tmp_path / pc['slug']), *a)
    W.hand_down(str(tmp_path), PIECES, {})
    assert [(of(p)['by'], of(p)['asked']) for p in PIECES] == [('default', True)] * 3
    assert 'asked once for all the pieces' in language.told(of(PIECES[0]))
    assert (of(PIECES[0], 'deu')['by'], of(PIECES[0], 'deu')['asked']) == ('command line', False)
    W.hand_down(str(tmp_path), PIECES, {'1-2': '拉丁文'})
    assert [(of(p)['pack'], of(p)['by'], of(p)['asked']) for p in PIECES] == [('lat', 'whole', False)] + [('eng', 'default', False)] * 2
    assert 'from your answer for the whole PDF "拉丁文"' in language.told(of(PIECES[0]))
    assert of(PIECES[0], 'deu')['pack'] == 'lat' and '--lang deu on the command line is used for voice names' in language.told(of(PIECES[0], 'deu'))
    # the pages of the pieces changed: nothing is carried to another piece
    W.hand_down(str(tmp_path), [dict(PIECES[0], last=3)], {'1-2': '拉丁文'})
    assert of(PIECES[0])['by'] == 'default'


def test_the_pieces_own_answer_stands_over_that_for_the_whole_pdf():
    c = lambda own, whole: language.chosen(dict(settings=dict(lyrics_language=own)), None, dict(lyrics_language=whole, asked=False))
    assert (c('客語', 'Latin')['pack'], c('客語', 'Latin')['by']) == ('chi_tra', 'answer')
    assert (c('auto', 'Latin')['pack'], c('auto', 'Latin')['by']) == ('lat', 'whole')
    assert (c('Amis', 'Latin')['pack'], c('Amis', 'Latin')['by']) == ('lat', 'whole')
    assert 'your answer "Amis" names no single language' in language.told(c('Amis', 'Latin'))


def test_the_lyric_guide_hears_the_same_words(tmp_path):
    assert language.stated(str(tmp_path)) == ''
    json.dump(dict(lyrics_language='台語', asked=False), open(tmp_path / 'whole.json', 'w'))
    assert language.stated(str(tmp_path)) == '台語'
    json.dump(dict(settings=dict(lyrics_language='客語')), open(tmp_path / 'answers.json', 'w'))
    assert language.stated(str(tmp_path)) == '客語'
    json.dump(dict(settings=dict(lyrics_language='auto')), open(tmp_path / 'answers.json', 'w'))
    assert language.stated(str(tmp_path)) == '台語'


def _read(tmp_path, words=(4, 0, 4)):
    """the pieces as run.py leaves them: one sung staff each, with so many words under it"""
    import cv2, numpy as np
    (tmp_path / '_scan' / 'work').mkdir(parents=True)
    json.dump(dict(pieces=PIECES), open(tmp_path / '_scan' / 'work' / 'pieces.json', 'w'))
    for pc, n in zip(PIECES, words):
        work = tmp_path / pc['slug'] / 'work'; (work / 'pages').mkdir(parents=True)
        cv2.imwrite(str(work / 'pages' / f'p-{pc["first"]:03d}.png'), np.full((200, 300), 255, np.uint8))
        json.dump(dict(systems=[dict(page=pc['first'], system=0, ncol=0, staves=[dict(spacing=10, top=50, bottom=90, bars=[])])]), open(work / 'fused.json', 'w'))
        json.dump(dict(voices=['S'], systems=[dict(page=pc['first'], staves=[dict(role='voice', voices=['S'])], evidence=dict(staves=[dict(lyrics=n, ink=0)]))]),
                  open(work / 'voices.json', 'w'))


def call(monkeypatch, *args):
    monkeypatch.setattr(sys, 'argv', ['whole_language.py', *map(str, args)])
    try:
        W.main()
    except SystemExit as e:
        return e.code
    return 0


def in_piece(tmp_path, k):
    """the question about the language that the piece itself asks"""
    f = tmp_path / PIECES[k]['slug']
    fused, voices = (json.load(open(f / 'work' / n)) for n in ('fused.json', 'voices.json'))
    ap = f / 'answers.json'
    return [q for q in questions.find(fused, voices, json.load(open(ap)) if ap.exists() else {}, None, None, language.above(str(f))) if q['kind'] == 'language']


def test_one_question_for_all_the_pieces_then_the_open_ones_ask_for_themselves(tmp_path, monkeypatch, capsys):
    _read(tmp_path)
    assert call(monkeypatch, tmp_path) == 0 and call(monkeypatch, tmp_path, '--ask') == 3
    text = (tmp_path / 'questions.md').read_text()
    assert '## Piece 1: Kyrie, pages 1-2' in text and '## Piece 3' in text and '## Piece 2' not in text       # piece 2 has no words
    assert (tmp_path / 'questions' / 'piece-01.png').exists()
    assert in_piece(tmp_path, 0) == in_piece(tmp_path, 2) == []
    # with the language on the command line nothing is asked
    assert call(monkeypatch, tmp_path, '--ask', '--lang', 'deu') == 0 and not (tmp_path / 'questions.md').exists()
    # an answer nothing of which can be taken: the question stays here, and says so
    assert call(monkeypatch, tmp_path, '--said', 'language piece 1: Amis') == 0
    assert 'NOT APPLIED: piece 1: Amis' in capsys.readouterr().out
    assert call(monkeypatch, tmp_path, '--ask') == 3 and '- piece 1: Amis: not a single language' in (tmp_path / 'questions.md').read_text()
    assert call(monkeypatch, tmp_path, '--said', 'language piece 1: Latin') == 0
    assert 'piece 1 (pages 1-2): Latin' in capsys.readouterr().out
    assert call(monkeypatch, tmp_path, '--ask') == 0 and not (tmp_path / 'questions.md').exists() and W.not_applied(str(tmp_path)) == []
    assert in_piece(tmp_path, 0) == [] and len(in_piece(tmp_path, 2)) == 1 and in_piece(tmp_path, 1) == []
    # run again without an answer: what was said stands
    assert call(monkeypatch, tmp_path) == 0 and language.of(str(tmp_path / '01-a'))['pack'] == 'lat'
    assert json.load(open(tmp_path / 'answers.json'))['said'] == ['language piece 1: Amis', 'language piece 1: Latin']


def test_a_piece_answered_for_itself_is_not_in_the_question(tmp_path, monkeypatch):
    _read(tmp_path); call(monkeypatch, tmp_path)
    json.dump(dict(settings=dict(lyrics_language='Latin')), open(tmp_path / '01-a' / 'answers.json', 'w'))
    assert call(monkeypatch, tmp_path, '--ask') == 3 and '## Piece 1:' not in (tmp_path / 'questions.md').read_text()


def test_other_words_are_read_by_the_local_model_and_what_is_no_language_is_said_back(tmp_path, monkeypatch, capsys):
    import guide
    _read(tmp_path); asked = []
    def model(host, name, prompt, timeout, schema, images, n):
        asked.append(prompt)
        return dict(languages=[dict(where='piece', first=1, last=1, language='拉丁文'), dict(where='rest', first=0, last=0, language='中文')], unclear=['速度 80'])
    monkeypatch.setattr(guide, 'ask', model)
    call(monkeypatch, tmp_path, '--said', '第一首拉丁文，其餘中文，速度 80')
    assert '- piece 2: pages 3-6, no title read' in asked[0] and '第一首拉丁文，其餘中文，速度 80' in asked[0]
    assert json.load(open(tmp_path / 'answers.json'))['languages'] == {'1-2': '拉丁文', '3-6': '中文', '7-7': '中文'}
    assert 'NOT understood here: 速度 80' in capsys.readouterr().out
    call(monkeypatch, tmp_path, '--said', 'language all: Latin')
    assert len(asked) == 1


def test_pieces_md_says_the_language_of_each_piece_and_what_was_not_taken(tmp_path, monkeypatch):
    import run, types
    _read(tmp_path); (tmp_path / 'x.pdf').write_text('')
    json.dump(dict(pieces=PIECES, notes=['page 8: no music']), open(tmp_path / '_scan' / 'work' / 'pieces.json', 'w'))
    json.dump(dict(languages={'1-2': 'Latin'}, not_applied=['piece 9: x']), open(tmp_path / 'answers.json', 'w'))
    W.hand_down(str(tmp_path), PIECES, {'1-2': 'Latin'})
    monkeypatch.setattr(run, 'step', lambda name, *a, **k: 0)
    monkeypatch.setattr(run, 'text_said', lambda *a: None)
    monkeypatch.setattr(run.subprocess, 'run', lambda cmd, **k: types.SimpleNamespace(returncode=0))
    monkeypatch.setattr(sys, 'argv', ['run.py', str(tmp_path / 'x.pdf'), str(tmp_path)])
    with pytest.raises(SystemExit) as e:
        run.main()
    assert not e.value.code
    text = (tmp_path / 'pieces.md').read_text()
    assert '- piece 1, lyrics read as: Latin (lat), from your answer for the whole PDF "Latin"' in text
    assert '- piece 2, lyrics read as: English (eng), the default' in text and 'of your last answer for the whole PDF: piece 9: x' in text
