"""Quality assurance core (3.0): review records bound to content and evidence, policy-derived required checks with
independently derived expected item sets, resolutions bound to the diagnostic they answer, source-based scope,
and the release gate shared by every exporter (through release.py).

Three questions are kept apart (a pass on one never stands in for another):
  1 does the recognised data match the print?            -> review records (with evidence) + page checks
  2 is the musical data internally consistent?           -> validate.py
  3 does an output faithfully render the reviewed data?  -> readback verification of each output (release.py)
A formal output needs all three for its own scope; otherwise it is a DRAFT (file name, PDF stamp, manifest).

Importable; no work is done at import time. Rules and their reasons: references/qa-and-release.md.
"""
import datetime, hashlib, json, os, shutil, sys, tempfile, uuid
from fractions import Fraction as Fr
sys.path.insert(0, os.path.dirname(__file__))

SKILL_VERSION = '3.0.0-rc3'
RULESET = 'csa-qa/3.0'
POLICY_VERSION = 'csa-policy/3.0'

# where the notes came from decides what can be compared with a printed page (3.0: never inferred from bboxes)
SOURCE_KINDS = {
    'pdf': dict(image=True, note='scanned or vector PDF: every note is compared with the page image'),
    'photo': dict(image=True, note='camera photo: compared with the rectified page image'),
    'musicxml': dict(image=False, note='a MusicXML file the user supplied as the source: outputs are verified '
                     'against that file only - no printed page was compared'),
    'manual': dict(image=False, note='typed by hand / test data: verified against the typed data only'),
}

# what each deliverable needs. aspects = review aspects of the delivered events; checks = page checks required for
# image sources (job.json "required_checks" may ADD checks, never remove one); ignore = validator codes it does not
# depend on.
DELIVERABLES = {
    'names':    dict(aspects={'pitch'}, checks=['verify', 'accrules', 'sweep', 'extraheads'],
                     ignore={'E_PLAYBACK', 'E_ORDER', 'E_MEASURE_OVER', 'E_VOICE_OVERLAP', 'E_TIE_DANGLING',
                             'E_TRANSPOSE_UNSET'}),
    # text copies depend on the rhythm (onsets, ties, voices) of the sung lines the syllables hang on - 3.0
    'text':     dict(aspects={'rhythm'}, checks=['sweep'],
                     ignore={'E_PLAYBACK', 'E_ORDER', 'E_PITCH', 'E_TRANSPOSE_UNSET', 'E_MEASURE_OVER'}),
    'midi':     dict(aspects={'pitch', 'rhythm'}, checks=['verify', 'accrules', 'tiecheck', 'sweep', 'extraheads'],
                     ignore=set(), playback=True),
    'musicxml': dict(aspects={'pitch', 'rhythm'}, checks=['verify', 'accrules', 'tiecheck', 'sweep', 'extraheads'],
                     ignore={'E_PLAYBACK', 'E_ORDER'}, playback=True),
}
DEFAULT_REQUIRED = {k: list(v['checks']) for k, v in DELIVERABLES.items()}
RELEASE_LEVELS = ('final', 'checked')
STATES = ('PASS', 'FLAGGED', 'SKIPPED', 'UNAVAILABLE', 'ERROR', 'NOT_APPLICABLE')

# expected item granularity of each page check (3.0, P0-01): the gate derives the expected ids from the score and
# the delivered scope and compares them with the ids a report actually contains
CHECK_UNITS = {'verify': 'note', 'accrules': 'pitched-note', 'hollowcheck': 'note', 'seconds': 'note',
               'align': 'note', 'tiecheck': 'tie', 'sweep': 'staff-measure-with-events', 'extraheads': 'staff-measure'}
# NOT_APPLICABLE is accepted only where the policy can re-derive the reason
NA_RULES = {'hollowcheck': 'filled value'}


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


_FILE_SHA = {}


def file_sha(path):
    """sha256 of a file (cached by path + mtime + size); None if missing"""
    try:
        st = os.stat(path)
    except OSError:
        return None
    k = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
    if k not in _FILE_SHA:
        h = hashlib.sha256()
        with open(path, 'rb') as f:
            for b in iter(lambda: f.read(1 << 20), b''):
                h.update(b)
        _FILE_SHA[k] = h.hexdigest()[:16]
    return _FILE_SHA[k]


