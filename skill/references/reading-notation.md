# Reading notation: the rules the scripts implement, and how to check them by eye

Contents: 1 accidentals · 2 chords and seconds · 3 voices · 4 rhythm and bar arithmetic · 5 ties vs slurs ·
6 clefs and transposition · 7 naming systems · 8 when the print breaks the rules

## 1 Accidentals (music.py `spell`)

- A printed accidental holds until the barline, for that staff position (letter AND octave) on that staff,
  across voices. Older editions may apply it to all octaves: job `"accidental_scope": "all-octaves"`.
- The key signature applies otherwise; a key change applies from its position on.
- A note tied over the barline keeps its pitch without a printed accidental, but it does NOT set the new
  bar's state: a later re-attack of that letter follows the key signature unless a new accidental is printed.
  (Engravers usually print a courtesy accidental there; when they don't, this rule decides.)
- Simultaneous notes (a chord; voices at one onset) are read against the state before that onset.
- Courtesy/cautionary accidentals (often in brackets) restate the state; they never change the pitch logic.
- Double sharp 𝄪 / double flat 𝄫 exist; a natural after them cancels both steps.
Sources: Gould, *Behind Bars* (accidentals chapter) - consulted from knowledge, not re-read for v2; MuseScore
behaviour checked by engraving the test fixtures (tests/fixtures).

## 2 Chords, displaced heads, accidental columns

- One stem = one chord: all heads touching it sound together, also the head on the "wrong" side of the stem.
- A second cannot be stacked: the upper head (stem up) or lower head (stem down) moves to the other side of
  the stem. Two heads at the same height on both sides of a stem are a unison/second, not two chords.
- Accidentals of a chord stand in columns left of the chord; the top accidental is usually closest to the
  heads, then alternating; octave-related accidentals align. Match each glyph to a head by its vertical
  anchor (sharp/natural: centre; flat: centre of the bulb), never by "nearest head to the left" alone.
  An accidental column can also belong to the other voice's note at the same onset.
- detect.py: heads of a chord are split by template matching at staff positions (thirds touch and merge into
  one blob); accidental glyphs are matched by min-cost assignment with "no match" allowed; a glyph that no
  head claims is reported (`acc_unmatched`). Stacked accidentals in 5-6-note chords remain the weak spot
  (synthetic fixture: 97% heads found, 84% fully spelled) - always review R_ACC2 chords.

## 3 Voices

- Two voices on one staff: stems up = voice 1 (upper), stems down = voice 2. Rests are displaced up/down.
- Whole notes have no stem: assign them to the voice whose bar they complete.
- Voice crossing, shared noteheads (one head, two stems) and voice changes inside a bar exist: the score
  model keeps per-event voices; `set_voice` fixes them. Selection "highest/lowest note" is applied only AFTER
  voices are known, and never replaces a real voice assignment.
- Piano: two staves, voices may cross staves; labels for the left hand go below (`--below P5:2`).

## 4 Rhythm and bar arithmetic (validate.py)

- Bar length L = 4·a/b quarters for a/b time (6/8 → 3, but felt in 2 dotted-quarter beats; tempo referent
  ♩. = 60 means 90 quarters per minute).
- Every complete voice fills L; chord tones and different voices are NOT added. Voice 1 must fill the bar
  (else E_MEASURE_UNDER); other voices may be partial (engravers omit rests of an inactive voice).
- Exceptions to model explicitly: pickup bar (`pickup`, with the last bar usually completing it), cadenza /
  unmeasured passages (`set_measure length`), grace notes (duration 0), multi-bar rests.
- Dots: a dot adds half the value, a second dot a quarter. Tuplets: n in the time of m (3:2 triplet, 5:4
  quintuplet; 6:4 sextuplet). Beams only group; a beam never makes notes simultaneous.
- A correct bar sum is only a necessary condition: check onsets event by event.

## 5 Ties vs slurs

A tie connects two adjacent notes of the SAME staff position (and pitch); it may cross barlines and system
breaks; in chords it can tie only some notes. A curve between different positions, or over several notes, is
a slur (phrasing - it never changes durations). A dotted half "tied" into a quarter of another pitch is a slur.

## 6 Clefs and transposition

- Tenor parts in choral music use treble8 (sounds an octave below). OMR engines often miss the small 8 and
  read plain treble → every tenor note an octave too high: `set_clef ... "clef": "treble8", "old": "treble"`.
- Clef changes inside a line: check the clef at each note (`clef_changes` / attrs with offsets).
- Transposing instruments (2.3): score.json stores them AS WRITTEN (the page and its key signature are the
  source; the accidental rules work on the written notes) with `part.transpose` = {chromatic, diatonic}; MIDI
  plays written + chromatic. B♭ clarinet / trumpet −2/−1, A clarinet −3/−2, horn in F −7/−4, cor anglais −7/−4,
  alto sax −9/−5, tenor sax −14/−8, double bass, guitar and bass guitar −12/−7 (octave below the print),
  piccolo, xylophone, celesta +12/+7, glockenspiel +24/+14. The transposition comes from the MusicXML
  `<transpose>` or from `set_transpose` after reading the part name on the print ("in B♭", "in F"); a name
  that suggests one blocks MIDI (E_TRANSPOSE_UNSET) until it is confirmed - also 0/0 when a score is printed in C.
  Labels: written by default (a label names the head it stands next to; that is what the player reads);
  `naming.transposing: "sounding"` labels concert pitch, e.g. for singers who take their notes from the
  instrument. Enharmonic spellings are different notes for labels (F♯ ≠ G♭) even with the same MIDI number.
- Ottava lines (8va, 8vb, 15ma): notes under the line sound one or two octaves from where they are printed.
  score.json stores the SOUNDING pitch and `event.ottava` (+1, −1, +2); the page checks and box linking use
  the printed position (pitch − ottava). OMR engines often miss the line or its end: R_OTTAVA marks the notes
  under a recorded line; a missed line shows as a whole passage an octave off in sweep images → `set_ottava`
  (`{"op": "set_ottava", "part": "P6", "staff": 1, "measure": 12, "onset": "2", "to_measure": 14, "shift": 1}`;
  shift 0 removes a line). Labels show letter names, which an octave does not change; with `naming.octave`
  they show the sounding octave.
- Unpitched percussion (percussion clef, x-heads): the display position is kept for the checks,
  `unpitched: true` + a GM drum key (`perc_key`, e.g. 54 tambourine, 38 snare, 35 bass drum) for playback; no
  note names are drawn (reported as unpitched_not_labelled). Pitched percussion (timpani, glockenspiel,
  marimba) are ordinary pitched parts.
- Grand staves and multi-staff parts: piano `Pno:2`, organ `Org:3` (pedal = staff 3), harp `Hp:2`. Notes that
  cross staves keep the staff of their notehead. The lowest staff is labelled below its staff by default.

## 7 Naming systems (music.label)

letter (C D E …), fixed-do (Do Re Mi … Si or Ti), movable-do (chromatic Di Ra Ri Me Fi Se Si Le Li Te; minor
la-based = syllables of the relative major, or do-based), jianpu degrees (1-7 with ♯/♭). Movable systems need
a confirmed tonic/mode map (`naming.tonic_map`: [[measure, "Eb", "major"], …]) - a key signature does not
identify the key (relative minor, modes, modulation, atonal passages). Degree numbers on the score are not a
full jianpu transcription (no octave dots, no rhythm).

## 8 When the print breaks the rules

Editions omit courtesy accidentals, misprint durations (a bar that cannot add up), or beam across rests. Read
what is printed, mark the bar, and ask the user when the intended reading changes what they sing. Do not
"correct" an unusual harmony to a common chord.
