"""P0 regression tests of the 2.1.0 review (written FIRST, run against 2.1.0 to show the failures, then against 2.2).

Run: python3 -m pytest -q tests/test_p0.py
     CSA_SCRIPTS=/path/to/2.1.0/scripts python3 -m pytest -q tests/test_p0.py   (baseline: these must fail there)
Every test states the 2.1.0 behaviour it pins down.
"""
import json, os, subprocess, sys
from fractions import Fraction as Fr
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts')
sys.path.insert(0, SCRIPTS)
import music, score as S, validate as V, midi as M

EVID = {'kind': 'user', 'ref': 'test fixture: hand-entered from the print', 'user_ref': 'fixture author'}  # 3.0: user evidence names who confirmed


def ev(part, m, v, on, dur, pitches, ties=None, staff=1):
    eid = S.event_id(part, m, staff, v, Fr(on))
    e = dict(id=eid, part=part, staff=staff, voice=v, measure=m, onset=S.fs(Fr(on)), dur=S.fs(Fr(dur)),
             rest=not pitches, grace=False, tuplet=None, notes=[], lyrics=[], status='auto')
    for j, p in enumerate(pitches):
        st, al, oc = music.parse_pitch(p)
        e['notes'].append(dict(id=f'{eid}.n{j}', step=st, alter=al, octave=oc, printed=None,
                               tie=(ties[j] if ties else None), locked=False, src={}))
    return e


def score(events, n=2, parts=None, time='4/4', length='4'):
    return dict(schema=S.SCHEMA, meta={'source_kind': 'manual'}, parts=parts or [dict(id='P1', name='Bass', staves=1, group=None)],
                measures=[dict(i=i, number=str(i + 1), time=time, length=length, pickup=False, page=3 + i // 2,
                               repeat_start=False, repeat_end=0, ending=None, jumps=[]) for i in range(n)],
                attrs=[], tempos=[dict(measure=0, offset='0', bpm=60.0, beat='1')], events=events)


def reviewed(sc, measures=None, part=None):
    """mark reviewed the 2.2 way (evidence-bound); also sets the 2.1 status field"""
    ms = measures if measures is not None else list(range(len(sc['measures'])))
    for e in sc['events']:
        if e['measure'] in ms:
            e['status'] = 'reviewed'
    if hasattr(S, '_apply_ops_inplace'):
        errs, _ = S.apply_ops(sc, {'ops': [dict(op='mark', measures=ms, status='reviewed', evidence=EVID,
                                                 reviewer='test', **({'part': part} if part else {}))]})
        assert not errs, errs
    return sc


def full_bars(n=2, pitch='C3'):
    return [ev('P1', m, '1', 0, 4, [pitch]) for m in range(n)]


def save(sc, tmp_path, name='score.json'):
    d = tmp_path / 'work'
    d.mkdir(exist_ok=True)
    p = d / name
    if hasattr(S, 'save'):
        S.save(sc, str(p))
    else:
        p.write_text(json.dumps(sc))
    return str(p)


def build(scp, out, *extra):
    # 3.0: every build is released against a job (plan, checks, lineage); a test without its own job gets one
    # next to work/ with a confirmed plan covering every deliverable
    extra = list(extra)
    if '--job' not in extra:
        from helpers30 import ensure_job
        extra += ['--job', ensure_job(os.path.dirname(os.path.dirname(scp)))]
    else:
        from helpers30 import write_plan
        root = os.path.dirname(extra[extra.index('--job') + 1])
        if not os.path.exists(os.path.join(root, 'work', 'deliverables.json')):
            write_plan(root)
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, 'midi.py'), 'build', scp, out] + extra,
                          capture_output=True, text=True)


# ----------------------------------------------------------------------------- P0-1 missing / rejected pages
def gap_score():
    sc = reviewed(score(full_bars(4), n=4))
    sc['meta'].update(omr_missing_pages=[5], omr_rejected_pages=[])
    sc['scope'] = dict(pages={'3': 'processed', '4': 'processed', '5': 'expected_missing'},
                       gaps=[dict(page=5, after_measure=1, state='expected_missing', reason='no OMR result')])
    return sc


def test_p0_1_missing_page_blocks_complete_midi(tmp_path):
    """2.1: meta.omr_missing_pages was ignored - a shortened score produced a 'complete' MIDI"""
    scp = save(gap_score(), tmp_path)
    out = str(tmp_path / 'full.mid')
    r = build(scp, out)
    assert r.returncode != 0 and not os.path.exists(out), r.stdout + r.stderr


