#!/usr/bin/env python3
"""Ask a local vision model (Ollama) to read single bars, and record every answer.

usage: run_probe.py ITEMS_DIR --model qwen3.8:27b-q4_K_M [--tasks transcribe,verify] [--think false,low]
                    [--limit 40] [--out RESULTS.jsonl] [--host http://localhost:11434] [--num-ctx 8192]

One request per (item, task, think level); each is a fresh context (no history). Results are appended to the
JSONL as they arrive and finished keys are skipped on a re-run, so the run can be interrupted and resumed.
Tasks:
  transcribe  image + clef / key / time  ->  the bar's events
  position    (single-note items of build_note_items.py) enlarged image of one marked notehead -> the line or
              space it sits on; chosen automatically for such items
  arbitrate   (items of ../omr_compare/build_arbitration_items.py) image + two readings -> A / B / NEITHER
  lyrics      (lyr_* items of ../suite/build_from_job.py) image of one staff with its text -> the sung syllables
  structure   (items of ../omr_compare/build_structure_items.py) image of one system -> its staves, top to bottom
  verify      image + a candidate reading (the reference, or the reference with ONE planted error, 50/50)
              ->  MATCH / MISMATCH / UNSURE, and where the error is
"""
import argparse, base64, copy, hashlib, json, os, random, sys, time, urllib.request, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import probe_lib as C

KEY_TEXT = {0: 'no sharps or flats', 1: '1 sharp (F#)', 2: '2 sharps (F#, C#)', 3: '3 sharps (F#, C#, G#)',
            4: '4 sharps (F#, C#, G#, D#)', 5: '5 sharps', 6: '6 sharps', -1: '1 flat (Bb)', -2: '2 flats (Bb, Eb)',
            -3: '3 flats (Bb, Eb, Ab)', -4: '4 flats (Bb, Eb, Ab, Db)', -5: '5 flats', -6: '6 flats'}
CLEF_TEXT = {'treble': 'treble clef (G clef; bottom line E4, middle line B4, top line F5)',
             'treble8': 'treble clef (read it as an ordinary treble clef: bottom line E4, middle line B4, top line F5)',
             'bass': 'bass clef (F clef; bottom line G2, middle line D3, top line A3)'}

RULES = """Pitch names: letter, accidental (# or b, nothing for natural), octave number; middle C is C4. Give the pitch
that actually sounds on the staff as written: apply the key signature and any accidental printed earlier in this
bar. A chord is one event with its pitches from low to high. A rest is an event with "rest": true and no pitches.
Durations: "type" is one of whole, half, quarter, eighth, 16th, 32nd; "dots" counts augmentation dots; "triplet" is
true for notes under a triplet bracket or number 3. "tie": true when a tie leaves this note to the next note of
the same pitch (a slur between different pitches is not a tie). Ignore lyrics, dynamics, accents and slurs."""


def context(it):
    return (f'The image shows ONE bar of a single voice staff from a choral score. It may not show the clef or the '
            f'key signature, so they are given here.\nClef: {CLEF_TEXT.get(it["clef"], it["clef"])}\n'
            f'Key signature: {KEY_TEXT.get(it["key"], it["key"])}\nTime signature: {it["time"]}\n'
            f'Notes at the very edge of the image that belong to the neighbouring bars (beyond the barlines) are '
            f'not part of this bar.\n')


def prompt_transcribe(it):
    return (context(it) + '\n' + RULES + '\n\nList every note and rest of this bar from left to right as JSON: '
            '{"status": "OK", "events": [{"rest": false, "pitches": ["G4"], "type": "quarter", "dots": 0, '
            '"triplet": false, "tie": false}, ...]}. If the bar cannot be read, answer {"status": "UNREADABLE", '
            '"events": []}.')


def prompt_verify(it, cand):
    return (context(it) + '\n' + RULES + '\n\nA candidate reading of this bar (events numbered from 0):\n'
            + C.describe(cand) + '\n\nCompare the candidate with the printed bar, event by event. Answer as JSON: '
            '{"verdict": "MATCH" | "MISMATCH" | "UNSURE", "wrong_event": <number of the first wrong candidate event, '
            'or null>, "kind": "none" | "pitch" | "rhythm" | "missing" | "extra" | "tie"}. "missing" means the print '
            'has a note or rest the candidate lacks (wrong_event = the candidate event before which it belongs).')


