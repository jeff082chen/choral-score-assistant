"""What the user confirmed holds for the reading they saw (kept.py), and a step's record for the engine and the rules it ran with (run.py)."""
import json, os, sys
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, '..', 'pipeline'), os.path.join(HERE, '..', 'dev'), HERE]
import kept, playing_order, run, tools  # noqa: E402
import engine_versions  # noqa: E402
from test_run_steps import ALL, _piece, run_once  # noqa: E402


def score(out, systems=((1, 4), (1, 4), (2, 4)), roles=('S', 'A'), voices=None, asked=()):
    """a piece folder as the steps before the questions leave it. systems: (page, bars) of each; roles: who is on the staves"""
    work = out / 'work'; work.mkdir(parents=True, exist_ok=True); seen = {}
    fused = []
    for p, n in systems:
        fused.append(dict(page=p, system=seen.get(p, 0), ncol=n, staves=[dict(bars=[{} for _ in range(n)]) for _ in roles])); seen[p] = seen.get(p, 0) + 1
    (work / 'fused.json').write_text(json.dumps(dict(systems=fused)))
    (work / 'voices.json').write_text(json.dumps(dict(voices=voices or list(roles), systems=[dict(page=p, key='v:S v:A', staves=[dict(role='voice', voices=[r]) for r in roles]) for p, _ in systems])))
    (work / 'questions.json').write_text(json.dumps([dict(kind=k, page=p) for k, p in asked]))


def look(out, answers=None, pages='1-2', go=False, answered=False, **kw):
    return kept.check(str(out), pages, answers or {}, go, answered, **kw)


YES = dict(confirmed=True)


# ---- the reading that was confirmed
def test_a_reading_shown_and_then_confirmed_passes_and_goes_on_passing(tmp_path):
    score(tmp_path)
    assert look(tmp_path) == (False, [])
    assert look(tmp_path, YES) == (True, [])
    assert look(tmp_path, YES) == (True, [])


def test_confirmed_without_a_record_is_not_confirmed(tmp_path):
    score(tmp_path)
    yes, said = look(tmp_path, YES)
    assert not yes and 'not known which reading' in ' '.join(said) and kept.AGAIN in said
    yes, said = look(tmp_path, YES)         # the same again says nothing new: still not
    assert not yes and 'not confirmed yet' in ' '.join(said)
    assert look(tmp_path, YES, go=True) == (True, [])
    assert look(tmp_path, YES) == (True, [])


def test_go_passes_without_a_record_and_is_no_confirmation_for_later(tmp_path):
    score(tmp_path)
    assert look(tmp_path, go=True) == (True, [])
    assert look(tmp_path) == (False, [])


def test_an_answer_that_confirms_what_was_shown_passes_but_not_what_was_not(tmp_path):
    score(tmp_path); look(tmp_path, YES)
    assert look(tmp_path, YES, answered=True) == (True, [])
    score(tmp_path, roles=('S', 'T'))
    assert not look(tmp_path, YES, answered=True)[0]


@pytest.mark.parametrize('other, pages, words', [
    (dict(systems=((1, 4), (1, 4), (2, 5))), '1-2', 'page 2 system 1: 5 bars now, not 4'),
    (dict(systems=((1, 4), (1, 4), (2, 4), (3, 4))), '1-3', 'the pages are 1-3 now, not 1-2'),
    (dict(systems=((1, 4), (1, 4), (2, 4), (2, 4))), '1-2', 'page 2 system 2: was not there'),
    (dict(systems=((1, 4), (1, 4))), '1-2', 'page 2 system 1: is no longer there'),
    (dict(roles=('S', 'T')), '1-2', 'page 1 system 1: its staves are taken otherwise'),
    (dict(voices=['S', 'A', 'T']), '1-2', 'the voices are S, A, T now, not S, A'),
    (dict(asked=[('names', 1)]), '1-2', 'a new question: names: page 1')])
def test_another_reading_than_the_confirmed_one_stops_and_says_what_is_other(tmp_path, other, pages, words):
    score(tmp_path); look(tmp_path); look(tmp_path, YES)
    score(tmp_path, **other)
    yes, said = look(tmp_path, YES, pages=pages)
    assert not yes and f'- {words}' in said and kept.AGAIN in said
    assert not look(tmp_path, YES, pages=pages)[0]                # and it does not pass by being run again
    assert look(tmp_path, YES, pages=pages, go=True) == (True, [])
    assert look(tmp_path, YES, pages=pages) == (True, [])


