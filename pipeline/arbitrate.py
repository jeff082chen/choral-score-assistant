#!/usr/bin/env python3
"""Let a local vision model (Ollama) choose between the two readings of the bars no rule could settle.

usage: arbitrate.py JOB.json [--model qwen3.8:27b-q4_K_M] [--status prior] [--host http://localhost:11434] [--limit N]

Only bars whose status is in --status (default: prior = both readings have the right length and nothing else
decides) are sent: the image of the bar and the two readings, order decided by a hash. The answer A / B replaces
the reading; NEITHER leaves it and marks the bar. Measured on the benchmark (benchmarks/omr_compare): the model
picks the right reading in about nine of ten such bars without thinking, in under ten seconds each.
Every answer is kept in work/arbitration.jsonl; a re-run reuses them.
"""
import argparse, hashlib, json, os, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from page_image import MIN_SIDE, crop_of  # noqa: E402,F401  (in page_image, so that review need not load arbitration)
from jsonio import dump_atomic  # noqa: E402
import corrections  # noqa: E402
import decisions  # noqa: E402
import rules  # noqa: E402
import bars as BAR  # noqa: E402
from frozen import freeze, copied  # noqa: E402

TYPES = {F(4): 'whole', F(2): 'half', F(1): 'quarter', F(1, 2): 'eighth', F(1, 4): '16th', F(1, 8): '32nd'}
ACC = {0: '', 1: '#', -1: 'b', 2: '##', -2: 'bb'}


def as_probe_events(events, octave_up):
    """pipeline events -> the event format the benchmark prompt was measured with (rests between notes included)"""
    out = []
    for e in sorted(events, key=lambda e: F(e['onset'])):
        d = F(e['dur'])
        # the plainest spelling of the length: no triplet before a triplet, fewer dots before more
        # (a quarter is also "a dotted quarter under a triplet": 3/2 x 2/3)
        cands = [(trip, dd, name) for base, name in TYPES.items() for dd, mul in ((0, F(1)), (1, F(3, 2)), (2, F(7, 4)))
                 for trip, k in ((False, F(1)), (True, F(2, 3))) if d == base * mul * k]
        trip, dots, typ = min(cands) if cands else (False, 0, None)
        out.append(dict(rest=bool(e['rest']), type=typ or 'quarter', dots=dots, triplet=trip,
                        pitches=[f'{s}{ACC.get(int(a), "")}{int(o) + octave_up}' for s, a, o in e['pitches']],
                        tie=any(e['ties']) if e['ties'] else False))
    return out


GRACE_Q = ('This is a small piece of printed sheet music. A grace note is a note printed clearly smaller than the normal notes, '
           'often with a slash through its stem, standing just before a normal note. Does the picture show a grace note? '
           'Answer with one word: yes or no.')
GRACE_CROP = (6, 3, 4.5, 260)       # staff spaces left and right of the note, above and below the staff; height in pixels


def grace_seen(host, model, img):
    """does the model see a grace note in the picture -> 'yes' / 'no', or None when it cannot be asked.
    Asked in plain words, as it was measured (asked for a JSON object instead, the same model kept 121 of the 147
    real grace notes, not 132). The answer is read in either form: the word a local model writes, or the
    {"grace": "yes"} the session's stand-in hands back as a JSON file (bridge.py)."""
    import base64, urllib.request
    body = dict(model=model, stream=False, think=False, options=dict(temperature=0, num_predict=8),
                messages=[dict(role='user', content=GRACE_Q, images=[base64.b64encode(open(img, 'rb').read()).decode()])])
    try:
        r = json.load(urllib.request.urlopen(urllib.request.Request(
            host + '/api/chat', json.dumps(body).encode(), {'Content-Type': 'application/json'}), timeout=600))
    except Exception as e:
        print(f'grace notes: {type(e).__name__}: {e}', flush=True)
        return None
    return grace_answer(r['message']['content'])


def grace_answer(text):
    """'yes' / 'no' from the model's words or from a JSON answer ({"grace": "yes"}, "yes", true)"""
    try:
        x = json.loads(text)
        x = x.get('grace', x.get('answer')) if isinstance(x, dict) else x
        text = 'yes' if x is True else 'no' if x is False else str(x)
    except ValueError:
        pass
    return 'yes' if text.strip().strip('"\'.').lower().startswith('yes') else 'no'


def not_sent(fused, s, k, c, why, what='bar'):
    """a place the model was not asked about, for the report: page, system and staff (from 1) and the bar of the piece"""
    bar = sum(x['ncol'] for x in fused['systems'][:fused['systems'].index(s)]) + c + 1
    fused.setdefault('not_arbitrated', []).append(dict(page=s['page'], system=s['system'] + 1, staff=k + 1, bar=bar,
                                                       what=what, why=why))


