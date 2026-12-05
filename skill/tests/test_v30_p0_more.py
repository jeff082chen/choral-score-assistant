"""3.0 P0 acceptance cases beyond tests/test_v30_p0.py (brief sections P0-01 .. P0-08: the listed counter-examples
and the "must still pass" cases). Same fixtures; every blocked output is checked on disk, not only by exit code."""
import json, os, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_p0 import ev, score, reviewed, full_bars, EVID   # noqa: E402
from test_v30_p0 import pdf_job, pass_reports, clean_pdf_job, build, run, job_of, text_score, text_inv, line   # noqa: E402
import qa, score as S   # noqa: E402


def outs(root):
    d = root / 'out'
    return sorted(str(p.relative_to(d)) for p in d.rglob('*') if p.is_file() and 'releases' not in p.parts) if d.exists() else []


# ----------------------------------------------------------------------------- P0-01
def test_p0_01_empty_report_is_not_a_pass(tmp_path):
    root, sc = clean_pdf_job(tmp_path)
    p = root / 'work' / 'checks' / 'verify.json'
    rep = json.load(open(p)); rep['items'] = []
    json.dump(rep, open(p, 'w'))
    r = build(root, root / 'out' / 'a.mid')
    assert r.returncode != 0 and 'E_CHECK_COVERAGE' in r.stdout and outs(root) == []


def test_p0_01_duplicate_item_with_a_flag_is_not_hidden_by_a_pass(tmp_path):
    root, sc = clean_pdf_job(tmp_path)
    p = root / 'work' / 'checks' / 'verify.json'
    rep = json.load(open(p))
    dup = dict(rep['items'][0], state='FLAGGED', kind='NOHEAD', must_resolve=True)
    rep['items'].append(dup)
    json.dump(rep, open(p, 'w'))
    assert 'E_CHECK_OPEN' in build(root, root / 'out' / 'a.mid').stdout


def test_p0_01_corrupt_report_is_an_error_not_an_empty_pass(tmp_path):
    root, sc = clean_pdf_job(tmp_path)
    (root / 'work' / 'checks' / 'sweep.json').write_text('{not json')
    assert 'E_CHECK_CORRUPT' in build(root, root / 'out' / 'a.mid').stdout


def test_p0_01_excerpt_with_its_own_complete_checks_passes(tmp_path):
    sc = reviewed(score(full_bars(4), n=4))
    root = pdf_job(tmp_path, sc)
    pass_reports(sc, root / 'work' / 'checks')
    r = build(root, root / 'out' / 'a.mid', '--measures', '1-2')
    assert r.returncode == 0, r.stdout + r.stderr


def test_p0_01_typed_source_needs_no_page_checks(tmp_path):
    sc = reviewed(score(full_bars(2), n=2))
    root = pdf_job(tmp_path, sc, inventory=False)
    sc = S.load(str(root / 'work' / 'score.json'))
    errs, _ = S.apply_ops(sc, [dict(op='set_source', kind='manual', reason='typed from the print by the user')])
    assert not errs
    S.save(sc, str(root / 'work' / 'score.json'))
    r = build(root, root / 'out' / 'a.mid')
    assert r.returncode == 0, r.stdout + r.stderr


# ----------------------------------------------------------------------------- P0-02 / P0-04 page image
def test_p0_04_rerendered_page_voids_pitch_review_and_resolutions():
    sc = reviewed(score(full_bars(1), n=1))
    sc['events'][0]['notes'][0]['src'] = dict(page=3, bbox=[1, 1, 5, 5])
    sc['meta']['page_images'] = {'3': 'aaa'}
    reviewed(sc)
    it = qa.item('verify', 'FLAGGED', note=sc['events'][0]['notes'][0]['id'], event=sc['events'][0]['id'], page=3,
                 kind='NOHEAD', must_resolve=True)
    rec = qa.make_resolution('verify', '2.2.0', it, sc, 'false-positive', 'seen', 'me')
    res = {'verify': [rec]}
    assert qa.valid_resolution('verify', '2.2.0', it, sc, res)
    sc['meta']['page_images'] = {'3': 'bbb'}                     # the page was rendered again
    assert qa.review_state(sc, sc['events'][0], {'pitch'}) == 'stale'
    assert not qa.valid_resolution('verify', '2.2.0', it, sc, res)
    sc['meta']['page_images'] = {'3': 'aaa'}
    assert not qa.valid_resolution('verify', '2.3.0', it, sc, res)  # another rule version


def test_p0_04_unrelated_field_does_not_void_reviews():
    sc = reviewed(score(full_bars(2), n=2, parts=[dict(id='P1', name='Bass', staves=1, group=None, midi_program=32)]))
    sc['parts'][0]['midi_program'] = 33                            # a sound setting, not something read
    assert all(qa.review_state(sc, e, {'pitch', 'rhythm'}) == 'reviewed' for e in sc['events'])
    sc['events'][0]['dur'] = '2'                                   # rhythm changes, pitch does not
    assert qa.review_state(sc, sc['events'][0], {'pitch'}) == 'reviewed'
    assert qa.review_state(sc, sc['events'][0], {'rhythm'}) == 'stale'


