"""A bar whose fermatas Audiveris alone read is not held and is pointed out; what the user says of fermatas is carried out and told (fermata.py)."""
import copy, json, os, sys
from fractions import Fraction as F
import pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, answer_form, export, fermata as M, places, questions, rules  # noqa: E402


def ev(on, f=False, dur=1):
    return dict(onset=str(on), dur=str(dur), rest=False, pitches=[['C', 0, 4]], ties=[False], fermata=f)


def bar(adopted=(), a=(), h=()):
    """four quarter notes; the beats (from 0) with a fermata as adopted (a dict: its value), as Audiveris and as homr read them"""
    val = adopted if isinstance(adopted, dict) else dict.fromkeys(adopted, True)
    return dict(events=[ev(i, val.get(i, False)) for i in range(4)], a=[ev(i, i in a) for i in range(4)], h=[ev(i, i in h) for i in range(4)], status='agree', source='homr')


def piece(*rows):
    """one system; rows: the bars of each staff"""
    n = len(rows[0]); s = dict(page=3, system=0, ncol=n, lengths=['4'] * n, staves=[dict(bars=list(r), top=100 * k, bottom=100 * k + 40) for k, r in enumerate(rows)])
    return [s], dict(voices=['S', 'A'], systems=[dict(staves=[dict(role='voice', voices=[v]) for v in 'SATB'[:len(rows)]])])


def marks(systems):
    return [[[i for i, e in enumerate(b['events']) if e['fermata']] for b in st['bars']] for st in systems[0]['staves']]


def test_only_a_bar_with_no_other_source_on_any_staff_is_left():
    s, v = piece([bar([2], a=[2]), bar([2], a=[2]), bar([2], a=[2]), bar([2], a=[2]), bar({2: 'seen'}, a=[2]), bar([1], h=[1])],
                 [bar([0], a=[0]), bar([2], h=[2]), bar([2], a=[2], h=[2]), bar({2: 'seen'}), bar(), bar()])
    was = marks(s); assert M.alone(s) == 1
    assert marks(s) == [[[], *was[0][1:]], [[], *was[1][1:]]]
    assert s[0]['fermatas_left'] == [dict(col=0, staff=0, onset='2'), dict(col=0, staff=1, onset='0')]
    q, = M.asked(s, v, None); assert rules.informs(q) and (q['page'], q['bar']) == (3, 1) and 'bar 1, beat 1 on staff 2 (A); beat 3 on staff 1 (S).' in q['note']
    assert M.asked(s, v, {'p3.s0.b0': [dict(has=False)]}) == []


def test_a_fermata_no_engine_has_at_that_moment_stays():
    """one whose note was moved by a rule: nothing says that Audiveris alone read it"""
    s, _ = piece([bar([3], a=[2])]); assert M.alone(s) == 0 and marks(s) == [[[3]]] and 'fermatas_left' not in s[0]


@pytest.mark.parametrize('off', ['fermata-alone-told'])
def test_the_notice_can_be_switched_off(monkeypatch, off):
    s, v = piece([bar([2], a=[2])]); M.alone(s); assert M.asked(s, v, None); monkeypatch.setattr(rules, 'SKIP', {off}); assert M.asked(s, v, None) == []


def said(text, s, v, out=None):
    out = {} if out is None else out; asks, rest = M.take(text); told, bad = M.put(asks, s, v, out, answer.staff_name); return told, bad, rest.strip(), out


FORMS = {'bar 2 has no fermata': [dict(has=False)], '第 2 小節沒有延長記號': [dict(has=False)], '第2小節沒延長符號': [dict(has=False)],
         'bar 2 beat 3 has a fermata': [dict(has=True, onset='2')], 'bar 2 has a fermata on beat 3': [dict(has=True, onset='2')], 'Bar 2, on beat 3 has a fermata': [dict(has=True, onset='2')], '第 2 小節第 3 拍有延長記號': [dict(has=True, onset='2')], '第2小節的第3拍有延長記號': [dict(has=True, onset='2')],
         'bar 2 beat 3 A has a fermata': [dict(has=True, onset='2', staves=[1], voices=['A'])], '第 2 小節第 3 拍 A 有延長記號': [dict(has=True, onset='2', staves=[1], voices=['A'])], 'bar 2 beat 3 S and A have a fermata': [dict(has=True, onset='2', staves=[0, 1], voices=['S', 'A'])],
         'bar 2 A has no fermata': [dict(has=False, staves=[1], voices=['A'])], 'bar 2 beat 3 has no fermata': [dict(has=False, onset='2')], '第 2 小節第 3 拍沒有延長記號': [dict(has=False, onset='2')],
         'bar 2 has no fermata\nbar 2 beat 3 has a fermata': [dict(has=False), dict(has=True, onset='2')], 'bar 2 beat 3 has a fermata\nbar 2 has no fermata': [dict(has=False), dict(has=True, onset='2')]}


@pytest.mark.parametrize('text', FORMS)
def test_what_is_kept_of_each_form(text):
    s, v = piece([bar(), bar([1], h=[1])], [bar(), bar()]); told, bad, rest, out = said(text, s, v)
    assert not bad and not rest and told and out == dict(fermatas={'p3.s0.b1': FORMS[text]}) and answer_form.FORMS['fermatas'][1]('p3.s0.b1', FORMS[text])


