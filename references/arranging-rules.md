# Arranging rules — making a score playable on guitar

Practical checklist for rewriting IR (Workflow E). Apply with judgment: keep the source's pitches,
rhythm and musical intent while making the part physically playable. **This file is for
arrangements only** (when the user asks to arrange/rewrite for guitar). A faithful transcription
keeps the source as it is — no added techniques; it only uses the position/chord-grip mapping
rules in `fretboard-fingering.md`.

Arranging is **not** an invitation to decorate. The default is a clean, playable transfer of the
source material: the only changes are the ones playability forces (string/fret positions, dropping
an accompaniment staff, octave shifts when the range does not fit). See "Default: keep the source"
and "Octave changes".

## Contents

- Ask first: instrument, tone and style
- Default: keep the source, no added flourishes
- Octave changes — range overflow only
- Range and tuning
- Left hand
- Right hand and texture
- Technique choices (only when asked to embellish)
- Mapping notes to string/fret (automatic check)
- Review loop
- Piano score → guitar arrangement (the working recipe)

## Ask first: instrument, tone and style

Before writing a single note, ask the user (or state the assumption explicitly if they cannot be
reached) which instrument / tone / playing style the arrangement is for. It decides `program`,
track name, and which technique vocabulary applies *if* the user asks for embellishment:

| Instrument (GM program) | Idiomatic techniques (only when asked) | Texture notes |
| --- | --- | --- |
| Acoustic steel (25) | fingerstyle let-ring arpeggios, rolled chords (`arpeggio`), brush strums (`brush`), natural harmonics, slides, light vibrato, sparse bends | open-string drones and 3–5 note chords; melody + bass + inner tone; `letRing` everywhere |
| Nylon classical (24) | as acoustic, softer: gentler bends (half-tone max), natural harmonics, slurs | same as acoustic |
| Electric clean (27) | expressive bends (half/full tone, with release on held notes), wide vibrato (sustain), slide-ins (`slideIn: "below"`), shift slides, legato hammer-on/pull-off runs, palm-muted bass notes (`palmMute`) instead of ringing bass, natural/artificial harmonics, rolled chords / brush ok | melody + bass + sparse inner voices; palm-muted low notes give groove; bends and vibrato carry expression |
| Electric overdriven (29) / distortion (30) | power chords (root+5th), palm-mute chugs, pinch harmonics, bends + vibrato, double-stop slides, legato runs | avoid >4–5 simultaneous notes and open-string droning (gain muddies); `letRing` sparingly; palm mute most rhythm notes |
| Bass (32–39) | single-note lines, slides, hammer-on/pull-off, dead notes | one note at a time; root-based |

The instrument table describes the vocabulary available on request; a clean electric arrangement
(`Electric Guitar (clean)`, program 27) is still a clean arrangement when the user asks for
electric without asking for techniques. Never assume "electric" means "add bends and vibrato".

## Default: keep the source, no added flourishes

- Preserve the source's pitches, rhythm, ties, slurs, dynamics, arpeggios and other marks it
  already has. Fit them onto strings/frets; do not rewrite the music.
- **Do not add techniques that are not in the source**: no bends, slides, hammer-on/pull-off,
  tapping, harmonics, vibrato, grace notes, accents, staccato, palm mute, let ring, brush,
  arpeggio, dead notes or extra dynamics "because a guitarist could play them".
- Pitch-changing techniques (bends, slides to another pitch, harmonics, whammy-bar effects) change
  the notes the listener hears — never add them unless the user specifically asks for them.
- Real published guitar scores use accents, harmonics and ornaments **very rarely**; a score
  sprinkled with accents/bends on ordinary notes looks artificial. If the user explicitly asks
  to embellish ("加点技法/花"), add a few carefully chosen marks per the technique list below and
  say which ones you added; otherwise add none.
- **Drop the accompaniment when the source is a piano score.** A typical piano score writes the
  melody on the upper staff and accompaniment (bass line, chords, broken chords, arpeggios) on the
  lower staff. For a guitar arrangement keep the upper staff and discard the lower staff; do not
  invent a replacement bass/chord accompaniment and do not add inner voices. Include lower-staff
  material only when the user asks for a full solo/complete arrangement (or the upper staff alone
  is clearly incomplete) — ask or state the assumption.
- **Think in guitar hand shapes first.** Read the source's register, range and phrases before
  writing any note; choose which material to keep and any forced octave shift, then place notes by
  the fingering rules (position-continuity DP in `fretboard-fingering.md`). A playable
  first-position shape beats a clever-looking texture.

## Octave changes — range overflow only

- **Never change pitch arbitrarily.** No transposition to another key, no rewritten intervals or
  chord substitutions, no octave shifts "to make it easier" or "to sound nicer".
- Octave shifts (±12) are allowed only when the source range does not fit the guitar:
  sounding range E2 (open 6th string) up to the neck's last fret (~D6 on a 22-fret, ~E6 on a
  24-fret guitar).
