"""Names of instruments beside a staff (voices.label_voices, rules: instrument-named): None says an instrument, a list the voices, [] a text that is neither."""
import os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import rules, voices as V  # noqa: E402


@pytest.mark.parametrize('name', ['Bass Clarinet', 'Tenor Sax', 'Alto Sax.', 'Alto Flute', 'Bass Drum', 'Tenor Drum', 'Tenor Trombone', 'Bass Trombone', 'Soprano Recorder', 'Alto Recorder', 'Double Bass',
                                  'Contrabass', 'Bass Guitar', 'Baritone Saxophone', 'Tenor Horn', 'Tenor Tbn.'])
def test_an_instrument_with_the_name_of_a_voice_before_it_is_no_voice(name):
    assert V.label_voices(name) is None


@pytest.mark.parametrize('name, voice', [('Bass', 'B'), ('Alto', 'A'), ('Tenor', 'T'), ('Soprano', 'S'), ('Baritone', 'Bar'), ('Bar.', 'Bar'), ('Bass 1', 'B1'), ('Alto II', 'A2')])
def test_the_voice_alone_stays_a_voice(name, voice):
    assert V.label_voices(name) == [voice]


@pytest.mark.parametrize('name', ['Viola', 'Vla.', 'Vcl.', 'Violins', 'Oboe', 'Clarinet in Bb', 'Horn in F', 'Trumpet 1', 'Tpt. 2', 'Timp.', 'TIMPANI', 'Glock.', 'Picc.', 'Harpsichord', 'Cembalo', 'Strings', 'Brass', 'Continuo', 'Accomp.', 'Accompaniment'])
def test_usual_names_and_short_forms_are_instruments(name):
    assert V.label_voices(name) is None


@pytest.mark.parametrize('text', ['. 2 (, fl', 'fl', 'vc', 'cb', 'ob', 'cl', 'hn', 'vn', 'bn'])
def test_two_letters_are_too_few(text):
    """the first was read from specks beside a staff of the altos"""
    assert V.label_voices(text) == []


@pytest.mark.parametrize('text', ['with accompaniment', 'strings of', 'brass band', 'brassy', 'Accomp. ad lib', 'saxon', 'hornet', 'Drumming', 'timpanist'])
def test_general_words_count_only_alone_and_no_word_in_part(text):
    assert V.label_voices(text) == []


def test_every_word_of_the_registered_lists_is_one():
    of = {k: v for (r, k), v in rules.WORDS.items() if r == 'instrument-named'}; assert set(of) == {'percussion', 'whole words', 'short forms', 'alone'}
    assert all(V.label_voices(w.capitalize()) is None for v in of.values() for w in v) and all(len(w) >= 3 for w in of['short forms'])
    assert all(V.label_voices(f'Alto {w}') is None for k, v in of.items() if k != 'alone' for w in v)