def grace_notes(fused, roles, work, host, model, cache, log, page, moved=()):
    """Grace notes of the sung staves. homr reads most of them, and reads other small signs as grace notes too (about
    one in five of its grace notes is none); Audiveris reads few. So where homr read one, the model looks at the
    place: a grace note it sees stands (grace_mark='seen' keeps it through corrections.grace_both), on the note of
    the reading in use that begins at the same moment, with all the grace notes homr read before that note.
    homr's own reading is asked, not the adopted events: in a bar whose notes came from homr, grace-both has taken
    its grace notes out of them before the model is asked. Measured on the 185 places of the sung staves of the test
    scores, each judged on the page: 139 of 149 real grace notes kept, 2 of 31 misread ones (5 not to be told).
    Known to go wrong: a cue note or a small alternative note is a small note too and is answered yes; the picture
    is nine staff spaces wide, so a real grace note beside a misread one confirms it. Not asked: keyboard staves
    (homr finds few of their grace notes and misplaces them: of about 29 on two pages it placed none rightly), bars of
    cross noteheads (homr reads whole passages of them as grace notes).
    Not asked either in a bar the model moved to Audiveris (moved: (page, system, staff, col)): having compared the
    two readings there, it turned homr's down, and a grace note is not taken from it onto Audiveris's notes.
    Every place asked is counted in fused['grace_checks'] and each grace note that stands is listed for review
    (review.py). -> the counts"""
    import cv2
    crops = os.path.join(work, 'arbitration'); asked = seen = 0
    left, right, margin, height = GRACE_CROP
    for si, s in enumerate(fused['systems']):
        for k, st in enumerate(s['staves']):
            if not roles or roles[si]['staves'][k]['role'] != 'voice':
                continue
            sp = st['spacing']
            for c, b in enumerate(st['bars']):
                if b.get('unpitched') or ((s['page'], s['system'], k, c) in moved and b['source'] == 'audiveris'):
                    continue
                for h in BAR.reading(b, 'homr') or []:
                    if not h.get('grace') or not h.get('pos') or h['rest']:
                        continue
                    at = next((i for i, e in enumerate(BAR.adopted(b) or [])
                               if not e['rest'] and e['pitches'] and F(e['onset']) == F(h['onset'])), None)
                    if at is None:
                        continue
                    iid = f'grace.p{s["page"]}.s{s["system"]}.st{k}.b{c}@{h["onset"]}'
                    key = hashlib.sha1(json.dumps([iid, model, h['pos'], GRACE_Q, GRACE_CROP]).encode()).hexdigest()
                    asked += 1
                    if key in cache:
                        said = cache[key]['choice']
                    else:
                        x = h['pos'][0]
                        crop, why = crop_of(page(s['page']), lambda: (st['top'] - margin * sp, st['bottom'] + margin * sp, x - left * sp, x + right * sp))
                        if crop is None:        # the grace note stays as the rules leave it
                            asked -= 1; b['not_arbitrated'] = why; not_sent(fused, s, k, c, why, 'grace note'); continue
                        crop = cv2.resize(crop, None, fx=height / crop.shape[0], fy=height / crop.shape[0], interpolation=cv2.INTER_LANCZOS4)
                        img = os.path.join(crops, iid.replace('/', '_') + '.png'); cv2.imwrite(img, crop)
                        said = grace_seen(host, model, img)
                        if said is None:               # no such model: the grace notes stay as the rules leave them
                            return dict(asked=asked - 1, seen=seen, model=model, stopped=True)
                        log.write(json.dumps(dict(key=key, id=iid, model=model, choice=said)) + '\n'); log.flush()
                        print(f'{iid}: {said}', flush=True)
                    if said == 'yes':
                        # written to a copy: the list in use is the list of one engine's reading itself (fuse.decide),
                        # which must go on showing what that engine read
                        b['events'] = [dict(e) for e in BAR.adopted(b)]
                        e = BAR.adopted(b)[at]
                        # in the octave of the reading in use, when the two name the same note an octave apart
                        top = lambda ev: max(ev['pitches'], key=lambda p: (p[2], 'CDEFGAB'.index(p[0])))
                        up = top(e)[2] - top(h)[2] if top(e)[0] == top(h)[0] else 0
                        was = {f: e.get(f) for f in ('grace', 'grace_mark')}
                        e['grace'] = [[p[0], p[1], p[2] + up] for p in h['grace']]
                        e['grace_mark'] = 'seen'; seen += 1
                        for f in ('grace', 'grace_mark'):
                            if was[f] != e[f]:
                                decisions.note(b, 'grace-seen', f, was[f], e[f], ('homr', 'adopted', 'model'), onset=e['onset'], step='arbitrate')
    return dict(asked=asked, seen=seen, model=model)


