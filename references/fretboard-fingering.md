# Fretboard fingering — where the notes sit on the guitar

Choosing `string`/`fret` is a decision separate from the music: the same notes can be played in
many places on the neck. Pick by **fingering shape** — which strings the fingers hold at which
frets — and let the numeric position follow. A **faithful transcription** only chooses positions
(pitch, rhythm, voices and marks stay as in the source — no added techniques). An **arrangement**
keeps the source material too: no added flourishes by default; octave changes only when the range
does not fit (whole piece first, then the coherent phrase around residual notes) and techniques
only when the user asks (see `arranging-rules.md`). This file
covers both: `string` is the IR string number, 1 = highest (E4), 6 = lowest (E2).

## Contents

- Pitch → candidate positions and fret limits
- First: read the source clef — it decides the octave of the whole fretboard
- Shape first, position second
- Method A — one fingering shape (position box) for a single-note melody
- Method B — chord-shape (grip) fingering
- Style changes the fingering
- Checking a fingering

## Pitch → candidate positions and fret limits

Open-string MIDI numbers in standard tuning: string 6 = E2 40, 5 = A2 45, 4 = D3 50, 3 = G3 55,
2 = B3 59, 1 = E4 64. For any pitch `fret = midi − tuning[string]`; keep `0 ≤ fret ≤ fretCount`
and check `midi == tuning[nStrings − string] + fret + capo`. (GPIF `<String>` is 0-based from the
lowest string; the IR `string` is 1 = highest.)

Fret limits (the single definition used across this skill): most guitars have 21–22 frets; 24-fret
necks exist on some rock/metal instruments — never place a note above the instrument's `fretCount`,
and when the instrument is unknown prefer staying within 22. Ordinary playing stays at frets
≤ ~15–17; frets above ~17 are a last resort; flag anything above ~19 in the preview; anything
above `fretCount` is unplayable.

## First: read the source clef — it decides the octave of the whole fretboard

- Guitar notation convention: written an octave **above** sounding (a plain treble staff with a
  guitar part sounds 12 semitones lower than the written notes).
- A treble clef with a small **8 above** means “sounds an octave higher” (+12); with **8 below**,
  −12. Check what that does to the frets before transcribing a melody sheet.
- Melody sheets labelled “guitar” are sometimes really piano/flute/other sheets. Apply the clef
  literally to get the sounding range; if that needs frets above ~17–20 (or above `fretCount`) on
  the top strings, the sheet cannot be played at that octave on the instrument.
  Example: a melody written D4–A5 under a treble‑8va clef sounds D5–A6 → the top note A6 needs
  fret 29 on string 1 and most notes sit at frets 10–29 on one string only.
- In that case **stop and tell the user** for a transcription (give the options: play at written
  pitch D4–A5 → 10th-position box, frets 10–17; or an octave lower → open-position shapes). Never
  silently transpose a transcription. In an arrangement, follow the octave policy in
  `arranging-rules.md` (whole-piece octave shift first, then the coherent phrase around any
  residual out-of-range notes) and state the shifts.
- Writing the choice into a GP file: sounding pitch is the IR `midi`. A guitar track exported by
  alphaTab has display transposition −1 octave (`<Transpose><Octave>-1</Octave>`) so the staff
  shows sounding+12. To display the notes exactly as a plain (non-guitar) treble staff would —
  e.g. sounding = written — set `<Transpose><Octave>0</Octave>` and rewrite every note's
  `TransposedPitch` to equal `ConcertPitch`, and do not add the `<Ottavia>8va</Ottavia>` clef.

## Shape first, position second

Pick by fingering shape — which strings the fingers hold at which frets — and let the numeric
position follow. A shape that repeats across a phrase (a scale box with the same fret on adjacent
strings, a chord grip) is worth more than a smaller position shift; the position box below is only
the name for the frets one shape covers.

## Method A — one fingering shape (position box) for a single-note melody

A left-hand position is the index-finger fret `p`; the hand covers frets `p … p+4` on 3–4
adjacent strings. Open strings cost nothing — the left hand does not move.

1. Find the box that covers the melody’s range with the fewest shifts. For a written-pitch melody
   D4–A5 the answer is the **10th-position box on strings 1–4 (frets 10–15)** plus the open 1st
   string for E4; only A5 stretches to fret 17:
   | pitch | string/fret | | pitch | string/fret |
   | --- | --- | --- | --- | --- |
   | D4 (62) | 4 / 12 | | D5 (74) | 1 / 10 |
   | E4 (64) | 1 / 0 (open) | | E5 (76) | 1 / 12 |
   | F4 (65) | 3 / 10 | | F5 (77) | 1 / 13 |
   | F#4 (66) | 3 / 11 | | F#5 (78) | 1 / 14 |
   | G4 (67) | 3 / 12 | | G5 (79) | 1 / 15 |
   | A4 (69) | 2 / 10 | | A5 (81) | 1 / 17 |
   | B4 (71) | 2 / 12 | | | |
   | C5 (72) | 2 / 13 | | | |