POSITION_SCHEMA = {
    'type': 'object',
    'properties': {'on_line': {'type': 'boolean'}, 'steps': {'type': 'integer', 'minimum': -8, 'maximum': 16}},
    'required': ['on_line', 'steps'],
}


def prompt_position(it):
    return ('The image shows part of a five-line music staff, enlarged. Red arrows in the top and bottom margins '
            'point at ONE notehead: the oval notehead on the vertical line between the two arrows. Ignore every '
            'other notehead, the stems, the lyrics and all other marks.\n\n'
            'Say where the centre of that notehead sits, counted in steps from the BOTTOM line of the staff: '
            '0 = on the bottom line, 1 = in the space just above it, 2 = on the second line, 3 = in the second '
            'space, 4 = on the middle line, 5 = third space, 6 = fourth line, 7 = top space, 8 = on the top line, '
            '9 = sitting just above the top line, 10 = on the first ledger line above the staff, and so on; '
            '-1 = hanging just below the bottom line, -2 = on the first ledger line below the staff. A notehead '
            'on a line has the line running through its middle; a notehead in a space sits between two lines.\n\n'
            'Answer as JSON: {"on_line": true or false, "steps": <integer>}.')


ARBITRATE_SCHEMA = {
    'type': 'object',
    'properties': {'choice': {'type': 'string', 'enum': ['A', 'B', 'NEITHER']}},
    'required': ['choice'],
}


def prompt_arbitrate(it):
    return (context(it) + '\n' + RULES + '\n\nTwo music readers disagree about this bar. Their readings '
            '(events numbered from 0):\n\nReading A:\n' + C.describe(it['candidates']['A']) + '\n\nReading B:\n'
            + C.describe(it['candidates']['B']) + '\n\nLook at where the two readings differ and check those '
            'places against the printed bar. Which reading matches the print in pitches and durations? Ignore '
            'ties. Answer as JSON: {"choice": "A" | "B" | "NEITHER"}.')


LYRICS_SCHEMA = {'type': 'object', 'properties': {'syllables': {'type': 'array', 'items': {'type': 'string'}}},
                 'required': ['syllables']}


def prompt_lyrics(it):
    return ('The image shows ONE staff of a choral score with the text that is sung printed under it. Write the '
            'sung syllables from left to right, one list entry per printed syllable. A word that is split by '
            'hyphens gives one entry per part, without the hyphens. Copy every letter and every accent mark exactly '
            'as printed; do not translate, correct or complete anything. If the text is printed twice, once in '
            'Chinese characters and once in Latin letters, give only the line in Latin letters. Leave out dynamics '
            '(p, mf, cresc.), tempo words, bar numbers and extension lines. If nothing is sung, give an empty list. '
            'Answer as JSON: {"syllables": ["...", "..."]}.')


STRUCTURE_SCHEMA = {
    'type': 'object',
    'properties': {'staves': {'type': 'array', 'items': {
        'type': 'object',
        'properties': {'clef': {'type': 'string', 'enum': ['treble', 'treble8', 'bass', 'alto', 'other']},
                       'kind': {'type': 'string', 'enum': ['voice', 'keyboard', 'instrument']},
                       'label': {'type': 'string'}},
        'required': ['clef', 'kind', 'label']}}},
    'required': ['staves'],
}


def prompt_structure(it):
    return ('The image shows ONE system of a choral score: several five-line staves stacked on top of each other, '
            'joined at the left by a line. List EVERY staff from top to bottom. For each staff give:\n'
            '- "clef": treble, bass, alto, or treble8 (a treble clef with a small 8 under it, used for tenors);\n'
            '- "kind": "voice" for a sung part (it has lyrics under it), "keyboard" for each of the two staves of '
            'a piano or organ part (joined by a curly brace, no lyrics), "instrument" for any other staff without '
            'lyrics;\n- "label": the name printed left of the staff (for example S, Alto, Pno.), or "" if none is '
            'printed.\nCount carefully: lines of lyrics are not staves, and both staves of a piano part count.\n'
            'Answer as JSON: {"staves": [{"clef": "treble", "kind": "voice", "label": ""}, ...]}.')


STEPS = 'CDEFGAB'


