"""A bass or C clef read on one staff of a voice that is in the treble clef elsewhere is a misread treble clef where homr read the notes of that
staff as in a treble clef (rules: clef-other-systems). The octave of a voice is told by the same way (fuse.run)."""
import json, os, sys
from fractions import Fraction as F
import cv2, pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import decisions, fuse, review, rules, voices as V  # noqa: E402
from test_layout_rules import X0, X1, page, staff  # noqa: E402
from test_set_aside import note  # noqa: E402

G, B, C = ['G', 2, 0], ['F', 4, 0], ['C', 3, 0]
ev = lambda *clefs, rest=(): [dict(note(300 + 60 * i, (0, 0), rest=i in rest), clef=c, onset=F(i), key=0, time=None, repeat=(0, 0), endings=[], staff=1, mlen=F(4)) for i, c in enumerate(clefs)]


def fused(tmp_path, monkeypatch, *systems, name='T', roles=None):
    """a system of one staff a page. systems: (the clef Audiveris read or None, the clef homr gives the staff, its events)"""
    st = staff(100); os.makedirs(tmp_path / 'work' / 'pages', exist_ok=True); n = len(systems)
    for p in range(1, n + 1):
        cv2.imwrite(str(tmp_path / 'work' / 'pages' / f'p-{p:03d}.png'), page([st], [X1 - 1]))
    (tmp_path / 'job.json').write_text(json.dumps(dict(name='x', pdf='x.pdf', pages=list(range(1, n + 1)), work=str(tmp_path / 'work'), out=str(tmp_path / 'out')))); (tmp_path / 'work' / 'staves.json').write_text(json.dumps({str(p): [st] for p in range(1, n + 1)}))
    monkeypatch.setattr(fuse, 'read_homr', lambda w, p, s: {0: dict(events=[dict(e) for e in systems[p - 1][2]], clef=systems[p - 1][1], kind=None)})
    a_events = lambda p: [dict(note(300 + 60 * i), clef=None, onset=F(i)) for i in range(4)]
    monkeypatch.setattr(fuse, 'read_audiveris', lambda w, p, s: {0: dict(bars=[a_events(p)], extents=[(X0, X1)], repeats=[(0, 0, [])], clef=systems[p - 1][0], time=[None], kind='single', keys=[0], again=[None], key=0)})
    monkeypatch.setattr(fuse, 'audiveris_staves', lambda *a: []); monkeypatch.setattr(fuse, 'system_columns', lambda *a: ([(X0, X1)], False, None)); monkeypatch.setattr(fuse, 'group_systems', lambda img, st: ([list(range(len(st)))], img))
    monkeypatch.setattr(V, 'analyse', lambda *a, **k: ([dict(staves=[{}]) for _ in range(n)], None)); row = lambda i: [dict(role=(roles or {}).get(i, 'voice'), voices=[name])]
    monkeypatch.setattr(V, 'assign', lambda *a: ([row(i) for i in range(n)], [name], [])); import lyric_text; monkeypatch.setattr(lyric_text, 'read', lambda *a, **k: {})
    systems_ = fuse.run(str(tmp_path / 'job.json'))[0]['systems']; made = [(d['at']['page'], d['rule'], d['field'], d['before'], d['after']) for d in decisions.collect(systems_)]
    return systems_, made


GOOD = (G, G, ev(G, G, G, G)); PITCH = lambda s, k: {e['pitches'][0][2] for e in s['staves'][0]['bars'][0][k] if not e['rest']}


@pytest.mark.parametrize('read', [(None, B, ev(G, G, G, G)), (C, G, ev(G, G, G, G)), (None, C, ev(C, G, G, G, C, rest=(0,))), (B, G, ev(G, G, rest=(0, 1)))])
def test_the_staff_gets_the_treble_clef_and_the_octave_of_its_voice(tmp_path, monkeypatch, read):
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'clef-vote'})          # it settles the engines' own dispute where systems of the same size bear one of them out
    ss, made = fused(tmp_path, monkeypatch, GOOD, read, GOOD); st = ss[1]['staves'][0]; was = read[0] or read[1]
    assert st['clef'] == G and st['clef_read'] == was and not st['clef_h'] and st['shift'] == -1 and [d for d in made if d[1] == 'clef-other-systems'] == [(2, 'clef-other-systems', 'clef', was, G)]
    assert PITCH(ss[1], 'a') == {3} == PITCH(ss[0], 'a') and 'clef_read' not in ss[0]['staves'][0]
    notes = PITCH(ss[1], 'h'); assert notes in ({3}, set()) and (2, 'tenor-octave', 'h.octave', 0, -1) in made


@pytest.mark.parametrize('read', [(B, B, ev(B, B, B, B)), (None, B, ev(B, B, B, B)),                              # it does change to a bass clef
                                  (None, B, ev(B, G, G, G)), (B, B, ev(G, B, B, B)), (B, B, ev(G, G, B, B)), (B, B, ev(G, B, G, B)),     # within the staff; just half
                                  (B, None, []), (B, None, ev(None, None))])                                     # nothing from homr
