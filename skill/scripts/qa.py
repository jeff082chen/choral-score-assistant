"""Quality assurance core (v2.2): review records bound to content, completeness scope, release gates,
unified diagnostics/coverage, verified publishing and output manifests.

Three questions are kept apart (a pass on one never stands in for another):
  1 does the recognised data match the print?            -> review records (with evidence) + page checks
  2 is the musical data internally consistent?           -> validate.py
  3 does an output faithfully render the reviewed data?  -> readback verification of each output
A formal output needs all three for its own scope; otherwise it is a DRAFT (file name, PDF stamp, manifest).

Importable; no work is done at import time.
"""
import datetime, hashlib, json, os, shutil, sys, tempfile, uuid
from fractions import Fraction as Fr
sys.path.insert(0, os.path.dirname(__file__))

SKILL_VERSION = '2.3.0'
RULESET = 'csa-qa/2.3'

# what each deliverable needs reviewed (aspects of an event) and which validator codes it does NOT care about
DELIVERABLES = {
    'names':    dict(aspects={'pitch'}, ignore={'E_PLAYBACK', 'E_MEASURE_OVER', 'E_VOICE_OVERLAP', 'E_TIE_DANGLING'}),
    'text':     dict(aspects=set(), ignore={'E_PLAYBACK', 'E_MEASURE_OVER', 'E_MEASURE_UNDER', 'E_VOICE_OVERLAP',
                                            'E_GAP', 'E_STAFF_GAP', 'E_TIE_DANGLING', 'E_PITCH'}),
    'midi':     dict(aspects={'pitch', 'rhythm'}, ignore=set()),
    'musicxml': dict(aspects={'pitch', 'rhythm'}, ignore={'E_PLAYBACK'}),
}
# page checks a deliverable needs (job.json "required_checks" overrides); they apply only to a score whose notes
# are linked to notehead boxes on the page images - typed / MusicXML scores have nothing to compare on the page
DEFAULT_REQUIRED = {'names': ['verify', 'sweep'], 'midi': ['verify', 'sweep', 'tiecheck'], 'text': [],
                    'musicxml': ['verify', 'sweep']}
# release levels (2.3): final = every delivered bar compared with the print; checked = automated checks + every
# risk bar + a random sample of the other bars, with a measured upper bound on their error rate
RELEASE_LEVELS = ('final', 'checked')
DEFAULT_MAX_ERROR = 0.15          # 95 % upper bound on the per-bar error rate of the bars left unreviewed
STATES = ('PASS', 'FLAGGED', 'SKIPPED', 'UNAVAILABLE', 'ERROR', 'NOT_APPLICABLE')


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


# ----------------------------------------------------------------------------- content hashes / review records
def _attr(sc, e, kind):
    from score import attr_at
    return attr_at(sc, e['part'], e['staff'], e['measure'], e['onset'], kind)


def content_hash(sc, e, aspect='pitch'):
    """Hash of everything a reviewer compared with the print for this event and aspect. Any later change to
    pitch, accidental, tie, clef/key in force, onset, duration, voice, rest, tuplet, bar length or meter makes
    the review stale (conservative dependency: the clef/key in force covers corrections in earlier bars)."""
    m = sc['measures'][e['measure']]
    base = dict(part=e['part'], staff=e['staff'], measure=e['measure'], rest=e['rest'], grace=e.get('grace', False),
                notes=[(n['step'], n['alter'], n['octave'], n.get('printed'), n.get('tie')) for n in e['notes']])
    if aspect == 'pitch':
        base.update(clef=_attr(sc, e, 'clef'), key=_attr(sc, e, 'key'),
                    ottava=e.get('ottava', 0), bbox=[(n.get('src') or {}).get('bbox') for n in e['notes']])
    else:   # rhythm
        base.update(onset=e['onset'], dur=e['dur'], voice=e['voice'], lv=e.get('lv'), tuplet=e.get('tuplet'),
                    length=m['length'], time=m['time'], pickup=m.get('pickup', False))
    return sha(base)


