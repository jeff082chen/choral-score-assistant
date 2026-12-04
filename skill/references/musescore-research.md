# MuseScore Studio 4 research (3.0)

Why MuseScore: most choir scores that reach this skill as PDFs were engraved by MuseScore, Dorico, Sibelius or
Finale, and MuseScore is the one whose engraving rules can be read in source. Where a printed page follows
MuseScore's rules, reading it back (OMR, CV, review) can use the same rules as a prior: what the engraver would
have printed for a given pitch tells us which pitch an unmarked or oddly placed notehead most likely is.

Access status words: **read** = fetched and read this version; **source-inspected** = the code was read at the
stated file (fetched from `raw.githubusercontent.com/musescore/MuseScore/main`, 2026-12-04; file hashes below
because `main` moves); **run** = MuseScore itself was executed on a fixture; **tested** = a rule implemented here
has a test in this repository; **not accessible** = tried and not reachable from this environment.

Licence: MuseScore is GPL-3.0-only (`SPDX-License-Identifier` in each file). Nothing was copied. The rules below
are described in our own words and re-implemented from the behaviour; short identifiers (function and style
names) are cited so the behaviour can be checked against the source.

## 1 Sources

| source | status | sha256[:16] |
|---|---|---|
| Handbook, Lyrics https://handbook.musescore.org/text/lyrics | read | – |
| Handbook, Working with multiple voices https://handbook.musescore.org/basics/working-with-multiple-voices | read | – |
| Handbook, Entering notes and rests https://handbook.musescore.org/basics/entering-notes-and-rests | read | – |
| `src/engraving/dom/key.h`, `key.cpp` (AccidentalState) | source-inspected | 2c7776a573a54adc, 45a7110d9eae13c4 |
| `src/engraving/dom/note.cpp` (Note::updateAccidental, hasAlteredUnison) | source-inspected | c769d748db292c4b |
| `src/engraving/dom/measure.cpp` (Measure::findAccidental) | source-inspected | ec9b8606ea1d3f72 |
| `src/engraving/dom/chord.cpp` (Chord::cmdUpdateNotes) | source-inspected | ba8f81395c91c7cf |
| `src/engraving/rendering/score/modifydom.cpp` (ModifyDom::cmdUpdateNotes) | source-inspected | 458fefab262b0d6e |
| `src/engraving/rendering/score/chordlayout.cpp` (layoutChords2) | source-inspected | 2803f6f0d7d10f9c |
| `src/engraving/rendering/score/lyricslayout.cpp` (LyricsLayout::layout) | source-inspected | 56088aee022b4f6a |
| `src/engraving/dom/lyrics.cpp` (Lyrics::isMelisma) | source-inspected | 7e973684c9da0f55 |
| `src/engraving/style/styledef.cpp` (lyrics style defaults) | source-inspected | 570ac9256d501aea |
| `src/engraving/tests/note_tests.cpp` (alteredUnison, grace) | source-inspected | e843c1dae139d7c0 |
| `src/engraving/rendering/score/accidentalslayout.cpp` | fetched, not analysed (accidental column stacking - future work) | 361f54863397e70a |
| MuseScore Studio 4 executable on fixtures | **run** (4.4.4 and 4.7.8 AppImages, §3; log `tests/musescore_real_log.txt`) | – |
| github.com web pages, repository contents API | not accessible (blocked from this environment); raw files and code search worked | – |
| Developer wiki, Architecture overview https://github.com/musescore/MuseScore/wiki/Architecture-overview | read (2026-12-04; an index page: modules talk through interfaces / DI / actions / notifications; Engraving section = style settings and per-version style changes) | – |
| Developer wiki, Code structure https://github.com/musescore/MuseScore/wiki/CodeStructure | read (2026-12-04): `src/engraving` = data model + layout, `notation` = interaction, `project` = files; per-module `tests/`; `vtest/` visual engraving regression tests | – |
| Release notes, Engraving improvements in MuseScore Studio 4.4 https://musescore.org/en/node/366024 | read (2026-12-04), see §4 | – |
| Developers' handbook (musescore.org/en/handbook/developers-handbook) | not read: it documents MuseScore 3 builds; the 4.x developer docs are the GitHub wiki above | – |

## 2 Rules (Research -> Rule -> Implementation -> Test)

### Domain A - dense chords and accidental assignment

