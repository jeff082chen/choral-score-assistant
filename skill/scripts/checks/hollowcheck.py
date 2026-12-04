"""Compatibility wrapper (v2.2): the check now lives in checks/pagechecks.py with the unified report.
Run from the job folder: python3 scripts/checks/hollowcheck.py  ==  python3 scripts/check.py run job.json --checks hollowcheck"""
import os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.exit(subprocess.call([sys.executable, os.path.join(here, '..', 'check.py'), 'run', 'job.json', '--checks', 'hollowcheck']
                         + [a for a in sys.argv[1:] if a.startswith('--')]))
