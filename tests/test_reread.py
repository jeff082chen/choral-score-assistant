"""read-again: a system in which notes run past the end of a bar is read once more by homr, alone (reread.py); the lengths in that bar are taken from
that reading where it fills the bar with the same notes, and nothing else is."""
import json, os, subprocess, sys
from fractions import Fraction as F
import cv2, numpy as np
import pytest
from test_cut_short import HALVES, bar, n
from test_review_copied import HERE, job
sys.path.insert(0, HERE)
import omr, readings, reread, review, rules, run, tools

L = F(4)


def note(on, dur, *pitches, **kw):
    return dict(dict(onset=F(on), dur=F(dur), rest=False, pitches=[tuple(p) for p in pitches], ties=[False] * len(pitches), voice='1', fermata=False, grace=[]), **kw)


C, D, E = ('C', 0, 5), ('D', 0, 5), ('E', 0, 5)
REST = lambda on, dur: note(on, dur, rest=True)


def test_the_lengths_are_taken_where_they_fill_the_bar():
    got = reread.filled([note(0, 3, C), note(3, 2, D)], [note(0, 2, C), note(2, 2, D)], L); assert [(e['onset'], e['dur'], e['pitches']) for e in got] == [(0, 2, [C]), (2, 2, [D])]


@pytest.mark.parametrize('again', [[], [note(0, 2, C), note(2, 1, D)], [note(0, 2, C), note(2, 3, D)], [note(0, 2, C), note(2, 2, E)], [note(0, 2, D), note(2, 2, C)], [note(0, 4, C)],
                                   [note(0, 2, C), note(2, 1, D), note(3, 1, D)]])
def test_nothing_is_taken_where_it_does_not_fill_the_bar_or_has_other_notes(again):
    assert reread.filled([note(0, 3, C), note(3, 2, D)], again, L) is None


def test_a_note_keeps_its_ties_fermata_and_grace_notes_and_none_comes_from_the_second_reading():
    old = [note(0, 3, C, E, ties=[True, False], fermata=True, grace=['g']), note(3, 2, D)]
    got = reread.filled(old, [note(0, 2, C, E, ties=[False, True]), note(2, 2, D, ties=[True], fermata=True, grace=['x'])], L)
    assert [(e['ties'], e['fermata'], e['grace']) for e in got] == [([True, False], True, ['g']), ([False], False, [])] and old[0]['dur'] == 3


def test_a_chord_whose_notes_get_other_lengths_is_parted():
    got = reread.filled([note(0, 5, C, E, ties=[True, False], grace=['g'])], [note(0, 2, C), note(0, 4, E)], L)
    assert [(e['dur'], e['pitches'], e['ties'], e['grace']) for e in got] == [(2, [C], [True], ['g']), (4, [E], [False], [])]


def test_two_heads_of_one_note_stay_two():
    got = reread.filled([note(0, 5, C), note(0, 5, C, voice='2')], [note(0, 4, C)], L); assert [(e['dur'], e['voice']) for e in got] == [(4, '1'), (4, '2')]


def test_the_rests_are_those_of_the_second_reading():
    got = reread.filled([note(0, 3, C), REST(3, 1), note(4, 2, D)], [note(0, 1, C), REST(1, 1), note(2, 2, D)], L); assert [(e['onset'], e['dur'], e['rest']) for e in got] == [(0, 1, False), (1, 1, True), (2, 2, False)]


# ---- which systems, and where they are cut out
def system(bars, page=1, no=0, top=100, sp=10):
    staves = [dict(top=top + 100 * k, bottom=top + 100 * k + 4 * sp, spacing=sp, x0=0, bars=[dict(L=L, events=ev) for ev in by]) for k, by in enumerate(bars)]
    return dict(page=page, system=no, ncol=len(bars[0]), lengths=[L] * len(bars[0]), extents=[(100 * i, 100 * i + 100) for i in range(len(bars[0]))], staves=staves)


LONG, GOOD = [note(0, 3, C), note(3, 2, D)], [note(0, 2, C), note(2, 2, D)]


def test_a_rest_past_the_end_is_not_over_long_and_a_filled_system_is_still_wanted():
    a, b, c = system([[GOOD, LONG]]), system([[GOOD, [note(0, 4, C), REST(4, 1)]]]), system([[GOOD]]); c['staves'][0]['bars'][0]['read_again'] = True
    assert reread.wanted([a, b, c]) == [a, c]


def test_the_length_is_that_of_the_system_not_what_the_bar_of_another_fusion_says():
    s = system([[LONG]]); s['staves'][0]['bars'][0]['L'] = F(5); assert reread.wanted([s]) == [s]


