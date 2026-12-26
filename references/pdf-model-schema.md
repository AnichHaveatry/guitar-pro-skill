# `guitar-pro-pdf-score/1` model contract

This JSON is the checkpoint between PDF extraction and GP building. Edit it (or its generator) rather
than binary/XML output. The builder accepts one non-stringed track with `treble` and `bass` staves and
one voice per staff; other layouts need another builder.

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
| `master` | Optional repeat/double-bar/fermata annotations for the builder |
| `warnings` | Human-review items; warnings do not silently become facts |
| `proposals` | Unclassified glyph clusters; these are not score events |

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
- `time` is per bar. Capacity is `3840 * numerator / denominator`; a quarter note is 960 ticks.
- `key.accidentals` is signed: sharps positive, flats negative. `mode` is `Major` or `Minor`; mode does
  not change extracted MIDI pitches.
- Duration values: `whole`, `half`, `quarter`, `eighth`, `16th`, `32nd`, `64th`.
- `dots` is 0, 1 or 2. Optional `tuplet` is `[numerator, denominator]`; ticks multiply by den/num.
- `grace: true` makes the event consume zero ticks. `kind` is `note` or `rest`.
- Note `midi` is the **written pitch before ottava**. `name` is for review; the builder uses MIDI.
  `clef`, accidental and atom evidence may be retained for diagnostics.

Every staff in every bar must fill its capacity exactly. The builder rejects invalid tick sums.
An underfull bar is not automatically an implicit rest; prove it against the source.

## Marks

- `ties`: `{from: {bar, staff, midi, x}, to: {bar, staff, midi, x}}`. Coordinates identify the exact
  chord member. Same-pitch arcs are candidates, not proof of ties.
- `dynamics`: `{bar, staff, event, value, x}`. Values `ppp` through `fff`. A mark persists on its own
  staff until the next mark; it does not automatically affect the other staff.
- `hairpins` / `dims`: `{staff, type, beats: [{bar, event}], ...}`; `type` is `cresc` or `decresc`.
- `ottavas`: `{staff, direction, beats}`. `direction: up` adds 12 to sounding MIDI and displays `8va`;
  `down` subtracts 12 and displays `8vb`. Rest events need no ottava property.
- `arpeggios`: `{bar, staff, event, direction}`. `direction` is `up`, `down`, or `null`. Null means
  unresolved: the builder currently defaults up and emits a warning; review before final delivery.
- `pedals`: `{bar, ratio, type}` where `type` is `down` or `up`, ratio is within `[0, 0.999]`, and the
  marker belongs to the lower staff. Derive the down position from `Ped.` text, not the line start.
- `tempo`: `{bar, bpm}`. If absent, the builder uses 120 with a warning; prefer an explicit value.
- `master`: optional `repeatStart: [bar]`, `repeatEnd: [{bar, count}]`,
  `alternateEndings: [{bar, value}]`, `doubleBars: [bar]`, and
  `fermatas: [{bar, type}]`. Automatic extraction of these is not guaranteed.

`examples/pdf_score_example.json` is a minimal executable example covering the model, GP builder and
independent audit. Run `node scripts/selfcheck.mjs` after changing the schema, rules, builder or audit.