def source_kind(sc, job=None):
    k = (sc.get('meta') or {}).get('source_kind') or ((job or {}).get('source') or {}).get('kind')
    return k if k in SOURCE_KINDS else None


# ----------------------------------------------------------------------------- content hashes / review records
def _attr(sc, e, kind):
    from score import attr_at
    return attr_at(sc, e['part'], e['staff'], e['measure'], e['onset'], kind)


def page_signature(sc, page):
    """hash of the page image and geometry the notes were linked on (score.meta.page_images, written by the
    importers from work/page_info.json). A re-rendered or replaced page makes every pitch review on it stale."""
    return ((sc.get('meta') or {}).get('page_images') or {}).get(str(page))


def content_hash(sc, e, aspect='pitch'):
    """Hash of everything a reviewer compared with the print for this event and aspect (3.0 dependency matrix,
    references/qa-and-release.md section 2):
      pitch   - printed pitch: step/alter/octave, printed accidental, unpitched display, clef and key in force,
                ottava, part/staff, notehead boxes and the page image they are on
      rhythm  - onset, duration, printed value (type/dots), tuplet ratio, grace, rest, hidden rest, ties, voice
                identity (voice, logical voice, staff), bar length / meter / pickup
    playback semantics (transposition, drum keys) are a PART-level record (playback_hash), and sound settings
    (program, volume, pan) never need a re-reading of the print - only a re-verified output."""
    m = sc['measures'][e['measure']]
    base = dict(part=e['part'], staff=e['staff'], measure=e['measure'], rest=e['rest'], grace=e.get('grace', False))
    if aspect == 'pitch':
        pages = sorted({(n.get('src') or {}).get('page') for n in e['notes']} - {None}, key=str)
        base.update(notes=[(n['step'], n['alter'], n['octave'], n.get('printed'), bool(n.get('unpitched')),
                            n.get('perc_key')) for n in e['notes']],
                    clef=_attr(sc, e, 'clef'), key=_attr(sc, e, 'key'), ottava=int(e.get('ottava', 0) or 0),
                    bbox=[(n.get('src') or {}).get('bbox') for n in e['notes']],
                    page_images=[page_signature(sc, p) for p in pages])
    elif aspect == 'rhythm':
        base.update(notes=[(n.get('tie'), n.get('dur')) for n in e['notes']],
                    onset=e['onset'], dur=e['dur'], voice=e['voice'], lv=e.get('lv'), tuplet=e.get('tuplet'),
                    type=e.get('type'), dots=e.get('dots'), hidden=e.get('hidden', False),
                    length=m['length'], time=m['time'], pickup=m.get('pickup', False))
    else:
        raise ValueError(f'unknown review aspect {aspect}')
    return sha(base)


def playback_hash(sc, part_id):
    """part-level playback semantics a reviewer confirms from the print ("in B-flat", drum legend): the written ->
    sounding transposition, percussion flag, every drum key and unpitched flag of the part"""
    p = next(p for p in sc['parts'] if p['id'] == part_id)
    keys = sorted((n['id'], bool(n.get('unpitched')), n.get('perc_key')) for e in sc['events'] if e['part'] == part_id
                  for n in e['notes'] if n.get('unpitched') or n.get('perc_key'))
    return sha(dict(transpose=p.get('transpose'), percussion=bool(p.get('percussion')), perc_key=p.get('perc_key'),
                    notes=keys))


def needs_playback_review(sc, part_id):
    p = next(p for p in sc['parts'] if p['id'] == part_id)
    t = p.get('transpose') or {}
    return bool(t.get('chromatic') or t.get('diatonic') or p.get('percussion')
                or any(n.get('unpitched') for e in sc['events'] if e['part'] == part_id for n in e['notes']))


EVIDENCE_CLASSES = {'sweep': 'ai-visual', 'zoom': 'ai-visual', 'image': 'ai-visual', 'reengrave': 'ai-visual',
                    'user': 'user-confirmed', 'truth': 'external-ground-truth'}


def evidence_files(ev):
    if ev.get('kind') == 'user':
        return []
    refs = ev.get('ref') if isinstance(ev.get('ref'), list) else [ev.get('ref') or '']
    return [r for r in refs if r]


