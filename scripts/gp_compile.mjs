#!/usr/bin/env node
// Compile a JSON IR, alphaTex, MusicXML or existing GP score into a Guitar Pro 7/8 .gp file, then verify it.
import fs from 'node:fs';
import path from 'node:path';
import {
  IR_FORMAT, readGpFile, compileIrToGp, convertWithAlphaTab, convertAlphaTex, readGpContainer, irFromGpif,
  validateIr, structuralCheck, diffIr, eventsFromIr,
} from './gp_lib.mjs';

function usage() {
  console.log('Usage: node gp_compile.mjs <input.ir.json|input.atex|input.musicxml|input.mxl|input.gp> -o <out.gp> [--dump-tex] [--no-verify] [--quiet]');
}
const args = process.argv.slice(2);
if (!args.length || args.includes('-h') || args.includes('--help')) { usage(); process.exit(args.length ? 0 : 1); }
let input = null, out = null, dumpTex = false, verify = true, quiet = false;
for (let i = 0; i < args.length; i++) {
  const a = args[i];
  if (a === '-o' || a === '--out') out = args[++i];
  else if (a === '--dump-tex') dumpTex = true;
  else if (a === '--no-verify') verify = false;
  else if (a === '--quiet') quiet = true;
  else if (!a.startsWith('--') && !input) input = a;
  else { console.error(`Unknown argument: ${a}`); usage(); process.exit(1); }
}
if (!input || !out) { usage(); process.exit(1); }

const log = (...a) => { if (!quiet) console.log(...a); };
const reportErrors = (label, list) => { for (const e of list) console.error(`  ERROR [${label}] ${e}`); };

try {
  const ext = path.extname(input).toLowerCase();
  let bytes, expectIr = null, tex = null;
  const raw = fs.readFileSync(input);

  if (ext === '.json') {
    const ir = JSON.parse(raw.toString('utf8'));
    if (ir.format && ir.format !== IR_FORMAT) console.error(`warning: IR format "${ir.format}" is not ${IR_FORMAT}`);
    const v = validateIr(ir);
    for (const w of v.warnings) log(`  warn: ${w}`);
    if (v.errors.length) { reportErrors('ir', v.errors); console.error('IR validation failed; nothing written'); process.exit(1); }
    const res = compileIrToGp(ir);
    bytes = res.bytes; tex = res.tex; expectIr = ir;
    if (dumpTex) console.log(tex);
  } else if (ext === '.atex' || ext === '.alphatex' || ext === '.txt') {
    bytes = convertAlphaTex(raw.toString('utf8'));
  } else if (ext === '.xml' || ext === '.musicxml' || ext === '.mxl') {
    bytes = convertWithAlphaTab(raw);
  } else if (ext === '.gp' || ext === '.gpif' || ext === '.gp3' || ext === '.gp4' || ext === '.gp5' || ext === '.gpx') {
    const { ir } = readGpFile(input);
    const v = validateIr(ir);
    for (const w of v.warnings) log(`  warn: ${w}`);
    if (v.errors.length) { reportErrors('ir', v.errors); console.error('IR validation failed; nothing written'); process.exit(1); }
    log('note: recompiling an existing score creates a clean MIDI-engine file (RSE soundbank/effects and embedded audio are not copied).');
    const res = compileIrToGp(ir);
    bytes = res.bytes; tex = res.tex; expectIr = ir;
    if (dumpTex) console.log(tex);
  } else {
    // sniff content
    const text = ext === '.json' ? '' : raw.toString('utf8').trimStart();
    if (text.startsWith('{')) {
      const ir = JSON.parse(text);
      const res = compileIrToGp(ir);
      bytes = res.bytes; tex = res.tex; expectIr = ir;
    } else if (text.startsWith('<')) bytes = convertWithAlphaTab(raw);
    else bytes = convertAlphaTex(text);
  }

  fs.mkdirSync(path.dirname(path.resolve(out)), { recursive: true });
  fs.writeFileSync(out, bytes);
  log(`wrote ${out} (${bytes.length} bytes)`);

  if (verify) {
    const { gpifXml } = readGpContainer(bytes);
    const actualIr = irFromGpif(gpifXml);
    const sc = structuralCheck(actualIr);
    let errors = [...sc.errors], warnings = [...sc.warnings];
    if (expectIr) {
      const d = diffIr(expectIr, actualIr);
      errors.push(...d.errors); warnings.push(...d.warnings);
    }
    for (const w of warnings) log(`  warn: ${w}`);
    const events = eventsFromIr(actualIr, 0).length;
    if (errors.length) {
      reportErrors('verify', errors);
      console.error(`FAIL: ${errors.length} error(s), ${warnings.length} warning(s); ${events} events checked`);
      process.exit(2);
    }
    log(`PASS: ${events} events, ${warnings.length} warning(s)`);
  }
} catch (e) {
  console.error(`gp_compile failed: ${e.message}`);
  if (e.stack && process.env.GP_DEBUG) console.error(e.stack);
  process.exit(1);
}
