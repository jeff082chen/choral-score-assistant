---
name: choral-score-annotator
description: Prepares rehearsal material from PDF / scanned / photographed sheet music for choirs - note names (letter, fixed/movable do, jianpu) printed on the original pages for chosen voice parts, piano or other accompaniment instruments, IPA under the lyrics (incl. printed romanisations such as Taiwanese Tâi-lô), lyric translation and expression notes, and per-part practice MIDI and audio (focus and minus-one mixes, accompaniment included) with exact chords and rhythm. Use for 標音名/唱名, 在譜上標音標, 翻譯歌詞, 做分聲部練習 MIDI/音檔, "label the notes of the bass part", "make practice tracks from this score".
compatibility: Python 3.10+ with numpy scipy opencv-python-headless pillow pypdf reportlab music21 mido; poppler. Optional - Audiveris (OMR), tesseract, espeak-ng, MuseScore, fluidsynth + ffmpeg (audio). Run scripts/doctor.py first.
metadata:
  version: "2.3.0"
---

# Choral score annotator 2.3

Rehearsal copies of a score: labels drawn as a vector text layer on the ORIGINAL pages (the engraving is never
changed), IPA / translation, a text appendix, practice MIDI and audio. One `job.json` + one `work/` folder;
every step writes a file the next step reads; scripts are in `scripts/` (each has `--help`). Chinese
walkthrough: `USAGE.zh-TW.md`. What changed and why: `CHANGELOG.md`.

**Single source of truth.** Pitches, rhythm and lyrics live in `work/score.json` + `work/lyrics_final.json`;
every output is generated from them - never edit an output.
**Release gates.** Every formal output needs its bars and parts in scope (no missing page/staff), validated,
and the required page checks run at the current content revision (unrun = not passed; they apply when notes are
linked to page notehead boxes; overlay.py, midi.py and `check.py status` use one rule). Two levels (2.3), chosen
in Stage 0: **final** (default) - every delivered bar reviewed with evidence → `NAME.ext`; **checked** - every
risk bar plus a random sample of the others (`check.py sample`), until the 95 % upper bound on the error rate of
the unreviewed bars is ≤ 15 % → `NAME.CHECKED.ext`, stamped with those numbers (references/review.md §6).
Otherwise nothing formal is written (`--draft` → `*.DRAFT.*`, stamped); an older formal file of the same name is
renamed `*.STALE.*`. Every output has a manifest. `python3 scripts/check.py status job.json --for names|text|midi
--parts ... [--release checked]` says what blocks.

## Stage 0 - environment and the request

`python3 scripts/doctor.py`. Settle in ONE question round only what the request leaves open:
parts (per movement, divisi; piano = both staves) · naming (letter / fixed-do / movable-do needs a CONFIRMED
tonic map / jianpu degrees) · ties (first note only = default) · IPA norm · translation language · MIDI mix and
tempo · copies (default: one note-name copy per part + one IPA-and-translation copy per sung part) · release
level (final for concerts and anything shared as checked; checked for quick practice copies and long scores -
say what it does not guarantee) · accompaniment: which instruments are delivered, transposing instruments
labelled as written (default) or sounding (`naming.transposing`). A key signature is not a key. A job over part of a book (`"pages": "3-12"`) outputs only those pages.

## Stage 1 - pages and staves
```bash
python3 scripts/render.py job.json --dpi auto && python3 scripts/staves.py job.json
```
Look at every `work/overview/ov-*.png` (staff count, clefs, key signatures). Record the printed layout in
`job.json → source_layout` (systems per page, bars per system): the import checks the engine against it.

## Stage 2 - recognition into score.json (OMR route; CV route for one single-line part: references/omr.md)
```bash
python3 scripts/omr.py run job.json --pages 3-12 --retries 2 [--source rect]
python3 scripts/omr.py import job.json --parts "S,A,T,Bar,B,Pno:2,Db" [--page-parts 10=S,A,T,Bar,B,Pno:2]
python3 scripts/omr.py fill-layout job.json        # staves the engine missed: layout from staves.py
python3 scripts/validate.py work/score.json --parts S,A,T,Bar,B
```
Parts are linked by logical id, not staff order; empty cautionary stacks are dropped; a staff the engine did
not see becomes a scope `part_gap` (the engine's whole-rest filler is never trusted) - enter those bars by hand
and close the gap with `resolve_scope_gap`. `references/omr.md`.
**Accompaniment (2.3).** Each part records `role`, GM program, `transpose` and `percussion` (from the MusicXML
instrument; `set_part`). Transposing instruments are stored AS WRITTEN and played sounding; a transposition comes
only from the file's `<transpose>` or `set_transpose` - a name that suggests one (clarinet, horn, double bass,
guitar) is `E_TRANSPOSE_UNSET` until confirmed. 8va/8vb lines: pitches are stored SOUNDING with `ottava` on the
event; the OMR often misses the line → `set_ottava`. Unpitched percussion: `set_unpitched` + GM drum key; no names.
`references/reading-notation.md` §6.