def evidence_state(job_root, ev):
    """'ok' | reason. File evidence must still exist with the hash recorded when the mark was made (3.0: replaced
    or deleted evidence no longer supports the review)."""
    if not ev or not ev.get('kind'):
        return 'no evidence'
    if job_root is None:
        return 'ok'
    for r, h in zip(evidence_files(ev), ev.get('sha') or []):
        p = r if os.path.isabs(r) else os.path.join(job_root, r)
        if file_sha(p) != h:
            return f'evidence file {r} missing or changed since the review'
    if evidence_files(ev) and not ev.get('sha'):
        return 'evidence without recorded file hashes (pre-3.0 record): mark again'
    return 'ok'


def review_state(sc, e, aspects, job_root=None):
    """'reviewed' | 'unreviewed' | 'stale' | 'no-evidence' | 'evidence-changed'  (a bare 2.1 status or a pre-3.0
    record without file hashes is not trusted under the 3.0 rules when a job root is given)"""
    rv = e.get('review') or {}
    if not aspects:
        return 'reviewed'
    worst = 'reviewed'
    for a in sorted(aspects):
        r = rv.get(a)
        if not r:
            return 'unreviewed'
        if not r.get('evidence'):
            worst = 'no-evidence'
        elif r.get('hash') != content_hash(sc, e, a):
            return 'stale'
        elif evidence_state(job_root, r['evidence']) != 'ok':
            worst = 'evidence-changed'
    return worst


def record_review(sc, e, aspects, evidence, reviewer, revision=None):
    rv = e.setdefault('review', {})
    for a in aspects:
        rv[a] = dict(hash=content_hash(sc, e, a), evidence=evidence, reviewer=reviewer, at=now(), revision=revision,
                     evidence_class=EVIDENCE_CLASSES.get(evidence.get('kind'), 'unknown'))
    e['status'] = 'reviewed'


def evidence_ok(job_root, ev, measures=None, parts=None, revision=None, units=None):
    """evidence: {"kind": "sweep"|"zoom"|"image"|"reengrave"|"truth"|"user", "ref": path | [paths] | text}.
    user  - the user confirmed it: ref names the user's message (quote or id); never filled in by the agent alone
    truth - an external ground-truth FILE (MusicXML from the publisher, a checked transcription), hashed
    others - images the reviewer looked at; they must exist and are hashed into the record.
    A "sweep" ref must be in the sweep index at `revision`, and EACH marked (part, measure) - or (part, staff,
    measure) in `units` - must be shown by ONE cited image (3.0: two images of different parts/bars no longer cover
    the combinations neither shows). Returns (ok, reason) and fills ev['sha'] for file evidence."""
    if not ev or not isinstance(ev, dict) or ev.get('kind') not in EVIDENCE_CLASSES:
        return False, f'evidence must be {{"kind": one of {sorted(EVIDENCE_CLASSES)}, "ref": ...}}'
    if ev['kind'] == 'user':
        if not str(ev.get('ref') or '').strip() or not ev.get('user_ref'):
            return False, 'user evidence needs "ref" (what the user confirmed) and "user_ref" (their message id or quote)'
        return True, ''
    refs = evidence_files(ev)
    if not refs:
        return False, 'evidence ref (file compared) is empty'
    shas = []
    for ref in refs:
        p = ref if os.path.isabs(ref) else os.path.join(job_root or '.', ref)
        if not os.path.isfile(p):
            return False, f'evidence file {ref!r} does not exist'
        shas.append(file_sha(p))
    ev['sha'] = shas
    if ev['kind'] == 'sweep' and (measures is not None or revision or units):
        ip = os.path.join(job_root or '.', 'work', 'checks', 'sweep_index.json')
        idx = json.load(open(ip)) if os.path.exists(ip) else {}
        ims = []
        for ref in refs:
            rel = os.path.relpath(ref if os.path.isabs(ref) else os.path.join(job_root or '.', ref), job_root or '.')
            im = idx.get(rel)
            if not im:
                return False, f'{ref!r} is not in the sweep index - make it with check.py sweep'
            if revision and im.get('revision') != revision:
                return False, f'{ref!r} shows content revision {im.get("revision")}, the data was {revision}: re-run the sweep'
            ims.append(im)
        want = set(units or [])
        if not want and measures is not None:
            want = {(p, None, m) for m in measures for p in (parts or [None])}
        for (p, s, m) in sorted(want, key=str):
            if not any(m in im['measures'] and (p is None or p in im['parts'])
                       and (s is None or not im.get('staves') or [p, s] in im['staves'] or (p, s) in im['staves'])
                       for im in ims):
                return False, f'no single cited sweep image shows part {p} bar {m}' + (f' staff {s}' if s else '')
    return True, ''


