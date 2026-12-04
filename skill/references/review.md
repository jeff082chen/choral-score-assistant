# Review: procedure, corrections, diagnostic codes

Contents: 1 procedure · 1b page checks · 2 score.json corrections (OMR route) · 3 CV corrections · 4 codes ·
5 what to report · 6 release levels (final / checked)

## 1 Procedure

1. `validate.py work/score.json --report work/validation.json` - errors first; every error is either fixed or the
   bar stays out of the delivery.
2. `review.py score job.json --parts ... [--risk-only]` → `work/review/*.png` + `queue.md` (most flagged first).
   Boxes = notehead the note is linked to (red = an error/risk touches the event), small number = event order,
   pitch name next to the box. A note WITHOUT a box was not linked: look for it in the print.
3. For each crop, compare with the print - not with what looks musically plausible:
   - **heads**: every printed head has a box; no box on rests/dots/text
   - **complex chords** (R_CHORD3, R_ACC2, R_SECOND): list every head bottom→top with its staff position →
     list every accidental glyph left of the chord (columns, brackets, double sharps) → decide which head each
     glyph belongs to (vertical centre: sharp/natural centre, flat bulb) → apply key signature and the bar state →
     check the spelled chord in `score.py show`
   - **rhythm** (E_MEASURE_*, R_TUPLET, W_VOICE_GAP): `score.py show --part X --measures m` and check per voice the
     onset of every event against the print; missed augmentation dots and rests are the usual cause; equal
     sums only prove a necessary condition
   - **voices** (R_MULTIVOICE): stem direction = voice; whole notes belong to the voice whose rhythm they complete
   - **ties** (E_TIE_DANGLING, R_TIE_BAR): a tie joins the same staff position; an arc between different
     positions is a slur
4. Write corrections, `score.py apply`, re-validate, then `check.py boxes job.json --apply` and
   `check.py run job.json --checks ... --parts ...` (§1b); work every flag.
5. `check.py sweep job.json --parts ...` after the LAST correction, look at the images, and mark what was compared
   with the print - a mark needs `evidence` (the sweep image at the current content revision) and `aspects`:
   `{"op": "mark", "part": "P4", "measures": [0,1], "aspects": ["pitch","rhythm"], "evidence": {"kind": "sweep", "ref": "work/sweep/000_p3_s0_b1-2.png"}}`.
   A mark without evidence is refused; a later change to a marked bar makes the mark stale. Which bars must be
   marked depends on the release level (§6). `overlay.py --only-status reviewed` labels only reviewed bars (the
   copy is then a DRAFT, because unreviewed bars are left unlabelled).
6. `review.py zoom job.json PAGE X0 Y0 X1 Y1 out.png` for anything unclear (pixel ruler; `--rect` for the
   straightened page used by the CV route).

## 1b Checks against the page and the engraving rules behind them (v2.1)

Run `check.py run job.json --checks verify,accrules,tiecheck,hollowcheck,seconds,align,extraheads --parts ...`
after every correction round (`check.py boxes --apply` first; the files in `scripts/checks/` are the
implementation and 2.1 compatibility wrappers). What each rule
catches, measured on a 79-bar SATB + piano photo after the first full review had passed the validator:

| rule | check | found |
|---|---|---|
| in a second the upper head is right of the stem side; a head on the far side implies a second | `seconds.py`, `extraheads.py` | 3 chord notes the OMR never read (displaced heads) |
| hollow heads: ring outline at the pitch position, not one step off | `hollowcheck.py` | a 4-note arpeggiated half-note chord read two steps off |
| an accidental belongs to the head at its vertical centre (sharp/natural: middle, flat: bowl); columns from the top note outward; a glyph left of a displaced head belongs to its neighbour | `accrules.py` | 118 of 131 needed accidentals matched by height and type; every remaining flag was a glyph merged with a slur/stem |
| a tie joins two heads on the same position; an accidental is not repeated on a tied note, so a re-printed one after the barline means a new attack | `tiecheck.py` + sweep | 12 ties missing or misplaced (inner notes of held piano chords, divisi chords, a triplet tie on the wrong note - which also moved two syllables of the lyrics) |
| notes at one onset line up vertically in a system | `align.py` | 25 OMR boxes swapped after onset fixes (same-pitch pairs) |
| dots of line notes move into a space; in two-voice staves upper voice up, lower down | `verify.py` | false NO-DOT flags disappear |

Flags are leads: most `verify`/`tiecheck` flags were adjacent accidentals, rests, beams or staff lines. Then look
at the `check.py sweep` images bar by bar (print faded, data drawn on top: ellipse = pitch position, text = name and
written duration) - every bar, every staff. Lyrics hang on the note list: after any tie change rebuild the
lyric alignment and compare the syllable → note mapping with the print.

