"""3.0.0-rc3: divisi inside one written vocal part (scripts/divisi.py, references/divisi.md).
Found on the second real score (a SATB scan whose four parts all divide: shared-stem chords, own-stem voices,
unisons in between). rc2 had no way to give S1 / S2 their own practice lines: a focus file played both notes."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts'))
import pytest


def _n(step, octave, alter=0, tie=None, nid=None):
    return dict(id=nid or f'{step}{octave}', step=step, octave=octave, alter=alter, tie=tie)


def _e(eid, m, onset, dur, notes, voice='1', rest=False, grace=False):
    return dict(id=eid, part='P1', staff=1, voice=voice, measure=m, onset=onset, dur=dur, rest=rest, grace=grace,
                notes=[dict(x, id=f'{eid}.{x["id"]}') for x in notes], lyrics=[])


def _sc(events, bars=2):
    return dict(parts=[dict(id='P1', name='S', staves=1, role='voice')],
                measures=[dict(i=k, number=str(k + 1), time='4/4', length='4') for k in range(bars)],
                attrs=[], tempos=[], events=events)


def _line(sc2, pid):
    return sorted((e['measure'], e['onset'], tuple(f'{n["step"]}{n["octave"]}' for n in e['notes']) or ('r',))
                  for e in sc2['events'] if e['part'] == pid)


def test_shared_stem_chord_top_to_part_one_bottom_to_part_two_unison_to_both():
    import divisi as DV
    sc = _sc([_e('a', 0, '0', '2', [_n('C', 5)]),                               # unison
              _e('b', 0, '2', '2', [_n('E', 5), _n('C', 5)])])                  # divisi chord
    sc2, rep = DV.split(sc, ['P1'])
    assert _line(sc2, 'P1d1') == [(0, '0', ('C5',)), (0, '2', ('E5',))]
    assert _line(sc2, 'P1d2') == [(0, '0', ('C5',)), (0, '2', ('C5',))]
    assert rep['parts']['P1']['chord_bars'] == [0] and DV.coverage(sc, sc2, ['P1']) == []


def test_own_stem_voices_go_by_voice_not_by_pitch_and_a_crossing_is_reported():
    import divisi as DV
    sc = _sc([_e('u1', 0, '0', '2', [_n('C', 5)], voice='1'), _e('u2', 0, '2', '2', [_n('D', 5)], voice='1'),
              _e('l1', 0, '0', '4', [_n('E', 5)], voice='2')])                  # lower voice written above: crossed
    sc2, rep = DV.split(sc, ['P1'])
    assert _line(sc2, 'P1d1') == [(0, '0', ('C5',)), (0, '2', ('D5',))]
    assert _line(sc2, 'P1d2') == [(0, '0', ('E5',))]
    assert rep['parts']['P1']['voice_bars'] == [0] and rep['parts']['P1']['crossings']


def test_a_printed_rest_keeps_a_sub_part_silent_but_an_absent_voice_means_unison():
    import divisi as DV
    sc = _sc([_e('u1', 0, '0', '2', [_n('C', 5)], voice='1'), _e('u2', 0, '2', '2', [_n('D', 5)], voice='1'),
              _e('l1', 0, '0', '2', [_n('A', 4)], voice='2'), _e('l2', 0, '2', '2', [], voice='2', rest=True),
              _e('v1', 1, '0', '2', [_n('E', 5)], voice='1'), _e('v2', 1, '2', '2', [_n('F', 5)], voice='1'),
              _e('w1', 1, '0', '2', [_n('C', 5)], voice='2')])                  # bar 2: voice 2 absent from beat 3
    sc2, _ = DV.split(sc, ['P1'])
    assert (0, '2', ('r',)) in _line(sc2, 'P1d2') and (0, '2', ('D5',)) not in _line(sc2, 'P1d2')
    assert (1, '2', ('F5',)) in _line(sc2, 'P1d2')                              # nobody else there: both sing it
    assert DV.coverage(sc, sc2, ['P1']) == []


def test_a_tie_into_a_unison_continues_on_the_line_that_holds_the_pitch():
    import divisi as DV
    sc = _sc([_e('a', 0, '0', '4', [_n('E', 5, tie='start'), _n('C', 5, tie='start')]),
              _e('b', 1, '0', '4', [_n('C', 5, tie='stop')])])                  # the chord resolves to unison C5
    sc2, rep = DV.split(sc, ['P1'])
    top = [n for e in sc2['events'] if e['part'] == 'P1d1' and e['measure'] == 0 for n in e['notes']]
    low = [n for e in sc2['events'] if e['part'] == 'P1d2' and e['measure'] == 0 for n in e['notes']]
    assert top[0]['tie'] is None and low[0]['tie'] == 'start'                   # E5 has no partner in bar 2
    assert rep['parts']['P1']['ties_cut'] and DV.coverage(sc, sc2, ['P1']) == []


def test_three_note_chord_with_two_sub_parts_is_reported_not_dropped():
    import divisi as DV
    sc = _sc([_e('a', 0, '0', '4', [_n('G', 5), _n('E', 5), _n('C', 5)])])
    sc2, rep = DV.split(sc, ['P1'])
    assert rep['parts']['P1']['over_n'] and DV.coverage(sc, sc2, ['P1']) == []
    sc3, rep3 = DV.split(sc, ['P1'], n=3)
    assert [_line(sc3, f'P1d{k}')[0][2] for k in (1, 2, 3)] == [('G5',), ('E5',), ('C5',)]


def test_coverage_catches_a_lost_note():
    import divisi as DV
    sc = _sc([_e('b', 0, '0', '4', [_n('E', 5), _n('C', 5)])])
    sc2, _ = DV.split(sc, ['P1'])
    sc2['events'] = [e for e in sc2['events'] if e['part'] != 'P1d2']
    assert DV.coverage(sc, sc2, ['P1'])


def test_midi_plan_plays_each_sub_part_on_its_own_lane():
    import divisi as DV, midi as M
    sc = _sc([_e('a', 0, '0', '2', [_n('C', 5)]), _e('b', 0, '2', '2', [_n('E', 5), _n('C', 5)])])
    sc2, _ = DV.split(sc, ['P1'])
    pl = M.plan(sc2, ['P1d1', 'P1d2'], focus=['P1d2'])
    assert [l['name'] for l in pl['lanes']] == ['P1d1 S 1', 'P1d2 S 2']
    pitches = {l['part']: sorted(p for _, p, _, _, _ in ev) for l, ev in zip(pl['lanes'], pl['lane_notes'])}
    assert pitches == {'P1d1': [72, 76], 'P1d2': [72, 72]}
    assert [l['volume'] for l in pl['lanes']] == [45, 115]


def test_plan_asks_about_divisi_and_carries_the_answer_to_midi_and_audio():
    import plan as PL
    inv = dict(parts=[dict(name='Soprano', role='voice', divisi=True, lyrics=False), dict(name='Piano', role='accompaniment')],
               risks=[], movements=[], feasibility={})
    qs = PL.questions(inv) if hasattr(PL, 'questions') else PL.goal_questions(inv)
    assert any(q['id'] == 'divisi' and 'Soprano' in q['ask'] for q in qs)
    ds = PL.deliverables_from(dict(deliverables=['midi', 'audio', 'names'], divisi='split'))
    assert [d['options'].get('divisi') for d in ds] == ['split', 'split', None]


def _mxl_two_quartets(tmp_path):
    """an Audiveris-like page: system 1 names its staves 'Soprano, Bass', system 2 'S, B' (4 parts, 2 staves)"""
    import zipfile
    def part(pid, notes):
        ms = ''.join(f'<measure number="{k + 1}">' + ('<print new-system="yes"/>' if k in (0, 1) else '') +
                     (f'<note><pitch><step>{n}</step><octave>4</octave></pitch><duration>4</duration></note>' if n else
                      '<note><rest measure="yes"/><duration>4</duration></note>') + '</measure>'
                     for k, n in enumerate(notes))
        return f'<part id="{pid}">{ms}</part>'
    xml = ('<?xml version="1.0"?><score-partwise version="4.0"><part-list>' +
           ''.join(f'<score-part id="P{k}"><part-name>{nm}</part-name></score-part>'
                   for k, nm in ((1, 'S'), (2, 'B'), (3, 'Soprano'), (4, 'Bass'))) + '</part-list>' +
           part('P1', [None, 'C']) + part('P2', [None, 'D']) + part('P3', ['E', None]) + part('P4', ['F', None]) +
           '</score-partwise>')
    mx = tmp_path / 'p.mxl'
    with zipfile.ZipFile(mx, 'w') as z:
        z.writestr('p.xml', xml)
    book = ('<book><sheet><page><system><part logical-id="3"><staff-configuration/></part>'
            '<part logical-id="4"><staff-configuration/></part></system><system><part logical-id="1">'
            '<staff-configuration/></part><part logical-id="2"><staff-configuration/></part></system></page></sheet></book>')
    om = tmp_path / 'p.omr'
    with zipfile.ZipFile(om, 'w') as z:
        z.writestr('book.xml', book)
    return str(mx), str(om)


def test_omr_parts_split_per_system_are_regrouped_into_the_layout(tmp_path):
    """rc3-first: found on the second real score - Audiveris gave each system its own quartet of parts, the page
    had twice the layout's staves and was refused (4 of 10 pages)"""
    import omr, xml.etree.ElementTree as ET
    mx, om = _mxl_two_quartets(tmp_path)
    out = omr.regroup_by_systems(mx, om, [('S', 1), ('B', 1)], str(tmp_path / 'rg.musicxml'))
    r = ET.parse(out).getroot()
    got = [[(n.findtext('pitch/step') or 'r') for n in p.iter('note')] for p in r.findall('part')]
    assert got == [['E', 'C'], ['F', 'D']]


