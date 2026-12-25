"""More staves of a clef than voices to sing them (voices.spread): a voice has two staves only where the page prints 1 and 2 before them; a staff left
over has a name of its own. The questions about layouts: one for staves with the same clefs, and which staves have notes and no words."""
import os, sys
import numpy as np
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import questions, rules, voices as V  # noqa: E402

G, T8, F = ['G', 2, 0], ['G', 2, -1], ['F', 4, 0]
SATB = [G, G, T8, F]
one = lambda *names: [[n] for n in names]


# ---- which staff gets which name
@pytest.mark.parametrize('clefs, numbered, want', [
    ([G, G, G, T8, F], (), one("S'", 'S', 'A', 'T', 'B')),                              # a soloist over the choir
    ([G, G, T8, F, F], (), one('S', 'A', 'T', 'B', "B'")),                              # an instrument under it
    ([G, G, T8, F, F, F], (), one('S', 'A', 'T', 'B', "B'", "B''")),
    ([G, G, F, F, F], (), one('S', 'A', 'T', 'B', "B'")),                               # named after the voice next to it
    ([G, G, G, G, T8, F], (), one("S''", "S'", 'S', 'A', 'T', 'B')),
    ([G, G, T8, T8, F], (), one('S', 'A', "T'", 'T', 'B')),                             # an octave clef is a treble clef
    ([G, G, T8, F, F], {3}, one('S', 'A', 'T', 'B', 'B')),                              # printed 1 and 2
    ([G, G, G, G, T8, T8, F, F], {0, 2, 4, 6}, one('S', 'S', 'A', 'A', 'T', 'T', 'B', 'B')),
    ([G, G, G, T8, F], {0}, one('S', 'S', 'A', 'T', 'B')), ([G, G, G, T8, F], {1}, one('S', 'A', 'A', 'T', 'B')),
    ([G, G, G, G, T8, F], {1}, one("S'", 'S', 'S', 'A', 'T', 'B')),                     # a soloist, and a voice in two
    ([G, G, G, T8, F], {3}, one("S'", 'S', 'A', 'T', 'B')),                             # numbers on staves of two clefs say nothing here
    ([G, G, G, T8, F], None, one('S', 'S', 'A', 'T', 'B'))])                            # the rule switched off: as before
def test_the_names_of_the_staves(clefs, numbered, want):
    assert V.spread(['S', 'A', 'T', 'B'], clefs, numbered) == want


def test_a_name_that_is_taken_is_not_given_again():
    assert V.spread(['S', "S'", 'A', 'T', 'B'], [G, G, G, G, T8, F]) == one("S''", 'S', "S'", 'A', 'T', 'B')


def test_pairs_are_made_only_where_every_voice_still_has_a_staff():
    assert V.left_over(['A1', 'A2'], [0, 1, 2], {0}, False, ['A1', 'A2']) == one('A1', 'A1', 'A2')
    assert V.left_over(['A1', 'A2', 'A3'], [0, 1, 2, 3], {0, 2}, False, ['A1', 'A2', 'A3']) == one("A1'", 'A1', 'A2', 'A3')


def test_fewer_staves_than_voices_and_a_clef_nobody_sings_in_are_as_before():
    assert V.spread(['S', 'A', 'T', 'B'], [G, F]) == [['S', 'A'], ['T', 'B']] and V.spread(['S', 'A'], [G, G, F]) == [['S'], ['A'], []]


# ---- the numbers on the page
@pytest.mark.parametrize('text, part', [('1', 1), ('2', 2), ('I', 1), ('II', 2), ('1.', 1), (' 2 ', 2), ('|1', 1), ('', None), ('S1', None), ('12', None), ('3', None), ('III', None), ('l', None), ('5 3:', None), ('B. 1', None)])
def test_a_number_alone_is_the_number_of_a_part(text, part):
    assert V.part_number(text) == part


def staff(k, **kw):
    return dict(top=100 * k, bottom=100 * k + 40, spacing=10, x0=100, x1=900, clef=kw.pop('clef', G), kind='single', bars=[dict(status='missing', events=[])] * 2, **kw)


def fused(*systems):
    return dict(systems=[dict(page=1, system=i, ncol=2, extents=[[100, 500], [500, 900]], staves=[staff(k, clef=c) for k, c in enumerate(cs)]) for i, cs in enumerate(systems)])


def read(clefs, labels=(), parts={}, lyrics=5):
    return dict(tempo=[], text_above='', staves=[dict(lyrics=lyrics, label=(list(labels) + [''] * 9)[k], clef=c, kind='single', ink=0, lyric_x=[], **({'part': parts[k]} if k in parts else {})) for k, c in enumerate(clefs)])


FIVE = [G, G, T8, F, F]


def names(*reads):
    rows, seen, flags = V.assign(fused(*[[s['clef'] for s in r['staves']] for r in reads]), list(reads)); return [['+'.join(x['voices']) for x in r] for r in rows], seen, flags


FIRST = read(SATB, ['S', 'A', 'T', 'B'])


def test_a_system_with_a_staff_left_over_says_so():
    rows, seen, flags = names(FIRST, read(FIVE)); assert rows[1] == ['S', 'A', 'T', 'B', "B'"] and seen[-1] == "B'"
    assert flags[-1]['uncertain'] and "More staves than voices to sing them: B' is only a name for a staff left over" in flags[-1]['note']


def test_the_numbers_make_two_staves_one_voice_and_hold_for_systems_like_it():
    rows, seen, flags = names(FIRST, read(FIVE, parts={3: 1, 4: 2}), read(FIVE), read([G, G, G, T8, F]))
    assert rows[1] == rows[2] == ['S', 'A', 'T', 'B', 'B'] and rows[3] == ["S'", 'S', 'A', 'T', 'B'] and 'left over' not in flags[0]['note']


