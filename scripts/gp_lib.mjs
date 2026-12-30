// Shared library for the guitar-pro skill: GPIF <-> IR <-> alphaTex, GP7/8 export, verification.
import fs from 'node:fs';
import path from 'node:path';
import { unzipSync, zipSync, strToU8, strFromU8 } from 'fflate';
import { DOMParser, XMLSerializer } from '@xmldom/xmldom';
import * as alphaTab from '@coderline/alphatab';

export const IR_FORMAT = 'guitar-pro-ir/1';

export const DUR_TICKS = { whole: 3840, half: 1920, quarter: 960, eighth: 480, '16th': 240, '32nd': 120, '64th': 60 };
const GP_NOTE_VALUE = { Whole: 'whole', Half: 'half', Quarter: 'quarter', Eighth: 'eighth', '16th': '16th', '32nd': '32nd', '64th': '64th' };
const ATNF_DURATION = { whole: 1, half: 2, quarter: 4, eighth: 8, '16th': 16, '32nd': 32, '64th': 64 };
const SHARP_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
const KEY_TABLE = {
  major: { 0: 'C', 1: 'G', 2: 'D', 3: 'A', 4: 'E', 5: 'B', 6: 'F#', 7: 'C#', '-1': 'F', '-2': 'Bb', '-3': 'Eb', '-4': 'Ab', '-5': 'Db', '-6': 'Gb', '-7': 'Cb' },
  minor: { 0: 'Am', 1: 'Em', 2: 'Bm', 3: 'F#m', 4: 'C#m', 5: 'G#m', 6: 'D#m', 7: 'A#m', '-1': 'Dm', '-2': 'Gm', '-3': 'Cm', '-4': 'Fm', '-5': 'Bbm', '-6': 'Ebm', '-7': 'Abm' },
};
const HARMONIC_GP_TAGS = { natural: 'nh', artificial: 'ah', pinch: 'ph', tap: 'th', semi: 'sh', feedback: 'fh' };
const HARMONIC_NAMES = { Natural: 'natural', Artificial: 'artificial', Pinch: 'pinch', Tap: 'tap', Semi: 'semi', Feedback: 'feedback' };
export const XP_ARPEggio_DURATION = '687931393';
export const XP_ARPEggio_FLAG = '687931394';
export const XP_BRUSH_DURATION = '687935489';
export const XP_BRUSH_FLAG = '687935490';
// GP's arpeggio duration XProperty (687931393) counts 480 ticks per quarter (30..480 = 64th..quarter
// note, GP6's setByGP6Standard scale); alphaTab's Beat.brushDuration and alphaTex `{ad N}` count
// 960 ticks per quarter. IR `arpDur` uses GP's value (as read from a GPIF); convert on the way in/out.
const ARP_DUR_GP_TO_ALPHATAB = 2;

// ---------------------------------------------------------------- small helpers

const round = (n, digits = 3) => Number(Number(n).toFixed(digits));
const clampInt = (v, d = 0) => (v != null && v !== '' && Number.isFinite(Number(v)) ? Math.trunc(Number(v)) : d);

