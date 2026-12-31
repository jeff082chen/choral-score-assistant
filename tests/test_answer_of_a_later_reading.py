"""An answer is about a system of the piece as it is in the end. A page can be taken from a later reading of Audiveris than the first, with a system the first
does not have: what was said of that system, after it was confirmed, is found and used like any other, whatever kind of answer it is."""
import json, os, sys
from fractions import Fraction as F
import cv2, pytest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import fuse, kept, places, playing_order, questions, rules  # noqa: E402
from test_layout_rules import X0, X1, page, staff  # noqa: E402
from test_set_aside import note  # noqa: E402


@pytest.fixture
def piece(tmp_path, monkeypatch):
    """one page; its first reading has a system at 100 and one at 400, the second one at 250 too, and is taken. That one is of three bars, two in the picture
    -> a function: the piece put together with these answers"""
    import lyric_text, voices as V
    work = tmp_path / 'work'; (work / 'pages').mkdir(parents=True); cv2.imwrite(str(work / 'pages' / 'p-001.png'), page([staff(100), staff(250), staff(400)], [550, X1 - 1]))
    for v in ('', '-rect'):
        d = work / 'omr' / ('audiveris' + v) / 'p-001'; d.mkdir(parents=True); (d / 'x.mxl').write_text('')
    for name, d in (('../job.json', dict(pdf='x.pdf', work='work', pages='1')), ('staves.json', {'1': [staff(100), staff(400)]}), ('page_info.json', {'1': dict(w=1200, h=600, img_w=1200, img_h=600, dpi=72, rotate=0, pdf_sha='x')})):
        (work / name).write_text(json.dumps(d))
    later = lambda: fuse.readings.AUD_VARIANT == ''
    ev = lambda n, staff_: [dict(note(X0 + (k + .5) * (X1 - X0) / n, k), clef=['G', 2, 0], key=0, time=None, repeat=(0, 0), endings=[], voice=1, staff=1, mlen=F(1), bar=(staff_, k)) for k in range(n)]
    monkeypatch.setattr(fuse, 'read_homr', lambda *a: {k: dict(events=ev(n, k), clef=['G', 2, 0], kind=None) for k, n in enumerate((2, 3, 2) if later() else (2, 2))})
    monkeypatch.setattr(fuse, 'read_audiveris', lambda *a: {}); monkeypatch.setattr(fuse, 'audiveris_staves', lambda *a: [staff(250)] if later() else [])
    monkeypatch.setattr(fuse, 'group_systems', lambda img, st: (piece.groups(len(st)), img)); monkeypatch.setattr(V, 'ocr_words', lambda *a, **k: []); monkeypatch.setattr(V, 'margin_name', lambda *a: 'S')
    monkeypatch.setattr(lyric_text, 'read', lambda *a, **k: {}); monkeypatch.setattr(sys, 'argv', ['fuse.py', str(tmp_path / 'job.json')])
    real = fuse.taken_whole; monkeypatch.setattr(fuse, 'taken_whole', lambda m, a: 'alt' if [[t['top'] for t in s['staves']] for s in m] != [[t['top'] for t in s['staves']] for s in a] else real(m, a))

    def piece(answers=None, old=False):
        """old: confirmed by a version that did not write down where the bars are"""
        (tmp_path / 'answers.json').write_text(json.dumps(answers or {})); fuse.main(); there = json.loads((work / places.FILE).read_text()); f = json.loads((work / 'fused.json').read_text())
        if answers is None:          # this is what the user is shown, and confirms
            (work / places.KEPT).write_text(json.dumps(dict(shown={k: {x: v for x, v in g.items() if x != 'on_page' or not old} for k, g in there.items()}, places={}, ranges={})))
        return f, there, questions.answers_in_force(str(tmp_path / 'job.json'), str(work))
    piece.groups = lambda n: [[k] for k in range(n)]
    return piece


