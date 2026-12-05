# 3.0.1 acceptance (2026-12-05) - against the 3.0.1 patch request

Logs: `tests/test_log_3.0.1.txt`. Verification: SELF (run and judged by the agent that wrote the code).

| id | requirement | fix | fail-first on 3.0.0 | real data | status |
|---|---|---|---|---|---|
| P0-01 | divisi: resting voice not unison; logical voice identity; divided / one rests / unison / uncertain; per sub-part validation of pitch, onset, duration, rest, tie incl. crossings, whole-bar and partial rests | `divisi.py` split + `verify_lanes` + `verify_uncertain`, `midi.py --divisi-uncertain` | 11 / 11 fail | 厝: same split as 3.0.0 (no affected spans), verifier clean | met |
| P0-02 | Expected Deliverable Set from the confirmed plan: kinds, parts, bars, practice modes, formats, level; DELIVERED only when all CURRENT | `release.expected_set` / `plan_status`, plan `modes` / `audio_format`, MIDI manifest mode + line | 9 / 10 fail (1 control) | 厝: 51 expected outputs all CURRENT, DELIVERED; scratch copy with 2 removed outputs: both listed (3.0.0 missed the audio) | met |
| request | sung parts play as piano in MIDI unless a program is given | `midi.default_program` | 2 / 3 fail (1 control) | 厝: 9 lanes piano, DELIVERED | met |
| regression | no existing test regresses | - | - | 353 passed; unmodified 3.0.0 tests: 324 / 329, the 5 failures are intended and disclosed (CHANGELOG 3.0.1) | met |

## Decision (3.0.1)
Release 3.0.1: both P0s are fixed with fail-first tests and checked on the real score. Disclosed: five existing tests
were changed (one input, three internal monkeypatches / one message wording, one old default); the default for spans the print does
not decide stays 'unison' when the user answers so, but without an answer they now block the MIDI release.

---

# 3.0 acceptance (3.0.0, 2026-12-05) - against the rc4 brief

Logs: `tests/test_log_3.0.0.txt`. Evidence: `tests/REPORT.md` (3.0.0). Verification column: SELF = run and judged
by the agent that wrote the code; nothing in this table is independently verified yet.

| id | requirement | fix | tests (fail on rc3) | real-data evidence | verification | status |
|---|---|---|---|---|---|---|
| P0-01 | CHECKED sample records cannot be overwritten | `sampling.py` initial records final, amendments audited | test_v30_rc4 P0-01 (9; 2 controls) | - (unit level) | SELF | met |
| P0-02 | MusicXML semantics beyond notes | `mxlcheck.py` 27 classes, `score.py` export, `unsupported()` blocks | test_v30_rc4 P0-02 (7 + parametrised; 1 control) | 厝 MusicXML 0 differences; Birthday unchanged | SELF | met |
| P0-03 | visual review is a release gate | `release.py` PENDING_VISUAL_REVIEW, hash-bound pages | test_v30_rc4 P0-03 (8; 1 control) + plan coverage (3) | 厝: 10 PDFs, piano p.9 re-viewed after a change; the plan gap found here fixed | SELF | met |
| second score | both stages with confirmed goals | - | test_v30_rc4_realrun (15) | 厝 DELIVERED, 6/6 outputs CURRENT FINAL | SELF (visual review by the agent) | met |
| P1-01 | voice and rhythm detection | E_VOICE_SPLIT / E_VOICE_IDENTITY, align in-column | realrun (3) | voice 厝 20->29, Birthday 12->30; rhythm Birthday 20->29 (in-sample), 厝 30/30 | SELF | improved |
| P1-02 | strong evidence for rests / missing notes is must-resolve | extraheads strong blobs | realrun (1) | only-advisory: rest 厝 23->8, Birthday 30->3; missing 厝 19->6, Birthday 26->5; FP 4 / 2 flags; gate 92-93 % | SELF | improved, not complete |
| regression | full suite | - | - | 329 passed with MuseScore 4.7.8 | SELF | met |

## Decision (3.0.0)

