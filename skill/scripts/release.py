"""Release controller (3.0, P0-01 / P0-05 / P0-08): the ONE path by which any output becomes formal.

Every exporter (overlay.py, midi.py build + audio, guide.py, score.py export --formal) goes through:
  1 begin      lock, recover an interrupted earlier run, and mark outputs whose inputs changed as STALE NOW
               (before anything can fail - an early failure never leaves an outdated file looking current)
  2 preflight  qa.release_gate (policy, source-kind checks, inventory scope, reviews / sample, text) + the frozen
               plan (plan.py) + derived quality (an output made from another output is never better than it)
  3 candidates written to work/staging/RUN/, read back and verified by the exporter, hashed here
  4 commit     files moved to their names, manifest written, then ONE index record appended to
               out/releases/index.json. The index record is the commit point: a formal-named file without a
               current committed record is not formal (status shows UNCOMMITTED; the next run renames it STALE).

Formality is never read from a file name alone: `release.py status` recomputes every record's lineage (score
content of its parts and bars, lyrics, translation, inventory, plan, check reports, resolutions, sampling plan,
job settings, source file) and the files' hashes.

usage:
  release.py status job.json [--json]      every record: CURRENT / STALE (why) / MISSING / UNCOMMITTED files
  release.py sweep job.json                rename every outdated formal file to NAME.STALE.ext (index updated)
"""
import argparse, json, os, sys, uuid
sys.path.insert(0, os.path.dirname(__file__))
import qa

SCHEMA = 'csa-releases/1'
LEVEL_RANK = {'DRAFT': 0, 'CHECKED': 1, 'FINAL': 2}
LEVEL_OF = {'final': 'FINAL', 'checked': 'CHECKED', 'draft': 'DRAFT'}
# 3.0.0-rc4 (P0-03): formal PDFs are CURRENT only after the page-by-page visual review of THESE bytes
PDF_KINDS = ('names', 'text', 'names-cv', 'guide')


def visual_problems(job_root, job, rec):
    """[] when every formal PDF of the record has a programmatic review (annotated copies) and a visual review of
    every required page, both bound to the file's current hash; the required page set was frozen at commit"""
    if rec.get('kind') not in PDF_KINDS or rec.get('level') not in ('FINAL', 'CHECKED'):
        return []
    import pdfreview as PRV
    probs = []
    req = rec.get('visual_required') or {}
    for f in rec['files']:
        if f.get('role') == 'manifest' or not f['path'].lower().endswith('.pdf'):
            continue
        p = os.path.join(job_root, f['path'])
        if not os.path.exists(p):
            continue                                   # MISSING is reported by record_state
        rp = PRV.record_path(job, p)
        rv = json.load(open(rp)) if os.path.exists(rp) else {}
        if rv.get('pdf_sha') != PRV.sha_file(p):
            probs.append(f'{f["path"]}: no review of this file (pdfreview.py check / tiles / visual)')
            continue
        if rec['kind'] != 'guide':
            prog = rv.get('programmatic') or {}
            if not prog.get('ok') or prog.get('version') != PRV.REVIEW_VERSION:
                probs.append(f'{f["path"]}: programmatic PDF review not passed {prog.get("classes")}')
        pages = req.get(f['path'])
        if pages is None:
            # a pre-rc4 record: the page set is rebuilt from the file and its manifest (the same rule commit uses)
            try:
                if rec['kind'] == 'guide':
                    from pypdf import PdfReader
                    pages = list(range(1, len(PdfReader(p).pages) + 1))
                else:
                    man = json.load(open(os.path.join(job_root, rec['manifest']))) if rec.get('manifest') else {}
                    pages = PRV.content_pages(job, p, man)
            except Exception as ex:
                probs.append(f'{f["path"]}: the page set to review cannot be determined ({ex})')
                continue
        vis = rv.get('visual') or {}
        miss = [pg for pg in pages if str(pg) not in vis]
        if miss:
            probs.append(f'{f["path"]}: visual review missing for pages {miss[:20]}' + (' ...' if len(miss) > 20 else ''))
        for pg in pages:
            v = vis.get(str(pg))
            if not v:
                continue
            ip = os.path.join(job_root, v.get('image', ''))
            if not os.path.exists(ip) or qa.file_sha(ip) != v.get('image_sha'):
                probs.append(f'{f["path"]}: page {pg}: the reviewed image is missing or changed')
    return probs


class ReleaseError(Exception):
    pass


# ----------------------------------------------------------------------------- index
def index_path(job_root):
    return os.path.join(job_root, 'out', 'releases', 'index.json')


def load_index(job_root):
    p = index_path(job_root)
    if not os.path.exists(p):
        return dict(schema=SCHEMA, records=[])
    ix = json.load(open(p))
    if ix.get('schema') != SCHEMA:
        raise ReleaseError(f'{p}: schema {ix.get("schema")} is not {SCHEMA}')
    return ix


def save_index(job_root, ix):
    from common import write_json_atomic
    os.makedirs(os.path.dirname(index_path(job_root)), exist_ok=True)
    write_json_atomic(index_path(job_root), ix, indent=1)


