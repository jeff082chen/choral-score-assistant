# 3.0 acceptance matrix and release decision (3.0.0-rc1, 2026-12-04)

Logs: `tests/test_log_3.0.0-rc1.txt` (161 passed, 1 skipped: MuseScore not installed here);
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
| MuseScore handbook, source, tests read; research log, rules, fixtures | partly met | `references/musescore-research.md`: 3 handbook pages read, 11 source files + 1 test file inspected (hashes), 5 rules implemented and tested (`test_v30_musescore.py`, 7 of 9 fail on 2.3.0), 4 fixtures in `assets/fixtures/musescore/`. NOT met: MuseScore 4 not run (no build here; the user's computer is needed); developer docs not read |
| two-phase workflow in SKILL.md, CLI, docs, tests | met for the tool chain | `plan.py` states, `release.py` plan gate, SKILL.md / USAGE rewritten; `test_workflow_*` (4). NOT met: no evaluation of a real agent run through the stages |
| no unexplained regression; full and end-to-end tests | partly met | all 2.3 tests kept or migrated with reasons (test_v23_release header, accompaniment risk change); 161 pass. NOT met: no end-to-end run on real scores in 3.0 (Birthday Madrigals, a piano score, a scan) - needs Audiveris / MuseScore on the user's computer |
| metadata, schema, CHANGELOG, guide, report, file names say 3.0.0 | met for 3.0.0-rc1 | SKILL.md metadata, `qa.SKILL_VERSION`, CHANGELOG, this file |
| P1 (voice identity, mutation-test redesign, OMR symbol graph) | not started | listed in CHANGELOG "not done" |

## Decision

**3.0.0-rc1, not 3.0.0.** All eight P0 release blockers are fixed with fail-first regression and integration tests
through the real CLIs, and the two-phase workflow is enforced by the tool chain. Three hard requirements are
not met: MuseScore Studio 4 has not been run on the fixtures, no end-to-end run on real scores has been done
with 3.0 (incl. the core example Birthday Madrigals), and the agent-workflow evaluation is a simulated CLI test
only. Remaining risk: the new gates are stricter; on a real score they will block outputs that 2.3 released, and
the effort of satisfying them (inventory, line reviews, playback confirmation) is not yet measured.