@pytest.mark.parametrize('others, want', [([], (20, 220)), ([dict(top=-160)], (20, 220)), ([dict(top=0)], (70, 220)), ([dict(top=200)], (20, 170)), ([dict(top=0), dict(top=200)], (70, 170))])
def test_a_system_is_cut_to_the_middle_to_its_neighbours_or_eight_spacings(others, want):
    s = system([[LONG]]); assert reread.cut(s, [s] + [system([[GOOD]], **o) for o in others]) == want


def test_a_system_at_the_edge_of_the_page_is_cut_there():
    s = system([[LONG]], top=30); assert reread.cut(s, [s]) == (0, 150)


# ---- what is taken from the second reading
def read_as(monkeypatch, tmp_path, systems, rows, why=None):
    folder, y0, _ = reread.cuts(systems)[id(systems[0])]; d = tmp_path / 'omr' / reread.FOLDER; (d / folder).mkdir(parents=True); json.dump({folder: dict(why=why)}, open(d / 'status.json', 'w'))
    seen = []

    def homr(path, staves):
        seen.append((path, [x['lines'][2] for x in staves])); return {k: dict(events=[dict(e, pos=(100 * c + 50, 5), bar=(0, c)) for c, evs in enumerate(by) for e in evs]) for k, by in rows.items()}
    monkeypatch.setattr(readings, 'homr_in', homr); return seen, str(d / folder), y0


def test_only_the_over_long_bar_changes(tmp_path, monkeypatch):
    s = system([[GOOD, LONG], [LONG, GOOD]]); seen, folder, y0 = read_as(monkeypatch, tmp_path, [s], {0: [[note(0, 4, E)], [note(0, 1, C), note(1, 3, D)]], 1: [[note(0, 4, E)], [note(0, 4, E)]]})
    told = reread.fill(str(tmp_path), [s]); a, b = s['staves']
    assert a['bars'][0] == dict(L=L, events=GOOD) and b['bars'] == [dict(L=L, events=LONG), dict(L=L, events=GOOD)]
    assert a['bars'][1]['read_again'] and [e['dur'] for e in a['bars'][1]['events']] == [1, 3]
    assert told == [dict(page=1, system=0, over=2, filled=1, why=None)] and seen == [(folder, [120 - y0, 220 - y0])]


def test_a_rest_taken_stands_at_its_place_on_the_page(tmp_path, monkeypatch):
    s = system([[LONG]]); _, _, y0 = read_as(monkeypatch, tmp_path, [s], {0: [[note(0, 1, C), REST(1, 1), note(2, 2, D)]]}); reread.fill(str(tmp_path), [s])
    assert [e['pos'][1] for e in s['staves'][0]['bars'][0]['events'] if e['rest']] == [5 + y0]


def test_a_staff_the_second_reading_did_not_find_stays(tmp_path, monkeypatch):
    s = system([[LONG]]); read_as(monkeypatch, tmp_path, [s], {}); assert reread.fill(str(tmp_path), [s])[0]['filled'] == 0 and s['staves'][0]['bars'][0]['events'] == LONG


def test_a_system_that_could_not_be_read_keeps_what_it_has_and_is_told(tmp_path, monkeypatch):
    s = system([[LONG]]); seen, *_ = read_as(monkeypatch, tmp_path, [s], {0: [GOOD]}, why='timed out')
    assert reread.fill(str(tmp_path), [s]) == [dict(page=1, system=0, over=1, filled=0, why='timed out')] and not seen and 'read_again' not in s['staves'][0]['bars'][0]


def test_a_system_not_read_yet_waits(tmp_path):
    s = system([[LONG]]); assert reread.fill(str(tmp_path), [s]) == [] == reread.fill(str(tmp_path), [system([[GOOD]])])


# ---- reading them
def piece(tmp_path, monkeypatch, systems, results):
    (tmp_path / 'work' / 'pages').mkdir(parents=True); cv2.imwrite(str(tmp_path / 'work' / 'pages' / 'p-001.png'), np.full((900, 300), 200, np.uint8))
    json.dump(dict(pdf='score.pdf', work='work'), open(tmp_path / 'job.json', 'w')); json.dump(dict(systems=systems), open(tmp_path / 'work' / 'fused.json', 'w'), default=str)
    ran = []

    def run_page(engine, exe, img, outdir, timeout, *a):
        ran.append((engine, cv2.imread(img, 0).shape, timeout)); os.makedirs(outdir); why, code = results[min(len(ran), len(results)) - 1]
        if why is None:
            open(os.path.join(outdir, 'cut.musicxml'), 'w').write('x')
        return dict(code=code, why=why, musicxml=[os.path.join(outdir, 'cut.musicxml')] if why is None else None)
    monkeypatch.setattr(omr, 'run_page', run_page); monkeypatch.setattr(omr, 'find_homr', lambda: 'homr'); monkeypatch.setattr(tools, 'homr_number', lambda exe: '1')
    monkeypatch.setattr(sys, 'argv', ['reread.py', str(tmp_path / 'job.json')]); return ran


