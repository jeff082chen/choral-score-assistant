"""Stage 1 (d): a step of run.py's table (run.IO) is skipped when its command, input and output are as when it last
ran; when a page image, an engine's reading or answers.json changes, the steps that read it run again, and an
engine whose input changed reads its pages again (--force)."""
import json, os, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'pipeline'))
sys.path.insert(0, HERE)
import export  # noqa: E402
from test_run_plan import _folder  # noqa: E402

FILES_TO_COME = export.files_to_come          # the program's own (conftest.py puts another in its place for pieces without notes)

# what each step writes in this play of it (its real output is not needed: only that it changes with its input)
WRITES = {'1 render': ['work/page_info.json', 'work/pages/p-001.png'], '2 staves': ['work/staves.json'],
          '3 audiveris': ['work/omr/audiveris/p-001/a.mxl'], '3b audiveris on the straightened pages': ['work/omr/audiveris-rect/p-001/a.mxl'],
          '4 homr': ['work/omr/homr/p-001/a.musicxml', 'work/omr/homr/p-001/run.log'], '5 fuse': ['work/fused.json'], '5b percussion staves': ['work/percussion.json'],
          '5c homr on the systems with notes past the end of a bar': ['work/omr/homr-again/status.json'],
          '6 voices': ['work/voices.json'], '6b questions': ['work/questions.json', 'out/questions.md'],
          '8 export': ['out/export_report.json', 'out/midi/all.mid', 'out/score.musicxml'], '8b list the bars that need review': ['out/review/review.json']}


def run_once(out, monkeypatch, args=('--go',), codes=None):
    """runs run.py in out with every step played: a step writes its outputs from what it reads -> [steps run]"""
    import run, urllib.request
    ran = []

    key_of = {'1 render': 'render', '2 staves': 'staves', '3 audiveris': 'audiveris', '4 homr': 'homr', '5 fuse': 'fuse',
              '5c homr on the systems with notes past the end of a bar': 'homr-again',
              '5b percussion staves': 'percussion', '6 voices': 'voices', '6b questions': 'questions', '8 export': 'export',
              '8b list the bars that need review': 'review'}

    def dry(name, cmd, env, ok_codes):
        ran.append(name + (' --force' if '--force' in cmd else ''))
        src = run.digest(run.IO[key_of[name]][0]) + json.dumps(cmd[2:]) if name in key_of else ''
        for rel in WRITES.get(name, []):
            p = out / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            if rel == 'work/pages/p-001.png' and p.exists():
                continue                        # render.py keeps a page it rendered from the same PDF
            # each output follows from what the step read, as a real step's does; fused and voices keep their shape
            base = dict(systems=[]) if rel == 'work/fused.json' else dict(voices=['S'], systems=[]) if rel == 'work/voices.json' else {}
            said = dict(base, src=src)
            p.write_text(json.dumps([dict(kind='names', page=1, src=src)] if rel == 'work/questions.json' else said))
        return (codes or {}).get(name, 0)
    monkeypatch.setattr(run, 'DRY', dry)
    monkeypatch.setattr(run, 'RECORD', True)
    monkeypatch.setattr(urllib.request, 'urlopen', lambda *x, **k: (_ for _ in ()).throw(OSError('no server')))
    monkeypatch.setattr(run.shutil, 'which', lambda name: None)
    monkeypatch.delenv('CSA_HOMR', raising=False)
    import tools
    monkeypatch.setattr(tools, 'audiveris_number', lambda exe: '5.0')
    monkeypatch.setattr(tools, 'homr_number', lambda exe: '1.0')
    monkeypatch.setattr(tools, 'block', lambda model=None, *rest: f'external programs:\n  ollama model: {model}\n')
    monkeypatch.setattr(sys, 'argv', ['run.py', str(out / 'score.pdf'), str(out), '--pages', '1'] + list(args))
    try:
        run.main()
    except SystemExit:
        pass
    return [x for x in ran if x[:1].isdigit() and not x.startswith(('7', '9', '10', '11'))]      # the steps of the table


def _piece(tmp):
    out = tmp / 'piece'
    _folder(out, {})
    (out / 'score.pdf').write_bytes(b'%PDF')
    (out / 'job.json').write_text('{"pdf": "score.pdf"}')
    return out


ALL = ['1 render', '2 staves', '3 audiveris', '4 homr', '5 fuse', '5b percussion staves', '6 voices', '6b questions',
       '8 export', '8b list the bars that need review']