def review_state(sc, e, aspects):
    """'reviewed' | 'unreviewed' | 'stale' | 'no-evidence'  (2.1 score files: status=='reviewed' without a record
    -> 'unreviewed': a bare mark is not evidence)"""
    rv = e.get('review') or {}
    if not aspects:
        return 'reviewed'
    worst = 'reviewed'
    for a in aspects:
        r = rv.get(a)
        if not r:
            return 'unreviewed'
        if not r.get('evidence'):
            worst = 'no-evidence'
        elif r.get('hash') != content_hash(sc, e, a):
            return 'stale'
    return worst


def record_review(sc, e, aspects, evidence, reviewer, revision=None):
    rv = e.setdefault('review', {})
    for a in aspects:
        rv[a] = dict(hash=content_hash(sc, e, a), evidence=evidence, reviewer=reviewer, at=now(), revision=revision)
    e['status'] = 'reviewed'


def evidence_ok(job_root, ev, measures=None, parts=None, revision=None):
    """evidence: {"kind": "sweep"|"reengrave"|"zoom"|"image"|"truth"|"user", "ref": path | [paths] | text}.
    Image paths must exist. A "sweep" ref must be an image of the sweep index (work/checks/sweep_index.json) made
    at `revision` (the content the reviewer looked at) whose bars/parts cover the marked ones."""
    if not ev or not isinstance(ev, dict) or not ev.get('kind'):
        return False, 'evidence must be {"kind": ..., "ref": ...}'
    if ev['kind'] in ('user', 'truth'):
        return (True, '') if ev.get('ref') else (False, 'evidence ref (what was compared) is empty')
    refs = ev.get('ref') if isinstance(ev.get('ref'), list) else [ev.get('ref') or '']
    for ref in refs:
        p = ref if os.path.isabs(ref) else os.path.join(job_root or '.', ref)
        if not os.path.exists(p):
            return False, f'evidence image {ref!r} does not exist'
    if ev['kind'] == 'sweep' and (measures is not None or revision):
        ip = os.path.join(job_root or '.', 'work', 'checks', 'sweep_index.json')
        idx = json.load(open(ip)) if os.path.exists(ip) else {}
        got_m, got_p = set(), set()
        for ref in refs:
            rel = os.path.relpath(ref if os.path.isabs(ref) else os.path.join(job_root or '.', ref), job_root or '.')
            im = idx.get(rel)
            if not im:
                return False, f'{ref!r} is not in the sweep index - make it with check.py sweep'
            if revision and im.get('revision') != revision:
                return False, f'{ref!r} shows content revision {im.get("revision")}, the data was {revision}: re-run the sweep'
            got_m |= set(im['measures']); got_p |= set(im['parts'])
        if measures is not None and not set(measures) <= got_m:
            return False, f'the cited sweep images do not show bars {sorted(set(measures) - got_m)[:8]}'
        if parts and not set(parts) <= got_p:
            return False, f'the cited sweep images do not show parts {sorted(set(parts) - got_p)}'
    return True, ''


def cv_hash(rec):
    """CV route (notes_final.json staff record): what a reviewer compared - pitches, positions, ties"""
    return sha([(n['letter'], n['alter'], n['octave'], round(n['x']), bool(n.get('tie_prev'))) for n in rec['notes']])


# ----------------------------------------------------------------------------- scope / completeness
def scope_of(sc):
    """expected processing range, independent of score.events: pages selected and their state.
    states: processed | expected_missing | rejected | not_selected | excluded (user chose to leave it out)"""
    return sc.get('scope') or dict(pages={}, gaps=[])


