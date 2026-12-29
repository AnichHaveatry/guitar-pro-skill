#!/usr/bin/env node
// Build a non-stringed multi-track GP file from a guitar-pro-pdf-score/1 model.
// Staves/tracks come from `meta.parts` (array of {name, shortName?, program, transposition,
// primaryChannel?, secondaryChannel?, staves: [staffName | {staff, clef?}]}); without `meta.parts`
// the classic single piano track with `treble` + `bass` staves is built.
// Each bar/staff may carry `voices: [[events], ...]` (several voices per staff, e.g. piano melody +
// accompaniment); `staff[staffName]` stays the single-voice fallback and the first voice.
import fs from 'node:fs';
import path from 'node:path';
import * as alphaTab from '@coderline/alphatab';
import { readGpContainer, writeGpContainer, postProcessGpif, postProcessPianoGpif, applyGpRsePatch } from './gp_lib.mjs';

const M = alphaTab.model;
const DUR = { whole: M.Duration.Whole, half: M.Duration.Half, quarter: M.Duration.Quarter, eighth: M.Duration.Eighth, '16th': M.Duration.Sixteenth, '32nd': M.Duration.ThirtySecond, '64th': M.Duration.SixtyFourth };
const TICKS = { whole: 3840, half: 1920, quarter: 960, eighth: 480, '16th': 240, '32nd': 120, '64th': 60 };
const DYN = { ppp: M.DynamicValue.PPP, pp: M.DynamicValue.PP, p: M.DynamicValue.P, mp: M.DynamicValue.MP, mf: M.DynamicValue.MF, f: M.DynamicValue.F, ff: M.DynamicValue.FF, fff: M.DynamicValue.FFF };
const CLEF = { treble: M.Clef.G2, bass: M.Clef.F4, alto: M.Clef.C3, tenor: M.Clef.C4, neutral: M.Clef.Neutral };
const ACCENTUATION = { normal: M.AccentuationType.Normal, heavy: M.AccentuationType.Heavy, tenuto: M.AccentuationType.Tenuto };

function ticksOf(event) {
  if (event.grace) return 0;
  let ticks = TICKS[event.dur];
  if (!ticks) throw new Error(`Unsupported duration ${event.dur}`);
  if (event.dots === 1) ticks = ticks * 3 / 2;
  else if (event.dots === 2) ticks = ticks * 7 / 4;
  if (event.tuplet) ticks = ticks * event.tuplet[1] / event.tuplet[0];
  return ticks;
}
function meterTicks(meter) {
  const [num, den] = meter.split('/').map(Number);
  return 3840 * num / den;
}
function voicesOf(bar, staff) {
  const v = bar.voices?.[staff];
  if (Array.isArray(v) && v.length) return v;
  return [bar.staff[staff]];
}
function partsOf(model) {
  const raw = (Array.isArray(model.meta?.parts) && model.meta.parts.length) ? model.meta.parts
    : (Array.isArray(model.tracks) && model.tracks.length) ? model.tracks : null;
  if (raw) {
    return raw.map((part, index) => ({
      name: part.name || `Part ${index + 1}`,
      shortName: part.shortName,
      program: part.program ?? 0,
      transposition: part.transposition ?? 0,
      primaryChannel: part.primaryChannel ?? index * 2,
      secondaryChannel: part.secondaryChannel ?? index * 2 + 1,
      staves: (part.staves || []).map((st) => (typeof st === 'string' ? { staff: st } : { ...st })),
    }));
  }
  let staffNames = Array.isArray(model.meta?.staves) && model.meta.staves.length
    ? model.meta.staves : Object.keys(model.bars?.[0]?.staff || {});
  if (!staffNames.length) staffNames = ['treble', 'bass'];
  const piano = staffNames.length === 2 && staffNames[0] === 'treble' && staffNames[1] === 'bass';
  return [{
    name: model.meta?.trackName || (piano ? 'Piano' : 'Part 1'),
    shortName: model.meta?.shortName,
    program: model.meta?.program ?? 0,
    transposition: 0,
    primaryChannel: 0,
    secondaryChannel: 1,
    staves: staffNames.map((staff) => (typeof staff === 'string' ? { staff } : { ...staff })),
  }];
}
function staffNamesOf(model) {
  return partsOf(model).flatMap((part) => part.staves.map((st) => st.staff));
}
function staffClefOf(model, staff) {
  for (const part of partsOf(model)) {
    for (const st of part.staves) if (st.staff === staff) return st.clef || null;
  }
  return null;
}
function staffTranspositionOf(model, staff) {
  for (const part of partsOf(model)) {
    if (part.staves.some((st) => st.staff === staff)) return part.transposition ?? 0;
  }
  return 0;
}
function padRestEvents(meter) {
  let ticks = meterTicks(meter);
  const out = [];
  const fill = [[5760, 'whole', 1], [3840, 'whole', 0], [2880, 'half', 1], [1920, 'half', 0],
    [1440, 'quarter', 1], [960, 'quarter', 0], [480, 'eighth', 0], [240, '16th', 0], [120, '32nd', 0], [60, '64th', 0]];
  for (const [t, dur, dots] of fill) {
    while (ticks >= t) { out.push({ kind: 'rest', dur, dots, grace: false, x: 0 }); ticks -= t; }
  }
  if (ticks > 0) out.push({ kind: 'rest', dur: 'whole', dots: 0, grace: false, x: 0 });
  return out;
}
function validate(model) {
  if (model.format !== 'guitar-pro-pdf-score/1') throw new Error(`Unsupported model format ${model.format}`);
  const errors = [];
  const parts = partsOf(model);
  for (const part of parts) {
    if (!part.staves.length) throw new Error(`Part ${part.name}: no staves`);
  }
  const staffNames = staffNamesOf(model);
  if (new Set(staffNames).size !== staffNames.length) throw new Error(`Duplicate staff names across parts: ${staffNames.join(', ')}`);
  const clefNames = new Set(Object.keys(CLEF));
  for (const bar of model.bars) {
    for (const staff of staffNames) {
      if (!bar.staff?.[staff]) throw new Error(`Bar ${bar.no}: missing ${staff} staff`);
      const clef = bar.clef?.[staff] || staffClefOf(model, staff) || 'treble';
      if (!clefNames.has(clef)) throw new Error(`Bar ${bar.no} ${staff}: unsupported clef ${clef}`);
      voicesOf(bar, staff).forEach((events, vi) => {
        const total = events.reduce((sum, event) => sum + ticksOf(event), 0);
        if (total !== meterTicks(bar.time)) errors.push(`bar ${bar.no} ${staff} v${vi}: ${total} != ${meterTicks(bar.time)} ticks`);
      });
    }
  }
  if (errors.length) throw new Error(`Model tick validation failed:\n${errors.slice(0, 20).join('\n')}`);
}

