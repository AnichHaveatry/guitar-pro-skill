# Video / GP8 scrolling-TAB transcription notes

Source type: a screen capture (or photo set) of Guitar Pro 8 playing a score in its horizontal
scroll view: the TAB occupies a strip at the bottom of the frame and scrolls right-to-left under
the video. The rendering is GP8's own (white TAB on dark background, rhythm row below the six
lines, bar numbers above the staff), not a PDF — glyph rules below were checked against a
user-reviewed GP8 re-save of the transcribed score.

## 1. Video → clean TAB strip

1. Probe the video (`ffprobe -show_entries format=duration -show_entries stream=width,height,r_frame_rate`).
   Extract low-fps strips of the TAB band (`ffmpeg -vf "fps=2,crop=W:H:0:Y"`) into a contact sheet to
   see when the TAB appears, whether it scrolls continuously, and where it stops.
2. Scroll offset per frame: crop only the TAB band, convert frames to a white-ink mask
   (`gray − GaussianBlur(gray, σ≈3)`, clipped) and locate the horizontal shift between consecutive
   frames with `cv2.matchTemplate` (template = a central 400 px window of frame *i*, searched in
   frame *i+1*). Reject low-score matches and outliers (median filter the shift sequence), then
   cumulate. Scroll speed usually ramps (slow start, fast middle, stop at the end) and can hold
   at 0 for seconds — do not assume a constant px/s.
3. Mosaic: for every frame paste only its central window (e.g. x=540..740) feathered into the
   canvas at `global_x = shift + local_x`; paste full frames for the static start and end
   viewports. High-pass white ink removes the background footage (a plain min-channel threshold
   drops the thin grey staff lines and barlines).
4. Where cumulative drift ghosts a region (double-pasted digits), read that bar from one single
   frame instead — compute which frame has the bar centred — and patch the canvas with a clean
   copy of a neighbouring repeated group or the frame's ink.
5. Keep single frames for all ambiguous bars: they are sharper than the mosaic. Prominent
   columns are note digits (dark-on-white: black-on-white canvas, threshold `(255-gray)>110`),
   vertical stems and beams in the rhythm row; digit top y ↔ string (centres at 60, 76, 91, 106,
   122, 137 px for a 6-line staff: string 1 = top). A bar's width is proportional to its
   duration: columns divide the bar evenly, and gaps between columns identify note values.

## 2. GP8 scroll-view display conventions (TAB-only view)

- **Bar numbers**: GP8 shows a bar number above every bar when its stylesheet key
  `System/barIndexDrawType` is `0`; `alphaTab`'s `Gp7Exporter` writes `1` (number only at each
  system start). The scrolling view in the video numbers every bar → after compiling, run
  `python -I toolkit/scripts/gp_binary_stylesheet.py out.gp --set System/barIndexDrawType=0 -o out.gp`.
  GP8 picks the key up on open; alphaTab/font previews do not render it, so verify in GP8.
- **Rhythm row** (below the six lines, no noteheads):
  - quarter or longer: bare vertical stem; a dot at the stem foot marks a dotted value;
  - eighth: short flag at the stem bottom; shorter values: 1/2/3 beams for 8th/16th/32nd;
  - **rests are printed in the same row as slanted hooks with a dot**, between the chord columns
    and *not* attached to a stem. Do not read a rest hook as a flag of the previous chord. Common
    pattern: `eighth chord, 16th rest, 16th chord, 16th rest, 16th chord, eighth chord, …`;
    two quarter-rest hooks are two separate quarter rests, not one half rest. Every rest column
    must be entered as an empty beat so the bar totals 3840 ticks.
  - triplet brackets `3` (or `5`) print under the beam group: the bracket's span defines the
    tuplet group. The note before the first bracket can be a plain 16th even right after a dotted
    eighth note (e.g. `half + dotted-eighth slide + 16th + 2×16th-triplet`); put `tuplet:[3,2]`
    only on the beats inside the brackets.
  - repeated-looking runs: check the last group — a 32nd-note run of 7 identical `13-16-15-13`
    groups ended with `13-13-15-13` and only two technique letters.
- **Ties / ghost notes** (parentheses vs circle):
  - `(12)` in parentheses = tied continuation (arc from the origin, or the bend chain); enter as a
    note with `tie: "stop"` and matching string/fret.
  - a fret number **circled** (no tie origin) = ghost note (`ghost: true`); it is the actual
    first note of the phrase, not a tie destination.
- **Bends**:
  - `full` arrow = whole-tone bend: `destination: 100`. `destinationOffset` follows where the
    arrow head / label lands as a % of the note's duration: an arrow rising across almost a
    dotted-half note gives `destinationOffset: 75`, not the canonical 25.
  - bend origin tied forward to a parenthesised same-fret note (tie start on the bend note, tie
    stop on the next): put the Hold bend `{origin:100, middle:100, middleOffset1:50,
    middleOffset2:50, destination:100, destinationOffset:100}` on the tied continuation.
  - when the tie instead arrives INTO the bend note (previous note tied to the bend origin), the
    following same-fret note gets no bend marks — adding a Hold there renders a duplicate "full"
    arrow.
- **H / P letters**: each letter sits above the midpoint of the arc it labels. With a tied
  `(10)` followed by `8-10-8`, the H/P letters belong to `8→10→8` (H on the 8, P on the 10); the
  tied `(10)` is not part of the hopo chain. Similarly in `10-12-10` with H P only two moves are
  marked — match letters to arcs by the letter's x against the arc's midpoint, not against the
  first digit of the group.
- **Slides**:
  - `sl.` with a plain diagonal stroke and no slur arc = shift slide → `slideOut: "shift"`.
    Legato slides (`slideOut: "legato"`) are drawn with a slur arc; the arc is the discriminator.
  - a short diagonal stroke immediately before a fret number (between the previous note and this
    one, e.g. `10-12-10＼ 10`) is a slide-in into the following note: `\` falling into the note
    = `slideIn: "above"`; `/` rising into it = `slideIn: "below"`. It is not a slide-out of the
    previous note.
  - chord slide-out downwards: one short slanted stroke beside each of several chord notes (e.g.
    on strings 3, 4, 5) = `slideOut: "down"` on each of those notes; the chord can be an eighth
    followed by a 16th rest.
- **Dead notes (x) and chord sizes**: count the x glyphs per column by string row (3-string dead
  chords occur, e.g. strings 1-2-3 or 2-3-4, and 3-string ones on 3-4-5). Count the digits of
  every chord on the zoomed crop: a tight `8/8` at the top two lines is a two-note double-stop on
  strings 1-2, not a four-note chord. Dead notes still need a fret number in the IR (`fret: 0`
  with `marks.dead`).
- **Staccato**: small filled dots above the top staff line over a column → `staccato: true` on
  that beat's notes.

## 3. Verification against the source

- Render with `gp_render.mjs` (GP-like pages) or `gp_verify --render` (single SVG) and compare bar counts, note columns
  and technique letters against the strip; the review checklist that matters: per-bar tick sum
  3840, every rest column present, tuplet bracket spans, bend arrow spans, slide type (shift vs
  legato), tie vs ghost parentheses, string numbers of chords/dead notes.
- Electric-guitar RSE tone (program 29 "Overdriven Guitar", soundbank `Overdrive Guitar` /
  `Strat-Guitar` patch) is a sound choice, not transcription data; leave the user to set it or
  set program 29 when the track is clearly overdriven.
