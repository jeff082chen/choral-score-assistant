# Test report

## 3.0.0-rc1 (2026-12-04)

161 passed, 1 skipped (MuseScore not installed) - `tests/test_log_3.0.0-rc1.txt`. New: test_v30_p0.py (35),
test_v30_p0_more.py (17), test_v30_musescore.py (9); migrated: test_v23_release.py, test_v23_accompaniment.py,
test_p0.py helpers. Against the 2.3.0 scripts: 34 of 35, 14 of 17 and 7 of 9 fail (the passing ones are positive
controls or behaviour 2.3 already had) - `tests/baseline_2.3.0/v30_*.txt`. P0 matrix and the release decision:
`tests/ACCEPTANCE.md`. No 3.0 measurement on a real score yet: the 2.2 / 2.3 numbers below are from those versions.

# Test report - v2.3.0 (2026-12-04)

Environment: Linux container, Python 3.13 (numpy, scipy, opencv-python-headless, music21, mido installed;
no Audiveris, tesseract, fluidsynth, MuseScore). `python3 -m pytest -q tests/`: 99 passed, 1 skipped (MuseScore).
tests/test_v23_accompaniment.py (25 tests: instrument table, interval spelling, MusicXML import of a B-flat clarinet
with <transpose> and an 8va line and an unpitched tambourine, no transposition from a name, sounding MIDI pitch and
drums on channel 10 with the count-in compared, set_ottava, minus-one mixes, accompaniment risk bars, default
programs, written/sounding labels): all fail on 2.2.0 (tests/v23_baseline_2.2.0.txt), all pass on 2.3.0. Not
tested: placement of left-hand labels on a real PDF, OMR of a real piano part, mutation rates on piano.
tests/test_v23_release.py (9 tests: required-check rule shared by status/overlay/midi, check-report scope, the
checked level - sample drawing, determinism, error bound, risk bars, CHECKED file naming and STALE handling):
9 fail on 2.2.0 (`CSA_SCRIPTS=<2.2.0>/scripts`, tests/v23_baseline_2.2.0.txt), 9 pass on 2.3.0. The real-score
numbers below (2.2) were not re-run: 2.3 does not change recognition or label placement.

---

# Test and evaluation report - v2.2.0 (2026-12-04)

Environment: Linux container, Python 3.13, Audiveris 5.11, fluidsynth 2.3.4 + FluidR3_GM, ffmpeg, poppler,
tesseract 5. Reproduce: `python3 -m pytest -q tests/` and the commands named below.

## A Automated tests

| suite | result on 2.1.0 | result on 2.2.0 |
|---|---|---|
| test_p0.py (20, written first against 2.1.0) | 19 failed, 1 passed (`p0_baseline_2.1.0.txt`) | 20 pass |
| test_core.py, test_fixtures.py (inherited) | pass | pass |
| test_v22_tryerror.py (9, written after each fix - regression tests, not fail-first) | n/a | 9 pass |
| total | | 66 passed (MuseScore-dependent fixture tests skip when MuseScore is absent) |

## B Real score: Rutter, Birthday Madrigals 1 "It was a lover and his lass" (user's copy, PDF pp. 3-12)

71 bars; Soprano, Alto, Tenor, Baritone, Bass, piano (2 staves), optional double bass.
- OMR: Audiveris 5.11 per page; p4 needed a retry (parallel run crashed), p10 (no double bass) and p12 (7
  staves) needed per-page layouts, p10 the rectified variant was rejected by `source_layout` (7 bars instead
  of 8). Notehead linking 98.8 %. Two soprano systems (p4 s1, p10 s1) were missing in the engine output and
  filled with whole rests by it: detected as part_gaps, entered by hand, layout from staves.py (`fill-layout`).
- Corrections: 457 ops in 10 transactional batches (pitches, durations, ties, voices, 69 stale printed values,
  1 grace pitch found by the accidental check), then 185 evidence-bound marks (every vocal bar, pitch + rhythm,
  each citing the sweep image at the final content revision). Validator: OK for the five voices, 71 bars.
- Page checks on the corrected score (flags; must-resolve in brackets), first run of each check → final:

| check | first run | final |
|---|---|---|
| tiecheck | 186 | 0 |
| accrules | 101 | 0 |
| hollowcheck | 49 | 0 |
| seconds | 14 | 1 (ledger line under a whole note; resolved as false positive with reason) |
| verify | 10 | 1 (courtesy natural not in the data; not must-resolve) |
| boxes (estimated) | 34 unavailable (missing staves) | 0 unavailable, 0 unresolved |
| align / extraheads | evidence only | 199 / 146 leads, not must-resolve |

