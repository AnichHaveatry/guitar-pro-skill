---
name: guitar-pro
license: MIT
description: Read, generate, edit, verify, render and preview Guitar Pro 7/8 (.gp) scores — guitar tablature, non-stringed piano / pitched and multi-track scores (transposing instruments, lyrics) and percussion (drum-kit) tracks — with techniques including bends, slides, hammer-on/pull-off, tapping, natural/artificial harmonics, palm mute, let ring, vibrato, grace notes, dead notes, ties, arpeggio, brush/strum, tuplets. Converts MusicXML / alphaTex / legacy GP into .gp, transcribes PDF scores (SMuFL text-layer, fontless-vector multi-staff, or an Audiveris OMR draft), edits GP8 display settings, and validates the result. Use whenever the user asks to create, inspect, edit, transcribe, arrange for guitar, or validate a Guitar Pro score (GP7/GP8, .gp), or mentions 吉他谱、六线谱、Guitar Pro、TAB 谱、钢琴谱、架子鼓谱、扒谱、改编成吉他谱.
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
run everything from the job directory:

```powershell
python -I <skill>/scripts/job_copy.py <job-dir>
```

It creates `<job-dir>/toolkit/` with `scripts/`, `data/`, `examples/` and a `node_modules` link
(junction or symlink; copied if linking is not allowed). All commands in the workflows below run
from `<job-dir>`: tools are at `toolkit/scripts/…`, examples at `toolkit/examples/…`, and probe,
extraction, model, preview and `.gp` output is written next to `toolkit/` in the job directory. The
script table lists files relative to the skill root (`scripts/…`).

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

## Where the generated score goes

Write the accepted `.gp` next to its source file (same directory) and name it after the source
file with the `.gp` extension (`<source-stem>.gp`; keep the source name's casing, spacing and
punctuation). The source filename is the default deliverable name — do not rename it after the
score's title unless the user asks. Draft builds, models and previews stay in the job directory
(`out/`, `work/`); copy only the verified final file beside the source, and leave other files
already there untouched.

## Two different jobs — do not mix them up

- **Transcribe / convert a score faithfully** (转写、还原、转成 .gp): reproduce the source as it is —
  same pitches, rhythm, voices and marks. Do **not** add techniques that are not in the source (no
  bends, slides, hammer-on, let ring … just because a guitarist could play them). You may choose
  the `string`/`fret` positions that make the existing notes comfortable (see
  `references/fretboard-fingering.md`); that changes no pitch. Octave / clef problems (a melody out
  of guitar range, a 8va clef) are resolved with the user before changing the sounding octave.
- **Arrange for guitar** (改成吉他谱 / 编成独奏 / 改编): only when the user asks for an arrangement.
  Keep the source material: default adds no flourishes/techniques (no bends, slides, harmonics,
  accents …) and never changes pitch except octave shifts forced by the guitar range (whole piece
  first, then the coherent phrase around any residual note); for a piano score drop the
  accompaniment (lower) staff when appropriate and choose fingerings by guitar hand shapes.
  Workflow E and `references/arranging-rules.md`.
- If the request is ambiguous, ask which of the two the user wants instead of guessing.

Scripts live in `scripts/` (resolve relative to this SKILL.md); in a job run them from `<job-dir>`
as `toolkit/scripts/…` (see "Work on a job copy of the toolkit" above):