def test_a_staff_that_does_change_its_clef_is_left(tmp_path, monkeypatch, read):
    ss, made = fused(tmp_path, monkeypatch, GOOD, read, GOOD); st = ss[1]['staves'][0]
    assert st['clef'] == B and 'clef_read' not in st and st['shift'] == 0 and not any(d[1] == 'clef-other-systems' for d in made)


def test_most_of_the_staves_of_the_voice_decide_and_only_voices_are_looked_at(tmp_path, monkeypatch):
    odd = (None, B, ev(G, G, G, G)); left = lambda ss: [s['staves'][0]['clef'] for s in ss]
    assert left(fused(tmp_path, monkeypatch, GOOD, odd)[0]) == [G, B]                                  # one of two is not most
    assert left(fused(tmp_path, monkeypatch, GOOD, GOOD, odd, roles={2: 'instrument'})[0]) == [G, G, B]
    assert left(fused(tmp_path, monkeypatch, GOOD, GOOD, (['percussion', 2, 0], None, ev(G, G)))[0])[2][0] == 'percussion'
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'clef-other-systems'}); assert left(fused(tmp_path, monkeypatch, GOOD, odd, GOOD)[0]) == [G, B, G]


def test_another_voice_keeps_its_octave(tmp_path, monkeypatch):
    ss, made = fused(tmp_path, monkeypatch, GOOD, (None, B, ev(G, G, G, G)), GOOD, name='A'); assert ss[1]['staves'][0]['clef'] == G and ss[1]['staves'][0]['shift'] == 0


def test_a_dispute_the_other_systems_settle_is_left_to_the_vote(tmp_path, monkeypatch):
    ss, made = fused(tmp_path, monkeypatch, GOOD, (C, G, ev(G, G, G, G)), GOOD); st = ss[1]['staves'][0]
    assert st['clef'] == G and st['shift'] == -1 and [d[1] for d in made if d[2] == 'clef'] == ['clef-vote'] and 'clef_read' not in st


def test_every_such_staff_is_on_the_review_list(tmp_path, monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', rules.SKIP | {'clef-vote'})
    ss, _ = fused(tmp_path, monkeypatch, GOOD, (C, G, ev(G, G, G, G)), GOOD, (None, B, ev(G, G, rest=(0, 1))), GOOD); rows = [dict(staves=[dict(role='voice', voices=['T'])])] * 5
    ss[3]['staves'][0]['shift'] = 0; got = review.clef_items(dict(systems=ss), rows); assert [(i['page'], i['staff'], i['bar'], i['part'], i['reason'], st is s['staves'][0]) for i, s, c, st in got] == [(2, 1, 2, 'T', 'clef-changed', True), (4, 1, 4, 'T', 'clef-changed', True)]
    assert 'sounding an octave lower: a C clef was read' in got[0][0]['why'] and 'octave' not in got[1][0]['why'] and 'a bass clef was read' in got[1][0]['why'] and 'clef-changed' in review.ORDER


def test_the_first_note_is_the_first_to_sound_in_whatever_order_homr_wrote_them(monkeypatch):
    e = lambda on, clef: dict(onset=str(on), clef=clef, rest=False); st = lambda slot, clef, *evs: dict(slot=slot, clef=clef, bars=[dict(h=list(evs))])
    ask = lambda *evs: fuse.misread_clefs([dict(staves=[s]) for s in (st((1, 0, 0), G), st((2, 0, 0), G), st((3, 0, 0), B, *evs))], [[dict(role='voice', voices=['T'])]] * 3)
    assert ask(e(10, B), e(2, G), e(3, G)) == {(3, 0, 0): B} and ask(e(3, G), e(4, G), e(2, B)) == {}


def test_the_list_of_the_job_has_the_staff_at_its_first_bar_with_notes(tmp_path, monkeypatch):
    from test_export_twice import _job
    _job(tmp_path, 0, (4, 4), 4); w = tmp_path / 'work'; f = json.load(open(w / 'fused.json')); s = f['systems'][0]; bar = lambda rest: dict(status='agree', L='4', a=None, h=None, events=[dict(onset='0', dur='4', rest=rest, voice='1', pitches=[] if rest else [['C', 0, 5]], ties=[] if rest else [False])])
    s.update(ncol=3, lengths=['4'] * 3, repeats=[[0, 0]] * 3, metre_a=[[4, 4]] * 3, extents=[[100 * c, 100 * c + 100] for c in range(3)]); s['staves'][0].update(top=100, bottom=140, spacing=10, clef=G, clef_read=B, shift=-1, bars=[bar(True), bar(False), bar(False)])
    json.dump(f, open(w / 'fused.json', 'w')); monkeypatch.setattr(sys, 'argv', ['review.py', str(tmp_path)]); review.main()
    items = json.load(open(tmp_path / 'out' / 'review' / 'review.json'))['items']; assert [(i['bar_in_system'], i['staff']) for i in items if i['reason'] == 'clef-changed'] == [(2, 1)]
    assert 'clef-changed: page' in (tmp_path / 'out' / 'review' / 'review.html').read_text()