def test_a_second_run_with_nothing_changed_skips_every_step_of_the_table(tmp_path, monkeypatch):
    out = _piece(tmp_path)
    assert run_once(out, monkeypatch) == ALL
    assert run_once(out, monkeypatch) == []
    assert set(json.load(open(out / 'work' / 'steps.json'))) == {'render', 'staves', 'audiveris', 'homr', 'fuse', 'percussion',
                                                                 'voices', 'questions', 'export', 'review'}


def test_a_system_with_notes_past_the_end_of_a_bar_is_read_once_more_and_fused_again(tmp_path, monkeypatch):
    import reread
    out = _piece(tmp_path); again = ['5c homr on the systems with notes past the end of a bar', '5 fuse once more']
    monkeypatch.setattr(reread, 'wanted', lambda systems: [1]); assert run_once(out, monkeypatch) == ALL[:5] + again + ALL[5:]
    assert run_once(out, monkeypatch) == []
    monkeypatch.setenv('CSA_SKIP_RULES', 'read-again'); import rules; monkeypatch.setattr(rules, 'SKIP', {'read-again'}); assert again[0] not in run_once(out, monkeypatch, ('--go', '--lang', 'deu'))


def test_a_changed_page_image_runs_again_what_reads_it_and_the_engines_read_anew(tmp_path, monkeypatch):
    out = _piece(tmp_path)
    run_once(out, monkeypatch)
    (out / 'work' / 'pages' / 'p-001.png').write_text('another image')
    assert run_once(out, monkeypatch) == ['1 render', '2 staves', '3 audiveris --force', '4 homr --force', '5 fuse',
                                          '5b percussion staves', '6 voices', '6b questions', '8 export',
                                          '8b list the bars that need review']


def test_a_changed_engine_reading_runs_again_what_reads_it_but_not_the_engine(tmp_path, monkeypatch):
    out = _piece(tmp_path)
    run_once(out, monkeypatch)
    (out / 'work' / 'omr' / 'homr' / 'p-001' / 'a.musicxml').write_text('read on another machine')
    assert run_once(out, monkeypatch) == ['5 fuse', '5b percussion staves', '6 voices', '6b questions', '8 export',
                                          '8b list the bars that need review']


def test_a_changed_answer_runs_again_from_the_fusion_on(tmp_path, monkeypatch):
    out = _piece(tmp_path)
    run_once(out, monkeypatch)
    (out / 'answers.json').write_text(json.dumps(dict(systems={'p1.s0': dict(staves=['S'])})))
    assert run_once(out, monkeypatch) == ['5 fuse', '5b percussion staves', '6 voices', '6b questions', '8 export',
                                          '8b list the bars that need review']


def test_a_step_whose_output_was_changed_by_another_runs_again(tmp_path, monkeypatch):
    """grace_check.py rewrites fused.json: the next run fuses again, as it always did"""
    out = _piece(tmp_path)
    run_once(out, monkeypatch)
    f = json.load(open(out / 'work' / 'fused.json')); f['arbitrated'] = True
    (out / 'work' / 'fused.json').write_text(json.dumps(f))
    assert run_once(out, monkeypatch)[0] == '5 fuse'


def test_other_options_change_the_steps_they_reach_and_how_many_pages_at_once_none(tmp_path, monkeypatch):
    out = _piece(tmp_path)
    run_once(out, monkeypatch)
    assert run_once(out, monkeypatch, ('--go', '--jobs', '4')) == []
    assert run_once(out, monkeypatch, ('--go', '--jobs', '4', '--tempo', '80')) == ['8 export']
    assert run_once(out, monkeypatch, ('--go', '--lang', 'deu')) == ['5 fuse', '5b percussion staves', '6 voices', '6b questions', '8 export',
                                                                       '8b list the bars that need review']


def test_a_failed_step_keeps_no_record_and_runs_again(tmp_path, monkeypatch):
    import run
    out = _piece(tmp_path)
    real = run.subprocess.run
    run_once(out, monkeypatch)
    rec = json.load(open(out / 'work' / 'steps.json')); del rec['voices']
    (out / 'work' / 'steps.json').write_text(json.dumps(rec))
    assert run_once(out, monkeypatch)[0] == '6 voices'
    assert run.subprocess.run is real


