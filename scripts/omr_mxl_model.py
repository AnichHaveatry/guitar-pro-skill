#!/usr/bin/env python
"""Convert an Audiveris MusicXML export (.mxl / .musicxml) into a guitar-pro-pdf-score/1 draft model.

Usage:
  python -I scripts/omr_mxl_model.py work/omr/scan/scan.mxl -o work/omr/score.json [--title T] [--keep-endings]

Audiveris is a draft OMR engine: pitches, rhythm and structure contain errors. This converter never
hides them. Every repair it makes (voice choice, padding, trimming, dropped marks, dropped endings)
goes to `warnings` / `unsupported_marks`; build and audit the result with the same
gp_from_pdf_model -> gp_verify -> pdf_gp_audit chain as any other model, then review the flagged bars.
"""
import argparse
import hashlib
import itertools
import json
import sys
import zipfile
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
import xml.etree.ElementTree as ET

DUR_TICKS = {"whole": 3840, "half": 1920, "quarter": 960, "eighth": 480, "16th": 240, "32nd": 120, "64th": 60}
SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
DYN_VALUES = {"ppp", "pp", "p", "mp", "mf", "f", "ff", "fff"}
# (duration, dots, ticks) plain values, largest first; every value is a multiple of the 64th (60 ticks).
# Guitar Pro beats support at most one augmentation dot, so plain values stop at one dot.
PLAIN_UNITS = [
    ("whole", 1, 5760), ("whole", 0, 3840),
    ("half", 1, 2880), ("half", 0, 1920),
    ("quarter", 1, 1440), ("quarter", 0, 960),
    ("eighth", 1, 720), ("eighth", 0, 480),
    ("16th", 1, 360), ("16th", 0, 240),
    ("32nd", 1, 180), ("32nd", 0, 120), ("64th", 0, 60),
]
ARTICULATIONS = {
    "staccato": ("staccato", True),
    "accent": ("accent", "normal"),
    "strong-accent": ("accent", "heavy"),
    "tenuto": ("accent", "tenuto"),
}
SOURCE_PROVENANCE = "scripts/omr_mxl_model.py (Audiveris MusicXML draft normalizer)"


def dur_ticks(dur, dots=0, tuplet=None):
    ticks = DUR_TICKS[dur]
    if dots == 1:
        ticks = ticks * 3 // 2
    elif dots == 2:
        ticks = ticks * 7 // 4
    if tuplet:
        ticks = ticks * tuplet[1] // tuplet[0]
    return ticks


def meter_ticks(meter):
    num, den = meter.split("/")
    return Fraction(3840 * int(num), int(den))


def decompose(ticks):
    """Split a multiple of 60 ticks into plain model durations; None if impossible."""
    out = []
    remaining = ticks
    for dur, dots, unit in PLAIN_UNITS:
        while remaining >= unit:
            out.append((dur, dots, unit))
            remaining -= unit
    return out if remaining == 0 else None


def decompose_any(ticks):
    """Split any non-negative tick count into model pieces [(dur, dots, tuplet, ticks)]; None if impossible."""
    if ticks < 0:
        return None
    if ticks == 0:
        return []
    best = None
    plain = decompose(ticks) if ticks % 60 == 0 else None
    if plain is not None:
        best = [(dur, dots, None, unit) for dur, dots, unit in plain]
    # Triplet pieces (eighth 320, sixteenth 160) shift the tick count off the 60 grid.
    for a in range(3):
        for b in range(2):
            remaining = ticks - 320 * a - 160 * b
            if remaining < 0 or remaining % 60:
                continue
            parts = decompose(remaining)
            if parts is None:
                continue
            candidate = [(dur, dots, None, unit) for dur, dots, unit in parts]
            candidate += [("eighth", 0, (3, 2), 320)] * a + [("16th", 0, (3, 2), 160)] * b
            if best is None or len(candidate) < len(best):
                best = candidate
    return best


def piece(dur, dots, tuplet, ticks):
    return {"dur": dur, "dots": dots, "tuplet": tuplet, "ticks": ticks, "grace": ticks == 0}


def kid(el, name):
    for child in el:
        if child.tag == name:
            return child
    return None


def ktext(el, name, default=None):
    child = kid(el, name)
    if child is None or child.text is None:
        return default
    return child.text.strip()


def strip_namespaces(root):
    for el in root.iter():
        if "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]


