---
name: choral-score-annotator
description: Prepares rehearsal material from PDF / scanned / photographed sheet music for choirs - note names (letter, fixed/movable do, jianpu) printed on the original pages for chosen voice parts, piano or other accompaniment instruments, a pronunciation line under the lyrics (an English-reader respelling by default, IPA on request; printed romanisations such as Taiwanese Tâi-lô are kept as printed), lyric translation and expression notes, and per-part practice MIDI and audio (focus and minus-one mixes, accompaniment included) with exact chords and rhythm. Use for 標音名/唱名, 在譜上標音標, 翻譯歌詞, 做分聲部練習 MIDI/音檔, "label the notes of the bass part", "make practice tracks from this score".
compatibility: Python 3.10+ with numpy scipy opencv-python-headless pillow pypdf reportlab music21 mido; poppler. Optional - Audiveris (OMR), tesseract, espeak-ng, MuseScore, fluidsynth + ffmpeg (audio). Run scripts/doctor.py first.
metadata:
  version: "3.0.1"
---

# Choral score annotator 3.0.1

Rehearsal copies of a score: labels drawn as a vector text layer on the ORIGINAL pages (the engraving is never
changed), a pronunciation line (respelling or IPA) / translation, a text appendix, practice MIDI and audio, MusicXML. One `job.json` + one `work/`
folder + `out/`; every step writes a file the next step reads; scripts are in `scripts/` (each has `--help`).
Chinese walkthrough: `USAGE.zh-TW.md`. What changed and why: `CHANGELOG.md`. Release rules in full:
`references/qa-and-release.md`; the CHECKED statistics: `references/sampling.md`.

**Two stages, one question round.** Stage 1 reads the WHOLE score and writes the source inventory, then asks the
user ONE round of goal questions and freezes the answers as the generation plan. Stage 2 generates, reviews and
delivers exactly that plan. Do not ask goal questions before the score has been read, and do not ask again
during Stage 2 unless the plan cannot be carried out (then `plan.py block` with the reason, ask, `plan.py amend`).
States: READING → GOAL_PENDING → GOAL_CONFIRMED → GENERATING_AND_REVIEWING → DELIVERED (or BLOCKED).

**Single source of truth.** Pitches, rhythm and lyrics live in `work/score.json` + `work/lyrics_final.json`;
every output is generated from them - never edit an output.

**One release path.** Every formal output (names / text PDFs, guide, MIDI, audio, MusicXML) is made through the
release controller (`scripts/release.py`, used by every exporter): the plan must contain it; the gate checks the
source scope (inventory), the validator, reviews bound to content and evidence, the page checks the SOURCE KIND
requires (pdf / photo: all; MusicXML / manual: none) with coverage of every expected item, fingerprinted
resolutions, lyrics / IPA / translation completeness, and for derived outputs the quality of what they come from.
Candidates are written to staging, read back, moved, and committed by one record in `out/releases/index.json` -
a file without a current record is not formal. Levels: **final** (every delivered bar reviewed) → `NAME.ext`;
**checked** (risk bars + a fixed random sample with an exact bound, `references/sampling.md`) →
`NAME.CHECKED.ext`; otherwise nothing formal (`--draft` → stamped `NAME.DRAFT.ext`). An output whose inputs
changed becomes `NAME.STALE.ext` at the next run of anything, or now with `release.py sweep`.
`python3 scripts/check.py status job.json --for names|text|midi|musicxml [--release checked]` = the exporters' gate.

## Stage 1 - read the whole score, then ask once

```bash
python3 scripts/doctor.py
python3 scripts/render.py job.json --dpi auto && python3 scripts/staves.py job.json
python3 scripts/inventory.py init job.json
```
Look at EVERY page (`work/overview/ov-*.png`, four pages per sheet, then `work/pages/p-NNN.png` where detail
is needed) and fill the inventory (`inventory.py set job.json facts.json`,
`inventory.py viewed job.json 1-24`): each page's class (music / cover / front / text / blank / missing /
unreadable); for music pages each system's printed bar range and the parts it shows (staves, lyrics, verses);
the parts list (voice / accompaniment, transposing, percussion, divisi, lyric language); movements; risks
(divisi, unreadable bars, cross-staff writing, ottava lines); feasibility per deliverable. Unknown work data
stays null - never guessed. **Divisi** (one written part splitting into S1 / S2): read every system at full size and
list, per part, the bars and the form - shared-stem chords, own-stem voices, temporary staff - and which voice
each lyric line follows; chords and seconds are easy to miss on an overview (`references/divisi.md`). `inventory.py check job.json` must be clean; `inventory.py show` is the report.
Then `python3 scripts/plan.py questions job.json` prints the questions this score raises (parts, outputs,
naming, release level, IPA / translation, transposing parts, divisi split, practice modes full / focus / minus and audio format, movements, each risk). Ask them in ONE message with
the inventory summary; a key signature is not a key - a movable-do tonic map is confirmed by the user.
Write the answers to `answers.json` and `plan.py confirm job.json answers.json --by "<user>"`. A later change is
`plan.py amend ... --reason`. Formal outputs outside the plan are refused (E_PLAN_SCOPE); drafts need no plan.