def test_which_homr_counts_for_homr_alone(tmp_path, monkeypatch):
    out = _piece(tmp_path)
    run_once(out, monkeypatch)
    assert run_once(out, monkeypatch, ('--go', '--homr', '/other/homr')) == ['4 homr --force', '5 fuse', '5b percussion staves',
                                                                         '6 voices', '6b questions', '8 export',
                                                                         '8b list the bars that need review']


def _code_copy(tmp_path, monkeypatch):
    import glob, shutil, run
    code = tmp_path / 'code'; code.mkdir()
    for f in glob.glob(os.path.join(os.path.dirname(run.__file__), '*.py')):
        shutil.copy(f, code)
    monkeypatch.setattr(run, 'CODE_DIR', str(code))
    return code


def _change(code, module):
    with open(code / module, 'a') as f:
        f.write('\n# changed\n')


def test_other_code_runs_again_the_steps_whose_scripts_use_it(tmp_path, monkeypatch):
    """voices.py is imported by fuse.py: fusion and voices run again, and what reads their output; not the engines"""
    code = _code_copy(tmp_path, monkeypatch)
    out = _piece(tmp_path)
    run_once(out, monkeypatch)
    assert run_once(out, monkeypatch) == []
    _change(code, 'voices.py')
    ran = run_once(out, monkeypatch)
    assert ran == ['5 fuse', '6 voices']          # fuse wrote the same here, so percussion is not reached by it
    assert not [x for x in ran if x.startswith(('1 ', '2 ', '3 ', '4 '))]


def test_other_engine_code_reads_the_pages_again(tmp_path, monkeypatch):
    code = _code_copy(tmp_path, monkeypatch)
    out = _piece(tmp_path)
    run_once(out, monkeypatch)
    _change(code, 'omr.py')
    ran = run_once(out, monkeypatch)
    assert ran[:3] == ['3 audiveris --force', '4 homr --force', '5 fuse']
    assert '1 render' not in ran and '2 staves' not in ran


def test_code_shared_by_every_step_runs_every_step_again(tmp_path, monkeypatch):
    code = _code_copy(tmp_path, monkeypatch)
    out = _piece(tmp_path)
    run_once(out, monkeypatch)
    _change(code, 'jsonio.py')
    assert run_once(out, monkeypatch) == ['1 render', '2 staves', '3 audiveris --force', '4 homr --force', '5 fuse',
                                          '5b percussion staves', '6 voices', '6b questions', '8 export',
                                          '8b list the bars that need review']


def test_every_pipeline_script_a_module_starts_is_named_in_launches():
    """code_of follows imports; a script started as a program (sys.executable, os.path.join(HERE, 'x.py')) is not
    an import, so it must be in run.LAUNCHES"""
    import re, run
    here = os.path.dirname(run.__file__)
    have = {f[:-3] for f in os.listdir(here) if f.endswith('.py')}
    found = {}
    for f in sorted(os.listdir(here)):
        if f.endswith('.py') and f != 'run.py':      # run.py starts every step; the steps are what is hashed
            started = sorted(set(re.findall(r"""['"](\w+)\.py['"]""", open(os.path.join(here, f)).read())) & have - {f[:-3]})
            if started:
                found[f[:-3]] = started
    assert found == run.LAUNCHES


def test_the_pipeline_holds_only_code():
    """the code hash covers .py files only: a data file read by a module (a table, a word list) would have to be
    hashed too"""
    import run
    here = os.path.dirname(run.__file__)
    assert {f for f in os.listdir(here) if not f.endswith('.py') and not f.startswith('.')} <= {'README.md', '__pycache__'}


def test_the_score_export_writes_is_one_of_its_outputs(tmp_path, monkeypatch):
    out = _piece(tmp_path)
    run_once(out, monkeypatch)
    (out / 'out' / 'score.musicxml').unlink()
    assert run_once(out, monkeypatch) == ['8 export']


def test_an_engine_whose_output_folder_is_gone_runs_as_usual(tmp_path, monkeypatch):
    import shutil
    out = _piece(tmp_path)
    run_once(out, monkeypatch)
    shutil.rmtree(out / 'work' / 'omr' / 'homr')
    assert run_once(out, monkeypatch)[0] == '4 homr'          # without --force: it reads what it lacks


