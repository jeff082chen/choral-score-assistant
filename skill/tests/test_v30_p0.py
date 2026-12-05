"""3.0 release blockers P0-01 .. P0-08 and the two-phase workflow: regression + integration tests.

Fail-first: run against the 2.3.0 scripts (tests/baseline_2.3.0/v30_failfirst.txt) every test here fails there,
either because 2.3 produced a formal output it should not have, or because the 3.0 control (plan, release index,
sampling plan, inventory) did not exist. Each test is about behaviour a user sees: a file that is or is not formal,
a blocker that is or is not raised.
"""
import json, os, subprocess, sys
from fractions import Fraction as Fr
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_p0 import ev, score, reviewed, save, full_bars, SCRIPTS, EVID   # noqa: E402
import qa, score as S   # noqa: E402


def fsha(path):
    """the file hash qa.file_sha records (computed here so the fixtures also build against 2.3.0)"""
    import hashlib
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()[:16]


UNITS = {'verify': 'note', 'accrules': 'pitched-note', 'hollowcheck': 'note', 'seconds': 'note', 'align': 'note',
         'tiecheck': 'tie', 'sweep': 'staff-measure-with-events', 'extraheads': 'staff-measure'}
REQUIRED_MIDI = ['verify', 'accrules', 'tiecheck', 'sweep', 'extraheads']


def run(script, *args):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, script)] + [str(x) for x in args],
                          capture_output=True, text=True)


# ----------------------------------------------------------------------------- fixtures
def make_pdf(path, n=1):
    """a real n-page PDF (one distinct image per page, like a scan) - rc3 checks the inventory against it"""
    from PIL import Image, ImageDraw
    ims = []
    for k in range(n):
        im = Image.new('RGB', (120, 170), 'white')
        ImageDraw.Draw(im).rectangle((10, 10 + 12 * k, 60, 30 + 12 * k), fill='black')
        ims.append(im)
    ims[0].save(str(path), save_all=True, append_images=ims[1:])
    return path


def page_ids(root):
    try:
        import inventory as INV
    except ImportError:
        return None
    return INV.page_fingerprints(str(root / 'x.pdf')) if hasattr(INV, 'page_fingerprints') else None


def pdf_job(tmp_path, sc, plan=True, inventory=True, parts_on_page=None, pdf_pages=1):
    """a PDF-sourced job: one page, one system with every bar; complete inventory; confirmed plan"""
    from helpers30 import write_plan
    root = tmp_path
    (root / 'work' / 'overview').mkdir(parents=True, exist_ok=True)
    (root / 'work' / 'checks').mkdir(exist_ok=True)
    make_pdf(root / 'x.pdf', pdf_pages)
    json.dump(dict(pdf='x.pdf'), open(root / 'job.json', 'w'))
    sc['meta']['source_kind'] = 'pdf'
    for m in sc['measures']:
        m['page'] = 1
    S.save(sc, str(root / 'work' / 'score.json'))
    if inventory:
        img = root / 'work' / 'overview' / 'ov-001.png'
        img.write_bytes(b'overview image')
        names = parts_on_page or [p['name'] for p in sc['parts']]
        inv = dict(schema='csa-inventory/1', source=dict(pdf='x.pdf', sha=None, kind='pdf', pages=pdf_pages),
                   work={}, movements=[], risks=[], feasibility={}, status='complete',
                   parts=[dict(name=n, role='voice', staves=1, lyrics=False) for n in names],
                   pages={'1': dict(class_='music', viewed=dict(image='work/overview/ov-001.png',
                                                                sha=fsha(str(img))),
                                    systems=[dict(bars=[1, len(sc['measures'])],
                                                  parts=[dict(name=n, staves=1, lyrics=False) for n in names])])})
        inv['pages']['1']['class'] = inv['pages']['1'].pop('class_')
        ids = page_ids(root)
        if ids:
            inv['pages']['1']['page_id'] = ids[0]
        json.dump(inv, open(root / 'work' / 'score_inventory.json', 'w'))
    if plan:
        write_plan(root)
    return root


def job_of(root):
    from common import load_job
    return load_job(str(root / 'job.json'))