@pytest.mark.parametrize('text, why', [('bar 9 has no fermata', 'no such bar in this piece (it has 2 bars'), ('bar 2 has a fermata', 'please say on which beat'), ('bar 2 beat 2.5 has a fermata', 'begins on beat 2.5. In this bar they begin on beat 1, 2, 3, 4'),
                                       ('bar 2 beat 3 T has a fermata', 'no staff holds T there. The staves are, from the top: S, A'), ('bar 2 fermatas as read', 'nothing to take back'), ('bar 2 beat 1 has a fermata on beat 3', 'one beat at a time')])
def test_what_cannot_be_done_is_told_and_not_kept(text, why):
    s, v = piece([bar(), bar()], [bar(), bar()]); told, bad, rest, out = said(text, s, v); assert not told and not rest and out == {} and why in bad[0]


def test_not_beside_a_new_length_of_the_bar():
    s, v = piece([bar()]); assert 'Say the length of the bar first' in said('bar 1 beat 3 has a fermata', s, v, dict(lengths={'p3.s0.b0': 3}))[1][0]
    assert not said('bar 1 beat 3 has a fermata', s, v, dict(lengths={'p3.s0.b0': 4}))[1]


@pytest.mark.parametrize('text, want', [('bar 1 has no fermata', [[], []]), ('bar 1 beat 1 has no fermata', [[2], []]), ('bar 1 beat 4 has a fermata', [[0, 2, 3], [0, 3]]), ('bar 1 beat 4 A has a fermata', [[0, 2], [0, 3]]), ('bar 1 S has no fermata', [[], [0]]),
                                        ('bar 1 has no fermata; bar 1 beat 2 has a fermata', [[1], [1]])])
def test_what_is_said_is_carried_out(text, want):
    s, v = piece([bar({0: 'seen', 2: True}, h=[2])], [bar([0], a=[0])]); out = said(text, s, v)[3]; assert M.answered(s, out['fermatas']) == 1 and marks(s) == [[x] for x in want]


def test_a_bar_that_was_left_is_held_where_the_user_says_so_and_back():
    s, v = piece([bar([2], a=[2])], [bar([0], a=[0])]); M.alone(s); now = copy.deepcopy(s); out = said('bar 1 beat 3 has a fermata', s, v)[3]
    M.answered(s, out['fermatas']); assert marks(s) == [[[2]], [[]]] and M.asked(s, v, out['fermatas']) == []          # it was read on the upper staff only
    text = '\n'.join(M.reported(s, v, out['fermatas'])); assert '- bar 1 (page 3): beat 3 on staff 1 (S) (with your answer)' in text and 'not used' not in text
    told, bad, _, out = said('bar 1 fermatas as read', now, v, out); assert told and not bad and out == {} and M.asked(now, v, None)
    text = '\n'.join(M.reported(now, v, None)); assert 'read by one program only and not used' in text and '- bar 1 (page 3): beat 1 on staff 2 (A); beat 3 on staff 1 (S)' in text and 'slow down at these' not in text


def test_the_report_says_what_an_answer_no_longer_does():
    s, v = piece([bar([1], h=[1]), bar()]); given = {'p3.s0.b0': [dict(has=True, onset='1/2')], 'p3.s0.b1': [dict(has=False)]}
    M.answered(s, given); text = '\n'.join(M.reported(s, v, given)); assert '- bar 1 (page 3): your answer names beat 1.5, and no note or rest begins there now.' in text and '- bar 2 (page 3): none, by your answer' in text
    assert M.reported(piece([bar()])[0], v, None) == []


def test_the_answer_goes_by_its_place_like_the_others():
    was = dict(fermatas={'p3.s0.b1': [dict(has=False)]}); assert 'fermatas p3.s0.b1' in places.entries(was) and places.without(was, ['fermatas p3.s0.b1'])['fermatas'] == {}
    told = places.told('fermatas p3.s0.b1', [dict(has=False)], ['p3.s0.b1'], 'gone'); assert told == 'the fermatas of a bar, page 3 system 1 bar 2 - gone'


@pytest.mark.parametrize('v', [[dict(has=True)], [dict(has=1)], [dict(has=True, onset='x')], [dict(has=False, staves=['S'])], dict(has=False), [dict(has=False, beat=2)], [dict(has=True, onset='2', note='C')], [dict(has=True, onset='2', note='S')]])
def test_what_is_in_no_form_is_not_read(v):
    assert not answer_form.FORMS['fermatas'][1]('p3.s0.b1', v)


def test_the_notice_shows_no_line_to_copy():
    from said import stand_in
    assert stand_in('bar 2 has a fermata on beat M') == 'M' == stand_in('bar 2 beat M has a fermata') and stand_in('bar 12 beat 2.5 B insert E4') is None and questions.IN_LETTERS['fermata-alone-told'] == M.HOW


def test_a_voice_that_begins_nothing_there_is_told():
    s, v = piece([bar()], [bar()]); s[0]['staves'][1]['bars'][0]['events'] = [ev(0, dur=4)]
    assert 'bar 1: no note or rest of A begins on beat 3. In this bar they begin on beat 1, 2, 3, 4' in said('bar 1 beat 3 A has a fermata', s, v)[1][0] and not said('bar 1 beat 3 S has a fermata', s, v)[1]


