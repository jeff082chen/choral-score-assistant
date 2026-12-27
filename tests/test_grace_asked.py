"""grace_check.grace_notes: which bars get a grace-note question."""
import io, json, os, re, sys
from fractions import Fraction as F
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import numpy as np  # noqa: E402
import grace_check, grace_places, frozen  # noqa: E402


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


def blank(pg=1):
    return np.full((400, 400), 255, np.uint8)


def key_of(f, model='m', page=blank, sp=10):
    """the key of the answer for the one place of fused(): the picture cut as grace_notes cuts it"""
    left, right, margin, _ = grace_check.GRACE_CROP
    s = f['systems'][0]; st = s['staves'][0]; h = next(e for e in st['bars'][0]['h'] if e.get('grace')); x = h['pos'][0]
    crop, _ = grace_check.crop_of(page(1), lambda: (st['top'] - margin * sp, st['bottom'] + margin * sp, x - left * sp, x + right * sp))
    return grace_check.asked_of(model, crop, h)


def check(f, cache, why=None, role='voice', log=None, page=blank, work='/nonexistent'):
    return grace_check.grace_notes(f, [dict(staves=[dict(role=role)])], work, None, 'm', cache, log or io.StringIO(), page, why)


def asked(f, role='voice'):
    h = next((e for e in f['systems'][0]['staves'][0]['bars'][0]['h'] if e.get('grace')), None)
    return check(f, {key_of(f): dict(choice='no')} if h and h.get('pos') else {}, role=role)['asked']


def test_a_bar_of_either_engine_is_asked_about():
    assert asked(fused('audiveris', 'agree')) == 1 and asked(fused('homr', 'prior')) == 1


def test_a_keyboard_or_instrument_staff_is_not_asked_about():
    """grace notes are confirmed on sung staves only, until a keyboard grace note's pitch can be trusted (Jeffrey,
    2026-12-20): homr's grace note on another staff is not put to the model"""
    assert asked(fused('homr', 'agree'), 'keyboard') == 0 and asked(fused('homr', 'agree'), 'instrument') == 0


def test_a_bar_without_pitches_is_not_asked_about():
    f = fused('homr', 'agree'); f['systems'][0]['staves'][0]['bars'][0]['unpitched'] = True
    assert asked(f) == 0


def test_a_grace_note_the_model_sees_is_a_decision_at_its_event():
    import decisions
    f = fused('audiveris', 'agree')
    check(f, {key_of(f): dict(choice='yes')})
    made = decisions.collect(f['systems'])
    assert {(r['rule'], r['field'], r['at']['onset']) for r in made} == {('grace-seen', 'grace', '1'), ('grace-seen', 'grace_mark', '1')}
    assert {r['step'] for r in made} == {'arbitrate'}      # the step's own name, kept so that earlier outputs compare


def test_a_grace_note_of_homr_that_grace_both_took_out_of_homrs_bar_is_asked_and_put_back():
    """In a bar whose notes came from homr, grace-both has already taken homr's grace note out of the adopted events
    when the model is asked: the question is put from homr's own reading, and the grace note the model sees comes back,
    the decision taking up where grace-both's left it."""
    import collections, corrections, decisions
    f = fused('homr', 'agree')
    with decisions.watch('grace-both', f['systems']):
        corrections.grace_both(f['systems'][0], collections.Counter())
    b = f['systems'][0]['staves'][0]['bars'][0]
    assert 'grace' not in b['events'][1]
    got = check(f, {key_of(f): dict(choice='yes')})
    assert got['asked'] == 1 and got['seen'] == 1
    assert b['events'][1]['grace'] == [['D', 0, 4]] and b['events'][1]['grace_mark'] == 'seen'
    made = [(r['rule'], r['before'], r['after']) for r in decisions.collect(f['systems']) if r['field'] == 'grace']
    assert made == [('grace-both', [['D', 0, 4]], None), ('grace-seen', None, [['D', 0, 4]])]


def note1(f):
    return f['systems'][0]['staves'][0]['bars'][0]['events'][1]


