# 3.0 acceptance matrix and release decision (3.0.0-rc2, 2026-12-04)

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