## 2 score.json corrections (`score.py apply score.json corrections.json`)

```json
{"base_revision": "<meta.revision of the score you reviewed>", "ops": [
 {"op": "set_pitch",   "note": "P5.m29.s1.v1.o1.n2", "pitch": "C#4"},         locked; use for editorial cases
 {"op": "set_printed", "note": "...n0", "printed": "#"},                      printed accidental -> bar re-spelled
 {"op": "del_note",    "note": "...n3"},       {"op": "add_note", "event": "...", "pitch": "Eb4", "printed": "b"},
 {"op": "set_dur",     "event": "P4.m1.s1.v1.o1_4", "dur": "3/4", "tuplet": null},
 {"op": "set_onset",   "event": "...", "onset": "1"},   {"op": "set_voice", "event": "...", "voice": "2"},
 {"op": "add_event",   "part": "P5", "staff": 1, "voice": "1", "measure": 29, "onset": "2", "dur": "1/2",
                       "pitches": ["G3", "B3"]},                              no pitches = rest
 {"op": "del_event",   "event": "..."},       {"op": "set_rest", "event": "..."},
 {"op": "tie",         "from": "...n0", "to": "...n0"},   {"op": "untie", "note": "...n0"},
 {"op": "set_clef",    "part": "P3", "staff": 1, "measure": 0, "clef": "treble8", "old": "treble"},
 {"op": "set_key",     "measure": 12, "key": -3},       {"op": "set_tempo", "measure": 0, "bpm": 48, "beat": "1"},
 {"op": "set_measure", "measure": 0, "pickup": true, "length": "1"},
 {"op": "set_lyric",   "event": "...", "verse": 1, "text": "lâng"},
 {"op": "set_ottava",  "part": "P6", "staff": 1, "measure": 12, "onset": "2", "to_measure": 14, "shift": 1},
 {"op": "set_transpose", "part": "P7", "chromatic": -2, "diatonic": -1},     B-flat instrument; 0/0 = concert pitch
 {"op": "set_part",    "part": "P8", "role": "accompaniment", "midi_program": 19, "perc_key": 54},
 {"op": "set_unpitched", "part": "P9", "staff": 1, "key": 54},               or "notes": [...], "unpitched": false
 {"op": "mark",        "part": "P4", "measures": [0, 1], "aspects": ["pitch", "rhythm"],
                       "evidence": {"kind": "sweep", "ref": "work/sweep/000_p3_s0_b1-2.png"}}]}
```
Ids are names, not positions: an event keeps its id when its onset is corrected; new events get a suffix.
Unknown ids, a tie between different staff positions or between non-adjacent notes → error, nothing written.
After the ops every touched bar (and the next) is re-spelled by the accidental state machine; `set_pitch`
notes are locked and kept.

## 3 CV corrections (`apply.py`, file `work/corrections_cv.json`)

Note ids are `<sid>@x<x>p<pos>` (x on the straightened page, pos = half-spaces above the bottom line), printed
under each note on the `review.py notes` sheets. Keys: `del`, `printed`, `pitch`, `add`, `tie`, `untie`,
`voice` - see `apply.py --help`. The whole staff is re-spelled after the changes.

## 4 Diagnostic and risk codes (validate.py)

| code | meaning | usual cause / fix |
|---|---|---|
| E_MEASURE_UNDER / OVER | voice 1 does not fill / overflows the bar | missed dot, missed rest, wrong duration → `set_dur`, `add_event` |
| E_VOICE_OVERLAP | events of one voice overlap | wrong onset or voice → `set_onset`, `set_voice` |
| W_VOICE_GAP / W_UNDER_OTHER | gap in a voice / voice 2+ only partly present | often legitimate (partial voice); hidden rest |
| E_TIE_DANGLING | tie without partner, or ending elsewhere | engine wrote two starts; slur read as tie → `untie`/`tie` |
| E_PLAYBACK | D.C./D.S./Coda/Fine | pass the order: `midi.py --order "0-7,0-3,8-20"` |
| W_ACC_RULE | stored alteration differs from the accidental rules | courtesy accidental missing, wrong key, engine guess |
| W_RANGE | outside `--ranges` | wrong clef (tenor treble8!), wrong ledger count |
| R_CHORD3, R_ACC2, R_SECOND | chord with 3+ heads / 2+ accidentals / displaced seconds | check every head and glyph |
| R_TUPLET, R_TIE_BAR, R_MULTIVOICE, R_LOW_GRADE | timing risks / low engine confidence | check onsets |
| R_OTTAVA | note under an 8va/8vb line | check where the line starts and ends; `set_ottava` |
| E_TRANSPOSE_UNSET | name reads as a transposing instrument, no transposition recorded (blocks MIDI) | read "in B♭/F/A" on the print → `set_transpose` |
| W_PERC_KEY | unpitched notes without a GM drum key | `set_part perc_key` / `set_unpitched key` |