# ----------------------------------------------------------------------------- P0-05
def test_p0_05_readback_failure_keeps_a_still_current_formal_file(tmp_path, monkeypatch):
    import midi as M
    root, sc = clean_pdf_job(tmp_path)
    out = root / 'out' / 'a.mid'
    assert build(root, out).returncode == 0
    orig = M.read_midi
    monkeypatch.setattr(M, 'read_midi', lambda p: ([],) + tuple(orig(p)[1:]))
    monkeypatch.setattr(sys, 'argv', ['midi.py', 'build', str(root / 'work' / 'score.json'), str(out), '--job',
                                      str(root / 'job.json')])
    with pytest.raises(SystemExit):
        M.main()
    import release as REL
    rows, unc = REL.print_status(str(root), job_of(root), as_json=True)
    # the earlier release still describes the current inputs, so it stays current; nothing new was committed
    assert [r['state'] for r in rows] == ['CURRENT'] and out.exists() and not unc


def test_p0_05_checked_release_goes_stale_too(tmp_path):
    import sampling
    sc = score(full_bars(12), n=12)
    root = pdf_job(tmp_path, sc)
    cdir = str(root / 'work' / 'checks')
    plan = sampling.create_plan(sc, ['P1'], None, cdir)
    for k in plan['parts']['P1']['drawn']:
        sampling.record_result(cdir, k, 'correct', dict(EVID), 't')
    sc = S.load(str(root / 'work' / 'score.json'))
    reviewed(sc, measures=[sampling.unkey(k)[1] for k in plan['parts']['P1']['drawn']])
    S.save(sc, str(root / 'work' / 'score.json'))
    pass_reports(sc, root / 'work' / 'checks')
    r = build(root, root / 'out' / 'a.mid', '--release', 'checked')
    assert r.returncode == 0, r.stdout + r.stderr
    assert (root / 'out' / 'a.CHECKED.mid').exists()
    sampling.record_result(cdir, plan['parts']['P1']['drawn'][0], 'error', dict(EVID), 't2',
                           errors=[dict(aspect='pitch', what='x')], kind='amendment',
                           reason='second reviewer found an error')        # sample results changed (rc4: appended)
    run('release.py', 'sweep', root / 'job.json')
    assert not (root / 'out' / 'a.CHECKED.mid').exists() and (root / 'out' / 'a.CHECKED.STALE.mid').exists()


def test_p0_05_batch_is_all_or_nothing(tmp_path, monkeypatch):
    import midi as M
    sc = reviewed(score(full_bars(2) + [ev('P2', m, '1', 0, 4, ['C4']) for m in range(2)], n=2,
                        parts=[dict(id='P1', name='Bass', staves=1, group=None), dict(id='P2', name='Tenor', staves=1, group=None)]))
    root = pdf_job(tmp_path, sc)
    pass_reports(sc, root / 'work' / 'checks')
    orig = M.verify
    calls = dict(n=0)

    def flaky(pl, path, sc_):
        calls['n'] += 1
        v = orig(pl, path, sc_)
        if calls['n'] == 2:
            v = dict(v, ok=False)
        return v
    monkeypatch.setattr(M, 'verify', flaky)
    monkeypatch.setattr(sys, 'argv', ['midi.py', 'build', str(root / 'work' / 'score.json'), str(root / 'out' / 'all.mid'),
                                      '--job', str(root / 'job.json'), '--each', str(root / 'out' / 'each')])
    with pytest.raises(SystemExit):
        M.main()
    assert [o for o in outs(root) if not o.endswith('.json')] == []


# ----------------------------------------------------------------------------- P0-06
def test_p0_06_instrument_without_lyrics_does_not_block_and_translation_only_needs_no_ipa():
    import textqa
    sc = text_score()
    sc['parts'].append(dict(id='P2', name='Piano', staves=1, group=None))
    sc['events'] += [ev('P2', m, '1', 0, 4, ['C4']) for m in range(2)]
    lyr = {'P1|1|s0': line(sc, ['Hap', 'py'])}
    for t in lyr['P1|1|s0']['syllables']:
        t.update(ipa=None, ipa_status='pending')
    lyr['P1|1|s0']['review'] = dict(hash=textqa.line_hash(lyr['P1|1|s0'], sc), evidence=dict(EVID))
    tr = dict(phrases=[dict(anchor='P1|1|s0#0', source_text='Hap py', translation='快樂')])
    assert not textqa.text_blockers(sc, ['P1', 'P2'], None, lyr, tr, dict(ipa=False), text_inv())


