# Changelog

## 3.0.1 (2026-12-05)

Patch release for two P0 defects plus one requested default (piano for sung parts in MIDI); no other features or
restructuring. Full suite 353 passed with MuseScore 4.7.8
(`tests/test_log_3.0.1.txt`). New tests fail on the 3.0.0 scripts: test_v301_divisi 11 of 11, test_v301_plan 9 of
10 (the 10th, a CHECKED output not satisfying a final plan, is a control 3.0.0 already passed). Self-tested.

### P0-01 divisi sub-parts (scripts/divisi.py, midi.py; tests/test_v301_divisi.py)
- A voice that prints only rests in a bar now divides it: its sub-part rests. 3.0.0 counted only sounding voices,
  so the bar was treated as undivided and the resting sub-part got the other voice's notes on top of its rest.
- Logical voice identity: a voice id keeps one sub-part across the piece (the staff's ids in order). 3.0.0 ranked
  the voices of each bar anew, so a bar written only in voice 2 put it on sub-part 1 (and copied it to all).
  Inconsistent ids in a bar fall back to the bar's order and are reported (`identity_fallback`).
- Spans are classified divided / one rests / unison / uncertain. Uncertain = a voice alone where the other voice
  prints nothing, or a bar written only in a later voice; the user decides `--divisi-uncertain unison|rest` (job
  `playback.divisi_uncertain`); without a decision `verify_uncertain` blocks the MIDI release. 'unison' keeps the
  3.0.0 behaviour for these spans.
- `verify_lanes`: an independent derivation of every sub-part from the written score, compared per sub-part
  (pitch, onset, duration, rests), plus a rest sounding with a note on one line, ties without a same-pitch
  continuation, and written ties cut although both notes are on one line. `coverage` (union) is kept. The MIDI
  build runs all three.
- Chords with more notes than sub-parts: a note exactly between two sub-parts now always goes to the upper one
  (round() rounded half to even, so the tie-break flipped between chord sizes).

### P0-02 Expected Deliverable Set (scripts/release.py, plan.py, midi.py; tests/test_v301_plan.py)
- `plan_status` builds the expected set from the confirmed plan and checks each item: names and MusicXML per
  part; text per sung part with the planned IPA / translation layers; the guide for all sung parts; MIDI one full
  mix plus a focus and a minus-one file per line (divisi sub-parts are lines, accompaniment has no minus-one) for
  the planned modes; audio one rendering of each of those MIDI files in the planned format; every supplier at the
  planned level, covering the planned bars, with the planned naming system and transposition, and files in the
  kind's format. `plan.py status` lists every missing item; DELIVERED needs all of them CURRENT.
- The plan records practice modes (`modes`, default full / focus / minus) and the audio format (`audio_format`,
  default mp3); `plan.py questions` asks them. The MIDI manifest records mode and line for each file.
- 3.0.0 checked part coverage for names / midi / musicxml only.

### MIDI: sung parts play as piano by default (user request, scripts/midi.py; tests/test_v301_midi.py)
- A sung part (and any part not identified as an instrument) now gets GM program 0, acoustic grand piano, instead of
  52, choir aahs. A program given with `--program "S=choir"`, job `playback.programs` or `set_part midi_program` still
  wins; accompaniment keeps its own instrument (organ 19, harp 46 ...). Fail-first on 3.0.0: 2 of 3 fail (the third,
  a given program wins, is a control).
- 厝: MIDI and audio re-built; all 9 lanes are piano; plan DELIVERED.

### Changed existing tests (disclosed)
Run unmodified, 324 of the 329 3.0.0 tests pass on 3.0.1. The 5 that fail were changed on purpose:
- test_v30_p0 `test_workflow_states_and_one_round_of_questions` confirmed a plan of 'midi' and built only the full
  mix, then expected DELIVERED. Its answers now say `modes: ['full']`; the assertions are unchanged.
- test_v30_rc4_realrun: 3 plan tests monkeypatched the removed internal `_part_ids`; they now patch `_score_facts`
  with the same parts. One asserted the old wording 'missing parts'; it now asserts the row is not CURRENT and names
  the missing part.
- test_v23_accompaniment `test_default_programs_for_accompaniment` asserted Soprano -> 52 (choir aahs); it now asserts
  0 (piano), the requested new default.

### Real run (厝)
- The 3.0.1 splitter gives the same 2924 sub-part events as 3.0.0 on 厝 and `verify_lanes` reports nothing: 厝 has no
  resting-voice or uncertain spans (3 'one rests' spans in the bass, which 3.0.0 already split correctly).
- MIDI and audio were re-built (their 3.0.0 manifests did not say which file is which mode); the plan check expects
  5 names, 4 text, 1 guide, 18 MIDI, 18 audio and 5 MusicXML outputs, all CURRENT FINAL: DELIVERED.
- Negative check on a scratch copy with the tenor text PDF and one minus-one audio record removed: 3.0.1 lists both
  missing; 3.0.0 still read the audio deliverable CURRENT.

## 3.0.0 (2026-12-05)

Formal 3.0.0. The three P0s of the rc4 brief are fixed with fail-first tests; the second, independent score (厝, 12
photographed pages, SATB + piano, Taiwanese with Tâi-lô, divisi in every voice) went through both stages with the
user's confirmed goals and is DELIVERED (all six planned outputs CURRENT FINAL). Every result below is SELF-TESTED
(run by the agent that wrote the code); nothing has been verified independently yet - see tests/ACCEPTANCE.md.
Full suite: see `tests/test_log_3.0.0.txt`. Fail-first against the rc3 scripts: test_v30_rc4 38 of 42 fail (4
controls pass), test_v30_rc4_realrun 15 of 15 fail, test_v30_pron does not import (no `respell` in rc3).

### P0 (tests/test_v30_rc4.py)
- P0-01 CHECKED sample records: the first result of a drawn bar is final (an error cannot be overwritten by
  'correct', a re-check after a fix keeps it, a second initial record is refused); an edited results file counts as
  an error; amendments are audited, and only an amendment to 'error' counts; a failed part still falls back to full
  review after fixes and a new plan.
- P0-02 MusicXML semantics: `mxlcheck.py` compares time and key signatures, clefs, transposition, ottavas, tempo
  (printed vs played told apart), repeat structure, voice identity, dots and tuplet ratios; equivalent spellings are
  not differences; the exporter writes every class and each mutation class is caught; what the exporter cannot
  write is listed, and a formal MusicXML release is blocked while that list is not empty; a lone lower voice keeps
  its voice number.
- P0-03 PDF visual review as a release gate: a formal PDF is PENDING_VISUAL_REVIEW, not CURRENT, until every
  expected page (appendix and guide pages included) has a visual review bound to the PDF hash and the page-image
  hashes, plus the programmatic review; a changed PDF or replaced review image voids it; the plan counts only
  CURRENT PDFs.

### P1-01 / P1-02 (mutation testing, tests/test_v30_rc4_realrun.py)
- `validate.py` E_VOICE_SPLIT: two voices of one staff-bar whose sounding intervals never overlap (one line split
  over two voice ids) unless an accepted gap covers it. E_VOICE_IDENTITY: a single-voice staff-bar in a voice id
  that the staff uses in none of the 4 bars on either side while those bars agree on one other id. Both block midi
  and musicxml.
- `align` (rule 3.0.0-rc4): a head that stands in the column of another onset of its bar (within 0.5 sp, at least 2
  other heads there) while its own column, measured from other events, is empty or more than 1 sp away is
  must-resolve ('in-column-of-other-onset'). Other align flags stay advisory.
- `extraheads` (rule 3.0.0-rc4): an unclaimed blob is STRONG evidence when its head score is >= 0.9 and it sits in a
  chord column (HEAD-CHORD-COLUMN) or at a rest's onset column (HEAD-AT-REST); those items are must-resolve. Weaker
  blobs stay advisory, so extraheads still cannot block on its own noise.
- `mutation_test.py` reports the release-gate block rate (any new non-advisory flag in the mutated staff-bar or the
  bar after) per kind and overall.
- Results (3 seeds x 10 per kind; caught = new must-resolve flag at the mutation):

  | kind | 厝 rc3 | 厝 3.0.0 | Birthday rc3 | Birthday 3.0.0 |
  |---|---|---|---|---|
  | voice | 20/30 | 29/30 | 12/30 | 30/30 |
  | rhythm | 30/30 | 30/30 | 20/30 | 29/30 |
  | rest (only advisory) | 25/30 (23) | 27/30 (8) | 30/30 (30) | 30/30 (3) |
  | missing note (only advisory) | 26/30 (19) | 27/30 (6) | 29/30 (26) | 29/30 (5) |
  | pitch | 20/30 | 22/30 | 28/30 | 27/30 |
  | tie removed / added | n/c | 18/30, 26/30 | 26/30, 22/30 | 26/30, 20/30 |
  | false positives (flags) | 0 | 4 | 0 | 2 |
  | gate block (all kinds) | - | 304/330 = 92.1 % | - | 307/330 = 93.0 % |

  厝 is the held-out score (the rc4 rules were not tuned on its mutations); the Birthday rhythm gain came from a
  refinement made after looking at Birthday misses, so it is in-sample. n/c: the rc3 tiecheck reported 1 item on
  the 厝 job, so its tie numbers are not comparable. The false positives are one event each (4 resp. 2 notes of one
  piano chord) in a bar next to a mutation in another staff of the same system.

### Found in the real run of 厝 and fixed (tests/test_v30_rc4_realrun.py unless noted)
- Plan: DELIVERED was documented but never set; setting it rewrote deliverables.json, whose file hash was in every
  output's lineage, so every output went STALE. The plan enters lineage by its frozen content (answers,
  deliverables) only, and `plan.py status` sets DELIVERED / goes back to generation.
