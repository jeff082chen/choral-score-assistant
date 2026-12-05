"""3.0.1 (user request): sung parts play as piano in the MIDI unless a program is given. Fail-first on 3.0.0
(CSA_SCRIPTS=<3.0.0>/scripts): 3.0.0 played them as choir aahs (GM 52)."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts'))


def _sc():
    ev = lambda pid, m: dict(id=f'{pid}{m}', part=pid, staff=1, voice='1', measure=m, onset='0', dur='4', rest=False,
                             grace=False, lyrics=[], notes=[dict(id='n', step='C', octave=5, alter=0, tie=None)])
    return dict(parts=[dict(id='P1', name='Soprano', staves=1, role='voice'),
                       dict(id='P2', name='Tenor', staves=1, role='voice'),
                       dict(id='P3', name='Organ', staves=2, role='accompaniment')],
                measures=[dict(i=0, number='1', time='4/4', length='4')], attrs=[], tempos=[],
                events=[ev('P1', 0), ev('P2', 0), ev('P3', 0)])


def test_sung_parts_default_to_piano():
    import midi as M
    pl = M.plan(_sc(), ['P1', 'P2', 'P3'])
    progs = {l['part']: l['program'] for l in pl['lanes']}
    assert progs == {'P1': 0, 'P2': 0, 'P3': 19}                  # accompaniment keeps its own instrument


def test_an_unnamed_part_defaults_to_piano():
    import midi as M
    assert M.default_program(dict(name='Part 3')) == 0


def test_a_given_program_still_wins():
    import midi as M
    pl = M.plan(_sc(), ['P1', 'P2', 'P3'], programs={'P1': M.prog('choir')})
    assert {l['part']: l['program'] for l in pl['lanes']}['P1'] == 52
    assert M.default_program(dict(name='Alto', role='voice', midi_program=53)) == 53     # set_part