def pass_reports(sc, cdir, checks=None, sel=None):
    """a complete, current PASS report for each check (what a clean run of check.py produces); the item set is
    enumerated here, independently of qa.expected_items"""
    rv = qa.rule_versions() if hasattr(qa, 'rule_versions') else {}
    sel = sel or [p['id'] for p in sc['parts']]
    for cid in checks or REQUIRED_MIDI:
        u = UNITS[cid]
        items = []
        if u == 'staff-measure':
            for p in sc['parts']:
                if p['id'] in sel:
                    for st in range(1, int(p.get('staves', 1)) + 1):
                        for m in range(len(sc['measures'])):
                            items.append(qa.item(cid, 'PASS', part=p['id'], staff=st, measure=m))
        elif u == 'staff-measure-with-events':
            for key in sorted({(e['part'], e['staff'], e['measure']) for e in sc['events'] if e['part'] in sel}):
                items.append(qa.item(cid, 'PASS', part=key[0], staff=key[1], measure=key[2]))
        else:
            for e in sc['events']:
                if e['part'] not in sel or e['rest'] or e.get('grace'):
                    continue
                for n in e['notes']:
                    if (u == 'pitched-note' and n.get('unpitched')) or (u == 'tie' and n.get('tie') not in ('start', 'continue')):
                        continue
                    items.append(qa.item(cid, 'PASS', note=n['id'], part=e['part'], measure=e['measure']))
        qa.write_report(os.path.join(str(cdir), f'{cid}.json'), qa.report(cid, rv.get(cid, '2.2.0'), sc, items))


def clean_pdf_job(tmp_path, n=2):
    sc = reviewed(score(full_bars(n), n=n))
    root = pdf_job(tmp_path, sc)
    pass_reports(sc, root / 'work' / 'checks')
    return root, sc


def build(root, out, *extra):
    return run('midi.py', 'build', root / 'work' / 'score.json', out, '--job', root / 'job.json', *extra)


# ============================================================================= P0-01 one job-aware gate
def test_p0_01_clean_pdf_job_releases_final(tmp_path):
    root, _ = clean_pdf_job(tmp_path)
    r = build(root, root / 'out' / 'a.mid')
    assert r.returncode == 0, r.stdout + r.stderr
    assert (root / 'out' / 'a.mid').exists()


def test_p0_01_pdf_source_without_boxes_still_needs_page_checks(tmp_path):
    """2.3 decided 'page-linked' from bboxes: a PDF reading that lost its boxes skipped every page check"""
    sc = reviewed(score(full_bars(2), n=2))
    root = pdf_job(tmp_path, sc)
    r = build(root, root / 'out' / 'a.mid')
    assert r.returncode != 0 and 'E_CHECK_NOT_RUN' in r.stdout and not (root / 'out' / 'a.mid').exists()


def test_p0_01_job_cannot_remove_a_policy_check(tmp_path):
    root, sc = clean_pdf_job(tmp_path)
    os.remove(root / 'work' / 'checks' / 'extraheads.json')
    j = json.load(open(root / 'job.json')); j['required_checks'] = {'midi': ['verify']}
    json.dump(j, open(root / 'job.json', 'w'))
    r = build(root, root / 'out' / 'a.mid')
    assert r.returncode != 0 and 'E_CHECK_NOT_RUN' in r.stdout


def test_p0_01_partial_report_is_not_coverage(tmp_path):
    root, sc = clean_pdf_job(tmp_path, n=4)
    p = root / 'work' / 'checks' / 'verify.json'
    rep = json.load(open(p)); rep['items'] = rep['items'][:1]
    json.dump(rep, open(p, 'w'))
    r = build(root, root / 'out' / 'a.mid')
    assert r.returncode != 0 and 'E_CHECK_COVERAGE' in r.stdout


def test_p0_01_report_about_other_notes_is_misattributed(tmp_path):
    root, sc = clean_pdf_job(tmp_path)
    p = root / 'work' / 'checks' / 'verify.json'
    rep = json.load(open(p)); rep['items'].append(qa.item('verify', 'PASS', note='P9|s1|m0|v1|0.n0'))
    json.dump(rep, open(p, 'w'))
    assert 'E_CHECK_MISATTRIBUTED' in build(root, root / 'out' / 'a.mid').stdout


