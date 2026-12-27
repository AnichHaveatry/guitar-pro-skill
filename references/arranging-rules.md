# Arranging rules — making a score playable on guitar

Practical checklist for rewriting IR (Workflow E). Apply with judgment: keep the musical intent
(melody, bass line, harmony, rhythm) while making the part physically playable. **This file is for
arrangements only** (when the user asks to arrange/rewrite for guitar): it allows adding guitar
techniques and changing octaves/voices. A faithful transcription keeps the source as it is — no
added techniques; it only uses the position/chord-grip mapping rules in `fretboard-fingering.md`.

## Contents

- Ask first: instrument, tone and style
- Range and tuning
- Left hand
- Right hand and texture
- Technique choices
- Mapping notes to string/fret (automatic check)
- Review loop
- Solo fingerstyle arrangement of a piano score (melody + accompaniment in one guitar part)

## Ask first: instrument, tone and style

Before writing a single note, ask the user (or state the assumption explicitly if they cannot be
reached) which instrument / tone / playing style the arrangement is for. The technique vocabulary
and the texture differ a lot:

| Instrument (GM program) | Idiomatic techniques | Texture notes |
| --- | --- | --- |
| Acoustic steel (25) | fingerstyle let-ring arpeggios, rolled chords (`arpeggio`), brush strums (`brush`), natural harmonics, slides, light vibrato, sparse bends | open-string drones and 3–5 note chords; melody + bass + inner tone; `letRing` everywhere |
| Nylon classical (24) | as acoustic, softer: gentler bends (half-tone max), natural harmonics, slurs | same as acoustic |
| Electric clean (27) | expressive bends (half/full tone, with release on held notes), wide vibrato (sustain), slide-ins (`slideIn: "below"`), shift slides, legato hammer-on/pull-off runs, palm-muted bass notes (`palmMute`) instead of ringing bass, natural/artificial harmonics, rolled chords / brush ok | melody + bass + sparse inner voices; palm-muted low notes give groove; bends and vibrato carry expression |
| Electric overdriven (29) / distortion (30) | power chords (root+5th), palm-mute chugs, pinch harmonics, bends + vibrato, double-stop slides, legato runs | avoid >4–5 simultaneous notes and open-string droning (gain muddies); `letRing` sparingly; palm mute most rhythm notes |
| Bass (32–39) | single-note lines, slides, hammer-on/pull-off, dead notes | one note at a time; root-based |

So: an arrangement with many `letRing` open-string arpeggios, rolled chords and natural harmonics is
an *acoustic* arrangement; for an electric player rework the technique layer (bends/vibrato/slides/
palm-muted bass/legato) and set `program`/track name accordingly (27 `Electric Guitar (clean)` etc.).

## Range and tuning

- Standard tuning sounding range: E2 (open 6th string) up to the neck's last fret — ~D6 on a
  22-fret guitar, ~E6 on a 24-fret one (most guitars have 21–22 frets; 24-fret necks exist on some
  rock/metal instruments). Notes below E2 need drop tuning / 7-string, an octave shift, or
  rewriting the bass line; notes above the neck are unplayable and drop an octave.
- Keep the given `tuning`; if a piece sits in D or drop-D, lower `tuning[0]` to 38 and keep the rest.
- `capo` raises every pitch; remember sounding MIDI = `tuning[nStrings - string] + fret + capo`.

## Left hand

- At most one note per string at a time; at most `tuning.length` sounding notes per beat.
- Chord span: frets within a 4–5 fret window for fretted chords; wider only when open strings fill
  the gap (`0` plus 5–7 is fine; `2` plus `9` is not).
- Prefer open-position and common shapes: E/A/D/G/C major & minor, power chords (root + fifth, root on
  string 6/5/4), barre shapes. Use `letRing` on arpeggiated / fingerstyle patterns.
- Position continuity: keep consecutive notes within the same 4-fret hand position where possible;
  treat shifting > 5 frets between consecutive beats as a cost, and avoid it at fast tempi unless
  there is a rest or the shift happens during a sustained note.

## Right hand and texture

- Melody: strings 1–3, frets 0–15 preferred. Bass: strings 5–6. Inner voices: strings 3–4.
- Dense piano / organ / ensemble textures: keep the top melody, the bass root (on beat 1 and any
  harmonic change), and 1–3 chord tones; drop doubled octaves and ornament notes first.
- Arpeggiated accompaniment: spread chord tones across beats, bass first, use `letRing`.
- Strummed chords: 3–6 strings, `brush: "down"` on strong beats, `brush: "up"` on weaker ones;
  optionally `arpeggio: "down"` (or `"up"`) for rolled chords.
- Melodic runs on one string: mark `hopo` (`start`/`both` on every origin note) for hammer-ons and
  pull-offs when the legato version is idiomatic; otherwise leave plain notes.

## Technique choices

- Bends fit strings 1–3 and frets 5–17 (thicker strings resist); full-tone bends are easier on the
  1st/2nd/3rd strings than the 6th. Release bends need a following tied beat with the release curve.
- Slides (`slideOut: "shift"` or `"legato"`) for shifts along one string by 1–5 frets.
- Palm mute for low riff notes; let ring for open/arpeggiated passages; natural harmonics at frets
  12/7/5/4/9 on open strings; artificial harmonics with `fret: 12` on fretted notes.
- Vibrato on sustained melody notes; grace notes sparingly before important melody notes.
- Dead notes replace unpitched percussive events; do not try to pitch them.