def gaps_in(sc, mrange):
    """gaps (missing/rejected pages) inside or at the edges of the delivered measure range"""
    # a gap sits after measure index `after_measure` (-1 = before the first). A full delivery is incomplete
    # with ANY gap; an explicit excerpt [lo, hi] only when a gap falls strictly inside it (an excerpt that
    # ends where the missing page starts is a legitimate, user-chosen practice section).
    out = []
    for g in scope_of(sc).get('gaps', []):
        if g.get('state') in ('excluded', 'filled'):
            continue
        a = g.get('after_measure')
        if mrange is None or a is None or mrange[0] <= a < mrange[1]:
            out.append(g)
    return out



# ----------------------------------------------------------------------------- required checks (2.3)
def has_page_links(sc):
    return any((n.get('src') or {}).get('bbox') for e in sc['events'] for n in e['notes'])


def required_checks_for(job, deliverable, sc):
    """-> (list of check ids, note). One rule for check.py status, overlay.py and midi.py (2.2 enforced the
    required checks only in check.py status, so an output could be FINAL while status said BLOCKED)."""
    if not has_page_links(sc):
        return [], 'not applicable: no note is linked to a notehead box on the page images'
    req = ((job or {}).get('required_checks') or DEFAULT_REQUIRED).get(deliverable, [])
    return list(req), ''


# ----------------------------------------------------------------------------- sampled review (2.3, level "checked")
def error_bound(k, n, conf=0.95):
    """one-sided Clopper-Pearson upper bound of a rate after k errors in n sampled bars"""
    if n <= 0:
        return 1.0
    if k <= 0:
        return 1.0 - (1.0 - conf) ** (1.0 / n)
    if k >= n:
        return 1.0
    from scipy.stats import beta
    return float(beta.ppf(conf, k + 1, n - k))


def sample_size_for(k, n, target, cap):
    """smallest total n' >= n (<= cap) whose bound after k errors is <= target; cap if none"""
    m = max(n, 1)
    while m < cap and error_bound(k, m) > target:
        m += 1
    return min(m, cap)


def units_of(sc, sel, mrange):
    """(part, measure) -> events: a 'bar' of one part, the unit of sampling and of review"""
    out = {}
    for e in sc['events']:
        if e['part'] not in sel or (mrange and not mrange[0] <= e['measure'] <= mrange[1]):
            continue
        out.setdefault((e['part'], e['measure']), []).append(e)
    return out


def unit_hash(sc, evs):
    hs = []
    for e in sorted(evs, key=lambda x: x['id']):
        hs.append((e['id'], content_hash(sc, e, 'rhythm'), None if e['rest'] else content_hash(sc, e, 'pitch')))
    return sha(hs)


def ukey(u):
    return f'{u[0]}|{u[1]}'


def risk_units(sc, sel, mrange, check_dir=None, order=None, ranges=None):
    """bars that must be compared with the print even in a checked copy: validator risks and warnings, and every
    must-resolve page-check flag (open or resolved) -> {unit: [reasons]}"""
    from validate import validate
    import music
    out = {}
    acc = {p['id'] for p in sc['parts'] if music.part_role(p) == 'accompaniment'}
    evmap = {e['id']: e for e in sc['events']}
    for d in validate(sc, sel, mrange, ranges, order=order):
        # 2.3: in an accompaniment part, chords and several voices are the texture, not a warning sign - every bar
        # would be a risk bar and "checked" would equal "final". There only 5+-note chords count (the displaced
        # heads, accidental columns and seconds keep their own codes).
        if d.get('part') in acc and (d['code'] == 'R_MULTIVOICE' or
                                     (d['code'] == 'R_CHORD3' and len(evmap.get(d.get('event'), {}).get('notes', [])) < 5)):
            continue
        if d['severity'] in ('risk', 'warning', 'error') and d.get('part') in sel and d.get('measure') is not None:
            out.setdefault((d['part'], d['measure']), []).append(d['code'])
        elif d['severity'] in ('risk', 'warning', 'error') and d.get('event'):
            e = next((x for x in sc['events'] if x['id'] == d['event']), None)
            if e and e['part'] in sel:
                out.setdefault((e['part'], e['measure']), []).append(d['code'])
    if check_dir and os.path.isdir(check_dir):
        for fn in sorted(os.listdir(check_dir)):
            if not fn.endswith('.json') or fn in ('sample.json', 'resolutions.json', 'sweep_index.json', 'boxes.json'):
                continue
            try:
                rep = json.load(open(os.path.join(check_dir, fn)))
            except Exception:
                continue
            for it in rep.get('items', []) if isinstance(rep, dict) else []:
                if it.get('state') == 'FLAGGED' and it.get('must_resolve') and it.get('part') in sel \
                        and it.get('measure') is not None:
                    out.setdefault((it['part'], it['measure']), []).append(f"{rep.get('check_id', fn[:-5])}:{it.get('kind', '')}")
    if mrange:
        out = {u: r for u, r in out.items() if mrange[0] <= u[1] <= mrange[1]}
    return out


