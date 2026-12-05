"""Two-phase workflow (3.0): the frozen generation plan and its states.

Stage 1 reads the WHOLE score (inventory.py), then asks the user ONE round of goal questions and freezes the
answers here. Stage 2 generates, reviews and delivers exactly what this plan says; a formal (FINAL / CHECKED)
output that the plan does not contain is refused by release.py (E_PLAN_*). Drafts never need a plan.

states:  READING -> GOAL_PENDING -> GOAL_CONFIRMED -> GENERATING_AND_REVIEWING -> DELIVERED
         any state -> BLOCKED (with a reason; `resume` goes back to the state before)

usage:
  plan.py questions job.json               stage 1 end: inventory complete -> GOAL_PENDING, prints the questions
                                           (derived from the inventory: parts, lyrics, transposing / percussion
                                           parts, accompaniment, risks, deliverables that are not possible)
  plan.py confirm job.json ANSWERS.json    the user's answers -> deliverables, frozen (sha) -> GOAL_CONFIRMED
  plan.py start job.json                   -> GENERATING_AND_REVIEWING
  plan.py amend job.json ANSWERS.json --reason "..."   the user changed the goal after confirmation (history kept)
  plan.py block job.json --reason "..."    BLOCKED (e.g. a page is unreadable and the user must decide)
  plan.py resume job.json
  plan.py status job.json                  state, every planned deliverable and its release record (current /
                                           stale / missing); DELIVERED is set by release.py when all are current

work/deliverables.json (schema csa-plan/1):
  state, history[{at, from, to, reason}], inventory_sha, answers (as given), confirmed {by, at, sha},
  deliverables: [{id, kind: names|text|midi|audio|musicxml|guide, parts: [ids or names] | "all",
                  measures: "all" | [first, last] (measure indices), release: final|checked,
                  options: {...}}]          options: naming system, ipa, translation language, focus/minus mixes
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))

SCHEMA = 'csa-plan/1'
STATES = ('READING', 'GOAL_PENDING', 'GOAL_CONFIRMED', 'GENERATING_AND_REVIEWING', 'DELIVERED', 'BLOCKED')
KINDS = ('names', 'text', 'midi', 'audio', 'musicxml', 'guide')
TRANSITIONS = {
    'READING': {'GOAL_PENDING', 'BLOCKED'},
    'GOAL_PENDING': {'GOAL_CONFIRMED', 'READING', 'BLOCKED'},
    'GOAL_CONFIRMED': {'GENERATING_AND_REVIEWING', 'GOAL_CONFIRMED', 'BLOCKED'},
    'GENERATING_AND_REVIEWING': {'DELIVERED', 'GOAL_CONFIRMED', 'BLOCKED'},
    'DELIVERED': {'GOAL_CONFIRMED', 'GENERATING_AND_REVIEWING', 'BLOCKED'},
    'BLOCKED': set(STATES) - {'BLOCKED'},
}
FORMAL_STATES = ('GOAL_CONFIRMED', 'GENERATING_AND_REVIEWING', 'DELIVERED')


class PlanError(Exception):
    pass


def path_of(job):
    return os.path.join(job['work'], 'deliverables.json')


def load(job):
    p = path_of(job)
    if not os.path.exists(p):
        return None
    pl = json.load(open(p))
    if pl.get('schema') != SCHEMA:
        raise PlanError(f'{p}: schema {pl.get("schema")} is not {SCHEMA}')
    return pl


def save(job, pl):
    from common import write_json_atomic
    write_json_atomic(path_of(job), pl, indent=1)


def new_plan():
    return dict(schema=SCHEMA, state='READING', history=[], answers=None, confirmed=None, deliverables=[])


def transition(pl, to, reason=''):
    import qa
    fr = pl['state']
    if to not in TRANSITIONS[fr]:
        raise PlanError(f'state {fr} -> {to} is not allowed')
    pl['history'].append(dict(at=qa.now(), **{'from': fr}, to=to, reason=reason))
    if to == 'BLOCKED':
        pl['blocked_from'] = fr
    pl['state'] = to
    return pl


def frozen_sha(pl):
    import qa
    return qa.sha(dict(answers=pl.get('answers'), deliverables=pl.get('deliverables')))


# ----------------------------------------------------------------------------- stage 1: questions
def questions(inv):
    """the ONE round of goal questions, derived from what the inventory found (never a generic form)"""
    import inventory as INV
    q = []
    parts = inv.get('parts', [])
    voices = [p['name'] for p in parts if p.get('role') == 'voice']
    acc = [p['name'] for p in parts if p.get('role') == 'accompaniment']
    q.append(dict(id='parts', ask=f'Which parts? The score has voice parts {voices}'
                  + (f' and accompaniment {acc}' if acc else '') + '.', options=voices + acc + ['all']))
    q.append(dict(id='deliverables', ask='Which outputs? note names on the pages (names), IPA / lyrics layer (text), '
                  'translation guide (guide), practice MIDI (midi), audio (audio), MusicXML (musicxml)',
                  options=list(KINDS)))
    q.append(dict(id='modes', ask='Practice MIDI / audio: which mixes? full (everyone), focus (one line loud, per '
                  'part / sub-part), minus (one line silent, per sung part / sub-part); audio format mp3 or wav? '
                  '(default: all three, mp3)', options=['full', 'focus', 'minus', 'format:mp3', 'format:wav']))
    q.append(dict(id='naming', ask='Note-name system: letter, fixed-do, movable-do or jianpu?',
                  options=['letter', 'fixed-do', 'movable-do', 'jianpu']))
    q.append(dict(id='release', ask='Every bar reviewed (final), or risk bars + a random sample with a stated bound '
                  '(checked)?', options=['final', 'checked']))
    langs = sorted({p.get('language') for p in parts if p.get('lyrics') and p.get('language')})
    if any(p.get('lyrics') for p in parts):
        q.append(dict(id='text', ask=f'Lyrics found ({", ".join(langs) or "language not identified"}): IPA under the '
                      'lyrics? translation into which language?', options=['ipa', 'translation:<language>', 'none']))
    tr = [p['name'] for p in parts if p.get('transposing')]
    if tr:
        q.append(dict(id='transposing', ask=f'Transposing parts {tr}: label written or sounding pitch?',
                      options=['written', 'sounding']))
    dv = [p['name'] for p in parts if p.get('divisi') and p.get('role', 'voice') == 'voice']
    if dv:
        # 3.0 (rc3): a divided part needs its own lines for practice files (references/divisi.md)
        q.append(dict(id='divisi', ask=f'Parts that divide {dv}: practice MIDI / audio per sub-part (S 1 = upper, '
                      'S 2 = lower; unisons in both), or one line per written part?',
                      options=['split', 'split:<parts>', 'written']))
    mv = inv.get('movements') or []
    if len(mv) > 1:
        q.append(dict(id='measures', ask=f'{len(mv)} movements / songs: all, or which?',
                      options=['all'] + [m.get('title') or m['id'] for m in mv]))
    for r in inv.get('risks', [])[:8]:
        q.append(dict(id=f'risk:{r.get("page")}:{r.get("system")}', ask=f'page {r.get("page")}: {r.get("what")} - '
                      'how should it be handled?', options=[]))
    for d, v in (inv.get('feasibility') or {}).items():
        if v != 'ok':
            q.append(dict(id=f'feasibility:{d}', ask=f'{d}: {v}', options=['accept', 'drop']))
    return q


def deliverables_from(answers):
    """ANSWERS.json -> normalised deliverable list. Either {"deliverables": [...]} explicitly, or the short form
    {"parts": [...], "deliverables": ["names", "midi"], "naming": "...", "release": "final", "text": {...}}"""
    ds = answers.get('deliverables')
    if not ds:
        raise PlanError('answers name no deliverables')
    out = []
    for k, d in enumerate(ds):
        if isinstance(d, str):
            d = dict(kind=d)
        d = dict(d)
        if d.get('kind') not in KINDS:
            raise PlanError(f'deliverable {k}: kind {d.get("kind")!r} is not one of {KINDS}')
        d.setdefault('parts', answers.get('parts', 'all'))
        d.setdefault('measures', answers.get('measures', 'all'))
        d.setdefault('release', answers.get('release', 'final'))
        if d['release'] not in ('final', 'checked'):
            raise PlanError(f'deliverable {k}: release {d["release"]!r} (final | checked; drafts need no plan)')
        opts = dict(d.get('options') or {})
        if d['kind'] == 'names':
            opts.setdefault('naming', answers.get('naming', 'letter'))
            if answers.get('transposing'):
                opts.setdefault('transposing', answers['transposing'])
        if d['kind'] in ('midi', 'audio') and answers.get('divisi') not in (None, 'written'):
            opts.setdefault('divisi', answers['divisi'])
        if d['kind'] in ('midi', 'audio'):
            # 3.0.1 (P0-02): the practice modes are part of the goal - release.expected_set checks every file
            opts.setdefault('modes', list(answers.get('modes') or ['full', 'focus', 'minus']))
            bad = [x for x in opts['modes'] if x not in ('full', 'focus', 'minus')]
            if bad:
                raise PlanError(f'deliverable {k}: modes {bad} (full | focus | minus)')
        if d['kind'] == 'audio':
            opts.setdefault('format', answers.get('audio_format') or 'mp3')
        if d['kind'] in ('text', 'guide'):
            opts.update({k_: v for k_, v in (answers.get('text') or {}).items() if k_ not in opts})
        d['options'] = opts
        d.setdefault('id', f'{d["kind"]}-{k + 1}')
        out.append(d)
    ids = [d['id'] for d in out]
    if len(set(ids)) != len(ids):
        raise PlanError('deliverable ids must be distinct')
    return out


def confirm(pl, inv, answers, by, inv_sha, job_root=None, reason=''):
    import inventory as INV, qa
    probs = INV.completeness(inv, job_root)
    if probs:
        raise PlanError('the inventory is not complete - stage one is not finished: ' + '; '.join(probs[:5]))
    if pl['state'] not in ('GOAL_PENDING', 'GOAL_CONFIRMED', 'GENERATING_AND_REVIEWING', 'DELIVERED'):
        raise PlanError(f'cannot confirm goals in state {pl["state"]} (plan.py questions first)')
    if pl['state'] != 'GOAL_PENDING' and not reason:
        raise PlanError('the plan is already confirmed: changing it is an amendment and needs --reason')
    if not by:
        raise PlanError('confirmed_by is required (who answered the goal questions)')
    if pl.get('answers') is not None:
        pl.setdefault('previous', []).append(dict(answers=pl['answers'], deliverables=pl['deliverables'],
                                                  confirmed=pl['confirmed']))
    pl['answers'] = answers
    pl['deliverables'] = deliverables_from(answers)
    pl['inventory_sha'] = inv_sha
    pl['confirmed'] = dict(by=by, at=qa.now(), sha=frozen_sha(pl))
    transition(pl, 'GOAL_CONFIRMED', reason or 'goals confirmed')
    return pl


def plan_blockers(pl, kind, parts, mrange, release, inv_sha=None, names=None):
    """for release.py: a formal output must be one the frozen plan contains"""
    if release == 'draft':
        return []
    if pl is None:
        return [dict(code='E_PLAN_MISSING', message='no confirmed generation plan (stage one: inventory.py, then '
                     'plan.py questions / confirm) - formal outputs are made only for confirmed goals')]
    if pl['state'] not in FORMAL_STATES:
        return [dict(code='E_PLAN_NOT_CONFIRMED', message=f'plan state is {pl["state"]}')]
    if not pl.get('confirmed') or pl['confirmed'].get('sha') != frozen_sha(pl):
        return [dict(code='E_PLAN_TAMPERED', message='deliverables.json changed after confirmation (plan.py amend)')]
    out = []
    ok_shas = inv_sha if isinstance(inv_sha, (set, frozenset, list, tuple)) else ({inv_sha} if inv_sha else None)
    if ok_shas is not None and pl.get('inventory_sha') and pl['inventory_sha'] not in ok_shas:
        out.append(dict(code='E_PLAN_INVENTORY_CHANGED', message='the source inventory changed after the goals were '
                        'confirmed - show the user the change and confirm again (plan.py amend)'))
    match = [d for d in pl['deliverables'] if d['kind'] == kind and covers(d, parts, mrange, names) and
             (d['release'] == release or (d['release'] == 'checked' and release == 'final'))]
    if not match:
        out.append(dict(code='E_PLAN_SCOPE', message=f'{kind} {release} for parts {parts} bars '
                        f'{list(mrange) if mrange else "all"} is not in the confirmed plan'))
    return out


def covers(d, parts, mrange, names=None):
    """names: {part id: part name} of the score. The user's answers name parts as the inventory does ("S",
    "Bar"); the exporters pass score ids ("P1") - either form must match (3.0 real run: every formal output was
    refused E_PLAN_SCOPE because ids were compared with names)."""
    if d['parts'] != 'all':
        allowed = set(d['parts'])
        if not all(p in allowed or (names or {}).get(p) in allowed for p in parts or []):
            return False
    if d['measures'] != 'all':
        if not mrange:
            return False
        lo, hi = d['measures']
        return lo <= mrange[0] and mrange[1] <= hi
    return True


def main():
    from common import load_job, die
    import inventory as INV, qa
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['questions', 'confirm', 'amend', 'start', 'block', 'resume', 'status'])
    ap.add_argument('job'); ap.add_argument('answers', nargs='?')
    ap.add_argument('--by', default=''); ap.add_argument('--reason', default='')
    a = ap.parse_args()
    job = load_job(a.job)
    root = os.path.dirname(job['_path'])
    pl = load(job) or new_plan()
    inv = INV.load(job)
    inv_sha = INV.facts_sha(inv) if inv else None
    try:
        if a.cmd == 'questions':
            probs = INV.completeness(inv, root)
            if probs:
                die('stage one is not finished - the whole score must be read first:\n  ' + '\n  '.join(probs[:20]))
            if pl['state'] == 'READING':
                transition(pl, 'GOAL_PENDING', 'inventory complete')
            pl['questions'] = questions(inv)
            save(job, pl)
            for q in pl['questions']:
                print(f'- [{q["id"]}] {q["ask"]}' + (f'  ({" / ".join(map(str, q["options"]))})' if q['options'] else ''))
        elif a.cmd in ('confirm', 'amend'):
            if not a.answers:
                die('ANSWERS.json is required')
            confirm(pl, inv, json.load(open(a.answers)), a.by or 'user', inv_sha, root,
                    reason=a.reason if a.cmd == 'amend' else '')
            save(job, pl)
            print('GOAL_CONFIRMED:', ', '.join(f'{d["id"]} ({d["release"]})' for d in pl['deliverables']))
        elif a.cmd == 'start':
            transition(pl, 'GENERATING_AND_REVIEWING', a.reason or 'generation started'); save(job, pl)
        elif a.cmd == 'block':
            if not a.reason:
                die('--reason is required')
            transition(pl, 'BLOCKED', a.reason); save(job, pl)
        elif a.cmd == 'resume':
            if pl['state'] != 'BLOCKED':
                die('not blocked')
            transition(pl, pl.get('blocked_from') or 'READING', a.reason or 'resumed'); save(job, pl)
        else:
            import release
            full = release.plan_status(root, job, pl, detail=True)
            rows = [(d, st) for d, st, _ in full]
            # rc4 (厝 real run): DELIVERED was documented but never set - every planned deliverable CURRENT at its
            # planned level -> DELIVERED; a delivered plan whose output went stale goes back to generation
            done = bool(rows) and all(st.startswith('CURRENT') for _, st in rows)
            if pl['state'] == 'GENERATING_AND_REVIEWING' and done:
                transition(pl, 'DELIVERED', 'every planned deliverable is a current release'); save(job, pl)
            elif pl['state'] == 'DELIVERED' and not done:
                transition(pl, 'GENERATING_AND_REVIEWING', 'a delivered output is stale or missing'); save(job, pl)
            print('state:', pl['state'])
            for d, st, items in full:
                print(f'  {d["id"]:12s} {d["kind"]:8s} {d["release"]:7s} -> {st}')
                for x in [x for x in items if not x['ok']][:20]:      # 3.0.1: the Expected Deliverable Set
                    print(f'      missing {x["what"]}: {x["why"]}')
    except PlanError as e:
        die(str(e))


if __name__ == '__main__':
    main()