## Stage 2a - recognition into score.json (OMR route; CV route for one single-line part: references/omr.md)
```bash
python3 scripts/plan.py start job.json
python3 scripts/omr.py run job.json --pages 3-12 --retries 2 [--source rect]
python3 scripts/omr.py import job.json --parts "S,A,T,Bar,B,Pno:2,Db" [--page-parts 10=S,A,T,Bar,B,Pno:2]
python3 scripts/omr.py fill-layout job.json        # staves the engine missed: layout from staves.py
python3 scripts/validate.py work/score.json --parts S,A,T,Bar,B
```
The import records the source kind and the page-image hashes. Part names must be the inventory's names. A staff
the engine did not see becomes a scope `part_gap`; the inventory makes every bar and part the print shows
expected, so lost bars or staves block (E_SCOPE_MEASURES / E_SCOPE_PART_MISSING). Accompaniment: `role`, GM
program, `transpose` (WRITTEN pitch stored; transposition only from `<transpose>` or `set_transpose`), ottava
(SOUNDING pitch stored + `ottava`), unpitched percussion (`set_unpitched` + drum key). Transposition and drum
keys are confirmed from the print with `confirm_playback` before MIDI / MusicXML (E_REVIEW_PLAYBACK).
`references/reading-notation.md` (incl. the MuseScore engraving rules used as reading priors,
`references/musescore-research.md`).

