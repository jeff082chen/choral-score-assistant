# Test report

## 3.0.1 (2026-12-05)

Self-tested. 350 passed with MuseScore 4.7.8. P0-01 and P0-02 details, the 4 changed existing tests and the real-run
checks are in CHANGELOG 3.0.1 and `tests/test_log_3.0.1.txt` (§4 厝 divisi report and plan status, §5 negative check
on a scratch copy).

## 3.0.0 (2026-12-05)

All results in this section are SELF-TESTED: produced and checked by the agent that wrote the code (Claude). No
part has yet been verified by an independent reviewer or against a second engraving.
329 passed with MuseScore 4.7.8 (`tests/test_log_3.0.0.txt` §1). New tests: test_v30_rc4.py (42 incl.
parametrised), test_v30_rc4_realrun.py (15), test_v30_pron.py (7); on the rc3 scripts 38/42, 15/15 and 7/7
(import error) fail (§2).

### Second independent score: 厝 (both stages)
- Source: 12 photographed pages (phone scan to PDF, about 350 ppi), SATB + piano, 79 bars, Taiwanese text with
  printed Tâi-lô, divisi in every voice, one repeat (bars 45-61). Not packaged; only statistics are kept here.
- Stage 1: inventory 2026-12-04 19:43; goals confirmed by the user 2026-12-05 00:31 (S, A, T, B, Piano; names as
  letters; text with pronunciation line and zh-TW translation; guide; MIDI with divisi 1/2; audio; MusicXML;
  tenor at sounding pitch; pencil marks ignored; repeat expanded with the same lyrics; release level final).
- Reading: 1933 events (1820 notes). 38 correction files with 241 ops (set_bar 172, mark 46, set_clef 7, tie 5,
  set_ottava 4, set_tempo 4, set_key 1, others), 41 reboxes and 14 box fixes. Reviewed events: names 1213, midi
  1933, text 1068 - every one bound to a review image. 74 lyric lines, 536 syllables, all with a source; 60
  translation phrases.
- First DELIVERED 2026-12-05 04:56; re-released after the P1 rule changes and the m48 fix (below); final state
  DELIVERED, all six planned outputs CURRENT FINAL (§4 of the log). MusicXML read-back: 0 differences.
- Outputs: 5 names PDFs, 4 text PDFs, the guide (notes only - the lyrics are a protected modern text, so no full
  text or translation table is reprinted), MIDI with 9 focus and 8 minus files (S/A/T/B 1 and 2, piano), 18 audio
  files, MusicXML.
- Visual review: every page of the 9 PDFs and the guide was looked at by the agent at 110 dpi (guide 90 dpi), bound
  to the PDF and page-image hashes; piano p.9 was looked at again after the m48 fix. Crowded but readable spots:
  names_T p.11 bars 67-69 (C-E♭ dyads split above and below), names_B p.11 (G-A dyads), the text PDFs (respellings
  with leaders and footnotes, glosses at the minimum size).
- Score observations kept as printed: tenor bar 25 prints "lâng" under 連. Corrected from the reading: P2 m60 is
  D♯4. Tempo marks with numbers are played (♩=48, 120, 56, 108); rit., meno mosso and a tempo are not.
- Defects found by this run and fixed in the skill: see CHANGELOG 3.0.0 "Found in the real run". The most serious:
  (1) the plan never reached DELIVERED, and reaching it would have staled every output; (2) a deliverable counted as
  CURRENT when only its first file was - names-1 read CURRENT while names_Piano waited for its visual review;
  (3) piano m48: two G4 boxes pointed at the next chord, and an earlier extraheads flag there had been resolved as
  a false positive - wrongly. The new align rule exposed it; the boxes were fixed and the bar re-reviewed.

