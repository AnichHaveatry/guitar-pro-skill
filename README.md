# guitar-pro-skill

A Claude Code skill for Guitar Pro 7/8 (`.gp`) files: read, generate, edit, verify and preview guitar tabs.

Supports bends, slides, hammer-on/pull-off, tapping, natural/artificial harmonics, palm mute, let ring, vibrato, grace notes, dead notes, ties, arpeggio, brush/strum and tuplets. Handles guitar tablature as well as non-stringed piano tracks (two-staff grand staff with GP-native staff tunings). Converts MusicXML / alphaTex / legacy GP into `.gp`, and transcribes supported fontless-vector two-staff PDF scores through a reusable, rule-driven pipeline.

## Install

```powershell
git clone https://github.com/AnichHaveatry/guitar-pro-skill.git "$HOME\.claude\skills\guitar-pro"
cd "$HOME\.claude\skills\guitar-pro"; npm install
```

Requires Node 18+. PDF extraction additionally requires Python 3.10+; install `python -m pip install -r requirements-pdf.txt` (`pymupdf` and `Pillow`) before using the PDF tools. New Claude Code sessions pick the skill up automatically.

## Usage

```powershell
# inspect a score
node scripts\gp_read.mjs example.gp

# export the JSON intermediate representation (IR) for editing
node scripts\gp_read.mjs example.gp --json > example.ir.json

# compile IR / alphaTex / MusicXML back to .gp (verifies automatically)
node scripts\gp_compile.mjs example.ir.json -o out.gp

# verify and render an SVG preview
node scripts\gp_verify.mjs out.gp --expect example.ir.json --render out.svg

# self-check of the toolkit after changing scripts/ or gp_lib.mjs
node scripts\selfcheck.mjs

# supported fontless-vector PDF: probe, extract, build, independently audit
python -I scripts\pdf_transcribe.py probe score.pdf --out work\probe
python -I scripts\pdf_transcribe.py extract score.pdf --out work\transcription --tempo 120
node scripts\gp_from_pdf_model.mjs work\transcription\score.json -o out.gp
node scripts\gp_verify.mjs out.gp
python -I scripts\pdf_gp_audit.py out.gp work\transcription\score.json
```

Repo layout: `SKILL.md` (workflows + two jobs: faithful transcription vs guitar arrangement),
`scripts/` (GP and PDF toolkit + `selfcheck.mjs`), `data/glyph-rules.json` (normalized vector-glyph
rules), `references/` (IR schema, techniques, fretboard fingering, arranging rules, GPIF quirks,
notation marks, PDF model/subagent/workflow docs), `examples/`, `evals/` (task and trigger evals).

## How it works

- `.gp` is a zip; the score lives in `Content/score.gpif`. The toolkit reads it into a JSON IR, and edits go through that IR — binaries are never edited by hand.
- Compilation turns the IR into alphaTex, builds a score with [alphaTab](https://github.com/CoderLine/alphaTab) 1.9.0 and exports it with `Gp7Exporter`. Post-processing patches known exporter issues (artificial-harmonic octave, arpeggio/brush XProperty ids, empty/simile bars, MIDI program, fret count, tuning tag).
- `gp_verify` re-parses the output, checks structural invariants, diffs every event against the expected IR and can render a headless SVG preview.
- Non-stringed (piano) tracks are built with the alphaTab object model and finished with `postProcessPianoGpif` (see `examples/piano_gp_example.mjs`): the staff `Tuning` properties stay in the GPIF (guitar tuning on the treble staff, 5-string bass on the bass staff), and every note carries `ConcertPitch/Fret/Midi/String/TransposedPitch` — the `String`/`Fret` position is consistent with the staff tuning because Guitar Pro's MIDI engine derives pitch from it. Removing the tuning or the `String`/`Fret` position breaks playback in Guitar Pro (tuning → all-C; missing fret → MIDI silent).

## Limits

- Compile supports one track and one voice per bar (reading supports more).
- Recompiled files use clean MIDI sounds; RSE presets/effects and embedded audio are not carried over.
- PDF automation is limited to supported fontless-vector two-staff systems and known glyph rules;
  scanned-image OMR and other PDF layouts are not fully automated. Uncertain marks remain review items.
- MIDI import is not provided.

See `SKILL.md` for workflows and `references/` for the IR schema, technique mappings, GPIF quirks, PDF-score pipeline/model contract, subagent file contracts and guitar-arranging rules.

## License

MIT