**Formal 3.0.0.** The brief makes the three P0s and the existing mandatory conditions the release condition; all
are met with fail-first tests and real-run evidence, and the second score is delivered with the user's confirmed
goals. P1 is reported as improved, not solved: ties on photographed pages, pitch on 厝, and the rests and missing
notes that only weak blobs show remain. Every result is self-tested; an independent review of the 厝 outputs
against the printed score (the brief's last paragraph) is still open and is the first thing to do before relying
on them.

---

# 3.0 acceptance (3.0.0-rc3, 2026-12-04) - against the rc3 brief

Logs: `tests/test_log_3.0.0-rc3.txt` (253 passed with MuseScore 4.7.8; fail-first of the 77 new tests against
the rc2 scripts: 73 fail, 4 controls pass). Real-data evidence: `tests/REPORT.md` (3.0.0-rc3).

| id | requirement | fix | tests (fail on rc2) | real-data evidence | status |
|---|---|---|---|---|---|
| P0-01 | CHECKED sampling plan management | `sampling.py` plan id + hash, `check.py sample / sample-result` | test_v30_rc3 sample tests (7) | Birthday Bass (scratch copy): plan id 0a96ee0dacb2e8ff, N 53 / n 23, bound 13.3 % accepted; hand-edited plan -> E_SAMPLE_PLAN_ID; one error -> full review; redraw needs a reason and keeps the fallback | met |
| P0-02 | source inventory completeness | `inventory.py` page ids from rendered images, page checks | inventory tests (4) | Birthday (48 pp.) and the second score (12 pp.) inventories complete | met |
| P0-03 | lyrics depend on the note version | `lyrics.py`, `textqa.py` timing signature | lyric tests (3) | Birthday text gate after re-timed notes | met |
| P0-04 | one QA for the CV route | `cvqa.py`, overlay CV gate, CV expected labels in pdfreview | CV tests (8) | second score p.12 Soprano (scan, CV route): unreviewed / edited / re-detected / missing staff all blocked, reviewed copy FINAL; found 2 defects (fixed, tests 2) | met |
| P0-05 | MusicXML grace notes | `score.py export` | 2 | Birthday: 14 grace notes (voices + piano) in the MusicXML, read back by mxlcheck | met |
| P0-06 | independent MusicXML read-back | `mxlcheck.py` (xml.etree, no music21) | 3 | Birthday: 0 differences, 12/12 planted classes caught | met |
| P0-07 | final PDF review | `pdfreview.py` check / tiles / visual / status; guide text read-back | test_v30_pdfreview (17), guide test | all 11 Birthday PDFs status OK; guide read-back OK | met |
| P0-08 | complex piano end to end | 10 defects fixed (CHANGELOG) | tie / box / shared-head / accidental / audio-sync / lineage tests | Birthday piano 71 bars, all outputs CURRENT FINAL | met |
| P1-01 | MuseScore dense accidentals as algorithms with ground truth | ACC-1..5, `musescore_accidental_gt.py`, accrules window 6 sp, stroke classifier | test_v30_rc3_acc (9) | GT + held-out seed + Birthday crops (REPORT) | met |
| P1-02 | a second independent score through both stages | - | - | stage 1 complete; stage 2 waits for the user's goals | NOT met yet |
| P1-03 | mutation testing with baseline, location / kind matching, more kinds, detection and FP rates | `mutation_test.py` rewrite, `lyricpos` | test_v30_rc3_mutation (6) | 3 seeds x 11 kinds on Birthday, FP 0 | met |

## Decision (rc3)

**3.0.0-rc3, not 3.0.0.** All P0 items are fixed with fail-first tests and real-data evidence, and P1-01 / P1-03
are met. Per the rc3 brief the final 3.0.0 also needs P1-02: the second score has completed stage 1 and stage 2
starts once its goals are confirmed. Known limits: voice reassignments (12/30) and rhythm changes (20/30) are the
weakest mutation classes; rests and most missing notes are caught only by an advisory check; the P0-01 and P0-04
real-data runs are small (one part, one page) and were made on scratch copies, not as user deliverables.

---

# 3.0 acceptance matrix and release decision (3.0.0-rc2, 2026-12-04) - previous round

Logs: `tests/test_log_3.0.0-rc2.txt` (176 passed incl. the MuseScore 4.7.8 runs; rc1: `test_log_3.0.0-rc1.txt`);
real-run defects: `tests/test_v30_realrun.py`, fail-first against rc1 in `tests/baseline_2.3.0/v30_realrun_failfirst.txt`;
fail-first runs of the 3.0 tests against the 2.3.0 scripts: `tests/baseline_2.3.0/v30_failfirst.txt`,
`v30_p0_more_failfirst.txt`, `v30_musescore_failfirst.txt`. Reproduce: `python3 -m pytest -q -rs tests`; for
fail-first, copy `tests/test_v30_*.py tests/helpers30.py tests/test_p0.py` next to the 2.3.0 `scripts/`.

## P0 matrix

| id | problem (2.3.0) | outputs affected | 3.0 location | 2.3.0 result | 3.0 tests | 3.0 result | remaining limits |
|---|---|---|---|---|---|---|---|
| P0-01 | required checks decided from bboxes; a report's own scope accepted; job list could drop checks; status and exporters could differ | all formal outputs | `qa.required_checks_for`, `expected_items`, `check_coverage`, `release_gate`; `release.Release.preflight`; `check.py status` | FINAL MIDI built without page checks; partial / empty / foreign reports accepted | test_v30_p0 `test_p0_01_*` (7), test_v30_p0_more `test_p0_01_*` (5) | pass | CV route (one-line part without score.json) is gated by its own staff records, not by the inventory |
| P0-02 | resolutions keyed by note+kind, survived changed observations, images, rule versions | all | `qa.item_fingerprint`, `make_resolution`, `valid_resolution`, `save_resolutions`; `check.py resolve` | old answer released a new error | `test_p0_02_*` (3), `test_p0_04_rerendered_page_voids_*` | pass | fingerprint uses the check's observed/expected fields as reported; a checker that reports nothing about what it saw gives weaker binding |
| P0-03 | binomial rule of three + sequential top-up over a finite population | CHECKED | `sampling.py`, `qa.release_gate(release='checked')`, `check.py sample --plan / sample-result` | N=40, n=19 claimed 15 %, exact bound 19 % | `test_p0_03_*` (4, incl. exact coverage enumeration N<25), test_v23_release (migrated, 6) | pass | bound assumes the reviewer recognises every error in a sampled bar; not validated on reviewer data |
| P0-04 | review hashes missed unpitched / drum key / ottava / page image; evidence not hashed; two images could cover combinations neither shows | all | `qa.content_hash`, `playback_hash`, `evidence_ok`, `evidence_state`, `review_state`; score op `confirm_playback` | stale reviews accepted | `test_p0_04_*` (4), test_v30_p0_more (2), accompaniment `test_unconfirmed_transposition_*` | pass | file hash cache keyed by (path, mtime, size) inside one process |
| P0-05 | outdated formal files survived early failures; no commit point | all | `release.Release` (begin sweep, staging, journal, index commit), `release.py status / sweep` | outdated FINAL stayed current; no index | `test_p0_05_*` (4 + 3 more) | pass | lock is a file; a killed process leaves it (message names it) |
| P0-06 | text copies checked only what lyrics_final.json contained | text PDF, guide | `textqa.py`, `lyrics.py mark` | missing lines, stale reviews, pending IPA, stale translations released | `test_p0_06_*` (3 + 2 more) | pass | footnote / appendix placement of every displaced IPA / gloss is reported by overlay, not yet asserted by a test |
| P0-07 | scope = whatever the reading produced | all | `inventory.py`, `inventory.scope_blockers` | lost bars / staves / pages released | `test_p0_07_*` (3 + 2 more) | pass | inventory facts are entered by the agent from the page images; their correctness is reviewed by eye, not measured |
| P0-08 | MusicXML / audio / guide had no lineage or derived quality | MusicXML, audio, guide | `release.Release(derived_from=...)`, `midi.py audio`, `guide.py`, `score.py export --formal` | DRAFT MIDI → MP3 possible; internal export looked like a deliverable | `test_p0_08_*` (3 + 3 more) | pass | audio rendering itself not run here (no fluidsynth); its gate and lineage are tested |

## Other release requirements

| requirement | status | evidence |
|---|---|---|
| MuseScore handbook, developer docs, source, tests read; research log, rules, fixtures | met | `references/musescore-research.md`: 3 handbook pages, developer wiki (Architecture overview, Code structure), 4.4 engraving notes read; 11 source files + 1 test file inspected (hashes); 5 rules implemented and tested; MuseScore 4.4.4 and 4.7.8 run on the 4 fixtures (all pass, `musescore_real_log.txt`). Not done: accidental column stacking (`accidentalslayout.cpp` fetched, not analysed) |
| two-phase workflow in SKILL.md, CLI, docs, tests | met | `plan.py` states, release plan gate, `test_workflow_*`; used for real on Birthday Madrigals (inventory of 48 pages, one round of questions, confirmed plan, one amendment with reason after an inventory correction) - this run is the agent-workflow evaluation; it found 2 plan-gate defects (part names vs ids) that the simulated tests had missed |
| no unexplained regression; full and end-to-end tests | partly met | 176 pass; all 2.3 tests kept or migrated with reasons. End to end: Birthday Madrigals 1 (a scan, five voices with lyrics, IPA, translation) complete with every gate passed (`tests/REPORT.md`). NOT met: the complex piano accompaniment end to end (its OMR reading has 59 structural errors, not corrected or reviewed); no second, independent score |
| music metrics | partly met | OMR vs reviewed score for the five voices: pitch / event recall and precision, bar exact match, tie / rest / accidental / grace counts, checker hits and misses, wall time (`tests/REPORT.md`). Not measured: notehead-level P/R, voice assignment, checker sensitivity / FPR on an independent truth, 2.3.0 vs 3.0 on the same data |
| metadata, schema, CHANGELOG, guide, report, file names | met for 3.0.0-rc2 | SKILL.md metadata, `qa.SKILL_VERSION`, CHANGELOG, this file |
| P1 (voice identity, mutation-test redesign, OMR symbol graph) | not started | CHANGELOG |

## Decision

**3.0.0-rc2, not 3.0.0.** The three release blockers of the brief are now met in substance: all P0 fixes with
fail-first tests (A), MuseScore 4 researched, run and turned into tested rules (B), and the two-phase workflow
enforced by the tools and used on a real score (C). The release checklist also requires the key end-to-end tests:
the core example is complete for its five voices, but the complex piano accompaniment has not been corrected and
reviewed, and no second independent score was run. The real run found 11 tool defects that 161 synthetic
tests had not (all fixed, all with tests that fail on rc1). Remaining risk: the piano path (multi-voice OMR with
many over-/under-full bars) is the least tested part, and neither review nor checks are complete alone: the bar-by-bar review missed 2 ties that tiecheck found,
and accrules missed a printed natural that the review found.
