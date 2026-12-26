---
name: guitar-pro
license: MIT
description: Read, generate, edit, verify and preview Guitar Pro 7/8 (.gp) scores — guitar tablature and non-stringed piano tracks — with techniques including bends, slides, hammer-on/pull-off, tapping, natural/artificial harmonics, palm mute, let ring, vibrato, grace notes, dead notes, ties, arpeggio, brush/strum, tuplets. Converts MusicXML / alphaTex / legacy GP into .gp and checks correctness. Use whenever the user asks to create, inspect, edit, transcribe, arrange for guitar, or validate a Guitar Pro / .gp / GP7 / GP8 file, or mentions 吉他谱、六线谱、Guitar Pro、TAB 谱、钢琴谱、扒谱、改编成吉他谱.
---

# guitar-pro

Deterministic toolkit for Guitar Pro 7/8 `.gp` files. All editing goes through a JSON intermediate
representation (IR); `.gp` binaries are never edited by hand. Requires Node 18+ (dependencies are
already installed next to these scripts; if `node_modules` is missing run `npm install` in the skill
root once).

## Two different jobs — do not mix them up

- **Transcribe / convert a score faithfully** (转写、还原、转成 .gp): reproduce the source as it is —
  same pitches, rhythm, voices and marks. Do **not** add techniques that are not in the source (no
  bends, slides, hammer-on, let ring … just because a guitarist could play them). You may choose
  the `string`/`fret` positions that make the existing notes comfortable (see
  `references/fretboard-fingering.md`); that changes no pitch. Octave / clef problems (a melody out
  of guitar range, a 8va clef) are resolved with the user before changing the sounding octave.
- **Arrange for guitar** (改成吉他谱 / 编成独奏 / 改编): only when the user asks for an arrangement.
  Then rework the texture for the chosen instrument/style and use its idiomatic techniques (bends,
  slides, hammer-on/pull-off, palm mute, let ring, harmonics, arpeggio, brush …): Workflow E and
  `references/arranging-rules.md`.
- If the request is ambiguous, ask which of the two the user wants instead of guessing.

Scripts live in `scripts/` (resolve relative to this SKILL.md):

| Script | Purpose |
| --- | --- |
| `scripts/gp_read.mjs <file> [--json] [--bar N]` | Parse `.gp` / `.gpif` / `.gp3–.gp5` / `.gpx` / MusicXML → readable summary or IR JSON |
| `scripts/gp_compile.mjs <input> -o <out.gp> [--dump-tex] [--quiet]` | Compile IR JSON / alphaTex / MusicXML / GP → `.gp`, then auto-verify |
| `scripts/gp_verify.mjs <file.gp> [--expect ir.json] [--render out.svg] [--width N]` | Structural invariants, IR event diff, headless SVG preview |
| `scripts/gp_lib.mjs` | Shared library (import from custom scripts when needed): IR/GPIF conversion, `postProcessGpif`, `postProcessPianoGpif` (non-stringed piano tracks), `applyGpRsePatch` (GP8 piano playback fix), `makeSettings`, rendering |
| `scripts/selfcheck.mjs` | Self-check of the toolkit after any change to `scripts/` or `gp_lib.mjs` (compile / read / verify / piano example) |

Always run `gp_compile` or `gp_verify` and read its `PASS` / `ERROR` output before telling the user a
file is done. `PASS` means the re-parsed `.gp` matches the intended IR event-by-event.

## When to read which reference

| Read | When |
| --- | --- |
| `references/ir-schema.md` | writing or editing IR JSON (every field, every mark) |
| `references/techniques.md` | adding a technique to an IR note/beat |
| `references/fretboard-fingering.md` | placing notes on strings/frets — melody boxes, chord grips, clef/octave traps, style-specific fingering |
| `references/arranging-rules.md` | arranging a score for guitar (Workflow E): instrument/style choice, playability limits, solo fingerstyle |
| `references/gpif-quirks.md` | GPIF / alphaTab exporter quirks: piano tracks, RSE playback, `String`/`Fret`, 8va, tempos, ties |
| `references/notation-marks.md` | GPIF snippets + alphaTab API for dynamics, accents, hairpins, 8va, fermatas, pedals, tempo, clef/key/time |
| `references/pdf-transcription.md` | transcribing from an image / vector PDF score (tick assertions, glyph geometry, cross-checks) |

## Workflow A — inspect an existing `.gp`

1. `node scripts/gp_read.mjs song.gp` → human-readable bars with string/fret, pitch and technique tags.
2. `node scripts/gp_read.mjs song.gp --json > song.ir.json` when the score must be edited.
3. `node scripts/gp_verify.mjs song.gp --render song.svg` to check the file and get a visual preview.

