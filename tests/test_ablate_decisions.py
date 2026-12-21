"""dev/ablate_decisions.py: a rule switched off must take its own decisions with it, and every bar that changes must
be explained by a decision that went or came"""
import json, os, subprocess, sys
TOOL = os.path.join(os.path.dirname(__file__), '..', 'dev', 'ablate_decisions.py')


N = lambda tie: dict(onset='0', pitches=['C'], ties=[tie])       # a note; the tests change its tie


def PARTS(main, second=None, merge=(), after=()):
    """decisions.json: what the main fusion decided; with a second fusion what that one and the merge did"""
    return dict(fusions=[dict(reading='audiveris-rect', decisions=list(main))] + ([dict(reading='audiveris', decisions=list(second))] if second is not None else []),
                merges=[dict(reading='audiveris', decisions=list(merge))] if second is not None else [], decisions=list(after))


def cut(row):
    """a row of the table without the columns of the decisions apart and the idle ones"""
    return row[:2] + row[4:]


def fusion(d, name, events, records, clef='G2'):
    bars = [dict(events=[N(x) for x in e], L='4') for e in events]
    f = dict(systems=[dict(page=1, system=0, ncol=len(bars), repeats=[None] * len(bars), endings=[None] * len(bars),
                           staves=[dict(clef=clef, bars=bars)])])
    json.dump(f, open(os.path.join(d, name + '.json'), 'w'))
    json.dump(PARTS(records), open(os.path.join(d, name + '.decisions.json'), 'w'))


def rec(rule, col, after, field='ties'):
    return dict(rule=rule, step='fuse', at=dict(page=1, system=0, staff=0, col=col, **({'onset': '0'} if field == 'ties' else {})), field=field, before=None, after=after,
                **{'from': []})


def run(tmp_path, off, records, name='tie-union', clef='G2'):
    d = tmp_path / 'out' / 'job'; os.makedirs(d, exist_ok=True)
    fusion(d, '_all', [['x'], ['y']], [rec('tie-union', 0, 1), rec('fermata-vote', 1, 1)])
    fusion(d, name, off, records, clef)
    r = subprocess.run([sys.executable, TOOL, str(tmp_path / 'out')], capture_output=True, text=True)
    row = cut([l for l in r.stdout.splitlines() if l.startswith(name)][0].split())
    return r.returncode, dict(zip(('own', 'left', 'handed', 'downstr', 'undecl', 'bars', 'unowned', 'layout'), map(int, row[1:9]))), r.stdout


def test_a_rule_that_takes_only_its_own_decision_with_it_passes(tmp_path):
    code, n, _ = run(tmp_path, [['x0'], ['y']], [rec('fermata-vote', 1, 1)])
    assert code == 0 and n == dict(own=1, left=0, handed=0, downstr=0, undecl=0, bars=1, unowned=0, layout=0)


def test_a_decision_still_made_with_the_rule_off_fails(tmp_path):
    code, n, _ = run(tmp_path, [['x'], ['y']], [rec('tie-union', 0, 1), rec('fermata-vote', 1, 1)])
    assert code == 1 and n['left'] == 1


def test_a_bar_that_changes_where_no_decision_went_or_came_fails(tmp_path):
    code, n, out = run(tmp_path, [['x0'], ['y0']], [rec('fermata-vote', 1, 1)])
    assert code == 1 and n['bars'] == 2 and n['unowned'] == 1 and 'bar 1' in out


def test_another_rule_whose_decision_changes_without_being_declared_to_follow_fails(tmp_path):
    code, n, out = run(tmp_path, [['x0'], ['y0']], [rec('fermata-vote', 1, 2)])
    assert code == 1 and n['undecl'] == 2 and n['handed'] == 0 and 'fermata-vote (undeclared) 2' in out


def test_no_rule_taking_over_is_a_declared_handing_on(tmp_path):
    code, n, out = run(tmp_path, [['x0'], ['y']], [rec('fermata-vote', 1, 1), rec('no-rule', 0, 1, 'source')])
    assert code == 0 and n['handed'] == 1 and n['undecl'] == 0


def test_a_clef_that_changes_without_a_decision_fails(tmp_path):
    code, n, out = run(tmp_path, [['x0'], ['y']], [rec('fermata-vote', 1, 1)], clef='F4')
    assert code == 1 and n['unowned'] == 1 and '(clef)' in out


