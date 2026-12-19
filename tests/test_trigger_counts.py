"""dev/trigger_counts.py: each part of decisions.json in its own column, nothing counted twice"""
import json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, '..', 'dev', 'trigger_counts.py')


def R(rule, step='fuse'):
    return dict(rule=rule, step=step, field='x', before=None, after=1, at=dict(page=1, system=0))


def job(root, name, made, adopted=None):
    d = root / name; d.mkdir()
    (d / 'decisions.json').write_text(json.dumps(made))
    if adopted is not None:
        (d / 'adopted.json').write_text(json.dumps(dict(decisions=adopted)))
    return str(d)


def table(*dirs):
    out = subprocess.run([sys.executable, TOOL, *dirs], capture_output=True, text=True, check=True).stdout.splitlines()
    head = out[0].split('\t')
    return {row.split('\t')[0]: dict(zip(head[1:], map(int, row.split('\t')[1:]))) for row in out[1:]}


def test_every_part_has_its_column_and_the_scores_are_counted_once(tmp_path):
    a = job(tmp_path, '001__01-a', dict(fusions=[dict(reading='audiveris-rect', decisions=[R('length'), R('length')]),
                                                 dict(reading='audiveris', decisions=[R('length')]),
                                                 dict(reading='audiveris-heads', decisions=[R('doubling')])],
                                        merges=[dict(reading='audiveris', decisions=[R('second-reading')])],
                                        decisions=[R('tie-union'), R('fermata-vote', 'arbitrate')]))
    b = job(tmp_path, '001__02-a', dict(fusions=[dict(reading='audiveris', decisions=[R('length')])], merges=[], decisions=[]),
            adopted=[R('model-choice', 'arbitrate')])
    c = job(tmp_path, '002__01-b', dict(fusions=[dict(reading='audiveris', decisions=[R('no-rule')])], merges=[], decisions=[]))
    t = table(a, b, c)
    assert t['length'] == dict(main=3, other=1, merged=0, model=0, scores=1, jobs=2)
    assert t['doubling'] == dict(main=0, other=1, merged=0, model=0, scores=1, jobs=1)
    assert t['second-reading']['merged'] == 1 and t['tie-union']['merged'] == 1
    assert t['fermata-vote']['model'] == 1 and t['model-choice']['model'] == 1
    assert t['no-rule'] == dict(main=1, other=0, merged=0, model=0, scores=1, jobs=1)
    assert t['keyboard-no-cross'] == dict(main=0, other=0, merged=0, model=0, scores=0, jobs=0)     # every rule has a row
