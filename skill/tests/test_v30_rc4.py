"""3.0.0-rc4 regressions (P0-01 sample records, P0-02 MusicXML semantics, P0-03 PDF visual review gate).
Fail-first against 3.0.0-rc3: run with CSA_SCRIPTS pointing at the rc3 scripts folder."""
import copy, json, os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts'))
sys.path.insert(0, HERE)
import sampling as SM
from test_p0 import score as p0_score, full_bars, EVID

ERR = [dict(aspect='pitch', what='E4 read as F4')]


def _bars(n=60):
    return p0_score(full_bars(n), n=n)


def _fail_one(sc, cdir):
    """a plan whose sample finds ONE erroneous bar: with N=60 that already misses the 15 % target"""
    plan = SM.create_plan(sc, ['P1'], None, cdir)
    dr = plan['parts']['P1']['drawn']
    for i, k in enumerate(dr):
        SM.record_result(cdir, k, 'error' if i == 0 else 'correct', dict(EVID), 'r1', sc=sc,
                         errors=ERR if i == 0 else None)
    return plan, dr[0]


def _part(sc, cdir):
    return SM.state(sc, ['P1'], None, cdir)['summary']['parts']['P1']


def _try(fn, *a, **k):
    try:
        fn(*a, **k)
        return True
    except (ValueError, TypeError):
        return False


# ----------------------------------------------------------------------------- P0-01
def test_p0_01_baseline_one_error_fails_the_sample(tmp_path):
    sc = _bars(); cdir = str(tmp_path / 'c')
    _fail_one(sc, cdir)
    assert not _part(sc, cdir)['accepted']


def test_p0_01_an_error_cannot_be_overwritten_by_correct(tmp_path):
    """rc3: record_result(unit, 'correct') replaced the earlier 'error' and the failed sample passed again"""
    sc = _bars(); cdir = str(tmp_path / 'c')
    _, bad = _fail_one(sc, cdir)
    _try(SM.record_result, cdir, bad, 'correct', dict(EVID), 'r1', sc=sc)
    p = _part(sc, cdir)
    assert not p['accepted'] and p['errors'] >= 1


def test_p0_01_correct_then_recheck_keeps_the_initial_error(tmp_path):
    sc = _bars(); cdir = str(tmp_path / 'c')
    _, bad = _fail_one(sc, cdir)
    m = SM.unkey(bad)[1]
    e = next(e for e in sc['events'] if e['measure'] == m)
    e['notes'][0]['step'] = 'D' if e['notes'][0]['step'] != 'D' else 'E'          # the correction
    for kind, out in (('correction', None), ('recheck', 'correct')):
        _try(SM.record_result, cdir, bad, out or 'correct', dict(EVID), 'r1', sc=sc, corrected='E4 -> F4',
             **({'kind': kind} if 'kind' in SM.record_result.__code__.co_varnames else {}))
    p = _part(sc, cdir)
    assert not p['accepted'] and p['errors'] == 1
    r = SM.load(cdir)[1][bad]
    assert [h['kind'] for h in r['history']] == ['initial', 'correction', 'recheck']
    assert r['outcome'] == 'error'


def test_p0_01_repeated_initial_records_are_refused(tmp_path):
    sc = _bars(); cdir = str(tmp_path / 'c')
    plan = SM.create_plan(sc, ['P1'], None, cdir)
    k = plan['parts']['P1']['drawn'][0]
    SM.record_result(cdir, k, 'error', dict(EVID), 'r1', sc=sc, errors=ERR)
    with pytest.raises(ValueError):
        SM.record_result(cdir, k, 'correct', dict(EVID), 'r1', sc=sc)
    with pytest.raises(ValueError):
        SM.record_result(cdir, k, 'error', dict(EVID), 'r1', sc=sc, errors=ERR)