export function midiToName(m) {
  return SHARP_NAMES[((m % 12) + 12) % 12] + (Math.floor(m / 12) - 1);
}
function pitchSpelling(midi) {
  const n = SHARP_NAMES[((midi % 12) + 12) % 12];
  return { step: n[0], accidental: n.length > 1 ? '#' : '', octave: Math.floor(midi / 12) };
}
export function parseTime(time) {
  const m = /^(\d+)\s*\/\s*(\d+)$/.exec(String(time ?? '4/4').trim());
  if (!m) throw new Error(`Invalid time signature "${time}" (expected "N/D")`);
  return { numerator: Number(m[1]), denominator: Number(m[2]) };
}
export function parseKey(key) {
  if (key && typeof key === 'object') return { accidentals: Number(key.accidentals ?? 0), mode: key.mode === 'Minor' || key.mode === 'minor' ? 'Minor' : 'Major' };
  const raw = String(key ?? 'C').trim();
  let root = raw, mode = 'Major';
  if (/m(inor)?$/i.test(raw) && !/^[A-G][#b]?$/.test(raw)) {
    mode = 'Minor';
    root = raw.replace(/\s*m(inor)?$/i, '').trim();
  }
  for (const [acc, name] of Object.entries(KEY_TABLE[mode === 'Major' ? 'major' : 'minor'])) {
    if (name === root) return { accidentals: Number(acc), mode };
  }
  throw new Error(`Unknown key "${key}"`);
}
export function keyToGpif(key) {
  const { accidentals, mode } = parseKey(key);
  return KEY_TABLE[mode === 'Major' ? 'major' : 'minor'][accidentals] ?? 'C';
}
function beatTicks(beat) {
  const base = DUR_TICKS[beat.duration];
  if (!base) throw new Error(`Unknown duration "${beat.duration}"`);
  let ticks = base;
  const dots = Number(beat.dots ?? 0);
  if (dots >= 1) ticks *= dots >= 2 ? 1.75 : 1.5;
  if (beat.tuplet) ticks = (ticks * Number(beat.tuplet[1])) / Number(beat.tuplet[0]);
  return Math.round(ticks);
}
function barTicks(time) {
  const { numerator, denominator } = parseTime(time);
  return (numerator * 3840) / denominator;
}
const lowerFirst = (s) => (s ? s[0].toLowerCase() + s.slice(1) : s);

function decodeSlide(flags) {
  const r = {};
  if (flags & 16) r.slideIn = 'below';
  else if (flags & 32) r.slideIn = 'above';
  if (flags & 1) r.slideOut = 'shift';
  else if (flags & 2) r.slideOut = 'legato';
  else if (flags & 4) r.slideOut = 'down';
  else if (flags & 8) r.slideOut = 'up';
  else if (flags & 64) r.slideOut = 'pickDown';
  else if (flags & 128) r.slideOut = 'pickUp';
  return r;
}

// ---------------------------------------------------------------- zip / gpif io

export function isGpContainer(buf) {
  return buf.length > 4 && buf[0] === 0x50 && buf[1] === 0x4b;
}
export function readGpContainer(buf) {
  if (!isGpContainer(buf)) throw new Error('Not a Guitar Pro 7/8 zip container');
  const entries = unzipSync(new Uint8Array(buf));
  const name = Object.keys(entries).find((n) => /(^|\/)score\.gpif$/i.test(n));
  if (!name) throw new Error('GP archive has no score.gpif');
  return { entries, gpifName: name, gpifXml: strFromU8(entries[name]) };
}
export function writeGpContainer(entries) {
  return zipSync(entries, { level: 6 });
}

// ---------------------------------------------------------------- xmldom helpers

function parseXml(xml) {
  const errors = [];
  const doc = new DOMParser({ errorHandler: { warning: () => {}, error: (m) => errors.push(m), fatalError: (m) => errors.push(m) } }).parseFromString(xml, 'text/xml');
  if (errors.length) throw new Error(`XML parse error: ${errors[0]}`);
  return doc;
}
const els = (el, name) => (el ? Array.from(el.childNodes).filter((n) => n.nodeType === 1 && (!name || n.tagName === name)) : []);
const el = (el0, name) => els(el0, name)[0] || null;
const elText = (el0, name) => { const c = el(el0, name); return c ? c.textContent.trim() : null; };
const byId = (root, collectionName) => {
  const c = el(root, collectionName);
  return c ? Object.fromEntries(els(c).map((e) => [e.getAttribute('id'), e])) : {};
};
// Property map: name -> <Property> element
function propMap(container) {
  const out = {};
  for (const pr of els(el(container, 'Properties'), 'Property')) out[pr.getAttribute('name')] = pr;
  return out;
}
// scalar value of a <Property>: first child element's text ("Enable" => true)
function pval(pr) {
  if (!pr) return null;
  const c = els(pr)[0];
  if (!c) return true;
  return c.tagName === 'Enable' ? true : c.textContent.trim();
}
const pnum = (pr, d = 0) => clampInt(pval(pr), d);
const pfloat = (pr, d = 0) => { const v = parseFloat(pval(pr)); return Number.isFinite(v) ? v : d; };

// ---------------------------------------------------------------- GPIF -> IR

export function irFromGpif(xml) {
  const doc = parseXml(xml);
  const root = doc.documentElement;
  const scoreEl = el(root, 'Score');
  const meta = {
    title: elText(scoreEl, 'Title') ?? '',
    artist: elText(scoreEl, 'Artist') ?? '',
    album: elText(scoreEl, 'Album') ?? '',
  };
  let tempo = 120;
  const masterTrack = el(root, 'MasterTrack');
  for (const a of els(el(masterTrack, 'Automations'), 'Automation')) {
    if (elText(a, 'Type') === 'Tempo') {
      const v = parseFloat(elText(a, 'Value') ?? '');
      if (Number.isFinite(v)) { tempo = Math.round(v); break; }
    }
  }
  const masters = els(el(root, 'MasterBars'), 'MasterBar');
  const bars = byId(root, 'Bars');
  const voices = byId(root, 'Voices');
  const beats = byId(root, 'Beats');
  const notes = byId(root, 'Notes');
  const rhythms = byId(root, 'Rhythms');

  const tracks = els(el(root, 'Tracks'), 'Track').map((tr) => {
    const staff = el(el(tr, 'Staves'), 'Staff');
    const stProps = propMap(staff);
    let tuning = null;
    if (stProps.Tuning) {
      const pitches = elText(stProps.Tuning, 'Pitches');
      if (pitches) tuning = pitches.split(/\s+/).map(Number).filter(Number.isFinite);
    }
    const capo = stProps.CapoFret ? clampInt(elText(stProps.CapoFret, 'Fret'), 0) : 0;
    const fretCountRaw = stProps.FretCount ? (elText(stProps.FretCount, 'Number') ?? elText(stProps.FretCount, 'Fret')) : null;
    const fretCount = clampInt(fretCountRaw, 24);
    let program = 25;
    for (const s of els(el(tr, 'Sounds'), 'Sound')) {
      const p = elText(el(s, 'MIDI'), 'Program');
      if (p != null && p !== '') { program = clampInt(p, 25); break; }
    }
    return { name: elText(tr, 'Name') ?? '', program, tuning, capo, fretCount, bars: [] };
  });
  if (!tracks.length) tracks.push({ name: '', program: 25, tuning: [40, 45, 50, 55, 59, 64], capo: 0, fretCount: 24, bars: [] });

  for (let mi = 0; mi < masters.length; mi++) {
    const mb = masters[mi];
    const time = elText(mb, 'Time') ?? '4/4';
    const keyEl = el(mb, 'Key');
    const key = keyEl ? keyToGpif({ accidentals: clampInt(elText(keyEl, 'AccidentalCount'), 0), mode: elText(keyEl, 'Mode') === 'Minor' ? 'Minor' : 'Major' }) : 'C';
    const tripletFeelRaw = elText(mb, 'TripletFeel');
    const barIds = (elText(mb, 'Bars') ?? '').split(/\s+/).filter(Boolean);
    for (let ti = 0; ti < tracks.length; ti++) {
      const tr = tracks[ti];
      const nStrings = tr.tuning?.length ?? 6;
      const barEl = bars[barIds[ti]];
      const simile = barEl ? lowerFirst(elText(barEl, 'SimileMark')) : null;
      const bar = { time, key };
      if (tripletFeelRaw && tripletFeelRaw !== 'None') bar.tripletFeel = lowerFirst(tripletFeelRaw);
      if (simile && simile !== 'none') bar.simile = simile;
      const stringed = tr.program >= 24 && tr.program <= 39; // GM guitar + bass families; anything else (piano, organ, strings…) is non-stringed in GP
      bar.voices = [];
      const voiceIds = barEl ? (elText(barEl, 'Voices') ?? '').split(/\s+/).filter((v) => v && v !== '-1') : [];
      for (const vid of voiceIds) {
        const vEl = voices[vid];
        if (!vEl) continue;
        const vBeats = [];
        for (const bid of (elText(vEl, 'Beats') ?? '').split(/\s+/).filter(Boolean)) {
          const bEl = beats[bid];
          if (bEl) vBeats.push(beatFromGpif(bEl, { rhythms, notes, nStrings, stringed }));
        }
        if (vBeats.length) bar.voices.push(vBeats);
      }
      tr.bars.push(bar);
    }
  }
  return { format: IR_FORMAT, ...meta, tempo, tracks };
}

function beatFromGpif(bEl, { rhythms, notes, nStrings, stringed = true }) {
  const rhythmRef = el(bEl, 'Rhythm')?.getAttribute('ref');
  const rEl = rhythms[rhythmRef];
  const duration = rEl ? (GP_NOTE_VALUE[elText(rEl, 'NoteValue')] ?? String(elText(rEl, 'NoteValue')).toLowerCase()) : 'quarter';
  const dots = rEl && el(rEl, 'AugmentationDot') ? clampInt(el(rEl, 'AugmentationDot').getAttribute('count'), 1) : 0;
  const tup = rEl ? el(rEl, 'PrimaryTuplet') : null;
  const beat = { duration };
  if (dots) beat.dots = dots;
  if (tup) beat.tuplet = [clampInt(tup.getAttribute('num'), 3), clampInt(tup.getAttribute('den'), 2)];
  beat.dynamic = (elText(bEl, 'Dynamic') ?? 'MF').toLowerCase();
  const grace = elText(bEl, 'GraceNotes');
  if (grace === 'OnBeat') beat.grace = 'onBeat';
  else if (grace === 'BeforeBeat') beat.grace = 'beforeBeat';
  const arp = elText(bEl, 'Arpeggio');
  if (arp) beat.arpeggio = arp.toLowerCase();
  const bp = propMap(bEl);
  if (bp.Brush) {
    const dir = elText(bp.Brush, 'Direction');
    if (dir) beat.brush = dir.toLowerCase();
  }
  // GP stores stroke durations in internal XProperties
  let arpDur, brushDur;
  for (const xp of els(el(bEl, 'XProperties'), 'XProperty')) {
    const id = xp.getAttribute('id');
    const v = parseFloat((els(xp)[0]?.textContent ?? '').trim());
    if (!Number.isFinite(v)) continue;
    if (id === XP_ARPEggio_DURATION) arpDur = v;
    if (id === XP_BRUSH_DURATION) brushDur = v;
  }
  if (beat.arpeggio && arpDur != null) beat.arpDur = round(arpDur, 3);
  if (beat.brush && brushDur != null) beat.brushDur = round(brushDur, 3);
  beat.notes = [];
  for (const nid of (elText(bEl, 'Notes') ?? '').split(/\s+/).filter(Boolean)) {
    const nEl = notes[nid];
    if (nEl) beat.notes.push(noteFromGpif(nEl, nStrings, stringed));
  }
  return beat;
}

function noteFromGpif(nEl, nStrings, stringed = true) {
  const P = propMap(nEl);
  let note;
  if (P.String && stringed) {
    note = { string: nStrings - pnum(P.String, 5), fret: pnum(P.Fret, 0), midi: pnum(P.Midi, 0) };
  } else {
    // non-stringed (piano / pitched) note. GP still writes String/Fret position properties on piano
    // notes (its MIDI engine needs them), but the pitch is the Midi number, not string/fret.
    const midi = P.Midi ? pnum(P.Midi, 0) : P.Octave && P.Tone ? pnum(P.Octave, 0) * 12 + pnum(P.Tone, 0) : 0;
    note = { midi };
  }
  const marks = {};
  const tags = new Set(els(nEl).map((c) => c.tagName));
  if (tags.has('LetRing')) marks.letRing = true;
  if (tags.has('AntiAccent')) marks.ghost = true;
  const accentText = elText(nEl, 'Accent');
  if (accentText) {
    const flags = parseInt(accentText, 10) || 0;
    if (flags & 1) marks.staccato = true;
    if (flags & 4) marks.accent = 'heavy';
    else if (flags & 8) marks.accent = 'normal';
    else if (flags & 16) marks.accent = 'tenuto';
  }
  const vib = elText(nEl, 'Vibrato');
  if (vib) marks.vibrato = vib.toLowerCase();
  const tieEl = el(nEl, 'Tie');
  if (tieEl) {
    const o = tieEl.getAttribute('origin') === 'true';
    const d = tieEl.getAttribute('destination') === 'true';
    if (o || d) marks.tie = o && d ? 'both' : o ? 'start' : 'stop';
  }
  if (P.Slide) {
    const flags = pnum(P.Slide, 0);
    if (flags) Object.assign(marks, decodeSlide(flags));
  }
  if (P.HopoOrigin || P.HopoDestination) marks.hopo = P.HopoOrigin && P.HopoDestination ? 'both' : P.HopoOrigin ? 'start' : 'stop';
  if (P.Bended) {
    marks.bend = {
      origin: round(pfloat(P.BendOriginValue, 0)), originOffset: round(pfloat(P.BendOriginOffset, 0)),
      middle: round(pfloat(P.BendMiddleValue, 0)), middleOffset1: round(pfloat(P.BendMiddleOffset1, 0)), middleOffset2: round(pfloat(P.BendMiddleOffset2, 0)),
      destination: round(pfloat(P.BendDestinationValue, 0)), destinationOffset: round(pfloat(P.BendDestinationOffset, 100)),
    };
  }
  if (P.HarmonicType) {
    const type = HARMONIC_NAMES[pval(P.HarmonicType)];
    if (type) {
      marks.harmonic = { type };
      if (P.HarmonicFret && pval(P.HarmonicFret) !== '') marks.harmonic.fret = round(pfloat(P.HarmonicFret, 0));
    }
  }
  if (P.PalmMuted) marks.palmMute = true;
  if (P.Muted) marks.dead = true;
  if (P.Tapped) marks.tap = true;
  if (Object.keys(marks).length) note.marks = marks;
  return note;
}

// ---------------------------------------------------------------- alphaTab model -> IR (for non-GPIF inputs)

export function irFromAlphaTab(score) {
  const tracks = (score.tracks ?? []).map((tr) => {
    const staff = tr.staves[0];
    const tuning = staff?.stringTuning?.tunings ? [...staff.stringTuning.tunings] : null;
    if (tuning && tuning.length > 1 && tuning[0] > tuning[tuning.length - 1]) tuning.reverse();
    return { name: tr.name ?? '', program: tr.playbackInfo?.program ?? 25, tuning, capo: staff?.capo ?? 0, fretCount: staff?.fretCount ?? 24, bars: [] };
  });
  if (!tracks.length) tracks.push({ name: '', program: 25, tuning: [40, 45, 50, 55, 59, 64], capo: 0, fretCount: 24, bars: [] });
  const masters = score.masterBars ?? [];
  for (let mi = 0; mi < masters.length; mi++) {
    const mb = masters[mi];
    const time = `${mb.timeSignatureNumerator}/${mb.timeSignatureDenominator}`;
    const key = KEY_TABLE[mb.keySignatureType === 1 ? 'minor' : 'major'][mb.keySignature ?? 0] ?? 'C';
    const tf = Object.entries(alphaTab.model.TripletFeel).find(([, v]) => v === mb.tripletFeel)?.[0];
    for (let ti = 0; ti < tracks.length; ti++) {
      const staff = score.tracks[Math.min(ti, score.tracks.length - 1)].staves[0];
      const bar = staff.bars[mi];
      const nStrings = tracks[ti].tuning?.length ?? 6;
      const irBar = { time, key };
      if (tf && tf !== 'NoTripletFeel') irBar.tripletFeel = lowerFirst(tf);
      if (bar.simileMark) {
        const sm = Object.entries(alphaTab.model.SimileMark).find(([, v]) => v === bar.simileMark)?.[0];
        if (sm && sm !== 'None') irBar.simile = lowerFirst(sm);
      }
      irBar.voices = [];
      for (const voice of bar.voices ?? []) {
        const vBeats = [];
        for (const beat of voice.beats ?? []) {
          if (!(beat.notes ?? []).length && beat.isEmpty) continue;
          const irBeat = { duration: durationName(beat.duration), dynamic: (Object.entries(alphaTab.model.DynamicValue).find(([, v]) => v === beat.dynamics)?.[0] ?? 'MF').toLowerCase() };
          if (beat.dots) irBeat.dots = beat.dots;
          if (beat.tupletNumerator > 0 && beat.tupletDenominator > 0 && beat.tupletNumerator !== beat.tupletDenominator) irBeat.tuplet = [beat.tupletNumerator, beat.tupletDenominator];
          if (beat.graceType === 1) irBeat.grace = 'onBeat';
          else if (beat.graceType === 2) irBeat.grace = 'beforeBeat';
          if (beat.brushType === 4) irBeat.arpeggio = 'down';
          else if (beat.brushType === 3) irBeat.arpeggio = 'up';
          else if (beat.brushType === 1) irBeat.brush = 'up';
          else if (beat.brushType === 2) irBeat.brush = 'down';
          if (beat.brushDuration) {
            if (irBeat.arpeggio) irBeat.arpDur = round(beat.brushDuration / ARP_DUR_GP_TO_ALPHATAB, 3);
            if (irBeat.brush) irBeat.brushDur = beat.brushDuration;
          }
          irBeat.notes = (beat.notes ?? []).map((n) => {
            const note = { string: nStrings - n.string + 1, fret: n.fret, midi: n.realValue };
            const marks = {};
            if (n.isLetRing) marks.letRing = true;
            if (n.isPalmMute) marks.palmMute = true;
            if (n.isDead) marks.dead = true;
            if (n.isGhost) marks.ghost = true;
            if (beat.tap) marks.tap = true;
            if (n.accentuated === 1) marks.accent = 'normal';
            else if (n.accentuated === 2) marks.accent = 'heavy';
            else if (n.accentuated === 3) marks.accent = 'tenuto';
            if (n.isStaccato) marks.staccato = true;
            if (n.vibrato === 1) marks.vibrato = 'slight';
            else if (n.vibrato === 2) marks.vibrato = 'wide';
            if (n.slideInType === 1) marks.slideIn = 'below';
            else if (n.slideInType === 2) marks.slideIn = 'above';
            if (n.slideOutType === 1) marks.slideOut = 'shift';
            else if (n.slideOutType === 2) marks.slideOut = 'legato';
            else if (n.slideOutType === 3) marks.slideOut = 'up';
            else if (n.slideOutType === 4) marks.slideOut = 'down';
            else if (n.slideOutType === 5) marks.slideOut = 'pickDown';
            else if (n.slideOutType === 6) marks.slideOut = 'pickUp';
            const ho = n.isHammerPullOrigin, hd = n.isHammerPullDestination;
            if (ho || hd) marks.hopo = ho && hd ? 'both' : ho ? 'start' : 'stop';
            if (n.isTieOrigin || n.isTieDestination) marks.tie = n.isTieOrigin && n.isTieDestination ? 'both' : n.isTieOrigin ? 'start' : 'stop';
            if (n.harmonicType && n.harmonicType !== 0) {
              const type = Object.entries(alphaTab.model.HarmonicType).find(([, v]) => v === n.harmonicType)?.[0]?.toLowerCase();
              if (type) marks.harmonic = { type, ...(n.harmonicValue ? { fret: round(n.harmonicValue) } : {}) };
            }
            if (n.bendPoints?.length) {
              const pts = n.bendPoints;
              const first = pts[0], last = pts[pts.length - 1];
              const mid = pts.length >= 3 ? pts[1] : last;
              marks.bend = {
                origin: round(first.value * 25), originOffset: round(first.offset / 0.6),
                middle: round(mid.value * 25), middleOffset1: round(mid.offset / 0.6), middleOffset2: round(mid.offset / 0.6),
                destination: round(last.value * 25), destinationOffset: round(last.offset / 0.6),
              };
            }
            if (Object.keys(marks).length) note.marks = marks;
            return note;
          });
          vBeats.push(irBeat);
        }
        if (vBeats.length) irBar.voices.push(vBeats);
      }
      tracks[ti].bars.push(irBar);
    }
  }
  return { format: IR_FORMAT, title: score.title ?? '', artist: score.artist ?? '', album: score.album ?? '', tempo: score.tempo ?? 120, tracks };
}
function durationName(d) {
  const name = Object.entries(alphaTab.model.Duration).find(([, v]) => v === d)?.[0];
  const map = { Whole: 'whole', Half: 'half', Quarter: 'quarter', Eighth: 'eighth', Sixteenth: '16th', ThirtySecond: '32nd', SixtyFourth: '64th' };
  return map[name] ?? 'quarter';
}

// ---------------------------------------------------------------- IR -> alphaTex

const xs = (s) => '"' + String(s ?? '').replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/\r?\n/g, ' ') + '"';