2. Why this shape works: every fretted note is inside one 4-fret window, and repeated figures
   land on the same fret of adjacent strings (`A4 2/10` ↔ `D5 1/10`, `B4 2/12` ↔ `E5 1/12`,
   `G4 3/12` ↔ `B4 2/12`) — the cross-picking patterns guitarists already know. E4 is the free
   open 1st string; it rings while the hand stays at fret 10.
3. Alternatives: 5th position (`A4 1/5`, `B4 1/7`, `E4 1/0`, `G4 2/8`, `F#4 2/7`, `F4 2/6`,
   `D4 3/7`) works for lines built on A4/B4/G4/E4 but jumps up to frets 10–15 for D5/E5/F#5/G5.
   Prefer whichever needs fewer position shifts and string jumps at tempo. A small DP over
   (string, fret, position) with costs `|Δp|` for shifts, a per-fret height cost and a small
   string-crossing cost finds a good map automatically; give open strings zero shift cost.
4. Check the result bar by bar: fret range per bar, string order of consecutive notes (a jump
   across two or more strings mid-phrase is usually a sign the DP chose a bad alternative),
   fret > 17 outliers.

## Method B — chord-shape (grip) fingering

When the texture is chordal or arpeggiated (fingerstyle, strumming, comping), the left hand
holds one **chord grip** per chord change and the melody/inner notes are picked out of that grip:

- Think in CAGED shapes: the five open shapes C–A–G–E–D, and the same shapes moved up the neck as
  barre chords (e.g. A-shape minor at fret 5 = Dm, E-shape major at fret 3 = G). Each grip fixes
  finger positions over a 3–4 fret window on particular strings.
- The chord symbol printed over the bar tells the grip (e.g. `F`, `G7/F`, `Em7`, `Am`, `Am/G`).
  Keep melody notes on the strings/frets of that grip; notes outside the chord are reached with a
  spare finger without changing position.
- Bass notes: open strings or the root on strings 4–6 (the root of the grip); let them ring
  (`letRing`) in fingerstyle.
- Only when the task is an *arrangement* may you fill in missing chord tones/bass from the grip.
  In a faithful transcription, the grip only chooses finger positions for the notes that exist.

## Style changes the fingering

| Style | Typical placement |
| --- | --- |
| Fingerstyle solo (acoustic / nylon) | melody strings 1–3, bass 4–6, inner tones 2–4 within a chord grip, `letRing`; capo / open tuning used to get open strings and low frets |
| Flatpick lead (clean / overdriven / distortion) | single-note lines in one pentatonic/scale box (e.g. minor-pentatonic box at fret 12 = strings 1–4 frets 12–15), same fret on adjacent strings, legato runs where same-string |
| Strumming | full chord grips only, brush down/up |
| Classical | open position and fixed positions (2, 3, 5, 7, 9, 12); no bends; position set by the phrase |

Published tabs show the same pattern: an easy fingerstyle arrangement of a pop melody uses capo 1
with chord symbols (`F`, `G7/F`, `Em7`, `Am`, `Am/G`), melody on strings 1–3 at frets 0–8 and bass
on strings 4–6; a solo arrangement in an open tuning (e.g. strings 1=C, 2=A, 6=D) puts the melody
on strings 2–3 at frets 5–9 over bass notes on string 6 at frets 7–8. Both keep the fretting hand
in a small window and reuse one shape per chord/passage.

## Checking a fingering

- Every note: `midi == tuning[nStrings − string] + fret + capo` (`gp_compile` / `gp_verify`
  enforce this).
- Hand span per beat ≤ 4 frets (5 only for rolled/arpeggiated chords); open strings are exempt.
- Ordinary playing stays at frets ≤ ~15–17; frets above ~17 are a last resort; flag anything above
  ~19 in the preview; anything above the instrument's `fretCount` is unplayable (see the single
  fret-limit definition at the top).
- Position shifts between consecutive beats ≤ 5 frets, and fewer is better.
- Render the TAB preview (`gp_verify --render`) and read the fret numbers of each bar; compare
  against the intended shape map — do not ship a map you have not looked at.