def cv_hash(rec):
    """CV route (notes_final.json staff record): what a reviewer compared - pitches, positions, ties"""
    return sha([(n['letter'], n['alter'], n['octave'], round(n['x']), bool(n.get('tie_prev'))) for n in rec['notes']])


# ----------------------------------------------------------------------------- policy: required checks
def required_checks_for(job, deliverable, sc):
    """-> (list of check ids, note). One policy for status, every exporter and the release controller. Image
    checks follow the SOURCE KIND (score.meta.source_kind / job.source.kind), never the presence of bboxes: a
    PDF reading that lost its boxes is not a source without a page. job.json "required_checks" may add checks;
    a list that leaves out a policy check is ignored for that check (noted)."""
    kind = source_kind(sc, job)
    if kind is None:
        return list(DEFAULT_REQUIRED[deliverable]), ('source kind unknown (score.meta.source_kind): treated as an '
                                                     'image source - every page check is required')
    if not SOURCE_KINDS[kind]['image']:
        return [], f'not applicable: {SOURCE_KINDS[kind]["note"]}'
    req = list(DEFAULT_REQUIRED[deliverable])
    extra = ((job or {}).get('required_checks') or {}).get(deliverable)
    note = ''
    if extra is not None:
        dropped = [c for c in req if c not in extra]
        if dropped:
            note = f'job.required_checks omits {dropped}: ignored (the policy requires them)'
        req += [c for c in extra if c not in req]
    return req, note


# ----------------------------------------------------------------------------- expected items (P0-01)
def item_identity(check_id, it):
    u = CHECK_UNITS.get(check_id, 'note')
    if u in ('note', 'pitched-note', 'tie'):
        return it.get('note')
    if u.startswith('staff-measure'):
        if it.get('part') is None or it.get('measure') is None:
            return None
        return f"{it['part']}|{it.get('staff') or 1}|{it['measure']}"
    return it.get('event')


def expected_items(check_id, sc, sel, mrange):
    """the ids a complete run of `check_id` over the delivered scope must contain - derived from the canonical
    score and the scope, never from the report (P0-01). staff-measure units come from the parts' staves x the bars
    of the scope, so a staff with NO recognised event is still expected (missed notes are found per region)."""
    u = CHECK_UNITS.get(check_id, 'note')
    out = set()
    inr = (lambda m: True) if not mrange else (lambda m: mrange[0] <= m <= mrange[1])
    if u == 'staff-measure':
        for p in sc['parts']:
            if p['id'] in sel:
                for s in range(1, int(p.get('staves', 1)) + 1):
                    out |= {f"{p['id']}|{s}|{m}" for m in range(len(sc['measures'])) if inr(m)}
        return out
    for e in sc['events']:
        if e['part'] not in sel or not inr(e['measure']):
            continue
        if u == 'staff-measure-with-events':
            out.add(f"{e['part']}|{e['staff']}|{e['measure']}")
            continue
        if e['rest'] or e.get('grace'):
            continue
        for n in e['notes']:
            if u == 'pitched-note' and n.get('unpitched'):
                continue
            if u == 'tie' and n.get('tie') not in ('start', 'continue'):
                continue
            out.add(n['id'])
    return out


def _na_valid(check_id, it, sc, notes_by_id):
    rule = NA_RULES.get(check_id)
    if not rule or rule not in str(it.get('reason', '')):
        return False
    if check_id == 'hollowcheck':
        import music
        from score import F
        e = notes_by_id.get(it.get('note'), (None,))[0]
        return e is not None and not music.is_hollow(F(e['dur']), e.get('tuplet'), e.get('type'), e.get('dots'))
    return False


