"""dev/snapshot.py keeps the report and every file of the work folder as the steps wrote them, not made again afterwards"""
import argparse, json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(HERE, '..', 'dev'), os.path.join(HERE, '..', 'pipeline')]
import snapshot  # noqa: E402


def test_every_file_the_steps_leave_in_the_work_folder_is_kept(tmp_path):
    w = tmp_path / 'work'; w.mkdir(); (tmp_path / 'out').mkdir()
    for n in ('fused.json', 'questions.json', 'a_new_one.json', 'adopted.json', 'staves.json', 'page_info.json', 'pieces.json'):
        (w / n).write_text('{"systems": []}')
    (w / 'notes.txt').write_text('x'); (w / 'ocr').mkdir(); (tmp_path / 'out' / 'report.md').write_text(f'# Run report\n{tmp_path}/out\n')
    art = snapshot.collect(str(tmp_path), {}, [])
    assert sorted(art) == ['a_new_one.json', 'adopted.json', 'fused.json', 'out/report.md', 'questions.json', 'steps'] and art['out/report.md'] == ['# Run report', '<job>/out']       # what is only copied in is no result


def snap(tmp_path, monkeypatch, codes, **host):
    """make() with every step replaced by one that notes its call; codes: {step: exit code}"""
    j = tmp_path / 'no' / 'piece'; (j / 'work').mkdir(parents=True); (j / 'job.json').write_text('{"pdf": "x.pdf"}'); calls = []

    def run(cmd, **k):
        name = 'report' if cmd[1] == '-c' else os.path.basename(cmd[1])[:-3]; calls.append((name, cmd))
        if name == 'export':
            out = cmd[cmd.index('--out') + 1]; os.makedirs(out, exist_ok=True); open(os.path.join(out, 'export_report.json'), 'w').write('{"tempo_marks": {"6": 1, "21": 2, "1": 3}}')
        if name == 'report' and not codes.get(name):
            open(os.path.join(cmd[4], 'out', 'report.md'), 'w').write('the report\n')
        return subprocess.CompletedProcess(cmd, codes.get(name, 0), '', 'it failed')
    monkeypatch.setattr(snapshot.subprocess, 'run', run); rc = snapshot.make(argparse.Namespace(outdir=str(tmp_path / 'snap'), jobs=[str(j / 'job.json')], **dict(dict(host=None, model=None), **host)))
    return rc, calls, tmp_path / 'snap' / 'no__piece'


def test_the_report_is_written_last_by_the_function_of_run_py(tmp_path, monkeypatch):
    rc, calls, d = snap(tmp_path, monkeypatch, {}); name, cmd = calls[-1]; import run
    assert rc == 0 and name == 'report' and 'run.report(sys.argv[2])' in cmd[2] and os.path.samefile(cmd[3], os.path.join(HERE, '..', 'pipeline')) and callable(run.report) and [n for n, _ in calls].count('report') == 1
    assert json.loads((d / 'out__report.md.json').read_text()) == ['the report']


def test_a_report_that_fails_is_a_failed_step(tmp_path, monkeypatch, capsys):
    rc, _, d = snap(tmp_path, monkeypatch, {'report': 1})
    assert rc == 1 and "FAILED steps: ['report']" in capsys.readouterr().out and not (d / 'out__report.md.json').exists()


def test_a_list_keeps_the_order_it_was_written_in(tmp_path, monkeypatch):
    _, _, d = snap(tmp_path, monkeypatch, {}); assert list(json.loads((d / 'out__export_report.json').read_text())['tempo_marks']) == ['6', '21', '1']


def test_the_grace_check_runs_between_the_questions_and_the_export_as_without_a_model(tmp_path, monkeypatch):
    names = lambda calls: [n for n, _ in calls]; at = lambda calls: next(cmd for n, cmd in calls if n == 'grace_check')
    _, calls, _ = snap(tmp_path / 'a', monkeypatch, {}); n = names(calls); assert n[n.index('questions'):n.index('export') + 1] == ['questions', 'grace_check', 'export'] and at(calls)[-2:] == ['--without', 'no-model']
    _, calls, _ = snap(tmp_path / 'b', monkeypatch, {}, host='http://x', model='m'); assert names(calls) == n and at(calls)[-4:] == ['--host', 'http://x', '--grace-model', 'm'] and '--without' not in at(calls)


def test_the_steps_are_those_of_run_py_in_its_order():
    """what run.py runs without a model after the engines, but the note names and the lyric guide (docs/usage.zh-TW.md)"""
    text = open(os.path.join(HERE, '..', 'pipeline', 'run.py')).read(); text = text[text.index("ask = [py, os.path.join(HERE, 'questions.py')"):]
    order = [s for _, s, *_ in snapshot.STEPS if s and s not in ('fuse.py', 'percussion.py', 'voices.py')]; at = [text.index(f"'{s}')") for s in order]
    assert order == ['questions.py', 'grace_check.py', 'export.py', 'review.py', 'lyrics.py'] and at == sorted(at) and "'--without', 'no-model' if a.no_model" in text
