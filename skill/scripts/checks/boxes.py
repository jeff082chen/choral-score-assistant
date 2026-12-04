"""Compatibility wrapper (v2.2): boxes are a PROPOSAL now (work/checks/boxes.json), applied through score.save:
python3 scripts/check.py boxes job.json [--apply]   (2.1 wrote work/score.json with json.dump, no revision)"""
import os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.exit(subprocess.call([sys.executable, os.path.join(here, '..', 'check.py'), 'boxes', 'job.json'] + sys.argv[1:]))