- **Whole first.** Pick the whole-piece octave shift (0, −12, +12 …) that brings the most notes
  inside the guitar range and apply it to every bar. Example: a piano upper staff with range
  D3–A6 on a 22-fret guitar → shift the whole piece −12 (D2–A5); only the lowest note remains out
  of range. Do not shift some sections up and others down for convenience or comfort.
- **Residual out-of-range notes.** If after the whole shift some notes still fall outside the
  range, take the melodically coherent portion around those notes — the phrase or contiguous
  phrase segment that sounds continuous (e.g. the pickup plus the descending line containing the
  offending note) — and shift that whole portion by an octave so it fits, keeping its internal
  contour intact. Prefer phrase boundaries where the register meets the neighbouring phrase, so
  the octave transfer does not jump mid-line; no isolated per-note octave jumps, and do not move
  in-range material outside that phrase.
- State the global shift and every local portion (bar ranges) in the report.

## Range and tuning

- Standard tuning sounding range: E2 (open 6th string) up to the neck's last fret — ~D6 on a
  22-fret guitar, ~E6 on a 24-fret one (most guitars have 21–22 frets; 24-fret necks exist on some
  rock/metal instruments). Notes below E2 need drop tuning / 7-string, an octave shift, or
  rewriting the bass line; notes above the neck are unplayable. Any octave shift follows
  "Octave changes — range overflow only" (whole piece first, then coherent phrase portions).
- Keep the given `tuning`; if a piece sits in D or drop-D, lower `tuning[0]` to 38 and keep the rest.
- `capo` raises every pitch; remember sounding MIDI = `tuning[nStrings - string] + fret + capo`.

## Left hand

- At most one note per string at a time; at most `tuning.length` sounding notes per beat.
- Chord span: frets within a 4–5 fret window for fretted chords; wider only when open strings fill
  the gap (`0` plus 5–7 is fine; `2` plus `9` is not).
- Prefer open-position and common shapes: E/A/D/G/C major & minor, power chords (root + fifth, root on
  string 6/5/4), barre shapes.
- Position continuity: keep consecutive notes within the same 4-fret hand position where possible;
  treat shifting > 5 frets between consecutive beats as a cost, and avoid it at fast tempi unless
  there is a rest or the shift happens during a sustained note.

## Right hand and texture

- Melody: strings 1–3, frets 0–15 preferred. Bass: strings 5–6. Inner voices: strings 3–4.
- Dense piano / organ / ensemble textures: keep the top melody, the bass root (on beat 1 and any
  harmonic change), and 1–3 chord tones; drop doubled octaves and ornament notes first. (This
  describes which source notes to keep when the user asks for a fuller texture — it is not a
  licence to compose new lines.)
- Arpeggiated accompaniment: spread chord tones across beats, bass first. Strummed chords:
  3–6 strings. Melodic runs, rolls, let ring etc.: only when the source has them or the user asks
  for embellishment (next section).

## Technique choices (only when asked to embellish)

Apply this section only when the user explicitly asks for added techniques/ornamentation; the
default arrangement adds none. When asked, keep it restrained:

- Bends fit strings 1–3 and frets 5–17 (thicker strings resist); full-tone bends are easier on the
  1st/2nd/3rd strings than the 6th. Release bends need a following tied beat with the release curve.
- Slides (`slideOut: "shift"` or `"legato"`) for shifts along one string by 1–5 frets.
- Palm mute for low riff notes; let ring for open/arpeggiated passages; natural harmonics at frets
  12/7/5/4/9 on open strings; artificial harmonics with `fret: 12` on fretted notes.
- Vibrato on sustained melody notes; grace notes sparingly before important melody notes; accents
  only on a handful of phrase peaks or rolled chords, never on ordinary notes.
- Dead notes replace unpitched percussive events; do not try to pitch them.
- Mark `hopo` (`start`/`both` on origin notes) only for short adjacent-note legato figures that
  sound right when asked for; ordinary melody steps stay plain notes.

## Mapping notes to string/fret (automatic check)

For every note verify `midi == tuning[nStrings - string] + fret + capo` (add `capo`). The general
placement rules — fret limits, shape-first fingering, open strings, span and position limits — are
defined in `fretboard-fingering.md`; the recipe below extends them for a whole score:

- **Natural first-position layout for the melody**: pitches ≥ E4 on strings 1–2 (string 1 up to
  ~fret 14, string 2 for high passages to avoid jumping), C4–D#4 on string 2, G3–B3 on string 3,
  D3–F#3 on string 4. Do not let the DP put ordinary melody notes on string 3 in the middle of a
  high passage (string-crossing bridges feel wrong).
- **Bass / inner voices**: open strings first (a bass D3 belongs on the open 4th string, G3 on the
  open 3rd string, A2/E2 on open 5th/6th — never move a bass note to fret 5–10 on string 5/6 just
  to reduce a jump); then low frets; strings 4–6 for bass, 2–4 for inner voices.
- **Position anchor = the highest fretted note of the beat** (not the average). An open-string-only
  beat has *no* position (the hand is free; discount the next transition). Average/mean positions
  reward creeping bass notes up the neck — a classic source of "weird" fingerings.
