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


def population_sha(pp):
    """the population version of one part: its unit ids and per-unit content hashes, and the risk units"""
    return qa.sha(dict(population=sorted(pp['population'].items()), risk=sorted(pp['risk'])))


def plan_id(plan):
    """3.0 (rc3, P0-01): identity of a frozen plan - revision, scope, alpha/target, generation plan and, per
    part, population version, N, n and the drawn units. Every sample result carries it."""
    return qa.sha(dict(revision=plan['revision'], scope=plan['scope'], alpha=plan['alpha'], target=plan['target'],
                       gen_plan=plan.get('gen_plan'), draw=len(plan.get('history') or []),
                       parts={pid: dict(N=pp['N'], n=pp['n'], population=population_sha(pp), drawn=pp['drawn'],
                                        fallback=pp.get('fallback')) for pid, pp in sorted(plan['parts'].items())}))


def gen_plan_sha(check_dir):
    """the confirmed generation plan (work/deliverables.json) the sample serves; None without one"""
    p = os.path.join(os.path.dirname(os.path.abspath(check_dir)), 'deliverables.json')
    try:
        return (json.load(open(p)).get('confirmed') or {}).get('sha')
    except (OSError, ValueError):
        return None


def part_outcome(plan, res, sc, pid, units=None):
    """-> (errors, unreviewed): errors counts drawn units recorded as erroneous under THIS plan, and drawn units
    whose content changed after the draw (a correction is an error found)"""
    pp = plan['parts'][pid]
    units = units if units is not None else units_of(sc, [pid], _mr(plan))
    pid_ = plan.get('id')
    err, unrev = 0, 0
    for kk in pp['drawn']:
        r = res.get(kk)
        if r and r.get('plan_id') == pid_:
            err += counted_outcome(r) == 'error' or not chain_ok(r)[0]
        elif unkey(kk) in units and unit_hash(sc, units[unkey(kk)]) != pp['population'].get(kk):
            err += 1
        else:
            unrev += 1
    return err, unrev


def _mr(plan):
    m = plan['scope']['measures']
    return None if m == 'all' else tuple(m)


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
    old, old_res = load(check_dir)
    if old and not reason:
        raise ValueError('a sample plan exists; a new one needs --reason (it is recorded, and the old plan stays in '
                         'the history that every CHECKED manifest reports)')
    # 3.0 (rc3, P0-01): NO RESAMPLING until the current plan has passed. A part whose sample found an error (or
    # whose drawn bars were corrected) falls back to a full review in every later plan; a plan whose drawn bars
    # are not all reviewed cannot be replaced while its population is unchanged (a redraw after looking at the
    # drawn bars would pick the sample).
    fallback = dict((old or {}).get('fallback_parts') or {})
    if old:
        ou = units_of(sc, sorted(old['parts']), _mr(old))
        for pid in sorted(old['parts']):
            if pid not in sel:
                continue
            err, unrev = part_outcome(old, old_res, sc, pid, ou)
            if err:
                fallback.setdefault(pid, f'plan {old.get("id")} found {err} erroneous drawn bars')
                continue
            opp = old['parts'][pid]
            now_units = {ukey(u) for u in ou if u[0] == pid}
            pop_changed = now_units != set(opp['population']) | set(opp['risk']) or any(
                unit_hash(sc, ou[unkey(k)]) != h for k, h in opp['population'].items() if k not in opp['drawn'] and unkey(k) in ou)
            if unrev and not pop_changed and set(sel) == set(old['scope']['parts']) and \
                    (list(mrange) if mrange else 'all') == old['scope']['measures']:
                raise ValueError(f'{pid}: the current plan ({old.get("id")}) still has {unrev} drawn bars to review and '
                                 'its population is unchanged - finish it (no redraw until a plan has passed)')
    units = units_of(sc, sel, mrange)
    risk = risk_units(sc, sel, mrange, check_dir, order, ranges)
    rev = content_revision(sc)
    history = (old or {}).get('history', []) + ([dict(old, history=None, replaced_because=reason)] if old else [])
    parts = {}
    rng = random.Random(f'{rev}|{len(history)}|{",".join(sorted(sel))}')
    for pid in sorted(sel):
        pop = sorted((u for u in units if u[0] == pid and u not in risk), key=lambda u: u[1])
        N = len(pop)
        n = N if pid in fallback else plan_size(N, target, alpha)
        drawn = sorted(rng.sample(pop, n), key=lambda u: u[1]) if n else []
        parts[pid] = dict(N=N, n=n, population={ukey(u): unit_hash(sc, units[u]) for u in pop},
                          risk=sorted(ukey(u) for u in units if u[0] == pid and u in risk),
                          drawn=[ukey(u) for u in drawn], fallback=fallback.get(pid))
        parts[pid]['population_sha'] = population_sha(parts[pid])
    plan = dict(schema=PLAN_SCHEMA, policy=qa.POLICY_VERSION, created=qa.now(), revision=rev,
                scope=dict(parts=sorted(sel), measures=list(mrange) if mrange else 'all'), alpha=alpha, target=target,
                method='fixed-size SRSWOR, exact hypergeometric upper bound, no top-up, no redraw (full review after a '
                       'failed sample)', parts=parts, history=history, gen_plan=gen_plan_sha(check_dir),
                fallback_parts=fallback)
    plan['id'] = plan_id(plan)
    os.makedirs(check_dir, exist_ok=True)
    write_json_atomic(pp, plan, indent=1)
    return plan


