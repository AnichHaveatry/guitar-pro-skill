# Arranging rules — making a score playable on guitar

Practical checklist for rewriting IR (Workflow E). Apply with judgment: keep the musical intent
(melody, bass line, harmony, rhythm) while making the part physically playable.

## Range and tuning

- Standard tuning sounding range: E2 (open 6th string) to ~E6 (24th fret, 1st string). Notes below E2
  need drop tuning / 7-string, an octave shift, or rewriting the bass line. Notes above ~E6 are
  usually unplayable; drop an octave.
- Keep the given `tuning`; if a piece sits in D or drop-D, lower `tuning[0]` to 38 and keep the rest.
- `capo` raises every pitch; remember sounding MIDI = `tuning[nStrings - string] + fret + capo`.

## Left hand

- At most one note per string at a time; at most `tuning.length` sounding notes per beat.
- Chord span: frets within a 4–5 fret window for fretted chords; wider only when open strings fill
  the gap (`0` plus 5–7 is fine; `2` plus `9` is not).
- Prefer open-position and common shapes: E/A/D/G/C major & minor, power chords (root + fifth, root on
  string 6/5/4), barre shapes. Use `letRing` on arpeggiated / fingerstyle patterns.
- Position continuity: keep consecutive notes within the same 4-fret hand position where possible;
  treat shifting > 5 frets between consecutive beats as a cost, and avoid it at fast tempi unless
  there is a rest or the shift happens during a sustained note.

## Right hand and texture

- Melody: strings 1–3, frets 0–15 preferred. Bass: strings 5–6. Inner voices: strings 3–4.
- Dense piano / organ / ensemble textures: keep the top melody, the bass root (on beat 1 and any
  harmonic change), and 1–3 chord tones; drop doubled octaves and ornament notes first.
- Arpeggiated accompaniment: spread chord tones across beats, bass first, use `letRing`.
- Strummed chords: 3–6 strings, `brush: "down"` on strong beats, `brush: "up"` on weaker ones;
  optionally `arpeggio: "down"` (or `"up"`) for rolled chords.
- Melodic runs on one string: mark `hopo` (`start`/`both` on every origin note) for hammer-ons and
  pull-offs when the legato version is idiomatic; otherwise leave plain notes.

## Technique choices

- Bends fit strings 1–3 and frets 5–17 (thicker strings resist); full-tone bends are easier on the
  1st/2nd/3rd strings than the 6th. Release bends need a following tied beat with the release curve.
- Slides (`slideOut: "shift"` or `"legato"`) for shifts along one string by 1–5 frets.
- Palm mute for low riff notes; let ring for open/arpeggiated passages; natural harmonics at frets
  12/7/5/4/9 on open strings; artificial harmonics with `fret: 12` on fretted notes.
- Vibrato on sustained melody notes; grace notes sparingly before important melody notes.
- Dead notes replace unpitched percussive events; do not try to pitch them.

## Mapping notes to string/fret (automatic check)

For every note verify `midi == tuning[nStrings - string] + fret + capo` (add `capo`). Pick the
string/fret that minimizes hand movement from the previous beat, preferring lower frets and open
strings, then check the chord span and simultaneous-note count rules above.

## Review loop

1. Rewrite the IR bars.
2. `gp_compile` must report `PASS` (this also proves midi/string/fret consistency and bar lengths).
3. `gp_verify --render preview.svg` — inspect the preview; check string jumps, chord shapes, fret
   numbers > 19, and accidental (out-of-scale) notes.
4. Summarize for the user what was simplified or transposed (octave shifts, dropped inner voices,
   chord substitutions, added techniques) so the arrangement decisions are transparent.