- Sensitivity measured with `mutation_test.py` (scratch copy, injected errors, checks verify + hollowcheck +
  accrules + tiecheck; must-resolve flags counted):

| injected error | before the verify fix (seed 7) | seed 5 | seed 21 |
|---|---|---|---|
| pitch ±1 step, open head | 12/12 | 3/3 | 3/3 |
| pitch ±1 step, filled head | 9/20 (verify+hollow only) | 37/37 | 36/37 |
| half → quarter | (not recorded) | 9/10 | 10/10 |
| unprinted sharp/flat | - | 15/15 | 15/15 |
| tie removed / tie added | 15/15, 14/15 (tie-only run) | 11/15, 12/15 | 13/15, 11/15 |

Ties are the weakest check (73-100 %): missed ties sit at system breaks and in dense beamed 16ths. The visual
sweep remains the review of record.

## C Deliverables of the real score (all FINAL, all gates passed)

| item | numbers |
|---|---|
| note-name PDFs (S, A, T, Bar, B; 10 pages each) | labels placed = expected: 216, 214, 222, 218, 266; 0 conflicts; tie continuations not labelled per job |
| IPA + translation PDFs (10 pages + 2-page appendix) | 1,035 sung syllables with IPA (en-GB sung, word list with sources); IPA in page footnotes: S 5, A 11, T 7, Bar 13, B 0; glosses left to the appendix: 19, 9, 7, 10, 6 |
| MIDI | full mix + 5 focus mixes, 1,143 notes (7 grace notes), swing dotted8 from the printed N.B., ♩ = 112, 4-beat count-in, strict readback OK |
| audio | 6 MP3, 151.2 s, −18 LUFS integrated (measured mean ≈ −20.5 dB, peak −1.4 dB) |

Not delivered: piano and double bass (OMR not reviewed; they would be drafts).


---

# Test and evaluation report - v2.0.1 (2026-12-04)

Environment: Linux container, 2 CPU, Python 3.13, music21 10.5.2, Audiveris 5.11.0, MuseScore 3.2.3,
tesseract 5 (chi_tra, vie). Reproduce: `python3 -m pytest -q tests/` (37 tests) and the commands below.

## 1 Automated tests (`tests/`)

| suite | what it proves | result |
|---|---|---|
| test_core.py (31) | accidental state machine (bar, octave scope, tie re-attack, simultaneous voices, key), naming systems incl. la/do-based minor and refusal without tonic; 4-note chord = one onset in MIDI; partial chord tie; two voices share one bar; overlap/underfull/dangling-tie detection; exact triplet ticks; tempo map scaling and dotted referent; repeats + voltas; exact part selection; id-based corrections re-spell later notes; tie op refuses a slur; set_clef; rhythm grammar (`q=F#3`, comments, unknown SID, unclosed bar); Tâi-lô→IPA; IPA split/pending/locked; job schema + per-target overrides; a mark at known PDF coordinates maps back exactly through CropBox + /Rotate 0/90/180/270; divided-staff voice ranks (B1/B2, unison bars shared) | 31 pass |
| test_fixtures.py (6) | 4 synthetic MusicXML fixtures → score.json → validate (no errors) → MIDI → equal to an independent music21 reading of the fixture (pitch, onset, duration multiset); MusicXML export→import round trip; CV route on the MuseScore-engraved chord fixture above thresholds | 6 pass |

## 2 Synthetic fixtures, CV route (engraved by MuseScore, truth = the MusicXML we wrote)

| fixture | metric | v1 | v2 |
|---|---|---|---|
| chords (4-6 note chords, staggered accidentals, seconds) | notehead recall / precision | 0.13 / 1.00 | 0.97 / 0.93 |
| | pitch fully right (of all heads) | 0.08 | 0.84 |
| | chord exact | 0.12 | 0.72 |
| voices (8ths over whole notes) | notehead recall / precision | 0.74 / 0.94 | 0.96 / 0.88 |
| | chord exact | 0.72 | 0.94 |
Remaining CV errors: stacked accidentals of 5-6-note chords (unassigned flats), occasional extra head on an
accidental glyph, stemless whole-note chords with wide intervals.

## 3 MIDI timing (v1 bug reproduced)

