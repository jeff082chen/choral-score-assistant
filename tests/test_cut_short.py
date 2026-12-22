"""cut-short (corrections.left_out): where the length of the bar chose the shorter of two readings and the longer one
holds all its notes and goes on after its end, the bar is listed for review and in the export's lengths to check, the
same bars in both, with what the reading not taken holds more. Nothing of the bar itself changes."""
import json, os, sys
import pytest
from test_review_copied import HERE, job
sys.path.insert(0, HERE)
import corrections, rules


def n(on, dur, step='C', octave=4):
    return dict(onset=str(on), dur=str(dur), pitches=[[step, 0, octave]], ties=[False], rest=False)


def rest(on, dur):
    return dict(onset=str(on), dur=str(dur), pitches=[], rest=True)


def bar(short, long, status='rule-length', kept='audiveris'):
    a, h = (short, long) if kept == 'audiveris' else (long, short)
    return dict(L='4', status=status, source=kept, a=a, h=h, events=[dict(e) for e in short])


HALVES = [n(0, 2), n(2, 2, 'D')]
MORE = HALVES + [n(4, 1, 'E'), n(5, 3, 'F')]


@pytest.mark.parametrize('kept', ['audiveris', 'homr'])
def test_the_notes_after_the_end_of_the_reading_taken_are_what_was_left_out(kept):
    b = bar(HALVES, MORE, kept=kept)
    was = json.dumps(b)
    assert [e['onset'] for e in corrections.left_out(b)] == [4, 5] and json.dumps(b) == was
    said = corrections.said_left_out(b)
    assert {'audiveris': 'homr', 'homr': 'Audiveris'}[kept] + ' read on after its end' in said
    assert 'notes may be missing' in said and said.endswith('beat 5: E4 quarter; beat 6: F4 half dotted')


@pytest.mark.parametrize('short, long, why', [
    (HALVES, [n(0, 2), n(2, 1, 'D'), n(4, 4, 'E')], 'one length differs'),
    (HALVES, [n(0, 2), n(2, 2, 'E'), n(4, 4, 'E')], 'one pitch differs'),
    (HALVES, [rest(0, 1), n(1, 2), n(3, 2, 'D'), n(5, 1)], 'the same notes, begun later'),
    (HALVES, HALVES + [rest(4, 4)], 'only a rest follows'),
    (HALVES, HALVES + [n(0, 4, 'G', 3), rest(4, 4)], 'a note more inside, and only a rest after the end'),
    ([rest(0, 4)], MORE, 'the reading taken holds no note'),
    ([n(0, 2), rest(2, 2)], [n(0, 2), n(2, 1, 'E')], 'the note stands under a rest of the reading taken, inside its length'),
])
def test_what_is_not_the_front_part_of_the_longer_reading_is_not_listed(short, long, why):
    assert corrections.left_out(bar(short, long)) == [], why


def test_rests_are_not_compared_and_all_the_longer_reading_has_more_is_given():
    got = corrections.left_out(bar([n(0, 2), rest(2, 2)], [n(0, 2), n(0, 4, 'G', 3), n(4, 4, 'E')]))
    assert [(e['onset'], e['pitches'][0][0]) for e in got] == [(0, 'G'), (4, 'E')]


def test_the_longer_reading_taken_or_another_rule_is_not_listed(monkeypatch):
    b = bar(HALVES, MORE); b.update(source='homr')
    assert corrections.left_out(b) == []
    for status in ('agree', 'rule-doubling', 'prior', 'repeat-sign'):
        assert corrections.left_out(bar(HALVES, MORE, status=status)) == []
    monkeypatch.setattr(rules, 'SKIP', {'cut-short'})
    assert corrections.left_out(bar(HALVES, MORE)) == []


def test_the_review_list_and_the_lengths_to_check_name_the_same_bars_copies_too(tmp_path):
    sign = dict(bar(HALVES, []), status='repeat-sign', again=True, sign=True)
    items = job(tmp_path, 'agree', more=[[bar(HALVES, HALVES, status='agree'), bar(HALVES, MORE), sign], [dict(sign)]])
    assert [(i['bar'], i['reason']) for i in items] == [(5, 'cut-short'), (6, 'copied'), (7, 'copied')]
    assert items[0]['left_out'] == [dict(at_beat='5', reading='E4 quarter'), dict(at_beat='6', reading='F4 half dotted')]
    assert 'notes may be missing' in items[0]['why'] and items[1]['copied_from'] == dict(bar=5, reason='cut-short')
    fused = json.load(open(os.path.join(tmp_path, 'work', 'fused.json')))
    got = corrections.cut_short(fused['systems'])
    assert [(x['bar'], x['page'], x['system'], x['staff']) for x in got] == [(i['bar'], i['page'], i['system'], i['staff']) for i in items]
    assert 'it plays bar 5' in got[1]['why'] and 'it plays' not in got[0]['why']


def test_the_export_report_lists_the_bar_and_the_music_is_the_same(tmp_path, monkeypatch):
    import export
    from test_export_twice import _job
    path = _job(tmp_path / 'p', 0, (4, 4), 4)
    fused = tmp_path / 'p' / 'work' / 'fused.json'
    monkeypatch.setattr('sys.argv', ['export.py', path, '--tempo', '96', '--no-audio'])
    d = json.load(open(fused)); d['systems'][0]['staves'][0]['bars'][1] = bar(HALVES, MORE); json.dump(d, open(fused, 'w'))
    out = tmp_path / 'p' / 'out'
    made = []
    for skip in (set(), {'cut-short'}):
        monkeypatch.setattr(rules, 'SKIP', skip)
        export.main()
        rep = json.load(open(out / 'export_report.json'))
        made.append(([x['bar'] for x in rep['bar_lengths_to_check'] if 'notes may be missing' in x['why']], (out / 'midi' / 'all.mid').read_bytes()))
    assert made[0][0] == [2] and made[1][0] == [] and made[0][1] == made[1][1]