def two(): return [system([[LONG]]), system([[GOOD]], no=1, top=300), system([[LONG]], no=2, top=500)]


def test_each_over_long_system_is_read_once(tmp_path, monkeypatch):
    ran = piece(tmp_path, monkeypatch, two(), [(None, 0)]); reread.main(); assert ran == [('homr', (200, 300), 120)] * 2
    st = reread.status(str(tmp_path / 'work')); assert sorted(st) == ['p-001-20-220', 'p-001-420-620'] and all(x['why'] is None for x in st.values())
    assert os.listdir(tmp_path / 'work' / 'omr' / reread.FOLDER / 'p-001-20-220') == ['cut.musicxml']
    reread.main(); assert len(ran) == 2


@pytest.mark.parametrize('change', ['image', 'version', 'gone'])
def test_it_is_read_again_where_the_page_or_the_engine_is_another_or_the_reading_is_gone(tmp_path, monkeypatch, change):
    ran = piece(tmp_path, monkeypatch, two()[:1], [(None, 0)]); reread.main()
    if change == 'image':
        cv2.imwrite(str(tmp_path / 'work' / 'pages' / 'p-001.png'), np.full((900, 300), 100, np.uint8))
    elif change == 'version':
        monkeypatch.setattr(tools, 'homr_number', lambda exe: '2')
    else:
        import shutil; shutil.rmtree(tmp_path / 'work' / 'omr' / reread.FOLDER / 'p-001-20-220')
    reread.main(); assert len(ran) == 2


def test_a_failure_is_kept_with_its_reason_and_tried_again_the_next_time(tmp_path, monkeypatch):
    ran = piece(tmp_path, monkeypatch, two()[:1], [('crashed: X', 1), (None, 0)]); reread.main(); assert [x['why'] for x in reread.status(str(tmp_path / 'work')).values()] == ['crashed: X']
    reread.main(); assert len(ran) == 2 and [x['why'] for x in reread.status(str(tmp_path / 'work')).values()] == [None]


def test_after_two_that_took_too_long_the_others_are_not_tried(tmp_path, monkeypatch):
    many = [system([[LONG]], no=k, top=60 + 160 * k) for k in range(4)]; ran = piece(tmp_path, monkeypatch, many, [('timed out', 'timeout')]); reread.main()
    assert len(ran) == 2 and [x['why'][:9] for x in reread.status(str(tmp_path / 'work')).values()] == ['timed out'] * 2 + ['not tried'] * 2


def test_after_failures_of_another_kind_they_are(tmp_path, monkeypatch):
    many = [system([[LONG]], no=k, top=60 + 160 * k) for k in range(4)]; ran = piece(tmp_path, monkeypatch, many, [('crashed: X', 1)]); reread.main(); assert len(ran) == 4


def test_without_homr_it_says_so(tmp_path, monkeypatch):
    ran = piece(tmp_path, monkeypatch, two(), [(None, 0)]); monkeypatch.setattr(omr, 'find_homr', lambda: None); reread.main()
    assert not ran and {x['why'] for x in reread.status(str(tmp_path / 'work')).values()} == {'homr is not installed'}


# ---- the review list and the report
def listed(tmp, b):
    job(tmp, 'agree', more=[[json.loads(json.dumps(b, default=str))], [bar(HALVES, HALVES, 'agree')]])
    subprocess.run([sys.executable, os.path.join(HERE, 'review.py'), str(tmp)], check=True, capture_output=True)
    return [x for x in json.load(open(tmp / 'out' / 'review' / 'review.json'))['items'] if x['bar'] == 4]


@pytest.mark.parametrize('status, more', [('agree', ''), ('prior', '; before, ' + review.WHY['prior'])])
def test_a_bar_filled_so_is_listed_with_its_own_reason(tmp_path, status, more):
    got = listed(tmp_path, dict(bar(HALVES, HALVES, status), read_again=True)); assert [(x['reason'], x['why']) for x in got] == [('read-again', review.WHY['read-again'] + more)]


def test_the_report_says_what_came_of_it():
    assert run.read_again_said([]) == []
    got = run.read_again_said([dict(page=3, system=0, over=2, filled=1, why=None), dict(page=5, system=1, over=1, filled=0, why='timed out')])
    assert '3 bars of one staff in 2 systems' in got[3] and '; 1 of the bars' in got[3] and got[4:] == ['- page 5 system 2 could not be read again (timed out): its bars stay as they were.']