@pytest.mark.parametrize('old', [False, True])
def test_the_number_of_bars_is_used(piece, old):
    f, there, _ = piece(old=old); assert [(s['ncol'], s['staves'][0]['top']) for s in f['systems']] == [(2, 100), (3, 250), (2, 400)] and ('on_page' in there['p1.s1'])
    f, there, now = piece(dict(counts={'p1.s1': 2})); assert [s['ncol'] for s in f['systems']] == [2, 2, 2] and there['p1.s1']['bars'] == 2 and now['counts'] == {'p1.s1': 2}
    f, _, _ = piece(dict(counts={'p1.s1': 7})); assert f['systems'][1]['ncol'] == 3 and f['systems'][1]['count_read'] == {'audiveris': [], 'homr': [3], 'image:barlines': [2]}


BY_PLACE = dict(names=dict(systems={'p1.s1': dict(staves=['A'])}), change=dict(systems={'p1.s1': dict(staves=[None], changes=[{'staff': 0, 'from': 'b1', 'voices': 'A'}])}), swaps={'swaps': {'p1.s1.b0@1': ['voice:S']}},
                notes=dict(notes={'p1.s1.b2@0': [dict(staff=0, op='drop', pitches=[])]}), rests=dict(rests={'p1.s1.b2': dict(before=2)}), octaves=dict(octaves={'p1.s1': {'0': -1}}), lengths=dict(lengths={'p1.s1.b2': 3}),
                fermatas=dict(fermatas={'p1.s1.b2': [dict(has=True, onset='0', staves=[0])]}), order=dict(order=dict(left_out=[{'from': 'p1.s1.b0', 'to': 'p1.s1.b2'}])))


@pytest.mark.parametrize('old', [False, True])
@pytest.mark.parametrize('kind', BY_PLACE)
def test_what_is_kept_by_its_place_is_used(piece, kind, old):
    was, _, _ = piece(old=old); said = BY_PLACE[kind]; f, _, now = piece(said); assert {k: v for k, v in now.items() if k in said} == said
    s, t = was['systems'][1], f['systems'][1]
    if kind == 'lengths':
        assert (s['lengths'][2], t['lengths'][2], t['length_by'][2]) == (s['lengths'][2], '3', 'answer') and s['lengths'][2] != '3'
    elif kind == 'fermatas':
        assert t['staves'][0]['bars'][2]['events'][0].get('fermata') and not s['staves'][0]['bars'][2]['events'][0].get('fermata')
    elif kind == 'octaves':
        pitch = lambda x: x['staves'][0]['bars'][0]['events'][0]['pitches'][0][2]; assert pitch(t) == pitch(s) - 1


def test_a_system_said_to_be_none_of_the_piece_is_still_known(piece, monkeypatch):
    """the page is of the second reading, and so is what is left out of it: the answer has its place, and the system at 400 is written down once"""
    piece(); monkeypatch.setattr(fuse, 'taken_whole', lambda m, a: 'alt'); said = dict(systems={'p1.s1': dict(staves=['skip'])}); f, there, now = piece(said)
    assert [s['staves'][0]['top'] for s in f['systems']] == [100, 400] and now['systems'] == said['systems'] and {k: (g['number'], g['staves'][0][0]) for k, g in there.items()} == {'p1.s0': (1, 100), 'p1.s1': (None, 250), 'p1.s2': (2, 400)}


def test_what_is_kept_by_the_numbers_of_the_bars_is_used(piece, monkeypatch):
    said = dict(voices={'S': dict(bars='3-5')}, unpitched='S:3-5'); _, there, _ = piece(); at = playing_order.slots(places.systems_of(there, {})); bars = places.bars_at('3-5', at); assert bars == ['p1.s1.b0', 'p1.s1.b1', 'p1.s1.b2']
    old = dict(at=bars, of={'p1.s1': there['p1.s1']}, bars='3-5', every=True); assert places.recounted('3-5', old, piece(said)[1], at)[0] == '3-5'


def test_a_fermata_is_put_on_a_system_another_reading_has_under_another_number(piece, monkeypatch):
    """the page is of the first reading, where the system at 400 is the second; in the other it is the third. It was found twice, before the systems had their
    numbers, and a fermata the reply said was put there was left out without a word"""
    monkeypatch.setattr(fuse, 'taken_whole', lambda m, a: 'main'); piece(); f, _, now = piece(said := dict(fermatas={'p1.s1.b0': [dict(has=True, onset='0', staves=[0])]}))
    assert now['fermatas'] == said['fermatas'] and f['systems'][1]['staves'][0]['top'] == 400 and f['systems'][1]['staves'][0]['bars'][0]['events'][0].get('fermata')


