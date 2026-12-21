"""The question the pipeline's arbitration step put to the local vision model (two readings of one bar: A, B or
neither), and the client that sends it (Ollama). Measured here first, then used by the pipeline, and moved back
here when the pipeline stopped asking it (the model's choice was no better than fixed homr). The words of the
question are as they were measured; to measure a better model the same way, run_probe.py asks it.
"""
import base64, json, time, urllib.request, urllib.error
from fractions import Fraction as F

TYPES = {F(4): 'whole', F(2): 'half', F(1): 'quarter', F(1, 2): 'eighth', F(1, 4): '16th', F(1, 8): '32nd'}
ACC = {0: '', 1: '#', -1: 'b', 2: '##', -2: 'bb'}


def as_probe_events(events, octave_up):
    """pipeline events -> the event format the question was measured with (rests between notes included)"""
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


def describe(events):
    """candidate reading as text, one numbered line per event"""
    lines = []
    for i, e in enumerate(events):
        d = e['type'] + ('.' * int(e.get('dots', 0))) + (' (triplet)' if e.get('triplet') else '')
        if e.get('rest'):
            lines.append(f'{i}: rest, {d}')
        else:
            lines.append(f'{i}: {"+".join(e["pitches"])}, {d}' + (', tied to the next note' if e.get('tie') else ''))
    return '\n'.join(lines)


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
ARBITRATE_SCHEMA = {
    'type': 'object',
    'properties': {'choice': {'type': 'string', 'enum': ['A', 'B', 'NEITHER']}},
    'required': ['choice'],
}


def prompt_arbitrate(it):
    return (context(it) + '\n' + RULES + '\n\nTwo music readers disagree about this bar. Their readings '
            '(events numbered from 0):\n\nReading A:\n' + describe(it['candidates']['A']) + '\n\nReading B:\n'
            + describe(it['candidates']['B']) + '\n\nLook at where the two readings differ and check those '
            'places against the printed bar. Which reading matches the print in pitches and durations? Ignore '
            'ties. Answer as JSON: {"choice": "A" | "B" | "NEITHER"}.')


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
