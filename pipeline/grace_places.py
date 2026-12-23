"""Where homr read a grace note on a sung staff, and which of these places nobody confirmed. Kept apart from
grace_check.py, which asks the local model, for the steps that never ask it (export.py)."""
from fractions import Fraction as F

import bars as BAR
import rules


def places(fused, roles):
    """the places of the sung staves where homr read a grace note -> (system index, system, staff index, staff, bar index,
    bar, homr's event, index of the adopted event it stands before)"""
    for si, s in enumerate(fused['systems']):
        for k, st in enumerate(s['staves']):
            if not roles or roles[si]['staves'][k]['role'] != 'voice':
                continue
            for c, b in enumerate(st['bars']):
                if b.get('unpitched'):
                    continue
                for h in BAR.reading(b, 'homr') or []:
                    if not h.get('grace') or not h.get('pos') or h['rest']:
                        continue
                    at = next((i for i, e in enumerate(BAR.adopted(b) or [])
                               if not e['rest'] and e['pitches'] and F(e['onset']) == F(h['onset'])), None)
                    if at is not None:
                        yield si, s, k, st, c, b, h, at


def left_open(si, s, k, c, b, h, at):
    """a place nobody confirmed. stands: both engines read a grace note there, so the rules keep it (grace-both)"""
    return dict(page=s['page'], system=si, staff=k, col=c, onset=str(h['onset']), stands=bool(BAR.adopted(b)[at].get('grace')))


def unconfirmed(fused, roles, state):
    """-> {'why', 'places'} where grace notes are not confirmed, None where each has an answer (or homr read none). For
    export.py, which may run without the grace check before it: state is bars.state"""
    if not rules.on('grace-seen'):
        return None
    gc = fused.get('grace_checks')
    if gc is None:
        gc = dict(without='stale' if state == 'stale' else 'not run',
                  unconfirmed=[left_open(si, s, k, c, b, h, at) for si, s, k, st, c, b, h, at in places(fused, roles)])
    return dict(why=gc['without'], places=gc['unconfirmed']) if gc.get('unconfirmed') else None
