# GPIF quirks and verified conventions

Hard-won facts about Guitar Pro 7/8 `.gp` files, the alphaTab 1.9.0 exporter and this toolkit.
Everything here was checked against real files (a Guitar Pro 8.1.2 native piano template and
round-trip tests through `gp_compile` / `gp_verify`). Keep this list updated when a new quirk is
confirmed — do not re-discover them by trial and error.

## Contents

- Non-stringed (piano / pitched) tracks
- Percussion (drum kit) tracks and percussion GPIF
- GP8 container entries and BinaryStylesheet (track-name orientation)
- alphaTab model / exporter notes
- Technique encodings that round-trip exactly (alphaTab 1.9.0 ↔ GP 8)
- Preview rendering

## Non-stringed (piano / pitched) tracks

A Guitar Pro piano track is a track with **two non-stringed staves** (clef `G2` treble + `F4` bass),
program 0, track name e.g. `Piano`. GP still stores every staff as if it had strings:

- **Staff tuning is mandatory in the GPIF.** GP's own piano template writes, per staff under
  `Track/Staves/Staff/Properties`:
  - treble staff: `Property name="Tuning"` → `<Pitches>40 45 50 55 59 64</Pitches>` (standard guitar,
    low → high), `<Instrument>Guitar</Instrument>`, empty `<Label>`, `<LabelVisible>true</LabelVisible>`,
    `<Flat/>`; `PartialCapoStringFlags` → `<Bitset>000000</Bitset>`
  - bass staff: `<Pitches>23 28 33 38 43</Pitches>` (5-string bass, low → high),
    `<Instrument>Bass</Instrument>`, `PartialCapoStringFlags` → `<Bitset>00000</Bitset>`
  - plus `FretCount` → `<Number>24</Number>` and `<Name><![CDATA[Standard]]></Name>` inside Properties.
  **Never delete the `Tuning` property.** Without it Guitar Pro falls back to an all-C tuning
  (every string C) and pitch mapping / playback breaks even though the notation still looks right.
