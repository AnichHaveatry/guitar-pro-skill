# `guitar-pro-pdf-score/1` model contract

This JSON is the checkpoint between PDF extraction and GP building. Edit it (or its generator) rather
than binary/XML output. The builder reads parts from `meta.parts` (one Guitar Pro track per part,
with any staff names and clefs) and falls back to a single non-stringed piano track on `treble` +
`bass` when `meta.parts` is absent. Each staff may carry one or more voices (`staff[staff]` for one
voice, optional `voices[staff]` for several).

## Top level

| Field | Required meaning |
| --- | --- |
| `format` | Exactly `guitar-pro-pdf-score/1` |
| `meta` | `title`, optional `artist`/`subTitle`/`trackName`, MIDI `program` (piano = 0) |
| `source` | Source `path`, `sha256`, `pages`; used for traceability and overlays |
| `provenance` | Tool id, rules path and rules SHA-256 |
| `bars` | Contiguous 1-based bars; `bars[i].no == i + 1` |
| `ties` | Origin/destination references described below |
| `dynamics`, `hairpins`, `dims`, `ottavas`, `arpeggios`, `pedals`, `tempo`, `free_text` | Performance marks and printed beat text |
| `master` | Optional repeat/double-bar/ending/fermata annotations for the builder |
| `warnings` | Human-review items; warnings do not silently become facts |
| `proposals` | Unclassified glyph clusters; these are not score events |
| `slurs` | Resolved phrase curves; the builder writes them as GPIF legato chains and the audit compares them (see Marks) |
| `text_marks`, `unsupported_marks` | Optional, informational (see Marks); the builder ignores them |

`meta` holds the score-info fields of the Guitar Pro information dialog: `title`, `subTitle`, `artist`,
`album`, `words` (lyricist), `music` (composer), `copyright`, `tab` (tabber), `instructions`,
`notices`, plus `trackName` and MIDI `program` (piano = 0). The builder writes every listed field to
the GPIF `<Score>` element; whatever the source prints is passed in, absent fields stay empty.

`meta.staves` lists all staff names in document order across parts (for example
`["treble", "bass", "clarinet"]`). `meta.parts` is an array of tracks:

```json
{
  "id": "clarinet",
  "name": "Clarinet in Bb",
  "shortName": "Cl.",
  "program": 71,
  "transposition": -2,
  "primaryChannel": 2,
  "secondaryChannel": 3,
  "staves": [
    {"staff": "clarinet", "clef": "treble"}
  ]
}
```

- Staff names must be unique across all parts; every bar's `staff` maps each part staff name to its
  first voice. `staff` entries in `parts[].staves` may also be plain strings. `clef` is the fallback
  when a bar omits that staff in `bar.clef` (see `clef` values below).
- `program` is a General MIDI program number (default `0`). Program 0 tracks use the Guitar Pro RSE
  piano patch; other programs keep alphaTab's MIDI instrument block and their GP 8 playback is not
  locally verified (review in Guitar Pro).
- `transposition` is **sounding − written** semitones (`-2` for Bb clarinet). Note `midi` and `name`
  stay written pitch; the builder writes sounding MIDI (written + ottava shift + transposition) and
  sets the track's display transposition so Guitar Pro shows the written pitch. The independent audit
  checks both ConcertPitch (sounding) and TransposedPitch (written).
- `primaryChannel` / `secondaryChannel` are optional MIDI channels (default `2*index` / `2*index+1`).
- When `meta.parts` is absent the builder makes one program-0 Piano track from `meta.staves` (or the
  first bar's staff keys), using `treble` + `bass`. Extraction from a non-classic fontless layout
  creates default parts automatically (a brace-covered pair is named Piano, unbraced staves become
  Part N); pass `--parts-json` to `extract` to supply explicit names/programs/transpositions.
  A top-level `tracks` array with the same shape is accepted as an alias for `meta.parts`.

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
- `clef` maps each staff name to `treble`, `bass`, `alto`, `tenor` or `neutral`; it is the clef the
  builder writes for the whole bar. When a staff changes clef mid-bar the source sequence is kept in
  `midbar_clefs[staff]` and `clef` holds the resolved choice: the clef with the smaller worst-case
  ledger stack for that bar's notes, ties keeping the bar-start clef (Guitar Pro stores one clef per
  bar). The extractor records this as a warning.
- `time` is per bar. Capacity is `3840 * numerator / denominator`; a quarter note is 960 ticks.
- `key.accidentals` is signed: sharps positive, flats negative. `mode` is `Major` or `Minor`; mode does
  not change extracted MIDI pitches.