def rel(job_root, p):
    return os.path.relpath(os.path.abspath(p), job_root)


def suffixed(final, tag):
    root, ext = os.path.splitext(final)
    return f'{root}.{tag}{ext}'


def name_for(final, level):
    return final if level == 'FINAL' else suffixed(final, level)


# ----------------------------------------------------------------------------- lineage
def _sha_or_none(path):
    return qa.file_sha(path) if path and os.path.exists(path) else None


def score_scope_hash(sc, parts, mrange):
    """the part of score.json an output depends on: its parts' metadata and events (reviews included, because a
    revoked review changes what may be released), the source description, and the measure table of its bars"""
    sel = set(parts or [p['id'] for p in sc['parts']])
    ev = [e for e in sc['events'] if e['part'] in sel and (not mrange or mrange[0] <= e['measure'] <= mrange[1])]
    meta = {k: sc['meta'].get(k) for k in ('source_kind', 'page_images', 'source_sha', 'divisi')}
    return qa.sha(dict(parts=[p for p in sc['parts'] if p['id'] in sel], events=ev, meta=meta,
                       measures=[m for m in sc.get('measures', []) if not mrange or mrange[0] <= m.get('index', 0) <= mrange[1]],
                       scope=sc.get('scope')))


def input_files(job, deliverable, level):
    """files whose change makes an output of this deliverable outdated"""
    w = job['work']
    fs = dict(job=job['_path'], inventory=os.path.join(w, 'score_inventory.json'),
              plan=os.path.join(w, 'deliverables.json'), resolutions=os.path.join(w, 'checks', 'resolutions.json'),
              source=job.get('pdf'))
    for c in qa.CHECK_UNITS:
        fs[f'check:{c}'] = os.path.join(w, 'checks', f'{c}.json')
    if level == 'CHECKED':
        fs['sample_plan'] = os.path.join(w, 'checks', 'sample_plan.json')
        fs['sample_results'] = os.path.join(w, 'checks', 'sample_results.json')
    if deliverable in ('text', 'guide'):
        fs['lyrics'] = os.path.join(w, 'lyrics_final.json')
        fs['translation'] = os.path.join(w, 'translation.json')
    return fs


def _report_sha(path):
    """a check report's content without its run time: re-running a check that finds exactly the same made every
    output STALE (3.0 rc3); rule version, scope, coverage and every item still count"""
    if not path or not os.path.exists(path):
        return None
    try:
        d = json.load(open(path, encoding='utf-8'))
    except (ValueError, OSError):
        return qa.file_sha(path)
    if isinstance(d, dict):
        d = {k: v for k, v in d.items() if k != 'created'}
    return 'c:' + qa.sha(d)


def _plan_sha(path):
    """the plan's frozen content (answers + deliverables), not its state: rc4 (厝 real run) - setting the plan to
    DELIVERED rewrote deliverables.json and so made every delivered output STALE"""
    if not path or not os.path.exists(path):
        return None
    try:
        d = json.load(open(path, encoding='utf-8'))
    except (ValueError, OSError):
        return qa.file_sha(path)
    return 'p:' + qa.sha(dict(answers=d.get('answers'), deliverables=d.get('deliverables')))


def lineage(job, deliverable, level, sc=None, parts=None, mrange=None, extra=None):
    files = {k: (_report_sha(v) if k.startswith('check:') else _plan_sha(v) if k == 'plan' else _sha_or_none(v))
             for k, v in input_files(job, deliverable, level).items()}
    return dict(deliverable=deliverable, parts=parts, measures=list(mrange) if mrange else None, policy=qa.POLICY_VERSION,
                score=score_scope_hash(sc, parts, mrange) if sc is not None else None,
                files=files, extra=extra or {})


def _diff(a, b, pre=''):
    out = []
    for k in sorted(set(a) | set(b)):
        x, y = a.get(k), b.get(k)
        if isinstance(x, dict) and isinstance(y, dict):
            out += _diff(x, y, pre + k + '.')
        elif x != y:
            out.append(pre + k)
    return out


