// Minimal demo: build a non-stringed (piano) Guitar Pro file with the alphaTab object model.
// usage: node examples/piano_gp_example.mjs [out.gp]
import fs from 'node:fs';
import * as alphaTab from '@coderline/alphatab';
import { readGpContainer, writeGpContainer, postProcessPianoGpif, applyGpRsePatch } from '../scripts/gp_lib.mjs';

const M = alphaTab.model;
const DUR = { half: M.Duration.Half, quarter: M.Duration.Quarter, eighth: M.Duration.Eighth, '16th': M.Duration.Sixteenth };
const strToU8 = (s) => new TextEncoder().encode(s);

// 4 bars of 3/4. Notes are MIDI numbers (C4 = 60). beats: { dur, dots?, tuplet?, notes: [midi] }
const BARS = [
  { rh: [{ dur: 'quarter', notes: [64] }, { dur: 'quarter', notes: [67] }, { dur: 'quarter', notes: [72] }],
    lh: [{ dur: 'half', notes: [48, 55] }, { dur: 'quarter', notes: [47] }] },
  { rh: [{ dur: 'eighth', dots: 1, notes: [72] }, { dur: '16th', notes: [74] }, { dur: 'quarter', notes: [76] }, { dur: 'quarter', notes: [] }],
    lh: [{ dur: 'half', notes: [45, 52] }, { dur: 'quarter', notes: [43] }] },
  { rh: [{ dur: 'eighth', tuplet: [3, 2], notes: [67] }, { dur: 'eighth', tuplet: [3, 2], notes: [69] }, { dur: 'eighth', tuplet: [3, 2], notes: [71] }, { dur: 'half', notes: [76] }],
    lh: [{ dur: 'half', notes: [48] }, { dur: 'quarter', notes: [55] }] },
  { rh: [{ dur: 'half', dots: 1, notes: [72] }],
    lh: [{ dur: 'half', dots: 1, notes: [48, 52, 55] }] },
];

const settings = new alphaTab.Settings();
const score = new M.Score();
score.title = 'Piano Example';
score.stylesheet.hideDynamics = true;
const track = new M.Track();
track.name = 'Piano';
track.playbackInfo.program = 0;
track.playbackInfo.primaryChannel = 0;
track.playbackInfo.secondaryChannel = 1;
score.addTrack(track);
const staffT = new M.Staff(); const staffB = new M.Staff();
for (const st of [staffT, staffB]) {
  st.showStandardNotation = true; st.showTablature = false; st.isPercussion = false; st.standardNotationLineCount = 5;
  st.capo = 0; st.transpositionPitch = 0; st.displayTranspositionPitch = 0;
}
track.addStaff(staffT); track.addStaff(staffB);

function addBeats(bar, beats) {
  const voice = new M.Voice(); bar.addVoice(voice);
  for (const b of beats) {
    const beat = new M.Beat();
    beat.duration = DUR[b.dur];
    beat.dots = b.dots || 0;
    beat.isEmpty = b.notes.length === 0;
    if (b.tuplet) { beat.tupletNumerator = b.tuplet[0]; beat.tupletDenominator = b.tuplet[1]; }
    beat.dynamics = M.DynamicValue.MF;
    for (const midi of b.notes) {
      const note = new M.Note();
      note.octave = Math.floor(midi / 12);   // non-stringed note: octave + tone, no string/fret
      note.tone = midi % 12;
      beat.addNote(note);
    }
    voice.addBeat(beat);
  }
}

for (let i = 0; i < BARS.length; i++) {
  const mb = new M.MasterBar();
  mb.timeSignatureNumerator = 3; mb.timeSignatureDenominator = 4;
  if (i === 0) mb.tempoAutomations.push(M.Automation.buildTempoAutomation(false, 0, 120, 2));
  score.addMasterBar(mb);
  const bt = new M.Bar(); bt.clef = M.Clef.G2; staffT.addBar(bt); addBeats(bt, BARS[i].rh);
  const bb = new M.Bar(); bb.clef = M.Clef.F4; staffB.addBar(bb); addBeats(bb, BARS[i].lh);
}
score.finish(settings);   // required before exporting

let bytes = new alphaTab.exporter.Gp7Exporter().export(score, settings);
const { entries, gpifName, gpifXml } = readGpContainer(bytes);
// Turn alphaTab's raw export into Guitar Pro's native piano layout: staff tunings (guitar / 5-string bass)
// stay in the GPIF, notes carry ConcertPitch/Fret/Midi/String/TransposedPitch with String/Fret recomputed
// from Midi (Guitar Pro's MIDI playback derives pitch from that position).
const pp = postProcessPianoGpif(gpifXml);
// GP's factory Acoustic Piano sound/RSE blocks so RSE playback works in Guitar Pro (MIDI needs the String/Fret above)
const rse = applyGpRsePatch(pp.gpifXml);
entries[gpifName] = strToU8(rse.gpifXml);
bytes = writeGpContainer(entries);

const out = process.argv[2] || 'piano_example.gp';
fs.writeFileSync(out, bytes);
console.log(`wrote ${out} (${bytes.length} bytes; staves tuned: ${pp.tuned}, notes: ${pp.notes})`);
console.log('verify with: node scripts/gp_verify.mjs ' + out);