def test_an_engine_that_lacks_a_file_it_had_runs_as_usual(tmp_path, monkeypatch):
    out = _piece(tmp_path)
    run_once(out, monkeypatch)
    (out / 'work' / 'omr' / 'homr' / 'p-001' / 'a.musicxml').unlink()
    assert run_once(out, monkeypatch)[0] == '4 homr'


def test_an_engine_that_could_not_read_a_page_tries_again(tmp_path, monkeypatch):
    out = _piece(tmp_path)
    run_once(out, monkeypatch, codes={'4 homr': 1})
    assert run_once(out, monkeypatch)[0] == '4 homr'
    assert run_once(out, monkeypatch) == []


def test_a_dry_run_does_not_stop_a_later_run_in_the_same_process_from_keeping_its_records(tmp_path, monkeypatch):
    import run
    out = _piece(tmp_path)
    run_once(out, monkeypatch, ('--go', '--dry-run'))
    assert not (out / 'work' / 'steps.json').exists()
    run_once(out, monkeypatch)
    assert (out / 'work' / 'steps.json').exists() and run.KEEP


def test_every_run_adds_the_external_programs_to_run_log_and_a_dry_run_writes_none(tmp_path, monkeypatch):
    out = _piece(tmp_path)
    run_once(out, monkeypatch, ('--go', '--no-model'))
    log = (out / 'run.log').read_text()
    assert log.startswith('== run.py ') and 'pages 1\nexternal programs:\n  ollama model: None\n' in log
    run_once(out, monkeypatch, ('--go', '--dry-run'))
    assert (out / 'run.log').read_text() == log                             # a dry run writes none
    run_once(out, monkeypatch, ('--go',))
    assert (out / 'run.log').read_text().startswith(log) and (out / 'run.log').read_text().count('external programs:') == 2
    assert 'ollama model: qwen3.8:27b-q4_K_M' in (out / 'run.log').read_text()


def test_a_step_of_the_table_that_runs_no_pipeline_script_is_an_error():
    import pytest, run
    with pytest.raises(ValueError):
        run.code_digest(['python', '-c', 'print(1)'])
    with pytest.raises(ValueError):
        run.code_digest(['python', '/elsewhere/not_in_the_pipeline.py'])


def test_a_changed_run_log_runs_nothing_again(tmp_path, monkeypatch):
    """run.log records how an engine ran; no step reads it"""
    out = _piece(tmp_path)
    run_once(out, monkeypatch)
    (out / 'work' / 'omr' / 'homr' / 'p-001' / 'run.log').write_text('another run, another time')
    assert run_once(out, monkeypatch) == []
    (out / 'work' / 'omr' / 'homr' / 'p-001' / 'run.log').unlink()
    assert run_once(out, monkeypatch) == []


def test_no_module_of_the_pipeline_reads_a_log():
    """the hashes leave .log files out; a module that read one would make it an input. The only .log the pipeline
    names is omr.py's run.log (Audiveris names its own), opened for writing"""
    import re, run
    here = os.path.dirname(run.__file__)
    named, opened = set(), []
    for f in sorted(os.listdir(here)):
        if f.endswith('.py'):
            src = open(os.path.join(here, f)).read()
            named |= {(f, x) for x in re.findall(r"""([\w-]+\.log)\b""", src)}
            opened += [(f, m.group(0)) for m in re.finditer(r"open\(([^()]|\([^()]*\))*\)", src) if '.log' in m.group(0)]
    assert {x for _, x in named} == {'run.log'} and {f for f, _ in named} == {'omr.py', 'run.py', 'kept.py', 'tools.py', 'ocr.py'}   # kept.py adds what it could not work out; run.py also writes one (the programs' versions); tools.py, ocr.py: their docstrings
    assert opened and all(re.search(r""", ['"][wa]['"]\)$""", o) for _, o in opened), opened


def test_export_that_made_no_audio_it_was_asked_for_runs_again_the_next_time(tmp_path, monkeypatch):
    """the program or sound font it lacked may be there now; an export that made its audio is skipped as before"""
    import run
    out = _piece(tmp_path)
    run_once(out, monkeypatch, codes={'8 export': run.NO_AUDIO})
    assert run_once(out, monkeypatch) == ['8 export']
    assert run_once(out, monkeypatch) == []


