# guitar-pro-skill

A Claude Code skill for Guitar Pro 7/8 (`.gp`) files: read, generate, edit, verify and preview guitar tabs.

Supports bends, slides, hammer-on/pull-off, tapping, natural/artificial harmonics, palm mute, let ring, vibrato, grace notes, dead notes, ties, arpeggio, brush/strum and tuplets. Converts MusicXML / alphaTex / legacy GP into `.gp`.

## Install

```powershell
git clone https://github.com/AnichHaveatry/guitar-pro-skill.git "$HOME\.claude\skills\guitar-pro"
cd "$HOME\.claude\skills\guitar-pro"; npm install
```

Requires Node 18+. New Claude Code sessions pick the skill up automatically.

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
```

## How it works

- `.gp` is a zip; the score lives in `Content/score.gpif`. The toolkit reads it into a JSON IR, and edits go through that IR — binaries are never edited by hand.
- Compilation turns the IR into alphaTex, builds a score with [alphaTab](https://github.com/CoderLine/alphaTab) 1.9.0 and exports it with `Gp7Exporter`. Post-processing patches known exporter issues (artificial-harmonic octave, arpeggio/brush XProperty ids, empty/simile bars, MIDI program, fret count, tuning tag).
- `gp_verify` re-parses the output, checks structural invariants, diffs every event against the expected IR and can render a headless SVG preview.

## Limits

- Compile supports one track and one voice per bar (reading supports more).
- Recompiled files use clean MIDI sounds; RSE presets/effects and embedded audio are not carried over.
- No image/PDF OMR or MIDI import yet.

See `SKILL.md` for workflows and `references/` for the IR schema, technique mappings and guitar-arranging rules.

## License

MIT
