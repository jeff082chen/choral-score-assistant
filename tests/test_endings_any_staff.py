"""A bracket of an ending holds for the whole system, over whichever staff Audiveris read it (rules: first-ending)"""
import os, sys, zipfile
import cv2, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import fuse, playing_order as P, readings  # noqa: E402
from test_movements import SP, staves  # noqa: E402

ONE, TWO = [[], ['1'], ['2'], []], [[]] * 4


def book(work, drum, voice=TWO, below=None, drum_bars=4):
    """one page: a system of a one-line staff and a staff of five lines, of four bars; under it, with below, another; drum, voice, below: the endings over each bar"""
    d = work / 'omr' / 'audiveris' / 'p-001'; d.mkdir(parents=True); out = []
    stacks = ''.join(f'<stack left="{100 + 200 * c}" right="{300 + 200 * c}"><slot x-offset="50" time-offset="0"/></stack>' for c in range(4))
    line = lambda y: f'<line><point x="100" y="{y}"/><point x="900" y="{y}"/></line>'
    for k in range(1 + (below is not None)):
        five = ''.join(line(200 + 200 * k + i * SP) for i in range(5))
        out.append(f'<system>{stacks}<part id="1"><one-line-staff id="{10 + k}" left="100" right="900"/></part><part id="2"><staff id="{k + 1}" left="100" right="900"><lines>{five}</lines></staff></part></system>')
    with zipfile.ZipFile(d / 'p-001.omr', 'w') as z:
        z.writestr('sheet#1/sheet#1.xml', f'<sheet><scale><interline main="{SP}"/></scale><page>{"".join(out)}</page></sheet>')

    def bars(rows):
        text = ''
        for i, over in enumerate(rows):
            for c, ends in enumerate(over):
                text += (f'<measure number="{4 * i + c + 1}">' + ('<print new-system="yes"/>' if i and not c else '') + '<attributes><divisions>1</divisions></attributes>'
                         + '<barline location="left">' * bool(ends) + ''.join(f'<ending number="{n}" type="start"/>' for n in ends) + '</barline>' * bool(ends)
                         + '<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><voice>1</voice><type>whole</type></note></measure>')
        return text
    parts = [[drum[:drum_bars]] + [below] * (below is not None), [voice] + [TWO] * (below is not None)]
    xml = ('<score-partwise><part-list><score-part id="P1"><part-name/></score-part><score-part id="P2"><part-name/></score-part></part-list>'
           + ''.join(f'<part id="P{n}">{bars(p)}</part>' for n, p in enumerate(parts, 1)) + '</score-partwise>')
    with zipfile.ZipFile(d / 'p-001.mxl', 'w') as z:
        z.writestr('META-INF/container.xml', '<container><rootfiles><rootfile full-path="s.xml"/></rootfiles></container>'); z.writestr('s.xml', xml)


def read(work, n=1):
    A = readings.read_audiveris(str(work), 1, staves(n))
    return [[sorted(x for x, t in c if t == 'start') for c in fuse.endings_over(A[j], A, range(n))] for j in sorted(A)]


def test_a_bracket_over_a_one_line_staff_is_the_systems(tmp_path):
    book(tmp_path, ONE); assert read(tmp_path) == [ONE]


def test_one_over_the_staff_itself_is_read_as_before_and_both_are_taken(tmp_path):
    book(tmp_path, TWO, ONE); assert read(tmp_path) == [ONE]
    book(tmp_path / 'b', [[], [], [], ['1']], ONE); assert read(tmp_path / 'b') == [[[], ['1'], ['2'], ['1']]]


def test_a_bracket_stays_with_its_own_system(tmp_path):
    book(tmp_path, TWO, below=ONE); assert read(tmp_path, 2) == [TWO, ONE]


def test_a_staff_read_with_another_number_of_bars_gives_none(tmp_path):
    book(tmp_path, ONE, drum_bars=3); assert read(tmp_path) == [TWO]


def test_where_the_staves_stand_in_two_systems_each_keeps_its_own():
    a = lambda own: dict(system=0, repeats=[(0, 0, own)], system_endings=[[('1', 'start')]]); A = {0: a([]), 1: a([('2', 'start')])}
    assert fuse.endings_over(A[1], A, [1]) == [[('2', 'start')]] and fuse.endings_over(A[0], A, [0, 1]) == [[('1', 'start')]]
    A[2] = dict(a([]), system=1); assert fuse.endings_over(A[0], A, [0, 1]) == [[('1', 'start')]]          # a staff of another system is no reason
    assert fuse.endings_over(dict(repeats=[(0, 1, [])]), {}, [0]) == [[]]


def test_from_the_page_to_the_order_of_the_bars(tmp_path, monkeypatch):
    book(tmp_path, ONE); (tmp_path / 'pages').mkdir(); img = np.full((400, 1000), 255, np.uint8); st, = staves(1); st.update(top=st['lines'][0], bottom=st['lines'][4])
    for y in st['lines']:
        cv2.line(img, (100, int(y)), (900, int(y)), 0, 2)
    cv2.imwrite(str(tmp_path / 'pages' / 'p-001.png'), img)
    ext = [(100 + 200 * c, 300 + 200 * c) for c in range(4)]
    monkeypatch.setattr(fuse, 'system_columns', lambda *a: (ext, False, None)); monkeypatch.setattr(fuse, 'group_systems', lambda i, s: ([[0]], i))
    s, = fuse.fuse_page(str(tmp_path), 1, [st], None, None); assert s['endings'] == ONE
    bars = [dict(repeat_start=False, repeat_end=c == 1, ending=None, ending_starts=s['endings'][c], L=4, metre=(4, 4), key=0, page=1, system=0) for c in range(4)]
    P.first_endings(bars); assert P.spans(P.bar_order(bars, None)) == '1-2, 1, 3-4'
