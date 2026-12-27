"""fuse.bar_lengths: each length rule where it acts and where it does not."""
import collections, os, sys
from fractions import Fraction as F
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import fuse  # noqa: E402

U = F(4)


def col(votes=None, homr=None, a=None, h=None, in_force=(U,), rests=None, printed=None):
    """a: {length: parts} as Audiveris shows it, h as homr does; votes from them unless given"""
    a, h = a or {}, h or {}
    sa, sh = collections.defaultdict(set, {k: set(v) for k, v in a.items()}), collections.defaultdict(set, {k: set(v) for k, v in h.items()})
    if votes is None:
        votes = collections.Counter({k: len(sa[k] | sh[k]) for k in set(a) | set(h)})
    if homr is None and h:
        homr = max(h, key=lambda k: len(h[k]))
    return dict(votes=collections.Counter(votes), homr=homr, a=sa, h=sh, in_force=set(in_force), printed=printed, rests=collections.Counter(rests or {}))


def one(c, usual=U, before=None, around=True):
    cols = [col(a={U: [0, 1]}, h={U: [0, 1]})] * around + [c] + [col(a={U: [0, 1]}, h={U: [0, 1]})] * around
    return fuse.bar_lengths(cols, usual, before)[1 if around else 0]


def test_the_usual_length_holds_where_two_staves_show_it():
    x = one(col(a={U: [0, 1], F(3): [2, 3, 4]}, h={U: [0, 1], F(3): [2, 3, 4]}))
    assert (x['length'], x['by'], x['counted']) == (U, None, F(3))


def test_the_count_decides_where_fewer_than_two_staves_show_the_usual_length():
    x = one(col(a={U: [0], F(3): [1, 2]}, h={F(3): [1, 2]}))
    assert (x['length'], x['by']) == (F(3), None)


def test_both_read_length_takes_the_length_two_parts_both_engines_read():
    x = one(col(votes={F(5): 3, F(3): 2}, a={F(5): [0, 1, 2], F(3): [3, 4]}, h={F(3): [3, 4]}, in_force=(F(3),)))
    assert (x['count'], x['length'], x['by']) == (F(5), F(3), 'both-read-length')


def test_both_read_length_does_not_act_where_a_part_both_read_has_the_usual_length():
    x = one(col(a={U: [0], F(3): [1, 2, 3]}, h={U: [0], F(3): [1, 2, 3]}))
    assert x['by'] is None


def test_cut_to_metre_takes_homr_length_where_audiveris_alone_shows_the_usual_one():
    x = one(col(a={U: [0, 1]}, h={F(6): [0, 1, 2]}))
    assert (x['count'], x['length'], x['by']) == (U, F(6), 'cut-to-metre')


def test_cut_to_metre_does_not_act_for_a_shorter_bar_or_with_two_homr_parts():
    assert one(col(a={U: [0, 1]}, h={F(3): [0, 1, 2]}))['by'] is None
    assert one(col(a={U: [0, 1]}, h={F(6): [0, 1]}))['by'] is None


def test_single_reading_length_drops_a_length_one_part_shows_between_usual_bars():
    # two staves of one keyboard part show 5: one part
    x = one(col(votes={F(5): 2, U: 1}, a={F(5): [0]}, h={U: [1]}, homr=F(5)))
    assert (x['count'], x['length'], x['by']) == (F(5), U, 'single-reading-length')


def test_single_reading_length_does_not_act_where_a_time_signature_gives_it():
    x = one(col(votes={F(5): 2, U: 1}, a={F(5): [0]}, h={U: [1]}, homr=F(5), in_force=(F(5),)))
    assert x['by'] is None


def test_rest_length_gives_a_silent_bar_the_length_before_or_the_metre_or_the_rests():
    assert one(col(votes={}), usual=F(0), before=F(3), around=False)['length'] == F(3)
    assert one(col(votes={}, in_force=(F(3),)), usual=F(0), around=False) == dict(length=F(3), by='rest-length', count=F(0), counted=F(0))
    assert one(col(votes={}, in_force=(), rests={F(2): 3}), usual=F(0), around=False)['length'] == F(2)


def test_rest_length_takes_the_signature_audiveris_read_before_the_one_homr_works_out():
    both = dict(votes={}, in_force=(F(3), U), rests={F(2): 3})
    assert one(col(printed=U, **both), usual=F(0), around=False)['length'] == U                  # the longer one, read
    assert one(col(printed=F(3), **both), usual=F(0), around=False)['length'] == F(3)
    assert one(col(**both), usual=F(0), around=False)['length'] == F(3)                          # none read: as before
    assert one(col(printed=U, **both), usual=F(0), before=F(6), around=False)['length'] == F(6)  # the bars before come first


def test_a_bar_with_a_length_is_not_touched_by_rest_length():
    assert one(col(votes={}), usual=U, around=False) == dict(length=U, by=None, count=U, counted=U)


def test_single_reading_length_does_not_act_next_to_a_bar_of_another_length():
    other = col(a={F(3): [0, 1]}, h={F(3): [0, 1]})
    cols = [other, col(votes={F(5): 2, U: 1}, a={F(5): [0]}, h={U: [1]}, homr=F(5)), col(a={U: [0, 1]}, h={U: [0, 1]})]
    assert fuse.bar_lengths(cols, U)[1]['by'] is None
