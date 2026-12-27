# `guitar-pro-pdf-score/1` model contract

This JSON is the checkpoint between PDF extraction and GP building. Edit it (or its generator) rather
than binary/XML output. The builder accepts one non-stringed track with `treble` and `bass` staves,
each carrying one or more voices (`staff[staff]` for one voice, optional `voices[staff]` for several);
other layouts need another builder.

## Top level

| Field | Required meaning |
| --- | --- |
| `format` | Exactly `guitar-pro-pdf-score/1` |
| `meta` | `title`, optional `artist`/`subTitle`/`trackName`, MIDI `program` (piano = 0) |
| `source` | Source `path`, `sha256`, `pages`; used for traceability and overlays |
| `provenance` | Tool id, rules path and rules SHA-256 |
| `bars` | Contiguous 1-based bars; `bars[i].no == i + 1` |
| `ties` | Origin/destination references described below |
| `dynamics`, `hairpins`, `dims`, `ottavas`, `arpeggios`, `pedals`, `tempo` | Performance marks |
| `master` | Optional repeat/double-bar/ending/fermata annotations for the builder |
| `warnings` | Human-review items; warnings do not silently become facts |
| `proposals` | Unclassified glyph clusters; these are not score events |
| `slurs`, `text_marks`, `unsupported_marks` | Optional, informational (see Marks); the builder ignores them |

`meta` holds the score-info fields of the Guitar Pro information dialog: `title`, `subTitle`, `artist`,
`album`, `words` (lyricist), `music` (composer), `copyright`, `tab` (tabber), `instructions`,
`notices`, plus `trackName` and MIDI `program` (piano = 0). The builder writes every listed field to
the GPIF `<Score>` element; whatever the source prints is passed in, absent fields stay empty.

## Bars and events

```json
{
  "no": 1,
  "page": 0,
  "sys": 0,
  "x0": 100,
  "x1": 700,
  "time": "4/4",
  "key": {"accidentals": 0, "mode": "Major"},
  "clef": {"treble": "treble", "bass": "bass"},
  "staff": {
    "treble": [{"kind": "note", "dur": "whole", "dots": 0, "x": 200,
                "notes": [{"midi": 60, "name": "C4", "cx": 200, "cy": 120}]}],
    "bass": [{"kind": "rest", "dur": "whole", "dots": 0, "x": 200}]
  }
}
```

- Coordinates use the source PDF's top-left coordinate system. `x0`/`x1` are bar boundaries; event
  `x` and note `cx` support mark placement and tie identity.
- Optional `voices`: `{"treble": [[event, ...], [event, ...]], "bass": [...]}` holds two or more
  voices per staff (for example piano melody + accompaniment, or a sustained bass under moving
  notes). When `voices[staff]` is present it takes precedence over `staff[staff]`, which stays the
  single-voice fallback. A voice absent from a bar is padded with a whole-bar rest up to that
  staff's maximum voice count; Guitar Pro holds four voice slots per staff bar.
- `clef` is the clef the builder writes for the whole bar. When a staff changes clef mid-bar the source
  sequence is kept in `midbar_clefs[staff]` and `clef` holds the resolved choice: the clef with the
  smaller worst-case ledger stack for that bar's notes, ties keeping the bar-start clef (Guitar Pro
  stores one clef per bar). The extractor records this as a warning.
- `time` is per bar. Capacity is `3840 * numerator / denominator`; a quarter note is 960 ticks.
- `key.accidentals` is signed: sharps positive, flats negative. `mode` is `Major` or `Minor`; mode does
  not change extracted MIDI pitches.
- Duration values: `whole`, `half`, `quarter`, `eighth`, `16th`, `32nd`, `64th`.
- `dots` is 0, 1 or 2. Optional `tuplet` is `[numerator, denominator]`; ticks multiply by den/num.
- `grace: true` makes the event consume zero ticks. `kind` is `note` or `rest`.
- Note `midi` is the **written pitch before ottava**. `name` is for review; the builder uses MIDI.
  `clef`, accidental and atom evidence may be retained for diagnostics. When the source prints a
  letter/accidental, keep `letter` (`C`..`B`), `acc` (-2..2) and `oct` so the builder can rewrite the
  GP spelling; otherwise alphaTab spells by key signature.
- Note articulations: `staccato: true` and `accent: "normal" | "heavy" | "tenuto"`. The builder writes
  them as GPIF `<Accent>` bits (staccato 1, heavy 4, normal 8, tenuto 16).
- Event `x` and note `cx` identify the chord member a tie refers to: the builder matches
  `|note.cx − tie.from.x| < 2` with equal midi, so distinct events need `cx` values at least 2 apart.
  Extracted models use pixel x; Audiveris-derived models use synthetic 4-unit spacing.