def test_a_rule_that_reads_the_adopted_version_may_change_at_a_bar_the_rule_decided_and_nowhere_else(tmp_path):
    d = tmp_path / 'out' / 'job'; os.makedirs(d)
    fusion(d, '_all', [['x'], ['y']], [rec('length', 0, 'homr', 'source'), rec('fermata-vote', 0, 1), rec('fermata-vote', 1, 1)])
    fusion(d, 'length', [['x0'], ['y0']], [])
    r = subprocess.run([sys.executable, TOOL, str(tmp_path / 'out')], capture_output=True, text=True)
    row = cut([l for l in r.stdout.splitlines() if l.startswith('length')][0].split())
    assert r.returncode == 1 and row[1:6] == ['1', '0', '0', '1', '1']       # bar 0: downstream; bar 1: not explained


def table(tmp_path, off_rule, base, off, staves=1):
    """base, off: the decisions with every rule on and with off_rule off; the bars differ everywhere -> the row"""
    d = tmp_path / 'out' / 'job'; os.makedirs(d)
    for name, recs, ev in (('_all', base, 'x'), (off_rule, off, 'y')):
        f = dict(systems=[dict(page=1, system=0, ncol=2, repeats=[None] * 2, endings=[None] * 2,
                               staves=[dict(clef='G2', bars=[dict(events=[N(ev)], L='4'), dict(events=[N(ev)], L='4')])] * staves)])
        json.dump(f, open(os.path.join(d, name + '.json'), 'w'))
        json.dump(PARTS(recs), open(os.path.join(d, name + '.decisions.json'), 'w'))
    r = subprocess.run([sys.executable, TOOL, str(tmp_path / 'out')], capture_output=True, text=True)
    row = cut([l for l in r.stdout.splitlines() if l.startswith(off_rule)][0].split())
    return dict(zip(('own', 'left', 'handed', 'downstr', 'undecl'), map(int, row[1:6])))


def at(col, staff=0, **more):
    return dict(page=1, system=0, staff=staff, col=col, **more)


def test_what_a_change_explains_is_followed_round_by_round(tmp_path):
    # undot changes homr's reading of bar 0; the choice there, which reads homr, falls otherwise; fermata-vote, which
    # reads the adopted version, then decides otherwise in that bar. fermata-vote in bar 1 has no such reason.
    R = lambda rule, col, field, after: dict(rule=rule, step='fuse', at=at(col), field=field, before=None, after=after, **{'from': []})
    n = table(tmp_path, 'undot', [R('undot', 0, 'h.dur', '1'), R('length', 0, 'source', 'homr')],
              [R('length', 0, 'source', 'audiveris'), R('fermata-vote', 0, 'ties', [True]), R('fermata-vote', 1, 'ties', [True])])
    assert n == dict(own=1, left=0, handed=0, downstr=3, undecl=1)


def test_a_rule_that_looks_at_the_other_staves_is_explained_in_the_same_bar_column_only(tmp_path):
    R = lambda rule, col, staff: dict(rule=rule, step='fuse', at=at(col, staff), field='fermata', before=None, after='seen', **{'from': []})
    n = table(tmp_path, 'fermata-image', [R('fermata-image', 0, 0)], [R('fermata-vote', 0, 1), R('fermata-vote', 1, 1)], staves=2)
    assert n == dict(own=1, left=0, handed=0, downstr=1, undecl=1)


def test_a_value_named_as_evidence_explains_only_where_the_rule_looks(tmp_path):
    # the length of bar column 0 changes: the choice in that column reads it (evidence length), the one in column 1 does not
    L = dict(rule='usual-length', step='fuse', at=dict(page=1, system=0, col=0), field='length', before='3', after='4', **{'from': []})
    R = lambda col: dict(rule='length', step='fuse', at=at(col), field='source', before=None, after='homr', **{'from': []})
    n = table(tmp_path, 'usual-length', [L], [R(0), R(1)])
    assert n == dict(own=1, left=0, handed=0, downstr=1, undecl=1)


def test_a_changed_reading_explains_the_adopted_bar_and_the_lengths_of_its_system(tmp_path):
    # repeat-sign sets homr's reading of bar 0 on staff 0 aside. silent-bar there reads the adopted version; silent-bar
    # on staff 1, bar 1, reads the length the staves of the system voted; staff-from-engine on staff 1 reads neither
    R = lambda rule, col, staff, field: dict(rule=rule, step='fuse', at=at(col, staff), field=field, before=None, after=1, **{'from': []})
    n = table(tmp_path, 'repeat-sign', [R('repeat-sign', 0, 0, 'h')],
              [R('silent-bar', 0, 0, 'dur'), R('silent-bar', 1, 1, 'dur'),
               dict(rule='staff-from-engine', step='fuse', at=dict(page=1, system=0, staff=1), field='staff', before=None, after=1, **{'from': []})],
              staves=2)
    assert n == dict(own=1, left=0, handed=0, downstr=2, undecl=1)