def test_a_question_settled_since_is_no_other_reading(tmp_path):
    score(tmp_path, asked=[('names', 1)]); look(tmp_path); look(tmp_path, YES)
    score(tmp_path)
    assert look(tmp_path, YES) == (True, [])


def test_a_voice_that_changes_staff_inside_a_system_counts(tmp_path):
    score(tmp_path); look(tmp_path); look(tmp_path, YES)
    v = json.loads((tmp_path / 'work' / 'voices.json').read_text())
    v['systems'][1]['staves'][0]['changes'] = [dict(col=2, onset='1/2', role='voice', voices=['T'])]
    (tmp_path / 'work' / 'voices.json').write_text(json.dumps(v))
    assert '- page 1 system 2: its staves are taken otherwise' in look(tmp_path, YES)[1]


def test_answers_written_by_hand_with_confirmed_pass_with_the_reading_they_make_but_not_with_other_pages(tmp_path):
    score(tmp_path); look(tmp_path)
    score(tmp_path, roles=('S', 'T'))
    by_hand = dict(YES, layouts={'v:S v:A': ['S', 'T']})
    assert look(tmp_path, by_hand, keep=False) == (True, [])
    assert not look(tmp_path, by_hand, pages='1-3')[0]


def test_a_reading_that_changed_between_showing_and_confirming_stops(tmp_path):
    score(tmp_path); look(tmp_path)
    score(tmp_path, roles=('S', 'T'))
    assert not look(tmp_path, YES)[0]


def test_an_answer_changed_after_a_stop_is_no_confirmation(tmp_path):
    score(tmp_path); look(tmp_path, YES)
    yes, said = look(tmp_path, dict(YES, settings=dict(tempo='80')))
    assert not yes and any('also after you changed an answer, run again with --go, or say so with --answer "yes"' in x for x in said)


def test_the_questions_a_confirmed_reading_no_longer_lists_are_listed_when_asked_for(tmp_path):
    import subprocess
    import cv2, numpy
    score(tmp_path); work = tmp_path / 'work'; (work / 'pages').mkdir()
    cv2.imwrite(str(work / 'pages' / 'p-001.png'), numpy.full((200, 200), 255, numpy.uint8))
    fused = json.loads((work / 'fused.json').read_text())
    for s in fused['systems']:
        for k, st in enumerate(s['staves']):
            st.update(top=50 + 60 * k, bottom=90 + 60 * k, spacing=10, bars=[dict(status='agree', source='homr', events=[]) for _ in st['bars']])
    (work / 'fused.json').write_text(json.dumps(fused))
    (work / 'percussion.json').write_text(json.dumps(dict(first_bar_number=1, instruments=[], unsolved=[
        dict(staff='Drum', bar=0, system=0, page=1, note='it does not fill the bar')])))
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='score.pdf', work='work', pages='1'))); (tmp_path / 'answers.json').write_text(json.dumps(YES))
    for more, n in (([], 0), (['--not-confirmed'], 1)):
        r = subprocess.run([sys.executable, os.path.join(HERE, '..', 'pipeline', 'questions.py'), str(tmp_path / 'job.json')] + more, capture_output=True, text=True)
        assert r.returncode in (0, 3), r.stderr
        assert [q['kind'] for q in json.loads((work / 'questions.json').read_text())].count('percussion') == n


def test_a_look_that_keeps_nothing_leaves_no_record(tmp_path):
    score(tmp_path); look(tmp_path, keep=False)
    assert not (tmp_path / 'work' / kept.FILE).exists()


# ---- answers that name bars by number
def by_number(bars='9-12', **more):
    return dict(more, voices={'S': dict(kind='voice', bars=bars)})


def test_bars_by_number_without_a_record_stop_once_even_with_go(tmp_path):
    score(tmp_path)
    yes, said = look(tmp_path, by_number(), go=True)
    assert not yes and any('voice S: bars 9-12. It is not known' in x for x in said)
    assert look(tmp_path, by_number(), go=True) == (True, [])
    assert look(tmp_path, by_number(), go=True) == (True, [])