### P1-01 / P1-02: mutation testing (log §3)
Same protocol as rc3 (baseline on an untouched copy, one mutation per staff-bar, location and kind matching). 厝 is
held out: the rc4 rules were written from rc3 misses on Birthday and from the real 厝 reading, not from 厝
mutations. The align own-column refinement came after looking at Birthday rhythm misses, so Birthday rhythm 29/30
is in-sample.

| kind | 厝 rc3 | 厝 3.0.0 | Birthday rc3 | Birthday 3.0.0 |
|---|---|---|---|---|
| voice | 20/30 | 29/30 | 12/30 | 30/30 |
| rhythm | 30/30 | 30/30 | 20/30 | 29/30 |
| rest (only advisory) | 25/30 (23) | 27/30 (8) | 30/30 (30) | 30/30 (3) |
| missing note (only advisory) | 26/30 (19) | 27/30 (6) | 29/30 (26) | 29/30 (5) |
| pitch | 20/30 | 22/30 | 28/30 | 27/30 |
| tie removed | n/c | 18/30 | 26/30 | 26/30 |
| tie added | n/c | 26/30 | 22/30 | 20/30 |
| false-positive flags | 0 | 4 | 0 | 2 |
| gate block, all 11 kinds | - | 92.1 % | - | 93.0 % |

Gate block = a new non-advisory flag in the mutated staff-bar or the next, i.e. the release gate would stop. The
false positives are one piano chord each (4 resp. 2 heads), next to a mutation in another staff of the same system.
Clean-score load: 28 (厝) and 66 (Birthday) blocking flags that must each be looked at once. Not improved: ties on
the photographed score, pitch on 厝, and 8 rest / 6 missing-note mutations on 厝 that only weak (advisory) blobs
show.

## 3.0.0-rc3 (2026-12-04)

253 passed with MuseScore 4.7.8 (`tests/test_log_3.0.0-rc3.txt`). New tests: test_v30_rc3.py (45),
test_v30_pdfreview.py (17), test_v30_rc3_acc.py (9), test_v30_rc3_mutation.py (6). Against the rc2 scripts 73 of
these 77 fail; the 4 that pass are controls (an untied last event is not reported, a later onset of a held pitch
still re-attacks, a sharp stays a sharp, a flat beside a neighbour's stroke is not a natural - the last one fails
on the count-based rc3-first classifier instead). The fail-first log was re-made after `helpers30.py` was found to
put the current scripts on sys.path ahead of `CSA_SCRIPTS`.

### P0-01 and P0-04 on real data (scratch copies, logs in test_log_3.0.0-rc3.txt)
P0-01, Birthday Bass at CHECKED: the plan (id 0a96ee0dacb2e8ff; 71 bars, 18 risk bars reviewed, population 53,
sample 23) was drawn once; all drawn bars compared with their sweep images and recorded correct -> bound 13.3 %
< 15 %, releasable. Controls: a hand-edited plan file -> E_SAMPLE_PLAN_ID; one drawn bar recorded as an error ->
target not met, full review required; a second draw is refused without a reason and, with one, keeps the full-review
requirement of the failed plan.
P0-04, second score p.12 Soprano through the CV route: detection read 1 of 2 heads (the whole note under the staff
was missed), corrected by id and tied, reviewed on its sheet. Unreviewed -> E_CV_UNREVIEWED; edited after review ->
E_CV_UNREVIEWED + E_CV_STALE; re-detected -> E_CV_STALE; a page the print shows but CV did not read ->
E_CV_SCOPE_MISSING; the reviewed copy is FINAL with the final-PDF review passing. This run found the two CV-route
defects in CHANGELOG (crash before the gate; no expected labels in the PDF review).

