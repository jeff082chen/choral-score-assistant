# Research log (v2.0, accessed 2026-12-03/04)

"read" = the page was fetched and read for this version; "knowledge" = used from prior knowledge, not re-read.
External code was not copied; external tools are called as separate programs.

| source | version / date | status | used for | licence / notes |
|---|---|---|---|---|
| W3C MusicXML 4.0 reference, `<chord>` https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/chord/ | 4.0 | read | chord tones share the onset of the preceding non-chord note; a chord note may be shorter (per-note duration kept in the model) | W3C CG |
| W3C MusicXML 4.0 `<backup>` …/elements/backup/ | 4.0 | read | voices/staves written sequentially with backup/forward; never across a barline - import goes through music21, which resolves this | W3C CG |
| music21 docs https://music21.org/music21docs/ | 10.5.2 (installed) | knowledge + run | MusicXML parsing (Voices, PartStaff, ties, tuplets, offsets as Fractions), export | BSD |
| Mido https://mido.readthedocs.io/ | installed | knowledge + run | MIDI writing/reading, delta times, ticks_per_beat | MIT |
| Audiveris releases https://github.com/Audiveris/audiveris/releases | 5.11.0 (latest, Jul) | read + installed + run | default OMR; per-page CLI; Ubuntu 24.04 .deb asset | AGPL-3.0 |
| Audiveris limitations …/reference/limitations/ | handbook 5.x | read | opposed stems merging chords, only triplet/6-tuplet, key-signature naturals fixed since 5.8 | |
| Audiveris export …/tutorials/quick/export/ | handbook 5.x | read | MusicXML export is lossy; keep the .omr (regenerates .mxl, not the reverse) | |
| homr https://github.com/liebharc/homr | 0.7.1 (PyPI) | read + installed + run | camera-photo OMR, second opinion; failed on our page (1 of 12 staves) | AGPL-3.0 |
| oemer https://github.com/BreezeWhite/oemer | fork, 168 commits | read | photo OMR, MIT; not run (SATB flattening reported by sheet-music-mcp) | MIT |
| SMT https://github.com/antoniorv6/SMT | SMT / SMT NeXt | read | polyphonic end-to-end model, bekern output, GPU; not integrated | MIT |
| Flat OMR API https://flat.io/developers/docs/api/omr/ | current docs | read | commercial option: 1 credit/page, 50 pages/job, retention 7-30 days - only with user consent | commercial |
| MusicOCR https://github.com/phkoonce/MusicOCR | 13 commits | read | similar pipeline (homr/Audiveris + music21 checks); no licence → not reused | none stated |
| sheet-music-mcp https://github.com/raulkivi/sheet-music-mcp | 132 commits | read | six MCP servers (omr, render, synth, compare…); validates the "health check" idea; local CLIs kept here | MIT |
| Agent Skills specification https://agentskills.io/specification | current | read | frontmatter fields (name = folder, description ≤ 1024, compatibility, metadata), progressive disclosure, one-level references | |
| Skill authoring best practices https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices | current | read | SKILL.md < 500 lines, scripts for deterministic work, feedback loops (validate → fix → repeat), evaluations | |
| MOE 臺灣台語羅馬字拼音方案 (dcll.nttu.edu.tw copy of the 2024 revision; language.moe.gov.tw D004) | 2006, rev. 2024-08-26 | read (search result tables) | Tâi-lô initials/finals → IPA (tailo.py) | public |
| MOE 諸家音標比較表 https://blgjts.moe.edu.tw/tmt/src/upload/file/file_110.pdf | | read (excerpt) | IPA ↔ Tâi-lô ↔ POJ correspondences (poj_to_tailo) | public |
| Gould, *Behind Bars* (2011) | | knowledge | accidental scope (bar, octave), ties over barlines, chord accidental stacking, voices | book - not re-read |
| MuseScore 3.2.3 (Ubuntu package) | 3.2.3 | run | engraving the synthetic fixtures (`mscore3 -o x.pdf x.musicxml`) | GPL-2.0 |
| Poppler pdftoppm/pdftotext/pdfimages | system | run | `-cropbox` rendering, text bbox with `-cropbox`, embedded image ppi | GPL |
| Tesseract 5 + chi_tra/vie | system | run | lyric OCR draft (poor on the photo: typed text needed) | Apache-2.0 |

Not done (say so if asked): MuseScore Studio 4 handbook and source, SMuFL spec, Verovio, MUSCIMA++/DeepScores
datasets, Elaine Gould / Gardner Read re-reading, choral-diction books - no measurements in this version depend
on them. Conflicts noted: MOE table gives o = [ə]; many speakers/teachers use [o]/[ɤ] - kept as a conductor
choice in lyrics-ipa.md.

## v2.2 additions (accessed 2026-12-04)

| source | status | used for |
|---|---|---|
| Marshall, Stuart-Smith, Butt & Dean (2024) "Variation and change over time in British choral singing (1925–2019)", Laboratory Phonology 15(1), doi:10.16995/labphon.10125 | read (abstract via DOAJ) | British choral singing follows a non-regional SSBE-based vowel standard → en-GB sung word list |
| Marshall (2023) "O Lo/r/d, open thou ou/r/ lips: rhoticity in choral singing from Glasgow and Cambridge", ICPhS 2023 | read (abstract/first page) | non-rhotic default; /r/ only before a vowel in English choirs; regional variation noted |
| "English diction: pronunciation shifts in singing" (lecture handout, podbean PDF) | read (excerpt) | closed-o: speech [əʊ] → sung [oʊ] |
| johnrutter.com programme notes and "Birthday Madrigals published" page | read (search result text) | 1995, George Shearing's 75th birthday, OUP 21 Sept 1995; movement list - used in the appendix |
| ffmpeg `loudnorm` filter (EBU R128) | knowledge + run | audio normalisation to −18 LUFS, −1.5 dBTP |
| Shakespeare, *As You Like It* V.iii (song text) | knowledge | glossary (ring time, prime, crownèd); the print's own wording is what is transcribed |

Not done in 2.2 (asked for in the 2.1 review brief, not carried out): reading the MuseScore Studio 4 source or
handbook for its layout/collision rules, SMuFL glyph metrics, Verovio. No 2.2 measurement depends on them;
the placement changes were tuned on the real score and are reported with numbers in tests/REPORT.md.

## v3.0 additions (accessed 2026-12-04)

MuseScore Studio 4 handbook pages and engraving source: see `references/musescore-research.md` for the file list,
hashes and the access status of each (read / source-inspected / run / tested / not accessible). In short: three
handbook pages read; eleven source files and one test file inspected; developer wiki (Architecture overview, Code
structure) and the 4.4 engraving release notes read (rc2); MuseScore Studio 4.4.4 and 4.7.8 run on the four rule
fixtures (rc2, all pass). Audiveris 5.11.0 run on a real 48-page scan (rc2, tests/REPORT.md). Statistics for the
CHECKED level:

| source | status | used for |
|---|---|---|
| hypergeometric distribution, scipy.stats.hypergeom (SciPy, installed) | run | exact one-sided upper bound K_U by test inversion; coverage verified by full enumeration for N < 25 (tests/test_v30_p0.py) |
| Wright (1990)-style finite-population inversion / Buonaccorsi (1987) "A note on confidence intervals for proportions in finite populations", The American Statistician 41(3) | knowledge, not re-read | justification that the test-inversion interval has at least nominal coverage; the enumeration test checks it directly instead of relying on the citation |