export function alphaTexFromIr(ir) {
  if (!ir || !Array.isArray(ir.tracks) || !ir.tracks.length) throw new Error('IR has no tracks');
  if (ir.tracks.length !== 1) throw new Error(`MVP compile supports exactly 1 track (IR has ${ir.tracks.length}); split the score or extend the generator`);
  const tr = ir.tracks[0];
  if (!tr.tuning || tr.tuning.length < 3) throw new Error('Track tuning is required (low -> high MIDI numbers, e.g. [40,45,50,55,59,64])');
  const lines = [];
  if (ir.title) lines.push(`\\title ${xs(ir.title)}`);
  if (ir.artist) lines.push(`\\artist ${xs(ir.artist)}`);
  lines.push(`\\tempo ${clampInt(ir.tempo ?? 120, 120)}`);
  lines.push(`\\tuning ${[...tr.tuning].reverse().map(midiToName).join(' ')}`); // alphaTex wants string 1 (highest) first
  if (tr.capo) lines.push(`\\capo ${clampInt(tr.capo, 0)}`);
  lines.push('.');
  lines.push('');
  for (let bi = 0; bi < tr.bars.length; bi++) {
    const bar = tr.bars[bi];
    const voices = (bar.voices ?? []).filter((v) => v && v.length);
    if (voices.length > 1) throw new Error(`Bar ${bi + 1}: MVP compile supports 1 voice per bar (found ${voices.length})`);
    const beats = voices[0] ?? [];
    const line = beats.length ? beats.map((b) => encodeBeat(b, bi + 1)).join(' ') : ':1 r';
    lines.push(line + ' |');
  }
  return lines.join('\n') + '\n';
}

function encodeBeat(beat, barNo) {
  const notes = beat.notes ?? [];
  const dur = ATNF_DURATION[beat.duration];
  if (!dur) throw new Error(`Bar ${barNo}: unsupported beat duration "${beat.duration}"`);
  const beatProps = [];
  if (beat.dots === 1) beatProps.push('d');
  else if (beat.dots >= 2) beatProps.push('dd');
  if (beat.tuplet) {
    const [num, den] = beat.tuplet.map(Number);
    beatProps.push(num === 3 && den === 2 ? 'tu 3' : `tu ${num} ${den}`);
  }
  if (beat.grace === 'onBeat') beatProps.push('gr ob');
  else if (beat.grace === 'beforeBeat') beatProps.push('gr bb');
  beatProps.push(`dy ${String(beat.dynamic ?? 'mf').toLowerCase()}`);
  if (beat.arpeggio === 'down') beatProps.push(`ad${beat.arpDur != null ? ' ' + Math.round(beat.arpDur * ARP_DUR_GP_TO_ALPHATAB) : ''}`);
  else if (beat.arpeggio === 'up') beatProps.push(`au${beat.arpDur != null ? ' ' + Math.round(beat.arpDur * ARP_DUR_GP_TO_ALPHATAB) : ''}`);
  if (beat.brush === 'up') beatProps.push(`bu${beat.brushDur != null ? ' ' + beat.brushDur : ''}`);
  else if (beat.brush === 'down') beatProps.push(`bd${beat.brushDur != null ? ' ' + beat.brushDur : ''}`);
  if (notes.some((n) => n.marks?.tap)) beatProps.push('tt');

  const noteTokens = notes.map((n) => encodeNote(n, barNo));
  const body = notes.length === 0 ? 'r' : notes.length === 1 ? noteTokens[0] : `(${noteTokens.join(' ')})`;
  return `:${dur} ${body}{${beatProps.join(' ')}}`;
}

function encodeNote(note, barNo) {
  const m = note.marks ?? {};
  const str = clampInt(note.string, 1);
  const fret = clampInt(note.fret, 0);
  const token = (m.tie === 'stop' || m.tie === 'both') ? `-.${str}` : `${fret}.${str}`;
  const fx = [];
  if (m.ghost) fx.push('g');
  if (m.letRing) fx.push('lr');
  if (m.palmMute) fx.push('pm');
  if (m.dead) fx.push('x');
  if (m.vibrato === 'slight') fx.push('v');
  else if (m.vibrato === 'wide') fx.push('vw');
  if (m.accent === 'normal') fx.push('ac');
  else if (m.accent === 'heavy') fx.push('hac');
  else if (m.accent === 'tenuto') fx.push('ten');
  if (m.staccato) fx.push('st');
  if (m.harmonic) {
    const tag = HARMONIC_GP_TAGS[m.harmonic.type];
    if (!tag) throw new Error(`Bar ${barNo}: unknown harmonic type "${m.harmonic.type}"`);
    fx.push(m.harmonic.fret != null && m.harmonic.fret !== '' && m.harmonic.type !== 'natural' ? `${tag} ${m.harmonic.fret}` : tag);
  }
  if (m.hopo === 'start' || m.hopo === 'both') fx.push('h');
  if (m.slideIn === 'below') fx.push('sib');
  else if (m.slideIn === 'above') fx.push('sia');
  if (m.slideOut === 'shift') fx.push('ss');
  else if (m.slideOut === 'legato') fx.push('sl');
  else if (m.slideOut === 'up') fx.push('sou');
  else if (m.slideOut === 'down') fx.push('sod');
  else if (m.slideOut === 'pickDown') fx.push('psd');
  else if (m.slideOut === 'pickUp') fx.push('psu');
  if (m.bend) fx.push(`be (${encodeBend(m.bend)})`);
  return fx.length ? `${token}{${fx.join(' ')}}` : token;
}

function encodeBend(b) {
  const origin = Number(b.origin ?? 0), destination = Number(b.destination ?? 0);
  const middle = b.middle != null ? Number(b.middle) : destination;
  const oOff = Number(b.originOffset ?? 0), m1 = Number(b.middleOffset1 ?? 0), m2 = Number(b.middleOffset2 ?? m1);
  const dOff = Number(b.destinationOffset ?? 100);
  const pts = [[oOff, origin], [m1, middle], [m2, middle], [dOff, destination]]
    .map(([off, val]) => [round(Math.max(0, Math.min(60, off * 0.6)), 3), round(val / 25, 3)]);
  const out = [];
  for (const p of pts) {
    const prev = out[out.length - 1];
    if (!prev || prev[0] !== p[0] || prev[1] !== p[1]) out.push(p);
  }
  return out.flat().join(' ');
}

// ---------------------------------------------------------------- alphaTab compile

export function makeSettings() {
  return new alphaTab.Settings();
}
export function importAlphaTex(tex, settings = makeSettings()) {
  const imp = new alphaTab.importer.AlphaTexImporter();
  imp.initFromString(tex, settings);
  try {
    return imp.readScore();
  } catch (e) {
    const d = [e.lexerDiagnostics, e.parserDiagnostics, e.semanticDiagnostics]
      .flatMap((bag) => bag?.items ?? [])
      .map((i) => `${i.message} (line ${i.start?.line}, col ${i.start?.col})`);
    throw new Error(`alphaTex parse error: ${d.length ? d.join('; ') : e.message}`);
  }
}
export function patchScoreModel(score, ir) {
  score.title = ir.title ?? '';
  score.artist = ir.artist ?? '';
  score.album = ir.album ?? '';
  // tempo is applied by the alphaTex "\\tempo" header (alphaTab 1.9 models tempo as master-bar automations)
  if (score.tracks.length !== ir.tracks.length) throw new Error(`Track count mismatch: alphaTex produced ${score.tracks.length}, IR has ${ir.tracks.length}`);
  for (let ti = 0; ti < ir.tracks.length; ti++) {
    const tr = score.tracks[ti], itr = ir.tracks[ti];
    tr.name = itr.name ?? '';
    tr.playbackInfo.program = clampInt(itr.program ?? 25, 25);
    if (ti === 0) { tr.playbackInfo.primaryChannel = 0; tr.playbackInfo.secondaryChannel = 1; }
    const staff = tr.staves[0];
    staff.capo = clampInt(itr.capo, 0);
    staff.fretCount = clampInt(itr.fretCount ?? 24, 24);
    if (itr.showStandardNotation != null) staff.showStandardNotation = !!itr.showStandardNotation;
    if (itr.showTablature != null) staff.showTablature = !!itr.showTablature;
    for (let bi = 0; bi < itr.bars.length; bi++) {
      const ib = itr.bars[bi], mb = score.masterBars[bi], bar = staff.bars[bi];
      if (!mb || !bar) throw new Error(`Bar ${bi + 1}: alphaTex produced ${score.masterBars.length} bars, IR has ${itr.bars.length}`);
      // NB: empty / simile bars are stripped from the exported GPIF in postProcessGpif (alphaTab needs a rest beat).
      const { numerator, denominator } = parseTime(ib.time ?? '4/4');
      mb.timeSignatureNumerator = numerator;
      mb.timeSignatureDenominator = denominator;
      const k = parseKey(ib.key ?? 'C');
      mb.keySignature = k.accidentals;
      mb.keySignatureType = k.mode === 'Minor' ? alphaTab.model.KeySignatureType.Minor : alphaTab.model.KeySignatureType.Major;
      const tfName = ib.tripletFeel ? ib.tripletFeel[0].toUpperCase() + ib.tripletFeel.slice(1) : 'NoTripletFeel';
      mb.tripletFeel = alphaTab.model.TripletFeel[tfName] ?? 0;
      if (ib.simile) {
        const smName = ib.simile[0].toUpperCase() + ib.simile.slice(1);
        bar.simileMark = alphaTab.model.SimileMark[smName] ?? alphaTab.model.SimileMark.Simple;
      }
    }
  }
}
export function buildAlphaTabScore(tex, ir) {
  const settings = makeSettings();
  const score = importAlphaTex(tex, settings);
  if (ir) patchScoreModel(score, ir);
  return { score, settings };
}
export function exportGp7(score, settings = makeSettings()) {
  return new alphaTab.exporter.Gp7Exporter().export(score, settings);
}

