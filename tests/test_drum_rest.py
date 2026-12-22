"""drum-rest: on a staff with a percussion clef, a bar one engine alone read as silent is listed for review."""
import json, os, subprocess, sys
import pytest
from test_cut_short import HALVES, bar, rest
from test_review_copied import HERE, job

DRUM = ['percussion', 2, 0]


def items(tmp, b, clef=DRUM, **env):
    job(tmp, 'agree', more=[[b]])
    p = tmp / 'work' / 'fused.json'; f = json.load(open(p)); f['systems'][1]['staves'][0]['clef'] = clef; json.dump(f, open(p, 'w'))
    subprocess.run([sys.executable, os.path.join(HERE, 'review.py'), str(tmp)], check=True, capture_output=True, env=dict(os.environ, **env))
    return [(i['bar'], i['reason']) for i in json.load(open(tmp / 'out' / 'review' / 'review.json'))['items']]


SILENT = [rest(0, 4)]


def test_a_silent_bar_of_one_engine_on_a_percussion_staff_is_listed(tmp_path):
    assert items(tmp_path, bar(SILENT, [], 'single')) == [(4, 'drum-rest')]


@pytest.mark.parametrize('b, clef', [(bar(SILENT, [], 'single'), ['G', 2, 0]),            # another staff
                                     (bar(SILENT, SILENT, 'agree'), DRUM),                # both engines
                                     (bar(HALVES, [], 'single'), DRUM)])                  # notes were read
def test_nothing_else_is(tmp_path, b, clef):
    assert items(tmp_path, b, clef) == []


def test_a_bar_of_the_repeat_sign_is_not(tmp_path):
    assert items(tmp_path, dict(bar(SILENT, [], 'single'), again=True)) == []


def test_without_the_rule_it_is_not_listed(tmp_path):
    assert items(tmp_path, bar(SILENT, [], 'single'), CSA_SKIP_RULES='drum-rest') == []