def test_p0_1_explicit_excerpt_before_gap_is_allowed(tmp_path):
    scp = save(gap_score(), tmp_path)
    out = str(tmp_path / 'excerpt.mid')
    r = build(scp, out, '--measures', '0-1')
    assert r.returncode == 0 and os.path.exists(out), r.stdout + r.stderr


def test_p0_1_gate_names_and_scope():
    import qa
    g = qa.release_gate(gap_score(), 'names')
    assert not g['ok'] and any(b['code'] == 'E_SCOPE_GAP' for b in g['blockers'])
    g = qa.release_gate(gap_score(), 'names', mrange=(2, 3))         # excerpt AFTER the gap
    assert g['ok'], g['blockers']
    g = qa.release_gate(gap_score(), 'names', mrange=(0, 3))         # excerpt ACROSS the gap
    assert not g['ok']


# ----------------------------------------------------------------------------- P0-2 review is a hard gate
def test_p0_2_unreviewed_events_block_formal_midi(tmp_path):
    """2.1: check_valid looked only at validator errors; all-'auto' data became a formal MIDI"""
    scp = save(score(full_bars()), tmp_path)
    out = str(tmp_path / 'b.mid')
    r = build(scp, out)
    assert r.returncode != 0 and not os.path.exists(out)


def test_p0_2_draft_is_marked(tmp_path):
    scp = save(score(full_bars()), tmp_path)
    out = str(tmp_path / 'b.mid')
    r = build(scp, out, '--draft')
    assert os.path.exists(str(tmp_path / 'b.DRAFT.mid')) and not os.path.exists(out)


def test_p0_2_partial_and_stale_review():
    import qa
    sc = reviewed(score(full_bars()), measures=[0])
    g = qa.release_gate(sc, 'midi')
    assert any(b['code'] == 'E_REVIEW_UNREVIEWED' for b in g['blockers'])
    sc = reviewed(score(full_bars()))
    assert qa.release_gate(sc, 'midi')['ok']
    errs, _ = S.apply_ops(sc, [dict(op='set_pitch', note=sc['events'][1]['notes'][0]['id'], pitch='D3')])
    assert not errs
    g = qa.release_gate(sc, 'midi')
    assert any(b['code'] == 'E_REVIEW_STALE' for b in g['blockers'])        # changed after review
    # a key change in bar 0 makes the review of bar 1 (key in force) stale too
    sc = reviewed(score(full_bars()))
    errs, _ = S.apply_ops(sc, [dict(op='set_key', measure=0, key=2)])
    assert any(b['code'] == 'E_REVIEW_STALE' for b in qa.release_gate(sc, 'names')['blockers'])


def test_p0_2_mark_needs_evidence_and_2_1_status_is_not_a_review():
    import qa
    sc = score(full_bars())
    errs, _ = S.apply_ops(sc, [dict(op='mark', measures=[0, 1], status='reviewed')])
    assert errs and 'evidence' in errs[0]
    for e in sc['events']:
        e['status'] = 'reviewed'                     # what a 2.1 file looks like
    assert not qa.release_gate(sc, 'midi')['ok']


def test_p0_2_zero_flags_unrun_check_is_not_pass(tmp_path):
    import qa
    sc = reviewed(score(full_bars()))
    sc['meta']['source_kind'] = 'pdf'        # 3.0: page checks apply to page sources (P0-01 source-kind policy)
    g = qa.release_gate(sc, 'names', required_checks=['verify'], check_dir=str(tmp_path))
    assert any(b['code'] == 'E_CHECK_NOT_RUN' for b in g['blockers'])
    rep = qa.report('verify', qa.rule_versions()['verify'], sc, [qa.item('verify', 'SKIPPED', part='P1', measure=0, reason='no staff',
                                               note=n['id']) for e in sc['events'] for n in e['notes']])
    qa.write_report(str(tmp_path / 'verify.json'), rep)
    g = qa.release_gate(sc, 'names', required_checks=['verify'], check_dir=str(tmp_path))
    # 3.0: SKIPPED items are "not checked" (E_CHECK_UNCHECKED) unless resolved with equivalent evidence
    assert any(b['code'] == 'E_CHECK_UNCHECKED' for b in g['blockers'])


# ----------------------------------------------------------------------------- P0-3 unknown gaps
def gap_events():
    # 4/4: beat 1 note, beat 2 NOTHING, beats 3-4 note: bar sum and end time look fine
    return [ev('P1', 0, '1', 0, 1, ['C3']), ev('P1', 0, '1', 2, 2, ['E3']), ev('P1', 1, '1', 0, 4, ['C3'])]