def load_sample(check_dir):
    p = os.path.join(check_dir or '.', 'sample.json')
    return json.load(open(p)) if os.path.exists(p) else dict(rounds=[])


def sample_state(sc, sel, mrange, check_dir, order=None, ranges=None, target=None):
    """per part: risk bars, sampled bars, errors found in the sample (bars changed after they were drawn), the 95 %
    upper bound on the error rate of the bars nobody compared, and what the checked level still needs."""
    from collections import defaultdict
    units = units_of(sc, sel, mrange)
    risk = risk_units(sc, sel, mrange, check_dir, order, ranges)
    smp = load_sample(check_dir)
    target = target or smp.get('max_error') or DEFAULT_MAX_ERROR
    drawn = {}
    for r in smp.get('rounds', []):
        for k, h in r.get('hashes', {}).items():
            drawn.setdefault(k, (r['round'], h))
    parts = defaultdict(lambda: dict(bars=0, risk=0, population=0, sampled=0, errors=0))
    sampled_units, error_units = set(), set()
    for u, evs in units.items():
        st = parts[u[0]]
        st['bars'] += 1
        if u in risk:
            st['risk'] += 1
            continue
        st['population'] += 1
        if ukey(u) in drawn:
            st['sampled'] += 1
            sampled_units.add(u)
            if unit_hash(sc, evs) != drawn[ukey(u)][1]:
                st['errors'] += 1
                error_units.add(u)
    for pid, st in parts.items():
        st['bound'] = round(error_bound(st['errors'], st['sampled']), 4) if st['population'] else 0.0
        need = sample_size_for(st['errors'], st['sampled'], target, st['population'])
        st['need_more'] = max(0, need - st['sampled'])
        st['complete'] = st['population'] == 0 or st['bound'] <= target or st['sampled'] >= st['population']
    return dict(target=target, parts=dict(parts), risk=risk, sampled=sampled_units, errors=error_units,
                required=set(risk) | sampled_units, rounds=len(smp.get('rounds', [])))