def test_p0_01_an_edited_results_file_counts_as_an_error(tmp_path):
    sc = _bars(); cdir = str(tmp_path / 'c')
    _, bad = _fail_one(sc, cdir)
    rp = os.path.join(cdir, 'sample_results.json')
    d = json.load(open(rp))
    d[bad]['outcome'] = 'correct'; d[bad]['errors'] = []
    for h in d[bad].get('history') or []:
        h['outcome'] = 'correct'
    json.dump(d, open(rp, 'w'))
    st = SM.state(sc, ['P1'], None, cdir)
    assert not st['summary']['parts']['P1']['accepted']
    assert any(b['code'] == 'E_SAMPLE_TAMPERED' for b in st['blockers'])


def test_p0_01_an_amendment_to_correct_is_audited_but_not_counted(tmp_path):
    sc = _bars(); cdir = str(tmp_path / 'c')
    _, bad = _fail_one(sc, cdir)
    if 'kind' not in SM.record_result.__code__.co_varnames:
        pytest.fail('rc3 has no amendment record: an initial verdict can only be overwritten')
    with pytest.raises(ValueError):                                      # no reason
        SM.record_result(cdir, bad, 'correct', dict(EVID), 'r2', sc=sc, kind='amendment')
    with pytest.raises(ValueError):                                      # same reviewer
        SM.record_result(cdir, bad, 'correct', dict(EVID), 'r1', sc=sc, kind='amendment', reason='misread')
    SM.record_result(cdir, bad, 'correct', dict(EVID), 'r2', sc=sc, kind='amendment',
                     reason='the print has F4; the first reviewer looked at the wrong staff')
    p = _part(sc, cdir)
    assert not p['accepted'] and p['errors'] == 1
    assert SM.load(cdir)[1][bad]['history'][-1]['kind'] == 'amendment'


def test_p0_01_an_amendment_to_error_is_counted(tmp_path):
    sc = _bars(); cdir = str(tmp_path / 'c')
    plan = SM.create_plan(sc, ['P1'], None, cdir)
    for k in plan['parts']['P1']['drawn']:
        SM.record_result(cdir, k, 'correct', dict(EVID), 'r1', sc=sc)
    assert _part(sc, cdir)['accepted']
    k = plan['parts']['P1']['drawn'][0]
    if 'kind' not in SM.record_result.__code__.co_varnames:
        pytest.fail('rc3 has no amendment record')
    SM.record_result(cdir, k, 'error', dict(EVID), 'r2', sc=sc, errors=ERR, kind='amendment', reason='missed a tie')
    assert not _part(sc, cdir)['accepted']


def test_p0_01_the_failed_part_still_falls_back_after_fix_and_new_plan(tmp_path):
    sc = _bars(); cdir = str(tmp_path / 'c')
    _, bad = _fail_one(sc, cdir)
    _try(SM.record_result, cdir, bad, 'correct', dict(EVID), 'r1', sc=sc)
    again = SM.create_plan(sc, ['P1'], None, cdir, reason='after fixing')
    assert again['parts']['P1']['fallback']


def test_p0_01_a_clean_sample_still_passes(tmp_path):
    sc = _bars(); cdir = str(tmp_path / 'c')
    plan = SM.create_plan(sc, ['P1'], None, cdir)
    for k in plan['parts']['P1']['drawn']:
        SM.record_result(cdir, k, 'correct', dict(EVID), 'r1', sc=sc)
    st = SM.state(sc, ['P1'], None, cdir)
    assert st['summary']['parts']['P1']['accepted'] and not st['blockers']


# ----------------------------------------------------------------------------- P0-02
import xml.etree.ElementTree as ET
def _fev(part, m, staff, voice, onset, dur, notes=(), rest=False, **kw):
    eid = f'{part}.m{m}.s{staff}.v{voice}.o{onset.replace("/", "_")}'
    ns = [dict(id=f'{eid}.n{i}', step=s, alter=a, octave=o, printed=None, tie=t) for i, (s, a, o, t) in enumerate(notes)]
    d = dict(id=eid, part=part, staff=staff, voice=str(voice), measure=m, onset=onset, dur=dur, rest=rest,
             grace=False, tuplet=None, notes=ns, lyrics=[], status='auto')
    d.update(kw)
    return d


