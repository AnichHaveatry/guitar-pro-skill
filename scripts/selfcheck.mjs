#!/usr/bin/env node
// Self-check of the toolkit (run after changing scripts/ or gp_lib.mjs):
// compiles + verifies the bundled IR examples, round-trips gp_read, and builds + verifies the
// piano example (checks the RSE + String/Fret piano output).
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { readGpContainer } from './gp_lib.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '..');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'gp-smoke-'));
const node = (script, args) => execFileSync(process.execPath, [path.join(root, script), ...args], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
const python = (script, args) => execFileSync('python', ['-I', path.join(root, script), ...args], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });

let failed = 0;
const step = (name, fn) => {
  try { const info = fn(); console.log(`ok   ${name}${info ? ` (${info})` : ''}`); }
  catch (e) { failed++; console.log(`FAIL ${name}: ${String(e.stderr || e.message).trim().split('\n').slice(-3).join(' | ')}`); }
};

for (const ex of ['example.ir.json', 'dropd.ir.json']) {
  const ir = path.join('examples', ex);
  const out = path.join(tmp, ex.replace('.json', '.gp'));
  step(`compile ${ex}`, () => { node('scripts/gp_compile.mjs', [path.join(root, ir), '-o', out, '--quiet']); return null; });
  step(`verify ${ex}`, () => node('scripts/gp_verify.mjs', [out, '--expect', path.join(root, ir)]).trim().split('\n')[0]);
  step(`read ${ex}`, () => { const j = JSON.parse(node('scripts/gp_read.mjs', [out, '--json'])); return `${j.tracks.length} track, ${j.tracks[0].bars.length} bars`; });
}

step('piano example', () => {
  const out = path.join(tmp, 'piano.gp');
  node('examples/piano_gp_example.mjs', [out]);
  const v = node('scripts/gp_verify.mjs', [out]).trim().split('\n')[0];
  const gpif = readGpContainer(fs.readFileSync(out)).gpifXml;
  const notes = (gpif.match(/<Note id=/g) || []).length;
  const withPos = (gpif.match(/<Property name="String">/g) || []).length;
  const withFret = (gpif.match(/<Property name="Fret">/g) || []).length;
  if (notes === 0 || withPos !== notes || withFret !== notes) throw new Error(`piano notes ${notes}, String ${withPos}, Fret ${withFret}`);
  if (!gpif.includes('<AudioEngineState>RSE</AudioEngineState>')) throw new Error('piano AudioEngineState is not RSE');
  if (/<Property name="Fret"><Fret>-?\d{6,}<\/Fret>/.test(gpif)) throw new Error('piano note with unset Fret (INT_MIN)');
  return `${v}; ${notes} notes with String/Fret`;
});

step('BinaryStylesheet read/patch', () => {
  const src = path.join(tmp, 'piano.gp');
  const out = path.join(tmp, 'piano-bs.gp');
  const key = 'System/horizontalTrackNameOnFirstSystem';
  const before = python('scripts/gp_binary_stylesheet.py', [src, '--get', key]).trim();
  python('scripts/gp_binary_stylesheet.py', [src, '--set', `${key}=true`, '-o', out]);
  const after = python('scripts/gp_binary_stylesheet.py', [out, '--get', key]).trim();
  if (!before.endsWith('= 0') || !after.endsWith('= 1')) throw new Error(`before "${before}", after "${after}"`);
  const verify = node('scripts/gp_verify.mjs', [out]).trim().split('\n')[0];
  return `${before} -> ${after}; ${verify}`;
});

step('PDF toolkit self-test', () => python('scripts/pdf_transcribe.py', ['self-test']).trim());

