"""voices.tempo_term: a tempo printed in words alone at the beginning is shown with the question about the tempo
(questions.py); the files still begin at the default tempo"""
import json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import voices  # noqa: E402

EXT = [(100, 400), (400, 700)]


def word(text, x, x1, y=50, conf=90):
    return [text, conf, x, y, x1, y + 20]


def term(*words):
    return voices.tempo_term(list(words), EXT, 20)


def test_the_words_after_the_term_belong_to_it():
    assert term(word('Andante', 110, 190), word('espressivo', 197, 290)) == 'Andante espressivo'
    assert term(word('Andante,', 110, 190), word('Calmo', 197, 250)) == 'Andante, Calmo'
    assert term(word('Adagio.', 110, 190)) == 'Adagio'


def test_words_on_another_line_far_off_or_badly_read_do_not():
    assert term(word('Adagio', 110, 190), word('Tutti', 195, 240, y=75)) == 'Adagio'
    assert term(word('Adagio', 110, 190), word('Soprano', 230, 300)) == 'Adagio'
    assert term(word('Adagio', 110, 190), word('oe', 197, 220, conf=20)) == 'Adagio'


def test_it_ends_at_what_is_no_word():
    assert term(word('Allegro', 110, 190), word('moderato', 197, 280), word('i=', 285, 300), word('ma', 305, 320)) == 'Allegro moderato'


def test_a_term_over_a_later_bar_or_no_term_is_not_the_opening():
    assert term(word('Andante', 450, 530)) is None
    assert term(word('Soprano', 110, 190)) is None
    assert term(word('Andante', 110, 190, conf=30)) is None


def test_the_question_shows_the_words(tmp_path, monkeypatch):
    from test_sections import _ask, _question_job

    def ask(name, evidence):
        d = tmp_path / name; d.mkdir()
        job = _question_job(d, tempos=[]); p = d / 'work' / 'voices.json'; v = json.load(open(p))
        v['systems'][0]['evidence'] = evidence; json.dump(v, open(p, 'w'))
        return _ask(job, d, monkeypatch)
    code, md, qs = ask('term', dict(tempo_term='Andante espressivo')); md = ' '.join(md.split())
    assert code == 3 and [q['kind'] for q in qs] == ['tempo']
    assert 'begin at 90 quarter notes a minute. The words "Andante espressivo" were read there; they do not change it. If the score' in qs[0]['note'] and '- The words "Andante espressivo" were read there; they do not change it.' in md
    code, md, qs = ask('none', {})
    assert code == 3 and 'were read there' not in md and 'begin at 90 quarter notes a minute. If the score' in qs[0]['note']
