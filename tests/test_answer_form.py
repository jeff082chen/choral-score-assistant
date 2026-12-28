"""What answers.json holds in no form the program reads is not used, and that is said (answer_form.py): the run stops for it once, also with --go."""
import copy, json, os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), HERE]
import answer, answer_form, kept, run  # noqa: E402
from test_places import PAGE, SCORE, WHO, sys_, systems  # noqa: E402
from test_what_was_confirmed import YES, _piece, run_once, score  # noqa: E402

GOOD = dict(
    said=['L1: T, B'], unclear=[], confirmed=False, reading_options=['crossHeads'], settings=dict(tempo='80.0', lyrics_language='客語', romanise='off'),
    voices={'A': dict(kind='voice imitating an instrument', group='', bars='26-30, 40', timbre='')}, groups={'choir 1': ['A']}, timbres={'instrument': 'cello'},
    unpitched='T2:9-40,Tenor Solo', joins=['p5.st0-5'], swaps={'p1.s0.b1@1/2': ['voice:S', 'staff:0']}, rests={'p1.s0.b0': dict(before=16)},
    notes={'p1.s0.b0@0': [dict(staff=0, op='drop', pitches=[]), dict(staff=1, op='insert', pitches=[['B', -1, 3]], dur='3/2')]},
    systems={'p1.s1': dict(staves=['T', None], every='v:S v:A', changes=[{'staff': 0, 'from': 'b2@3/2', 'to': 'b3', 'voices': 'S Solo'}])},
    order=dict(times=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b1>2', 'times': 3}], endings=[{'from': None, 'to': 'p1.s0.b1'}], only=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b0', 'voices': ['S'], 'times': [1, 2]}, {'from': 'p1.s0.b0', 'to': 'p1.s0.b0', 'voices': ['A'], 'times': 'last'}],
               jumps=[dict(after='p1.s1.b2', to='p1.s0.b0', stop=None, coda_from=None, coda_to=None, repeats=False)]))
OLD = [(dict(layouts={'v:S v:A': ['T', 'B']}), 'L1: T, B'), (dict(layouts={'v:S v:A': 'T B'}), 'L1: T, B'),
       (dict(staves={'p1.s1.st1': 'T'}), 'page 1 system 2 staff 2 is T'), (dict(bars={'p1.s1.b2': ['T', 'B']}), 'bar 7: T, B')]
ODD = [dict(tempoo='80'), dict(joins=['p5.g0']), dict(systems={'p1.s1': ['T', 'B']})]


def look(out, raw, go=False, answered=False):
    good, bad = answer_form.split(raw)
    return kept.check(str(out), '1-2', good, go, answered, unread=bad)


def folder(out):
    score(out); systems(out, PAGE); return out


# ---- which entries are read
def test_every_form_the_program_writes_is_read_as_it_stands():
    assert answer_form.split(copy.deepcopy(GOOD)) == (GOOD, [])


