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
- 3.0 (rc3) `mutation_test.py`: an untouched copy is checked first (baseline); at most one mutation per staff-bar;
  a mutation counts as caught only by a NEW must-resolve flag on the mutated note / event (bar-level checks: the
  bar) from a check that can see that kind of error; a new flag in an unmutated bar is a false positive (the bar
  after a mutation is excluded: ties carry over). Kinds: pitch, alter, duration, rhythm, rest, missing_note,
  extra_note, voice, tie_removed, tie_added, lyric. Birthday Madrigals mvt 1 (S/A/T/Bar/B + piano, 3 seeds x 10
  per kind): pitch 28/30, alter 30/30, duration 30/30, rhythm 20/30, rest 30/30 and missing note 29/30 - but
  only through the ADVISORY extraheads blobs (30 and 26 of them), extra note 29/30, voice 12/30, tie removed
  26/30, tie added 22/30, lyric 30/30; false positives 0 in unmutated bars (26 consequence flags in mutated
  bars). On the corrected score the checks stand at verify 13, tiecheck 25 and hollowcheck 1 must-resolve flags
  (each resolved after looking at the page) - that is their false-positive load per release.
  Reading: a missing note or a note read as a rest is NOT blocked by any required check - it is caught only by
  extraheads, which flags 142 of 497 bars on this score and therefore cannot gate; the sweep review carries it.
  A voice reassignment is mostly invisible on the page (12/30, via the validator's gaps). `lyricpos` re-runs the
  syllable assignment on the current note positions; it agrees with how the bindings were made, so its 30/30 is
  an upper bound (it cannot catch a syllable the original assignment already put on the wrong note).
- 3.0.0: two validator errors and two promoted page checks target what rc3 could not see. E_VOICE_SPLIT (one
  line split over two voice ids whose notes never overlap) and E_VOICE_IDENTITY (a bar in a voice id the staff uses
  in none of the 4 bars around it) block midi and musicxml. `align` makes a head that stands in the column of
  ANOTHER onset of the bar must-resolve; `extraheads` makes a blob must-resolve only when the evidence is strong
  (head score >= 0.9 in a chord column or at a rest's onset column) - weaker blobs stay advisory. `mutation_test.py`
  also reports the gate-block rate: any new non-advisory flag in the mutated bar or the next. Same protocol:
  厝 (photographed, held out from tuning): voice 20 -> 29/30, rhythm 30/30, rest 27/30 with 8 only advisory (rc3
  23), missing note 27/30 with 6 only advisory (rc3 19), pitch 22/30, tie removed 18/30, tie added 26/30, 4 false
  flags (one chord), gate block 92.1 %. Birthday: voice 12 -> 30/30, rhythm 20 -> 29/30 (in-sample: the align
  refinement was made after its misses), rest 30/30 with 3 only advisory, missing 29/30 with 5 only advisory, tie
  added 20/30, 2 false flags, gate block 93.0 %. Clean-score load: 28 (厝) and 66 (Birthday) blocking flags before
  review - each must be looked at once; on 厝 one of them (piano m48, a box on the wrong chord) was a real error
  that an earlier extraheads 'false positive' resolution had hidden.
- Flags that turned out to be detector limits were fixed in the detector (CHANGELOG 2.2.0); a flag you judge
  false is closed with `check.py resolve ... --as false-positive --reason`, never by ignoring it.

## 6 Release levels: final and checked

The release level is one of the goal questions of Stage 1 (frozen in the plan); both levels need the same complete scope, a clean
validator and the required page checks at the current content revision. They differ only in which bars a person
compared with the print:

| level | bars reviewed with evidence | file | when |
|---|---|---|---|
| final (default) | every delivered bar | `NAME.pdf` / `NAME.mid` | concert preparation, anything shared as "checked" |
| checked | every risk bar + a FIXED random sample of the others whose exact bound on the remaining error rate is at or below the target (default 15 %) | `NAME.CHECKED.pdf` (stamped on every page with the numbers) / `NAME.CHECKED.mid` | a quick practice copy of one part, first rehearsals, long scores |

Risk bars = bars with a validator error, warning or risk code (R_CHORD3, R_ACC2, R_SECOND, R_HEAD_COLUMNS,
R_TUPLET, R_TIE_BAR, R_MULTIVOICE, R_LOW_GRADE, R_OTTAVA, W_*) or a must-resolve page-check item (open or
resolved, or one the check could not look at). 3.0: one rule for every part - the 2.3 exemption of accompaniment
chords and voices had no error data behind it and is withdrawn. The statistics, the plan and what the bound does
and does not say: `references/sampling.md`.

```bash
python3 scripts/check.py run job.json --checks verify,accrules,tiecheck,hollowcheck,seconds --parts S   # work the flags first
python3 scripts/check.py sweep job.json --parts S
#   review every risk bar (mark with evidence)
python3 scripts/check.py sample job.json --parts S --plan       # freezes the population, draws the sample ONCE
#   compare each drawn bar with the print and record it, then correct errors and mark the bars
python3 scripts/check.py sample-result job.json "P1|12" correct --evidence work/sweep/004_p3_s1_b12-13.png --reviewer NAME
python3 scripts/check.py status job.json --for names --parts S --release checked
python3 scripts/overlay.py job.json out/names_S.pdf --score work/score.json --parts S --release checked
```

Draw the plan AFTER working the check flags and reviewing the risk bars: a later change to an unsampled bar voids
the plan. Plan sizes (alpha 0.05, target 15 %, no error found): N = 40 → 25 bars, 120 → 20, 300 → 19; small parts
are reviewed completely. An error found in the sample usually rejects the plan; there is no top-up.
