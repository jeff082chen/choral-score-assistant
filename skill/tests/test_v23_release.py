"""2.3 -> 3.0: one required-check rule for status / every exporter, and the 'checked' release level.

Migrated in 3.0 (the 2.3 versions are kept in tests/baseline_2.3.0/): the 2.3 sampling tests asserted a
binomial rule-of-three bound and a sequential top-up, which do not hold for a finite population sampled without
replacement and adaptively extended (brief P0-03). They are replaced by the fixed-plan, exact hypergeometric
semantics of sampling.py; every other requirement is kept and checked through the 3.0 policy (source kind, not
bboxes; coverage against the expected item set, not the report's own scope)."""
import json, os, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_p0 import ev, score, reviewed, save, build, full_bars, SCRIPTS, EVID   # noqa: E402
import qa, sampling, score as S, midi as M   # noqa: E402


def linked(sc):
    sc['meta']['source_kind'] = 'pdf'
    for e in sc['events']:
        for n in e['notes']:
            n['src'] = dict(bbox=[10, 10, 20, 20])
    return sc


def bars(n):
    return score(full_bars(n), n=n)


def record_all(cdir, sc, outcome='correct'):
    plan, _ = sampling.load(cdir)
    for pp in plan['parts'].values():
        for k in pp['drawn']:
            sampling.record_result(cdir, k, outcome, dict(EVID), 'test',
                                   errors=[dict(aspect='pitch', what='x')] if outcome == 'error' else None)
    return plan


def test_exact_bound_replaces_rule_of_three():
    # 2.3 claimed n = 19 meets a 15 % bound for any N; for N = 40 the exact remaining bound at n = 19, k = 0 is
    # (K_U - 0) / 21 with K_U = 4 -> 19 % > 15 %
    assert sampling.upper_K(0, 40, 19) == 4
    assert sampling.remaining_bound(0, 40, 19) > 0.15
    assert sampling.plan_size(40) == 25 and sampling.remaining_bound(0, 40, 25) <= 0.15
    assert sampling.plan_size(7) == 7                         # small population: everything


def test_required_checks_follow_the_source_kind_not_bboxes():
    manual = bars(2); manual['meta']['source_kind'] = 'manual'
    assert qa.required_checks_for(None, 'midi', manual)[0] == []
    pdf_without_boxes = bars(2); pdf_without_boxes['meta']['source_kind'] = 'pdf'
    assert qa.required_checks_for(None, 'midi', pdf_without_boxes)[0] == qa.DEFAULT_REQUIRED['midi']
    # a job list only adds; leaving a policy check out does not remove it
    req, note = qa.required_checks_for({'required_checks': {'midi': ['verify']}}, 'midi', linked(bars(2)))
    assert req == qa.DEFAULT_REQUIRED['midi'] and 'ignored' in note


def test_midi_build_enforces_required_checks_like_status(tmp_path):
    """2.2: midi.py never passed required_checks - FINAL although check.py status said BLOCKED"""
    scp = save(reviewed(linked(bars(2))), tmp_path)
    r = build(scp, str(tmp_path / 'a.mid'))
    assert r.returncode != 0 and 'E_CHECK_NOT_RUN' in r.stdout, r.stdout


def test_checked_level_fixed_plan_then_only_risk_and_sample_bars(tmp_path):
    sc = bars(40)
    cdir = str(tmp_path / 'checks')
    g = qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')
    assert not g['ok'] and any(b['code'] == 'E_SAMPLE_MISSING' for b in g['blockers'])
    plan = sampling.create_plan(sc, ['P1'], None, cdir)
    drawn = [sampling.unkey(k) for k in plan['parts']['P1']['drawn']]
    assert len(drawn) == 25 and plan['parts']['P1']['N'] == 40
    with pytest.raises(ValueError):
        sampling.create_plan(sc, ['P1'], None, cdir)          # no silent redraw
    g = qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')
    assert not g['ok'] and any(b['code'] == 'E_SAMPLE_UNREVIEWED' for b in g['blockers'])
    record_all(cdir, sc)
    reviewed(sc, measures=[m for _, m in drawn])
    g = qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')
    assert g['ok'], g['blockers']
    assert not qa.release_gate(sc, 'midi')['ok']             # final still needs every bar
    assert '25 of 40' in qa.checked_stamp(g)