- Duration values: `whole`, `half`, `quarter`, `eighth`, `16th`, `32nd`, `64th`.
- `dots` is 0, 1 or 2. Optional `tuplet` is `[numerator, denominator]`; ticks multiply by den/num.
- `grace: true` makes the event consume zero ticks. `kind` is `note` or `rest`. A grace beat's own
  `dur` is not written literally: alphaTab's exporter would store every grace beat with an eighth
  rhythm, which prints longer than a 16th principal. The builder rewrites each grace beat's rhythm
  to a 32nd (64th when the principal is a 64th or shorter) so the printed grace is always shorter
  than the note it decorates; the audit checks this (`grace rhythm < principal ticks`).
- Note `midi` is the **written pitch before ottava and instrument transposition**. `name` is written
  pitch for review; the builder uses MIDI. `clef`, accidental and atom evidence may be retained for
  diagnostics. When the source prints a letter/accidental, keep `letter` (`C`..`B`), `acc` (-2..2)
  and `oct` so the builder can rewrite the GP spelling; otherwise alphaTab spells by key signature.
- Lyrics attach to a note event on the track's first staff: `lyric` is one syllable string, `lyrics`
  is an array of verse strings (`["Hel", "嗨"]`); when both are present `lyrics` wins. The builder
  fills beat lyrics; alphaTab's exporter also writes one track-level GPIF `<Lyrics>` line per verse
  starting at the first bar with text, and the independent audit compares those lines.
- Note articulations: `staccato: true` and `accent: "normal" | "heavy" | "tenuto"`. The builder writes
  them as GPIF `<Accent>` bits (staccato 1, heavy 4, normal 8, tenuto 16).
- Event `x` and note `cx` identify the chord member a tie refers to: the builder matches
  `|note.cx − tie.from.x| < 2` with equal midi, so distinct events need `cx` values at least 2 apart.
  Extracted models use pixel x; Audiveris-derived models use synthetic 4-unit spacing.

Every voice of every staff in every bar must fill its capacity exactly (a staff without `voices` is
one voice). The builder rejects invalid tick sums. An underfull bar is not automatically an implicit
rest; prove it against the source.

## Marks

- `ties`: `{from: {bar, staff, midi, x, voice?}, to: {bar, staff, midi, x, voice?}}`. Coordinates
  identify the exact chord member. Same-pitch arcs are candidates, not proof of ties. GP ties cannot
  cross staves, so `from.staff` and `to.staff` must match: a continuation printed on the other staff
  belongs to the origin note's staff. Include `voice` on both ends when the pitch occurs in more than
  one voice so the tie picks the right note.
- `dynamics`: `{bar, staff, event, value, x}`, plus optional `voice` (default 0). Values `ppp`
  through `fff`. A mark persists on its own staff and voice until the next mark; it does not
  automatically affect the other staff. When one printed dynamic governs two voices of the same
  staff at that point, write it once per voice at the same beat.
- `free_text`: `{bar, staff, voice?, event, text}`. Printed expression words and performance
  directions that are not a dynamic or tempo word (`cresc.`, `dim.`, `sempre pianissimo …`,
  `Attacca subito il seguente`). The builder sets it as the beat's text and the GPIF exporter writes
  `<FreeText><![CDATA[…]]></FreeText>` on that beat; alphaTab draws it above the staff of the beat,
  so attach it to the nearest staff (bass staff for a word printed between the grand-staff staves).
  The audit compares the text of every beat with this list.
