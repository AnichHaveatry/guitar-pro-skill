# Techniques — IR ↔ alphaTex ↔ GPIF

Reference for maintainers of `scripts/gp_lib.mjs`. Everything here was verified against
`example.gp` (Guitar Pro 8.1.2 GPIF) and alphaTab 1.9.0.

## Contents

- Guitar Pro 7/8 container
- Note-level techniques (GPIF ↔ IR ↔ alphaTex)
- Beat-level techniques
- alphaTab 1.9.0 `Gp7Exporter` quirks handled by `postProcessGpif`
- alphaTab model notes (for maintainers)

## Guitar Pro 7/8 container

- `.gp` is a zip. `Content/score.gpif` is XML; other entries: `VERSION`, `Content/BinaryStylesheet`,
  `Content/PartConfiguration`, `Content/LayoutConfiguration`, optional `Content/Preferences.json`,
  `Content/Stylesheets/*`, `Content/ScoreViews/*`, backing-track audio.
- `String` index in GPIF runs **0 = lowest string → 5 = highest string** for a 6-string guitar
  (opposite of the UI / IR / alphaTex numbering where string 1 = highest). `stringNo = nStrings - index`.
- `Midi` is the sounding pitch (`tuning[index] + fret + capo`). For harmonics GP still stores the
  *fretted* pitch here (natural harmonic 4th string, 12th fret → `Midi 62`, sounds D5).
- Track tuning lives in `Track/Staves/Staff/Properties/Property[@name="Tuning"]/Pitches`
  (`40 45 50 55 59 64`, low → high). `CapoFret/Fret`, `FretCount/Number` (GP writes `<Number>`;
  alphaTab writes `<Fret>`), `Transpose/Octave -1` on guitar tracks (written pitch = sounding + 12).

## Note-level techniques (GPIF ↔ IR ↔ alphaTex)

| Technique | GPIF | IR `marks` | alphaTex |
| --- | --- | --- | --- |
| Let ring | `<LetRing/>` | `letRing: true` | `{lr}` |
| Palm mute | `Property PalmMuted` (`<Enable/>`) | `palmMute: true` | `{pm}` |
| Dead note | `Property Muted` | `dead: true` | `{x}` |
| Ghost / anti-accent | `<AntiAccent>Normal</AntiAccent>` | `ghost: true` | `{g}` |
| Tapping | `Property Tapped` | `tap: true` | `{tt}` (beat property) |
| Accent normal | `<Accent>8</Accent>` | `accent: "normal"` | `{ac}` |
| Accent heavy | `<Accent>4</Accent>` | `accent: "heavy"` | `{hac}` |
| Tenuto | `<Accent>16</Accent>` | `accent: "tenuto"` | `{ten}` |
| Staccato | `<Accent>1</Accent>` | `staccato: true` | `{st}` |
| Vibrato slight / wide | `<Vibrato>Slight\|Wide</Vibrato>` | `vibrato: "slight"\|"wide"` | `{v}` / `{vw}` |
| Tie | `<Tie origin="true" destination="false"/>` | `tie: "start"\|"stop"\|"both"` | fret `-` on the tied note (`-.6`, `(-.1 -.4)`) |
| Hammer-on / pull-off | `Property HopoOrigin` / `Property HopoDestination` | `hopo: "start"\|"stop"\|"both"` | `{h}` on the origin note (destination inferred) |
| Slide out: shift | `Property Slide` `Flags` bit 1 | `slideOut: "shift"` | `{ss}` |
| Slide out: legato | bit 2 | `slideOut: "legato"` | `{sl}` |
| Slide out: downwards | bit 4 | `slideOut: "down"` | `{sod}` |
| Slide out: upwards | bit 8 | `slideOut: "up"` | `{sou}` |
| Slide in: from below | bit 16 | `slideIn: "below"` | `{sib}` |
| Slide in: from above | bit 32 | `slideIn: "above"` | `{sia}` |
| Pick slide down / up | bit 64 / 128 | `slideOut: "pickDown"\|"pickUp"` | `{psd}` / `{psu}` |
| Natural harmonic | `Property HarmonicType` `Natural`, `HarmonicFret` | `harmonic: {type: "natural", fret}` | `{nh}` |
| Artificial harmonic | `HarmonicType` `Artificial`, `HarmonicFret` | `harmonic: {type: "artificial", fret}` | `{ah 12}` |
| Other harmonics | `Pinch` / `Tap` / `Semi` / `Feedback` | `pinch` / `tap` / `semi` / `feedback` | `{ph 12}` / `{th 12}` / `{sh 12}` / `{fh 12}` |
| Bend | `Property Bended` + `BendOriginValue`, `BendOriginOffset`, `BendMiddleValue`, `BendMiddleOffset1`, `BendMiddleOffset2`, `BendDestinationValue`, `BendDestinationOffset` | `bend: {origin, originOffset, middle, middleOffset1, middleOffset2, destination, destinationOffset}` | `{be (offset value ...)}` — offset 0–60 (`GPIF offset × 0.6`), value in quarter-tones (`GPIF value ÷ 25`) |

