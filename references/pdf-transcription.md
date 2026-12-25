# Transcribing image / PDF scores

Experience notes for turning an image-only or vector PDF score into an IR / `.gp` score without
losing hours to silent errors. Applies to piano / solo / ensemble sheet music. OMR tools (if
available) give a rough first pass at best — treat the transcription as a real transcription that
must be verified, not a conversion.

## Before starting: scope and feasibility

1. Check the source: page count, image resolution, bars per page, staves per system, whether it
   is image-only, key/time/tempo, repeats/endings, tuplets, ornaments.
2. Decide the target(s) and say so up front:
   - a faithful score (notation as printed) and/or an arrangement (e.g. solo guitar);
   - which instrument representation will be used (see `gpif-quirks.md` for non-stringed piano
     tracks — GP piano tracks need the right staff tunings or playback breaks);
   - what cannot be verified locally (e.g. playback inside Guitar Pro) — ask the user to play-test
     a small sample early, before doing the whole piece.
3. Pick a representation that keeps the data cheap to edit: structured text first (one line per
   bar), then a parser to JSON, then the GP builder. Never hand-edit generated binary/XML.

## Structured text format that works

One line per bar, right hand (top staff) before `|`, left hand (bottom staff) after, notes as
`<name><octave>@<duration-code>`, chords with `+`, ties/slurs noted in the header comment:

```
57: E5@h E5@e F5@e | C3+G3@h B2@q
```

Duration codes: `q` quarter, `e` eighth, `s` 16th, `de` dotted eighth, `ds` 16th that completes a
dotted-eighth pair, `h` half, `dh` dotted half, `dq` dotted quarter, `te` triplet eighth (tuplet
3:2), `w` whole, `r@…` rest. Keep the code table in one place in the parser.

Parsing rules that caught mistakes:

- Parse each bar to a tick total and **assert it equals the bar capacity** (e.g. 3/4 = 2880 ticks
  with quarter = 960). Every rhythm misread (missing dot, extra/missing rest, double-dotted note)
  shows up as a tick mismatch immediately.
- A 3-note double-beamed group in 3/4 is normally an eighth-note triplet (1 beat, tuplet 3:2),
  not three 16ths or three eighths.
- Watch the source for notes that are printed in another octave (8va / 15ma, ottava brackets):
  transpose only the bracketed notes and record the shift.
- Record key changes per bar (`key: "C"` until the first sharp/flat section, `"D"` etc.) and
  modify `key` per bar rather than globally.

## Independent cross-check

- If any automated pitch extraction is available (OMR, line/head detection heuristics, a rough
  note list), compare its pitch multiset per bar against the transcription and print the
  mismatches. Most mismatches are extraction noise (beam fragments, accidentals, ledger lines),
  but real transcription errors (wrong octave, wrong note on a crowded chord) hide in the list —
  inspect each flagged bar against the PDF.
- **Magnified bar crops**: render the source at 600 dpi and crop suspect bars (one crop per bar,
  full height of the system) and look at them before changing a note. Do this for every bar that
  is flagged, and for dense bars (16th runs, triplets, chords) at least once.
- Re-run the cross-check after fixes until remaining diffs are known noise.

## Pitfalls seen in real scores

- Printed bars that are short of a beat (e.g. 2.5 beats printed in 3/4): add an eighth rest to
  complete the bar and note it in the report.
- Missing augmentation dots on a half note vs dotted half: the tick assertion + chord tone
  consistency reveals which one the bar needs.
- Dotted-half vs half chords in the LH, and LH dyads written with a single stem (two noteheads):
  read both noteheads, not only the top one.
- Notes above/below the staff with ledger lines: count ledger lines from the staff, re-check with
  a crop; don't trust the first guess on octave numbers.
- Same rhythm pattern repeating for bars: verify the first two occurrences against the PDF, then
  spot-check later ones (copy patterns only after the pattern's tick count is confirmed).

## Closing the loop

1. Build the score (IR → `gp_compile`, or the alphaTab-model builder for non-stringed/piano
   tracks) and run `gp_verify` (structure + expected-IR diff where applicable).
2. Render the score to pages and compare visually against the PDF page by page (use enough
   resolution to read fret numbers/notes; look at every page, not just the first).
3. Report: output paths, bar/event/note counts, warnings (and why harmless), preview paths,
   transcription decisions (short bars completed, octave shifts), and anything not verified
   locally (e.g. playback in Guitar Pro — ask the user to confirm).
