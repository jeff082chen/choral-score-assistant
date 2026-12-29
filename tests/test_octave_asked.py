"""An 8 that may be printed under a treble clef is asked about (rules: octave-clef-ask), and what the user says of the octave of a staff is done (octave-answered)."""
import json, os, sys
import cv2, numpy as np, pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, answer_form, fuse, places, questions, rules, was_is  # noqa: E402
from test_clef_other_systems import B, G, ev, fused, PITCH  # noqa: E402

LOW = ['G', 2, -1]


def asked(eights, voices=('H1', 'H2'), a_oct=0, clef=G, role='voice', shift=0, answered=()):
    ss = [dict(page=n + 1, system=0, staves=[dict(slot=(n + 1, 0, 0), clef=clef, eight=e, a_oct=a_oct if n == 0 else 0)]) for n, e in enumerate(eights)]
    return {k[0]: v for k, v in fuse.eights_asked(ss, [[dict(role=role, voices=list(voices))]] * len(ss), {(n + 1, 0, 0): shift for n in range(len(ss))}, answered).items()}


@pytest.mark.parametrize('eights, kw, want', [
    ([True] * 3, {}, {1: 'image', 2: 'image', 3: 'image'}), ([True] * 4 + [False], {}, {n: 'image' for n in (1, 2, 3, 4)}),        # the staves it was seen on
    ([True] * 3 + [None], {}, {1: 'image', 2: 'image', 3: 'image'}), ([True] * 3 + [False], {}, {}), ([True] * 2, {}, {}),          # not nearly all; too few
    ([True, False, False], dict(a_oct=-1), {1: 'both'}), ([False] * 3, dict(a_oct=-1), {}), ([None] * 3, dict(a_oct=-1), {}),        # both sources on one staff; one is not enough
    ([True] * 3, dict(voices=['T']), {}), ([True] * 3, dict(voices=['Bar', 'T2']), {}), ([True] * 3, dict(role='keyboard'), {}), ([True] * 3, dict(voices=[]), {}),
    ([True] * 3, dict(clef=B), {}), ([True] * 3, dict(clef=None), {}), ([True] * 3, dict(shift=-1), {}), ([True] * 3, dict(answered={('p2.s0', 0)}), {1: 'image', 3: 'image'})])
def test_when_it_is_asked(eights, kw, want):
    assert asked(eights, **kw) == want


def test_switched_off_nothing_is_asked(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'octave-clef-ask'}); assert asked([True] * 3) == {}


def run(tmp_path, monkeypatch, said=None, name='A+S', eight=True):
    monkeypatch.setattr(fuse, 'eight_under_clef', lambda *a: eight)
    if said is not None:
        (tmp_path / 'answers.json').write_text(json.dumps(dict(octaves=said)))
    return fused(tmp_path, monkeypatch, *[(G, G, ev(G, G, G, G))] * 3, name=name)


def test_the_answer_goes_before_the_other_rules_and_ends_the_question(tmp_path, monkeypatch):
    ss, made = run(tmp_path, monkeypatch, {'p2.s0': {'0': 0}, 'p3.s0': {'0': -1}}, name='T')
    assert [s['staves'][0]['shift'] for s in ss] == [-1, 0, -1] and PITCH(ss[1], 'a') == {4} and PITCH(ss[2], 'h') == {3}
    assert (3, 'octave-answered', 'h.octave', 0, -1) in made and (1, 'tenor-octave', 'h.octave', 0, -1) in made and not any('eight_asked' in s['staves'][0] for s in ss)


def test_the_staves_asked_about_are_marked_and_not_those_answered(tmp_path, monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'octave-clef-image'})          # it settles this for a voice alone on its staff
    assert [s['staves'][0].get('eight_asked') for s in run(tmp_path, monkeypatch, name='A')[0]] == ['image'] * 3
    assert [s['staves'][0].get('eight_asked') for s in run(tmp_path, monkeypatch, {'p1.s0': {'0': -1}, 'p2.s0': {'0': 0}}, name='A')[0]] == [None, None, 'image']


def test_an_answer_for_a_staff_now_read_in_a_bass_clef_does_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(fuse, 'eight_under_clef', lambda *a: False); (tmp_path / 'answers.json').write_text(json.dumps(dict(octaves={'p2.s0': {'0': -1}})))
    ss, made = fused(tmp_path, monkeypatch, *[(B, B, ev(B, B, B, B))] * 3, name='B'); assert not any(m[1] == 'octave-answered' for m in made)


def score(why='image'):
    st = lambda clef, **kw: dict(clef=clef, top=100, bottom=140, spacing=10, bars=[dict(events=[])], **kw)
    ss = [dict(page=1, system=k, ncol=1, extents=[[100, 500]], staves=[st(G), st(G, eight_asked=why) if k else st(G), st(B)]) for k in range(3)]
    return dict(systems=ss), dict(voices=['S', 'A'], systems=[dict(page=1, system=k, staves=[dict(role='voice', voices=['S']), dict(role='voice', voices=['S', 'A']), dict(role='voice', voices=['B'])]) for k in range(3)])