def draw_sample(sc, sel, mrange, check_dir, order=None, ranges=None, target=None):
    """add a round: for every part whose bound is above the target, draw the missing bars at random from the
    bars that are neither risk bars nor sampled. The seed comes from the content revision and the round number,
    so a reviewer cannot redraw until the sample looks easy."""
    import random
    from score import content_revision
    smp = load_sample(check_dir)
    if target:
        smp['max_error'] = target
    smp.setdefault('max_error', DEFAULT_MAX_ERROR)
    st = sample_state(sc, sel, mrange, check_dir, order, ranges, smp['max_error'])
    units = units_of(sc, sel, mrange)
    rnd = len(smp['rounds']) + 1
    rng = random.Random(f'{content_revision(sc)}|{rnd}')
    taken = {}
    for pid in sorted(st['parts']):
        n = st['parts'][pid]['need_more']
        if not n:
            continue
        pool = sorted(u for u in units if u[0] == pid and u not in st['risk'] and u not in st['sampled']
                      and not any(ukey(u) in r.get('hashes', {}) for r in smp['rounds']))
        for u in rng.sample(pool, min(n, len(pool))):
            taken[ukey(u)] = unit_hash(sc, units[u])
    if taken:
        smp['rounds'].append(dict(round=rnd, created=now(), revision=content_revision(sc), max_error=smp['max_error'],
                                  parts=sorted(sel), measures=list(mrange) if mrange else 'all', hashes=taken))
        from common import write_json_atomic
        os.makedirs(check_dir, exist_ok=True)
        write_json_atomic(os.path.join(check_dir, 'sample.json'), smp, indent=1)
    return [tuple([k.split('|')[0], int(k.split('|')[1])]) for k in sorted(taken, key=lambda x: (x.split('|')[0], int(x.split('|')[1])))], \
        sample_state(sc, sel, mrange, check_dir, order, ranges, smp['max_error'])