def test_without_the_model_an_earlier_answer_holds_and_a_place_without_one_is_listed():
    f = fused('audiveris', 'agree'); yes = {key_of(f): dict(choice='yes')}
    assert check(f, yes, 'unreachable') == dict(asked=1, seen=1, reused=1, model='m', without='unreachable', unconfirmed=[])
    assert note1(f)['grace_mark'] == 'seen'
    for why, cache in (('unreachable', {}), ('no-model', yes)):
        f = fused('audiveris', 'agree'); got = check(f, cache, why)
        assert (got['asked'], got['seen'], got['reused']) == (0, 0, 0), why
        assert got['unconfirmed'] == [dict(page=1, system=0, staff=0, col=0, onset='1', stands=False)] and 'grace' not in note1(f)


def drawn(pg=1):
    img = blank(); img[20:30, 90:95] = 0
    return img


def test_an_answer_holds_for_the_same_picture_and_question_and_for_nothing_else(monkeypatch):
    """the two directions, with the model there and without it: the same place with another picture is not the same
    question; another place with the same picture is"""
    f = fused('audiveris', 'agree'); old = {key_of(f, page=drawn): dict(choice='yes')}
    assert check(fused('audiveris', 'agree'), old, 'unreachable', page=drawn)['reused'] == 1
    # the same place, the page drawn otherwise
    got = check(fused('audiveris', 'agree'), old, 'unreachable')
    assert got['reused'] == 0 and len(got['unconfirmed']) == 1
    # a bar more before it, and the staff lower on another page: the same picture elsewhere
    def elsewhere():
        f = fused('audiveris', 'agree'); s = f['systems'][0]; st = s['staves'][0]
        s.update(page=2, system=3); st.update(top=100, bottom=140); st['bars'].insert(0, dict(a=[], h=[], events=[]))
        return f
    def lower(pg):
        img = np.full((500, 400), 255, np.uint8); img[120:130, 90:95] = 0
        return img
    # (the first staff stands so high that its picture is cut at the edge of the page: so is this one)
    monkeypatch.setattr(grace_check, 'crop_of', lambda g, where: (g[100:185, 40:130] if len(g) == 500 else g[0:85, 40:130], None))
    old = {key_of(fused('audiveris', 'agree'), page=drawn): dict(choice='yes')}
    for why in (None, 'unreachable'):
        got = check(elsewhere(), old, why, page=lower)
        assert (got['reused'], got['seen']) == (1, 1), why


def test_the_key_covers_all_that_the_answer_rests_on(monkeypatch):
    h = dict(grace=[['D', 0, 4]], pitches=[['C', 0, 4]]); img = drawn(); key = lambda *a: grace_check.asked_of(*a)
    one = key('m', img, h)
    assert one == key('m', img.copy(), dict(h, pos=[7, 7], onset='3'))
    turned = img[::-1].copy(); flat = img.reshape(200, 800)
    others = [key('n', img, h), key('m', turned, h), key('m', flat, h), key('m', img, dict(h, grace=[['E', 0, 4]])), key('m', img, dict(h, pitches=[['B', 0, 3]]))]
    monkeypatch.setattr(grace_check, 'GRACE_Q', 'another question'); others.append(key('m', img, h)); monkeypatch.undo()
    monkeypatch.setattr(grace_check, 'GRACE_CROP', (6, 3, 4.5, 300)); others.append(key('m', img, h))
    assert len({one, *others}) == 8


def test_without_the_model_a_place_no_picture_can_be_cut_of_is_listed_as_unconfirmed():
    f = fused('audiveris', 'agree')
    got = check(f, {}, 'unreachable', page=lambda pg: None)
    assert len(got['unconfirmed']) == 1 and 'not_arbitrated' not in f
    f = fused('audiveris', 'agree'); f['systems'][0]['ncol'] = 1
    assert check(f, {}, page=lambda pg: None) == dict(asked=0, seen=0, reused=0, model='m') and len(f['not_arbitrated']) == 1