def semantic_score():
    ms = []
    for i, t in enumerate(['4/4', '4/4', '3/4', '3/4']):
        ms.append(dict(i=i, number=str(i + 1), time=t, length='4' if t == '4/4' else '3', pickup=False, page=1,
                       repeat_start=i == 0, repeat_end=1 if i == 1 else 0, ending=None, jumps=[]))
    ms[3]['jumps'] = ['Fine']
    parts = [dict(id='P1', name='Soprano', staves=1, group=None, role='voice', midi_program=52),
             dict(id='P2', name='Clarinet', staves=1, group=None, role='accompaniment', midi_program=71,
                  transpose=dict(chromatic=-2, diatonic=-1, source='musicxml')),
             dict(id='P3', name='Piano', staves=2, group=None, role='accompaniment', midi_program=0)]
    attrs = []
    for p in parts:
        for st in range(1, p['staves'] + 1):
            attrs.append(dict(part=p['id'], staff=st, measure=0, offset='0', clef='bass' if st == 2 else 'treble'))
            attrs.append(dict(part=p['id'], staff=st, measure=0, offset='0', key=0))
            attrs.append(dict(part=p['id'], staff=st, measure=2, offset='0', key=-1))
        attrs.append(dict(part=p['id'], staff=None, measure=0, offset='0', time='4/4'))
        attrs.append(dict(part=p['id'], staff=None, measure=2, offset='0', time='3/4'))
    attrs.append(dict(part='P3', staff=2, measure=3, offset='0', clef='treble'))
    tempos = [dict(measure=0, offset='0', bpm=80.0, beat='1'), dict(measure=2, offset='0', bpm=60.0, beat='3/2')]
    E = []
    for p in ('P1', 'P2'):
        E += [_fev(p, 0, 1, 1, '0', '3/2', [('C', 0, 5, None)], type='quarter', dots=1),
              _fev(p, 0, 1, 1, '3/2', '1/2', [('D', 0, 5, None)], type='eighth', dots=0),
              _fev(p, 0, 1, 1, '2', '2', [('E', 0, 5, None)], type='half', dots=0),
              _fev(p, 1, 1, 1, '0', '1/3', [('F', 0, 5, None)], tuplet='3:2', type='eighth', dots=0),
              _fev(p, 1, 1, 1, '1/3', '1/3', [('G', 0, 5, None)], tuplet='3:2', type='eighth', dots=0),
              _fev(p, 1, 1, 1, '2/3', '1/3', [('A', 0, 5, None)], tuplet='3:2', type='eighth', dots=0),
              _fev(p, 1, 1, 1, '1', '3', [('B', -1, 4, None)], type='half', dots=1),
              _fev(p, 2, 1, 1, '0', '3', [('F', 0, 4, None)], type='half', dots=1),
              _fev(p, 3, 1, 1, '0', '3', [('F', 0, 4, None)], type='half', dots=1)]
    # piano: two voices on staff 1 in every bar (logical voice identity), 8va over bar 2 of staff 1
    for m, L in ((0, 4), (1, 4), (2, 3), (3, 3)):
        ott = dict(ottava=1) if m == 1 else {}
        E += [_fev('P3', m, 1, 1, '0', str(L), [('C', 0, 6 if m == 1 else 5, None)], **ott),
              _fev('P3', m, 1, 2, '0', str(L), [('E', 0, 4 + (1 if m == 1 else 0), None)], **ott)]
        E += [_fev('P3', m, 2, 1, '0', str(L), [('C', 0, 3 if m < 3 else 4, None)])]
    for e in E:
        for n in e['notes']:
            if n['alter']:
                n['printed'] = n['alter']
        if e['part'] == 'P3':
            e['type'] = 'whole' if e['dur'] == '4' else 'half'
            e['dots'] = 0 if e['dur'] == '4' else 1
    return dict(schema='csa-score/2', meta=dict(title='rc4 fixture'), parts=parts, measures=ms, attrs=attrs,
                tempos=tempos, events=E, layout={}, scope={})


