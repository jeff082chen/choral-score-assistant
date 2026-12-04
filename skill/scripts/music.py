"""Music rules as pure functions: clefs, key signatures, the accidental state machine, pitch naming.

Accidental convention implemented (Gould, Behind Bars, ch. "Accidentals"; MuseScore default behaviour):
  * a printed accidental holds for the rest of the bar, for the same staff position (letter + octave) on the
    same staff - across voices;  `scope="all-octaves"` reproduces older editions that applied it to every octave
  * the barline cancels it; the key signature applies otherwise
  * a note tied INTO the bar keeps the pitch of the note it is tied from, but does NOT set the bar's state:
    a later re-attack of that pitch in the same bar follows key signature / printed accidentals again
  * simultaneous notes (one chord, or several voices at one onset) are read against the state BEFORE that
    onset; their printed accidentals update the state afterwards
  * 3.0, from MuseScore's engraving code (references/musescore-research.md, rules ACC-2 / ACC-3):
    grace notes before a beat are read BEFORE the main notes of that beat (Chord::cmdUpdateNotes handles them
    first), so a grace note's accidental holds for the main note on the same line; and at one onset an
    accidental printed in ONE voice also answers for an unmarked note of another voice on the same line and
    octave (MuseScore processes the voices of a staff in order through one AccidentalState; a shared unison
    notehead carries a single accidental) - unless the voices print different accidentals there
Unit tests: tests/test_music.py, tests/test_v30_musescore.py.
"""
from fractions import Fraction

LETTERS = 'CDEFGAB'
SEMI = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
SHARP_ORDER = 'FCGDAEB'
FLAT_ORDER = 'BEADGCF'
# diatonic index (octave*7 + letter index) of the BOTTOM staff line for each clef (sounding pitch;
# treble8 = the tenor "8vb" treble clef, sounds an octave below the written treble)
CLEF_BOTTOM = {
    'treble': 4 * 7 + 2, 'treble8': 3 * 7 + 2, 'treble8va': 5 * 7 + 2, 'bass': 2 * 7 + 4, 'bass8': 1 * 7 + 4,
    'alto': 3 * 7 + 3, 'tenor': 3 * 7 + 1, 'soprano': 4 * 7 + 0, 'baritone': 2 * 7 + 6,
}
ACC_UNI = {2: '𝄪', 1: '♯', 0: '', -1: '♭', -2: '𝄫'}
ACC_ASCII = {2: 'x', 1: '#', 0: '', -1: 'b', -2: 'bb'}
# printed accidental tokens (CV detector, corrections, MusicXML <accidental>) -> alteration
PRINTED = {'#': 1, 'sharp': 1, 'b': -1, 'flat': -1, 'n': 0, 'natural': 0, 'x': 2, 'double-sharp': 2,
           'sharp-sharp': 2, 'bb': -2, 'flat-flat': -2, 'double-flat': -2}


def key_accidentals(fifths):
    if fifths > 0:
        return {L: 1 for L in SHARP_ORDER[:fifths]}
    if fifths < 0:
        return {L: -1 for L in FLAT_ORDER[:-fifths]}
    return {}


def diatonic(clef, pos):
    """staff position (0 = bottom line, half-space steps) -> (letter, octave)"""
    d = CLEF_BOTTOM[clef] + pos
    return LETTERS[d % 7], d // 7


def staff_pos(clef, step, octave):
    return octave * 7 + LETTERS.index(step) - CLEF_BOTTOM[clef]


