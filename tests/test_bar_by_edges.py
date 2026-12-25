"""bar-by-edges: a bar of a staff on which Audiveris counts other bars than the system has is placed by its two edges (fuse.by_edges); it is used only
where homr read nothing or what does not fill the bar, counts as not there in all else, and is listed for review (corrections.placed_taken)."""
import json, os, subprocess, sys
from fractions import Fraction as F
import cv2, numpy as np
import pytest
from test_cut_short import HALVES, bar, n
from test_review_copied import HERE, job
sys.path.insert(0, HERE)
import corrections, decisions, fuse, review, rules

SP = 10
EXT = [(100, 400), (400, 700), (700, 1000)]
G = ['G', 2, 0]


def staff(top):
    return dict(lines=[top + k * SP for k in range(5)], spacing=SP, x0=100, x1=1000)


def ev(on, dur, step='C', octave=5, x=None, k=0):
    return dict(onset=F(on), dur=F(dur), rest=False, pitches=[(step, 0, octave)], ties=[False], voice='1', grace=[], pos=None if x is None else (x, 0), bar=(0, k),
                key=0, repeat=(0, 0), endings=[], time=None, whole_rest=False)


def aud(bars, extents, **kw):
    m = len(bars)
    return dict(dict(clef=G, bars=bars, lengths=[F(4)] * m, extents=extents, kind='single', repeats=[(0, 0, [])] * m, time=[None] * m, tempo=[None] * m, key=0, keys=list(range(m)), again=[False] * m), **kw)


def homr(step, durs=(2, 2, 2)):
    """two notes of these lengths in each bar"""
    return dict(clef=G, kind=None, events=[ev(q * d, d, step, x=a + 50 + 100 * q, k=k) for k, ((a, _), d) in enumerate(zip(EXT, durs)) for q in (0, 1)])


WHOLE = lambda step: [ev(0, 4, step)]


def page(tmp_path, monkeypatch, second, below=None, first=None, glyph=False, shifts=None):
    """a page of two staves: the upper one is read alike by both engines, four quarters a bar; second: Audiveris' reading of the lower one"""
    (tmp_path / 'pages').mkdir(exist_ok=True); cv2.imwrite(str(tmp_path / 'pages' / 'p-001.png'), np.full((300, 1050), 255, np.uint8))
    sts = [staff(100), staff(200)]; upper = homr('E'); both = [[e for e in upper['events'] if e['bar'][1] == k] for k in range(3)]
    monkeypatch.setattr(fuse, 'audiveris_staves', lambda work, page: [])
    monkeypatch.setattr(fuse, 'read_audiveris', lambda work, page, staves: {0: first or aud(both, EXT), 1: second})
    monkeypatch.setattr(fuse, 'read_homr', lambda work, page, staves: {0: upper, 1: below or homr('C', (1, 2, 2))})
    monkeypatch.setattr(fuse, 'group_systems', lambda img, staves: ([[0, 1]], img))
    monkeypatch.setattr(fuse, 'joined_groups', lambda groups, staves, b: ([[0, 1]], {}))
    monkeypatch.setattr(fuse, 'system_columns', lambda idx, staves, A, H, b, made: (EXT, False, None))
    monkeypatch.setattr(fuse, 'repeat_glyph', lambda img, a, b, xa, xb, sp: glyph and a == 200 and xa == 100)
    return fuse.fuse_page(str(tmp_path), 1, sts, None, shifts)[0]


FIRST_ONLY = aud([WHOLE('A'), WHOLE('B')], [(100, 400), (400, 1000)])        # two bars where the system has three: the first stands in its place


def test_the_bar_whose_edges_fit_is_used_and_the_others_are_not(tmp_path, monkeypatch):
    s = page(tmp_path, monkeypatch, FIRST_ONLY); st = s['staves'][1]
    assert [fuse.notes_of(b['a']) if b['a'] else None for b in st['bars']] == [fuse.notes_of(WHOLE('A')), None, None]
    assert [b.get('placed') for b in st['bars']] == ['single-invalid', None, None] and [b['a_key'] for b in st['bars']] == [0, None, None] and st['engines'] == ['homr']
    assert [(d['before'], d['after'], d['at']['col']) for d in decisions.collect([s]) if d['rule'] == 'bar-by-edges'] == [(0, 1, 0)]


def test_a_staff_with_as_many_bars_as_the_system_is_as_before(tmp_path, monkeypatch):
    s = page(tmp_path, monkeypatch, aud([WHOLE('A')] * 3, EXT)); assert all(b['a'] and 'placed' not in b for b in s['staves'][1]['bars'])


