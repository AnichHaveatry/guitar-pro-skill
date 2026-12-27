---
name: guitar-pro
license: MIT
description: Read, generate, edit, verify and preview Guitar Pro 7/8 (.gp) scores — guitar tablature, non-stringed piano tracks and percussion (drum-kit) tracks — with techniques including bends, slides, hammer-on/pull-off, tapping, natural/artificial harmonics, palm mute, let ring, vibrato, grace notes, dead notes, ties, arpeggio, brush/strum, tuplets. Converts MusicXML / alphaTex / legacy GP into .gp, transcribes supported PDF scores (SMuFL text-layer and fontless-vector) through reusable tools and normalized glyph rules, optionally normalizes Audiveris OMR MusicXML drafts, patches GP8 containers (BinaryStylesheet keys such as track-name orientation), and checks correctness. Use whenever the user asks to create, inspect, edit, transcribe, arrange for guitar, or validate a Guitar Pro score (GP7/GP8, .gp), or mentions 吉他谱、六线谱、Guitar Pro、TAB 谱、钢琴谱、架子鼓谱、扒谱、改编成吉他谱.
---

# guitar-pro

Deterministic toolkit for Guitar Pro 7/8 `.gp` files. All editing goes through a JSON intermediate
representation (IR); `.gp` binaries are never edited by hand. Requires Node 18+ (dependencies are
already installed next to these scripts; if `node_modules` is missing run `npm install` in the skill
root once). PDF tools additionally require Python 3.10+ with PyMuPDF and Pillow
(`python -m pip install -r requirements-pdf.txt`). Install them only when missing.

## Work on a job copy of the toolkit

The installed `scripts/` and `data/` are the clean source of this skill; leave them untouched while
a job runs. Start every job that runs these tools by copying the toolkit into the job directory and
run everything from that copy:

```powershell
python -I <skill>/scripts/job_copy.py <job-dir>
```

It creates `<job-dir>/toolkit/` with `scripts/`, `data/` and a `node_modules` link (junction or
symlink; copied if linking is not allowed). Run the tools as
`python -I <job-dir>/toolkit/scripts/pdf_transcribe.py …` and `node <job-dir>/toolkit/scripts/…`,
and write probe, extraction, model, preview and `.gp` output next to `toolkit/` in the job directory.

- If a script, glyph rule or doc is wrong or missing for this score, edit the **job copy** freely and
  keep going; keep each change small and note what it does and why. Never edit the installed skill
  during the job. A bug in a skill script, rule or doc is still fixed only in the job copy — it is
  not part of the task deliverable.
- At wrap-up run `python -I <skill>/scripts/job_copy.py <job-dir> --diff` (job copy vs installed
  skill) and write a short change note: which files changed, what each change does, the evidence
  that it was needed and verified, and any reusable lesson not yet written down. Present the note
  and ask the user whether to update the skill.
- Only after the user agrees: merge the changes into the installed skill, update its references and
  tests (`selfcheck`), and for a repo-managed skill sync the repository, commit and push in the
  same step. Until then the installed skill stays as it was.
- Do this even when no job-copy file changed: a job that exposed a wrong rule, a missing mark or a
  repeated workaround is the evidence for improving this skill. Everyone using this skill should
  get this reminder at wrap-up, so the skill keeps improving instead of repeating the same
  exploration.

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

Scripts live in `scripts/` (resolve relative to this SKILL.md); run them from the job copy (see
"Work on a job copy of the toolkit" above):