### P0-08: the piano of Birthday Madrigals 1 end to end
Piano (2 staves, 71 bars) after correction and bar-by-bar review against sweep images: 974 events, 1253 notes,
120 rests, 90 printed accidentals. Outputs: names_Pno.pdf, piano in voices_pno.musicxml, piano in the full and
minus-one MIDI and audio - all CURRENT FINAL; every names / text PDF passes `pdfreview.py status` (programmatic +
recorded visual pass), the guide passes its text read-back, `accrules` has 0 flags on the final score.
The run found the defects listed under P0-08 in CHANGELOG (ties into another voice, re-box, shared heads,
missing printed accidentals, natural read as sharp, grace stems read as accidentals, accidental window, audio
sync, staling on identical re-checks), each with a fail-first test. `mxlcheck.py` on the delivered MusicXML: 0 differences, and each of 12 mutation
classes planted into it (pitch, onset, duration, chord, rest, grace, grace slash, tie, staff, voice, lyric,
accidental) is caught. After a round trip through MuseScore 4.7.8 it reports 10 differences, all lyrics of the
tenor's grace notes in bars 22/23 and 66/67, which MuseScore re-attaches to the main note: a MuseScore import
behaviour, not an export defect (`mxlcheck` reads the file MuseScore wrote).
Not measured: piano OMR precision / recall against the reviewed piano (the Audiveris pages need per-page part
layouts to re-import; the rc2 count was 59 structural errors in the raw reading).

### P1-01: MuseScore dense accidentals
`references/musescore-research.md` §ACC-5. Ground truth from MuseScore's own engraving of random chords
(`tests/musescore_accidental_gt.py`): column assignment exact 324/397 chords, pairwise order 1646/1704;
attribution 1414/1414; window depth median 2.6 sp, max 5.77 sp (rc2 window 4.6 sp was too short). Classifier on
the MuseScore raster: naturals rc2 0/523 -> rc3 523/523, sharps 531/531, flats 526/556 (30 unread, none wrong).
Held-out seed: naturals 314/314, columns 189/236. Birthday crops: naturals 70/70, sharps 42/43, flats 48/52.

### P1-03: mutation testing on the corrected Birthday score
3 seeds x 10 mutations per kind, one per staff-bar, baseline run first, caught = a new must-resolve flag at the
mutated place: pitch 28/30, alter 30/30, duration 30/30, rhythm 20/30, rest 30/30 (all only by the advisory
extraheads), missing_note 29/30 (26 only by extraheads), extra_note 29/30, voice 12/30, tie_removed 26/30,
tie_added 22/30, lyric 30/30 (upper bound: the lyric check sees the same data it was mutated in).
False positives in unmutated bars: 0 of 293 baseline flags moved. Method and standing flags: `references/review.md`.

### P1-02: second score (stage 1 only)
A 12-page phone scan (SATB + piano, 79 bars, Taiwanese with printed Tâi-lô, repeat 44-61, pencil marks) read
into the inventory (complete, every page viewed); goals asked once and awaiting the user's answer. Not packaged.

## 3.0.0-rc2 (2026-12-04)

176 passed (MuseScore 4.7.8 found via `MSCORE`) - `tests/test_log_3.0.0-rc2.txt`. New: test_v30_realrun.py (12):
11 fail on the 3.0.0-rc1 scripts, the 12th is a positive control (`tests/baseline_2.3.0/v30_realrun_failfirst.txt`).

### End to end on a real score: Rutter, Birthday Madrigals 1 "It was a lover and his lass"

Source: the user's purchased copy, a 48-page scan (630 ppi) - not packaged, only statistics kept here. Scope
confirmed in stage 1 (`plan.py`): movement 1, bars 1-71 (PDF pages 3-12), parts S, A, T, Bar, B and piano; names
(letters), text (IPA en-GB + zh-TW), guide, MIDI (♩=112, printed triplet swing, intro kept), audio, MusicXML; level
"checked". Tools: Audiveris 5.11.0 (all 46 music pages; page 21 failed), MuseScore 4.7.8 (MusicXML check),
fluidsynth 2 + FluidR3_GM.

Ground truth: the five voice parts after bar-by-bar review against 600 dpi sweep images (every (part, bar) cited
by one image, 1326 note events + rests) and the tool checks below. It is the reviewer's reading, not an
independent transcription; the residual-error rate is unknown but the 2 ties tiecheck found after the review
(below) show it is not zero for a single pass.