- `hairpins` / `dims`: `{staff, type, beats: [{bar, event}], ...}`; `type` is `cresc` or `decresc`.
  Each beat entry may carry `voice` (default 0, or the mark's `voice`). A `dims` word line
  (`cresc.` / `dim.` + dashed line) is a system mark like the sustain pedal: its range runs from
  the leftmost word letter (`x0`) to the right end of the line (`x1`), and the beats are every
  event of that staff framed inside — on a grand staff write one entry per staff with the same
  `type` / `x0` / `x1` / `text` (rests inside the range stay listed).
- `ottavas`: `{staff, direction, beats}`. `direction: up` adds 12 to sounding MIDI and displays `8va`;
  `down` subtracts 12 and displays `8vb`. Rest events need no ottava property. Beat entries may
  carry `voice` (default 0).
- `arpeggios`: `{bar, staff, event, direction}`, plus optional `voice` (default 0). `direction` is
  the printed arrowhead side in the source: `up` = arrowhead at the top, chord rolled low to high;
  `down` = arrowhead at the bottom. GPIF/alphaTab name the low-to-high roll `Down`, so the builder
  writes `Down` for `up` and the audit expects the same (naming and duration scale:
  `techniques.md` → Arpeggio direction and duration scale). `null` (arrowhead without a body) falls
  back to `up` with a builder warning. A printed score has no roll speed: the builder sets
  alphaTab's `brushDuration` to a quarter of the event's own tick value (dots and tuplets
  included, e.g. quarter chord → 240), floored at GP's minimum (alphaTab 60 = GP 30) and capped at
  an eighth note (alphaTab 480 = GP 240 on GP's 480/quarter scale), so a half- or whole-note chord
  stores 240. The audit expects the GPIF-stored duration that follows from it,
  `max(30, min(240, ticks / 8))` (quarter chord → 120, half/whole chord → 240, 32nd chord → 30).
- `pedals`: `{bar, ratio, type}`, optional `staff`, where `type` is `down` or `up`, ratio is within
  `[0, 0.999]`. In a single-piano score the marker belongs to the bass (lower) staff; in a multi-part
  score it defaults to the lower staff of the first multi-staff part, or the last staff overall, and
  an explicit `staff` overrides that target. `ratio` is a beat position inside the bar (beat tick /
  bar ticks), never a bar-width proportion. How printed `Ped.` text, release hooks, pedal changes and
  cross-bar or whole-bar pedals map to ratios is defined in `pdf-transcription.md` ("Sustain pedal
  range", under Faithful-reading rules); a release and re-press on one beat is written as `up` at
  `ratio − 0.001` and `down` at the beat ratio (Guitar Pro keeps one pedal marker per position).
- `tempo`: `{bar, bpm, note?, ratio?, text?}`. `bpm` is the printed metronome number **of the
  printed note value** `note` — `eighth`, `quarter` (default), `dotted_quarter`, `half`,
  `dotted_half`: a printed ♪ = 102 is `{bpm: 102, note: "eighth"}`, never `{bpm: 51}`. The builder
  plays it at `bpm ×` the note's quarter factor and rewrites the GPIF value from alphaTab's
  `<Value>N 2</Value>` to GP's own `<Value>N R</Value>` (R = reference index: 1 eighth, 2 quarter,
  3 dotted quarter, 4 half, 5 dotted half; `Gp7Exporter` has no reference field). `ratio` (`0`–`1`,
  default 0) puts the change inside the bar (a tempo word printed over beat 3 of 4/4: `0.5`).
  `text` holds printed tempo words (written as a CDATA `<Text>` before `<Value>` so Guitar Pro
  displays them; `postProcessGpif` produces it — see `gpif-quirks.md`, Tempo text order). A tempo
  word printed without a metronome number (`Grave`, `Largo`, `Lento`, `Adagio`, `Andante` …) is
  still a `tempo` entry: give it the `bpm` its meaning calls for, consistent with the surrounding
  tempi (`pdf-transcription.md`, Tempo words and metronome note value); `rit.`/`ritardando` and a
  plain `a tempo` with no tempo change before it stay `free_text`. If absent, the builder uses 120
  with a warning; prefer an explicit value.
- `master`: optional `repeatStart: [bar]`, `repeatEnd: [{bar, count}]`,
  `alternateEndings: [{bar, value}]`, `doubleBars: [bar]`,
  `sections: [{bar, marker, text}]` (rehearsal/section letters such as `A`, `B`, `Intro`: `marker`
  is the printed letter, `text` an optional label; the builder sets `masterBar.section` and the
  audit compares GPIF `<Section><Letter>…</Letter><Text>…</Text></Section>`),
  `tripletFeels: [{from, to, value}]` (inclusive bar range on one swing feel: `value` is an
  alphaTab `TripletFeel` name — `Triplet8th` for 8th-note swing, `Triplet16th` for 16th-note swing,
  `Dotted8th`, `Dotted16th`, `Scottish8th`, `Scottish16th`. Read the printed symbol, not the bar's
  subdivision: two 16ths under a triplet bracket engraved as triplet `[eighth + sixteenth]` is
  16th swing = `Triplet16th`, not `Triplet8th`; the builder writes `<TripletFeel>` on every bar in
  the range and the audit compares each bar's GPIF value),
  `fermatas: [{bar, type, offset}]` (where `type` is `Short`/`Medium`/`Long` and `offset` is the tick
  from the start of the bar to the event carrying the fermata, quarter = 960), and
  `directions: [{bar, direction}]` for jumps and navigation markers. `direction` is an alphaTab
  `model.Direction` name: markers `TargetSegno`, `TargetSegnoSegno`, `TargetCoda`, `TargetDoubleCoda`,
  `TargetFine`; jumps `JumpDaCapo`, `JumpDaCapoAlCoda`, `JumpDaCapoAlFine`, `JumpDaCapoAlDoubleCoda`,
  `JumpDalSegno`, `JumpDalSegnoAlCoda`, `JumpDalSegnoAlFine`, `JumpDalSegnoAlDoubleCoda`,
  `JumpDalSegnoSegno`, `JumpDalSegnoSegnoAlCoda`, `JumpDalSegnoSegnoAlFine`, `JumpDaCoda`,
  `JumpDaDoubleCoda`. The GPIF `<Jump>` text drops alphaTab's `l` (`JumpDalSegno` → `DaSegno`,
  `JumpDalSegnoAlCoda` → `DaSegnoAlCoda`) while `JumpDaCoda` stays `DaCoda`; the audit applies the
  same mapping and accepts only `Target*`/`JumpDa*`. Encode navigation the way alphaTab plays it:
  `D.S. al Coda` at bar N is `JumpDalSegnoAlCoda` at N, `TargetSegno` at the segno bar, `TargetCoda`
  at the coda bar, and `JumpDaCoda` at the bar holding `To Coda` (the play-until point).
  Guitar Pro's own UI calls that last jump **Da Coda** (it has no separate "To Coda" direction);
  alphaTab renders the same `JumpDaCoda` as "To Coda", so the two previews label it differently
  while the GPIF is identical. `TargetCoda` displays the coda sign 𝄌, `TargetSegno` the segno 𝄋.
  What is filled automatically depends on the extractor: the SMuFL text-layer path detects repeat
  start/end, endings, section double barlines and fermatas; the fontless-vector path detects section
  double barlines only (first stroke position at the bar's right edge); the Audiveris MusicXML
  converter fills repeat start/end, double bars and fermatas and drops ending brackets unless asked to
  keep them. Neither automatic path fills `directions` — review spot-checks against the source.
  Note `repeatStart` is the bar that carries the repeat sign at its left, `doubleBars` the bar whose
  right barline is the double line.
- `text_marks` (informational): `{kind, text, bar, page, x, y}` with `kind` such as `rehearsal`,
  `expression`, `jump` (D.S./D.C./Fine/To Coda), `segno`, `coda`. Not written to GP.
- `slurs`: `{page, x0, x1, from_bar, to_bar, from_staff, to_staff, from_midi, to_midi, from_x, to_x}`,
  optional `from_voice`/`to_voice`; any field may be null when that endpoint was not resolved. The
  builder writes each slur as a GPIF legato chain: it finds the source and destination events by bar
  + staff + written midi + `from_x`/`to_x` (±2 px) and, when present, `from_voice`/`to_voice`, and
  requires both in one staff voice, then sets `isLegatoOrigin = true` on every beat of that voice
  from the source beat up to (not including) the destination beat (the exporter writes
  `<Legato origin="true"/>` there and `origin="false" destination="true"` on the destination beat).
  Unresolved slurs are skipped with a warning (`slursSkipped`); endpoints not found in one voice or
  not in order throw. Two slurs that meet on one beat form one continuous chain in Guitar Pro, so the
  audit compares the set of origin beats per (staff, voice) derived from the model's `slurs`, not the
  slur count; slurs that do not share a beat keep their separate `<Legato origin="true"/>` runs.
- `unresolved_arcs` (informational): `{page, x0, x1, reason}` for curves that could not be tied or
  called a slur.
- `unsupported_marks`: recognized source marks with no builder field — `{kind, detail, ...}` such as
  `kind: "dynamic", detail: "sfp"` or `kind: "articulation", detail: "staccatissimo"`. Review and
  enter in Guitar Pro by hand; nothing silently disappears without this entry or a warning.

`<skill>/examples/pdf_score_example.json` covers the classic piano model,
`examples/pdf_score_multivoice.json` adds multi-voice staff bars and slurs, and
`examples/pdf_score_multitrack.json` covers `meta.parts`, a Bb clarinet track with transposition and
lyrics. Run `node <skill>/scripts/selfcheck.mjs` after changing the schema, rules, builder or audit.