def record_state(job_root, job, rec, ix=None, sc_cache=None):
    """-> (state, reasons). CURRENT | STALE | MISSING | SUPERSEDED | DRAFT"""
    if rec.get('state') in ('superseded', 'stale'):
        return rec['state'].upper(), rec.get('stale_reasons', [])
    for f in rec['files']:
        p = os.path.join(job_root, f['path'])
        if not os.path.exists(p):
            return 'MISSING', [f['path']]
        if qa.file_sha(p) != f['sha']:
            return 'STALE', [f'{f["path"]} was changed after the release']
    lin = rec['lineage']
    if rec.get('derived_from'):
        ix = ix or load_index(job_root)
        src = next((r for r in ix['records'] if r['id'] == rec['derived_from']), None)
        if src is None:
            return 'STALE', ['source record missing']
        st, why = record_state(job_root, job, src, ix, sc_cache)
        if st not in ('CURRENT', 'DRAFT'):
            return 'STALE', [f'source {src["id"]} is {st}'] + why
        cur = dict(lin, files={k: _sha_or_none(os.path.join(job_root, k)) for k in lin['files']},
                   extra={k: _sha_or_none(os.path.join(job_root, k)) for k in lin.get('extra', {})},
                   policy=qa.POLICY_VERSION)
    else:
        sc = None
        if lin.get('score') is not None:
            sc_path = os.path.join(job['work'], 'score.json')
            if sc_cache is not None and 'sc' in sc_cache:
                sc = sc_cache['sc']
            elif os.path.exists(sc_path):
                from score import load
                sc = load(sc_path)
                if sc_cache is not None:
                    sc_cache['sc'] = sc
            if sc is None:
                return 'STALE', ['score.json missing']
        mr = tuple(lin['measures']) if lin.get('measures') else None
        cur = lineage(job, lin['deliverable'], rec['level'], sc, lin.get('parts'), mr, lin.get('extra'))
    d = _diff(lin, cur)
    if d:
        return 'STALE', [f'changed: {x}' for x in d]
    vp = visual_problems(job_root, job, rec)
    if vp:
        return 'PENDING_VISUAL_REVIEW', vp
    return ('DRAFT' if rec['level'] == 'DRAFT' else 'CURRENT'), []


def mark_stale(job_root, job, ix, rec, reasons, state='stale', keep=()):
    """rename the record's formal files NAME.STALE.ext and record why (paths in keep belong to a newer release)"""
    moved = []
    for f in rec['files']:
        p = os.path.join(job_root, f['path'])
        if f['path'] not in keep and os.path.exists(p) and qa.file_sha(p) == f['sha']:
            q = suffixed(p, 'STALE')
            os.replace(p, q)
            moved.append(rel(job_root, q))
    rec['state'] = state
    rec['stale_reasons'] = reasons
    rec['stale_at'] = qa.now()
    rec['stale_files'] = moved
    return moved


def sweep(job_root, job, only=None):
    """mark every committed record whose lineage no longer matches as stale. only: set of final paths"""
    ix = load_index(job_root)
    cache, out = {}, []
    for rec in ix['records']:
        if rec.get('state') != 'committed':
            continue
        if only is not None and not (set(rec['finals']) & only):
            continue
        st, why = record_state(job_root, job, rec, ix, cache)
        if st in ('STALE', 'MISSING'):
            out.append((rec['id'], st, why, mark_stale(job_root, job, ix, rec, why)))
    if out:
        save_index(job_root, ix)
    return out


def formal_files_without_record(job_root, ix):
    """files on disk under out/ whose names look formal but that no current committed record holds"""
    held = {f['path'] for r in ix['records'] if r.get('state') == 'committed' for f in r['files']}
    out = []
    for dp, _, fns in os.walk(os.path.join(job_root, 'out')):
        if os.path.abspath(dp).startswith(os.path.abspath(os.path.dirname(index_path(job_root)))):
            continue
        for fn in fns:
            if any(t in fn for t in ('.STALE.', '.DRAFT.', '.manifest.json')):
                continue
            r = rel(job_root, os.path.join(dp, fn))
            if r not in held:
                out.append(r)
    return out