- Plan: a deliverable read CURRENT when the FIRST record of its kind was current - names-1 read CURRENT while
  names_Piano waited for its visual review. Now every committed output of the kind must be CURRENT, a swept output
  whose parts no current record holds is stale, and names / midi / musicxml must cover every planned part.
- Overlay: label placement used a darker ink threshold than the review, so labels landed on light ink (hairpins,
  pencil shading) that the review then reported; placement now refuses binarised ink >= 3 % (`SOFT_INK`). The
  fallback candidates above a staff step by a quarter space (a 25 px gap was skipped).
- Guide: notes given as plain strings crashed; Latin text with combining marks (Tâi-lô hn̄g) was set in a CJK font
  without U+0304 and failed the read-back; such runs are now set in the Latin font.
- `phonetics.py`: a lower-case printed vocable raised NameError (missing import).
- Text check: a divisi lower voice with its own printed line was reported as unlisted under the upper line; a line
  sung by both voices can name the second with `lyrics.py mark --shared-voices`; a staff on which the part rests in a
  system needs no line there.
- Pronunciation (user request): printed or user-given romanisations are kept as given unless the user says
  otherwise; the default pronunciation line is an English-reader respelling derived from the checked IPA
  (`phonetics.py --pron respell`, IPA with `--pron ipa`); margin footnotes say "Pron." for respellings
  (tests/test_v30_pron.py, references/lyrics-ipa.md §0).