def test_what_was_said_before_gives_way():
    s, v = piece([bar()]); out = {}
    for text, want in [('bar 1 beat 3 has a fermata', [dict(has=True, onset='2')]), ('bar 1 beat 3 has a fermata', [dict(has=True, onset='2')]), ('bar 1 beat 3 has no fermata', [dict(has=False, onset='2')]),
                       ('bar 1 beat 1 has a fermata', [dict(has=False, onset='2'), dict(has=True, onset='0')]), ('bar 1 has no fermata', [dict(has=False)])]:
        said(text, s, v, out); assert out['fermatas']['p3.s0.b0'] == want


def test_a_bar_of_rest_put_in_by_an_answer_has_no_fermata():
    s, v = piece([bar(), bar()]); s[0]['rests'] = {1: dict(before=2)}
    told, bad, _, out = said('bar 2 has no fermata', s, v); assert not told and out == {} and 'bar 2 is itself a bar of rest an answer put in' in bad[0]
    assert said('bar 4 has no fermata', s, v)[3] == dict(fermatas={'p3.s0.b1': [dict(has=False)]})


def test_the_fusion_does_both_last_and_each_can_be_switched_off(tmp_path, monkeypatch):
    import fuse
    given = dict(fermatas={'p3.s0.b1': [dict(has=True, onset='3')], 'p9.s0.b0': [dict(has=True, onset='0')]}); new = lambda: piece([bar([2], a=[2]), bar()])[0]
    here = {'p3.s0': None}
    seen = []; monkeypatch.setattr(places, 'in_force', lambda a, work, now=None: (seen.append((work, now)), (dict(fermatas={'p3.s0.b1': a['fermatas']['p3.s0.b1']}), {}))[1])
    s = new(); done = fuse.fermatas_last(s, given, str(tmp_path), here); assert marks(s) == [[[], [3]]] and sorted(done.values()) == [1, 1] and seen == [(str(tmp_path), here)]
    monkeypatch.setattr(rules, 'SKIP', {'fermata-alone'}); s = new(); fuse.fermatas_last(s, given, str(tmp_path), here); assert marks(s) == [[[2], [3]]]
    monkeypatch.setattr(rules, 'SKIP', {'fermata-answered'}); s = new(); fuse.fermatas_last(s, given, str(tmp_path), here); assert marks(s) == [[[], []]]


def whole(f=True):
    return dict(events=[dict(onset='0', dur='4', rest=True, whole_rest=True, pitches=[], ties=[], fermata=f)], a=None, h=None, status='agree', source='homr')


def holds(s, c=0):
    return sorted({(str(e['onset']), k) for k, e in M.holding(s[0], c)})


def test_over_a_rest_of_the_whole_bar_a_fermata_says_no_beat(monkeypatch):
    s, v = piece([bar({2: True}), bar({0: True}), bar(), bar({0: True, 3: True})], [whole(), whole(), whole(), whole()])
    assert [holds(s, c) for c in range(4)] == [[('2', 0)], [('0', 0), ('0', 1)], [('0', 1)], [('0', 0), ('0', 1), ('3', 0)]]
    text = '\n'.join(M.reported(s, v, None)); assert '- bar 1 (page 3): beat 3 on staff 1 (S)\n' in text and '- bar 3 (page 3): beat 1 on staff 2 (A)' in text
    monkeypatch.setattr(rules, 'SKIP', {'fermata-whole-rest'}); assert holds(s) == [('0', 1), ('2', 0)]


def test_what_the_user_says_of_a_rest_of_the_whole_bar_stays():
    s, v = piece([bar({2: True})], [whole(False)]); out = said('bar 1 beat 1 A has a fermata', s, v)[3]; M.answered(s, out['fermatas']); assert holds(s) == [('0', 1), ('2', 0)]
    s, v = piece([bar({2: True})], [whole()]); out = said('bar 1 beat 3 has a fermata', s, v)[3]; M.answered(s, out['fermatas']); assert holds(s) == [('2', 0)]


def two(low=True, high=False):
    """a bar whose first quarter note stands beside a rest of the whole bar, as a staff of two voices has it"""
    rest = lambda f: dict(onset='0', dur='4', rest=True, whole_rest=True, pitches=[], ties=[], fermata=f)
    return dict(events=[ev(0, high), rest(low)], a=[ev(0, high), rest(low)], h=[ev(0), rest(False)], status='agree', source='audiveris')


def on(s):
    return {(k, i): e['fermata'] for k, st in enumerate(s[0]['staves']) for i, e in enumerate(st['bars'][0]['events']) if e['fermata']}


REST = 'the rest of the whole bar'; ONE_OF = 'More than one note or rest begins there.'