def test_p0_01_unknown_source_kind_blocks():
    sc = reviewed(score(full_bars(2), n=2))
    sc['meta'].pop('source_kind', None)
    g = qa.release_gate(sc, 'names')
    assert any(b['code'] == 'E_SOURCE_UNKNOWN' for b in g['blockers'])


def test_p0_01_status_and_exporter_give_the_same_answer(tmp_path):
    root, sc = clean_pdf_job(tmp_path)
    os.remove(root / 'work' / 'checks' / 'sweep.json')
    st = run('check.py', 'status', root / 'job.json', '--for', 'midi')
    bd = build(root, root / 'out' / 'a.mid')
    assert st.returncode != 0 and bd.returncode != 0
    assert 'E_CHECK_NOT_RUN' in st.stdout and 'E_CHECK_NOT_RUN' in bd.stdout


# ============================================================================= P0-02 resolutions are fingerprinted
def flagged_job(tmp_path):
    root, sc = clean_pdf_job(tmp_path)
    p = root / 'work' / 'checks' / 'verify.json'
    rep = json.load(open(p))
    it = rep['items'][0]
    it.update(state='FLAGGED', kind='NOHEAD', must_resolve=True, observed=dict(x=10, y=10), expected='C3')
    json.dump(rep, open(p, 'w'))
    return root, sc, it


def test_p0_02_resolution_answers_only_the_flag_it_was_made_for(tmp_path):
    root, sc, it = flagged_job(tmp_path)
    assert 'E_CHECK_OPEN' in build(root, root / 'out' / 'a.mid').stdout
    key = f"{it['note']}|NOHEAD"
    r = run('check.py', 'resolve', root / 'job.json', 'verify', '--items', key, '--as', 'false-positive',
            '--reason', 'head is there, ledger line misread')
    assert r.returncode == 0, r.stdout + r.stderr
    assert build(root, root / 'out' / 'a.mid').returncode == 0
    # the same key with a different observation (a new run sees something else): the old answer is void
    p = root / 'work' / 'checks' / 'verify.json'
    rep = json.load(open(p)); rep['items'][0]['observed'] = dict(x=40, y=12)
    json.dump(rep, open(p, 'w'))
    r = build(root, root / 'out' / 'b.mid')
    assert r.returncode != 0 and 'E_CHECK_OPEN' in r.stdout


def test_p0_02_legacy_key_resolutions_are_not_honoured(tmp_path):
    root, sc, it = flagged_job(tmp_path)
    json.dump({'verify': {f"{it['note']}|NOHEAD": dict(resolution='false-positive', reason='2.3 record')}},
              open(root / 'work' / 'checks' / 'resolutions.json', 'w'))
    assert 'E_CHECK_OPEN' in build(root, root / 'out' / 'a.mid').stdout


def test_p0_02_unchecked_item_needs_equivalent_evidence(tmp_path):
    root, sc = clean_pdf_job(tmp_path)
    p = root / 'work' / 'checks' / 'verify.json'
    rep = json.load(open(p)); rep['items'][0].update(state='SKIPPED', reason='no box')
    json.dump(rep, open(p, 'w'))
    key = f"{rep['items'][0]['note']}|"
    r = run('check.py', 'resolve', root / 'job.json', 'verify', '--items', key, '--as', 'false-positive', '--reason', 'x')
    assert r.returncode != 0
    (root / 'work' / 'zoom.png').write_bytes(b'zoom')
    r = run('check.py', 'resolve', root / 'job.json', 'verify', '--items', key, '--as', 'checked-by-hand',
            '--reason', 'compared by hand', '--evidence', 'work/zoom.png')
    assert r.returncode == 0, r.stdout + r.stderr
    assert build(root, root / 'out' / 'a.mid').returncode == 0
    (root / 'work' / 'zoom.png').write_bytes(b'another image')              # evidence replaced
    assert 'E_CHECK_UNCHECKED' in build(root, root / 'out' / 'b.mid').stdout