## Mapping notes to string/fret (automatic check)

For every note verify `midi == tuning[nStrings - string] + fret + capo` (add `capo`). The general
placement rules — fret limits, shape-first fingering, open strings, span and position limits — are
defined in `fretboard-fingering.md`; the solo-arrangement specifics below extend them:

Fingering rules that keep a solo arrangement comfortable (verified in practice):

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
- When a single LH bass note in a triplet/arpeggio pattern would collide with a high melody note,
  keep the original octave if that places it within ≤4 frets, else shift it to the bass register.
- Bends/vibrato need fretted notes: never put them on open-string pitches (E2 A2 D3 G3 B3 E4) —
  forcing those onto higher strings makes the whole bar jump up the neck.

## Review loop

1. Rewrite the IR bars.
2. `gp_compile` must report `PASS` (this also proves midi/string/fret consistency and bar lengths).
3. `gp_verify --render preview.svg` — inspect the preview; check string jumps, chord shapes, frets
   above the preview threshold (`fretboard-fingering.md` → Checking a fingering), and accidental
   (out-of-scale) notes.
4. Summarize for the user what was simplified or transposed (octave shifts, dropped inner voices,
   chord substitutions, added techniques) so the arrangement decisions are transparent.

## Solo fingerstyle arrangement of a piano score (melody + accompaniment in one guitar part)

Practical rules derived from arranging a pop piano score (melody RH, bass / dyads LH, 3/4):

1. **Decide the melody register per section, not per note.** A high piano melody (e.g. C5–A5)
   cannot be fretted at the same time as low LH dyads (fret span explodes). Shift the *whole
   section's* melody down one octave so melody and accompaniment fit one hand position, and keep
   the original octave where the melody already sits in the guitar's middle register (roughly
   G3–B4). Apply the same shift to pickups that lead into a shifted section so the contour stays
   natural; keep a short pickup at pitch only if the next section returns to that register. State
   the octave shifts in the report.
2. **Candidates and hard limits per beat** (a small Viterbi / DP over candidate fingerings works
   well):
   - one note per string; simultaneous notes sorted by pitch must use increasing string numbers
     (higher pitch → lower string number);
   - span of the *fretted* notes (fret ≥ 1) ≤ 5 frets (open strings need no finger and are exempt);
     e.g. melody G5 (string 1 fret 15) + open A2 (string 5) is fine, + E3 (string 4 fret 2) is not;
   - roles: melody strings 1–4 (string 4 only for melody notes below G3), bass strings 4–6
     (a bass note may sit at fret 8–12 on string 6 to stay under a high melody), inner voices
     strings 3–4;
   - melody / bass may overwrite a ringing string (it just stops ringing); inner voices should
     prefer strings that are not ringing another pitch — make overwriting a soft cost, not a hard
     ban, otherwise open-position progressions dead-end.
   - cost: prefer open strings and low frets, gently penalise position jumps between beats, and
     anchor the position at the start of a bar (previous position carries across bars).
3. **Inner voices for fingerstyle texture.** When the melody is sounding over a held LH note/dyad,
   add one chord tone on beats 2 and 3 (strings 3–4, range roughly D3–E4): on beat 2 the third of
   the chord, on beat 3 the fifth (dyad) or root octave (single bass). Skip it if no chord tone
   fits the range, clashes by a semitone/major seventh with the melody, or duplicates an LH note.
   Mark bass, inner and arpeggio tones `letRing`.
4. **Triplet / arpeggio sections** (no LH dyads): transpose the whole RH pattern down one octave
   into the comfortable triplet register, attach LH attacks to the melody triplet beat at the
   same tick (snap a beat that falls off the triplet grid to the nearest triplet beat), keep LH
   dyads at pitch but shift single LH notes below the melody into the bass register (−12), and
   let everything ring. Use fixed voicings for special bars (rolled C chord at a phrase end,
   cadence roll + brush, final arpeggiated chord with a natural harmonic on top).
5. **Technique budget — restraint makes it sound better:**
   - hammer-on / pull-off: only on short ornament figures (16th pairs like `X de Y ds`, 16th in a
     triplet run when adjacent on the same string, 1–3 frets apart); never on ordinary
     quarter/eighth melody steps;
   - slides: a short explicit list of same-string descents/ascents (2–5 frets, both notes fretted,
     destination has vibrato allowed), typically at phrase peaks/cadences;
   - vibrato: on held melody notes — wide for half notes and longer, slight for quarter/dotted
     values; never on open strings (force a fretted fingering, and drop the mark if no fretted
     fingering is possible);
   - bends: an explicit short list using the canonical shapes in `gpif-quirks.md` (full/half tone,
     optional release on a half note); bending through the scale tension of the key (e.g. F#→G in
     D major) sounds better than arbitrary bends;
   - natural harmonics: on the top note of a triplet peak and on the final chord top (fret 12 on
     string 1 for E5, fret 7 on string 1 for B5);
   - arpeggio roll on phrase-ending chords, one brush strum at a cadence; accents on the rolled
     chord's top note and the final note;
   - dynamics per section (mp / mf / f / p) and `letRing` on all accompaniment.
6. **Ties** across beat splits keep the same string/fret; the melody split into tied beats must
   reproduce the piano's sustained melody (the fingering DP must match a tied note's fingering to
   the note it continues).
7. After compiling/rendering: read every preview page and check the TAB numbers against the
   intended voicings, especially high-position passages (frets ≥ 10) and rolled chords.