def _mx():
    import mxlcheck
    return mxlcheck


def _export(tmp_path, sc, name='f.musicxml'):
    import score as SC
    out = str(tmp_path / name)
    SC.export_musicxml(sc, out)
    return out


def _sc_endings():
    sc = semantic_score()
    sc['measures'][1]['ending'] = [1]
    sc['measures'][2]['ending'] = [2]
    return sc


ALL = ['P1', 'P2', 'P3']


def test_p0_02_changed_time_and_key_signatures_are_differences(tmp_path):
    """rc3: 0 differences for a file whose time and key signatures had been changed"""
    MX = _mx(); sc = semantic_score()
    f = _export(tmp_path, sc)
    r = ET.parse(f).getroot()
    for t in r.iter('time'):
        t.find('beats').text = '5'
    for k in r.iter('key'):
        k.find('fifths').text = '3'
    ET.ElementTree(r).write(f)
    cls = {d[0] for d in MX.check(sc, f, ALL)}
    assert {'time', 'key'} <= cls


def test_p0_02_the_exporter_writes_every_semantic_class(tmp_path):
    """transpose, octave-shift, Fine (+ <sound>), endings, stable voice numbers: 0 differences on its own file"""
    MX = _mx(); sc = _sc_endings()
    f = _export(tmp_path, sc)
    assert MX.check(sc, f, ALL) == []
    raw = open(f).read()
    for tag in ('<transpose>', '<octave-shift type="down"', 'fine="yes"', '<ending number="1" type="start"',
                '<ending number="2" type="start"', '<time-modification>', '<dot'):
        assert tag in raw, tag


SEM = ['time', 'key', 'clef', 'transpose', 'ottava', 'tempo', 'tempo_unit', 'repeat', 'repeat_drop', 'ending', 'jump',
       'voice_identity', 'dots', 'tuplet', 'pitch', 'onset', 'duration', 'staff', 'voice']


@pytest.mark.parametrize('cls', SEM)
def test_p0_02_every_mutation_class_is_caught(tmp_path, cls):
    MX = _mx(); sc = _sc_endings()
    f = _export(tmp_path, sc)
    muts = MX.mutations(ET.parse(f).getroot())
    assert muts.get(cls) is not None, f'no {cls} target in the fixture'
    d = MX.compare(MX.expected(sc, ALL), MX.read_xml(muts[cls]))
    assert {x[0] for x in d} & MX.EXPECT[cls], (cls, d)


def test_p0_02_equivalent_representations_are_not_differences(tmp_path):
    MX = _mx(); sc = semantic_score()
    f = _export(tmp_path, sc)
    r = ET.parse(f).getroot()
    P = r.findall('part')[0]
    M = P.findall('measure')[1]                       # restate the unchanged 4/4 and key in bar 2
    at = ET.Element('attributes')
    k = ET.SubElement(at, 'key'); ET.SubElement(k, 'fifths').text = '0'; ET.SubElement(k, 'mode').text = 'major'
    t = ET.SubElement(at, 'time'); ET.SubElement(t, 'beats').text = '4'; ET.SubElement(t, 'beat-type').text = '4'
    M.insert(0, at)
    tr = next(r.iter('transpose'))                    # -2 chromatic / -1 diatonic as octave-change form is the same
    ET.ElementTree(r).write(f)
    assert MX.check(sc, f, ALL) == []


