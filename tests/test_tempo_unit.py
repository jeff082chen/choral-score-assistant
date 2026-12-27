"""Which note a metronome mark counts (voices.note_value), and what is said where it was not made out."""
import json, os, sys
from fractions import Fraction as F
import cv2, numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import voices


def unit(draw, dot=False):
    """note_value of a glyph drawn on an empty picture (a note about 80 px high, its head 28 wide)"""
    im = np.zeros((140, 160), np.uint8)
    draw(im)
    if dot:
        cv2.circle(im, (72, 100), 4, 1, -1)
    n, lab, st, _ = cv2.connectedComponentsWithStats(im, connectivity=8)
    comps = [dict(i=i, x=int(st[i][0]), y=int(st[i][1]), w=int(st[i][2]), h=int(st[i][3])) for i in range(1, n)]
    return voices.note_value(max(comps, key=lambda c: c['h']), comps, lab, 110)


def head(im, y=100, hollow=False):
    cv2.ellipse(im, (44, y), (14, 10), 0, 0, 360, 1, 3 if hollow else -1)


def quarter(im):
    head(im); cv2.rectangle(im, (55, 25), (58, 100), 1, -1)


def half(im):
    head(im, hollow=True); cv2.rectangle(im, (55, 25), (58, 100), 1, -1)


def flag(im, low):
    """a flag from the top of the stem to the right, its end hanging down to y = low"""
    cv2.line(im, (57, 28), (74, 55), 1, 6); cv2.line(im, (74, 55), (74, low), 1, 4)


def eighth(im):
    quarter(im); flag(im, 65)


def eighth_with_a_long_flag(im):
    quarter(im); flag(im, 98)          # down beside the head: 049-03


def sixteenth(im):
    quarter(im); cv2.line(im, (57, 28), (74, 45), 1, 4); cv2.line(im, (57, 46), (74, 63), 1, 4)


def eighth_stem_down(im):
    head(im, 40); cv2.rectangle(im, (30, 40), (33, 115), 1, -1)          # the stem on the left: the flag stays under the head
    cv2.line(im, (32, 112), (50, 88), 1, 6); cv2.line(im, (50, 88), (50, 75), 1, 4)


def test_notes_without_a_flag():
    assert unit(quarter) == (1, True) and unit(half) == (2, True)
    assert unit(quarter, dot=True) == (F(3, 2), True)


def test_a_flag_makes_an_eighth_also_where_it_hangs_down_beside_the_head():
    assert unit(eighth) == (F(1, 2), True)
    assert unit(eighth_with_a_long_flag) == (F(1, 2), True)


def test_a_flag_under_a_hanging_stem_is_not_sure():
    assert unit(eighth_stem_down) == (1, False)
    down = lambda im: (head(im, 40), cv2.rectangle(im, (30, 40), (33, 115), 1, -1))
    assert unit(down) == (1, True)


def test_the_head_beside_a_hanging_stem_is_not_counted_as_a_flag():
    wide = lambda im: (head(im, 40), cv2.rectangle(im, (30, 40), (33, 115), 1, -1), cv2.line(im, (32, 112), (76, 90), 1, 4))
    assert unit(wide) == (F(1, 2), True)


def test_a_note_with_two_flags_is_not_sure():
    assert unit(sixteenth) == (F(1, 2), False)


def test_a_glyph_that_shows_neither_a_stem_alone_nor_a_flag_is_not_sure():
    assert unit(lambda im: cv2.rectangle(im, (50, 30), (54, 100), 1, -1)) == (1, False)          # a stem cut off from its head
    assert unit(lambda im: cv2.rectangle(im, (40, 30), (80, 100), 1, -1)) == (1, False)          # no note


def test_an_unsure_unit_is_marked_and_a_sure_one_is_not():
    got = voices.tempo_events([], [(110, 72, F(1), True), (600, 60, F(1), False)], [(100, 500), (500, 900)], 20)
    assert ['unit_unsure' in e for e in got] == [False, True] and got[1]['unit_unsure'] is True


def test_the_question_at_the_opening(tmp_path, monkeypatch):
    from test_sections import _ask, _question_job

    def ask(name, events, answers=None):
        d = tmp_path / name; d.mkdir()
        job = _question_job(d, tempos=[[1, 0, e['col'], e['printed']] for e in events])
        p = d / 'work' / 'voices.json'; v = json.load(open(p))
        v['systems'][0]['evidence'] = dict(tempo=events); json.dump(v, open(p, 'w'))
        if answers:
            json.dump(answers, open(d / 'answers.json', 'w'))
        return _ask(job, d, monkeypatch)
    mark = lambda **k: dict(x=1, kind='mark', bpm=68.0, printed=68, unit='1', col=0, **k)
    code, md, qs = ask('unsure', [mark(unit_unsure=True)]); md = ' '.join(md.split())
    assert 'you can say so too, with quarter in place of NOTE' in md and 'a copy or a scan can fill a hollow one' in md
    assert code == 3 and [q['kind'] for q in qs] == ['tempo']
    assert 'The tempo number 68 was read' in md and '"tempo NOTE = 68"' in qs[0]['note'] and 'tempo NOTE = 68' in md and 'in place of NOTE: eighth, quarter, dotted quarter, half or dotted half.' in md and 'No tempo number was read' not in md
    assert ask('sure', [mark()])[0] == 0
    assert ask('later one unsure', [mark(), mark(unit_unsure=True)])[0] == 0          # said in the report, not asked
    assert ask('answered', [mark(unit_unsure=True)], dict(settings=dict(tempo=34)))[0] == 0


def test_the_report_names_every_unsure_mark(tmp_path):
    import run
    from test_run_report import _piece
    _piece(tmp_path); p = tmp_path / 'out' / 'export_report.json'
    run.report(str(tmp_path)); assert 'Tempo marks whose note' not in (tmp_path / 'out' / 'report.md').read_text()
    e = json.load(open(p)); e['tempo_unit_unsure'] = [dict(bar=9, page=2, printed=104, bpm=104.0)]; json.dump(e, open(p, 'w'))
    run.report(str(tmp_path)); t = (tmp_path / 'out' / 'report.md').read_text()
    assert '## Tempo marks whose note was not made out' in t and '- bar 9 (page 2): 104, played as 104 quarter notes a minute' in t


def test_export_lists_the_unsure_marks():
    import export
    bars = [dict(page=1), dict(page=2)]
    marks = {1: [dict(kind='mark', printed=60, bpm=60.0, unit_unsure=True), dict(kind='slower')], 0: [dict(kind='mark', printed=72, bpm=72.0)]}
    assert export.unsure_units(bars, marks) == [dict(bar=2, page=2, printed=60, bpm=60.0)]
