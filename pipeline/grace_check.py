#!/usr/bin/env python3
"""Let a local vision model (Ollama) confirm the grace notes homr read on the sung staves (grace_notes).

usage: grace_check.py JOB.json [--grace-model openbmb/minicpm-v4.7:35b-a3b-q4_K_M] [--host http://localhost:11434]
                               [--without unreachable|no-model]

The model no longer chooses between the two readings of a bar no rule could settle: measured against fixed homr,
its choice was no better (001-121: 76.2% against 71.7%; the holdout scores: 64.7% against 63.4%; with new crops 6
against 7), so such a bar keeps the reading the rules chose (prefer-homr) and stays on the list to check (review.py).
Every answer is kept in work/arbitration.jsonl under what was asked (asked_of): the model, the question, the picture
and the candidate. A later run takes it where all of these are the same, wherever the place stands now, and with or
without the model there; fused['grace_checks'] counts the answers taken so (reused).

--without: the model is not asked. 'unreachable' (run.py found no server; also from the place on where the model stops
answering): a place no earlier answer is kept for is left unconfirmed. 'no-model' (the user wants none): no answer is used. Either way the places left unconfirmed are counted
in fused['grace_checks'] and said in the report: a grace note never goes missing without a word.
"""
import argparse, hashlib, json, os, sys
from fractions import Fraction as F
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from page_image import crop_of  # noqa: E402
from jsonio import dump_atomic  # noqa: E402
import decisions  # noqa: E402
import rules  # noqa: E402
import bars as BAR  # noqa: E402
from grace_places import places, left_open  # noqa: E402
from frozen import freeze, copied  # noqa: E402

GRACE_Q = ('This is a small piece of printed sheet music. A grace note is a note printed clearly smaller than the normal notes, '
           'often with a slash through its stem, standing just before a normal note. Does the picture show a grace note? '
           'Answer with one word: yes or no.')
GRACE_CROP = (6, 3, 4.5, 260)       # staff spaces left and right of the note, above and below the staff; height in pixels


GRACE_MODEL = 'openbmb/minicpm-v4.7:35b-a3b-q4_K_M'      # the local vision model that confirms grace notes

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


def asked_of(model, crop, h):
    """the key an answer is kept under: all it rests on. The picture by its content, as cut from the page before it is
    enlarged to the height given with it; the candidate is homr's grace notes and the note they stand before, which the
    question does not name. Where the place is (page, bar, position) is no part of it."""
    return hashlib.sha256(json.dumps([model, GRACE_Q, GRACE_CROP[3], list(crop.shape), hashlib.sha256(crop.tobytes()).hexdigest(),
                                      h['grace'], h['pitches']]).encode()).hexdigest()


def grace_answer(text):
    """'yes' / 'no' from the model's words or from a JSON answer ({"grace": "yes"}, "yes", true)"""
    try:
        x = json.loads(text)
        x = x.get('grace', x.get('answer')) if isinstance(x, dict) else x
        text = 'yes' if x is True else 'no' if x is False else str(x)
    except ValueError:
        pass
    return 'yes' if text.strip().strip('"\'.').lower().startswith('yes') else 'no'


def not_sent(fused, s, k, c, why, what='grace note'):
    """a place the model was not asked about, for the report: page, system and staff (from 1) and the bar of the piece"""
    bar = sum(x['ncol'] for x in fused['systems'][:fused['systems'].index(s)]) + c + 1
    fused.setdefault('not_arbitrated', []).append(dict(page=s['page'], system=s['system'] + 1, staff=k + 1, bar=bar,
                                                       what=what, why=why))