# ============================================================================= P0-03 finite-population sampling
def test_p0_03_bound_has_its_stated_coverage_by_enumeration():
    """for every N < 25, every n the plan could choose and every true K: P(K_U >= K) >= 1 - alpha, computed
    exactly from the hypergeometric distribution (no simulation)"""
    import sampling
    from scipy.stats import hypergeom
    worst = 1.0
    for N in range(1, 25):
        for n in range(1, N + 1):
            for K in range(0, N + 1):
                cov = sum(hypergeom.pmf(k, N, K, n) for k in range(0, min(K, n) + 1)
                          if sampling.upper_K(k, N, n) >= K)
                worst = min(worst, cov)
    assert worst >= 0.95 - 1e-12, worst


def test_p0_03_unsampled_change_voids_the_plan(tmp_path):
    import sampling
    sc = score(full_bars(40), n=40)
    cdir = str(tmp_path)
    plan = sampling.create_plan(sc, ['P1'], None, cdir)
    pp = plan['parts']['P1']
    unsampled = next(k for k in pp['population'] if k not in pp['drawn'])
    m = sampling.unkey(unsampled)[1]
    e = next(x for x in sc['events'] if x['measure'] == m)
    S.apply_ops(sc, [dict(op='set_pitch', note=e['notes'][0]['id'], pitch='D3')])
    st = sampling.state(sc, ['P1'], None, cdir)
    assert any(b['code'] == 'E_SAMPLE_INVALIDATED' for b in st['blockers'])


def test_p0_03_bound_is_per_part(tmp_path):
    import sampling
    sc = score(full_bars(30) + [ev('P2', m, '1', 0, 4, ['C4']) for m in range(30)], n=30,
               parts=[dict(id='P1', name='Bass', staves=1, group=None), dict(id='P2', name='Tenor', staves=1, group=None)])
    plan = sampling.create_plan(sc, ['P1', 'P2'], None, str(tmp_path))
    assert set(plan['parts']) == {'P1', 'P2'}
    assert all(p['n'] == sampling.plan_size(p['N']) for p in plan['parts'].values())


def test_p0_03_correct_outcome_on_a_bar_changed_later_is_inconsistent(tmp_path):
    import sampling
    sc = score(full_bars(40), n=40)
    cdir = str(tmp_path)
    plan = sampling.create_plan(sc, ['P1'], None, cdir)
    k = plan['parts']['P1']['drawn'][0]
    sampling.record_result(cdir, k, 'correct', dict(EVID), 't')
    e = next(x for x in sc['events'] if x['measure'] == sampling.unkey(k)[1])
    S.apply_ops(sc, [dict(op='set_pitch', note=e['notes'][0]['id'], pitch='D3')])
    st = sampling.state(sc, ['P1'], None, cdir)
    assert any(b['code'] == 'E_SAMPLE_INCONSISTENT' for b in st['blockers'])


# ============================================================================= P0-04 what a review depends on
def test_p0_04_drum_key_ottava_and_unpitched_change_void_pitch_review():
    sc = reviewed(score([ev('P1', 0, '1', 0, 4, ['C5'])], n=1))
    e = sc['events'][0]
    assert qa.review_state(sc, e, {'pitch'}) == 'reviewed'
    e['notes'][0]['unpitched'] = True
    assert qa.review_state(sc, e, {'pitch'}) == 'stale'
    sc = reviewed(score([ev('P1', 0, '1', 0, 4, ['C5'])], n=1))
    sc['events'][0]['notes'][0].update(unpitched=True, perc_key=54)
    reviewed(sc)
    sc['events'][0]['notes'][0]['perc_key'] = 42
    assert qa.review_state(sc, sc['events'][0], {'pitch'}) == 'stale'
    sc = reviewed(score([ev('P1', 0, '1', 0, 4, ['C5'])], n=1))
    sc['events'][0]['ottava'] = 1
    assert qa.review_state(sc, sc['events'][0], {'pitch'}) == 'stale'


def test_p0_04_replaced_evidence_voids_the_review(tmp_path):
    sc = score(full_bars(1), n=1)
    (tmp_path / 'z.png').write_bytes(b'zoom of bar 1')
    errs, _ = S.apply_ops(sc, [dict(op='mark', measures=[0], evidence=dict(kind='image', ref='z.png'))],
                          job_root=str(tmp_path))
    assert not errs, errs
    assert qa.review_state(sc, sc['events'][0], {'pitch'}, str(tmp_path)) == 'reviewed'
    (tmp_path / 'z.png').write_bytes(b'a different picture')
    assert qa.review_state(sc, sc['events'][0], {'pitch'}, str(tmp_path)) == 'evidence-changed'