# ----------------------------------------------------------------------------- the controller
class Release:
    """with Release(job_root, job, 'midi', [out1, out2], parts=..., mrange=..., level='final') as R:
           gate = R.preflight(sc, order=...)
           for final in R.finals: write R.candidate(final); R.verified(final, ok, details)
           R.commit(manifest)"""

    def __init__(self, job_root, job, deliverable, finals, parts=None, mrange=None, level='final',
                 allow_draft=False, derived_from=None, extra=None, kind=None):
        if level not in LEVEL_OF or level == 'draft':
            raise ValueError(f'level {level!r}: final | checked (drafts: allow_draft=True)')
        self.root, self.job, self.deliverable = job_root, job, deliverable
        self.kind = kind or deliverable
        self.finals = [os.path.abspath(f) for f in finals]
        if len(set(self.finals)) != len(self.finals):
            raise ReleaseError('duplicate output names in one release')
        self.parts, self.mrange, self.level = parts, mrange, LEVEL_OF[level]
        self.allow_draft, self.derived_from, self.extra = allow_draft, derived_from, extra or {}
        self.run = uuid.uuid4().hex[:12]
        self.staging = os.path.join(job['work'], 'staging', self.run)
        self.journal = os.path.join(job['work'], 'staging', f'{self.run}.journal.json')
        self.lock = os.path.join(job['work'], 'staging', '.release.lock')
        self.gate, self.sc, self.checks = None, None, {}
        self.result = None

    # -- 1 begin
    def __enter__(self):
        os.makedirs(os.path.dirname(self.lock), exist_ok=True)
        try:
            fd = os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, self.run.encode()); os.close(fd)
        except FileExistsError:
            raise ReleaseError(f'another release is running ({self.lock}); if none is, remove the lock file')
        try:
            self.recover()
            self.invalidated = sweep(self.root, self.job, only={rel(self.root, f) for f in self.finals} |
                                     {rel(self.root, name_for(f, 'CHECKED')) for f in self.finals})
            # a file at an output name that no committed release holds has no lineage: it is never left looking
            # like this run's result (renamed now, before anything can fail)
            ix = load_index(self.root)
            held = {f['path'] for r in ix['records'] if r.get('state') == 'committed' for f in r['files']}
            for f in self.finals:
                for p in (f, name_for(f, 'CHECKED')):
                    if os.path.exists(p) and rel(self.root, p) not in held:
                        os.replace(p, suffixed(p, 'STALE'))
                        self.invalidated.append(('unrecorded', 'STALE', ['no release record'], [rel(self.root, suffixed(p, 'STALE'))]))
            os.makedirs(self.staging, exist_ok=True)
            self._journal('begun')
        except Exception:
            os.remove(self.lock)
            raise
        return self

    def __exit__(self, et, ev, tb):
        import shutil
        try:
            if self.result is None:
                self._journal('failed', error=repr(ev) if ev else 'no commit')
            shutil.rmtree(self.staging, ignore_errors=True)
            if self.result is not None or ev is None:
                if os.path.exists(self.journal):
                    os.remove(self.journal)
        finally:
            if os.path.exists(self.lock):
                os.remove(self.lock)
        return False

    def _journal(self, state, **kw):
        from common import write_json_atomic
        write_json_atomic(self.journal, dict(run=self.run, state=state, deliverable=self.deliverable,
                                             finals=[rel(self.root, f) for f in self.finals], at=qa.now(), **kw))

    def recover(self):
        """an earlier run that died between moving files and writing the index left formal-named files that no
        record holds: they are renamed NAME.STALE.ext (never left looking current)"""
        d = os.path.join(self.job['work'], 'staging')
        ix = load_index(self.root)
        held = {f['path'] for r in ix['records'] if r.get('state') == 'committed' for f in r['files']}
        for fn in os.listdir(d) if os.path.isdir(d) else []:
            if not fn.endswith('.journal.json'):
                continue
            j = json.load(open(os.path.join(d, fn)))
            for m in j.get('moved', []):
                p = os.path.join(self.root, m['path'])
                if m['path'] not in held and os.path.exists(p) and qa.file_sha(p) == m['sha']:
                    os.replace(p, suffixed(p, 'STALE'))
            os.remove(os.path.join(d, fn))

    # -- 2 preflight
    def _part_names(self):
        sc = self.sc
        if sc is None:
            # 3.0 real run: guide.py preflights without a score object; the plan names parts as the user did
            try:
                from score import load as _load
                from common import wpath as _wp
                sp = _wp(self.job, 'score.json')
                # rc3: the CV route has no score.json; score.load die()s (SystemExit), which 'except Exception'
                # did not catch, so a CV-route release stopped here before its gate ran
                sc = _load(sp) if os.path.exists(sp) else {}
            except Exception:
                sc = {}
        return {p['id']: p.get('name') for p in (sc or {}).get('parts', [])}

    def preflight(self, sc=None, layers=None, extra_blockers=None, **gate_kw):
        import plan as PL, inventory as INV
        self.sc = sc
        blockers, notes = [], []
        try:
            pl = PL.load(self.job)
        except PL.PlanError as e:
            pl, blockers = None, [dict(code='E_PLAN_INVALID', message=str(e))]
        inv = INV.load(self.job) if os.path.exists(INV.path_of(self.job)) else None
        inv_sha = INV.binding_shas(self.job)
        if sc is not None and self.deliverable in qa.DELIVERABLES:
            g = qa.release_gate(sc, self.deliverable, self.parts, self.mrange, job_root=self.root, job=self.job,
                                inventory=inv, release=self.level.lower(), **gate_kw)
        else:
            g = dict(ok=True, blockers=[], notes=[], deliverable=self.deliverable, policy=qa.POLICY_VERSION)
        g['blockers'] = blockers + list(extra_blockers or []) + g['blockers'] + PL.plan_blockers(pl, self.kind, self.parts, self.mrange,
                                                                   self.level.lower(), inv_sha, names=self._part_names())
        if self.derived_from is not None:
            g['blockers'] += self._derived_blockers()
        if pl is not None and layers is not None and self.kind == 'text':
            # the copy must carry the layers the user asked for (an IPA-only copy is not the planned IPA +
            # translation copy)
            want = set()
            for d in pl.get('deliverables', []):
                if d['kind'] == 'text' and PL.covers(d, self.parts, self.mrange, self._part_names()):
                    o = d.get('options') or {}
                    want |= {k for k in ('ipa', 'translation') if o.get(k)}
            miss = sorted(k for k in want if not layers.get(k))
            if miss:
                g['blockers'].append(dict(code='E_PLAN_LAYER_MISSING', message=f'the plan asks for {miss} in this copy'))
        g['ok'] = not g['blockers']
        g['notes'] = g.get('notes', []) + notes
        self.gate = g
        return g

    def _derived_blockers(self):
        """P0-08: the source output must be committed, current, and at least as good as what is asked"""
        ix = load_index(self.root)
        src = source_record(self.root, ix, self.derived_from)
        if src is None:
            return [dict(code='E_DERIVED_NO_SOURCE', message=f'{self.derived_from} is not a committed release (make '
                         'it through its exporter first; a file from elsewhere has no lineage)')]
        if LEVEL_RANK[src['level']] < LEVEL_RANK[self.level]:
            return [dict(code='E_DERIVED_QUALITY', message=f'source is {src["level"]}; a derived output cannot be '
                         f'{self.level}')]
        st, why = record_state(self.root, self.job, src, ix)
        if st != 'CURRENT':
            return [dict(code='E_DERIVED_SOURCE_' + st, message=f'{src["id"]}: {st} {why[:3]}')]
        self.source = src
        return []

    # -- 3 candidates
    def candidate(self, final):
        return os.path.join(self.staging, f'{self.finals.index(os.path.abspath(final)):03d}-' + os.path.basename(final))

    def verified(self, final, ok, details=None):
        """the exporter's own readback result for this candidate"""
        self.checks[os.path.abspath(final)] = dict(ok=bool(ok), details=details)

    # -- 4 commit
    def commit(self, manifest=None, problems=None):
        """-> dict(status FINAL|CHECKED|DRAFT|FAILED, outputs, record). All-or-nothing over the finals."""
        if self.gate is None:
            raise ReleaseError('preflight was not run')
        problems = list(problems or [])
        outs = []
        for f in self.finals:
            c = self.candidate(f)
            chk = self.checks.get(f)
            if not os.path.exists(c) or os.path.getsize(c) == 0:
                problems.append(f'{os.path.basename(f)}: no candidate written')
            elif chk is None:
                problems.append(f'{os.path.basename(f)}: not read back / verified')
            elif not chk['ok']:
                problems.append(f'{os.path.basename(f)}: readback failed')
        ok = self.gate['ok'] and not problems
        status = self.level if ok else ('DRAFT' if self.allow_draft else 'FAILED')
        ix = load_index(self.root)
        moved = []
        if status != 'FAILED':
            for f in self.finals:
                c = self.candidate(f)
                if not os.path.exists(c):
                    continue
                dest = name_for(f, status)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                s = qa.file_sha(c)
                os.replace(c, dest)
                moved.append(dict(path=rel(self.root, dest), sha=s, bytes=os.path.getsize(dest), final=rel(self.root, f)))
                self._journal('moving', moved=moved)
        # older records for these names: superseded (their files were overwritten or are of another level)
        finals_rel = {rel(self.root, f) for f in self.finals}
        for r in ix['records']:
            if r.get('state') == 'committed' and set(r['finals']) & finals_rel:
                if status in ('FAILED', 'DRAFT'):
                    if not self.gate['ok']:
                        # the current inputs do not support a formal output (e.g. evidence changed, policy
                        # tightened): the older file must not keep looking current
                        mark_stale(self.root, self.job, ix, r, ['release gate now fails: ' + ', '.join(
                            sorted({b['code'] for b in self.gate['blockers']}))[:300]])
                    # a gate that passes with a failed readback keeps the older file: its inputs are unchanged
                    # (begin() already renamed it if they were not)
                    continue
                mark_stale(self.root, self.job, ix, r, [f'superseded by {self.run}'], state='superseded',
                           keep={m['path'] for m in moved})
        rec = None
        if moved:
            lin = self._lineage()
            rec = dict(id=self.run, created=qa.now(), deliverable=self.deliverable, kind=self.kind, level=status,
                       state='committed', finals=sorted(finals_rel), files=moved, lineage=lin,
                       derived_from=getattr(self, 'source', {}).get('id') if self.derived_from else None,
                       gate=dict(ok=self.gate['ok'], blockers=[b['code'] for b in self.gate['blockers']][:50],
                                 policy=self.gate.get('policy'), sample=self.gate.get('sample')),
                       problems=problems, skill_version=qa.SKILL_VERSION)
            if manifest is not None:
                man = dict(manifest, status=status, release_id=self.run, lineage=lin, files=moved, problems=problems,
                           release_gate=self.gate, tools=qa.tool_versions())
                mp = os.path.splitext(name_for(self.finals[0], status))[0] + '.manifest.json'
                # 3.0 real run: 'x.mp3' made from 'x.mid' wrote the MIDI's x.manifest.json over it - a manifest
                # another current release holds gets this release's kind in its name instead
                held = {f['path'] for r in ix['records'] if r.get('state') == 'committed'
                        and not (set(r['finals']) & finals_rel) for f in r.get('files', [])}
                if rel(self.root, mp) in held:
                    mp = os.path.splitext(name_for(self.finals[0], status))[0] + f'.{self.kind}.manifest.json'
                qa.write_manifest(mp, man)
                rec['manifest'] = rel(self.root, mp)
                if status != 'DRAFT':
                    # the manifest is part of the release: hashed with it
                    rec['files'].append(dict(path=rel(self.root, mp), sha=qa.file_sha(mp), bytes=os.path.getsize(mp),
                                             final=None, role='manifest'))
            if self.kind in PDF_KINDS and status in ('FINAL', 'CHECKED'):
                # rc4 (P0-03): freeze the pages that need a look (every page carrying added text, appendix pages
                # included; every page of a guide); the release is PENDING_VISUAL_REVIEW until they are reviewed
                import pdfreview as PRV
                vr = {}
                for m in moved:
                    if not m['path'].lower().endswith('.pdf'):
                        continue
                    pth = os.path.join(self.root, m['path'])
                    if self.kind == 'guide':
                        from pypdf import PdfReader
                        vr[m['path']] = list(range(1, len(PdfReader(pth).pages) + 1))
                    else:
                        vr[m['path']] = PRV.content_pages(self.job, pth, manifest or {})
                rec['visual_required'] = vr
                rec['visual_state'] = 'PENDING_VISUAL_REVIEW'
            ix['records'].append(rec)
            save_index(self.root, ix)                            # <- commit point
            self._journal('committed')
        else:
            save_index(self.root, ix)
        self.result = dict(status=status, outputs=moved, record=rec, problems=problems,
                           blockers=self.gate['blockers'], invalidated=self.invalidated)
        return self.result

    def _lineage(self):
        if self.derived_from is not None:
            src_files = {f['path']: f['sha'] for f in self.source['files']}
            ex = {rel(self.root, v): _sha_or_none(v) for v in self.extra.values()} if self.extra else {}
            return dict(deliverable=self.deliverable, source=self.source['id'], files=src_files, extra=ex,
                        policy=qa.POLICY_VERSION)
        return lineage(self.job, self.deliverable, self.level, self.sc, self.parts, self.mrange, self.extra)


