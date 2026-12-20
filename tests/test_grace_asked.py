"""arbitrate.grace_notes: which bars get a grace-note question."""
import hashlib, io, json, os, sys
from fractions import Fraction as F
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import arbitrate, frozen  # noqa: E402


def note(on, grace=None):
    e = dict(onset=F(on), dur=F(1), rest=False, pitches=[['C', 0, 4]], ties=[False], voice=1, pos=[100, 50])
    if grace:
        e['grace'] = grace
    return e


def fused(source, status):
    a, h = [note(0), note(1)], [note(0), note(1, grace=[['D', 0, 4]])]
    b = dict(a=frozen.freeze(a), h=frozen.freeze(h), events=[dict(e) for e in (h if source == 'homr' else a)],
             source=source, status=status, L=F(2))
    return dict(systems=[dict(page=1, system=0, staves=[dict(bars=[b], spacing=10, top=0, bottom=40)])])


def asked(f, moved):
    iid = 'grace.p1.s0.st0.b0@1'
    key = hashlib.sha1(json.dumps([iid, 'm', [100, 50], arbitrate.GRACE_Q, arbitrate.GRACE_CROP]).encode()).hexdigest()
    roles = [dict(staves=[dict(role='voice')])]
    return arbitrate.grace_notes(f, roles, '/nonexistent', None, 'm', {key: dict(choice='no')}, io.StringIO(), None,
                                 moved)['asked']


def test_a_bar_the_model_moved_to_audiveris_is_not_asked_about():
    assert asked(fused('audiveris', 'model'), moved={(1, 0, 0, 0)}) == 0


def test_a_bar_audiveris_had_in_the_fusion_is_asked_about_as_before():
    assert asked(fused('audiveris', 'agree'), moved=set()) == 1
    assert asked(fused('audiveris', 'model'), moved=set()) == 1      # the model kept it there


def test_a_bar_the_model_moved_to_homr_is_asked_about():
    assert asked(fused('homr', 'model'), moved={(1, 0, 0, 0)}) == 1


def test_a_grace_note_the_model_sees_is_a_decision_at_its_event():
    import decisions
    f = fused('audiveris', 'agree')
    iid = 'grace.p1.s0.st0.b0@1'
    key = hashlib.sha1(json.dumps([iid, 'm', [100, 50], arbitrate.GRACE_Q, arbitrate.GRACE_CROP]).encode()).hexdigest()
    arbitrate.grace_notes(f, [dict(staves=[dict(role='voice')])], '/nonexistent', None, 'm', {key: dict(choice='yes')},
                          io.StringIO(), None, set())
    made = decisions.collect(f['systems'])
    assert {(r['rule'], r['field'], r['at']['onset']) for r in made} == {('grace-seen', 'grace', '1'), ('grace-seen', 'grace_mark', '1')}


def test_a_grace_note_of_homr_that_grace_both_took_out_of_homrs_bar_is_asked_and_put_back():
    """In a bar whose notes came from homr, grace-both has already taken homr's grace note out of the adopted events
    when the model is asked: the question is put from homr's own reading, and the grace note the model sees comes back,
    the decision taking up where grace-both's left it."""
    import collections, corrections, decisions
    f = fused('homr', 'agree')
    with decisions.watch('grace-both', f['systems'], 'fuse'):
        corrections.grace_both(f['systems'][0], collections.Counter())
    b = f['systems'][0]['staves'][0]['bars'][0]
    assert 'grace' not in b['events'][1]
    iid = 'grace.p1.s0.st0.b0@1'
    key = hashlib.sha1(json.dumps([iid, 'm', [100, 50], arbitrate.GRACE_Q, arbitrate.GRACE_CROP]).encode()).hexdigest()
    got = arbitrate.grace_notes(f, [dict(staves=[dict(role='voice')])], '/nonexistent', None, 'm', {key: dict(choice='yes')},
                                io.StringIO(), None, set())
    assert got['asked'] == 1 and got['seen'] == 1
    assert b['events'][1]['grace'] == [['D', 0, 4]] and b['events'][1]['grace_mark'] == 'seen'
    made = [(r['rule'], r['before'], r['after']) for r in decisions.collect(f['systems']) if r['field'] == 'grace']
    assert made == [('grace-both', [['D', 0, 4]], None), ('grace-seen', None, [['D', 0, 4]])]