def mirrored_heads(positions, stem_up):
    """which noteheads of ONE chord sit on the 'wrong' side of the stem (MuseScore ChordLayout::layoutChords2,
    rule CHD-1 in references/musescore-research.md): walk from the notehead farthest from the stem end (bottom
    up for an up-stem, top down for a down-stem), starting on the normal side (left of an up-stem, right of a
    down-stem); a head a second from the previous one switches side, any other head returns to the normal side.
    positions: staff positions (diatonic, any origin). -> list of bool in input order (True = mirrored)."""
    idx = sorted(range(len(positions)), key=lambda i: positions[i], reverse=not stem_up)
    out = [False] * len(positions)
    prev, mirrored = None, False
    for i in idx:
        p = positions[i]
        conflict = prev is not None and abs(p - prev) < 2          # a second, or an altered unison
        mirrored = (not mirrored) if conflict else False
        out[i] = mirrored
        prev = p
    return out


def head_columns_consistent(positions, xs, head_w):
    """do the observed notehead x positions of one chord fit the mirroring rule for either stem direction?
    -> (ok, detail). Columns: a head more than half a head width right of the leftmost head is 'right'."""
    x0 = min(xs)
    right = [x > x0 + 0.5 * head_w for x in xs]
    up = mirrored_heads(positions, True)                  # up-stem: mirrored heads are right of the stem
    down = mirrored_heads(positions, False)               # down-stem: mirrored heads are left
    if right == up:
        return True, 'stem up'
    if [not r for r in right] == down and any(right):
        return True, 'stem down'
    if not any(right) and not any(up):
        return True, 'one column'
    return False, f'observed columns {["R" if r else "L" for r in right]} fit neither stem direction'


def midi_number(step, octave, alter):
    return 12 * (octave + 1) + SEMI[step] + alter


def pitch_str(step, alter, octave, ascii_=True):
    return step + (ACC_ASCII if ascii_ else ACC_UNI)[alter] + str(octave)


def parse_pitch(s):
    """'F#3' 'Bb2' 'Cbb4' 'E♭4' 'F𝄪5' -> (step, alter, octave)."""
    s = s.strip()
    step = s[0].upper()
    if step not in LETTERS:
        raise ValueError(f'bad pitch {s!r}')
    rest = s[1:]
    num = ''
    while rest and (rest[-1].isdigit() or rest[-1] == '-'):
        num = rest[-1] + num
        rest = rest[:-1]
    if not num:
        raise ValueError(f'pitch {s!r} needs an octave number (e.g. F#3)')
    alter = parse_accidental(rest)
    return step, alter, int(num)


def parse_accidental(t):
    t = t.replace('♯', '#').replace('♭', 'b').replace('𝄪', 'x').replace('𝄫', 'bb').replace('♮', '')
    table = {'': 0, '#': 1, '##': 2, 'x': 2, 'b': -1, 'bb': -2, 'n': 0}
    if t not in table:
        raise ValueError(f'bad accidental {t!r}')
    return table[t]


def parse_name(name):
    """letter name without octave ('F♯', 'Bb', 'E') -> (letter, alter)"""
    return name[0].upper(), parse_accidental(name[1:])