## Workflow B — generate a new score from scratch

1. Write an IR JSON file (schema summary below; full reference in `references/ir-schema.md`;
   a real example generated from a GP8 file is in `examples/example.ir.json`).
2. Count the rhythm first: every bar's first voice must fill the bar capacity exactly
   (`whole` 3840, `half` 1920, `quarter` 960, `eighth` 480, `16th` 240, `32nd` 120, `64th` 60 ticks in
   4/4; dots ×1.5 / ×1.75; tuplet `[num, den]` × den/num; grace beats consume 0). `gp_compile`
   validates this before writing.
3. `node scripts/gp_compile.mjs song.ir.json -o song.gp` (add `--dump-tex` to inspect the generated
   alphaTex). Fix every `ERROR` in the IR and rerun.
4. `node scripts/gp_verify.mjs song.gp --expect song.ir.json --render song.svg --width 1100`.
5. Report the output path, event count, warnings, and the SVG preview path to the user.

## Workflow C — edit an existing `.gp`

1. `gp_read --json` → IR JSON.
2. Edit only the bars/beats/notes that should change; keep the remaining objects intact and keep bar
   capacities intact (when adding notes, re-balance durations in that voice).
3. `node scripts/gp_compile.mjs edited.ir.json -o edited.gp` — the built-in verifier compares the
   compiled file against the edited IR.
4. `gp_verify edited.gp --expect edited.ir.json --render edited.svg`.

Limit: recompiling writes a clean MIDI-engine file. RSE sound presets/effect chains, backing audio
and GP8-only view state from the original are not carried over (only relevant when they exist).
State this to the user if the source file used RSE/audio.

## Workflow D — convert another notation

- MusicXML (`.musicxml` / `.mxl`) and alphaTex (`.atex`): `gp_compile <file> -o out.gp`. alphaTab
  assigns string/fret for every note; instrumentation stays whatever the source says (set program /
  track name afterwards via IR if the target must be a guitar).
- MIDI: not imported directly. Convert MIDI → MusicXML first (music21 or MuseScore), then compile.
- Images / PDF: not automated in this MVP. Read the source visually, transcribe into a structured
  text first, then IR/alphaTex and compile; follow `references/pdf-transcription.md` (tick-total
  assertions, independent cross-check, magnified bar crops). OMR packages are only rough drafts
  (see the OMR note there: the one TAB-capable option is ≈ 59% accurate).
- Placing transcribed notes on the fretboard (guitar melody, single line, or any guitar staff →
  TAB): choose `string`/`fret` with `references/fretboard-fingering.md` — check the clef/octave
  first (a treble‑8va clef can push the melody beyond the guitar: ask the user instead of
  transposing), then pick one position box or chord grips instead of piling notes on one string.
- Legacy GP3–GP6: `gp_read` loads them through alphaTab into IR (best effort; some effects may be
  approximated), then compile as in Workflow C.

## Workflow E — arrange a score for guitar (make it playable)