def source_record(job_root, ix, path):
    r_ = rel(job_root, path)
    for r in reversed(ix['records']):
        if r.get('state') == 'committed' and any(f['path'] == r_ for f in r['files']):
            return r
    return None


# ----------------------------------------------------------------------------- 3.0.1 (P0-02): expected set
FORMATS = {'names': ('.pdf',), 'text': ('.pdf',), 'guide': ('.pdf',), 'midi': ('.mid', '.midi'),
           'audio': ('.mp3', '.wav', '.ogg', '.flac', '.m4a'), 'musicxml': ('.musicxml', '.mxl', '.xml')}
MODES = ('full', 'focus', 'minus')


def _score_facts(job, cache):
    """score parts {id: part} + name -> id map + parts with lyrics (score events or the inventory)"""
    if 'facts' not in cache:
        facts = dict(parts={}, ids={}, lyric=set(), inv=None)
        sc_path = os.path.join(job['work'], 'score.json')
        try:
            sc = json.load(open(sc_path))
            for p in sc.get('parts', []):
                facts['parts'][p['id']] = p
                facts['ids'][p['id']] = p['id']
                facts['ids'][p.get('name')] = p['id']
            facts['lyric'] = {e['part'] for e in sc.get('events', []) if e.get('lyrics')}
        except (OSError, ValueError, KeyError):
            pass
        try:
            import inventory as INV
            facts['inv'] = INV.load(job)
        except Exception:
            facts['inv'] = None
        for ip in (facts['inv'] or {}).get('parts', []):
            pid = facts['ids'].get(ip.get('name'))
            if pid and ip.get('lyrics') and ip.get('role', 'voice') == 'voice':
                facts['lyric'].add(pid)
        cache['facts'] = facts
    return cache['facts']


