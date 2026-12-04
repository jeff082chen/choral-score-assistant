# OMR engines: choice, installation, measured behaviour, failure modes

Contents: 1 comparison · 2 install · 3 what Audiveris got wrong on a real phone-photo score · 4 adapter notes

## 1 Comparison (checked 2026-12, see sources.md)

| engine | licence | input | output | notes |
|---|---|---|---|---|
| **Audiveris 5.11** (default) | AGPL-3.0 | PDF/images, 300 dpi+ | MusicXML (.mxl) + `.omr` symbol graph | multi-staff, piano, voices, lyrics OCR (needs tesseract languages); triplets/6-tuplets only; documented limitations page; MusicXML export is lossy - keep the `.omr` |
| homr 0.7 | AGPL-3.0 | camera photos, PDF | MusicXML | transformer per staff; neglects dynamics, articulation, double accidentals; on our photo page it returned 1 staff of 12 (not usable here) |
| oemer | MIT | phone photos | MusicXML | flattens SATB into one part (per sheet-music-mcp docs); not tested here |
| SMT / SMT NeXt | MIT | system/page images | bekern tokens | research model (GrandStaff piano), GPU, no MusicXML - not integrated |
| Flat OMR API | commercial | PDF/images | MusicXML/MIDI | 1 credit/page; uploads the score to a third party - only with the user's explicit consent |
Related projects read, not reused: MusicOCR (homr/Audiveris + MuseScore + music21 checks, no licence stated),
sheet-music-mcp (MIT, six MCP servers wrapping oemer/Audiveris) - their ideas (validation, health check) are
covered by validate.py and doctor.py; this skill keeps local CLIs instead of a service.

## 2 Install

- Audiveris: release installers on GitHub (`Audiveris-<ver>-ubuntu24.04-x86_64.deb`, Windows .msi, macOS .dmg).
  The Linux .deb bundles its Java runtime; `dpkg -i` may report a failed post-install script in containers
  while `/opt/audiveris/bin/Audiveris -batch ...` works. Lyric OCR needs `TESSDATA_PREFIX` pointing at a
  tessdata folder (omr.py sets it). CLI: `Audiveris -batch -export -save -output DIR -- image.png`.
- homr: `pip install "homr[cpu]"` in a venv; first run downloads ~130 MB of models from GitHub releases.
  `CSA_HOMR=/path/to/homr` tells omr.py where it is.
- No network/installer: use the CV route (detect.py) for labels and rhythm.py for MIDI.

## 3 Measured on a real score (10 pages, phone photos, SATB + piano, see the test report)

- All 10 pages processed one by one (one call for all pages crashed on one page and exported nothing).
- 2 of 10 pages came back with a broken part structure (7 parts; one page split into two "movements" with a
  1-part piece) → rejected by `omr.py import`, reported as missing.
- Tenor treble8 clef not recognised on most pages ("no recognized header clef") → octave error unless fixed.
- Pitches on the hand-checked bars: bass 38/38, piano chord tones 12/12 correct.
- Rhythm: augmentation dots missed (dotted eighth read as eighth), one 8th rest missed in the piano → wrong
  onsets for the rest of the bar; validate.py flagged every one of these bars (E_MEASURE_UNDER/OVER).
- A tie written as start+start (E_TIE_DANGLING). Metronome marks not read (set_tempo).
- No lyrics read on photo pages; 94% of notes linked to a notehead box (86% by onset, the rest by in-bar order where
  the engine's onset was wrong; one page with many piano chords 66%).

## 4 Adapter notes (omr.py)

- `run` writes `work/omr/<engine>/p-NNN/` and `status.json`; `--force` re-runs; failures exit 1.
- `import` needs the part layout (`"S,A,T,B,Pno:2"`); a page whose staves do not match is not imported.
  Pages with hidden empty staves need their own import with their own layout and then a manual merge.
- Linking: Audiveris head `pitch` (0 = middle line, + downwards) → staff position; slot `time-offset`
  (whole notes) → onset; matched to the MusicXML notes by part/staff/measure/onset/position.
- A second engine is a second opinion only where the first is flagged; agreement is not proof.

## 5 Phone photos (v2.1, procedure - not automated in omr.py)

- Run the engine on the straightened page images (`work/rect/p-NNN.png` from staves.py), not on the photo:
  on the warped photos pitches drifted a step at the page edges; on the rectified pages they did not. Map the
  notehead boxes back with `common.rect_to_orig`.
- When the engine splits one system into two (it did on 2 of 10 pages), run it on the upper and lower half of
  the rectified page separately and merge the two `.omr` results system by system before `import`.
- After import, `check.py run` + `check.py sweep` before any delivery (references/review.md §1b): on this
  test the imported reading still lacked 3 displaced chord notes, had 1 chord two steps off and 12 tie errors
  after the validator passed.

## v2.2: what the real-score run taught
- Run pages one at a time; a parallel Audiveris run crashed on one page (FileSystemAlreadyExistsException):
  `--retries`.
- Record `source_layout` (systems and bars per page): it rejected a rectified variant that lost a bar.
- Link parts by the logical id in the .omr, never by staff order: a page without the double bass shifted every
  part by one staff. Drop empty cautionary stacks (they shifted bar numbers).
- A staff the engine missed comes back as whole rests: `import` reports it as a `part_gap` (page, system);
  enter the bars, `omr.py fill-layout` builds the staff layout from staves.py so labels/checks/sweep reach the
  notes, then `resolve_scope_gap` with evidence.