const args = process.argv.slice(2);
if (!args.length || args.includes('--help')) {
  console.log('Usage: node scripts/gp_from_pdf_model.mjs <score.json> -o <out.gp>');
  process.exit(args.length ? 0 : 1);
}
const modelPath = args[0];
const outIndex = args.indexOf('-o');
const out = outIndex >= 0 ? args[outIndex + 1] : 'score.gp';
const model = JSON.parse(fs.readFileSync(modelPath, 'utf8'));
validate(model);

const settings = new alphaTab.Settings();
const score = new M.Score();
score.title = model.meta?.title || 'Transcription';
score.subTitle = model.meta?.subTitle || '';
score.artist = model.meta?.artist || '';
score.album = model.meta?.album || '';
score.words = model.meta?.words || '';
score.music = model.meta?.music || '';
score.copyright = model.meta?.copyright || '';
score.tab = model.meta?.tab || '';
score.instructions = model.meta?.instructions || '';
score.notices = model.meta?.notices || '';
const TRACK_SPECS = partsOf(model);
const STAFF_NAMES = staffNamesOf(model);
const staffInstances = {};
const staffParts = new Map();
TRACK_SPECS.forEach((spec, trackIndex) => {
  const track = new M.Track();
  track.name = spec.name;
  if (spec.shortName) track.shortName = spec.shortName;
  track.playbackInfo.program = spec.program ?? 0;
  track.playbackInfo.primaryChannel = spec.primaryChannel ?? trackIndex * 2;
  track.playbackInfo.secondaryChannel = spec.secondaryChannel ?? trackIndex * 2 + 1;
  score.addTrack(track);
  for (const staffSpec of spec.staves) {
    const staff = new M.Staff();
    staff.showStandardNotation = true;
    staff.showTablature = false;
    staff.isPercussion = false;
    staff.standardNotationLineCount = 5;
    staff.capo = 0;
    staff.transpositionPitch = 0;
    staff.displayTranspositionPitch = spec.transposition ?? 0;
    track.addStaff(staff);
    staffInstances[staffSpec.staff] = staff;
    staffParts.set(staffSpec.staff, { spec, staffSpec });
  }
});

for (const sourceBar of model.bars) {
  const mb = new M.MasterBar();
  const [num, den] = sourceBar.time.split('/').map(Number);
  mb.timeSignatureNumerator = num;
  mb.timeSignatureDenominator = den;
  score.addMasterBar(mb);
}