# ----------------------------------------------------------------------------- accidental state machine
def spell(notes, key_of, scope='octave'):
    """Resolve the sounding alteration of every note on ONE staff.

    notes: list of dicts with keys
        measure   - int, measure index (state resets when it changes)
        onset     - Fraction/number inside the measure (or an x coordinate: only the order matters)
        step, octave
        printed   - alteration of the printed accidental (int) or None when nothing is printed
        tie_from  - None, or the alteration of the note this one is tied from (it continues that pitch)
    key_of(note) -> fifths of the key signature in force at that note.
    Returns a list of (alter, reason) in input order; reason: printed | bar-state | key | tie | tie-conflict.
    """
    # grace notes (grace = 1, 2, ... in order) come before the main notes (grace = 0) of their onset
    gkey = lambda i: (notes[i]['measure'], notes[i]['onset'], 0 if notes[i].get('grace') else 1, notes[i].get('grace') or 0)
    order = sorted(range(len(notes)), key=gkey)
    out = [None] * len(notes)
    state, cur_m = {}, None
    k = 0
    while k < len(order):
        g0 = gkey(order[k])
        m = g0[0]
        group = []
        while k < len(order) and gkey(order[k]) == g0:
            group.append(order[k])
            k += 1
        if m != cur_m:
            state, cur_m = {}, m
        updates = {}
        sk_of = lambda n: (n['step'], n['octave']) if scope == 'octave' else n['step']
        shared = {}
        if not notes[group[0]].get('grace'):
            for i in group:
                n = notes[i]
                if n.get('printed') is not None:
                    shared.setdefault(sk_of(n), set()).add((n['printed'], n.get('event')))
        for i in group:
            n = notes[i]
            sk = sk_of(n)
            pv = {p for p, ev in shared.get(sk, ()) if ev is None or ev != n.get('event')}
            if n.get('printed') is None and n.get('tie_from') is None and len(pv) == 1 and \
                    len({p for p, _ in shared.get(sk, ())}) == 1:
                out[i] = (next(iter(pv)), 'unison-shared')
                continue
            if n.get('printed') is not None:
                alt, why = n['printed'], 'printed'
                if n.get('tie_from') is not None and n['tie_from'] != alt:
                    why = 'tie-conflict'
                updates[sk] = alt
            elif n.get('tie_from') is not None:
                alt, why = n['tie_from'], 'tie'          # continues the pitch, does not set bar state
            elif sk in state:
                alt, why = state[sk], 'bar-state'
            else:
                alt, why = key_accidentals(key_of(n)).get(n['step'], 0), 'key'
            out[i] = (alt, why)
        state.update(updates)
    return out


# ----------------------------------------------------------------------------- naming systems
MAJOR_TONIC = {0: ('C', 0), 1: ('G', 0), 2: ('D', 0), 3: ('A', 0), 4: ('E', 0), 5: ('B', 0), 6: ('F', 1), 7: ('C', 1),
               -1: ('F', 0), -2: ('B', -1), -3: ('E', -1), -4: ('A', -1), -5: ('D', -1), -6: ('G', -1), -7: ('C', -1)}
FIXED_DO = {'C': 'Do', 'D': 'Re', 'E': 'Mi', 'F': 'Fa', 'G': 'Sol', 'A': 'La', 'B': 'Si'}
# movable do, chromatic syllables (Kodály / US practice): (degree 0-6 in major, alteration vs major scale)
MOV_DO = {(0, 0): 'Do', (0, 1): 'Di', (1, -1): 'Ra', (1, 0): 'Re', (1, 1): 'Ri', (2, -1): 'Me', (2, 0): 'Mi',
          (3, 0): 'Fa', (3, 1): 'Fi', (4, -1): 'Se', (4, 0): 'Sol', (4, 1): 'Si', (5, -1): 'Le', (5, 0): 'La',
          (5, 1): 'Li', (6, -1): 'Te', (6, 0): 'Ti'}
MAJOR_STEPS = [0, 2, 4, 5, 7, 9, 11]


def degree(step, alter, tonic):
    """scale degree 0-6 and chromatic deviation from the MAJOR scale on `tonic` (letter, alter)."""
    tl, ta = tonic
    deg = (LETTERS.index(step) - LETTERS.index(tl)) % 7
    semis = (SEMI[step] + alter - SEMI[tl] - ta) % 12
    rel = semis - MAJOR_STEPS[deg]
    rel = rel - 12 if rel > 6 else rel + 12 if rel < -6 else rel
    return deg, rel