# ----------------------------------------------------------------------------- resolutions (P0-02)
def item_fingerprint(check_id, rule_version, it, sc, job_root=None):
    """everything a resolution answers: the check and its rule version, the item, what was observed and expected,
    the box, the related notation content and the page image. Any change makes a resolution void."""
    iid = item_identity(check_id, it) or f"{it.get('part')}|{it.get('staff')}|{it.get('measure')}|{it.get('kind')}"
    rel = None
    if it.get('event'):
        e = next((x for x in sc['events'] if x['id'] == it['event']), None)
        if e is not None:
            rel = (content_hash(sc, e, 'pitch'), content_hash(sc, e, 'rhythm'))
    elif it.get('part') is not None and it.get('measure') is not None:
        rel = sha(sorted((content_hash(sc, e, 'pitch'), content_hash(sc, e, 'rhythm')) for e in sc['events']
                         if e['part'] == it['part'] and e['measure'] == it['measure']
                         and e['staff'] == (it.get('staff') or e['staff'])))
    return sha(dict(check=check_id, rule=rule_version, item=iid, kind=it.get('kind'), observed=it.get('observed'),
                    expected=it.get('expected'), bbox=it.get('bbox'), related=rel,
                    page=page_signature(sc, it.get('page'))))


def load_resolutions(check_dir):
    """3.0 store: {check_id: [record, ...]}. Pre-3.0 dicts keyed by note|kind carry no fingerprint: not loaded
    (they must be confirmed again - P0-02)."""
    p = os.path.join(check_dir or '.', 'resolutions.json')
    if not os.path.exists(p):
        return {}
    data = json.load(open(p))
    if not isinstance(data, dict) or data.get('_schema') != 'csa-resolutions/3':
        return {}
    return {k: v for k, v in data.items() if not k.startswith('_') and isinstance(v, list)}


def valid_resolution(check_id, rule_version, it, sc, resolutions, job_root=None):
    """the record that still answers THIS diagnostic, or None (one function for tiles, status, release, risk)"""
    fp = item_fingerprint(check_id, rule_version, it, sc, job_root)
    for r in resolutions.get(check_id, []):
        if r.get('fingerprint') == fp and r.get('rule_version') == rule_version:
            if it.get('state') != 'FLAGGED' and evidence_state(job_root, r.get('evidence')) != 'ok':
                continue                  # an item the check could not look at needs equivalent evidence
            return r
    return None


RESOLUTION_KINDS = ('false-positive', 'accepted', 'fixed', 'checked-by-hand')


def make_resolution(check_id, rule_version, it, sc, as_, reason, reviewer, evidence=None, job_root=None):
    """one resolution record bound to the item's fingerprint (P0-02). FLAGGED items: a reason of what was seen.
    SKIPPED / UNAVAILABLE / ERROR items (the check could not look): equivalent evidence is required - the image
    that was compared by hand - and the kind is checked-by-hand."""
    if as_ not in RESOLUTION_KINDS:
        raise ValueError(f'resolution kind: one of {RESOLUTION_KINDS}')
    if not (reason or '').strip():
        raise ValueError('a resolution needs a reason (what was seen on the page)')
    if it.get('state') == 'PASS':
        raise ValueError('a passed item needs no resolution')
    if it.get('state') != 'FLAGGED':
        if as_ != 'checked-by-hand':
            raise ValueError(f'item state {it.get("state")}: the check did not look at it - resolve as checked-by-hand '
                             'with the evidence compared')
        ok, why = evidence_ok(job_root, evidence)
        if not ok:
            raise ValueError(why)
    elif evidence is not None:
        ok, why = evidence_ok(job_root, evidence)
        if not ok:
            raise ValueError(why)
    return dict(fingerprint=item_fingerprint(check_id, rule_version, it, sc, job_root), rule_version=rule_version,
                item=item_identity(check_id, it), state=it.get('state'), kind=it.get('kind'),
                observed=it.get('observed'), expected=it.get('expected'), resolution=as_, reason=reason,
                evidence=evidence, reviewer=reviewer, at=now())


def save_resolutions(check_dir, check_id, records):
    from common import write_json_atomic
    p = os.path.join(check_dir, 'resolutions.json')
    data = json.load(open(p)) if os.path.exists(p) else {}
    if data.get('_schema') != 'csa-resolutions/3':
        old = {k: v for k, v in data.items() if not k.startswith('_')}
        data = {'_schema': 'csa-resolutions/3', '_legacy_ignored': old} if old else {'_schema': 'csa-resolutions/3'}
    lst = data.setdefault(check_id, [])
    fps = {r['fingerprint'] for r in records}
    data[check_id] = [r for r in lst if r.get('fingerprint') not in fps] + records
    os.makedirs(check_dir, exist_ok=True)
    write_json_atomic(p, data, indent=1)
    return p


