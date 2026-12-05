# Divisi inside one vocal part (3.0.1)

A written choral part (S, A, T, B) often divides for a few bars into two or more sub-parts (S1 / S2). The
practice files must give every singer their own line. Without that, an "S focus" file plays both notes and the
second sopranos learn nothing from it. This file covers how to recognise divisi on the page, how to record it, and
how each output treats it. `scripts/divisi.py` implements the split, and `midi.py build --divisi` uses it.

## How the print shows it

Two engraving forms are used, and a section can switch between them from bar to bar. Engravers choose a shared stem
while the sub-parts move together and separate stems where they are independent (Steinberg forum, choral publishing
and engraving users citing Gould, *Behind Bars*; Dorico users describe the same three cases: unison, divisi
with identical rhythm, divisi with different rhythms).

| form | what you see | sub-part assignment |
|---|---|---|
| shared stem | one stem, 2+ heads (a chord, often seconds with offset heads) | top head = part 1, bottom head = last part |
| own stems | two rhythms on one staff, stems up and down (one may rest) | stem-up voice = part 1, stem-down voice = part 2, **by voice, not by pitch** |
| temporary staff | an extra staff for a few bars, or two staves bracketed under one part name | the upper staff = part 1 |
| unison | one head on one stem in a bar that is otherwise divided; or two stems on one head | everyone (both sub-parts) |

Further rules:

- **Crossed parts.** Under own stems, a crossing (part 2 written above part 1) stays on its voice. Singers follow
  the stem direction of their part even when the other part is higher. Engravers and singers say this explicitly,
  and LilyPond's choral templates likewise direct "the stems, ties, slurs, etc., of the higher part" up.
  `divisi.py` reports crossings so they can be checked on the page.
- **Rests of an inactive voice.** These are often omitted, so a missing voice is not a rest. If the other voice has
  nothing printed at that moment, the line is sung in unison. If it has a printed rest, that sub-part is silent.
- **Labels.** Markings are `div.` (divide) and `unis.` / `unison` / `tutti` (rejoin); some editions use `a 2`
  or `1.` / `2.`. Verdi uses `metà` (half) and `soli quattro soprani`. German late-Romantic scores use
  `die eine Hälfte / die andere Hälfte` (Wikipedia, *Divisi*). Many choral editions print no marking at all:
  the chord itself is the instruction. The second real score of rc3 is one of them, with divisi in all four parts
  and no `div.`.
- **Three heads with two sub-parts.** If a chord has three heads but the part only divides in two, the print does
  not say who doubles the middle note. Treat it as a three-way divisi (SSA, TTB...) and ask the user. The
  `--divisi-n 3` option makes three sub-parts. `divisi.py` reports the bar rather than guessing.