def label(step, alter, octave, naming, tonic=None, mode='major'):
    """Label text for one note. tonic: (letter, alter) - REQUIRED for movable-do / jianpu (the key signature
    is not the key: callers pass an explicit tonic or mark the label as assumed)."""
    system = naming.get('system', 'letter')
    acc = ACC_ASCII if naming.get('accidentals') == 'ascii' else ACC_UNI
    if system == 'letter':
        return step + acc[alter] + (str(octave) if naming.get('octave') else '')
    if system == 'fixed-do':
        syl = FIXED_DO[step]
        if step == 'B' and naming.get('ti', 'Si') == 'Ti':
            syl = 'Ti'
        return syl + acc[alter]
    if tonic is None:
        raise ValueError('movable-do / jianpu need a tonic')
    ref = tonic
    if mode == 'minor' and naming.get('minor', 'la-based') == 'la-based':
        # la-based minor: syllables of the relative major (tonic = La)
        tl, ta = tonic
        li = (LETTERS.index(tl) + 2) % 7
        L = LETTERS[li]
        semis = (SEMI[tl] + ta + 3) % 12
        ref = (L, (semis - SEMI[L] + 6) % 12 - 6)
    deg, rel = degree(step, alter, ref)
    if system == 'movable-do':
        return MOV_DO.get((deg, rel), f'{deg + 1}{acc.get(rel, "?")}')
    if system == 'jianpu':
        return (acc.get(rel, '?') if rel else '') + str(deg + 1)
    raise ValueError(system)


def fifths_tonic(fifths):
    return MAJOR_TONIC[fifths]


def dur_name(ql):
    """quarterLength (Fraction) -> printable name for diagnostics."""
    names = {Fraction(4): 'whole', Fraction(2): 'half', Fraction(1): 'quarter', Fraction(1, 2): 'eighth',
             Fraction(1, 4): '16th', Fraction(1, 8): '32nd', Fraction(3): 'dotted half', Fraction(3, 2): 'dotted quarter',
             Fraction(3, 4): 'dotted eighth', Fraction(6): 'dotted whole'}
    return names.get(Fraction(ql), str(Fraction(ql)))


# ----------------------------------------------------------------------------- written vs sounding duration (v2.2)
# One rule for every consumer (checks, sweep, PDF, MusicXML export, rhythm parser):
#   d_sounding = d_written * prod(normal / actual) over the (possibly nested) tuplet ratios
#   d_written  = base * (2 - 2**-dots)
# v2.1 multiplied every tuplet by 3/2 and recognised only single dots with numerator 3 (7/4 = double-dotted
# quarter was "not dotted"; 5:4 quintuplets were judged hollow/filled with the wrong factor).
TYPE_QL = {'breve': Fraction(8), 'whole': Fraction(4), 'half': Fraction(2), 'quarter': Fraction(1),
           'eighth': Fraction(1, 2), '16th': Fraction(1, 4), '32nd': Fraction(1, 8), '64th': Fraction(1, 16),
           '128th': Fraction(1, 32)}


def parse_tuplets(tup):
    """'3:2' | '5:4,3:2' (nested, outer first) | [[3, 2], ...] | None -> [(actual, normal), ...]"""
    if not tup:
        return []
    if isinstance(tup, str):
        out = []
        for x in tup.split(','):
            a, _, n = x.strip().partition(':')
            out.append((int(a), int(n) if n else {2: 3, 3: 2, 4: 3, 5: 4, 6: 4, 7: 4, 9: 8}.get(int(a), int(a) - 1)))
        return out
    return [(int(a), int(n)) for a, n in tup]


def tuplet_factor(tup):
    f = Fraction(1)
    for a, n in parse_tuplets(tup):
        f *= Fraction(n, a)
    return f


def written_duration(dur, tup):
    """sounding quarterLength (+ tuplet ratios) -> written quarterLength (what the notehead/flags/dots show)"""
    return Fraction(dur) / tuplet_factor(tup)


def written_type(dur, tup=None, type_=None, dots=None):
    """-> (type name, dots) of the WRITTEN value. Uses the printed type/dots when the source gave them
    (MusicXML <type>/<dot>), else infers from the written duration; (None, None) if no plain/dotted value fits
    (e.g. 5/16 - an engraving error or a value that needs a tie)."""
    if type_ in TYPE_QL:
        return type_, int(dots or 0)
    w = written_duration(dur, tup)
    if w == 0:
        return 'grace', 0
    for name, base in TYPE_QL.items():
        for d in range(0, 4):
            if base * (2 - Fraction(1, 2 ** d)) == w:
                return name, d
    return None, None