# ----------------------------------------------------------------------------- check coverage (P0-01)
def check_coverage(cid, rep, sc, sel, mrange, resolutions, rule_version=None, job_root=None):
    """-> list of blockers for one required check report against the expected item set"""
    from score import content_revision
    bl = []
    if rep is None:
        return [dict(code='E_CHECK_NOT_RUN', message=f'required check {cid} has no report')]
    if rep.get('score_revision') != content_revision(sc):
        return [dict(code='E_CHECK_STALE', message=f'{cid} ran on revision {rep.get("score_revision")}, the score is '
                     f'{content_revision(sc)}: re-run the check')]
    if rule_version and rep.get('rule_version') != rule_version:
        return [dict(code='E_CHECK_STALE', message=f'{cid} report has rule version {rep.get("rule_version")}, the '
                     f'checker is {rule_version}: re-run the check')]
    exp = expected_items(cid, sc, sel, mrange)
    notes_by_id = {n['id']: (e, n) for e in sc['events'] for n in e['notes']}
    by_id, foreign = {}, 0
    for it in rep.get('items', []):
        iid = item_identity(cid, it)
        if iid is None:
            continue
        u = CHECK_UNITS.get(cid, 'note')
        if u in ('note', 'pitched-note', 'tie') and iid not in notes_by_id:
            foreign += 1
            continue
        if iid in exp:
            by_id.setdefault(iid, []).append(it)
        elif u in ('note', 'pitched-note'):     # 3.0 real run: tiecheck also reports untied notes it examined
            e = notes_by_id[iid][0]
            if e['part'] in sel and (not mrange or mrange[0] <= e['measure'] <= mrange[1]) and \
                    not (e['rest'] or e.get('grace')):
                foreign += 1
    if foreign:
        bl.append(dict(code='E_CHECK_MISATTRIBUTED', message=f'{cid}: {foreign} items name notes that are not in the '
                       'score or not of this kind - the report is not about this score'))
    missing = sorted(exp - set(by_id))
    if missing:
        bl.append(dict(code='E_CHECK_COVERAGE', message=f'{cid}: {len(missing)} of {len(exp)} expected items were not '
                       f'checked (e.g. {missing[:3]}) - run it over the whole delivered scope'))
    open_, unchecked, bad_na = 0, 0, 0
    for iid, its in by_id.items():
        states = {it['state'] for it in its}
        if 'FLAGGED' in states:
            for it in its:
                if it['state'] == 'FLAGGED' and it.get('must_resolve') and \
                        not valid_resolution(cid, rep.get('rule_version'), it, sc, resolutions, job_root):
                    open_ += 1
            continue
        if 'PASS' in states:
            continue
        if states == {'NOT_APPLICABLE'}:
            if not _na_valid(cid, its[0], sc, notes_by_id):
                bad_na += 1
            continue
        if not any(valid_resolution(cid, rep.get('rule_version'), it, sc, resolutions, job_root) for it in its):
            unchecked += 1
    if open_:
        bl.append(dict(code='E_CHECK_OPEN', message=f'{cid}: {open_} must-resolve flags without a valid resolution'))
    if unchecked:
        bl.append(dict(code='E_CHECK_UNCHECKED', message=f'{cid}: {unchecked} items SKIPPED / UNAVAILABLE / ERROR '
                       '(missing box, image or layout) - supply the data or resolve each with equivalent evidence'))
    if bad_na:
        bl.append(dict(code='E_CHECK_NA_INVALID', message=f'{cid}: {bad_na} items NOT_APPLICABLE without a reason the '
                       'policy accepts'))
    return bl


# ----------------------------------------------------------------------------- scope (P0-07, with inventory.py)
def scope_of(sc):
    return sc.get('scope') or dict(pages={}, gaps=[])


def gaps_in(sc, mrange):
    """gaps recorded in score.scope inside the delivered range (an explicit excerpt may end where a gap starts)"""
    out = []
    for g in scope_of(sc).get('gaps', []):
        if g.get('state') in ('excluded', 'filled'):
            continue
        a = g.get('after_measure')
        if mrange is None or a is None or mrange[0] <= a < mrange[1]:
            out.append(g)
    return out


