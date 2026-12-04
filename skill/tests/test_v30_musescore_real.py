"""Real-MuseScore confirmation of the rules (tests/musescore_check.py). Skipped unless MSCORE names a MuseScore
Studio 4 binary (and, on headless Linux, the run happens under xvfb-run). The negative control makes sure the
geometric checks can fail: a grace F natural leaves the main F#4 needing its own sign, so ACC-2's check must fail."""
import os, re, sys, tempfile
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import musescore_check as M   # noqa: E402

MS = os.environ.get('MSCORE')
pytestmark = pytest.mark.skipif(not MS, reason='set MSCORE to a MuseScore Studio 4 binary')


def test_musescore_confirms_every_rule():
    ok, lines = M.run(MS)
    assert ok, '\n'.join(lines)


def test_negative_control_acc2_check_can_fail():
    src = open(os.path.join(M.FIX, 'acc2_grace.musicxml'), encoding='utf-8').read()
    first = re.search(r'<note>.*?</note>', src, re.S)          # the grace note comes first in the fixture
    assert '<grace' in first.group(0)
    note = re.sub(r'<alter>1</alter>', '', first.group(0))
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'acc2_grace.musicxml')
        open(p, 'w', encoding='utf-8').write(src[:first.start()] + note + src[first.end():])
        ok, why = M.check_acc2(M.engrave(MS, p, d))
    assert not ok, why
