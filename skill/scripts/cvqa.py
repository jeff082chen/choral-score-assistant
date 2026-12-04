"""Release QA for the traditional CV route (3.0.0-rc3, P0-04).

The CV route (detect.py -> apply.py -> notes_final.json) has no canonical score.json: it reads noteheads, not
rhythm, so it can only feed note-name copies. rc2 released such copies through the controller with an EMPTY
gate (release.preflight(None)): no inventory, no expected scope, only the per-staff review stamp checked inside
overlay.py. This module is the equivalent QA, run by the release controller for every CV-route release:

  inventory   the source inventory must exist, be complete and match the PDF itself (inventory.source_blockers)
  scope       every staff the inventory shows for a delivered part on a delivered page has a CV staff record,
              and no record claims a page/part the inventory does not show (expected-item set from the SOURCE)
  review      every staff record is reviewed with evidence at its CURRENT notes (qa.cv_hash binds pitches,
              positions and ties; any later change makes it stale)
  binding     notes_final.json must be the result of apply.py on the current notes_auto.json (the base sha
              apply.py records), so a re-detection cannot slip under an old review
"""
import json, os, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(__file__))
import qa


def _pages_of(job, n):
    from common import parse_pages
    return set(parse_pages(job['pages'], n)) if job.get('pages') else None


def expected_staves(inv, parts, pages):
    """{(part name, page): number of staves the print shows} for the delivered parts and pages"""
    out = Counter()
    for pg, rec in (inv.get('pages') or {}).items():
        if rec.get('class') != 'music' or (pages is not None and int(pg) not in pages):
            continue
        for s in rec.get('systems') or []:
            for pr in s.get('parts', []):
                if parts is None or pr['name'] in parts:
                    out[(pr['name'], int(pg))] += int(pr.get('staves', 1))
    return out


def review_state(rec):
    rv = rec.get('review')
    if not rv:
        return 'unreviewed'
    if not rv.get('evidence'):
        return 'no-evidence'
    return 'reviewed' if rv.get('hash') == qa.cv_hash(rec) else 'stale'


def blockers(job, recs, parts=None, job_root=None, notes_path=None):
    """-> list of blockers for a CV-route release of `parts` (part NAMES as the job targets name them)"""
    import inventory as INV
    bl = []
    inv = INV.load(job)
    probs = INV.completeness(inv, job_root)
    if probs:
        return [dict(code='E_INVENTORY_INCOMPLETE', message='CV route: ' + '; '.join(probs[:4]))]
    bl += INV.source_blockers(inv, job_root)
    n = int((inv.get('source') or {}).get('pages') or 0)
    pages = _pages_of(job, n)
    sel = set(parts) if parts else None
    want = expected_staves(inv, sel, pages)
    have = Counter()
    for r in recs:
        if sel is not None and r['part'] not in sel:
            continue
        if pages is not None and int(r['page']) not in pages:
            continue
        have[(r['part'], int(r['page']))] += 1
    miss = sorted(k for k in want if have[k] < want[k])
    extra = sorted(k for k in have if have[k] > want.get(k, 0))
    if miss:
        bl.append(dict(code='E_CV_SCOPE_MISSING', message=f'{len(miss)} part/page pairs where the print shows more '
                       f'staves than the CV route read: {[(p, pg, have[(p, pg)], want[(p, pg)]) for p, pg in miss[:4]]}'))
    if extra:
        bl.append(dict(code='E_CV_SCOPE_EXTRA', message=f'CV staff records the inventory does not show: '
                       f'{[(p, pg, have[(p, pg)], want.get((p, pg), 0)) for p, pg in extra[:4]]}'))
    states = Counter()
    bad = []
    for r in recs:
        if sel is not None and r['part'] not in sel:
            continue
        st = review_state(r)
        states[st] += 1
        if st != 'reviewed':
            bad.append(f'{r["sid"]} ({st})')
        elif qa.evidence_state(job_root, r['review'].get('evidence')) != 'ok':
            bad.append(f'{r["sid"]} (evidence changed)')
    if bad:
        bl.append(dict(code='E_CV_UNREVIEWED', message=f'{len(bad)} CV staves not reviewed at their current notes: {bad[:4]}'))
    # binding: notes_final.json is apply.py's output for the CURRENT detection
    meta_p = (notes_path or '') + '.meta.json'
    if notes_path and os.path.exists(meta_p):
        meta = json.load(open(meta_p))
        auto = os.path.join(os.path.dirname(notes_path), meta.get('base_file', 'notes_auto.json'))
        if meta.get('base_sha') and qa.file_sha(auto) != meta['base_sha']:
            bl.append(dict(code='E_CV_STALE', message='notes_auto.json changed after apply.py made the reviewed notes '
                           '(re-detected?): run apply.py again and review the changed staves'))
        if meta.get('out_sha') and qa.file_sha(notes_path) != meta['out_sha']:
            bl.append(dict(code='E_CV_STALE', message='notes_final.json was edited after apply.py wrote it'))
    elif notes_path:
        bl.append(dict(code='E_CV_STALE', message='notes_final.json has no apply.py record of the detection it was made '
                       'from (.meta.json): run apply.py'))
    return bl