@pytest.mark.parametrize('parts', [{3: 1}, {4: 2}, {3: 2, 4: 1}, {3: 1, 4: 1}, {2: 1, 4: 2}])
def test_other_numbers_are_none(parts):
    assert names(FIRST, read(FIVE, parts=parts))[0][1] == ['S', 'A', 'T', 'B', "B'"]


def test_a_system_with_another_number_of_staves_is_not_like_it():
    more = read(FIVE + [['percussion', 0, 0]]); assert names(FIRST, read(FIVE, parts={3: 1, 4: 2}), more)[0][2][:5] == ['S', 'A', 'T', 'B', "B'"]


def test_staves_that_do_not_stand_together_are_none():
    r = read(FIVE + [F], parts={3: 1, 5: 2}); r['staves'][4]['clef'] = ['percussion', 0, 0]          # an instrument between them
    assert names(FIRST, r)[0][1] == ['S', 'A', 'T', 'B', '', "B'"]


def test_switched_off_it_is_as_before(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'voice-on-two-staves'}); rows, _, flags = names(FIRST, read(FIVE)); assert rows[1] == ['S', 'A', 'T', 'B', 'B'] and 'left over' not in flags[-1]['note']


@pytest.mark.parametrize('page, margin, want', [('', '1', dict(part=1)), ('II', '', dict(part=2)), ('', 'S', {}), ('', '', {}), ('', None, {})])
def test_the_number_is_read_with_the_page_or_in_the_margin_alone(tmp_path, monkeypatch, page, margin, want):
    import cv2, json
    (tmp_path / 'work' / 'pages').mkdir(parents=True); cv2.imwrite(str(tmp_path / 'work' / 'pages' / 'p-001.png'), np.full((300, 1000), 255, 'uint8'))
    (tmp_path / 'job.json').write_text(json.dumps(dict(name='x', pdf='x.pdf', work='work')))
    monkeypatch.setattr(V, 'ocr_words', lambda *a, **k: [(page, 90.0, 60, 110, 80, 130)] if page else []); monkeypatch.setattr(V, 'margin_name', lambda *a, **k: margin)
    f = fused([G, G]); f['systems'][0]['staves'] = f['systems'][0]['staves'][1:]
    info, _ = V.analyse(str(tmp_path / 'job.json'), f); r = info[0]['staves'][0]
    assert {k: r[k] for k in ('part',) if k in r} == want and r['label'] == ('S' if margin == 'S' else page)


# ---- the questions
NOTE = [dict(onset='0', dur='1', rest=False, pitches=[60], tie=[])]


def asked(*systems, sounds=()):
    """systems: (clefs, words under each staff)"""
    f = fused(*[c for c, _ in systems]); vs = []
    for i, (c, w) in enumerate(systems):
        r = read(c)
        for x, n in zip(r['staves'], w):
            x['lyrics'] = n
        vs.append(dict(page=1, system=i, staves=[dict(role='voice', voices=[v]) for v in 'SATBXY'[:len(c)]], evidence=r))
        for k in range(len(c)):
            f['systems'][i]['staves'][k]['bars'] = [dict(status='agree', events=NOTE if (i, k) in sounds else [])] * 2
    v = dict(voices=list('SAT'), systems=vs, flags=[dict(system=i, page=1, uncertain=True, note='assumed') for i in range(len(systems))], tempos=[])
    return [q for q in questions.find(f, v, {}) if q['kind'] == 'layout'], v


def test_systems_with_other_clefs_are_asked_about_by_themselves():
    qs, v = asked(([G, G], (3, 3)), ([G, F], (3, 3)), ([G, G], (3, 3))); assert [q['systems'] for q in qs] == [2, 1] and [q['here'] for q in qs] == [['p1 s1', 'p1 s3'], ['p1 s2']]
    text = questions.advice(qs[0], v['systems'][0], questions.layout_ids(v)[0])[0]
    assert '(the same in 2 systems)' in qs[0]['note'] and 'by its place: L1 p1 s1, L1 p1 s3. Other systems of this layout have other clefs' in text and 'for all systems' not in text


def test_a_clef_not_read_fits_any_and_the_same_clefs_are_one_question():
    qs, _ = asked(([G, G], (3, 3)), ([None, G], (3, 3)), ([G, G], (3, 3))); assert len(qs) == 1 and qs[0]['systems'] == 3 and 'here' not in qs[0]
    text = questions.advice(qs[0], None, {})[0]; assert 'for all systems of the layout' in text and 'no words' not in text


def test_staves_with_notes_and_no_words_are_named():
    qs, _ = asked(([G, G], (3, 0)), ([G, G], (0, 0)), sounds={(0, 0), (0, 1), (1, 1)}); assert qs[0]['silent'] == ['p1 s1 staff 2', 'p1 s2 staff 2']
    assert 'Notes and no words were read on: p1 s1 staff 2, p1 s2 staff 2. Look whether these are staves of a voice.' in questions.advice(qs[0], None, {})[0]
    assert 'silent' not in asked(([G, G], (3, 0)))[0][0] and 'silent' not in asked(([G, G], (3, 1)), sounds={(0, 0), (0, 1)})[0][0]


def test_a_staff_that_is_no_voice_is_not_named():
    f = fused([G, G]); r = read([G, G], lyrics=0)
    for st in f['systems'][0]['staves']:
        st['bars'] = [dict(status='agree', events=NOTE)] * 2
    assert questions.silent_staves(f['systems'][0], dict(evidence=r, staves=[dict(role='voice'), dict(role='keyboard')])) == [0]