Bend units: GPIF values 25 = quarter tone, 50 = half tone, 100 = whole tone. Offsets 0–100 %.
alphaTab `BendPoint` uses offset 0–60 and value in quarter tones; its exporter maps back with
`× 25` and `÷ 0.6`.

Slides: a note can have both "in" and "out" parts (e.g. `Flags 18 = 16 + 2` = in from below + legato
slide out). GP draws a single slide line to the next note on the same string; IR stores the out part
on the note where the slide starts. Example: 6弦4品→5品→6品→7品 32nds are `slideOut: "legato"` on
fret 4/5/6 (fret 4 also has `slideIn: "below"`), and `slideOut: "up"` on fret 7.

## Beat-level techniques

| Technique | GPIF | IR | alphaTex |
| --- | --- | --- | --- |
| Tuplet | `Rhythm/PrimaryTuplet num den` | `tuplet: [num, den]` | `{tu 3}` (= 3:2) or `{tu 5 2}` |
| Dots | `Rhythm/AugmentationDot count` | `dots: 1\|2` | `{d}` / `{dd}` |
| Grace notes | `<GraceNotes>OnBeat\|BeforeBeat</GraceNotes>` on its own beat | `grace: "onBeat"\|"beforeBeat"` on the grace beat (consumes 0 ticks) | `{gr ob}` / `{gr bb}` |
| Arpeggio down / up | `<Arpeggio>Down\|Up</Arpeggio>` + `XProperty 687931393` (GP duration: 480 ticks/quarter, 30..480 = 64th..quarter), `687931394` = 1 | `arpeggio: "down"\|"up"`, `arpDur` (GP value, e.g. 226) | `{ad N}` / `{au}` (alphaTab ticks, 960/quarter = 2 × `arpDur`, e.g. `{ad 452}`) |
| Brush up / down | `Properties/Property Brush/Direction` + `XProperty 687935489` (duration ticks), `687935490` = 1 | `brush: "up"\|"down"`, `brushDur` (alphaTab scale) | `{bu 30}` / `{bd}` |
| Dynamic | `<Dynamic>MF</Dynamic>` | `dynamic: "mf"` | `{dy mf}` (alphaTab default is `f`, so the compiler always emits it) |
| Simile | `Bar/SimileMark Simple` + `Voices -1 -1 -1 -1` | `simile: "simple"`, `voices: []` | not expressible → set on the alphaTab model and strip beats from the GPIF |
| Triplet feel | `MasterBar/TripletFeel Triplet16th` | `tripletFeel: "triplet16th"` | set on the alphaTab model (`MasterBar.tripletFeel`); `Triplet16th` = 16th swing (two 16ths = triplet eighth+sixteenth), `Triplet8th` = 8th swing |