step('PDF model → GP → independent audit', () => {
  const model = path.join(root, 'examples', 'pdf_score_example.json');
  const out = path.join(tmp, 'pdf-example.gp');
  node('scripts/gp_from_pdf_model.mjs', [model, '-o', out]);
  const verify = node('scripts/gp_verify.mjs', [out]).trim().split('\n')[0];
  const audit = python('scripts/pdf_gp_audit.py', [out, model]).trim().split('\n')[0];
  // Bar 1 bass holds a half-note chord and bar 2 bass a whole-note one: the roll lasts a quarter of
  // the note value (half chord 1920 ticks → alphaTab 480 → GP 240; whole chord 3840 → 960 → GP 480).
  const gpif = readGpContainer(fs.readFileSync(out)).gpifXml;
  const arpDur = [...gpif.matchAll(/<XProperty id="687931393">\s*<Int>(-?\d+)<\/Int><\/XProperty>/g)].map(m => Number(m[1]));
  if (arpDur.length !== 2 || arpDur[0] !== 240 || arpDur[1] !== 480) throw new Error(`arpeggio durations ${arpDur.join(', ')} (want 240, 480)`);
  return `${verify}; ${audit}`;
});

step('PDF multi-voice model → GP → independent audit', () => {
  const model = path.join(root, 'examples', 'pdf_score_multivoice.json');
  const out = path.join(tmp, 'pdf-multivoice.gp');
  node('scripts/gp_from_pdf_model.mjs', [model, '-o', out]);
  const verify = node('scripts/gp_verify.mjs', [out]).trim().split('\n')[0];
  const audit = python('scripts/pdf_gp_audit.py', [out, model]).trim().split('\n')[0];
  const gpif = readGpContainer(fs.readFileSync(out)).gpifXml;
  for (const tag of ['<Legato origin="true"', '<Directions><Target>', '<Text><![CDATA[Allegretto]]></Text>', '<FreeText><![CDATA[dolce]]></FreeText>']) {
    if (!gpif.includes(tag)) throw new Error(`multi-voice PDF example GPIF is missing ${tag}`);
  }
  // Guitar Pro reads automation fields in order and wraps tempo words in CDATA: Text must precede Value.
  if (!/<Automation><Type>Tempo[\s\S]*?<Text><!\[CDATA\[Allegretto\]\]><\/Text><Value>/.test(gpif)) {
    throw new Error('tempo automation must place <Text><![CDATA[...]]></Text> before <Value> for Guitar Pro');
  }
  return `${verify}; ${audit}`;
});

step('PDF multi-track (transposing instrument + lyrics) → GP → independent audit', () => {
  const model = path.join(root, 'examples', 'pdf_score_multitrack.json');
  const out = path.join(tmp, 'pdf-multitrack.gp');
  node('scripts/gp_from_pdf_model.mjs', [model, '-o', out]);
  const verify = node('scripts/gp_verify.mjs', [out]).trim().split('\n')[0];
  const audit = python('scripts/pdf_gp_audit.py', [out, model]).trim().split('\n')[0];
  const gpif = readGpContainer(fs.readFileSync(out)).gpifXml;
  if ((gpif.match(/<Track\b/g) || []).length !== 2) throw new Error('expected 2 tracks');
  if (!gpif.includes('<Name><![CDATA[Clarinet in Bb]]></Name>')) throw new Error('clarinet track name missing');
  if (!/<Transpose><Chromatic>10<\/Chromatic><Octave>-1<\/Octave><\/Transpose>/.test(gpif)) {
    throw new Error('Bb clarinet track Transpose should be chromatic 10 / octave -1');
  }
  if ((gpif.match(/<AudioEngineState>RSE<\/AudioEngineState>/g) || []).length !== 1
      || (gpif.match(/<AudioEngineState>MIDI<\/AudioEngineState>/g) || []).length !== 1) {
    throw new Error('expected RSE for piano and MIDI for clarinet');
  }
  if (!gpif.includes('Hel lo world end') || !gpif.includes('嗨 世界')) throw new Error('lyrics missing');
  // Written C5 (model 72) on Bb clarinet sounds Bb4 (MIDI 70); TransposedPitch keeps written C5.
  if (!/<Property name="Midi"><Number>70<\/Number><\/Property>/.test(gpif)
      || !/<Property name="ConcertPitch"><Pitch><Step>A<\/Step><Accidental>#<\/Accidental><Octave>5<\/Octave><\/Pitch><\/Property>/.test(gpif)
      || !/<Property name="TransposedPitch"><Pitch><Step>C<\/Step><Accidental\s*\/><Octave>6<\/Octave><\/Pitch><\/Property>/.test(gpif)) {
    throw new Error('clarinet concert/transposed pitch mismatch');
  }
  return `${verify}; ${audit}`;
});