def test_the_voices_without_pitch_are_ranges_too(tmp_path):
    score(tmp_path)
    assert any('unpitched T2: bars 9-12' in x for x in look(tmp_path, dict(unpitched='S,T2:9-12'), go=True)[1])


def _written(out, answers):
    score(out); look(out); look(out, answers); assert look(out, answers, go=True) == (True, [])


def test_bars_by_number_stop_where_a_page_before_them_is_added_and_say_the_number_now(tmp_path):
    _written(tmp_path, by_number())
    score(tmp_path, systems=((0, 3), (1, 4), (1, 4), (2, 4)))
    yes, said = look(tmp_path, by_number(), pages='0-2', go=True)
    assert not yes and '- voice S: bars 9-12. The bars this was written for are counted 12, 15 now' in said
    assert not look(tmp_path, by_number(confirmed=True), pages='0-2')[0]           # without --go it goes on stopping
    assert look(tmp_path, by_number('12-15'), pages='0-2', go=True) == (True, [])


def test_bars_by_number_stand_where_only_pages_behind_them_are_added(tmp_path):
    _written(tmp_path, by_number())
    score(tmp_path, systems=((1, 4), (1, 4), (2, 4), (3, 4)))
    assert look(tmp_path, by_number(), pages='1-3', go=True) == (True, [])


def test_bars_that_are_gone_are_said_to_be(tmp_path):
    _written(tmp_path, by_number())
    score(tmp_path, systems=((1, 4), (1, 4)))
    assert any('are not there now' in x for x in look(tmp_path, by_number(), pages='1', go=True)[1])


def test_a_stop_seen_for_one_count_is_none_for_another(tmp_path):
    _written(tmp_path, by_number())
    score(tmp_path, systems=((0, 3), (1, 4), (1, 4), (2, 4)))
    assert not look(tmp_path, by_number(), go=True)[0]
    score(tmp_path, systems=((0, 5), (1, 4), (1, 4), (2, 4)))
    assert not look(tmp_path, by_number(), go=True)[0]


def test_a_range_written_anew_goes_by_the_list_shown_last(tmp_path):
    _written(tmp_path, by_number())
    assert look(tmp_path, by_number('5-8'), go=True) == (True, [])
    score(tmp_path, systems=((0, 3), (1, 4), (1, 4), (2, 4)))
    assert '- voice S: bars 1-4. The bars this was written for are counted 4, 7 now' in look(tmp_path, by_number('1-4'), go=True)[1]


def test_rests_put_in_by_an_answer_count_its_ranges_anew_and_are_no_stop(tmp_path):
    _written(tmp_path, by_number())
    a = by_number(rests={'p1.s0.b0': dict(before=2)})
    fused = json.loads((tmp_path / 'work' / 'fused.json').read_text())
    playing_order.rests_done(fused, a)
    assert a['voices']['S']['bars'] == '11-14'
    assert look(tmp_path, a, go=True, answered=True) == (True, [])


def test_rests_written_in_by_hand_without_the_ranges_stop(tmp_path):
    _written(tmp_path, by_number())
    assert not look(tmp_path, by_number(rests={'p1.s0.b0': dict(before=2)}), go=True)[0]


def test_rests_and_a_range_written_in_by_hand_go_by_the_list_shown_last(tmp_path):
    _written(tmp_path, by_number())
    assert '- voice S: bars 5-8. The bars this was written for are counted 7, 10 now' in look(
        tmp_path, by_number('5-8', rests={'p1.s0.b0': dict(before=2)}), go=True)[1]


def test_an_answer_given_while_the_pages_change_goes_by_the_list_shown_last(tmp_path):
    _written(tmp_path, by_number())
    score(tmp_path, systems=((0, 3), (1, 4), (1, 4), (2, 4)))
    assert not look(tmp_path, by_number('5-8'), go=True, answered=True)[0]


# ---- the run
def test_the_run_waits_where_confirmed_has_no_record_and_shows_all_questions(tmp_path, monkeypatch):
    out = _piece(tmp_path); (out / 'answers.json').write_text(json.dumps(YES))
    ran = run_once(out, monkeypatch, ())
    assert ran[-2:] == ['6b questions', '6b questions'] and '8 export' not in ran
    assert '8 export' in run_once(out, monkeypatch)
    assert '8 export' not in run_once(out, monkeypatch, ()) and run_once(out, monkeypatch, ()) == []


