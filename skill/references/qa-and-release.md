# QA and release (3.0)

One policy decides whether an output is formal. It lives in `qa.release_gate` (what must be true of the data)
and `release.Release` (plan, derived quality, publishing, lineage). Every exporter calls the controller;
`check.py status` calls the same preflight. Policy version: `csa-policy/3.0` (recorded in every record).

## 1 What the gate checks, in order

1. **Source kind** (`score.meta.source_kind`: pdf | photo | musicxml | manual; set by the importers or
   `set_source`). Unknown → E_SOURCE_UNKNOWN. The kind - not the presence of notehead boxes - decides which page
   checks apply: pdf / photo need all of the deliverable's checks; musicxml / manual need none (noted).
2. **Scope against the source.** The score's own gap records (E_SCOPE_GAP, E_SCOPE_PART_GAP), then for page
   sources the inventory: complete and viewed at the current images (E_INVENTORY_INCOMPLETE), same source
   (E_INVENTORY_SOURCE), every music page's printed bar count present (E_SCOPE_MEASURES), every part the print
   shows in a system has read notes or rests in each bar (E_SCOPE_PART_MISSING), missing / unreadable pages
   inside the delivered range (E_SCOPE_SOURCE_MISSING), parts the inventory never names (E_SCOPE_UNKNOWN_PART).
3. **Validator** errors that block this deliverable.
4. **Reviews.** Every event of the delivered scope (final) or every required unit (checked: risk + drawn) is
   reviewed for the deliverable's aspects at its current content hash with evidence that still has its recorded
   hash. States: unreviewed / stale / no-evidence / evidence-changed (E_REVIEW_*). MIDI and MusicXML also need
   each transposing / percussion part's playback semantics confirmed (E_REVIEW_PLAYBACK).
5. **Page checks.** Required set = policy for (deliverable, source kind); `job.required_checks` can only add. Each
   report must be at the current content revision and rule version (E_CHECK_STALE), and cover the EXPECTED item
   set derived from the score and the scope (E_CHECK_COVERAGE) - never the report's own idea of its scope; items
   about notes that are not in the score are E_CHECK_MISATTRIBUTED; must-resolve flags need a valid resolution
   (E_CHECK_OPEN); SKIPPED / UNAVAILABLE / ERROR items need a `checked-by-hand` resolution with evidence
   (E_CHECK_UNCHECKED); NOT_APPLICABLE only with a reason the policy accepts (E_CHECK_NA_INVALID).
6. **Text** (text copies, guides): `references/` P0-06 rules in `textqa.py` - expected lyric lines from the source
   inventory (E_LYRICS_MISSING), typed / checked syllables (E_LYRICS_OCR), line review bound to text, hyphens,
   note links and evidence (E_LYRICS_UNREVIEWED), alignment to current notes (E_LYRICS_ALIGNMENT), IPA sourced or
   locked (E_IPA_PENDING), translation phrases covering every line and built from the current text
   (E_TRANSLATION_MISSING / STALE / COVERAGE).
7. **Plan** (release controller): a confirmed, untampered plan containing this kind, parts, bars and level
   (E_PLAN_MISSING / NOT_CONFIRMED / TAMPERED / SCOPE / LAYER_MISSING); inventory unchanged since confirmation
   (E_PLAN_INVENTORY_CHANGED).
8. **Derived quality** (audio from MIDI, a guide appended to a text copy): the source is a committed, current
   release at least as good as what is asked (E_DERIVED_NO_SOURCE / QUALITY / SOURCE_STALE).

## 2 What a review depends on (content hashes)

| aspect | hashed |
|---|---|
| pitch | step, alter, octave, printed accidental, unpitched flag, drum key, clef and key in force, ottava, part / staff, notehead boxes, page image signature |
| rhythm | onset, duration, written type / dots, tuplet, grace, rest, hidden, ties, voice and logical voice, bar length / meter / pickup |
| playback (part) | transposition (chromatic, diatonic), percussion flag, drum keys |
| lyric line | syllable texts, hyphens, note links, partial flag (+ evidence hash) |

Sound settings (program, volume, pan, tempo) need no re-reading of the print: they are in the output's lineage.

## 3 Resolutions

`work/checks/resolutions.json` (schema `csa-resolutions/3`): per check a list of records, each bound to the
item's fingerprint = check, rule version, item identity, kind, observed, expected, box, the content hashes of the
related notes, and the page image. Any change voids it. 2.x key-based records are kept under `_legacy_ignored`
and never honoured.

## 4 Publishing and lineage

`Release.__enter__`: lock (`work/staging/.release.lock`), recover journals of interrupted runs (files moved but
never committed → `.STALE`), sweep the records of these output names (outdated → `.STALE`), and rename any file at
an output name that no committed record holds. `preflight`: the gate above. The exporter writes candidates to
`work/staging/RUN/`, reads them back (MIDI note-by-note, PDF geometry, audio duration, MusicXML re-import) and
reports `verified`. `commit`: all-or-nothing over the batch; files moved to `NAME.ext` / `NAME.CHECKED.ext` /
`NAME.DRAFT.ext`, manifest written, then ONE record appended to `out/releases/index.json` (the commit point).
Older records of the same names are superseded; a failed gate also marks them stale.

Lineage of a record: the score content of its parts and bars (reviews included), hashes of job.json, inventory,
plan, check reports, resolutions, sample plan / results (checked), lyrics / translation (text), the source file,
the exporter options, the policy version. `release.py status` recomputes it: CURRENT, STALE (with the changed
inputs), MISSING, SUPERSEDED, DRAFT; formal-looking files without a record are UNCOMMITTED. A derived record's
lineage is its source record and file hashes - it goes stale with its source.

## 5 Known limits

The gate checks that reviews and checks exist, are current and cover the scope; it cannot check that a
reviewer looked carefully. File hashes are cached per (path, mtime, size) within one process. The lock is a
file: a crashed process leaves it, and the message says so.