def score_scope_blockers(sc, sel, mrange):
    """consistency of score.scope itself: a page marked missing/rejected without a gap is a contradiction"""
    bl = []
    for g in gaps_in(sc, mrange):
        bl.append(dict(code='E_SCOPE_GAP', message=f'page {g.get("page")} is {g.get("state")} '
                       f'({g.get("reason", "")[:80]}) inside the delivered range', page=g.get('page')))
    gpages = {str(g.get('page')) for g in scope_of(sc).get('gaps', [])}
    for pg, st in (scope_of(sc).get('pages') or {}).items():
        if st in ('expected_missing', 'rejected') and str(pg) not in gpages:
            bl.append(dict(code='E_SCOPE_INCONSISTENT', message=f'page {pg} is {st} but no gap records where it '
                           'belongs - the delivered range cannot be shown complete', page=pg))
    for g in scope_of(sc).get('part_gaps', []):
        if g.get('state') in ('excluded', 'filled'):
            continue
        a, b = g['measures']
        if g['part'] in sel and (mrange is None or not (b < mrange[0] or a > mrange[1])):
            bl.append(dict(code='E_SCOPE_PART_GAP', message=f'{g.get("name", g["part"])} missing on page '
                           f'{g["page"]} (bars {a}-{b}): {g.get("reason", "")}', page=g['page'], part=g['part']))
    return bl


# ----------------------------------------------------------------------------- release gate
def default_check_dir(job=None, job_root=None):
    if job and job.get('work'):
        return os.path.join(job['work'], 'checks')
    return os.path.join(job_root or '.', 'work', 'checks')


def rule_versions():
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'checks'))
        import pagechecks
        r = dict(pagechecks.RULES)
    except Exception:
        r = {}
    r.setdefault('sweep', '2.2.0')
    return r


