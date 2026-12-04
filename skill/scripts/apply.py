"""CV route: apply corrections to the detected notes by STABLE note id, then re-run the full spelling.

usage: apply.py job.json [--base notes_auto.json] [--corr corrections_cv.json] [--out notes_final.json]

corrections_cv.json (ids as printed on review sheets: "<sid>@x1234p5"; legacy v1 index keys are refused):
{
  "base": "<sha of notes_auto.json shown by this command>",      optional - warns if the detection changed
  "Bass|15|11": {
     "del":     ["x812p3", "x990p5"],                 remove false heads / other voices
     "printed": {"x1204p4": "#", "x1300p2": null},   correct the PRINTED accidental (alters are re-derived)
     "pitch":   {"x1404p6": "Cb4"},                  force the sounding pitch (locked; use for editorial cases)
     "add":     [{"x": 1681, "pos": 3, "printed": "b", "voice": 1}],   missed head (clef taken AT x)
     "tie":     ["x1500p4"], "untie": ["x1620p2"],   tie INTO this note (checked: same staff position as source)
     "voice":   {"x1700p1": 2},
     "reviewed": {"evidence": {"kind": "image", "ref": "work/review_cv/r000.png"}, "reviewer": "..."}
  }                                                   (v2.2: a staff counts as reviewed only with evidence; any
                                                       later change to its notes makes the record stale)
}
After every change the whole staff is re-spelled (key signature, bar state, ties), so a corrected accidental
also fixes the later notes it governs. Ids that do not exist are errors (nothing is written).
"""
import argparse, hashlib, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from common import load_job, wpath, clef_at, key_at, die, write_json_atomic, EXIT_BLOCKED
import music
from detect import spell_staff


def build(job, base, corr):
    errors, out = [], []
    carry = {}
    for st in base:
        c = corr.get(st['sid']) or {}
        if any(isinstance(v, list) and v and isinstance(v[0], int) for v in c.values()):
            errors.append(f'{st["sid"]}: integer indices are not accepted in v2 - use note ids (x...p...)')
            continue
        by = {n['id'].split('@')[1]: n for n in st['notes']}
        notes = [dict(n) for n in st['notes']]
        idx = {n['id'].split('@')[1]: n for n in notes}
        for k in list(c.get('del', [])):
            if k not in idx:
                errors.append(f'{st["sid"]}: del {k} not found'); continue
            notes.remove(idx[k])
        for k, v in c.get('printed', {}).items():
            if k not in idx:
                errors.append(f'{st["sid"]}: printed {k} not found'); continue
            idx[k]['det'] = v
            idx[k]['manual'] = True
        for k, v in c.get('voice', {}).items():
            if k not in idx:
                errors.append(f'{st["sid"]}: voice {k} not found'); continue
            idx[k]['voice'] = int(v)
        for k in c.get('tie', []):
            if k not in idx:
                errors.append(f'{st["sid"]}: tie {k} not found'); continue
            idx[k]['tie_prev'] = True; idx[k]['tie_manual'] = True
        for k in c.get('untie', []):
            if k not in idx:
                errors.append(f'{st["sid"]}: untie {k} not found'); continue
            idx[k]['tie_prev'] = False; idx[k]['tie_manual'] = True
        gmax = max([n.get('group', 0) for n in notes] or [0])
        for e in c.get('add', []):
            s = st['s']
            from common import pos_to_y
            x, pos = float(e['x']), int(e['pos'])
            y = pos_to_y(st['segs'], x, pos)
            near = [n for n in notes if abs(n['x'] - x) < 0.9 * s]
            gmax += 1
            n = dict(x=x, y=y, pos=pos, l=x - 0.65 * s, r=x + 0.65 * s, hollow=bool(e.get('hollow')), src='manual',
                     det=e.get('printed'), voice=int(e.get('voice', 1)), group=near[0]['group'] if near else gmax,
                     tie_prev=bool(e.get('tie')), manual=True, stem=None)
            n['id'] = f"{st['sid']}@x{int(round(x))}p{pos}"
            notes.append(n)
        notes.sort(key=lambda n: (n['x'], -n['pos']))
        t = dict(st, clef=st['clef'], key=st['key'])
        spell_staff(job, t, notes, st['bars'], carry.get(st['part']))
        for k, v in c.get('pitch', {}).items():
            if k not in idx and not any(n['id'].endswith('@' + k) for n in notes):
                errors.append(f'{st["sid"]}: pitch {k} not found'); continue
            n = next(n for n in notes if n['id'].endswith('@' + k))
            step, alter, octave = music.parse_pitch(v)
            if (step, octave) != (n['letter'], n['octave']):
                errors.append(f'{st["sid"]}: pitch {k}={v} is not on that staff position '
                              f'({n["letter"]}{n["octave"]} under {n["clef"]}) - wrong id, wrong clef, or use del+add')
                continue
            n['alter'], n['locked'], n['why'] = alter, True, 'manual'
            n['pitch'] = music.pitch_str(step, alter, octave)
            n['midi'] = music.midi_number(step, octave, alter)
        for n in notes:
            if n.get('tie_manual') and n.get('tie_rejected'):
                errors.append(f'{st["sid"]}: tie into {n["id"]} has no earlier note on the same staff position')
        carry[st['part']] = {(n['voice'], n['letter'], n['octave']): n['alter'] for n in notes if n.get('tie_next_open')}
        rec = dict(st, notes=notes)
        rec.pop('review', None)
        if c.get('reviewed'):          # v2.2: {"reviewed": {"evidence": {"kind": "image", "ref": "work/review_cv/r000.png"},
            import qa                  #                    "reviewer": "..."}} - bound to the corrected notes
            ok, why = qa.evidence_ok(os.path.dirname(job['_path']), c['reviewed'].get('evidence'))
            if not ok:
                errors.append(f'{st["sid"]}: reviewed: {why}')
            rec['review'] = dict(hash=qa.cv_hash(rec), evidence=c['reviewed'].get('evidence'),
                                 reviewer=c['reviewed'].get('reviewer', 'unknown'), at=qa.now())
        out.append(rec)
    unknown = set(corr) - {st['sid'] for st in base} - {'base', '_comment'}
    for u in unknown:
        errors.append(f'corrections for unknown staff {u!r}')
    return out, errors


