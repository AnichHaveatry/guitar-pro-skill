# Rendering score pages (gp_render.mjs)

`scripts/gp_render.mjs` renders a `.gp` (GP3–8; also GPX / MusicXML / alphaTex) to A4 pages as
**PNG / SVG / PDF** with alphaTab 1.9.0 + resvg, calibrated against Guitar Pro 8 print output. It
needs no Guitar Pro install and no running GP process. Fonts (Bravura) are embedded in
`scripts/assets/embedded.mjs`; CJK text falls back to the system SimSun font (Windows).

## Usage

```powershell
node toolkit/scripts/gp_render.mjs <input.gp> -o <outdir> [--format png|svg|pdf] [--name NAME]
     [--dpi 300] [--tracks auto|all|visible|0|0,1] [--layout auto|page|vertical]
     [--pages all|2|1-3|1,4] [--transparent]
```

| Option | Meaning |
| --- | --- |
| `-o, --out <dir>` | Output directory (required, created) |
| `--format png` | Default. One PNG per page: `<name>_01.png` …, A4 at `--dpi` (2480×3508 at 300) |
| `--format svg` | One standalone SVG per page: `<name>_01.svg` (Bravura embedded as woff2) |
| `--format pdf` | One `<name>.pdf`, A4, raster pages at `--dpi` (not vector; use svg for vector) |
| `--name <name>` | Output prefix; default = input file stem |
| `--dpi <n>` | Default 300; 150 is ~4× faster and enough to read notes and compare layout |
| `--tracks <sel>` | `auto` (default: the track saved as active in the file), `all`/`visible` (visible tracks as a multi-track score), or comma-separated 0-based indices (`0`, `0,2`) |
| `--layout <mode>` | `auto` (default: page or vertical as saved in `Content/LayoutConfiguration`), `page` (A4 pages), `vertical` (one continuous single page, as GP's vertical view) |
| `--pages <sel>` | `all` (default) or 1-based pages: `2`, `1-3`, `1,4` |
| `--transparent` | Transparent page background (png/svg only) |

Stdout ends with one JSON line:
`{"ok":true,"pages":N,"written":W,"files":[...],"format":"png","dpi":300,"layout":"page","tracks":[...],"engine":"alphaTab 1.9.0 (independent renderer, not Guitar Pro)"}`.
Errors print `gp_render: <reason>` on stderr and exit non-zero.

Typical review render (all pages, readable at full size):

```powershell
node toolkit/scripts/gp_render.mjs out.gp -o work/preview --dpi 150
```

A single page for a quick look: `--pages 1 --dpi 150`. For a drum track that is not the active
track: `--tracks <index>`.

## What is calibrated to Guitar Pro

- A4 portrait, margins from the file's `PageSetup/page*Margin` (default 10/10/15/10 mm), footer
  `page/total` on page view only.
- `Content/BinaryStylesheet`: font table `Global/Font/<item>/(name,size,bold,italic)`, staff size
  `Global/spaceSizeMM` (glyphs, TAB line spacing and font sizes scale with it), system spacing
  `System/SpacingBetweenSystems`, effect labels (`Global/Font/<effect>/text`, e.g. `let ring`,
  `P.M.`), tuning-name display (plucked instruments only), vertical/horizontal track name.
- Page view: system breaks follow the GPIF `SystemsLayout` (uniform layouts use `barsPerRow`);
  header (title/subtitle/artist/tuning name/tempo mark) and first-system spacing follow GP's
  vertical positions, including room for section markers (`Intro`, `[A]`, …); page breaks follow
  GP's page geometry; bar numbers sit above the first staff line.
- Vertical view: systems only (no title block, no footer), 8 mm side margins, 15 mm bottom margin,
  everything on one tall page.

## Known differences from Guitar Pro 8

- **Not pixel-identical.** Clefs, noteheads, stems, ties and accidentals are alphaTab/Bravura
  glyphs, so small differences (1–2 px at 150 dpi) remain in dynamics, chord diagrams, grace
  notes and similar marks.
- **Section markers on later systems** sit closer to the staff than in GP (alphaTab places them
  ~21 px above at 150 dpi; GP ~57 px), so systems carrying a marker are 6–20 px shorter and later
  systems on the same page sit slightly higher. The first system already reserves GP's space.
- **Vertical view line breaks** follow alphaTab's auto-wrapping, not GP's (bars per row and total
  height differ); empty-bar rests and the space above the first system also differ.
- **Let ring / P.M. / w/slide effect lines**: label wording matches, dot/dash pattern and the
  line start/end differ slightly.
- **Tempo mark**: the note glyph is Bravura's and slightly wider/taller than GP's; `= N` digits
  and spacing can differ by 1–2 px.
- **PDF pages are raster images**; SVGs are vector.
- **Attribution**: every render includes the grey `♪ alphaTab.net` vector attribution at the top
  right of the first system. alphaTab's license requires it — leave it in place (removal needs a
  license from https://alphatab.net/docs/attribution).

## Custom probes

For a one-off partial/zoomed render, drive alphaTab directly: `ScoreRenderer` with
`partialRenderFinished` gives one SVG fragment per system; for pagination similar to
`gp_render.mjs` see its comments on `display.scale`, padding and `systemPadding*`. `gp_verify
--render out.svg` remains the quick single-SVG check of a file.