def test_p0_04_two_sweep_images_do_not_cover_a_combination_neither_shows(tmp_path):
    (tmp_path / 'work' / 'checks').mkdir(parents=True)
    for f in ('a.png', 'b.png'):
        (tmp_path / f).write_bytes(f.encode())
    json.dump({'a.png': dict(parts=['P1'], measures=[0]), 'b.png': dict(parts=['P2'], measures=[1])},
              open(tmp_path / 'work' / 'checks' / 'sweep_index.json', 'w'))
    ok, why = qa.evidence_ok(str(tmp_path), dict(kind='sweep', ref=['a.png', 'b.png']), [0, 1], ['P1', 'P2'])
    assert not ok and 'single' in why


def test_p0_04_user_evidence_must_name_the_user_statement():
    ok, _ = qa.evidence_ok(None, dict(kind='user', ref='looked fine'))
    assert not ok


# ============================================================================= P0-05 publish lifecycle
def test_p0_05_early_failure_leaves_no_outdated_formal_file(tmp_path):
    root, sc = clean_pdf_job(tmp_path)
    out = root / 'out' / 'a.mid'
    assert build(root, out).returncode == 0 and out.exists()
    sc = S.load(str(root / 'work' / 'score.json'))
    S.apply_ops(sc, [dict(op='set_pitch', note=sc['events'][0]['notes'][0]['id'], pitch='D3')])
    S.save(sc, str(root / 'work' / 'score.json'))
    r = build(root, out)                                  # fails at the gate (review stale, checks stale)
    assert r.returncode != 0
    assert not out.exists() and (root / 'out' / 'a.STALE.mid').exists()


def test_p0_05_status_reports_stale_before_any_reexport(tmp_path):
    root, sc = clean_pdf_job(tmp_path)
    assert build(root, root / 'out' / 'a.mid').returncode == 0
    sc = S.load(str(root / 'work' / 'score.json'))
    S.apply_ops(sc, [dict(op='set_pitch', note=sc['events'][0]['notes'][0]['id'], pitch='D3')])
    S.save(sc, str(root / 'work' / 'score.json'))
    st = run('release.py', 'status', root / 'job.json', '--json')
    rows = json.loads(st.stdout)['records']
    assert rows[0]['state'] == 'STALE' and any('score' in w for w in rows[0]['why'])
    run('release.py', 'sweep', root / 'job.json')
    assert (root / 'out' / 'a.STALE.mid').exists() and not (root / 'out' / 'a.mid').exists()


def test_p0_05_crash_between_move_and_index_is_never_formal(tmp_path, monkeypatch):
    import release as REL, midi as M
    root, sc = clean_pdf_job(tmp_path)
    out = root / 'out' / 'a.mid'
    real = REL.save_index
    calls = dict(n=0)

    def crash(job_root, ix):
        if any(r.get('state') == 'committed' and r['id'] for r in ix['records']):
            raise RuntimeError('power cut before the index was written')
        return real(job_root, ix)
    monkeypatch.setattr(REL, 'save_index', crash)
    monkeypatch.setattr(sys, 'argv', ['midi.py', 'build', str(root / 'work' / 'score.json'), str(out), '--job',
                                      str(root / 'job.json')])
    with pytest.raises(RuntimeError):
        M.main()
    assert out.exists()                                   # moved, but no record holds it
    monkeypatch.setattr(REL, 'save_index', real)
    rows, unc = REL.print_status(str(root), job_of(root), as_json=True)
    assert 'out/a.mid' in unc
    assert not (root / 'work' / 'staging' / '.release.lock').exists()
    # the next run (of anything) recovers: the uncommitted file is renamed, then a clean release is made
    assert build(root, out).returncode == 0
    ix = REL.load_index(str(root))
    assert [r['level'] for r in ix['records'] if r['state'] == 'committed'] == ['FINAL']


