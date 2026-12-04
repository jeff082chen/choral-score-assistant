"""Compatibility wrapper (v2.2): python3 scripts/check.py tiles job.json CHECK OUT.png [--state FLAGGED]"""
import os, subprocess, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.exit(subprocess.call([sys.executable, os.path.join(here, '..', 'check.py'), 'tiles', 'job.json'] + sys.argv[1:]))
