"""language.py: the language the words under the voices are read in, asked once per score (questions.py)"""
import json, os, sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
import language, questions  # noqa: E402

SAID = lambda t: dict(settings=dict(lyrics_language=t))


@pytest.mark.parametrize('said, pack', [
    ('客語', 'chi_tra'), ('Taiwanese Hakka', 'chi_tra'), ('台語', 'chi_tra'), ('Taiwanese (Hokkien)', 'chi_tra'), ('中文', 'chi_tra'),
    ('Mandarin Chinese', 'chi_tra'), ('simplified Chinese', 'chi_sim'), ('簡體中文', 'chi_sim'), ('日文', 'jpn'), ('Japanese', 'jpn'),
    ('Latin', 'lat'), ('拉丁文', 'lat'), ('英文', 'eng'), ('English', 'eng'), ('Estonian', 'est'), ('德語', 'deu'), ('chi_tra', 'chi_tra'),
    # nothing is guessed: no pack, more than one language, a romanisation
    ('Amis', None), ('阿美語', None), ('中文和英文', None), ('Latin and German', None), ('台語拼音', None), ('Tâi-lô', None), ('romanised Japanese', None),
    ('歌詞有中文也有日文', None), ('English with a German refrain', None), ('上面漢字、下面英文', None), ('日文漢字', None),
    # a name of a language that is only there by the way the characters fall
    ('注意語言', None), ('同意語言照舊', None), ('今日語言不明', None), ('無法文字說明', None), ('東西語言', None), ('請看歌詞語言', None),
    ('韓國語', 'kor'), ('德國語', 'deu'), ('國語', 'chi_tra'), ('义大利文', 'ita'), ('義大利文', 'ita'), ('意大利語', 'ita'), ('法語', 'fra'),
    ('', None), (None, None)])
def test_the_pack_for_a_language_in_the_users_words(said, pack):
    assert language.pack_of(said) == pack


def test_every_pack_is_one_that_can_be_fetched():
    files = json.load(open(os.path.join(HERE, '..', 'dev', 'tessdata.json')))['files']
    assert set(language.PACKS) <= set(files) and language.DEFAULT in language.PACKS


def test_the_answer_stands_over_the_command_line_and_that_over_the_default():
    of = lambda *a: (lambda c: (c['pack'], c['by']))(language.chosen(*a))
    assert of(SAID('客語'), None) == ('chi_tra', 'answer')
    assert of(SAID('客語'), 'deu') == ('chi_tra', 'answer')
    assert of({}, 'deu') == ('deu', 'command line')
    assert of(SAID('Amis'), 'deu') == ('deu', 'command line')
    assert of(SAID('Amis'), None) == ('eng', 'default')
    assert of({}, None) == of(None, None) == ('eng', 'default')


def test_what_is_told_names_who_said_it():
    told = lambda *a: language.told(language.chosen(*a))
    assert told({}) == 'English (eng), the default: nobody has said which language it is'
    assert told({}, 'eng') == 'English (eng), from --lang on the command line'
    assert told({}, 'swe') == 'swe, from --lang on the command line'
    assert '(chi_tra), from your answer "客語"' in told(SAID('客語')) and '--lang' not in told(SAID('客語'))
    assert '--lang deu on the command line is used for voice names' in told(SAID('客語'), 'deu')
    assert '--lang' not in told(SAID('German'), 'deu')
    assert told(SAID('Amis')).endswith('your answer "Amis" names no single language the program can read')
    assert 'your answer "Amis"' in told(SAID('Amis'), 'deu')


def _score(*staves):
    """a piece of two systems whose staves are (role, words read, letter-sized marks)"""
    st = lambda: [dict(spacing=10, top=0, bottom=40, bars=[]) for _ in staves]
    fused = dict(systems=[dict(page=p, system=0, ncol=0, staves=st()) for p in (1, 2)])
    voices = dict(systems=[dict(page=p, staves=[dict(role=r, voices=[]) for r, _, _ in staves],
                                evidence=dict(staves=[dict(lyrics=w, ink=i) for _, w, i in staves])) for p in (1, 2)])
    return fused, voices


def asked(score, answers, lang=None):
    return [q for q in questions.find(*score, answers, None, lang) if q['kind'] == 'language']


