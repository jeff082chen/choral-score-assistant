"""dev/ablate_decisions.py: a rule switched off must take its own decisions with it, and every bar that changes must
be explained by a decision that went or came"""
import json, os, subprocess, sys
TOOL = os.path.join(os.path.dirname(__file__), '..', 'dev', 'ablate_decisions.py')


def fusion(d, name, events, records, clef='G2'):
    bars = [dict(events=e, L='4') for e in events]
    f = dict(systems=[dict(page=1, system=0, ncol=len(bars), repeats=[None] * len(bars), endings=[None] * len(bars),
                           staves=[dict(clef=clef, bars=bars)])])
    json.dump(f, open(os.path.join(d, name + '.json'), 'w'))
    json.dump(dict(decisions=records), open(os.path.join(d, name + '.decisions.json'), 'w'))


def rec(rule, col, after, field='ties'):
    return dict(rule=rule, step='fuse', at=dict(page=1, system=0, staff=0, col=col), field=field, before=None, after=after,
                **{'from': []})


def run(tmp_path, off, records, name='tie-union', clef='G2'):
    d = tmp_path / 'out' / 'job'; os.makedirs(d, exist_ok=True)
    fusion(d, '_all', [['x'], ['y']], [rec('tie-union', 0, 1), rec('chord-tie', 1, 1)])
    fusion(d, name, off, records, clef)
    r = subprocess.run([sys.executable, TOOL, str(tmp_path / 'out')], capture_output=True, text=True)
    row = [l for l in r.stdout.splitlines() if l.startswith(name)][0].split()
    return r.returncode, dict(zip(('own', 'left', 'handed', 'downstr', 'undecl', 'bars', 'unowned', 'layout'), map(int, row[1:9]))), r.stdout


def test_a_rule_that_takes_only_its_own_decision_with_it_passes(tmp_path):
    code, n, _ = run(tmp_path, [['x0'], ['y']], [rec('chord-tie', 1, 1)])
    assert code == 0 and n == dict(own=1, left=0, handed=0, downstr=0, undecl=0, bars=1, unowned=0, layout=0)


def test_a_decision_still_made_with_the_rule_off_fails(tmp_path):
    code, n, _ = run(tmp_path, [['x'], ['y']], [rec('tie-union', 0, 1), rec('chord-tie', 1, 1)])
    assert code == 1 and n['left'] == 1


def test_a_bar_that_changes_where_no_decision_went_or_came_fails(tmp_path):
    code, n, out = run(tmp_path, [['x0'], ['y0']], [rec('chord-tie', 1, 1)])
    assert code == 1 and n['bars'] == 2 and n['unowned'] == 1 and 'bar 1' in out


def test_another_rule_whose_decision_changes_without_being_declared_to_follow_fails(tmp_path):
    code, n, out = run(tmp_path, [['x0'], ['y0']], [rec('chord-tie', 1, 2)])
    assert code == 1 and n['undecl'] == 2 and n['handed'] == 0 and 'chord-tie (undeclared) 2' in out


def test_no_rule_taking_over_is_a_declared_handing_on(tmp_path):
    code, n, out = run(tmp_path, [['x0'], ['y']], [rec('chord-tie', 1, 1), rec('no-rule', 0, 1, 'source')])
    assert code == 0 and n['handed'] == 1 and n['undecl'] == 0


def test_a_clef_that_changes_without_a_decision_fails(tmp_path):
    code, n, out = run(tmp_path, [['x0'], ['y']], [rec('chord-tie', 1, 1)], clef='F4')
    assert code == 1 and n['unowned'] == 1 and '(clef)' in out


def test_a_rule_that_reads_the_adopted_version_may_change_at_a_bar_the_rule_decided_and_nowhere_else(tmp_path):
    d = tmp_path / 'out' / 'job'; os.makedirs(d)
    fusion(d, '_all', [['x'], ['y']], [rec('length', 0, 'homr', 'source'), rec('chord-tie', 0, 1), rec('chord-tie', 1, 1)])
    fusion(d, 'length', [['x0'], ['y0']], [])
    r = subprocess.run([sys.executable, TOOL, str(tmp_path / 'out')], capture_output=True, text=True)
    row = [l for l in r.stdout.splitlines() if l.startswith('length')][0].split()
    assert r.returncode == 1 and row[1:6] == ['1', '0', '0', '1', '1']       # bar 0: downstream; bar 1: not explained
