"""voices.assign on scores already read (tests/data/assign_cases.json, built by dev/assign_cases.py): what each staff
of each system is, the voices of the piece and what was flagged stay as they were. A change that is meant to alter
one of these shows here as that case and system; the cases are then built again and the difference looked at."""
import json, os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
import voices

CASES = json.load(open(os.path.join(HERE, 'data', 'assign_cases.json'), encoding='utf-8'))


@pytest.mark.parametrize('case', CASES, ids=[c['name'] for c in CASES])
def test_staves_and_voices_as_they_were_read(case):
    systems = [dict(s, staves=[dict(st, bars=[dict(events=[dict(onset=on, pitches=[0] * n) for on, n in b]) for b in st['bars']])
                               for st in s['staves']]) for s in case['systems']]
    rows, names, flags = voices.assign(dict(systems=systems), json.loads(json.dumps(case['info'])))
    assert names == case['voices']
    for i, (got, want) in enumerate(zip(rows, case['rows'])):
        assert got == want, f'system {i + 1} (page {systems[i]["page"]})'
    assert [f['note'] for f in flags] == case['flags']
