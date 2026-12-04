"""3.0 test helpers: a job folder with a confirmed generation plan (stage 1 done), so exporter tests exercise the
release controller the way a real run does. The plan is written directly (plan.py confirm needs a complete
inventory, which tests of the inventory itself cover)."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get('CSA_SCRIPTS') or os.path.join(HERE, '..', 'scripts'))
try:
    import plan as PL
except ImportError:          # fail-first runs against 2.3.0, which has no plan: tests then fail on behaviour
    PL = None


def write_plan(root, deliverables=None, state='GOAL_CONFIRMED', work='work'):
    """deliverables: list of kinds or dicts; default every kind, all parts, all bars, final"""
    if PL is None:
        return None
    ds = deliverables or [dict(kind=k, release='final') for k in PL.KINDS] + \
        [dict(kind=k, release='checked', id=f'{k}-checked') for k in PL.KINDS]
    answers = dict(deliverables=ds, parts='all', measures='all')
    pl = PL.new_plan()
    pl['answers'] = answers
    pl['deliverables'] = PL.deliverables_from(answers)
    pl['state'] = state
    pl['confirmed'] = dict(by='test', at='now', sha=PL.frozen_sha(pl))
    d = os.path.join(str(root), work)
    os.makedirs(d, exist_ok=True)
    json.dump(pl, open(os.path.join(d, 'deliverables.json'), 'w'), indent=1)
    return pl


def ensure_job(root, **extra):
    """root/job.json (if absent) + a confirmed plan (if absent)"""
    jp = os.path.join(str(root), 'job.json')
    if not os.path.exists(jp):
        job = dict(pdf='x.pdf', **extra)
        json.dump(job, open(jp, 'w'))
    if not os.path.exists(os.path.join(str(root), 'work', 'deliverables.json')):
        write_plan(root)
    return jp