def mutate(ref, rng):
    """the reference with one planted error -> (candidate, dict(kind, index)) or (None, None)"""
    kinds = ['pitch', 'pitch', 'accidental', 'rhythm', 'rhythm', 'missing', 'tie']
    for _ in range(40):
        cand = copy.deepcopy(ref); kind = rng.choice(kinds)
        notes = [i for i, e in enumerate(cand) if not e['rest']]
        if kind in ('pitch', 'accidental', 'tie') and not notes:
            continue
        if kind == 'pitch':
            i = rng.choice(notes); k = rng.randrange(len(cand[i]['pitches'])); p = cand[i]['pitches'][k]
            s, o = STEPS.index(p[0]) + rng.choice([-1, 1]), int(p[-1])
            if s < 0: s, o = 6, o - 1
            if s > 6: s, o = 0, o + 1
            cand[i]['pitches'][k] = f'{STEPS[s]}{p[1:-1]}{o}'
            cand[i]['pitches'].sort(key=lambda q: (int(q[-1]), STEPS.index(q[0])))
            out = 'pitch'
        elif kind == 'accidental':
            i = rng.choice(notes); k = rng.randrange(len(cand[i]['pitches'])); p = cand[i]['pitches'][k]
            acc = p[1:-1]
            cand[i]['pitches'][k] = p[0] + ('' if acc else rng.choice(['#', 'b'])) + p[-1]
            out = 'pitch'
        elif kind == 'rhythm':
            i = rng.randrange(len(cand)); e = cand[i]
            if e['dots'] and rng.random() < 0.5:
                e['dots'] = 0
            else:
                t = C.DUR_TYPES.index(e['type']) + rng.choice([-1, 1])
                if not 0 <= t < len(C.DUR_TYPES):
                    continue
                e['type'] = C.DUR_TYPES[t]
            out = 'rhythm'
        elif kind == 'missing':
            if len(cand) < 2:
                continue
            i = rng.randrange(len(cand)); del cand[i]; out = 'missing'
        else:
            tied = [i for i in notes if cand[i]['tie']]
            addable = [i for i in notes[:-1] if i + 1 < len(cand) and not cand[i]['tie']
                       and cand[i + 1].get('pitches') == cand[i]['pitches']]
            pool = tied + addable
            if not pool:
                continue
            i = rng.choice(pool); cand[i]['tie'] = not cand[i]['tie']; out = 'tie'
        if [C.norm_event(e) for e in cand] != [C.norm_event(e) for e in ref]:
            return cand, dict(kind=out, index=i)
    return None, None


def candidate_for(it):
    """deterministic per item: half of the items get the reference, half one planted error"""
    h = int(hashlib.sha256(it['id'].encode()).hexdigest(), 16)
    rng = random.Random(h)
    if h % 2 == 0:
        return copy.deepcopy(it['reference']), None
    cand, mut = mutate(it['reference'], rng)
    return (cand, mut) if cand else (copy.deepcopy(it['reference']), None)