| Script | Purpose |
| --- | --- |
| `scripts/job_copy.py <job-dir> [--diff]` | Copy `scripts/`, `data/`, `examples/` and a `node_modules` link into `<job-dir>/toolkit/`; `--diff` lists how the job copy differs from this skill at wrap-up |
| `scripts/gp_read.mjs <file> [--json] [--bar N]` | Parse `.gp` / `.gpif` / `.gp3–.gp5` / `.gpx` / MusicXML → readable summary or IR JSON |
| `scripts/gp_compile.mjs <input> -o <out.gp> [--dump-tex] [--quiet]` | Compile IR JSON / alphaTex / MusicXML / GP → `.gp`, then auto-verify |
| `scripts/gp_verify.mjs <file.gp> [--expect ir.json] [--render out.svg] [--width N]` | Structural invariants, IR event diff, headless SVG preview |
| `scripts/gp_lib.mjs` | Shared library (import from custom scripts when needed): IR/GPIF conversion, `postProcessGpif`, `postProcessPianoGpif` (all staff tunings and String/Fret positions), `postProcessPianoTrackGpif` (same for ONE track of a mixed piano + stringed/percussion file), `applyGpRsePatch` (per-track GP8 piano RSE patch), `makeSettings`, rendering |
| `scripts/pdf_transcribe.py` | PDF probe and model extraction (SMuFL text-layer and fontless-vector single/multi-staff PDFs), model audit, diagnostics (`events`, `raw`, `crop`, `overlay`) and self-test |
| `scripts/omr_audiveris.sh <pdf\|png\|jpg> --out <dir>` | Optional: run an installed Audiveris 5.11+ (`AUDIVERIS_BIN`) as an external process and export a draft `.mxl` |
| `scripts/omr_mxl_model.py <file.mxl> -o score.json` | Convert an Audiveris MusicXML draft into `guitar-pro-pdf-score/1`; every repair is listed in `warnings` |
| `scripts/gp_from_pdf_model.mjs <score.json> -o <out.gp>` | Build a non-stringed GP from `guitar-pro-pdf-score/1`: one track per `meta.parts` part (piano fallback), voices, transposition, lyrics; rejects invalid tick sums |
| `scripts/pdf_gp_audit.py <file.gp> <score.json>` | Independent GPIF diff for every staff/track: pitches, clefs, marks, ties, slurs, tempo, directions, pedals, transposition, lyrics and playback positions |
| `scripts/gp_render.mjs <input.gp> -o <outdir> [--format png\|svg\|pdf] [--name N] [--dpi 300] [--tracks auto\|all\|visible\|0\|0,1] [--layout auto\|page\|vertical] [--pages all\|N\|A-B] [--transparent]` | Render the score to GP-like A4 pages (PNG/SVG/PDF); `--dpi 150` for review, `--layout vertical` for the continuous view; details in `references/gp-render.md` |
| `scripts/gp_binary_stylesheet.py <file.gp> [--list] [--get KEY] [--set KEY=VAL -o out.gp] [--drop-gp8-stylesheets]` | Read / patch a container's `Content/BinaryStylesheet` (track-name orientation, fonts, layout keys) and repack |
| `scripts/selfcheck.mjs` | Self-check after any toolkit change (IR / piano / PDF model multi-voice & multi-track / independent audit) |

Always run `gp_compile` or `gp_verify` and read its `PASS` / `ERROR` output before telling the user a
file is done. `PASS` means the re-parsed `.gp` matches the intended IR event-by-event.

## When to read which reference

| Read | When |
| --- | --- |
| `references/ir-schema.md` | writing or editing IR JSON — fields, allowed values, validation rules |
| `references/techniques.md` | adding a technique to an IR beat/note, or looking up an IR ↔ alphaTex ↔ GPIF mapping, the arpeggio duration scale, or alphaTab model notes |
| `references/fretboard-fingering.md` | placing notes on strings/frets — clef/octave traps, fingering shapes, chord grips, fret limits |
| `references/arranging-rules.md` | arranging a score for guitar (Workflow E): default no added flourishes, octave policy, instrument/style choice, playability limits, piano-to-guitar recipe |
| `references/gpif-quirks.md` | GPIF / exporter-level facts: piano & multi-track tracks / RSE playback, transposition & lyrics GPIF, drum-kit tracks, GP8 container entries & BinaryStylesheet, bend types / scope / canonical shapes, alphaTab model & loader facts, tempo-text order, preview rendering |
| `references/notation-marks.md` | GPIF XML + alphaTab API for expressive marks: dynamics, accents, grace notes, hairpins, 8va, fermatas, pedals, tempo value scale, clef/key/time changes, sections, what GP adds on re-save |
| `references/pdf-transcription.md` | PDF/image transcription workflow: source routing, gates, faithful-reading rules (pedals, dynamics, arpeggios, credits), TAB technique marks on fontless pages (bends, slides, ghost notes, brush, staccato, sections, drum ties), rule evolution |
| `references/pdf-model-schema.md` | editing `guitar-pro-pdf-score/1` or adding a field/mark to the PDF builder — the model field contract |
| `references/pdf-subagents.md` | delegating multi-page review or independent glyph investigations with file contracts |
| `references/gp8-scroll-tab-video.md` | source is a video / screen capture of Guitar Pro 8's horizontally scrolling TAB (or GP8-rendered TAB images): frame stitching into a clean strip, GP8 scroll-view reading rules (rhythm row rests, tuplet brackets, ties vs ghost circles, bends, shift slides, slide-ins, dead-note chords), every-bar numbering patch (`System/barIndexDrawType=0`) |
| `references/gp-render.md` | rendering score pages to PNG/SVG/PDF: `gp_render.mjs` options, appearance matched to GP, known differences from GP (section markers, vertical-view breaks, PDF raster pages), alphaTab attribution |