// ---------------------------------------------------------------- GPIF post-processing

export function postProcessGpif(gpifXml, ir = null) {
  const doc = parseXml(gpifXml);
  const root = doc.documentElement;
  if (ir?.tracks?.[0]?.bars) stripEmptyBars(doc, root, ir.tracks[0].bars);
  const tracks = els(el(root, 'Tracks'), 'Track');
  // Per-track clean-ups for the alphaTab Gp7Exporter output:
  //  - <MIDI><Program> is written from the pre-patch default (25) even though the sound path uses the real program
  //  - FretCount is hard-coded to <Fret>24</Fret> (GP's own files use <Number>)
  //  - the Tuning/Instrument tag comes out as "Bass" for standard guitar tuning
  tracks.forEach((trEl, i) => {
    const itr = ir?.tracks?.[i];
    let prog = itr?.program;
    if (prog == null) {
      const m = /^Midi\/(\d+)/.exec(elText(el(el(trEl, 'Sounds'), 'Sound'), 'Path') ?? '');
      prog = m ? Number(m[1]) : null;
    }
    if (itr?.program != null) {
      for (const snd of els(el(trEl, 'Sounds'), 'Sound')) {
        const pr = el(el(snd, 'MIDI'), 'Program');
        if (pr) pr.textContent = String(clampInt(itr.program, 25));
      }
    }
    const staff = el(el(trEl, 'Staves'), 'Staff');
    const stProps = propMap(staff);
    if (stProps.FretCount) replaceChildText(stProps.FretCount, 'Number', String(clampInt(itr?.fretCount ?? 24, 24)));
    if (stProps.Tuning) {
      const instr = el(stProps.Tuning, 'Instrument');
      if (instr) instr.textContent = (prog >= 32 && prog <= 39) ? 'Bass' : 'Guitar';
    }
  });
  const ctx = tracks.map((tr) => {
    const staff = el(el(tr, 'Staves'), 'Staff');
    const stProps = propMap(staff);
    const tuning = stProps.Tuning ? (elText(stProps.Tuning, 'Pitches') ?? '').split(/\s+/).map(Number) : [40, 45, 50, 55, 59, 64];
    return {
      tuning,
      capo: stProps.CapoFret ? clampInt(elText(stProps.CapoFret, 'Fret'), 0) : 0,
      octave: clampInt(elText(el(tr, 'Transpose'), 'Octave'), 0),
      chromatic: clampInt(elText(el(tr, 'Transpose'), 'Chromatic'), 0),
    };
  });
  const tctx = ctx[0] ?? { tuning: [40, 45, 50, 55, 59, 64], capo: 0, octave: 0, chromatic: 0 };
  for (const nEl of Object.values(byId(root, 'Notes'))) {
    const P = propMap(nEl);
    if (!P.HarmonicType) continue;
    // GP stores the *fretted* pitch in Midi/ConcertPitch/TransposedPitch for harmonics.
    // alphaTab's Gp7Exporter writes the sounding (+octave) pitch for artificial harmonics; recompute from string+fret.
    const stringIdx = pnum(P.String, 5);
    const fret = pnum(P.Fret, 0);
    const expectedMidi = tctx.tuning[stringIdx] + fret + tctx.capo;
    const currentMidi = pnum(P.Midi, NaN);
    if (currentMidi !== expectedMidi) {
      setPropertyNumber(nEl, 'Midi', 'Number', expectedMidi);
      const writtenMidi = expectedMidi - tctx.octave * 12 - tctx.chromatic;
      setPitchProperty(nEl, 'ConcertPitch', pitchSpelling(expectedMidi));
      setPitchProperty(nEl, 'TransposedPitch', pitchSpelling(writtenMidi));
    }
    ensureHarmonicEnable(nEl);
  }
  // XProperties ids for arpeggio / brush strokes (alphaTab uses the brush id for both)
  for (const bEl of Object.values(byId(root, 'Beats'))) {
    const isArp = !!el(bEl, 'Arpeggio');
    const bp = propMap(bEl);
    const isBrush = !!bp.Brush;
    if (!isArp && !isBrush) continue;
    let dur = null;
    for (const xp of els(el(bEl, 'XProperties'), 'XProperty')) {
      const v = parseFloat((els(xp)[0]?.textContent ?? '').trim());
      const id = xp.getAttribute('id');
      if (Number.isFinite(v) && (id === XP_ARPEggio_DURATION || id === XP_BRUSH_DURATION)) dur = v;
    }
    if (dur == null) continue;
    let xEl = el(bEl, 'XProperties');
    if (!xEl) { xEl = doc.createElement('XProperties'); bEl.appendChild(xEl); }
    while (xEl.firstChild) xEl.removeChild(xEl.firstChild);
    const ids = isArp ? [[XP_ARPEggio_DURATION, Math.round(dur / ARP_DUR_GP_TO_ALPHATAB)], [XP_ARPEggio_FLAG, 1]] : [[XP_BRUSH_DURATION, Math.round(dur)], [XP_BRUSH_FLAG, 1]];
    for (const [xid, val] of ids) {
      const xp = doc.createElement('XProperty');
      xp.setAttribute('id', xid);
      const intEl = doc.createElement('Int');
      intEl.appendChild(doc.createTextNode(String(val)));
      xp.appendChild(intEl);
      xEl.appendChild(xp);
    }
  }
  // Guitar Pro reads automation fields in order and ignores a tempo <Text> written after <Value>
  // (alphaTab's Gp7Exporter order); GP's own files put Text before Value and wrap the words in CDATA.
  for (const a of els(el(el(root, 'MasterTrack'), 'Automations'), 'Automation')) {
    const tEl = el(a, 'Text'), vEl = el(a, 'Value');
    if (!tEl) continue;
    if (vEl && els(a).indexOf(tEl) > els(a).indexOf(vEl)) a.insertBefore(tEl, vEl);
    const words = tEl.textContent;
    while (tEl.firstChild) tEl.removeChild(tEl.firstChild);
    tEl.appendChild(doc.createCDATASection(words));
  }
  return new XMLSerializer().serializeToString(doc);
}
// ---------------------------------------------------------------- non-stringed (piano) tracks

// Guitar Pro's own piano template keeps the track as a "stringed" staff model whose two staves carry the
// default tunings of the instruments GP borrows for pitch layout: treble staff = standard 6-string guitar
// tuning, bass staff = 5-string bass tuning. Guitar Pro's MIDI engine derives a note's playback pitch
// from its string/fret position (tuning[string] + fret): a note whose Fret is unset (INT_MIN) is silent
// in MIDI mode even though RSE plays it (GP 8.1.2, verified). So every piano note must carry a String/Fret
// pair consistent with the tuning of the staff it sits on; GP's own re-save writes the same properties
// (ConcertPitch, Fret, Midi, String, TransposedPitch; no Octave/Tone). alphaTab's Gp7Exporter writes
// those tunings but labels both staves "Bass" and assigns unrelated String/Fret pairs to the notes;
// this helper rewrites the GPIF to the GP-native layout and recomputes String/Fret from Midi.
// Without the Tuning property Guitar Pro falls back to an all-C tuning and pitch mapping / playback breaks.
export const PIANO_STAFF_TUNINGS = [
  { pitches: '40 45 50 55 59 64', instrument: 'Guitar', bits: '000000' },
  { pitches: '23 28 33 38 43', instrument: 'Bass', bits: '00000' },
];