def checks(job, fin):
    lo, hi = job['pitch_range']
    print('--- range outliers / editorial reasons to look again')
    for st in fin:
        for n in st['notes']:
            if n['pos'] <= lo + 2 or n['pos'] >= hi - 2:
                print(f"  {st['sid']} {n['id'].split('@')[1]} {n['pitch']} (near the edge of the staff range)")
            if n.get('why') == 'tie-conflict':
                print(f"  {st['sid']} {n['id'].split('@')[1]} printed accidental differs from the tied note")
            if n.get('acc_unmatched'):
                print(f"  {st['sid']} {n['id'].split('@')[1]} an accidental glyph next to this chord matched no head")
    total = sum(len(st['notes']) for st in fin)
    print(f'--- {total} notes, {sum(1 for st in fin for n in st["notes"] if n.get("tie_prev"))} tie continuations')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job'); ap.add_argument('--base', default='notes_auto.json')
    ap.add_argument('--corr', default='corrections_cv.json'); ap.add_argument('--out', default='notes_final.json')
    a = ap.parse_args()
    job = load_job(a.job)
    bp = wpath(job, a.base)
    base = json.load(open(bp))
    sha = hashlib.sha256(open(bp, 'rb').read()).hexdigest()[:12]
    cp = wpath(job, a.corr)
    corr = json.load(open(cp)) if os.path.exists(cp) else {}
    if corr.get('base') and corr['base'] != sha:
        print(f'WARNING: corrections were written for detection {corr["base"]}, now {sha}: ids are positional '
              '(x, staff position) so most still match; unmatched ones are reported as errors below')
    fin, errors = build(job, base, corr)
    for e in errors:
        print('ERROR', e)
    if errors:
        print('nothing written')
        sys.exit(EXIT_BLOCKED)
    write_json_atomic(wpath(job, a.out), fin)
    # 3.0 (rc3, P0-04): record which detection these notes were made from (cvqa.py binds a release to it)
    import qa
    write_json_atomic(wpath(job, a.out) + '.meta.json',
                      dict(base_file=os.path.basename(bp), base_sha=qa.file_sha(bp), out_sha=qa.file_sha(wpath(job, a.out)),
                           corrections_sha=qa.file_sha(cp) if os.path.exists(cp) else None, at=qa.now()), indent=1)
    print(f'detection {sha} + {sum(1 for k in corr if k not in ("base", "_comment"))} staves corrected -> {wpath(job, a.out)}')
    checks(job, fin)


if __name__ == '__main__':
    main()