def test_the_question_names_every_staff_and_can_be_answered_by_its_own_lines():
    f, v = score(); q, = [q for q in questions.find(f, v, {}) if q['kind'] == 'octave']
    assert q['clefs'] == [(1, 1), (2, 1)] and q['page'] == 1 and q['system'] == 1 and q['parts']['copy'] == ['page 1 system 2 staff 2 sounds an octave lower', 'page 1 system 3 staff 2 sounds an octave lower']
    assert 'in the picture only' in q['note'] and 'S+A' in q['note'] and 'these are the lines' in q['parts']['filling'][0]
    out = {}; told, bad, rest = answer.octaves('\n'.join(q['parts']['copy']), f, out); assert len(told) == 2 and not bad and not rest.strip() and out == dict(octaves={'p1.s1': {'1': -1}, 'p1.s2': {'1': -1}})
    f, v = score('both'); f['systems'][2]['staves'][1]['eight_asked'] = 'image'; q, = questions.eights(f['systems'], v); assert 'in the picture only' in q['note']      # one of the two seen one way only
    f, v = score('both'); del f['systems'][2]['staves'][1]['eight_asked']; q, = questions.eights(f['systems'], v); assert 'Two ways' in q['note'] and 'this is the line' in q['parts']['filling'][0]


def test_the_picture_has_the_left_end_of_every_staff(tmp_path):
    (tmp_path / 'pages').mkdir(); img = np.full((400, 1000, 3), 255, np.uint8); img[95:150, 90:200] = (0, 0, 255); cv2.imwrite(str(tmp_path / 'pages' / 'p-001.png'), img); f, _ = score()
    one, two = (questions.clef_ends(str(tmp_path), f['systems'], at) for at in ([(1, 1)], [(1, 1), (2, 1)])); assert two.shape[0] == 2 * one.shape[0] and (one == (0, 0, 255)).all(axis=2).any()
    (tmp_path / 'rect').mkdir(); cv2.imwrite(str(tmp_path / 'rect' / 'p-001.png'), np.full((400, 1000, 3), 255, np.uint8)); assert not (questions.clef_ends(str(tmp_path), f['systems'], [(1, 1)]) == (0, 0, 255)).all(axis=2).any()       # the staves were measured on the straightened page


@pytest.mark.parametrize('said, want', [('Page 1, system 2, staff 1 sounds an octave lower.', {'p1.s1': {'0': -1}}), ('p1 s2 staff 1 sounds as written', {'p1.s1': {'0': 0}}), ('第 1 頁第 2 系統第 1 行低八度', {'p1.s1': {'0': -1}}), ('第1頁第2系統第1行照寫的音高', {'p1.s1': {'0': 0}})])
def test_the_forms(said, want):
    out = {}; told, bad, _ = answer.octaves(said, score()[0], out); assert told and not bad and out['octaves'] == want


@pytest.mark.parametrize('said, why', [('page 1 system 4 staff 1 sounds an octave lower', 'no such staff'), ('page 2 system 1 staff 1 sounds an octave lower', 'no such staff'), ('page 1 system 0 staff 1 sounds an octave lower', 'no such staff'), ('page 1 system 1 staff 4 sounds an octave lower', 'no such staff'), ('page 1 system 1 staff 0 sounds an octave lower', 'no such staff'), ('page 1 system 1 staff 3 sounds an octave lower', 'no treble clef')])
def test_what_cannot_be_done_is_told(said, why):
    out = {}; told, bad, _ = answer.octaves(said, score()[0], out); assert not told and why in bad[0] and out == {}


def test_the_whole_way_from_the_words_to_the_file_and_back(tmp_path, monkeypatch, capsys):
    from test_questions_page import page
    page(tmp_path, monkeypatch); f = json.load(open(tmp_path / 'work' / 'fused.json')); s = f['systems'][0]; s['staves'][0]['clef'] = G; json.dump(f, open(tmp_path / 'work' / 'fused.json', 'w')); at = f'page {s["page"]} system 1 staff 1'
    def say(text):
        monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), text]); capsys.readouterr(); answer.main(); return capsys.readouterr().out, json.load(open(tmp_path / 'answers.json'))
    out, kept = say(f'{at} sounds an octave lower'); assert f'{at} sounds an octave lower than written' in out and f'{at}, octave: as read -> an octave lower' in out and 'settings changed' in out
    assert kept['octaves'] == {places.slot(s): {'0': -1}} and answer_form.split(kept)[1] == []
    out, kept = say(f'{at} sounds as written'); assert f'{at}, octave: an octave lower -> as written' in out and kept['octaves'] == {places.slot(s): {'0': 0}}