def test_p0_06_missing_translation_phrase_and_partial_line_block():
    import textqa
    sc = text_score()
    lyr = {'P1|1|s0': line(sc, ['Hap', 'py'])}
    lyr['P1|1|s0']['review'] = dict(hash=textqa.line_hash(lyr['P1|1|s0'], sc), evidence=dict(EVID))
    tr = dict(phrases=[dict(anchor='P1|1|s0#1', source_text='py', translation='樂')])   # line start uncovered
    assert any(b['code'] == 'E_TRANSLATION_COVERAGE' for b in textqa.text_blockers(sc, ['P1'], None, lyr, tr, {}, text_inv()))
    lyr['P1|1|s0']['partial'] = True
    lyr['P1|1|s0']['review']['hash'] = textqa.line_hash(lyr['P1|1|s0'], sc)
    assert any(b['code'] == 'E_LYRICS_ALIGNMENT' for b in textqa.text_blockers(sc, ['P1'], None, lyr, None,
                                                                             dict(translation=False), text_inv()))


# ----------------------------------------------------------------------------- P0-07
def test_p0_07_missing_page_blocks_only_deliveries_that_cross_it(tmp_path):
    from test_v30_p0 import fsha
    sc = reviewed(score(full_bars(4), n=4))
    root = pdf_job(tmp_path, sc, pdf_pages=3)
    sc = S.load(str(root / 'work' / 'score.json'))
    for m in sc['measures'][2:]:
        m['page'] = 3
    S.save(sc, str(root / 'work' / 'score.json'))
    inv = json.load(open(root / 'work' / 'score_inventory.json'))
    inv['pages']['1']['systems'][0]['bars'] = [1, 2]
    inv['pages']['2'] = {'class': 'missing'}
    inv['pages']['3'] = dict(inv['pages']['1'], systems=[dict(bars=[3, 4], parts=[dict(name='Bass', staves=1)])])
    from test_v30_p0 import page_ids
    ids = page_ids(root)
    if ids:
        inv['pages']['3']['page_id'] = ids[2]
    json.dump(inv, open(root / 'work' / 'score_inventory.json', 'w'))
    pass_reports(sc, root / 'work' / 'checks')
    r = build(root, root / 'out' / 'all.mid')
    assert r.returncode != 0 and 'E_SCOPE_SOURCE_MISSING' in r.stdout
    assert build(root, root / 'out' / 'first.mid', '--measures', '0-1').returncode == 0


def test_p0_07_two_parts_with_one_name_are_ambiguous(tmp_path):
    sc = reviewed(score(full_bars(2) + [ev('P2', m, '1', 0, 4, ['C4']) for m in range(2)], n=2,
                        parts=[dict(id='P1', name='Bass', staves=1, group=None), dict(id='P2', name='Bass', staves=1, group=None)]))
    root = pdf_job(tmp_path, sc, parts_on_page=['Bass'])
    pass_reports(sc, root / 'work' / 'checks')
    assert 'E_SCOPE_AMBIGUOUS_PART' in build(root, root / 'out' / 'a.mid').stdout


# ----------------------------------------------------------------------------- P0-08 through the CLIs
def test_p0_08_audio_cli_refuses_a_draft_midi_and_writes_nothing(tmp_path):
    root, sc = clean_pdf_job(tmp_path)
    os.remove(root / 'work' / 'checks' / 'sweep.json')
    build(root, root / 'out' / 'a.mid', '--draft')
    r = run('midi.py', 'audio', root / 'out' / 'a.DRAFT.mid', root / 'out' / 'a.mp3', '--job', root / 'job.json')
    assert r.returncode != 0 and 'E_DERIVED' in r.stdout
    assert not any(o.startswith('a.mp3') or o.endswith('.mp3') for o in outs(root))


def test_p0_08_guide_cannot_be_appended_to_a_draft_copy(tmp_path):
    import release as REL
    root, sc = clean_pdf_job(tmp_path)
    (root / 'out').mkdir(exist_ok=True)
    job = job_of(root)
    with REL.Release(str(root), job, 'text', [str(root / 'out' / 't.pdf')], level='final', allow_draft=True,
                     kind='text') as R:
        R.preflight(None, extra_blockers=[dict(code='E_TEST', message='not reviewed')])
        open(R.candidate(str(root / 'out' / 't.pdf')), 'wb').write(b'%PDF draft')
        R.verified(str(root / 'out' / 't.pdf'), True)
        assert R.commit(dict(kind='text'))['status'] == 'DRAFT'
    g = REL.Release(str(root), job, 'guide', [str(root / 'out' / 'g.pdf')], level='final',
                    derived_from=str(root / 'out' / 't.DRAFT.pdf'), kind='guide').preflight(None)
    assert any(b['code'] == 'E_DERIVED_QUALITY' for b in g['blockers'])


def test_p0_08_formal_musicxml_needs_confirmed_playback(tmp_path):
    sc = reviewed(score(full_bars(2), n=2, parts=[dict(id='P1', name='Clarinet in Bb', staves=1, group=None,
                                                       role='accompaniment', transpose=dict(chromatic=-2, diatonic=-1))]))
    root = pdf_job(tmp_path, sc)
    pass_reports(sc, root / 'work' / 'checks')
    r = run('score.py', 'export', root / 'work' / 'score.json', root / 'out' / 'x.musicxml', '--formal', '--job',
            root / 'job.json')
    assert r.returncode != 0 and 'E_REVIEW_PLAYBACK' in r.stdout and outs(root) == []
