"""CHECKED level (3.0, P0-03): risk-based review plus a FIXED-SIZE simple random sample without replacement from a
FROZEN finite population of low-risk units, with an exact hypergeometric bound. references/sampling.md.

Estimand, per part (no joint statement over parts): the number K of units in the frozen population of N low-risk
(part, measure) units that hold at least one substantive error - a difference from the print that changes what the
requested output says (a pitch, accidental, rhythm, tie, voice or rest). A reviewer compares each sampled unit with
the print and records the outcome; k = units recorded as erroneous. The one-sided (1 - alpha) upper confidence
bound K_U is the largest K in [k, N - (n - k)] with P_K(X <= k) > alpha, X ~ Hypergeometric(N, K, n) (the set of
K a level-alpha test does not reject; P_K(X <= k) decreases in K). The sampled errors are corrected, so the
remaining unreviewed units hold at most K_U - k errors: their rate is bounded by (K_U - k) / (N - n).

The plan is FIXED before any unit is looked at: n is the smallest size whose bound meets the target when k = 0.
Acceptance: bound on the remaining rate <= target. There is NO top-up: a plan that finds errors and misses the
target is rejected (review the part fully for FINAL). The bound assumes the reviewer recognises every error of the
definition in a sampled unit; it is not a probability that the score is right.

A plan freezes: policy version, source/content revision, scope, the population ids and per-unit content hashes,
the risk units, N, n, alpha, target, seed and the drawn ids. A later change to an unsampled population unit, to
the population itself (bars or parts added or removed) or to the scope voids the plan. Corrections of sampled units
are expected; an unsampled unit's change is not.
"""
import json, os, random, sys
sys.path.insert(0, os.path.dirname(__file__))
import qa

PLAN_SCHEMA = 'csa-sample-plan/3'
DEFAULT_TARGET = 0.15
DEFAULT_ALPHA = 0.05


# ----------------------------------------------------------------------------- exact bounds
def hyper_cdf(k, N, K, n):
    from scipy.stats import hypergeom
    return float(hypergeom.cdf(k, N, K, n))


def upper_K(k, N, n, alpha=DEFAULT_ALPHA):
    """largest K in [k, N-(n-k)] with P_K(X <= k) > alpha (exact hypergeometric inversion). n = 0 -> N."""
    if n <= 0:
        return N
    if not 0 <= k <= n <= N:
        raise ValueError('need 0 <= k <= n <= N')
    lo, hi = k, N - (n - k)
    if hyper_cdf(k, N, hi, n) > alpha:
        return hi
    # P_K(X<=k) is non-increasing in K: binary search for the last K above alpha
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if hyper_cdf(k, N, mid, n) > alpha:
            lo = mid
        else:
            hi = mid - 1
    return lo


def remaining_bound(k, N, n, alpha=DEFAULT_ALPHA):
    """upper bound on the error RATE among the N - n units nobody compared (sampled errors corrected); None when
    nothing remains unreviewed (n = N)"""
    if n >= N:
        return None
    return max(0.0, min(1.0, (upper_K(k, N, n, alpha) - k) / (N - n)))


def plan_size(N, target=DEFAULT_TARGET, alpha=DEFAULT_ALPHA):
    """smallest n whose bound meets the target if the sample is clean (k = 0); N if none does"""
    for n in range(0, N + 1):
        b = remaining_bound(0, N, n, alpha)
        if b is None or b <= target:
            return n
    return N


# ----------------------------------------------------------------------------- population
def units_of(sc, sel, mrange):
    out = {}
    for e in sc['events']:
        if e['part'] not in sel or (mrange and not mrange[0] <= e['measure'] <= mrange[1]):
            continue
        out.setdefault((e['part'], e['measure']), []).append(e)
    return out


def unit_hash(sc, evs):
    return qa.sha(sorted((e['id'], qa.content_hash(sc, e, 'rhythm'),
                          None if e['rest'] else qa.content_hash(sc, e, 'pitch')) for e in evs))


def ukey(u):
    return f'{u[0]}|{u[1]}'


def unkey(k):
    p, m = k.rsplit('|', 1)
    return (p, int(m))


