"""The report names a place in the played music by its bar in the score, also after a repeat."""
import os
import sys
from fractions import Fraction as F

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'pipeline'))
import export  # noqa: E402
import playing_order  # noqa: E402

BARS = [dict(L=F(4), page=1), dict(L=F(4), page=1), dict(L=F(2), page=2), dict(L=F(4), page=2)]


def test_the_second_time_is_named_by_the_bar_of_the_score():
    # bars 1-3, then 1 and 2 again, then 4
    got = export.written_at([F(0), F(5), F(9), F(10), F(27, 2), F(14), F(18)], BARS, [0, 1, 2, 0, 1, 3])
    assert [(x['bar'], x['page'], x.get('time')) for x in got] == [
        (1, 1, 1), (2, 1, 1), (3, 2, None), (1, 1, 2), (1, 1, 2), (2, 1, 2), (4, 2, None)]


def test_a_bar_played_once_says_nothing_about_times():
    got = export.written_at([F(0), F(8)], BARS, [0, 1, 2, 3])
    assert got == [dict(bar=1, page=1), dict(bar=3, page=2)]
    assert playing_order.nth_time(got[0]) == '' and playing_order.nth_time(dict(time=2)) == ', time 2 it is played'
