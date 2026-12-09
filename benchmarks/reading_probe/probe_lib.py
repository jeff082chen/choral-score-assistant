"""Shared pieces of the reading probe: the answer format, ground truth from MusicXML, comparison."""
from fractions import Fraction as F

DUR_TYPES = ['whole', 'half', 'quarter', 'eighth', '16th', '32nd']

EVENT_SCHEMA = {
    'type': 'object',
    'properties': {
        'rest': {'type': 'boolean'},
        'pitches': {'type': 'array', 'items': {'type': 'string'}},
        'type': {'type': 'string', 'enum': DUR_TYPES},
        'dots': {'type': 'integer', 'minimum': 0, 'maximum': 2},
        'triplet': {'type': 'boolean'},
        'tie': {'type': 'boolean'},
    },
    'required': ['rest', 'pitches', 'type', 'dots', 'triplet', 'tie'],
}
TRANSCRIBE_SCHEMA = {
    'type': 'object',
    'properties': {
        'status': {'type': 'string', 'enum': ['OK', 'UNREADABLE']},
        'events': {'type': 'array', 'items': EVENT_SCHEMA},
    },
    'required': ['status', 'events'],
}
VERIFY_SCHEMA = {
    'type': 'object',
    'properties': {
        'verdict': {'type': 'string', 'enum': ['MATCH', 'MISMATCH', 'UNSURE']},
        'wrong_event': {'type': ['integer', 'null']},
        'kind': {'type': 'string', 'enum': ['none', 'pitch', 'rhythm', 'missing', 'extra', 'tie']},
    },
    'required': ['verdict', 'wrong_event', 'kind'],
}


def pitch_name(p, octave_shift=0):
    """music21 pitch -> 'F#4' / 'Bb3' as WRITTEN on the staff (octave_shift undoes an octave clef)."""
    acc = {0: '', 1: '#', -1: 'b', 2: '##', -2: 'bb'}.get(int(p.alter), '')
    return f'{p.step}{acc}{p.octave + octave_shift}'


def gt_measures(musicxml_path):
    """{part name: [events of measure 0, events of measure 1, ...]} plus per measure clef / key / time.
    An event = dict(rest, pitches (written, low to high), type, dots, triplet, tie (to the next note), onset)."""
    from music21 import converter, note, chord, clef as m21clef
    sc = converter.parse(musicxml_path)
    out = {}
    for part in sc.parts:
        name = part.partName or part.id
        cur_clef, cur_key, cur_ts = 'treble', 0, '4/4'
        bars = []
        for meas in part.getElementsByClass('Measure'):
            for c in meas.recurse().getElementsByClass('Clef'):
                cur_clef = ('treble8' if isinstance(c, m21clef.Treble8vbClef) else
                            'bass' if isinstance(c, m21clef.BassClef) else
                            'treble' if isinstance(c, m21clef.TrebleClef) else c.sign or 'treble')
            for k in meas.recurse().getElementsByClass('KeySignature'):
                cur_key = k.sharps
            for t in meas.recurse().getElementsByClass('TimeSignature'):
                cur_ts = t.ratioString
            shift = 1 if cur_clef == 'treble8' else 0
            voices = list(meas.voices) or [meas]
            evs = []
            for vi, v in enumerate(voices):
                for el in v.notesAndRests:
                    if el.duration.isGrace:
                        continue
                    d = el.duration
                    if d.type not in DUR_TYPES:
                        evs.append(dict(unsupported=True)); continue
                    ps = [] if el.isRest else sorted(el.pitches, key=lambda p: p.ps)
                    tie = (not el.isRest) and any(
                        (n.tie is not None and n.tie.type in ('start', 'continue'))
                        for n in (el.notes if isinstance(el, chord.Chord) else [el]))
                    evs.append(dict(rest=bool(el.isRest), pitches=[pitch_name(p, shift) for p in ps],
                                    type=d.type, dots=int(d.dots), triplet=bool(d.tuplets), tie=bool(tie),
                                    onset=str(F(el.offset).limit_denominator(96)), voice=vi))
            bars.append(dict(number=meas.number, clef=cur_clef, key=cur_key, time=cur_ts, voices=len(voices),
                             events=sorted(evs, key=lambda e: (F(e.get('onset', '0')), e.get('voice', 0)))))
        out[name] = bars
    return out


def norm_event(e):
    """the comparable core of an event (what the model is asked for)"""
    if e.get('rest'):
        return (True, (), e['type'], int(e.get('dots', 0)), bool(e.get('triplet')), False)
    return (False, tuple(norm_pitch(p) for p in e.get('pitches', [])), e['type'], int(e.get('dots', 0)),
            bool(e.get('triplet')), bool(e.get('tie')))


def norm_pitch(s):
    s = str(s).strip().replace('♯', '#').replace('♭', 'b').replace('♮', '')
    return s[:1].upper() + s[1:]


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


def compare(gt, ans):
    """-> dict(exact, n_gt, n_ans, pitch_ok, rhythm_ok, tie_ok, aligned): events aligned by a longest common
    subsequence on (rest, type, dots, triplet) first, falling back to position."""
    g = [norm_event(e) for e in gt]
    a = []
    for e in ans:
        try:
            a.append(norm_event(e))
        except Exception:
            a.append((None, (), None, 0, False, False))
    exact = g == a
    n = min(len(g), len(a))
    pitch_ok = sum(1 for i in range(n) if g[i][0] == a[i][0] and g[i][1] == a[i][1])
    pc_ok = sum(1 for i in range(n) if g[i][0] == a[i][0] and
                tuple(p[:-1] for p in g[i][1]) == tuple(p[:-1] for p in a[i][1]))
    rhythm_ok = sum(1 for i in range(n) if g[i][2:5] == a[i][2:5] and g[i][0] == a[i][0])
    tie_ok = sum(1 for i in range(n) if g[i][5] == a[i][5])
    return dict(exact=exact, n_gt=len(g), n_ans=len(a), count_ok=len(g) == len(a), pitch_ok=pitch_ok,
                pitch_class_ok=pc_ok, rhythm_ok=rhythm_ok, tie_ok=tie_ok)
