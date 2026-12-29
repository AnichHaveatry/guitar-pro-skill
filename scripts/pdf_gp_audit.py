#!/usr/bin/env python
"""Independently compare a non-stringed GP GPIF with a guitar-pro-pdf-score/1 model.

Tracks/staves come from `meta.parts` (default: one piano track with `treble` + `bass` staves).
Each bar/staff may hold `voices: [[events], ...]`; `staff[staffName]` is the single-voice fallback.
"""
import argparse
import json
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict

DUR_TICKS = {"Whole": 3840, "Half": 1920, "Quarter": 960, "Eighth": 480, "16th": 240, "32nd": 120, "64th": 60}
DUR_NAME = {"whole": "Whole", "half": "Half", "quarter": "Quarter", "eighth": "Eighth", "16th": "16th", "32nd": "32nd", "64th": "64th"}
DYN_NAME = {"PPP": "ppp", "PP": "pp", "P": "p", "MP": "mp", "MF": "mf", "F": "f", "FF": "ff", "FFF": "fff"}
SEMI = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def text(element, path, default=None):
    child = element.find(path) if element is not None else None
    return child.text if child is not None and child.text is not None else default


def properties(note):
    result = {}
    for prop in note.findall("./Properties/Property"):
        children = list(prop)
        result[prop.get("name")] = (children[0].tag, children[0].text) if children else None
    return result


def pitch_midi(pitch):
    step = pitch.findtext("Step")
    accidental = (pitch.findtext("Accidental") or "").strip()
    octave = int(pitch.findtext("Octave"))
    alter = {"": 0, "#": 1, "##": 2, "b": -1, "bb": -2, "x": 2}[accidental]
    return 12 * octave + SEMI[step] + alter


def model_ticks(event):
    if event.get("grace"):
        return 0
    ticks = {"whole": 3840, "half": 1920, "quarter": 960, "eighth": 480, "16th": 240, "32nd": 120, "64th": 60}[event["dur"]]
    if event.get("dots") == 1:
        ticks = ticks * 3 // 2
    elif event.get("dots") == 2:
        ticks = ticks * 7 // 4
    if event.get("tuplet"):
        ticks = ticks * event["tuplet"][1] // event["tuplet"][0]
    return ticks


def staff_voices(bar, staff):
    v = (bar.get("voices") or {}).get(staff)
    if isinstance(v, list) and v:
        return v
    return [bar["staff"][staff]]


def parts_of(model):
    raw = (model.get("meta") or {}).get("parts")
    if not (isinstance(raw, list) and raw):
        raw = model.get("tracks")
    if isinstance(raw, list) and raw:
        parts = []
        for index, part in enumerate(raw):
            staves = [{"staff": st} if isinstance(st, str) else dict(st) for st in (part.get("staves") or [])]
            parts.append({
                "name": part.get("name") or f"Part {index + 1}",
                "shortName": part.get("shortName"),
                "program": part.get("program", 0),
                "transposition": part.get("transposition", 0),
                "primaryChannel": part.get("primaryChannel", index * 2),
                "secondaryChannel": part.get("secondaryChannel", index * 2 + 1),
                "staves": staves,
            })
        return parts
    meta = model.get("meta") or {}
    names = meta.get("staves")
    if not (isinstance(names, list) and names):
        names = list(((model.get("bars") or [{}])[0].get("staff") or {}).keys())
    if not names:
        names = ["treble", "bass"]
    piano = names == ["treble", "bass"]
    return [{
        "name": meta.get("trackName") or ("Piano" if piano else "Part 1"),
        "shortName": meta.get("shortName"),
        "program": meta.get("program", 0), "transposition": 0,
        "primaryChannel": 0, "secondaryChannel": 1,
        "staves": [{"staff": st} if isinstance(st, str) else dict(st) for st in names],
    }]


def staff_names(model):
    return [st["staff"] for part in parts_of(model) for st in part["staves"]]


def staff_setting(model, staff, key, default=None):
    for part in parts_of(model):
        if key in ("transposition", "program"):
            if any(st["staff"] == staff for st in part["staves"]):
                return part.get(key, default)
        else:
            for st in part["staves"]:
                if st["staff"] == staff:
                    return st.get(key, default)
    return default