def test_a_yes_in_the_same_answer_does_not_let_the_run_go_on(tmp_path, monkeypatch, capsys):
    from test_questions_page import page
    page(tmp_path, monkeypatch); f = json.load(open(tmp_path / 'work' / 'fused.json')); s = f['systems'][0]; s['staves'][0]['clef'] = G; json.dump(f, open(tmp_path / 'work' / 'fused.json', 'w'))
    monkeypatch.setattr(answer.guide, 'ask', lambda *_: dict(voices=[], renames=[], reading_options=[], settings={}, confirmed=True, unclear=[]))
    def say(text):
        monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), text]); capsys.readouterr(); answer.main(); return capsys.readouterr().out, json.load(open(tmp_path / 'answers.json'))['confirmed']
    assert say('yes')[1] is True and say(f'page {s["page"]} system 1 staff 1 sounds an octave lower. yes')[1] is False
    assert 'there is no such staff' in say(f'page {s["page"]} system 1 staff 40 sounds an octave lower')[0]


def test_the_page_shows_the_left_ends_for_this_question(tmp_path, monkeypatch):
    from test_questions_page import page
    seen = []; monkeypatch.setattr(questions, 'clef_ends', lambda *a: seen.append(a[2]) or np.zeros((50, 60, 3), np.uint8))
    monkeypatch.setattr(questions, 'eights', lambda systems, voices: [dict(kind='octave', system=0, page=systems[0]['page'], clefs=[(0, 0)], note='n', whole=True, parts=questions.playing_order.parts('a?', ['h.'], ['c'], ['f.'], whole=True))])
    page(tmp_path, monkeypatch); assert seen == [[(0, 0)]]


def test_an_entry_in_another_form_is_told_and_one_without_its_place_too():
    good, bad = answer_form.split(dict(octaves={'p1.s0': {'0': -1}, 'p1.s1': {'0': 1}, 'p1.s2': {'x': -1}, 'p1.s3': [0], 'p1.b1': {'0': 0}, 'p1.s4': {'0': False}})); assert good['octaves'] == {'p1.s0': {'0': -1}} and len(bad) == 5
    a = dict(octaves={'p9.s0': {'0': -1}}); now = {'p1.s0': dict(bars=1, staves=[[0, 1]], read='v:S', number=1)}
    left, told = places.in_force(a, '/nowhere', now); assert left['octaves'] == {} and 'the octave of a staff, page 9 system 1' in told['octaves p9.s0'] and places.in_force(dict(octaves={'p1.s0': {'0': -1}}), '/nowhere', now)[1] == {}


def test_what_changes_is_told_by_the_number_of_the_system_on_its_page():
    ss = [dict(page=2, system=1), dict(page=2, system=3)]; assert was_is.of_octaves({}, dict(octaves={'p2.s3': {'0': -1, '1': 0}}), ss) == ['page 2 system 2 staff 1, octave: as read -> an octave lower', 'page 2 system 2 staff 2, octave: as read -> as written']


def test_two_systems_put_together_keep_what_was_said_of_the_octave_there():
    f, _ = score(); out = dict(octaves={'p1.s1': {'0': -1}, 'p2.s0': {'0': -1}}); tops = {1: [100, 300, 500]}
    import questions as Q; old = Q.staves_joined; Q.staves_joined = lambda *a: 'p1.st0-1'
    try:
        told, _, _ = answer.joined_systems('page 1 systems 1+2 are one system', f, out, tops)
    finally:
        Q.staves_joined = old
    assert out['octaves'] == {'p1.s1': {'0': -1}, 'p2.s0': {'0': -1}} and 'the earlier answer about a place on this page' in told[0]


@pytest.mark.parametrize('staff, now, want', [
    (dict(shift=-1, a_oct=None), -1, 'an octave lower already, as read: nothing changes'), (dict(shift=-1, a_oct=-1), 0, 'as read -> as written'), (dict(shift=0, a_oct=None), 0, 'as written already, as read: nothing changes'),
    (dict(shift=0, a_oct=0), -1, 'as read -> an octave lower'), (dict(shift=0, a_oct=-1), 0, 'as read -> as written'), ({}, -1, 'as read -> an octave lower')])
def test_an_octave_that_is_so_already_is_not_told_as_a_change(staff, now, want):
    ss = [dict(page=1, system=0, staves=[staff])]; of = lambda d: dict(octaves={'p1.s0': {'0': d}})
    assert was_is.of_octaves({}, of(now), ss) == [f'page 1 system 1 staff 1, octave: {want}']
    assert was_is.of_octaves(of(-1 - now), of(now), ss) == [f'page 1 system 1 staff 1, octave: {dict([(-1, "an octave lower"), (0, "as written")])[-1 - now]} -> {dict([(-1, "an octave lower"), (0, "as written")])[now]}']