def test_a_rest_or_a_note_without_a_place_is_not_asked_about_and_the_rule_switched_off_says_nothing(monkeypatch):
    for change in (dict(rest=True), dict(pos=None)):
        f = fused('audiveris', 'agree'); b = f['systems'][0]['staves'][0]['bars'][0]
        b['h'] = frozen.freeze([dict(e, **(change if e.get('grace') else {})) for e in ([note(0), note(1, grace=[['D', 0, 4]])])])
        assert asked(f) == 0, change
    f = fused('audiveris', 'agree')
    monkeypatch.setattr(grace_places.rules, 'SKIP', {'grace-seen'})
    assert grace_places.unconfirmed(f, [dict(staves=[dict(role='voice')])], 'none') is None


def test_a_grace_note_both_engines_read_stands_unconfirmed():
    f = fused('homr', 'agree')         # not taken out by grace-both: it stands
    assert check(f, {}, 'no-model')['unconfirmed'][0]['stands'] is True and note1(f)['grace']


def test_with_the_model_there_an_earlier_answer_is_counted_apart_from_those_asked_now(monkeypatch, tmp_path):
    (tmp_path / 'arbitration').mkdir(); monkeypatch.setattr(grace_check, 'grace_seen', lambda *x: 'yes')
    log = io.StringIO()
    assert check(fused('audiveris', 'agree'), {}, log=log, work=str(tmp_path)) == dict(asked=1, seen=1, reused=0, model='m')
    rec, = map(json.loads, log.getvalue().splitlines())
    assert rec == dict(key=key_of(fused('audiveris', 'agree')), id='grace.p1.s0.st0.b0@1', model='m', choice='yes')
    log = io.StringIO()
    assert check(fused('audiveris', 'agree'), {rec['key']: rec}, log=log) == dict(asked=1, seen=1, reused=1, model='m') and not log.getvalue()


def test_a_model_that_stops_answering_leaves_the_rest_unconfirmed(monkeypatch, tmp_path):
    (tmp_path / 'arbitration').mkdir()
    f = fused('audiveris', 'agree'); f['systems'][0]['ncol'] = 2
    bars = f['systems'][0]['staves'][0]['bars']; bars.append(fused('audiveris', 'agree')['systems'][0]['staves'][0]['bars'][0])
    asked = []
    monkeypatch.setattr(grace_check, 'grace_seen', lambda *x: asked.append(1))
    got = check(f, {}, work=str(tmp_path))
    assert len(asked) == 1 and got == dict(asked=0, seen=0, reused=0, model='m', without='unreachable', unconfirmed=got['unconfirmed'])
    assert [x['col'] for x in got['unconfirmed']] == [0, 1]


def test_export_says_what_is_unconfirmed_also_when_the_grace_check_did_not_run():
    roles = [dict(staves=[dict(role='voice')])]
    f = fused('audiveris', 'agree')
    assert grace_places.unconfirmed(f, roles, 'none')['why'] == 'not run' and grace_places.unconfirmed(f, roles, 'stale')['why'] == 'stale'
    assert len(grace_places.unconfirmed(f, roles, 'none')['places']) == 1
    assert grace_places.unconfirmed(f, [dict(staves=[dict(role='keyboard')])], 'none') is None        # nothing to ask about
    assert grace_places.unconfirmed(dict(f, grace_checks=dict(asked=1, seen=0, reused=0, model='m')), roles, 'merged') is None     # all asked
    assert grace_places.unconfirmed(dict(f, grace_checks=dict(asked=1, seen=1, reused=1, model='m', without='unreachable', unconfirmed=[])), roles, 'merged') is None


def test_the_report_says_how_many_and_what_was_done_with_them():
    import run
    at = lambda bar, stands: dict(page=2, system=1, staff=3, bar=bar, stands=stands)
    text = '\n'.join(run.grace_said(dict(why='unreachable', places=[at(7, True), at(9, False), at(9, False)])))
    assert 'at 3 places' in text and '1 are played' in text and '2 are left out' in text
    assert '- bar 7 (page 2, system 1, staff 3): played' in text and '- bar 9 (page 2, system 1, staff 3): left out' in text
    # whatever the reason: no model was used, how many are missing for it, and what to do (the model by its name)
    for why in run.GRACE_WHY:
        text = '\n'.join(run.grace_said(dict(why=why, places=[at(7, True), at(9, False), at(9, False)])))
        assert 'No local model was used' in text and run.GRACE_WHY[why] in text and '2 are left out of the audio' in text
        assert f'install Ollama and the model ({grace_check.GRACE_MODEL})' in text and ('without --no-model' in text) == (why == 'no-model')
    assert run.grace_said(None) == []


