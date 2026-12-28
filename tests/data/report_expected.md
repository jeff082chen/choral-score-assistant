# Run report

- Voices: S, A
- Bars: 5 written, 7 played with repeats
- Tempo: 84 (the first tempo mark); marks at bars [1]
- Fermatas: 1; repeat ends at bars [3]
- Files: 6 MIDI, 0 mp3
- Audio: not made: fluidsynth not found

## How each voice bar was decided

| decision | bars | share |
|---|---|---|
| both engines agree | 3 | 30.0% |
| fixed preference (unchecked) | 2 | 20.0% |
| no reading | 1 | 10.0% |
| bar length rule | 1 | 10.0% |
| one engine only, wrong length | 1 | 10.0% |
| one engine only | 1 | 10.0% |
| doubling rule | 1 | 10.0% |

## Bars to check by ear or eye

- bar 2 S (page 1): prior
- bar 3 S (page 1): prior
- bar 3 A (page 1): missing
- bar 5 S (page 2): single-invalid

## Grace notes

- homr read a grace note at 4 places of the sung staves; the local model (m:2) saw one at 3 and none at 1. 3 were asked in this run; for 1 the answer of an earlier run is used, as the picture and the question are the same. Those that stand are listed in review/ (reason: grace).

## Grace notes nobody confirmed

- No local model was used for these (Ollama is not running, does not have the model, or stopped answering): at 2 places of the sung staves homr read a grace note that is not confirmed. 1 are left out of the audio for that reason; 1 are played, as both engines read one.
- To have them confirmed: install Ollama and the model (openbmb/minicpm-v4.7:35b-a3b-q4_K_M), then run the same command again. The model looks at each place, and a grace note it sees is played.
- bar 2 (page 1, system 1, staff 1): left out
- bar 4 (page 2, system 1, staff 2): played

## Not shown to the local model (no picture of the place could be cut from the page)

- bar 5 (page 2, system 1, staff 2), grace note: no place on the page; it stays as the rules left it

## Systems put together by your answer (the page was read as separate systems there)

- page 2, system 1: 2 systems read as one

## Notes written by hand (from your answers, not read from the page)

- bar 3 (page 1): S

These answers are from before an answer about a note was kept with the voice it names. Each still changes the notes of every voice of its staff, as it did when you gave it. Where you meant one voice only, give the answer again: it takes the place of the earlier one, and changes only the voice you name.

Before, a tie was taken away wherever its note was changed. Now it stays where the changed note still leads to a note of its pitch, for example where both of two tied notes were changed to the same one. Where no tie is printed there, say untie for the first of them.

- bar 3 (page 1), beat 2: S and A

Opening tempo: 84 is assumed (the first tempo mark). If the score prints a tempo at the beginning, give it with --tempo.

More than 15 lines: in all.mid some tracks share a MIDI channel (one timbre, and a note both hold is cut when either ends).

## Voices that hold two notes at once (every voice file should be one line)

The bar is the one in which the two sound together. Look at the bar before it too: a note read too long there sounds on into this one.

- bar 2 (page 1): A

## Bar lengths to check (one wrong length shifts every bar after it)

Where the page shows another length, say it: "bar N is 3 beats long". A beat is a quarter note here, whatever the time signature: a bar of 6/8 is 3 beats long, one of 2/2 is 4. It holds for all staves of the bar.

- bar 4 (page 2): 3 against 4

## Questions (out/questions.md shows each with its system)

Words such as "2nd time only" are asked about in Chinese and Japanese too, but such words are read only where --lang has the language they are printed in (for example --lang eng+chi_tra, --lang eng+jpn).

- page 1: which voice is on staff 2?

## Layout notes

- page 1: two staves without names
- page 1 system 1: staff 2 bar 3: the engines read different lengths
