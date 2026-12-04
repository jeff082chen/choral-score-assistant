# Translation for understanding meaning, emotion and expression

The purpose is interpretive: singers should know what each phrase says, who is speaking to whom,
what the images and jokes mean, and how the music sets it - so they can colour vowels, shape
phrases and choose dynamics with intent. It is not a singable translation.

## Settle first (ask if not given)

- Target language and variety (default for this user: Traditional Chinese, Taiwan usage).
- Style: literal gloss (word order close to the original, best for understanding each word),
  natural translation (best for overall meaning), or both (natural in the score, literal +
  glossary in the appendix) [default: both].
- Placement: phrase glosses in the score (`overlay.py --translation`), appendix pages in the same
  PDF (`guide.py --append-to`), and/or a separate document to keep and share [default: glosses +
  appendix]. Long notes belong in the appendix, never in the score.

## Research before translating

1. Identify the text: title, poet/source, date, the larger work it comes from (play, cycle,
   liturgy), the speaker and the situation. Composers often cut, reorder or repeat lines - compare
   with the original text and note the changes, because they show the composer's reading.
2. Archaic and period language: look up each word whose meaning has shifted (e.g. Elizabethan
   English), idioms, refrains and nonsense syllables (what "hey nonny no" or "fa la la" are doing).
3. Double meanings, wordplay and conventions of the genre (madrigal conventions, liturgical
   formulas, love-poetry clichés) - translations lose these, so they go into the notes.
4. Existing translations (edition notes, CPDL, LiederNet, programme notes) are useful to check
   meaning; write your own wording rather than copying theirs, and cite what you consulted.

## What goes into the expression notes (per section, with page/bar references)

- **Emotional arc**: where the text turns (tender → teasing, invitation → longing) and where the
  music agrees or contrasts (key change, texture, tempo, dynamics).
- **Word painting** and musical setting: melismas, rising lines, silence, harmony on key words; the
  voice part's specific role (pedal, echo, rhythmic "doo" accompaniment, solo against hum).
- **Practical hints** that follow from the meaning: which word carries the phrase, where not to
  breathe because the sense continues, consonant energy vs legato, vowel colour (bright/dark),
  how a vocalise should feel (playful, swaying, bell-like) when the part has no words.
- Keep notes short and concrete; connect each to bars the singer can find.

## Files and commands

```bash
python3 scripts/lyrics.py text job.json --target zh-TW [--max-words 14]
#  -> work/translation.json  (DRAFT phrases with "anchor", "text", empty "translation"/"note")
python3 scripts/overlay.py job.json OUT.pdf --score work/score.json --parts ... \
        --lyrics lyrics_final.json --translation translation.json
python3 scripts/guide.py job.json translation.json OUT_with_guide.pdf --append-to OUT.pdf [--page-size A4] [--measures a-b]
```

`translation.json`:
```json
{
  "language": "zh-TW",
  "title": "<work> - 歌詞翻譯與表情提示",
  "general_notes": ["how to use these notes", "conventions: literal vs natural"],
  "phrases": [
    {"anchor": "Bass II|13|18#0", "text": "Draw on,", "translation": "來吧，", "note": ""}
  ],
  "sections": [
    {"title": "2. Draw on, sweet night",
     "source": "poet, collection, year - from research",
     "lines": [["original line 1", "translation line 1"], ["original line 2", "translation line 2"]],
     "glossary": [["draw on", "(夜晚)降臨、靠近"]],
     "notes": [{"where": "m. 1-12 (p. 11)", "text": "expression note ..."}]}
  ]
}
```
- `lyrics.py text` cuts phrases only at punctuation and a word count - a draft. Set the phrase boundaries by
  grammar, poetic line and musical phrase (CJK lyrics have no spaces between words; a phrase may cross a
  system or page and may be split between voices); the meaning unit and its anchors are separate things:
  one phrase can be glossed once and its repetitions left alone.
- `same_as`: a phrase that needs no gloss in the score (a vocalise like doo / ba, or a repeat already glossed)
  carries `"same_as": "vocable"` or the anchor of the glossed phrase instead of a `translation`; the gate
  accepts it and overlay draws nothing there.
- `--measures a-b` (guide.py, overlay.py): the lyric lines a one-movement guide must cover; without it every page
  of the inventory with lyrics is expected.
- `phrases` come from `lyrics.py text`; translate only what helps in the score (a vocalise phrase
  usually needs no gloss; skip repeated phrases or gloss them once).
- Anchors are `SID#syllable index`; a gloss starts at that syllable and may run until the next gloss on the
  same staff; it shrinks at most to `style.min_size`, else it is NOT drawn and listed as a layout conflict
  (shorten it or move it to the appendix). Keep in-score glosses short.
- `sections[].lines` hold the whole text once (not per repetition), in the poem's line breaks.

## Copyright

The score is the user's own copy, so glosses inside it are personal study annotations. For
the appendix, check the status of the text per work, edition and jurisdiction (no single cut-off year is valid
everywhere; owning a PDF does not grant redistribution rights). If the text is still protected (modern poets,
recent hymn or pop lyrics), do not write out the full original text and a full translation as a
stand-alone document; keep phrase glosses in the score and paraphrase the meaning in the notes.

## Sources and uncertainty

Record author, original text, date, edition, the source of every background fact and of any existing
translation consulted. Do not invent background, dates or meanings; where a word or allusion has several
plausible readings, give them and say which one the music seems to support. Music analysis (keys, Roman
numerals from music21) is a candidate reading of the reviewed score, not a fact; tie every expression note to
page/bar/voice and separate what is printed (dynamics, tempo) from interpretation.

## v2.2: where the translation goes
- In-score glosses: `overlay.py --glosses inline` (every phrase must fit, else conflict), `fit` (glosses
  without room are listed in the report as `glosses_in_appendix_only`), `appendix` (none in the score). On a
  dense SATBarB page the space under each part's IPA is often one line: `fit` + the appendix is the default
  for choirs.
- Appendix lines may carry three columns `[original, "[IPA]", translation]`; sub-heading rows in the
  translation language are set in the translation font. Write glosses short (≤ 12 CJK characters) - long
  glosses are what got deferred.
- Mark what the composer added or changed against the usual text (e.g. Rutter's "hey nonny no", "'cos the
  sun shines") and translate the print's wording.