### Arpeggio direction and duration scale

- **Direction**: GPIF `Down` (alphaTab `ArpeggioDown`, 4) is the low-to-high roll, drawn with the
  arrowhead at the top pointing up; `Up` (3) is the high-to-low roll (arrowhead at the bottom).
  alphaTab's brush renderer and GPIF writer use case 3/4 the same way. A printed up-arrow maps to
  `Down` (see `pdf-transcription.md` for the reading rule).
- **Duration**: GP's arpeggio duration (`XProperty 687931393`) counts **480 ticks per quarter**
  (30..480 = 64th..quarter, GP6 `setByGP6Standard`; `687931394` = 1), while alphaTab's
  `Beat.brushDuration` / `{ad N}` counts 960. Values above 480 are outside GP's range, so nothing
  may store more than alphaTab 960 / GP 480. IR `arpDur` keeps GP's value: `irFromAlphaTab` divides
  by 2 and `alphaTexFromIr` multiplies by 2. `Gp7Exporter` writes arpeggio durations under the brush
  id (`687935489`) and on the 960 scale; `postProcessGpif` rewrites the ids and halves the value
  (`alphaTab 360 → 180`). Copying the alphaTab value straight through makes the roll twice as long
  as intended when opened in Guitar Pro. `brushDur` stays on alphaTab's 960 scale.
- The PDF builder's roll speed for a printed arpeggio is a model-contract rule: a quarter of the
  event's tick value, floored at alphaTab 60 / GP 30 and capped at an eighth note (alphaTab 480 /
  GP 240, inside GP's 30..480 range and never longer than an eighth) (`pdf-model-schema.md`,
  `arpeggios`).

## alphaTab 1.9.0 `Gp7Exporter` quirks handled by `postProcessGpif`

1. **Artificial harmonics** — importer multiplies the sounding pitch by an octave: `example.gp`
   4弦15品 (D3+15 = F4, MIDI 65) came back as MIDI 77 / F5. Recompute MIDI from
   `tuning[index] + fret + capo`, rewrite `ConcertPitch` (GP octave = `floor(midi/12)`) and
   `TransposedPitch` (`floor((midi - transposeOctave*12 - chromatic)/12)`), and add the missing
   `Property name="Harmonic"><Enable/></Property`.
2. **XProperty ids and arpeggio duration scale** — alphaTab writes arpeggio durations under the brush id (`687935489`). Rewritten
   to GP's arpeggio ids (`687931393` duration, `687931394` = 1) and brush ids (`687935489`,
   `687935490`), with the value halved into GP's 480-ticks-per-quarter scale (see "Arpeggio
   direction and duration scale" above).
3. **Empty / simile bars** — alphaTab always needs a rest beat; its GPIF then contains a voice/beat.
   Stripped to `<Voices>-1 -1 -1 -1</Voices>` with the voice/beat/note elements removed.
4. **Sound program** — `Sounds/Sound/MIDI/Program` is written from the default program before the
   model patch (25) while `Path` and the Sound automation use the real one. Patched from IR.
5. **FretCount** — hard-coded `<Fret>24</Fret>`; rewritten to `<Number>fretCount</Number>`.
6. **Tuning/Instrument** — written as `Bass` for standard tuning; rewritten to `Guitar` (or `Bass`
   for programs 32–39).

### Accepted quantisation (reported as warnings, not patched)

Middle bend offsets to 1/60 steps (12 → 12.5 %); grace-beat duration copied from the following beat
(e.g. 32nd → eighth; the grace flag and its notes are preserved). What recompiling does not carry
over from the source is listed in `SKILL.md` → Known limits.

## alphaTab model notes (for maintainers)

- The model API (`new alphaTab.model.Score()` etc.) needs `score.finish(settings)` before
  `new alphaTab.exporter.Gp7Exporter().export(score, settings)`.
