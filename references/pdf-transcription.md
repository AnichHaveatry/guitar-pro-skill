# PDF / image score transcription

Use the deterministic tools first. Rewrite a parser only after `probe` proves that the source needs a
new extractor. Two automatic paths share the same commands and model contract: **SMuFL text-layer
PDFs** (music-font text, e.g. MuseScore 3.x exports) and **fontless vector PDFs** (single-staff,
two-staff or multi-staff ensemble systems; staves per system are detected once per document and
braces group staves into parts). Both produce a draft model that can be built into a non-stringed
single- or multi-track `.gp`. Scanned pages use the optional Audiveris draft path or the visual
workflow below.

## Contents

- Pipeline and gates
- Diagnostics and review tools
- Gate 0 — scope and a real-player probe
- Gate 1 — choose the source path
- SMuFL text-layer path: coverage and limits
- Fontless-vector path: automatic repairs and limits
- Gate 2 — close the model before building
- Faithful-reading rules
- Gate 3 — independent acceptance
- Rule and sample library
- Parallel review and context budget
- OMR draft path (Audiveris MusicXML)
- Scanned-image fallback (incl. Percussion staves in scanned systems)

## Pipeline and gates

Create the job copy of the toolkit once (`python -I <skill>/scripts/job_copy.py <job>` →
`<job>/toolkit/`) and run everything from `<job>`: the commands below are relative to `<job>`.
Keep generated data in the job directory; do not paste full atom/model JSON into the conversation.
Editing rules for the job copy and its wrap-up change note are in `SKILL.md` ("Work on a job copy
of the toolkit"). The final `.gp` is written next to the source PDF and named after it
(`<source-stem>.gp`; `SKILL.md` → "Where the generated score goes") — `out.gp` below stands for
that path, and drafts/previews stay in the job directory.

```powershell
# 1. Classify the source and calibrate staves, systems and bar boundaries.
python -I toolkit/scripts/pdf_transcribe.py probe score.pdf --out work/probe

# 2. Extract atoms, notes, accidentals, ties and supported marks.
python -I toolkit/scripts/pdf_transcribe.py extract score.pdf --out work/transcription --tempo 120

# 3. Re-run the model gate after every model or rule edit.
python -I toolkit/scripts/pdf_transcribe.py audit work/transcription/score.json

# 4. Build only after audit has zero tick errors.
node toolkit/scripts/gp_from_pdf_model.mjs work/transcription/score.json -o out.gp
node toolkit/scripts/gp_verify.mjs out.gp

# 5. Independently compare both staves and all supported marks with the GPIF.
python -I toolkit/scripts/pdf_gp_audit.py out.gp work/transcription/score.json --out work/gp-audit.json

# 6. Render the result; alphaTab output is a preview, not a Guitar Pro acceptance test.
node toolkit/scripts/gp_render.mjs out.gp -o work/preview/page --dpi 150

# 7. Inspect only flagged source systems, or a small initial sample.
python -I toolkit/scripts/pdf_transcribe.py overlay work/transcription/score.json --out work/overlays --page 0 --system 0
python -I toolkit/scripts/pdf_transcribe.py overlay work/transcription/score.json --out work/overlays --bars 8-10 --scale 2
```

`extract` writes:

| File | Role |
| --- | --- |
| `probe.json` | Source kind and detected geometry when probing |
| `atoms/page-*.json` | Cached vector atoms; inputs for deterministic re-runs and rule evidence |
| `score.json` | `guitar-pro-pdf-score/1`; the only score-building input |
| `audit.json` | Tick errors and review warnings |
| `proposals.json` | Unclassified normalized glyph clusters with source coordinates |

The model contract is in `references/pdf-model-schema.md`.

## Diagnostics and review tools

All commands are relative to the job directory (`python -I toolkit/scripts/pdf_transcribe.py …`):

- `events <model> [--bars 1-4,7] [--staff treble] [--voice N] [--format text|json|csv] [--out FILE]`
  prints a per-event table with decoded note names/MIDI, durations, ticks, x and lyrics — use it
  instead of loading `score.json` into the conversation. `--bars` works on `crop` and `overlay` too.
- `raw <pdf> --out work/raw.json [--page N] [--staves-per-system N]` exports uncropped parser events
  before trimming, voice splitting and rest padding: SMuFL systems carry raw head/stem/beam/rest
  events and warnings; fontless bars carry detected atoms/heads/stems before pitch resolution.
- `crop <model> --out work/crops [--pdf FILE] [--scale 3] [--bars 8-9]` renders one high-resolution
  PNG per bar using the model's page/system geometry (all staves of the system included).
- `overlay <model> --out work/overlays [--pdf FILE] [--page N] [--system N] [--bars …] [--scale S]`
  draws bar numbers, note names (colour per voice), rest and dynamic labels on every staff of the
  system. Re-run it after editing the model to review the change immediately.

`events`/`crop`/`overlay` read a model; for fontless multi-staff sources pass `--staves-per-system`
to `probe`/`extract`/`raw`/`crop` when auto-detection is ambiguous.

### Gate 0 — scope and a real-player probe

State the source kind, page/bar estimate, faithful-vs-arrangement target, and what cannot be verified
locally. Settle clef/octave and instrument choices before transcribing. For a published or
well-known piece, run a quick web search for its standard score layout before deriving texture
decisions from pixels: which hand or voice carries each line, cross-staff beaming, voice
distribution, repeats and common edition variants. That tells you what the extracted voices and
marks ought to look like (for example whether a triplet accompaniment belongs to the right or left
hand), so the model is checked against a known answer instead of explored blind. The printed PDF
remains the source of truth wherever the two disagree. For a piano target in an
unverified environment, build the bundled probe and ask for an early Guitar Pro play-test in **both
RSE and MIDI**, before spending hours on the full score:

```powershell
node toolkit/scripts/gp_from_pdf_model.mjs toolkit/examples/pdf_score_example.json -o work/gp-probe.gp
python -I toolkit/scripts/pdf_gp_audit.py work/gp-probe.gp toolkit/examples/pdf_score_example.json
```

The probe covers grand-staff notes, a tie, dynamics, hairpin, ottava, arpeggio and sustain pedal.
Local PASS does not prove Guitar Pro playback.

### Gate 1 — choose the source path

- `smufl-text-pdf` (every page has a SMuFL music-font text layer): `extract` reads glyph codes and
  vector geometry (`toolkit/scripts/pdfscore/smufl.py`); continue automatically. Mixed documents fall back to
  the other paths.
- `fontless-vector`: continue automatically when staves/systems are detected. One to six staves per
  system are grouped into systems document-wide (not per page), so short pages and multi-staff
  ensemble scores do not collapse to two-staff pairs; braces at the left edge group staves into
  parts (`meta.parts`). Supply `--parts-json` to name parts, set `program`/`transposition` or merge
  groups the brace heuristic misses.
- `scanned-image`: use the optional OMR draft path below plus visual review. OMR supplies a noisy
  draft, never the unverified answer. The one surveyed TAB-capable OMR package had only about 59%
  full-pitch F1 on a public piano-scan benchmark; Audiveris and oemer do not recognise TAB.
- `text-or-mixed-pdf` (not SMuFL) or missing staves: stop the automatic build. Prefer MusicXML when
  available, otherwise use a targeted extractor or the visual workflow.

### SMuFL text-layer path: coverage and limits

Read automatically: noteheads (incl. grace heads), rests, stems/beams/flags → durations; dots;
tuplets (bracket, beam group, or inferred from the meter); ties and slurs from vector curves;
accidentals from key signature and per-bar state; clefs, keys, time signatures; dynamics `ppp`–`fff`,
hairpins, ottavas, arpeggios, pedals, fermatas, tempo and text marks; note articulations `staccato`
and `accent` (`normal`/`heavy`/`tenuto`); `master` repeat start/end, alternate endings, double bars
and fermatas. Same-staff overlapping voices split automatically into two voices (`voices[staff]`)
when stem up/down plus flexible rests/whole notes balance both sums to the meter; mark entries and
ties/slurs carry the voice index.

Limits — read the extractor `warnings` first; each is a review item, not a success:

- Only a two-way split is attempted automatically, and only within one staff. Bars whose voices
  cross staves, or whose overlap does not balance exactly, fall back to dropping shorter events
  (overfull) or padding rests (underfull) with a warning per bar — check dense two-voice bars in the
  source and complete `voices[staff]` from review.
- A pedal span with no release hook is held to the end of its system (warning), and pedal lines or
  glyphs are assigned to the system whose bottom staff is directly above them; tempo words and
  metronome marks belong to the system vertically nearest them (a system-start tempo word over bar 8
  is not attached to bar 7).
- Grace beats consume 0 ticks; small rests are ignored; supported dynamics stop at `ppp`–`fff`.
  Articulations other than staccato/accent/tenuto and other unsupported marks go to
  `unsupported_marks`.
- Unmatched augmentation dots, stems without noteheads, unresolved arcs (including curves whose two
  ends land in different voices, skipped as unsupported) and endings without a number label are
  counted in warnings. A mid-bar clef change keeps one clef per bar (`midbar_clefs`); a mid-system
  key change is kept with a warning.
- `master` is filled automatically here; spot-check repeats and endings against the source when they
  matter.

### Fontless-vector path: automatic repairs and limits

- Staves per system are detected document-wide: the gap pattern between consecutive staves picks the
  most likely staff count `k` (2–6), and every page reuses that count so a short page or a 4-staff
  ensemble page is not mis-paired. `--staves-per-system N` overrides it. Braces (tall narrow curves
  at the system's left edge) group staves into parts: a braced pair becomes one Piano-style part,
  unbraced staves become separate parts. Names/programs/transpositions are not inferred — edit
  `meta.parts` or pass `--parts-json`.
- Staff-line candidates are horizontal stroke atoms wider than 12 % of the page width and 15 % of the
  widest stroke. A final system holding a single bar can be much shorter than the others (its staff
  lines ~17 % of the page width, ~19 % of the widest system): with wider thresholds that system is
  dropped whole, so `probe`/`extract` report one bar fewer and ties into the last bar dangle. Check
  the printed bar count against the model; the width limits only filter junk horizontals and leave
  the five-line grouping unchanged.
- Rests with augmentation dots are matched to the rest glyph (one or two dots) like notehead dots.
- Clefs (`treble`, `bass`, `alto`, `tenor`), key signatures, note pitch lookup, marks, ties/slurs and
  pedals operate per staff from the system's staff boxes; dynamics/hairpins between staves attach to
  the nearest staff above/below. Pedal markers on multi-part systems carry a `staff` target.
- Cue-size clefs (0.8× the normal clef) at courtesy positions and mid-bar clef changes carry their
  own rules: `outline.clef.treble.small` (nc 26, nl 0, 2.05×5.69 space) and `outline.clef.bass.small`
  (nc 18, nl 1, 1.69×2.78 space). Without them the staff keeps the previous clef and every pitch
  after the change is wrong (a bass staff still read in treble, or the reverse). A courtesy clef
  printed just left of a barline belongs to the next bar: the per-bar clef window keeps a clef whose
  right edge (`xx`) reaches `staff.x0 - 1.5` spaces, while the glyph `x` (left edge) still decides
  which notes it applies to. Verify cue-clef positions by re-reading the clef at the first note of
  the affected bars.
- Current limits: only single-voice bars are extracted; overlapping voices on one staff are reported
  by the tick audit (draft failures are expected and must be fixed in the model or split by hand);
  fontless slur/tie/section detection remains limited (the 4-staff ensemble fixture still has tick
  errors and warnings to review before building). Never treat a fontless extraction as accepted until
  `audit`, `gp_verify` and `pdf_gp_audit` pass.
- Durations come from beams and flags: single-hook flag (`flag`) = eighth, double-hook flag
  (`flag_sixteenth`) = sixteenth. A chord's stem direction is the side away from the chord centre of
  gravity, decided after all heads are attached (an offset second's lower head must not flip it).
  Some renderers draw an unbeamed note's flag as a detached glyph with the same shape as a rest: a
  rest-shaped glyph whose vertical span contains the free end of an unbeamed stem at the same x is
  taken as that stem's flag (eighth/16th by the matched rest label), not as a rest.
- A dot beside a note on a line is shifted up to half a space into the adjacent space; dots are
  matched within 0.62 staff space of a chord head.
- A shorter first bar that both staves fill exactly becomes a pickup bar with its fraction meter
  (480 ticks → `1/8`) and a warning. The pickup is model bar 1; many scores print the first full
  bar as 1, so check printed measure numbers after a pickup.
- Gap notes: ledger notes that sit in the gap between the staves (closer to the other staff) are
  filed under the wrong staff by the y-midpoint test. When one staff is short and the other overfull
  and exactly one move of one to four gap-note events closes both meters, the move is made
  (`staff_reassigned_from`, warning) and the pitch is re-derived in the destination clef. Check
  those bars on the overlay; an ambiguous case is left unchanged and fails the tick audit. A moved
  note whose printed accidental is re-derived from the key signature alone needs a pitch check.
- Tuplet digits: a printed `3` is attached to the single best group of three consecutive 16th notes
  on one staff (nearest horizontally, then to the staff centre). Other tuplet ratios are not inferred.
  An outline renderer draws the triplet `3` at nc 27 (0.92×1.30 space, `outline.tuplet.three`),
  taller than its bar-number digits (0.82×1.16 space at the staff's left edge). When the digit is
  not classified the group stays unchained and the bar fails the tick audit (one 16th too long, e.g.
  4080 vs 3840 ticks); the tick error is the symptom, the missing rule the cause.
- Ties and slurs: each arc tip is matched to a notehead in the same system. First by the head band
  (notehead vertical span ±0.5 space, widened once to ±1.05 space; cost = horizontal offset +
  4 × vertical miss, so an overlapping chord member's band does not steal a tie arc). Slur tips
  float above or below the staff instead of touching the head, so a tip that misses the band is
  matched by x (±2.6 spaces) to the top note of the stack under it (arc above) or the bottom note
  (arc below), within 6.5 spaces on that side. Long phrase slurs over a run of notes put their tips
  2–2.5 spaces outside the first/last head, and arcs drawn over a bass staff while it is in a treble
  clef sit 5–5.5 spaces above the head: narrower limits leave many one-ended slurs and mis-pair a
  phrase slur ending a system with a same-pitch note starting the next system as a false tie. With
  both ends resolved: same staff, same pitch and consecutive events (no rest and no same-pitch note
  between them on that staff's timeline — other voices of a merged bar do not break it) is a tie;
  anything else is a slur. A curve broken by a system break arrives as two half-arcs — outgoing at
  the right system edge, incoming within ~9 spaces of the next system's left edge — and they are
  paired (same-pitch consecutive → tie, else one slur from the outgoing note to the incoming one);
  an unpaired half falls back to the same-pitch note in the next/previous bar. That fallback turns a
  phrase slur ending a system into a tie whenever the next system's first note has the same pitch —
  cross-check every tie that spans a system break against the source. Widened x limits also let a
  tie's continuation arc (the second half of a tied chord's arc on the final chord) resolve as a
  slur from a note to itself (same bar, same x): drop such self-slurs in the job model. Curves with
  one resolved end and no next/previous system become a one-ended slur; with no end at all they go
  to `unresolved_arcs` with a reason. Slur entries carry
  resolved endpoints (`from_*`/`to_*`), are built into the GP legato chain and compared by the audit.
  A tie into a chord member is one entry per pitch; a tied chord draws one arc per pitch (above the
  top and below the bottom notehead) and the resolver can drop one of them silently — compare the
  `B*` arc atoms against `ties` (same-pitch head pair on both ends) and add missed ties to the model.
  **Cross-staff ties**: GP ties only join notes on the same staff. When a curve carries a note
  across staves (the continuation is printed on the other staff, e.g. a bass voice's last note
  written in the treble region of the next bar), transcribe the continuation on the staff of the
  origin note and join the pair there — never leave it as an isolated note on the other staff.
- Dynamics `mp`/`mf`: the `m` glyph left of `p`/`f` is paired by top edge or vertical centre, so an
  italic `f` that rises above the `m` still yields `mf` rather than `f`. A `pp` drawn as two
  separate `p` glyphs on one baseline ~1–2 spaces apart is paired into one `pp` mark (a single `pp`
  glyph keeps its own rule).
- Hairpin wedges: a pair of thin slanted strokes with the same x-extent and opposite tilt is one
  wedge (`cresc` when it opens left to right), attributed to the system above/below the staff gap
  with 6 spaces above and 7 below — low ledger notes push wedges under a bass staff up to ~6
  spaces down. A wedge pushed further than that by a dense low passage (e.g. ~10 spaces below the
  bass staff) falls into the next system's "above" window and is attributed to the wrong system/bar;
  check every extracted wedge's bar against the source overlay and correct it in the model. A wedge
  drawn as a filled solid triangle (no separate strokes) is not detected by this stroke-pair test at
  all: read them off the overlay where the dynamics change and add the `hairpins` entries in the job
  model.
- Printed expression words (`cresc.`, `dim.`, performance sentences) on fontless pages are letter
  outlines: the automatic path cannot read them. Enter them from the rendered page as `free_text`
  beats (schema `free_text`; mirror any `cresc.`/`dim.` dashed lines into `dims` and any wedge into
  `hairpins`).
- Accents (`accent` label, filled `>` wedge) and staccato dots (`staccato_dot` label, a small dot
  that is not the augmentation `dot` signature) are attached to the chord they are centred on
  (within 0.7 space horizontally, above the top or below the bottom notehead) and set on every
  note of that event.
- `cresc.` / `dim.` word lines: any dashed line with hairline period 10–20 spaces and no arrowheads
  becomes `dims` entries covering every beat of **both staves** framed between the leftmost word
  letter and the right end of the dashed line (the same range rule as the sustain pedal, see the
  faithful-reading rules). Vector atoms cannot read the word, so the entries are always
  `type: decresc`, `text: dim.`; when the printed word is `cresc.`, flip `type` to `cresc`. A dashed
  ottava line (8va/8vb with its `8`/`8va` label) also matches this pattern and is then reported as a
  `dim.` range on both staves: check every automatic `dims` entry against the source and clear the
  ones that belong to ottavas.
- Key-signature window: the reader collects sharp/flat glyphs within 12 spaces right of the staff
  start. A six-flat signature ends ~10 spaces out (the 6th flat at about +10.05 spaces), so a
  10-space window cut it off and read G♭ major as 5 flats (every C natural again); widen rather than
  patch bars when the last accidental of a dense signature is missing. On a system whose first note
  carries an accidental printed just after the key signature, that accidental can be counted as one
  more key glyph (wrong key, swallowed accidental). Check the first accidental of each system; a job
  wrapper can narrow the window for that engraving. When a system's key signature differs from its
  neighbours or the piece's key, count the sharp/flat glyphs right of the clef on the rendered
  system crop (a 2-sharp D major signature can come out as 3) and correct that system's bars in the
  model.
- Mid-system key change: a new key signature can be reprinted inside a system after a double
  barline (e.g. 3 flats → 6 flats at the start of a new section that shares a system with the end
  of the previous one). The system-start reader only sees the first signature, so the first bars of
  the new section keep the old key while the next system reads the new one. The reader runs the
  same sharp/flat cluster test for every later bar of the system against that bar's own box and
  switches the key from the bar holding a ≥ 2-accidental cluster onward (warning `mid-system key
  signature change to N accidentals`); those glyphs are also removed from the accidental
  candidates. Spot-check the first bar after a mid-system reprint against the printed signature.
- Dashed ottava lines down to about 2.5 spaces are detected. When an 8va bracket spans a system
  break or several bars, its automatic range can stop early (later bars uncovered) or attach its `8`
  to the other staff as `8vb`: compare each bracket's staff, direction and covered notes with the
  source and rebuild the entry in the job model. A bare arpeggio squiggle with no
  arrowhead is rolled low-to-high (`direction: up`) with a warning — confirm descending rolls.
- Pedals: a horizontal line below the staff with no `Ped.` text and no pedal already open is not a
  pedal (warning only), so stray rules do not invent pedal spans.
- Tempo: the digit reader is a width/counter heuristic. Outline glyphs can turn `3`/`4`/`5` into
  `0` or drop them (e.g. `115` → `110`, `134` → `100`). Compare `tempo` with the printed marks on
  the overlay and correct the model before building; do not trust a plausible-looking BPM. Bar
  membership and beat position are unreliable too: measure the dark glyph runs in a strip above
  the treble top line per bar (their x-extents against the bar's event x positions) to confirm the
  bar, the bpm and a mid-bar `ratio` (a mark printed over beat 3 of 4/4 → `0.5`).
- Barlines: some profiles draw a barline as stacked pieces (one vertical per staff) and long note
  stems cross a staff plus the gap. Group the thin verticals into x columns (≈1 space tolerance)
  and keep a column only when its pieces chain into a span covering the whole system (first staff
  top line to last staff bottom line, pieces ≤ 0.5 space apart); stems never reach both ends. A
  right staff edge that runs on past a final barline (courtesy key signature) is not a bar
  boundary — insert the edge only when the leftover stretch is wide (≥ 12 % of the system width).
- Stem ownership: a long ledger-line note (bass octave far below the staff, high run above the
  next staff) puts a stem end outside the system. Assign a stem to the system whose staff span the
  stem interval (both ends + head) overlaps most, not by testing the two endpoints.
- Renderer outline deviation: a profile's glyphs can differ from `glyph-rules.json` by 0.01–0.5
  space (PDFKit: sixteenth rest 1.48 wide, triplet digit 0.99, italic f 2.14, mp's p 1.86). When a
  whole class of marks is missed (dynamics, rests, tuplet digits) measure the actual glyph and
  widen the rule bounds rather than patching bars by hand, and record the evidence in the rule.
  A clef rule whose bounds also catch a sub-path of another clef (the detached inner curl of a
  treble clef, nc 20, 1.39×2.39 space) overrides the right clef — bound rules by the complete
  glyph outline.
- Job-side edits the fontless path leaves open: split two-voice bars into `voices[staff]`; put
  printed expression words (`cresc.`, `dim.`) into `free_text` beats and recompute `dims` direction
  (automatic marks are always `decresc`); judge graphic marks without a detector (fall-offs, thick
  tremolo slashes, X noteheads on a pitched staff) from rendered crops and record what was dropped;
  re-check pedal/dim tick positions in split-voice bars (the automatic anchor walks the merged
  voice order, so a pedal can start at 0.25 or a whole pedal can vanish).
- `master` repeats, endings, fermatas and `directions` are not detected on this path.

### TAB technique marks on fontless vector pages

Band-score TAB staves carry no text layer: technique marks are small glyphs and line strokes
classified by outline signature `(op, nc, nl, width, height)` and read against that band's own
staff lines (`row = round((cy - top) / space)`, string = row + 1 from the top line). Keep mark
detection in a job-side pass over the same atoms that produced the notes (one mark record per
mark in PDF coordinates with page and band) and attach marks to beats in a second pass; verify
one rendered crop per mark type before trusting a signature and widen the whole class when a
glyph variant is missed instead of editing bars. Every printed column is its own note: a
digit-less stem column (same x as a tied companion, no digit) is a **tie continuation**
(`inherited`), never extra time to merge into the previous note.

- **P.M.**: glyphs `P . M .` below the staff. A dashed line from the label spans right (often
  ending in a tick): mute every attacked beat from the label to the line end; a label without a
  line mutes the beat above it. Some pages print one P.M. per note. The dots share the P's
  baseline (`BOTY`), which can sit ~3 pt lower than the P's own bottom — a tight tolerance drops
  every label. The `P` of the band above leaks into the next band's "above staff" zone unless it is
  rejected by the following `. M` on the same baseline. A P.M. line can run the width of the whole
  system (~800 pt at band-score engraving width): do not cap line length at a few hundred points.
- **let ring**: italic letters + dashed line with an end tick; the text can sit inside the staff
  just above the bottom line. Applies to every note between text start and line end.
- **Vibrato**: runs of small wave glyphs above the staff; the run's left end marks the note.
- **Hammer-on / pull-off**: capital `H` / `P` above an arc. Arcs can sit ~2.4 spaces above the top
  line — a window that stops one space above the staff loses them. One arc can carry several
  letters (e.g. H then P over a three-note figure): split it into adjacent beat pairs by whichever
  pair's midpoint is nearest each letter.
- **Slides**: `sl.` over an arc, or short wedge strokes between the two frets — with or without
  the `sl.` text. Chord slides draw one stroke per sliding string (vertically near that string's
  line; strokes can be 2.5–3 spaces wide and nearly flat). A wedge running off the last note past
  the barline is a slide out. `sl.` letter outlines and digit outlines can collide, so confirm a
  slide label by the arc or stroke next to it.
  - **Steep slide-in / slide-out strokes**: short steep line glyphs beside a digit (roughly
    5–12 pt wide, 4.5–11 pt tall; a plain stroke, no curves) are slide marks, not slurs. The
    sign of `(x1 − x0) * (y1 − y0)` gives the direction: same sign → slide **out** (falling
    right = `OutDown`, rising right = `OutUp`); opposite sign → slide **in** (`/` rising into the
    note from below = `IntoFromBelow`, `\` falling into the note from above = `IntoFromAbove`).
    These strokes carry no `sl.` label.
  - **Legato slide chains**: when an arc joins consecutive notes of the same string and `sl.` is
    printed once (e.g. on the middle note of 7–9–7 with arcs joining all three), every move of
    the chain is a legato slide: each note gets `slideOut: "legato"` (links `slideTarget` to the
    next note on the same string) and a note entered by a slide-in stroke also gets `slideIn`.
    Promote a single note with a slide-in stroke and no slide-out stroke to a legato slide
    destination from the previous note on that string; do not leave it as a chord slide-out.
  - **Cross-system legato slides**: a slide stroke/arc running off the right end of a system is a
    legato slide into the first note on the same string at the next system/page, not a slide
    out. Resolve it against the next line's first note column before falling back to a tie/slur.
  - **GP8-rendered TAB**: `sl.` with a plain diagonal stroke and no slur arc is a shift slide
    (`slideOut: "shift"`), not legato; slide-in strokes before a note and chord slide-out strokes
    follow the same rules (details: `gp8-scroll-tab-video.md`).
- **Ties vs ghost notes (parentheses)**:
  - A parenthesised fret number is a **tie destination only when it has a tie origin**: an arc
    into it, or the bend/release tie chain built from its bend arrows. A parenthesised note with
    no earlier tied origin on the same string and fret is a **ghost note** (`ghost: true` →
    `<AntiAccent>normal</AntiAccent>`): a first occurrence printed as `(12)` with no arc and no
    earlier `12` is a ghost, not a tie, and is not linked to any later repeat. Resolve parentheses
    after arcs and bends: tie origin exists → tie destination; otherwise → ghost.
  - Real ties chain over repeated chords and hold over other notes (a pedal note tied across
    palm-muted X repeats). Link each tied note by row to the most recent note on the same string
    and fret. Keep every tied column as its own note with a tie: never merge consecutive tied
    columns (e.g. three tied 16ths under a bend) into one dotted longer note.
  - In a **bend chain** the parenthesised column is GP's display of the tied continuation (e.g.
    the release destination), not a ghost — see Bends.
- **Bends** (GP has seven bend note variants — Bend, Release, Bend/Release, Hold, Prebend,
  Prebend/Bend, Prebend/Release — with shapes and the GPIF encodings in `gpif-quirks.md` →
  "Technique encodings"):
  - An up arrow (thin slanted stroke, filled triangular head at the top) with a text label
    (`full`, or small digits with a slash for fractions: `½`, `1½`, …) starts at the origin
    column; a release arrow starts at the up arrow's `x1`, heads down, and its head lands at a
    later column. Long bends carry the label near the head. On a chord the arrow's bottom end
    picks the string: the row whose line is nearest `arrow.y1 + half a digit height` (string
    number = that row + 1 from the top line).
  - Columns: **origin** = the note at the up arrow's `x0`; **peak column** = the note nearest the
    up arrow's `x1`; **release-end column** = the note nearest the release arrow's `x1`. Each is
    matched on the same string and same fret as the origin (the same `string` + `fret` lookup
    used for tie companions). Columns between origin and peak are tied continuations (digit-less
    inherited stems), joined by ties from origin through the peak column.
  - Which variant:
    - Origin only, no later column with the same string + fret: single-note `Bend` on the origin
      (a single note whose arrow rises and falls inside its own width is `BendRelease`).
    - Up arrow, no release arrow: `Bend` on the origin and `Hold` at the peak value on the peak
      column (an up-only bend over a tied continuation). Intermediate tied columns carry no bend
      type of their own and stay inside the bend's scope.
    - Up arrow + release arrow: `Bend` on the origin, `Release` at the peak value on the peak
      column (where the fall starts), and `Hold` at value 0 on the release-end column when that
      column is a tied continuation (an inherited digit-less stem or a parenthesised
      continuation). Without the release-end `Hold` the release would run on past its column;
      without the peak column's own type the origin's `Bend` would swallow the whole chain. A
      tied continuation with no bend type of its own is always drawn as part of the previous
      bend's curve.
  - Parentheses inside a bend chain mark the tied continuation column (e.g. the parenthesised
    peak/release column), not a ghost; a parenthesised note elsewhere with no tie origin is a
    ghost.
  - **GP8-rendered TAB (`full` label)**: a slow bend whose arrow head lands near the end of a
    long note needs `destinationOffset` = that position in % of the note (e.g. 75 on a dotted
    half). Bend origin tied forward to a parenthesised same-fret note: put `Hold` (`origin`/`middle`/
    `destination` 100, offsets 50/50/100) on the tied continuation; if the tie instead arrives
    INTO the bend note, the following same-fret note takes no bend mark (a `Hold` there renders a
    second "full" arrow). See `gp8-scroll-tab-video.md`.
  - A release arrow's top-head test false-positives on the up arrow's head — pair an up arrow
    with the release arrow that starts at its `x1`. A pull-off letter after a bend is an ordinary
    P whose origin is the bend's release-end (last tied) note.
- **Brush / strum arrow**: a vertical stroke with a small filled triangular head (stroke W ≤ 0.8
  pt, H 14–40 pt, plus a filled head glyph). A head at the top (arrow pointing up) is the
  low-to-high roll: beat-level `brush` down (`ArpeggioDown`, GPIF `<Arpeggio>Down</Arpeggio>` +
  arpeggio XProperties); head at the bottom is the high-to-low roll (`ArpeggioUp`). Attach it to
  the first note column at or after the stroke's x. A bare word `Arpeggio` printed on a chord is
  free text, not a brush — require the stroke + head.
- **TAB staccato**: a small filled dot above the top line, alone in the space over the string row
  (about 2.0–2.5 × 1.8–2.3 pt, centre 2.5–6 pt above the top line), x matching a column →
  `staccato: true` on that beat. Do not confuse it with digit-counter labels (part of the digit
  glyphs), the period of `sl.`, P.M. dots (below the staff, on the P baseline) or augmentation
  dots (right of a digit).
- **Dead notes (X) on the top string row**: an X glyph on row 0 extends above the top line
  (`ny > top − 6`, `xy < bot + 6`) — keep the X as a dead note; a digit-less stem column has no
  X glyph and is a tie continuation instead.
- **Attachment order**: ties/arcs and bends first (bend chains create ties, and a parenthesised
  column becomes a tie destination only when a tie origin exists — otherwise it is a ghost
  note), then P.M. / let ring / vibrato / H-P / slides / slurs / staccato / brush resolve
  coordinates against all position beats. Unlabelled arcs: same string+fret on both ends is a
  tie, otherwise a slur chain (`beat.isLegatoOrigin`) over the beats in between. An arc ending at
  the right system edge is the outgoing half handled by the next page's left-edge arc; an arc into
  a grace beat is a slur on the previous beat.

Other marks on fontless band pages:

- **Sections / rehearsal letters**: a rounded rectangle around the top of the lead (vocal) staff
  at a bar start, holding letter glyphs (`A`–`F`) and an optional following digit (`A2`, `C3`).
  It sets `MasterBar.section` on the bar whose start the box sits at: `marker` = letter + suffix
  (`A`, `A2` …), `text` empty. Detect the rounded-rect stroke as one mark per page and map each
  box's x to the nearest barline.
- **Drum-staff ties**: on the percussion staff a tie is an arc above the staff joining two notes
  of the same articulation (e.g. hi-hat pairs; a curve element with 2 curve subpaths). Resolve
  both arc ends to beats (origin beat x ≈ arc start x − 1 staff space, destination x ≈ arc end
  x − 0.37 staff space, tolerance ±0.08 space), match the same articulation/notehead, set
  `tieOut` on the origin and `tieIn` on the destination, and carry pending ties across
  systems/pages. These are ties, not slurs. Verify by reload: `note.tieOrigin` and
  `origin.tieDestination`.
- **Grace notes (piano staves)**: a small note before its principal beat; the little slash through
  the grace's stem/flag is the timing mark — slashed = before-beat grace (`BeforeBeat`), no slash
  = on-beat grace (`OnBeat`). It is not slash notation: set only the grace type and write no
  `<Slashed/>` (`notation-marks.md`, Grace notes).
- **Ottava on the lower staff**: an 8va line may sit over the bass staff of a piano grand staff;
  read each staff's own bracket and put the ottava on that staff's beats only.

### Gate 2 — close the model before building

Resolve in this order:

1. **Tick errors.** Every staff in every bar must exactly fill its meter. A quarter note is 960
   ticks; dots ×1.5 / ×1.75, tuplets ×den/num, grace beats zero. Inspect the flagged system with
   `overlay`; use 600-dpi crops for scanned scores.
2. **Meter and clef.** Automatic meter inference is evidence, not proof. `3/4` and `6/8` need visual
   confirmation. Mixed `4/4`/`12/8` requires a bar-level review. Confirm inline clefs and ottava
   sounding pitch separately from written pitch. A clef that changes mid-bar cannot be stored in
   Guitar Pro (one clef per bar): the extractor keeps the source sequence in `midbar_clefs` and
   writes the clef with the smaller worst-case ledger stack into `clef`, with a warning — check it.
3. **Unresolved arcs and attachment warnings.** Same-pitch consecutive arcs become ties (including
   ties across a system break, written as one entry); every other resolved curve is a slur, built
   into the GP legato chain and compared by the audit. Review ties into chords, one-ended slurs and
   every `unresolved_arcs` entry globally.
4. **Unclassified clusters.** Classify recurring shapes that affect notes, rhythm, clefs,
   accidentals or marks. Header/title text may remain unclassified.
5. **Explicit uncertainty.** On the fontless-vector path `master` repeats/endings/fermatas are not
   detected and stay review work; the SMuFL path fills `master` but is not proof. Renderer-specific
   glyphs and marks without reliable detectors stay warnings. Record them; do not silently invent
   semantics.
6. **Two voices on one staff.** The SMuFL path splits a same-staff two-voice bar automatically when
   stem direction plus flexible rests/whole notes balance both voices to the meter; cross-staff
   voices and unresolved overlaps still need manual editing. Use `events`/`raw` to compare the
   extracted voices against the source, then edit `voices[staff]`. The fontless path does not split
   voices yet (overfull bars fail the tick audit). Build a `voices[staff]` model from review
   (`references/pdf-model-schema.md`). `gp_from_pdf_model.mjs` and `pdf_gp_audit.py` build and audit
   multi-voice models, including voice-indexed marks and ties; every voice must fill its bar
   exactly, and a voice missing from a bar is padded with a whole-bar rest
   (`toolkit/examples/pdf_score_multivoice.json`).

### Faithful-reading rules

- **Score credits.** Title, artist, composer (`music`), lyricist (`words`), sub-title, album,
  copyright and tabber are printed on the page — typically the centred title with the artist line
  under it, an `作曲: …` / `Composed by …` credit at the right of the first system, a lyricist
  credit at the left, and a copyright line at the foot of page 1 — and may sit in the PDF info
  dictionary. Neither automatic path reads credits: on `fontless-vector` they are glyph outlines,
  and `smufl-text-pdf` is not parsed for header text. Render the page-1 header/footer strips
  (and credits beside the first system), copy every field the source prints into `meta`, and pass
  the value only, without its label (`n-buna`, not `作曲: n-buna`). Use the `extract` flags
  `--title --artist --subtitle --album --music (--composer) --words (--lyricist) --copyright --tab
  --instructions --notices`, or edit `meta` in `score.json` before building. Leave a field empty
  when the source does not print it; `title` otherwise defaults to the file stem. One printed
  credit fills one field: Guitar Pro's header centres title/artist/subtitle/album and sets
  words/music at the right below them, so an unlabeled name at the upper right under the title
  (often with an `Arr. …` line beneath it) is the composer (`music`) only — the artist is the
  centred line under the title, so leave `artist` empty when no such line is printed instead of
  copying the right-hand name into both fields.
- **Sustain pedal range** runs from the leftmost `Ped.` text to the right end-hook of its line; every
  note framed inside gets the pedal. Place it in beats, never as a fraction of the bar's x width —
  engraved spacing is uneven, so a width ratio starts the pedal mid-beat (schema `pedals` gives the
  anchor mapping). A break in the middle of the line is either a real pedal change (release, then
  press on the same beat: notes stay covered, merge the spans into one continuous pedal — Guitar
  Pro cannot re-press at one position) or a real gap with notes outside every span (no pedal for
  them). Decide by which notes each drawn span actually frames, not by where the marks fall in
  between. Short spans are real too: a pedal may last a single beat or less, with a drawn line
  under one staff space long (and a parenthesized `(Ped.)` may start just right of its line's left
  end), so find pedal lines by the `Ped.` text beside them, not by a minimum line length.
  A line that runs flush to the system edge with no release hook holds the pedal into the next
  line; the parenthesized `(Ped.)` there is a reminder of the held pedal, not a new press — one
  pedal from the first press to the later release hook (markers sit in the bars where the press
  and the release happen). When a second `Ped.` is printed over an unbroken line and both drawn
  lines end at the same hook, it is a re-press: write the first press, then release at
  `ratio − 0.001` and press again at the beat ratio (a release and press at the same ratio collapse
  in alphaTab and one marker is lost), then the final release.
  Two boundaries decide whether the note beside the text or the hook is pedalled:
  - A `Ped.` printed in the gap after a bar's last note (to the right of that note, before the
    barline) is engraved for the **next** bar: press at that bar's ratio 0.0. Match a note to the
    text only by `note_x ≥ text_x`; do not pull the press back onto the trailing note of the
    previous bar with a tolerance.
  - A release hook that overlaps or abuts the last notehead (at or right of its left edge) covers
    that note — release at `0.999` (bar end). Only a hook standing clearly left of the last
    notehead with a visible gap excludes it — release on that note's onset beat ratio. Judge this on
    a high-zoom crop: the engraved hook often sits a few pixels left of the notehead's centre.
- **Cresc./dim. word-line range** works like the sustain pedal: it runs from the leftmost word
  letter (`cresc.` / `dim.` / `decresc.`) to the right end of the dashed line, and every event
  framed inside on **both staves** belongs to it — the first beats before the dashes start and the
  bass part are included, not only the beats directly under the dashes. A piano hairpin written in
  the gap between the staves is a system mark applying to both staves, so write one `dims` entry per
  staff (same `type`, `x0` = word left edge, `x1` = line right end, `text`), each listing its
  staff's beats (rests inside the range stay listed so the line extends to its drawn end).
- **Arpeggio direction**: the printed arrowhead side relative to the arpeggio's wavy body
  (`arpeggio` + `arpeggio_body` rules) is the model's `direction` (`up` = arrowhead at top,
  low-to-high roll); GPIF names the low-to-high roll `Down`, so the builder inverts the printed
  direction — do not "fix" that back (`techniques.md` → Arpeggio direction and duration scale).
  Printed scores carry no roll speed: the builder spreads the chord over a quarter of the event's
  own tick value, floored at GP's minimum of 30 and capped at an eighth note (240 on the 480-tick
  scale; `pdf-model-schema.md`, `arpeggios`). A quarter chord stores 120, a half- or whole-note
  chord 240 (the cap), and a 32nd chord 30 (the floor).
- **Pitch spelling** follows the source: read the letter/accidental from the notehead position and
  the in-bar accidental state, keep enharmonics as printed (`B#`, `E#`, `F##`), and write double
  sharp as `x`. alphaTab alone spells by key signature; the builder rewrites both pitch properties
  from the model's `letter`/`acc`/`oct`.
- **Ottava** marks cover note events only; a rest under the bracket carries no ottava property.
  Check each ottava's `staff`, `direction` and beat `voice` against the notes the bracket actually
  frames: a bracket standing near the gap or the other staff can be attached to the wrong staff or
  read as `8vb`/`dim.` instead of `8va`. When it covers only one voice (an upper voice on a bass
  clef, an ornamental run over a sustained chord), put that voice's beats only; the sustained voice
  keeps concert pitch. A tie whose origin sits under an 8va line keeps the raised pitch on its
  continuation: include the tied continuation beat in the ottava's `beats`
  (`notation-marks.md`, Ottava lines — ties under an ottava).
- **Dynamics** belong to the staff the model attaches them to. The model binds each mark to one
  staff/voice and the other staff keeps its previous level (default `mf`); do not copy a mark to
  the other staff. A mark printed near the gap of a grand staff stays on its own staff (check the
  source: the upper/lower staff's dynamic is usually meant for that staff alone). Within one staff
  a mark takes effect on the voice it is written on: when the same printed dynamic governs two
  voices at that point (melody + accompaniment), write the mark on each of those voices at that
  beat; otherwise the other voice keeps its old level to the end of the bar and the builder writes
  the change at its next bar, which playback reads late and which shows as a duplicate dynamic there.
- **Expression words and performance directions** (`cresc.`, `dim.`, `sempre pianissimo …`,
  `Attacca subito il seguente`) go into `free_text` on the beat where they are printed; tempo words
  go into `tempo[].text` instead. Guitar Pro draws beat text above the staff of that beat, so attach
  the word to the nearest staff: a word printed between the grand-staff staves sits on the bass
  staff's beat, a word in the top margin on the treble staff. A word printed below the bass staff
  can only be shown above a staff in GP; choose the nearest one and note the difference. A
  `cresc.`/`dim.` word with a dashed line also becomes a `dims` range (above); fingerings have no GP
  field and stay out of the model.
- **Tempo words and metronome note value.** A metronome mark's note value is part of the tempo:
  ♪ = 102 (SMuFL `metNote8thUp`/`metNote8thDown`, or a `textBlackNoteFrac8thLongStem` glyph) is
  `{bpm: 102, note: "eighth"}`, not a quarter-note 51; a dotted/dotted-half note likewise sets
  `dotted_quarter`/`dotted_half`. The SMuFL extractor records the printed note value in
  `tempo[].note`; the fontless-vector reader only knows a plain quarter-note glyph and warns, so
  check the printed note (flag, dot) on the page. A tempo word set **in the tempo font** — usually
  larger and bolder than the `rit.` / `a tempo` / `dim.` expression text (in MuseScore exports the
  same size/weight as a metronome-bearing tempo word) — is a tempo mark even when no number is
  printed: `Grave`, `Largo`, `Lento`, `Adagio`, `Andante`, `Allegro` … become `tempo` entries
  (keeping the word as `text`) with a `bpm` chosen from the term's standard range (quarter-note
  BPM; web tempo-marking charts: Grave ≈ 20–45, Largo ≈ 40–60, Lento ≈ 45–60, Larghetto ≈ 60–66,
  Adagio ≈ 66–76) and kept consistent with the piece's own neighbouring metronome marks (a
  composer's Larghetto may sit slower than the table). An `a tempo` that follows such a tempo word
  restores the last metronome tempo (its own `tempo` entry, `text: "a tempo"`); `rit.` /
  `ritardando` is gradual and stays `free_text`, and an `a tempo` with no tempo change before it
  stays `free_text` too. A tempo word printed mid-bar gets `ratio` (tick / bar ticks). Record
  inferred BPM values in `warnings`.
- **Navigation words and signs** (`Segno`, `Coda`, `To Coda`, `D.S. al Coda`, `D.C.`, `Fine`) arrive
  as `text_marks` only; enter them in `master.directions` from review so playback and the audit
  cover them (schema `master`). A printed `to 𝄌` / `To Coda` is `JumpDaCoda`: Guitar Pro names and
  displays that jump **Da Coda** (there is no "To Coda" item in GP's direction list), alphaTab shows
  it as "To Coda" — same GPIF `<Jump>DaCoda</Jump>`, so the label difference is expected.
- **Barlines.** A section double barline is a thin pair of vertical strokes at a bar's right edge
  (`master.doubleBars` = that bar; in Guitar Pro it is the right barline of the bar before the
  next section). Repeat signs (thick+thin, wider pair, with dots) and the final barline look
  similar: take them from the dots/ending brackets by review — `repeatStart` is the bar with the
  sign at its left, `repeatEnd`/`alternateEndings` the bars carrying the ending brackets.
- **Master marks** (`repeatStart`, `repeatEnd`, `alternateEndings`, `fermatas`, `tempo` if
  unrecognized) are filled into the model from review before building.

Never widen a glyph rule merely to make ticks pass. Add a separate variant with evidence, or correct
the model with source coordinates and rerun the gate.

### Gate 3 — independent acceptance

Require all three local checks:

- model audit: zero tick errors;
- `gp_verify`: PASS;
- `pdf_gp_audit`: PASS across every part staff/track (pitches, written/sounding octaves, clefs,
  ties, slurs, dynamics, hairpins, free text, arpeggios (direction and duration), pedals, tempo,
  directions), track count/names/transpositions, RSE vs MIDI engine state, lyrics and
  `String`/`Fret` playback positions.

Generate overlays/previews on demand for flagged systems. A full page-by-page visual reread is a
review choice, not a mandatory substitute for deterministic checks. Guitar Pro play-testing remains
the real acceptance test for RSE/MIDI sound and GP-specific display semantics.

## Rule and sample library

`toolkit/data/glyph-rules.json` is the single machine-readable glyph source. Widths and heights are multiples
of staff space, never fixed pixels. Each rule has an id, label, inclusive geometry bounds, status and
short evidence. Multiple rules may share a label for renderer variants; ambiguous classifications
must remain reviewable. Rules named `*.pdfkit` / `*.generic` cover two earlier renderers; the
`outline.*` rules cover a path-outline renderer (heads drawn as 4-curve paths with separate
counters, treble clef `nc 26` / `nl 0`, double-hook flag labelled `flag_sixteenth`, cue-size clefs
`outline.clef.*.small` for courtesy and mid-bar clef changes, triplet digit `outline.tuplet.three`
nc 27). The blob /
zigzag / italic rules (`rest.eighth.blob`, `rest.quarter.zigzag`, `accidental.natural.hollow`,
`dynamic.f.italic`, `accent.wedge`, `staccato.dot`) cover a filled-path renderer whose detached flags
share the rest shape, whose accented chords carry one `>` wedge and a separate small staccato dot,
and whose `mf` aligns the `m` and italic `f` on their vertical centre. When a new
renderer appears, read its `proposals.json` and run the steps below rather than renaming labels the
model code already understands.

During a job, put discoveries in `work/rule-proposals.json` (or the job's proposal directory):

```json
{
  "id": "head.new-renderer-variant",
  "label": "filled_head",
  "status": "provisional",
  "match": {"op": ["f"], "nc": [8, 8], "nl": [0, 0], "w": [1.1, 1.3], "h": [0.9, 1.1]},
  "evidence": ["Normalized 8-curve filled head; verified by tick closure on the reviewed systems"]
}
```

For every proposed rule:

1. Start from `proposals.json` and inspect a cropped source example.
2. Normalize by the calibrated staff space; include curve/line counts and paint operator where useful.
3. Record positive and negative evidence, plus the check that distinguishes it from lookalikes (for
   example inner ellipse, stem attachment, dot position, or tick total).
4. Run extraction, model audit, GP build and independent GPIF audit on the job copy. After the
   rule is merged into the installed skill, run `node <skill>/scripts/selfcheck.mjs`.
5. During the job add the rule to the job copy only (`toolkit/data/glyph-rules.json`; job-copy
   rules in `SKILL.md`). At wrap-up put it in the change note (`job_copy.py <job> --diff`), and
   merge it into the installed skill only when the user agrees to update the skill.
6. Promote `provisional` to `verified` only after an independent source or regression fixture confirms
   it. Merge duplicates; keep one meaning in one place. Store signatures or tiny generic examples,
   not full copyrighted pages, local paths, usernames, song-specific bar maps, or personal details.

A corrected song-specific model is not a reusable rule. Keep the former in the job directory and the
latter generic. After an approved skill update, merge the change into the installed skill, its
repository and the published copy in the same step rather than letting the copies diverge.

## Parallel review and context budget

For multi-page visual review or independent rule investigations, use `references/pdf-subagents.md`.
Keep calibration, global assembly, shared-model edits and GP building in the main agent. Subagents
return short summaries and file paths, not raw transcripts or full JSON.

- Keep the main session context under roughly 150k tokens. When a job would pass it (many pages, page
  images, repeated audit dumps), move page review, overlay reading and per-system audits to subagents
  (`references/pdf-subagents.md`) and keep only their JSON summaries and file paths here.
- Execute tools instead of reading their source into context.
- Read audit summaries and only the flagged bars/clusters; avoid bulk-loading `score.json` or atoms.
- Create overlays for flagged systems, not automatically for the whole score.
- Checkpoint every stage on disk so a fresh session can resume without reconstructing the work.
- Track elapsed time, model rounds, output tokens/cost when available, and maximum observed context.
  Split a long visual-review phase into fresh subagents/sessions before the main context becomes slow.
- After two unsuccessful passes on the same marginal detail, stop hypothesis-free source diving.
  Deliver the usable artifact with an explicit unresolved item instead of hiding the uncertainty.

## OMR draft path (Audiveris MusicXML)

For scanned pages or non-SMuFL PDFs, with an Audiveris 5.11+ installation available. Run Audiveris as
an external process (AGPL-3.0; never copy its code or link it from the skill): set `AUDIVERIS_BIN` to
its launcher (a command or a launcher script that sets the jar classpath and `TESSDATA_PREFIX`), or
have `audiveris` on PATH; Java 21+ is required. Without a launcher the wrapper exits with code 3.

```powershell
bash toolkit/scripts/omr_audiveris.sh work/scan.pdf --out work/omr/run  # prints the exported .mxl path (images: one per page)
python -I toolkit/scripts/omr_mxl_model.py work/omr/run/scan.mxl -o work/transcription/score.json
python -I toolkit/scripts/pdf_transcribe.py audit work/transcription/score.json
node toolkit/scripts/gp_from_pdf_model.mjs work/transcription/score.json -o out.gp
node toolkit/scripts/gp_verify.mjs out.gp
python -I toolkit/scripts/pdf_gp_audit.py out.gp work/transcription/score.json
```

The converter never hides OMR errors; every repair is in `warnings` (and unrepresentable marks in
`unsupported_marks`). Read them before opening the `.gp`:

- OCR credits/lyrics/words are dropped; the title defaults to the file stem (`--title` overrides it).
- One voice per staff: voices are merged when their combined length fits the bar, otherwise the voice
  with the most notes wins and the others are omitted with counts.
- Durations come from `<type>`, dots and tuplets; values Guitar Pro cannot hold (double dots, 128ths,
  256ths, odd Audiveris durations) are re-quantized to the 64th and split into tied pieces. Event `x`
  coordinates are synthetic, not source positions.
- Overfull bars lose trailing events; underfull bars gain rests. The printed measure is not trusted.
- Dynamics, hairpins, ottava, arpeggio, fermatas, tempo, repeats and double bars are mapped to the
  model. OMR ending brackets are dropped by default (`--keep-endings` keeps them). Unclosed hairpins,
  ottavas and pedals are closed at the next mark or bar end with a warning.
- The model then passes tick validation, `gp_verify` and `pdf_gp_audit` by construction. Those gates
  prove the GP file matches the draft model, not that the draft matches the score: review every
  warning and the flagged bars against source crops (OMR commonly drops voices, shifts bars, misreads
  meters and pitches), and use the visual workflow below for the accepted reading.

## Scanned-image fallback

1. Render page/system crops at 300 dpi; use 600 dpi for suspect bars.
2. Transcribe to one structured text line per bar (top staff before `|`, bottom staff after), then
   parse to JSON. Keep duration codes in one parser.
3. Assert every bar's tick total. Use any automated notehead detection only as an independent pitch
   cross-check; inspect every mismatch.
4. Watch triplets, hollow/whole heads, flags vs rests, augmentation vs staccato dots, ledger lines,
   chord members, implicit rests, clef changes, ottava brackets, and accidentals that persist to the
   barline.
5. Feed the reviewed model through the same build and independent audit gates above.

### Percussion staves in scanned systems

A scanned system can carry a third, percussion staff (neutral clef; X / heavy-X / circle-X noteheads,
notes in parentheses for ghost hits) alongside the pitched staves. It has no pitches, so the glyph
rules / Audiveris model do not cover it (OMR drops it or turns it into junk notes); transcribe it
separately into an event table `{bar: {v1, v2}}` — v1 cymbals / snare / toms (stems up), v2 kick
(stems down) — with `rest` or `tick/dur/names` events, then write it as a drum-kit track (SKILL.md
Workflow G, `references/gpif-quirks.md`).

- **Position → piece**: measure the staff lines and convert each notehead centre to GP's StaffLine
  (`(y − topLine) / (lineSpacing / 2)`, 0 = top line, +1 per half-space down: 0 Ride, 1 Tom Very
  High, 2 Tom High, 3 Snare, 4 Tom Medium, 5 Tom Low, 6 Tom Very Low, 7 Kick Drum, 8 Acoustic Kick,
  −1 Hi-Hat, −2 Crash High). Verify against the target kit's InstrumentSet `StaffLine` values.
- **Marks**: notehead shape distinguishes pieces (X, circle-X open hi-hat, heavy X crash, normal
  black head snare/toms/kick); ghost notes are the heads enclosed in parentheses — measure the
  horizontal distance from the head to each parenthesis (clearly bimodal vs unparenthesised notes);
  beam count = dark runs beside the stem (1 → eighth, 2 → 16th, 3 → 32nd), dots are a small dot
  glyph right of the head.
- **Rhythm**: engraved spacing is not linear — notes inside a beat are packed, gaps across beats are
  wide. Do not map x to a fixed slot grid; quantize by accumulating the gap between consecutive
  onsets (≤0.5 space → 16th, ≤1 space → eighth, more → quarter …), or piecewise-linear interpolation
  anchored at well-spaced onsets / the barline for the second voice; then fill gaps with standard
  rests (dotted values included) and assert every voice sums to the bar's ticks (3840 in 4/4).
  Dense fills (16th/32nd groups) need per-bar visual checks against zoomed crops.
- **Verification**: assert the written drum track against this event table through the alphaTab
  model (not `gp_read`, see `gpif-quirks.md`) and preview the drum track separately.

Do not claim that a scanned score has been automatically converted when the notes were transcribed
visually; report the method and unverified items.
