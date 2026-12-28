# IR schema — `guitar-pro-ir/1`

The IR is plain JSON produced by `gp_read --json` and consumed by `gp_compile` (`.json` input).
Only the fields listed here are understood; unknown fields are ignored.

## Contents

- Top level
- Track
- Bar
- Beat
- Note (marks, bend)
- Worked example (drop D, 2 bars + simile)
- Validation rules enforced

## Top level

| Field | Type | Notes |
| --- | --- | --- |
| `format` | string | `"guitar-pro-ir/1"` (a mismatch only prints a warning) |
| `title`, `artist`, `album` | string | `""` allowed |
| `tempo` | integer | BPM written as the initial tempo automation (alphaTab needs ≥ 1; typical 40–240) |
| `tracks` | array | `gp_compile` MVP accepts exactly **1** track; `gp_read` returns all tracks |

## Track

| Field | Type | Notes |
| --- | --- | --- |
| `name` | string | track name shown in Guitar Pro |
| `program` | integer 0–127 | General MIDI program (0-based): 24 nylon, 25 steel acoustic, 27 clean electric, 29 overdriven, 30 distortion, 32–39 bass, 0 piano |
| `tuning` | array of MIDI ints, low → high | standard guitar `[40,45,50,55,59,64]` = E2 A2 D3 G3 B3 E4; 7-string adds a low B (35) at the front; drop D lowers index 0 to 38. Non-stringed (piano) tracks read from GP keep the tuning GP stores on their staves (guitar on the treble staff, 5-string bass on the bass staff) — see `gpif-quirks.md` |
| `capo` | integer | fret number of capo (0 = none); sounding MIDI = `tuning[nStrings - string] + fret + capo` |
| `fretCount` | integer | frets on the instrument (default 24; 22 on many guitars) |
| `showStandardNotation` | boolean, optional | `false` hides the standard-notation staff (TAB-only score); default shown |
| `showTablature` | boolean, optional | `false` hides the TAB staff; default shown |
| `bars` | array | one entry per bar, including empty / simile bars |

## Bar

| Field | Type | Notes |
| --- | --- | --- |
| `time` | string `"N/D"` | e.g. `"4/4"`, `"3/4"`, `"6/8"`, `"7/8"` |
| `key` | string | major `"C" "G" "D" "A" "E" "B" "F#" "C#" "F" "Bb" "Eb" "Ab" "Db" "Gb" "Cb"`; minor appends `m` (`"Am"`, `"C#m"`, `"Bb"` is major, `"Bbm"` minor) |
| `tripletFeel` | string, optional | `triplet8th` `triplet16th` `dotted8th` `dotted16th` `scottish8th` `scottish16th`; omit for straight. `triplet16th` = 16th-note swing (a pair of 16ths played as triplet eighth + sixteenth; printed as two 16ths with a triplet bracket), `triplet8th` = 8th-note swing |
| `simile` | string, optional | `"simple"` = repeat previous bar (`firstOfDouble` / `secondOfDouble` also read from files); keep `voices: []` |
| `voices` | array of beat arrays | `[[beat, ...]]`; voice 1 first; an empty / simile bar has `[]` |

A bar whose `voices` is empty (and no `simile`) is written as an empty bar (four `-1` voice slots).

## Beat

| Field | Type | Notes |
| --- | --- | --- |
| `duration` | string | `whole` (3840), `half` (1920), `quarter` (960), `eighth` (480), `16th` (240), `32nd` (120), `64th` (60); ticks shown for a quarter = 960 |
| `dots` | 0, 1, 2 | multiply ticks by 1.5 / 1.75 |
| `tuplet` | `[num, den]` | e.g. `[3, 2]` eighth-note triplet, `[5, 4]`, `[3, 2]` on 16ths; ticks × den / num |
| `dynamic` | string, default `mf` | `ppp pp p mp mf f ff fff` (any alphaTab `DynamicValue` name) |
| `grace` | `"onBeat"` or `"beforeBeat"` | marks the beat as a grace beat holding grace notes; it is written before the main beat and consumes **0** ticks |
| `arpeggio` | `"down"` or `"up"` | on chords; optional `arpDur` (GP's own arpeggio duration, 480 ticks per quarter, e.g. 226 — half of alphaTab's 960-scale `brushDuration`) |
| `brush` | `"up"` or `"down"` | brush/strum stroke on chords; optional `brushDur` (e.g. 30) |
| `notes` | array | `[]` = rest; one note = single note; several notes = chord (one per string) |

## Note

| Field | Type | Notes |
| --- | --- | --- |
| `string` | integer 1..nStrings | 1 = highest-pitched string / top tab line. Omit (with `fret`) for a non-stringed / piano note |
| `fret` | integer 0..fretCount | 0 = open string. Omit for a non-stringed note |
| `midi` | integer | sounding MIDI (C4 = 60). Optional on input for stringed notes — if omitted it is derived from `tuning[nStrings - string] + fret + capo`; if present it must match or validation fails. **Required** for non-stringed notes |
| `marks` | object, optional | see below |

A non-stringed note is written as `{"midi": 79}` (no `string`/`fret`) — this is how `gp_read`
reports notes of piano / pitched staves. `gp_read`, `gp_verify`, `validateIr` and
`structuralCheck` accept them; `gp_compile` (alphaTex path) is stringed-only.

