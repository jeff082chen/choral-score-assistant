# MIDI: time model, options, verification, limits

## Time model

score.json events (part, staff, voice, measure, onset, duration as fractions) → playback order (repeats,
voltas) → absolute quarter positions → ticks = round(position × 960) from the ABSOLUTE position (no drift).
960 PPQ represents duplets/triplets/quintuplets/septuplets down to 64ths exactly; other tuplets are rounded and
reported. Chord tones start together; ties are merged into one note (a partial chord tie keeps only that note
sounding); tempo marks become a tempo map (referent aware: ♩. = 60 → 90 quarters/min); `--tempo-scale`
multiplies every tempo (keeps the proportions); `--tempo` replaces the map by one tempo.

## Options (midi.py build)

`--keep "S,A,T,B"` exact part ids or names (ambiguous → error) · `--program "B=choir,Pno=piano"` (GM number or
alias; default from the part: its MusicXML program / `set_part`, else the instrument table in music.py for
accompaniment parts, else piano - 3.0.1: sung parts play as piano unless a program is given here, in job `playback.programs` or by `set_part`; `--program "S=choir"` brings back choir aahs) · `--each-minus DIR` (2.3: one minus-one mix per sung part: that part at
volume 0, everything else incl. accompaniment at full volume) · `--focus B --others-volume 40` (0 = mute) · `--pan "S=30,B=90"` · `--measures 10-24` (practice
section) · `--count-in 4` (clicks on GM drums) · `--order "0-7,0-3,8-20"` (explicit playback order; required
for D.C./D.S./Coda) · `--each DIR` (one focus mix per part) · `--split-voices` (one channel per voice) ·
`--draft` (NAME.DRAFT.mid when a gate fails; `--allow-invalid` is an old alias) · `--release checked`
(review of risk bars + a random sample, `NAME.CHECKED.mid`; references/review.md §6).

## Verification

After writing, the file is re-read with mido and compared with the expected notes: every expected note_on at
its tick and channel, identical sounding spans per (channel, pitch). Any mismatch → exit 1.
`tests/midi_vs_truth.py TRUTH.musicxml OUT.mid` compares against an independent music21 reading.

## Limits (say so when relevant)

- One channel per part by default: if two voices of a part hold the same pitch at once (unison), MIDI cannot
  keep two notes; the later one is re-attacked and the overlap is reported. `--split-voices` avoids it.
- 15 melodic channels: at most 15 parts (or voices with --split-voices).
- Practice MIDI is metronomic: no fermata, rubato, breath, pedal or articulation interpretation (fermatas and
  ritardandi are not applied; mention it).
- MIDI is not singing: rendering to audio (fluidsynth + a GM soundfont, `fluidsynth -ni sf2 file.mid -F out.wav`)
  gives instrument sounds such as "Choir Aahs", not words.

## v2.2
- Grace notes sound on the beat: each min(1/8 quarter, main/(2(n+1))) long, the main note starts after them;
  playcheck.py states the same rule independently, so the strict compare covers them.
- Printed swing (`job.playback.swing: "dotted8"`, with `swing_source` naming where it is printed) turns every
  dotted-eighth + sixteenth pair of a voice-beat into 2/3 + 1/3.
- Tempo: the score's metronome mark is not read by OMR - pass `--tempo` from the print and say so.
- Audio (`midi.py audio`): fluidsynth → WAV → ffmpeg with EBU R128 loudness normalisation (−18 LUFS, −1.5 dBTP;
  `CSA_NO_LOUDNORM=1` to skip). Focus mixes at others-volume 40 were ~6 dB quieter than the full mix before.

## 2.3: accompaniment
- Transposing instruments play written + `part.transpose.chromatic`; percussion parts play on the GM drum channel
  (10) with each note's drum key; several percussion parts share that channel (one volume, centre pan).
- The drum channel is read back and compared like the others (2.2 ignored it), the count-in clicks included;
  playcheck.py restates the transposition and drum-key rules independently.
- Not interpreted: sustain pedal, arpeggio signs, tremolo beams (played as written note values), simile / repeat
  slashes ("as before" bars must be entered), harmonics and other playing techniques.