def is_hollow(dur, tup=None, type_=None, dots=None):
    """open notehead: half, whole, breve (written value, not sounding)"""
    t, _ = written_type(dur, tup, type_, dots)
    return t in ('half', 'whole', 'breve')


def dot_count(dur, tup=None, type_=None, dots=None):
    t, d = written_type(dur, tup, type_, dots)
    return d or 0


# ----------------------------------------------------------------------------- instruments (2.3: accompaniment)
# Name words -> GM program, written-to-sounding transposition (chromatic semitones, diatonic steps), role.
# Matching is by substring of the lower-cased part name; the FIRST matching row wins, so specific names come before
# general ones ("bass clarinet" before "clarinet", "double bass" before the vocal "bass"). A transposition guessed
# from a name is never applied silently: validate.py reports E_TRANSPOSE_UNSET until set_transpose confirms it.
INSTRUMENTS = [
    # (words, program, (chromatic, diatonic), percussion)
    (('double bass', 'contrabass', 'kontrabass', 'string bass', 'd.b.', 'db.', 'cb.', '低音提琴', '倍大提琴'), 32, (-12, -7), False),
    (('bass guitar', 'electric bass', 'e-bass', 'bass gtr', '電貝斯', '贝斯'), 33, (-12, -7), False),
    (('bass clarinet', 'bass cl', '低音單簧管'), 71, (-14, -8), False),
    (('piccolo', '短笛'), 72, (12, 7), False),
    (('glockenspiel', 'glock', '鐵琴'), 9, (24, 14), False),
    (('xylophone', 'xyl', '木琴'), 13, (12, 7), False),
    (('celesta', 'celeste', '鋼片琴'), 8, (12, 7), False),
    (('timpani', 'timp', 'pauken', '定音鼓'), 47, (0, 0), False),
    (('drum', 'percussion', 'perc', 'cymbal', 'tambourine', 'triangle', 'cajon', 'cajón', 'djembe', 'shaker',
      'woodblock', 'wood block', 'claves', 'bongo', 'conga', '鼓', '鈸', '鈴鼓', '三角鐵', '打擊'), 0, (0, 0), True),
    (('piano', 'pno', 'klavier', 'pianoforte', 'keyboard', 'kbd', 'accompaniment', 'accomp', '鋼琴', '钢琴', '伴奏'), 0, (0, 0), False),
    (('organ', 'org.', 'orgel', 'orgue', 'organo', '管風琴', '風琴'), 19, (0, 0), False),
    (('harpsichord', 'cembalo', '大鍵琴'), 6, (0, 0), False),
    (('harp', 'harfe', '豎琴'), 46, (0, 0), False),
    (('guitar', 'gitarre', 'gtr', '吉他'), 24, (-12, -7), False),
    (('marimba', '馬林巴'), 12, (0, 0), False),
    (('vibraphone', 'vibes', '顫音琴'), 11, (0, 0), False),
    (('violoncello', 'cello', 'vc.', '大提琴'), 42, (0, 0), False),
    (('viola', 'vla', '中提琴'), 41, (0, 0), False),
    (('violin', 'vln', 'vn.', 'violino', 'geige', '小提琴'), 40, (0, 0), False),
    (('strings', 'string', '弦樂'), 48, (0, 0), False),
    (('flute', 'flauto', 'flöte', 'fl.', '長笛'), 73, (0, 0), False),
    (('recorder', 'blockflöte', '直笛'), 74, (0, 0), False),
    (('cor anglais', 'english horn', '英國管'), 69, (-7, -4), False),
    (('oboe', 'ob.', '雙簧管'), 68, (0, 0), False),
    (('clarinet in a', 'clarinet (a)', 'a clarinet', 'cl. in a'), 71, (-3, -2), False),
    (('clarinet in e', 'e♭ clarinet', 'eb clarinet'), 71, (3, 2), False),
    (('clarinet', 'klarinette', 'cl.', '單簧管', '豎笛'), 71, (-2, -1), False),
    (('contrabassoon', 'contrafagott', '低音管'), 70, (-12, -7), False),
    (('bassoon', 'fagott', 'bsn', '巴松管'), 70, (0, 0), False),
    (('soprano sax', '高音薩克斯'), 64, (-2, -1), False),
    (('alto sax', 'altsax', '中音薩克斯'), 65, (-9, -5), False),
    (('tenor sax', 'tenorsax', '次中音薩克斯'), 66, (-14, -8), False),
    (('baritone sax', 'bari sax', '上低音薩克斯'), 67, (-21, -12), False),
    (('horn in f', 'french horn', 'horn', 'corno', 'cor', 'hn.', '法國號'), 60, (-7, -4), False),
    (('trumpet in c', 'c trumpet'), 56, (0, 0), False),
    (('trumpet', 'tromba', 'trompete', 'tpt', '小號'), 56, (-2, -1), False),
    (('bass trombone',), 57, (0, 0), False),
    (('trombone', 'posaune', 'tbn', '長號'), 57, (0, 0), False),
    (('tuba', '低音號'), 58, (0, 0), False),
    (('accordion', 'akkordeon', '手風琴'), 21, (0, 0), False),
    (('erhu', '二胡'), 110, (0, 0), False),
]
VOCAL_WORDS = ('soprano', 'sopran', 'mezzo', 'alto', 'contralto', 'tenor', 'tenore', 'baritone', 'bariton', 'bass',
               'basso', 'voice', 'vox', 'choir', 'chorus', 'solo', 'cantus', 'altus', 'bassus', '女高', '女低', '男高',
               '男低', '男中', '合唱', '獨唱', '人聲', '高音', '中音', '低音')