def test_p0_05_exception_inside_exporter_releases_the_lock(tmp_path, monkeypatch):
    import midi as M
    root, sc = clean_pdf_job(tmp_path)
    assert build(root, root / 'out' / 'a.mid').returncode == 0              # an earlier formal file
    j = json.load(open(root / 'job.json')); j['playback'] = dict(programs={'Bass': 53})
    json.dump(j, open(root / 'job.json', 'w'))                              # ... now outdated (job settings)
    monkeypatch.setattr(M, 'write_midi', lambda *a, **k: (_ for _ in ()).throw(OSError('disk full')))
    monkeypatch.setattr(sys, 'argv', ['midi.py', 'build', str(root / 'work' / 'score.json'),
                                      str(root / 'out' / 'a.mid'), '--job', str(root / 'job.json')])
    with pytest.raises(OSError):
        M.main()
    assert not (root / 'work' / 'staging' / '.release.lock').exists()
    assert not (root / 'out' / 'a.mid').exists() and (root / 'out' / 'a.STALE.mid').exists()


# ============================================================================= P0-06 text completeness
def text_score():
    sc = reviewed(score(full_bars(2), n=2))
    sc['meta']['source_kind'] = 'pdf'
    for m in sc['measures']:
        m['page'] = 1
    sc['layout'] = dict(staves=[dict(page=1, part='P1', staff=1, system=0)])
    return sc


def text_inv(lyrics=True):
    return dict(schema='csa-inventory/1', source=dict(kind='pdf'), parts=[],
                pages={'1': dict(**{'class': 'music'}, viewed=dict(sha='x'),
                                 systems=[dict(bars=[1, 2], parts=[dict(name='Bass', staves=1, lyrics=lyrics)])])})


def line(sc, texts):
    notes = [dict(id=e['id']) for e in sc['events']]
    return dict(page=1, syllables=[dict(text=t, note=n['id'], status='checked', ipa='a', ipa_status='locked')
                                   for t, n in zip(texts, notes)], notes=notes)


def test_p0_06_lines_the_source_shows_must_be_present():
    import textqa
    sc = text_score()
    bl = textqa.text_blockers(sc, ['P1'], None, {}, None, dict(translation=False), text_inv())
    assert any(b['code'] == 'E_LYRICS_MISSING' for b in bl)


def test_p0_06_changed_line_after_review_is_unreviewed():
    import textqa
    sc = text_score()
    lyr = {'P1|1|s0': line(sc, ['Hap', 'py'])}
    lyr['P1|1|s0']['review'] = dict(hash=textqa.line_hash(lyr['P1|1|s0'], sc), evidence=dict(EVID))
    sp = dict(translation=False)
    assert not textqa.text_blockers(sc, ['P1'], None, lyr, None, sp, text_inv())
    lyr['P1|1|s0']['syllables'][1]['text'] = 'pi'
    assert any(b['code'] == 'E_LYRICS_UNREVIEWED' for b in textqa.text_blockers(sc, ['P1'], None, lyr, None, sp, text_inv()))


def test_p0_06_ipa_and_translation_follow_the_current_text():
    import textqa
    sc = text_score()
    lyr = {'P1|1|s0': line(sc, ['Hap', 'py'])}
    lyr['P1|1|s0']['review'] = dict(hash=textqa.line_hash(lyr['P1|1|s0'], sc), evidence=dict(EVID))
    tr = dict(phrases=[dict(anchor='P1|1|s0#0', source_text='Hap py', translation='快樂')])
    assert not textqa.text_blockers(sc, ['P1'], None, lyr, tr, {}, text_inv())
    lyr['P1|1|s0']['syllables'][0]['ipa_status'] = 'auto'
    assert any(b['code'] == 'E_IPA_PENDING' for b in textqa.text_blockers(sc, ['P1'], None, lyr, tr, {}, text_inv()))
    lyr['P1|1|s0']['syllables'][0].update(ipa_status='locked', text='Sad')
    lyr['P1|1|s0']['review']['hash'] = textqa.line_hash(lyr['P1|1|s0'], sc)
    assert any(b['code'] == 'E_TRANSLATION_STALE' for b in textqa.text_blockers(sc, ['P1'], None, lyr, tr, {}, text_inv()))


