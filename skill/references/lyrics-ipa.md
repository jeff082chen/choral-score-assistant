# Lyrics and IPA

Contents: 0 the pronunciation line · 1 getting the syllables · 2 pronunciation sources · 3 language conventions · 4 Taiwanese (Tâi-lô) ·
5 provenance and review

## 0 The pronunciation line (3.0.0)

- **Printed or user-given romanisations are kept as they are.** A romanisation line in the score (Tâi-lô under
  the hanzi, pinyin, a transliteration) or one the user supplies is stored verbatim in the syllable field `roman`
  and is never "corrected", re-spelled or replaced unless the user asks for it. Apparent typos are reported, not
  fixed (厝, tenor bar 25: "lâng" printed under 連, where every other part has "liâm" - kept as printed, reported).
- **The default pronunciation line is an English-reader respelling** (`phonetics.py --pron respell`, the
  default; scripts/respell.py): "tee(n) gkah' dtay" for thinn kah tē. Most choir singers do not read IPA. The
  respelling is derived from the checked IPA, so IPA stays the source of truth and its status/provenance
  apply; `--pron ipa` prints IPA instead (when the user or the conductor asks for IPA).
- Key (also written into the guide's general notes): bp / dt / gk = unaspirated p / t / k (Taiwanese and
  Mandarin contrast them with aspirated p / t / k, which English initial p t k already are); (n) = nasal
  vowel; ' = short checked syllable (-h, glottal stop); tones are not marked - the melody carries pitch.
- English lyrics get no respelling line (`pron` = ''); vocables printed in capitals ("Woo", "Doo Wah", "Ah")
  are vocables, not romanised words (`_is_vocable_word`), and get no respelling either.
- Footnotes for a pronunciation that has no room in the score say "Pron. m.N part text (respelling)"; with
  `--pron ipa` they say "IPA ...". The final-PDF review accepts both.

## 1 Getting the syllables

Order of preference: MusicXML lyrics of the same edition → PDF text layer (vector PDFs, `--source pdftext`) →
OCR (scans/photos: a draft only) → text typed from the print / given by the user.
- `lyrics.py detect` finds the text lines under each staff (green boxes on the sheets), OCRs them, and aligns
  syllables to the notes with an order-preserving DP (melisma notes get no syllable; unaligned syllables are
  flagged). A missing verse line is an error, never a silent fallback.
- `lyrics.py set SID "text" --by-notes [--band k]`: verified text placed on the notes in order; `_` marks a
  note that continues the previous syllable (melisma); hyphens join syllables of one word (`lov- _ ers` too);
  notes tied from the previous note are skipped without a `_` (v2.2; `--keep-ties` for the old rule); a line
  that does not cover every untied note is refused (`--partial` to allow); grace notes count as notes and
  usually carry the syllable of their main note. `--band` picks the printed line; bands thinner than 0.8 staff
  spaces (note heads under the staff) are not text lines. `--field roman` adds a printed romanisation.
- Typing aid that worked on a 90-line SATBarB score: a crop per system with the untied-note index printed
  above every note of every part, then one line per staff typed from the print and checked by count.
- One lyric line per voice: `--voice` (score route). Different parts may split words differently: handle each.
- Divisi with different words (rc4, 厝 Bass 2 "Woo" under Bass 1's text): give the lower voice its own line
  `PART|PAGE|sN|v2` (`lyrics.py detect --voice 2 --verse 2`), then the text gate does not report its notes as
  missing from the upper line. When both voices sing the SAME words from one printed line, mark the line with
  `lyrics.py mark ... --shared-voices 2`; a note added later is still reported.
- A staff on which a part only rests in a system expects no lyric line there, even when the inventory saw text
  near it (another part's words) - the layout's bars decide (rc4, P1-02 of the real run).
- Keep apostrophes, hyphens, diacritics, CJK; text hyphen ≠ syllable hyphen.

## 2 Pronunciation sources (first that exists wins; record which)

1. the edition's own guide or a printed pronunciation/romanisation line (e.g. Tâi-lô under the hanzi)
2. the user's / conductor's norm (a diction sheet)
3. research: diction references for the language and style, dictionaries with the right variety
4. espeak-ng / G2P drafts - spoken, not sung pronunciation; status "draft", must be reviewed
Each syllable keeps `ipa_src`, `ipa_status` (locked | sourced | draft | pending), `ipa_lang`. Hand-checked values
are "locked" and never overwritten without `--overwrite`. A word whose IPA cannot be split to its printed
syllables stays "pending" on every syllable and phonetics.py exits 1.

## 3 Conventions per language (starting points - confirm per piece and conductor)

- English: decide rhotic or not; sung diphthongs held on the first vowel; weak forms less reduced than in speech.
  British choral default (sources.md v2.2): SSBE-based, non-rhotic (/r/ only before a vowel), GOAT sung [oʊ]
  (speech [əʊ]), final -y [ɪ], "the" before a vowel [ðɪ] (phonetics.py applies this for --lang en-*),
  archaic -èd as printed (crown-ed = 2 syllables). Keep the word list in work/ with an `_about` note of norm
  and sources; the conductor's diction sheet overrides it.
- Latin: Italianate (Roman) vs Germanic - c/g before e/i, ti + vowel, gn, h (mihi/nihil).
- German: final devoicing, ich/ach-Laut, glottal onsets, -er as [ɐ] or r, vowel length.
- French (sung): mute e as [ə] by style, liaisons, nasal vowels, no stress shift.
- Italian: open/closed e/o from a dictionary, doubled consonants, gli [ʎ].
- Mandarin: pinyin → IPA tables; tones follow the melody in singing; erhua by style.
Phonemic vs phonetic: the line under the lyrics is a sung phonemic transcription; diction hints (vowel
modification, consonant timing, liaison) go into notes, not into the IPA.

## 4 Taiwanese (Tâi-lô, POJ) - tailo.py

Rule source: MOE 臺灣台語羅馬字拼音方案 (2006, rev. 2024) initial/final IPA table.
p ph b m t th n l k kh g ng h ts tsh s j → p pʰ b m t tʰ n l k kʰ g ŋ h ts tsʰ s dz ; vowels a i u e oo→ɔ o→ə
(o before m/ng/p/k → ɔ); -nn = nasal vowels; codas m n ng p t k h → m n ŋ p̚ t̚ k̚ ʔ; syllabic m/ng (m̩, ŋ̍).
Not applied (choices for the conductor): palatalisation of ts/tsh/s/j before i ([tɕ tɕʰ ɕ dʑ]), accent
variants of o, tone sandhi. Tones are off by default (the melody carries pitch); `--tones citation` appends
citation tones only. POJ input: `--romanization poj` (o͘, ch/chh, ⁿ, oa/oe converted).

## 5 Review

`lyrics.py sheets` shows text (blue = aligned, red = not), romanisation (green), IPA (purple) and syllable
numbers on the original crop. Check syllable count and alignment for every line; OCR text is never final.
