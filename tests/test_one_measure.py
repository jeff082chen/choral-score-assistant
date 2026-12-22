"""dev/one_measure.py: whether the longer reading of a bar listed as cut-short has all its notes in one measure of its own"""
import json, os, subprocess, sys
import pytest
from test_cut_short import HALVES, MORE, bar, rest
TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dev', 'one_measure.py')
sys.path.insert(0, os.path.dirname(TOOL))
import one_measure  # noqa: E402


def of(events, *measures):
    return [dict(e, bar=[0, m]) if m is not None else dict(e) for e, m in zip(events, measures)]


@pytest.mark.parametrize('long, kept, found, value', [
    (of(MORE, 3, 3, 3, 3), 'audiveris', [(0, 3)], 'holds'),
    (of(MORE, 3, 3, 3, 3), 'homr', [(0, 3)], 'holds'),                       # whichever engine it is
    (of(MORE, 3, 3, 4, 4), 'audiveris', [(0, 3), (0, 4)], 'does not hold'),
    (of(MORE, 3, 4, 4, 4), 'audiveris', [(0, 3), (0, 4)], 'does not hold'),
    (of(MORE + [rest(8, 1)], 3, 3, 3, 3, 4), 'audiveris', [(0, 3)], 'holds'),  # rests are not asked
    (of(MORE, 3, 3, 3, None), 'audiveris', None, 'no measures'),
    (MORE, 'homr', None, 'no measures')])
def test_the_value_of_a_bar(long, kept, found, value):
    b = bar(HALVES, long, kept=kept)
    assert one_measure.measures(b) == found and one_measure.value(found) == value


def test_the_bars_are_those_listed_as_cut_short_and_copies_are_told_apart(tmp_path):
    sign = dict(bar(HALVES, []), status='repeat-sign', again=True, sign=True)
    two, one = bar(HALVES, of(MORE, 3, 3, 4, 4)), bar(HALVES, of(MORE, 3, 3, 3, 3))
    fine = bar(HALVES, HALVES, status='agree')
    system = lambda p, s, *staves: dict(page=p, system=s, staves=[dict(bars=b) for b in staves])
    f = tmp_path / 'fused.json'
    f.write_text(json.dumps(dict(systems=[system(1, 0, [fine, two], [fine, fine]), system(2, 0, [sign, fine], [fine, one])])))
    out = tmp_path / 'out.json'
    said = subprocess.run([sys.executable, TOOL, str(f), '-o', str(out)], check=True, capture_output=True, text=True).stdout
    got = json.load(open(out))
    assert got['counts'] == {'does not hold': 1, 'holds': 1} and 'copies 1' in said
    assert [(r['id'], r['bar'], r['staff'], r['value'], r['plays']) for r in got['bars']] == [
        ('p1.s0.st0.b1', 2, 1, 'does not hold', None), ('p2.s0.st0.b0', 3, 1, 'does not hold', 'p1.s0.st0.b1'),
        ('p2.s0.st1.b1', 4, 2, 'holds', None)]