## Stage 2b - correct and review (not optional)
```bash
python3 scripts/score.py show work/score.json --part B --measures 3-5
python3 scripts/score.py apply work/score.json corrections.json --reviewer NAME     # transactional ops
python3 scripts/check.py boxes job.json --parts ... --apply
python3 scripts/check.py run job.json --checks verify,accrules,tiecheck,hollowcheck,seconds,align,extraheads,lyricpos --parts ...
python3 scripts/check.py tiles job.json verify out.png
python3 scripts/check.py resolve job.json seconds --items KEY --as false-positive --reason "..." --reviewer NAME
python3 scripts/check.py sweep job.json --parts ...
```
Ops (`references/review.md`): set_pitch / set_dur / set_type / set_onset / add_event / tie / untie / set_clef /
set_time / set_voice / accept_gap / resolve_scope_gap / set_transpose / set_ottava / set_unpitched /
confirm_playback / set_source / mark / unmark - all or nothing per file. Work every flag, then look at EVERY
sweep image and mark what you compared, citing ONE image that shows each marked part and bar:
`{"op":"mark","part":"P4","measures":[0,1],"aspects":["pitch","rhythm"],"evidence":{"kind":"sweep","ref":"work/sweep/000_p3_s0_b1-2.png"}}`.
Evidence files are hashed; user evidence needs `ref` and `user_ref` (the user's words). A resolution answers
one diagnostic (its fingerprint); items a check could not look at are resolved `checked-by-hand` with evidence.
**Checked level:** after the flags are worked and the risk bars reviewed, `check.py sample job.json --parts ...
--plan` freezes the population and draws the fixed sample once; compare each drawn bar and record it
(`check.py sample-result job.json "P4|12" correct --evidence IMG`, or `error --errors '[...]'`, then correct it).
No top-up: errors that push the bound over the target reject the plan - review the part fully (final).
`mutation_test.py job.json --parts ... --n 10 --seed S` measures what the checks catch on this score: it checks
an untouched copy first (baseline), plants one mutation per staff-bar (pitch, alter, duration, rhythm, rest,
missing_note, extra_note, voice, tie_removed, tie_added, lyric) and counts a catch only by a new must-resolve flag
at the mutated place; report detection per kind and the false positives (`references/review.md`). `lyricpos`
(advisory) re-binds syllables to the current note positions and flags a syllable whose binding moved.

## Stage 2c - outputs (each through the release controller)
```bash
python3 scripts/overlay.py job.json out/names_B.pdf --score work/score.json --parts B --report work/layout_B.json [--release checked]
python3 scripts/lyrics.py detect job.json --score work/score.json --parts S,A,T,B --lang eng
python3 scripts/lyrics.py set job.json "P4|3|s0" "lov- _ ers love the Spring." --by-notes --lyrics lyrics_final.json
python3 scripts/lyrics.py mark job.json "P4|3|s0" --evidence work/lyrics_review/P4_3_s0.png --reviewer NAME
python3 scripts/phonetics.py job.json --lyrics lyrics_final.json --out lyrics_final.json --dict words.json --lang en-GB  # [--pron ipa]
python3 scripts/phonetics.py job.json --lyrics lyrics_template.json --out lyrics_final.json --romanization tailo   # Taiwanese: printed Tâi-lô kept, respelling added
python3 scripts/lyrics.py text job.json --lyrics lyrics_final.json --target zh-TW
python3 scripts/overlay.py job.json out/text_S.pdf --score work/score.json --parts S --no-labels --lyrics lyrics_final.json --translation translation.json --glosses fit
python3 scripts/guide.py job.json translation.json out/IPA_translation_S.pdf --append-to out/text_S.pdf --parts S [--measures 0-70]
python3 scripts/midi.py build work/score.json out/midi/all.mid --job job.json --keep "S,A,T,B" --tempo 112 --count-in 4 --each out/midi
python3 scripts/divisi.py report work/score.json --parts S,A,T,B   # divided bars, crossings, 3-note chords, cut ties
python3 scripts/midi.py build work/score.json out/midi/all.mid --job job.json --divisi "S,A,T,B" --each out/midi   # S 1 / S 2 lanes + focus files
python3 scripts/midi.py audio out/midi/"S focus.mid" out/audio/"S focus.mp3" --job job.json
python3 scripts/score.py export work/score.json out/score.musicxml --formal --job job.json
python3 scripts/release.py status job.json          # every output: CURRENT / STALE (why) / UNCOMMITTED
python3 scripts/plan.py status job.json             # DELIVERED once every planned output is a current release
python3 scripts/pdfreview.py check job.json out/names_B.pdf   # read the delivered PDF back (labels, IPA, glosses, layout)
python3 scripts/pdfreview.py tiles job.json out/names_B.pdf --images work/pdfreview/B   # then LOOK at every tile
python3 scripts/pdfreview.py visual job.json out/names_B.pdf --pages 3-12 --images work/pdfreview/B --reviewer NAME
python3 scripts/pdfreview.py status job.json out/names_B.pdf  # exit 1 unless programmatic + visual both pass
python3 scripts/mxlcheck.py check work/score.json out/score.musicxml   # independent MusicXML read-back (no music21)
```
Layout: one label column per chord; two voices on a staff: upper above, lower below; labels never cover ink; a
label with no room is a conflict (exit 1). Render 3-5 dense pages and look at them. Text copies: the lyric lines
the SOURCE shows (inventory) must all be present, typed from the print, reviewed (`lyrics.py mark`), aligned to
current notes; IPA sourced or locked; the line printed under the lyrics is the respelling derived from it (default) or the IPA (`--pron ipa`); printed / user romanisations are never changed (references/lyrics-ipa.md §0); translation phrases built from the current text; the score's tempo marks are in score.json (`set_tempo`) before MIDI - otherwise 100 bpm is assumed and reported. MIDI: divided parts play as their sub-parts when the plan says so (part 1 = top head / stem-up voice,
part 2 = bottom head / stem-down voice, unisons in both; a voice id keeps its sub-part across the piece, a voice that
prints a rest keeps its sub-part silent, and where the print does not decide - a voice alone while the other prints
nothing - the user answers unison or rest (`--divisi-uncertain`, job `playback.divisi_uncertain`) or the release is
blocked; the written score gates, `divisi.verify_lanes` checks EACH sub-part's pitches, onsets, durations, rests and
ties, `divisi.coverage` the union);
ties merged, repeats
expanded, D.C./D.S. need `job.playback.order`; every file read back against an independent expectation. Audio is
made from a committed MIDI release and is never better than it; its sync to the MIDI (audible onsets only,
start lag + per-segment lags, drift) must stay within 30 ms; MusicXML is read back by re-import and by `mxlcheck.py` (grace notes, voices, staves, ties, accidentals,
lyrics); the guide PDF is read back for every title, lyric line and translation. Every names / text PDF needs
`pdfreview.py status` OK (programmatic + a recorded visual pass) before it is delivered. A MusicXML
export without `--formal` is an internal working file under `work/` only.
`plan.py status job.json` checks the Expected Deliverable Set of the confirmed plan (3.0.1): every kind, every part
(text and guide: every sung part), the planned bars, options (naming system, IPA / translation layers), level,
format, and for MIDI / audio one full mix plus a focus and a minus-one file per line (divisi sub-parts are lines)
with an audio rendering of each. It lists what is missing; only a complete set of CURRENT outputs is DELIVERED.

## Deliver
Per the plan. In the reply: the plan and what was delivered against it; parts and naming; the release level of
every file (for CHECKED: risk bars, N, n, errors and the bound per part, and that unreviewed bars may still hold
errors); what was reviewed and how; measured check rates; every draft / footnote / deferred gloss; judgement
calls; what was NOT delivered and why. Never claim a check that was not run.

## Files
`references/`: qa-and-release.md · sampling.md · review.md · reading-notation.md · divisi.md · musescore-research.md · omr.md ·
midi.md · lyrics-ipa.md · translation.md · sources.md. `scripts/`: doctor render staves inventory plan omr score
validate check (+ checks/) overlay pdfreview mxlcheck divisi lyrics phonetics tailo guide midi playcheck release qa sampling textqa
mutation_test cvqa (+ detect apply review rhythm for the CV route). `tests/`: `python3 -m pytest -q tests/`
(REPORT.md, ACCEPTANCE.md; test_log_3.0.0-rc3.txt; fail-first logs in tests/baseline_2.3.0/).