def test_omr_regroup_refuses_a_system_with_a_missing_staff(tmp_path):
    import omr, score as S
    mx, om = _mxl_two_quartets(tmp_path)
    with pytest.raises(S.LayoutError):
        omr.regroup_by_systems(mx, om, [('S', 1), ('A', 1), ('B', 1)], str(tmp_path / 'rg.musicxml'))


def test_set_bar_rewrites_one_staff_bar_from_compact_text_and_links_ties():
    """rc3: bars the OMR read too badly to repair note by note (the second real score: 144 structural errors)"""
    import score as S
    sc = _sc([_e('a', 0, '0', '4', [_n('C', 5)]), _e('b', 1, '0', '4', [_n('E', 5)])])
    sc['events'][0]['notes'][0]['src'] = dict(page=3, bbox=[10, 10, 5, 5])
    ops = [dict(op='set_bar', part='P1', measure=0, voices={'1': 'r/8 3:2[ C5/16 D5 E5 ] E5+C5/4 F#5!/8. G5/16 A5/4~'}),
           dict(op='set_bar', part='P1', measure=1, voices={'1': 'A5/2 R'.replace(' R', ' r/2'), '2': 'g:B4/8 C4/2 r/2'})]
    errs, _ = S.apply_ops(sc, ops)
    assert not errs, errs
    b1 = sorted((e for e in sc['events'] if e['measure'] == 0), key=lambda e: S.F(e['onset']))
    assert [e['onset'] for e in b1] == ['0', '1/2', '2/3', '5/6', '1', '2', '11/4', '3']
    chord = b1[4]['notes']
    assert {f'{n["step"]}{n["octave"]}' for n in chord} == {'E5', 'C5'}
    assert b1[1]['notes'][0]['src'].get('bbox') == [10, 10, 5, 5]     # box carried over to the nearest C5
    assert chord[1]['src'].get('bbox') is None                           # used once only
    assert b1[5]['notes'][0]['printed'] == 1 and b1[1]['tuplet'] == '3:2'
    a2 = [e for e in sc['events'] if e['measure'] == 1 and e['voice'] == '1' and not e['rest']][0]
    assert b1[-1]['notes'][0]['tie'] == 'start' and a2['notes'][0]['tie'] == 'stop'
    assert any(e['grace'] for e in sc['events'] if e['measure'] == 1)


def test_set_bar_refuses_a_bar_that_does_not_add_up():
    import score as S
    sc = _sc([_e('a', 0, '0', '4', [_n('C', 5)])])
    errs, _ = S.apply_ops(sc, [dict(op='set_bar', part='P1', measure=0, voices={'1': 'C5/4 D5/4 E5/4'})])
    assert errs and 'adds up' in errs[0] and sc['events'][0]['id'] == 'a'     # nothing changed