def rerun_corrections(systems, moved):
    """The corrections are run again for the readings the model had taken over: they bring their own marks and ties.
    Only those bars (moved: (page, system, staff, col)) take what the second run makes of them; every other bar stays
    as it was before it (as fused, with the grace notes the model saw), with its decisions. The run cannot be trusted
    to give the others what the fusion gave them: a rule may have judged a bar by its neighbour as it stood then
    (slur-new-word by homr's positions in the next bar), and the rules that ran after these in the fusion are not
    run again, but for chord-tie and tied-pitch (corrections.settle): a tie the second run adds carries its
    accidental on, as in the fusion. The note a tie leads to is often in the next bar, which the model may have left:
    tied-pitch runs once more after the other bars are put back, so the accidental reaches it there too (with the
    ties of the bars put back as they were, it changes nothing that the fusion did not already set).
    The price: chord-tie and slur-new-word, which reach over from a bar the model changed to one it did not, leave
    the unchanged side as it was."""
    where = lambda: ((s['page'], s['system'], k, c, b) for s in systems for k, st in enumerate(s['staves'])
                     for c, b in enumerate(st['bars']))
    kept = {(p, q, k, c): {f: v if f in ('a', 'h') else copied(v) for f, v in b.items()}
            for p, q, k, c, b in where() if (p, q, k, c) not in moved}
    for s in systems:
        corrections.tidy(s, 'arbitrate')
    with decisions.watch('slur-new-word', systems, 'arbitrate'):
        corrections.sung_anew(systems)
    if rules.on('repeat-sign'):
        with decisions.watch('repeat-sign', systems, 'arbitrate'):
            corrections.repeat_signs(systems)
    corrections.settle(systems, 'arbitrate')      # a tie tie-union took over carries its accidental on (tied-pitch)
    for p, q, k, c, b in where():
        if (p, q, k, c) in kept:
            b.clear(); b.update(kept[p, q, k, c])
    if rules.on('tied-pitch'):
        with decisions.watch('tied-pitch', systems, 'arbitrate'):
            corrections.tied_pitch(systems)   # over the bar line into a bar put back (see above)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('--model', default='qwen3.8:27b-q4_K_M'); ap.add_argument('--status', default='prior')
    ap.add_argument('--host', default='http://localhost:11434'); ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--grace-model', default='openbmb/minicpm-v4.7:35b-a3b-q4_K_M')
    ap.add_argument('--think', default='false'); ap.add_argument('--num-predict', type=int, default=1500)
    a = ap.parse_args()
    import cv2
    import arbitrate_prompt as RP
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    # fuse.py's fusion is not changed here: what the model changes in it goes to work/adopted.json (bars.py)
    fused = BAR.rules(work)
    made_from = dict(fused=BAR.digest(os.path.join(work, BAR.FUSED)), voices=BAR.digest(os.path.join(work, 'voices.json')))
    before = copied(fused)
    log_path = os.path.join(work, 'arbitration.jsonl')
    cache = {}
    if os.path.exists(log_path):
        for line in open(log_path):
            r = json.loads(line)
            if 'choice' in r:
                cache[r['key']] = r
    wanted = set(a.status.split(','))
    vpath = os.path.join(work, 'voices.json')
    roles = json.load(open(vpath))['systems'] if os.path.exists(vpath) else None
    crops = os.path.join(work, 'arbitration'); os.makedirs(crops, exist_ok=True)
    fused.pop('not_arbitrated', None)       # what this run could not show the model is listed anew
    for s in fused['systems']:
        for st in s['staves']:
            for b in st['bars']:
                b.pop('not_arbitrated', None)
                b.update(a=freeze(BAR.reading(b, 'audiveris')), h=freeze(BAR.reading(b, 'homr')))   # the engines' readings stay as they are
    pages = {}
    n = changed = 0
    moved = set()           # the bars the model had take the other engine's reading: (page, system, staff, col)
    think = False if a.think == 'false' else a.think
    with open(log_path, 'a') as log:
        for si, s in enumerate(fused['systems']):
            for k, st in enumerate(s['staves']):
                if roles and roles[si]['staves'][k]['role'] != 'voice':
                    continue          # only sung staves are worth a model call
                for c, b in enumerate(st['bars']):
                    if b.get('status') not in wanted or BAR.reading(b, 'audiveris') is None or BAR.reading(b, 'homr') is None:
                        continue
                    if a.limit and n >= a.limit:
                        continue
                    n += 1
                    iid = f'p{s["page"]}.s{s["system"]}.st{k}.b{c}'
                    clef = st['clef'] or ['G', 2, 0]
                    up = 1 if clef[0] == 'G' and st.get('shift') == -1 else 0
                    swap = int(hashlib.sha1(iid.encode()).hexdigest(), 16) % 2 == 1
                    cand = {'A': BAR.current(b, 'homr' if swap else 'audiveris'), 'B': BAR.current(b, 'audiveris' if swap else 'homr')}
                    key = hashlib.sha1(json.dumps([iid, a.model, cand], sort_keys=True, default=str).encode()).hexdigest()
                    if key in cache:
                        choice = cache[key]['choice']
                    else:
                        if s['page'] not in pages:
                            pages[s['page']] = cv2.imread(os.path.join(work, 'pages', f'p-{s["page"]:03d}.png'), 0)
                        g = pages[s['page']]
                        sp = st['spacing']
                        crop, why = crop_of(g, lambda: (st['top'] - 4.5 * sp, st['bottom'] + 4.5 * sp,
                                                        s['extents'][c][0] - 1.2 * sp, s['extents'][c][1] + 0.8 * sp))
                        if crop is None:        # the bar keeps the reading the rules chose, marked as not settled by the model
                            n -= 1; b['not_arbitrated'] = why; not_sent(fused, s, k, c, why); continue
                        kk = 1568 / max(crop.shape)
                        if kk < 1:
                            crop = cv2.resize(crop, None, fx=kk, fy=kk, interpolation=cv2.INTER_AREA)
                        img = os.path.join(crops, iid + '.png'); cv2.imwrite(img, crop)
                        L = F(b['L'])
                        it = dict(clef='bass' if clef[0] == 'F' else 'treble8' if up else 'treble', key=b.get('key', st.get('key')) or 0,
                                  time=f'{L.numerator}/{4 * L.denominator}' if L else '4/4',
                                  candidates={x: as_probe_events(v, up) for x, v in cand.items()})
                        r = RP.ask(a.host, a.model, RP.prompt_arbitrate(it), img, RP.ARBITRATE_SCHEMA, think, 8192, 900,
                                   a.num_predict)
                        choice = (r.get('answer') or {}).get('choice')
                        rec = dict(key=key, id=iid, model=a.model, seconds=r.get('seconds'), error=r.get('error'))
                        if choice:
                            rec['choice'] = choice
                        log.write(json.dumps(rec) + '\n'); log.flush()
                        print(f'{iid}: {choice or r.get("error")} ({r.get("seconds")}s)', flush=True)
                        if n == 1 and not choice:
                            sys.exit(f'first request failed: {r.get("error")}')
                    if choice in ('A', 'B') and rules.on('model-choice'):
                        src = ('homr' if swap else 'audiveris') if choice == 'A' else ('audiveris' if swap else 'homr')
                        was = dict(source=b['source'], status=b['status'])
                        if src != b['source']:
                            changed += 1; moved.add((s['page'], s['system'], k, c))
                        now = BAR.current(b, src)
                        b.update(events=now if now is BAR.adopted(b) else copied(now), source=src, status='model', decided_from=b['status'])
                        for f in ('source', 'status'):
                            if was[f] != b[f]:
                                decisions.note(b, 'model-choice', f, was[f], b[f], ('audiveris', 'homr', 'model'), step='arbitrate')
                    elif choice == 'NEITHER':
                        b['model_says_neither'] = True
        def page(pg):
            if pg not in pages:
                pages[pg] = cv2.imread(os.path.join(work, 'pages', f'p-{pg:03d}.png'), 0)
            return pages[pg]
        if rules.on('grace-seen'):
            fused['grace_checks'] = grace_notes(fused, roles, work, a.host, a.grace_model, cache, log, page, moved)
            print('grace notes:', fused['grace_checks'])
    import fuse
    rerun_corrections(fused['systems'], moved)
    made = decisions.collect(fused['systems'], fuse.to_json)     # the decisions of this step, beside what it changed
    dump_atomic(dict(made_from, decisions=made, **BAR.record(before, fused, fuse.to_json)), os.path.join(work, BAR.ADOPTED),
                ensure_ascii=False, default=fuse.to_json)
    print(f'{n} bars sent or reused, {changed} readings changed')


if __name__ == '__main__':
    main()