RESULT_KINDS = ('initial', 'correction', 'recheck', 'amendment')


def _entry_sha(entry, prev):
    import hashlib
    body = {k: v for k, v in entry.items() if k != 'sha'}
    return hashlib.sha256((json.dumps(body, sort_keys=True, ensure_ascii=False) + '|' + (prev or '')).encode()).hexdigest()


def chain_ok(r):
    """the history of one unit is an append-only hash chain whose first entry is the INITIAL verdict; the top-level
    outcome must be that initial verdict (an edited file - an 'error' turned into 'correct' - breaks it)"""
    h = r.get('history')
    if not h:
        return False, 'no history (pre-rc4 result or edited file)'
    prev = None
    for i, e in enumerate(h):
        if e.get('prev') != prev or _entry_sha(e, prev) != e.get('sha'):
            return False, f'history entry {i} was edited or removed'
        prev = e['sha']
    if h[0].get('kind') != 'initial' or any(e.get('kind') == 'initial' for e in h[1:]):
        return False, 'the first entry must be the only initial verdict'
    if r.get('outcome') != h[0].get('outcome') or r.get('plan_id') != h[0].get('plan_id'):
        return False, 'the recorded outcome differs from the initial verdict in the history'
    return True, ''


def counted_outcome(r):
    """the outcome the statistics use: the INITIAL verdict. An amendment can only make it stricter (correct ->
    error); an amendment error -> correct is kept in the audit trail but never lowers the error count, so it cannot
    turn a failed sample into a passed one (rc4 P0-01)"""
    h = r.get('history') or []
    if any(e.get('kind') == 'amendment' and e.get('outcome') == 'error' for e in h):
        return 'error'
    return h[0]['outcome'] if h else r.get('outcome')