const dynamicAt = new Map();
for (const mark of model.dynamics || []) {
  const value = DYN[mark.value];
  if (!value) throw new Error(`Unsupported dynamic ${mark.value} at bar ${mark.bar}`);
  dynamicAt.set(`${mark.bar}:${mark.staff}:${mark.voice ?? 0}:${mark.event}`, value);
}
const freeTextAt = new Map();
for (const mark of model.free_text || []) freeTextAt.set(`${mark.bar}:${mark.staff}:${mark.voice ?? 0}:${mark.event}`, mark.text);
const hairpinAt = new Map();
for (const mark of [...(model.hairpins || []), ...(model.dims || [])]) {
  for (const beat of mark.beats) hairpinAt.set(`${beat.bar}:${mark.staff}:${beat.voice ?? mark.voice ?? 0}:${beat.event}`, mark.type);
}
const ottavaAt = new Map();
for (const mark of model.ottavas || []) {
  for (const beat of mark.beats) ottavaAt.set(`${beat.bar}:${mark.staff}:${beat.voice ?? mark.voice ?? 0}:${beat.event}`, mark.direction || 'up');
}
const arpeggioAt = new Map();
for (const mark of model.arpeggios || []) arpeggioAt.set(`${mark.bar}:${mark.staff}:${mark.voice ?? 0}:${mark.event}`, mark.direction);
const barObjects = {};
const maxVoices = {};
for (const staffName of STAFF_NAMES) { barObjects[staffName] = []; maxVoices[staffName] = 1; }
for (const b of model.bars) for (const st of STAFF_NAMES) maxVoices[st] = Math.max(maxVoices[st], voicesOf(b, st).length);
const noteRefs = new Map();
let arpeggioDirectionsUnknown = 0;

for (const sourceBar of model.bars) {
  for (const staffName of STAFF_NAMES) {
    const { spec, staffSpec } = staffParts.get(staffName);
    const transposition = spec.transposition ?? 0;
    const bar = new M.Bar();
    bar.clef = CLEF[sourceBar.clef?.[staffName] || staffSpec.clef || 'treble'];
    bar.keySignature = sourceBar.key?.accidentals ?? 0;
    bar.keySignatureType = sourceBar.key?.mode === 'Minor' ? M.KeySignatureType.Minor : M.KeySignatureType.Major;
    staffInstances[staffName].addBar(bar);
    barObjects[staffName].push(bar);
    const barVoices = voicesOf(sourceBar, staffName);
    for (let voiceIndex = 0; voiceIndex < maxVoices[staffName]; voiceIndex++) {
      const voice = new M.Voice();
      bar.addVoice(voice);
      const refs = [];
      const voiceEvents = barVoices[voiceIndex]?.length ? barVoices[voiceIndex] : padRestEvents(sourceBar.time);
      voiceEvents.forEach((event, eventIndex) => {
        const beat = new M.Beat();
        beat.duration = DUR[event.dur];
        beat.dots = event.dots || 0;
        if (event.tuplet) {
          beat.tupletNumerator = event.tuplet[0];
          beat.tupletDenominator = event.tuplet[1];
        }
        if (event.grace) beat.graceType = M.GraceType.BeforeBeat;
        beat.dynamics = M.DynamicValue.MF;
        if (event.kind === 'rest') {
          beat.isEmpty = true;
        } else {
          const ottava = ottavaAt.get(`${sourceBar.no}:${staffName}:${voiceIndex}:${eventIndex}`);
          const shift = ottava === 'up' ? 12 : ottava === 'down' ? -12 : 0;
          for (const sourceNote of event.notes) {
            const written = sourceNote.midi;
            const midi = written + shift + transposition;
            const note = new M.Note();
            note.octave = Math.floor(midi / 12);
            note.tone = ((midi % 12) + 12) % 12;
            if (sourceNote.staccato) note.isStaccato = true;
            if (sourceNote.accent) note.accentuated = ACCENTUATION[sourceNote.accent] ?? M.AccentuationType.Normal;
            beat.addNote(note);
            refs.push({ midi, written, x: sourceNote.cx, note, voice: voiceIndex, beat });
          }
          if (ottava) beat.ottava = ottava === 'down' ? M.Ottavia._8vb : M.Ottavia._8va;
          if (Array.isArray(event.lyrics) && event.lyrics.length) {
            beat.lyrics = event.lyrics.map((v) => (v == null ? '' : String(v)));
          } else if (event.lyric != null && String(event.lyric) !== '') {
            beat.lyrics = [String(event.lyric)];
          }
          if (arpeggioAt.has(`${sourceBar.no}:${staffName}:${voiceIndex}:${eventIndex}`)) {
            const direction = arpeggioAt.get(`${sourceBar.no}:${staffName}:${voiceIndex}:${eventIndex}`);
            if (!direction) arpeggioDirectionsUnknown++;
            // GPIF/alphaTab naming is inverted relative to the printed arrow: GPIF "Down" (BrushType.ArpeggioDown)
            // draws the arrowhead at the top pointing up and rolls the chord low to high. The model's
            // `direction` is the arrowhead direction in the source, so `up` maps to ArpeggioDown.
            beat.brushType = direction === 'down' ? M.BrushType.ArpeggioUp : M.BrushType.ArpeggioDown;
            // Printed scores carry no roll speed; spread the chord over a quarter of its own tick value,
            // capped at an eighth note (GP 240) and floored at GP's minimum (GP 30 = alphaTab 60).
            // GP's stored duration counts 480 ticks per quarter (alphaTab 960 per quarter).
            beat.brushDuration = Math.max(60, Math.min(480, Math.round(ticksOf(event) / 4)));
          }
        }
        const hairpin = hairpinAt.get(`${sourceBar.no}:${staffName}:${voiceIndex}:${eventIndex}`);
        if (hairpin === 'cresc') beat.crescendo = M.CrescendoType.Crescendo;
        else if (hairpin === 'decresc') beat.crescendo = M.CrescendoType.Decrescendo;
        const freeText = freeTextAt.get(`${sourceBar.no}:${staffName}:${voiceIndex}:${eventIndex}`);
        if (freeText) beat.text = freeText;
        voice.addBeat(beat);
      });
      noteRefs.set(`${sourceBar.no}:${staffName}:${voiceIndex}`, refs);
    }
  }
}