export function postProcessPianoGpif(gpifXml, tunings = PIANO_STAFF_TUNINGS) {
  let idx = 0, tuned = 0;
  gpifXml = gpifXml.replace(/<Staves>[\s\S]*?<\/Staves>/g, (block) => block.replace(/<Staff>[\s\S]*?<\/Staff>/g, (staff) => {
    const t = tunings[idx++] ?? tunings[tunings.length - 1];
    const tuningXml = `<Property name="Tuning"><Pitches>${t.pitches}</Pitches><Flat/><Instrument>${t.instrument}</Instrument><Label><![CDATA[]]></Label><LabelVisible>true</LabelVisible></Property>`;
    let out = staff;
    if (/<Property name="Tuning">[\s\S]*?<\/Property>/.test(out)) out = out.replace(/<Property name="Tuning">[\s\S]*?<\/Property>/, tuningXml);
    else out = out.replace(/(<Property name="TuningFlat"><Enable\/><\/Property>)/, `${tuningXml}$1`);
    out = out.replace(/(<Property name="PartialCapoStringFlags"><Bitset>)[\s\S]*?(<\/Bitset><\/Property>)/, `$1${t.bits}$2`);
    out = out.replace(/(<Property name="TuningFlat"><Enable\/><\/Property>)/, '$1<Name><![CDATA[Standard]]></Name>');
    tuned++;
    return out;
  }));
  gpifXml = gpifXml.replace(/<Property name="String"><String>-?\d+<\/String><\/Property>/g, '');
  gpifXml = gpifXml.replace(/<Property name="Fret"><Fret>-?\d+<\/Fret><\/Property>/g, '');
  // GP's own files write FretCount as <Number>, alphaTab exporter writes <Fret>
  gpifXml = gpifXml.replace(/<Property name="FretCount"><Fret>24<\/Fret><\/Property>/g,
    '<Property name="FretCount"><Number>24</Number></Property>');
  // Recompute String/Fret per note from its Midi number and the tuning of the staff it sits on
  // (lowest possible fret; the fret may exceed FretCount — GP accepts that, verified up to MIDI 127).
  const pitches = tunings.map((t) => t.pitches.split(/\s+/).map(Number));
  const bar2staff = new Map();
  const mb = /<MasterBars>([\s\S]*?)<\/MasterBars>/.exec(gpifXml);
  if (mb) {
    for (const m of mb[1].matchAll(/<Bars>([^<]+)<\/Bars>/g)) {
      const ids = m[1].trim().split(/\s+/);
      ids.forEach((id, staffIndex) => bar2staff.set(id, staffIndex));
    }
  }
  const voiceBeats = new Map();
  for (const m of gpifXml.matchAll(/<Voice id="(\d+)">\s*<Beats>([^<]*)<\/Beats>\s*<\/Voice>/g)) voiceBeats.set(m[1], m[2].trim().split(/\s+/));
  const beatNotes = new Map();
  for (const m of gpifXml.matchAll(/<Beat id="(\d+)">([\s\S]*?)<\/Beat>/g)) {
    const n = /<Notes>([^<]*)<\/Notes>/.exec(m[2]);
    beatNotes.set(m[1], n ? n[1].trim().split(/\s+/) : []);
  }
  const noteStaff = new Map();
  for (const m of gpifXml.matchAll(/<Bar id="(\d+)">([\s\S]*?)<\/Bar>/g)) {
    const vs = /<Voices>([^<]+)<\/Voices>/.exec(m[2]);
    if (!vs) continue;
    const staff = bar2staff.get(m[1]) ?? 0;
    for (const vid of vs[1].trim().split(/\s+/)) {
      if (vid === '-1') continue;
      for (const bid of voiceBeats.get(vid) ?? []) for (const nid of beatNotes.get(bid) ?? []) noteStaff.set(nid, staff);
    }
  }
  let notes = 0;
  gpifXml = gpifXml.replace(/<Note id="(\d+)">([\s\S]*?)<\/Note>/g, (whole, id, body) => {
    const pm = /<Properties>([\s\S]*?)<\/Properties>/.exec(body);
    if (!pm) return whole;
    const props = pm[1];
    const midiM = /<Property name="Midi">\s*<Number>(\d+)<\/Number>/.exec(props);
    const cp = /<Property name="ConcertPitch">[\s\S]*?<\/Pitch><\/Property>/.exec(props);
    const tp = /<Property name="TransposedPitch">[\s\S]*?<\/Pitch><\/Property>/.exec(props);
    if (!midiM || !cp || !tp) return whole;
    const midi = Number(midiM[1]);
    const tuning = pitches[noteStaff.get(id) ?? 0] ?? pitches[0];
    let s = 0, f = midi - tuning[0];
    for (let i = tuning.length - 1; i >= 0; i--) if (tuning[i] <= midi) { s = i; f = midi - tuning[i]; break; }
    let extra = props;
    for (const re of [/<Property name="ConcertPitch">[\s\S]*?<\/Pitch><\/Property>/, /<Property name="TransposedPitch">[\s\S]*?<\/Pitch><\/Property>/, /<Property name="Midi">[\s\S]*?<\/Number><\/Property>/, /<Property name="Octave">[\s\S]*?<\/Number><\/Property>/, /<Property name="Tone">[\s\S]*?<\/Step><\/Property>/]) extra = extra.replace(re, '');
    notes++;
    const newProps = `${cp[0]}<Property name="Fret"><Fret>${f}</Fret></Property><Property name="Midi"><Number>${midi}</Number></Property><Property name="String"><String>${s}</String></Property>${tp[0]}${extra}`;
    return `<Note id="${id}">${body.replace(pm[0], `<Properties>${newProps}</Properties>`)}</Note>`;
  });
  // Key spelling: GP's own files write <TransposeAs>Flats|Sharps</TransposeAs> inside every MasterBar
  // <Key>; alphaTab always writes <Sharps>Sharps</Sharps> regardless of the key signature. Use flats
  // for negative (flat) keys so Guitar Pro spells the notes the way the source score does.
  gpifXml = gpifXml.replace(/<Key>([\s\S]*?)<\/Key>/g, (m, inner) => {
    const acc = /<AccidentalCount>\s*(-?\d+)\s*<\/AccidentalCount>/.exec(inner);
    if (!acc) return m;
    const mode = /<Mode>\s*([A-Za-z]+)\s*<\/Mode>/.exec(inner);
    const spelling = Number(acc[1]) < 0 ? 'Flats' : 'Sharps';
    return `<Key><AccidentalCount>${acc[1]}</AccidentalCount>${mode ? `<Mode>${mode[1]}</Mode>` : ''}<TransposeAs>${spelling}</TransposeAs></Key>`;
  });
  return { gpifXml, tuned, notes };
}

// Multi-track counterpart of postProcessPianoGpif: give ONE track of a score that also holds stringed
// (TAB) or percussion tracks the GP-native piano layout. `trackIndex` is the 0-based GPIF <Track> order.
// - the target track's staves get the tuning properties/names (postProcessPianoGpif rewrites EVERY
//   staff and note of the file, which would clobber stringed tracks);
// - String/Fret are recomputed only for notes in the bars of that track (its staff-slot offset in each
//   MasterBar's <Bars> list), other tracks' notes are left untouched;
// - the track's simile bars are emptied to <Voices>-1 -1 -1 -1</Voices> as GP itself stores them
//   (alphaTab needs a rest beat per voice to export);
// - the <Key> TransposeAs spelling fix is global (keys live on the MasterBar).
export function postProcessPianoTrackGpif(gpifXml, trackIndex, tunings = PIANO_STAFF_TUNINGS) {
  const blocks = [...gpifXml.matchAll(/<Track\b[^>]*>[\s\S]*?<\/Track>/g)];
  if (!blocks[trackIndex]) throw new Error(`postProcessPianoTrackGpif: track ${trackIndex} not found (${blocks.length} tracks)`);
  const staffCounts = blocks.map((b) => (b[0].match(/<Staff>/g) || []).length);
  let staffOffset = 0;
  for (let i = 0; i < trackIndex; i++) staffOffset += staffCounts[i];
  const nStaves = staffCounts[trackIndex];
  let tuned = 0;
  const newBlock = blocks[trackIndex][0].replace(/<Staff>[\s\S]*?<\/Staff>/g, (staff) => {
    const t = tunings[tuned] ?? tunings[tunings.length - 1];
    const tuningXml = `<Property name="Tuning"><Pitches>${t.pitches}</Pitches><Flat/><Instrument>${t.instrument}</Instrument><Label><![CDATA[]]></Label><LabelVisible>true</LabelVisible></Property>`;
    let out = staff;
    if (/<Property name="Tuning">[\s\S]*?<\/Property>/.test(out)) out = out.replace(/<Property name="Tuning">[\s\S]*?<\/Property>/, tuningXml);
    else out = out.replace(/(<Property name="TuningFlat"><Enable\/><\/Property>)/, `${tuningXml}$1`);
    out = out.replace(/(<Property name="PartialCapoStringFlags"><Bitset>)[\s\S]*?(<\/Bitset><\/Property>)/, `$1${t.bits}$2`);
    out = out.replace(/(<Property name="TuningFlat"><Enable\/><\/Property>)/, '$1<Name><![CDATA[Standard]]></Name>');
    tuned++;
    return out;
  });
  let xml = gpifXml.slice(0, blocks[trackIndex].index) + newBlock + gpifXml.slice(blocks[trackIndex].index + blocks[trackIndex][0].length);
  const pitches = tunings.map((t) => t.pitches.split(/\s+/).map(Number));
  const bar2staff = new Map();
  const mb = /<MasterBars>([\s\S]*?)<\/MasterBars>/.exec(xml);
  if (mb) {
    for (const m of mb[1].matchAll(/<Bars>([^<]+)<\/Bars>/g)) {
      const ids = m[1].trim().split(/\s+/);
      for (let s = 0; s < nStaves; s++) if (ids[staffOffset + s] !== undefined) bar2staff.set(ids[staffOffset + s], s);
    }
  }
  const voiceBeats = new Map();
  for (const m of xml.matchAll(/<Voice id="(\d+)">\s*<Beats>([^<]*)<\/Beats>\s*<\/Voice>/g)) voiceBeats.set(m[1], m[2].trim().split(/\s+/));
  const beatNotes = new Map();
  for (const m of xml.matchAll(/<Beat id="(\d+)">([\s\S]*?)<\/Beat>/g)) {
    const n = /<Notes>([^<]*)<\/Notes>/.exec(m[2]);
    beatNotes.set(m[1], n ? n[1].trim().split(/\s+/) : []);
  }
  const noteStaff = new Map();
  const simileBars = [];
  for (const m of xml.matchAll(/<Bar id="(\d+)">([\s\S]*?)<\/Bar>/g)) {
    const staff = bar2staff.get(m[1]);
    if (staff === undefined) continue;
    if (/<SimileMark>/.test(m[2])) simileBars.push(m[1]);
    const vs = /<Voices>([^<]+)<\/Voices>/.exec(m[2]);
    if (!vs) continue;
    for (const vid of vs[1].trim().split(/\s+/)) {
      if (vid === '-1') continue;
      for (const bid of voiceBeats.get(vid) ?? []) for (const nid of beatNotes.get(bid) ?? []) noteStaff.set(nid, staff);
    }
  }
  for (const barId of simileBars) {
    const barM = new RegExp(`<Bar id="${barId}">([\\s\\S]*?)</Bar>`).exec(xml);
    if (!barM) continue;
    const oldVoiceIds = ((/<Voices>([^<]+)<\/Voices>/.exec(barM[1]) || [])[1] || '').trim().split(/\s+/).filter((v) => v && v !== '-1');
    for (const vid of oldVoiceIds) {
      for (const bid of voiceBeats.get(vid) ?? []) {
        for (const nid of beatNotes.get(bid) ?? []) xml = xml.replace(new RegExp(`<Note id="${nid}">[\\s\\S]*?</Note>`), '');
        xml = xml.replace(new RegExp(`<Beat id="${bid}">[\\s\\S]*?</Beat>`), '');
      }
      xml = xml.replace(new RegExp(`<Voice id="${vid}">[\\s\\S]*?</Voice>`), '');
    }
    if (oldVoiceIds.length) {
      const newBar = barM[0].replace(/<Voices>[^<]+<\/Voices>/, `<Voices>${Array(4).fill('-1').join(' ')}</Voices>`);
      xml = xml.replace(barM[0], () => newBar);
    }
  }
  let notes = 0;
  xml = xml.replace(/<Note id="(\d+)">([\s\S]*?)<\/Note>/g, (whole, id, body) => {
    const staff = noteStaff.get(id);
    if (staff === undefined) return whole;
    const pm = /<Properties>([\s\S]*?)<\/Properties>/.exec(body);
    if (!pm) return whole;
    const props = pm[1];
    const midiM = /<Property name="Midi">\s*<Number>(\d+)<\/Number>/.exec(props);
    const cp = /<Property name="ConcertPitch">[\s\S]*?<\/Pitch><\/Property>/.exec(props);
    const tp = /<Property name="TransposedPitch">[\s\S]*?<\/Pitch><\/Property>/.exec(props);
    if (!midiM || !cp || !tp) return whole;
    const midi = Number(midiM[1]);
    const tuning = pitches[staff] ?? pitches[0];
    let s = 0, f = midi - tuning[0];
    for (let i = tuning.length - 1; i >= 0; i--) if (tuning[i] <= midi) { s = i; f = midi - tuning[i]; break; }
    let extra = props;
    // alphaTab's exporter assigns its own String/Fret to non-stringed notes (FingeringAssigner) and writes them
    // in the stringed branch; drop them here since GP-native String/Fret are added below
    for (const re of [/<Property name="ConcertPitch">[\s\S]*?<\/Pitch><\/Property>/, /<Property name="TransposedPitch">[\s\S]*?<\/Pitch><\/Property>/, /<Property name="Midi">[\s\S]*?<\/Number><\/Property>/, /<Property name="Octave">[\s\S]*?<\/Number><\/Property>/, /<Property name="Tone">[\s\S]*?<\/Step><\/Property>/, /<Property name="String"><String>-?\d+<\/String><\/Property>/, /<Property name="Fret"><Fret>-?\d+<\/Fret><\/Property>/]) extra = extra.replace(re, '');
    notes++;
    const newProps = `${cp[0]}<Property name="Fret"><Fret>${f}</Fret></Property><Property name="Midi"><Number>${midi}</Number></Property><Property name="String"><String>${s}</String></Property>${tp[0]}${extra}`;
    return `<Note id="${id}">${body.replace(pm[0], `<Properties>${newProps}</Properties>`)}</Note>`;
  });
  xml = xml.replace(/<Key>([\s\S]*?)<\/Key>/g, (m, inner) => {
    const acc = /<AccidentalCount>\s*(-?\d+)\s*<\/AccidentalCount>/.exec(inner);
    if (!acc) return m;
    const mode = /<Mode>\s*([A-Za-z]+)\s*<\/Mode>/.exec(inner);
    const spelling = Number(acc[1]) < 0 ? 'Flats' : 'Sharps';
    return `<Key><AccidentalCount>${acc[1]}</AccidentalCount>${mode ? `<Mode>${mode[1]}</Mode>` : ''}<TransposeAs>${spelling}</TransposeAs></Key>`;
  });
  return { gpifXml: xml, tuned, notes, simileBars: simileBars.length };
}