## Workflow A — inspect an existing `.gp`

1. `node toolkit/scripts/gp_read.mjs song.gp` → human-readable bars with string/fret, pitch and technique tags.
2. `node toolkit/scripts/gp_read.mjs song.gp --json > song.ir.json` when the score must be edited.
3. `node toolkit/scripts/gp_verify.mjs song.gp --render song.svg` to check the file and get a quick
   SVG preview; `node toolkit/scripts/gp_render.mjs song.gp -o preview --dpi 150` for GP-like PNG
   pages.

## Workflow B — generate a new score from scratch

1. Write an IR JSON file (full reference in `references/ir-schema.md`; a real example generated
   from a GP8 file is in `toolkit/examples/example.ir.json`).
2. Count the rhythm first: every bar's first voice must fill the bar capacity exactly (duration
   ticks, dots, tuplets and grace beats are defined in `references/ir-schema.md`). `gp_compile`
   validates this before writing.
3. `node toolkit/scripts/gp_compile.mjs song.ir.json -o song.gp` (add `--dump-tex` to inspect the
   generated alphaTex). Fix every `ERROR` in the IR and rerun.
4. `node toolkit/scripts/gp_verify.mjs song.gp --expect song.ir.json`.
5. Render GP-like PNG pages for review: `node toolkit/scripts/gp_render.mjs song.gp -o preview --dpi 150`.
   Report the output path, event count, warnings, and the preview path to the user.

## Workflow C — edit an existing `.gp`

1. `node toolkit/scripts/gp_read.mjs song.gp --json > song.ir.json`.
2. Edit only the bars/beats/notes that should change; keep the remaining objects intact and keep bar
   capacities intact (when adding notes, re-balance durations in that voice).
3. `node toolkit/scripts/gp_compile.mjs edited.ir.json -o edited.gp` — the built-in verifier compares
   the compiled file against the edited IR.
4. `node toolkit/scripts/gp_verify.mjs edited.gp --expect edited.ir.json`; then render pages with
   `node toolkit/scripts/gp_render.mjs edited.gp -o preview --dpi 150` and read them.

Limit: recompiling writes a clean MIDI-engine file — see "Known limits". State this to the user if
the source file used RSE/audio.

## Workflow D — convert another notation

- MusicXML (`.musicxml` / `.mxl`) and alphaTex (`.atex`): `node toolkit/scripts/gp_compile.mjs <file> -o out.gp`.
  alphaTab assigns string/fret for every note; instrumentation stays whatever the source says (set
  program / track name afterwards via IR if the target must be a guitar).
- MIDI: not imported directly. Convert MIDI → MusicXML first (music21 or MuseScore), then compile.
- Images / PDF: start with `python -I toolkit/scripts/pdf_transcribe.py probe score.pdf --out work/probe`
  and follow `references/pdf-transcription.md`. `smufl-text-pdf` pages (music-font text layer) and
  `fontless-vector` single/multi-staff scores both go automatically through the reusable
  `extract → model audit → gp_from_pdf_model → gp_verify → pdf_gp_audit` pipeline; the SMuFL path
  creates multi-voice bars where stem directions balance, fills repeats/endings/double bars/
  fermatas/tempo, and the fontless path groups staves into systems/parts for multi-track drafts.
  For review use `pdf_transcribe.py events` (per-event note-name table), `raw` (uncropped parser
  events), `crop` (high-resolution per-bar PNGs) and `overlay --bars` (labelled system images).
  Scanned pages and non-SMuFL PDFs
  get a buildable draft from the optional Audiveris chain (`toolkit/scripts/omr_audiveris.sh` →
  `toolkit/scripts/omr_mxl_model.py` → the same build and audit chain) plus a per-bar issue list,
  then flagged bars are reviewed visually with tick assertions. Keep reusable glyph rules in
  `toolkit/data/glyph-rules.json` and job-specific discoveries in the job's proposal file; do not
  rewrite the extractor per score. OMR packages are only rough drafts (the surveyed TAB-capable
  option is ≈ 59% accurate). For a published piece, check its standard score layout first
  (`references/pdf-transcription.md`, Gate 0).
- Video / screen capture of a scrolling Guitar Pro 8 TAB (bottom strip of a performance video):
  follow `references/gp8-scroll-tab-video.md` — extract and align the scrolling frames into a
  clean TAB strip, transcribe with the GP8 scroll-view rules (rest hooks in the rhythm row,
  tuplet bracket spans, parentheses vs circle ghost notes, bend offset/tie conventions, `shift`
  vs `legato` slides, slide-in strokes, dead-note chord sizes), then patch
  `System/barIndexDrawType=0` so every bar carries its number like the source.