for (const staffName of STAFF_NAMES) {
  for (let voiceIndex = 0; voiceIndex < maxVoices[staffName]; voiceIndex++) {
    let current = M.DynamicValue.MF;
    for (const sourceBar of model.bars) {
      const voice = barObjects[staffName][sourceBar.no - 1].voices[voiceIndex];
      if (!voice) continue;
      voice.beats.forEach((beat, eventIndex) => {
        const mark = dynamicAt.get(`${sourceBar.no}:${staffName}:${voiceIndex}:${eventIndex}`);
        if (mark) current = mark;
        beat.dynamics = current;
      });
    }
  }
}

let tieCount = 0;
for (const tie of model.ties || []) {
  const find = (ref) => {
    const keys = [...noteRefs.keys()].filter(k => k.startsWith(`${ref.bar}:${ref.staff}:`));
    const hit = [];
    for (const k of keys) for (const n of noteRefs.get(k) || []) if (n.written === ref.midi && Math.abs(n.x - ref.x) < 2) hit.push(n);
    return hit;
  };
  let sources = find(tie.from);
  let destinations = find(tie.to);
  if (tie.from.voice != null) sources = sources.filter(n => n.voice === tie.from.voice);
  if (tie.to.voice != null) destinations = destinations.filter(n => n.voice === tie.to.voice);
  if (!sources.length || !destinations.length) throw new Error(`Tie not found: ${JSON.stringify(tie)}`);
  // same voice preferred
  const source = sources[0];
  const destination = destinations.find(d => d.voice === source.voice) || destinations[0];
  source.note.tieDestination = destination.note;
  destination.note.isTieDestination = true;
  // alphaTab re-links a tie destination to the nearest earlier note of the same pitch unless the origin is explicit.
  destination.note.tieOrigin = source.note;
  tieCount++;
}

// A slur is a legato chain: every beat from the source beat up to (not including) the destination beat
// carries isLegatoOrigin; the GPIF writer turns that into <Legato origin="true"/> on those beats.
let slurCount = 0, slursSkipped = 0;
for (const slur of model.slurs || []) {
  const refsReady = slur.from_bar && slur.to_bar && slur.from_staff && slur.to_staff
    && slur.from_x != null && slur.to_x != null && slur.from_midi != null && slur.to_midi != null;
  if (!refsReady) { slursSkipped++; continue; }
  const find = (bar, staff, midi, x) => {
    const hit = [];
    for (const [key, refs] of noteRefs) {
      if (!key.startsWith(`${bar}:${staff}:`)) continue;
      for (const n of refs) if (n.written === midi && Math.abs(n.x - x) < 2) hit.push(n);
    }
    return hit;
  };
  let sources = find(slur.from_bar, slur.from_staff, slur.from_midi, slur.from_x);
  let destinations = find(slur.to_bar, slur.to_staff, slur.to_midi, slur.to_x);
  if (slur.from_voice != null) sources = sources.filter(n => n.voice === slur.from_voice);
  if (slur.to_voice != null) destinations = destinations.filter(n => n.voice === slur.to_voice);
  let source, destination;
  for (const candidate of sources) {
    const match = destinations.find(d => d.voice === candidate.voice);
    if (match) { source = candidate; destination = match; break; }
  }
  if (!source || source.beat === destination.beat) throw new Error(`Slur endpoints not found in one voice: ${JSON.stringify(slur)}`);
  const chain = [];
  for (const bar of barObjects[slur.from_staff]) {
    const voice = bar.voices[source.voice];
    if (voice) chain.push(...voice.beats);
  }
  const start = chain.indexOf(source.beat);
  const end = chain.indexOf(destination.beat);
  if (start < 0 || end <= start) throw new Error(`Slur destination is not after its source: ${JSON.stringify(slur)}`);
  for (let i = start; i < end; i++) chain[i].isLegatoOrigin = true;
  slurCount++;
}