@pytest.mark.parametrize('left', [True, False])
@pytest.mark.parametrize('text, want, slow, told', [
    ('bar 1 beat 1 A has a fermata', {(1, 1): 'said'}, [(0, 4)], ['It is on staff 2 (A): ' + REST + '. The files are slow from beat 1 to the end of the bar.', ONE_OF]),
    ('bar 1 beat 1 has a fermata', {(1, 1): 'said'}, [(0, 4)], ['It is on staff 2 (A): ' + REST + '.', ONE_OF]),          # not on the first beat S sings
    ('bar 1 beat 1 S has a fermata', {(0, 0): True}, [(0, 1)], ['It is on staff 1 (S): C4. The files are slow from beat 1 to beat 2']),          # none was read there
    ('bar 1 beat 1 A C4 has a fermata', {(1, 0): True}, [(0, 1)], ['a fermata of A on C4: ', 'It is on staff 2 (A): C4.']),
    ('bar 1 beat 1 A rest has a fermata', {(1, 1): 'said'}, [(0, 4)], ['a fermata of A on the rest: ']), ('第 1 小節第 1 拍 A 休止有延長記號', {(1, 1): 'said'}, [(0, 4)], ['a fermata of A on the rest: ']),
    ('bar 1 beat 1 C4 has a fermata', {(0, 0): True, (1, 0): True}, [(0, 1)], ['It is on staff 1 (S): C4; staff 2 (A): C4.'])])
def test_a_fermata_goes_back_on_what_it_was_read_on(left, text, want, slow, told):
    """070: over a rest of the whole bar beside a first note: said to be there, it was put on both, and the files were slow for the first beat only"""
    s, v = piece([bar()], [two()])
    if left:
        assert M.alone(s) == 1 and s[0]['fermatas_left'] == [dict(col=0, staff=1, onset='0', notes=[1])] and not on(s)
    was = copy.deepcopy(s); reply, bad, rest, out = said(text, s, v); assert not bad and not rest and answer_form.FORMS['fermatas'][1]('p3.s0.b0', out['fermatas']['p3.s0.b0'])
    M.answered(s, out['fermatas']); assert on(s) == (want if left else {(1, 1): True, **want}) and (M.slow(s[0], 0) == slow or not left)
    assert not left or all(x in reply[0] for x in told), reply
    again = copy.deepcopy(was); M.answered(again, out['fermatas']); assert again == s
    # the next answer goes by the fused system with this one in it: what was read is still known, and taken back all is as before
    assert M._read(s[0], 0) == M._read(was[0], 0)


def test_the_places_are_written_down_only_where_others_begin_there():
    s, _ = piece([two(high=True)], [bar([0], a=[0])]); M.alone(s); assert s[0]['fermatas_left'] == [dict(col=0, staff=0, onset='0'), dict(col=0, staff=1, onset='0')] and 'fermatas_read' not in s[0]


def test_a_closer_name_takes_the_place_of_the_wider_one():
    s, v = piece([bar()], [two(False)]); out = {}
    for text, want in [('bar 1 beat 1 has a fermata', [{}]), ('bar 1 beat 1 A has a fermata', [dict(staves=[1], voices=['A'])]), ('bar 1 beat 1 A C4 has a fermata', [dict(staves=[1], voices=['A'], note='C4')]),
                       ('bar 1 beat 1 S has a fermata', [dict(staves=[1], voices=['A'], note='C4'), dict(staves=[0], voices=['S'])]), ('bar 1 beat 1 A C4 has no fermata', [dict(staves=[0], voices=['S']), dict(has=False, staves=[1], voices=['A'], note='C4')]),
                       ('bar 1 beat 1 A has a fermata', [dict(staves=[0], voices=['S']), dict(has=False, staves=[1], voices=['A'], note='C4'), dict(staves=[1], voices=['A'])])]:
        told, bad, *_ = said(text, s, v, out); assert not bad and out['fermatas']['p3.s0.b0'] == [dict(dict(has=True, onset='0'), **x) for x in want], text
    s, v = piece([bar()], [two(False)]); assert said('bar 1 beat 1 A has a fermata; bar 1 beat 1 A rest has no fermata', s, v)[3]['fermatas']['p3.s0.b0'][0]['has'] is False


@pytest.mark.parametrize('text, why', [('bar 1 beat 1 A E4 has a fermata', 'E4 is not among what begins on the staff of A on beat 1: C4, ' + REST), ('bar 1 beat 2 rest has a fermata', 'rest is not among what begins on beat 2: C4'),
                                       ('bar 1 beat 1 A C has a fermata', 'please say the octave of C too'), ('bar 1 A C4 has no fermata', 'please say on which beat C4 begins'), ('bar 1 beat 1 T C4 has a fermata', 'no staff holds T there')])
def test_a_note_that_is_not_there_is_told(text, why):
    s, v = piece([bar()], [two(False)]); told, bad, rest, out = said(text, s, v); assert not told and not rest and out == {} and why in bad[0], bad


def test_a_voice_goes_before_a_note_of_the_same_name():
    s, v = piece([bar()], [two(False)]); v['systems'][0]['staves'][0]['voices'] = ['A1']; assert said('bar 1 beat 1 A1 has a fermata', s, v)[3]['fermatas']['p3.s0.b0'] == [dict(has=True, onset='0', staves=[0], voices=['A1'])]