- **Lyrics.** One lyric line under a shared-stem chord belongs to every sub-part. With own stems, the convention is
  lyrics above the staff for the upper part and below for the lower part (LilyPond choral docs: "one above and one
  below the music staff if this contains the music for two parts"). A single line usually belongs to the voice
  whose rhythm it fits; the other voice often sings a vocalise ("Woo") printed as its own line. Record which voice
  each lyric line follows in the inventory.
- **Dynamics.** When two parts share a staff and their dynamics differ, the dynamics are placed above and below the
  staff (MuseScore's *Essential Dictionary of Music Notation*). A dynamic under a divided staff most likely belongs
  to the lower part (see also `musescore-research.md`).

## Workflow

**Stage 1 (inventory).**
- For each part, set `divisi: true` and add a risk listing the bars and the form, for example "S/A divisi chords
  bars 40-43", "B own stems 3-7, upper sings the text, lower sings Woo".
- Read every system at full size. Small chord heads and second clusters are easy to miss on the overview: the first
  report on the second real score listed only the bass divisi, and the user caught the rest.
- `plan.py questions` asks `divisi`:
  - `split`: every divided part gets sub-part practice files.
  - `split:S,A`: only those parts get them.
  - `written`: one line per written part.
- Also ask about three-note chords in a two-way divisi.

**Stage 2.**
- `score.json` keeps the part as written. A chord stays one event, and own-stem passages are voices 1 and 2.
- The review sheets must show each sub-part's notes, and a missed lower head is a missing note like any other.
- `divisi.py report work/score.json --parts S,A,T,B` lists, per part, the divided bars, the form, crossings, chords
  with more heads than sub-parts, and ties cut by the split. Compare the list with the inventory risks.
- **Labels (names PDF).** Every head is named.
  - Shared stems: one column, highest on top.
  - Own stems: upper-voice names above the staff, lower-voice names below, in the second colour (`overlay.py`).
- **MIDI / audio.**
  - `midi.py build ... --divisi "S,A,T,B"`. The confirmed plan's `divisi` answer is used when the flag is absent.
  - The output has one lane per sub-part (`S 1`, `S 2`), and `--each` / `--each-minus` write `S 1 focus.mid`,
    `S 2 focus.mid`, `S 1 minus.mid` and so on.
  - Unison bars sound in both lanes. In the full mix a unison is two lanes on one pitch, as it is in the choir.
  - The release gate runs on the written score. The files are read back against the split score, and
    `divisi.coverage` independently checks that every written note sounds in at least one sub-part and that no
    sub-part adds a note.
- **Lyric lines (text PDF, 3.0.0).** A lower voice that has its own printed line is its own lyric line: bind it
  listing the lower voice's events (a second line id on the same staff and system); the text check then does
  not report those events as unlisted under the upper line. Where one printed line is sung by both voices of the
  staff, keep one line and mark it with `lyrics.py mark job.json SID --shared-voices 2 --evidence ...` - the other
  voice's notes then count as covered, while a note that appears later in that voice is still reported. A staff on which the part only rests in a system needs no line there (`textqa.py`).
- **Sub-part assignment (3.0.1).** A voice id keeps ONE sub-part across the piece (the staff's ids in order: 1 -> S 1,
  2 -> S 2). Per span of a bar: *divided* (both voices sound: each on its line), *one rests* (the other voice prints a
  rest: that sub-part rests - 3.0.0 gave it the singing voice's notes when its whole bar was rests), *unison* (one
  voice, the staff's first: single notes to everyone, chords split top / bottom), *uncertain* (a voice alone while the
  other voice prints nothing, or a bar written only in a later voice). Engravers often drop the rests of an inactive
  voice, but a dropped rest and a unison look the same, so the user decides: `--divisi-uncertain unison | rest` or job
  `playback.divisi_uncertain`; until then `divisi.py report` lists the spans and the MIDI release is blocked.
  `divisi.verify_lanes` re-derives every sub-part from the written score separately from the splitter and compares
  pitches, onsets, durations and rests per sub-part, a rest sounding with a note on one line, ties without a
  same-pitch continuation, and written ties cut although both notes sit on one line.
- **MusicXML.** Exported as written (one part, chords and voices), since that is what the print shows; the split
  exists only for playback.

## Sources

- Steinberg forum, "OT question about singers" (engravers and choral singers on shared vs split stems, stems by
  voice):
  https://forums.steinberg.net/t/ot-question-about-singers/668128
- Steinberg forum, "Smart choral divisi" (unison / same-rhythm divisi / different-rhythm divisi):
  https://forums.steinberg.net/t/smart-choral-divisi/1016097
- LilyPond Notation Reference, Vocal music: choral (stem directions of two parts on one staff, lyric placement,
  temporary divisi):
  https://lilypond.org/doc/v2.24/Documentation/notation/choral
- LilyPond snippet, "Using a bracket to clarify divisi":
  https://lilypond.org/doc/v2.25/Documentation/snippets/vocal-music-_002d-using-a-bracket-to-clarify-divisi.ca.html
- Wikipedia, *Divisi* (div. / unis., Verdi's metà, German "die eine Hälfte"):
  https://en.wikipedia.org/wiki/Divisi
- Teoria, *Divisi* (half the section takes the higher note, half the lower):
  https://www.teoria.com/en/reference/d/divisi.php
- MuseScore, *Essential Dictionary of Music Notation* (shared staff: dynamics above and below, accidentals per
  part, rests offset):
  https://musescore.org/sites/musescore.org/files/2022-02/EssentialDictionaryOfMusicNotation_0.pdf
- MusicXML 4.0 `<staff-divide>` (the arrows that mark a split / rejoin):
  https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/staff-divide/

The forum sources are practitioners' reports, not a standard. Where they disagree (stems by voice vs. by pitch for
crossed parts), the rule here follows the stems as printed, because that is what the singer reads. The rule is
checked against the page in the review.