def release_gate(sc, deliverable, parts=None, mrange=None, order=None, ranges=None, job_root=None,
                 required_checks=None, check_dir=None, lyrics=None, release='final', job=None, inventory=None,
                 translation=None, text_spec=None):
    """-> dict(ok, blockers=[...], ...). The ONE policy every output goes through (release.py calls it for every
    exporter; check.py status shows it). Callers cannot lower it: required checks come from the policy
    (required_checks only adds), the check directory defaults to the job's, the source kind decides which page
    checks apply, and release='checked' replaces only the review-coverage step by the sampling plan."""
    from validate import validate
    if release not in RELEASE_LEVELS:
        raise ValueError(f'release level {release!r}: one of {RELEASE_LEVELS}')
    spec = DELIVERABLES[deliverable]
    blockers, notes = [], []
    sel = parts or [p['id'] for p in sc['parts']]
    check_dir = check_dir or default_check_dir(job, job_root)
    kind = source_kind(sc, job)
    if kind is None:
        blockers.append(dict(code='E_SOURCE_UNKNOWN', message='score.meta.source_kind is not set (pdf | photo | '
                             'musicxml | manual): the gate cannot tell what the notes can be compared with'))
    elif not SOURCE_KINDS[kind]['image']:
        notes.append(SOURCE_KINDS[kind]['note'])
    # 1 scope: the score's own records, then the source inventory (inventory.py) when there is a page source
    blockers += score_scope_blockers(sc, sel, mrange)
    if kind in (None, 'pdf', 'photo'):
        import inventory as INV
        blockers += INV.scope_blockers(inventory, sc, sel, mrange, deliverable, job_root)
    # 2 internal consistency
    for d in validate(sc, sel, mrange, ranges, order=order):
        if d['severity'] == 'error' and d['code'] not in spec['ignore'] and deliverable in d.get('blocks', [deliverable]):
            blockers.append(dict(code=d['code'], message=d['message'],
                                 **{k: d[k] for k in ('part', 'measure', 'event') if k in d}))
    # 3 review coverage bound to the current content and evidence
    aspects = set(spec['aspects'])
    text_parts = None
    if deliverable == 'text':
        import textqa
        text_parts = textqa.sung_parts(sc, sel, lyrics, text_spec, inventory)
    cov = dict(events=0, reviewed=0, unreviewed=0, stale=0, no_evidence=0, evidence_changed=0)
    need_units, smp_info = None, None
    if release == 'checked' and aspects:
        import sampling
        st = sampling.state(sc, sel, mrange, check_dir, order=order, ranges=ranges, job_root=job_root)
        need_units = st['required']
        blockers += st['blockers']
        smp_info = st['summary']
    bad = {}
    for e in sc['events']:
        if e['part'] not in sel or (mrange and not mrange[0] <= e['measure'] <= mrange[1]):
            continue
        if text_parts is not None and e['part'] not in text_parts:
            continue
        asp = set(aspects)
        if e['rest']:
            asp.discard('pitch')
        if not asp:
            continue
        if need_units is not None and (e['part'], e['measure']) not in need_units:
            cov['not_required'] = cov.get('not_required', 0) + 1
            continue
        cov['events'] += 1
        st_ = review_state(sc, e, asp, job_root)
        k_ = st_.replace('-', '_')
        cov[k_] = cov.get(k_, 0) + 1
        if st_ != 'reviewed':
            bad.setdefault(st_, []).append(e['measure'])
    for st_, ms in bad.items():
        blockers.append(dict(code='E_REVIEW_' + st_.upper().replace('-', '_'), message=f'{len(ms)} events {st_} for '
                             f'{"/".join(sorted(aspects))} (bars {compress(sorted(set(ms)))})'))
    # 3b playback semantics confirmed from the print (transposition, drum keys) - MIDI / MusicXML
    if spec.get('playback'):
        for pid in sel:
            if not needs_playback_review(sc, pid):
                continue
            p = next(p for p in sc['parts'] if p['id'] == pid)
            r = p.get('playback_review') or {}
            if r.get('hash') != playback_hash(sc, pid) or not r.get('evidence') or \
                    evidence_state(job_root, r['evidence']) != 'ok':
                blockers.append(dict(code='E_REVIEW_PLAYBACK', part=pid, message=f'{pid} ({p["name"]}): transposition / '
                                     'drum keys not confirmed from the print at the current values (score.py op '
                                     'confirm_playback with evidence)'))
    # 4 required page checks: policy, coverage of the expected items, valid resolutions
    req, req_note = required_checks_for(job, deliverable, sc)
    for c in (required_checks or []):
        if c not in req and kind and SOURCE_KINDS[kind]['image']:
            req.append(c)
    if req_note:
        notes.append(req_note)
    rv = rule_versions()
    resol = load_resolutions(check_dir)
    for cid in req:
        p = os.path.join(check_dir, f'{cid}.json')
        rep = None
        if os.path.exists(p):
            try:
                rep = json.load(open(p))
            except ValueError:
                blockers.append(dict(code='E_CHECK_CORRUPT', message=f'{cid}.json is not valid JSON'))
                continue
        sel_c = text_parts if (deliverable == 'text' and text_parts is not None) else sel
        blockers += check_coverage(cid, rep, sc, sel_c, mrange, resol, rv.get(cid), job_root)
    # 5 lyrics / IPA / translation completeness (textqa.py)
    if deliverable == 'text':
        import textqa
        blockers += textqa.text_blockers(sc, sel, mrange, lyrics, translation, text_spec, inventory, job_root)
    return dict(ok=not blockers, deliverable=deliverable, release=release, blockers=blockers, review=cov,
                parts=sel, measures=list(mrange) if mrange else 'all', required_checks=req, notes=notes,
                source_kind=kind, sample=smp_info, policy=POLICY_VERSION)


def checked_stamp(gate):
    """the line printed on every page of a checked copy (and kept in the manifest) - counts, never a bound
    beyond what sampling.py computed for each part"""
    import sampling
    return sampling.stamp(gate.get('sample') or {})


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
    # 'reported' is what the checker says it looked at; whether that covers the delivered scope is decided by
    # check_coverage() against the independently derived expected item set (3.0, P0-01)
    cov = dict(reported=len(items), checked=c['PASS'] + c['FLAGGED'], **{s: c[s] for s in STATES})
    return dict(check_id=check_id, rule_version=rule_version, ruleset=RULESET, score_revision=content_revision(sc),
                source_hash=source_hash, created=now(), scope=scope or {}, params=params or {},
                coverage=cov, notes=notes or [], items=items)


def write_report(path, rep):
    from common import write_json_atomic
    write_json_atomic(path, rep, indent=1)


def summary_line(rep):
    c = rep['coverage']
    return (f"{rep['check_id']:12s} reported {c.get('reported', c.get('expected', 0)):5d}  pass {c['PASS']:5d}  flagged {c['FLAGGED']:4d}  "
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