def _planned_parts(d, facts):
    dp = d.get('parts')
    if isinstance(dp, str):
        dp = [] if dp.strip().lower() in ('', 'all') else [x.strip() for x in dp.split(',') if x.strip()]
    if not dp:
        return sorted(facts['parts'])
    return [facts['ids'].get(x, x) for x in dp]


def _covers_measures(d, lin):
    want = d.get('measures', 'all')
    have = (lin or {}).get('measures')
    if not have:
        return True
    if want in (None, 'all'):
        return False
    return have[0] <= want[0] and want[1] <= have[1]


def _divisi_lanes(d, pl, facts, parts):
    """sub-part ids the plan asks for: options.divisi of the deliverable, else the plan's divisi answer
    ('written' = none, 'split:S,A' = those parts, anything else = every part the inventory marks as divided)"""
    v = (d.get('options') or {}).get('divisi') or (pl.get('answers') or {}).get('divisi')
    n = int((d.get('options') or {}).get('divisi_n') or 2)
    if not v or v == 'written':
        return {pid: [pid] for pid in parts}
    if isinstance(v, str) and v.startswith('split:'):
        div = {facts['ids'].get(x.strip(), x.strip()) for x in v.split(':', 1)[1].split(',') if x.strip()}
    else:
        div = {facts['ids'].get(ip.get('name')) for ip in (facts['inv'] or {}).get('parts', [])
               if ip.get('divisi') and ip.get('role', 'voice') == 'voice'}
    return {pid: ([f'{pid}d{k + 1}' for k in range(n)] if pid in div else [pid]) for pid in parts}


