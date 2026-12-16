"""pipeline/common.py: the job loader."""
import json, os, subprocess, sys

PIPE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'pipeline')


def test_a_job_without_a_pdf_is_refused_with_a_message(tmp_path):
    (tmp_path / 'job.json').write_text(json.dumps(dict(work='work')))
    r = subprocess.run([sys.executable, os.path.join(PIPE, 'render.py'), str(tmp_path / 'job.json')], capture_output=True, text=True)
    assert r.returncode == 2
    assert '"pdf" is required' in r.stderr and 'Traceback' not in r.stderr


def test_a_job_with_a_pdf_is_loaded_with_its_paths_made_whole(tmp_path):
    sys.path.insert(0, PIPE)
    from common import load_job
    (tmp_path / 'job.json').write_text(json.dumps(dict(pdf='score.pdf', work='work')))
    job = load_job(str(tmp_path / 'job.json'))
    assert job['pdf'] == str(tmp_path / 'score.pdf') and job['work'] == str(tmp_path / 'work')
    assert os.path.isdir(job['work'])
