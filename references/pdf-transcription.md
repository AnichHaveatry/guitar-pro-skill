# Transcribing image / PDF scores

Experience notes for turning an image-only or vector PDF score into an IR / `.gp` score without
losing hours to silent errors. Applies to piano / solo / ensemble sheet music. OMR tools (if
available) give a rough first pass at best — treat the transcription as a real transcription that
must be verified, not a conversion.

## Contents

- OMR tools (checked 2026-12)
- Before starting: scope and feasibility
- Structured text format that works
- Independent cross-check
- Pitfalls seen in real scores
- Closing the loop
- Vector-PDF glyph geometry (fontless PDFs)

## OMR tools (checked 2026-12)

- `score-reader` (PyPI, Apache-2.0, GitHub Luckolite/Score-Reader) is the one OMR package found
  that reads guitar **tablature** (6/7-string TAB) as well as staff notation, but its public
  piano-scan benchmark is only ≈ 59% full-pitch F1 (v0.2.5): use it as a rough first draft or
  cross-check, never as the transcription.
- Audiveris and oemer do not recognise tablature; numbered notation (jianpu) has no mature OMR.
- No OMR is bundled with this skill; the visual transcription workflow below is the supported path.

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
4. **Guitar targets: settle the octave before transcribing.** Read the clef (guitar treble = sounds
   an octave below written; “8” above/below changes it). A melody sheet labelled “guitar” may be a
   piano/flute sheet: apply the clef literally, look at the resulting frets, and if the top notes
   need > ~17–20 (or > 24) frets on the top strings, tell the user and choose the octave together
   (e.g. play at written pitch instead of a literal 8va). After the pitches are transcribed, place
   them on strings/frets with `fretboard-fingering.md`.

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

## Vector-PDF glyph geometry (fontless PDFs)

Some score PDFs contain **no fonts at all**: every notehead, text character and symbol is a
filled/stroked path. Verified on a 2-page guitar + 5-page piano pair rendered by a PDFKit/VexFlow
style exporter. Geometry (staff space `S` = staff height / 4; here S = 25 units) is then the only
signal. Useful detectors (op = PDF path operator: `f` filled, `S`/`s`/`B` stroke, `B*` curve):

- **Staves / systems**: 5 long horizontal strokes (> 300 wide, h < 5); group by gaps ≈ S; keep
  groups of exactly 5 lines. Pair treble + bass into a grand staff via the brace (op `f`,
  x0 < 210, w 25–45, h > 250) or by the vertical gap between staves.
- **Bar boundaries**: a bottom-staff barline is a vertical stroke h ≈ 95–112 sitting on the lower
  staff (`y0 ≈ staff.top`, `y1 ≈ staff.bot`) that has a partner tall stroke (h 250–340) at the
  same x. System x0/x1 bound the first/last bar.
- **Pitch from staff position**: `pos = (cy − staff.top) / S`; diatonic index
  `dia = base − round(2·pos)` (octave `dia // 7`, letter `"CDEFGAB"[dia % 7]`), `base = 38` for a
  treble clef (top line F5) and `26` for a bass clef (top line A3). Apply the key signature
  (in key order) unless an explicit accidental sits left of the head. **Clef changes change
  `base`** — detect clef glyphs (below), assign each note the clef in force at its x.