const defaultPedalStaff = STAFF_NAMES.includes('bass') ? 'bass'
  : (TRACK_SPECS.find(part => part.staves.length > 1)?.staves.at(-1).staff ?? STAFF_NAMES[STAFF_NAMES.length - 1]);
const pedalsByBar = new Map();
for (const marker of model.pedals || []) {
  const staffName = marker.staff && barObjects[marker.staff] ? marker.staff : defaultPedalStaff;
  const key = `${staffName}:${marker.bar}`;
  if (!pedalsByBar.has(key)) pedalsByBar.set(key, { staffName, bar: marker.bar, markers: [] });
  pedalsByBar.get(key).markers.push(marker);
}
let pedalCount = 0;
for (const { staffName, bar: barNumber, markers } of pedalsByBar.values()) {
  const bar = barObjects[staffName][barNumber - 1];
  // A release and the next press on the same tick must stay in this order: alphaTab's finish() turns a
  // Down marker into a Hold when the previous marker has the same ratio and then drops the Up marker.
  for (const marker of markers.sort((a, b) => (a.ratio - b.ratio) || ((a.type === 'up' ? 0 : 1) - (b.type === 'up' ? 0 : 1)))) {
    const pedal = new M.SustainPedalMarker();
    pedal.ratioPosition = marker.ratio;
    pedal.pedalType = marker.type === 'down' ? M.SustainPedalMarkerType.Down : M.SustainPedalMarkerType.Up;
    bar.sustainPedals.push(pedal);
    pedalCount++;
  }
}

// Model tempo entries: {bar, bpm, note?, ratio?, text?}. `bpm` is the printed metronome number for
// the printed note value `note` (eighth/quarter/dotted_quarter/half/dotted_half, default quarter):
// ♪ = 102 is {bpm: 102, note: 'eighth'}, not {bpm: 51}. `ratio` (0..1) places the change inside
// the bar. alphaTab plays quarter-notes per minute, so the automation is built with bpm × factor;
// Gp7Exporter always writes "<Value>N 2</Value>", so patchTempoReference rewrites the GPIF to GP's
// own "<Value>N R</Value>" (R = note-value index) after export.
const TEMPO_REF = { eighth: 1, quarter: 2, dotted_quarter: 3, half: 4, dotted_half: 5 };
const TEMPO_FACTOR = { eighth: 0.5, quarter: 1, dotted_quarter: 1.5, half: 2, dotted_half: 3 };
const tempoMarks = [...(model.tempo?.length ? model.tempo : [{ bar: 1, bpm: 120 }])];
if (!model.tempo?.length) console.warn('WARN: no tempo in model; using 120 BPM');
else if (!tempoMarks.some(t => t.bar === 1)) {
  tempoMarks.unshift({ bar: 1, bpm: 120 });
  console.warn('WARN: model has no tempo at bar 1; initial 120 BPM added before the first printed tempo');
}
for (const tempo of tempoMarks) {
  const factor = TEMPO_FACTOR[tempo.note || 'quarter'];
  if (factor === undefined) throw new Error(`Unknown tempo note value "${tempo.note}" (bar ${tempo.bar})`);
  const automation = M.Automation.buildTempoAutomation(false, tempo.ratio ?? 0, tempo.bpm * factor, 2);
  if (tempo.text) automation.text = tempo.text;
  score.masterBars[tempo.bar - 1].tempoAutomations.push(automation);
}