@pytest.mark.parametrize('events', [[ev(0, 3, 'A')], [ev(0, 5, 'A')], [dict(ev(0, 4), rest=True, pitches=[])], []])
def test_a_bar_that_does_not_fill_the_length_or_has_no_note_is_not_used(tmp_path, monkeypatch, events):
    s = page(tmp_path, monkeypatch, aud([events, WHOLE('B')], [(100, 400), (400, 1000)])); assert s['staves'][1]['bars'][0]['a'] is None and s['lengths'] == [F(4)] * 3



@pytest.mark.parametrize('durs, used', [((1, 2, 2), True), ((2, 2, 2), False), ((3, 2, 2), True)])
def test_only_where_what_homr_read_does_not_fill_the_bar(tmp_path, monkeypatch, durs, used):
    b = page(tmp_path, monkeypatch, FIRST_ONLY, below=homr('C', durs))['staves'][1]['bars'][0]
    assert (b['a'] is not None, b.get('placed'), b['h'] is not None) == (used, 'single-invalid' if used else None, True)


def test_where_homr_read_nothing_it_is_used_alone(tmp_path, monkeypatch):
    h = homr('C'); h['events'] = [e for e in h['events'] if e['bar'][1]]
    s = page(tmp_path, monkeypatch, FIRST_ONLY, below=h); fuse.decide(s); b = s['staves'][1]['bars'][0]; assert b['placed'] == 'missing' and b['h'] is None and b['status'] == 'single'


def test_where_homr_fills_the_bar_once_a_dot_that_is_not_printed_is_gone_it_is_not(tmp_path, monkeypatch):
    monkeypatch.setattr(fuse, 'undot', lambda img, eh, L, sp: [dict(e, onset=F(2 * i), dur=F(2)) for i, e in enumerate(eh)])
    assert 'placed' not in page(tmp_path, monkeypatch, FIRST_ONLY)['staves'][1]['bars'][0]


def test_it_is_brought_to_the_octave_of_its_staff(tmp_path, monkeypatch):
    b = page(tmp_path, monkeypatch, FIRST_ONLY, shifts={(1, 0, 1): -1})['staves'][1]['bars'][0]; assert [p[2] for e in b['a'] for p in e['pitches']] == [4]


def test_it_has_no_say_in_the_length(tmp_path, monkeypatch):
    quiet = aud([[], [], []], EXT); s = page(tmp_path, monkeypatch, aud([[ev(0, 3, 'A')], WHOLE('B')], [(100, 400), (400, 1000)]), below=homr('C', (2, 2, 2)), first=quiet)
    assert s['lengths'][0] == F(4) and s['staves'][1]['bars'][0]['a'] is None


def test_the_sign_repeat_the_bar_before_stands_over_it(tmp_path, monkeypatch):
    b = page(tmp_path, monkeypatch, FIRST_ONLY, glyph=True)['staves'][1]['bars'][0]; assert 'placed' not in b and b['again'] and not b['a']


def test_a_bar_audiveris_reads_as_that_sign_is_not_placed(tmp_path, monkeypatch):
    b = page(tmp_path, monkeypatch, dict(FIRST_ONLY, again=[True, False]))['staves'][1]['bars'][0]; assert 'placed' not in b and not b['again'] and b['a'] is None


def test_switched_off_nothing_is_placed(tmp_path, monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'bar-by-edges'}); assert all(b['a'] is None for b in page(tmp_path, monkeypatch, FIRST_ONLY)['staves'][1]['bars'])


@pytest.mark.parametrize('extents, want', [([(100, 400), (400, 1000)], {0}), ([(120, 420), (420, 1000)], {0}), ([(121, 400), (400, 1000)], set()), ([(100, 421), (421, 1000)], set()),
                                           ([(80, 380), (680, 1000)], {0, 2}), (None, set()), ([(100, 400)], set())])
def test_both_edges_within_two_spacings(extents, want):
    got = fuse.by_edges(aud([WHOLE('A'), WHOLE('B')], extents), EXT, SP); assert set(got) == want
    assert 2 not in want or got[2] == (WHOLE('B'), 1)


# ---- the review list
def placed(status='rule-length', source='audiveris', h=HALVES, **kw):
    return dict(bar(HALVES if status == 'agree' else [n(0, 4, 'E')], h, status), source=source, placed='single-invalid', **kw)


def test_only_a_bar_taken_against_homr():
    assert corrections.placed_taken(placed()) and not corrections.placed_taken(dict(placed(), placed=None))
    assert not corrections.placed_taken(placed(h=[n(0, 4, 'E')])) and not corrections.placed_taken(placed(source='homr'))


def listed(tmp, b):
    job(tmp, 'agree', more=[[json.loads(json.dumps(b, default=str))], [bar(HALVES, HALVES, 'agree')]])
    subprocess.run([sys.executable, os.path.join(HERE, 'review.py'), str(tmp)], check=True, capture_output=True)
    return [x for x in json.load(open(tmp / 'out' / 'review' / 'review.json'))['items'] if x['bar'] == 4]