// Guitar Pro's RSE (Realistic Sound Engine) piano blocks, copied verbatim from a file that Guitar Pro
// 8.1.3 saved after touching an alphaTab-generated piano score. alphaTab's exporter writes only
// <Path>Midi/0</Path> + MIDI sound and no MasterTrack RSE; Guitar Pro 8 opens such a file but the
// piano track makes NO sound (reported from a real GP8 session). Patching these pieces in makes the
// track use GP's factory acoustic piano soundbank (Orchestra/Keyboard/Acoustic Piano / German-APiano).
// Layout in a GP-saved file: Track = ...RSE, ForcedSound, Sounds, MidiConnection, ..., Staves,
// Automations ; MasterTrack = Tracks, Automations, RSE.
export const PIANO_RSE_PATCH = {
  trackRse: `<RSE>
<ChannelStrip version="E56">
<Parameters>0.5 0.5 0.5 0.5 0.5 0.5 0.5 0.5 0.5 1 0.5 0.5 0.795 0.5 0.5 0.5</Parameters>
</ChannelStrip>
</RSE>`,
  trackSounds: `<Sounds>
<Sound>
<Name><![CDATA[Acoustic Piano]]></Name>
<Label><![CDATA[Acoustic Piano]]></Label>
<Path>Orchestra/Keyboard/Acoustic Piano</Path>
<Role>Factory</Role>
<MIDI>
<LSB>0</LSB>
<MSB>0</MSB>
<Program>0</Program>
</MIDI>
<RSE>
<SoundbankPatch>German-APiano</SoundbankPatch>
<ElementsSettings>
</ElementsSettings>
<Pickups>
<OverloudPosition>0</OverloudPosition>
<Volumes>1 1</Volumes>
<Tones>1 1</Tones>
</Pickups>
<EffectChain>
<Effect id="M08_GraphicEQ10Band">
<Parameters>1 0 0.75 0.5 0.5 0.5 0.5 0.5 0.5 0.5 0.5 0.5 0.5</Parameters>
</Effect>
</EffectChain>
</RSE>
</Sound>
</Sounds>`,
  masterRse: `<RSE>
<Master>
<Effect id="M06_DynamicAnalogDynamic">
<ByPass />
<Parameters>0 0 0.8 0 0.4 0.6 0.5 0.5</Parameters>
</Effect>
<Effect id="M03_StudioReverbRoomStudioA">
<ByPass />
<Parameters>0 0 0 0 0</Parameters>
</Effect>
<Effect id="M08_GraphicEQ10Band">
<ByPass />
<Parameters>0 0 0.5 0.5 0.5 0.5 0.5 0.5 0.5 0.5 0.5 0.5 0.5</Parameters>
</Effect>
<Effect id="I01_VolumeAndPan">
<Parameters>0.76 0.5</Parameters>
</Effect>
</Master>
</RSE>`,
  midiConnection: `<MidiConnection>
<Port>0</Port>
<PrimaryChannel>0</PrimaryChannel>
<SecondaryChannel>1</SecondaryChannel>
<ForeOneChannelPerString>false</ForeOneChannelPerString>
</MidiConnection>`,
  soundValue: `Orchestra/Keyboard/Acoustic Piano;Acoustic Piano;Factory`,
};

// Multi-track aware: `trackConfigs` is aligned with the GPIF <Track> order and says which tracks
// are piano (RSE patch + acoustic piano soundbank) and the MIDI channel pair for each track.
// Piano tracks get GP's factory acoustic piano RSE patch; other instruments keep alphaTab's MIDI
// Sounds/RSE blocks (their GP8 playback is not covered by the verified piano patch).
export function applyGpRsePatch(gpifXml, patch = PIANO_RSE_PATCH, trackConfigs = null) {
  let xml = gpifXml;
  let patchedPiano = 0;
  let trackIndex = -1;
  const midiConn = (primary, secondary) => `<MidiConnection>\n<Port>0</Port>\n<PrimaryChannel>${primary}</PrimaryChannel>\n<SecondaryChannel>${secondary}</SecondaryChannel>\n<ForeOneChannelPerString>false</ForeOneChannelPerString>\n</MidiConnection>`;
  xml = xml.replace(/<Track\b[^>]*>[\s\S]*?<\/Track>/g, (trackXml) => {
    trackIndex++;
    const cfg = trackConfigs ? (trackConfigs[trackIndex] || {}) : (trackIndex === 0 ? { piano: true } : { piano: false });
    const isPiano = cfg.piano ?? (trackIndex === 0);
    let out = trackXml;
    if (!isPiano) {
      out = out.replace(/<AutoBrush\s*\/>/g, '').replace(/<UseOneChannelPerString\s*\/>/g, '');
      if (cfg.primaryChannel != null || cfg.secondaryChannel != null) {
        out = out.replace(/<MidiConnection>[\s\S]*?<\/MidiConnection>/,
          () => midiConn(cfg.primaryChannel ?? 0, cfg.secondaryChannel ?? 1));
      }
      return out;
    }
    // 1) drop the exporter's <Sounds> block (Sound Path Midi/<program>)
    if (!/<Sounds>(?:(?!<\/Sounds>).)*<\/Sounds>/.test(out)) return out;
    out = out.replace(/<Sounds>(?:(?!<\/Sounds>).)*<\/Sounds>/, '');
    // 2) Track RSE: replace alphaTab's bare ChannelStrip with GP's RSE, keep ForcedSound, add Sounds
    const reTrse = /<RSE><ChannelStrip version="E56"><Parameters>[^<]*<\/Parameters><\/ChannelStrip><\/RSE>(<ForcedSound>-?\d+<\/ForcedSound>)?/;
    if (!reTrse.test(out)) return out;
    out = out.replace(reTrse, () => patch.trackRse + '<ForcedSound>-1</ForcedSound>' + patch.trackSounds);
    // 3) Sound automation value -> RSE soundbank path
    out = out.replace(/<!\[CDATA\[Midi\/\d+;Track_\d+_Initial;Factory\]\]>/g, () => '<![CDATA[' + patch.soundValue + ']]>');
    // 5) GP-native files run the RSE engine (<AudioEngineState>RSE</AudioEngineState>)
    out = out.replace(/<AudioEngineState>[^<]*<\/AudioEngineState>/g, '<AudioEngineState>RSE</AudioEngineState>');
    // 6) MIDI connection block as in GP's piano template
    if (patch.midiConnection) {
      out = out.replace(/<MidiConnection>[\s\S]*?<\/MidiConnection>/,
        () => midiConn(cfg.primaryChannel ?? 0, cfg.secondaryChannel ?? 1));
    }
    // 7) GP's own piano track carries none of alphaTab's stringed-instrument defaults
    out = out.replace(/<AutoBrush\s*\/>/g, '').replace(/<UseOneChannelPerString\s*\/>/g, '');
    patchedPiano++;
    return out;
  });
  if (!patchedPiano) return { gpifXml, patched: false };
  // 4) MasterTrack RSE (mastering effects), only if not already present
  const mt = xml.match(/<MasterTrack>[\s\S]*?<\/MasterTrack>/);
  if (mt && !/<RSE>/.test(mt[0])) xml = xml.replace('</MasterTrack>', () => patch.masterRse + '</MasterTrack>');
  return { gpifXml: xml, patched: true, pianoTracks: patchedPiano };
}

// GP represents empty / simile bars as <Voices>-1 -1 -1 -1</Voices> with no beats. alphaTab always writes a rest beat,
// so drop those voices/beats/notes for bars whose IR has no beats.
function stripEmptyBars(doc, root, irBars) {
  const masters = els(el(root, 'MasterBars'), 'MasterBar');
  const bars = byId(root, 'Bars');
  const voices = byId(root, 'Voices');
  const beats = byId(root, 'Beats');
  const notes = byId(root, 'Notes');
  const voicesCol = el(root, 'Voices');
  const beatsCol = el(root, 'Beats');
  const notesCol = el(root, 'Notes');
  const removeEl = (col, id) => { const e = col ? byIdEl(col, id) : null; if (e && e.parentNode) e.parentNode.removeChild(e); };
  for (let i = 0; i < masters.length && i < irBars.length; i++) {
    if ((irBars[i].voices ?? []).some((v) => v && v.length)) continue;
    const barIds = (elText(masters[i], 'Bars') ?? '').split(/\s+/).filter(Boolean);
    const barEl = bars[barIds[0]];
    if (!barEl) continue;
    const oldVoiceIds = (elText(barEl, 'Voices') ?? '').split(/\s+/).filter((v) => v && v !== '-1');
    for (const vid of oldVoiceIds) {
      const vEl = voices[vid];
      if (vEl) {
        for (const bid of (elText(vEl, 'Beats') ?? '').split(/\s+/).filter(Boolean)) {
          const bEl = beats[bid];
          if (bEl) for (const nid of (elText(bEl, 'Notes') ?? '').split(/\s+/).filter(Boolean)) removeEl(notesCol, nid);
          removeEl(beatsCol, bid);
        }
      }
      removeEl(voicesCol, vid);
    }
    const vTxt = el(barEl, 'Voices') || doc.createElement('Voices');
    vTxt.textContent = '-1 -1 -1 -1';
    if (!vTxt.parentNode) barEl.appendChild(vTxt);
  }
}
function byIdEl(col, id) {
  return els(col).find((e) => e.getAttribute('id') === id) || null;
}
function replaceChildText(propEl, childTag, text) {
  const doc = propEl.ownerDocument;
  while (propEl.firstChild) propEl.removeChild(propEl.firstChild);
  const c = doc.createElement(childTag);
  c.appendChild(doc.createTextNode(text));
  propEl.appendChild(c);
}
function setPropertyNumber(nEl, propName, childTag, value) {
  const props = el(nEl, 'Properties');
  let pr = propMap(nEl)[propName];
  if (!pr) {
    pr = props.ownerDocument.createElement('Property');
    pr.setAttribute('name', propName);
    props.appendChild(pr);
  }
  while (pr.firstChild) pr.removeChild(pr.firstChild);
  const c = pr.ownerDocument.createElement(childTag);
  c.appendChild(pr.ownerDocument.createTextNode(String(value)));
  pr.appendChild(c);
}
function setPitchProperty(nEl, propName, { step, accidental, octave }) {
  const pr = propMap(nEl)[propName];
  const pitch = pr ? el(pr, 'Pitch') : null;
  if (!pitch) return;
  const doc = pr.ownerDocument;
  while (pitch.firstChild) pitch.removeChild(pitch.firstChild);
  for (const [tag, txt] of [['Step', step], ['Accidental', accidental], ['Octave', String(octave)]]) {
    const c = doc.createElement(tag);
    if (txt) c.appendChild(doc.createTextNode(txt));
    pitch.appendChild(c);
  }
}
function ensureHarmonicEnable(nEl) {
  const props = el(nEl, 'Properties');
  if (!props || propMap(nEl).Harmonic) return;
  const pr = props.ownerDocument.createElement('Property');
  pr.setAttribute('name', 'Harmonic');
  pr.appendChild(props.ownerDocument.createElement('Enable'));
  props.appendChild(pr);
}