| Script | Purpose |
| --- | --- |
| `scripts/job_copy.py <job-dir> [--diff]` | Copy `scripts/`, `data/` and a `node_modules` link into `<job-dir>/toolkit/`; `--diff` lists how the job copy differs from this skill at wrap-up |
| `scripts/gp_read.mjs <file> [--json] [--bar N]` | Parse `.gp` / `.gpif` / `.gp3–.gp5` / `.gpx` / MusicXML → readable summary or IR JSON |
| `scripts/gp_compile.mjs <input> -o <out.gp> [--dump-tex] [--quiet]` | Compile IR JSON / alphaTex / MusicXML / GP → `.gp`, then auto-verify |
| `scripts/gp_verify.mjs <file.gp> [--expect ir.json] [--render out.svg] [--width N]` | Structural invariants, IR event diff, headless SVG preview |
| `scripts/gp_lib.mjs` | Shared library (import from custom scripts when needed): IR/GPIF conversion, `postProcessGpif`, `postProcessPianoGpif` (non-stringed piano tracks), `applyGpRsePatch` (GP8 piano playback fix), `makeSettings`, rendering |
| `scripts/pdf_transcribe.py` | PDF probe and model extraction (SMuFL text-layer and fontless-vector two-staff PDFs), model audit and source overlays |
| `scripts/omr_audiveris.sh <pdf\|png> --out <dir>` | Optional: run an installed Audiveris 5.11+ (`AUDIVERIS_BIN`) as an external process and export a draft `.mxl` |
| `scripts/omr_mxl_model.py <file.mxl> -o score.json` | Convert an Audiveris MusicXML draft into `guitar-pro-pdf-score/1`; every repair is listed in `warnings` |
| `scripts/gp_from_pdf_model.mjs <score.json> -o <out.gp>` | Build a two-staff non-stringed GP from `guitar-pro-pdf-score/1`; rejects invalid tick sums |
| `scripts/pdf_gp_audit.py <file.gp> <score.json>` | Independent GPIF diff for both staves, pitches, marks, ties, slurs, tempo, directions, pedals and playback positions |
| `scripts/gp_render_pages.mjs <in.gp> [prefix] [width]` | Render every GP page to SVG and, with resvg available, PNG |
| `scripts/gp_binary_stylesheet.py <file.gp> [--list] [--get KEY] [--set KEY=VAL -o out.gp] [--drop-gp8-stylesheets]` | Read / patch a container's `Content/BinaryStylesheet` (track-name orientation, fonts, layout keys) and repack |
| `scripts/selfcheck.mjs` | Self-check after any toolkit change (IR / piano / PDF model / independent audit) |

Always run `gp_compile` or `gp_verify` and read its `PASS` / `ERROR` output before telling the user a
file is done. `PASS` means the re-parsed `.gp` matches the intended IR event-by-event.

## When to read which reference

| Read | When |
| --- | --- |
| `references/ir-schema.md` | writing or editing IR JSON (every field, every mark) |
| `references/techniques.md` | adding a technique to an IR note/beat |
| `references/fretboard-fingering.md` | placing notes on strings/frets — melody boxes, chord grips, clef/octave traps, style-specific fingering |
| `references/arranging-rules.md` | arranging a score for guitar (Workflow E): instrument/style choice, playability limits, solo fingerstyle |
| `references/gpif-quirks.md` | GPIF / alphaTab exporter quirks: piano tracks, percussion (drum-kit) tracks and GPIF percussion notes, GP8 container entries, BinaryStylesheet keys & track-name orientation, RSE playback, `String`/`Fret`, 8va, tempos, ties |
| `references/notation-marks.md` | GPIF snippets + alphaTab API for dynamics, accents, hairpins, 8va, fermatas, pedals, tempo, clef/key/time |
| `references/pdf-transcription.md` | PDF/image transcription workflow, source routing, reusable tools, acceptance gates and rule evolution |
| `references/pdf-model-schema.md` | editing `guitar-pro-pdf-score/1` or adding a field/mark to the PDF builder |
| `references/pdf-subagents.md` | delegating multi-page review or independent glyph investigations with file contracts |

## Workflow A — inspect an existing `.gp`

1. `node scripts/gp_read.mjs song.gp` → human-readable bars with string/fret, pitch and technique tags.
2. `node scripts/gp_read.mjs song.gp --json > song.ir.json` when the score must be edited.
3. `node scripts/gp_verify.mjs song.gp --render song.svg` to check the file and get a visual preview.

## Workflow B — generate a new score from scratch

1. Write an IR JSON file (full reference in `references/ir-schema.md`; a real example generated
   from a GP8 file is in `examples/example.ir.json`).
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

Limit: recompiling writes a clean MIDI-engine file — see "Known limits". State this to the user if
the source file used RSE/audio.

## Workflow D — convert another notation

- MusicXML (`.musicxml` / `.mxl`) and alphaTex (`.atex`): `gp_compile <file> -o out.gp`. alphaTab
  assigns string/fret for every note; instrumentation stays whatever the source says (set program /
  track name afterwards via IR if the target must be a guitar).
