"""The playing order is worked out in a bounded number of steps (playing_order.most_steps): a fault that sends it round in
a circle ends with a message, not with a program that stands still.
One fault these tests do not name: with the count of the steps itself taken out there is no bound, and they do not fail
but run for ever; only a time limit on the run shows that."""
import os, random, sys, types
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import playing_order as P  # noqa: E402
from test_playing_order import bars  # noqa: E402


def broken(gone='jumps.remove(jump); '):
    """playing_order with a fault that made it run for ever: a jump that was taken is not crossed off"""
    text = open(P.__file__).read()
    assert text.count(gone) == 1
    m = types.ModuleType('broken_order'); m.__file__ = P.__file__
    exec(compile(text.replace(gone, ''), 'broken_order', 'exec'), m.__dict__)
    return m


def test_an_order_that_goes_round_in_a_circle_is_stopped_and_says_where():
    said = dict(times=[], jumps=[dict(after=5, to=2, repeats=False)])
    cut = []
    order = broken().bar_order(bars(8), said, cut)
    assert len(order) == P.most_steps(bars(8), said) == 8 * 3
    assert order[:10] == [0, 1, 2, 3, 4, 5, 2, 3, 4, 5]
    assert cut == [4]          # the bar whose turn it was: 24 steps are 0-5 and then 2-5 four and a half times
    cut = []
    assert P.bar_order(bars(8), said, cut) == [0, 1, 2, 3, 4, 5, 2, 3, 4, 5, 6, 7] and cut == []
    assert broken().bar_order(bars(8), said)        # without a list to write to it still ends


def test_the_bound_is_worked_out_from_bars_repeats_and_jumps():
    assert P.most_steps(bars(8)) == 8
    assert P.most_steps(bars(8, [2], [4])) == 8 * 2
    b = bars(8, [2], [4]); P.repeats_set(b, dict(times=[(1, 3, 5)]))
    assert P.most_steps(b) == 8 * 5
    b = bars(8, [2], [4]); P.repeats_set(b, dict(times=[(1, 3, 1)]))        # taken once: no way back
    assert P.most_steps(b) == 8
    assert P.most_steps(bars(8, [2], [4]), dict(jumps=[dict(after=7, to=0)])) == 8 * (2 * 1 + 2 + 1)


def test_repeats_that_all_go_back_to_the_beginning_are_played_to_the_end():
    """three signs and no start read: the first bars are played more often than any one repeat says"""
    cut = []; b = bars(9, [], [3, 6, 9])
    order = P.bar_order(b, None, cut)
    assert P.spans(order) == '1-3, 1-6, 1-9, 1-9' and not cut
    assert len(order) > len(b) * 2


def test_no_piece_and_no_answer_comes_to_the_bound():
    r = random.Random(1); n_jumps = 0
    for _ in range(20000):
        n = r.randint(1, 9); pick = lambda k: r.sample(range(1, n + 1), r.randint(0, min(k, n)))
        b = bars(n, pick(3), pick(4), pick(5)); said = dict(times=[], jumps=[])
        for _ in range(r.randint(0, 2)):
            x, y = sorted((r.randrange(n), r.randrange(n))); said['times'].append((x, y, r.randint(1, 4)))
        for after in r.sample(range(n), r.randint(0, min(3, n))):
            j = dict(after=after, to=r.randrange(n), repeats=r.random() < 0.5); how = r.random()
            if how < 0.3:
                j['stop'] = r.randrange(n)
            elif how < 0.7:
                j.update(coda_from=r.randrange(n), coda_to=r.randrange(n))
            said['jumps'].append(j); n_jumps += 1
        P.repeats_set(b, said); cut = []
        P.bar_order(b, said, cut)
        assert not cut, (b, said)
    assert n_jumps > 10000


@pytest.mark.parametrize('fault', [False, True])
def test_the_report_and_its_questions_say_where_the_order_was_stopped(tmp_path, monkeypatch, fault):
    from test_rest_signs import run_all
    if fault:
        monkeypatch.setattr(P, 'bar_order', broken().bar_order)
    order = {'order': {'times': [], 'jumps': [{'after': 'p1.s0.b1', 'to': 'p1.s0.b0', 'repeats': False}]}, 'confirmed': True}
    _, exp, md = run_all(tmp_path, monkeypatch, answers=order)
    assert ('stopped_at' in exp['playing_order']) == fault
    said = 'was stopped at bar 2 (page 1)'
    playing, asked = md.split('## Playing order')[1].split('## ')[0], md.split('## Questions')[1].split('\n## ')[0]
    assert (said in playing, said in asked) == (fault, fault)
    if fault:
        assert exp['playing_order']['stopped_at'] == dict(bar=2, page=1)
        assert '- NOT FINISHED: ' in playing and '- page 1: the playing order was not worked out to its end' in asked


def test_an_order_stopped_without_any_answer_is_said_too(tmp_path, monkeypatch):
    """the repeats taken are not counted: a circle in a piece nobody said anything about"""
    from test_rest_signs import run_all
    monkeypatch.setattr(P, 'bar_order', broken('played[i] += 1; ').bar_order)
    _, exp, md = run_all(tmp_path, monkeypatch, answers={'confirmed': True})
    assert exp['playing_order']['stopped_at']['page'] == 1 and '- NOT FINISHED: ' in md