def _manifest(job_root, rec):
    m = rec.get('manifest')
    if not m:
        return None
    try:
        return json.load(open(os.path.join(job_root, m)))
    except (OSError, ValueError):
        return None


def expected_set(job_root, job, pl, d, cur, cache):
    """3.0.1 (P0-02): the outputs one planned deliverable needs, each with the CURRENT record that supplies it.
    -> list of dict(what=..., ok=bool, why=...). cur: CURRENT committed records of this kind at the planned level.
    names / musicxml: every planned part; text: every planned part with lyrics; guide: all of those together;
    midi: one full mix plus a focus and a minus-one file per line (divisi sub-parts are lines; accompaniment has
    no minus-one) for the planned practice modes (options.modes, default all three); audio: one rendering of
    each of those MIDI files in the planned format (options.format, default mp3). Every supplier must cover the
    planned bars, carry the planned options (naming system, transposition, IPA / translation layers) and have
    files of the kind's format."""
    facts = _score_facts(job, cache)
    parts = _planned_parts(d, facts)
    opts = d.get('options') or {}
    kind = d['kind']
    fmt = FORMATS[kind]
    items = []

    def ok_files(r, exts):
        return any(f['path'].lower().endswith(exts) for f in r['files'])

    def suppliers(pid=None):
        out = []
        for r in cur:
            lin = r.get('lineage') or {}
            rp = lin.get('parts')
            if pid is not None and rp and pid not in rp:
                continue
            if not _covers_measures(d, lin) or not ok_files(r, fmt):
                continue
            ex = lin.get('extra') or {}
            if kind == 'names':
                nm = ex.get('naming') or {}
                if opts.get('naming') and nm.get('system') not in (None, opts['naming']):
                    continue
                trp = [q for q in ([pid] if pid else parts) if (facts['parts'].get(q) or {}).get('transpose')]
                if trp and opts.get('transposing') and nm.get('transposing', 'written') != opts['transposing']:
                    continue
            if kind == 'text':
                ly = ex.get('layers') or {}
                if opts.get('ipa') and not ly.get('ipa'):
                    continue
                if opts.get('translation') and opts['translation'] != 'none' and not ly.get('translation'):
                    continue
            out.append(r)
        return out

    if kind in ('names', 'musicxml'):
        for pid in parts:
            sup = suppliers(pid)
            items.append(dict(what=f'{kind} {pid}', ok=bool(sup), by=[r['id'] for r in sup],
                              why='' if sup else 'no current output for this part with the planned bars / options'))
    elif kind == 'text':
        for pid in [p for p in parts if p in facts['lyric']]:
            sup = suppliers(pid)
            items.append(dict(what=f'text {pid}', ok=bool(sup), by=[r['id'] for r in sup],
                              why='' if sup else 'no current text output for this part (planned layers / bars)'))
    elif kind == 'guide':
        need = {p for p in parts if p in facts['lyric']}
        sup = suppliers()
        have = set()
        for r in sup:
            have |= set((r.get('lineage') or {}).get('parts') or need)
        items.append(dict(what='guide', ok=bool(sup) and need <= have, by=[r['id'] for r in sup],
                          why='' if sup and need <= have else f'guide missing parts {sorted(need - have)}'))
    elif kind in ('midi', 'audio'):
        modes = opts.get('modes') or (pl.get('answers') or {}).get('modes') or list(MODES)
        md = next((x for x in pl.get('deliverables', []) if x['kind'] == 'midi'), d)
        lanes = _divisi_lanes(md, pl, facts, parts)
        want = []
        if 'full' in modes:
            want.append(('full', None))
        for pid in parts:
            acc = (facts['parts'].get(pid) or {}).get('role') == 'accompaniment'
            for ln in lanes[pid]:
                if 'focus' in modes:
                    want.append(('focus', ln))
                if 'minus' in modes and not acc:
                    want.append(('minus', ln))
        # which current MIDI file is which (from the 3.0.1 manifest: mode + lane per file)
        mids = {}
        midi_cur = cur if kind == 'midi' else cache.get(('cur', 'midi'), [])
        for r in midi_cur:
            lin = r.get('lineage') or {}
            if lin.get('parts') and not set(parts) <= set(lin['parts']):
                continue
            if not _covers_measures(md, lin):
                continue
            man = _manifest(job_root, r) or {}
            for o in man.get('outputs') or []:
                if o.get('mode'):
                    mids.setdefault((o['mode'], o.get('lane')), o.get('path') or o.get('file'))
        audio_src = {}
        if kind == 'audio':
            afmt = '.' + str(opts.get('format') or 'mp3').lstrip('.').lower()
            for r in cur:
                if not ok_files(r, (afmt,)):
                    continue
                man = _manifest(job_root, r) or {}
                if man.get('source_midi'):
                    audio_src[man['source_midi']] = r['id']
        for mode, ln in want:
            label = f'{kind} {mode}' + (f' {ln}' if ln else '')
            mp = mids.get((mode, ln))
            if kind == 'midi':
                items.append(dict(what=label, ok=bool(mp), by=[mp] if mp else [],
                                  why='' if mp else 'no current MIDI file for this practice mode and line'))
            else:
                rid = audio_src.get(mp) if mp else None
                items.append(dict(what=label, ok=bool(rid), by=[rid] if rid else [],
                                  why='' if rid else ('no current MIDI file to render' if not mp else
                                                      f'no current {opts.get("format") or "mp3"} rendering of {mp}')))
    return items