def staff_clef(model, staff):
    bar0 = (model.get("bars") or [{}])[0]
    return (bar0.get("clef") or {}).get(staff) or staff_setting(model, staff, "clef") or (
        "bass" if staff == "bass" else "treble")


def staff_tuning(model, staff):
    # Tuning follows the declared staff clef / bass staff name, not a temporarily treble-clef bar 1.
    clef = (staff_setting(model, staff, "clef") or ("bass" if staff == "bass" else None)
            or ((model.get("bars") or [{}])[0].get("clef") or {}).get(staff) or "treble")
    return [23, 28, 33, 38, 43] if clef == "bass" else [40, 45, 50, 55, 59, 64]


CLEF_XML = {"treble": "G2", "bass": "F4", "alto": "C3", "tenor": "C4", "neutral": "Neutral"}


def expected_track_lyrics(model, staff):
    """Track-level GPIF <Lyrics> lines built by alphaTab from the track's first staff."""
    lines = {}
    for bar in model["bars"]:
        for events in staff_voices(bar, staff):
            for event in events:
                if event.get("kind") != "note":
                    continue
                if isinstance(event.get("lyrics"), list) and event["lyrics"]:
                    chunks = ["" if v is None else str(v) for v in event["lyrics"]]
                elif event.get("lyric") is not None and str(event.get("lyric")) != "":
                    chunks = [str(event.get("lyric"))]
                else:
                    chunks = []
                for li, chunk in enumerate(chunks):
                    if li not in lines:
                        lines[li] = {"start": bar["no"] - 1, "text": chunk}
                    else:
                        lines[li]["text"] += " " + chunk.replace(" ", "+")
    return [lines[k] for k in sorted(lines)]


