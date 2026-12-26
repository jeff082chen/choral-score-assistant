"""One staff alone over part of the line, in a piece whose systems have more staves: left out of the piece until the user
says it is music of it, asked about and said on the review list (voices.assign, fuse.py, questions.py, answer.py); the
first bar of a system begins where the system does, and notes that stand in no bar are said (fuse.py). Made-up systems."""
import json, os, subprocess, sys
from fractions import Fraction as F
import pytest
PIPELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline')
sys.path.insert(0, PIPELINE)
import answer, fuse, questions, readings, rules, voices  # noqa: E402
from test_layout_rules import X0, X1, page, staff  # noqa: E402


def system(n, k, x1=1000, y=1):
    return dict(page=y, system=k, ncol=1, extents=[(0, x1)], staves=[dict(spacing=10, bars=[]) for _ in range(n)])


def info(n, lyrics=5):
    return dict(staves=[dict(kind='voice', lyrics=lyrics, clef=['G', 2], label='', x0=0) for _ in range(n)], tempo=[])


def roles(systems, monkeypatch=None):
    try:
        rows, _, _ = voices.assign(dict(systems=systems), [info(len(s['staves'])) for s in systems])
    except KeyError as e:
        pytest.fail(f'the made-up system lacks {e}')
    return [[x['role'] for x in r] for r in rows]


def test_one_staff_over_part_of_the_line_among_systems_of_several_is_set_aside():
    assert roles([system(2, 0), system(2, 1), system(1, 2, 300)])[2] == ['skip']


@pytest.mark.parametrize('case', [
    [system(2, 0), system(2, 1), system(1, 2, 1000)],       # a whole line
    [system(2, 0), system(2, 1), system(1, 2, 700)],        # a little short: not under NARROW
    [system(2, 0), system(2, 1), system(2, 2, 300)],        # a short last line with all its staves
    [system(1, 0), system(1, 1), system(1, 2, 300)]])       # a piece for one staff
def test_other_systems_stay_in_the_piece(case):
    assert all('skip' not in r for r in roles(case))


ASIDE = dict(page=4, system=1, ncol=1, staves=[dict(top=0, bottom=40, spacing=10, holds=['C4 quarter'])])


def test_the_user_is_asked_and_told_what_was_read_there():
    fused = dict(systems=[system(2, 0)], set_aside=[ASIDE])
    vs = dict(systems=[dict(page=1, staves=[dict(role='voice', voices=['S']), dict(role='voice', voices=['A'])])], tempos=[[1, 0, 0, 60]])
    q, = [q for q in questions.find(fused, vs, {}) if q['kind'] == 'set aside']
    assert q['page'] == 4 and q['slot'] == 'p4.s1' and 'not in the output' in q['note'] and 'C4 quarter' in q['note']
    got = questions.asked_as(q, ASIDE, {}); assert got['lines'] == ['p4.s1: ?'] and 'such as S:' in got['filling'][0] and 'put skip' in got['filling'][1]


def test_the_answer_goes_to_the_staves_of_that_system():
    out = {}
    told, bad, rest = answer.set_aside('p4.s1: Soprano; go on', dict(set_aside=[ASIDE]), out)
    assert out == {'systems': {'p4.s1': {'staves': ['S']}}} and told and not bad and 'go on' in rest and 'p4' not in rest
    rows = [[dict(role='skip', voices=[])]]
    questions.apply_answers(rows, [dict(page=4, system=1, ncol=1)], out)
    assert rows[0][0]['role'] == 'voice' and rows[0][0]['answered']


def test_skip_said_by_the_user_is_kept_as_an_answer():
    out = {}
    answer.set_aside('p4.s1: skip', dict(set_aside=[ASIDE]), out)
    assert out['systems'] == {'p4.s1': {'staves': ['skip']}}


@pytest.mark.parametrize('said', ['p4.s2: S', 'p4.s1: S, A'])
def test_an_answer_that_does_not_fit_is_told_and_changes_nothing(said):
    out = {}
    told, bad, rest = answer.set_aside(said, dict(set_aside=[ASIDE]), out)
    assert not told and len(bad) == 1 and out == {}


def test_an_answer_about_something_else_is_left_as_it_was_written():
    assert answer.set_aside('L2 p4 s1: S, A', dict(set_aside=[ASIDE]), {}) == ([], [], 'L2 p4 s1: S, A')


