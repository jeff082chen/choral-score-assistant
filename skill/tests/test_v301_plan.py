"""3.0.1 P0-02: DELIVERED only when the Expected Deliverable Set of the confirmed plan is complete - every kind,
part, bar range, practice mode (full / focus / minus-one, divisi sub-parts as lines), format, option and level.
3.0.0 checked part coverage for names / midi / musicxml only: a missing text PDF, focus or minus-one file or audio
rendering still read DELIVERED. Fail-first: run with CSA_SCRIPTS pointing at the 3.0.0 scripts folder."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts'))
import pytest

PARTS = [dict(id='P1', name='Soprano', staves=1, role='voice'), dict(id='P2', name='Piano', staves=2,
                                                                           role='accompaniment')]


def _job(tmp_path):
    w = tmp_path / 'work'
    w.mkdir(exist_ok=True)
    ev = [dict(id='e1', part='P1', staff=1, voice='1', measure=0, onset='0', dur='4', rest=False, grace=False,
               notes=[], lyrics=[dict(text='la')]),
          dict(id='e2', part='P2', staff=1, voice='1', measure=0, onset='0', dur='4', rest=False, grace=False,
               notes=[], lyrics=[])]
    json.dump(dict(parts=PARTS, measures=[dict(i=0, length='4')], events=ev), open(w / 'score.json', 'w'))
    return dict(work=str(w), _path=str(tmp_path / 'job.json'))


def _rec(rid, kind, files, parts=None, measures=None, extra=None, manifest=None, level='FINAL'):
    return dict(id=rid, kind=kind, level=level, state='committed', files=[dict(path=f) for f in files],
                lineage=dict(parts=parts, measures=measures, extra=extra or {}), manifest=manifest)


def _midi(tmp_path, rid, entries, parts=('P1', 'P2')):
    """entries: [(mode, lane, file)]"""
    man = f'out/{rid}.manifest.json'
    (tmp_path / 'out').mkdir(exist_ok=True)
    json.dump(dict(kind='midi', outputs=[dict(file=os.path.basename(f), path=f, mode=m, lane=l)
                                         for m, l, f in entries]), open(tmp_path / man, 'w'))
    return _rec(rid, 'midi', [f for _, _, f in entries], parts=list(parts), manifest=man)


def _audio(tmp_path, rid, src, ext='mp3'):
    man = f'out/{rid}.manifest.json'
    (tmp_path / 'out').mkdir(exist_ok=True)
    json.dump(dict(kind='audio', source_midi=src), open(tmp_path / man, 'w'))
    return _rec(rid, 'audio', [src.replace('.mid', f'.{ext}')], manifest=man)


def _status(monkeypatch, tmp_path, deliverables, records, states=None, answers=None):
    import release
    job = _job(tmp_path)
    monkeypatch.setattr(release, 'load_index', lambda root: dict(records=records))
    monkeypatch.setattr(release, 'record_state',
                        lambda root, job_, r, ix=None, cache=None: ((states or {}).get(r['id'], 'CURRENT'), []))
    pl = dict(deliverables=deliverables, answers=answers or {})
    return {d['id']: st for d, st in release.plan_status(str(tmp_path), job, pl)}


def _d(kind, i, **kw):
    return dict(dict(id=f'{kind}-{i}', kind=kind, parts=['Soprano', 'Piano'], measures='all', release='final',
                     options={}), **kw)


FULL = [('full', None, 'out/m/all.mid'), ('focus', 'P1', 'out/m/S focus.mid'), ('focus', 'P2', 'out/m/P focus.mid'),
        ('minus', 'P1', 'out/m/S minus.mid')]


def test_a_missing_text_pdf_is_not_delivered(monkeypatch, tmp_path):
    d = _d('text', 1, options=dict(ipa=True))
    ok = _rec('t1', 'text', ['out/text_S.pdf'], parts=['P1'], extra=dict(layers=dict(ipa=True)))
    assert _status(monkeypatch, tmp_path, [d], [ok])['text-1'].startswith('CURRENT')
    # the sung part has no text PDF at all: only a piano text PDF (nothing to print) exists
    other = _rec('t2', 'text', ['out/text_P.pdf'], parts=['P2'], extra=dict(layers=dict(ipa=True)))
    assert not _status(monkeypatch, tmp_path, [d], [other])['text-1'].startswith('CURRENT')


def test_text_without_the_planned_ipa_layer_is_not_delivered(monkeypatch, tmp_path):
    d = _d('text', 1, options=dict(ipa=True, translation='zh-TW'))
    r = _rec('t1', 'text', ['out/text_S.pdf'], parts=['P1'], extra=dict(layers=dict(ipa=True, translation=False)))
    assert not _status(monkeypatch, tmp_path, [d], [r])['text-1'].startswith('CURRENT')


def test_missing_focus_or_minus_one_files_are_not_delivered(monkeypatch, tmp_path):
    d = _d('midi', 1, options=dict(modes=['full', 'focus', 'minus']))
    assert _status(monkeypatch, tmp_path, [d], [_midi(tmp_path, 'm1', FULL)])['midi-1'].startswith('CURRENT')
    assert not _status(monkeypatch, tmp_path, [d], [_midi(tmp_path, 'm2', FULL[:3])])['midi-1'].startswith('CURRENT')
    assert not _status(monkeypatch, tmp_path, [d], [_midi(tmp_path, 'm3', FULL[:1])])['midi-1'].startswith('CURRENT')


def test_divisi_sub_parts_are_lines_of_their_own(monkeypatch, tmp_path):
    d = _d('midi', 1, options=dict(modes=['focus'], divisi='split:P1'))
    whole = _midi(tmp_path, 'm1', [('focus', 'P1', 'out/m/S focus.mid'), ('focus', 'P2', 'out/m/P focus.mid')])
    assert not _status(monkeypatch, tmp_path, [d], [whole])['midi-1'].startswith('CURRENT')
    split = _midi(tmp_path, 'm2', [('focus', 'P1d1', 'out/m/S1.mid'), ('focus', 'P1d2', 'out/m/S2.mid'),
                                   ('focus', 'P2', 'out/m/P focus.mid')])
    assert _status(monkeypatch, tmp_path, [d], [split])['midi-1'].startswith('CURRENT')


def test_every_midi_file_needs_its_audio_rendering_in_the_planned_format(monkeypatch, tmp_path):
    dm = _d('midi', 1, options=dict(modes=['full', 'focus', 'minus']))
    da = _d('audio', 2, options=dict(modes=['full', 'focus', 'minus'], format='mp3'))
    m = _midi(tmp_path, 'm1', FULL)
    auds = [_audio(tmp_path, f'a{i}', f) for i, (_, _, f) in enumerate(FULL)]
    assert _status(monkeypatch, tmp_path, [dm, da], [m] + auds)['audio-2'].startswith('CURRENT')
    assert not _status(monkeypatch, tmp_path, [dm, da], [m] + auds[:-1])['audio-2'].startswith('CURRENT')
    wav = auds[:-1] + [_audio(tmp_path, 'aw', FULL[-1][2], ext='wav')]
    assert not _status(monkeypatch, tmp_path, [dm, da], [m] + wav)['audio-2'].startswith('CURRENT')


def test_outputs_covering_fewer_bars_than_planned_are_not_delivered(monkeypatch, tmp_path):
    d = _d('names', 1, parts=['Soprano'])
    part = _rec('n1', 'names', ['out/names_S.pdf'], parts=['P1'], measures=[0, 10])
    assert not _status(monkeypatch, tmp_path, [d], [part])['names-1'].startswith('CURRENT')


def test_names_in_another_naming_system_are_not_the_planned_output(monkeypatch, tmp_path):
    d = _d('names', 1, parts=['Soprano'], options=dict(naming='letter'))
    r = _rec('n1', 'names', ['out/names_S.pdf'], parts=['P1'], extra=dict(naming=dict(system='fixed-do')))
    assert not _status(monkeypatch, tmp_path, [d], [r])['names-1'].startswith('CURRENT')


def test_a_checked_output_does_not_satisfy_a_final_plan(monkeypatch, tmp_path):
    d = _d('names', 1, parts=['Soprano'])
    r = _rec('n1', 'names', ['out/names_S.pdf'], parts=['P1'], level='CHECKED')
    assert not _status(monkeypatch, tmp_path, [d], [r])['names-1'].startswith('CURRENT')


def test_the_plan_records_practice_modes_and_audio_format():
    import plan as PL
    ds = PL.deliverables_from(dict(deliverables=['midi', 'audio'], parts='all'))
    assert ds[0]['options']['modes'] == ['full', 'focus', 'minus'] and ds[1]['options']['format'] == 'mp3'
    ds = PL.deliverables_from(dict(deliverables=['midi'], parts='all', modes=['focus']))
    assert ds[0]['options']['modes'] == ['focus']
    with pytest.raises(PL.PlanError):
        PL.deliverables_from(dict(deliverables=['midi'], parts='all', modes=['karaoke']))


def test_midi_manifest_says_which_mode_and_line_each_file_is():
    import inspect, midi as M
    src = inspect.getsource(M)
    assert "mode='focus', lane=pid" in src and "mode='minus', lane=pid" in src and "mode=r.get('mode')" in src