**ACC-1 state per line and octave, reset by the barline.** `AccidentalState` keeps one value per absolute step
(`absStep`: letter + 7 x octave, 75 entries), initialised from the key signature at every bar
(`ModifyDom::cmdUpdateNotes` creates one state per staff per measure; a mid-bar key signature re-initialises it).
Rule: a printed accidental holds for the rest of the bar on that letter AND octave, on that staff, across voices.
Implementation: `music.spell` with `scope='octave'` (already the 2.x behaviour - confirmed, not changed).
Test: `test_v30_musescore.py::test_acc1_*` (passes on 2.3.0 too: confirmation, not a fix).

**ACC-2 grace notes are read before the beat they precede.** `Chord::cmdUpdateNotes` updates the grace chords
before the chord's own notes, with the same state object. So a grace F#4 followed by an unmarked F4 in the main
chord is engraved that way only when the main note is F#4. Rule: grace notes form their own earlier group at
their onset. Implementation: `music.spell` orders (measure, onset, grace before main, grace order);
`score.respell` passes `grace` (from the event id `.gK`). Test: `test_acc2_*`, `test_acc_respell_*`
(fail on 2.3.0: the main note was read as F natural).

**ACC-3 one onset, several voices: one accidental may serve both.** Within a segment the tracks (voices) of a
staff are processed in order through the one state; voice 2's F#4 right after voice 1's printed F#4 needs no sign
of its own (`accVal == state`), which is also what a shared unison notehead shows. `hasAlteredUnison` makes
MuseScore print a sign on BOTH notes when two notes of one chord sit on one line with different alterations
(`note_tests.cpp::alteredUnison`). Rule: at one onset an accidental printed on one voice answers for an unmarked
note of another voice on the same line and octave, unless different signs are printed there. Implementation:
`music.spell` ('unison-shared'), symmetric in voice order (OMR may attach the shared sign to either voice).
Test: `test_acc3_*` (fails on 2.3.0: voice 2 was read as F natural).
Limit: `Measure::findAccidental` (used when a note is ENTERED) does not look at other voices of the same segment;
the rule follows the engraving path (`cmdUpdateNotes`), which is what the page shows.

**ACC-4 ties.** A tied-back note with the same spelling shows no sign; it records its value with a tie flag, and
the next note on that line restates its accidental (`tieContext`). `findAccidental` skips unmarked tied-back notes.
Rule: the tied note keeps the pitch it is tied from; an unmarked re-attack after it follows the key signature /
earlier printed signs of the bar. Implementation: unchanged 2.x behaviour of `music.spell`. Test: `test_acc4_*`.

**CHD-1 notehead sides in a chord.** `ChordLayout::layoutChords2` walks the notes from the end away from the stem
tip (bottom-up for an up-stem, top-down for a down-stem), starting on the normal side; a note a second (or an
altered unison: line distance < 2) from the previous one switches side, any other note returns to the normal
side. So in a chord with a second the heads stand in two columns in a fixed pattern. Rule: the observed column of
each head must fit the pitches read, for one of the two stem directions; heads in one column with a second
between them, or displaced heads without a second, mean a pitch was read a step off. Implementation:
`music.mirrored_heads`, `music.head_columns_consistent`, validator risk `R_HEAD_COLUMNS` (needs notehead boxes;
makes the bar a risk bar, so it is always reviewed, also in a CHECKED copy). Tests: `test_chd1_*` (fail on 2.3.0).
Limit: voices with opposite stems that collide are offset by `calculateChordOffsets`, not by mirroring - the rule
is applied per event (one voice), never across voices.

### Domain B - polyphony and ties (from the handbook and the code above)