function patchTempoReference(xml, marks) {
  const want = new Map();
  for (const t of marks) if (t.note && t.note !== 'quarter') want.set(`${t.bar - 1}:${Math.round((t.ratio ?? 0) * 1000)}`, t);
  if (!want.size) return { xml, patched: 0 };
  let patched = 0;
  xml = xml.replace(/<Automation>[\s\S]*?<\/Automation>/g, (block) => {
    if (!/<Type>Tempo<\/Type>/.test(block)) return block;
    const bar = Number((/<Bar>(\d+)<\/Bar>/.exec(block) || [])[1]);
    const pos = Number((/<Position>([\d.]+)<\/Position>/.exec(block) || [0, 0])[1]);
    const key = `${bar}:${Math.round(pos * 1000)}`;
    const t = want.get(key);
    if (!t) return block;
    want.delete(key);
    patched++;
    return block.replace(/<Value>[\d.]+ 2<\/Value>/, `<Value>${t.bpm} ${TEMPO_REF[t.note]}</Value>`);
  });
  if (want.size) throw new Error(`tempo reference patch: ${want.size} non-quarter tempo mark(s) not found in GPIF (${[...want.values()].map(t => `bar ${t.bar} ${t.note}`).join(', ')})`);
  return { xml, patched };
}
const master = model.master || {};
let directionCount = 0;
for (const item of master.directions || []) {
  const direction = M.Direction[item.direction];
  if (direction === undefined) throw new Error(`Unknown direction "${item.direction}" at bar ${item.bar}`);
  score.masterBars[item.bar - 1].addDirection(direction);
  directionCount++;
}
for (const barNumber of master.repeatStart || []) score.masterBars[barNumber - 1].isRepeatStart = true;
for (const item of master.repeatEnd || []) score.masterBars[item.bar - 1].repeatCount = item.count ?? 2;
for (const item of master.alternateEndings || []) score.masterBars[item.bar - 1].alternateEndings = item.value;
for (const barNumber of master.doubleBars || []) score.masterBars[barNumber - 1].isDoubleBar = true;
for (const item of master.fermatas || []) {
  const fermata = new M.Fermata();
  fermata.type = M.FermataType[item.type || 'Medium'];
  fermata.length = 0.5;
  score.masterBars[item.bar - 1].addFermata(item.offset || 0, fermata);
}
let sectionCount = 0;
for (const item of master.sections || []) {
  if (!(item.bar >= 1 && item.bar <= score.masterBars.length)) throw new Error(`Section bar out of range: ${JSON.stringify(item)}`);
  const section = new M.Section();
  section.marker = item.marker ?? '';
  section.text = item.text ?? '';
  score.masterBars[item.bar - 1].section = section;
  sectionCount++;
}
let tripletFeelBars = 0;
for (const item of master.tripletFeels || []) {
  const value = M.TripletFeel[item.value];
  if (value === undefined) throw new Error(`Unknown triplet feel "${item.value}"`);
  for (let bar = item.from ?? 1; bar <= (item.to ?? score.masterBars.length); bar++) {
    score.masterBars[bar - 1].tripletFeel = value;
    tripletFeelBars++;
  }
}