def test_the_reply_says_where_the_files_are_slow_and_when_nothing_changes():
    s, v = piece([bar([2], h=[2])], [bar()]); told = said('bar 1 beat 3 has a fermata', s, v)[0][0]; assert 'It is on staff 1 (S): C4. The files are slow from beat 3 to beat 4. That is how it was read, so nothing changes. To have another note or rest that begins there marked too, name its voice, its note, or both, as in "bar 1 beat 3 A C4 has a fermata"' in told and ONE_OF not in told
    s, v = piece([bar([2], h=[2])], [whole(False)]); told = said('bar 1 beat 3 has a fermata', s, v)[0][0]; assert told.endswith('so nothing changes')          # nothing else begins there
    told = said('bar 1 beat 1 A has a fermata', s, v)[0][0]; assert 'It is on staff 2 (A): the rest of the whole bar. The files are slow from beat 1 to beat 4' in told and 'nothing changes' not in told          # the shorter note ends it for all, as in the files
    s, v = piece([bar(), bar()], [bar(), bar()]); told, = said('bars 1-2 beat 4 S has a fermata', s, v)[0]; assert told.count('It is on staff 1 (S): C4. The files are slow from beat 4 to the end of the bar') == 2 and 'Bar 1: ' in told and 'Bar 2: ' in told
    told = said('bar 1 beat 4 S has a fermata; bar 1 beat 2 S has a fermata', s, v)[0]; assert all('slow from beat 2 to beat 3 and from beat 4 to the end of the bar' in x for x in told)


@pytest.mark.parametrize('rows, text, want', [
    ([[2], [2]], 'bar 1 has no fermata', 'The files do not slow down for a fermata in this bar'),
    ([[2], []], 'bar 1 beat 3 has no fermata', 'The files do not slow down for a fermata in this bar'),
    ([[2], [2]], 'bar 1 beat 3 S has no fermata', 'The files are slow from beat 3 to beat 4, for the fermatas that are left there: beat 3 on staff 2 (A)'),          # the other voice still has one
    ([[1, 3], [1]], 'bar 1 beat 2 has no fermata', 'The files are slow from beat 4 to the end of the bar, for the fermatas that are left there: beat 4 on staff 1 (S)'),
    ([[1], []], 'bar 1 beat 4 A has no fermata', 'The files are slow from beat 2 to beat 3, for the fermatas that are left there: beat 2 on staff 1 (S)'),          # there was none
    ([[2], []], 'bar 1 has no fermata; bar 1 beat 2 has a fermata', 'The files are slow from beat 2 to beat 3, for the fermatas that are left there: beat 2 on all 2 staves')])
def test_after_no_fermata_the_reply_says_whether_the_bar_is_slow_still(rows, text, want):
    s, v = piece(*[[bar(r, h=r)] for r in rows]); told, bad, _, out = said(text, s, v); line = next(x for x in told if ': no fermata' in x); assert not bad and line.endswith('. ' + want)
    M.answered(s, out['fermatas']); assert bool(M.slow(s[0], 0)) is ('are slow' in want)          # and the files do as it says


def test_after_no_fermata_each_of_several_bars_is_told():
    s, v = piece([bar([2], h=[2]), bar([1], h=[1]), bar([3], h=[3])], [bar(), bar([1], h=[1]), bar()]); told, = said('bars 1-3 S have no fermata', s, v)[0]
    assert told.endswith('. The files do not slow down for a fermata in bars 1, 3. Bar 2: The files are slow from beat 2 to beat 3, for the fermatas that are left there: beat 2 on staff 2 (A)')


def test_a_fermata_left_that_the_files_do_not_go_by_is_named_apart():
    long = bar(); long['events'] = [ev(0, True, 4)]; s, v = piece([bar([3], h=[3])], [long], [bar([3], h=[3])]); told, = said('bar 1 S has no fermata', s, v)[0]
    assert told.endswith('The files are slow from beat 4 to the end of the bar, for the fermatas that are left there: beat 4 on staff 3 (T). Left too: beat 1 on staff 2 (A). That note ends together with one that begins later and has a fermata too, and the files slow down from the last of them to begin')
    long['events'].insert(0, ev(0, True)); told, = said('bar 1 S has no fermata', s, v)[0]          # a short note there too, which counts: one place is named once
    assert told.endswith('for the fermatas that are left there: beat 1 on staff 2 (A); beat 4 on staff 3 (T)')


def test_a_fermata_left_over_a_rest_of_the_whole_bar_is_named_apart():
    s, v = piece([bar([1], h=[1])], [whole(True)], [bar([3], h=[3])]); told, = said('bar 1 S has no fermata', s, v)[0]
    assert told.endswith('for the fermatas that are left there: beat 4 on staff 3 (T). Left too: beat 1 on staff 2 (A), over a rest of the whole bar. The sign says no beat there, so the files go by the others')
    s, v = piece([bar([1], h=[1])], [whole(True)]); told, = said('bar 1 S has no fermata', s, v)[0]          # alone it holds the whole bar
    assert told.endswith('The files are slow from beat 1 to the end of the bar, for the fermatas that are left there: beat 1 on staff 2 (A)')


@pytest.mark.parametrize('text, want', [
    ('bar 1 beat 1 has a fermata; bar 1 beat 1 S has no fermata', {(1, 0): True, (1, 1): 'said'}),          # the others keep theirs
    ('bar 1 beat 1 has no fermata; bar 1 beat 1 S has a fermata', {(0, 0): True}),                          # and what was taken away stays away
    ('bar 1 beat 1 A C4 has a fermata; bar 1 beat 1 A rest has a fermata', {(1, 0): True, (1, 1): 'said'}),
    ('bar 1 beat 1 A C4 has a fermata; bar 1 beat 1 A has no fermata', {})])