# ============================================================================= P0-07 scope from the source
def test_p0_07_bars_the_print_has_but_the_reading_lost_block(tmp_path):
    sc = reviewed(score(full_bars(3), n=3))
    root = pdf_job(tmp_path, sc)
    inv = json.load(open(root / 'work' / 'score_inventory.json'))
    inv['pages']['1']['systems'][0]['bars'] = [1, 4]         # the print shows 4 bars
    json.dump(inv, open(root / 'work' / 'score_inventory.json', 'w'))
    pass_reports(sc, root / 'work' / 'checks')
    r = build(root, root / 'out' / 'a.mid')
    assert r.returncode != 0 and 'E_SCOPE_MEASURES' in r.stdout


def test_p0_07_part_the_print_shows_without_notes_blocks(tmp_path):
    sc = reviewed(score(full_bars(2), n=2, parts=[dict(id='P1', name='Bass', staves=1, group=None),
                                                  dict(id='P2', name='Tenor', staves=1, group=None)]))
    root = pdf_job(tmp_path, sc)
    pass_reports(sc, root / 'work' / 'checks')
    r = build(root, root / 'out' / 'a.mid')
    assert r.returncode != 0 and 'E_SCOPE_PART_MISSING' in r.stdout


def test_p0_07_no_inventory_no_formal_output_for_a_page_source(tmp_path):
    sc = reviewed(score(full_bars(2), n=2))
    root = pdf_job(tmp_path, sc, inventory=False)
    pass_reports(sc, root / 'work' / 'checks')
    r = build(root, root / 'out' / 'a.mid')
    assert r.returncode != 0 and 'E_INVENTORY_INCOMPLETE' in r.stdout


# ============================================================================= P0-08 lineage of every output
def test_p0_08_audio_is_never_better_than_its_midi(tmp_path):
    import release as REL
    root, sc = clean_pdf_job(tmp_path)
    os.remove(root / 'work' / 'checks' / 'sweep.json')
    assert build(root, root / 'out' / 'a.mid', '--draft').returncode != 0
    assert (root / 'out' / 'a.DRAFT.mid').exists()
    R = REL.Release(str(root), job_of(root), 'audio', [str(root / 'out' / 'a.mp3')], level='final',
                    derived_from=str(root / 'out' / 'a.DRAFT.mid'), kind='audio')
    g = R.preflight(None)
    assert not g['ok'] and any(b['code'] in ('E_DERIVED_NO_SOURCE', 'E_DERIVED_QUALITY') for b in g['blockers'])


def test_p0_08_derived_output_goes_stale_with_its_source(tmp_path):
    import release as REL
    root, sc = clean_pdf_job(tmp_path)
    assert build(root, root / 'out' / 'a.mid').returncode == 0
    job = job_of(root)
    with REL.Release(str(root), job, 'audio', [str(root / 'out' / 'a.wav')], level='final',
                     derived_from=str(root / 'out' / 'a.mid'), kind='audio') as R:
        assert R.preflight(None)['ok']
        open(R.candidate(str(root / 'out' / 'a.wav')), 'wb').write(b'RIFF audio')
        R.verified(str(root / 'out' / 'a.wav'), True)
        res = R.commit(dict(kind='audio'))
    assert res['status'] == 'FINAL'
    sc = S.load(str(root / 'work' / 'score.json'))
    S.apply_ops(sc, [dict(op='set_pitch', note=sc['events'][0]['notes'][0]['id'], pitch='D3')])
    S.save(sc, str(root / 'work' / 'score.json'))
    rows, _ = REL.print_status(str(root), job, as_json=True)
    assert {r['kind']: r['state'] for r in rows} == {'midi': 'STALE', 'audio': 'STALE'}