# ----------------------------------------------------------------------------- release gate
def release_gate(sc, deliverable, parts=None, mrange=None, order=None, ranges=None, job_root=None,
                 required_checks=None, check_dir=None, lyrics=None, release='final'):
    """-> dict(ok, blockers=[...], coverage={...}). Blockers are reasons the output may only be a DRAFT.
    release='final': every delivered event reviewed. release='checked' (2.3): the same gate, except that the
    review covers the risk bars and a random sample of the others whose error bound meets the target."""
    if release not in RELEASE_LEVELS:
        raise ValueError(f'release level {release!r}: one of {RELEASE_LEVELS}')
    from validate import validate
    spec = DELIVERABLES[deliverable]
    blockers = []
    sel = parts or [p['id'] for p in sc['parts']]
    # 1 completeness of the source range
    for g in gaps_in(sc, mrange):
        blockers.append(dict(code='E_SCOPE_GAP', message=f'page {g.get("page")} is {g.get("state")} '
                             f'({g.get("reason", "")[:80]}) inside the delivered range - not a complete output; '
                             'deliver an explicit excerpt (--measures) or fill the page', page=g.get('page')))
    for g in scope_of(sc).get('part_gaps', []):
        if g.get('state') in ('excluded', 'filled'):
            continue
        a, b = g['measures']
        if g['part'] in sel and (mrange is None or not (b < mrange[0] or a > mrange[1])):
            blockers.append(dict(code='E_SCOPE_PART_GAP', message=f'{g.get("name", g["part"])} missing on page '
                                 f'{g["page"]} (bars {a}-{b}): {g.get("reason", "")}', page=g['page'], part=g['part']))
    # 2 internal consistency (codes this deliverable does not depend on are ignored)
    if deliverable != 'text':
        for d in validate(sc, sel, mrange, ranges, order=order):
            if d['severity'] == 'error' and d['code'] not in spec['ignore'] and deliverable in d.get('blocks', [deliverable]):
                blockers.append(dict(code=d['code'], message=d['message'],
                                     **{k: d[k] for k in ('part', 'measure', 'event') if k in d}))
    # 3 review coverage bound to the current content
    cov = dict(events=0, reviewed=0, unreviewed=0, stale=0, no_evidence=0)
    bad_ev = []
    need_units, smp_info = None, None
    if release == 'checked' and spec['aspects']:
        sst = sample_state(sc, sel, mrange, check_dir, order, ranges)
        need_units = sst['required']
        smp_info = dict(target=sst['target'], rounds=sst['rounds'], parts=sst['parts'],
                        risk_bars=len(sst['risk']), sampled_bars=len(sst['sampled']), errors_found=len(sst['errors']))
        if not sst['rounds'] and any(v['population'] for v in sst['parts'].values()):
            blockers.append(dict(code='E_SAMPLE_MISSING', message='checked level: no review sample drawn - run '
                                 'check.py sample after the check flags are worked'))
        for pid, v in sorted(sst['parts'].items()):
            if not v['complete']:
                blockers.append(dict(code='E_SAMPLE_BOUND', part=pid, message=
                                     f'{pid}: {v["errors"]} of {v["sampled"]} sampled bars needed corrections; error bound '
                                     f'{v["bound"]:.0%} > target {sst["target"]:.0%} - check.py sample draws {v["need_more"]} '
                                     'more bars (or review the part fully for a final copy)'))
    if spec['aspects']:
        for e in sc['events']:
            if e['part'] not in sel or (mrange and not mrange[0] <= e['measure'] <= mrange[1]):
                continue
            aspects = set(spec['aspects'])
            if e['rest']:
                aspects.discard('pitch')
                if not aspects:
                    continue
            if need_units is not None and (e['part'], e['measure']) not in need_units:
                cov['not_required'] = cov.get('not_required', 0) + 1
                continue
            cov['events'] += 1
            st = review_state(sc, e, aspects)
            cov[st.replace('-', '_')] = cov.get(st.replace('-', '_'), 0) + 1
            if st != 'reviewed':
                bad_ev.append((st, e['id'], e['measure']))
        if bad_ev:
            by = {}
            for st, eid, m in bad_ev:
                by.setdefault(st, []).append(m)
            for st, ms in by.items():
                blockers.append(dict(code='E_REVIEW_' + st.upper().replace('-', '_'),
                                     message=f'{len([b for b in bad_ev if b[0] == st])} events {st} for '
                                     f'{"/".join(sorted(spec["aspects"]))} (bars {compress(sorted(set(ms)))})'))
    # 4 required page checks ran on THIS revision, over the whole scope, nothing must-resolve left open
    if required_checks:
        from score import content_revision
        rev = content_revision(sc)
        for cid in required_checks:
            p = os.path.join(check_dir or '.', f'{cid}.json')
            if not os.path.exists(p):
                blockers.append(dict(code='E_CHECK_NOT_RUN', message=f'required check {cid} has no report'))
                continue
            rep = json.load(open(p))
            resol = {}
            rp = os.path.join(check_dir or '.', 'resolutions.json')
            if os.path.exists(rp):
                resol = json.load(open(rp)).get(cid, {})
            for it in rep.get('items', []):
                k = f"{it.get('note') or it.get('event') or (str(it.get('part')) + ':' + str(it.get('measure')))}|{it.get('kind', '')}"
                if k in resol:
                    it['resolution'] = resol[k]
            if rep.get('score_revision') != rev:
                blockers.append(dict(code='E_CHECK_STALE', message=f'{cid} ran on revision {rep.get("score_revision")}, '
                                     f'score is {rev}: re-run the check'))
                continue
            rsc = rep.get('scope') or {}
            if isinstance(rsc.get('parts'), list) and rsc['parts'] and not set(sel) <= set(rsc['parts']):
                blockers.append(dict(code='E_CHECK_SCOPE', message=f'{cid} ran on parts {rsc["parts"]}, not on '
                                     f'{sorted(set(sel) - set(rsc["parts"]))}: re-run it for the delivered parts'))
            rm = rsc.get('measures')
            if isinstance(rm, list) and len(rm) == 2 and (mrange is None or rm[0] > mrange[0] or rm[1] < mrange[1]):
                blockers.append(dict(code='E_CHECK_SCOPE', message=f'{cid} ran on bars {rm[0]}-{rm[1]} only'))
            for stt in ('SKIPPED', 'UNAVAILABLE', 'ERROR'):
                n = sum(1 for it in rep.get('items', []) if it.get('state') == stt and _in_scope(it, sel, mrange)
                        and not it.get('resolution'))
                if n:
                    blockers.append(dict(code=f'E_CHECK_{stt}', message=f'{cid}: {n} items {stt} without resolution '
                                         '(a skipped check is not a pass)'))
            n = sum(1 for it in rep.get('items', []) if it.get('state') == 'FLAGGED' and it.get('must_resolve')
                    and not it.get('resolution') and _in_scope(it, sel, mrange))
            if n:
                blockers.append(dict(code='E_CHECK_OPEN', message=f'{cid}: {n} must-resolve flags open'))
    # 5 lyrics / IPA for text copies
    if deliverable == 'text' and lyrics is not None:
        pend = [(sid, i) for sid, r in lyrics.items() if not sid.startswith('_') and (not parts or sid.split('|')[0] in parts)
                for i, t in enumerate(r.get('syllables', [])) if t.get('ipa_status') in ('pending', 'conflict', None)
                and t.get('text') and not t.get('ipa')]
        if pend:
            blockers.append(dict(code='E_IPA_PENDING', message=f'{len(pend)} syllables without IPA'))
        unchecked = [(sid, i) for sid, r in lyrics.items() if not sid.startswith('_') and (not parts or sid.split('|')[0] in parts)
                     for i, t in enumerate(r.get('syllables', [])) if t.get('status') == 'ocr']
        if unchecked:
            blockers.append(dict(code='E_LYRICS_OCR', message=f'{len(unchecked)} syllables are unchecked OCR text'))
    return dict(ok=not blockers, deliverable=deliverable, release=release, blockers=blockers, review=cov,
                parts=sel, measures=list(mrange) if mrange else 'all', required_checks=list(required_checks or []),
                sample=smp_info)