**Step 0 — confirm the instrument and style with the user before arranging** (ask; don't guess):
which guitar and tone (acoustic steel 25 / nylon classical 24 / electric clean 27 / electric
overdriven 29 / distortion 30 / bass), pick or fingerstyle, tuning / capo, difficulty. Acoustic
and electric arrangements use *different technique vocabularies* (e.g. acoustic: fingerstyle
let-ring arpeggios, rolled chords, brush strums, natural harmonics; electric clean: expressive
bends with release, wide vibrato, slide-ins, legato hammer-on/pull-off runs, palm-muted bass notes;
overdriven/distortion: palm-mute chugs, power chords, pinch harmonics, fewer simultaneous notes).
If the user is not available, state the instrument/tone you assume. The rules below and in
`references/arranging-rules.md` (incl. the "Ask first" and solo-fingerstyle sections) apply:


- Melody on strings 1–2 (strings 3–4 only for melody notes below C4), bass roots on strings 4–6
  (open G3/D3/A2 etc. wherever they ring naturally), inner harmony on 2–4.
- At most 6 sounding notes per beat (one per string); keep the fretted chord span ≤ 4 frets
  (≤ 5 only when rolled/arpeggiated or unavoidable); prefer open-position shapes and open strings.
- Think in left-hand positions: anchor on the highest fretted note of the beat (open-string-only
  beats leave the hand free); keep consecutive beats in the same position where possible and do not
  move bass notes up the neck just to shorten a position jump.
- Shift whole phrases by octaves rather than scattering single notes; prefer open strings and
  repeated-position fingerings; avoid consecutive position jumps larger than ~5 frets at speed.
- Reduce dense piano/organ textures to melody + bass + 2–4 chord tones; drop doubled octaves.
- Use the technique vocabulary the file supports: hammer-on/pull-off for same-string legato runs
  (`hopo`), slides (`slideOut`), bends (`bend`), palm mute (`palmMute`), let ring (`letRing`),
  arpeggio / brush on chords (`arpeggio`, `brush`), harmonics (`harmonic`). Where the notes sit on
  the neck — position boxes, chord grips, capo/tuning choices — is in `references/fretboard-fingering.md`.
- Always re-run `gp_compile` (which checks midi/string/fret consistency and bar durations) and inspect
  the rendered SVG or playable preview.

## Workflow F — non-stringed (piano) tracks

Guitar Pro stores piano tracks as two non-stringed staves that still carry the default guitar /
bass tunings on their staff `Tuning` properties. See `references/gpif-quirks.md` for the exact GPIF
layout and why the `Tuning` property must never be removed.

1. Build the score with the alphaTab object model (one track, two staves: treble `Clef.G2`, bass
   `Clef.F4`, `showStandardNotation = true`, `showTablature = false`; notes as
   `note.octave = floor(midi/12)`, `note.tone = midi%12`), call `score.finish(settings)`, export
   with `Gp7Exporter`, then run `postProcessPianoGpif(gpifXml)` **and** `applyGpRsePatch(gpifXml)`
   from `scripts/gp_lib.mjs` on the `Content/score.gpif` entry and repack the container
   (`examples/piano_gp_example.mjs` is a small working demo). `postProcessPianoGpif` also writes a
   `String`/`Fret` position on every note (from `Midi` + the staff tuning); Guitar Pro's MIDI
   engine derives pitch from that position and plays nothing without it. Also read
   `references/notation-marks.md` for dynamics, accents, staccato, hairpins, 8va, fermatas,
   sustain pedal, tempo / clef / key / time changes (GPIF snippets + alphaTab API).
2. Verify with `gp_verify out.gp` (and `gp_read --json` → `--expect` for a round-trip check).
   Non-stringed notes appear in the IR as `{"midi": …}`.
3. **Play-test in Guitar Pro is the real acceptance test** and cannot be done locally: have the
   user open and play the file early (ideally a tiny sample before a long transcription), **in
   both RSE and MIDI sound sources**. A piano file with the tuning property stripped shows all-C
   tuning in GP and will not play. Without `applyGpRsePatch` (alphaTab's `Sounds/Path = Midi/0`,
   no MasterTrack RSE) GP 8 opens the score but plays **no sound** for the piano track; without the
   `String`/`Fret` position on the notes the RSE source plays but MIDI mode is silent. Report that
   to the user early.

## Working method (large jobs)

- Scope first: pages / bars / staves / repeats / techniques, what the target file must be
  (faithful copy, guitar arrangement, both), what cannot be verified locally. Tell the user the
  plan and expected effort before transcribing hundreds of bars.
- Verify the *pipeline* on a minimal probe before scaling up: one tiny file exercising every
  unknown feature (bend shapes, hopo, slides, harmonics, non-stringed notes …) round-tripped
  through `gp_compile` / `gp_verify` (and, for anything GP-specific, opened in Guitar Pro by the
  user). Probe cheap, then batch-build. Never debug a 200-bar file one compile at a time.
- Keep data in cheap editable form (structured text → JSON → generator script → GPIF/IR). Rebuild
  from the script after every fix instead of hand-patching the `.gp`.
- Make verification independent of the generator: assert tick totals per bar, cross-check against
  any raw extraction, build an expected IR and let `gp_verify --expect` diff every event, render
  pages and look at all of them.
- Brush up on the verified-facts docs (`gpif-quirks.md`, `notation-marks.md`, `techniques.md`,
  `arranging-rules.md`, `pdf-transcription.md`) before probing — the canonical bend shapes, tuning rules and rendering
  recipe are already recorded there.

## IR in one screen

```json
{
  "format": "guitar-pro-ir/1",
  "title": "", "artist": "", "album": "", "tempo": 120,
  "tracks": [{
    "name": "Overdriven Guitar", "program": 29, "tuning": [40, 45, 50, 55, 59, 64],
    "capo": 0, "fretCount": 24,
    "bars": [
      { "time": "4/4", "key": "E", "tripletFeel": "triplet16th", "voices": [[
        { "duration": "eighth", "dynamic": "mf", "notes": [
          { "string": 1, "fret": 1, "marks": { "letRing": true, "ghost": true } }
        ]},
        { "duration": "eighth", "tuplet": [3, 2], "notes": [
          { "string": 3, "fret": 4, "marks": { "palmMute": true, "staccato": true, "slideOut": "shift" } }
        ]}
      ]]},
      { "time": "4/4", "key": "E", "simile": "simple", "voices": [] }
    ]
  }]
}
```

- `string`: 1 = highest-pitched string (top tab line), `tuning`: MIDI numbers low → high
  (standard guitar `[40,45,50,55,59,64]`, drop D `[38,45,50,55,59,64]`). `midi` is optional on input
  (computed as `tuning[nStrings-string] + fret + capo`).
- `program`: General MIDI program, 0-based (29 overdriven guitar, 30 distortion, 27 clean electric,
  25 acoustic steel, 24 nylon, 32–39 bass).
- Bar fields: `time` `"4/4"`, `key` `"E"` / `"C#m"` / `"Bb"`, optional `tripletFeel`
  (`triplet8th` | `triplet16th` | `dotted8th` | `dotted16th` | `scottish8th` | `scottish16th`),
  optional `simile` (`simple` — repeats the previous bar; its `voices` stays `[]`).
- Beat fields: `duration` (`whole|half|quarter|eighth|16th|32nd|64th`), `dots` (0–2),
  `tuplet` `[num, den]`, `dynamic` (`ppp…fff`, default `mf`), `grace` (`onBeat` | `beforeBeat`),
  `arpeggio` (`down` | `up`) + `arpDur`, `brush` (`up` | `down`) + `brushDur` (GP ticks, e.g. 226 /
  30), `notes: []` for a rest, multiple notes for a chord. A beat with a single note is one note; a
  chord beat with six notes is just six entries in `notes`.
- Note marks (`marks`, all optional): `letRing`, `palmMute`, `dead`, `ghost` (anti-accent),
  `tap` (writes `{tt}` on the beat), `accent` (`normal` | `heavy` | `tenuto`), `staccato`,
  `vibrato` (`slight` | `wide`), `tie` / `hopo` (`start` | `stop` | `both`; `both` continues a chain),
  `slideIn` (`below` | `above`), `slideOut` (`shift` | `legato` | `up` | `down` | `pickDown` |
  `pickUp`), `harmonic` (`{type: natural|artificial|pinch|tap|semi|feedback, fret?}`), `bend`
  (`{origin, originOffset, middle, middleOffset1, middleOffset2, destination, destinationOffset}`,
  values 0–100 where 100 = whole tone, offsets 0–100 % of the beat duration; `middle` defaults to
  destination).
- A tied note (`tie: "stop"` or `"both"`) must sit on the same string/fret as the note it continues;
  the encoder writes `-` as fret. `hopo: "stop"` is inferred from the previous note's `start`/`both`.

## What the compiler patches automatically

alphaTab 1.9.0's GP7 exporter is used for the heavy lifting, then `Content/score.gpif` is repaired:

- artificial harmonics: GP stores the fretted pitch, alphaTab writes the sounding +octave pitch →
  rewritten to `tuning + fret + capo` with matching ConcertPitch/TransposedPitch and a `Harmonic`
  enable property;
- arpeggio / brush `XProperty` ids aligned with Guitar Pro's own ids (687931393/4, 687935489/90);
- empty and simile bars stripped to `<Voices>-1 -1 -1 -1</Voices>` (GP's representation);
- `MIDI/Program`, `FretCount` and the `Tuning/Instrument` tag aligned with the IR.

Accepted, harmless quantisations (reported as warnings): bend middle offsets round to 1/60-step
(e.g. 12 → 12.5), grace-beat duration is normalised (e.g. 32nd → eighth). Do not try to "fix" these.

## Known limits (MVP)

- Compile supports 1 track and 1 voice per bar; `gp_read` reads up to 4 voices and multiple tracks.
- No RSE soundbank, effects, backing audio, lyrics, chord diagrams, repeats/endings, or GP8-specific
  view state. Reading existing files preserves none of that in the recompiled output.
- No OMR (image/PDF) or MIDI import yet; alphaTab reads MusicXML, alphaTex, Capella, TablEdit,
  GP3–GP8. TablEdit/Capella are untested here.
- Non-stringed (piano) tracks are built with the alphaTab model + `postProcessPianoGpif`, not with
  `gp_compile` (which is stringed-only). Playback in Guitar Pro cannot be verified locally.
- References: `references/ir-schema.md`, `references/techniques.md`, `references/arranging-rules.md`,
  `references/fretboard-fingering.md`, `references/gpif-quirks.md`, `references/notation-marks.md`,
  `references/pdf-transcription.md`.