def risk_units(sc, sel, mrange, check_dir=None, order=None, ranges=None):
    """bars that are reviewed in full even in a checked copy: validator errors/warnings/risks and every
    must-resolve page-check flag (open or resolved). 3.0: no class is exempted for accompaniment parts - the 2.3
    exemption of piano chords / several voices was never measured (P0-03), so it is withdrawn."""
    from validate import validate
    out = {}
    for d in validate(sc, sel, mrange, ranges, order=order):
        if d['severity'] not in ('risk', 'warning', 'error'):
            continue
        part, m = d.get('part'), d.get('measure')
        if (part is None or m is None) and d.get('event'):
            e = next((x for x in sc['events'] if x['id'] == d['event']), None)
            if e:
                part, m = e['part'], e['measure']
        if part in sel and m is not None:
            out.setdefault((part, m), []).append(d['code'])
    if check_dir and os.path.isdir(check_dir):
        for fn in sorted(os.listdir(check_dir)):
            if not fn.endswith('.json') or fn.startswith(('sample', 'resolutions', 'sweep_index', 'boxes')):
                continue
            try:
                rep = json.load(open(os.path.join(check_dir, fn)))
            except ValueError:
                continue
            for it in rep.get('items', []) if isinstance(rep, dict) else []:
                if it.get('state') in ('FLAGGED', 'SKIPPED', 'UNAVAILABLE', 'ERROR') and it.get('must_resolve', True) \
                        and it.get('part') in sel and it.get('measure') is not None:
                    out.setdefault((it['part'], it['measure']), []).append(f"{rep.get('check_id', fn[:-5])}:{it.get('kind', it['state'])}")
    if mrange:
        out = {u: r for u, r in out.items() if mrange[0] <= u[1] <= mrange[1]}
    return out


def _paths(check_dir):
    return os.path.join(check_dir, 'sample_plan.json'), os.path.join(check_dir, 'sample_results.json')


def load(check_dir):
    pp, rp = _paths(check_dir or '.')
    plan = json.load(open(pp)) if os.path.exists(pp) else None
    res = json.load(open(rp)) if os.path.exists(rp) else {}
    if plan is not None and plan.get('schema') != PLAN_SCHEMA:
        plan = None                       # a 2.3 sample.json / unknown schema is not a 3.0 plan
    return plan, res


def create_plan(sc, sel, mrange, check_dir, target=DEFAULT_TARGET, alpha=DEFAULT_ALPHA, order=None, ranges=None,
                reason=None):
    """freeze the population and draw the fixed-size sample. An existing plan is never silently replaced: a new
    plan needs a reason and the old one stays in plan.history (both are reported in every manifest)."""
    from score import content_revision
    from common import write_json_atomic
    pp, _ = _paths(check_dir)
    old, _ = load(check_dir)
    if old and not reason:
        raise ValueError('a sample plan exists; a new one needs --reason (it is recorded, and the old plan stays in '
                         'the history that every CHECKED manifest reports)')
    units = units_of(sc, sel, mrange)
    risk = risk_units(sc, sel, mrange, check_dir, order, ranges)
    rev = content_revision(sc)
    history = (old or {}).get('history', []) + ([dict(old, history=None, replaced_because=reason)] if old else [])
    parts = {}
    rng = random.Random(f'{rev}|{len(history)}|{",".join(sorted(sel))}')
    for pid in sorted(sel):
        pop = sorted((u for u in units if u[0] == pid and u not in risk), key=lambda u: u[1])
        N = len(pop)
        n = plan_size(N, target, alpha)
        drawn = sorted(rng.sample(pop, n), key=lambda u: u[1]) if n else []
        parts[pid] = dict(N=N, n=n, population={ukey(u): unit_hash(sc, units[u]) for u in pop},
                          risk=sorted(ukey(u) for u in units if u[0] == pid and u in risk),
                          drawn=[ukey(u) for u in drawn])
    plan = dict(schema=PLAN_SCHEMA, policy=qa.POLICY_VERSION, created=qa.now(), revision=rev,
                scope=dict(parts=sorted(sel), measures=list(mrange) if mrange else 'all'), alpha=alpha, target=target,
                method='fixed-size SRSWOR, exact hypergeometric upper bound, no top-up', parts=parts, history=history)
    os.makedirs(check_dir, exist_ok=True)
    write_json_atomic(pp, plan, indent=1)
    return plan


def record_result(check_dir, unit, outcome, evidence, reviewer, errors=None, corrected=None, job_root=None):
    """outcome 'correct' | 'error' for one DRAWN unit, with the evidence compared (an image or the user); errors =
    [{"aspect": "pitch|rhythm|...", "what": "..."}]; a recorded outcome is kept even after the unit is corrected"""
    from common import write_json_atomic
    plan, res = load(check_dir)
    if plan is None:
        raise ValueError('no 3.0 sample plan: check.py sample --plan first')
    if not any(unit in p['drawn'] for p in plan['parts'].values()):
        raise ValueError(f'{unit} was not drawn by the plan - only drawn units get a sample result')
    if outcome not in ('correct', 'error'):
        raise ValueError('outcome: correct | error')
    if outcome == 'error' and not errors:
        raise ValueError('an error outcome lists the errors found')
    ok, why = qa.evidence_ok(job_root, evidence)
    if not ok:
        raise ValueError(why)
    res[unit] = dict(outcome=outcome, errors=errors or [], corrected=corrected, evidence=evidence, reviewer=reviewer,
                     at=qa.now(), plan_created=plan['created'])
    write_json_atomic(_paths(check_dir)[1], res, indent=1)
    return res[unit]


