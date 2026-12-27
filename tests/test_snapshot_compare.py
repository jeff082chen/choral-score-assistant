"""dev/snapshot.py compare: which artefacts may be in the new snapshot only"""
import json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dev'))
import snapshot  # noqa: E402


def _snap(tmp, name, files):
    d = tmp / name / 'a__b'; d.mkdir(parents=True)
    for f, v in files.items():
        (d / f).write_text(json.dumps(v))
    return str(tmp / name)


def test_compare_lets_a_named_artefact_be_only_in_the_new_snapshot(tmp_path, capsys):
    import argparse
    old = _snap(tmp_path, 'old', {'fused.json': {'systems': []}})
    new = _snap(tmp_path, 'new', {'fused.json': {'systems': []}, 'decisions.json': [1], 'other.json': 1})
    run = lambda o, n, added: snapshot.compare(argparse.Namespace(old=o, new=n, added=added))
    assert run(old, new, ['decisions.json', 'other.json']) == 0
    assert run(old, new, ['decisions.json']) == 1          # another new artefact is still a difference
    assert run(new, old, ['decisions.json', 'other.json']) == 1     # and one that went missing is one
    assert run(old, new, []) == 1