@pytest.mark.parametrize('first', [True, False])
@pytest.mark.parametrize('said', [dict(lengths={'p1.s1.b1': 3}), dict(counts={'p1.s1': 2}), dict(octaves={'p1.s1': {'0': -1}})])
def test_a_record_of_before_that_holds_the_system_twice(piece, tmp_path, said, first):
    """as fuse.py wrote it down before: once more under a number no longer used. The answer goes with the one of the piece, and it is not written down twice again"""
    piece(); at = tmp_path / 'work' / places.KEPT; was = json.loads(at.read_text()); again = {'p1.s3': dict(was['shown']['p1.s1'], number=None)}
    at.write_text(json.dumps(dict(was, shown={**again, **was['shown']} if first else {**was['shown'], **again}))); _, there, now = piece(said); assert {k: now[k] for k in said} == said and list(there) == ['p1.s0', 'p1.s1', 'p1.s2']


@pytest.mark.parametrize('said, tops', [(dict(cuts=['p1.st1']), [[100], [250], [400]]), (dict(joins=['p1.st0-1']), [[100, 250, 400]])])
def test_what_is_one_system_and_what_is_two_is_used(piece, said, tops):
    """the second reading has the staves at 250 and 400 as one system, which the first one has not"""
    piece.groups = lambda n: [[0], [1, 2]] if n == 3 else [[0], [1]]; at = lambda f: [[st['top'] for st in s['staves']] for s in f['systems']]
    f, _, _ = piece(); assert at(f) == [[100], [250, 400]]
    f, there, now = piece(said); assert at(f) == tops and [[a for a, _ in g['staves']] for g in there.values()] == tops and {k: now[k] for k in said} == said and not f.get('answers_not_fitting')


@pytest.mark.parametrize('unfit', ['main', 'alt'])
@pytest.mark.parametrize('taken', ['main', 'alt'])
def test_systems_that_are_one_are_told_of_as_the_page_was_taken(piece, monkeypatch, taken, unfit):
    """the answer does not fit the systems of one of the two readings: that is said only where the page is of that one"""
    real = fuse.hand_joined

    def joined(groups, told, *a):
        if told and (unfit == 'alt') == (fuse.readings.AUD_VARIANT == ''):
            raise fuse.JoinAnswer([told[0][0]], 'no')
        return real(groups, told, *a)
    monkeypatch.setattr(fuse, 'hand_joined', joined); monkeypatch.setattr(fuse, 'taken_whole', lambda m, a: taken); f, _, _ = piece(dict(joins=['p1.st0-1']))
    assert bool(f.get('answers_not_fitting')) is (taken == unfit) and bool(places.not_fitting(f)) is (taken == unfit)


def test_a_system_only_the_reading_not_taken_has_is_not_written_down(piece, monkeypatch):
    monkeypatch.setattr(fuse, 'taken_whole', lambda m, a: 'main'); _, there, _ = piece(); assert {k: (g['number'], g['staves'][0][0]) for k, g in there.items()} == {'p1.s0': (1, 100), 'p1.s1': (2, 400)}


def test_an_answer_is_held_against_the_systems_only_when_every_reading_is_merged(piece, monkeypatch):
    """but for what a reading is put together with (rough): that goes by the systems of the reading itself, in every one of them"""
    piece(); seen = []; merge, in_force = fuse.merge, places.in_force
    monkeypatch.setattr(fuse, 'merge', lambda *a: seen.append('merged') or merge(*a))
    monkeypatch.setattr(places, 'in_force', lambda answers, work, now=None, rough=False: seen.append('reading' if rough else 'held') or in_force(answers, work, now, rough))
    piece(dict(counts={'p1.s1': 2}, fermatas={'p1.s1.b0': [dict(has=True, onset='0', staves=[0])]}, lengths={'p1.s1.b0': 3})); held = [i for i, x in enumerate(seen) if x == 'held']; assert held
    first = seen.index('held'); assert seen[:first].count('merged') == seen[:first].count('reading') - 1 == 1          # both readings put together and merged before the first of them