// ---------------------------------------------------------------- compile pipeline

export function compileIrToGp(ir) {
  const tex = alphaTexFromIr(ir);
  const { score, settings } = buildAlphaTabScore(tex, ir);
  return { bytes: exportPostProcessed(score, settings, ir), tex };
}
function exportPostProcessed(score, settings, ir = null) {
  const bytes = exportGp7(score, settings);
  const { entries, gpifName, gpifXml } = readGpContainer(bytes);
  entries[gpifName] = strToU8(postProcessGpif(gpifXml, ir));
  return writeGpContainer(entries);
}
export function convertWithAlphaTab(data) {
  const settings = makeSettings();
  const bytes = typeof data === 'string' ? strToU8(data) : new Uint8Array(data);
  const score = alphaTab.importer.ScoreLoader.loadScoreFromBytes(bytes, settings);
  return exportPostProcessed(score, settings);
}
export function convertAlphaTex(tex) {
  const settings = makeSettings();
  return exportPostProcessed(importAlphaTex(tex, settings), settings);
}

// ---------------------------------------------------------------- validation & diff

export function validateIr(ir) {
  const errors = [], warnings = [];
  if (!ir || typeof ir !== 'object') return { errors: ['IR is not an object'], warnings };
  if (!Array.isArray(ir.tracks) || !ir.tracks.length) return { errors: ['IR has no tracks'], warnings };
  for (const [ti, tr] of ir.tracks.entries()) {
    const T = `track ${ti + 1}`;
    const nStrings = tr.tuning?.length ?? 6;
    if (!Array.isArray(tr.tuning) || nStrings < 3) warnings.push(`${T}: missing/short tuning, assuming 6 strings`);
    if (!Array.isArray(tr.bars) || !tr.bars.length) { errors.push(`${T}: no bars`); continue; }
    for (const [bi, bar] of tr.bars.entries()) {
      const B = `${T} bar ${bi + 1}`;
      let time;
      try { time = parseTime(bar.time ?? '4/4'); } catch (e) { errors.push(`${B}: ${e.message}`); time = { numerator: 4, denominator: 4 }; }
      if (bar.key) { try { parseKey(bar.key); } catch (e) { errors.push(`${B}: ${e.message}`); } }
      const voices = (bar.voices ?? []).filter((v) => v && v.length);
      if (!voices.length && !bar.simile) warnings.push(`${B}: empty bar (will be written as a whole-bar rest)`);
      for (const [vi, beats] of voices.entries()) {
        let total = 0;
        for (const [ei, beat] of beats.entries()) {
          const E = `${B} v${vi + 1} beat ${ei + 1}`;
          if (!DUR_TICKS[beat.duration]) { errors.push(`${E}: bad duration "${beat.duration}"`); continue; }
          if (beat.grace) continue; // grace beats do not consume bar time
          total += beatTicks(beat);
          for (const [ni, note] of (beat.notes ?? []).entries()) {
            const N = `${E} note ${ni + 1}`;
            if (note.string == null && note.fret == null) {
              // non-stringed (piano / pitched) note: only a MIDI pitch is required
              if (!Number.isInteger(note.midi) || note.midi < 0 || note.midi > 127) errors.push(`${N}: non-stringed note needs an integer midi 0..127`);
              continue;
            }
            if (!Number.isInteger(note.string) || note.string < 1 || note.string > nStrings) errors.push(`${N}: string ${note.string} out of range 1..${nStrings}`);
            if (!Number.isInteger(note.fret) || note.fret < 0 || note.fret > (tr.fretCount ?? 24)) errors.push(`${N}: fret ${note.fret} out of range 0..${tr.fretCount ?? 24}`);
            if (note.midi != null && Array.isArray(tr.tuning) && note.string >= 1 && note.string <= nStrings) {
              const exp = tr.tuning[nStrings - note.string] + note.fret + (tr.capo ?? 0);
              if (exp !== note.midi) errors.push(`${N}: midi ${note.midi} != tuning+fret+capo ${exp}`);
            }
            if (note.marks?.hopo === 'stop' && ni === 0) {
              const prev = vi === 0 && ei > 0 ? beats[ei - 1] : null;
              if (!prev || !(prev.notes ?? []).some((p) => p.string === note.string && (p.marks?.hopo === 'start' || p.marks?.hopo === 'both'))) {
                warnings.push(`${N}: hopo "stop" without a preceding hopo origin on the same string`);
              }
            }
          }
        }
        const want = barTicks(`${time.numerator}/${time.denominator}`);
        if (total !== want) errors.push(`${B} voice ${vi + 1}: duration ${total} ticks != bar capacity ${want} (${time.numerator}/${time.denominator}; grace beats ignored)`);
      }
    }
  }
  return { errors, warnings };
}

export function structuralCheck(actualIr) {
  const errors = [], warnings = [];
  if (!actualIr?.tracks?.length) return { errors: ['No tracks in file'], warnings };
  for (const [ti, tr] of actualIr.tracks.entries()) {
    const T = `track ${ti + 1}`;
    const nStrings = tr.tuning?.length ?? 6;
    for (const [bi, bar] of tr.bars.entries()) {
      const B = `${T} bar ${bi + 1}`;
      const voices = (bar.voices ?? []).filter((v) => v && v.length);
      if (bar.simile && voices.length) warnings.push(`${B}: simile bar also has beats`);
      for (const [vi, beats] of voices.entries()) {
        let total = 0;
        for (const [ei, beat] of beats.entries()) {
          if (!beat.grace) total += beatTicks(beat);
          for (const [ni, note] of (beat.notes ?? []).entries()) {
            const N = `${B} v${vi + 1} b${ei + 1} n${ni + 1}`;
            if (note.string == null) {
              // non-stringed (piano / pitched) note: pitch comes from Octave/Tone, not from string/fret/tuning
              if (!Number.isInteger(note.midi) || note.midi < 0 || note.midi > 127) errors.push(`${N}: non-stringed note has invalid midi ${note.midi}`);
              continue;
            }
            if (!Array.isArray(tr.tuning)) continue;
            const exp = tr.tuning[nStrings - note.string] + note.fret + (tr.capo ?? 0);
            if (note.midi !== exp) errors.push(`${N}: Midi ${note.midi} != tuning+fret+capo ${exp} (string ${note.string}, fret ${note.fret})`);
            if (note.string < 1 || note.string > nStrings) errors.push(`${N}: string ${note.string} out of range 1..${nStrings}`);
            if (note.fret < 0 || note.fret > (tr.fretCount ?? 24)) errors.push(`${N}: fret ${note.fret} out of range 0..${tr.fretCount ?? 24}`);
          }
        }
        const want = barTicks(bar.time ?? '4/4');
        if (total !== want) errors.push(`${B} voice ${vi + 1}: duration ${total} ticks != bar capacity ${want}`);
      }
    }
  }
  return { errors, warnings };
}

export function eventsFromIr(ir, trackIndex = 0) {
  const tr = ir.tracks[trackIndex];
  const events = [];
  if (!tr) return events;
  const nStrings = tr.tuning?.length ?? 6;
  for (const [bi, bar] of tr.bars.entries()) {
    const voices = (bar.voices ?? []).filter((v) => v && v.length);
    for (const [vi, beats] of voices.entries()) {
      for (const [ei, beat] of beats.entries()) {
        events.push({
          key: `bar ${bi + 1} v${vi + 1} beat ${ei + 1}`,
          duration: beat.duration, dots: beat.dots ?? 0, tuplet: beat.tuplet ?? null,
          dynamic: (beat.dynamic ?? 'mf').toLowerCase(), grace: beat.grace ?? null,
          arpeggio: beat.arpeggio ?? null, arpDur: beat.arpDur ?? null,
          brush: beat.brush ?? null, brushDur: beat.brushDur ?? null,
          notes: (beat.notes ?? []).slice().sort((a, b) => (a.string ?? 0) - (b.string ?? 0) || (a.fret ?? 0) - (b.fret ?? 0) || (a.midi ?? 0) - (b.midi ?? 0)).map((n) => normNote(n, tr, nStrings)),
        });
      }
    }
  }
  return events;
}
function normBend(b) {
  const dest = Number(b.destination ?? 0);
  return {
    origin: Number(b.origin ?? 0), originOffset: Number(b.originOffset ?? 0),
    middle: b.middle != null ? Number(b.middle) : dest,
    middleOffset1: Number(b.middleOffset1 ?? 0), middleOffset2: Number(b.middleOffset2 ?? b.middleOffset1 ?? 0),
    destination: dest, destinationOffset: Number(b.destinationOffset ?? 100),
  };
}
function normNote(n, tr, nStrings) {
  const m = n.marks ?? {};
  const out = { midi: n.midi ?? (n.string != null && Array.isArray(tr.tuning) ? tr.tuning[nStrings - n.string] + n.fret + (tr.capo ?? 0) : undefined) };
  if (n.string != null) { out.string = n.string; out.fret = n.fret; }
  if (m.letRing) out.letRing = true;
  if (m.palmMute) out.palmMute = true;
  if (m.dead) out.dead = true;
  if (m.ghost) out.ghost = true;
  if (m.tap) out.tap = true;
  if (m.accent) out.accent = m.accent;
  if (m.staccato) out.staccato = true;
  if (m.vibrato) out.vibrato = m.vibrato;
  if (m.slideIn) out.slideIn = m.slideIn;
  if (m.slideOut) out.slideOut = m.slideOut;
  if (m.hopo) out.hopo = m.hopo;
  if (m.tie) out.tie = m.tie;
  if (m.harmonic) out.harmonic = { type: m.harmonic.type, ...(m.harmonic.fret != null ? { fret: Number(m.harmonic.fret) } : (m.harmonic.type === 'natural' ? { fret: n.fret } : {})) };
  if (m.bend) out.bend = normBend(m.bend);
  return out;
}