| element | signature (op, size, curve/line counts) |
| --- | --- |
| filled notehead | `f`, nc=8, nl=0, w 1.15–2.1·S, h 0.98–1.22·S |
| hollow notehead | same + inner ellipse 15–30 × 15–24, nc ≥ 6, centred on the head |
| whole note | hollow head whose outer w ≥ 1.7·S |
| stem | vertical stroke w < 5, 45 ≤ h ≤ 270 (`S/s/B/b`); exclude x on a barline; ledger-line chords give long stems (up to ~260) |
| beam | `f`, nl ≥ 3, nc = 0, w > 1.7·S, h < 2.2·S (beam count at stem x via interpolated y) |
| flag | `f`, w 20–34, h 60–80, nc 8–15, nl 2–6; attaches to a stem when \|flag.x0 − stem.x0\| < 10 and y-ranges overlap (± 30) |
| quarter rest | `f`, 24–31 × 66–80, nc 25–35, nl 2–6 |
| eighth rest | `f`, 21–29 × 43–52, nc 14–19, nl = 2 |
| half / whole rest block | 1.0–1.5·S × 0.38–0.68·S, nl ≥ 3 (its y vs the staff tells which) |
| augmentation dot | round, 9.5–14 square. Assign to the nearest chord member to its RIGHT (4 < dx < 75, \|dy\| < 20, nearest member; a member accepts a 2nd dot only at the same y and x-adjacent (+13) → double dot) |
| staccato dot | same round glyph but ABOVE/BELOW a head (\|dx to head centre\| < 16, gap 0–32). Never the same as an augmentation dot |
| accidental | normal-size natural 16×76 (nc 6, nl 6) or natural 11×53 (nc 6, nl 6, **grace-note size**); flat 16×45 (nc 9, nl 3, grace-note size); key-signature flats 22×65 (nc 9, nl 3) repeated at the system start — ignore glyphs with x0 < staff.x0 + 250; sharp (none in the sample score) line-heavy, nl ≥ 8. Bind to the head whose size matches (normal accidental → normal head, grace-size accidental → 23×19 small head), never to the normal note that follows a grace group |
| grace note head | small `f` head 18–27 × 15–23 (nc 8, nl 0) — grouped per bar/staff and placed before the main beat they precede as alphaTab grace beats (`beat.graceType = M.GraceType.BeforeBeat`, GPIF `<GraceNotes>BeforeBeat</GraceNotes>`, no metric time) |
| dynamic letters | `p`: 42–47 × 38–42 nc 33 nl 3; `m`: 41–45 × 25–29 nc 42 nl 9; `f`: 48–54 × 58–64 nc 38 nl 6. Group letters on the same y with gap −30…22 into a word (`mp`, `mf`, `fp`) |
| accent `>` | `f`, 36–50 × 20–30, nc 8, nl ≥ 4. Assign to the **nearest notehead in 2D** (treble chords below the staff get their accent under the chord, i.e. above the bass staff) |
| fermata | `f`, 60–72 × 34–42, 14 ≤ nc ≤ 20 |
| `8` of an 8va line | 26–30 × 37–41, nc 15; the line = thin horizontal segments from the digit rightwards (gaps ≤ 45); range = digit.x1 … last segment end |
| hairpin | two slanted strokes (op `S`), 90–1100 long, 2 ≤ h ≤ 45, identical x0/x1; separation at the left vs right end gives crescendo / decrescendo |
| `Ped.` word + line | word `f`, 60–85 × 38–52, nc ≥ 40; the line = horizontal stroke right after it (w 40–900; may be op `B` or `S`) ending in a vertical tick (h 12–45). A line can exist without the word, a word without room for a line |
| tempo `=` | two stacked line-only atoms 30–36 × 5–8, 8–22 apart; digits w 24–30, h 38–45 to the right; note glyph (w ≈ 26, h ≈ 64) to the left; a small dot after the note glyph → dotted (♩.) |
| bass / treble clef | bass: 34–62 × 55–85, nc 20–34; an inline treble-clef change: 44–56 × 100–150, nc ≥ 35 (system-start treble clefs are multi-atom, not matched by this rule) |

Rules of thumb that prevented wrong data:

- A clef glyph centred within ~90 px left of a barline is a **courtesy clef for the next bar**;
  a clef at x < system.x0 + 140 applies from the system start; otherwise from its own x.
- Chord tones a **second** apart are printed displaced horizontally by about one head width
  (> 36 px). Fixed x-threshold chord grouping splits them: post-merge events that share the
  duration and tick slot (whole notes: the whole bar). Don't raise the global chord threshold —
  dense 16th/32nd runs are closer than 60 px.
- Whole-note chords in 12/8 are printed as **whole head + one dot** (= 5760 ticks = the bar),
  in two displaced x-groups. Dotted-half pairs (2880 + 2880) also fill 12/8.
- Stems/ledger-line chords can be longer than they look; a stem-length cap too small silently
  drops the whole chord (the event then fails the "has a stem or is hollow" test).
- Assert every bar's per-voice tick sum against the bar capacity; count `>= 1` leftover as a
  bug. After the checks above were in place every bar closed with the printed rests — no
  implicit-rest table needed.
- Ties are `B*` arcs: same-pitch arcs = ties, other arcs = slurs; arcs at the system edges are
  ties from/to the previous/next system.
- **Accidentals in the bar**: an accidental normally persists to the barline for that pitch and
  octave. The vector extractor only sees the printed glyphs; after binding the printed accidentals,
  walk each bar/staff in x order and give every later note of the same (letter, octave) the last
  accidental until the barline. (Real example: a `#` on the 3rd eighth of a guitar bar; the 5th and
  7th eighths at the same staff position are still sharp and must not become natural.)
- Grace-note groups: a small accidental (11×53 natural, 16×45 flat) belongs to the small head
  right next to it — binding it to the following normal head shifts that main note by a semitone.