def checked_stamp(gate):
    """the line printed on every page of a checked copy (and kept in the manifest)"""
    s = gate.get('sample') or {}
    ps = s.get('parts') or {}
    n = sum(v['sampled'] for v in ps.values()); pop = sum(v['population'] for v in ps.values())
    k = sum(v['errors'] for v in ps.values()); risk = sum(v['risk'] for v in ps.values())
    worst = max((v['bound'] for v in ps.values()), default=0.0)
    return (f'CHECKED copy (not every bar compared with the print): {risk} risk bars + {n} of {pop} other bars '
            f'reviewed, {k} sample errors fixed; unreviewed bars <= {worst:.0%} error rate (95%)')


def _in_scope(it, sel, mrange):
    if it.get('part') and sel and it['part'] not in sel:
        return False
    m = it.get('measure')
    if mrange and m is not None and not mrange[0] <= m <= mrange[1]:
        return False
    return True


def compress(ms):
    """[0,1,2,5,7,8] -> '0-2,5,7-8' (measure indices)"""
    out, i = [], 0
    while i < len(ms):
        j = i
        while j + 1 < len(ms) and ms[j + 1] == ms[j] + 1:
            j += 1
        out.append(str(ms[i]) if i == j else f'{ms[i]}-{ms[j]}')
        i = j + 1
    s = ','.join(out)
    return s if len(s) < 120 else s[:117] + '...'


# ----------------------------------------------------------------------------- unified diagnostics
def item(check_id, state, **kw):
    """one checked object (note, event, bar, glyph candidate ...) with its outcome.
    Fields (all optional): severity, page, system, part, staff, logical_voice, measure, event, note, bbox,
    coordinate_space ('page-px' = pixels of work/pages/p-NNN.png), observed, expected, score (uncalibrated),
    reason, evidence_image, must_resolve, resolution, reviewer."""
    assert state in STATES, state
    d = dict(check_id=check_id, state=state)
    d.update({k: v for k, v in kw.items() if v is not None})
    return d


