"""Stage 2A: a bar's readings and adopted events are read through pipeline/bars.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import bars  # noqa: E402


def test_reading_and_adopted_give_what_the_bar_holds():
    ev = [dict(onset='0', dur='1', rest=False, pitches=[['C', 0, 4]])]
    b = dict(a=ev, h=None, events=ev)
    assert bars.reading(b, 'audiveris') is ev and bars.reading(b, 'homr') is None and bars.adopted(b) is ev
    assert bars.adopted({}) is None and bars.reading({}, 'homr') is None


def test_an_unknown_engine_is_an_error():
    import pytest
    with pytest.raises(KeyError):
        bars.reading({}, 'other')