export function diffIr(expectedIr, actualIr) {
  const errors = [], warnings = [];
  const exp = eventsFromIr(expectedIr, 0);
  const act = eventsFromIr(actualIr, 0);
  const n = Math.max(exp.length, act.length);
  for (let i = 0; i < n; i++) {
    const e = exp[i], a = act[i];
    if (!e) { errors.push(`unexpected extra event at ${a.key}`); continue; }
    if (!a) { errors.push(`missing event: ${e.key}`); continue; }
    const E = e.key;
    const graceBoth = e.grace && a.grace;
    if (e.grace !== a.grace) errors.push(`${E}: grace ${e.grace} -> ${a.grace}`);
    if (!graceBoth && e.duration !== a.duration) errors.push(`${E}: duration ${e.duration} -> ${a.duration}`);
    if (graceBoth && e.duration !== a.duration) warnings.push(`${E}: grace beat duration ${e.duration} -> ${a.duration} (GP normalises grace beat duration; harmless)`);
    if (e.dots !== a.dots) errors.push(`${E}: dots ${e.dots} -> ${a.dots}`);
    if (JSON.stringify(e.tuplet) !== JSON.stringify(a.tuplet)) errors.push(`${E}: tuplet ${JSON.stringify(e.tuplet)} -> ${JSON.stringify(a.tuplet)}`);
    if (e.dynamic !== a.dynamic) errors.push(`${E}: dynamic ${e.dynamic} -> ${a.dynamic}`);
    if (e.arpeggio !== a.arpeggio) errors.push(`${E}: arpeggio ${e.arpeggio} -> ${a.arpeggio}`);
    if (e.brush !== a.brush) errors.push(`${E}: brush ${e.brush} -> ${a.brush}`);
    if (e.arpDur != null && a.arpDur != null && Math.abs(e.arpDur - a.arpDur) > 0.01) errors.push(`${E}: arpeggio duration ${e.arpDur} -> ${a.arpDur}`);
    if (e.brushDur != null && a.brushDur != null && Math.abs(e.brushDur - a.brushDur) > 0.01) errors.push(`${E}: brush duration ${e.brushDur} -> ${a.brushDur}`);
    if (e.notes.length !== a.notes.length) { errors.push(`${E}: note count ${e.notes.length} -> ${a.notes.length}`); continue; }
    for (let k = 0; k < e.notes.length; k++) diffNote(E, e.notes[k], a.notes[k], errors, warnings);
  }
  return { errors, warnings };
}

function diffNote(E, e, a, errors, warnings) {
  const N = e.string != null ? `${E} (s${e.string} f${e.fret})` : `${E} (midi ${e.midi})`;
  if (e.string !== a.string) errors.push(`${N}: string ${e.string} -> ${a.string}`);
  if (e.fret !== a.fret) errors.push(`${N}: fret ${e.fret} -> ${a.fret}`);
  if (e.midi !== a.midi) errors.push(`${N}: midi ${e.midi} -> ${a.midi}`);
  for (const k of ['letRing', 'palmMute', 'dead', 'ghost', 'tap', 'staccato']) if (!!e[k] !== !!a[k]) errors.push(`${N}: ${k} ${!!e[k]} -> ${!!a[k]}`);
  for (const k of ['accent', 'vibrato', 'slideIn', 'slideOut', 'hopo', 'tie']) if ((e[k] ?? null) !== (a[k] ?? null)) errors.push(`${N}: ${k} ${e[k] ?? '-'} -> ${a[k] ?? '-'}`);
  if (!!e.harmonic !== !!a.harmonic) errors.push(`${N}: harmonic ${JSON.stringify(e.harmonic)} -> ${JSON.stringify(a.harmonic)}`);
  else if (e.harmonic) {
    if (e.harmonic.type !== a.harmonic.type) errors.push(`${N}: harmonic type ${e.harmonic.type} -> ${a.harmonic.type}`);
    const ef = e.harmonic.fret ?? null, af = a.harmonic.fret ?? null;
    if (ef != null && af != null && Math.abs(ef - af) > 0.01) errors.push(`${N}: harmonic fret ${ef} -> ${af}`);
    else if ((ef == null) !== (af == null)) warnings.push(`${N}: harmonic fret ${ef} -> ${af}`);
  }
  if (!!e.bend !== !!a.bend) errors.push(`${N}: bend ${JSON.stringify(e.bend)} -> ${JSON.stringify(a.bend)}`);
  else if (e.bend) {
    const eb = e.bend, ab = a.bend;
    if (Math.abs(eb.origin - ab.origin) > 0.5) errors.push(`${N}: bend origin ${eb.origin} -> ${ab.origin}`);
    if (Math.abs(eb.destination - ab.destination) > 0.5) errors.push(`${N}: bend destination ${eb.destination} -> ${ab.destination}`);
    if (Math.abs(eb.middle - ab.middle) > 0.5) errors.push(`${N}: bend middle ${eb.middle} -> ${ab.middle}`);
    for (const k of ['originOffset', 'middleOffset1', 'middleOffset2', 'destinationOffset']) {
      if (Math.abs(eb[k] - ab[k]) > 0.75) errors.push(`${N}: bend ${k} ${eb[k]} -> ${ab[k]}`);
      else if (Math.abs(eb[k] - ab[k]) > 0.01) warnings.push(`${N}: bend ${k} rounded ${eb[k]} -> ${ab[k]}`);
    }
  }
}

// ---------------------------------------------------------------- file reading / text output

export function readGpFile(file) {
  const buf = fs.readFileSync(file);
  const ext = path.extname(file).toLowerCase();
  if (isGpContainer(buf)) {
    const c = readGpContainer(buf);
    return { ir: irFromGpif(c.gpifXml), source: 'gpif', gpifXml: c.gpifXml, bytes: buf };
  }
  const text = buf.toString('utf8');
  if (text.trimStart().startsWith('<?xml') && /<GPIF[\s>]/.test(text.slice(0, 5000))) {
    return { ir: irFromGpif(text), source: 'gpif', gpifXml: text, bytes: buf };
  }
  const settings = makeSettings();
  const score = alphaTab.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(buf), settings);
  return { ir: irFromAlphaTab(score), source: `alphatab:${ext || 'unknown'}`, bytes: buf };
}

export function formatIrText(ir, opts = {}) {
  const lines = [];
  lines.push(`format: ${ir.format}`);
  lines.push(`title: ${JSON.stringify(ir.title ?? '')}  artist: ${JSON.stringify(ir.artist ?? '')}  album: ${JSON.stringify(ir.album ?? '')}  tempo: ${ir.tempo}`);
  for (const [ti, tr] of ir.tracks.entries()) {
    const tuningTxt = tr.tuning ? tr.tuning.map(midiToName).join(' ') : '?';
    lines.push(`track ${ti + 1}: ${JSON.stringify(tr.name)}  program=${tr.program}  tuning ${tuningTxt} [${(tr.tuning ?? []).join(',')}]  capo=${tr.capo}  frets=${tr.fretCount}`);
    for (const [bi, bar] of tr.bars.entries()) {
      if (opts.bar != null && bi + 1 !== opts.bar) continue;
      const tags = [bar.time, bar.key];
      if (bar.tripletFeel) tags.push(`feel=${bar.tripletFeel}`);
      if (bar.simile) tags.push(`simile=${bar.simile}`);
      lines.push(`  bar ${bi + 1} [${tags.join(', ')}]`);
      const voices = (bar.voices ?? []).filter((v) => v && v.length);
      if (!voices.length) lines.push('    (empty)');
      for (const [vi, beats] of voices.entries()) {
        if (voices.length > 1 || vi > 0) lines.push(`    voice ${vi + 1}:`);
        for (const [ei, beat] of beats.entries()) {
          const rt = beat.duration + (beat.dots ? '.'.repeat(beat.dots) : '') + (beat.tuplet ? ` tuplet ${beat.tuplet[0]}:${beat.tuplet[1]}` : '');
          const bt = [];
          if (beat.grace) bt.push(`grace=${beat.grace}`);
          if (beat.dynamic && beat.dynamic !== 'mf') bt.push(`dyn=${beat.dynamic}`);
          if (beat.arpeggio) bt.push(`arpeggio=${beat.arpeggio}${beat.arpDur != null ? '@' + beat.arpDur : ''}`);
          if (beat.brush) bt.push(`brush=${beat.brush}${beat.brushDur != null ? '@' + beat.brushDur : ''}`);
          const ns = (beat.notes ?? []).map((n) => {
            const m = n.marks ?? {};
            const t = [];
            if (m.letRing) t.push('letRing');
            if (m.palmMute) t.push('palmMute');
            if (m.dead) t.push('dead');
            if (m.ghost) t.push('ghost');
            if (m.tap) t.push('tap');
            if (m.accent) t.push(`accent=${m.accent}`);
            if (m.staccato) t.push('staccato');
            if (m.vibrato) t.push(`vibrato=${m.vibrato}`);
            if (m.tie) t.push(`tie=${m.tie}`);
            if (m.hopo) t.push(`hopo=${m.hopo}`);
            if (m.slideIn) t.push(`slideIn=${m.slideIn}`);
            if (m.slideOut) t.push(`slideOut=${m.slideOut}`);
            if (m.harmonic) t.push(`harmonic=${m.harmonic.type}${m.harmonic.fret != null ? '@' + m.harmonic.fret : ''}`);
            if (m.bend) t.push(`bend(${m.bend.origin}@${m.bend.originOffset}→${m.bend.middle}@${m.bend.middleOffset1}/${m.bend.middleOffset2}→${m.bend.destination}@${m.bend.destinationOffset})`);
            const pos = n.string != null ? `${n.string}弦${n.fret}品 ` : '';
            return `${pos}${midiToName(n.midi)}${t.length ? ' [' + t.join(' ') + ']' : ''}`;
          });
          lines.push(`    ${String(ei + 1).padStart(2)}. ${rt.padEnd(18)} ${bt.join(' ').padEnd(22)} ${ns.length ? ns.join(' + ') : '(rest)'}`);
        }
      }
    }
  }
  return lines.join('\n');
}

// ---------------------------------------------------------------- headless SVG render

export async function renderSvg(bytes, { width = 1100, trackIndexes = [0] } = {}) {
  const score = alphaTab.importer.ScoreLoader.loadScoreFromBytes(new Uint8Array(bytes), makeSettings());
  const settings = makeSettings();
  settings.display.layoutMode = alphaTab.LayoutMode.Page;
  settings.core.enableLazyLoading = false;
  const renderer = new alphaTab.rendering.ScoreRenderer(settings);
  renderer.width = width;
  await renderer.renderScore(score, trackIndexes);
  return renderer.canvas.buffer.build();
}