def plan_status(job_root, job, pl, detail=False):
    """one row per planned deliverable: 'CURRENT LEVEL (n outputs)' only when EVERY output of the Expected
    Deliverable Set (expected_set) is supplied by a CURRENT record and no committed output of the kind at the
    planned level is stale or waiting (3.0.0: names / midi / musicxml part coverage only - a missing text PDF,
    a missing focus / minus-one file or audio rendering still read DELIVERED). detail=True adds the item list."""
    ix = load_index(job_root)
    cache = {}
    out = []
    # current MIDI records first: audio items are renderings of specific MIDI files
    states = {}
    for r in ix['records']:
        if r.get('state') == 'committed':
            states[r['id']] = record_state(job_root, job, r, ix, cache)[0]
    for d in pl.get('deliverables', []):
        need = LEVEL_RANK[LEVEL_OF[d['release']]]
        recs = [r for r in ix['records'] if r['kind'] == d['kind'] and LEVEL_RANK.get(r.get('level'), -1) >= need]
        committed = [r for r in recs if r.get('state') == 'committed']
        cur = [r for r in committed if states.get(r['id']) == 'CURRENT']
        cache[('cur', d['kind'])] = cur
    for d in pl.get('deliverables', []):
        need = LEVEL_RANK[LEVEL_OF[d['release']]]
        recs = [r for r in ix['records'] if r['kind'] == d['kind'] and LEVEL_RANK.get(r.get('level'), -1) >= need]
        committed = [r for r in recs if r.get('state') == 'committed']
        if d['kind'] == 'audio' and ('cur', 'midi') not in cache:
            cache[('cur', 'midi')] = [r for r in ix['records'] if r['kind'] == 'midi' and r.get('state') == 'committed'
                                      and states.get(r['id']) == 'CURRENT']
        cur = cache[('cur', d['kind'])]
        bad = [(states[r['id']].lower(), r) for r in committed if states.get(r['id']) != 'CURRENT']
        last = {}
        for r in recs:
            if r.get('files'):
                last[r['files'][0]['path']] = r
        covered = set()
        for r in cur:
            rp = (r.get('lineage') or {}).get('parts')
            covered |= {'*'} if not rp else set(rp)
        gone = [r for r in last.values() if r.get('state') == 'stale' and (r.get('lineage') or {}).get('parts')
                and '*' not in covered and not set(r['lineage']['parts']) <= covered]
        items = expected_set(job_root, job, pl, d, cur, cache)
        miss = [x for x in items if not x['ok']]
        if not committed:
            best = 'missing'
        elif bad:
            st, r = bad[0]
            best = f'{st} ({r["id"]}: {r["files"][0]["path"]})'
        elif gone:
            r = gone[0]
            best = f'stale ({r["id"]}: {r["files"][0]["path"]} not regenerated)'
        elif not items:
            best = 'incomplete: the plan expects no output of this kind for these parts'
        elif miss:
            best = (f'incomplete: {len(miss)} of {len(items)} expected outputs missing, e.g. '
                    + '; '.join(f'{x["what"]} ({x["why"]})' for x in miss[:3]))
        else:
            lv = min((r['level'] for r in cur), key=lambda x: LEVEL_RANK[x])
            best = f'CURRENT {lv} ({len(items)} expected outputs)'
        out.append((d, best, items) if detail else (d, best))
    return out


def print_status(job_root, job, as_json=False):
    ix = load_index(job_root)
    cache, rows = {}, []
    for r in ix['records']:
        st, why = record_state(job_root, job, r, ix, cache)
        rows.append(dict(id=r['id'], kind=r['kind'], level=r['level'], state=st, why=why[:5],
                         files=[f['path'] for f in r['files']]))
    unc = formal_files_without_record(job_root, ix)
    if as_json:
        print(json.dumps(dict(records=rows, uncommitted=unc), indent=1))
        return rows, unc
    for x in rows:
        print(f'{x["id"]} {x["kind"]:8s} {x["level"]:7s} {x["state"]:10s} {", ".join(x["files"][:3])}'
              + (f'  <- {"; ".join(x["why"])}' if x['why'] else ''))
    for u in unc:
        print(f'UNCOMMITTED {u}  (no current release record: not a formal output)')
    return rows, unc


def main():
    from common import load_job
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['status', 'sweep']); ap.add_argument('job'); ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    job = load_job(a.job)
    root = os.path.dirname(job['_path'])
    if a.cmd == 'status':
        print_status(root, job, a.json)
    else:
        for rid, st, why, moved in sweep(root, job):
            print(f'{rid}: {st} -> {moved} ({"; ".join(why[:3])})')


if __name__ == '__main__':
    main()