Voices 1/3 have stems up, 2/4 down (handbook); rests of voice 1/2 are moved up/down at least one space; voices
with the same stem direction may be drawn as one chord with a shared stem ("Combine voices that share the same
stem direction"). Consequences used here: ACC-3 (shared unison heads), the per-voice scope of CHD-1, and the
existing 2.x overlay rule that labels voice 2 below the staff. No new code beyond ACC-3 / CHD-1 in this version.

### Domain C - lyrics layout

**LYR-1 centred syllables, left-aligned melismas.** Handbook: "Syllables are centered on the note by default, but
become left-aligned when they extend over multiple notes." Code: `LyricsLayout::layout` uses the melisma
alignment (`lyricsMelismaAlign` = left by default; `lyricsCenterDashedSyllables` = false) when
`Lyrics::isMelisma()` - an extender, or a hyphenated syllable whose next note in that verse has no syllable - or
when the syllable has a verse number. Rule: score a syllable-to-note match centre-to-centre, or left-edge to
notehead-left-edge only when the next note gets no syllable. Implementation: `lyrics.align` (DP with an anchor
state; a left anchor forces the following note to stay without syllable; `anchor` recorded per syllable).
Tests: `test_lyr1_*` (the melisma case fails on 2.3.0: "Glo" was put on the second note).
Other style defaults read (not yet used): lyrics below the staff at 3 sp, min distance 0.25 sp, dash length
0.4-0.6 sp, melisma pad 0.2 sp.

## 3 Run against MuseScore itself (status: run)

`assets/fixtures/musescore/` holds one MusicXML case per rule. `tests/musescore_check.py --mscore BIN` deletes
every printed `<accidental>` first (so MuseScore decides each sign itself instead of copying the fixture),
engraves the case to SVG and measures the classed glyphs (`Note`, `Accidental`, `Stem`, `Lyrics`, staff lines for
the spatium). `tests/test_v30_musescore_real.py` runs it when `MSCORE` is set and adds a negative control (a grace
F natural must make the ACC-2 check fail). Headless Linux needs a display: `xvfb-run -a`.

Run 2026-12-04 in the cloud container, MuseScore Studio 4.7.8 (AppImage sha256 `afd44bd4917225b6`, equal to the
Homebrew cask's record) and 4.4.4 (`83999bf663ea8799`); log in `tests/musescore_real_log.txt`:

| rule | fixture | MuseScore's own layout | status |
|---|---|---|---|
| ACC-2 | acc2_grace | sharp on the grace F#4, none on the main F#4, natural on the later F | run + tested |
| ACC-3 | acc3_unison_voices | voice 1 and 2 F#4 share one column and ONE sharp; voice 2's later F#4 gets none | run + tested |
| CHD-1 | chd1_seconds | heads bottom-to-top, True = on the far side of the stem: [F,T] up, [T,F] down, [F,T,F], [F,T,F,T] | run + tested |
| LYR-1 | lyr1_melisma | melisma syllable's left edge = its notehead's left edge (0.0 sp); plain syllables centred (< 0.15 sp) | run + tested |
| ACC-1, ACC-4 | (covered by the same bars) | state per line and octave, reset at the barline | source-inspected + tested |

Measured on the way: MuseScore 4's default font (Leland) draws a black notehead 1.30 sp wide, not Bravura's
1.18 sp. `lyrics.HEAD_HALF` (0.59 sp) is a fallback used only when the reading gives no notehead edge; printed
scores from other engravers range between the two, so it was left as is and the value is recorded here.

Not run: the dense-chord accidental stacking order (ACC columns) and the voice-collision offsets; both are
source-inspected only and are not used as reading priors.


## 4 Developer documentation and 4.4 engraving changes (read 2026-12-04) - what they change for reading

- 4.4 rewrote accidental layout: accidentals of a chord are packed more compactly and may tuck above/below each
  other (SMuFL cutouts), with a style option and per-accidental column overrides. Consequence for reading: in a
  dense chord the horizontal order of accidentals no longer identifies their notes; attribution must use the
  vertical position of each sign. Already a risk flag (`R_ACC2`, two or more printed accidentals in one chord) - kept as a
  risk flag, not a rule, because the arrangement is style-dependent and editable.
- "Alignment in chords" (on by default) keeps seconds mirrored by chord logic; when off, heads are placed by voice
  only. CHD-1 (§2) therefore holds for default-style scores; `R_HEAD_COLUMNS` stays a risk flag, not a refusal.
- Dynamics of voices 1/3 default above the staff and of voices 2/4 below (a lone voice 1 below). On a two-voice
  piano or divisi staff a dynamic below the staff therefore most likely belongs to the lower voice. Not
  implemented (dynamics are not read into score.json in 3.0); noted for P1.
- Lyrics: dash before the first syllable of a new system may be shown; underscore lines have a minimum length
  and may be hidden when space is short. Consequence: a missing extender is not evidence of a new syllable, and a
  leading '-' at a system start continues the previous system's word - matches the 3.0 fix in `lyrics.py text`
  and `textqa` (a word hyphenated over a system break) found on the Birthday Madrigals run.
- Ties: outside ties end after the accidentals of the outer notes; cross-stave ties across system breaks are
  laid out. tiecheck's arc search already looks past accidentals; no change.
- Code structure: MuseScore's own `vtest/` visual tests compare engraving between builds; our fixture runs (§3)
  play the same role for the rules we depend on.