def test_the_whole_way_from_the_answers_to_the_report(tmp_path, monkeypatch):
    """grace_check.py, export.py and run.report on one bar with a grace note only homr read"""
    import export, run
    from test_export_twice import _job
    job = _job(tmp_path, 0, (4, 4), 4); work = tmp_path / 'work'
    f, v = json.load(open(work / 'fused.json')), json.load(open(work / 'voices.json')); v.setdefault('flags', [])
    ev = lambda grace: dict(onset='0', dur='4', rest=False, pitches=[['A', 0, 4]], ties=[False], voice=1, pos=[100, 50], **({'grace': [['G', 0, 4]]} if grace else {}))
    s = f['systems'][0]
    s.update(ncol=1, lengths=['4'], repeats=[[0, 0]], metre_a=[[4, 4]], extents=[[0, 100]])
    s['staves'][0].update(top=100, bottom=140, spacing=10, clef=['G', 2, 0], bars=[dict(events=[ev(False)], status='agree', source='audiveris', L='4', a=[ev(False)], h=[ev(True)])])
    json.dump(f, open(work / 'fused.json', 'w')); json.dump(v, open(work / 'voices.json', 'w'))

    def go(module, *args):
        monkeypatch.setattr(sys, 'argv', ['x', job] + list(args))
        try:
            module.main()
        except SystemExit as e:
            assert not e.code

    def out():
        go(export, '--no-audio', '--tempo', '96'); run.report(str(tmp_path))
        got = json.load(open(tmp_path / 'out' / 'export_report.json')).get('grace_notes_unconfirmed')
        text = (tmp_path / 'out' / 'report.md').read_text()
        assert ('Grace notes nobody confirmed' in text) == bool(got) and 'at 0 places' not in text
        said = re.search(r'(\d+) were asked in this run; for (\d+) the answer', text)
        return got and (got['why'], [(p['bar'], p['stands']) for p in got['places']]), said and tuple(map(int, said.groups())), (tmp_path / 'out' / 'score.musicxml').read_text().count('<grace')
    assert out() == (('not run', [(1, False)]), None, 0)                    # export.py run alone
    crop = []
    shown = [np.zeros((9, 9), 'uint8')]
    monkeypatch.setattr(grace_check, 'crop_of', lambda *x: (shown[0], None))
    monkeypatch.setattr(grace_check, 'grace_seen', lambda *x: crop.append(1) or 'yes')
    nobody = lambda why: ((why, [(1, False)]), None, 0)
    go(grace_check, '--without', 'unreachable'); assert out() == nobody('unreachable') and not crop
    go(grace_check); assert out() == (None, (1, 0), 1) and len(crop) == 1           # the model is there
    go(grace_check, '--without', 'unreachable'); assert out() == (None, (0, 1), 1)
    go(grace_check, '--without', 'no-model'); assert out() == nobody('no-model')
    v['systems'][0]['staves'][0]['name'] = 'other'; f['note'] = 'fused anew'        # neither the picture nor the question
    json.dump(v, open(work / 'voices.json', 'w')); json.dump(f, open(work / 'fused.json', 'w'))
    assert out() == nobody('stale')
    go(grace_check, '--without', 'unreachable'); assert out() == (None, (0, 1), 1)
    go(grace_check); assert out() == (None, (0, 1), 1) and len(crop) == 1
    shown[0] = shown[0] + 1                                                         # another picture of the page
    go(grace_check, '--without', 'unreachable'); assert out() == nobody('unreachable')
    go(grace_check); assert out() == (None, (1, 0), 1) and len(crop) == 2