v1 `midi.py from-notes` with a detected 4-note chord [C#4 E♭4 G4 B♭4]: note_ons at ticks 0, 10080, 20160,
30240 - the chord became four successive quarter notes. v1 `rhythm.py` rejected `q=F#3` ("bad token q=F").
v2: chord tones share one onset (test_four_note_chord_is_simultaneous); every written file is re-read and
compared; fixtures match an independent reading exactly. Unison overlaps between voices are reported, and
exact with `--split-voices`.

## 4 Real score: 10 photographed pages (iPhone scan to PDF, 350 ppi, SATB + piano, Taiwanese text)

The specific score in which the user saw the chord/MIDI problems was not supplied, so these numbers do not show
that the user's original case is fixed; they show behaviour on a similar, harder input (photos).

Staff detection (114 staves on pp. 3-12): v1 52 found (6/12 on p.4, 1/12 on p.9); v2 114/114
(adaptive threshold + strip tracking + dewarp; max bend 12-40 px per page).

Hand-made ground truth (read from zoomed straightened pages; my reading, not a publisher file):
p.3 Bass bars 1-4 (two voices, ties, dots, 38 heads) and p.7 Piano bar 30 (three 4-note chords with displaced
seconds, LH line; 16 heads).

| route | p.3 Bass: heads / pitch / chord exact / onset / duration | p.7 Pno b.30: heads / pitch / chord exact / onset |
|---|---|---|
| v1 CV (old detector) | 0.03 / 0.03 / 0.03 / - / - | not run (no staves found reliably) |
| v2 CV, automatic | 0.97 / 0.97 / 0.94 / - / - | 0.81 / 0.81 / 0.57 / - |
| v2 CV + review (corrections by id, typed rhythm) | 1.00 / 1.00 / 1.00 / 1.00 / 1.00 | - |
| Audiveris raw (v2 OMR route) | 1.00 / 1.00 / 1.00 / 0.94 / 0.94 | 0.94 / 0.94 / 0.71 / 0.43 |
| Audiveris + review (score.py apply) | 1.00 / 1.00 / 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 / 1.00 |

MIDI vs ground truth (independent, tests/midi_vs_truth.py): reviewed Bass p.3 32/32 notes exact with
`--split-voices` (default mode: 2 notes re-attacked at a voice unison, reported); Piano b.30 16/16 exact.

Audiveris on the whole score: 10/10 pages processed (≈4.5 min, 2 pages in parallel); 2 pages rejected at import
(7 parts instead of 6; a page split into a 1-part "movement") → pages 9-10 labelled by the CV route instead;
1,205 of 1,280 notes linked to a notehead box (94%; p.6 66%) - 1,100 by onset + staff position, 105 by
the in-bar order fallback where the engine's own onset was wrong (checked visually on p.7 bar 30). Validator on the raw import: 109 errors
(55 underfull, 22 overfull bars, 32 dangling ties) - every hand-checked timing error was among them. Tenor
treble8 read as treble on p.3 and p.7 (17 W_RANGE warnings) → fixed with set_clef. Errors left in unreviewed bars:
18 in the tenor alone - the full-score MIDI is therefore only a DRAFT.

Labels (v2.0.1 placement): full-score draft 800 labels (Bass + Piano) on 8 OMR pages, 5 chords not drawn (no free
space; reported), 73 notes without a linked box (not labelled; reported); pages 9-10: 75 CV labels, 2 conflicts.
Reviewed sample (p.3 all parts, p.7 bar 30 piano): 46 labels; B1 above / B2 below the bass staff; 3 conflicts
(2 glosses, one B2 eighth note) and 1 unlinked note (B2 half note, p.3 bar 3).

Lyrics/IPA (p.3 Bass, 22 syllables): tesseract OCR of the photo unusable as final text (e.g. 佫 read as 代/修,
system 2 mostly noise) → text typed from the print, syllables placed on the notes (`_` = melisma),
Tâi-lô line → IPA by rule: 22/22 sourced, 0 pending. Two in-score glosses did not fit and are reported.

## 5 Not tested / known gaps

Repeats/voltas only on synthetic data (score has none); D.C./D.S. only the refusal path; UserUnit != 1 and
vector-PDF text layers not in the test set; homr produced 1 staff on
p.3 and was not evaluated further; no second human check of my ground truth; no agent trigger evals were run.

## 6 User review of the v2.0.0 sample and what changed (v2.0.1)

Reported: (1) B1 and B2 note names were stacked in one column above the bass staff - unreadable;
(2) on p.7 the piano right-hand chord labels sat under the bass lyrics and read as bass labels.
Both were layout faults (the pitch data were right). Fixes: voices of a divided staff are labelled on opposite
sides in two colours (`--only-voice` for a single division); labels stay within 5 staff spaces of their own
staff and prefer the side nearer to their noteheads; compact one-line chords; gaps between neighbouring labels.
Also found while checking: a test job that forced `voices: 2` made a single bass line with flipped stems look
like B1/B2 - stem direction alone is not a voice; leave `voices` unset (automatic) unless the staff is divided.