def test_two_answers_about_one_moment(text, want):
    s, v = piece([bar([0], h=[0])], [two(high=True)]) if 'no fermata; ' in text else piece([bar()], [two(False)]); out = {}
    for x in text.split('; '):
        assert not said(x, s, v, out)[1]
    M.answered(s, out['fermatas']); assert on(s) == want


def test_what_has_no_fermata_is_left_as_it_is():
    s, v = piece([bar()]); del s[0]['staves'][0]['bars'][0]['events'][1]['fermata']; was = copy.deepcopy(s[0]['staves'][0]['bars'][0]['events']); M.answered(s, said('bar 1 beat 3 has a fermata', s, v)[3]['fermatas'])
    now = s[0]['staves'][0]['bars'][0]['events']; assert now[:2] + now[3:] == was[:2] + was[3:] and now[2]['fermata'] is True


def test_a_note_that_was_named_is_told_as_it_was_named():
    s, v = piece([bar()], [two(False)]); reply, *_, out = said('bar 1 beat 1 A C4 has a fermata', s, v); assert ONE_OF not in reply[0]
    assert M.changed({}, out, s) == ['bar 1, fermatas: as read -> a fermata of A on beat 1 (C4)']
    s[0]['staves'][1]['bars'][0]['events'][0]['pitches'] = [['D', 0, 4]]; assert 'your answer names beat 1, and no C4 begins there now' in '\n'.join(M.reported(s, v, out['fermatas']))          # read otherwise now
    assert 'no staff holds B there' in said('bar 1 beat 1 B has a fermata', s, v)[1][0]          # a voice, not a note without its octave


def test_the_files_are_slow_where_the_reply_says(tmp_path):
    """the same rule as in export.py: the end of a shorter note ends it for all"""
    s, v = piece([bar({2: True})], [whole('said')]); assert M.slow(s[0], 0) == [(0, 3)]
    s, v = piece([bar({1: True, 2: True})]); assert M.slow(s[0], 0) == [(1, 3)]


@pytest.mark.parametrize('ferms, slow', [
    ([(1, 5)], {1, 2, 3, 4}),                                   # to the end of the note, at every step
    ([(2, 3)], {2}),
    ([(1, 2), (1, 5)], {1}),                                    # the end of a shorter note ends it for all
    ([(1, 3), (3, 5)], {1, 2, 3, 4}),                           # one begins where another ends
    ([(1, 5), (3, 5)], {1, 2, 3, 4}),
    ([(6, 8)], {6, 7}),                                         # into the next tempo
    ([], set())])
def test_a_fermata_holds_through_every_step_of_a_ritardando(ferms, slow):
    """and after it the tempo is the one the score has there"""
    written = {F(t): b for t, b in enumerate([100., 96., 92., 88., 84., 80., 76., 120.])}; ends = {F(x) for f in ferms for x in f}
    got = dict(export.held(written, [(F(s), F(e)) for s, e in ferms])); assert sorted(got) == sorted({*written, *ends})
    assert {t for t in got if t in written and got[t] == written[t] / 2} == slow and all(got[t] == written[t] for t in written if t not in slow)
    if ferms == [(6, 8)]:
        assert got[F(8)] == 120          # no tempo is written there: the last one goes on


def test_without_the_rule_the_next_step_ends_it(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'fermata-every-step'}); written = {F(t): 100. - 5 * t for t in range(6)}
    assert export.held(written, [(F(1), F(4))]) == [(0, 100), (1, 47.5), (2, 90), (3, 85), (4, 80), (5, 75)]


def test_a_fermata_between_two_tempi_begins_and_ends_with_the_tempo_that_goes_on():
    """also where the score writes no tempo at its ends; the tempi given are left as they are"""
    written = {F(0): 100., F(4): 80.}; assert export.held(written, [(F(1), F(5))]) == [(0, 100), (1, 50), (4, 40), (5, 80)] and written == {0: 100, 4: 80}


def test_a_fermata_over_nothing_that_lasts_slows_nothing():
    """begun and ended at one moment: the end counts, or all that follows would be slow"""
    written = {F(0): 100., F(2): 90.}; assert export.held(written, [(F(1), F(1))]) == [(0, 100), (1, 100), (2, 90)]