def test_the_merge_keeps_what_either_fusion_set_aside_unless_the_page_taken_has_it():
    s = lambda k: dict(page=4, system=k, ncol=0, staves=[], decisions=[])
    a, b = dict(systems=[s(0)], set_aside=[ASIDE]), dict(systems=[s(0)], set_aside=[])
    assert fuse.merge(a, b)['set_aside'] == [ASIDE] == fuse.merge(b, a)['set_aside']
    both = dict(systems=[s(0), s(1)], set_aside=[])
    assert fuse.merge(both, a)['set_aside'] == []


# the first bar

def note(x, bar=0, rest=False):
    return dict(bar=bar, pos=(x, 0), rest=rest, onset=F(0), dur=F(1), pitches=[('C', 0, 4)], ties=[False], voice=1)


def columns(x, rest=False):
    sts = [dict(staff(100), x0=200), dict(staff(160), x0=X0)]
    A = {0: dict(extents=[(200, 550), (550, X1)], kind=None)}
    H = {1: dict(events=[note(x, 0, rest), note(400, 0), note(700, 1)])}
    made = []
    return fuse.system_columns([0, 1], sts, A, H, page(sts, [550, X1 - 1]), made)[0], [m[:2] for m in made]


def test_the_first_bar_begins_where_the_system_does_when_a_note_stands_before_it():
    ext, made = columns(150)
    assert ext == [(X0, 550), (550, X1)] and made == [('first-column', 'extents')]


@pytest.mark.parametrize('x, rest', [(300, False), (150, True), (X0 - 20, False)])     # inside; a rest; left of the system
def test_the_first_bar_stays_as_measured_otherwise(x, rest):
    assert columns(x, rest) == ([(200, 550), (550, X1)], [])


def test_first_column_off_leaves_it(monkeypatch):
    monkeypatch.setattr(rules, 'SKIP', {'first-column'})
    assert columns(150) == ([(200, 550), (550, X1)], [])


def test_notes_in_no_bar_are_said_and_rests_are_not():
    ev = [note(90), note(95, rest=True), note(400), note(700, 1), note(800, 2)]
    ext = [(100, 550), (550, 1000)]
    said, = fuse.in_no_bar(ev, readings.homr_bars(ev, ext), ext, 1)
    assert said.startswith('staff 2:') and '(1): C4 quarter' in said
    assert fuse.in_no_bar(ev[1:], readings.homr_bars(ev[1:], ext), ext, 1) == []


def test_a_note_homr_s_own_measure_puts_in_a_bar_is_not_lost():
    ev = [note(90), note(400), note(700, 1)]                  # as many measures as bars: the place decides nothing
    ext = [(100, 550), (550, 1000)]
    assert sum(map(len, readings.homr_bars(ev, ext))) == 3 and fuse.in_no_bar(ev, readings.homr_bars(ev, ext), ext, 0) == []


def test_a_system_the_user_answered_about_is_not_asked_about_again():
    assert fuse.not_answered([dict(page=4, system=1), dict(page=5, system=0)], {(4, 1)}) == [dict(page=5, system=0)]


# where it is said

def test_the_review_list_says_what_is_not_in_the_output(tmp_path):
    from test_review_copied import job
    job(tmp_path, 'agree')
    f = json.load(open(tmp_path / 'work' / 'fused.json')); f['set_aside'] = [ASIDE]
    json.dump(f, open(tmp_path / 'work' / 'fused.json', 'w'))
    subprocess.run([sys.executable, os.path.join(PIPELINE, 'review.py'), str(tmp_path)], check=True, capture_output=True)
    note, = [n for n in json.load(open(tmp_path / 'out' / 'review' / 'review.json'))['system_notes'] if 'p4.s1' in n['note']]
    assert (note['page'], note['system']) == (4, 2) and 'not in the output' in note['note']


def test_the_run_report_says_it_too(tmp_path):
    import run
    from test_run_report import _piece
    _piece(tmp_path)
    f = json.load(open(tmp_path / 'work' / 'fused.json')); f['set_aside'] = [ASIDE]
    json.dump(f, open(tmp_path / 'work' / 'fused.json', 'w'))
    run.report(str(tmp_path))
    assert '- page 4 system 2: One staff over part of the line (p4.s1), left out of the piece' in (tmp_path / 'out' / 'report.md').read_text()