def report(check_id, rule_version, sc, items, scope=None, params=None, source_hash=None, notes=None):
    from collections import Counter
    from score import content_revision
    c = Counter(it['state'] for it in items)
    cov = dict(expected=len(items), checked=c['PASS'] + c['FLAGGED'], **{s: c[s] for s in STATES})
    return dict(check_id=check_id, rule_version=rule_version, ruleset=RULESET, score_revision=content_revision(sc),
                source_hash=source_hash, created=now(), scope=scope or {}, params=params or {},
                coverage=cov, notes=notes or [], items=items)


def write_report(path, rep):
    from common import write_json_atomic
    write_json_atomic(path, rep, indent=1)


def summary_line(rep):
    c = rep['coverage']
    return (f"{rep['check_id']:12s} expected {c['expected']:5d}  pass {c['PASS']:5d}  flagged {c['FLAGGED']:4d}  "
            f"skipped {c['SKIPPED']:4d}  unavailable {c['UNAVAILABLE']:3d}  error {c['ERROR']:3d}  n/a {c['NOT_APPLICABLE']:4d}")


# ----------------------------------------------------------------------------- verified publishing
class Publisher:
    """Outputs are written as candidates in work/staging, verified, and only then moved to their final name.
    On failure the candidate becomes NAME.DRAFT.ext (when drafts are allowed) or is removed; an OLD formal file
    of the same name is renamed NAME.STALE.ext so it is never mistaken for this run's result."""
    def __init__(self, staging):
        self.dir = os.path.join(staging, uuid.uuid4().hex[:10])
        os.makedirs(self.dir, exist_ok=True)

    def candidate(self, final):
        return os.path.join(self.dir, os.path.basename(final))

    @staticmethod
    def draft_name(final):
        root, ext = os.path.splitext(final)
        return root + '.DRAFT' + ext

    @staticmethod
    def stale_name(final):
        root, ext = os.path.splitext(final)
        return root + '.STALE' + ext

    @staticmethod
    def checked_name(final):
        root, ext = os.path.splitext(final)
        return root + '.CHECKED' + ext

    def publish(self, cand, final, ok, allow_draft=False, level='final'):
        """-> (path written or None, status 'FINAL'|'CHECKED'|'DRAFT'|'FAILED', stale_path or None).
        level='checked' (2.3): a passed gate writes NAME.CHECKED.ext. Any outcome that is not FINAL renames an older
        formal NAME.ext to NAME.STALE.ext; any outcome that is not CHECKED renames an older NAME.CHECKED.ext to
        NAME.CHECKED.STALE.ext - an earlier, better-checked file of other content is never left looking current."""
        status = ('CHECKED' if level == 'checked' else 'FINAL') if ok else ('DRAFT' if allow_draft and os.path.exists(cand) else 'FAILED')
        stale = None
        if os.path.exists(final) and status != 'FINAL':
            stale = self.stale_name(final)
            os.replace(final, stale)
        chk = self.checked_name(final)
        if os.path.exists(chk) and status != 'CHECKED':
            os.replace(chk, self.stale_name(chk))
            stale = stale or self.stale_name(chk)
        if status in ('FINAL', 'CHECKED'):
            dest = final if status == 'FINAL' else chk
            os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
            os.replace(cand, dest)
            return dest, status, stale
        if status == 'DRAFT':
            d = self.draft_name(final)
            os.replace(cand, d)
            return d, 'DRAFT', stale
        if os.path.exists(cand):
            os.remove(cand)
        return None, 'FAILED', stale

    def cleanup(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def write_manifest(path, man):
    from common import write_json_atomic
    man = dict(man)
    man.setdefault('skill_version', SKILL_VERSION)
    man.setdefault('created', now())
    write_json_atomic(path, man, indent=1)
    return path


def tool_versions():
    import importlib
    out = dict(python=sys.version.split()[0], skill=SKILL_VERSION)
    for m in ('music21', 'mido', 'pypdf', 'reportlab', 'numpy', 'cv2'):
        try:
            out[m] = str(getattr(importlib.import_module(m), '__version__', 'ok'))
        except Exception:
            out[m] = None
    return out