def test_p0_08_musicxml_internal_export_is_not_a_deliverable(tmp_path):
    root, sc = clean_pdf_job(tmp_path)
    r = run('score.py', 'export', root / 'work' / 'score.json', root / 'out' / 'x.musicxml')
    assert r.returncode != 0 and not (root / 'out' / 'x.musicxml').exists()
    r = run('score.py', 'export', root / 'work' / 'score.json', root / 'work' / 'x.musicxml')
    assert r.returncode == 0
    r = run('score.py', 'export', root / 'work' / 'score.json', root / 'out' / 'x.musicxml', '--formal', '--job',
            root / 'job.json')
    assert r.returncode == 0, r.stdout + r.stderr
    import release as REL
    ix = REL.load_index(str(root))
    rec = [x for x in ix['records'] if x['kind'] == 'musicxml'][0]
    assert rec['level'] == 'FINAL' and rec['lineage']['score']


# ============================================================================= two-phase workflow (release blocker C)
def test_workflow_formal_output_needs_a_confirmed_plan(tmp_path):
    sc = reviewed(score(full_bars(2), n=2))
    root = pdf_job(tmp_path, sc, plan=False)
    pass_reports(sc, root / 'work' / 'checks')
    r = build(root, root / 'out' / 'a.mid')
    assert r.returncode != 0 and 'E_PLAN_MISSING' in r.stdout
    assert build(root, root / 'out' / 'a.mid', '--draft').returncode != 0
    assert (root / 'out' / 'a.DRAFT.mid').exists()           # drafts need no plan


def test_workflow_output_outside_the_plan_is_refused(tmp_path):
    from helpers30 import write_plan
    root, sc = clean_pdf_job(tmp_path)
    write_plan(root, [dict(kind='names', release='final')])
    r = build(root, root / 'out' / 'a.mid')
    assert r.returncode != 0 and 'E_PLAN_SCOPE' in r.stdout


def test_workflow_edited_plan_file_is_tampered(tmp_path):
    root, sc = clean_pdf_job(tmp_path)
    p = root / 'work' / 'deliverables.json'
    pl = json.load(open(p)); pl['deliverables'].append(dict(kind='midi', parts='all', measures='all', release='final',
                                                             id='extra', options={}))
    json.dump(pl, open(p, 'w'))
    assert 'E_PLAN_TAMPERED' in build(root, root / 'out' / 'a.mid').stdout


def test_workflow_states_and_one_round_of_questions(tmp_path):
    sc = reviewed(score(full_bars(2), n=2))
    root = pdf_job(tmp_path, sc, plan=False)
    inv = json.load(open(root / 'work' / 'score_inventory.json'))
    inv['pages']['1'].pop('viewed')
    json.dump(inv, open(root / 'work' / 'score_inventory.json', 'w'))
    r = run('plan.py', 'questions', root / 'job.json')
    assert r.returncode != 0 and 'not viewed' in r.stdout + r.stderr        # stage one not finished
    pdf_job(tmp_path, sc, plan=False)                                        # complete inventory again
    r = run('plan.py', 'questions', root / 'job.json')
    assert r.returncode == 0 and '[parts]' in r.stdout and '[deliverables]' in r.stdout
    pl = json.load(open(root / 'work' / 'deliverables.json'))
    assert pl['state'] == 'GOAL_PENDING'
    ans = root / 'answers.json'
    # 3.0.1: the plan states its practice modes; this workflow builds the full mix only (default: full+focus+minus)
    json.dump(dict(deliverables=['midi'], parts='all', release='final', modes=['full']), open(ans, 'w'))
    assert run('plan.py', 'confirm', root / 'job.json', ans, '--by', 'user').returncode == 0
    assert run('plan.py', 'confirm', root / 'job.json', ans, '--by', 'user').returncode != 0   # amend needs a reason
    assert run('plan.py', 'start', root / 'job.json').returncode == 0
    pass_reports(sc, root / 'work' / 'checks')
    assert build(root, root / 'out' / 'a.mid').returncode == 0
    st = run('plan.py', 'status', root / 'job.json')
    assert 'CURRENT FINAL' in st.stdout, st.stdout + st.stderr
    # the source inventory changed after confirmation: formal outputs stop until the user re-confirms
    inv = json.load(open(root / 'work' / 'score_inventory.json')); inv['risks'] = [dict(page=1, what='new')]
    json.dump(inv, open(root / 'work' / 'score_inventory.json', 'w'))
    assert 'E_PLAN_INVENTORY_CHANGED' in build(root, root / 'out' / 'b.mid').stdout
