"""The fusion of a piece and its bars, read through one place (stage 2A).

A bar holds what each engine read in it, placed in the bar by fuse.py (readings.py), and the version the pipeline
adopted (fuse.decide, the corrections, grace_check.py's grace check):

  reading(bar, 'audiveris' | 'homr')   one engine's events, None where that engine has no reading of the bar
  adopted(bar)                          the adopted events (None in a bar not decided yet)

The fusion itself is two files with one writer each: work/fused.json, what fuse.py made by its rules, and
work/adopted.json, what grace_check.py changed in it with the local model's answers (the grace notes it saw). The steps read them only through these two, by where they stand in the run:

  rules(work)      the fusion as fuse.py's rules left it: the steps before grace_check.py (percussion, voices, answer,
                   questions, run.py's check for cross noteheads), which never see an earlier run's model
  fusion(work)     the version adopted at the end, the model's changes merged in: every step after grace_check.py
                   (grace_check.py itself starts from rules(work) and writes the record)

adopted.json: {"fused": sha256 of the fused.json it was made from, "voices": the same of voices.json,
"top": {key: value}, "bars": {"page.system.staff.col": {key: value}}}: the keys of the fusion and of its bars whose
value grace_check.py changed, with their new value (null: the key was taken out). Written even when nothing changed,
and by every run: top.grace_checks says whether the model was asked. One that was not made from the fused.json and the
voices.json there now is not merged (export's report says so). "decisions": the decisions of the rules grace_check.py applied
(grace-seen), in the form of work/decisions.json (pipeline/decisions.py); merge() does not read them."""
import hashlib, json, os, sys
from fractions import Fraction as F

ENGINES = {'audiveris': 'a', 'homr': 'h'}
FUSED, ADOPTED = 'fused.json', 'adopted.json'
READINGS = ('a', 'h')           # what a record of the adopted version never holds


def repeat_needed(staves):
    """the votes a repeat sign needs in a system of so many staves: one for each staff an engine reads it in"""
    return max(2, 0.25 * 2 * staves)


def reading(bar, engine):
    return bar.get(ENGINES[engine])


def adopted(bar):
    return bar.get('events')


def current(bar, engine):
    """what stands for the engine's reading of the bar now: the adopted events where they were taken from it (with
    the corrections made to them since), its reading as it gave it where they were not. A bar filled with the bar
    before it (status repeat-sign) holds that bar's events and source: what stands for an engine there is its reading."""
    return adopted(bar) if bar.get('source') == engine and bar.get('status') != 'repeat-sign' else reading(bar, engine)


def key_of(s, k, c):
    return f'{s["page"]}.{s["system"]}.{k}.{c}'


def digest(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest() if os.path.exists(path) else None


def made_from(work):
    """what adopted.json holds for: these two files as they were"""
    return dict(fused=digest(os.path.join(work, FUSED)), voices=digest(os.path.join(work, 'voices.json')))


def rules(work):
    return json.load(open(os.path.join(work, FUSED)))


def state(work):
    """'none' (no adopted.json: the grace check did not run), 'merged', or 'stale' (made from other files: not merged)"""
    p = os.path.join(work, ADOPTED)
    if not os.path.exists(p):
        return 'none'
    rec = json.load(open(p))
    return 'merged' if {k: rec.get(k) for k in ('fused', 'voices')} == made_from(work) else 'stale'


def fusion(work):
    fused = rules(work)
    st = state(work)
    if st == 'merged':
        merge(fused, json.load(open(os.path.join(work, ADOPTED))))
    elif st == 'stale':
        print(f'{ADOPTED} was made from another fused.json or voices.json: the model\'s choices are not used', file=sys.stderr)
    return fused


def _seen_too(was, events):
    """the events of a bar as it was read without the length the user gave (as_read.py), with the grace notes the model saw in `events`, the
    same bar as adopted: each at the note that begins at the same moment. The answer has nothing to do with them, so they are in both or in neither"""
    top = lambda e: max(e['pitches'], key=lambda p: (p[2], 'CDEFGAB'.index(p[0]))); out = [dict(e) for e in was]
    for x in events or []:
        at = next((e for e in out if not e['rest'] and e['pitches'] and F(e['onset']) == F(x['onset'])), None) if x.get('grace_mark') == 'seen' else None
        if at is not None:
            up = top(at)[2] - top(x)[2] if top(at)[0] == top(x)[0] else 0        # the two readings may name the same note an octave apart (grace_check.py)
            at.update(grace=[[p[0], p[1], p[2] + up] for p in x['grace']], grace_mark='seen')
    return out


def merge(fused, rec):
    """fused with the record's changes, in place: a key keeps its place, a new one comes last (as grace_check.py's own
    changes did)"""
    def put(d, changes):
        for k, v in changes.items():
            if v is None:
                d.pop(k, None)
            else:
                d[k] = v
    put(fused, rec.get('top') or {})
    bars = rec.get('bars') or {}
    for s in fused['systems']:
        for k, st in enumerate(s['staves']):
            for c, b in enumerate(st['bars']):
                if key_of(s, k, c) in bars:
                    put(b, bars[key_of(s, k, c)])
                    r = s['as_read']['staves'][k]['bars'][c] if s.get('as_read') else None
                    if r and adopted(r):
                        r['events'] = _seen_too(adopted(r), adopted(b))
    return fused


def record(before, after, to_json):
    """what differs between two states of a fusion ({'top', 'bars'}), the values as json writes them; the readings
    are not part of it (they are not changed after fuse.py)"""
    plain = lambda x: json.loads(json.dumps(x, default=to_json, ensure_ascii=False))

    def changes(old, new, skip=()):
        out = {}
        for k in new:
            if k not in skip and (k not in old or plain(old[k]) != plain(new[k])):
                out[k] = plain(new[k])
                if out[k] is None:          # null means taken out: a key set to None cannot be told from that
                    raise ValueError(f'{k} set to None: adopted.json cannot keep it')
        out.update({k: None for k in old if k not in new and k not in skip})
        return out
    top = changes(before, after, skip=('systems',))
    bars = {}
    for s0, s in zip(before['systems'], after['systems']):
        for k, (st0, st) in enumerate(zip(s0['staves'], s['staves'])):
            for c, (b0, b) in enumerate(zip(st0['bars'], st['bars'])):
                d = changes(b0, b, skip=READINGS)
                if d:
                    bars[key_of(s, k, c)] = d
    return dict(top=top, bars=bars)
