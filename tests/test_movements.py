"""A page Audiveris cuts into movements has a MusicXML file for each: all are read, each system from its own."""
import os, sys, zipfile
from fractions import Fraction as F
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import readings  # noqa: E402

SP = 20
STEPS = 'CDEFGAB'


def book(work, movements, name='p-001', variant='', tops=None, files=None):
    """movements: [[step of the one whole note of each system]]; every system one staff, 200 apart (or at tops)"""
    d = work / 'omr' / f'audiveris{variant}' / 'p-001'; d.mkdir(parents=True)
    k, pages = 0, []
    for mv in movements:
        out = []
        for _ in mv:
            y = tops[k] if tops else 200 + 200 * k; k += 1
            lines = ''.join(f'<line><point x="100" y="{y + i * SP}"/><point x="900" y="{y + i * SP}"/></line>' for i in range(5))
            out.append(f'<system><stack left="100" right="900"><slot x-offset="50" time-offset="0"/></stack><part id="1">'
                       f'<staff id="{k}" left="100" right="900"><lines>{lines}</lines></staff></part></system>')
        pages.append(f'<page>{"".join(out)}</page>')
    with zipfile.ZipFile(d / f'{name}.omr', 'w') as z:
        z.writestr('sheet#1/sheet#1.xml', f'<sheet><scale><interline main="{SP}"/></scale>{"".join(pages)}</sheet>')
    for n, mv in enumerate(movements, 1):
        if files is not None and n not in files:
            continue
        bars = ''.join(f'<measure number="{i + 1}">{"<print new-system=%syes%s/>" % (chr(34), chr(34)) if i else ""}<attributes><divisions>1</divisions></attributes>'
                       f'<note><pitch><step>{s}</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice><type>whole</type></note></measure>'
                       for i, s in enumerate(mv))
        xml = f'<score-partwise><part-list><score-part id="P1"><part-name/></score-part></part-list><part id="P1">{bars}</part></score-partwise>'
        with zipfile.ZipFile(d / (f'{name}.mvt{n}.mxl' if len(movements) > 1 else f'{name}.mxl'), 'w') as z:
            z.writestr('META-INF/container.xml', '<container><rootfiles><rootfile full-path="s.xml"/></rootfiles></container>')
            z.writestr('s.xml', xml)


def staves(n, tops=None):
    return [dict(lines=[(tops[k] if tops else 200 + 200 * k) + i * SP for i in range(5)], x0=100, x1=900, spacing=SP) for k in range(n)]


def steps(got):
    return {j: ''.join(p[0] for b in s['bars'] for e in b for p in e['pitches']) for j, s in sorted(got.items())}


def test_every_movement_is_read_and_each_system_from_its_own(tmp_path):
    book(tmp_path, [['C', 'D'], ['E'], ['F', 'G']])
    assert steps(readings.read_audiveris(str(tmp_path), 1, staves(5))) == {0: 'C', 1: 'D', 2: 'E', 3: 'F', 4: 'G'}
    assert readings.movement_trouble(str(tmp_path), 1) == []


def test_movement_ten_comes_after_movement_two(tmp_path):
    mv = [[STEPS[k % 7]] for k in range(11)]
    book(tmp_path, mv)
    assert list(readings.movement_files(str(tmp_path / 'omr' / 'audiveris' / 'p-001'))) == list(range(1, 12))
    assert steps(readings.read_audiveris(str(tmp_path), 1, staves(11))) == {k: STEPS[k % 7] for k in range(11)}


def test_a_page_of_one_movement_is_read_as_before_and_nothing_is_said_of_it(tmp_path):
    tops = [600, 200]                                   # even where its systems do not come one under the other
    book(tmp_path, [['C', 'D']], tops=tops)
    assert steps(readings.read_audiveris(str(tmp_path), 1, staves(2, tops))) == {0: 'C', 1: 'D'}
    assert readings.movement_trouble(str(tmp_path), 1) == []


def test_a_movement_without_a_file_takes_no_other_ones_notes_and_is_said(tmp_path):
    book(tmp_path, [['C'], ['D'], ['E']], files=[1, 3])
    assert steps(readings.read_audiveris(str(tmp_path), 1, staves(3))) == {0: 'C', 2: 'E'}
    assert readings.movement_trouble(str(tmp_path), 1) == ['Audiveris read the page as it is as 3 movements: movement 2 has no file: its systems are not read']


@pytest.mark.parametrize('variant', ['', '-rect', '-heads'])
def test_systems_out_of_order_are_said_for_every_way_the_page_was_read(tmp_path, variant):
    book(tmp_path, [['C'], ['D']], variant=variant, tops=[400, 390])
    said = [f'Audiveris read {readings.READINGS[variant]} as 2 movements: its systems do not come one under the other']
    assert readings.movement_trouble(str(tmp_path), 1) == ([] if variant == '-rect' else said)       # no straightened page any more
    (tmp_path / 'rect').mkdir(); (tmp_path / 'rect' / 'p-001.png').write_text('')
    assert readings.movement_trouble(str(tmp_path), 1) == said


def test_another_number_of_systems_in_the_file_than_on_the_sheet_is_said(tmp_path):
    book(tmp_path, [['C', 'D'], ['E']])
    d = tmp_path / 'omr' / 'audiveris' / 'p-001'
    (d / 'p-001.mvt1.mxl').write_bytes((d / 'p-001.mvt2.mxl').read_bytes())
    assert readings.movement_trouble(str(tmp_path), 1) == ['Audiveris read the page as it is as 2 movements: movement 1 has 1 systems in its file and 2 on the sheet']
    assert steps(readings.read_audiveris(str(tmp_path), 1, staves(3))) == {0: 'E', 2: 'E'}