VOCAL_ABBR = {'s', 'a', 't', 'b', 'bar', 'br', 'ms', 's1', 's2', 'a1', 'a2', 't1', 't2', 'b1', 'b2', 'sa', 'tb',
              'satb', 'ssaa', 'ttbb', 'mez'}


def instrument_guess(name):
    """-> dict(role 'voice'|'accompaniment', program, transpose (chromatic, diatonic), percussion, matched) or role
    'voice' when the name reads as a voice part. A guess, recorded as such; never a substitute for the print."""
    nm = (name or '').strip().lower()
    for words, prog, tr, perc in INSTRUMENTS:
        for w in words:
            if w in nm and not (w in ('cor', 'cl.', 'fl.', 'ob.', 'perc', 'drum', 'org.') and not _word(nm, w)):
                return dict(role='accompaniment', program=prog, transpose=tr, percussion=perc, matched=w)
    token = nm.replace('.', '').replace(' ', '')
    if token in VOCAL_ABBR or any(w in nm for w in VOCAL_WORDS):
        return dict(role='voice', program=52, transpose=(0, 0), percussion=False, matched=nm)
    return dict(role='unknown', program=52, transpose=(0, 0), percussion=False, matched=None)


def _word(nm, w):
    import re
    return re.search(r'(^|[^a-z])' + re.escape(w.rstrip('.')) + r'($|[^a-z])', nm) is not None


def part_role(part):
    """explicit part['role'] first (set_part / import), the name as a fallback; unknown counts as voice"""
    r = part.get('role') or instrument_guess(part.get('name')).get('role')
    return 'accompaniment' if r == 'accompaniment' else 'voice'


def transpose_pitch(step, alter, octave, diatonic, chromatic):
    """written -> sounding (or back with negated arguments): move the letter by `diatonic` steps, then set the
    alteration so the distance is `chromatic` semitones (B♭ clarinet: diatonic -1, chromatic -2: written D -> C)"""
    d = octave * 7 + LETTERS.index(step) + diatonic
    o2, s2 = divmod(d, 7)
    step2 = LETTERS[s2]
    alt2 = midi_number(step, octave, alter) + chromatic - midi_number(step2, o2, 0)
    return step2, alt2, o2