- Piano m48 of 厝: two G4 boxes pointed at the next chord's heads; the earlier extraheads resolution of that bar as a
  false positive was wrong (the head was genuinely unclaimed). Found by the new align rule; boxes fixed, bar
  re-reviewed, page re-viewed.
- tests: `test_v30_pron.py` ignored `CSA_SCRIPTS`, so its fail-first run used the new code; fixed.

### Known limits (disclosed, not fixed)
- Ties: tie removed 18/30 on 厝 (arcs on photographed pages are faint and often cross the lyric line), tie added
  20/30 on Birthday. Pitch 22/30 on 厝 (photographed, 350 ppi).
- Rests and missing notes: 8 and 6 of the caught 厝 mutations are still caught only by advisory flags (weak blobs
  on a photographed page); they are carried by the sweep review, not by a gate.
- Birthday: E_VOICE_IDENTITY reports P6 m26 (voices 2/3), plausibly a real voice-id split in the data; the Birthday
  job is an older run whose outputs are stale, so it was not re-released.
- Tempo text without numbers (rit., meno mosso, a tempo) is not applied to MIDI playback.

## 3.0.0-rc3 (2026-12-04) - release candidate

Not yet the final 3.0.0: every P0 of the rc3 brief is fixed with fail-first tests and evidence on the core example,
P1-01 and P1-03 are done, and P1-02 (a second, independent score through both stages) has finished stage 1 and
waits for the user's confirmation of its goals (tests/ACCEPTANCE.md, "Decision"). 253 tests pass with MuseScore
4.7.8 (`tests/test_log_3.0.0-rc3.txt`); 73 of the 77 new tests fail on the rc2 scripts, the other 4 are controls.

### P0 fixes (tests/test_v30_rc3.py, test_v30_pdfreview.py, test_v30_rc3_acc.py, test_v30_rc3_mutation.py)
- P0-01 CHECKED sampling: a sample plan has an id and a hash; results carry the plan id; an edited plan file is not
  trusted; no redraw while a draw is unfinished; results of an older plan do not count; a failed sample falls back
  to full review with no redraw; a drawn bar corrected without a result counts as an error; changed goals void it.