- `MasterBar.keySignature` has a setter that requires the master bar to be linked to a score
  (add it with `score.addMasterBar(mb)` first, or set keys by patching the GPIF/text).
- `score.tempo` is a getter in alphaTab 1.9 (tempo lives in `masterBars[0].tempoAutomations`);
  the initial tempo comes from the alphaTex `\tempo` header — do not assign `score.tempo`. Add a
  tempo automation with `M.Automation.buildTempoAutomation(false, ratioPosition, value, reference)`
  (reference index and GPIF `<Value>` semantics: `notation-marks.md`, Tempo).
- **alphaTex inline meta is bar-start only**: `\tempo …` placed before a bar line takes effect at
  that bar's start (ratio 0) only. For mid-bar tempo changes or two tempo marks in one bar, patch
  the tempo map after `importAlphaTex`: clear every `masterBars[i].tempoAutomations` and push one
  `M.Automation.buildTempoAutomation(false, ratio, bpm, 2)` per printed mark onto its bar (reference
  2 = quarter). A meter change works as inline meta before the bar line (`\ts 2 4 ` on the 2/4 bar,
  `\ts 4 4 ` on the next bar).
- `score.stylesheet.hideDynamics = true` hides dynamic marks in the rendered SVG/TAB preview.
- Non-stringed notes: set `note.octave = floor(midi/12)`, `note.tone = midi%12` and leave
  `note.string`/`note.fret` unset (`NaN`); `note.isPiano` is then true.
- Setting note techniques directly on the alphaTab model (ties, hammer-on/pull-off, slides,
  vibrato, palm mute, let ring, bend points, beat legato slurs, `track.name` / `track.shortName`)
  when a score is built without IR: `gpif-quirks.md` → alphaTab model / exporter notes and
  "Technique encodings that round-trip exactly".
- alphaTab internal `note.string` is reversed relative to IR/alphaTex: `note.string = nStrings -
  IR.string + 1` (alphaTab 1 = lowest, nStrings = highest; IR/alphaTex 1 = highest). GPIF
  `<String>` is 0-based from the lowest string; the exporter writes `note.string - 1`, and
  `getStringTuning` resolves `tuning[len - (string-1) - 1]`. The IR's `string` stays 1 = highest
  (see `ir-schema.md`).
- **Equal voice count per staff**: `Voice._chain` links a bar's last beat to
  `nextBar.voices[this.index]` — if a bar has fewer voices than the next bar, `score.finish()` /
  rendering throws `Cannot read properties of undefined (reading 'beats')`. Give every bar of a
  staff the same number of voices (pad with an empty rest voice, e.g. two voices everywhere).
- `\tuning` in alphaTex lists strings **highest → lowest** using scientific pitch names (`E4 B3 G3
  D3 A2 E2`) even though the model stores `stringTuning.tunings` and GPIF `Pitches` low → high.
- Percussion (drum-kit) tracks: `track.percussionArticulations`,
  `M.InstrumentArticulation.create(...)`, `note.percussionArticulation`, `note.string = 1`, Neutral
  clef and beam-direction stems — see `gpif-quirks.md` → alphaTab model / exporter notes.
- `\title`, `\artist`, `\album` can be set directly on the score after import; track name and
  `playbackInfo.program` on the track; `masterBar.timeSignature*`, `keySignature`,
  `keySignatureType`, `tripletFeel`; `bar.simileMark`.
- Headless SVG: `new alphaTab.rendering.ScoreRenderer(settings)` with
  `settings.display.layoutMode = alphaTab.LayoutMode.Page` and
  `settings.core.enableLazyLoading = false`; after `await renderer.renderScore(score, [0])` read
  `renderer.canvas.buffer.build()`. Output uses SMuFL font glyphs (`&#...;`) — open it where the
  alphaTab Bravura font is available (browser player) or convert with the font installed.
