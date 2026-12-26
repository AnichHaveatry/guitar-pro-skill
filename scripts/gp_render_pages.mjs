#!/usr/bin/env node
// Render every GP page to SVG, and to PNG when resvg is available.
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import * as alphaTab from '@coderline/alphatab';

const [input, prefix = 'preview', widthArg = '1100'] = process.argv.slice(2);
if (!input) {
  console.log('Usage: node scripts/gp_render_pages.mjs <in.gp> [outPrefix] [widthPx]');
  process.exit(1);
}
const width = Number(widthArg);
const settings = new alphaTab.Settings();
settings.core.enableLazyLoading = false;
settings.display.layoutMode = alphaTab.LayoutMode.Page;
const score = alphaTab.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(fs.readFileSync(input)), settings);
const renderer = new alphaTab.rendering.ScoreRenderer(settings);
renderer.width = width;
const pages = [];
renderer.partialRenderFinished.on(event => pages.push(event.renderResult));
await renderer.renderScore(score, [0]);

const here = path.dirname(fileURLToPath(import.meta.url));
const font = path.join(here, '..', 'node_modules', '@coderline', 'alphatab', 'dist', 'font', 'Bravura.otf');
const resvg = process.env.GP_RESVG || 'resvg';
const hasResvg = spawnSync(resvg, ['--version'], { stdio: 'ignore' }).status === 0;
fs.mkdirSync(path.dirname(path.resolve(prefix)), { recursive: true });
let pngCount = 0;
pages.forEach((result, index) => {
  const svg = result.replace(/(<svg[^>]*>)/, '$1<rect width="100%" height="100%" fill="white"/><style>text{font-family:Bravura;stroke:none}</style>');
  const svgPath = `${prefix}-${index + 1}.svg`;
  fs.writeFileSync(svgPath, svg);
  if (hasResvg) {
    execFileSync(resvg, ['--use-font-file', font, '--background', 'white', '-w', String(width), svgPath, `${prefix}-${index + 1}.png`], { stdio: 'pipe' });
    pngCount++;
  }
});
console.log(JSON.stringify({ input, pages: pages.length, svgPages: pages.length, pngPages: pngCount,
  renderer: 'alphaTab (not Guitar Pro)', resvg: hasResvg ? resvg : null }));
if (!hasResvg) console.warn('WARN: resvg not found; SVGs written. Set GP_RESVG or put resvg on PATH for PNG output.');
