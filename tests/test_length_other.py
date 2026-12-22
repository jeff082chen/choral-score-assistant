"""length-other: where the two fusions of a page take a bar to be of different lengths, the bar is listed once for all its
staves; the length and the notes stay as they are (fuse.merge, review.length_items)."""
import json, os, subprocess, sys
from fractions import Fraction as F
import pytest
from test_review_copied import HERE, job
sys.path.insert(0, HERE)
import fuse, review, rules


def fusion(lengths, page=1):
    return dict(systems=[dict(page=page, system=0, ncol=len(lengths), lengths=[F(x) for x in lengths], staves=[], decisions=[])])


def test_the_length_not_taken_is_kept_beside_the_one_taken():
    s, = fuse.merge(fusion([4, 4, 3]), fusion([4, 8, 3]), twice={1})['systems']
    assert s['lengths'] == [4, 4, 3] and s['length_other'] == [None, 8, None]


@pytest.mark.parametrize('other, twice', [([4, 4, 3], {1}), ([4, 8, 3], {2}), ([4, 8, 3], ())])       # alike; the page was read once
def test_otherwise_nothing_is_kept(other, twice):
    assert 'length_other' not in fuse.merge(fusion([4, 4, 3]), fusion(other), twice=twice)['systems'][0]


def listed(tmp, *args, **env):
    job(tmp, 'single-invalid')
    f = json.load(open(tmp / 'work' / 'fused.json')); s = f['systems'][0]
    s['staves'].append(json.loads(json.dumps(s['staves'][0])))
    for b in s['staves'][1]['bars']:
        b['status'] = 'agree'
    s['length_other'] = [None, '2', None]
    v = json.load(open(tmp / 'work' / 'voices.json')); v['systems'][0]['staves'] *= 2
    json.dump(f, open(tmp / 'work' / 'fused.json', 'w')); json.dump(v, open(tmp / 'work' / 'voices.json', 'w'))
    subprocess.run([sys.executable, os.path.join(HERE, 'review.py'), str(tmp)], check=True, capture_output=True, env=dict(os.environ, **env))
    return json.load(open(tmp / 'out' / 'review' / 'review.json')), (tmp / 'out' / 'review' / 'review.html').read_text()


def test_the_bar_is_one_item_and_is_counted_apart_from_the_bars_of_staves(tmp_path):
    r, page = listed(tmp_path)
    it, = [i for i in r['items'] if i['reason'] == 'length-other']
    assert (it['bar'], it['staff'], it['unit'], it['length'], it['length_other']) == (2, None, 'bar', '1', '2')
    assert '1 quarter notes was taken, the other reading gives 2' in it['why']
    assert (tmp_path / 'out' / 'review' / it['image']).exists()
    assert r['whole_bars_listed'] == 1 and r['listed'] == len(r['items']) - 1
    assert 'bar 2 (all staves)' in page and 'and 1 whole bar.' in page


def test_without_the_rule_it_is_not_listed(tmp_path):
    r, _ = listed(tmp_path, CSA_SKIP_RULES='length-other')
    assert r['whole_bars_listed'] == 0 and not [i for i in r['items'] if i['reason'] == 'length-other']


def test_the_bar_number_counts_the_systems_before():
    s = lambda other: dict(page=1, system=0, ncol=2, lengths=['4', '4'], length_other=other)
    assert [i['bar'] for i, _, _ in review.length_items(dict(systems=[s([None, None]), s([None, '3'])]))] == [4]


def test_a_page_counts_as_read_twice_only_where_the_second_reading_is_another():
    first, second = {1: 'rect/1', 2: 'plain/2'}, {1: 'plain/1', 2: 'plain/2'}
    assert fuse.read_twice(first, second, '') == {1} and fuse.read_twice(first, second, '-heads') == set()