def test_a_bar_repeated_by_sign_takes_over_what_changed_in_the_bar_before(tmp_path):
    # tie-union off: bar 0 changes (its decision goes) and so does bar 1, which repeat-sign filled with bar 0 in both runs
    R = lambda rule, col, field: dict(rule=rule, step='fuse', at=at(col, **({'onset': '0'} if field == 'ties' else {})), field=field, before=1, after=2, **{'from': []})
    d = tmp_path / 'out' / 'job'; os.makedirs(d)
    for name, recs, ev in (('_all', [R('tie-union', 0, 'ties'), R('repeat-sign', 1, 'events')], 'x'), ('tie-union', [R('repeat-sign', 1, 'events')], 'y')):
        f = dict(systems=[dict(page=1, system=0, ncol=3, repeats=[None] * 3, endings=[None] * 3,
                               staves=[dict(clef='G2', bars=[dict(events=[N(ev)], L='4'), dict(events=[N(ev)], L='4'), dict(events=[N(ev)], L='4')])])])
        json.dump(f, open(os.path.join(d, name + '.json'), 'w'))
        json.dump(PARTS(recs), open(os.path.join(d, name + '.decisions.json'), 'w'))
    r = subprocess.run([sys.executable, TOOL, str(tmp_path / 'out')], capture_output=True, text=True)
    row = cut([l for l in r.stdout.splitlines() if l.startswith('tie-union')][0].split())
    assert row[6:8] == ['3', '1'] and 'bar 2' in r.stdout          # bars changed 3; bar 2 has no reason


def test_other_bar_lines_are_another_reading_by_homr_of_the_bars_of_the_system(tmp_path):
    X = dict(rule='image-bar-lines', step='fuse', at=dict(page=1, system=0), field='extents', before='homr', after='image', **{'from': []})
    R = lambda rule, col: dict(rule=rule, step='fuse', at=at(col), field='h', before=1, after=None, **{'from': []})
    n = table(tmp_path, 'image-bar-lines', [X], [R('homr-silent', 1)])
    assert n == dict(own=1, left=0, handed=0, downstr=1, undecl=0)


def test_a_decision_explains_the_value_it_names_and_no_other_in_its_bar(tmp_path):
    """external review 2026-12-19, case 2: with tie-union off the tie goes, and a pitch of the same bar changes too"""
    d = tmp_path / 'out' / 'job'; os.makedirs(d)
    note = lambda pitch, tie: [dict(onset='0', pitches=[pitch], ties=[tie])]
    def write(name, first, recs):
        f = dict(systems=[dict(page=1, system=0, ncol=2, repeats=[None] * 2, endings=[None] * 2,
                               staves=[dict(clef='G2', bars=[dict(events=first, L='4'), dict(events=note('C', False), L='4')])])])
        json.dump(f, open(os.path.join(d, name + '.json'), 'w'))
        json.dump(PARTS(recs), open(os.path.join(d, name + '.decisions.json'), 'w'))
    def row():
        r = subprocess.run([sys.executable, TOOL, str(tmp_path / 'out')], capture_output=True, text=True)
        return r.returncode, r.stdout
    tie = dict(rule='tie-union', step='fuse', at=at(0, onset='0'), field='ties', before=[False], after=[True], **{'from': []})
    write('_all', note('C', True), [tie])
    write('tie-union', note('C', False), [])
    assert row()[0] == 0
    write('tie-union', note('D', False), [])
    code, out = row()
    assert code == 1 and 'bar 0: pitches at 0' in out
    # a decision about the pitch that went with it explains it: tied-pitch reads the adopted bar
    write('_all', note('C', True), [tie, dict(rule='tied-pitch', step='fuse', at=at(0, onset='0'), field='pitches', before=['D'], after=['C'], **{'from': []})])
    assert row()[0] == 0