- **Fretted span**: the general limit (`fretboard-fingering.md`: ≤ 4, 5 only for rolled/arpeggiated
  chords or a bass note without another placement, e.g. G2 under C5) applies per beat. Penalise span
  5 heavily so compact shapes such as an octave barre (string 6 + string 1 at the same fret) win
  over a 5-fret stretch.
- Prefer same-position shapes: chord frets within 1–3 of each other, open strings filling gaps.
- Bends/vibrato (when requested) need fretted notes: never put them on open-string pitches
  (E2 A2 D3 G3 B3 E4) — forcing those onto higher strings makes the whole bar jump up the neck.

## Review loop

1. Rewrite the IR bars.
2. `gp_compile` must report `PASS` (this also proves midi/string/fret consistency and bar lengths).
3. Render and read the pages: `node toolkit/scripts/gp_render.mjs out.gp -o preview --dpi 150` (or
   `gp_verify --render preview.svg` for a quick single SVG) — check string jumps, chord shapes, frets
   above the preview threshold (`fretboard-fingering.md` → Checking a fingering), and accidental
   (out-of-scale) notes.
4. Summarize for the user what was simplified or transposed (global octave shift and local
   phrase shifts, dropped staves/voices, any requested techniques) so the arrangement decisions
   are transparent.

## Piano score → guitar arrangement (the working recipe)

Practical rules derived from arranging a pop piano score whose upper staff carries the melody and
whose lower staff is accompaniment:

1. **Drop the lower (accompaniment) staff by default.** Keep the upper staff's notes, rhythms,
   ties, arpeggios and dynamics as written; no added bass, inner voices or fills. If the user
   wants a complete solo arrangement, include accompaniment only as asked.
2. **Register follows "Octave changes — range overflow only".** Whole-piece octave shift first
   (e.g. −12 when the source tops out above the guitar's last fret), then shift only the
   melodically coherent phrase around residual out-of-range notes, keeping the contour intact and
   the joins smooth. Example: range D3–A6 on a 22-fret guitar → all bars −12, except the phrase
   containing the residual low note, which stays at source pitch and meets its −12 neighbours at
   shared pitches. State the shifts in the report.
3. **Candidates and hard limits per beat** (a small Viterbi / DP over candidate fingerings works
   well):
   - one note per string; simultaneous notes sorted by pitch must use increasing string numbers
     (higher pitch → lower string number);
   - span of the *fretted* notes (fret ≥ 1) ≤ 4 frets (5 only for arpeggiated chords of 3+ notes);
     open strings need no finger and are exempt;
   - roles: melody strings 1–3 (string 4 only for melody below G3), bass strings 4–6, inner voices
     strings 3–4;
   - cost: prefer open strings and low frets, penalise frets above 15 and position jumps between
     beats, anchor the position at the highest fretted note of the beat, and carry the previous
     position across bars; a tie pair must keep the same string/fret;
   - keep the DP deterministic and rebuild the whole file from a generator script after each rule
     change rather than hand-editing notes.
4. **Texture is the source's, not invented.** Do not add inner voices, bass notes, harmonic fills
   or doubled octaves that are not in the kept staff. If the user later asks for a fuller solo
   texture, add sparse chord tones deliberately and report them.
5. **No default embellishment.** No `letRing` spread over everything, no harmonics at phrase ends,
   no bends/slides/vibrato/accents/grace notes unless the source has them or the user asks for
   ornamentation (then use "Technique choices" with restraint).
6. **Ties** across beat splits keep the same string/fret; the melody split into tied beats must
   reproduce the source's sustained notes.
7. After compiling/rendering: read every preview page and check the TAB numbers against the
   intended voicings, especially high-position passages (frets ≥ 10) and rolled chords.
8. **From a `guitar-pro-pdf-score/1` model (PDF-derived piano score).** Write a generator script
   that reads the audited model and writes a `guitar-pro-ir/1`: keep the upper-staff events
   (notes, rests, dots, tuplets, grace beats as `grace: "beforeBeat"` sixteenths, tie
   start/stop, arpeggios as `arpeggio: "down"` (IR naming: low-to-high roll, the printed up
   arrow) with `arpDur = max(30, min(240, ticks / 8))` on the 960/quarter tick scale (cap: an
   eighth note)), map every
   pitch through the fingering table and assert
   `tuning + fret == midi` before writing the IR. The IR has one global tempo: carry the model's
   tempo list in a side field and, after `alphaTexFromIr` → `importAlphaTex` → `patchScoreModel`,
   clear the master bars' `tempoAutomations` and push one
   `Automation.buildTempoAutomation(false, ratio, bpm, 2)` per printed mark; prefix the alphaTex
   bar lines whose meter differs from the previous bar with `\ts N D ` (`techniques.md`, alphaTab
   model notes). Export, run `postProcessGpif`, verify with `gp_verify --expect` (the IR diff
   covers the single guitar track) and read the rendered pages; `pdf_gp_audit` checks the
   model-built piano file, not the arrangement.