Every voice of every staff in every bar must fill its capacity exactly (a staff without `voices` is
one voice). The builder rejects invalid tick sums. An underfull bar is not automatically an implicit
rest; prove it against the source.

## Marks

- `ties`: `{from: {bar, staff, midi, x}, to: {bar, staff, midi, x}}`. Coordinates identify the exact
  chord member. Same-pitch arcs are candidates, not proof of ties.
- `dynamics`: `{bar, staff, event, value, x}`, plus optional `voice` (default 0). Values `ppp`
  through `fff`. A mark persists on its own staff and voice until the next mark; it does not
  automatically affect the other staff.
- `hairpins` / `dims`: `{staff, type, beats: [{bar, event}], ...}`; `type` is `cresc` or `decresc`.
  Each beat entry may carry `voice` (default 0, or the mark's `voice`).
- `ottavas`: `{staff, direction, beats}`. `direction: up` adds 12 to sounding MIDI and displays `8va`;
  `down` subtracts 12 and displays `8vb`. Rest events need no ottava property. Beat entries may
  carry `voice` (default 0).
- `arpeggios`: `{bar, staff, event, direction}`, plus optional `voice` (default 0). `direction` is the printed arrowhead side in the
  source: `up` = arrowhead at the top, chord rolled low to high; `down` = arrowhead at the bottom.
  GPIF/alphaTab name the low-to-high roll `Down` (`ArpeggioDown` draws the top, upward arrowhead), so
  the builder writes `Down` for `up` and the audit expects the same. `null` (arrowhead without a
  body) falls back to `up` with a builder warning. A printed score has no roll speed: the builder
  sets the GP arpeggio duration (`brushDuration`, ticks) to half of the event's own tick value
  (dots and tuplets included, e.g. quarter chord → 480).
- `pedals`: `{bar, ratio, type}` where `type` is `down` or `up`, ratio is within `[0, 0.999]`, and the
  marker belongs to the lower staff. Positions are beat positions, not bar-width proportions: the
  `Ped.` text x and the line's end-hook x are mapped onto the beat ticks of that bar using the
  notehead x anchors of both staves. The press lands on the first beat whose leftmost note starts at
  or right of the text (1 staff space tolerance); the release lands on the start of the next beat
  after the last note under the line, or `0.999` when the line reaches the bar end. A release and
  the next press on the same beat (pedal change) are merged into one continuous pedal: Guitar Pro
  keeps one automation per position and cannot re-press there, while every note between the two
  spans stays covered. To keep an audible re-press, write `up` at `ratio − 0.001` and `down` at the
  beat ratio: alphaTab drops one marker when an `up` and a `down` share a ratio.
- `tempo`: `{bar, bpm}`. If absent, the builder uses 120 with a warning; prefer an explicit value.
- `master`: optional `repeatStart: [bar]`, `repeatEnd: [{bar, count}]`,
  `alternateEndings: [{bar, value}]`, `doubleBars: [bar]`, and
  `fermatas: [{bar, type, offset}]` where `type` is `Short`/`Medium`/`Long` and `offset` is the tick
  from the start of the bar to the event carrying the fermata (quarter = 960). What is filled
  automatically depends on the extractor: the SMuFL text-layer path detects repeat start/end,
  endings, section double barlines and fermatas; the fontless-vector path detects section double
  barlines only (first stroke position at the bar's right edge); the Audiveris MusicXML converter
  fills repeat start/end, double bars and fermatas and drops ending brackets unless asked to keep
  them. Spot-check against the source when they matter. Note `repeatStart` is the bar that carries
  the repeat sign at its left, `doubleBars` the bar whose right barline is the double line.
- `text_marks` (informational): `{kind, text, bar, page, x, y}` with `kind` such as `rehearsal`,
  `expression`, `jump` (D.S./D.C./Fine/To Coda), `segno`, `coda`. Not written to GP.
- `slurs` (informational): `{page, x0, x1, from_bar, to_bar}` plus optional `from_midi`/`to_midi`;
  any endpoint may be null when unmatched. Not written to GP or compared by the audit; ties are the
  only curves in `ties`.
- `unresolved_arcs` (informational): `{page, x0, x1, reason}` for curves that could not be tied or
  called a slur.
- `unsupported_marks`: recognized source marks with no builder field — `{kind, detail, ...}` such as
  `kind: "dynamic", detail: "sfp"` or `kind: "articulation", detail: "staccatissimo"`. Review and
  enter in Guitar Pro by hand; nothing silently disappears without this entry or a warning.

`examples/pdf_score_example.json` is a minimal executable example covering the model, GP builder and
independent audit. Run `node scripts/selfcheck.mjs` after changing the schema, rules, builder or audit.