def audit(gp_path, model):
    with zipfile.ZipFile(gp_path) as container:
        root = ET.fromstring(container.read("Content/score.gpif"))
    errors, warnings = [], []
    rhythms = {}
    for rhythm in root.findall("./Rhythms/Rhythm"):
        dot = rhythm.find("AugmentationDot")
        tuplet = rhythm.find("PrimaryTuplet")
        rhythms[rhythm.get("id")] = {"note": text(rhythm, "NoteValue"),
                                     "dots": int(dot.get("count")) if dot is not None else 0,
                                     "tuplet": tuplet.attrib if tuplet is not None else None}
    bars = {b.get("id"): b for b in root.findall("./Bars/Bar")}
    voices = {v.get("id"): v for v in root.findall("./Voices/Voice")}
    beats = {b.get("id"): b for b in root.findall("./Beats/Beat")}
    notes = {n.get("id"): n for n in root.findall("./Notes/Note")}
    masterbars = root.findall("./MasterBars/MasterBar")
    parts = parts_of(model)
    staff_order = [st["staff"] for part in parts for st in part["staves"]]
    # Tracks/Track/Staves/Staff appear in track/staff order (same order as each master bar's <Bars> ids).
    staff_tunings = []
    for staff_el in root.findall("./Tracks/Track/Staves/Staff"):
        pitches_el = staff_el.find("Properties/Property[@name='Tuning']/Pitches")
        text_val = (pitches_el.text or "").strip() if pitches_el is not None else ""
        staff_tunings.append([int(v) for v in text_val.split()] if text_val else None)

    def rhythm_ticks(rhythm):
        ticks = DUR_TICKS[rhythm["note"]]
        if rhythm["dots"] == 1:
            ticks = ticks * 3 // 2
        elif rhythm["dots"] == 2:
            ticks = ticks * 7 // 4
        if rhythm["tuplet"]:
            ticks = ticks * int(rhythm["tuplet"]["den"]) // int(rhythm["tuplet"]["num"])
        return ticks

    def beat_ticks(beat):
        if beat.find("GraceNotes") is not None:
            return 0
        return rhythm_ticks(rhythms[beat.find("Rhythm").get("ref")])

    dynamic_at = {(m["bar"], m["staff"], m.get("voice", 0), m["event"]): m["value"] for m in model.get("dynamics", [])}
    hairpin_at = {}
    for mark in list(model.get("hairpins", [])) + list(model.get("dims", [])):
        for beat in mark["beats"]:
            hairpin_at[(beat["bar"], mark["staff"], beat.get("voice", mark.get("voice", 0)), beat["event"])] = "Crescendo" if mark["type"] == "cresc" else "Decrescendo"
    ottava_at = {}
    for mark in model.get("ottavas", []):
        for beat in mark["beats"]:
            ottava_at[(beat["bar"], mark["staff"], beat.get("voice", mark.get("voice", 0)), beat["event"])] = mark.get("direction", "up")
    # GPIF names arpeggios by the roll direction, opposite to the printed arrow: model `direction` is
    # the arrowhead side in the source (`up` = arrowhead at top, low-to-high roll) and GPIF/alphaTab
    # write that as <Arpeggio>Down</Arpeggio>.
    arpeggio_at = {(m["bar"], m["staff"], m.get("voice", 0), m["event"]): {"up": "Down", "down": "Up"}.get(m.get("direction") or "up")
                   for m in model.get("arpeggios", [])}
    free_text_at = {(m["bar"], m["staff"], m.get("voice", 0), m["event"]): m["text"] for m in model.get("free_text", [])}
    expected_dynamics = {}
    for staff in staff_order:
        currents = {}
        for bar in model["bars"]:
            for voice_index, events in enumerate(staff_voices(bar, staff)):
                current = currents.get(voice_index, "mf")
                for index, _ in enumerate(events):
                    current = dynamic_at.get((bar["no"], staff, voice_index, index), current)
                    expected_dynamics[(bar["no"], staff, voice_index, index)] = current
                currents[voice_index] = current
    direction_expected = defaultdict(list)
    for item in (model.get("master") or {}).get("directions") or []:
        name = item["direction"]
        if name.startswith("Target"):
            direction_expected[item["bar"]].append(("Target", name[len("Target"):]))
        elif name.startswith("JumpDa"):
            # alphaTab model names use "DalSegno"; the GPIF <Jump> text drops the "l" ("DaSegno"...).
            rest = name[len("JumpDa"):]
            direction_expected[item["bar"]].append(("Jump", "Da" + (rest[1:] if rest.startswith("lS") else rest)))
        else:
            errors.append(f"unknown master direction {name} at bar {item['bar']}")
    section_expected = {}
    for item in (model.get("master") or {}).get("sections") or []:
        section_expected[item["bar"]] = (item.get("marker") or "", item.get("text") or "")
    triplet_expected = {}
    for item in (model.get("master") or {}).get("tripletFeels") or []:
        for bar_no in range(item.get("from", 1), item.get("to", len(model["bars"])) + 1):
            triplet_expected[bar_no] = item["value"]
    stats = defaultdict(int)
    actual_ties = []
    legato_seq = {}
    checked_tunings = set()
    if len(masterbars) != len(model["bars"]):
        errors.append(f"master bar count {len(masterbars)} != model {len(model['bars'])}")
    for index, expected_bar in enumerate(model["bars"]):
        if index >= len(masterbars):
            break
        masterbar = masterbars[index]
        if text(masterbar, "Time") != expected_bar["time"]:
            errors.append(f"bar {expected_bar['no']}: time {text(masterbar, 'Time')} != {expected_bar['time']}")
        accidental_count = int(text(masterbar, "Key/AccidentalCount", "0"))
        if accidental_count != expected_bar["key"]["accidentals"]:
            errors.append(f"bar {expected_bar['no']}: key accidentals {accidental_count} != {expected_bar['key']['accidentals']}")
        actual_fermatas = []
        for f in masterbar.findall("Fermatas/Fermata"):
            frac = text(f, "Offset", "0/1") or "0/1"
            try:
                if "/" in frac:
                    num, den = frac.split("/")
                    fticks = round(int(num) * 960 / int(den))
                else:
                    fticks = round(float(frac) * 960)
            except (ValueError, ZeroDivisionError):
                fticks = -1
            actual_fermatas.append((fticks, text(f, "Type", "Medium")))
        expected_fermatas = sorted((f.get("offset", 0), f.get("type", "Medium"))
                                   for f in (model.get("master", {}).get("fermatas") or [])
                                   if f["bar"] == expected_bar["no"])
        if sorted(actual_fermatas) != expected_fermatas:
            errors.append(f"bar {expected_bar['no']}: fermatas {sorted(actual_fermatas)} != {expected_fermatas}")
        actual_directions = [(d.tag, (d.text or "").strip()) for d in masterbar.findall("Directions/*")]
        if sorted(actual_directions) != sorted(direction_expected.get(expected_bar["no"], [])):
            errors.append(f"bar {expected_bar['no']}: directions {sorted(actual_directions)} != "
                          f"{sorted(direction_expected.get(expected_bar['no'], []))}")
        section_el = masterbar.find("Section")
        actual_section = (text(section_el, "Letter", ""), text(section_el, "Text", "")) if section_el is not None else None
        if actual_section != section_expected.get(expected_bar["no"]):
            errors.append(f"bar {expected_bar['no']}: section {actual_section} != {section_expected.get(expected_bar['no'])}")
        actual_feel = text(masterbar, "TripletFeel", "NoTripletFeel")
        want_feel = triplet_expected.get(expected_bar["no"], "NoTripletFeel")
        if actual_feel != want_feel:
            errors.append(f"bar {expected_bar['no']}: triplet feel {actual_feel} != {want_feel}")
        bar_ids = text(masterbar, "Bars", "").split()
        if len(bar_ids) != len(staff_order):
            errors.append(f"bar {expected_bar['no']}: expected {len(staff_order)} staff bars, got {bar_ids}")
            continue
        for staff_index, staff in enumerate(staff_order):
            bar = bars[bar_ids[staff_index]]
            transposition = staff_setting(model, staff, "transposition", 0)
            tuning = staff_tuning(model, staff)
            if staff_index not in checked_tunings:
                checked_tunings.add(staff_index)
                actual_tuning = staff_tunings[staff_index] if staff_index < len(staff_tunings) else None
                if actual_tuning is not None and actual_tuning != tuning:
                    errors.append(f"staff {staff_index} ({staff}): tuning {actual_tuning} != expected {tuning}")
            clef_name = (expected_bar.get("clef") or {}).get(staff) or staff_clef(model, staff)
            expected_clef = CLEF_XML.get(clef_name)
            if expected_clef is None:
                errors.append(f"bar {expected_bar['no']} {staff}: unsupported model clef {clef_name}")
            elif text(bar, "Clef") != expected_clef:
                errors.append(f"bar {expected_bar['no']} {staff}: clef {text(bar, 'Clef')} != {expected_clef}")
            slots = text(bar, "Voices", "").split()
            while len(slots) < 4:
                slots.append("-1")
            expected_voices = staff_voices(expected_bar, staff)
            for voice_index, expected_events in enumerate(expected_voices):
                vlabel = f"bar {expected_bar['no']} {staff} v{voice_index}"
                vid = slots[voice_index] if voice_index < len(slots) else "-1"
                if vid == "-1":
                    if expected_events and all(e["kind"] == "rest" for e in expected_events):
                        num, den = [int(v) for v in expected_bar["time"].split("/")]
                        if sum(model_ticks(e) for e in expected_events) == 3840 * num // den:
                            stats["beats"] += len(expected_events)
                            continue
                    errors.append(f"{vlabel}: empty voice")
                    continue
                actual_beats = [beats[bid] for bid in text(voices[vid], "Beats", "").split()]
                for event_index, beat in enumerate(actual_beats):
                    legato = beat.find("Legato")
                    legato_seq.setdefault((staff, voice_index), []).append(
                        (expected_bar["no"], event_index, legato is not None and legato.get("origin") == "true"))

                if len(actual_beats) != len(expected_events):
                    errors.append(f"{vlabel}: beat count {len(actual_beats)} != {len(expected_events)}")
                    continue
                total = 0
                for event_index, (beat, event) in enumerate(zip(actual_beats, expected_events)):
                    stats["beats"] += 1
                    total += beat_ticks(beat)
                    rhythm = rhythms[beat.find("Rhythm").get("ref")]
                    if not event.get("grace"):
                        # grace beats are written with a fixed grace note value (16th / 8th), not the model's duration
                        if rhythm["note"] != DUR_NAME[event["dur"]]:
                            errors.append(f"{vlabel} beat {event_index}: duration {rhythm['note']} != {event['dur']}")
                        if rhythm["dots"] != event.get("dots", 0):
                            errors.append(f"{vlabel} beat {event_index}: dots mismatch")
                        tuplet = rhythm["tuplet"]
                        if event.get("tuplet"):
                            if not tuplet or [int(tuplet["num"]), int(tuplet["den"])] != event["tuplet"]:
                                errors.append(f"{vlabel} beat {event_index}: tuplet mismatch")
                        elif tuplet:
                            errors.append(f"{vlabel} beat {event_index}: unexpected tuplet")
                    if (beat.find("GraceNotes") is not None) != bool(event.get("grace")):
                        errors.append(f"{vlabel} beat {event_index}: grace mismatch")
                    if event.get("grace"):
                        principal = expected_events[event_index + 1] if event_index + 1 < len(expected_events) else None
                        pticks = model_ticks(principal) if principal is not None and not principal.get("grace") else None
                        gticks = rhythm_ticks(rhythm)
                        if pticks is not None and gticks >= pticks:
                            errors.append(f"{vlabel} beat {event_index}: grace rhythm {rhythm['note']} ({gticks} ticks) not shorter than principal ({pticks})")
                        stats["graces"] = stats.get("graces", 0) + 1
                    note_ids = [nid for nid in text(beat, "Notes", "").split() if nid]
                    direction = ottava_at.get((expected_bar["no"], staff, voice_index, event_index))
                    shift = 12 if direction == "up" else -12 if direction == "down" else 0
                    actual_ottava = text(beat, "Ottavia")
                    expected_ottava = "8va" if direction == "up" else "8vb" if direction == "down" else None
                    if actual_ottava != expected_ottava:
                        errors.append(f"{vlabel} beat {event_index}: ottava {actual_ottava} != {expected_ottava}")
                    if text(beat, "Hairpin") != hairpin_at.get((expected_bar["no"], staff, voice_index, event_index)):
                        errors.append(f"{vlabel} beat {event_index}: hairpin mismatch")
                    expected_free_text = free_text_at.get((expected_bar["no"], staff, voice_index, event_index), "")
                    if (text(beat, "FreeText") or "") != expected_free_text:
                        errors.append(f"{vlabel} beat {event_index}: free text {text(beat, 'FreeText')!r} != {expected_free_text!r}")
                    actual_arpeggio = text(beat, "Arpeggio")
                    expected_arpeggio_text = arpeggio_at.get((expected_bar["no"], staff, voice_index, event_index))
                    if actual_arpeggio != expected_arpeggio_text:
                        errors.append(f"{vlabel} beat {event_index}: arpeggio {actual_arpeggio} != {expected_arpeggio_text}")
                    if expected_arpeggio_text and not event.get("grace"):
                        # Printed score has no roll speed: the builder spreads the chord over a quarter of
                        # the event's ticks (alphaTab brushDuration), capped at an eighth note, and GP
                        # stores that time in 480/quarter ticks: max(30, min(240, ticks / 8)) on the
                        # audit's 960/quarter ticks.
                        arp_prop = next((p for p in beat.findall("XProperties/XProperty")
                                         if p.get("id") == "687931393"), None)
                        got_arp_dur = int(text(arp_prop, "Int", "-1")) if arp_prop is not None else None
                        want_arp_dur = max(30, min(240, round(beat_ticks(beat) / 8)))
                        if got_arp_dur != want_arp_dur:
                            errors.append(f"{vlabel} beat {event_index}: arpeggio duration {got_arp_dur} != {want_arp_dur}")
                    actual_dynamic = DYN_NAME.get(text(beat, "Dynamic"))
                    if actual_dynamic != expected_dynamics[(expected_bar["no"], staff, voice_index, event_index)]:
                        errors.append(f"{vlabel} beat {event_index}: dynamic {actual_dynamic} != {expected_dynamics[(expected_bar['no'], staff, voice_index, event_index)]}")
                    if event["kind"] == "rest":
                        if note_ids:
                            errors.append(f"{vlabel} beat {event_index}: expected rest")
                        continue
                    if len(note_ids) != len(event["notes"]):
                        errors.append(f"{vlabel} beat {event_index}: note count mismatch")
                        continue
                    actual_midis = []
                    actual_masks = []
                    for note_id in note_ids:
                        note = notes[note_id]
                        accent = note.find("Accent")
                        actual_masks.append(int(accent.text) if accent is not None and (accent.text or "").strip() else 0)
                        props = properties(note)
                        try:
                            midi = int(props["Midi"][1])
                            string = int(props["String"][1])
                            fret = int(props["Fret"][1])
                        except (KeyError, TypeError, ValueError) as exc:
                            errors.append(f"{vlabel} beat {event_index}: missing Midi/String/Fret ({exc})")
                            continue
                        actual_midis.append(midi)
                        stats["notes"] += 1
                        if not 0 <= string < len(tuning) or tuning[string] + fret != midi:
                            errors.append(f"{vlabel} beat {event_index}: String/Fret {string}/{fret} incompatible with Midi {midi}")
                        else:
                            stats["positions_ok"] += 1
                        concert = note.find('./Properties/Property[@name="ConcertPitch"]/Pitch')
                        transposed = note.find('./Properties/Property[@name="TransposedPitch"]/Pitch')
                        if concert is not None and pitch_midi(concert) != midi:
                            errors.append(f"{vlabel} beat {event_index}: ConcertPitch != Midi")
                        if transposed is not None and pitch_midi(transposed) != midi - shift - transposition:
                            errors.append(f"{vlabel} beat {event_index}: TransposedPitch != written pitch")
                        if transposed is not None:
                            step = transposed.findtext("Step")
                            acc_text = (transposed.findtext("Accidental") or "").strip()
                            alter = {"": 0, "#": 1, "##": 2, "x": 2, "b": -1, "bb": -2}.get(acc_text)
                            source = next((n for n in event["notes"]
                                           if n.get("letter") and n["midi"] + shift + transposition == midi), None)
                            if source is not None:
                                stats["spelled"] += 1
                                if step != source["letter"] or alter != source["acc"]:
                                    errors.append(f"{vlabel} beat {event_index}: written spelling {step}{acc_text} != source {source['letter']}{source['acc']}")
                        tie = note.find("Tie")
                        if tie is not None:
                            if tie.get("origin") == "true":
                                actual_ties.append(("from", expected_bar["no"], staff, midi - shift - transposition))
                            if tie.get("destination") == "true":
                                actual_ties.append(("to", expected_bar["no"], staff, midi - shift - transposition))
                    expected_midis = sorted(note["midi"] + shift + transposition for note in event["notes"])
                    if sorted(actual_midis) != expected_midis:
                        errors.append(f"{vlabel} beat {event_index}: Midi {sorted(actual_midis)} != {expected_midis}")
                    accent_bits = {None: 0, "normal": 8, "heavy": 4, "tenuto": 16}
                    expected_masks = sorted((1 if note.get("staccato") else 0) | accent_bits.get(note.get("accent"), 0)
                                            for note in event["notes"])
                    if sorted(actual_masks) != expected_masks:
                        errors.append(f"{vlabel} beat {event_index}: Accent bits {sorted(actual_masks)} != {expected_masks}")
                expected_total = sum(model_ticks(event) for event in expected_events)
                if total != expected_total:
                    errors.append(f"{vlabel}: GPIF ticks {total} != model {expected_total}")
    expected_ties = []
    for tie in model.get("ties", []):
        expected_ties.append(("from", tie["from"]["bar"], tie["from"]["staff"], tie["from"]["midi"]))
        expected_ties.append(("to", tie["to"]["bar"], tie["to"]["staff"], tie["to"]["midi"]))
    if sorted(actual_ties) != sorted(expected_ties):
        from collections import Counter
        missing = sorted((Counter(expected_ties) - Counter(actual_ties)).elements())
        extra = sorted((Counter(actual_ties) - Counter(expected_ties)).elements())
        errors.append(f"tie flags differ: actual {len(actual_ties)}, expected {len(expected_ties)}; "
                      f"missing {missing[:4]}, extra {extra[:4]}")
    # Slurs are GPIF <Legato origin="true"/> chains: every beat from the source up to (not including)
    # the destination carries origin="true". Two slurs that meet on one beat (one ends there, the
    # next starts there) form one continuous chain in Guitar Pro, so compare origin beats as a set.
    expected_origin = set()
    for slur in model.get("slurs", []):
        if not all(slur.get(k) is not None for k in ("from_bar", "to_bar", "from_staff", "to_staff",
                                                     "from_midi", "to_midi", "from_x", "to_x")):
            warnings.append(f"slur without resolved endpoints not compared: {slur}")
            continue
        ends = []
        for side in ("from", "to"):
            bar_no, staff = slur[f"{side}_bar"], slur[f"{side}_staff"]
            midi, x = slur[f"{side}_midi"], slur[f"{side}_x"]
            expect_voice = slur.get(f"{side}_voice")
            found = None
            for voice_index, events in enumerate(staff_voices(model["bars"][bar_no - 1], staff)):
                if expect_voice is not None and voice_index != expect_voice:
                    continue
                for event_index, event in enumerate(events):
                    if event["kind"] == "note" and any(n["midi"] == midi and abs(n.get("cx", x) - x) < 2
                                                       for n in event["notes"]):
                        found = (staff, voice_index, bar_no, event_index)
                        break
                if found:
                    break
            if found is None:
                errors.append(f"slur endpoint not found in model: {slur}")
            ends.append(found)
        if not all(ends):
            continue
        (staff, voice_index, from_bar, from_event), (to_staff, to_voice, to_bar, to_event) = ends
        if staff != to_staff or voice_index != to_voice:
            errors.append(f"slur endpoints on different staff voices: {slur}")
            continue
        seq = []
        for bar in model["bars"]:
            if not from_bar <= bar["no"] <= to_bar:
                continue
            voices_bar = staff_voices(bar, staff)
            events = voices_bar[voice_index] if voice_index < len(voices_bar) else [None]  # padded rest
            seq.extend((bar["no"], event_index) for event_index in range(len(events)))
        if (from_bar, from_event) not in seq or (to_bar, to_event) not in seq:
            errors.append(f"slur beat range not found in model: {slur}")
            continue
        first, last = seq.index((from_bar, from_event)), seq.index((to_bar, to_event))
        if last <= first:
            errors.append(f"slur destination is not after its source: {slur}")
            continue
        expected_origin.update((staff, voice_index, b, e) for b, e in seq[first:last])
    actual_origin = {(staff, voice_index, b, e) for (staff, voice_index), seq in legato_seq.items()
                     for b, e, origin in seq if origin}
    actual_slurs = []
    for (staff, voice_index), seq in legato_seq.items():
        k = 0
        while k < len(seq):
            if seq[k][2] and (k == 0 or not seq[k - 1][2]):
                j = k
                while j + 1 < len(seq) and seq[j + 1][2]:
                    j += 1
                if j + 1 < len(seq):
                    actual_slurs.append((staff, voice_index, seq[k][0], seq[k][1], seq[j + 1][0], seq[j + 1][1]))
                k = j + 1
            else:
                k += 1
    if actual_origin != expected_origin:
        missing = sorted(expected_origin - actual_origin)
        extra = sorted(actual_origin - expected_origin)
        errors.append(f"slur legato beats differ: actual {len(actual_origin)}, expected {len(expected_origin)}; "
                      f"missing {missing[:4]}, extra {extra[:4]}")
    actual_pedals = []
    for automation in root.findall("./Tracks/Track/Automations/Automation"):
        if text(automation, "Type") == "SustainPedal":
            actual_pedals.append((int(text(automation, "Bar")), float(text(automation, "Position")), text(automation, "Value")))
    expected_pedals = [(m["bar"] - 1, m["ratio"], "0 1" if m["type"] == "down" else "0 3") for m in model.get("pedals", [])]
    if len(actual_pedals) != len(expected_pedals):
        errors.append(f"pedal count {len(actual_pedals)} != {len(expected_pedals)}")
    else:
        key = lambda item: (item[0], round(item[1], 4), item[2])
        for actual, expected in zip(sorted(actual_pedals, key=key), sorted(expected_pedals, key=key)):
            if actual[0] != expected[0] or abs(actual[1] - expected[1]) > 0.002 or actual[2] != expected[2]:
                errors.append(f"pedal mismatch {actual} != {expected}")
    # Tempo automation GPIF value is "<N> <R>": N = printed BPM of note value R (reference index into
    # alphaTab's [1, .5, 1, 1.5, 2, 3]: 1 eighth, 2 quarter, 3 dotted quarter, 4 half, 5 dotted half).
    tempo_ref = {"eighth": 1, "quarter": 2, "dotted_quarter": 3, "half": 4, "dotted_half": 5}
    actual_tempos = [(int(text(a, "Bar")), float(text(a, "Position", "0") or 0), text(a, "Value"), text(a, "Text", "") or "")
                     for a in root.findall("./MasterTrack/Automations/Automation") if text(a, "Type") == "Tempo"]
    expected_tempos = [dict(t) for t in (model.get("tempo") or [])]
    if not any(t["bar"] == 1 for t in expected_tempos):
        expected_tempos.insert(0, {"bar": 1, "bpm": 120})  # builder inserts an initial 120 when none is printed at bar 1
    if len(actual_tempos) != len(expected_tempos):
        errors.append(f"tempo count {len(actual_tempos)} != {len(expected_tempos)}")
    else:
        actual_sorted = sorted(actual_tempos, key=lambda t: (t[0], t[1]))
        expected_sorted = sorted(expected_tempos, key=lambda t: (t["bar"], t.get("ratio", 0)))
        for actual, expected in zip(actual_sorted, expected_sorted):
            bpm = expected["bpm"]
            bpm_text = str(int(bpm)) if float(bpm).is_integer() else str(bpm)
            want_value = f"{bpm_text} {tempo_ref[expected.get('note') or 'quarter']}"
            want_ratio = expected.get("ratio", 0)
            if actual[0] != expected["bar"] - 1 or abs(actual[1] - want_ratio) > 0.002 or actual[2] != want_value:
                errors.append(f"tempo mismatch {actual} != {expected}")
            elif actual[3] != (expected.get("text") or ""):
                errors.append(f"tempo text mismatch at bar {expected['bar']}: {actual[3]!r} != {expected.get('text') or ''!r}")
    gp_tracks = root.findall("./Tracks/Track")
    if len(gp_tracks) != len(parts):
        errors.append(f"track count {len(gp_tracks)} != model {len(parts)}")
    for track_index, (part, track) in enumerate(zip(parts, gp_tracks)):
        name = text(track, "Name", "")
        if name != part["name"]:
            errors.append(f"track {track_index}: name {name!r} != {part['name']!r}")
        if part.get("shortName") and text(track, "ShortName", "") != part["shortName"]:
            errors.append(f"track {track_index}: short name {text(track, 'ShortName', '')!r} != {part['shortName']!r}")
        transposition = part.get("transposition", 0)
        want_octave = transposition // 12
        want_chromatic = transposition - want_octave * 12
        got_octave = text(track, "Transpose/Octave", "0")
        got_chromatic = text(track, "Transpose/Chromatic", "0")
        if str(want_octave) != got_octave or str(want_chromatic) != got_chromatic:
            errors.append(f"track {track_index}: transposition {got_chromatic}/{got_octave} "
                          f"!= {want_chromatic}/{want_octave}")
        want_program = part.get("program", 0)
        if want_program == 0 and text(track, "AudioEngineState", "") != "RSE":
            errors.append(f"track {track_index} ({part['name']}): missing RSE AudioEngineState; GP 8 piano playback patch missing")
        prog = text(track, "Sounds/Sound/MIDI/Program", "")
        if prog.strip() and not prog.startswith("0;") and int(prog) != want_program:
            errors.append(f"track {track_index}: MIDI program {prog} != {want_program}")
        first_staff = part["staves"][0]["staff"] if part["staves"] else None
        wanted_lyrics = expected_track_lyrics(model, first_staff) if first_staff else []
        got_lyrics = [{"start": int(text(line, "Offset", "0") or 0), "text": text(line, "Text", "") or ""}
                      for line in track.findall("./Lyrics/Line")]
        if got_lyrics != wanted_lyrics:
            errors.append(f"track {track_index}: lyrics {got_lyrics} != {wanted_lyrics}")
    return {"pass": not errors, "errors": errors, "warnings": warnings, "stats": dict(stats),
            "ties": len(actual_ties), "slurs": len(actual_slurs), "pedal_markers": len(actual_pedals),
            "tempo_marks": len(actual_tempos),
            "directions": sum(len(v) for v in direction_expected.values()),
            "sections": len(section_expected), "triplet_feel_bars": len(triplet_expected)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gp")
    parser.add_argument("model")
    parser.add_argument("--out")
    args = parser.parse_args()
    model = json.loads(open(args.model, encoding="utf-8").read())
    if model.get("format") != "guitar-pro-pdf-score/1":
        parser.error("Expected guitar-pro-pdf-score/1 model")
    report = audit(args.gp, model)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
    print(("PASS" if report["pass"] else "FAIL") + f": {report['stats'].get('beats', 0)} beats, {report['stats'].get('notes', 0)} notes, {len(report['errors'])} errors")
    for error in report["errors"][:40]:
        print("  ERROR " + error)
    return 0 if report["pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