step('PDF model sections / triplet feel / grace rhythm', () => {
  const model = JSON.parse(fs.readFileSync(path.join(root, 'examples', 'pdf_score_multivoice.json'), 'utf8'));
  model.master = model.master || {};
  model.master.sections = [{ bar: 1, marker: 'A', text: '' }, { bar: 2, marker: 'B', text: 'Coda' }];
  model.master.tripletFeels = [{ from: 1, to: 2, value: 'Triplet16th' }];
  const first = model.bars[0].voices.treble[0];
  first.splice(0, 0, { ...first[0], dur: '16th', dots: 0, grace: true });
  const mpath = path.join(tmp, 'pdf-swing.json');
  fs.writeFileSync(mpath, JSON.stringify(model));
  const out = path.join(tmp, 'pdf-swing.gp');
  node('scripts/gp_from_pdf_model.mjs', [mpath, '-o', out]);
  const verify = node('scripts/gp_verify.mjs', [out]).trim().split('\n')[0];
  const audit = python('scripts/pdf_gp_audit.py', [out, mpath]).trim().split('\n')[0];
  const gpif = readGpContainer(fs.readFileSync(out)).gpifXml;
  if ((gpif.match(/<TripletFeel>Triplet16th<\/TripletFeel>/g) || []).length !== 2) throw new Error('Triplet16th not written on both bars');
  if (!gpif.includes('<Letter><![CDATA[A]]></Letter>') || !gpif.includes('<Text><![CDATA[Coda]]></Text>')) throw new Error('sections missing');
  return `${verify}; ${audit}`;
});

step('PDF tempo note value / mid-bar tempo', () => {
  const model = JSON.parse(fs.readFileSync(path.join(root, 'examples', 'pdf_score_multivoice.json'), 'utf8'));
  model.tempo = [
    { bar: 1, bpm: 112, note: 'eighth', text: 'Larghetto' },
    { bar: 2, bpm: 40, ratio: 0.5, text: 'Grave' },
  ];
  const mpath = path.join(tmp, 'pdf-tempo.json');
  fs.writeFileSync(mpath, JSON.stringify(model));
  const out = path.join(tmp, 'pdf-tempo.gp');
  node('scripts/gp_from_pdf_model.mjs', [mpath, '-o', out]);
  const verify = node('scripts/gp_verify.mjs', [out]).trim().split('\n')[0];
  const audit = python('scripts/pdf_gp_audit.py', [out, mpath]).trim().split('\n')[0];
  const gpif = readGpContainer(fs.readFileSync(out)).gpifXml;
  const automations = [...gpif.matchAll(/<Automation><Type>Tempo[\s\S]*?<\/Automation>/g)].map(m => m[0]);
  if (automations.length !== 2) throw new Error(`tempo automations ${automations.length} (want 2)`);
  if (!/<Position>0<\/Position>[\s\S]*?<Text><!\[CDATA\[Larghetto\]\]><\/Text><Value>112 1<\/Value>/.test(automations[0])) {
    throw new Error(`eighth-note tempo must be written as <Value>112 1</Value>: ${automations[0]}`);
  }
  if (!/<Position>0\.5<\/Position>[\s\S]*?<Value>40 2<\/Value>/.test(automations[1])) {
    throw new Error(`mid-bar tempo position/value missing: ${automations[1]}`);
  }
  return `${verify}; ${audit}`;
});

fs.rmSync(tmp, { recursive: true, force: true });
console.log(failed ? `SMOKE FAILED (${failed})` : 'SMOKE PASS');
process.exit(failed ? 1 : 0);