// Source spelling: alphaTab spells every pitch from the key signature, so notes the source writes
// enharmonically (B#, E#, F##, ...) come out as C, F, G. Rewrite ConcertPitch/TransposedPitch of every
// note from the model's own letter/acc/oct; double sharp is written "x" as Guitar Pro does.
function patchModelSpelling(xml, model) {
  // Notes are listed per (bar, staff) in the same order alphaTab exported them, so the same written
  // pitch can carry different spellings within one bar (e.g. Ab then G#).
  const spellingList = new Map();
  for (const bar of model.bars) {
    for (const staff of STAFF_NAMES) {
      const list = [];
      for (const events of voicesOf(bar, staff)) {
        for (const event of events) {
          if (event.kind !== 'note') continue;
          for (const note of event.notes || []) {
            if (!note.letter || !Number.isInteger(note.acc) || !Number.isInteger(note.oct)) continue;
            list.push({ midi: note.midi, note });
          }
        }
      }
      spellingList.set(`${bar.no}:${staff}`, list);
    }
  }
  const spellingCursor = new Map();
  const bars = new Map();
  for (const m of xml.matchAll(/<Bar id="(\d+)">([\s\S]*?)<\/Bar>/g)) bars.set(m[1], m[2]);
  const voices = new Map();
  for (const m of xml.matchAll(/<Voice id="(\d+)">\s*<Beats>([^<]*)<\/Beats>/g)) voices.set(m[1], m[2].trim().split(/\s+/).filter(Boolean));
  const beats = new Map();
  for (const m of xml.matchAll(/<Beat id="(\d+)">([\s\S]*?)<\/Beat>/g)) beats.set(m[1], m[2]);
  const noteRef = new Map();
  const masterBars = [...xml.matchAll(/<MasterBar>([\s\S]*?)<\/MasterBar>/g)];
  masterBars.forEach((m, index) => {
    const barIds = (/<Bars>([^<]+)<\/Bars>/.exec(m[1]) || [])[1];
    if (!barIds || !model.bars[index]) return;
    barIds.trim().split(/\s+/).forEach((barId, staffIndex) => {
      const barXml = bars.get(barId);
      if (!barXml) return;
      const staff = STAFF_NAMES[staffIndex];
      if (!staff) return;
      const transposition = staffTranspositionOf(model, staff);
      const voiceIds = ((/<Voices>([^<]+)<\/Voices>/.exec(barXml) || [])[1] || '').trim().split(/\s+/);
      for (const voiceId of voiceIds) {
        if (voiceId === '-1') continue;
        for (const beatId of voices.get(voiceId) || []) {
          const beatXml = beats.get(beatId);
          if (!beatXml) continue;
          const ottava = (/<Ottavia>([^<]+)<\/Ottavia>/.exec(beatXml) || [])[1];
          const shift = ottava === '8va' ? 12 : ottava === '8vb' ? -12 : 0;
          const noteIds = ((/<Notes>([^<]*)<\/Notes>/.exec(beatXml) || [])[1] || '').trim().split(/\s+/);
          for (const noteId of noteIds) {
            if (noteId) noteRef.set(noteId, { barNo: model.bars[index].no, staff, shift, transposition });
          }
        }
      }
    });
  });
  const ACC = { '-2': 'bb', '-1': 'b', '0': '', '1': '#', '2': 'x' };
  let respelled = 0;
  const out = xml.replace(/<Note id="(\d+)">([\s\S]*?)<\/Note>/g, (whole, id, body) => {
    const ref = noteRef.get(id);
    if (!ref) return whole;
    const midiM = /<Property name="Midi"><Number>(\d+)<\/Number><\/Property>/.exec(body);
    if (!midiM) return whole;
    const written = Number(midiM[1]) - ref.shift - ref.transposition;
    const key = `${ref.barNo}:${ref.staff}`;
    const list = spellingList.get(key) || [];
    let at = spellingCursor.get(key) || 0;
    while (at < list.length && list[at].midi !== written) at++;
    if (at >= list.length) return whole;
    const note = list[at].note;
    spellingCursor.set(key, at + 1);
    const acc = ACC[String(note.acc)];
    const pitch = (octaveField) => `<Pitch><Step>${note.letter}</Step><Accidental>${acc}</Accidental><Octave>${octaveField}</Octave></Pitch>`;
    let next = body;
    if (!ref.transposition) {
      next = next.replace(/(<Property name="ConcertPitch">)[\s\S]*?(<\/Property>)/, `$1${pitch(note.oct + 1 + ref.shift / 12)}$2`);
    }
    next = next.replace(/(<Property name="TransposedPitch">)[\s\S]*?(<\/Property>)/, `$1${pitch(note.oct + 1)}$2`);
    if (next !== body) respelled++;
    return `<Note id="${id}">${next}</Note>`;
  });
  return { xml: out, respelled };
}

