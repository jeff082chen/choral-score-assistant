"""Stage 2A: the engines' readings are not changed once fuse_page has placed them in a bar (pipeline/frozen.py),
the corrections change a copy (fuse.decide, arbitrate.py)"""
import json, os, sys
from fractions import Fraction as F
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import frozen  # noqa: E402


def note(on, dur, step='C', tie=False):
    return dict(onset=F(on), dur=F(dur), rest=False, pitches=[[step, 0, 4]], ties=[tie], voice=1)


def test_the_guard_is_on_under_the_tests():
    assert frozen.ON


def test_a_frozen_reading_refuses_every_change():
    r = frozen.freeze([note(0, 1), note(1, 1)])
    for change in (lambda: r.append(1), lambda: r.__setitem__(0, {}), lambda: r[0].__setitem__('ties', [True]),
                   lambda: r[0]['pitches'].append(['D', 0, 4]), lambda: r[1].update(dur=F(2)), lambda: r.sort(),
                   lambda: r.pop(), lambda: r[0].pop('ties'), lambda: r.__delitem__(0)):
        with pytest.raises(frozen.ReadingChanged):
            change()
    assert r == [note(0, 1), note(1, 1)]


def test_a_copy_can_be_changed_and_json_writes_a_frozen_reading_as_it_is():
    r = frozen.freeze([note(0, 1)])
    c = frozen.copied(r)
    c[0]['ties'] = [True]; c.append(note(1, 1))
    assert type(c) is list and type(c[0]) is dict and r == [note(0, 1)]
    assert json.dumps(r, default=str) == json.dumps([note(0, 1)], default=str)


def test_decide_adopts_a_copy_and_the_corrections_leave_the_readings_as_read():
    import fuse, corrections
    a, h = [note(0, 1, tie=True), note(1, 1)], [note(0, 1), note(1, 1)]
    bar = dict(a=frozen.freeze(a), h=frozen.freeze(h), L=F(2))
    system = dict(ncol=1, staves=[dict(bars=[bar])])
    fuse.decide(system)
    assert bar['status'] == 'agree' and bar['events'] == a and bar['events'] is not bar['a']
    corrections.tie_union(system, __import__('collections').Counter())     # the tie Audiveris saw, on homr's notes too
    assert bar['a'] == a and bar['h'] == h
    corrections.drop_seen([system])
    assert '_seen' not in bar


def test_seen_is_the_list_the_adopted_reading_was():
    b = dict(a=frozen.freeze([note(0, 1)]), h=None, events=[note(0, 1)], source='audiveris')
    corrections = __import__('corrections')
    corrections.keep_seen(b)
    assert corrections.seen(b, 'a') is b['events'] and corrections.seen(b, 'h') is None
    b['events'] = []                    # a rule that puts a new list in place: the reading stays the list it was
    assert corrections.seen(b, 'a') == [note(0, 1)]


SCRIPT = r'''
import json, sys
from fractions import Fraction as F
sys.path.insert(0, sys.argv[1])
import corrections, frozen, fuse
def note(on, dur, step="C", tie=False, **k):
    return dict(onset=F(on), dur=F(dur), rest=False, pitches=[[step, 0, 4]], ties=[tie], voice=1, **k)
def rest(on, dur, **k):
    return dict(onset=F(on), dur=F(dur), rest=True, pitches=[], voice=1, **k)
def bar(a, h, L=2):
    return dict(a=frozen.freeze(a), h=frozen.freeze(h), L=F(L), heads=[], again=False, sign=None)
staves = [
    [bar([note(0, 1, tie=True), note(1, 1)], [note(0, 1), note(1, 1)]),                       # a tie one engine saw
     bar([note(0, 1, fermata=True), note(1, 1)], [note(0, 1), note(1, 1, "D")]),             # a lone fermata, a doubt
     bar([rest(0, 1), rest(1, 1)], None)],                                                    # a silent bar
    [bar([note(0, 1), note(1, 1, grace=[["B", 0, 3]])], [note(0, 1), note(1, 1)]),            # one engine's grace note
     bar([note(0, 1), note(1, 1)], [note(0, 1), note(1, 1)]),
     bar(None, [rest(0, 2)])]]
system = dict(ncol=3, staves=[dict(bars=b, kind="single") for b in staves])
fuse.decide(system)
corrections.tidy(system)
corrections.drop_seen([system])
print(json.dumps(system, default=fuse.to_json, sort_keys=True))
'''


def test_the_guard_changes_nothing():
    """a user's run (guard off) decides and corrects exactly as the tests and dev tools do (guard on)"""
    import subprocess
    pipe = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline')
    out = {on: subprocess.run([sys.executable, '-c', SCRIPT, pipe], capture_output=True, text=True,
                              env=dict(os.environ, CSA_GUARD_READINGS=on)) for on in ('0', '1')}
    assert out['0'].returncode == out['1'].returncode == 0, out['0'].stderr + out['1'].stderr
    assert out['0'].stdout == out['1'].stdout and '"events"' in out['0'].stdout
