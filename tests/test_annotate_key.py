"""The movable-do and jianpu names of a note are in the key in force in its bar: after a change of key inside a
system (fuse.system_key gives the bars from the change on a key of their own), in the new key."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline'))
import annotate  # noqa: E402


def test_a_note_after_a_change_of_key_is_named_in_the_new_key():
    st = dict(key=0, bars=[dict(), dict(key=1)])       # C major, G major from the second bar
    f_sharp, g = ['F', 1, 4], ['G', 0, 4]
    assert annotate.name_in_bar(g, 'movable', st, st['bars'][0]) == annotate.name(g, 'movable', 0)
    assert annotate.name_in_bar(g, 'movable', st, st['bars'][1]) == annotate.name(g, 'movable', 1) != annotate.name(g, 'movable', 0)
    assert annotate.name_in_bar(f_sharp, 'jianpu', st, st['bars'][1]) == annotate.name(f_sharp, 'jianpu', 1)
    # letter names and fixed do do not depend on the key
    assert annotate.name_in_bar(f_sharp, 'letter', st, st['bars'][1]) == annotate.name(f_sharp, 'letter', 0)
