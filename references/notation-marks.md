# Notation marks in GPIF (Guitar Pro 8) and how to produce them

How every expressive / structural mark is stored in a GPIF file and how to set it with the
alphaTab 1.9.0 model (the object model used by `Gp7Exporter`). XML samples are copied from a
**Guitar Pro 8.1.3 file that GP itself re-saved** (so they are GP's own spelling), except where
marked "alphaTab". Things marked *(not exercised in GP)* were derived from the alphaTab source
and the exporter output only.

Notation is a 2-staff piano track unless noted; the same `<Beat>` / `<Note>` rules apply to
guitar tracks.

## Quick index

| Mark | GPIF location | alphaTab API |
| --- | --- | --- |
| Dynamic `p…fff`, `fp` | `<Beat><Dynamic>P</Dynamic>` | `beat.dynamics = M.DynamicValue.P` (default `MF`) |
| Accent (normal / heavy / tenuto) | `<Note><Accent>` bit 8 / 4 / 16 | `note.accentuated = M.AccentuationType.Normal/Heavy/Tenuto` |
| Staccato | `<Note><Accent>` bit 1 (adds to accent bits) | `note.isStaccato = true` |
| Hairpin (cresc / decresc) | `<Beat><Hairpin>Crescendo|Decrescendo</Hairpin>` on every beat of the span | `beat.crescendo = M.CrescendoType.Crescendo/Decrescendo` |
| 8va / 8vb / 15ma / 15mb line | `<Beat><Ottavia>8va|8vb|15ma|15mb</Ottavia>` on every beat of the span | `beat.ottava = M.Ottavia._8va` (`_15ma=0,_8va=1,Regular=2,_8vb=3,_15mb=4`) |
| Octave clef (“8” on the clef) | `<Bar><Clef>G2</Clef><Ottavia>8va</Ottavia></Bar>` | `bar.clefOttava = M.Ottavia._8va` |
| Fermata | `<MasterBar>…<Fermatas><Fermata><Type>Medium</Type><Offset>9/2</Offset><Length>0.5</Length></Fermata></Fermatas>…</MasterBar>` | `masterBar.addFermata(offsetTicks, f)` with `f.type=1 (Medium), f.length=0.5` |
| Sustain pedal | Track `<Automations><Automation><Type>SustainPedal</Type>…<Value>0 1</Value></Automation>` (down) / `0 3` (up) | `bar.sustainPedals.push(marker)` (`pedalType 0=Down, 2=Up`) |
| Tempo / tempo change | `<MasterTrack><Automations><Automation><Type>Tempo</Type>…<Value>68 3</Value>` | `mb.tempoAutomations.push(M.Automation.buildTempoAutomation(false, 0, value, ref))` |
| Clef change | `<Bar><Clef>F4</Clef>…` | `bar.clef = M.Clef.F4` (per bar) |
| Key change | `<MasterBar><Key><AccidentalCount>-5</AccidentalCount><Mode>Major</Mode><TransposeAs>Flats</TransposeAs></Key>` | `bar.keySignature = M.KeySignature.Db` (set after bars exist) |
| Tie | `<Note><Tie origin="true|false" destination="true|false"/>` | `note.tieDestination / isTieDestination / tieOrigin` |
| Dotted whole in 12/8 | `<Rhythm><NoteValue>Whole</NoteValue><AugmentationDot count="1"/></Rhythm>` | `beat.duration = Whole; beat.dots = 1` (5760 ticks) |

## Dynamics

```xml
<Beat id="0">
  <Dynamic>P</Dynamic>
  <Rhythm ref="0" />
  <TransposedPitchStemOrientation>Upward</TransposedPitchStemOrientation>
  <ConcertPitchStemOrientation>Undefined</ConcertPitchStemOrientation>
  <Notes>0</Notes>
  …
</Beat>
```

- Text = alphaTab `DynamicValue` enum name: `PPP PP P MP MF F FF FFF … FP` (`fp` = `FP`, the
  `DynamicValue` value 17). alphaTab defaults every beat to `MF`.
- **A dynamic is a per-beat property and stays in force until the next one.** In GP the printed
  `p` at bar 1 means “play p from here on”, not “only this note”: write the value on **every**
  beat from the mark onwards (both staves, across barlines) until the next dynamic mark,
  otherwise GP shows/plays `mf` on the very next beat. GP displays a dynamic glyph where the
  value changes (a re-printed same-value mark in the source does not show again).
- **Per staff**: GP renders a dynamic on every staff whose beats carry the value. Put the
  values only on the staff where the source prints the mark (a piano `p` printed once for the
  upper staff → set only the treble-staff beats; leave the lower staff at the `MF` default so
  no extra dynamic appears there).
- **`FP` does not survive Guitar Pro 8.1.2**: alphaTab accepts `DynamicValue.FP` / GPIF
  `<Dynamic>FP</Dynamic>`, but when GP opened such a file and re-saved it, all `FP` beats came back
  as `MF` (58 beats in one score). Do not rely on `fp` round-tripping through GP; verify in GP and
  tell the user if the source needs an `fp` (alternatives: an `f` with an accent, or a short
  `f`→`p` hairpin — decide together with the user).
- GP draws the dynamic under the staff of the beat it is attached to (attach to the upper
  staff for piano unless the source clearly places it with the lower staff).

## Accents and staccato

```xml
<Note id="0"><Accent>8</Accent><InstrumentArticulation>0</InstrumentArticulation>…</Note>   <!-- normal accent -->
<Note id="74"><Accent>1</Accent>…</Note>                                                <!-- staccato -->
```

`<Accent>` is a bitmask: `1` = staccato, `4` = heavy accent, `8` = normal accent (`>`),
`16` = tenuto. Combinations add up (e.g. `9` = staccato + normal accent). alphaTab builds the
same mask from `note.isStaccato` and `note.accentuated` (1 Normal, 2 Heavy, 3 Tenuto) and
parses it back the same way.

**Staccato vs augmentation dot are different glyphs**: in printed scores the augmentation dot is
to the **right** of the notehead, the staccato dot is **above or below** the notehead. Do not
confuse them when transcribing (see `pdf-transcription.md` for the geometric classification).

## Hairpins (crescendo / decrescendo)

```xml
<Beat id="188"><Dynamic>P</Dynamic><Rhythm ref="6" />
  <TransposedPitchStemOrientation>Downward</TransposedPitchStemOrientation>
  <ConcertPitchStemOrientation>Undefined</ConcertPitchStemOrientation>
  <Hairpin>Crescendo</Hairpin><Notes>69 3 70</Notes>…</Beat>
```

- `<Hairpin>` is `Crescendo` or `Decrescendo`; put it on **every beat that the hairpin covers**
  (alphaTab's renderer expands one glyph across consecutive beats with the same value:
  `crescendoEffectInfo.canExpand = from.crescendo === to.crescendo`). Leaving the value at 0 on
  the following beats ends the hairpin.
- Attach to the beats of the staff nearest to where the source draws the wedge.

## Ottava lines (8va / 8vb / 15ma / 15mb) and octave clefs

Beat-level ottava (a dashed 8va line, GP's “8va” palette icon):

```xml
<Beat id="0"><Dynamic>P</Dynamic><Rhythm ref="0" />
  <TransposedPitchStemOrientation>Upward</TransposedPitchStemOrientation>
  <ConcertPitchStemOrientation>Undefined</ConcertPitchStemOrientation>
  <Ottavia>8va</Ottavia><Notes>0</Notes>…</Beat>
```

- Text: `8va`, `8vb`, `15ma`, `15mb`; omit / `Regular` = none. Put it on every beat inside the
  bracketed span (like Hairpin). alphaTab: `beat.ottava = M.Ottavia._8va` etc.

**Pitch semantics** (alphaTab `displayValueWithoutBend`, `beat.ottava` / `bar.clefOttava`):

```
displayed pitch = realValue − shift(beat.ottava) − shift(bar.clefOttava) − staff.displayTranspositionPitch
shift(8va)=12  shift(15ma)=24  shift(8vb)=−12  shift(15mb)=−24   (display is LOWER for 8va)
```

Playback and the stored `Midi`/`ConcertPitch` use `realValue` (the **sounding** pitch). So for a
passage printed under an 8va line: write the notes at sounding pitch (printed + 12) and set
`beat.ottava = 8va`; the notation then displays the printed (lower) pitch and playback sounds
the octave above. `note.octave/tone` (the alphaTab model) and GPIF `ConcertPitch` are the
sounding pitch; GPIF `TransposedPitch` is the displayed (printed) pitch.

**Octave clef** (the little “8” printed on the clef itself, e.g. a guitar folio using a treble
clef with 8 above): a `<Bar>`-level element, not beat level —

```xml
<Bar id="0"><Voices>0 -1 -1 -1</Voices><Clef>G2</Clef><Ottavia>8va</Ottavia></Bar>
```

(alphaTab writes Bar children as `Voices, Clef, Ottavia`; GP's own Bar order is `Clef, [Ottavia],
Voices` — alphaTab's parser is name-based. GP's tolerance for the alphaTab order is
*(not exercised in GP)*.)

To reproduce a “treble 8va clef” guitar score exactly (written pitch displayed, sounding =
written + 12):

1. Put the notes at **sounding** pitch in the tab (string/fret computed from written + 12; may
   need `FretCount` > 24 — patch `<FretCount><Number>30</Number></FretCount>` after export,
   alphaTab clamps fret count to 24).
2. Track `<Transpose><Chromatic>0</Chromatic><Octave>0</Octave></Transpose>`: this sets
   `displayTranspositionPitch = 0` (alphaTab's alphaTex import defaults guitar programs to
   −12, i.e. GP's `<Octave>-1</Octave>`).
3. Every bar gets `<Clef>G2</Clef><Ottavia>8va</Ottavia>` (`bar.clefOttava = _8va`).
4. Then `displayed = sounding − 12 − 0 = written` and playback = `sounding`. Because the GPIF
   was patched after export, also rewrite each note's `TransposedPitch` = `ConcertPitch` one
   octave lower (both carry the same `<Step>`/`<Accidental>`, `<Octave>` − 1).

## Fermata

GP's own (inside `<MasterBar>`, placed after `<Time>` and before `<Bars>`):

```xml
<MasterBar><Key>…</Key><Time>12/8</Time>
  <Fermatas><Fermata><Type>Medium</Type><Offset>9/2</Offset><Length>0.5</Length></Fermata></Fermatas>
  <Bars>30 31</Bars></MasterBar>
```

- `Type`: `Short` / `Medium` / `Long` (alphaTab `Fermata.type` 0/1/2; GP's default arch = Medium).
- `Length`: 0.5 for the normal fermata.
- `Offset`: position inside the bar as a fraction **in quarter notes**:
  `offsetTicks = numerator / denominator × 960` (4/4 = 3840 ticks). `9/2` = 4.5 quarters = 4320
  ticks = the 10th eighth of a 12/8 bar. alphaTab's `masterBar.addFermata(offsetTicks, fermata)`
  writes it back as `<Type>…</Type><Length>…</Length><Offset>a/b</Offset>` (order differs from
  GP's own save; alphaTab's reader is name-based, GP's tolerance *(not exercised in GP)*).
- A fermata is keyed by (bar, offset) — both staves can share one fermata entry at the same
  offset; dedupe when both staves print one.

## Sustain pedal

Stored as **track-level automations**, raised per bar index and `Position` ratio 0..1 inside
that bar (not on the beat):

```xml
<Automations>
  <Automation><Type>Sound</Type>…<Value><![CDATA[Orchestra/Keyboard/Acoustic Piano;Track_0_Initial;Factory]]></Value></Automation>
  <Automation><Type>SustainPedal</Type><Linear>false</Linear><Bar>0</Bar><Position>0</Position><Visible>true</Visible><Value>0 1</Value></Automation>
  <Automation><Type>SustainPedal</Type><Linear>false</Linear><Bar>1</Bar><Position>0</Position><Visible>true</Visible><Value>0 3</Value></Automation>
</Automations>
```

- `Value` `0 1` = pedal **down**, `0 3` = pedal **up**; `<Bar>` is the 0-based master bar index,
  `<Position>` the beat position as a ratio of the bar (beat tick / bar ticks, `0` = bar start,
  `0.5` = beat 3 in 4/4, `~0.999` = bar end). Never derive it from the bar's x width: engraved
  spacing is uneven, so a width proportion starts the pedal mid-beat.
- alphaTab model: `bar.sustainPedals` — array of `SustainPedalMarker { ratioPosition, pedalType }`
  (`SustainPedalMarkerType.Down=0, Hold=1, Up=2`). The exporter writes every non-Hold marker of
  every staff's bars: **push markers onto the bars of one staff only** (e.g. the lower staff)
  or you get duplicates. The reader auto-inserts `Hold` markers for bars inside a pedal span;
  the writer ignores them.
- **One marker per position**: Guitar Pro keeps a single pedal automation per position, so two
  markers sharing a ratio collapse — the later re-press is lost and the rest of the bar plays
  without pedal. A printed pedal **change** (`Ped. ─┐ Ped. ─┐` with the release hook touching the
  next `Ped.`) is a release plus an immediate re-press on the same beat. Guitar Pro has no such
  state on one beat; every note between the first press and the last release stays framed by the
  pedal, so merge the touching spans into one continuous Down → Up covering the whole range.
  When markers with different positions are built, `up` is emitted before `down` on a ratio tie
  (alphaTab `finish()` turns a later `Down` on the same ratio into nothing).
- In a printed score the `Ped.` text gives the Down position (coverage starts at the first beat
  whose leftmost note starts at/right of the text) and the line's end hook gives the Up position
  (the start of the next beat after the last note under the line, or `~0.999` at a bar end);
  unlike the text, the printed glyph x of the start is not the ratio itself — map both x positions
  to beat ticks with the notehead anchors of the bar's staves.
- **Pedal held across bars / lines**: a release marker is the end of the pedal — write Down in the
  bar of the press and Up in the bar of the release (e.g. Down `0` in bar 3, Up `0.999` in bar 4
  for one pedal spanning two bars); the reader fills the bars in between with Hold markers. A
  printed `(Ped.)` in parentheses at the start of a line means the pedal from the previous line
  is still held; it is not a new press.
- **Whole-bar pedals**: GP draws the pedal line from the Down marker position, so a source that
  prints one `Ped. ───┐` per bar covering the whole bar must be written as Down at ratio `0`
  and Up at `~0.999` for each covered bar. The `Ped.` word sits right of the clef/key/time
  margin (≈ 0.1–0.4 of the bar width); use the mapped beat position, not the raw x offset.

## Tempo and tempo changes

`<MasterTrack><Automations>`:

```xml
<Automation><Type>Tempo</Type><Linear>false</Linear><Bar>0</Bar><Position>0</Position><Visible>true</Visible><Value>68 3</Value></Automation>
<Automation><Type>Tempo</Type>…<Bar>16</Bar><Position>0</Position>…<Value>88 2</Value></Automation>
```

`<Value>N R</Value>`: N = beats per minute **of the note value R**; R is an index into alphaTab's
`references = [1, .5, 1, 1.5, 2, 3]` (entries 1..5): `1→1/2 (eighth), 2→1 (quarter), 3→3/2
(dotted quarter), 4→2 (half), 5→3 (dotted half)`; the parsed tempo value is
`N × references[R]` in quarter-notes per minute (`GpifParser._parseAutomations` →
`Automation.buildTempoAutomation`). So `68 3` = **♩. = 68** (= 102 quarter bpm), `88 2` = **♩ = 88**.

alphaTab: `M.Automation.buildTempoAutomation(false, ratioPosition, value, reference)` where
`reference 2` = quarter, `3` = dotted quarter, and `automation.value = value × references[ref]`
(so for ♩. = 68 pass `value = 102, reference = 2`, or `68, 3`). **But `Gp7Exporter` always writes
`<Value>${automation.value|0} 2</Value>`** — the reference index is not exported. To get GP's
`<Value>68 3</Value>` either post-process the GPIF string (`<Bar>0</Bar><Position>0</Position>
<Visible>true</Visible><Value>102 2</Value>` → `…<Value>68 3</Value>`) or verify the result in GP.
Tempo automations live on the MasterBar where the change starts; `Position` is the ratio in bar.

Tempo words (`Andante`, `Allegretto` …) are an optional `<Text>` in the same tempo `<Automation>`.
Guitar Pro reads automation fields **in order** and expects GP's own serialization:
`<Visible>true</Visible><Text><![CDATA[…]></Text><Value>…</Value>`. alphaTab's `Gp7Exporter`
emits `<Text>` after `<Value>` as a plain text node — the words never show in Guitar Pro even
though alphaTab's preview renders them. `postProcessGpif` moves `<Text>` before `<Value>` and
rewrites it as a CDATA section; read the words from the model's `tempo[].text` and set
`automation.text` on the built tempo automation. (An order-only fix without CDATA still did not
display in GP; the CDATA form matches a GP-saved file byte for byte.)

## Clef changes and key / time changes

- `<Bar><Clef>G2|F4|C3|C4|…</Clef>` — GPIF clef per staff per bar. Maps to alphaTab
  `M.Clef.G2 / F4 / …` (`bar.clef`). There is no “courtesy clef” element: a clef glyph printed at
  the end of bar N (before the barline) in a PDF applies to bar N+1 → set `bar.clef` on bar N+1.
- Key: only in `<MasterBar><Key>` (applies to all staves). alphaTab setter:
  `bar.keySignature = M.KeySignature.Db` on the bar *after* the bars exist (it delegates to the
  track bars; the MasterBar alone has no setter before it is linked). GP spells with
  `<TransposeAs>Flats|Sharps</TransposeAs>` — see `gpif-quirks.md`.
- Time: `<MasterBar><Time>12/8</Time>`; alphaTab `mb.timeSignatureNumerator/Denominator`.
  Changing the meter changes the bar capacity: quarter 960 ticks → 12/8 = 5760, 4/4 = 3840.

## Guitar Pro 8 GUI reference (observed on a live Windows GP 8.1.x session)

Menus are localised (Chinese UI): 文件 编辑 音轨 小节 音符 音效 区域注释 工具 音乐 预览 视窗 帮助.

- **Palette (left “面板”, tabs 1–4)**: rows of clickable marks applied to the selected beat(s):
  key/time signature, clefs, `8va 8vb 15ma 15mb`, note values, dots/tuplets, accidentals,
  dynamics `ppp pp p mp mf f ff fff`, hairpins `<` `>`, grace notes, ornaments (`tr`, *let ring*,
  rasgueado, P.M.), dead note `X`, harmonics, bends/slides, technique letters, pedal `Ped.`,
  text/annotation tools.
- **音符 (Note) menu**: 插入一拍 `Ins`, 删除这些拍 `Shift+Del`, 复制这些拍到小节末 `C`,
  音长 ▸, 力度 ▸ (dynamics submenu), 幽灵音 `O`, 重音 (accent), 音符力度, 断音 `!` (staccato),
  特断音, 延音, 连音 `L`, 连拍 `Shift+L`, 休止符 `R`, 延音… `F`, 临时符号 ▸ (accidentals),
  降低/升高半音 `Alt+Shift+Down/Up`, 降低/升高一个八度 `Alt+Shift+PgDown/PgUp`,
  左手/右手语法…, 琴弦编号, 下移/上移一弦 `Alt+Down/Up`, 弹片下拨 `Shift+D`, 弹片上拨 `Shift+U`, 和弦… `A`.
- **音效 (Effects) menu**: 装饰音, 颤音, 点缀音, 震音, 持续发声, **延音踏板 `Shift+H`**,
  连奏, Hammer On / Pull Off `H`, 左手点弦 `(`, 右手点弦 `)`, 贝斯拍弹 `$`, 贝斯勾弹 `Ctrl+$`,
  贝斯闷拍, 闷音 `X`, 右手掌闷音 `P`, 右手掌闷音节奏 `Shift+P`, 刮弦, 推弦 `B`, 滑弦,
  摇杆 `Shift+W`, 颤音, 大幅度颤音/摇杆, 自然泛音 `Y`, 人工泛音 `Ctrl+Alt+Y`,
  下扫 `Ctrl+D`, 上扫 `Ctrl+U`.
- **Entering notes on the tab**: a click lands on the nearest *string row* (tab lines are
  ~9–10 px apart at 121 % zoom); the yellow selection box marks the current beat/string, and a
  typed digit shows in the box as a pending value (commit with Enter). Clicking in the gap between
  the notation and the tab can leave the cursor on an unintended string — click a tab line.
- **保存**: `Ctrl+S` overwrites the open `.gp` in place (GP rewrites the GPIF: pools identical
  beats/notes/rhythms, adds `TransposedPitchStemOrientation` and beat `Properties`).

## What GP adds on its own when it re-saves an alphaTab file

- `Beat`: `<TransposedPitchStemOrientation>Upward|Downward</TransposedPitchStemOrientation>`
  after `<Rhythm>`, plus `<Properties><Property name="PrimaryPickupVolume"><Float>0.5</Float>` /
  `PrimaryPickupTone` (0.5) — alphaTab doesn't write them.
- `Note` (non-stringed): GP adds `<Property name="String">` and
  `<Property name="Fret"><Fret>-2147483648</Fret></Property>` (INT_MIN = “no fret”) when the file's
  note had none, and drops `Octave`/`Tone`. It does **not** compute the fret position — a piano
  note left with `Fret = -2147483648` is silent in MIDI mode (see `gpif-quirks.md`).
- `MasterBar`: `<Fermatas>` before `<Bars>`; `Bar`: `<Clef>` before `<Voices>`.
- Identical beats/notes/rhythms/voices are **pooled**: e.g. `<Voice><Beats>0 1 0 2</Beats>` —
  don't diff GP-saved files by id.