def record_result(check_dir, unit, outcome, evidence, reviewer, errors=None, corrected=None, job_root=None, sc=None,
                  kind='initial', reason=None):
    """record one DRAWN unit. kind:
      initial    - the first comparison with the print ('correct' | 'error', errors listed for an error). Recorded
                   ONCE per plan; a second initial verdict is refused (rc3 let 'error' be overwritten by 'correct'
                   and a failed sample pass again)
      correction - what was changed in the score after an 'error' (corrected=...), outcome not counted
      recheck    - the corrected bar compared with the print again ('correct' | 'error'), not counted
      amendment  - the initial verdict was itself wrong; needs reason + evidence + a reviewer other than the first.
                   correct -> error is counted; error -> correct is kept in the audit trail and NOT counted
    every entry is appended to a hash-chained history (state() refuses an edited one)"""
    from common import write_json_atomic
    plan, res = load(check_dir)
    if plan is None:
        raise ValueError('no 3.0 sample plan: check.py sample --plan first')
    if not any(unit in p['drawn'] for p in plan['parts'].values()):
        raise ValueError(f'{unit} was not drawn by the plan - only drawn units get a sample result')
    if kind not in RESULT_KINDS:
        raise ValueError('kind: ' + ' | '.join(RESULT_KINDS))
    if kind != 'correction' and outcome not in ('correct', 'error'):
        raise ValueError('outcome: correct | error')
    if outcome == 'error' and not errors and kind in ('initial', 'recheck', 'amendment'):
        raise ValueError('an error outcome lists the errors found')
    ok, why = qa.evidence_ok(job_root, evidence)
    if not ok:
        raise ValueError(why)
    pid = unit.rsplit('|', 1)[0]
    uh = unit_hash(sc, units_of(sc, [pid], _mr(plan)).get(unkey(unit), [])) if sc is not None else None
    cur = res.get(unit)
    if cur is not None and cur.get('plan_id') != plan.get('id'):
        cur = None                         # a result of an older plan: the new plan starts its own record
    if kind == 'initial':
        if cur is not None:
            raise ValueError(f'{unit}: the initial verdict ({cur.get("outcome")}) is already recorded and is never '
                             'overwritten - record the fix as kind=correction and the new comparison as kind=recheck, or '
                             'an amendment with --reason if the initial verdict itself was wrong')
    else:
        if cur is None:
            raise ValueError(f'{unit}: no initial verdict under this plan - record kind=initial first')
        ok, why = chain_ok(cur)
        if not ok:
            raise ValueError(f'{unit}: {why}')
        if kind == 'amendment':
            if not reason:
                raise ValueError('an amendment needs --reason (why the initial verdict was wrong)')
            if reviewer == cur['history'][0].get('reviewer'):
                raise ValueError('an amendment needs a reviewer other than the one of the initial verdict')
        if kind == 'correction' and not corrected:
            raise ValueError('a correction says what was changed (--corrected)')
    entry = dict(kind=kind, outcome=outcome if kind != 'correction' else None, errors=errors or [],
                 corrected=corrected, evidence=evidence, reviewer=reviewer, at=qa.now(), reason=reason,
                 plan_id=plan.get('id'), population_sha=plan['parts'][pid].get('population_sha'), unit_hash=uh)
    if kind == 'initial':
        entry['prev'] = None
        entry['sha'] = _entry_sha(entry, None)
        res[unit] = dict(outcome=outcome, errors=errors or [], corrected=corrected, evidence=evidence,
                         reviewer=reviewer, at=entry['at'], plan_created=plan['created'], plan_id=plan.get('id'),
                         population_sha=entry['population_sha'], unit_hash=uh, history=[entry])
    else:
        prev = cur['history'][-1]['sha']
        entry['prev'] = prev
        entry['sha'] = _entry_sha(entry, prev)
        cur['history'].append(entry)
    write_json_atomic(_paths(check_dir)[1], res, indent=1)
    return res[unit]


def latest(r, kinds):
    for e in reversed(r.get('history') or []):
        if e.get('kind') in kinds:
            return e
    return None