def test_p0_02_printed_and_played_tempo_are_told_apart(tmp_path):
    MX = _mx(); sc = semantic_score()
    f = _export(tmp_path, sc)
    r = ET.parse(f).getroot()
    snd = next(x for x in r.iter('sound') if x.get('tempo'))
    snd.set('tempo', str(float(snd.get('tempo')) * 2))        # the mark is unchanged, what is played is not
    ET.ElementTree(r).write(f)
    d = MX.check(sc, f, ALL)
    assert [x for x in d if x[0] == 'tempo' and x[2] == 'playback']
    assert MX.LAYER['tempo'] == 'both' and MX.LAYER['key'] == 'printed'


def test_p0_02_a_lone_lower_voice_keeps_its_voice_number(tmp_path):
    """rc3 numbered voices per bar: a bar holding only voice 2 wrote it as voice 1 (Birthday P6, staff 2)"""
    MX = _mx(); sc = semantic_score()
    sc['events'] = [e for e in sc['events'] if not (e['part'] == 'P3' and e['measure'] == 2 and e['staff'] == 1
                                                    and e['voice'] == '1')]
    sc['events'].append(_fev('P3', 2, 1, 1, '0', '3', rest=True, type='half', dots=1))
    sc['events'] = [e for e in sc['events'] if not (e['part'] == 'P3' and e['measure'] == 3 and e['staff'] == 1
                                                    and e['voice'] == '1')]
    f = _export(tmp_path, sc)
    assert not [x for x in MX.check(sc, f, ALL) if x[0] == 'voice_identity']


def test_p0_02_unsupported_semantics_are_listed(tmp_path):
    MX = _mx(); sc = semantic_score()
    assert MX.unsupported(sc) == []
    sc['measures'][3]['jumps'] = ['Fine', 'SomethingElse']
    sc['attrs'].append(dict(part='P1', staff=1, measure=3, offset='0', clef='percussion'))
    u = MX.unsupported(sc)
    assert any('SomethingElse' in x for x in u) and any('percussion' in x for x in u)


# ----------------------------------------------------------------------------- P0-03
import subprocess
SCRIPTS = os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts')


def _pdf(path, pages=2, mark=''):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=(300, 400))
    for i in range(pages):
        c.drawString(40, 300, f'page {i + 1} {mark}')
        c.showPage()
    c.save()
    return path


def _job(tmp_path):
    root = tmp_path / 'job'
    (root / 'work').mkdir(parents=True)
    (root / 'out').mkdir()
    _pdf(root / 'x.pdf', 2)
    json.dump(dict(pdf='x.pdf'), open(root / 'job.json', 'w'))
    from common import load_job
    return root, load_job(str(root / 'job.json'))


def _release(root, job, kind, pages=2, monkeypatch=None, required=None):
    """commit a formal PDF through the release controller (the gate itself is tested elsewhere)"""
    import release as REL
    out = root / 'out' / f'{kind}.pdf'
    if monkeypatch is not None and required is not None:
        import pdfreview as PRV
        monkeypatch.setattr(PRV, 'content_pages', lambda job, pdf, man: list(required))
    with REL.Release(str(root), job, kind, [str(out)], level='final') as R:
        R.gate = dict(ok=True, blockers=[])
        _pdf(R.candidate(str(out)), pages, mark=kind)
        R.verified(str(out), True)
        res = R.commit(dict(kind=kind if kind == 'guide' else 'pdf-' + kind, source_pages=[1, 2]))
    return out, res


def _state(root, job):
    import release as REL
    ix = REL.load_index(str(root))
    return [REL.record_state(str(root), job, r, ix)[0] for r in ix['records']]


def _look(root, out, pages):
    for cmd in (['tiles', str(root / 'job.json'), str(out), '--pages', pages],
                ['visual', str(root / 'job.json'), str(out), '--pages', pages, '--reviewer', 'r1']):
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, 'pdfreview.py')] + cmd, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr


def _programmatic_ok(job, out):
    import pdfreview as PRV
    from common import write_json_atomic
    rp = PRV.record_path(job, str(out))
    rec = json.load(open(rp)) if os.path.exists(rp) else {}
    rec.update(pdf_sha=PRV.sha_file(str(out)), programmatic=dict(ok=True, classes={}, stats={}, problems=[],
                                                                 version=PRV.REVIEW_VERSION))
    write_json_atomic(rp, rec)