Risk flags are where errors concentrate; no flag does not mean correct.

## 5 What to report to the user

Release level of each file (FINAL / CHECKED / DRAFT, from its manifest), bars reviewed vs not reviewed (from the
marks); for CHECKED copies the risk bars, the sample size, the sample errors and the error bound per part, pages missing from OMR, layout conflicts (labels not drawn),
every judgement call (divisi line, editorial accidentals, cue notes, ambiguous rhythm in the print).

## v2.2: evidence, staleness, measured checks
- `mark` needs `evidence` ({"kind": "sweep", "ref": "work/sweep/NNN_....png"} at the current content revision,
  or zoom / reengrave / image / user / truth) and `aspects` (pitch, rhythm). Re-run `check.py sweep` after the
  last correction, look at every image, then mark.
- `set_dur` drops the engine's printed value; `set_type` sets or clears it; the validator's W_TYPE_DUR lists
  events whose printed value no longer matches the duration (69 on the test score, all from corrections).
- Before trusting a clean check report, run `mutation_test.py`; test score: filled-head one-step errors
  36-37/37, open heads 3/3, half→quarter 9-10/10, unprinted accidentals 15/15, ties 11-15/15.
- Flags that turned out to be detector limits were fixed in the detector (CHANGELOG 2.2.0); a flag you judge
  false is closed with `check.py resolve ... --as false-positive --reason`, never by ignoring it.

## 6 Release levels (2.3): final and checked

The release level is a choice for the user in Stage 0; both levels need the same complete scope, a clean
validator and the required page checks at the current content revision. They differ only in which bars a person
compared with the print:

| level | bars reviewed with evidence | file | when |
|---|---|---|---|
| final (default) | every delivered bar | `NAME.pdf` / `NAME.mid` | concert preparation, anything shared as "checked" |
| checked | every risk bar + a random sample of the others, until the 95 % upper bound on their error rate is at or below the target (default 15 %) | `NAME.CHECKED.pdf` (stamped on every page with the numbers) / `NAME.CHECKED.mid` | a quick practice copy of one part, first rehearsals, long scores |

Risk bars = bars with a validator error, warning or risk code (R_CHORD3, R_ACC2, R_SECOND, R_TUPLET, R_TIE_BAR,
R_MULTIVOICE, R_LOW_GRADE, R_OTTAVA, W_*) or a must-resolve page-check flag (open or resolved). In an
accompaniment part (`role`, or a piano/organ/instrument name) chords and several voices are the texture: there
only chords of 5+ heads count from R_CHORD3, and R_MULTIVOICE does not count (otherwise every piano bar would be a
risk bar and the checked level would equal final). Displaced seconds, accidental columns, tuplets, ties and
ottava lines still count. This is a judgement, not yet measured on a real piano part: run `mutation_test.py`
on the piano and say so when delivering. The sample is per part,
drawn by `check.py sample` with a seed fixed by the content revision (redrawing gives the same bars), from bars that
are neither risk bars nor sampled before.

```bash
python3 scripts/check.py run job.json --checks verify,accrules,tiecheck,hollowcheck,seconds --parts S   # work the flags first
python3 scripts/check.py sweep job.json --parts S
python3 scripts/check.py sample job.json --parts S          # lists the drawn bars with their sweep images
#   compare the risk bars and the drawn bars with the print, correct, mark them (evidence: sweep image)
python3 scripts/check.py sample job.json --parts S          # again: shows errors found and the bound; draws more if needed
python3 scripts/check.py status job.json --for names --parts S --release checked
python3 scripts/overlay.py job.json names_S.pdf --score work/score.json --parts S --release checked
```

How the bound works: a drawn bar that changes after it was drawn counted as an error in the sample (it needed a
correction). With k errors in n sampled bars the gate uses the one-sided 95 % Clopper-Pearson upper bound (0
errors: 1 - 0.05^(1/n); n = 19 gives 14.6 %). Each error raises the bound, so `check.py sample` asks for more bars
(1 error: 30 bars for 15 %). A part with fewer bars than the sample needs is reviewed completely. Draw the sample
AFTER working the check flags: corrections made because of a flag would otherwise count as sample errors (safe,
but costly). Assumptions to state when delivering: the bound covers the non-risk bars only and treats them as
exchangeable; errors cluster in risk bars, which are all reviewed. Savings grow with length: on a 25-bar part
the sample is 19 bars, on a 120-bar part still about 19 + the risk bars.
