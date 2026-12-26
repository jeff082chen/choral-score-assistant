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


@pytest.mark.parametrize('name, voices', [('Tenor or Trumpet', ['T']), ('Tenor (or Trumpet)', ['T']), ('Flute or Soprano', ['S']), ('Soprano (Flute)', ['S']), ('Alto / Viola', ['A']), ('Tenor, Horn', ['T']),
                                          ('Tenor & Horn', ['T']), ('S/A, Strings', ['S', 'A']), ('Soprano II or Oboe', ['S2']), ('Tenor OR Tenor Sax', ['T']), ('Solo Flute / Tenor', ['T'])])
def test_a_voice_and_an_instrument_side_by_side_are_the_voice(name, voices):
    assert V.label_voices(name) == voices and V.voice_beside(name)


@pytest.mark.parametrize('name', ['Bass Drum', 'Bass Clarinet', 'Tenor Sax', 'Double Bass', 'Flute, Oboe', '(Piano)', 'Piano for', 'Bass Clarinet or Bassoon'])
def test_names_right_after_each_other_are_one_and_instruments_alone_stay_so(name):
    assert V.label_voices(name) is None and V.voice_beside(name) is None


@pytest.mark.parametrize('name, solo', [('Solo Violin', None), ('Trumpet Solo', None), ('Solo Flute / Oboe', None), ('Lead Guitar', None), ('Solo', 'Solo'), ('Tenor Solo', 'T-solo'), ('S. Solo', 'S-solo'),
                                        ('Solo or Violin', 'Solo'), ('Tenor Solo (Cello)', 'T-solo')])
def test_a_solo_of_an_instrument_is_none_of_a_voice(name, solo):
    assert V.solo_name(name) == solo and (solo or V.label_voices(name) is None)


def test_off_a_voice_beside_an_instrument_is_the_instrument(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'voice-or-instrument'}); assert V.label_voices('Tenor or Trumpet') is None and V.voice_beside('Tenor or Trumpet') is None


def assigned(*labels):
    """voices.assign on one system of these staves with words under them -> (what each is, the notes that are asked)"""
    st = dict(bars=[], top=0, bottom=40, spacing=10); clef = lambda n: ['F', 4, 0] if n in ('Bass', 'Baritone') else ['G', 2, 0]
    info = [dict(staves=[dict(label=n, clef=clef(n), lyrics=9, kind='single', ink=0, lyric_x=[]) for n in labels], tempo=[], text_above='')]
    rows, _, flags = V.assign(dict(systems=[dict(page=1, system=0, ncol=0, staves=[dict(st) for _ in labels])]), info)
    return [r['voices'] or r['role'] for r in rows[0]], [f['note'] for f in flags if f.get('told')], [d['rule'] for r in info[0]['staves'] for d in r.get('decisions', r.get(V.decisions.KEY, []))]


def test_both_are_put_to_the_user():
    who, asked, made = assigned('Soprano', 'Alto', 'Tenor or Trumpet', 'Bass', 'Solo Violin')
    assert who == [['S'], ['A'], ['T'], ['B'], 'instrument'] and {'voice-or-instrument', 'instrument-named'} <= set(made)
    assert asked == ['staff 5 has the name of an instrument printed beside it ("Solo Violin"): taken as an instrument, not as a voice',
                     'staff 3 has the names of a voice and of an instrument printed beside it ("Tenor or Trumpet"): taken as the voice, not as the instrument']
    assert assigned('Soprano', 'Alto', 'Tenor', 'Bass')[1] == []


@pytest.mark.parametrize('said, name', [('Tenor or Trumpet', 'T'), ('Tenor/Horn', 'T'), ('Soprano and Oboe', 'S'), ('S+A+Cello', 'S+A'), ('S+Descant', 'S+Descant'), ('Bass Clarinet', 'instrument:Bass Clarinet'), ('solo violin', 'instrument:solo violin'), ('horn', 'instrument:horn')])
def test_the_same_names_in_an_answer(said, name):
    import answer
    assert answer.staff_name(said) == name
