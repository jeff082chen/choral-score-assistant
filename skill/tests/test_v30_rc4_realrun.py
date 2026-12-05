"""3.0.0-rc4: regressions from the second real run (厝, SATB + piano, Taiwanese Tâi-lô lyrics, divisi in every part).
Each test names the defect it pins down. Synthetic data only - no score of the user is packaged."""
import json, os, sys
import numpy as np
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts')
sys.path.insert(0, SCRIPTS)


# ----------------------------------------------------------------------------- phonetics: printed vocables
def test_capitalised_vocables_are_vocables_not_tailo():
    """'Woo' / 'Ah' printed on a Tâi-lô line were read as Tâi-lô ('ah' -> [aʔ]) or left pending"""
    import phonetics as PH
    syl = lambda t: dict(text=t, roman=t)
    assert PH._is_vocable_word([syl('Woo')], 'tailo', 'none')
    assert PH._is_vocable_word([syl('Ah')], 'tailo', 'none')
    assert PH._is_vocable_word([syl('Doo'), syl('Wah')], 'tailo', 'none')
    # a real Tâi-lô syllable in lower case stays a lyric syllable
    assert not PH._is_vocable_word([syl('ah')], 'tailo', 'none')
    assert not PH._is_vocable_word([syl('lâng')], 'tailo', 'none')


# ----------------------------------------------------------------------------- textqa: divisi lines (P1-01)
def _ev(eid, part, m, voice, staff=1, rest=False, tie=None):
    return dict(id=eid, part=part, measure=m, voice=voice, staff=staff, rest=rest, grace=False,
                notes=[] if rest else [dict(id=eid + '.n0', tie=tie)])


def _sc():
    ev = [_ev('B.m3.v1.a', 'P4', 3, 1), _ev('B.m3.v1.b', 'P4', 3, 1),
          _ev('B.m3.v2.a', 'P4', 3, 2), _ev('B.m3.v2.b', 'P4', 3, 2)]
    return dict(parts=[dict(id='P4', name='Bass')], events=ev, measures=[dict(page=3)] * 5)


def test_lower_voice_with_its_own_line_is_not_unlisted():
    import textqa as TQ
    sc = _sc()
    lyr = {'P4|3|s0': dict(notes=[dict(id='B.m3.v1.a'), dict(id='B.m3.v1.b')]),
           'P4|3|s0|v2': dict(notes=[dict(id='B.m3.v2.a'), dict(id='B.m3.v2.b')])}
    rec = lyr['P4|3|s0']
    # rc3: the Bass 2 events were reported as sung but missing from the Bass 1 line
    assert set(TQ.unlisted_sung_events(rec, sc, 'P4')) == {'B.m3.v2.a', 'B.m3.v2.b'}
    assert TQ.sibling_listed(lyr, 'P4|3|s0') == {'B.m3.v2.a', 'B.m3.v2.b'}
    assert TQ.unlisted_sung_events(rec, sc, 'P4', TQ.sibling_listed(lyr, 'P4|3|s0')) == []


def test_shared_voice_is_covered_but_a_new_note_is_still_reported():
    import textqa as TQ
    sc = _sc()
    rec = dict(notes=[dict(id='B.m3.v1.a'), dict(id='B.m3.v1.b')], shared_voices=[2])
    assert TQ.unlisted_sung_events(rec, sc, 'P4') == []
    sc['events'].append(_ev('B.m3.v1.c', 'P4', 3, 1))      # a note added after alignment
    assert TQ.unlisted_sung_events(rec, sc, 'P4') == ['B.m3.v1.c']


# ----------------------------------------------------------------------------- textqa: resting staff (P1-02)
def test_resting_staff_expects_no_lyric_line():
    """the inventory flags lyrics per system; a resting soprano under the bass's words got E_LYRICS_MISSING"""
    import textqa as TQ
    sc = dict(parts=[dict(id='P1', name='Soprano'), dict(id='P4', name='Bass')],
              measures=[dict(page=3)] * 3,
              events=[_ev('S.m0', 'P1', 0, 1, rest=True), _ev('B.m0', 'P4', 0, 1)],
              layout=dict(staves=[dict(page=3, part='P1', system=0, measures=[[0, 1]]),
                                  dict(page=3, part='P4', system=0, measures=[[0, 1]])]))
    inv = dict(pages={'3': dict(**{'class': 'music'}, systems=[dict(parts=[dict(name='Soprano', lyrics=True),
                                                                            dict(name='Bass', lyrics=True)])])})
    out = TQ.expected_lines(sc, ['P1', 'P4'], None, inv, None, {})
    assert 'P4|3|s0' in out and 'P1|3|s0' not in out
    sc['events'][0] = _ev('S.m0', 'P1', 0, 1)              # the soprano sings: its line is expected again
    assert 'P1|3|s0' in TQ.expected_lines(sc, ['P1', 'P4'], None, inv, None, {})