def ask(host, model, prompt, image_path, schema, think, num_ctx, timeout, num_predict=None):
    body = dict(model=model, stream=False, format=schema,
                messages=[dict(role='user', content=prompt,
                               images=[base64.b64encode(open(image_path, 'rb').read()).decode()])],
                options=dict(temperature=0, num_ctx=num_ctx))
    if think is not None:
        body['think'] = think
    if num_predict:
        body['options']['num_predict'] = num_predict      # stops a runaway answer (a repetition loop was observed)
    req = urllib.request.Request(host.rstrip('/') + '/api/chat', json.dumps(body).encode(),
                                 {'Content-Type': 'application/json'})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        return dict(error=f'HTTP {e.code}: {e.read().decode(errors="replace")[:300]}', seconds=time.time() - t0)
    except Exception as e:
        return dict(error=f'{type(e).__name__}: {e}', seconds=time.time() - t0)
    msg = d.get('message', {})
    out = dict(seconds=round(time.time() - t0, 2), raw=msg.get('content', ''),
               thinking_chars=len(msg.get('thinking') or ''), prompt_tokens=d.get('prompt_eval_count'),
               output_tokens=d.get('eval_count'), load_seconds=round((d.get('load_duration') or 0) / 1e9, 2))
    try:
        out['answer'] = json.loads(out['raw'])
    except Exception:
        out['error'] = 'answer is not JSON'
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('items'); ap.add_argument('--model', required=True)
    ap.add_argument('--tasks', default='transcribe,verify'); ap.add_argument('--think', default='false,low')
    ap.add_argument('--limit', type=int, default=40); ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--out'); ap.add_argument('--host', default='http://localhost:11434')
    ap.add_argument('--num-predict', type=int, default=0, help='cap on generated tokens per request, thinking '
                    'included (0 = no cap). A cap of about 1500 is safe with --think false.')
    ap.add_argument('--num-ctx', type=int, default=8192); ap.add_argument('--timeout', type=int, default=900)
    a = ap.parse_args()
    data = json.load(open(os.path.join(a.items, 'items.json')))
    items = list(data['items'])
    if data.get('kind') == 'notes':
        a.tasks = 'position'                      # single-note items carry only this task
    if data.get('kind') in ('arbitrate', 'structure', 'lyrics'):
        a.tasks = data['kind']
    random.Random(a.seed).shuffle(items)          # the same first N for every configuration
    items = items[:a.limit]
    out = a.out or os.path.join(a.items, 'results.jsonl')
    done = set()
    if os.path.exists(out):
        for line in open(out):
            r = json.loads(line)
            if 'error' not in r or r.get('error') == 'answer is not JSON':
                done.add((r['id'], r['task'], r['think'], r['model']))
    levels = [None if t == 'default' else False if t == 'false' else True if t == 'true' else t
              for t in a.think.split(',')]
    todo = [(it, task, lv) for lv in levels for task in a.tasks.split(',') for it in items
            if (it['id'], task, str(lv), a.model) not in done]
    print(f'{len(todo)} requests to run ({len(done)} already in {out})', flush=True)
    t_start = time.time()
    with open(out, 'a') as f:
        for k, (it, task, lv) in enumerate(todo):
            img = os.path.join(a.items, it['image'])
            rec = dict(id=it['id'], part=it['part'], clef=it['clef'], task=task, think=str(lv), model=a.model)
            if task in ('position', 'arbitrate', 'structure', 'lyrics'):
                if task == 'position':
                    rec.update(reference_steps=it['reference_steps'])
                    r = ask(a.host, a.model, prompt_position(it), img, POSITION_SCHEMA, lv, a.num_ctx, a.timeout, a.num_predict)
                elif task == 'arbitrate':
                    rec.update(reference_choice=it['answer'], engines=it['engines'])
                    r = ask(a.host, a.model, prompt_arbitrate(it), img, ARBITRATE_SCHEMA, lv, a.num_ctx, a.timeout, a.num_predict)
                elif task == 'lyrics':
                    rec.update(reference_syllables=it['syllables'])
                    r = ask(a.host, a.model, prompt_lyrics(it), img, LYRICS_SCHEMA, lv, a.num_ctx, a.timeout, a.num_predict)
                else:
                    rec.update(reference_staves=it['staves'])
                    r = ask(a.host, a.model, prompt_structure(it), img, STRUCTURE_SCHEMA, lv, a.num_ctx, a.timeout, a.num_predict)
                rec.update(r)
                f.write(json.dumps(rec, ensure_ascii=False) + '\n'); f.flush()
                el = time.time() - t_start
                print(f'[{k + 1}/{len(todo)}] {task} think={lv} {it["id"]}: {rec.get("error") or "ok"} '
                      f'{rec.get("seconds")}s  (elapsed {el / 60:.1f} min, about {el / (k + 1) * (len(todo) - k - 1) / 60:.0f} min left)',
                      flush=True)
                continue
            rec.update(reference=it['reference'])
            if task == 'transcribe':
                r = ask(a.host, a.model, prompt_transcribe(it), img, C.TRANSCRIBE_SCHEMA, lv, a.num_ctx, a.timeout, a.num_predict)
            else:
                cand, mut = candidate_for(it)
                rec.update(candidate=cand, planted=mut)
                r = ask(a.host, a.model, prompt_verify(it, cand), img, C.VERIFY_SCHEMA, lv, a.num_ctx, a.timeout, a.num_predict)
            rec.update(r)
            f.write(json.dumps(rec, ensure_ascii=False) + '\n'); f.flush()
            el = time.time() - t_start
            print(f'[{k + 1}/{len(todo)}] {task} think={lv} {it["id"]}: {rec.get("error") or "ok"} '
                  f'{rec.get("seconds")}s  (elapsed {el / 60:.1f} min, about {el / (k + 1) * (len(todo) - k - 1) / 60:.0f} min left)',
                  flush=True)
            if rec.get('error', '').startswith(('HTTP 4', 'URLError', 'ConnectionRefused')) and k == 0:
                sys.exit(f'first request failed, stopping: {rec["error"]}')


if __name__ == '__main__':
    main()