## Stage 3 - correct and review (not optional)
```bash
python3 scripts/score.py show work/score.json --part B --measures 3-5
python3 scripts/score.py apply work/score.json corrections.json --reviewer NAME     # transactional ops
python3 scripts/check.py boxes job.json --parts ... --apply                          # boxes for added notes, graces
python3 scripts/check.py run job.json --checks verify,accrules,tiecheck,hollowcheck,seconds,align,extraheads --parts ...
python3 scripts/check.py tiles job.json verify out.png                               # contact sheet of flags
python3 scripts/check.py resolve job.json seconds --items KEY --as false-positive --reason "..." --reviewer NAME
python3 scripts/check.py sweep job.json --parts ...         # bar-by-bar review images at this content revision
```
Ops (`references/review.md`): set_pitch / set_dur (drops a stale printed value) / set_type / set_onset /
add_event (grace, tuplet, printed value) / tie / untie / set_clef / set_time / set_voice / accept_gap /
resolve_scope_gap / mark / unmark - all or nothing per file. Work every flag (a flag is a lead, not a
verdict), then look at EVERY sweep image, not only flagged bars, and mark what you compared:
`{"op":"mark","part":"P4","measures":[0,1],"aspects":["pitch","rhythm"],"evidence":{"kind":"sweep","ref":"work/sweep/000_p3_s0_b1-2.png"}}`.
A mark is bound to the content it was compared against; any later change makes it stale.
**Checked level:** after the flags are worked, `python3 scripts/check.py sample job.json --parts ...` draws the
bars to compare besides the risk bars (fixed seed per content revision); mark them, run it again - a drawn bar
that needed a correction raises the bound and more bars are drawn.
**Measure the checks on this score:** `python3 scripts/mutation_test.py job.json --parts ...` injects pitch,
value, accidental and tie errors into a scratch copy and reports how many the checks catch - report the rate,
and lean harder on the visual review where it is low.

## Stage 4 - note-name copies
```bash
for P in S A T B; do python3 scripts/overlay.py job.json "names_$P.pdf" --score work/score.json --parts $P \
   --report work/layout_$P.json --manifest out/manifest_names_$P.json [--release checked]; done
```
One label column per chord; two voices on a staff: upper above, lower below in a second colour; the lowest
staff of a multi-staff part (piano left hand, organ pedal) is labelled below (`--above Pno:2` to override). Labels never
cover ink and stay in their staff's zone; last resort a hairline leader that starts outside the staff. A label
with no room is a conflict (exit 1). Render 3-5 dense pages (`pdftoppm -r 110`) and look at them.

## Stage 5 - lyrics, IPA, translation
```bash
python3 scripts/lyrics.py detect job.json --score work/score.json --parts S,A,T,B --lang eng
python3 scripts/lyrics.py set job.json "P4|3|s0" "lov- _ ers love the Spring." --by-notes --lyrics lyrics_final.json
python3 scripts/phonetics.py job.json --lyrics lyrics_final.json --out lyrics_final.json --dict words.json --lang en-GB
python3 scripts/lyrics.py text job.json --lyrics lyrics_final.json --target zh-TW       # -> translation.json
for P in S A T B; do python3 scripts/overlay.py job.json "text_$P.pdf" --score work/score.json --parts $P --no-labels \
   --lyrics lyrics_final.json --translation translation.json --glosses fit --report work/text_$P.json
   python3 scripts/guide.py job.json translation.json "IPA_translation_$P.pdf" --append-to "text_$P.pdf"; done
```
OCR text is a draft: type every line from the print with `--by-notes` (one token per sung note, `_` = melisma;
tied-into notes are skipped automatically; a line that does not cover the staff's notes is refused). IPA comes
from a researched word list with provenance (`references/lyrics-ipa.md`), never from G2P without review.
IPA that finds no room near its syllable goes into a page footnote ("m.8 S and [ænd]"); `--glosses fit` leaves
glosses without room to the appendix (listed in the report); the appendix carries original / IPA /
translation for every line plus glossary and expression notes. `references/translation.md`.

## Stage 6 - MIDI and audio
```bash
python3 scripts/midi.py build work/score.json all.mid --job job.json --keep "S,A,T,B" --tempo 112 --count-in 4 \
   --each out/midi --others-volume 40 --manifest out/midi/manifest.json [--release checked]
python3 scripts/midi.py audio out/midi/"S focus.mid" out/audio/"S focus.mp3"
```
`--each-minus out/minus`: one minus-one mix per sung part (that part silent, accompaniment at full volume).
Accompaniment programs come from the part (organ, harp, guitar, strings, winds ...); percussion plays on the
GM drum channel and is compared like any note. Gate as above; ties merged, chords simultaneous, repeats expanded, D.C./D.S. need an explicit order
(`job.playback.order`), printed swing (`job.playback.swing: dotted8`), grace notes sound on the beat. Every file
is read back and compared with an independent expectation. Audio is loudness-normalised (−18 LUFS).
`references/midi.md`.

## Deliver
Per part: names PDF, IPA + translation PDF (with appendix), focus MIDI + MP3; a full mix; on request
minus-one mixes. Accompaniment parts (piano, organ, instruments) get names PDFs and focus mixes like voices when
the user asks for them; their review follows the same gates (risk bars: 5+-note chords, accidentals, seconds). In the reply: parts
and naming, the release level of every file (for CHECKED: risk bars, sample size, sample errors and the bound per
part, and that unreviewed bars may still hold errors), what was reviewed and how, the measured check rates, every draft / footnote / deferred gloss, the
judgement calls (pronunciation norm, unreadable bars), what was NOT delivered (e.g. unreviewed piano). Never
claim a check that was not run.

## Files
`references/`: review.md · reading-notation.md · omr.md · midi.md · lyrics-ipa.md · translation.md ·
sources.md (research log). `scripts/`: doctor render staves omr score validate check (+ checks/) overlay
lyrics phonetics tailo guide midi playcheck mutation_test qa (+ detect apply review rhythm for the CV route).
`tests/`: `python3 -m pytest -q tests/` (REPORT.md: baseline vs 2.2/2.3, real-score numbers).