# ----------------------------------------------------------------------------- overlay: one ink judgement
def test_placer_refuses_light_ink_the_review_sees():
    """placement used the dark mask (< 150) only; a lightly printed hairpin / pencil shading counted as ink in the
    final-PDF review (adaptive binarisation) - text was placed on it and the release failed on 'ink'"""
    import overlay as OV
    ink = np.zeros((100, 200), bool)
    dark = np.zeros((100, 200), bool)
    ink[40:60, 50:150] = True                              # light shading: binarised ink, not dark
    P = OV.Placer(ink, dark)
    assert not P.free(60, 42, 120, 58, dark=True)
    assert P.free(60, 70, 120, 90, dark=True)
    ink[45, 60:61] = True
    P2 = OV.Placer(np.zeros((100, 200), bool), dark)
    assert P2.free(60, 42, 120, 58, dark=True)             # no ink at all: free


# ----------------------------------------------------------------------------- guide: combining marks
def test_guide_sets_combining_marks_in_the_latin_font():
    """Tâi-lô 'hn̄g' (n + U+0304) in an expression note printed as a missing glyph of the CJK font"""
    src = open(os.path.join(SCRIPTS, 'guide.py'), encoding='utf-8').read()
    assert 'def mx(' in src and "mx(n.get('text', ''))" in src
    assert "isinstance(n, str)" in src                     # plain-string notes accepted


# ----------------------------------------------------------------------------- release: plan state vs lineage
def test_plan_state_change_does_not_stale_outputs(tmp_path):
    """setting the plan to DELIVERED rewrote deliverables.json; its file hash was in every output's lineage"""
    import release as REL
    p = tmp_path / 'deliverables.json'
    base = dict(schema='csa-plan/1', state='GENERATING_AND_REVIEWING', history=[], answers=dict(parts=['Bass']),
                deliverables=[dict(id='names-1', kind='names', release='final')])
    p.write_text(json.dumps(base))
    a = REL._plan_sha(str(p))
    base.update(state='DELIVERED', history=[dict(to='DELIVERED')])
    p.write_text(json.dumps(base))
    assert REL._plan_sha(str(p)) == a
    base['deliverables'].append(dict(id='midi-2', kind='midi', release='final'))
    p.write_text(json.dumps(base))
    assert REL._plan_sha(str(p)) != a                      # the frozen content still counts


def test_plan_status_sets_delivered():
    src = open(os.path.join(SCRIPTS, 'plan.py'), encoding='utf-8').read()
    assert "transition(pl, 'DELIVERED'" in src


# ----------------------------------------------------------------------------- pdfreview: pronunciation line
def test_footnote_prefix_pron_is_read_back():
    src = open(os.path.join(SCRIPTS, 'pdfreview.py'), encoding='utf-8').read()
    assert "startswith(('IPA ', 'Pron. '))" in src
    o = open(os.path.join(SCRIPTS, 'overlay.py'), encoding='utf-8').read()
    assert "'Pron. ' if any(it.get('resp')" in o


# ----------------------------------------------------------------------------- validate: voice identity (P1-01)
def _vscore(bars):
    """bars: list of lists (voice, onset, dur, pitch-or-None) for one staff"""
    from fractions import Fraction as Fr
    import score as S, music
    sc = dict(schema=S.SCHEMA, meta={'source_kind': 'manual'}, parts=[dict(id='P1', name='Piano', staves=1, group=None)],
              measures=[dict(i=i, number=str(i + 1), time='4/4', length='4', pickup=False, page=None, repeat_start=False,
                             repeat_end=0, ending=None, jumps=[]) for i in range(len(bars))],
              attrs=[], tempos=[dict(measure=0, offset='0', bpm=60.0, beat='1')], events=[])
    for m, evs in enumerate(bars):
        for v, on, dur, p in evs:
            eid = S.event_id('P1', m, 1, v, Fr(on))
            e = dict(id=eid, part='P1', staff=1, voice=v, measure=m, onset=S.fs(Fr(on)), dur=S.fs(Fr(dur)), rest=p is None,
                     grace=False, tuplet=None, notes=[], lyrics=[], status='auto')
            if p:
                st, al, oc = music.parse_pitch(p)
                e['notes'].append(dict(id=eid + '.n0', step=st, alter=al, octave=oc, printed=None, tie=None, locked=False, src={}))
            sc['events'].append(e)
    return sc


def _codes(sc):
    import validate as V
    return [d['code'] for d in V.validate(sc) if d['severity'] == 'error']


