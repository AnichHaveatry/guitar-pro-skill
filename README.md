# guitar-pro-skill

A Claude Code skill for Guitar Pro 7/8 (`.gp`) files: read, generate, edit, verify and preview guitar tabs.

Handles guitar tablature, non-stringed piano tracks (two-staff grand staff with GP-native staff tunings) and percussion (drum-kit) tracks, with bends, slides, hammer-on/pull-off, tapping, natural/artificial harmonics, palm mute, let ring, vibrato, grace notes, dead notes, ties, arpeggio, brush/strum and tuplets. Converts MusicXML / alphaTex / legacy GP into `.gp`; transcribes SMuFL text-layer PDFs and fontless-vector two-staff PDFs through a reusable, rule-driven pipeline, or turns an Audiveris OMR draft (or a reviewed visual transcription) into a model; patches GP8 containers (BinaryStylesheet keys such as track-name orientation); verifies and renders previews.

## Install

```powershell
git clone https://github.com/AnichHaveatry/guitar-pro-skill.git "$HOME\.claude\skills\guitar-pro"
cd "$HOME\.claude\skills\guitar-pro"; npm install
```

Requires Node 18+. PDF extraction additionally requires Python 3.10+; install `python -m pip install -r requirements-pdf.txt` (`pymupdf` and `Pillow`) before using the PDF tools. New Claude Code sessions pick the skill up automatically.

## Usage

Every job works on a copy of the toolkit in its own job directory (`SKILL.md` → "Work on a job copy of the toolkit"). From the job directory:

```powershell
python -I <skill>\scripts\job_copy.py work        # creates work\toolkit\{scripts,data,examples,node_modules}

# inspect a score
node toolkit\scripts\gp_read.mjs example.gp

# export the JSON intermediate representation (IR) for editing
node toolkit\scripts\gp_read.mjs example.gp --json > example.ir.json

# compile IR / alphaTex / MusicXML back to .gp (verifies automatically)
node toolkit\scripts\gp_compile.mjs example.ir.json -o out.gp

# verify and render an SVG preview
node toolkit\scripts\gp_verify.mjs out.gp --expect example.ir.json --render out.svg

# render GP-like pages (PNG/SVG/PDF); options and known differences: references/gp-render.md
node toolkit\scripts\gp_render.mjs out.gp -o preview --dpi 150

# supported PDF: probe, extract, build, independently audit
python -I toolkit\scripts\pdf_transcribe.py probe score.pdf --out work\probe
python -I toolkit\scripts\pdf_transcribe.py extract score.pdf --out work\transcription --tempo 120
node toolkit\scripts\gp_from_pdf_model.mjs work\transcription\score.json -o out.gp
node toolkit\scripts\gp_verify.mjs out.gp
python -I toolkit\scripts\pdf_gp_audit.py out.gp work\transcription\score.json
```

Self-check after changing toolkit code (run against the skill checkout): `node scripts\selfcheck.mjs`.

Repo layout: `SKILL.md` (workflows + two jobs: faithful transcription vs guitar arrangement),
`scripts/` (GP and PDF toolkit + `selfcheck.mjs`), `data/glyph-rules.json` (normalized vector-glyph
rules), `references/` (IR schema, techniques, fretboard fingering, arranging rules, GPIF quirks,
notation marks, PDF model/subagent/workflow docs), `examples/`, `evals/` (task and trigger evals).

## How it works

- `.gp` is a zip; the score lives in `Content/score.gpif`. The toolkit reads it into a JSON IR, and edits go through that IR — binaries are never edited by hand.
- Compilation turns the IR into alphaTex, builds a score with [alphaTab](https://github.com/CoderLine/alphaTab) 1.9.0 and exports it with `Gp7Exporter`. Post-processing patches known exporter issues (artificial-harmonic octave, arpeggio/brush XProperty ids and scale, empty/simile bars, MIDI program, fret count, tuning tag, tempo-text order).
- `gp_verify` re-parses the output, checks structural invariants, diffs every event against the expected IR and can render a headless SVG preview; `gp_render.mjs` renders the full score to GP-like A4 pages (PNG/SVG/PDF, alphaTab + resvg; see `references/gp-render.md`).
- Non-stringed (piano) tracks are built with the alphaTab object model and finished with `postProcessPianoGpif` **and** `applyGpRsePatch` (see `examples/piano_gp_example.mjs`): the staff `Tuning` properties stay in the GPIF (guitar tuning on the treble staff, 5-string bass on the bass staff), every note carries a `String`/`Fret` position consistent with `Midi` (absent → MIDI mode is silent), and GP's native Acoustic Piano RSE blocks make RSE playback work. Removing the tuning breaks playback in Guitar Pro (all-C tuning).
- Drum-kit tracks are outside the IR: patch `Content/score.gpif` text in place and verify through the alphaTab model (`SKILL.md` Workflow G, `references/gpif-quirks.md`).

## Limits

- Recompiling via the IR supports one track and one voice per bar (reading supports more) and writes a clean MIDI file — RSE presets, effects and embedded audio do not carry over for stringed scores.
- Percussion tracks are not modeled in the IR.
- PDF automation supports SMuFL text-layer PDFs and fontless-vector two-staff systems with the rules in `data/glyph-rules.json`; scanned pages and other layouts need an optional Audiveris OMR draft (rough, reviewed) or visual transcription. MIDI import is not provided.
- Guitar Pro playback itself cannot be verified locally; play-test in Guitar Pro (both RSE and MIDI sound sources) is the acceptance test for piano files.

See `SKILL.md` for workflows and `references/` for the IR schema, technique mappings, GPIF quirks, PDF-score pipeline/model contract, subagent file contracts and guitar-arranging rules.

## License

MIT