def test_the_answer_step_takes_the_written_form_without_the_model_and_says_what_it_did(tmp_path):
    (tmp_path / 'work').mkdir(); json.dump(dict(pdf='x.pdf', mode='midi'), open(tmp_path / 'job.json', 'w'))
    json.dump(dict(systems=[], set_aside=[ASIDE]), open(tmp_path / 'work' / 'fused.json', 'w'))
    json.dump(dict(voices=['S'], systems=[]), open(tmp_path / 'work' / 'voices.json', 'w'))
    json.dump({}, open(tmp_path / 'work' / 'staves.json', 'w'))
    r = subprocess.run([sys.executable, os.path.join(PIPELINE, 'answer.py'), str(tmp_path / 'job.json'), 'p4.s1: S', '--host', 'http://localhost:1'],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert 'p4.s1: part of the piece, as S' in r.stdout and 'the system left out of page 4 (p4.s1): not in the piece -> S' in r.stdout and 'settings changed' in r.stdout
    assert json.load(open(tmp_path / 'answers.json'))['systems'] == {'p4.s1': {'staves': ['S']}}


def test_a_note_in_no_bar_reaches_the_notes_of_its_system(tmp_path, monkeypatch):
    import cv2
    from test_layout_rules import homr
    sts = [staff(100), staff(160)]
    (tmp_path / 'pages').mkdir(); cv2.imwrite(str(tmp_path / 'pages' / 'p-001.png'), page(sts, [550, X1 - 1]))
    ev = [dict(note(x, b), clef=None, key=0, time=None, repeat=(0, 0), endings=[], voice=1, staff=1, mlen=F(4)) for x, b in ((X0 - 20, 0), (300, 0), (700, 1), (800, 2))]
    monkeypatch.setattr(fuse, 'read_homr', lambda *a: {0: dict(events=ev, clef=None, kind=None)})
    monkeypatch.setattr(fuse, 'read_audiveris', lambda *a: {}); monkeypatch.setattr(fuse, 'audiveris_staves', lambda *a: [])
    monkeypatch.setattr(fuse, 'system_columns', lambda *a: ([(X0, 550), (550, X1)], False, None))
    monkeypatch.setattr(fuse, 'group_systems', lambda img, st: ([[0, 1]], img))
    s, = fuse.fuse_page(str(tmp_path), 1, sts, None, None)
    assert [c for c in s['conflicts'] if c.startswith('staff 1: notes homr read outside every bar')]


def answered(tmp, monkeypatch, capsys, said, understood=None):
    """the answer step in this process, the model's reading of the words put in place"""
    import answer
    if not (tmp / 'work').exists():
        (tmp / 'work').mkdir(); json.dump(dict(pdf='x.pdf', mode='midi'), open(tmp / 'job.json', 'w'))
        json.dump(dict(systems=[], set_aside=[ASIDE]), open(tmp / 'work' / 'fused.json', 'w'))
        json.dump(dict(voices=['S'], systems=[]), open(tmp / 'work' / 'voices.json', 'w'))
        json.dump({}, open(tmp / 'work' / 'staves.json', 'w'))
    ans = dict(voices=[], renames=[], reading_options=[], settings={}, confirmed=False, unclear=[])
    monkeypatch.setattr(answer.guide, 'ask', lambda *a: dict(ans, **(understood or {})))
    monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp / 'job.json'), said])
    answer.main()
    return json.load(open(tmp / 'answers.json')), capsys.readouterr().out


def test_an_answer_in_other_words_does_not_look_as_if_it_had_settled_it(tmp_path, monkeypatch, capsys):
    # the worst case: the model understands the words as a yes and finds nothing unclear in them
    a, out = answered(tmp_path, monkeypatch, capsys, 'yes, the short line on page 4 is a solo', dict(confirmed=True))
    assert not a.get('staves')                                       # so fuse.py asks about it again
    assert 'STILL OPEN: page 4 system 2 is still left out of the piece, and this answer does not settle it' in out
    assert '(as "p4.s1: S")' in out and '"p4.s1: skip"' in out


def test_once_it_is_answered_in_the_form_it_is_no_longer_said_to_be_open(tmp_path, monkeypatch, capsys):
    assert 'STILL OPEN' not in answered(tmp_path, monkeypatch, capsys, 'p4.s1: skip')[1]
    assert 'STILL OPEN' not in answered(tmp_path, monkeypatch, capsys, 'yes', dict(confirmed=True))[1]      # a later answer