def test_p0_03_an_unreviewed_final_pdf_is_not_current(tmp_path, monkeypatch):
    """rc3: overlay committed FINAL and release.py called it CURRENT before anyone looked at a page"""
    root, job = _job(tmp_path)
    _release(root, job, 'names', monkeypatch=monkeypatch, required=[1, 2])
    assert _state(root, job) == ['PENDING_VISUAL_REVIEW']


def test_p0_03_a_partial_visual_review_is_not_enough(tmp_path, monkeypatch):
    root, job = _job(tmp_path)
    out, _ = _release(root, job, 'names', monkeypatch=monkeypatch, required=[1, 2])
    _programmatic_ok(job, out)
    _look(root, out, '1')
    assert _state(root, job) == ['PENDING_VISUAL_REVIEW']


def test_p0_03_a_complete_review_makes_it_current_and_a_change_voids_it(tmp_path, monkeypatch):
    root, job = _job(tmp_path)
    out, _ = _release(root, job, 'names', monkeypatch=monkeypatch, required=[1, 2])
    _programmatic_ok(job, out)
    _look(root, out, '1-2')
    assert _state(root, job) == ['CURRENT']
    _pdf(out, 2, mark='edited after the review')
    assert _state(root, job) == ['STALE']


def test_p0_03_a_visual_review_without_the_programmatic_one_is_not_enough(tmp_path, monkeypatch):
    root, job = _job(tmp_path)
    out, _ = _release(root, job, 'names', monkeypatch=monkeypatch, required=[1, 2])
    _look(root, out, '1-2')
    assert _state(root, job) == ['PENDING_VISUAL_REVIEW']


def test_p0_03_appendix_pages_are_in_the_required_set(tmp_path, monkeypatch):
    """the page set is frozen at commit: a 3-page copy whose 3rd page is the gloss appendix needs page 3 too"""
    root, job = _job(tmp_path)
    out, res = _release(root, job, 'text', pages=3, monkeypatch=monkeypatch, required=[1, 3])
    assert res['record']['visual_required'] == {'out/text.pdf': [1, 3]}
    _programmatic_ok(job, out)
    _look(root, out, '1')
    assert _state(root, job) == ['PENDING_VISUAL_REVIEW']
    _look(root, out, '1,3')
    assert _state(root, job) == ['CURRENT']


def test_p0_03_the_guide_needs_a_look_at_every_page(tmp_path):
    root, job = _job(tmp_path)
    out, res = _release(root, job, 'guide', pages=2)
    assert _state(root, job) == ['PENDING_VISUAL_REVIEW']
    _look(root, out, '1-2')
    assert _state(root, job) == ['CURRENT']


def test_p0_03_the_plan_counts_only_current_pdfs(tmp_path, monkeypatch):
    import release as REL
    root, job = _job(tmp_path)
    _release(root, job, 'names', monkeypatch=monkeypatch, required=[1, 2])
    pl = dict(deliverables=[dict(kind='names', release='final')])
    assert REL.plan_status(str(root), job, pl)[0][1] != 'missing'
    assert not REL.plan_status(str(root), job, pl)[0][1].startswith('CURRENT')


def test_p0_03_a_replaced_review_image_voids_the_look(tmp_path, monkeypatch):
    root, job = _job(tmp_path)
    out, _ = _release(root, job, 'names', monkeypatch=monkeypatch, required=[1, 2])
    _programmatic_ok(job, out)
    _look(root, out, '1-2')
    import pdfreview as PRV
    rec = json.load(open(PRV.record_path(job, str(out))))
    img = root / rec['visual']['2']['image']
    from PIL import Image
    Image.new('RGB', (10, 10), 'white').save(str(img))
    assert _state(root, job) == ['PENDING_VISUAL_REVIEW']