def test_a_decision_about_a_system_that_stands_explains_nothing_in_it(tmp_path):
    """independent verification 2026-12-19: one record of second-reading about the system explained any change in it"""
    S = dict(rule='second-reading', step='fuse', at=dict(page=1, system=0), field='a', before='audiveris', after='audiveris-rect', **{'from': []})
    T = dict(rule='tie-union', step='fuse', at=at(0, onset='0'), field='ties', before=['y'], after=['x'], **{'from': []})
    d = tmp_path / 'out' / 'job'; os.makedirs(d)
    for name, recs, second in (('_all', [S, T], 'x'), ('tie-union', [S], 'y')):
        f = dict(systems=[dict(page=1, system=0, ncol=2, repeats=[None] * 2, endings=[None] * 2,
                               staves=[dict(clef='G2', bars=[dict(events=[N(second)], L='4'), dict(events=[N(second)], L='4')])])])
        json.dump(f, open(os.path.join(d, name + '.json'), 'w'))
        json.dump(PARTS(recs), open(os.path.join(d, name + '.decisions.json'), 'w'))
    r = subprocess.run([sys.executable, TOOL, str(tmp_path / 'out')], capture_output=True, text=True)
    assert r.returncode == 1 and 'bar 1: ties at 0' in r.stdout


def test_a_choice_another_whole_bar_decision_took_over_is_not_idle(tmp_path):
    L = dict(rule='length', step='fuse', at=at(0), field='source', before=None, after='homr', **{'from': []})
    S = dict(rule='second-reading', step='fuse', at=at(0), field='a', before='audiveris', after='audiveris-rect', **{'from': []})
    d = tmp_path / 'out' / 'job'; os.makedirs(d)
    def idle(off):
        for name, recs in (('_all', [L]), ('length', off)):
            f = dict(systems=[dict(page=1, system=0, ncol=1, repeats=[None], endings=[None], staves=[dict(clef='G2', bars=[dict(events=[N('x')], L='4')])])])
            json.dump(f, open(os.path.join(d, name + '.json'), 'w'))
            json.dump(PARTS(recs), open(os.path.join(d, name + '.decisions.json'), 'w'))
        r = subprocess.run([sys.executable, TOOL, str(tmp_path / 'out')], capture_output=True, text=True)
        return int([l for l in r.stdout.splitlines() if l.startswith('length')][0].split()[3])
    assert idle([]) == 1 and idle([S]) == 0
    # the bar was the second fusion's with the rule on (its decision made it win) and is the main fusion's without
    for name, recs in (('_all', [L, S]), ('length', [])):
        json.dump(PARTS(recs), open(os.path.join(d, name + '.decisions.json'), 'w'))
    r = subprocess.run([sys.executable, TOOL, str(tmp_path / 'out')], capture_output=True, text=True)
    assert int([l for l in r.stdout.splitlines() if l.startswith('length')][0].split()[3]) == 0


def test_what_a_rule_that_records_nothing_kept_another_from_is_handed_on(tmp_path):
    """keyboard-no-cross changes no value and records nothing; cross-heads is registered as following it"""
    R = lambda rule, col: dict(rule=rule, step='fuse', at=at(col), field='unpitched', before=None, after=True, **{'from': []})
    assert table(tmp_path, 'keyboard-no-cross', [], [R('cross-heads', 1)]) == dict(own=0, left=0, handed=1, downstr=0, undecl=0)
    assert table(tmp_path / 'b', 'keyboard-no-cross', [], [R('fermata-vote', 1)])['undecl'] == 1         # a rule that does not follow it
    # a rule that did record: its followers are held to its places as before
    L = dict(rule='length', step='fuse', at=at(0), field='source', before=None, after='homr', **{'from': []})
    far = dict(rule='rest-or-notes', step='fuse', at=dict(page=1, system=0, staff=0, col=1), field='source', before=None, after='homr', **{'from': []})
    assert table(tmp_path / 'c', 'length', [L], [far])['handed'] == 0


def _second(tmp_path, base, off):
    """two runs of one job with a second fusion: (main, second, merge) decisions each -> the row of tie-union"""
    d = tmp_path / 'out' / 'job'; os.makedirs(d)
    for name, (main, second, merge), tie in (('_all', base, 'x'), ('tie-union', off, 'y')):
        f = dict(systems=[dict(page=1, system=0, ncol=2, repeats=[None] * 2, endings=[None] * 2,
                               staves=[dict(clef='G2', bars=[dict(events=[N(tie)], L='4'), dict(events=[N('x')], L='4')])])])
        json.dump(f, open(os.path.join(d, name + '.json'), 'w'))
        json.dump(PARTS(main, second, merge), open(os.path.join(d, name + '.decisions.json'), 'w'))
    r = subprocess.run([sys.executable, TOOL, str(tmp_path / 'out')], capture_output=True, text=True)
    row = [l for l in r.stdout.splitlines() if l.startswith('tie-union')][0].split()
    return dict(zip(('own', 'apart', 'idle', 'left', 'handed', 'downstr', 'undecl', 'bars', 'unowned'), map(int, row[1:10])))