@pytest.mark.parametrize('key, value', [
    ('confirmed', 'yes'), ('said', 'one text'), ('reading_options', ['crossheads']), ('settings', dict(tempo='fast')), ('settings', dict(tempo=True)), ('settings', dict(romanise='maybe')), ('settings', dict(colour='red')),
    ('voices', {'A': 'cello'}), ('voices', {'A': dict(bars='3-4')}), ('voices', {'A': dict(kind='loud')}), ('groups', {'men': 'T'}), ('timbres', {'T': ['cello']}), ('unpitched', ['T2']), ('unpitched', 'T2:a-b'),
    ('joins', 'p5.st0-5'), ('swaps', {'p1.s0': ['voice:S']}), ('swaps', {'p1.s0.b1': ['S']}), ('rests', {'p1.s0.b0': 16}), ('rests', {'p1.s0.b0': dict(before='16')}), ('rests', {'p1.s0.b0': dict(before=True)}), ('notes', {'p1.s0.b0': [dict(staff=0, op='add', pitches=['C4'])]}),
    ('systems', {'page 1': dict(staves=['S'])}), ('systems', {'p1.s0': dict(staves='S A')}), ('systems', {'p1.s0': dict(stafs=['S'])}), ('systems', {'p1.s0': dict(changes=[{'staff': 0, 'from': 'p1.s0.b2', 'voices': 'S'}])}),
    ('order', ['x']), ('order', dict(times=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b1', 'times': '3'}])), ('order', dict(jumps=[dict(to='p1.s0.b0')])), ('order', dict(endings=[{'to': 'bar 3'}])),
    ('order', dict(only=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b0', 'voices': 'S', 'times': [2]}])), *(('order', dict(only=[{'from': 'p1.s0.b0', 'to': 'p1.s0.b0', 'voices': ['S'], 'times': x}])) for x in ([2, 'last'], 'first', 2)), ('order', dict(coda=['x'])), ('metronome', False), ('layouts', ['T', 'B'])])
def test_a_value_that_is_not_what_its_key_holds_is_the_only_thing_left_out(key, value):
    raw = dict({k: v for k, v in GOOD.items() if k != key}, **{key: value}); good, bad = answer_form.split(raw)
    assert len(bad) == 1 and bad[0][0][0] == key and {k: v for k, v in good.items() if k != key} == {k: v for k, v in GOOD.items() if k != key}
    assert not any((good.get(key) or {}).values() if key == 'order' else [good.get(key)] if good.get(key) else [])


def test_of_a_key_only_the_entries_not_in_its_form_are_left_out_and_go_back_into_the_file():
    raw = dict(joins=['p5.g0', 'p5.st0-5'], systems={'p1.s1': dict(staves=['T']), 'p1.s0': 'S'}, order=dict(times=['x']), layouts={'v:S': ['T']}, bar=3)
    was = copy.deepcopy(raw); good, bad = answer_form.split(raw)
    assert good == dict(joins=['p5.st0-5'], systems={'p1.s1': dict(staves=['T'])}, order=dict(times=[])) and len(bad) == 5 and raw == was
    back = answer_form.put_back(copy.deepcopy(good), bad)
    assert sorted(back.pop('joins')) == sorted(was.pop('joins')) and back == was
    mine = answer_form.put_back(dict(systems={'p1.s0': dict(staves=['A'])}), bad)
    assert mine['systems'] == {'p1.s0': dict(staves=['A'])}              # what was said since holds


def test_a_file_that_holds_no_answers_by_name_is_told():
    assert answer_form.split(['T'])[1][0][:2] == ((), ['T']) and answer_form.split([]) == ({}, [])


@pytest.mark.parametrize('raw', [dict(layouts={}, staves={}, bars={}), dict(layouts=None, staves='', bars=[]), dict(layouts={'v:S v:A': []}, tempoo='', joins=None, systems=[]), dict(systems={'p1.s0': None}, order=dict(times=None))])
def test_what_is_empty_is_no_stop(tmp_path, raw):
    assert answer_form.split(raw)[1] == [] and look(folder(tmp_path), raw, go=True) == (True, [])


# ---- the run stops for it once
@pytest.mark.parametrize('raw, copy_', OLD + [(x, None) for x in ODD])
def test_it_stops_without_go_and_the_first_time_with_go_and_then_goes_on(tmp_path, raw, copy_):
    for k, first in enumerate((False, True)):
        out = folder(tmp_path / str(k)); ok, told = look(out, raw, go=first)
        assert not ok and told[0].startswith('These entries of answers.json are NOT used') and json.dumps(list(raw)[0]) in told[1]
        assert (f'answer: {copy_}' in told[1]) if copy_ else 'answer:' not in told[1]
        assert not look(out, raw)[0]                                    # looked at again without --go: still told
        assert look(out, raw, go=True) == (True, []) and look(out, raw, go=True) == (True, [])


def test_the_sentence_to_copy_is_one_the_program_reads(tmp_path):
    voices = json.loads((folder(tmp_path) / 'work' / 'voices.json').read_text())
    assert answer.written_out('L1: T, B', voices)[0] == [dict(layout='L1', names=['T', 'B'], pages='', systems='')]
    fused = dict(systems=[dict(page=1, system=k, ncol=4, lengths=['4'] * 4, staves=[dict(bars=[]), dict(bars=[])]) for k in (0, 1)]); out = {}
    assert answer.one_staff('page 1 system 2 staff 2 is T', fused, out)[1:] == ([], ' ') and out['systems'] == {'p1.s1': dict(staves=[None, 'T'])}
    out = {}; assert answer.bar_changes('bar 7: T, B', fused, dict(systems=voices['systems'][:2]), out)[1] == [] and out['systems']['p1.s1']['changes'][0]['from'].startswith('b2')


def test_no_sentence_is_given_where_nothing_there_is_like_it(tmp_path):
    out = folder(tmp_path)
    for raw in (dict(layouts={'v:S v:X': ['T', 'B']}), dict(layouts={'v:S v:A': ['T']}), dict(staves={'p9.s1.st1': 'T'}), dict(staves={'p1.s1.st7': 'T'}), dict(staves={'x': 'T'}), dict(bars={'p1.s1.b9': ['T', 'B']}), dict(bars={'p1.s1.b2@1': ['T', 'B']})):
        assert 'answer:' not in look(out, raw)[1][1]


def test_another_value_is_another_answer_and_stops_again(tmp_path):
    out = folder(tmp_path); look(out, dict(bar=1), go=True)
    assert look(out, dict(bar=1), go=True)[0] and not look(out, dict(bar=2), go=True)[0]


def test_an_entry_let_go_stays_so_when_one_before_it_is_taken_out_or_the_pages_are_read_otherwise(tmp_path):
    out = folder(tmp_path); raw = dict(joins=['a', 'b']); look(out, raw, go=True); look(out, raw, go=True)
    systems(out, dict(PAGE, **{'p2.s0': sys_(50)}))
    assert look(out, dict(joins=['b']), go=True) == (True, [])


def test_the_new_form_beside_the_old_one_is_used_and_the_old_one_told(tmp_path):
    raw = dict(WHO, layouts={'v:S v:A': ['T', 'B']}); good, bad = answer_form.split(raw)
    assert good == WHO and [x[0] for x in bad] == [('layouts', 'v:S v:A')]
    ok, told = look(folder(tmp_path), raw, go=True)
    assert not ok and [x.split(':')[0] for x in told if ' - ' in x and 'not known which' not in x] == ['- "layouts" "v']


def test_confirmed_or_a_yes_does_not_let_it_pass_and_the_reason_is_said(tmp_path):
    raw = dict(YES, layouts={'v:S v:A': ['T', 'B']})
    for k, how in enumerate((dict(), dict(answered=True))):
        ok, told = look(folder(tmp_path / str(k)), raw, **how)
        assert not ok and 'NOT used' in told[0] and any(x.startswith('"confirmed" does not cover this') for x in told)
    assert not any('"confirmed" does not' in x for x in look(folder(tmp_path / 'x'), dict(bar=1))[1])


def test_the_run_itself_stops_and_leaves_the_file(tmp_path, monkeypatch, capsys):
    out = _piece(tmp_path); text = json.dumps(dict(YES, tempoo='80', reading_options=['no such'])); (out / 'answers.json').write_text(text)
    assert '8 export' not in run_once(out, monkeypatch) and '8 export' in run_once(out, monkeypatch) and (out / 'answers.json').read_text() == text


def test_the_report_lists_it(tmp_path):
    from test_run_report import _piece as piece
    piece(tmp_path); systems(tmp_path, {'p1.s0': PAGE['p1.s0']}); f = tmp_path / 'answers.json'
    f.write_text(json.dumps(dict(tempoo='80'))); run.report(str(tmp_path)); lines = (tmp_path / 'out' / 'report.md').read_text().split('\n')
    assert lines[2] == '## ENTRIES OF answers.json THAT WERE NOT USED' and lines[6] == '- "tempoo": "80" - the program knows no such key' and lines[8] == '## The run'
    f.write_text(json.dumps(dict(WHO, tempoo='80'))); run.report(str(tmp_path)); text = (tmp_path / 'out' / 'report.md').read_text()
    assert text.index('ENTRIES OF') < text.index('ANSWERS OF YOURS') < text.index('## The run') and text.count('## The run') == 1
    f.write_text('{}'); run.report(str(tmp_path)); assert 'NOT USED' not in (tmp_path / 'out' / 'report.md').read_text()


def test_a_new_answer_keeps_what_was_not_read_in_the_file(tmp_path, monkeypatch):
    (tmp_path / 'work').mkdir(); old = dict(layouts={'v:S': ['T']}, joins=['p5.g0'], bar=3)
    for name, d in (('job.json', dict(pdf='x.pdf', mode='midi')), ('work/fused.json', SCORE), ('work/voices.json', dict(voices=['S'], systems=[dict(page=s['page'], staves=[dict(role='voice', voices=['S'])] * len(s['staves'])) for s in SCORE['systems']])), ('work/staves.json', {}),
                    ('answers.json', old), ('work/systems.json', {'p8.s0': sys_(0, 3), 'p8.s2': sys_(500, 3, number=2)})):
        (tmp_path / name).write_text(json.dumps(d))
    monkeypatch.setattr(sys, 'argv', ['answer.py', str(tmp_path / 'job.json'), 'page 8 system 2 staff 3 is T']); answer.main()
    got = json.loads((tmp_path / 'answers.json').read_text())
    assert {k: got[k] for k in old} == old and got['systems'] == {'p8.s2': dict(staves=[None, None, 'T'])}