def sounding_key(n, part):
    """MIDI key of one stored note. Stored pitches are WRITTEN for transposing instruments (the page is the
    source; accidentals follow the written key) and already include ottava lines (8va = sounding); unpitched
    percussion notes carry a GM drum key."""
    if n.get('unpitched'):
        return int(n.get('perc_key') or part.get('perc_key') or 38)
    return midi_number(n['step'], n['octave'], n['alter']) + int((part.get('transpose') or {}).get('chromatic', 0))


# ----------------------------------------------------------------------------- accidental columns (3.0 rc3, P1-01)
# references/musescore-research.md ACC-5. Behaviour of MuseScore 4's accidental stacking re-implemented in our own
# words (GPL source read, nothing copied). Vertical extents of the signs in staff spaces relative to their note's
# line (y up), measured on MuseScore 4.7.8 / Leland glyph outlines (tests/musescore_accidental_gt.py).
ACC_EXTENT = {'sharp': (-1.34, 1.34), 'natural': (-1.30, 1.30), 'flat': (-0.71, 1.81), 'double-flat': (-0.71, 1.81),
              'double-sharp': (-0.55, 0.55)}
ACC_TYPE = {1: 'sharp', -1: 'flat', 0: 'natural', 2: 'double-sharp', -2: 'double-flat'}


def _acc_clear(a, b):
    """True when two signs can stand in one column (no vertical overlap, with the engraver's small clearance)"""
    if a['type'] == b['type'] == 'natural' and abs(a['pos'] - b['pos']) == 5:
        return True                                    # naturals a sixth apart interlock
    gap = 0.05 if a['type'] == b['type'] == 'sharp' else 0.15
    lo_a, hi_a = (a['pos'] / 2 + e for e in ACC_EXTENT[a['type']])
    lo_b, hi_b = (b['pos'] / 2 + e for e in ACC_EXTENT[b['type']])
    return hi_a + gap <= lo_b or hi_b + gap <= lo_a


def _acc_octave(a, b):
    return a['type'] == b['type'] and a['pos'] != b['pos'] and (a['pos'] - b['pos']) % 7 == 0


def _acc_zigzag(group):
    """standard order: outermost signs first, alternating top / bottom; an octave partner follows directly"""
    left, out, top = list(group), [], True
    while left:
        a = left.pop(0) if top else left.pop()
        out.append(a)
        octv = [b for b in left if _acc_octave(a, b)]
        for b in octv:
            left.remove(b); out.append(b)
        top = True if octv else not top
    return out


def _acc_compact(group):
    """large groups: fill each column with as many signs as fit, working down (or up) the chord"""
    left, out, top, bottom = list(group), [], True, group[-1]
    while left:
        a = left.pop(0) if top else left.pop()
        out.append(a)
        fits, hit = False, a is bottom
        octv = [b for b in left if _acc_octave(a, b) and ((b['pos'] < a['pos']) if top else (b['pos'] > a['pos']))]
        for b in octv:
            left.remove(b); out.append(b); fits = True; a = b; hit = hit or b is bottom
        for b in (list(left) if top else list(reversed(left))):
            if (top and b['pos'] > a['pos']) or (not top and b['pos'] < a['pos']):
                continue
            if _acc_clear(a, b) and not any(_acc_octave(b, c) for c in group if c is not b):
                left.remove(b); out.append(b); fits = True; a = b; hit = hit or b is bottom
        top = True if (hit or (fits and len(group) <= 6)) else not top
    return out


