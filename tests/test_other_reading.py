"""other-reading: a bar one fusion of the page could not settle, and the one taken settled with other notes, is listed; the notes
stay as they are (fuse.merge, corrections.other_reading)."""
import json, os, subprocess, sys
from fractions import Fraction as F
import pytest
from test_cut_short import HALVES, MORE, bar, n, rest
from test_review_copied import HERE, job
sys.path.insert(0, HERE)
import corrections, fuse, rules

OTHER = [n(0, 4, 'E')]


def fusion(b):
    st = dict(top=0, bottom=40, spacing=10, clef=['G', 2, 0], bars=[dict(b)])
    return dict(systems=[dict(page=1, system=0, ncol=1, lengths=[F(4)], staves=[st], decisions=[])])


def merged(first, second, heads=False):
    return fuse.merge(first, second, heads)


def only(f):
    return f['systems'][0]['staves'][0]['bars'][0]


AGREE, PRIOR = bar(HALVES, HALVES, 'agree'), bar(OTHER, HALVES, 'prior')


@pytest.mark.parametrize('first, second', [(AGREE, PRIOR), (PRIOR, AGREE)])
def test_whichever_fusion_was_in_doubt_the_bar_is_named_and_its_notes_stay(first, second):
    b = only(merged(fusion(first), fusion(second)))
    x = corrections.other_reading(b)
    assert b['status'] == 'agree' and x['reason'] == 'prior'
    assert corrections.notes_of(x['taken']) == corrections.notes_of(PRIOR['events']) != corrections.notes_of(b['events'])


def test_the_same_notes_or_a_settled_other_reading_or_only_other_rests_are_nothing_to_say():
    same = bar(HALVES, HALVES, 'prior')
    settled = bar(OTHER, OTHER, 'agree')
    rests = bar(HALVES + [rest(4, 1)], HALVES, 'prior')
    assert [corrections.other_reading(only(merged(fusion(AGREE), fusion(x)))) for x in (same, settled, rests)] == [None] * 3


def test_a_bar_still_in_doubt_and_one_a_sign_repeats_are_not_named():
    assert corrections.other_reading(only(merged(fusion(PRIOR), fusion(bar([n(0, 3)], [], 'single-invalid'))))) is None
    b = only(merged(fusion(AGREE), fusion(PRIOR)))
    assert corrections.other_reading(dict(b, again=True)) is None


def test_a_later_merge_that_replaces_the_bar_does_not_lose_it():
    ruled = bar(HALVES, OTHER, 'rule-length')
    once = merged(fusion(PRIOR), fusion(ruled))
    assert only(once)['status'] == 'rule-length'
    b = only(merged(once, fusion(AGREE)))
    assert b['status'] == 'agree' and corrections.other_reading(b)['reason'] == 'prior'


def test_a_bar_listed_as_cut_short_in_the_other_fusion_is_a_doubt_too():
    b = only(merged(fusion(bar(HALVES, MORE)), fusion(bar(OTHER, OTHER, 'agree'))))
    assert b['status'] == 'agree' and corrections.other_reading(b)['reason'] == 'cut-short'


def listed(tmp, whole=None, **env):
    b = json.loads(json.dumps(only(merged(fusion(AGREE), fusion(PRIOR))), default=str))
    job(tmp, 'agree', more=[[b], [AGREE]])
    p = tmp / 'work' / 'fused.json'; f = json.load(open(p)); f['systems'][1]['length_other'] = [whole]; json.dump(f, open(p, 'w'))
    subprocess.run([sys.executable, os.path.join(HERE, 'review.py'), str(tmp)], check=True, capture_output=True, env=dict(os.environ, **env))
    return json.load(open(tmp / 'out' / 'review' / 'review.json'))['items']


def test_it_is_listed_with_the_notes_not_kept(tmp_path):
    it, = listed(tmp_path)
    assert (it['bar'], it['reason'], it['other_reading']['reason']) == (4, 'other-reading', 'prior')
    assert it['why'].endswith('(prior there): ' + it['other_reading']['notes']) and it['other_reading']['notes'] != it['kept']


def test_where_the_whole_bar_is_listed_for_its_length_it_is_not_listed_again(tmp_path):
    assert [i['reason'] for i in listed(tmp_path, whole='3')] == ['length-other']


def test_without_the_rule_it_is_not_listed(tmp_path):
    assert listed(tmp_path, CSA_SKIP_RULES='other-reading') == []