- Placing transcribed notes on the fretboard: follow `references/fretboard-fingering.md` — read the
  clef/octave first (never silently transpose) and choose fingerings by shape instead of piling
  notes on one string.
- Legacy GP3–GP6: `gp_read` loads them through alphaTab into IR (best effort; some effects may be
  approximated), then compile as in Workflow C.

## Workflow E — arrange a score for guitar (make it playable)

1. **Read `references/arranging-rules.md` first** — it is the only arranging rule set: the "Ask
   first" questions (instrument/tone/style before writing a note), the default "keep the source,
   no added flourishes" rule, the octave-change policy (whole piece first, then the coherent
   phrase around residual out-of-range notes), range/tuning, left hand, right hand, technique
   choices (only when asked), string/fret mapping, the review loop, and the piano-score recipe
   (drop the accompaniment staff, fingering-first DP). If the user cannot answer, state your
   assumption.
2. Place the notes with `references/fretboard-fingering.md` (fingering shapes, chord grips) as those
   rules direct.
3. After writing the IR: `gp_compile` (must report `PASS`), then render pages with
   `node toolkit/scripts/gp_render.mjs out.gp -o preview --dpi 150` and read them (string jumps,
   chord shapes, high frets per the limits in `references/fretboard-fingering.md`).
4. Report what was changed (global/local octave shifts, dropped staves/voices, any techniques the
   user asked for).

## Workflow F — non-stringed (piano / pitched) and multi-track scores

Guitar Pro stores non-stringed tracks as staves that still carry the default guitar / bass tunings
on their staff `Tuning` properties. See `references/gpif-quirks.md` for the exact GPIF layout, why
the `Tuning` property must never be removed, and the multi-track/transposition/lyrics rules.

1. For a `guitar-pro-pdf-score/1` model, run `gp_from_pdf_model.mjs`, then `gp_verify` and
   `pdf_gp_audit`. `meta.parts` declares one track per part with names, MIDI program, display
   transposition (sounding − written; Bb clarinet = −2) and staff list; without `meta.parts` one
   program-0 piano track on `treble` + `bass` is built. A model may put several voices on one staff
   (`bar.voices[staff]`); builder and audit handle them (schema in
   `references/pdf-model-schema.md`); the SMuFL extractor splits same-staff two-voice bars
   automatically, while the fontless path leaves voices for review. Lyrics use
   `event.lyric` / `event.lyrics` on the first staff of each part. The builder also writes master
   sections (`master.sections`), triplet swing (`master.tripletFeels`) and shortens grace beats'
   rhythm to a 32nd/64th so they print shorter than their principal note; leave stem direction
   unset (`beat.preferredBeamDirection`) so Guitar Pro decides stems itself. To build manually
   instead, use the alphaTab object model (one or more tracks; notes as non-stringed notes, see
   `references/techniques.md` → alphaTab model notes; stringed TAB tracks in a mixed file use the
   same model with `track.name`/`track.shortName` and the note/beat technique flags listed in
   `references/gpif-quirks.md` → alphaTab model / exporter notes), call `score.finish(settings)`, export with
   `Gp7Exporter`, then run `postProcessPianoGpif(gpifXml, tunings)` **and**
   `applyGpRsePatch(gpifXml, undefined, trackConfigs)` from `toolkit/scripts/gp_lib.mjs` on the
   `Content/score.gpif` entry and repack the container (`toolkit/examples/piano_gp_example.mjs` is
   a small single-piano working demo). `postProcessPianoGpif` writes a `String`/`Fret` position on
   every note (from `Midi` + the staff tuning); Guitar Pro's MIDI engine derives pitch from that
   position and plays nothing without it. In a mixed file that also holds stringed TAB or
   percussion tracks use `postProcessPianoTrackGpif(gpifXml, trackIndex, tunings)` instead:
   `postProcessPianoGpif` rewrites every staff tuning and every note's String/Fret in the file and
   would destroy the stringed tracks, while the track version changes only the target track's
   staves/notes and empties that track's simile (`%`) bars. `applyGpRsePatch` takes one
   `{piano, primaryChannel, secondaryChannel}` config per track. Also read
   `references/notation-marks.md` for dynamics,
   accents, staccato, hairpins, 8va, fermatas, sustain pedal, tempo / clef / key / time changes
   (GPIF snippets + alphaTab API).