def test_sample_error_rejects_the_plan_without_top_up(tmp_path):
    sc = bars(60)
    cdir = str(tmp_path / 'checks')
    plan = sampling.create_plan(sc, ['P1'], None, cdir)
    pp = plan['parts']['P1']
    first = pp['drawn'][0]
    for k in pp['drawn']:
        sampling.record_result(cdir, k, 'error' if k == first else 'correct', dict(EVID), 'test',
                               errors=[dict(aspect='pitch', what='D3 read as C3')] if k == first else None)
    reviewed(sc, measures=[sampling.unkey(k)[1] for k in pp['drawn']])
    g = qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')
    # 3.0 rc3: a failed sample falls back to a FULL review of the part - every other bar is now required
    assert not g['ok'] and any(b['code'] == 'E_REVIEW_UNREVIEWED' for b in g['blockers']), g['blockers']
    assert g['sample']['parts']['P1']['full_review'] and not g['sample']['parts']['P1']['accepted']
    again = sampling.create_plan(sc, ['P1'], None, cdir, reason='try again')   # a redraw cannot escape it
    assert again['parts']['P1']['n'] == again['parts']['P1']['N'] and again['parts']['P1']['fallback']
    reviewed(sc, measures=list(range(60)))
    g = qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')
    assert g['ok'], g['blockers']


def test_sample_is_deterministic_per_revision(tmp_path):
    a = sampling.create_plan(bars(50), ['P1'], None, str(tmp_path / 'a'))
    b = sampling.create_plan(bars(50), ['P1'], None, str(tmp_path / 'b'))
    assert a['parts']['P1']['drawn'] == b['parts']['P1']['drawn']


def test_risk_bars_are_always_required(tmp_path):
    evs = full_bars(30)
    evs[5] = ev('P1', 5, '1', 0, 4, ['C3', 'E3', 'G3'])       # R_CHORD3
    sc = score(evs, n=30)
    cdir = str(tmp_path / 'checks')
    plan = sampling.create_plan(sc, ['P1'], None, cdir)
    pp = plan['parts']['P1']
    assert 'P1|5' in pp['risk'] and 'P1|5' not in pp['drawn'] and 'P1|5' not in pp['population']
    record_all(cdir, sc)
    drawn = [sampling.unkey(k)[1] for k in pp['drawn']]
    reviewed(sc, measures=drawn)
    assert not qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')['ok']
    reviewed(sc, measures=[5] + drawn)
    assert qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')['ok']


def test_midi_checked_file_name_and_unrecorded_file_goes_stale(tmp_path):
    sc = bars(30)
    scp = save(sc, tmp_path)
    cdir = str(tmp_path / 'work' / 'checks')
    plan = sampling.create_plan(sc, ['P1'], None, cdir)
    record_all(cdir, sc)
    sc = S.load(scp)
    reviewed(sc, measures=[sampling.unkey(k)[1] for k in plan['parts']['P1']['drawn']])
    S.save(sc, scp)
    out = str(tmp_path / 'p.mid')
    open(out, 'wb').write(b'formal-looking file with no release record')
    r = build(scp, out, '--release', 'checked')
    assert r.returncode == 0, r.stdout + r.stderr
    assert os.path.exists(str(tmp_path / 'p.CHECKED.mid')) and not os.path.exists(out)
    assert os.path.exists(str(tmp_path / 'p.STALE.mid'))
    man = json.load(open(str(tmp_path / 'p.CHECKED.manifest.json')))
    assert man['status'] == 'CHECKED' and 'CHECKED copy' in man['checked_note']
    assert build(scp, out).returncode != 0                    # final level is still blocked


def test_check_report_must_cover_the_expected_items(tmp_path):
    """2.3 accepted a report whose own 'scope' named the parts; 3.0 derives the expected items from the score"""
    sc = reviewed(linked(score(full_bars(2) + [ev('P2', m, '1', 0, 4, ['C4']) for m in range(2)],
                               parts=[dict(id='P1', name='Bass', staves=1), dict(id='P2', name='Tenor', staves=1)])))
    os.makedirs(tmp_path / 'c')
    rv = qa.rule_versions()['verify']
    p1 = [qa.item('verify', 'PASS', part='P1', measure=e['measure'], note=n['id'])
          for e in sc['events'] if e['part'] == 'P1' for n in e['notes']]
    rep = qa.report('verify', rv, sc, p1, scope=dict(parts=['P1', 'P2'], measures='all'))   # scope claims P2
    qa.write_report(str(tmp_path / 'c' / 'verify.json'), rep)
    blk = lambda parts: [b for b in qa.release_gate(sc, 'names', parts=parts, check_dir=str(tmp_path / 'c'))['blockers']
                         if b['message'].startswith('verify')]
    assert any(b['code'] == 'E_CHECK_COVERAGE' for b in blk(['P1', 'P2']))
    assert not blk(['P1'])