TIE = dict(rule='tie-union', step='fuse', at=at(0, onset='0'), field='ties', before=['y'], after=['x'], **{'from': []})
TOOK = dict(rule='second-reading', step='fuse', at=at(0), field='a', before='audiveris-rect', after='audiveris', **{'from': []})


def test_a_decision_of_a_fusion_stands_behind_the_bars_that_come_from_it(tmp_path):
    n = _second(tmp_path, ([TIE], [], []), ([], [], []))                 # the bar is the main fusion's: its decision
    assert (n['own'], n['apart'], n['unowned']) == (1, 0, 0)
    n = _second(tmp_path / 'b', ([], [TIE], [TOOK]), ([], [], [TOOK]))   # the bar was taken from the second: that one's
    assert (n['own'], n['apart'], n['unowned']) == (1, 0, 0)


def test_what_a_fusion_decided_about_a_bar_not_taken_from_it_explains_nothing_there(tmp_path):
    n = _second(tmp_path, ([], [TIE], []), ([], [], []))                 # the second fusion decided it; the bar is the main one's
    assert (n['own'], n['apart'], n['unowned']) == (0, 1, 1)
    n = _second(tmp_path / 'b', ([TIE], [], [TOOK]), ([], [], [TOOK]))   # the main fusion decided it; the bar is the second's
    assert (n['own'], n['apart'], n['unowned']) == (0, 1, 1)


def test_with_another_main_fusion_the_bars_are_other_bars_and_the_fusion_gone_is_not_compared(tmp_path):
    """second-reading off: one fusion, of the page as it is"""
    d = tmp_path / 'out' / 'job'; os.makedirs(d)
    f = lambda tie: dict(systems=[dict(page=1, system=0, ncol=2, repeats=[None] * 2, endings=[None] * 2,
                                       staves=[dict(clef='G2', bars=[dict(events=[N(tie)], L='4'), dict(events=[N('x')], L='4')])])])
    later = dict(TIE, rule='fermata-vote', field='fermata')
    json.dump(f('x'), open(d / '_all.json', 'w'))
    json.dump(PARTS([TIE], [], [], [later]), open(d / '_all.decisions.json', 'w'))
    other = f('y'); other['systems'][0]['staves'][0]['clef'] = 'G2 -1'       # the staves are the main fusion's: another clef too
    json.dump(other, open(d / 'second-reading.json', 'w'))
    json.dump(dict(fusions=[dict(reading='audiveris', decisions=[])], merges=[], decisions=[]), open(d / 'second-reading.decisions.json', 'w'))
    r = subprocess.run([sys.executable, TOOL, str(tmp_path / 'out')], capture_output=True, text=True)
    row = [l for l in r.stdout.splitlines() if l.startswith('second-reading')][0].split()
    n = dict(zip(('own', 'apart', 'idle', 'left', 'handed', 'downstr', 'undecl', 'bars', 'unowned', 'layout', 'basis'), map(int, row[1:12])))
    # tie-union's decision in the straightened fusion is not compared; fermata-vote's, after the merges, reads the bar
    assert (n['undecl'], n['downstr'], n['unowned'], n['basis'], r.returncode) == (0, 1, 0, 1, 0)


def test_another_number_of_bars_in_a_system_is_another_reading_of_it_by_both_engines(tmp_path):
    X = dict(rule='bar-count', step='fuse', at=dict(page=1, system=0), field='ncol', before=3, after=2, **{'from': []})
    O = dict(rule='octave-vote', step='fuse', at=dict(page=1, system=0, staff=0), field='a.octave', before=0, after=-1, **{'from': []})
    assert table(tmp_path, 'bar-count', [X], [O]) == dict(own=1, left=0, handed=0, downstr=1, undecl=0)       # it reads audiveris
    V = dict(O, rule='fermata-vote', field='fermata', at=at(1, onset='0'))          # reads only what was adopted, in its own system
    assert table(tmp_path / 'b', 'bar-count', [X], [V])['downstr'] == 1
    far = dict(V, at=dict(page=1, system=5, staff=0, col=0, onset='0'))
    assert table(tmp_path / 'c', 'bar-count', [X], [far])['undecl'] == 1            # not in another system