def grace_notes(fused, roles, work, host, model, cache, log, page, without=None):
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
    Every place asked is counted in fused['grace_checks'] and each grace note that stands is listed for review
    (review.py). without: the model is not asked (see the top of the file). -> the counts (reused: how many of the
    answers are of an earlier run), and with `without` which places stay unconfirmed"""
    crops = os.path.join(work, 'arbitration'); asked = seen = reused = 0; unsure = []
    left, right, margin, height = GRACE_CROP
    for si, s, k, st, c, b, h, at in places(fused, roles):
        sp = st['spacing']
        iid = f'grace.p{s["page"]}.s{s["system"]}.st{k}.b{c}@{h["onset"]}'
        said = None
        if without != 'no-model':
            x = h['pos'][0]
            crop, why = crop_of(page(s['page']), lambda: (st['top'] - margin * sp, st['bottom'] + margin * sp, x - left * sp, x + right * sp))
            if crop is None and not without:        # the grace note stays as the rules leave it
                b['not_arbitrated'] = why; not_sent(fused, s, k, c, why); continue
            key = asked_of(model, crop, h) if crop is not None else None
            if key in cache:
                said = cache[key]['choice']; reused += 1
            elif not without:
                import cv2
                crop = cv2.resize(crop, None, fx=height / crop.shape[0], fy=height / crop.shape[0], interpolation=cv2.INTER_LANCZOS4)
                img = os.path.join(crops, iid.replace('/', '_') + '.png'); cv2.imwrite(img, crop)
                said = grace_seen(host, model, img)
                if said is None:        # no such model, or it stopped answering: from here on as without it
                    without = 'unreachable'
                else:
                    log.write(json.dumps(dict(key=key, id=iid, model=model, choice=said)) + '\n'); log.flush()
                    print(f'{iid}: {said}', flush=True)
        if said is None:
            unsure.append(left_open(si, s, k, c, b, h, at)); continue
        asked += 1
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
    return dict(asked=asked, seen=seen, reused=reused, model=model, **(dict(without=without, unconfirmed=unsure) if without else {}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('job'); ap.add_argument('--host', default='http://localhost:11434')
    ap.add_argument('--grace-model', default=GRACE_MODEL)
    ap.add_argument('--without', choices=('unreachable', 'no-model'), help='do not ask the model, and why')
    a = ap.parse_args()
    from common import load_job, wpath
    work = wpath(load_job(a.job))
    # fuse.py's fusion is not changed here: what the model changes in it goes to work/adopted.json (bars.py)
    fused = BAR.rules(work)
    before = copied(fused)
    log_path = os.path.join(work, 'arbitration.jsonl')
    cache = {}
    if os.path.exists(log_path):
        for line in open(log_path):
            r = json.loads(line)
            if 'choice' in r:
                cache[r['key']] = r
    vpath = os.path.join(work, 'voices.json')
    roles = json.load(open(vpath))['systems'] if os.path.exists(vpath) else None
    os.makedirs(os.path.join(work, 'arbitration'), exist_ok=True)
    fused.pop('not_arbitrated', None)       # what this run could not show the model is listed anew
    for s in fused['systems']:
        for st in s['staves']:
            for b in st['bars']:
                b.pop('not_arbitrated', None)
                b.update(a=freeze(BAR.reading(b, 'audiveris')), h=freeze(BAR.reading(b, 'homr')))   # the engines' readings stay as they are
    pages = {}

    def page(pg):
        if pg not in pages:
            import cv2
            pages[pg] = cv2.imread(os.path.join(work, 'pages', f'p-{pg:03d}.png'), 0)
        return pages[pg]
    with open(log_path, 'a') as log:
        if rules.on('grace-seen'):
            fused['grace_checks'] = grace_notes(fused, roles, work, a.host, a.grace_model, cache, log, page, a.without)
            print('grace notes:', fused['grace_checks'])
    import fuse
    made = decisions.collect(fused['systems'], fuse.to_json)     # the decisions of this step, beside what it changed
    dump_atomic(dict(BAR.made_from(work), decisions=made, **BAR.record(before, fused, fuse.to_json)), os.path.join(work, BAR.ADOPTED),
                ensure_ascii=False, default=fuse.to_json)


if __name__ == '__main__':
    main()
