"""2.3: one required-check rule for status / overlay / midi, and the 'checked' release level (risk bars + a
random sample with a measured error bound). Fail-first: on 2.2.0 qa has no required_checks_for / draw_sample, and
midi.py built a FINAL file from a page-linked score whose required checks never ran."""
import json, os, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_p0 import ev, score, reviewed, save, build, full_bars, SCRIPTS, EVID   # noqa: E402
import qa, score as S, midi as M   # noqa: E402


def linked(sc):
    for e in sc['events']:
        for n in e['notes']:
            n['src'] = dict(bbox=[10, 10, 20, 20])
    return sc


def bars(n):
    return score(full_bars(n), n=n)


def test_error_bound_rule_of_three():
    assert qa.error_bound(0, 19) <= 0.15 < qa.error_bound(0, 18)
    assert qa.error_bound(1, 19) > 0.15
    assert qa.sample_size_for(0, 0, 0.15, 100) == 19
    assert qa.sample_size_for(0, 0, 0.15, 7) == 7          # small part: everything


def test_required_checks_only_for_page_linked_scores():
    assert qa.required_checks_for(None, 'midi', bars(2))[0] == []
    assert qa.required_checks_for(None, 'midi', linked(bars(2)))[0] == ['verify', 'sweep', 'tiecheck']
    assert qa.required_checks_for({'required_checks': {'midi': ['verify']}}, 'midi', linked(bars(2)))[0] == ['verify']


def test_midi_build_enforces_required_checks_like_status(tmp_path):
    """2.2: midi.py never passed required_checks - FINAL although check.py status said BLOCKED"""
    scp = save(reviewed(linked(bars(2))), tmp_path)
    r = build(scp, str(tmp_path / 'a.mid'))
    assert r.returncode != 0 and 'E_CHECK_NOT_RUN' in r.stdout, r.stdout


def test_checked_level_needs_a_sample_then_only_risk_and_sample_bars(tmp_path):
    sc = bars(40)
    cdir = str(tmp_path / 'checks')
    g = qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')
    assert not g['ok'] and any(b['code'] == 'E_SAMPLE_MISSING' for b in g['blockers'])
    drawn, st = qa.draw_sample(sc, ['P1'], None, cdir)
    assert len(drawn) == 19 and st['parts']['P1']['sampled'] == 19
    again, _ = qa.draw_sample(sc, ['P1'], None, cdir)       # target met: nothing more to draw
    assert again == []
    g = qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')
    assert not g['ok'] and any(b['code'] == 'E_REVIEW_UNREVIEWED' for b in g['blockers'])
    reviewed(sc, measures=[m for _, m in drawn])
    g = qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')
    assert g['ok'], g['blockers']
    assert not qa.release_gate(sc, 'midi')['ok']             # final still needs every bar
    assert '19 of 40' in qa.checked_stamp(g)


def test_sample_error_raises_the_bound_and_asks_for_more(tmp_path):
    sc = bars(60)
    cdir = str(tmp_path / 'checks')
    drawn, _ = qa.draw_sample(sc, ['P1'], None, cdir)
    m0 = drawn[0][1]
    e = next(x for x in sc['events'] if x['measure'] == m0)
    errs, _ = S.apply_ops(sc, {'ops': [dict(op='set_pitch', note=e['notes'][0]['id'], pitch='D3')]})
    assert not errs, errs
    reviewed(sc, measures=[m for _, m in drawn])
    g = qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')
    assert any(b['code'] == 'E_SAMPLE_BOUND' for b in g['blockers']), g['blockers']
    more, st = qa.draw_sample(sc, ['P1'], None, cdir)
    assert more and not set(more) & set(drawn)
    assert st['parts']['P1']['need_more'] == 0
    reviewed(sc, measures=[m for _, m in more])
    assert qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')['ok']


def test_sample_is_deterministic_per_revision(tmp_path):
    a, _ = qa.draw_sample(bars(50), ['P1'], None, str(tmp_path / 'a'))
    b, _ = qa.draw_sample(bars(50), ['P1'], None, str(tmp_path / 'b'))
    assert a == b


def test_risk_bars_are_always_required(tmp_path):
    evs = full_bars(30)
    evs[5] = ev('P1', 5, '1', 0, 4, ['C3', 'E3', 'G3'])       # R_CHORD3
    sc = score(evs, n=30)
    cdir = str(tmp_path / 'checks')
    drawn, st = qa.draw_sample(sc, ['P1'], None, cdir)
    assert ('P1', 5) in st['risk'] and ('P1', 5) not in drawn
    reviewed(sc, measures=[m for _, m in drawn])
    g = qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')
    assert not g['ok']
    reviewed(sc, measures=[5] + [m for _, m in drawn])
    assert qa.release_gate(sc, 'midi', check_dir=cdir, release='checked')['ok']


def test_midi_checked_file_name_and_stale_formal(tmp_path):
    sc = bars(30)
    scp = save(sc, tmp_path)
    cdir = str(tmp_path / 'work' / 'checks')
    drawn, _ = qa.draw_sample(sc, ['P1'], None, cdir)
    sc = S.load(scp)
    reviewed(sc, measures=[m for _, m in drawn])
    S.save(sc, scp)
    out = str(tmp_path / 'p.mid')
    open(out, 'wb').write(b'formal file of an earlier revision')
    r = build(scp, out, '--release', 'checked')
    assert r.returncode == 0, r.stdout + r.stderr
    assert os.path.exists(str(tmp_path / 'p.CHECKED.mid')) and not os.path.exists(out)
    assert os.path.exists(str(tmp_path / 'p.STALE.mid'))
    man = json.load(open(str(tmp_path / 'p.CHECKED.manifest.json')))
    assert man['status'] == 'CHECKED' and 'CHECKED copy' in man['checked_note']
    assert build(scp, out).returncode != 0                    # final level is still blocked


def test_check_report_must_cover_the_delivered_parts(tmp_path):
    sc = reviewed(linked(score(full_bars(2) + [ev('P2', m, '1', 0, 4, ['C4']) for m in range(2)],
                               parts=[dict(id='P1', name='Bass', staves=1), dict(id='P2', name='Tenor', staves=1)])))
    from score import content_revision
    os.makedirs(tmp_path / 'c')
    rep = qa.report('verify', 't', sc, [qa.item('verify', 'PASS', part='P1', measure=0)], scope=dict(parts=['P1'], measures='all'))
    qa.write_report(str(tmp_path / 'c' / 'verify.json'), rep)
    g = qa.release_gate(sc, 'names', parts=['P1', 'P2'], required_checks=['verify'], check_dir=str(tmp_path / 'c'))
    assert any(b['code'] == 'E_CHECK_SCOPE' for b in g['blockers'])
    g = qa.release_gate(sc, 'names', parts=['P1'], required_checks=['verify'], check_dir=str(tmp_path / 'c'))
    assert g['ok'], g['blockers']