@pytest.mark.parametrize('there, said', [((), False), (('questions.md',), False), (('midi/',), False), (('midi/all.mid.part',), False), (('midi/all.mid',), True)])
def test_a_stop_says_that_the_music_files_are_of_an_earlier_run_only_where_there_are_any(tmp_path, monkeypatch, capsys, there, said):
    """the whole of run.py, its steps played"""
    ran = lambda cmd, **k: type('R', (), dict(returncode=0, stdout='', stderr=''))
    for n, more in enumerate(((), ('--answer', 'bar 1 S is C4'))):
        out = _piece(tmp_path / str(n)); run_once(out, monkeypatch, more); (out / 'out').mkdir(exist_ok=True); (out / 'out' / 'questions.md').write_text('THE PAGE')
        for f in there:
            p = out / 'out' / f; (p if f.endswith('/') else p.parent).mkdir(parents=True, exist_ok=True); p.exists() or p.write_text('x')
        monkeypatch.setattr(run, 'DRY', None); monkeypatch.setattr(run.subprocess, 'run', ran); capsys.readouterr()
        with pytest.raises(SystemExit) as e:
            run.main()
        told = capsys.readouterr().out; assert e.value.code == run.WAITING and 'THE PAGE' in told and 'Waiting for you' in told
        assert ('are of an earlier run: an answer given since then is not in them' in told) == said


def test_an_answer_that_says_yes_lets_the_run_pass_where_confirmed_had_no_record(tmp_path, monkeypatch):
    out = _piece(tmp_path); (out / 'answers.json').write_text(json.dumps(YES))
    run_once(out, monkeypatch, ())
    assert '8 export' in run_once(out, monkeypatch, ('--answer', 'yes'))


def test_a_dry_run_keeps_no_record_of_what_was_confirmed(tmp_path, monkeypatch):
    out = _piece(tmp_path)
    run_once(out, monkeypatch, ('--go', '--dry-run'))
    assert not (out / 'work' / kept.FILE).exists()


# ---- the engine and the rules a step ran with
AFTER = ['5 fuse', '5b percussion staves', '6 voices', '6b questions', '8 export', '8b list the bars that need review']


def versions(monkeypatch, audiveris='5.0', homr='1.0'):
    """run_once puts versions of its own in: these are put over them"""
    real = monkeypatch.setattr

    def put(where, name, *v, **k):
        real(where, name, *([lambda exe: audiveris] if name == 'audiveris_number' else [lambda exe: homr] if name == 'homr_number' else v), **k)
    return type('M', (), dict(setattr=staticmethod(put), delenv=monkeypatch.delenv))


def test_another_version_of_an_engine_reads_the_pages_again_with_that_engine_alone(tmp_path, monkeypatch):
    out = _piece(tmp_path); run_once(out, monkeypatch)
    assert run_once(out, versions(monkeypatch, homr='1.1')) == ['4 homr --force'] + AFTER
    assert run_once(out, versions(monkeypatch, homr='1.1', audiveris='5.1'))[0] == '3 audiveris --force'


def test_a_record_without_a_version_is_of_another_one(tmp_path, monkeypatch):
    out = _piece(tmp_path); run_once(out, monkeypatch)
    rec = json.loads((out / 'work' / 'steps.json').read_text())
    for k in ('audiveris', 'homr'):
        del rec[k]['engine']
    (out / 'work' / 'steps.json').write_text(json.dumps(rec))
    assert run_once(out, monkeypatch)[:2] == ['3 audiveris --force', '4 homr --force']
    assert run_once(out, monkeypatch) == []


def test_a_version_that_cannot_be_told_is_no_other_one_and_is_said(tmp_path, monkeypatch, capsys):
    out = _piece(tmp_path); run_once(out, monkeypatch); capsys.readouterr()
    assert run_once(out, versions(monkeypatch, homr=None)) == []
    assert 'the version of homr cannot be told' in capsys.readouterr().out
    assert run_once(out, monkeypatch) == []                       # the version it was read with is still on record
    assert run_once(out, versions(monkeypatch, homr='1.1'))[0] == '4 homr --force'


