#!/usr/bin/env node
// Verify a .gp file: structural invariants, optional IR diff, optional SVG preview render.
import fs from 'node:fs';
import path from 'node:path';
import {
  readGpFile, readGpContainer, isGpContainer, irFromGpif, validateIr, structuralCheck, diffIr,
  eventsFromIr, renderSvg,
} from './gp_lib.mjs';

function usage() {
  console.log('Usage: node gp_verify.mjs <file.gp> [--expect ir.json] [--render out.svg] [--width 1100] [--json]');
}
const args = process.argv.slice(2);
if (!args.length || args.includes('-h') || args.includes('--help')) { usage(); process.exit(args.length ? 0 : 1); }
let file = null, expectFile = null, renderOut = null, width = 1100, asJson = false;
for (let i = 0; i < args.length; i++) {
  const a = args[i];
  if (a === '--expect') expectFile = args[++i];
  else if (a === '--render') renderOut = args[++i];
  else if (a === '--width') width = Number(args[++i]);
  else if (a === '--json') asJson = true;
  else if (!a.startsWith('--') && !file) file = a;
  else { console.error(`Unknown argument: ${a}`); usage(); process.exit(1); }
}
if (!file) { usage(); process.exit(1); }

try {
  const raw = fs.readFileSync(file);
  let actualIr, bytes = raw;
  if (isGpContainer(raw)) {
    const c = readGpContainer(raw);
    actualIr = irFromGpif(c.gpifXml);
  } else {
    const r = readGpFile(file);
    actualIr = r.ir;
  }
  const result = { file, errors: [], warnings: [], events: 0, rendered: null };
  const sc = structuralCheck(actualIr);
  result.errors.push(...sc.errors);
  result.warnings.push(...sc.warnings);
  if (expectFile) {
    const expectIr = JSON.parse(fs.readFileSync(expectFile, 'utf8'));
    const v = validateIr(expectIr);
    result.errors.push(...v.errors.map((e) => `expected IR: ${e}`));
    const d = diffIr(expectIr, actualIr);
    result.errors.push(...d.errors);
    result.warnings.push(...d.warnings);
  }
  result.events = eventsFromIr(actualIr, 0).length;
  if (renderOut) {
    const svg = await renderSvg(bytes, { width });
    fs.mkdirSync(path.dirname(path.resolve(renderOut)), { recursive: true });
    fs.writeFileSync(renderOut, svg, 'utf8');
    result.rendered = { path: renderOut, bytes: svg.length };
  }
  result.pass = result.errors.length === 0;
  if (asJson) {
    console.log(JSON.stringify(result, null, 2));
  } else {
    console.log(`${result.pass ? 'PASS' : 'FAIL'}: ${file}  (${result.events} events, ${result.errors.length} errors, ${result.warnings.length} warnings)`);
    for (const w of result.warnings) console.log(`  warn: ${w}`);
    for (const e of result.errors) console.error(`  ERROR: ${e}`);
    if (result.rendered) console.log(`  rendered ${result.rendered.path} (${result.rendered.bytes} bytes SVG)`);
  }
  process.exit(result.pass ? 0 : 2);
} catch (e) {
  console.error(`gp_verify failed: ${e.message}`);
  if (process.env.GP_DEBUG && e.stack) console.error(e.stack);
  process.exit(1);
}
