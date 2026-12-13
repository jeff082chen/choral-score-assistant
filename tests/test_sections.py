"""a voice and its numbered parts are one section (export.sections, export.build)"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import export


def note(step, octave, onset='0'):
    return dict(onset=onset, dur='1', rest=False, pitches=[[step, 0, octave]], ties=[False])


def system(page, bars_by_staff, names):
    ncol = len(bars_by_staff[0])
    fused = dict(page=page, system=0, ncol=ncol, lengths=['1'] * ncol, repeats=[[0, 0]] * ncol,
                 staves=[dict(bars=[dict(events=b) for b in bars]) for bars in bars_by_staff])
    voices = dict(page=page, system=0, evidence={}, staves=[dict(role='voice', voices=n) for n in names])
    return fused, voices


def test_sections():
    assert export.sections(['S', 'T', 'B', 'B1', 'B2', 'Bar']) == ({'B': ['B1', 'B2']}, {'B1': 'B', 'B2': 'B'})


def test_a_part_sings_what_is_written_for_its_section_and_the_section_holds_its_parts():
    two = dict(note('C', 3), pitches=[['C', 3 - 0, 3], ['E', 0, 3]], ties=[False, False])
    a = system(1, [[[note('G', 3)]], [[note('C', 3)]]], [['B1'], ['B2']])        # the parts on a staff each
    b = system(2, [[[two]]], [['B']])                                              # the section on one staff, divided
    fused = dict(systems=[a[0], b[0]]); voices = dict(voices=['B', 'B1', 'B2'], systems=[a[1], b[1]])
    _, per, _, _ = export.build(fused, voices, None)
    pitches = lambda v, bar: sorted(n for e in per[v][bar] for n, _ in e['notes'])
    assert pitches('B', 0) == sorted(pitches('B1', 0) + pitches('B2', 0))          # the section holds its parts
    assert len(pitches('B1', 1)) == 1 and len(pitches('B2', 1)) == 1               # the divided section: one note each
    assert pitches('B1', 1)[0] > pitches('B2', 1)[0]                               # the first part the upper one