2. Verify with `gp_verify out.gp` and `python -I toolkit/scripts/pdf_gp_audit.py out.gp score.json`
   (the audit covers every staff and track; `gp_read`/`gp_verify` only inspect the first staff of a
   track). Non-stringed notes appear in the IR as `{"midi": …}`.
3. **Play-test in Guitar Pro is the real acceptance test** and cannot be done locally: have the
   user open and play the file early (ideally a tiny sample before a long transcription), **in
   both RSE and MIDI sound sources**. A program-0 track with the tuning property stripped shows
   all-C tuning in GP and will not play. Without `applyGpRsePatch` (alphaTab's `Sounds/Path =
   Midi/0`, no MasterTrack RSE) GP 8 opens the score but plays **no sound** for the piano track;
   without the `String`/`Fret` position on the notes the RSE source plays but MIDI mode is silent.
   Non-program-0 tracks keep alphaTab's MIDI sound block and have **not** been playback-verified in
   GP 8; report that to the user early.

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
   table) and still run `gp_verify` for file structure. `gp_render.mjs --tracks <index>` renders a
   drum track (default `auto` follows the track saved as active in the file); alphaTab paints
   non-first voices grey.
4. **Track-name / short-name orientation** is a BinaryStylesheet setting
   (`System/horizontalTrackNameOnFirstSystem`, `System/horizontalTrackNameOnOtherSystems`), not a
   GPIF field: use `toolkit/scripts/gp_binary_stylesheet.py --set KEY=true -o out.gp --drop-gp8-stylesheets`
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
- Make verification independent of the generator: assert tick totals per bar, cross-check against
  any raw extraction, build an expected IR and let `gp_verify --expect` diff every event. For PDF
  models also run `pdf_gp_audit`; use overlays/previews to investigate flagged regions rather than
  assuming that a full visual reread is always the fastest verification.
- Brush up on the verified-facts docs (`gpif-quirks.md`, `notation-marks.md`, `techniques.md`,
  `arranging-rules.md`, `pdf-transcription.md`) before probing — the canonical bend shapes, tuning rules and rendering
  recipe are already recorded there.

## IR

The IR is plain JSON with `"format": "guitar-pro-ir/1"`. Read `references/ir-schema.md` for every
field, allowed value, mark and bend object plus a worked example; `toolkit/examples/example.ir.json`
is a full file read from a real `.gp`. Unknown fields are ignored.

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
- Recompiling a stringed score writes a clean MIDI-engine file: no RSE soundbank, effects, backing
  audio, lyrics, chord diagrams, repeats/endings, or GP8-specific view state carries over from the
  source (the piano path adds GP's native RSE blocks itself — Workflow F). GP8-only
  `Content/Stylesheets/*.gpss` and `Content/ScoreViews/*.gpsv` are opaque protobuf (patch container
  entries in place instead — `toolkit/scripts/gp_binary_stylesheet.py`).
- PDF automation supports two automatic source kinds: SMuFL text-layer PDFs (same-staff two-voice
  bars auto-split by stem direction when they balance; cross-staff voices and unresolved overlaps
  fall back to trimming/padding with warnings; unsupported marks go to `unsupported_marks`) and
  fontless-vector single/multi-staff systems (staff count and brace part groups auto-detected;
  single-voice extraction only, so multi-voice fontless bars need manual edits) with the rules in
  `toolkit/data/glyph-rules.json`. Both build non-stringed single- or multi-track GP through
  `meta.parts` (names/programs/transposition; lyrics via event fields) and must pass the model
  audit, `gp_verify` and `pdf_gp_audit` before acceptance. Scanned images and
  non-SMuFL PDFs need an optional external Audiveris install for a rough draft, then visual review;
  MIDI import is not automated. alphaTab reads MusicXML, alphaTex, Capella, TablEdit, GP3–GP8;
  TablEdit/Capella are untested here. Unclassified marks, mid-bar clef changes (one clef per bar),
  mid-system key changes and every extractor warning require review; do not claim full-source
  fidelity merely because the generated file passes structural checks.
- Non-stringed (piano / pitched) and multi-track scores are built with the alphaTab model +
  `postProcessPianoGpif` (or `postProcessPianoTrackGpif` for the piano track of a mixed file) +
  `applyGpRsePatch`, not with `gp_compile` (which is stringed-only).
  Playback in Guitar Pro cannot be verified locally, and non-program-0 tracks' MIDI sound block has
  not been playback-tested in GP 8.