def test_the_midi_files_are_slow_to_the_end_of_every_fermata(tmp_path, monkeypatch):
    """export.py to its end: a ritardando in the first bar and a tempo in the second, with a fermata over the note of both, of one, of none"""
    import mido
    from test_export_twice import _job
    def tempi(name, *over):
        job = _job(tmp_path / name, 0, (4, 4), 4); w = tmp_path / name / 'work'; f, v = (json.load(open(w / x)) for x in ('fused.json', 'voices.json'))
        v['systems'][0]['evidence']['tempo'] = [dict(kind='mark', bpm=100., col=0), dict(kind='slower', col=0), dict(kind='a tempo', col=1)]
        for c in over:
            f['systems'][0]['staves'][0]['bars'][c]['events'][0]['fermata'] = True
        (w / 'fused.json').write_text(json.dumps(f)); (w / 'voices.json').write_text(json.dumps(v)); out = []
        monkeypatch.setattr(sys, 'argv', ['export.py', job, '--no-audio']); export.main()
        for n in ('all', 'S'):
            at, got = 0, {}
            for x in mido.MidiFile(tmp_path / name / 'out' / 'midi' / f'{n}.mid').tracks[0]:
                at += x.time
                if x.type == 'set_tempo':
                    got[at / 480] = x.tempo
            out.append(got)
        assert out[0] == out[1]; return out[0]
    plain = tempi('none'); assert sorted(plain) == [0, 1, 2, 3, 4] and plain[0] < plain[1] < plain[2] < plain[3] and plain[4] == plain[0]
    for name, over in (('both', (0, 1)), ('first', (0,)), ('second', (1,))):
        got = tempi(name, *over); want = {t: x * (2 if (t >= 4) in over else 1) for t, x in plain.items()}
        assert all(abs(got[t] - want[t]) <= 1 for t in want) and set(got) - set(want) <= {8} and got.get(8, plain[4]) == plain[4]


def test_the_bar_is_as_slow_as_the_reply_says_in_a_ritardando():
    for given in ({0: True}, {0: True, 3: True}, {1: True, 2: True, 3: True}, {3: True}):
        s, v = piece([bar(given)]); spans = M.slow(s[0], 0); written = {F(t): 100. - 5 * t for t in range(5)}
        got = export.held(written, [(F(t), F(t + 1)) for t in given])
        assert [t for t, b in got if b == written[t] / 2] == [t for t in range(4) if any(a <= t < b for a, b in spans)]


def test_nothing_changes_is_said_only_where_nothing_does():
    same = 'nothing changes'; s, v = piece([bar({2: True})], [bar()]); assert same in said('bar 1 beat 3 has a fermata', s, v)[0][0] and same not in said('bar 1 beat 3 A has a fermata', s, v)[0][0]          # one more in the score file
    s, v = piece([bar({2: True})], [whole()]); assert same not in said('bar 1 beat 1 A has a fermata', s, v)[0][0]          # held from the first beat now


def test_a_note_named_without_its_voice_is_the_one_it_was_read_on():
    s, v = piece([bar()], [bar([0], a=[0])]); M.alone(s); M.answered(s, said('bar 1 beat 1 C4 has a fermata', s, v)[3]['fermatas']); assert on(s) == {(1, 0): True}


def test_no_fermata_takes_away_what_was_put_beside_the_one_that_was_read():
    s, v = piece([bar()], [two()]); M.alone(s); out = {}
    for x in ('bar 1 beat 1 A C4 has a fermata', 'bar 1 beat 1 A has no fermata'):
        said(x, s, v, out)
    M.answered(s, out['fermatas']); assert on(s) == {}


@pytest.mark.parametrize('names', [('S', 'A'), ('S1+S2', 'A Solo 1'), ('S', 'piano')])
@pytest.mark.parametrize('left', [True, False])
def test_the_line_the_reply_shows_can_be_handed_in(names, left):
    s, v = piece([bar()], [two()]); v['systems'][0]['staves'] = [questions.role_of(x) for x in names]
    if left:
        M.alone(s)
    reply, _, _, out = said('bar 1 beat 1 has a fermata', s, v); line, = __import__('re').findall('"([^"]+)"', reply[0]); assert ('More than one' in reply[0]) == left == ('nothing changes' not in reply[0])
    assert line == ('bar 1 beat 1 ' + (names[1] + ' ' if names[1] != 'piano' else '') + 'rest has a fermata' if left else f'bar 1 beat 1 {names[0].split("+")[0]} C4 has a fermata')
    M.answered(s, out['fermatas']); was = on(s); told, bad, rest, out = said(line, s, v, out); assert told and not bad and not rest
    M.answered(s, out['fermatas']); assert set(on(s)) == (set(was) if left else {*was, (0, 0)})


def held_note(on, dur, f=True, whole_=False):
    return dict(ev(on, f, dur), whole_rest=True, rest=True, pitches=[], ties=[]) if whole_ else ev(on, f, dur)


def staff(*events):
    return dict(events=list(events), a=None, h=None, status='agree', source='homr')


TOGETHER = [([[(0, 4)], [(2, 2)]], [(2, 4)]),                                 # the last to begin of those that end together
            ([[(0, 4)], [(1, 3)], [(3, 1)]], [(3, 4)]),                       # of three as well
            ([[(0, 4)], [(0, 4)]], [(0, 4)]),                                 # no other: the long note itself
            ([[(0, 2)], [(1, 1), (2, 2)], [(3, 1)]], [(1, 2), (3, 4)]),       # each moment by itself
            ([[(0, 3)], [(2, 2)]], [(0, 3)]),                                 # not together: as before, the end of the shorter one ends it for all
            ([[(0, 1), (1, 3)], [(0, 4)]], [(0, 4)])]                         # one ends where the last begins