// alphaTab gives a grace beat the visual duration of a full eighth (its automatic grace-group
// fallback), which prints longer than a sixteenth principal. Point every grace beat at a 32nd
// rhythm (shorter than its principal) so the grace reads like an acciaccatura.
function patchGraceRhythm(xml) {
  const rhythms = new Map();
  for (const m of xml.matchAll(/<Rhythm id="(\d+)">([\s\S]*?)<\/Rhythm>/g)) {
    const nv = (/<NoteValue>([^<]+)<\/NoteValue>/.exec(m[2]) || [])[1];
    const dots = Number((/<AugmentationDot count="(\d+)"/.exec(m[2]) || [])[1] || 0);
    rhythms.set(m[1], { nv, dots });
  }
  const NV_TICKS = { Whole: 3840, Half: 1920, Quarter: 960, Eighth: 480, '16th': 240, '32nd': 120, '64th': 60 };
  const ticksOfRhythm = (id) => {
    const r = rhythms.get(id);
    if (!r) return null;
    let t = NV_TICKS[r.nv];
    if (t === undefined) return null;
    let add = t;
    for (let i = 0; i < r.dots; i++) { add /= 2; t += add; }
    return t;
  };
  const beats = new Map();
  for (const m of xml.matchAll(/<Beat id="(\d+)">([\s\S]*?)<\/Beat>/g)) beats.set(m[1], m[2]);
  const isGrace = (body) => /<GraceNotes>/.test(body);
  const rhythmOf = (body) => { const m = /<Rhythm ref="(\d+)"\s*\/>/.exec(body); return m ? m[1] : null; };
  const ensureRhythm = (name) => {
    for (const [id, r] of rhythms) if (r.nv === name && r.dots === 0) return id;
    let maxId = -1;
    for (const id of rhythms.keys()) maxId = Math.max(maxId, Number(id));
    const id = String(maxId + 1);
    xml = xml.replace('</Rhythms>', `<Rhythm id="${id}"><NoteValue>${name}</NoteValue></Rhythm></Rhythms>`);
    rhythms.set(id, { nv: name, dots: 0 });
    return id;
  };
  const edits = new Map();
  for (const m of xml.matchAll(/<Voice id="\d+">\s*<Beats>([^<]*)<\/Beats>/g)) {
    const ids = m[1].trim().split(/\s+/).filter(Boolean);
    for (let i = 0; i < ids.length; i++) {
      const body = beats.get(ids[i]);
      if (!body || !isGrace(body)) continue;
      const principal = i + 1 < ids.length ? beats.get(ids[i + 1]) : null;
      const pTicks = principal ? ticksOfRhythm(rhythmOf(principal)) : null;
      const target = pTicks !== null && pTicks <= 60 ? '64th' : '32nd';
      const curTicks = ticksOfRhythm(rhythmOf(body));
      if (curTicks !== null && pTicks !== null && curTicks < pTicks) continue;
      edits.set(ids[i], ensureRhythm(target));
    }
  }
  let patched = 0;
  for (const [beatId, rId] of edits) {
    const re = new RegExp(`(<Beat id="${beatId}">[\\s\\S]*?<Rhythm ref=")\\d+(")`);
    if (re.test(xml)) {
      xml = xml.replace(re, `$1${rId}$2`);
      patched++;
    }
  }
  return { xml, patched };
}

score.finish(settings);
let bytes = new alphaTab.exporter.Gp7Exporter().export(score, settings);
const { entries, gpifName, gpifXml } = readGpContainer(bytes);
const processed = postProcessGpif(gpifXml, null);
const tempoRef = patchTempoReference(processed, tempoMarks);
const GUITAR_TUNING = { pitches: '40 45 50 55 59 64', instrument: 'Guitar', bits: '000000' };
const BASS_TUNING = { pitches: '23 28 33 38 43', instrument: 'Bass', bits: '00000' };
// Staff tuning follows the declared staff clef (or bass staff name), not the clef printed in bar 1:
// a piano lower staff written in treble clef for a few bars keeps its bass tuning. Generic staff
// names without a declared clef fall back to the first bar's clef.
const STAFF_TUNINGS = STAFF_NAMES.map((name) => {
  const clef = staffClefOf(model, name) || (name === 'bass' ? 'bass' : model.bars[0]?.clef?.[name]) || 'treble';
  return clef === 'bass' ? BASS_TUNING : GUITAR_TUNING;
});
const piano = postProcessPianoGpif(tempoRef.xml, STAFF_TUNINGS);
const spelled = patchModelSpelling(piano.gpifXml, model);
const graced = patchGraceRhythm(spelled.xml);
const rse = applyGpRsePatch(graced.xml, undefined, TRACK_SPECS.map((spec, index) => ({
  piano: (spec.program ?? 0) === 0,
  primaryChannel: spec.primaryChannel ?? index * 2,
  secondaryChannel: spec.secondaryChannel ?? index * 2 + 1,
})));
entries[gpifName] = new TextEncoder().encode(rse.gpifXml);
bytes = writeGpContainer(entries);
fs.mkdirSync(path.dirname(path.resolve(out)), { recursive: true });
fs.writeFileSync(out, bytes);
console.log(JSON.stringify({ output: out, bytes: bytes.length, bars: model.bars.length, tracks: TRACK_SPECS.length,
  notes: noteRefs.size ? [...noteRefs.values()].reduce((sum, refs) => sum + refs.length, 0) : 0,
  ties: tieCount, slurs: slurCount, slursSkipped, directions: directionCount, sections: sectionCount, tripletFeelBars, pedalMarkers: pedalCount, freeText: freeTextAt.size,
  stavesTuned: piano.tuned, respelled: spelled.respelled, graceRhythmsPatched: graced.patched, tempoRefsPatched: tempoRef.patched, arpeggioDirectionsUnknown, rsePatched: rse.patched }));
if (arpeggioDirectionsUnknown) console.warn(`WARN: ${arpeggioDirectionsUnknown} arpeggio directions default to up; review in the source and Guitar Pro`);
if (slursSkipped) console.warn(`WARN: ${slursSkipped} slur(s) without resolved endpoints were not written (${JSON.stringify((model.slurs || []).filter(s => !(s.from_bar && s.to_bar)).slice(0, 4))})`);