def state(sc, sel, mrange, check_dir, order=None, ranges=None, job_root=None):
    """-> dict(required units, blockers, summary) for the gate"""
    plan, res = load(check_dir)
    units = units_of(sc, sel, mrange)
    risk_now = risk_units(sc, sel, mrange, check_dir, order, ranges)
    bl = []
    if plan is None:
        return dict(required=set(units), blockers=[dict(code='E_SAMPLE_MISSING', message='checked level: no 3.0 sample '
                    'plan (check.py sample --plan after the check flags are worked)')], summary=None)
    if plan['scope']['parts'] != sorted(sel) and not set(sel) <= set(plan['scope']['parts']):
        bl.append(dict(code='E_SAMPLE_SCOPE', message=f'plan covers parts {plan["scope"]["parts"]}, delivery {sorted(sel)}'))
    pm = plan['scope']['measures']
    if (pm == 'all') != (mrange is None) or (pm != 'all' and list(mrange) != pm):
        bl.append(dict(code='E_SAMPLE_SCOPE', message=f'plan covers bars {pm}, delivery {list(mrange) if mrange else "all"}'))
    required, summary = set(), dict(method=plan['method'], alpha=plan['alpha'], target=plan['target'],
                                    plans_drawn=1 + len(plan.get('history') or []), parts={})
    for pid in sel:
        pp = plan['parts'].get(pid)
        if pp is None:
            bl.append(dict(code='E_SAMPLE_SCOPE', message=f'{pid} is not in the sample plan'))
            continue
        now_units = {ukey(u) for u in units if u[0] == pid}
        frozen = set(pp['population']) | set(pp['risk'])
        if now_units != frozen:
            bl.append(dict(code='E_SAMPLE_INVALIDATED', part=pid, message=f'{pid}: the bars of the part changed since the '
                           f'plan ({len(now_units ^ frozen)} differ) - the population is no longer the sampled one'))
        changed = [k for k, h in pp['population'].items() if k not in pp['drawn'] and unkey(k) in units
                   and unit_hash(sc, units[unkey(k)]) != h]
        if changed:
            bl.append(dict(code='E_SAMPLE_INVALIDATED', part=pid, message=f'{pid}: {len(changed)} UNSAMPLED bars changed '
                           f'after the plan (e.g. {changed[:3]}): the bound no longer describes them - new plan or FINAL'))
        k = 0
        for kk in pp['drawn']:
            r = res.get(kk)
            if not r:
                bl.append(dict(code='E_SAMPLE_UNREVIEWED', part=pid, message=f'{kk}: drawn bar without a sample result'))
                continue
            if r['outcome'] == 'error':
                k += 1
            elif unkey(kk) in units and unit_hash(sc, units[unkey(kk)]) != pp['population'][kk]:
                bl.append(dict(code='E_SAMPLE_INCONSISTENT', part=pid, message=f'{kk}: recorded "correct" but the bar '
                               'changed after it was drawn - record it as an error (what was corrected)'))
            if qa.evidence_state(job_root, r.get('evidence')) != 'ok':
                bl.append(dict(code='E_SAMPLE_EVIDENCE', part=pid, message=f'{kk}: sample evidence missing or changed'))
        N, n = pp['N'], pp['n']
        b = remaining_bound(k, N, n, plan['alpha'])
        acc = b is None or b <= plan['target']
        if not acc:
            bl.append(dict(code='E_SAMPLE_REJECTED', part=pid, message=f'{pid}: {k} of {n} sampled bars had errors; '
                           f'bound on the {N - n} unreviewed bars {b:.0%} > target {plan["target"]:.0%}. A fixed plan has '
                           'no top-up: review the part fully (FINAL)'))
        required |= {unkey(x) for x in pp['drawn']} | {unkey(x) for x in pp['risk']}
        summary['parts'][pid] = dict(units=len(now_units), risk=len(pp['risk']), population=N, sampled=n, errors=k,
                                     remaining=N - n, bound=None if b is None else round(b, 4), accepted=acc)
    required |= {u for u in risk_now}
    return dict(required=required, blockers=bl, summary=summary)


def stamp(summary):
    ps = (summary or {}).get('parts') or {}
    if not ps:
        return 'CHECKED copy: partial review'
    tot = lambda k: sum(v[k] for v in ps.values())
    bounds = [v['bound'] for v in ps.values() if v['bound'] is not None]
    worst = f'; per part, unreviewed bars <= {max(bounds):.0%} erroneous ({1 - summary["alpha"]:.0%} one-sided, ' \
            'if the reviewers recognised every error)' if bounds else '; every bar reviewed'
    return (f'CHECKED copy - NOT every bar compared with the print: {tot("risk")} risk bars + {tot("sampled")} of '
            f'{tot("population")} other bars reviewed, {tot("errors")} errors found and fixed{worst}')