OMR (Audiveris 5.11, no correction) vs the reviewed score, five voices, 71 bars. Alignment: per part, the
event sequence in (bar, onset, voice) order, matched with difflib (longest matching blocks); "pitch" = pitched
events as sorted MIDI-number tuples (a chord counts once), "event" = (pitch tuple or rest, duration);
bar exact = the bar's multiset of (onset, pitch tuple / rest, duration) identical, grace notes excluded.

| part | pitch events (final / OMR / matched) | pitch recall | events (final / OMR / matched) | event recall | bars exact |
|---|---|---|---|---|---|
| S | 234 / 216 / 207 | 88.5 % | 264 / 251 / 234 | 88.6 % | 57 / 71 |
| A | 264 / 264 / 251 | 95.1 % | 309 / 307 / 293 | 94.8 % | 62 / 71 |
| T | 266 / 259 / 249 | 93.6 % | 307 / 302 / 280 | 91.2 % | 56 / 71 |
| Bar | 263 / 259 / 244 | 92.8 % | 303 / 299 / 273 | 90.1 % | 58 / 71 |
| B | 292 / 288 / 275 | 94.2 % | 346 / 341 / 315 | 91.0 % | 58 / 71 |
| all | 1319 / 1286 / 1226 | 92.9 % (precision 95.3 %) | 1529 / 1500 / 1395 | 91.2 % (precision 93.0 %) | 291 / 355 = 82.0 % |

Counts (final / OMR): tie starts 180 / 177, rests 210 / 214, printed accidentals 119 / 136, grace notes 7 / 0
(Audiveris read none of the 7 grace notes). Time signatures: 5 changes (2/4, 4/4, 3/4) had to be set by hand.
Not measured: notehead-level precision/recall (Audiveris heads are not exported with their own ids), voice
assignment, onset vs duration separately; the piano (not reviewed, see ACCEPTANCE).

Review and checks after the OMR:
- bar-by-bar review: 6 errors found after a first correction pass (bar 26 S grace pitch; bar 41 S sharp carried by
  a tie; bar 41 B and bar 62 B missing ties; bar 46 A/T/Bar/B four notes I had wrongly turned into rests; bar 51 B
  printed natural);
- tiecheck flagged 15 arcs, 2 real missed ties (bar 9 B, bars 67-68 S), 13 slurs: precision 2/15; both ties had
  passed my sweep review;
- accrules flagged 7 naturals, all false positives (resolved with reasons); it missed the printed natural in bar
  51 B (a false negative, found by eye);
- the lyric review sheets showed a typing error the IPA review exposed ('ring- time' typed as one word, 3 lines);
- text gate caught a wrong stage-1 inventory fact (soprano has no lyrics in bars 1-4).

Lyrics: 89 lines typed syllable by syllable (`lyrics.py set --by-notes`), all reviewed against the print with
evidence; IPA from an 81-word en-GB list + vocables (all sourced); 188 translation phrases, a one-page guide.

Outputs (all FINAL, every gate passed): names and text PDFs for S, A, T, Bar, B; guide; MIDI (voices + 5 focus
mixes, 1147 notes, strict readback, playcheck agrees; swing moved 558 note boundaries) and mp3 of each; MusicXML of
the voices (readback by re-import identical, opened in MuseScore 4.7.8). Piano: a DRAFT MIDI only (59 structural
validator errors in the OMR reading, bars 15-68).

Time (wall clock, from the plan history and file times): stage 1 inventory 13:44 UTC, goals confirmed 14:14
(incl. waiting for the user's answer); stage 2 from 14:33 (generation start) to the last voice output 15:52, about
1 h 20 min including finding and fixing the tool defects of test_v30_realrun.py. Agent time only; no human
reviewer time was spent.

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