- MIDI: not imported directly. Convert MIDI → MusicXML first (music21 or MuseScore), then compile.
- Images / PDF: create the job copy first (`python -I <skill>/scripts/job_copy.py <job-dir>`), then
  start with `python -I <job-dir>/toolkit/scripts/pdf_transcribe.py probe score.pdf --out probe` and
  follow `references/pdf-transcription.md`. `smufl-text-pdf` pages (music-font text layer) and
  `fontless-vector` two-staff scores both go automatically through the reusable
  `extract → model audit → gp_from_pdf_model → gp_verify → pdf_gp_audit` pipeline; the SMuFL path also
  fills repeats, endings, double bars, fermatas and tempo. For scanned pages and non-SMuFL PDFs an
  optional Audiveris draft (`scripts/omr_audiveris.sh` → `scripts/omr_mxl_model.py` → the same build and
  audit chain) yields a buildable draft plus a per-bar issue list, then flagged bars are reviewed
  visually with tick assertions. Keep glyph rules in `data/glyph-rules.json` and job-specific
  discoveries in the job's proposal file; do not rewrite the extractor per score. OMR packages are only
  rough drafts (the surveyed TAB-capable option is ≈ 59% accurate). For a published piece, first run
  a quick web search for its standard score layout (which hand/voice carries each line, cross-staff
  beaming, repeats): it gives a known reference to check the model against, while the printed PDF
  stays authoritative (`references/pdf-transcription.md`, Gate 0).
- Placing transcribed notes on the fretboard (guitar melody, single line, or any guitar staff →
  TAB): choose `string`/`fret` with `references/fretboard-fingering.md` — check the clef/octave
  first (a treble‑8va clef can push the melody beyond the guitar: ask the user instead of
  transposing), then pick one position box or chord grips instead of piling notes on one string.
- Legacy GP3–GP6: `gp_read` loads them through alphaTab into IR (best effort; some effects may be
  approximated), then compile as in Workflow C.

## Workflow E — arrange a score for guitar (make it playable)

1. **Read `references/arranging-rules.md` first** — it is the only arranging rule set: the
   "Ask first" questions (instrument/tone/style before writing a note), range and tuning, left
   hand, right hand and texture, technique choices, string/fret mapping, the review loop, and the
   solo-fingerstyle recipe for a piano score. If the user cannot answer, state your assumption.
2. Place the notes with `references/fretboard-fingering.md` (position boxes, chord grips) as those
   rules direct.
3. After writing the IR: `gp_compile` (must report `PASS`), then `gp_verify --render preview.svg`
   and read the preview (string jumps, chord shapes, frets above ~19).
4. Report what was changed (octave shifts, dropped voices, added techniques).

## Workflow F — non-stringed (piano) tracks

Guitar Pro stores piano tracks as two non-stringed staves that still carry the default guitar /
bass tunings on their staff `Tuning` properties. See `references/gpif-quirks.md` for the exact GPIF
layout and why the `Tuning` property must never be removed.

