"""Stage one of the 3.0 workflow: the source inventory - what the whole score holds, read page by page, before
anyone chooses what to generate. It is also the canonical EXPECTED SCOPE every release is checked against (P0-07).

usage:
  inventory.py init job.json                 skeleton from render.py + staves.py: every PDF page, its overview image
                                             (hashed), staff count per system; classes and parts still to fill in
  inventory.py set job.json PATCH.json       merge facts read from the pages (classes, systems, parts, bars, work data)
  inventory.py viewed job.json PAGES         record that these pages' overview images were looked at (hash bound)
  inventory.py check job.json                completeness: every page classified and viewed at the current image,
                                             every music page with systems, parts and printed bar ranges
  inventory.py show job.json                 the short report for the user (stage one)

work/score_inventory.json (schema csa-inventory/1):
  source: {pdf, sha, kind: pdf|photo|musicxml|manual, pages}
  work: {title, composer, lyricist, edition, language, notes}            (null = unknown, never guessed)
  pages: {"7": {class: music|cover|front|text|blank|missing|unreadable, printed: "5", movement: "1",
                viewed: {image, sha}, systems: [{bars: [first, last] (printed numbers),
                parts: [{name, staves, lyrics: true|false, verses: 1}]}], notes}}
  movements: [{id, title, pages: [first, last]}]
  parts: [{name, role: voice|accompaniment, staves, transposing, percussion, divisi, lyrics, language}]
  risks: [{page, system, bars, what}]          feasibility: {deliverable: "ok" | "needs X" | "not possible: why"}
  status: reading | complete
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import qa

SCHEMA = 'csa-inventory/1'
CLASSES = ('music', 'cover', 'front', 'text', 'blank', 'missing', 'unreadable')


def path_of(job):
    return os.path.join(job['work'], 'score_inventory.json')


def load(job):
    p = path_of(job)
    if not os.path.exists(p):
        return None
    inv = json.load(open(p))
    if inv.get('schema') != SCHEMA:
        raise ValueError(f'{p}: schema {inv.get("schema")} is not {SCHEMA}')
    return inv


def save(job, inv):
    from common import write_json_atomic
    write_json_atomic(path_of(job), inv, indent=1)


def completeness(inv, job_root=None):
    """-> list of problems; [] = the inventory may be used as the expected scope"""
    if inv is None:
        return ['no source inventory (inventory.py init / set / check): stage one was not done']
    out = []
    for pg, rec in sorted(inv.get('pages', {}).items(), key=lambda x: int(x[0])):
        c = rec.get('class')
        if c not in CLASSES:
            out.append(f'page {pg}: not classified ({"|".join(CLASSES)})')
            continue
        v = rec.get('viewed') or {}
        if c not in ('missing',) and not v.get('sha'):
            out.append(f'page {pg}: not viewed (inventory.py viewed)')
        elif v.get('image') and job_root is not None and qa.file_sha(os.path.join(job_root, v['image'])) != v['sha']:
            out.append(f'page {pg}: the image that was viewed changed - view it again')
        if c == 'music':
            if not rec.get('systems'):
                out.append(f'page {pg}: music page without systems')
            for k, s in enumerate(rec.get('systems') or []):
                b = s.get('bars')
                if not (isinstance(b, list) and len(b) == 2 and all(isinstance(x, int) for x in b) and b[0] <= b[1]):
                    out.append(f'page {pg} system {k + 1}: printed bar range [first, last] missing')
                if not s.get('parts'):
                    out.append(f'page {pg} system {k + 1}: parts missing')
    names = [p.get('name') for p in inv.get('parts', [])]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        out.append(f'parts with the same name {dup}: give each a distinct name (e.g. "Bass 1", "Bass 2")')
    return out


def page_fingerprints(pdf):
    """3.0 (rc3, P0-02): read the PDF itself (pypdf - not render.py's page_info, not the page images) and
    return one id per page: sha of its content stream(s) and of every image / form XObject it draws, plus its
    size. A scanned page's content stream is the same on every page ('draw image 0'); the image bytes are
    not. None if the file cannot be read."""
    import hashlib
    try:
        from pypdf import PdfReader
        r = PdfReader(pdf)
    except Exception:
        return None
    out = []

    def xobjs(res, h, depth=0):
        if res is None or depth > 4:
            return
        xo = res.get('/XObject')
        if xo is None:
            return
        xo = xo.get_object()
        for k in sorted(xo.keys()):
            o = xo[k].get_object()
            try:
                h.update(o.get_data() if o.get('/Subtype') != '/Image' else o._data)
            except Exception:
                h.update(repr(sorted(o.keys())).encode())
            if o.get('/Subtype') == '/Form':
                xobjs(o.get('/Resources'), h, depth + 1)

    for pg in r.pages:
        h = hashlib.sha256()
        h.update(repr([round(float(x), 1) for x in pg.mediabox]).encode())
        c = pg.get_contents()
        if c is not None:
            h.update(c.get_data())
        res = pg.get('/Resources')
        xobjs(res.get_object() if res is not None else None, h)
        out.append(h.hexdigest()[:16])
    return out


def source_blockers(inv, job_root=None):
    """3.0 (rc3, P0-02): the inventory against the ACTUAL source file, checked independently of the
    pipeline that wrote it - file hash now, page count and per-page ids read from the PDF itself:
    missing pages (in the PDF, not in the inventory), extra pages, pages whose id changed (another scan /
    reordered / replaced), duplicated music pages (one scan twice) and pages without a recorded id."""
    if inv is None:
        return []
    src = inv.get('source') or {}
    if src.get('kind', 'pdf') != 'pdf':
        return []
    pdf = src.get('pdf')
    if pdf and not os.path.isabs(pdf) and job_root:
        pdf = os.path.join(job_root, pdf)
    bl = []
    if not pdf or not os.path.exists(pdf):
        return [dict(code='E_INVENTORY_SOURCE', message=f'the source PDF {src.get("pdf")} is not there: the inventory '
                     'cannot be checked against it')]
    sha = qa.file_sha(pdf)
    if src.get('sha') and sha and not sha.startswith(src['sha']) and not src['sha'].startswith(sha[:len(src['sha'])]):
        bl.append(dict(code='E_INVENTORY_SOURCE', message=f'the PDF changed since the inventory was made (sha {sha[:16]} '
                       f'now, {src["sha"]} recorded)'))
    fp = page_fingerprints(pdf)
    if fp is None:
        return bl + [dict(code='E_INVENTORY_SOURCE', message='the source PDF cannot be read to verify its pages')]
    n = len(fp)
    pages = inv.get('pages') or {}
    keys = sorted(int(k) for k in pages)
    if int(src.get('pages') or 0) != n:
        bl.append(dict(code='E_INVENTORY_PAGES', message=f'the PDF has {n} pages, the inventory says {src.get("pages")}'))
    miss = [p for p in range(1, n + 1) if p not in keys]
    extra = [p for p in keys if p < 1 or p > n]
    if miss:
        bl.append(dict(code='E_INVENTORY_PAGES', message=f'{len(miss)} PDF pages are not in the inventory: {miss[:12]}'))
    if extra:
        bl.append(dict(code='E_INVENTORY_PAGES', message=f'inventory pages that the PDF does not have: {extra[:12]}'))
    unconf, changed = [], []
    for p in keys:
        if p in extra:
            continue
        rec = pages[str(p)]
        pid = rec.get('page_id')
        if not pid and rec.get('class') == 'missing':
            continue                  # a page the source lacks (its place in the PDF holds no score page)
        if not pid:
            unconf.append(p)
        elif pid != fp[p - 1]:
            changed.append(p)
    if changed:
        bl.append(dict(code='E_INVENTORY_PAGE_CHANGED', message=f'pages whose content in the PDF is not what was inventoried '
                       f'(replaced, re-scanned or reordered): {changed[:12]}'))
    if unconf:
        bl.append(dict(code='E_INVENTORY_PAGE_UNCONFIRMED', message=f'{len(unconf)} pages without a recorded page id '
                       f'(inventory.py ids after viewing them): {unconf[:12]}'))
    seen = {}
    for p in keys:
        if p in extra or pages[str(p)].get('class') != 'music':
            continue
        seen.setdefault(fp[p - 1], []).append(p)
    dups = [v for v in seen.values() if len(v) > 1 and not all(pages[str(x)].get('duplicate_ok') for x in v)]
    if dups:
        bl.append(dict(code='E_INVENTORY_DUPLICATE', message=f'music pages with identical content (one page scanned '
                       f'twice?): {dups[:4]} - set duplicate_ok on them if the print really repeats the page'))
    return bl


VERIFY_ONLY = ('page_id',)        # per-page fields that bind the inventory to the PDF, not facts about the music


def facts_sha(inv):
    """3.0 (rc3): what the user's goals were confirmed against - the inventory's FACTS (classes, systems, bars,
    parts, work data, viewed images), not bookkeeping (view times, the PDF page ids recorded for verification)."""
    import copy, hashlib
    d = copy.deepcopy(inv)
    for k in ('created', 'status'):
        d.pop(k, None)
    (d.get('source') or {}).pop('pages_in_pdf', None)
    for rec in (d.get('pages') or {}).values():
        for f in VERIFY_ONLY:
            rec.pop(f, None)
        if isinstance(rec.get('viewed'), dict):
            rec['viewed'].pop('at', None)
    return 'facts:' + hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def binding_shas(job):
    """the inventory identities a plan confirmation may hold: the facts hash (rc3 confirmations), the file hash
    (2.x/rc1/rc2 confirmations) and the file hash as it was before rc3's verification-only fields were added
    (so recording page ids does not undo the user's confirmation; any change of a FACT still does)"""
    import hashlib
    p = path_of(job)
    if not os.path.exists(p):
        return None
    inv = json.load(open(p))
    out = {facts_sha(inv), qa.file_sha(p)}
    legacy = json.loads(json.dumps(inv))
    (legacy.get('source') or {}).pop('pages_in_pdf', None)
    for rec in (legacy.get('pages') or {}).values():
        for f in VERIFY_ONLY:
            rec.pop(f, None)
    out.add(hashlib.sha256(json.dumps(legacy, ensure_ascii=False, indent=1).encode()).hexdigest()[:16])
    return out


def _measure_pages(sc):
    by = {}
    for m in sc['measures']:
        by.setdefault(str(m.get('page')), []).append(m['i'])
    return by


def scope_blockers(inv, sc, sel, mrange, deliverable=None, job_root=None):
    """the delivered range against the SOURCE (not against what the reading produced):
    - the inventory exists, is complete and describes this source
    - every music page of the job's range whose bars meet the delivery is in the score with the right bar count
    - every delivered part the print shows in a system has notes or rests from the reading in each of its bars
      (a staff the engine skipped - or filled with its own whole rests (score.scope part_gaps) - is missing)
    - a missing / unreadable page inside the delivered range blocks (an explicit excerpt beside it does not)"""
    bl = []
    probs = completeness(inv, job_root)
    if probs:
        return [dict(code='E_INVENTORY_INCOMPLETE', message='; '.join(probs[:4]) + (f' (+{len(probs) - 4})' if len(probs) > 4 else ''))]
    bl += source_blockers(inv, job_root)
    src = (sc.get('meta') or {}).get('source_sha')
    if src and inv['source'].get('sha') and src != inv['source']['sha']:
        bl.append(dict(code='E_INVENTORY_SOURCE', message='the inventory describes another source file than the score'))
    pname = {p['id']: p['name'] for p in sc['parts']}
    name2id = {}
    for p in sc['parts']:
        name2id.setdefault(p['name'], []).append(p['id'])
    for nm, ids in name2id.items():
        if len(ids) > 1 and any(i in sel for i in ids):
            bl.append(dict(code='E_SCOPE_AMBIGUOUS_PART', message=f'parts {ids} share the name {nm!r}'))
    pages = inv.get('pages', {})
    by_page = _measure_pages(sc)
    job_pages = (sc.get('scope') or {}).get('pages') or {}
    selected = [pg for pg in sorted(pages, key=int) if not job_pages or pg in job_pages or int(pg) in job_pages]
    # where the delivered bars are (by page order) - an excerpt only answers for its own pages
    if mrange:
        dpages = sorted({int(sc['measures'][i].get('page') or 0) for i in range(mrange[0], mrange[1] + 1)})
        lo_p, hi_p = (dpages[0], dpages[-1]) if dpages else (None, None)
    else:
        lo_p = hi_p = None
    events = {}
    for e in sc['events']:
        if e['part'] in sel:
            events.setdefault((e['part'], e['staff'], e['measure']), []).append(e)
    filler = {(g['part'], m) for g in (sc.get('scope') or {}).get('part_gaps', []) if g.get('state') not in ('filled', 'excluded')
              for m in range(g['measures'][0], g['measures'][1] + 1)}
    for pg in selected:
        rec = pages[pg]
        c = rec['class']
        inside = lo_p is None or lo_p <= int(pg) <= hi_p
        if c in ('missing', 'unreadable'):
            if inside or (mrange and lo_p is not None and lo_p < int(pg) < hi_p):
                bl.append(dict(code='E_SCOPE_SOURCE_MISSING', page=int(pg), message=f'page {pg} is {c} in the source '
                               'inside the delivered range: recover it, or deliver an excerpt that does not cross it'))
            continue
        if c != 'music' or not inside:
            continue
        ms = by_page.get(pg, [])
        want = sum(s['bars'][1] - s['bars'][0] + 1 for s in rec['systems'])
        if len(ms) != want:
            bl.append(dict(code='E_SCOPE_MEASURES', page=int(pg), message=f'page {pg}: the print has {want} bars, the '
                           f'score {len(ms)} - bars missing or duplicated'))
            continue
        k = 0
        for si, s in enumerate(rec['systems']):
            nb = s['bars'][1] - s['bars'][0] + 1
            sys_ms = ms[k:k + nb]
            k += nb
            for pr in s['parts']:
                ids = [i for i in name2id.get(pr['name'], []) if i in sel]
                for pid in ids:
                    for st in range(1, int(pr.get('staves', 1)) + 1):
                        miss = [m for m in sys_ms if (mrange is None or mrange[0] <= m <= mrange[1])
                                and (not events.get((pid, st, m)) or (pid, m) in filler)]
                        if miss:
                            bl.append(dict(code='E_SCOPE_PART_MISSING', page=int(pg), part=pid,
                                           message=f'page {pg} system {si + 1}: {pname[pid]} staff {st} has no read notes '
                                           f'or rests in {len(miss)} bars ({qa.compress(miss)}) that the print shows'))
    # a delivered part the inventory never mentions cannot be checked against the source
    inv_names = {pr['name'] for rec in pages.values() for s in rec.get('systems') or [] for pr in s.get('parts', [])}
    for pid in sel:
        if pname.get(pid) not in inv_names:
            bl.append(dict(code='E_SCOPE_UNKNOWN_PART', part=pid, message=f'{pid} ({pname.get(pid)}) does not appear in '
                           'the inventory systems: name the part as the inventory does'))
    return bl


# ----------------------------------------------------------------------------- CLI
def cmd_init(a):
    from common import load_job
    job = load_job(a.job)
    if os.path.exists(path_of(job)) and not a.force:
        sys.exit(f'{path_of(job)} exists (--force rebuilds the skeleton; facts already entered are lost)')
    info = json.load(open(os.path.join(job['work'], 'page_info.json')))
    root = os.path.dirname(job['_path'])
    st_p = os.path.join(job['work'], 'staves.json')
    staves = json.load(open(st_p)) if os.path.exists(st_p) else {}
    pages = {}
    for k, v in info.items():
        if k.startswith('_'):
            continue
        ov = os.path.join('work', 'overview', f'ov-{int(k):03d}.png')
        pages[str(int(k))] = dict(class_guess='music' if staves.get(str(k)) or staves.get(k) else None,
                                  overview=ov if os.path.exists(os.path.join(root, ov)) else None,
                                  staves_detected=len(staves.get(str(k)) or staves.get(k) or []))
    fp = page_fingerprints(job['pdf']) if (job.get('source') or {}).get('kind', 'pdf') == 'pdf' else None
    if fp:
        for k, rec in pages.items():
            if int(k) <= len(fp):
                rec['page_id'] = fp[int(k) - 1]
    inv = dict(schema=SCHEMA, source=dict(pdf=job['pdf'], sha=(info.get('_pdf') or {}).get('sha'),
                                          kind=(job.get('source') or {}).get('kind', 'pdf'), pages=len(pages)),
               work=dict(title=None, composer=None, lyricist=None, edition=None, language=None), pages=pages,
               movements=[], parts=[], risks=[], feasibility={}, status='reading', created=qa.now())
    save(job, inv)
    print(f'{len(pages)} pages in the inventory skeleton; classify and view every page, then inventory.py check')


def cmd_set(a):
    from common import load_job
    job = load_job(a.job)
    inv = load(job)
    patch = json.load(open(a.patch))
    for k, v in patch.items():
        if k == 'pages':
            for pg, rec in v.items():
                inv['pages'].setdefault(str(int(pg)), {}).update(rec)
        else:
            inv[k] = v
    save(job, inv)
    print('inventory updated;', '; '.join(completeness(inv, os.path.dirname(job['_path']))[:5]) or 'complete')


def cmd_viewed(a):
    from common import load_job, parse_pages
    job = load_job(a.job)
    inv = load(job)
    root = os.path.dirname(job['_path'])
    for pg in parse_pages(a.pages, int(inv['source'].get('pages') or len(inv['pages']))):
        rec = inv['pages'].setdefault(str(pg), {})
        img = a.image.replace('NNN', f'{pg:03d}') if a.image else rec.get('overview') or os.path.join('work', 'pages', f'p-{pg:03d}.png')
        h = qa.file_sha(os.path.join(root, img))
        if not h:
            sys.exit(f'page {pg}: {img} does not exist')
        rec['viewed'] = dict(image=img, sha=h, at=qa.now())
    save(job, inv)
    print('viewed:', a.pages)


def cmd_ids(a):
    """record the PDF's own page ids for pages whose viewed image is still current (inventories made before
    rc3 have none); a page whose viewed image changed is left unconfirmed"""
    from common import load_job
    job = load_job(a.job)
    inv = load(job)
    root = os.path.dirname(job['_path'])
    fp = page_fingerprints(job['pdf'])
    if fp is None:
        sys.exit('the PDF cannot be read')
    done, skipped = 0, []
    for k, rec in inv['pages'].items():
        v = rec.get('viewed') or {}
        if int(k) > len(fp):
            skipped.append(int(k)); continue
        if v.get('image') and qa.file_sha(os.path.join(root, v['image'])) != v.get('sha'):
            skipped.append(int(k)); continue
        rec['page_id'] = fp[int(k) - 1]; done += 1
    inv['source']['pages_in_pdf'] = len(fp)
    save(job, inv)
    print(f'page ids recorded for {done} pages' + (f'; not confirmed: {sorted(skipped)}' if skipped else ''))


def cmd_check(a):
    from common import load_job
    job = load_job(a.job)
    inv = load(job)
    probs = completeness(inv, os.path.dirname(job['_path']))
    probs += [b['message'] for b in source_blockers(inv, os.path.dirname(job['_path']))]
    for p in probs:
        print(' ', p)
    if not probs and inv['status'] != 'complete':
        inv['status'] = 'complete'
        save(job, inv)
    print('COMPLETE' if not probs else f'INCOMPLETE ({len(probs)})')
    sys.exit(0 if not probs else 1)


def cmd_show(a):
    from common import load_job
    job = load_job(a.job)
    inv = load(job)
    w = inv.get('work', {})
    music = [int(p) for p, r in inv['pages'].items() if r.get('class') == 'music']
    print(f"{w.get('title') or '(title unknown)'} - {w.get('composer') or '(composer unknown)'}; "
          f"{inv['source']['pages']} pages, music on {len(music)} ({qa.compress(sorted(music))})")
    for mv in inv.get('movements', []):
        print(f"  movement {mv['id']}: {mv.get('title')} pp. {mv.get('pages')}")
    for p in inv.get('parts', []):
        print(f"  part {p['name']}: {p.get('role')}, {p.get('staves', 1)} staff" + (', lyrics' if p.get('lyrics') else '')
              + (', transposing' if p.get('transposing') else '') + (', percussion' if p.get('percussion') else ''))
    for r in inv.get('risks', [])[:20]:
        print(f"  risk p{r.get('page')} {r.get('bars')}: {r.get('what')}")
    for k, v in (inv.get('feasibility') or {}).items():
        print(f'  {k}: {v}')
    probs = completeness(inv, os.path.dirname(job['_path']))
    print('inventory', 'complete' if not probs else f'incomplete ({len(probs)} open)')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('init'); p.add_argument('job'); p.add_argument('--force', action='store_true')
    p = sp.add_parser('set'); p.add_argument('job'); p.add_argument('patch')
    p = sp.add_parser('viewed'); p.add_argument('job'); p.add_argument('pages'); p.add_argument('--image', default='')
    p = sp.add_parser('check'); p.add_argument('job')
    p = sp.add_parser('show'); p.add_argument('job')
    p = sp.add_parser('ids'); p.add_argument('job')
    a = ap.parse_args()
    dict(init=cmd_init, set=cmd_set, viewed=cmd_viewed, check=cmd_check, show=cmd_show, ids=cmd_ids)[a.cmd](a)


if __name__ == '__main__':
    main()