def test_p0_3_internal_gap_is_an_error(tmp_path):
    """2.1: W_VOICE_GAP was a warning; the MIDI was built with a silent beat"""
    sc = score(gap_events())
    codes = {(d['code'], d['severity']) for d in V.validate(sc)}
    assert any(sev == 'error' and c in ('E_GAP', 'E_STAFF_GAP') for c, sev in codes), codes
    scp = save(reviewed(sc), tmp_path)
    r = build(scp, str(tmp_path / 'g.mid'))
    assert r.returncode != 0 and not os.path.exists(str(tmp_path / 'g.mid'))


def test_p0_3_explicit_rest_or_accepted_gap_resolve_it():
    sc = score(gap_events() + [ev('P1', 0, '1', 1, 1, [])])
    assert not [d for d in V.validate(sc) if d['severity'] == 'error']
    sc = score(gap_events() + [ev('P1', 0, '2', 0, 4, ['G2'])])          # another voice covers beat 2
    assert any(d['code'] == 'E_GAP' for d in V.validate(sc))             # still unknown for voice 1
    errs, _ = S.apply_ops(sc, [dict(op='accept_gap', part='P1', staff=1, voice='1', measure=0, **{'from': '1', 'to': '2'},
                                    kind='implied_rest', reason='print shows no rest, voice 1 pauses (checked p3)')])
    assert not errs and not [d for d in V.validate(sc) if d['severity'] == 'error']


def test_p0_3_lowest_voice_number_is_not_the_main_voice():
    """2.1: voice '1' (smallest id) leaving after beat 2 -> E_MEASURE_UNDER although voice 2 fills the bar"""
    sc = score([ev('P1', 0, '2', 0, 4, ['C3']), ev('P1', 0, '1', 0, 2, ['E3']), ev('P1', 1, '1', 0, 4, ['C3'])])
    assert not [d for d in V.validate(sc) if d['severity'] == 'error'], V.validate(sc)


# ----------------------------------------------------------------------------- P0-4 strict MIDI comparison
def test_p0_4_strict_compare_catches_swapped_durations():
    """2.1 compare(): onset multiset + sounding unions -> these two were 'equal'"""
    exp = [(0, 60, 0, 10), (0, 60, 5, 15)]
    got = [(0, 60, 0, 15), (0, 60, 5, 10)]
    assert not M.compare(exp, got)['ok']
    exp = [(0, 60, 0, 10), (0, 62, 10, 20)]
    assert not M.compare(exp, [(0, 60, 0, 10), (0, 62, 10, 19)])['ok']
    assert M.compare(exp, list(exp))['ok']


def test_p0_4_unison_split_is_exact(tmp_path):
    sc = reviewed(score([ev('P1', 0, '1', 0, 4, ['C3']), ev('P1', 0, '2', 2, 2, ['C3']), ev('P1', 1, '1', 0, 4, ['C3'])]))
    pl = M.plan(sc, ['P1'])
    assert len(pl['lanes']) == 2 and pl['unison']['lossy_overlaps'] == 0
    out = str(tmp_path / 'u.mid')
    M.write_midi(pl, out)
    assert M.verify(pl, out, sc)['ok']


def test_p0_4_independent_expectation_catches_a_writer_bug(tmp_path, monkeypatch):
    sc = reviewed(score([ev('P1', 0, '1', 0, 2, ['C3'], ['start']), ev('P1', 0, '1', 2, 2, ['C3'], ['stop']),
                         ev('P1', 1, '1', 0, 4, ['D3'])]))
    orig = M.playback_notes

    def broken(*a, **k):                      # a tie-merge bug in the writer: the tied half note is dropped
        notes, occ, total, probs, info = orig(*a, **k)
        for n in notes:
            if n['pitch'] == 48:
                n['off'] = n['on'] + 2
        return notes, occ, total, probs, info
    monkeypatch.setattr(M, 'playback_notes', broken)
    pl = M.plan(sc, ['P1'])
    out = str(tmp_path / 'x.mid')
    M.write_midi(pl, out)
    v = M.verify(pl, out, sc)
    assert v['notes']['ok'] and not v['checks']['independent'] and not v['ok']


