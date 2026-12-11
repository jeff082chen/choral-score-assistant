"""The rules of fuse.py, readings.py and corrections.py by name, so that each can be left out and what it is worth
can be measured (dev/ablate.py):

    CSA_SKIP_RULES=doubling,undot python pipeline/fuse.py JOB.json --out /tmp/without.json

A rule that changes no bar of any score we can check is a rule to take out."""
import os

RULES = {}

SKIP = {x for x in os.environ.get('CSA_SKIP_RULES', '').split(',') if x}


def on(name):
    """is the rule in use? (every name asked for must be listed in RULES)"""
    assert name in RULES, name
    return name not in SKIP


assert SKIP <= set(RULES) or not RULES, sorted(SKIP - set(RULES))
