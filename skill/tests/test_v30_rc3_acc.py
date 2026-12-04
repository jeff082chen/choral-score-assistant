"""3.0.0-rc3 P1-01: accidental recognition from the MuseScore research (classifier, window, graces, templates).
Fail-first against 3.0.0-rc2: run with CSA_SCRIPTS pointing at the rc2 scripts folder."""
import json, os, shutil, sys
import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts')
sys.path[:0] = [SCRIPTS, os.path.join(SCRIPTS, 'checks')]
import pagechecks as PC
import music as M

SP = 20


def _bar(g, x0, y0, x1, y1, th=4):
    """thick straight stroke from (x0,y0) to (x1,y1)"""
    n = max(abs(x1 - x0), abs(y1 - y0)) * 2 + 1
    for t in np.linspace(0, 1, n):
        x, y = int(round(x0 + t * (x1 - x0))), int(round(y0 + t * (y1 - y0)))
        g[max(0, y - th // 2):y + th - th // 2, max(0, x - 1):x + 2] = True


def natural_mask():
    """Leland-like natural: left stroke stands higher than the right one, beams only between the strokes"""
    g = np.zeros((52, 16), bool)
    g[0:39, 1:4] = True
    g[13:52, 12:15] = True
    _bar(g, 1, 17, 14, 13); _bar(g, 1, 33, 14, 29)
    return g


def sharp_mask():
    """sharp: two strokes over almost the whole height, slanted beams overhanging both"""
    g = np.zeros((54, 20), bool)
    g[3:54, 5:8] = True
    g[0:51, 12:15] = True
    _bar(g, 0, 20, 19, 15, th=6); _bar(g, 0, 38, 19, 33, th=6)
    return g


def flat_with_neighbour_mask():
    """a flat whose box also holds the lower stroke end of a neighbouring sign above-right (seen on 27 of 556
    MuseScore flats): the bowl column plus that stroke are long in total, but not one unbroken stroke"""
    g = np.zeros((53, 18), bool)
    g[0:53, 0:3] = True                           # stem
    g[27:31, 3:13] = True                         # bowl: top
    g[29:45, 10:16] = True                        # bowl: thick right side
    _bar(g, 15, 44, 3, 51, th=3)                  # bowl: bottom back to the stem
    g[0:23, 13:16] = True                         # neighbour's stroke, in line with the bowl's right side
    return g


def test_natural_is_read_as_natural_not_sharp():
    """rc2 read 523 of 523 MuseScore naturals (and 11 Birthday Madrigals naturals) as sharps"""
    assert PC._classify(natural_mask(), SP) == 'natural'


def test_sharp_is_still_a_sharp():
    """negative control for the natural rule: a real sharp must not become a natural"""
    assert PC._classify(sharp_mask(), SP) == 'sharp'


def test_flat_with_a_neighbours_stroke_is_not_a_natural():
    assert PC._classify(flat_with_neighbour_mask(), SP) != 'natural'


def test_a_coin_toss_between_templates_is_no_reading():
    """a flat merged with a tuplet bracket: natural 0.61 vs flat 0.59 was read as a natural"""
    assert PC._template_pick(dict(flat=0.59, natural=0.61, sharp=0.30), 2.83) is None
    assert PC._template_pick(dict(flat=0.85, natural=0.40, sharp=0.20), 2.5) == 'flat'      # clear winner kept
    assert PC._template_pick(dict(flat=0.85, natural=0.40), 1.2) is None                    # too short


def test_grace_note_stem_flag_and_slash_are_not_accidentals():
    """bass m67: the slashed flag of an acciaccatura read as a sharp 'with no note'"""
    grace = [(1277, 3332, 26, 20)]                 # x, y, w, h of the grace head
    assert PC._grace_stem_part(1290, 3266, 3330, grace, 29.3)          # right above the head: stem / flag / slash
    assert not PC._grace_stem_part(1245, 3310, 3370, grace, 29.3)      # left of the head: its own accidental
    assert not PC._grace_stem_part(1290, 3310, 3370, grace, 29.3)      # spanning the head: not a stem part
    assert not PC._grace_stem_part(1290, 3266, 3330, [], 29.3)


def test_accidental_window_covers_musescore_dense_chords():
    """MuseScore 4.7.8: leftmost sign up to 5.77 sp left of the leftmost head (397 chords); rc2 looked 4.6 sp"""
    assert getattr(PC, 'ACC_WINDOW_SP', 4.6) >= 5.77


def test_stacking_model_and_one_to_one_attribution():
    # a third apart (sharps overlap vertically): two columns, the upper sign nearest
    assert M.acc_columns([dict(pos=4, type='sharp'), dict(pos=2, type='sharp')]) == [0, 1]
    # far apart: one column
    assert M.acc_columns([dict(pos=9, type='flat'), dict(pos=1, type='flat')]) == [0, 0]
    # a second: two signs whose anchors are a step apart each go to their own note, never both to one
    signs = [dict(type='sharp', top=2.85, bottom=0.17), dict(type='flat', top=2.81, bottom=0.29)]
    att = M.attribute_accidentals(signs, [3, 4])
    assert sorted(att) == [0, 1]


def test_rerunning_a_check_with_the_same_result_keeps_outputs_current(tmp_path):
    """rc3: the run time inside a check report made every release STALE on a rerun that found the same"""
    import release as R
    p = str(tmp_path / 'accrules.json')
    base = dict(check_id='accrules', rule_version='3', created='2026-12-04T10:00:00', items=[dict(key='a', state='PASS')])
    json.dump(base, open(p, 'w'))
    h0 = R._report_sha(p)
    json.dump(dict(base, created='2026-12-04T11:00:00'), open(p, 'w'))
    assert R._report_sha(p) == h0
    json.dump(dict(base, items=[dict(key='a', state='FLAGGED')]), open(p, 'w'))
    assert R._report_sha(p) != h0


MSCORE = os.environ.get('MSCORE') or shutil.which('mscore') or ('/usr/local/bin/mscore' if os.path.exists('/usr/local/bin/mscore') else None)


@pytest.mark.skipif(not MSCORE, reason='MuseScore 4 (mscore) not installed')
def test_musescore_ground_truth_small_run(tmp_path):
    """40 random dense chords engraved by MuseScore: the 3.0 classifier and window against the engraving"""
    sys.path.insert(0, HERE)
    import musescore_accidental_gt as G
    r = G.run(str(tmp_path), files=1, per=40, seed=0, mscore=MSCORE)
    c = r['classifier']
    for t in ('sharp', 'natural'):
        assert c[f'{t}/rc3']['correct'] >= 0.95 * c[f'{t}/rc3']['total'], c
    assert c['flat/rc3']['readings'].get('natural', 0) == 0 and c['flat/rc3']['readings'].get('sharp', 0) == 0
    a = r['layout']['attribution']['0.2']
    assert a[0] == a[1]
    assert r['layout']['window_depth_sp']['max'] <= PC.ACC_WINDOW_SP