def test_it_is_listed_with_its_reason(tmp_path):
    got = listed(tmp_path, placed()); assert [(x['reason'], x['why']) for x in got] == [('bar-placed', review.WHY['bar-placed'])]


def test_a_bar_listed_for_another_reason_keeps_it_and_says_this_too(tmp_path):
    got = listed(tmp_path, placed(h=None, L='3')); assert got[0]['reason'] == 'past-end' and got[0]['why'].endswith('; ' + review.WHY['bar-placed'])


def test_a_bar_that_was_not_placed_is_not_listed(tmp_path):
    assert listed(tmp_path, dict(placed(), placed=None)) == []


# ---- in all else it counts as not there
Q = [n(0, 1, 'E'), n(1, 3, 'F')]


def two(a, h, **kw):
    f = lambda evs: None if evs is None else [dict(e, onset=F(e['onset']), dur=F(e['dur']), pitches=[tuple(p) for p in e['pitches']]) for e in evs]
    return dict(a=f(a), h=f(h), L=F(4), **kw)


@pytest.mark.parametrize('kw, want', [({}, 'rule-doubling'), (dict(placed='single-invalid'), 'prior')])
def test_it_supports_no_other_staff(kw, want):
    s = dict(ncol=1, staves=[dict(bars=[b]) for b in (two(Q, Q, **kw), two(Q, HALVES))]); fuse.decide(s); assert s['staves'][1]['bars'][0]['status'] == want


FILLED = dict(bar(Q, [n(0, 3, 'E')], 'rule-length'), source='audiveris', placed='single-invalid')


def one(first, second):
    f = lambda b: dict(systems=[dict(page=1, system=0, ncol=1, lengths=[F(4)], decisions=[], staves=[dict(top=0, bottom=40, spacing=10, clef=G, bars=[dict(b)])])])
    return fuse.merge(f(first), f(second))['systems'][0]['staves'][0]['bars'][0]


@pytest.mark.parametrize('status', ['agree', 'rule-length', 'prior', 'single'])
def test_a_merge_takes_the_bar_it_would_take_without(status):
    other = bar(HALVES, HALVES if status == 'agree' else None if status == 'single' else Q, status)
    for b in (one(FILLED, other), one(other, FILLED)):
        assert b['status'] == status and 'placed' not in b and [(x['reason'], corrections.notes_of(x['taken'])) for x in b['doubted_there'] if x['reason'] == 'single-invalid'] == \
            [('single-invalid', corrections.notes_of([n(0, 3, 'E')]))]


EMPTY, UNFILLED = dict(bar([], None, 'missing'), a=None), dict(bar([n(0, 3, 'E')], None, 'single-invalid', 'homr'))


@pytest.mark.parametrize('gap, status', [(EMPTY, 'missing'), (UNFILLED, 'single-invalid')])
def test_a_gap_is_filled_from_whichever_fusion_placed_the_bar(gap, status):
    full = dict(FILLED, placed=status)
    assert one(gap, full)['placed'] == status and one(full, gap)['placed'] == status
    assert fuse.better_evidence(full, gap) and not fuse.better_evidence(gap, full, True)


def test_but_not_where_the_two_give_it_other_lengths():
    assert not fuse.better_evidence(dict(FILLED, L='3'), UNFILLED)


def test_where_homr_has_the_same_notes_the_two_agree_and_nothing_is_in_doubt():
    same = dict(bar([n(0, 3), dict(n(3, 1), rest=True, pitches=[])], [n(0, 3)], 'agree'), source='audiveris', placed='single-invalid')
    assert not corrections.placed_taken(same) and corrections.doubted(same) is None and corrections.doubted(FILLED) == 'single-invalid'


def key_system(a_keys, h_keys, placed=()):
    bars = lambda ka, kh: [dict(a_key=k, events=[], h=[dict(ev(0, 4), key=kh)], **(dict(placed='missing') if c in placed else {})) for c, k in enumerate(ka)]
    return dict(page=1, system=0, ncol=2, conflicts=[], staves=[dict(clef=G, key=None, key_h=kh, role='voice', bars=bars(ka, kh)) for ka, kh in zip(a_keys, h_keys)])


def test_its_key_has_no_vote():
    s = key_system([(3, 3)] * 4, [1] * 4, placed=(0, 1)); fuse.system_key([s]); assert [st['key'] for st in s['staves']] == [1] * 4 and not s['conflicts']
    s = key_system([(3, 3)] * 4, [1] * 4); fuse.system_key([s]); assert s['conflicts']


@pytest.mark.parametrize('placed, found', [((1,), False), ((), True)])
def test_nor_has_it_one_on_a_change_inside_the_system(placed, found):
    s = key_system([(None, 3)] * 4, [1] * 4, placed=placed)
    for st in s['staves']:
        st['bars'][1]['h'] = []
    fuse.system_key([s]); assert any('key' in b for st in s['staves'] for b in st['bars']) == found