- **Piano notes need a `String`/`Fret` position consistent with the staff tuning — GP's MIDI engine
  plays nothing without it.** GP 8.1.2 derives a note's playback pitch from its string/fret
  position: `tuning[String] + Fret` (GPIF `String` is 0-based from the lowest string of that
  staff's `Tuning`). A note whose `Fret` is missing / `-2147483648` (INT_MIN) is **silent in MIDI
  mode**, while RSE still plays it correctly from the pitch (verified: same file plays in RSE,
  silent in MIDI; filling in `String`+`Fret` makes every note sound in MIDI). Under
  `Note/Properties` GP then stores `ConcertPitch`, `Fret`, `Midi`, `String` and `TransposedPitch`
  (no `Octave`/`Tone` — GP's own re-save drops those). Assign each note the lowest possible fret:
  pick the highest string whose tuning ≤ the Midi number, `Fret = Midi − tuning[String]`. Fret may
  exceed `FretCount` (24): GP accepts and plays it (verified up to MIDI 127 = G9; the tablature
  editor lets you type frets up to 63 on the 1st string / 87 on the 6th). `Midi` stays the
  authoritative sounding pitch; `TransposedPitch` stays the printed pitch (see 8va below).
- **alphaTab's raw `Gp7Exporter` output is not a valid piano GPIF.** It fabricates `Tuning` for
  non-stringed staves (staff 0 → standard guitar, staff 1 → 5-string bass) but labels both
  `Instrument` as `Bass`, leaves `PartialCapoStringFlags` empty, and (because `score.finish()`
  assigns a fingering) writes unrelated `String`/`Fret` pairs on the notes (not matching the
  Midi number). Fix the GPIF with `postProcessPianoGpif(gpifXml)` from `toolkit/scripts/gp_lib.mjs`
  (rewrites the two staff tunings to the GP-native form above, recomputes `String`/`Fret` per note
  from `Midi` and the tuning of the staff the note sits on, and rewrites the note properties to
  the GP-native `ConcertPitch, Fret, Midi, String, TransposedPitch`).
- **IR representation**: a non-stringed note has only `midi` (no `string`/`fret`), e.g. `{"midi": 79}`.
  `gp_read` treats a track as non-stringed when its MIDI program is outside the GM guitar/bass
  families (24–39) and ignores the `String`/`Fret` properties such a file carries. `gp_read`,
  `gp_verify`, `validateIr`, `structuralCheck` accept non-stringed notes and skip the
  string/fret/tuning consistency checks for them. `gp_compile` (alphaTex path) is stringed-only —
  build piano scores with the alphaTab model + `postProcessPianoGpif`, not with `gp_compile`.
- **Sound / engine — alphaTab's output does NOT play in Guitar Pro 8; copy GP's own piano track.**
  alphaTab writes `AudioEngineState=MIDI`, `<Sounds><Sound>…<Path>Midi/<program></Path>…</Sound></Sounds>`
  and a bare `<RSE><ChannelStrip …/></RSE>` (no `<Sounds>` inside the Track before `<MidiConnection>`).
  Guitar Pro opens such a file but the piano track makes **no sound at all**. Patching in RSE blocks
  taken from a GP-*re-saved* alphaTab file (Sound Name `Track_0_Initial`, DSPParam automations,
  reverb effect) made sound appear but **percussion-like / unpitched** (also: alphaTab's
  `<AutoBrush/>` and `<UseOneChannelPerString/>` track flags make GP treat the piano as a stringed
  instrument in RSE). The reference is a
  GP-*created* Acoustic Piano score (GP 8: new score → Acoustic Piano track, saved by GP) — copy its
  blocks verbatim:
  - Track: `<RSE><ChannelStrip version="E56"><Parameters>0.5 0.5 0.5 0.5 0.5 0.5 0.5 0.5 0.5 1 0.5 0.5 0.795 0.5 0.5 0.5</Parameters></ChannelStrip></RSE>` (no DSPParam automations)
  - Track: `<Sounds><Sound><Name>Acoustic Piano</Name><Label>Acoustic Piano</Label><Path>Orchestra/Keyboard/Acoustic Piano</Path><Role>Factory</Role><MIDI>…<Program>0</Program></MIDI><RSE><SoundbankPatch>German-APiano</SoundbankPatch>…<EffectChain><Effect id="M08_GraphicEQ10Band"><Parameters>1 0 0.75 0.5 …</Parameters></Effect></EffectChain></RSE></Sound></Sounds>` — the Sound `<Name>` is GP's preset name (`Acoustic Piano`), not `Track_0_Initial`
  - Track `<Automations>`: `<Type>Sound</Type><Value><![CDATA[Orchestra/Keyboard/Acoustic Piano;Acoustic Piano;Factory]]></Value>` (middle token = Sound `<Name>`)
  - `<MidiConnection><Port>0</Port><PrimaryChannel>0</PrimaryChannel><SecondaryChannel>1</SecondaryChannel>…` (GP's piano track uses Port 0)
  - `<AudioEngineState>RSE</AudioEngineState>` (GP-native files are RSE; alphaTab's MIDI shows 音源=MIDI)
  - `<MasterTrack><RSE><Master>…</Master></RSE>` (M06_DynamicAnalogDynamic / M03_StudioReverbRoomStudioA / M08_GraphicEQ10Band / I01_VolumeAndPan)
  - Track head: `Name`/`ShortName`/`Color` = `Acoustic Piano` / `pno.` / `234 188 124`; **no `<AutoBrush/>` and no `<UseOneChannelPerString/>`** (alphaTab writes both for every track — they are stringed-instrument defaults; with them GP's RSE played the piano notes as unpitched percussion). `FretCount` is `<Number>24</Number>` (alphaTab writes `<Fret>24</Fret>`).
  All of this is now done by `postProcessPianoGpif` + `applyGpRsePatch`; with the GP-native track skeleton the RSE playback was confirmed correct in GP 8. Playback in **MIDI** mode is a separate requirement: the notes also need the `String`/`Fret` position described above, or MIDI stays silent even when RSE is correct (switching the sound source in GP only changes `<AudioEngineState>`).
  GP-saved child order: `Track = Name…, Transpose, RSE, ForcedSound, Sounds, MidiConnection,
  PlaybackState, AudioEngineState, Lyrics, Staves, Automations`; `MasterTrack = Tracks, Automations, RSE`.
  Call `applyGpRsePatch(gpifXml)` (from `toolkit/scripts/gp_lib.mjs`, right after `postProcessPianoGpif`): it
  swaps alphaTab's `<Sounds>`/`<RSE>`/`<MidiConnection>`/`<AudioEngineState>` for `PIANO_RSE_PATCH`
  (verbatim from the GP-created Acoustic Piano file) and the Sound automation value. Keeps
  `gp_verify` passing; playback in GP itself still needs the user's confirmation.
- **MasterBar key spelling**: GP native writes
  `<Key><AccidentalCount>N</AccidentalCount><Mode>Major</Mode><TransposeAs>Flats|Sharps</TransposeAs></Key>`
  (`Flats` for negative signatures, `Sharps` for 0/positive). alphaTab always writes
  `<Sharps>Sharps</Sharps>` whatever the key. `postProcessPianoGpif` now rewrites it to the GP form
  (flats for negative keys) so Guitar Pro spells the notes with flats like the source score.
- **Mixed multi-track files (a piano track beside stringed TAB / percussion tracks)**: use
  `postProcessPianoTrackGpif(gpifXml, trackIndex, tunings)` instead of `postProcessPianoGpif`. The
  single-piano version rewrites EVERY staff tuning and every note's String/Fret in the file, which
  destroys stringed tracks. The track version rewrites only the target track's `<Staff>` blocks,
  finds that track's notes through its staff-slot offset in each MasterBar's `<Bars>` list, strips
  alphaTab's own String/Fret from those notes (the exporter's `FingeringAssigner` writes its pairs
  in the stringed branch) and recomputes GP-native String/Fret from `Midi` + the staff tuning;
  `<Key>`/`TransposeAs` is rewritten globally (keys live on the MasterBar); the track's
  `<SimileMark>` bars are reduced to `<Voices>-1 -1 -1 -1</Voices>` with orphan
  Voice/Beat/Note elements removed. A simile bar still needs a rest beat on the alphaTab model
  before export (all-rest voices are dropped — see alphaTab notes below).
- **What cannot be checked locally**: actual playback in Guitar Pro. `gp_verify` only proves the
  structure/notes are consistent. Have the user open and play-test a piano file in Guitar Pro
  before investing in a long transcription (see `SKILL.md`, Workflow F step 3).

### Multi-track GPIF (`meta.parts`)

Probed with alphaTab 1.9.0 and verified through `gp_from_pdf_model.mjs` + `gp_verify` + `pdf_gp_audit.py`:

- **Staff bar ordering**: `score.addTrack` order matches GPIF `<Tracks><Track>` order. AlphaTab lays
  out each `MasterBar`'s `<Bars>` list by **track order, then staff order within each track**. For a
  piano (treble, bass) + clarinet score: treble bars `0,1`, bass `2,3`, clarinet `4,5` and MasterBar
  0 writes `<Bars>0 2 4</Bars>`, MasterBar 1 writes `<Bars>1 3 5</Bars>`. `postProcessPianoGpif`
  maps each bar id to its global staff index by its position in that list, and applies tuning to
  every `<Staves>` block; bass-clef staves get 5-string bass tuning and all others standard guitar
  tuning so every track note can carry `String`/`Fret` for GP's MIDI pitch derivation.
- **Display transposition** (Bb clarinet = sounding − written = `-2`): set
  `staff.displayTranspositionPitch = transposition` and keep `staff.transpositionPitch = 0`; fill
  note `value` with the **sounding** pitch = written MIDI + ottava shift + transposition. The
  exporter writes `<Transpose><Chromatic>c</Chromatic><Octave>o</Octave>` (for −2: Chromatic 10,
  Octave −1) and GPIF `Midi` / `ConcertPitch` as sounding pitch while `TransposedPitch` stays the
  written pitch. With an ottava, `Midi`/`ConcertPitch` remain sounding; `TransposedPitch` is the
  printed note (model written MIDI, before ottava and transposition). When post-patching spelling,
  match source notes by `Midi − ottavaShift − transposition`; for transposing staves keep alphaTab's
  `ConcertPitch` (already sounding) and rewrite only `TransposedPitch`.
- **Lyrics**: `beat.lyrics` is an array of verse strings (all entries must be strings; an
  `undefined` crashes the exporter). `Gp7Exporter` writes per-beat `<Lyrics>` and a track-level
  `<Lyrics dispatched="true">` with one `<Line><Text><![CDATA[…]]></Text><Offset>N</Offset></Line>`
  per verse; the track-level lines are collected only from the track's **first staff**, start at
  the first bar containing lyric text (`Offset` is a 0-based bar index), and join successive
  syllables with a space (`+` escapes a literal space inside a later chunk). GP parses a space as a
  syllable separator, `+` as a space merge and `[...]` as comments. `pdf_gp_audit.py` compares the
  track-level lines and offsets.
- **RSE vs MIDI per track**: `applyGpRsePatch(xml, patch, trackConfigs)` patches only tracks whose
  `program` is 0 with the piano RSE sound/automation/AudioEngineState (`RSE`) and leaves other
  tracks on alphaTab's MIDI `<Sounds>` (`Track_<index>_Initial`, program N, automation
  `Midi/N;Track_<index>_Initial;Factory`, `AudioEngineState=MIDI`). All tracks lose alphaTab's
  stringed defaults (`AutoBrush`, `UseOneChannelPerString`) and receive `<MidiConnection>` channels
  from the part config (`primaryChannel`/`secondaryChannel`, default `2i`/`2i+1`). MasterTrack gets
  the RSE block if any piano track is patched. Non-piano tracks' GP 8 playback/soundbank selection
  has **not** been verified locally; check them in Guitar Pro before relying on the sound.
  `pdf_gp_audit.py` requires `RSE` for program-0 tracks and checks track names, transposition,
  MIDI program, and lyrics.

## Percussion (drum kit) tracks and percussion GPIF

Verified on a GP 8.1.2 file (user-added empty drum-kit track) with the alphaTab 1.9.0 model and
probe exports. A drum-kit track is one staff (`Staves/Staff` with the usual 6-zero `Tuning`) plus
`InstrumentSet/Type = drumKit`; its bars use `<Clef>Neutral</Clef>`.

- **Empty drum bars** are written by GP as `<Bar id="N"><Clef>Neutral</Clef><Voices>-1 -1 -1 -1</Voices></Bar>`
  (whole-bar rest, no Voice). alphaTab's loader backfills placeholder quarter-rest beats for bars
  without voices, so skip empty bars when diffing a loaded model event by event.
- **Articulation table**: `Track/InstrumentSet/Elements/Element/Articulations/Articulation` flattened
  in document order is the table alphaTab exposes as `track.percussionArticulations` (GP's default
  Drums kit has 95 entries). Each articulation has `Name`, `StaffLine`, `Noteheads`
  (default/half/whole), `InputMidiNumbers`, `OutputRSESound`, `OutputMidiNumber`.
- **A percussion `<Note>` picks its piece by 0-based index into that flattened list**:
  `<InstrumentArticulation>N</InstrumentArticulation>` (alphaTab parser sets
  `note.percussionArticulation = N`; `_attachNoteToBeat` looks up `track.percussionArticulations[N]`;
  `note.fret` becomes `NaN` on load). The index depends on the track's own InstrumentSet order —
  print the list from the file you are writing, never copy indices from another file.
- **GP default Drums kit StaffLine → piece** (StaffLine counts half-spaces from the top line = 0:
  0 Ride, 1 Tom Very High, 2 Tom High, 3 Snare, 4 Tom Medium, 5 Tom Low, 6 Tom Very Low,
  7 Kick Drum, 8 Acoustic Kick Drum; above the staff: −1 Hi-Hat closed / Hi-Hat open, −2 Crash High
  / Splash, −3 China). Noteheads: X for hi-hat / ride / crash-medium, CircleX for hi-hat open,
  HeavyX for crash high, black for snare / toms / kick.
- **Ghost note (parenthesised notehead)**: `<AntiAccent>normal</AntiAccent>` directly inside `<Note>`
  (alphaTab `note.isGhost`), e.g.
  `<Note id="5"><AntiAccent>normal</AntiAccent><InstrumentArticulation>0</InstrumentArticulation>…`.
- **Percussion note `<Properties>`** (what alphaTab's writer emits, read by its parser):
  `ConcertPitch` and `TransposedPitch` as `<Pitch><Step>C</Step><Accidental></Accidental><Octave>-1</Octave></Pitch>`,
  `String` (0-based 0..5 on the dummy 6-"string" staff), `Fret` = output MIDI, `Midi` = output MIDI.
  alphaTab's `Gp7Exporter` writes `<String>NaN</String>` for percussion notes whose `note.string`
  is unset (`M.PercussionArticulation` is not exported on the model); write an integer `String` when
  hand-editing GPIF.
- **Two voices per bar** (typical layout): `<Voices>v1 v2 -1 -1</Voices>`; v1 (cymbals, snare, toms)
  with `<TransposedPitchStemOrientation>Upward</TransposedPitchStemOrientation>`, v2 (kick) with
  `Downward`. Rests are beats with no `<Notes>` element. Whole-bar silence can stay `-1 -1 -1 -1`.
- **Rhythms are shared by all tracks** (`<Rhythms>` keyed by `<Rhythm id>`; `<NoteValue>` Whole /
  Half / Quarter / Eighth / 16th / 32nd + `<AugmentationDot count="1" />`). Beat `<Rhythm ref="N" />`;
  add a new `<Rhythm id="max+1">` when the table lacks a value (e.g. 32nd), and make sure every
  voice's beats sum to the bar (3840 ticks in 4/4).
- **Section order and text patching**: top-level GPIF sections come in the order
  `MasterBars, Bars, Voices, Beats, Notes, Rhythms, ScoreViews`. `<Bars>`, `<Voices>`, `<Beats>`,
  `<Notes>`, `<Rhythms>` also occur nested (MasterBar `<Bars>0 1 2</Bars>`, Bar `<Voices>…`,
  Voice `<Beats>…`, Beat `<Notes>…`), so `index('</Notes>')` finds the wrong element. Locate a
  section by the previous sibling's close tag (`</MasterBars>\s*<Bars>`, `</Bars>\s*<Voices>`,
  `</Voices>\s*<Beats>`, `</Beats>\s*<Notes>`, `</Notes>\s*<Rhythms>`) and append new
  `<Voice>/<Beat>/<Note>/<Rhythm>` (ids above the current max) before that section's closing tag.
  New rhythm (32nd) goes before `</Rhythms>`.
- **Prefer text-level GPIF patching over an alphaTab load → `Gp7Exporter` re-export** when editing
  an existing GP7/GP8 file: the round-trip dropped tie origins in a piano staff (3 `tie:start`
  marks lost) and rebuilds every object, whereas patching in place keeps GP's RSE/sound blocks,
  staff tunings, names, colours and layout untouched.
- **`gp_read` / IR does not model percussion**: `irFromGpif` indexes each MasterBar's `<Bars>` list
  by track index (a piano+drums file puts the drum bar at slot 2 while the drum track is track 1),
  so a drum track reads the piano's second staff as spurious pitched notes; `irFromAlphaTab` reads
  only `staves[0]` and falls into the pitched branch for drum notes. Neither `gp_read --json` nor
  `gp_verify --expect` validates percussion content — check the alphaTab model directly
  (`track.percussionArticulations`, `note.percussionArticulation`, `note.isGhost`, beat durations)
  or the GPIF text.

## GP8 container entries and BinaryStylesheet (track-name orientation)

- A GP8-saved container keeps `VERSION` = `7.0` and adds GP8-only entries on top of the GP7 layout:
  `Content/score.gpif`, `Content/BinaryStylesheet`, `Content/PartConfiguration`,
  `Content/LayoutConfiguration`, `Content/Preferences.json` (plain JSON: tonality, tempo tapper,
  view), `Content/Stylesheets/score.gpss` + `scoreview1..N.gpss`, `Content/ScoreViews/1..N.gpsv`,
  `VERSION`, `meta.json` (`{\n}\n`). alphaTab's `Gp7Exporter` writes the minimal GP7 layout
  (`VERSION`, `Content/`, `Content/BinaryStylesheet`, `PartConfiguration`, `LayoutConfiguration`,
  `score.gpif`); GP8 opens it and on save rewrites it into the enriched form. `LayoutConfiguration` /
  `PartConfiguration` are tiny opaque binaries (alphaTab writes 8 B / 20 B; a GP8 layout change such
  as showing several tracks together gives 14 B / 27 B) — keep the user's copies when repacking.
- `Content/Stylesheets/score.gpss` is GP8's own protobuf stylesheet copy (score.gpss observed as 75
  sequentially numbered top-level length-delimited fields, nested messages / floats, no key
  strings). alphaTab ignores it and there is no safe key-level edit. When a display setting is only
  changed in BinaryStylesheet and GP8 appears to use the old value, drop `Content/Stylesheets/`
  and `Content/ScoreViews/` from the zip so GP8 loads the GP7 way and falls back to BinaryStylesheet.
  (Fallback is the expected GP8 behavior; it cannot be proved without opening the file in GP8.)
- `Content/BinaryStylesheet` is a simple key/value store (GP6/7 and still written by GP8; alphaTab
  writes ~15 keys, a GP8 piano file had 654): 4-byte big-endian entry count, then per entry
  `keyLen (1 B) | key (UTF-8) | type (1 B) | value`; types `0` bool (1 B), `1` int32 BE, `2` float32
  BE, `3` string (2-byte BE length + UTF-8), `4/5` two-float point (8 B), `6` bounds (16 B), `7`
  RGBA (4 B). `toolkit/scripts/gp_binary_stylesheet.py <file.gp> --list [--filter S] | --get KEY | --set
  KEY=VALUE -o out.gp [--drop-gp8-stylesheets]` reads/patches it and repacks the container.
- **Track-name / short-name direction is defined only in BinaryStylesheet**, not in GPIF
  `<ShortName>` / `<Name>` (those hold the text). Two booleans:
  `System/horizontalTrackNameOnFirstSystem` and `System/horizontalTrackNameOnOtherSystems`.
  `false` → names are drawn vertically with `Global/Font/VerticalTrackName` (alphaTab defaults
  `firstSystemTrackNameOrientation = otherSystemsTrackNameOrientation = 1` = Vertical, and
  `Gp7Exporter` writes `false`); `true` → horizontal with `Global/Font/HorizontalTrackName`
  (alphaTab orientation `0`). Related keys: `System/shortTrackNameOnFirstSystem`,
  `System/shortTrackNameOnOtherSystems`, `System/showTrackNameOnFirstSystem`,
  `System/showTrackNameSingle`, `System/showTrackNameMulti`. Fix a vertical short name with
  `--set System/horizontalTrackNameOnFirstSystem=true --set System/horizontalTrackNameOnOtherSystems=true
  -o out.gp --drop-gp8-stylesheets`; in the alphaTab model the same switch is
  `score.stylesheet.firstSystemTrackNameOrientation = 0` / `otherSystemsTrackNameOrientation = 0`.
- **Bar numbers on every bar**: `System/barIndexDrawType` — `1` = number only at each system
  start (what `Gp7Exporter` writes), `0` = number above every bar (GP8's "number every bar";
  GP8 re-saves keep whichever the user chose). Not stored in GPIF, and alphaTab's SVG preview
  ignores it (it keeps drawing system-start numbers either way) — verify in GP8. For a faithful
  copy of a scrolling GP8 view that numbers every bar: `gp_binary_stylesheet.py out.gp --set
  System/barIndexDrawType=0 -o out.gp` (see `references/gp8-scroll-tab-video.md`).

## alphaTab model / exporter notes

- **Tempo text order**: a tempo automation's optional `<Text>` (tempo words) must come before
  `<Value>` and be a CDATA section, as in GP's own files
  (`<Visible>true</Visible><Text><![CDATA[Andante rusticana]]></Text><Value>75 2</Value>`);
  `Gp7Exporter` writes it after `<Value>` as a plain text node, and Guitar Pro then does not show
  the words (alphaTab's preview still does). `postProcessGpif` reorders and CDATA-wraps it;
  `selfcheck` asserts the form. (Tempo `<Value>` reference semantics: `notation-marks.md`, Tempo.)
- **Display transposition / ottava**: `Track/<Transpose><Octave>o</Octave><Chromatic>c>` maps to
  `staff.displayTranspositionPitch = o*12 + c` on import (alphaTab's alphaTex import defaults
  guitar programs 24–35 to −12, i.e. `<Octave>-1</Octave>`; a Bb clarinet track writes
  `Chromatic=10, Octave=-1`, so `-12 + 10 = -2`). `Gp7Exporter._writeTransposedPitch`
  uses `note.displayValueWithoutBend`, so ottava / clef-ottava / display transposition set in the
  model **before** export lands in `TransposedPitch`. If the GPIF text is patched after export
  (clef ottava, transpose octave), rewrite each note's `TransposedPitch` to match (e.g.
  ConcertPitch octave − 1); the display formula is in `notation-marks.md` (Ottava lines).
- The GPIF reader ignores `<TransposeAs>` / `<Sharps>` inside `<Key>`; it reads only
  `<AccidentalCount>` and `<Mode>`.
- **`gp_read` / `gp_verify` only look at a track's first staff** (`irFromAlphaTab` uses
  `tr.staves[0]`). For a 2-staff piano or multi-track file, second staves and other tracks are NOT
  covered by the round-trip event diff or the structural checks — verify them with the independent
  XML-level `pdf_gp_audit.py` (all model staves, tracks, transposition, lyrics, marks) or targeted
  assertions.
- **All-rest voices are dropped by the exporter.** `Gp7Exporter` writes a voice whose every beat is
  `isEmpty` as slot `-1` (`<Voices>-1 -1 -1 -1</Voices>`, GP's whole-bar-rest form); a bar left
  with no non-empty voice loses its voice and beats entirely. A single whole-bar rest is fine
  (`beat.isEmpty = true` → GP draws its own bar rest), but a written-out rest pattern (e.g. quarter
  rest + half rest + quarter rest) must be ordinary rest beats with no notes and `isEmpty` false,
  or the pattern disappears on export.
- **Loader re-links ties by string, not by pitch.** `ScoreLoader` follows `<Tie destination>` back
  through `Note.findTieOrigin` → `getNoteOnString`, so in a piano track (where every note also
  carries a GP String/Fret) tied chord notes can pick the wrong origin/fret after reload. The GPIF
  `<Tie origin="true" destination="false"/>` attributes the exporter writes are right — verify
  ties on the GPIF text, not on the reloaded alphaTab model. `Note.chain()` also copies the linked
  origin's `fret`/`octave`/`tone` onto the destination, so on TAB tracks a tie destination reloads
  with the origin's fret — right only when the origin is the adjacent note on the same string; a
  pedal note held over other notes or a chain through repeated chords reloads with the wrong fret
  even though the file is right. Compare destination frets only for adjacent ties; elsewhere check
  `<Tie>` attributes in the GPIF and the pre-export model.
- **Setting techniques on the exporter's model directly** (TAB / mixed tracks built without IR):
  `note.isTieDestination = true` (finish links the origin to the previous note on the same string),
  `note.isHammerPullOrigin = true` (destination = next note on the same string; the flag is cleared
  when there is none), `note.slideOutType = M.SlideOutType.Legato | OutDown | OutUp` (Legato links
  `slideTarget` to the next note on the same string → `Slide` Flags 2; OutDown → 4; OutUp → 8),
  `note.slideInType = M.SlideInType.IntoFromBelow | IntoFromAbove` (→ Flags 16 / 32; a note can
  carry an in part and an out part together — Flags add up, e.g. 18 = in-below + legato out),
  `note.vibrato = M.VibratoType.Slight`, `note.isPalmMute`, `note.isLetRing`, `note.isGhost = true`
  (`<AntiAccent>normal</AntiAccent>`), `note.isStaccato = true` (`<Accent>1</Accent>`, adds to the
  accent bits), bends via `addBendPoint` (see "Technique encodings" below) and
  `beat.isLegatoOrigin = true` for a slur chain (the exporter writes
  `<Legato origin="true" destination="false"/>`; the destination side comes from the previous
  beat, so consecutive beats give origin → both → destination). Beat-level:
  `beat.brushType = M.BrushType.ArpeggioDown | ArpeggioUp` (enum `ArpeggioUp = 3` = high-to-low
  roll, `ArpeggioDown = 4` = low-to-high roll; the printed upward-pointing arrow is the low-to-high
  roll → `ArpeggioDown`) with `beat.brushDuration` (alphaTab 960/quarter; the exporter writes the
  duration under the brush XProperty 687935489, so an arpeggio beat needs `postProcessGpif` to move
  it to GP's arpeggio ids and halve it — `techniques.md` → Arpeggio direction and duration scale),
  `beat.ottava = M.Ottavia._8va` (the default is `M.Ottavia.Regular = 2`, not 0 — compare against
  the enum, not truthiness) and `beat.graceType = M.GraceType.BeforeBeat` on the grace beat itself
  (`notation-marks.md`, Grace notes). **Percussion ties** need both ends set: on a drum note
  `note.isTieDestination = true` alone does not link the origin — set
  `origin.tieDestination = note; note.tieOrigin = origin; note.isTieDestination = true`; the
  exporter then writes the `<Tie origin/destination>` pair and a reload gives `note.tieOrigin`
  and `origin.tieDestination`. In the GPIF text HopoOrigin / HopoDestination / PalmMuted / Bended /
  Slide are `Property` elements, LetRing, Vibrato and AntiAccent are plain elements, ties are
  `<Tie origin="true" destination="false"/>`, and grace timing is
  `<GraceNotes>BeforeBeat|OnBeat</GraceNotes>` on the grace beat.
- **Loader facts used by verification** (alphaTab 1.9.0 `ScoreLoader`): a slide-in mark reloads as
  `note.slideInType` (`IntoFromBelow = 1`, `IntoFromAbove = 2`) with `slideOrigin = null`, while a
  legato slide destination has a truthy `slideOrigin` (`slideOutType = Legato = 2` on the origin;
  `OutUp = 3`, `OutDown = 4`); `beat.brushType` reloads as `ArpeggioDown = 4` / `ArpeggioUp = 3`;
  `beat.ottava` reloads as `M.Ottavia._8va = 1` (default `Regular = 2`); a grace beat is listed
  **before** its principal beat in `voice.beats` and reloads as `graceType` (`OnBeat = 1`,
  `BeforeBeat = 2`); a reloaded bend note exposes `bendType`, `isContinuedBend`, `hasBend` and
  `bendPoints` (offset 0–60, value in quarter tones); ghost, staccato, palm mute, let ring, vibrato
  and hammer/pull flags reload as `isGhost`, `isStaccato`, `isPalmMute`, `isLetRing`, `vibrato`,
  `isHammerPullOrigin` / `isHammerPullDestination`.
- **Track names.** `track.name` → `<Name>`, `track.shortName` → `<ShortName>` (both CDATA). GP
  prints the full name on the first system and the short name on later systems (alphaTab previews
  the short name beside later systems). Instrument sets also write `<Name>` elements, so anchor
  name checks on `<Track id="n"><Name>`.
- **Loader ignores GP's arpeggio duration.** It reads only the brush duration XProperty
  (687935489), not 687931393/687931394, so a reloaded arpeggio beat shows `brushDuration = 0`.
  The file is correct: assert the XProperties in the GPIF text.
- **Building a percussion track with the alphaTab object model.** Articulations come from
  `M.InstrumentArticulation.create(id, elementType, staffLine, outputMidi, noteHeadDefault, noteHeadHalf, noteHeadWhole)`
  (e.g. `create(38, 'Snare', 3, 57508, 57507, 57506)`, `create(42, 'Charley', -1, 57513, 57513, 57513)`);
  the exporter builds the `drumKit` `InstrumentSet` from the element names via `GpifSoundMapper`.
  Assign `track.percussionArticulations = [...]`, `staff.isPercussion = true`,
  `bar.clef = M.Clef.Neutral`; each note sets `note.percussionArticulation = index` (into that
  array) and `note.string = 1` (unset exports as `NaN`). `beat.preferredBeamDirection` 0/1 makes
  the exporter write `<TransposedPitchStemOrientation>Upward|Downward</...>` plus its
  `<UserTransposedPitchStemOrientation>` twin (needed for two-voice drum bars).
- alphaTab model API notes (`score.finish`, keySignature setter, `score.tempo`, non-stringed
  notes, `note.string` mapping, equal voice count) live in `techniques.md` → alphaTab model notes.
  What GP adds when it re-saves an alphaTab file is in `notation-marks.md`.

## Technique encodings that round-trip exactly (alphaTab 1.9.0 ↔ GP 8)

- **Bend types, scope and shapes** (GP units: 25 = quarter tone, 50 = half tone, 100 = whole tone;
  `(value@offset)` with offset in %). alphaTab `BendType`: `None=0, Custom=1, Bend=2, Release=3,
  BendRelease=4, Hold=5, Prebend=6, PrebendBend=7, PrebendRelease=8`; GP's bend palette names the
  same variants Bend, Release, Bend/Release, Hold, Prebend, Prebend/Bend, Prebend/Release.
  - **Scope rule — a tied continuation belongs to the previous bend.** `Note.finish()` sets
    `isContinuedBend = isTieDestination && tieOrigin.hasBend`, and a tied note with no bend type of
    its own is drawn as a continuation of the previous bend's curve: that bend's rise, hold or
    release stretches over the whole tied chain. To end a shape at a column, give that column its
    own bend points: a `Hold` at the peak stops a rise, a `Release` starts the fall, a `Hold` at 0
    closes the chain.
  - `Note.finish()` derives `bendType` from the points:
    - 2 points `(0, o) (30, d)`: `d > o` → `PrebendBend` when `o > 0 && !isContinuedBend`, else
      `Bend`; `d < o` → `Release` when `isContinuedBend`, else `PrebendRelease`; `d == o` →
      `Prebend` when `o > 0 && !isContinuedBend`, else `Hold`.
    - 3–4 points with a middle peak (`mid > destination`): `BendRelease`; otherwise `Bend` /
      `PrebendBend` / `Release` / `PrebendRelease` by origin, destination and `isContinuedBend`.
    - A plain rise collapses to `[origin, destination]`, so a 3-point rise exports its GPIF middle
      at the midpoint.
  - Canonical shapes (`note.addBendPoint(new M.BendPoint(offset, value))`, offset 0–60, value in
    quarter tones; `peak = GP value / 25`, so half tone 2, full tone 4, 1½ tones 6). GPIF values
    are what `Gp7Exporter` writes after `score.finish()` and reloads as the same type:

    | GP variant | alphaTab points | GPIF `<Bended>` | Notes |
    | --- | --- | --- | --- |
    | Bend (single-note rise) | `(0,0) (7.2, peak/2) (15, peak)` | origin `0@0`, middle `peak/2@12.5`, destination `peak@25` | collapses to 2 points; reloads `Bend` |
    | Hold at peak (tied continuation) | `(0,peak) (30,peak)` | origin `peak@0`, middle `peak@25`, destination `peak@50` | reloads `Hold`; put it on the tied column where the rise ends |
    | Release (tied continuation) | `(0,peak) (30,0)` | origin `peak@0`, middle `peak/2@25`, destination `0@50` | reloads `Release`; put it on the column where the fall starts |
    | Hold at 0 (closes a chain) | `(0,0) (30,0)` | origin `0@0`, middle `0@25`, destination `0@50` | reloads `Hold` (alphaTab); GP 8's display of a zero-value Hold is not exercised here |
    | BendRelease (single note, no tie) | `(0,0) (10.2,peak) (20.4,peak) (30,0)` | origin `0@0`, middle1 `peak@17`, middle2 `peak@34`, destination `0@50` | 4 points stay 4 points; reloads `BendRelease` |
    | Prebend / PrebendBend / PrebendRelease (standalone) | `(0,p) (30,p)` / `(0,p) (30,d>p)` / `(0,p) (30,0)` | from the 2-point rule above | not exercised in GP here |
  - **Tied chains keep every column.** A bend over a tied chain is written as separate tied notes,
    with bend points on the columns where the shape changes: an up-only bend over a tied
    continuation = `Bend` on the origin + `Hold` at peak on the next tied note (without that Hold
    the Bend would stretch to the chain end); an up-then-release bend with a trailing held column
    (the release destination, printed in parentheses) = `Bend` on the origin + `Release` on the
    next tied note + `Hold` at 0 on the closing tied note. Never merge the tied columns into one
    longer note.
- **Hammer-on / pull-off** (`hopo`): mark the origin note `"start"`, middle notes of a chain
  `"both"`, the final destination `"stop"`. (GPIF writes `HopoOrigin` on origins and
  `HopoDestination` on destinations; alphaTab emits `{h}` only on `start`/`both`.)
- **Tie**: origin `"start"`, middle `"both"`, last `"stop"`, same string+fret on every note.
- **Slides**: put `slideOut: "shift"` on the origin; the next note on the same string is the
  destination (plain note, no extra mark needed). `slideIn: "below"|"above"` goes on the
  destination note. Only meaningful between two fretted notes (`fret ≥ 1`) on the same string.
- **Natural harmonic**: note `{string, fret}` with `marks.harmonic = {type: "natural"}`; `Midi` is
  the fretted pitch (`tuning + fret`). Fret 12 sounds the same pitch as the fretted note, fret 7
  sounds an octave above it. `gp_read`/`gp_verify` round-trip it; alphaTex is `{nh}`.
- **Arpeggio / brush**: beat-level `arpeggio` + `arpDur` (GP 480-ticks-per-quarter scale) and
  `brush` + `brushDur` (alphaTab 960 scale); direction naming, duration scaling, XProperty ids and
  the exporter / `postProcessGpif` behaviour are in `techniques.md` → Arpeggio direction and
  duration scale.
- **Let ring / accent / vibrato / staccato / palm mute / tenuto** all round-trip as documented in
  `techniques.md`.

## Preview rendering

- `gp_verify --render out.svg` renders one (possibly partial) SVG via `renderSvg`.
- For multi-page previews listen to `ScoreRenderer.partialRenderFinished` (each event carries the
  SVG of one system), stack the partials into A4-proportioned pages and write one SVG per page
  (see the `gp_render_pages.mjs` pattern: insert `<style>text{font-family:Bravura;font-size:24px;stroke:none}</style>`
  into each page, wrap it in a white `<rect>` background).
- Rasterising the SVGs needs alphaTab's Bravura font, e.g.
  `resvg --use-font-file <alphaTab>/dist/font/Bravura.otf --background white -w 1100 in.svg out.png`.
- `gp_render_pages.mjs` calls `renderer.renderScore(score, [0])`, i.e. **track 0 only** — a drum /
  second track stays invisible in its output. For another track write a small probe with
  `renderer.renderScore(score, [trackIndex])` (partial SVG per `partialRenderFinished` event; each
  page is one wide system).
- `gp_render_pages.mjs` writes each partial render — one system — as its own page, so a page is a
  wide, short strip on an otherwise blank page; a mostly empty page is complete. For visual
  review crop each page PNG into left/right halves and upscale them so TAB digits, accidentals
  and tempo marks are legible at full width.
- alphaTab paints notes of non-first voices (voice index > 0) with `secondaryGlyphColor`
  (`rgba(0,0,0,0.39)`): a kick voice or lower piano voice looks grey in previews although GP draws
  it black. Not a file defect.