def test_the_language_is_asked_once_at_the_first_sung_staff_with_words():
    q, = asked(_score(('keyboard', 5, 9), ('voice', 0, 0), ('voice', 4, 0)), {})
    assert (q['system'], q['page'], q['staff']) == (0, 1, 2)
    q, = asked(_score(('voice', 0, 3)), {})         # words in a script the reading does not know
    assert q['staff'] == 0
    assert asked(_score(('voice', 1, 2), ('instrument', 5, 9)), {}) == []       # no words under a voice


def test_it_is_not_asked_again_once_said():
    s = _score(('voice', 4, 0))
    assert asked(s, SAID('客語')) == [] and asked(s, {}, 'eng') == [] and asked(s, SAID('Amis'), 'eng') == []
    # --go without an answer does not settle it, and an answer that names no language it can read leaves it open
    assert len(asked(s, dict(confirmed=True))) == 1
    q, = asked(s, SAID('Amis'))
    assert q['note'].startswith('The answer "Amis" names no single language the program can read.')


@pytest.mark.parametrize('word', ['auto', 'Auto', 'default', ' ', ''])
def test_auto_written_by_hand_is_as_if_nothing_had_been_said(word):
    assert language.chosen(SAID(word)) == language.chosen({}) and language.chosen(SAID(word), 'deu') == language.chosen({}, 'deu')
    q, = asked(_score(('voice', 4, 0)), SAID(word))
    assert q['note'].startswith('Which language')


def test_the_question_says_how_to_answer_it():
    q, = asked(_score(('voice', 4, 0)), {})
    text = '\n'.join(questions.advice(q, dict(page=1, system=0), {}))
    assert language.SUPPORTED in text and '--lang PACK' in text


def test_the_report_says_the_language_and_who_said_it(tmp_path):
    from test_run_report import _piece
    import run
    _piece(tmp_path)
    line = lambda *a: (run.report(str(tmp_path), *a), [x for x in (tmp_path / 'out' / 'report.md').read_text().splitlines() if x.startswith('- Lyrics read as: ')])[1]
    assert line() == ['- Lyrics read as: English (eng), the default: nobody has said which language it is']
    assert line(None, 'deu') == ['- Lyrics read as: German (deu), from --lang on the command line']
    json.dump(SAID('客語'), open(tmp_path / 'answers.json', 'w'))
    assert line(None, 'deu')[0].startswith('- Lyrics read as: Chinese') and 'from your answer "客語"' in line()[0]


def test_the_end_of_a_run_hears_the_language_of_the_lyrics_and_the_command_line(tmp_path, monkeypatch):
    from test_run_report import _piece
    import ocr, run, tools
    _piece(tmp_path); (tmp_path / 'score.pdf').write_text('')
    json.dump(SAID('客語'), open(tmp_path / 'answers.json', 'w'))
    seen = []
    monkeypatch.setattr(run, 'step', lambda name, *a, **k: 0)
    monkeypatch.setattr(run, 'finish', lambda *a: seen.append(a))
    monkeypatch.setattr(ocr, 'installed', lambda: ['eng', 'deu'])
    monkeypatch.setattr(tools, 'block', lambda *a: '')
    monkeypatch.setattr(sys, 'argv', ['run.py', 'x.pdf', str(tmp_path), '--pages', '1', '--go', '--no-model', '--names', 'none', '--lang', 'deu'])
    run.main()
    (out, exported, text, lang), = seen
    assert lang == 'deu' and 'no language pack chi_tra (' in text and 'voice names' not in text


def test_what_is_lost_where_a_pack_is_missing(monkeypatch):
    import ocr, run
    monkeypatch.setattr(ocr, 'installed', lambda: ['eng'])
    assert run.text_said('eng', 'eng') is None and run.text_said('eng') is None
    lyrics = run.text_said('eng', 'chi_tra')
    assert 'no language pack chi_tra (' in lyrics and 'the lyrics of pages' in lyrics and 'voice names' not in lyrics
    names = run.text_said('deu', 'eng')
    assert 'no language pack deu (' in names and 'voice names' in names and 'the lyrics of pages' not in names
    both = run.text_said('deu', 'chi_tra')
    assert 'deu, chi_tra' in both and 'voice names' in both and 'the lyrics of pages' in both
    assert run.text_said('deu', 'deu').count('deu') == 1