- P0-02 source inventory: pages are bound by their rendered image (a scan's content streams are identical); missing,
  extra, changed, unconfirmed and duplicate pages and a missing source PDF block; recording ids keeps the facts.
- P0-03 lyrics: a lyric review goes stale when the timing of its notes changes; a sung note added to the bars of a
  line is reported; the text gate blocks a line reviewed before its notes were re-timed.
- P0-04 CV route: `cvqa.py` gates the one-line CV route by inventory scope, staff review and note binding like the
  OMR route (overlay goes through it). Run for real on the second score (p.12 Soprano, CV route), which found two
  more defects, both fixed with fail-first tests: `overlay.py --notes --release` crashed before the gate
  (measure range set only on the score route; and `release.py` looked up part names in a score.json the CV route
  does not have, exiting through `die`), and the final-PDF review had no expected labels for CV copies, so every
  printed name was 'spurious' (`pdfreview.expected_labels_cv`, the manifest now records the CV notes file).
- P0-05 MusicXML: grace notes are exported with order, value, slash and accidental; a piano is one part with two
  staves and voices numbered per staff.
- P0-06 MusicXML read-back: `mxlcheck.py` reads the file with xml.etree only (no code shared with the exporter) and
  compares it with score.json note by note, grace notes included; it catches every mutation class of its selftest.
- P0-07 final PDF review: `pdfreview.py` extracts the text the overlay added and checks labels (missing, wrong,
  spurious, colour, chord order, ambiguous), IPA / translations (on the page, in footnotes or the appendix) and
  layout (collisions, ink, font size); `tiles` / `visual` record a hash-bound visual pass; `status` needs both. The
  guide PDF is now read back for every title, lyric line and translation (a CJK cell wrapped over lines counts).
  A re-release with an identical PDF keeps its visual record.
- P0-08 piano end to end (Birthday Madrigals 1, P6, 71 bars) - defects found and fixed:
  ties into another voice at the barline are measured; a second `boxes` run keeps estimated boxes and honours a
  rebox once per note state; a head shared by two voices is one note, not a zero-length one; printed accidentals
  seen on the page but missing in the data are proposed and applied; `accrules` reads naturals as naturals
  (longest-run stroke rule), refuses a coin toss between templates, ignores grace-note stems, flags and slashes,
  and searches 6 staff spaces left of a chord (MuseScore dense chords reach 5.77 sp); audio sync uses audible
  onsets only (velocity x CC7 x CC11), a start lag from the first sound and per-segment lags (drift), and fails on
  >30 ms lag, >30 ms drift or a lag at the search edge; re-running a check with the same result no longer stales
  the outputs that used it (lineage hashes the report without its timestamp).

### P1
- P1-01 MuseScore dense accidentals: `accidentalslayout.cpp` (main and v4.7.8) analysed into rules ACC-1..5 and a
  ground-truth tool (`tests/musescore_accidental_gt.py`: random chords engraved by MuseScore, measured from its
  SVG/PNG). Results and limits in `references/musescore-research.md` §ACC-5.
- P1-03 mutation testing: `mutation_test.py` rewritten (baseline run, one mutation per staff-bar, location and kind
  matching, 11 kinds, per-kind detection, false positives by check). New advisory check `lyricpos`.
- P1-02 second score: stage 1 done (12-page scan, SATB + piano, 79 bars, Taiwanese with Tâi-lô); stage 2 pending.

### Found, not fixed
- `voice` mutations are caught 12/30 and `rhythm` 20/30: a voice reassignment is mostly invisible on the page.
- `rest` and most `missing_note` mutations are caught only by the advisory `extraheads`.
- tests: `helpers30.py` put the current scripts first on sys.path, so a fail-first run with `CSA_SCRIPTS` silently
  used the new code for later imports; it now honours `CSA_SCRIPTS` (fixed in rc3, logs re-made).

## 3.0.0-rc2 (2026-12-04) - release candidate

Still not the final 3.0.0: the end-to-end run on the core example (Rutter, Birthday Madrigals 1, a 630 ppi scan)
is complete for the five voices but not for the piano, and the brief asks for a complex piano accompaniment
end to end (tests/ACCEPTANCE.md, "Decision"). What changed since rc1 came from that run.

### Real tools
- MuseScore Studio 4 run on the four rule fixtures (4.4.4 and 4.7.8 AppImages, all pass,
  `tests/musescore_real_log.txt`, `test_v30_musescore_real.py` with `MSCORE=`). Developer wiki (Architecture
  overview, Code structure) and the 4.4 engraving release notes read; consequences in
  `references/musescore-research.md` §4.
- Audiveris 5.11 on all 46 music pages of the scan (45 ok, 1 failed: page 21, CV route or manual entry).

### Fixed (each with a test that fails on the rc1 scripts: tests/test_v30_realrun.py, 11 of 12 fail on rc1)
- `omr.py`: pages over Audiveris' 20 Mpx limit came back empty (600 dpi A4 = 35 Mpx) - the engine pixel limit is
  raised for large pages; `-transcribe -export` in one run (the separate `-save` reload failed on some pages).
- `plan.covers` / `release.Release`: the plan names parts as the user did ("S", "Bar"), the exporters pass ids
  ("P1"); every formal output was refused E_PLAN_SCOPE. guide.py (preflight without a score object) had the same
  defect one path later.
- `lyrics.py set --by-notes`: the line's notes are EVENT ids, the tie skip compared NOTE ids and never fired; a
  tie added after detect shifted every later syllable.
- `textqa`: a tied-into note left in a line's note list (detect lists every event) blocked a correctly typed line
  (E_LYRICS_ALIGNMENT); now only a syllable ON a tied-into note is misaligned.
- `lyrics.py text`: lines were walked in file order (parts interleaved per page), so 'a-' at a system end was glued
  to the next PART's first word ('aWith a hey'); phrases now follow each part in reading order, keep hyphens
  ('ding-a-ding') and close after a word carried over a system break.
- `textqa` translation gate: phrases written by `lyrics.py text` (with hyphens, a word running onto the next system)
  were called stale (93 on the run) and the continuation line 'uncovered'.
- `qa.check_coverage`: tiecheck reports every note it examined, also untied ones; the gate called 290 of 490
  items "about another score" and blocked the MIDI of a fully reviewed score.
- `release.py`: `midi.py audio x.mid x.mp3` wrote x.manifest.json over the MIDI's manifest, which made the MIDI
  release and every audio made from it STALE; a manifest held by another release now gets the kind in its name.
- `score.py export --formal`: the MusicXML carried the OMR's OCR lyrics ('D00', 'h0>') instead of the reviewed
  lines; it now writes lyrics_final.json (syllabic from the hyphens) and drops OMR text. music21's own name no
  longer appears as the composer.

### Changed without a dedicated test (checked by eye on the run)
- `guide.py --measures a-b` (as overlay.py): without it a guide for one movement expected the lyric lines of the
  whole book.
- `guide.py`: '’' (U+2019) counts as Latin, so lines with o’er / ’cos use the Latin font.
- `overlay.py`: an IPA syllable's first placement needs a clearer spot (ink threshold 0.012 -> 0.004) and a
  0.3 staff-space gap to its neighbour ('ænd'ðɛə' ran together, IPA sat on an f / p).

### Found, not fixed
- Re-running a check with identical results stales every release that used it (lineage hashes the whole report
  file incl. its timestamp); outputs must be re-released.
- A text PDF keeps all pages of the job's PDF even when `--measures` selects one movement.
- IPA can still touch a dynamic in very tight systems (bar 6 S 'was').

## 3.0.0-rc1 (2026-12-04) - release candidate

Not the final 3.0.0: MuseScore Studio 4 has not been run on the fixtures and no 3.0 end-to-end run on real scores
has been made (tests/ACCEPTANCE.md, "Decision"). Everything below is implemented and tested.

### Two-phase workflow (new)
- Stage 1 reads the whole score into a source inventory (`inventory.py`, `work/score_inventory.json`,
  schema csa-inventory/1), then asks ONE round of goal questions derived from it (`plan.py questions`) and
  freezes the answers (`plan.py confirm`, `work/deliverables.json`, schema csa-plan/1, hash-checked). States
  READING / GOAL_PENDING / GOAL_CONFIRMED / GENERATING_AND_REVIEWING / DELIVERED / BLOCKED; amendments need a reason.
- Formal outputs must be in the confirmed plan (E_PLAN_*); drafts need none. SKILL.md and USAGE.zh-TW.md rewritten
  around the two stages.

### P0 fixes (each with fail-first tests: tests/test_v30_p0.py, test_v30_p0_more.py)
- P0-01 one gate for every exporter and `check.py status` (`release.Release.preflight` -> `qa.release_gate`):
  page checks follow the SOURCE KIND (`score.meta.source_kind`, set by the importers or op `set_source`), not
  bboxes; job.required_checks can only add; coverage is measured against the expected item set derived from the
  score (E_CHECK_COVERAGE / MISATTRIBUTED / UNCHECKED / NA_INVALID / CORRUPT replace E_CHECK_SCOPE / SKIPPED).
- P0-02 resolutions are records bound to a fingerprint (check, rule version, item, observed / expected, box,
  related content, page image) in `resolutions.json` schema csa-resolutions/3; 2.x key-based records are kept
  aside and ignored. New kind `checked-by-hand` (with evidence) for items a check could not look at.
- P0-03 CHECKED level rebuilt (`sampling.py`, `references/sampling.md`): frozen finite population, fixed-size
  SRSWOR plan, exact hypergeometric upper bound on the remaining unreviewed bars, no top-up, per part, plan voided
  by changes to unsampled bars / population / scope. `check.py sample --plan`, `check.py sample-result`. The 2.3
  binomial rule-of-three bound and sequential top-up are withdrawn (they did not hold: N = 40, n = 19 -> 19 %).
  The 2.3 accompaniment exemption from risk bars is withdrawn (no data behind it).
- P0-04 review hashes include unpitched / drum key / ottava / page image signature; part-level playback review
  (`confirm_playback`, E_REVIEW_PLAYBACK) for transposition and drum keys; evidence files hashed (state
  `evidence-changed`); user evidence needs `user_ref`; each marked (part, staff, bar) must be shown by ONE image.
- P0-05 release controller (`release.py`): lock, recovery of interrupted runs, outdated outputs renamed STALE
  before anything can fail, staging + readback, all-or-nothing batches, one index record in
  `out/releases/index.json` as the commit point (schema csa-releases/1), `release.py status / sweep`.
- P0-06 text copies (`textqa.py`): expected lyric lines from the source inventory; line reviews bound to text,
  hyphens, note links and evidence (`lyrics.py mark`); alignment, IPA status and translation phrases checked
  against the current text.
- P0-07 scope from the source inventory: printed bar counts per page, parts per system, missing / unreadable
  pages, ambiguous part names (E_SCOPE_*, E_INVENTORY_*).
- P0-08 lineage for every output (score content of its parts and bars, inputs, options, policy); audio and
  appended guides are derived releases, never better than their source; `score.py export --formal` releases
  MusicXML with re-import readback, a plain export is an internal file under work/ only.

### MuseScore research (references/musescore-research.md)
- Rules from MuseScore's engraving source, implemented and tested (`tests/test_v30_musescore.py`): grace notes
  are read before their beat (ACC-2); an accidental printed in one voice serves an unmarked unison in another
  voice at the same onset (ACC-3); notehead mirroring in chords with seconds (CHD-1) -> validator risk
  `R_HEAD_COLUMNS` when the observed heads contradict the pitches read; melisma syllables are left-aligned (LYR-1)
  -> `lyrics.align` scores a left anchor when the next note has no syllable. ACC-1 / ACC-4 confirmed unchanged.
- Fixtures in `assets/fixtures/musescore/` for a later MuseScore 4 run.

### Changed behaviour / compatibility
- `midi.py build`, `midi.py audio`, `guide.py`, `score.py export --formal` need `--job`; outputs are best
  placed under `out/`. `check.py status --for` now also accepts musicxml.
- Pre-3.0 reviews whose evidence was a file without recorded hashes are "evidence-changed" until marked again.
- Tests changed on purpose (old versions kept in tests/baseline_2.3.0/ and /wip): test_v23_release (sampling
  semantics, coverage instead of report scope), test_v23_accompaniment (risk bars, playback confirmation),
  test_p0 helpers (source kind, user_ref).

### Not done in this release
- MuseScore Studio 4 not run; developer documentation not read; accidental column stacking not analysed.
- No 3.0 end-to-end run on real scores (Birthday Madrigals, a piano score, a scan); no agent-run evaluation.
- P1: logical voice identity model, mutation-test redesign (clean vs mutated baseline), OMR symbol graph.
- CV route (single line without score.json) is not checked against the source inventory.

## 2.3.0 (2026-12)

### Fixed: documentation and code disagreed (an agent following the docs was refused or took old routes)
- `references/review.md` §1 step 5 and the §2 example wrote `mark` without `evidence`/`aspects`, which
  `score.py apply` has refused since 2.2; both now show the evidence-bound form. `scripts/review.py` docstring too.
- `USAGE.zh-TW.md` sections 1-6 still described 2.0/2.1 (`checks/*.py` called directly, `sweep.py --all`,
  `--allow-invalid`, `status: reviewed`, `--only-status reviewed` as the normal route). Rewritten for 2.3:
  `check.py run/boxes/sweep/tiles/resolve/status/sample`, evidence-bound marks, CV-route review records, the
  release levels; `references/omr.md`, `references/midi.md`, `rhythm.py` and `overlay.py` docstrings updated.

### Fixed: required page checks were enforced in one place only
- 2.2 checked `required_checks` only in `check.py status`; `overlay.py` and `midi.py` called the gate without
  them, so a page-linked score whose verify/sweep/tiecheck never ran was published FINAL while `status` said
  BLOCKED (tests/test_v23_release.py::test_midi_build_enforces_required_checks_like_status fails on 2.2.0).
  One rule now, `qa.required_checks_for(job, deliverable, score)`, used by all three. The checks apply when notes
  are linked to notehead boxes on the page images; a typed / MusicXML score has nothing to compare on the page and
  the gate records "not applicable".
- A check report must cover the delivered parts and bars (`E_CHECK_SCOPE`): a verify run on the soprano no longer
  counts for the tenor copy.

### New: release level "checked" (the light route)
- 2.2 offered FINAL (every delivered bar reviewed with evidence: 185 marks for 71 bars on the test score) or a
  DRAFT. `--release checked` (overlay.py, midi.py, `check.py status`) asks for the same scope, validator and
  required checks, but a person compares only the risk bars (validator errors/warnings/risks, must-resolve page
  flags) and a random per-part sample of the others. `check.py sample` draws the sample with a seed fixed by the
  content revision, records each drawn bar's content hash, and counts a drawn bar changed later as a sample error;
  the gate requires the one-sided 95 % Clopper-Pearson bound on the unreviewed bars' error rate to be at or below
  the target (default 15 %: 19 clean bars; 1 error → 30). Output `NAME.CHECKED.pdf` / `.mid`, each PDF page
  stamped with risk bars, sample size, errors and the bound; manifest status `CHECKED`.
- Publisher: any outcome that is not FINAL renames an older `NAME.ext` to `.STALE`; any outcome that is not
  CHECKED renames an older `NAME.CHECKED.ext` likewise.
- Tests: tests/test_v23_release.py (9; all fail on 2.2.0, see tests/v23_baseline_2.2.0.txt).

### New: piano and other accompaniment instruments as deliverables
2.2 imported accompaniment staves but delivered none (the Rutter run: "piano and double bass not delivered"), and
several notations they use were not modelled at all:
- Instrument metadata per part: `role` (voice | accompaniment), GM program, `transpose`, `percussion`, read from
  the MusicXML instrument and an instrument table in music.py (piano, organ, harpsichord, harp, guitar, strings,
  winds, brass, saxophones, percussion; English/German/Italian/Chinese names), merged across OMR pages; op `set_part`.
- Transposing instruments are stored as written and played sounding. The transposition is read from the file's
  own `<transpose>` (music21's instrument.transposition is NOT used: a part without `<transpose>` came back as a
  B-flat clarinet from a class default), or set with `set_transpose`; a name that suggests one is
  `E_TRANSPOSE_UNSET` (blocks MIDI only) until confirmed. Labels written by default, `naming.transposing:
  "sounding"` for concert pitch (refused while a transposition is unknown).
- Ottava lines: 2.2 kept an `ottava` field in the review hash and the checks but nothing ever set it - imported
  8va passages were linked to the wrong staff positions. Import now records `event.ottava` from music21's Ottava
  spanners (pitches stored sounding), omr.py links boxes at the printed position, op `set_ottava` enters or
  removes a line the engine missed, risk code R_OTTAVA.
- Unpitched percussion: 2.2's import read `.pitch` of every note and failed on unpitched notes. They are now
  stored with their display position, `unpitched` and a GM drum key (`perc_key`, from the MusicXML instrument),
  skipped by the labels (`unpitched_not_labelled` in the report) and by the accidental speller, and played on the
  GM drum channel; op `set_unpitched`, warning W_PERC_KEY.
- MIDI: drum channel read back and compared (2.2 skipped channel 10 entirely), count-in clicks included in the
  expected notes; playcheck.py restates the transposition and drum-key rules independently; accompaniment
  programs from the part; `--each-minus DIR` writes one minus-one mix per sung part.
- Labels: the lowest staff of a multi-staff part (piano left hand, organ pedal) is labelled below by default
  (`--above` to override; 2.2 needed `--below Pno:2` on every run).
- Checked level: in accompaniment parts R_MULTIVOICE and R_CHORD3 below 5 heads do not make a risk bar (they are
  the texture; otherwise every piano bar is a risk bar). Not measured on a real piano part yet.
- Tests: tests/test_v23_accompaniment.py (25; all fail on 2.2.0). Suite: 99 passed, 1 skipped.
- Not handled: sustain pedal, arpeggio signs, tremolo, simile/slash bars, chord symbols, figured bass, tablature.

### Limits of the checked level (say them when delivering)
- The bound covers the non-risk bars of each part and assumes they are exchangeable; it is a statement about the
  error rate, not that a given unreviewed bar is right. Savings grow with length (a 25-bar part needs 19 sampled
  bars; a 120-bar part about 19 plus its risk bars). Not available on the CV route (reviewed per staff line).
- Not yet measured on a real score: the 2.2 Rutter run was reviewed at the final level.

## 2.2.0 (2026-12)

### Fixes of the 2.1.0 review (P0; fail-first tests in tests/test_p0.py: 19 of 20 fail on 2.1.0, all pass on 2.2)
- P0-1 scope: missing pages / staves / bars are recorded in `score.scope` (gaps, part_gaps) and block every
  deliverable that covers them; an explicit excerpt before a gap is allowed.
- P0-2 review: `mark` needs evidence (sweep image at the current content revision, zoom, re-engraving, user,
  truth) and is bound to the content hash per aspect; any later change makes it stale. The 2.1 `status` field is
  not a review. An unrun required check is not a pass (coverage states PASS / FLAGGED / SKIPPED / UNAVAILABLE /
  ERROR / NOT_APPLICABLE).
- P0-3 validator: internal voice gaps (E_GAP), missing staves (E_STAFF_GAP), underfull bars, one-to-one ties,
  cross-voice ties reported; the main voice is not "the lowest number".
- P0-4 MIDI: strict compare after the re-attack transform against an independent expectation (playcheck.py);
  unisons split into lanes; end-of-track keeps trailing rests.
- P0-5 D.C./D.S.: playback order explicit (job `playback.order` and `--order` must agree).
- P0-6 publishing: staging → verify → FINAL / DRAFT / FAILED; batch all-or-nothing; old formal file → `*.STALE.*`.

### New
- `qa.py` (release gates, reports, Publisher, manifests), `check.py` (run / boxes / sweep / tiles / resolve /
  status), transactional `score.py apply` with set_time, set_type, resolve_scope_gap, grace/printed-value add.
- Written-duration API (`music.written_duration`, nested tuplets, printed type/dots kept on import).
- OMR: per-page variants (original / rectified), retries, logical part ids from the .omr, empty cautionary
  stacks dropped, per-page layouts, `source_layout` bar counts, missing-staff detection, `omr.py fill-layout`.
- `mutation_test.py`: measures the page checks on the user's own score (scratch copy, injected errors).
- Lyrics/IPA/translation: `--glosses inline|fit|appendix`, IPA page footnotes as the last placement step,
  appendix with original / IPA / translation columns.
- MIDI: grace notes sound (on the beat, 1/8 quarter each); audio loudness-normalised (EBU R128 −18 LUFS).
- Outputs contain only the job's pages (`--all-pages` keeps the whole PDF).

### Found by try-and-error on a real score (Rutter, "It was a lover and his lass", 10 pages, 5 voices + piano)
Each item names the 2.2-dev behaviour, the fix, and the measured effect (tests/REPORT.md).
- check fonts/geometry: staff lines are 4 px at 400 dpi, so a fixed 3 px line removal left line remnants:
  thickness is measured per page. tiecheck flags 186 → 0 after: window from head centre to head centre and
  growing with tie length; ledger rows only where the tied heads stand outside the staff; a line remnant must be
  flat to 1-2 px (0.2 sp called short flat ties "lines"); the second half of a split tie starts after the
  clef/key. hollowcheck 49 → 0: staff-line rows left out of the ring score (11/11 flags were open heads on a line).
- accrules 101 → 0: whole staff in the window (cut key-signature glyphs read 1.3 steps low); everything left of
  the first note of a system is clef/key; 16th flags excluded (flag zone + template correlation ≥ 0.42; real
  accidentals here ≥ 0.8); stems cut at the head before component search (all 9 "needed, no glyph" flags were
  stem-down notes); a template probe for expected accidentals; grace-note accidentals checked (found a tenor
  grace printed D♯3, entered as F♯3).
- verify: a one-step pitch error on a filled head passed (9 of 20 injected errors missed); neighbour-position
  test added: 30/32 → 37/37 and 36/37 in later samples, no new flag on the corrected score. An open head on a
  line with a quarter value is now caught by the ring score.
- seconds 15 → 1: accidentals no longer read as displaced seconds (left side skipped when an accidental is due).
- boxes: estimated boxes search between the staff's own neighbours, fall back from a wrong column, share a
  column across staves, skip heads already boxed (claims per staff), never re-label an engine box as checked;
  grace notes get boxes (they had none: no names, no accidental check).
- validator W_TYPE_DUR: 69 events kept the engine's printed value after a duration correction; `set_dur`
  now drops it, `set_type` sets/clears it.
- lyrics: a 0.6-space band of note heads under the staff was taken as the lyric line on 11 of 90 lines (the
  OCR there was garbage and IPA was aimed at the lyrics themselves) → bands under 0.8 sp rejected; text of a
  resting staff dropped; `--by-notes` skips tied-into notes and refuses a line that does not cover the staff;
  a trailing hyphen joins the next syllable; words hyphenated across a system break stay one word for IPA;
  English "the" before a vowel → [ðɪ].
- overlay: a leader from a head inside the staff always "crossed ink" (the staff lines): leaders start outside
  the staff; IPA moved off its line keeps 0.3 sp from other ink; leaders may not run up through the lyric line.
- guide: IPA + CJK in one font-coverage set matched no font (appendix refused); CJK sub-headings/notes were set
  in a Latin font (empty boxes).

### Migration from 2.1
- Re-mark reviewed bars with evidence (`mark` + sweep image); 2.1 `status: reviewed` is ignored.
- Run the required checks before formal output; read `check.py status --for ...`.
- `lyrics.py set --by-notes`: remove the "_" you typed for tied-into notes (or pass `--keep-ties`).
- Outputs now hold only the job pages; pass `--all-pages` for the old behaviour.

## 2.1.0 (2026-12)
- **Default copies:** one note-name copy per part and one IPA + translation copy per sung part (appendix
  appended) unless the user asks for a combined copy. On the test score: 93 unplaced items in one combined copy,
  31 with names/texts separated, 0-2 per part copy with the placement below.
- `overlay.py`: last-resort placement - the smallest column, then one line, slides sideways inside the staff
  zone to the nearest free spot, joined by a hairline leader that may not cross ink (`moved_with_leader` in the
  report). IPA tries smaller / sideways first; glosses sit under the part's IPA line and may wrap to two lines;
  `--no-labels` makes the text-only copy; with `--parts` only that part's texts are drawn; the text fallback
  uses dark ink only (photos: shading and show-through no longer block space).
- `scripts/checks/`: page-image checks built on engraving rules - `boxes` (box estimation, swapped-box repair),
  `verify`, `accrules` (accidentals matched by height and type), `seconds` (displaced heads), `hollowcheck`,
  `tiecheck`, `align`, `extraheads`, `sweep` (bar-by-bar visual review images), `tiles` (contact sheets).
- `midi.py`: parts named Pno / Piano / Klavier / 鋼琴 get the piano program (2.0 gave "Pno" the choir sound).
- references: review.md §1b (rules, what each check found), omr.md §5 (photos: rectified pages, split systems).

## 2.0.1 (2026-12)
- Labels on a staff with two voices (B1/B2 divisi): upper voice above the staff, lower voice below it in
  `style.color2`; v2.0.0 stacked both voices in one column above the staff, which read like one chord.
  `overlay.py --only-voice "B=lower"` labels one division (bars with a single voice are labelled for both).
- Labels stay inside their own staff's zone (5 staff spaces): v2.0.0 pushed piano right-hand chord columns
  up under the bass lyrics, where they read as bass labels. Single-voice staves label on the side nearer to
  the chord's heads; fallbacks before a conflict: other side, one ascending line ("G B C E", may slide a little
  but stays over its chord), left of the heads. Neighbouring labels keep a clear gap.

## 2.0.0 (2026-12)

### Architecture
- **score.json** (csa-score/2): one event model for pitches, rhythm, voices, lyrics - exact fractions, stable
  ids, part/staff/voice separated, chords as one event, per-note ties. Labels, MIDI and lyric alignment all read
  it; MusicXML in/out through music21.
- **OMR route** (omr.py): Audiveris per page, import with an explicit part layout, every note linked to its
  notehead box from the `.omr` symbol graph (so piano chords can be labelled on the original page).
- **validate.py**: machine-readable diagnostics + risk flags; fail-closed gates in midi/overlay/phonetics/rhythm.
- **review.py score**: crops of the original with linked boxes, red risk events, a worst-first queue.
- **staves.py**: adaptive binarisation, strip-wise staff tracking and a reversible dewarp mesh for photos.
- doctor.py (capabilities), tailo.py (Taiwanese romanisation → IPA), tests/ (pytest, fixtures, evaluation).

### Fixed (v1 bugs; regression tests in tests/test_core.py unless noted)
1. per-target `chord`, `xmin`, `pitch_range`, `voice`, `mode` were dropped by `iter_targets`; job.json is now
   schema-checked (unknown keys / bad clefs rejected).
2. voice selection took highest/lowest BEFORE the stem filter → voices are assigned first, selection after.
3. accidentals searched per head with a shifting window → glyphs detected per chord and assigned by min-cost
   matching; tie continuation no longer sets the bar state (re-attack follows the key); one state machine
   (music.spell) for CV and score routes.
4. apply.py: corrections by stable note id (not list index), full re-spelling after changes, `add` uses the
   clef at x, pitch corrections checked against the staff position, tie endpoints verified.
5. rhythm.py: `q=F#3` no longer cut by the comment parser; unknown SID checked before use; unclosed last bar,
   bad tuplets, voice lines and chord tokens handled.
6. rhythm check / MIDI from invalid data → non-zero exit, drafts named *.DRAFT.*.
7. MIDI serialised chords as consecutive notes and timed parts independently → shared measure map, event
   onsets, simultaneous chord tones (test_four_note_chord_is_simultaneous).
8. midi part selection by substring → exact id/name, ambiguity is an error; program/volume per channel; no
   lost delta times; round-trip verification of every written file.
9. lyrics `--verse` silently fell back to the last line → error; text layer mapped for rotated pages
   (`-cropbox`); syllables aligned to notes by an order-preserving DP.
10. phonetics: locked values never overwritten; per-language dictionary keys; unsplittable words stay pending
    (not dumped on the first syllable); provenance per syllable.
11. overlay: labels never forced onto ink - conflicts reported and the run exits 1; chord labels stacked;
    `--parts` applies to every layer; in-score glosses anchored to syllables.
12. image cache keyed by path + mtime; render.py records the PDF hash and the CropBox it actually rendered
    (pdftoppm now called with `-cropbox`, v1 rendered the MediaBox).

### Changed / removed
- Default `chord` mode is now `all` (v1: lowest). Set `"chord": "lowest"` on a target for the old behaviour.
- algorithms.md (pseudo code duplicating the scripts) removed; parts.py (OCR of part labels) removed - read
  the overview sheets / OMR part list instead.
- corrections.json (v1, index based) is not accepted; re-review with the new id-based sheets.

### Migration from 1.x
1. Re-run render.py and staves.py (staff indices can differ on photos: v1 often missed staves).
2. Check job.json against assets/job_template.json (unknown keys now fail).
3. Re-run detect.py; v1 corrections cannot be migrated automatically (indices) - re-check flagged staves.
4. MIDI: use the OMR route or `rhythm.py build` → score.json → `midi.py build` (midi.py from-notes is gone).

### Known limits
- CV route: stacked accidentals in 5-6-note chords (fixture: 84% of heads fully spelled), whole-note chords,
  rests not detected (typed in rhythm files). Use the OMR route for piano.
- Audiveris on photos: missed dots/rests, treble8, broken part structure on some pages (see references/omr.md).
- D.C./D.S./Coda need an explicit playback order. No re-engraving comparison in this version (MuseScore is
  only used to build fixtures).