def test_read_with_a_version_not_told_is_read_again_once_it_is_told(tmp_path, monkeypatch):
    out = _piece(tmp_path); run_once(out, versions(monkeypatch, homr=None))
    assert json.loads((out / 'work' / 'steps.json').read_text())['homr']['engine'] == 'unknown'
    assert run_once(out, monkeypatch)[0] == '4 homr --force'


@pytest.mark.parametrize('switch', ['CSA_SKIP_RULES', 'CSA_USE_RULES'])
def test_the_switches_of_the_rules_count_for_the_steps_that_use_them(tmp_path, monkeypatch, switch):
    monkeypatch.delenv(switch, raising=False)
    out = _piece(tmp_path); run_once(out, monkeypatch)
    monkeypatch.setenv(switch, 'doubling')
    assert run_once(out, monkeypatch) == AFTER
    assert run_once(out, monkeypatch) == []
    monkeypatch.delenv(switch)
    assert run_once(out, monkeypatch) == AFTER


def test_the_versions_are_told_from_what_the_programs_say(monkeypatch):
    monkeypatch.setattr(tools, 'audiveris_version', lambda exe: 'Audiveris 5.11.0 (/A/x)'); monkeypatch.setattr(tools, 'homr_version', lambda exe: 'homr 0.7.1 (/h)')
    assert (tools.audiveris_number('x'), tools.homr_number('x')) == ('5.11.0', '0.7.1')
    for said in ('Audiveris at /A/x', 'Audiveris None (/A/x)', None):
        monkeypatch.setattr(tools, 'audiveris_version', lambda exe: said); assert tools.audiveris_number('x') is None
    for said in ('homr at /h', None):
        monkeypatch.setattr(tools, 'homr_version', lambda exe: said); assert tools.homr_number('x') is None


# ---- dev/engine_versions.py
RUN = '== run.py 2026-01-0{d} 10:00:00 pages 1\nexternal programs:\n  audiveris: {a}\n  homr: homr 0.7.1 (/h)\naudio: x\n'


@pytest.mark.parametrize('log, audiveris', [
    (RUN.format(d=1, a='Audiveris 5.11.0 (/A)') + RUN.format(d=2, a='Audiveris 5.11.0 (/A)'), '5.11.0'),
    (RUN.format(d=1, a='Audiveris 5.10.0 (/A)') + RUN.format(d=2, a='Audiveris 5.11.0 (/A)'), None),
    (RUN.format(d=1, a='Audiveris 5.11.0 (/A)') + RUN.format(d=2, a='missing'), None),
    ('audio: an older run\n' + RUN.format(d=1, a='Audiveris 5.11.0 (/A)'), None), ('', None)])
def test_the_version_in_the_log_is_put_in_only_where_every_run_names_the_same(tmp_path, log, audiveris):
    (tmp_path / 'work').mkdir(); f = tmp_path / 'work' / 'steps.json'; f.write_text(json.dumps(dict(fuse={}, audiveris=dict(code=0))))
    (tmp_path / 'run.log').write_text(log)
    before = f.read_text()
    assert engine_versions.fill(str(tmp_path)) == (({'audiveris': audiveris}, []) if audiveris else ({}, ['audiveris'])) and f.read_text() == before
    engine_versions.fill(str(tmp_path), write=True)
    assert json.loads(f.read_text())['audiveris'].get('engine') == audiveris


def test_a_folder_without_a_log_and_a_record_with_a_version_are_left(tmp_path):
    (tmp_path / 'work').mkdir(); f = tmp_path / 'work' / 'steps.json'
    f.write_text(json.dumps(dict(homr=dict(engine='0.6'), audiveris={})))
    assert engine_versions.fill(str(tmp_path), write=True) == ({}, ['audiveris'])
    (tmp_path / 'run.log').write_text(RUN.format(d=1, a='Audiveris 5.11.0 (/A)'))
    engine_versions.fill(str(tmp_path), write=True)
    assert {k: v.get('engine') for k, v in json.loads(f.read_text()).items()} == {'homr': '0.6', 'audiveris': '5.11.0'}