def _acc_count_columns(order):
    col, mx = {id(order[0]): 0}, 0
    for i in range(1, len(order)):
        col[id(order[i])] = mx
        for j in range(i - 1, -1, -1):
            if col[id(order[j])] < mx:
                continue
            if not _acc_clear(order[i], order[j]):
                mx += 1; col[id(order[i])] = mx
    return mx


def acc_columns(accs):
    """accs: [dict(pos=staff step (0 = bottom line, + = up), type='sharp'|'flat'|...)] -> column per sign, 0 = next
    to the noteheads, in input order. Signs are placed in stacking order and each goes as close to the chord as
    the signs already placed beside it (vertically overlapping) allow."""
    if not accs:
        return []
    items = sorted(({'pos': a['pos'], 'type': a['type'], 'i': k} for k, a in enumerate(accs)), key=lambda a: -a['pos'])
    groups = [[items[0]]]
    for a, b in zip(items, items[1:]):
        if a['pos'] - b['pos'] >= 6:              # a seventh or more apart: a separate sub-chord
            groups.append([b])
        else:
            groups[-1].append(b)
    merged = True
    while merged and len(groups) > 1:            # tiny neighbouring sub-chords are laid out together
        merged = False
        for i in range(len(groups) - 1):
            if len(groups[i]) + len(groups[i + 1]) <= 3:
                groups[i] += groups.pop(i + 1); merged = True
                break
    col, placed = {}, []
    for g in groups:
        if len(g) <= 3:
            order = _acc_zigzag(g)
        elif len(g) > 6:
            order = _acc_compact(g)
        else:
            z, c = _acc_zigzag(g), _acc_compact(g)
            order = c if _acc_count_columns(c) < _acc_count_columns(z) else z
        for a in order:
            blocking = [col[b['i']] for b in placed if not _acc_clear(a, b)]
            col[a['i']] = max(blocking) + 1 if blocking else 0
            placed.append(a)
    return [col[k] for k in range(len(accs))]


def acc_anchor(top, bottom, typ):
    """staff-space y (up) of the note line a printed sign belongs to, from the sign's own top / bottom (y up):
    sharps and naturals are centred on the line, flats sit with the bowl on it (the stem rises above)"""
    lo, hi = ACC_EXTENT.get(typ, (-1.3, 1.3))
    return ((top - hi) + (bottom - lo)) / 2


def attribute_accidentals(signs, notes, tol=0.6):
    """one-to-one sign -> note by vertical anchor. signs: [dict(type, top, bottom)] in staff spaces (y up,
    bottom line = 0); notes: [staff positions]. -> list of note index or None per sign. Nearest-first matching
    let two signs of a dense chord claim one note (a second, a sharp above a flat); an assignment cannot."""
    import numpy as _np
    from scipy.optimize import linear_sum_assignment
    if not signs or not notes:
        return [None] * len(signs)
    M = _np.full((len(signs), len(notes)), 1e6)
    for i, s in enumerate(signs):
        y = acc_anchor(s['top'], s['bottom'], s['type']) * 2           # in staff steps
        for j, p in enumerate(notes):
            if abs(y - p) <= tol * 2:
                M[i, j] = abs(y - p)
    r, c = linear_sum_assignment(M)
    out = [None] * len(signs)
    for i, j in zip(r, c):
        if M[i, j] < 1e6:
            out[i] = int(j)
    return out


def acc_order_consistent(pos_types, xs, sp, tol=0.35):
    """does the printed left-to-right order of a chord's signs fit the stacking rule? pos_types: [(pos, type)],
    xs: right edge of each sign (page px). False when a sign predicted further from the chord stands clearly to
    the RIGHT of one predicted nearer (attribution or pitch probably wrong). Engravers differ in details, so this
    is a risk signal, never a refusal."""
    cols = acc_columns([dict(pos=p, type=t) for p, t in pos_types])
    for i in range(len(cols)):
        for j in range(len(cols)):
            if cols[i] > cols[j] and xs[i] > xs[j] + tol * sp:
                return False
    return True