@pytest.mark.parametrize('rows, want', TOGETHER)
def test_of_fermatas_that_end_together_the_last_to_begin_counts(rows, want):
    s, v = piece(*[[staff(*(held_note(*x) for x in r))] for r in rows]); assert M.slow(s[0], 0) == want
    spans = [(F(a), F(a + d)) for r in rows for a, d in r]; got = dict(export.held({F(0): 100.}, spans, spans))
    at = lambda t: got[max(x for x in got if x <= t)]; assert all((at(F(t, 2)) == 50) == any(a <= F(t, 2) < b for a, b in want) for t in range(8))


def test_the_rule_can_be_switched_off(monkeypatch):
    s, v = piece([staff(held_note(0, 4))], [staff(held_note(2, 2))]); monkeypatch.setattr(rules, 'SKIP', {'fermata-end-together'}); assert M.slow(s[0], 0) == [(0, 4)]
    spans = [(F(0), F(4)), (F(2), F(4))]; assert export.held({F(0): 100.}, spans, spans) == [(0, 50), (2, 50), (4, 100)]


def test_a_rest_of_the_whole_bar_goes_by_the_fermatas_that_count():
    """a long note that does not say where the bar is slow does not keep the rest at the beginning either; what the user said of the rest stays"""
    rows = lambda f: [[staff(held_note(0, 3))], [staff(held_note(2, 1), held_note(3, 1, False))], [staff(held_note(0, 4, f, True))]]
    s, v = piece(*rows(True)); assert M.slow(s[0], 0) == [(2, 3)] and M.said_whole(s[0], 0) == []
    s, v = piece(*rows('said')); assert M.slow(s[0], 0) == [(0, 3)] and M.said_whole(s[0], 0) == [(0, 4)]
    s, v = piece([staff(held_note(2, 2))], [staff(held_note(0, 4, 'said', True))]); assert M.slow(s[0], 0) == [(0, 4)]
    spans = [(F(0), F(4)), (F(2), F(4))]; assert export.held({F(0): 100.}, spans, spans, spans[:1])[0] == (0, 50)


def test_a_note_played_behind_its_grace_note_goes_with_the_place_it_is_written_at():
    late = (F(17, 8), F(4)); written = [(F(0), F(4)), (F(2), F(4))]
    assert export.held({F(0): 100.}, [*written, late], written) == [(0, 100), (2, 50), (F(17, 8), 50), (4, 100)]


def test_the_report_says_where_it_is_slow_only_where_not_every_fermata_counts():
    s, v = piece([staff(held_note(0, 4)), staff(held_note(0, 4))], [staff(held_note(2, 2)), staff(held_note(0, 4))]); got = [x for x in M.reported(s, v, {}) if x.startswith('- bar')]
    assert got == ['- bar 1 (page 3): beat 1 on staff 1 (S); beat 3 on staff 2 (A). The files are slow from beat 3 to the end of the bar', '- bar 2 (page 3): beat 1 on all 2 staves']


HALVES = lambda *second, **more: [held_note(0, 2, False), dict(held_note(*second), **more)]


@pytest.mark.parametrize('first, second, want', [([held_note(0, 4)], HALVES(2, 2), (2, 4)), ([held_note(0, 4)], HALVES(2, 1), (0, 3)), ([held_note(0, 4)], HALVES(2, 2, False), (0, 4)),
                                                 ([held_note(0, 4, 'said', True)], HALVES(2, 2), (0, 4)),                      # the user's word for the rest of the whole bar
                                                 (HALVES(2, 2), HALVES(2, 2, grace=[['D', 0, 4]]), (2, 4)),                   # one is played a little later, behind its grace note
                                                 ([dict(held_note(0, 4), grace=[['D', 0, 4]])], HALVES(2, 2), (2, 4))])         # and the grace note before the long one is not slow by itself
def test_the_midi_files_are_slow_from_the_last_to_begin(tmp_path, monkeypatch, first, second, want):
    """export.py to its end, with two voices, in two bars"""
    import mido
    from test_export_twice import _job
    job = _job(tmp_path, 0, (4, 4), 4); w = tmp_path / 'work'; f, v = (json.load(open(w / x)) for x in ('fused.json', 'voices.json')); st = f['systems'][0]['staves'][0]
    f['systems'][0]['staves'].append(dict(copy.deepcopy(st), staff=1)); v['voices'].append('A'); v['systems'][0]['staves'].append(dict(role='voice', voices=['A'], name='A'))
    for c in (0, 1):
        st['bars'][c]['events'] = copy.deepcopy(first); f['systems'][0]['staves'][1]['bars'][c]['events'] = copy.deepcopy(second)
    (w / 'fused.json').write_text(json.dumps(f)); (w / 'voices.json').write_text(json.dumps(v)); monkeypatch.setattr(sys, 'argv', ['export.py', job, '--no-audio', '--tempo', '100']); export.main()
    at, got = 0, {}
    for x in mido.MidiFile(tmp_path / 'out' / 'midi' / 'all.mid').tracks[0]:
        at += x.time
        if x.type == 'set_tempo':
            got[F(at, 480)] = round(60e6 / x.tempo)
    now = lambda t: got[max(x for x in got if x <= t)]; assert max(got) >= 4
    assert [t for t in range(9) if now(t) < 100] == [t + k for k in (0, 4) for t in range(*want)] and M.slow(f['systems'][0], 0) == [want]
