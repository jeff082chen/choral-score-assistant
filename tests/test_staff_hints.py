"""What the page says elsewhere about a staff nobody is named for (staff_hints.py): said under the question, and nothing is changed on its account."""
import os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import questions, rules, staff_hints as H  # noqa: E402
from test_names_asked import said as answered  # noqa: E402


def piece(*rows):
    """systems, two a page: (the names from the top, the words over the top staff, {staff: what is beside it})"""
    out = []
    for i, (names, above, beside) in enumerate(rows):
        staves = [questions.role_of(n) for n in names.split()]
        out.append(dict(page=i // 2 + 1, system=i % 2, staves=staves, evidence=dict(text_above=above, staves=[dict(label=beside.get(k, '')) for k in range(len(staves))])))
    return out


def told(systems, layout):
    mine = [i for i, s in enumerate(systems) if questions.layout_key(s['staves']) == questions.layout_key([questions.role_of(n) for n in layout.split()])]
    return H.lines(dict(rows=systems[mine[0]]['staves'], at=mine, hints=H.hints(systems, questions.numbers_down(systems), mine)), 'L2')


def one(names, above='', beside=None):
    return told(piece((names, above, beside or {})), names)


@pytest.mark.parametrize('above, name', [
    ('Solo 5 P', 'Solo'), ('mf Soloist or 4 Sopranos', 'Solo'), ('SOLI', 'Solo'), ('Opt Solo or Small Group >', 'Solo'), ('60 Descant S', 'Descant'), ('small group', 'Small Group'),
    ('獨唱', 'Solo'), ('女高音領唱', 'Solo'), ('领唱', 'Solo'), ('(独唱)', 'Solo'), ('ソプラノソロ', 'Solo')])
def test_words_over_the_top_staff_are_told_as_they_were_read(above, name):
    got, = one('S A T+B', above)
    assert f'page 1 system 1 "{above}"' in got and got.endswith(f'If it is a line of its own' + f': staff 1 is {name}.')


@pytest.mark.parametrize('above', ['', 'Solomon', 'absolo', 'isolierte', 'console', 'Andante', 'tutti'])
def test_other_words_are_not(above):
    assert one('S A T+B', above) == []


def test_a_long_line_is_cut_and_its_quotes_cannot_be_taken_for_the_ends():
    got, = one('S A', 'x' * 50 + ' "Solo" `S` ' + 'y' * 60); assert "'Solo' 'S'" in got and '`' not in got and got.count('"') == 2 and got.count('...') == 2


@pytest.mark.parametrize('names', ['Solo S A', 'S-solo S A', 'piano piano', 'instrument S A'])
def test_nothing_is_said_where_the_top_staff_has_the_name_or_is_no_voice(names):
    assert one(names, 'Solo') == []


def test_only_the_systems_of_the_layout_are_named():
    got, = told(piece(('S A T', '', {}), ('S A T', 'Solo', {}), ('S A', 'Solo', {}), ('S A T', '3 solo', {})), 'S A T')
    assert 'page 1 system 2 "Solo"; page 2 system 2 "3 solo".' in got and 'page 2 system 1' not in got


def test_the_solo_of_an_earlier_system_with_as_many_voices_is_told():
    s = piece(('instrument S-solo S A', '', {}), ('S S A', '', {}), ('S A', '', {}), ('S S A', '', {}))
    got, = told(s, 'S S A')
    assert 'the place of staff 1 is S Solo (page 1 system 1, before page 1 system 2; page 1 system 1, before page 2 system 2)' in got and got.endswith(': staff 1 is S Solo.')


def test_the_staff_is_counted_among_all_and_only_the_last_such_system_counts():
    got, = told(piece(('S-solo S', '', {}), ('piano S S', '', {})), 'piano S S'); assert 'staff 2 is S Solo' in got and 'place of staff 2' in got
    assert told(piece(('S-solo S A', '', {}), ('S A T', '', {}), ('S S A', '', {})), 'S S A') == []          # the last one has none
    assert told(piece(('S-solo S', '', {}), ('S S A', '', {})), 'S S A') == []                                 # not as many voices
    assert told(piece(('S-solo S', '', {}), ('S-solo S piano', '', {})), 'S-solo S piano') == []               # it has the name
    assert told(piece(('S-solo+S A', '', {}), ('S A', '', {})), 'S A') == []                                   # no staff of its own


@pytest.mark.parametrize('beside, seen', [('D', True), ('D.', True), ('d', False), ('Db', False), ('D S', False), ('', False)])
def test_a_d_alone_can_be_a_descant(beside, seen):
    got = one('S A T+B', beside={0: beside})
    assert got == (['Beside staff 1 a "D" alone is read (page 1: 1). It can stand for Descant, a line of its own above the sopranos. If it does: staff 1 is Descant.'] if seen else [])


def test_a_d_beside_the_piano_is_no_voice():
    assert one('S piano piano', beside={1: 'D'}) == []


def test_a_voice_put_on_a_shared_staff_because_other_systems_have_one_more():
    s = piece(("S' S+A T+B piano", 'Soloist', {}), ("S'+S+A T+B piano", '', {}), ("S' S+A T+B piano", '', {}))
    got, = told(s, "S'+S+A T+B piano")
    assert "there S' has a staff of its own (page 1: 1; page 2: 1); read above that staff: page 1 system 1 \"Soloist\"." in got
    assert "Without an answer the file of S' gets the notes of staff 1 of this layout as well. If S' does not sing here: staff 1 is S+A." in got


@pytest.mark.parametrize('other, here', [('S A T', 'S+A T'), ("S' S A T", "S'+S+A T"), ("S' S+A T B", "S'+S+A T+B+Bar"), ("S' S+A+T B", "S'+S+A T+B")])
def test_voices_that_only_share_a_staff_here_are_not_such_a_case(other, here):
    assert told(piece((other, '', {}), (here, '', {})), here) == []


def test_words_that_stand_over_another_staff_are_not_said_to_be_over_that_one():
    s = piece(("T S' S+A", 'Solo', {}), ("T S'+S+A", '', {})); got, = told(s, "T S'+S+A"); assert 'read above' not in got and 'staff 2 is S+A' in got


@pytest.mark.parametrize('rule, systems, layout', [
    ('solo-printed-over', [('S A', 'Solo', {})], 'S A'), ('descant-letter', [('S A', '', {0: 'D'})], 'S A'),
    ('solo-before', [('S-solo S', '', {}), ('S A', '', {})], 'S A'), ('staff-more-elsewhere', [("S' S+A", '', {}), ("S'+S+A", '', {})], "S'+S+A")])
def test_each_is_a_rule_of_its_own(rule, systems, layout, monkeypatch):
    assert len(told(piece(*systems), layout)) == 1; monkeypatch.setattr(rules, 'SKIP', {rule}); assert told(piece(*systems), layout) == []


def test_a_system_without_evidence_says_nothing():
    s = piece(('S A', '', {})); del s[0]['evidence']; assert told(s, 'S A') == []


def test_the_question_carries_them_and_the_line_can_be_given_as_the_answer(tmp_path, monkeypatch):
    import json
    from test_names_asked import asked, flag, piece as job
    job(tmp_path, rows=(('S', 'A', 'T'), ('S', 'A', 'T', 'B')), flags=[flag(uncertain=True)])
    p = tmp_path / 'work' / 'voices.json'; v = json.loads(p.read_text()); before = json.dumps(v['systems'][0]['staves']); v['systems'][0]['evidence']['text_above'] = 'Solo'
    q, = [q for q in questions.find(json.loads((tmp_path / 'work' / 'fused.json').read_text()), v, {}) if q.get('rows')]
    got = questions.asked_as(q, None, {q['layout']: 'L1'}); line = 'L1: 1=Solo, 2=?, 3=?'; assert got['lines'] == ['L1: 1=?, 2=?, 3=?']
    assert got['copy'] == [] and any('staff 1 is Solo' in x for x in got['here']) and json.dumps(v['systems'][0]['staves']) == before
    a = answered(tmp_path, monkeypatch, line); assert next(iter(a['systems'].values()))['staves'][0] == 'Solo'


def test_the_words_are_the_registered_ones():
    of = {k: v for (r, k), v in rules.WORDS.items() if r == 'solo-printed-over'}; assert set(of) == {'Solo', 'Descant', 'Small Group'}
    assert all(H.words_over(dict(evidence=dict(text_above=w)))[1] == k for k, ws in of.items() for w in ws)


# ---- a brace at two staves, a percussion clef in other systems
def seen(systems, i, k, **more):
    systems[i]['evidence']['staves'][k].update(more); return systems


def test_a_brace_passed_over_for_the_words_under_it_is_told():
    s = seen(piece(('T S+A B', '', {}), ('T S+A B', '', {})), 1, 1, braced=True)
    got, = told(s, 'T S+A B'); assert 'a brace joins staves 2 and 3, as at a piano (page 1: 2).' in got and got.endswith('If they are the piano: staff 2 is piano, staff 3 is piano (in L2 p1 s2 alone).')
    s[0]['evidence']['staves'][1]['braced'] = True; got, = told(s, 'T S+A B'); assert '(page 1: 1, 2)' in got and got.endswith('staff 2 is piano, staff 3 is piano.')
    assert 'staff 1 is piano, staff 2 is piano.' in told(seen(piece(('S A', '', {})), 0, 0, braced=True), 'S A')[0]
    assert told(seen(piece(('S piano piano', '', {})), 0, 1, braced=True), 'S piano piano') == []


def test_a_percussion_clef_on_that_staff_in_other_systems_is_told():
    drum = ['percussion', 2, 0]
    got, = told(seen(piece(('instrument S A', '', {}), ('S S A', '', {})), 0, 0, clef=drum), 'S S A')
    assert 'staff 1 has a percussion clef (page 1: 1).' in got and got.endswith(': staff 1 is percussion.')
    got, = told(seen(piece(('instrument S A', '', {}), ('S S A', '', {}), ('S S A', '', {})), 0, 0, clef=drum), 'S S A')          # one of several may be it: no line that would name them all
    assert '`' not in got and got.endswith('in one of the systems here, answer for that system alone, as said at the end, with 1=percussion.')
    assert told(seen(piece(('instrument S A', '', {}), ('S S A', '', {})), 0, 0, clef=['G', 2, 0]), 'S S A') == []
    assert told(seen(piece(('instrument S A B', '', {}), ('S S A', '', {})), 0, 0, clef=drum), 'S S A') == []       # another number of staves
    assert told(seen(piece(('instrument S A', '', {}), ('instrument S A', '', {})), 0, 0, clef=drum), 'instrument S A') == []


@pytest.mark.parametrize('rule, systems, layout', [
    ('brace-with-words', lambda: seen(piece(('S A', '', {})), 0, 0, braced=True), 'S A'),
    ('percussion-elsewhere', lambda: seen(piece(('instrument S', '', {}), ('S S', '', {})), 0, 0, clef=['percussion', 2, 0]), 'S S')])
def test_both_are_rules_of_their_own(rule, systems, layout, monkeypatch):
    assert len(told(systems(), layout)) == 1; monkeypatch.setattr(rules, 'SKIP', {rule}); assert told(systems(), layout) == []


def test_the_line_is_filled_in_only_where_the_hints_agree():
    q = lambda *h: dict(hints=[list(x) for x in h])
    assert H.names_of(q()) is None and H.names_of(q(('said', {}))) is None
    assert H.names_of(q(('a', {0: 'Solo'}), ('b', {}), ('c', {0: 'Solo', 1: 'A'}))) == ('', {0: 'Solo', 1: 'A'})
    assert H.names_of(q(('a', {0: 'Solo'}), ('b', {0: 'Descant'}))) is None                           # two names for one staff
    assert H.names_of(q(('a', {0: 'Solo'}), ('b', {1: 'piano'}, ' p1 s2'))) is None                   # not for the same systems
    assert H.names_of(q(('b', {1: 'piano'}, ' p1 s2'))) == (' p1 s2', {1: 'piano'})


def test_a_solo_guessed_from_the_words_over_a_staff_is_in_no_line_to_copy():
    """the words may stand for a few bars alone (scores 048: the tenors, "Solo opt."), also where the other staves are named by something surer"""
    q = dict(kind='layout', layout='v:S v:A', systems=1, asked_for='count', note='x', rows=[dict(clef=None, label='', taken=n) for n in 'SA'], at=[[1, 1]])
    s = [dict(page=1, staves=[dict(role='voice', voices=['S']), dict(role='voice', voices=['A'])], evidence=dict(text_above='Solo'))]
    over, = H.hints(s, [1], [0]); sure = ['A brace. If so', {1: 'piano'}, '']
    for hints in ([over, sure], [sure, over]):
        got = questions.asked_as(dict(q, hints=hints), None, {'v:S v:A': 'L1'}); assert got['copy'] == [] and any('staff 1 is Solo' in x for x in got['here'])
    assert questions.asked_as(dict(q, hints=[['x', {0: 'piano'}, ''], sure]), None, {'v:S v:A': 'L1'})['copy'] == ['L1: 1=piano, 2=piano']
    one = [dict(s[0], staves=s[0]['staves'][:1])]; assert H.names_of(dict(hints=H.hints(one, [1], [0]))) is None