def test_one_line_split_over_two_voice_ids_is_an_error():
    """rc3 mutation test: 'voice' mutations were caught 12/30 - an event moved to another voice id at the start or
    end of a bar left no gap, only the W_VOICE_PARTIAL warning"""
    ok = _vscore([[('1', 0, 2, 'C4'), ('1', 2, 2, 'D4')]])
    assert 'E_VOICE_SPLIT' not in _codes(ok)
    bad = _vscore([[('1', 0, 2, 'C4'), ('2', 2, 2, 'D4')]])
    assert 'E_VOICE_SPLIT' in _codes(bad)
    poly = _vscore([[('1', 0, 2, 'E4'), ('1', 2, 2, 'F4'), ('2', 0, 4, 'C4')]])     # real polyphony
    assert 'E_VOICE_SPLIT' not in _codes(poly)


def test_a_bar_in_a_voice_id_the_staff_never_uses_is_an_error():
    one = lambda v: [(v, 0, 4, 'C4')]
    sc = _vscore([one('1'), one('1'), one('1'), one('9'), one('1'), one('1'), one('1')])
    assert _codes(sc).count('E_VOICE_IDENTITY') == 1
    sc = _vscore([one('1'), one('1'), one('2'), one('2'), one('2'), one('1'), one('1')])   # a passage in voice 2
    assert 'E_VOICE_IDENTITY' not in _codes(sc)


# ----------------------------------------------------------------------------- align: head in another onset's column
def test_head_in_the_column_of_another_onset_is_must_resolve():
    """rc3: every align flag was advisory, so a rhythm change in a multi-voice piano staff (another voice covers
    the bar) was never a must-resolve item (Birthday piano: rhythm 20/30). rc4 promotes a head standing in the
    column of another onset; on 厝 it found a real binding error (piano m.48: two G4 boxes on the next chord)."""
    src = open(os.path.join(SCRIPTS, 'checks', 'pagechecks.py'), encoding='utf-8').read()
    assert "kind='in-column-of-other-onset', must_resolve=True" in src
    assert "must_resolve=bool(strong)" in src                # extraheads: only clear heads in a chord column / at a rest


def _plan_rows(monkeypatch, records, states, parts=('Soprano', 'Piano')):
    import release
    monkeypatch.setattr(release, 'load_index', lambda root: dict(records=records))
    monkeypatch.setattr(release, 'record_state', lambda root, job, r, ix, cache: (states[r['id']], []))
    # 3.0.1: the part map comes with the score facts of the Expected Deliverable Set
    facts = dict(parts={'P1': dict(id='P1', name='Soprano', role='voice'),
                        'P5': dict(id='P5', name='Piano', role='accompaniment')},
                 ids={'P1': 'P1', 'P5': 'P5', 'Soprano': 'P1', 'Piano': 'P5'}, lyric={'P1'}, inv=None)
    monkeypatch.setattr(release, '_score_facts', lambda job, cache: facts)
    pl = dict(deliverables=[dict(id='names-1', kind='names', release='final', parts=list(parts))])
    return release.plan_status('.', dict(work='.'), pl)[0][1]


def _rec(i, path, parts, state='committed'):
    return dict(id=i, kind='names', level='FINAL', state=state, files=[dict(path=path)], lineage=dict(parts=parts))


def test_plan_needs_every_output_of_the_kind_current(monkeypatch):
    """厝: names-1 read CURRENT while names_Piano waited for its visual review (rc4 took the first CURRENT record)"""
    recs = [_rec('a', 'out/names_S.pdf', ['P1']), _rec('b', 'out/names_Piano.pdf', ['P5'])]
    assert _plan_rows(monkeypatch, recs, dict(a='CURRENT', b='PENDING_VISUAL_REVIEW')).startswith('pending_visual_review')
    assert _plan_rows(monkeypatch, recs, dict(a='CURRENT', b='CURRENT')).startswith('CURRENT FINAL')


def test_plan_swept_output_not_regenerated_is_stale(monkeypatch):
    recs = [_rec('a', 'out/names_S.pdf', ['P1']), _rec('b', 'out/names_Piano.pdf', ['P5'], state='stale')]
    assert _plan_rows(monkeypatch, recs, dict(a='CURRENT', b='STALE')).startswith('stale')
    # renamed output: a current record holds the same parts -> not blocking
    recs.append(_rec('c', 'out/names_Pno.pdf', ['P5']))
    assert _plan_rows(monkeypatch, recs, dict(a='CURRENT', b='STALE', c='CURRENT')).startswith('CURRENT FINAL')


def test_plan_names_must_cover_every_planned_part(monkeypatch):
    recs = [_rec('a', 'out/names_S.pdf', ['P1'])]
    st = _plan_rows(monkeypatch, recs, dict(a='CURRENT'))
    assert not st.startswith('CURRENT') and 'P5' in st              # 3.0.1 wording: 'incomplete: ... names P5'
