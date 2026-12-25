#!/usr/bin/env node
// Read a Guitar Pro / MusicXML / alphaTex score and print its IR (JSON) or a human-readable summary.
import { readGpFile, formatIrText } from './gp_lib.mjs';

function usage() {
  console.log('Usage: node gp_read.mjs <score.gp|score.gpif|score.gp5|score.gpx|score.musicxml|score.mxl> [--json] [--bar N]');
}
const args = process.argv.slice(2);
if (!args.length || args.includes('-h') || args.includes('--help')) { usage(); process.exit(args.length ? 0 : 1); }
let file = null, json = false, bar = null;
for (let i = 0; i < args.length; i++) {
  const a = args[i];
  if (a === '--json') json = true;
  else if (a === '--bar') bar = Number(args[++i]);
  else if (!a.startsWith('--') && !file) file = a;
  else { console.error(`Unknown argument: ${a}`); usage(); process.exit(1); }
}
if (!file) { usage(); process.exit(1); }
try {
  const { ir, source } = readGpFile(file);
  if (json) {
    const out = bar == null ? ir : { ...ir, tracks: ir.tracks.map((t) => ({ ...t, bars: t.bars[bar - 1] ? [t.bars[bar - 1]] : [] })) };
    console.log(JSON.stringify(out, null, 2));
  } else {
    console.log(`source: ${source}`);
    console.log(formatIrText(ir, { bar }));
  }
} catch (e) {
  console.error(`gp_read failed: ${e.message}`);
  process.exit(1);
}