def load_xml(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            names = [n for n in archive.namelist() if n.endswith((".xml", ".musicxml")) and "META-INF" not in n]
            if not names:
                raise ValueError(f"{path}: no MusicXML entry inside the container")
            data = archive.read(names[0])
    else:
        data = Path(path).read_bytes()
    root = ET.fromstring(data)
    strip_namespaces(root)
    return root


def parse_time(el):
    beats = ktext(el, "beats")
    beat_type = ktext(el, "beat-type")
    if beats and beat_type:
        try:
            num = sum(int(part) for part in beats.replace(" ", "").split("+") if part)
            return f"{num}/{int(beat_type)}"
        except ValueError:
            return None
    symbol = el.get("symbol")
    return {"common": "4/4", "cut": "2/2"}.get(symbol)


def parse_note(el):
    note = {"staccato": False, "accent": None, "tie_start": False, "tie_stop": False, "fermata": None, "arp": None, "unsupported": []}
    pitch = kid(el, "pitch")
    if pitch is not None:
        step = ktext(pitch, "step")
        octave = int(ktext(pitch, "octave"))
        alter_text = ktext(pitch, "alter", "0")
        alter = int(round(float(alter_text)))
        acc = alter if alter <= 0 else alter  # signed; rendered as # / b
        note.update({
            "midi": 12 * (octave + 1) + SEMI[step] + alter,
            "letter": step, "acc": acc, "oct": octave,
            "name": f"{step}{'#' * alter if alter > 0 else 'b' * (-alter)}{octave}",
        })
    for tie in el.findall("tie"):
        if tie.get("type") == "start":
            note["tie_start"] = True
        elif tie.get("type") == "stop":
            note["tie_stop"] = True
    notations = kid(el, "notations")
    if notations is not None:
        for arts in notations.findall("articulations"):
            for art in arts:
                key = ARTICULATIONS.get(art.tag)
                if key is None:
                    note["unsupported"].append(art.tag)
                elif key[0] == "staccato":
                    note["staccato"] = True
                else:
                    note["accent"] = key[1]
        fermata = kid(notations, "fermata")
        if fermata is not None:
            note["fermata"] = (fermata.get("type") or "upright").lower()
        arp = kid(notations, "arpeggiate")
        if arp is not None:
            direction = arp.get("direction")
            note["arp"] = direction if direction in ("up", "down") else None
    return note


def metronome_bpm(el):
    per = ktext(el, "per-minute")
    if per is None:
        return None
    unit = ktext(el, "beat-unit", "quarter")
    factor = {"whole": 4, "half": 2, "quarter": 1, "eighth": 0.5, "16th": 0.25, "32nd": 0.125}.get(unit)
    if factor is None:
        return None
    if kid(el, "beat-unit-dot") is not None:
        factor *= 1.5
    try:
        return max(1, round(float(per) * factor))
    except ValueError:
        return None


def parse_measure(measure_el, state):
    raw = {"voices": defaultdict(list), "directions": [], "bar_styles": [], "endings": [],
           "repeat_forward": False, "repeat_backward": False}
    pos = 0
    last = {}

    def to_ticks(units, divisions):
        return Fraction(units * 3840, divisions * 4)

    for el in measure_el:
        tag = el.tag
        if tag == "attributes":
            divisions = ktext(el, "divisions")
            if divisions:
                state["divisions"] = max(1, int(divisions))
            for key in el.findall("key"):
                fifths = ktext(key, "fifths")
                if fifths is not None:
                    state["key"] = {"accidentals": int(fifths), "mode": ktext(key, "mode") or "Major"}
            for time_el in el.findall("time"):
                meter = parse_time(time_el)
                if meter:
                    state["time"] = meter
                else:
                    raw["directions"].append({"pos": Fraction(0), "staff": "treble", "kind": "warning",
                                              "text": "unreadable time signature ignored"})
            for clef in el.findall("clef"):
                number = clef.get("number") or "1"
                sign = ktext(clef, "sign") or ""
                staff_name = {"G": "treble", "F": "bass"}.get(sign)
                if staff_name is None:
                    raw["directions"].append({"pos": Fraction(0), "staff": "treble", "kind": "warning",
                                              "text": f"clef sign {sign!r} on staff {number} is unsupported (only G/F); previous clef kept"})
                else:
                    state["clefs"][0 if number == "1" else 1] = staff_name
        elif tag == "note":
            is_chord = kid(el, "chord") is not None
            is_rest = kid(el, "rest") is not None
            is_grace = kid(el, "grace") is not None
            voice = ktext(el, "voice") or "1"
            staff_number = ktext(el, "staff") or "1"
            staff = "treble" if staff_number == "1" else "bass"
            divisions = state["divisions"]
            note = parse_note(el)
            key = (staff, voice)
            if is_chord and key in last:
                target = last[key]
                target["notes"].append(note)
                if target["fermata"] is None and note["fermata"]:
                    target["fermata"] = note["fermata"]
                if target["arp"] is None and note["arp"] is not None:
                    target["arp"] = note["arp"]
                continue
            duration_text = ktext(el, "duration")
            duration = int(duration_text) if duration_text is not None else 0
            tmod_el = kid(el, "time-modification")
            tmod = None
            if tmod_el is not None:
                try:
                    tmod = (int(ktext(tmod_el, "actual-notes")), int(ktext(tmod_el, "normal-notes")))
                except (TypeError, ValueError):
                    tmod = None
            record = {"onset": to_ticks(pos, divisions), "raw": Fraction(0) if is_grace else to_ticks(duration, divisions),
                      "type": ktext(el, "type"), "dots": len(el.findall("dot")), "tmod": tmod,
                      "grace": is_grace, "rest": is_rest, "staff": staff, "voice": voice,
                      "notes": [] if is_rest else [note], "fermata": note["fermata"], "arp": note["arp"],
                      "measure_rest": is_rest and kid(el, "rest").get("measure") == "yes"}
            raw["voices"][key].append(record)
            last[key] = record
            if not is_grace:
                pos += duration
        elif tag in ("backup", "forward"):
            duration = int(ktext(el, "duration", "0") or 0)
            pos += duration if tag == "forward" else -duration
        elif tag == "direction":
            staff_number = ktext(el, "staff") or "1"
            staff = "treble" if staff_number != "2" else "bass"
            divisions = state["divisions"]
            pos_ticks = to_ticks(pos, divisions)
            local_tempo = None
            for dtype in el.findall("direction-type"):
                for c in dtype:
                    if c.tag == "dynamics":
                        for d in c:
                            raw["directions"].append({"pos": pos_ticks, "staff": staff, "kind": "dynamic", "value": d.tag})
                    elif c.tag == "wedge":
                        raw["directions"].append({"pos": pos_ticks, "staff": staff, "kind": "wedge",
                                                  "type": c.get("type"), "number": c.get("number") or "1"})
                    elif c.tag == "octave-shift":
                        raw["directions"].append({"pos": pos_ticks, "staff": staff, "kind": "octave",
                                                  "type": c.get("type"), "size": c.get("size") or "8",
                                                  "number": c.get("number") or "1"})
                    elif c.tag == "pedal":
                        raw["directions"].append({"pos": pos_ticks, "staff": "bass", "kind": "pedal",
                                                  "type": c.get("type") or "start"})
                    elif c.tag == "metronome":
                        bpm = metronome_bpm(c)
                        if bpm:
                            local_tempo = bpm
                    elif c.tag in ("words", "rehearsal", "segno", "coda"):
                        text = " ".join("".join(c.itertext()).split())
                        if text:
                            raw["directions"].append({"pos": pos_ticks, "staff": staff, "kind": "text",
                                                      "sub": c.tag, "text": text})
            sound = kid(el, "sound")
            if local_tempo is None and sound is not None and sound.get("tempo"):
                try:
                    local_tempo = max(1, round(float(sound.get("tempo"))))
                except ValueError:
                    local_tempo = None
            if local_tempo is not None:
                raw["directions"].append({"pos": pos_ticks, "staff": staff, "kind": "tempo", "bpm": local_tempo})
        elif tag == "barline":
            for style in ([ktext(el, "bar-style")] if ktext(el, "bar-style") else []):
                raw["bar_styles"].append((el.get("location") or "right", style))
            for repeat in el.findall("repeat"):
                if repeat.get("direction") == "forward":
                    raw["repeat_forward"] = True
                elif repeat.get("direction") == "backward":
                    raw["repeat_backward"] = True
            for ending in el.findall("ending"):
                raw["endings"].append((ending.get("type") or "", ending.get("number") or "1"))
    return raw


def event_pieces(record):
    """Model duration pieces for one raw MusicXML event."""
    if record["grace"]:
        dur = record["type"] if record["type"] in DUR_TICKS else "eighth"
        return [{"dur": dur, "dots": 0, "tuplet": None, "ticks": 0, "grace": True}], None
    raw = record["raw"]
    tname, dots, tmod = record["type"], record["dots"], record["tmod"]
    if tname in DUR_TICKS and 0 <= dots <= 1:
        if tmod:
            ticks = dur_ticks(tname, dots, tmod)
            if ticks == raw:
                return [piece(tname, dots, tmod, ticks)], None
        else:
            ticks = dur_ticks(tname, dots)
            if abs(ticks - raw) <= max(Fraction(4), raw / 100):
                return [piece(tname, dots, None, ticks)], None
    # Unrepresentable / missing <type>: quantise to the 64th grid and decompose.
    quantised = int(round(float(raw) / 60.0)) * 60
    quantised = max(60, quantised) if raw > 0 else 0
    parts = decompose(quantised)
    if parts is None:
        return None, f"duration {float(raw):.1f} ticks cannot be represented"
    return [piece(dur, dt, None, unit) for dur, dt, unit in parts], f"quantised {float(raw):.1f}->{quantised} ticks"


class Converter:
    def __init__(self, title, keep_endings=True, keep_double_bars=True):
        self.title = title
        self.keep_endings = keep_endings
        self.keep_double_bars = keep_double_bars
        self.oids = itertools.count(1)
        self.warnings = []
        self.unsupported = []
        self.dropped_counter = Counter()
        self.tie_refs = []

    # ---- events ----------------------------------------------------------------------------
    def make_event(self, record, pc, voice=None):
        kind = "rest" if record["rest"] else "note"
        ev = {"kind": kind, "dur": pc["dur"], "dots": pc["dots"], "x": 0.0,
              "_oid": next(self.oids), "_ticks": pc["ticks"], "_voice": voice if voice is not None else record["voice"]}
        if pc.get("tuplet"):
            ev["tuplet"] = [pc["tuplet"][0], pc["tuplet"][1]]
        if pc.get("grace"):
            ev["grace"] = True
        if kind == "note":
            notes = []
            for n in record["notes"]:
                if "midi" not in n:
                    continue
                item = {"midi": n["midi"], "name": n["name"], "letter": n["letter"], "acc": n["acc"], "oct": n["oct"],
                        "cx": 0.0, "cy": 0.0}
                if n.get("staccato"):
                    item["staccato"] = True
                if n.get("accent"):
                    item["accent"] = n["accent"]
                item["_tie_start"] = n.get("tie_start", False)
                item["_tie_stop"] = n.get("tie_stop", False)
                item["_voice"] = n.get("_voice", ev["_voice"])
                notes.append(item)
            ev["notes"] = sorted(notes, key=lambda m: (m["midi"], m["_voice"]))
        if record.get("fermata"):
            ev["_fermata"] = record["fermata"]
        if record.get("arp") is not None or record.get("_arp_seen"):
            ev["_arp"] = record.get("arp")
            ev["_arp_seen"] = True
        return ev

    def rest_piece(self, pc, voice=None):
        ev = {"kind": "rest", "dur": pc["dur"], "dots": pc["dots"], "x": 0.0,
              "_oid": next(self.oids), "_ticks": pc["ticks"], "_voice": voice}
        if pc.get("tuplet"):
            ev["tuplet"] = [pc["tuplet"][0], pc["tuplet"][1]]
        return ev

    def finish_bar_events(self, events, cap, label):
        """Trim over-capacity tail and pad a shortfall with rests; returns (dropped, padded)."""
        total = sum(ev["_ticks"] for ev in events)
        dropped = 0
        while total > cap and events:
            ev = events.pop()
            total -= ev["_ticks"]
            if ev["_ticks"] > 0:
                dropped += 1
        padded = 0
        while total < cap:
            parts = decompose_any(cap - total)
            if parts is None:
                if not events:
                    break
                ev = events.pop()
                total -= ev["_ticks"]
                if ev["_ticks"] > 0:
                    dropped += 1
                continue
            for dur, dots, tuplet, ticks in parts:
                events.append(self.rest_piece(piece(dur, dots, tuplet, ticks)))
            padded = cap - total
            total = cap
        if dropped:
            self.warnings.append(f"{label}: overfull for the bar capacity {cap}; dropped {dropped} trailing event(s)")
        if padded:
            self.warnings.append(f"{label}: underfull by {padded} ticks; padded with rests")
        if total != cap:
            self.warnings.append(f"{label}: tick total {total} != {cap} after normalisation")
        return dropped, padded

    def assemble_single(self, records, cap, label):
        events = []
        cursor = 0
        ordered = sorted(records, key=lambda r: (r["onset"], r["order"]))
        for rec in ordered:
            if rec["grace"]:
                for pc in rec["pieces"]:
                    events.append(self.make_event(rec, pc))
                continue
            onset = rec["onset"]
            if onset > cursor:
                parts = decompose_any(onset - cursor)
                if parts is None:
                    self.warnings.append(f"{label}: gap of {onset - cursor} ticks at event {rec['order']} could not be filled")
                    onset = cursor
                else:
                    for dur, dots, tuplet, ticks in parts:
                        events.append(self.rest_piece(piece(dur, dots, tuplet, ticks)))
                    cursor = onset
            if onset < cursor:
                self.warnings.append(f"{label}: overlapping event at tick {onset} ({rec['type']} voice {rec['voice']}) dropped")
                continue
            prev = None
            for pc in rec["pieces"]:
                ev = self.make_event(rec, pc)
                events.append(ev)
                if prev is not None and not rec["rest"]:
                    for m in ev["notes"]:
                        self.tie_refs.append((m["_voice"], prev["_oid"], m["midi"], ev["_oid"], m["midi"]))
                prev = ev
                cursor += pc["ticks"]
        self.finish_bar_events(events, cap, label)
        return events

    def assemble_merged(self, records, cap, label):
        events = []
        cursor = 0
        ordered = sorted(records, key=lambda r: (r["onset"], r["order"]))
        i = 0
        n = len(ordered)
        while i < n:
            rec = ordered[i]
            if rec["grace"]:
                for pc in rec["pieces"]:
                    events.append(self.make_event(rec, pc))
                i += 1
                continue
            onset = rec["onset"]
            if onset > cursor:
                parts = decompose_any(onset - cursor)
                if parts is None:
                    self.warnings.append(f"{label}: gap of {onset - cursor} ticks could not be filled")
                    break
                for dur, dots, tuplet, ticks in parts:
                    events.append(self.rest_piece(piece(dur, dots, tuplet, ticks)))
                cursor = onset
            if onset < cursor:
                self.dropped_counter["merged_overlap"] += 1
                i += 1
                continue
            group = []
            while i < n and not ordered[i]["grace"] and ordered[i]["onset"] == onset:
                group.append(ordered[i])
                i += 1
            lengths = [sum(pc["ticks"] for pc in g["pieces"]) for g in group]
            ticks = min(lengths)
            if any(length > ticks for length in lengths):
                self.warnings.append(f"{label}: merged voices at tick {onset} have different lengths {lengths}; kept {ticks}")
            notes = []
            seen = set()
            fermata = None
            arp = None
            arp_seen = False
            for g in group:
                for raw in g["notes"]:
                    if "midi" not in raw:
                        continue
                    key = (raw["midi"], raw["name"])
                    if key in seen:
                        self.dropped_counter["merged_duplicate_pitch"] += 1
                        continue
                    seen.add(key)
                    copied = dict(raw)
                    copied["_voice"] = g["voice"]
                    notes.append(copied)
                fermata = fermata or g.get("fermata")
                if g.get("arp") is not None or g.get("_arp_seen"):
                    arp_seen = True
                    arp = arp or g.get("arp")
            fake = {"rest": False, "voice": group[0]["voice"], "notes": notes, "fermata": fermata, "arp": arp, "_arp_seen": arp_seen}
            parts = decompose_any(ticks)
            if parts is None:
                self.warnings.append(f"{label}: merged chord at tick {onset} has unrepresentable length {ticks}")
                break
            prev = None
            for dur, dots, tuplet, pt in parts:
                pc = piece(dur, dots, tuplet, pt)
                ev = self.make_event(fake, pc, voice=group[0]["voice"])
                events.append(ev)
                if prev is not None:
                    for m in ev["notes"]:
                        self.tie_refs.append((m["_voice"], prev["_oid"], m["midi"], ev["_oid"], m["midi"]))
                prev = ev
                cursor += pt
        self.finish_bar_events(events, cap, label)
        return events

    # ---- marks -----------------------------------------------------------------------------
    def event_index_at(self, timelines, staff, bar_no, tick):
        timeline = timelines[staff].get(bar_no) or []
        if not timeline:
            return None
        for idx, start, _ticks in timeline:
            if start >= tick - 1e-6:
                return idx
        return timeline[-1][0]

    def close_wedge(self, hairpins, timelines, staff, start, end, label):
        start_bar, start_tick = start
        end_bar, end_tick = end
        beats = []
        for bar_no in range(start_bar, end_bar + 1):
            for idx, tick, _ticks in timelines[staff].get(bar_no) or []:
                if (bar_no, tick) < (start_bar, start_tick) or (bar_no, tick) >= (end_bar, end_tick):
                    continue
                beats.append({"bar": bar_no, "event": idx})
        if not beats:
            self.warnings.append(f"{label}: hairpin with no beats skipped")
            return
        hairpins.append({"staff": staff, "type": self._wedge_type, "beats": beats})

    def close_ottava(self, ottavas, timelines, staff, start, end, direction, label):
        start_bar, start_tick = start
        end_bar, end_tick = end
        beats = []
        for bar_no in range(start_bar, end_bar + 1):
            for idx, tick, _ticks in timelines[staff].get(bar_no) or []:
                if (bar_no, tick) < (start_bar, start_tick) or (bar_no, tick) >= (end_bar, end_tick):
                    continue
                if self._event_kind[staff].get(bar_no, {}).get(idx) == "note":
                    beats.append({"bar": bar_no, "event": idx})
        if not beats:
            self.warnings.append(f"{label}: ottava with no notes skipped")
            return
        ottavas.append({"staff": staff, "direction": direction, "beats": beats})


def build(measures, title, keep_endings=True, keep_double_bars=True):
    conv = Converter(title, keep_endings, keep_double_bars)
    warnings = conv.warnings
    unsupported = conv.unsupported
    bars = []
    timelines = {"treble": {}, "bass": {}}
    event_kind = {"treble": {}, "bass": {}}
    bar_caps = {}
    bar_events = []  # per bar: {"treble": [...], "bass": [...]}

    order_counter = itertools.count(1)
    for mi, raw in enumerate(measures):
        no = mi + 1
        cap_fraction = meter_ticks(raw["time"])
        if cap_fraction.denominator != 1:
            warnings.append(f"bar {no}: meter {raw['time']} gives non-integer {float(cap_fraction)} ticks; rounded")
        cap = int(round(float(cap_fraction)))
        bar_caps[no] = cap
        staff_events = {}
        for staff in ("treble", "bass"):
            voices = defaultdict(list)
            for (ev_staff, voice), records in raw["voices"].items():
                if ev_staff != staff:
                    continue
                for rec in records:
                    pieces, note = event_pieces(rec)
                    rec["pieces"] = pieces
                    rec["order"] = next(order_counter)
                    if pieces is None:
                        warnings.append(f"bar {no} {staff}: dropped event at tick {float(rec['onset']):.0f}: {note}")
                        continue
                    if note:
                        conv.dropped_counter["quantised"] += 1
                    rec["_arp_seen"] = rec.get("arp") is not None
                    for n in rec["notes"]:
                        for tag in n.get("unsupported", []):
                            unsupported.append({"bar": no, "staff": staff, "kind": "articulation", "detail": tag})
                    voices[voice].append(rec)
            voices = {v: recs for v, recs in voices.items() if recs}
            label = f"bar {no} {staff}"
            if not voices:
                events = []
                for dur, dots, tuplet, ticks in (decompose_any(cap) or [("whole", 0, None, cap)]):
                    events.append(conv.rest_piece(piece(dur, dots, tuplet, ticks)))
                warnings.append(f"{label}: no events found; filled with a measure rest")
            else:
                totals = {v: sum(sum(pc["ticks"] for pc in r["pieces"]) for r in recs if not r["grace"]) for v, recs in voices.items()}
                note_voices = [v for v in voices if any(not r["rest"] for r in voices[v])]
                rest_only = [v for v in voices if v not in note_voices]
                merged_stream = [r for v in note_voices for r in voices[v] if not r["rest"]]
                merged_total = sum(totals[v] for v in note_voices)
                if len(voices) == 1:
                    only = next(iter(voices))
                    events = conv.assemble_single(voices[only], cap, label)
                elif not note_voices:
                    chosen = max(voices, key=lambda v: totals[v])
                    events = conv.assemble_single(voices[chosen], cap, label)
                    warnings.append(f"{label}: only rest voices found; kept voice {chosen}")
                elif len(note_voices) == 1:
                    chosen = note_voices[0]
                    events = conv.assemble_single(voices[chosen], cap, label)
                    warnings.append(f"{label}: {len(rest_only)} rest-only voice(s) ignored")
                elif merged_total <= cap:
                    events = conv.assemble_merged(merged_stream, cap, label)
                    warnings.append(f"{label}: merged {len(note_voices)} voices (combined {merged_total} <= {cap} ticks)")
                else:
                    def rank(v):
                        total = totals[v]
                        notes = sum(len(r["notes"]) for r in voices[v] if not r["rest"])
                        return (0 if total <= cap else 1, -total if total <= cap else total, -notes,
                                int(v) if v.isdigit() else 0)
                    chosen = sorted(note_voices, key=rank)[0]
                    events = conv.assemble_single(voices[chosen], cap, label)
                    omitted = [v for v in note_voices if v != chosen]
                    omitted_notes = sum(len(r["notes"]) for v in omitted for r in voices[v] if not r["rest"])
                    omitted_ticks = sum(totals[v] for v in omitted)
                    warnings.append(f"{label}: {len(omitted)} extra voice(s) omitted (single-voice model): kept voice {chosen} "
                                    f"({totals[chosen]} ticks); omitted {omitted_notes} note(s), {omitted_ticks} ticks")
            staff_events[staff] = events
            timeline = []
            start = 0
            for idx, ev in enumerate(events):
                if ev.get("grace"):
                    continue
                timeline.append((idx, start, ev["_ticks"]))
                start += ev["_ticks"]
            timelines[staff][no] = timeline
            event_kind[staff][no] = {idx: events[idx]["kind"] for idx, _s, _t in timeline}
        bar_events.append(staff_events)
        bars.append({"no": no, "page": 0, "sys": 0, "x0": 0, "x1": cap, "time": raw["time"],
                     "key": dict(raw["key"]), "clef": {"treble": raw["clefs"][0], "bass": raw["clefs"][1]},
                     "staff": {"treble": staff_events["treble"], "bass": staff_events["bass"]}})
    conv._event_kind = event_kind

    # ---- final x / cx, timelines lookup, ties
    oid_pos = {}
    for bar in bars:
        for staff in ("treble", "bass"):
            for idx, ev in enumerate(bar["staff"][staff]):
                ev["x"] = float(idx) * 4.0
                for m in ev.get("notes", []):
                    m["cx"] = float(idx) * 4.0
                    m["cy"] = 0.0
                oid_pos[ev["_oid"]] = (bar["no"], staff, idx)

    # XML ties: pair start/stop per (staff, voice, midi) in score order.
    open_ties = defaultdict(list)
    for bar in bars:
        no = bar["no"]
        for staff in ("treble", "bass"):
            for idx, ev in enumerate(bar["staff"][staff]):
                if ev["kind"] != "note":
                    continue
                for m in ev["notes"]:
                    key = (staff, m["_voice"], m["midi"])
                    if m.get("_tie_stop"):
                        if open_ties[key]:
                            from_oid, from_midi = open_ties[key].pop(0)
                            conv.tie_refs.append((m["_voice"], from_oid, from_midi, ev["_oid"], m["midi"]))
                        else:
                            conv.dropped_counter["tie_stop_without_start"] += 1
                    if m.get("_tie_start"):
                        open_ties[key].append((ev["_oid"], m["midi"]))
    leftover = sum(len(v) for v in open_ties.values())
    if leftover:
        warnings.append(f"{leftover} tie start(s) had no matching stop")
    ties = []
    for _voice, from_oid, from_midi, to_oid, to_midi in conv.tie_refs:
        a = oid_pos.get(from_oid)
        b = oid_pos.get(to_oid)
        if a is None or b is None:
            conv.dropped_counter["tie_dropped_in_trim"] += 1
            continue
        ties.append({"from": {"bar": a[0], "staff": a[1], "midi": from_midi, "x": float(a[2]) * 4.0},
                     "to": {"bar": b[0], "staff": b[1], "midi": to_midi, "x": float(b[2]) * 4.0}})

    # ---- marks from directions
    dynamics, hairpins, ottavas, pedals, tempo, fermatas, arpeggios, text_marks = [], [], [], [], [], [], [], []
    open_wedges = {}
    open_octaves = {}
    open_pedal = None
    tempo_by_bar = {}
    for bar in bars:
        no = bar["no"]
        raw = measures[no - 1]
        cap = bar_caps[no]
        for d in raw["directions"]:
            kind = d["kind"]
            tick = float(d["pos"])
            staff = d["staff"]
            if kind == "warning":
                warnings.append(f"bar {no}: {d['text']}")
            elif kind == "dynamic":
                value = d["value"]
                if value in DYN_VALUES:
                    idx = conv.event_index_at(timelines, staff, no, tick)
                    if idx is not None:
                        dynamics.append({"bar": no, "staff": staff, "event": idx, "value": value})
                else:
                    unsupported.append({"bar": no, "staff": staff, "kind": "dynamic", "detail": value})
            elif kind == "wedge":
                wtype = d["type"]
                if wtype in ("crescendo", "diminuendo"):
                    if staff in open_wedges:
                        start, old_type = open_wedges.pop(staff)
                        conv._wedge_type = "cresc" if old_type == "crescendo" else "decresc"
                        conv.close_wedge(hairpins, timelines, staff, start, (no, tick), f"bar {no}")
                        warnings.append(f"bar {no} {staff}: hairpin without stop closed at the next hairpin")
                    open_wedges[staff] = ((no, tick), wtype)
                elif wtype == "stop":
                    if staff in open_wedges:
                        start, old_type = open_wedges.pop(staff)
                        conv._wedge_type = "cresc" if old_type == "crescendo" else "decresc"
                        conv.close_wedge(hairpins, timelines, staff, start, (no, tick), f"bar {no}")
                    else:
                        warnings.append(f"bar {no} {staff}: hairpin stop without start ignored")
            elif kind == "octave":
                otype = d["type"]
                number = (staff, d["number"])
                if otype in ("up", "down"):
                    if d["size"] != "8":
                        warnings.append(f"bar {no} {staff}: octave-shift size {d['size']} unsupported (only 8); ignored")
                        continue
                    if number in open_octaves:
                        start, old_dir = open_octaves.pop(number)
                        conv.close_ottava(ottavas, timelines, staff, start, (no, tick), old_dir, f"bar {no}")
                    open_octaves[number] = ((no, tick), otype)
                elif otype == "stop":
                    if number in open_octaves:
                        start, old_dir = open_octaves.pop(number)
                        conv.close_ottava(ottavas, timelines, staff, start, (no, tick), old_dir, f"bar {no}")
                    else:
                        warnings.append(f"bar {no} {staff}: octave-shift stop without start ignored")
            elif kind == "pedal":
                ptype = d["type"]
                ratio_here = round(min(0.999, max(0.0, tick / cap)), 4) if cap else 0.0
                if ptype in ("start", "change"):
                    if open_pedal is not None:
                        pbar, ptick = open_pedal
                        if pbar == no:
                            # OMR pedal without a release: close it where the next press starts
                            pedals.append({"bar": no, "ratio": ratio_here, "type": "up"})
                            warnings.append(f"bar {no}: pedal start at tick {ptick:.0f} had no stop; closed at the next pedal start")
                        else:
                            pedals.append({"bar": pbar, "ratio": 0.999, "type": "up"})
                            warnings.append(f"bar {pbar}: pedal start at tick {ptick:.0f} had no stop; closed at bar end")
                    pedals.append({"bar": no, "ratio": ratio_here, "type": "down"})
                    open_pedal = (no, tick)
                elif ptype == "stop":
                    if open_pedal is not None:
                        pedals.append({"bar": no, "ratio": ratio_here, "type": "up"})
                        open_pedal = None
                    else:
                        warnings.append(f"bar {no}: pedal stop without start ignored")
            elif kind == "tempo":
                if no in tempo_by_bar and tempo_by_bar[no] != d["bpm"]:
                    warnings.append(f"bar {no}: several tempos ({tempo_by_bar[no]}, {d['bpm']}); kept the last")
                tempo_by_bar[no] = d["bpm"]
            elif kind == "text":
                text_marks.append({"bar": no, "staff": staff, "kind": d["sub"], "text": d["text"]})
    # unclosed spans at score end
    last = len(bars)
    for staff, (start, wtype) in open_wedges.items():
        conv._wedge_type = "cresc" if wtype == "crescendo" else "decresc"
        conv.close_wedge(hairpins, timelines, staff, start, (last, bar_caps[last]), f"bar {last}")
        warnings.append(f"hairpin on {staff} started at bar {start[0]} had no stop; closed at the end of the score")
    for (staff, number), (start, direction) in open_octaves.items():
        conv.close_ottava(ottavas, timelines, staff, start, (last, bar_caps[last]), direction, f"bar {last}")
        warnings.append(f"octave-shift on {staff} started at bar {start[0]} had no stop; closed at the end of the score")
    if open_pedal is not None:
        pbar, ptick = open_pedal
        pedals.append({"bar": pbar, "ratio": 0.999, "type": "up"})
        warnings.append(f"bar {pbar}: pedal start at tick {ptick:.0f} had no stop; closed at bar end")

    # fermatas / arpeggios from assembled events
    for bar in bars:
        no = bar["no"]
        for staff in ("treble", "bass"):
            for idx, start, _ticks in timelines[staff][no]:
                ev = bar["staff"][staff][idx]
                if ev.get("_fermata"):
                    kind = ev["_fermata"]
                    ftype = "Short" if "short" in kind else "Long" if "long" in kind else "Medium"
                    fermatas.append({"bar": no, "type": ftype, "offset": int(start)})
                if ev.get("_arp") is not None or ev.get("_arp_seen"):
                    arpeggios.append({"bar": no, "staff": staff, "event": idx, "direction": ev.get("_arp")})
    # dedupe fermatas by (bar, offset)
    uniq = {}
    for f in fermatas:
        uniq[(f["bar"], f["offset"])] = f
    fermatas = sorted(uniq.values(), key=lambda f: (f["bar"], f["offset"]))
    tempo = [{"bar": b, "bpm": tempo_by_bar[b]} for b in sorted(tempo_by_bar)]

    # ---- master: repeats, double bars, endings
    master = {"repeatStart": [], "repeatEnd": [], "alternateEndings": [], "doubleBars": [], "fermatas": fermatas}
    endings_total = 0
    active = 0
    for mi, raw in enumerate(measures):
        no = mi + 1
        if raw["repeat_forward"]:
            master["repeatStart"].append(no)
        if raw["repeat_backward"]:
            master["repeatEnd"].append({"bar": no, "count": 2})
        if any(style == "light-light" for _loc, style in raw["bar_styles"]):
            if keep_double_bars:
                master["doubleBars"].append(no)
            else:
                conv.dropped_counter["double_bars"] += 1
        endings_total += len(raw["endings"])
        if keep_endings:
            remove_after = 0
            for etype, number in raw["endings"]:
                bits = 0
                for part in str(number).replace(" ", "").replace(",", ".").split("."):
                    if part.isdigit() and int(part) >= 1:
                        bits |= 1 << (int(part) - 1)
                if etype == "start":
                    active |= bits
                elif etype in ("stop", "discontinue"):
                    remove_after |= bits
            if active:
                master["alternateEndings"].append({"bar": no, "value": active})
            active &= ~remove_after
    if endings_total:
        if keep_endings:
            warnings.append(f"{endings_total} OMR ending bracket(s) kept as alternateEndings; OMR endings are unreliable, verify each against the source")
        else:
            warnings.append(f"{endings_total} OMR ending bracket(s) dropped (unreliable in OMR); pass --keep-endings to inspect them")
    if not keep_double_bars and conv.dropped_counter["double_bars"]:
        warnings.append(f"{conv.dropped_counter['double_bars']} OMR double-bar(s) dropped (--no-double-bars)")

    # summary counters for repairs that are tracked by counter only
    if conv.dropped_counter["merged_overlap"]:
        warnings.append(f"{conv.dropped_counter['merged_overlap']} overlapping merged-voice event(s) dropped")
    if conv.dropped_counter["merged_duplicate_pitch"]:
        warnings.append(f"{conv.dropped_counter['merged_duplicate_pitch']} duplicate chord pitch(es) dropped while merging voices")
    if conv.dropped_counter["tie_stop_without_start"]:
        warnings.append(f"{conv.dropped_counter['tie_stop_without_start']} tie stop(s) without start ignored")
    if conv.dropped_counter["tie_dropped_in_trim"]:
        warnings.append(f"{conv.dropped_counter['tie_dropped_in_trim']} tie(s) dropped with trimmed events")
    if conv.dropped_counter["quantised"]:
        warnings.append(f"{conv.dropped_counter['quantised']} event duration(s) not representable as printed; quantised to the 64th grid")

    # strip private keys
    for bar in bars:
        for staff in ("treble", "bass"):
            for ev in bar["staff"][staff]:
                for key in [k for k in ev if k.startswith("_")]:
                    del ev[key]
                for m in ev.get("notes", []):
                    for key in [k for k in m if k.startswith("_")]:
                        del m[key]

    # pedal markers: bar order, at equal ratio the release comes before the next press; drop exact duplicates
    pedals.sort(key=lambda m: (m["bar"], m["ratio"], 0 if m["type"] == "up" else 1))
    unique_pedals = []
    for m in pedals:
        if unique_pedals and (unique_pedals[-1]["bar"], unique_pedals[-1]["ratio"], unique_pedals[-1]["type"]) == (m["bar"], m["ratio"], m["type"]):
            continue
        unique_pedals.append(m)
    pedals = unique_pedals

    # dedupe dynamics by (bar, staff, event), keep last
    dyn_dedup = {}
    for d in dynamics:
        dyn_dedup[(d["bar"], d["staff"], d["event"])] = d
    dynamics = sorted(dyn_dedup.values(), key=lambda d: (d["bar"], d["staff"], d["event"]))

    # unsupported aggregate
    agg = Counter((u["kind"], u["detail"]) for u in unsupported)
    unsupported_marks = [{"kind": kind, "detail": detail, "count": count} for (kind, detail), count in sorted(agg.items())]
    tick_errors = []
    for bar in bars:
        cap = bar_caps[bar["no"]]
        for staff in ("treble", "bass"):
            total = 0
            for ev in bar["staff"][staff]:
                if ev.get("grace"):
                    continue
                t = DUR_TICKS[ev["dur"]]
                if ev.get("dots") == 1:
                    t = t * 3 // 2
                elif ev.get("dots") == 2:
                    t = t * 7 // 4
                if ev.get("tuplet"):
                    t = t * ev["tuplet"][1] // ev["tuplet"][0]
                total += t
            if total != cap:
                tick_errors.append(f"bar {bar['no']} {staff}: {total} != {cap}")

    model = {
        "format": "guitar-pro-pdf-score/1",
        "meta": {"title": title, "artist": "", "program": 0, "staves": ["treble", "bass"]},
        "source": None,
        "provenance": {"tool": "omr_mxl_model.py/1", "rules": SOURCE_PROVENANCE},
        "bars": bars,
        "ties": ties,
        "unresolved_arcs": [],
        "slurs": [],
        "dynamics": dynamics,
        "hairpins": hairpins,
        "dims": [],
        "ottavas": ottavas,
        "arpeggios": arpeggios,
        "pedals": pedals,
        "tempo": tempo,
        "master": master,
        "text_marks": text_marks,
        "unsupported_marks": unsupported_marks,
        "warnings": warnings,
        "proposals": [],
    }
    return model, tick_errors


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mxl", help="Audiveris-exported MusicXML (.mxl or plain .musicxml/.xml)")
    parser.add_argument("-o", "--out", required=True, help="Output model JSON (guitar-pro-pdf-score/1)")
    parser.add_argument("--title", help="Title; default is the input file stem (OMR header text is unreliable)")
    parser.add_argument("--keep-endings", action="store_true", help="Keep OMR ending brackets as alternateEndings (off by default: unreliable)")
    parser.add_argument("--no-double-bars", action="store_true", help="Drop OMR light-light barlines from master.doubleBars")
    args = parser.parse_args()

    src = Path(args.mxl)
    root = load_xml(src)
    parts = root.findall("part")
    if not parts:
        print("ERROR: no <part> in MusicXML", file=sys.stderr)
        return 2
    state = {"divisions": 1, "key": {"accidentals": 0, "mode": "Major"}, "time": "4/4", "clefs": ["treble", "bass"]}
    measures = []
    for measure_el in parts[0].findall("measure"):
        raw = parse_measure(measure_el, state)
        raw["time"] = state["time"]
        raw["key"] = dict(state["key"])
        raw["clefs"] = list(state["clefs"])
        measures.append(raw)
    title = args.title or src.stem
    model, tick_errors = build(measures, title, keep_endings=args.keep_endings, keep_double_bars=not args.no_double_bars)
    if len(parts) > 1:
        model["warnings"].append(f"{len(parts) - 1} extra part(s) ignored (only the first part is converted)")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    model["source"] = {"path": str(src.resolve()), "sha256": hashlib.sha256(src.read_bytes()).hexdigest(), "pages": None, "kind": "musicxml"}
    out.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
    notes = sum(len(e["notes"]) for b in model["bars"] for events in b["staff"].values() for e in events if e["kind"] == "note")
    summary = {"tool": "omr_mxl_model.py/1", "bars": len(model["bars"]), "notes": notes, "ties": len(model["ties"]),
               "dynamics": len(model["dynamics"]), "hairpins": len(model["hairpins"]), "ottavas": len(model["ottavas"]),
               "arpeggios": len(model["arpeggios"]), "pedal_markers": len(model["pedals"]), "tempo": len(model["tempo"]),
               "fermatas": len(model["master"]["fermatas"]), "text_marks": len(model["text_marks"]),
               "unsupported_marks": len(model["unsupported_marks"]), "tick_errors": len(tick_errors),
               "warnings": len(model["warnings"]), "model": str(out)}
    print(json.dumps(summary, ensure_ascii=False))
    for error in tick_errors[:8]:
        print("  ERROR " + error, file=sys.stderr)
    return 0 if not tick_errors else 2


if __name__ == "__main__":
    sys.exit(main())