def test_p0_4_end_time_keeps_trailing_rest(tmp_path):
    sc = reviewed(score([ev('P1', 0, '1', 0, 1, ['C3']), ev('P1', 0, '1', 1, 3, []), ev('P1', 1, '1', 0, 4, [])]))
    pl = M.plan(sc, ['P1'])
    out = str(tmp_path / 'e.mid')
    M.write_midi(pl, out)
    assert M.midi_info(out)['end'] == 8 * 960 and M.verify(pl, out, sc)['ok']


# ----------------------------------------------------------------------------- P0-5 explicit playback order
def dc_score():
    sc = score(full_bars(3), n=3)
    sc['measures'][2]['jumps'] = ['DaCapo']
    return reviewed(sc)


def test_p0_5_dc_with_explicit_order_builds(tmp_path):
    """2.1: validate() raised E_PLAYBACK for any jump and midi.py never passed --order to it -> always blocked"""
    scp = save(dc_score(), tmp_path)
    r = build(scp, str(tmp_path / 'dc.mid'), '--order', '0-2,0-1')
    assert r.returncode == 0, r.stdout + r.stderr
    got = M.read_midi(str(tmp_path / 'dc.mid'))[0]
    assert len(got) == 5


def test_p0_5_bad_or_missing_order_blocks_midi_only(tmp_path):
    import qa
    scp = save(dc_score(), tmp_path)
    assert build(scp, str(tmp_path / 'a.mid')).returncode != 0                       # no order
    assert build(scp, str(tmp_path / 'b.mid'), '--order', '0-2,0-7').returncode != 0  # index out of range
    assert build(scp, str(tmp_path / 'c.mid'), '--order', '0-2,1').returncode != 0   # D.C. must go to the start
    assert qa.release_gate(dc_score(), 'names')['ok']                                # labels are not blocked


def test_p0_5_job_and_cli_order_must_agree(tmp_path):
    scp = save(dc_score(), tmp_path)
    job = tmp_path / 'job.json'
    job.write_text(json.dumps(dict(pdf='x.pdf', playback=dict(order='0-2,0-1'))))
    assert build(scp, str(tmp_path / 'j.mid'), '--job', str(job)).returncode == 0
    assert build(scp, str(tmp_path / 'k.mid'), '--job', str(job), '--order', '0-2,0').returncode != 0


# ----------------------------------------------------------------------------- P0-6 publish only after verification
def _run_main(monkeypatch, argv):
    monkeypatch.setattr(sys, 'argv', ['midi.py'] + argv)
    try:
        M.main()
        return 0
    except SystemExit as ex:
        return ex.code or 0


def test_p0_6_readback_mismatch_leaves_no_formal_file(tmp_path, monkeypatch):
    """2.1: build() renamed the file to its final name BEFORE main() compared it"""
    scp = save(reviewed(score(full_bars())), tmp_path)
    out = str(tmp_path / 'r.mid')
    open(out, 'wb').write(b'old formal file from an earlier run')
    orig = M.read_midi

    def lossy(path):
        r = orig(path)
        return ([],) + tuple(r[1:])
    monkeypatch.setattr(M, 'read_midi', lossy)
    from helpers30 import ensure_job
    code = _run_main(monkeypatch, ['build', scp, out, '--job', ensure_job(tmp_path)])
    assert code != 0
    assert not os.path.exists(out)                                   # neither the new nor the old one
    assert os.path.exists(str(tmp_path / 'r.STALE.mid'))


def test_p0_6_batch_is_all_or_nothing(tmp_path, monkeypatch):
    sc = reviewed(score(full_bars(), parts=[dict(id='P1', name='Bass', staves=1), dict(id='P2', name='Tenor', staves=1)])
                  if False else score(full_bars() + [ev('P2', m, '1', 0, 4, ['C4']) for m in range(2)],
                                      parts=[dict(id='P1', name='Bass', staves=1), dict(id='P2', name='Tenor', staves=1)]))
    sc = reviewed(sc)
    scp = save(sc, tmp_path)
    orig = M.read_midi

    def fail_tenor(path):
        r = orig(path)
        return (([],) + tuple(r[1:])) if 'Tenor' in os.path.basename(path) else r
    monkeypatch.setattr(M, 'read_midi', fail_tenor)
    each = tmp_path / 'each'
    code = _run_main(monkeypatch, ['build', scp, str(tmp_path / 'all.mid'), '--each', str(each)])
    assert code != 0
    assert not os.path.exists(str(tmp_path / 'all.mid'))
    assert not (each.exists() and [f for f in os.listdir(each) if f.endswith('.mid')])