### `marks`

| Key | Values | Meaning |
| --- | --- | --- |
| `letRing` | `true` | let ring |
| `palmMute` | `true` | palm mute |
| `dead` | `true` | dead note (X) |
| `ghost` | `true` | anti-accent / ghost note |
| `tap` | `true` | tapping (`{tt}` applies to the whole beat) |
| `accent` | `"normal"` / `"heavy"` / `"tenuto"` | accent level |
| `staccato` | `true` | staccato dot (GPIF accent flag 1) |
| `vibrato` | `"slight"` / `"wide"` | vibrato |
| `tie` | `"start"` / `"stop"` / `"both"` | tie: start = origin only, stop = destination only, both = a middle note of a chain. Tied notes must repeat the same string/fret as the note they continue |
| `hopo` | `"start"` / `"stop"` / `"both"` | hammer-on / pull-off chain; emit `start`/`both` on every note that is the origin of the next one; alphaTab infers the destination |
| `slideIn` | `"below"` / `"above"` | slide into this note from below / above |
| `slideOut` | `"shift"` / `"legato"` / `"up"` / `"down"` / `"pickDown"` / `"pickUp"` | slide out of this note (shift = no legato, legato, slide out upwards/downwards, pick slide down/up) |
| `harmonic` | `{ "type": "natural"\|"artificial"\|"pinch"\|"tap"\|"semi"\|"feedback", "fret": 12 }` | harmonic; `fret` is the harmonic fret value (touch fret). For natural harmonics it defaults to the played fret; for artificial harmonics it is the harmonic offset (e.g. 12) |
| `bend` | object (below) | bend curve |

### `bend`

All values are Guitar Pro's own units: **100 = whole tone (2 semitones)**, 50 = half tone, 25 = quarter
tone; offsets are percentages (0–100) of the beat duration.

| Key | Default | Meaning |
| --- | --- | --- |
| `origin` / `originOffset` | 0 / 0 | bend value at the start (pre-bend if > 0) |
| `middle` | = `destination` | bend value at the two middle points |
| `middleOffset1` / `middleOffset2` | 0 / `middleOffset1` | start/end offsets of the middle plateau (equal for a single peak) |
| `destination` / `destinationOffset` | — / 100 | final bend value and its offset |

Example: plain rise to a half tone — `{"origin":0,"destination":50}`. The canonical full/half-tone
bend and bend-with-release shapes that round-trip exactly are listed in `gpif-quirks.md`
("Bend shapes"); stick to those.

## Worked example (drop D, 2 bars + simile)

```json
{
  "format": "guitar-pro-ir/1",
  "title": "Drop D Test", "artist": "", "album": "", "tempo": 96,
  "tracks": [{
    "name": "Acoustic Guitar", "program": 25,
    "tuning": [38, 45, 50, 55, 59, 64], "capo": 0, "fretCount": 22,
    "bars": [
      { "time": "4/4", "key": "D", "voices": [[
        { "duration": "quarter", "notes": [
          { "string": 6, "fret": 0, "marks": { "letRing": true } },
          { "string": 5, "fret": 2, "marks": { "letRing": true } },
          { "string": 4, "fret": 2, "marks": { "letRing": true } }
        ]},
        { "duration": "quarter", "notes": [] },
        { "duration": "quarter", "dots": 1, "dynamic": "f", "notes": [
          { "string": 5, "fret": 5, "marks": { "bend": { "origin": 0, "middle": 50, "middleOffset1": 12, "middleOffset2": 12, "destination": 100, "destinationOffset": 25 } } }
        ]},
        { "duration": "eighth", "notes": [ { "string": 1, "fret": 0, "marks": { "tie": "start" } } ] }
      ]]},
      { "time": "4/4", "key": "D", "voices": [[
        { "duration": "eighth", "notes": [ { "string": 1, "fret": 0, "marks": { "tie": "stop" } } ] },
        { "duration": "half", "notes": [ { "string": 3, "fret": 9, "marks": { "harmonic": { "type": "natural" } } } ] },
        { "duration": "quarter", "notes": [] },
        { "duration": "eighth", "notes": [] }
      ]]},
      { "time": "4/4", "key": "D", "simile": "simple", "voices": [] }
    ]
  }]
}
```

Bar 1 ticks: 960 + 960 + 1440 (dotted quarter) + 480 = 3840. Bar 2: 480 + 1920 + 960 + 480 = 3840.

## Validation rules enforced

- Each bar voice's tick total equals the bar capacity derived from `time`.
- `string` within `1..tuning.length`, `fret` within `0..fretCount`.
- `midi` (when given) equals `tuning[nStrings - string] + fret + capo`.
- Non-stringed notes (no `string`/`fret`): `midi` must be an integer 0–127; string/fret/tuning
  checks are skipped for them.
- After compiling, the file is re-parsed from its `score.gpif` and diffed against the IR event by
  event: duration, dots, tuplet, dynamic, grace, arpeggio/brush (+durations), note count, string,
  fret, midi and every mark (with tolerances only for bend-offset rounding and grace-beat duration).