def state(sc, sel, mrange, check_dir, order=None, ranges=None, job_root=None):
    """-> dict(required units, blockers, summary) for the gate"""
    plan, res = load(check_dir)
    units = units_of(sc, sel, mrange)
    risk_now = risk_units(sc, sel, mrange, check_dir, order, ranges)
    bl, notes = [], []
    if plan is None:
        return dict(required=set(units), blockers=[dict(code='E_SAMPLE_MISSING', message='checked level: no 3.0 sample '
                    'plan (check.py sample --plan after the check flags are worked)')], summary=None)
    if plan['scope']['parts'] != sorted(sel) and not set(sel) <= set(plan['scope']['parts']):
        bl.append(dict(code='E_SAMPLE_SCOPE', message=f'plan covers parts {plan["scope"]["parts"]}, delivery {sorted(sel)}'))
    pm = plan['scope']['measures']
    if (pm == 'all') != (mrange is None) or (pm != 'all' and list(mrange) != pm):
        bl.append(dict(code='E_SAMPLE_SCOPE', message=f'plan covers bars {pm}, delivery {list(mrange) if mrange else "all"}'))
    if not plan.get('id') or plan_id(plan) != plan['id']:
        bl.append(dict(code='E_SAMPLE_PLAN_ID', message='the sample plan has no id or was edited after it was frozen '
                       '(plan id mismatch) - its draw cannot be trusted'))
    gp = gen_plan_sha(check_dir)
    if plan.get('gen_plan') and gp and plan['gen_plan'] != gp:
        bl.append(dict(code='E_SAMPLE_INVALIDATED', message='the generation plan (goals) changed after the sample was '
                       'drawn - the sample serves goals that are no longer confirmed'))
    required, summary = set(), dict(method=plan['method'], alpha=plan['alpha'], target=plan['target'],
                                    plans_drawn=1 + len(plan.get('history') or []), parts={}, plan_id=plan.get('id'))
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
        if pp.get('fallback'):
            # an earlier sample of this part failed: FULL review - every bar required, no sample results needed
            required |= {u for u in units if u[0] == pid}
            notes.append(f'{pid}: full review ({pp["fallback"]})')
            summary['parts'][pid] = dict(units=len(now_units), risk=len(pp['risk']), population=pp['N'], sampled=0,
                                         errors=None, remaining=0, bound=None, accepted=False, full_review=True,
                                         fallback=pp['fallback'])
            continue
        if pp.get('population_sha') and population_sha(pp) != pp['population_sha']:
            bl.append(dict(code='E_SAMPLE_PLAN_ID', part=pid, message=f'{pid}: population version of the plan was edited'))
        k = 0
        for kk in pp['drawn']:
            r = res.get(kk)
            if r and r.get('plan_id') != plan.get('id'):
                bl.append(dict(code='E_SAMPLE_FOREIGN_RESULT', part=pid, message=f'{kk}: the recorded result belongs to '
                               f'another plan ({r.get("plan_id")}) - review the bar again under this plan'))
                r = None
            elif r and r.get('population_sha') != pp.get('population_sha'):
                bl.append(dict(code='E_SAMPLE_FOREIGN_RESULT', part=pid, message=f'{kk}: result recorded against another '
                               'population version'))
                r = None
            if not r:
                bl.append(dict(code='E_SAMPLE_UNREVIEWED', part=pid, message=f'{kk}: drawn bar without a sample result'))
                continue
            ok, why = chain_ok(r)
            if not ok:
                bl.append(dict(code='E_SAMPLE_TAMPERED', part=pid, message=f'{kk}: sample record cannot be trusted - '
                               f'{why}; it counts as an error'))
                k += 1
                continue
            outc = counted_outcome(r)
            now_h = unit_hash(sc, units[unkey(kk)]) if unkey(kk) in units else None
            if outc == 'error':
                k += 1
                if (r['history'][0]['outcome'] == 'error' and now_h is not None
                        and now_h == pp['population'].get(kk)):
                    bl.append(dict(code='E_SAMPLE_UNCORRECTED', part=pid, message=f'{kk}: the initial review found '
                                   'errors and the bar is unchanged - correct it, then record the correction and a recheck'))
                else:
                    rc = latest(r, ('recheck',))
                    if now_h is not None and not (rc and rc['outcome'] == 'correct' and rc.get('unit_hash') == now_h):
                        bl.append(dict(code='E_SAMPLE_RECHECK', part=pid, message=f'{kk}: erroneous drawn bar without a '
                                       '"correct" recheck of its current content'))
            elif now_h is not None and r.get('unit_hash') and now_h != r['unit_hash']:
                bl.append(dict(code='E_SAMPLE_INCONSISTENT', part=pid, message=f'{kk}: recorded "correct" but the bar '
                               'changed afterwards - record an amendment (correct -> error, by a second reviewer) saying '
                               'what was corrected; the initial verdict is not overwritten'))
            elif now_h is not None and now_h != pp['population'][kk]:
                bl.append(dict(code='E_SAMPLE_INCONSISTENT', part=pid, message=f'{kk}: recorded "correct" but the bar '
                               'changed after it was drawn - record an amendment saying what was corrected'))
            if qa.evidence_state(job_root, r.get('evidence')) != 'ok':
                bl.append(dict(code='E_SAMPLE_EVIDENCE', part=pid, message=f'{kk}: sample evidence missing or changed'))
        N, n = pp['N'], pp['n']
        b = remaining_bound(k, N, n, plan['alpha'])
        acc = b is None or b <= plan['target']
        full = False
        if not acc:
            # 3.0 (rc3): the target is not met -> the part falls back to a FULL review (every bar of the part is
            # required, reviewed under the normal rules); there is no redraw and no top-up
            full = True
            required |= {u for u in units if u[0] == pid}
            notes.append(f'{pid}: {k} of {n} sampled bars had errors; bound on the {N - n} unreviewed bars {b:.0%} > '
                         f'target {plan["target"]:.0%} - every bar of the part is now required (full review)')
        required |= {unkey(x) for x in pp['drawn']} | {unkey(x) for x in pp['risk']}
        if pp.get('fallback'):
            full = True
        summary['parts'][pid] = dict(units=len(now_units), risk=len(pp['risk']), population=N, sampled=n, errors=k,
                                     remaining=0 if full else N - n, bound=None if (b is None or full) else round(b, 4),
                                     accepted=acc, full_review=full, fallback=pp.get('fallback') or (None if acc else 'target not met'))
    required |= {u for u in risk_now}
    summary['notes'] = notes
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