1. For a `guitar-pro-pdf-score/1` model, run `gp_from_pdf_model.mjs`, then `gp_verify` and
   `pdf_gp_audit`. A model may put several voices on one staff (`bar.voices[staff]`); builder and
   audit handle them (schema in `references/pdf-model-schema.md`), while the automatic PDF
   extractors emit one voice per staff. To build manually instead, use the alphaTab object model (one track, two staves:
   treble `Clef.G2`, bass `Clef.F4`, `showStandardNotation = true`, `showTablature = false`; notes as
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

## Workflow G — percussion (drum-kit) tracks

A drum-kit track is one staff with `Clef Neutral` and `InstrumentSet` `drumKit`; GPIF details
(articulation table, `<InstrumentArticulation>` index, ghost `<AntiAccent>normal</AntiAccent>`,
stems, empty bars, shared `<Rhythms>`, section patching) are in `references/gpif-quirks.md`.

1. **Adding or filling drums in an existing GP7/GP8 file:** patch `Content/score.gpif` text in
   place (append new `<Voice>/<Beat>/<Note>/<Rhythm>` before each section's closing tag, rewrite the
   drum bars' `<Voices>`). Do not round-trip through alphaTab's exporter — it drops marks and
   rebuilds everything. Keep the user's other container entries (`LayoutConfiguration`,
   `PartConfiguration`, `Preferences.json`, GPIF RSE blocks, other tracks' XML) untouched.
2. Each note's `<InstrumentArticulation>` is a 0-based index into that track's own InstrumentSet
   articulation list; print the file's list before choosing indices. Rests are beats without
   `<Notes>`; every voice must fill the bar (960 ticks per quarter).
3. **Validation:** `gp_read` / the IR does not model percussion (drum tracks read as spurious
   pitched notes), so `gp_verify --expect` cannot diff them. Check the alphaTab model directly
   (`ScoreLoader.loadScoreFromBytes` → `track.percussionArticulations`, `note.percussionArticulation`,
   `note.isGhost`, beat durations vs the expected per-bar ticks; compare against the job's event
   table) and still run `gp_verify` for file structure. `gp_render_pages.mjs` draws track 0 only —
   preview a drum track with `renderer.renderScore(score, [trackIndex])`; alphaTab paints
   non-first voices grey.
4. **Track-name / short-name orientation** is a BinaryStylesheet setting
   (`System/horizontalTrackNameOnFirstSystem`, `System/horizontalTrackNameOnOtherSystems`), not a
   GPIF field: use `scripts/gp_binary_stylesheet.py --set KEY=true -o out.gp --drop-gp8-stylesheets`
   (and read the GP8 container section of `references/gpif-quirks.md`).
5. Drum notation itself is not in the IR and has no transcribe/compile workflow: extraction (e.g.
   from scanned staves) produces an event table that is written by such a GPIF patch script, then
   verified through the alphaTab model as above.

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
- Toolkit changes needed during the job go into the job copy (never the installed skill); list them
  in the wrap-up change note and ask whether to merge them back (see "Work on a job copy of the
  toolkit").
- Make verification independent of the generator: assert tick totals per bar, cross-check against
  any raw extraction, build an expected IR and let `gp_verify --expect` diff every event. For PDF
  models also run `pdf_gp_audit`; use overlays/previews to investigate flagged regions rather than
  assuming that a full visual reread is always the fastest verification.
- Brush up on the verified-facts docs (`gpif-quirks.md`, `notation-marks.md`, `techniques.md`,
  `arranging-rules.md`, `pdf-transcription.md`) before probing — the canonical bend shapes, tuning rules and rendering
  recipe are already recorded there.

## IR

The IR is plain JSON with `"format": "guitar-pro-ir/1"`. Read `references/ir-schema.md` for every
field, allowed value, mark and bend object plus a worked example; `examples/example.ir.json` is a
full file read from a real `.gp`. Unknown fields are ignored.

## What the compiler patches automatically

alphaTab 1.9.0's GP7 exporter does the heavy lifting, then `postProcessGpif` repairs its known
exporter quirks in `Content/score.gpif` (artificial-harmonic pitch, arpeggio/brush XProperty ids,
empty/simile bars, MIDI program, fret count, tuning instrument tag). Accepted, harmless
quantisations (bend middle offsets, grace-beat duration) are reported as warnings — do not try to
"fix" those. The full list is in `references/techniques.md`.

## Known limits (MVP)

- Compile supports 1 track and 1 voice per bar; `gp_read` reads up to 4 voices and multiple tracks
  (first staff of each track).
- Percussion (drum-kit) tracks are outside the IR: `gp_read` mis-reads them as pitched notes and
  `gp_compile` cannot emit them; build or fill them by GPIF text patching (Workflow G,
  `references/gpif-quirks.md`).
- No RSE soundbank, effects, backing audio, lyrics, chord diagrams, repeats/endings, or GP8-specific
  view state. Reading existing files preserves none of that in the recompiled output; GP8-only
  `Content/Stylesheets/*.gpss` and `Content/ScoreViews/*.gpsv` are opaque protobuf (patch container
  entries in place instead — `scripts/gp_binary_stylesheet.py`).
- PDF automation supports two automatic source kinds: SMuFL text-layer PDFs (one voice per staff;
  overlapping voices in a bar are trimmed with warnings, unsupported marks go to `unsupported_marks`)
  and fontless-vector two-staff systems with the rules in `data/glyph-rules.json`. Scanned images and
  non-SMuFL PDFs need an optional external Audiveris install for a rough draft, then visual review;
  MIDI import is not automated. alphaTab reads MusicXML, alphaTex, Capella, TablEdit, GP3–GP8;
  TablEdit/Capella are untested here. Unclassified marks, mid-bar clef changes (one clef per bar),
  mid-system key changes and every extractor warning require review; do not claim full-source
  fidelity merely because the generated file passes structural checks.
- Non-stringed (piano) tracks are built with the alphaTab model + `postProcessPianoGpif`, not with
  `gp_compile` (which is stringed-only). Playback in Guitar Pro cannot be verified locally.