def test_the_run_ends_with_no_audio_where_export_made_none_and_run_log_says_why(tmp_path, monkeypatch, capsys):
    import pytest, run
    monkeypatch.setattr(run, 'report', lambda out, text=None: 'not made: fluidsynth not found')
    with pytest.raises(SystemExit) as e:
        run.finish(str(tmp_path), run.NO_AUDIO)
    assert e.value.code == run.NO_AUDIO and 'AUDIO NOT MADE: not made: fluidsynth not found' in capsys.readouterr().err
    monkeypatch.setattr(run, 'report', lambda out, text=None: 'not asked for (--no-audio)')
    run.finish(str(tmp_path), 0)                                            # no exit: the run ends as usual
    assert (tmp_path / 'run.log').read_text() == ('audio: not made: fluidsynth not found\ntext: read\n'
                                                  'audio: not asked for (--no-audio)\ntext: read\n')


def test_run_and_export_give_no_audio_the_same_code():
    import run, export
    assert run.NO_AUDIO == export.NO_AUDIO and run.NO_AUDIO not in (0, 1, run.WAITING)


def test_the_run_ends_with_no_text_or_with_neither_where_a_language_pack_is_missing(tmp_path, monkeypatch, capsys):
    import pytest, run
    seen = []
    monkeypatch.setattr(run, 'report', lambda out, text=None: seen.append(text) or 'not asked for (--no-audio)')
    with pytest.raises(SystemExit) as e:
        run.finish(str(tmp_path), 0, 'not read: tesseract has no language pack chi_tra')
    assert e.value.code == run.NO_TEXT and seen == ['not read: tesseract has no language pack chi_tra']
    assert 'TEXT NOT READ: not read: tesseract has no language pack chi_tra' in capsys.readouterr().err
    with pytest.raises(SystemExit) as e:
        run.finish(str(tmp_path), run.NO_AUDIO, 'not read: tesseract has no language pack chi_tra')
    assert e.value.code == run.NO_AUDIO_NO_TEXT
    assert (tmp_path / 'run.log').read_text().count('text: not read: tesseract has no language pack chi_tra\n') == 2
    assert len({0, 1, run.WAITING, run.NO_AUDIO, run.NO_TEXT, run.NO_AUDIO_NO_TEXT}) == 6


def test_a_step_that_read_no_text_for_want_of_a_language_pack_runs_again_once_it_is_there(tmp_path, monkeypatch):
    import ocr
    out = _piece(tmp_path)
    monkeypatch.setattr(ocr, 'lacking', lambda lang: ['eng'])
    run_once(out, monkeypatch)
    assert run_once(out, monkeypatch) == []                  # still lacking: nothing changed
    monkeypatch.setattr(ocr, 'lacking', lambda lang: [])
    assert run_once(out, monkeypatch)[:3] == ['5 fuse', '5b percussion staves', '6 voices']
    assert run_once(out, monkeypatch) == []


def test_what_is_kept_goes_by_the_voices_without_pitch_named_in_the_run(tmp_path, monkeypatch):
    """--unpitched changes which files a voice has: the list of files kept with the reading must go by it as the export does"""
    import kept
    seen, check = [], kept.check; monkeypatch.setattr(kept, 'check', lambda *a, **k: seen.append(k.get('unpitched')) or check(*a, **k))
    run_once(_piece(tmp_path), monkeypatch, ('--go', '--unpitched', 'S'))
    assert seen == ['S']


@pytest.mark.parametrize('error', [KeyError('no such'), AssertionError(), RecursionError('deep'), SystemExit('no notes')])
def test_a_list_of_files_that_cannot_be_made_does_not_stop_the_run(tmp_path, monkeypatch, capsys, error):
    """which files are to come is only told to the user: where it cannot be worked out the run goes on to its end, and what failed is in run.log"""
    out = _piece(tmp_path); monkeypatch.setattr(export, 'build', lambda *a, **k: (_ for _ in ()).throw(error)); monkeypatch.setattr(export, 'files_to_come', FILES_TO_COME)
    assert run_once(out, monkeypatch) == ALL; kept_ = json.load(open(out / 'work' / 'kept.json')); assert kept_['passed'] and kept_['reading']['files'] is None
    said = capsys.readouterr().err; log = (out / 'run.log').read_text(); known = isinstance(error, SystemExit)          # said by main itself when the files are made
    assert (f'({type(error).__name__}: {error}). The run goes on.' in said) != known and (f'{type(error).__name__}' in log and 'Traceback' in log) != known
    before = log; run_once(out, monkeypatch, ('--go', '--dry-run')); assert (out / 'run.log').read_text() == before          # a dry run writes nothing
