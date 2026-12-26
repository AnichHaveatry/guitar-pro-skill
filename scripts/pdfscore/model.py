"""Assemble calibrated vector atoms into the guitar-pro-pdf-score/1 model."""
from __future__ import annotations

import math
from collections import Counter

from .atoms import calibrate_bars, staff_space_for_page, unclassified_clusters

DUR_TICKS = {"whole": 3840, "half": 1920, "quarter": 960, "eighth": 480,
             "16th": 240, "32nd": 120, "64th": 60}
LETTERS = "CDEFGAB"
SEMI = [0, 2, 4, 5, 7, 9, 11]
SHARP_ORDER = "FCGDAEB"
FLAT_ORDER = "BEADGCF"
METER_CANDIDATES = [(3840, "4/4"), (2880, "3/4"), (5760, "12/8"), (1920, "2/4")]
ACC_VALUE = {"sharp": 1, "double_sharp": 2, "flat": -1, "double_flat": -2, "natural": 0}


def event_ticks(event):
    if event.get("grace"):
        return 0
    ticks = DUR_TICKS[event["dur"]]
    dots = event.get("dots", 0)
    if dots == 1:
        ticks = ticks * 3 // 2
    elif dots == 2:
        ticks = ticks * 7 // 4
    if event.get("tuplet"):
        num, den = event["tuplet"]
        ticks = ticks * den // num
    return ticks


def meter_ticks(meter):
    num, den = [int(v) for v in meter.split("/")]
    return 3840 * num // den


def validate_model(model):
    errors = []
    warnings = list(model.get("warnings", []))
    for bar in model["bars"]:
        for staff, events in bar["staff"].items():
            total = sum(event_ticks(e) for e in events)
            expected = meter_ticks(bar["time"])
            if total != expected:
                errors.append(f"bar {bar['no']} {staff}: tick sum {total} != {expected} ({bar['time']})")
    for arc in model.get("unresolved_arcs", []):
        warnings.append(f"Unresolved arc at page {arc['page'] + 1}, x={arc['x0']}..{arc['x1']}")
    if model.get("proposals"):
        warnings.append(f"{len(model['proposals'])} unclassified glyph clusters need review")
    return {"pass": not errors, "errors": errors, "warnings": warnings}


def _w(atom):
    return atom["xx"] - atom["nx"]


def _h(atom):
    return atom["xy"] - atom["ny"]


def _cy(atom):
    return (atom["ny"] + atom["xy"]) / 2


def _cx(atom):
    return (atom["nx"] + atom["xx"]) / 2


def _beam_y_range_at(beam, x):
    pts = beam["pts"]
    if not pts:
        return beam["ny"], beam["xy"]
    if len(pts) == 5 and pts[0] == pts[-1]:
        pts = pts[:-1]
    ys = []
    for k in range(len(pts)):
        x1, y1 = pts[k]; x2, y2 = pts[(k + 1) % len(pts)]
        if (x1 - x) * (x2 - x) <= 0 and abs(x1 - x2) > 1e-6:
            t = (x - x1) / (x2 - x1)
            ys.append(y1 + t * (y2 - y1))
    return (min(ys), max(ys)) if ys else None


def _staff_for_y(system, y):
    mid = (system["top"]["bot"] + system["bot"]["top"]) / 2
    return "treble" if y < mid else "bass"


# Diatonic index (octave * 7 + C..B letter) of the bottom and top staff line of each clef.
STAFF_LINES = {"treble": (30, 38), "bass": (18, 26)}


def ledger_lines(dia, clef):
    bottom, top = STAFF_LINES[clef]
    if dia < bottom:
        return (bottom - dia) // 2
    if dia > top:
        return (dia - top) // 2
    return 0


def apply_midbar_clef_policy(bars, warnings):
    # Guitar Pro stores one clef per bar and staff, so a clef that changes inside a bar cannot be
    # reproduced. Keep the candidate clef with the smaller worst-case ledger stack (ties keep the
    # clef the bar starts in); the source sequence stays in midbar_clefs for review.
    for bar in bars:
        for staff, sequence in (bar.get("midbar_clefs") or {}).items():
            notes = [note for event in bar["staff"][staff] if event["kind"] == "note"
                     for note in event.get("notes", [])]
            if len(set(sequence)) < 2 or not notes:
                continue
            start, other = sequence[0], ("bass" if sequence[0] == "treble" else "treble")
            def cost(clef):
                lines = [ledger_lines(n["oct"] * 7 + LETTERS.index(n["letter"]), clef) for n in notes]
                return max(lines), sum(lines)
            chosen = other if cost(other) < cost(start) else start
            bar["clef"][staff] = chosen
            warnings.append(f"bar {bar['no']} {staff}: clef changes {'->'.join(sequence)} inside the bar; "
                            f"one clef per bar kept ({chosen}, ledger lines max {cost(chosen)[0]} "
                            f"vs {cost(start if chosen == other else other)[0]})")


def _in_system_y(page_systems, index, y, space):
    system = page_systems[index]
    lo = ((page_systems[index - 1]["bot"]["bot"] + system["top"]["top"]) / 2
          if index else system["top"]["top"] - 7 * space)
    hi = ((system["bot"]["bot"] + page_systems[index + 1]["top"]["top"]) / 2
          if index + 1 < len(page_systems) else system["bot"]["bot"] + 7 * space)
    return lo < y < hi


def extract_page_events(page, rulebook, warnings):
    atoms, systems = page["atoms"], page["systems"]
    space = staff_space_for_page([s for sys in systems for s in (sys["top"], sys["bot"])])
    labels = [rulebook.labels_for(a, space) for a in atoms]
    heads = {}
    for i, atom in enumerate(atoms):
        labs = labels[i]
        if not labs.intersection({"filled_head", "hollow_head", "whole_head", "grace_head"}):
            continue
        kind = "whole" if "whole_head" in labs else "filled"
        if "grace_head" in labs:
            kind = "grace"
        heads[i] = {"atom": i, "cx": _cx(atom), "cy": _cy(atom), "kind": kind,
                    "x": atom["nx"], "xx": atom["xx"], "y": atom["ny"], "xy": atom["xy"], "stem": None}
    for i, head in heads.items():
        if head["kind"] == "whole":
            continue
        atom = atoms[i]
        for j, other in enumerate(atoms):
            if "inner_ellipse" not in labels[j]:
                continue
            if abs(_cx(other) - head["cx"]) < space * 0.16 and abs(_cy(other) - head["cy"]) < space * 0.12:
                head["kind"] = "half"
                break
    boundary_x = []
    for system in systems:
        for x in system.get("boundaries", []):
            boundary_x.append((x, system["top"]["top"] - 2 * space, system["bot"]["bot"] + space))
    stems = {}
    for i, atom in enumerate(atoms):
        if "stem" not in labels[i] or _h(atom) < space * 1.9:
            continue
        if any(abs(atom["nx"] - x) < space * 0.12 and y0 <= atom["ny"] <= y1 for x, y0, y1 in boundary_x):
            continue
        stems[i] = {"atom": i, "x": atom["nx"], "y0": atom["ny"], "y1": atom["xy"],
                    "heads": [], "beams": [], "flags": [], "dir": None}
    for hi, head in heads.items():
        if head["kind"] == "whole":
            continue
        best = None
        for si, stem in stems.items():
            if abs(stem["x"] - head["xx"]) <= space * 0.14 and stem["y0"] <= head["cy"] + space * 0.4 and head["cy"] <= stem["y1"] + space * 0.56:
                candidate = (abs(stem["x"] - head["xx"]), si, "up")
                if stem["y0"] < head["cy"] and (best is None or candidate[0] < best[0]):
                    best = candidate
            if abs(stem["x"] - head["x"]) <= space * 0.14 and head["cy"] >= stem["y0"] - space * 0.56 and head["cy"] <= stem["y1"] + space * 0.4:
                candidate = (abs(stem["x"] - head["x"]), si, "down")
                if stem["y1"] > head["cy"] and (best is None or candidate[0] < best[0]):
                    best = candidate
        if best:
            _, si, direction = best
            head["stem"] = si
            stems[si]["heads"].append(hi)
            stems[si]["dir"] = direction
        elif head["kind"] != "whole":
            warnings.append(f"page {page['number'] + 1}: head atom {hi} has no stem")
    for bi, atom in enumerate(atoms):
        if "beam" in labels[bi]:
            for si, stem in stems.items():
                if not stem["dir"] or not (atom["nx"] - space * 0.16 <= stem["x"] <= atom["xx"] + space * 0.16):
                    continue
                yr = _beam_y_range_at(atom, min(max(stem["x"], atom["nx"]), atom["xx"]))
                if yr is None:
                    continue
                y0, y1 = yr
                if stem["dir"] == "up":
                    ok = stem["y0"] - space * 0.32 <= y0 <= stem["y0"] + space * 1.52 and y1 >= stem["y0"] - space * 0.32
                else:
                    ok = stem["y1"] - space * 1.52 <= y1 <= stem["y1"] + space * 0.32 and y0 <= stem["y1"] + space * 0.32
                if ok:
                    stem["beams"].append(bi)
        if "flag" in labels[bi]:
            for si, stem in stems.items():
                if abs(atom["nx"] - stem["x"]) < space * 0.4 and atom["ny"] <= stem["y1"] + space and atom["xy"] >= stem["y0"] - space:
                    stem["flags"].append(bi)
    dots = [a for i, a in enumerate(atoms) if "dot" in labels[i]]
    rests = []
    for i, atom in enumerate(atoms):
        labs = labels[i]
        dur = None
        if "rest_eighth" in labs:
            dur = "eighth"
        elif "rest_sixteenth" in labs:
            dur = "16th"
        elif "rest_quarter" in labs:
            dur = "quarter"
        elif "rest_block" in labs:
            dur = "block"
        if dur:
            rests.append({"atom": i, "x": atom["nx"], "cy": _cy(atom), "dur": dur})
    output = []
    for si, system in enumerate(systems):
        top, bot = system["top"], system["bot"]
        for bar_spec in system.get("bars", []):
            record = {"page": page["number"], "sys": si, "x0": bar_spec["x0"], "x1": bar_spec["x1"],
                      "staff": {"treble": [], "bass": []}}
            for stem in stems.values():
                if not (record["x0"] < stem["x"] < record["x1"]) or not stem["heads"]:
                    continue
                if not _in_system_y(systems, si, stem["y0"], space) or not _in_system_y(systems, si, stem["y1"], space):
                    continue
                staff_heads = [heads[h] for h in stem["heads"]]
                st = _staff_for_y(system, sum(h["cy"] for h in staff_heads) / len(staff_heads))
                beam_count = len(stem["beams"])
                if beam_count:
                    dur = {1: "eighth", 2: "16th", 3: "32nd", 4: "64th"}.get(beam_count)
                    if dur is None:
                        warnings.append(f"page {page['number'] + 1}: unsupported {beam_count}-beam stem {stem['atom']}")
                        continue
                elif stem["flags"]:
                    dur = "eighth"
                elif any(h["kind"] == "half" for h in staff_heads):
                    dur = "half"
                else:
                    dur = "quarter"
                grace = all(h["kind"] == "grace" for h in staff_heads)
                record["staff"][st].append({"kind": "note", "dur": dur, "dots": 0, "x": stem["x"],
                                            "dir": stem["dir"], "nb": beam_count, "grace": grace,
                                            "heads": staff_heads, "stem": stem["atom"]})
            for hi, head in heads.items():
                if head["kind"] != "whole" or not (record["x0"] < head["cx"] < record["x1"]):
                    continue
                if not _in_system_y(systems, si, head["cy"], space):
                    continue
                st = _staff_for_y(system, head["cy"])
                record["staff"][st].append({"kind": "note", "dur": "whole", "dots": 0, "x": head["cx"],
                                            "dir": None, "nb": 0, "grace": False, "heads": [head], "stem": None})
            for rest in rests:
                atom = atoms[rest["atom"]]
                if not (record["x0"] < rest["x"] < record["x1"]) or not _in_system_y(systems, si, rest["cy"], space):
                    continue
                st = _staff_for_y(system, rest["cy"])
                dur = rest["dur"]
                if dur == "block":
                    staff = system["top"] if st == "treble" else system["bot"]
                    # Whole rests hang below the second staff line; half rests sit above the middle line.
                    whole_distance = abs(atom["ny"] - (staff["top"] + staff["space"]))
                    half_distance = abs(atom["xy"] - (staff["top"] + 2 * staff["space"]))
                    dur = "whole" if whole_distance < half_distance else "half"
                record["staff"][st].append({"kind": "rest", "dur": dur, "dots": 0, "x": rest["x"],
                                            "atom": rest["atom"], "grace": False})
            for st in ("treble", "bass"):
                events = record["staff"][st]
                wholes = sorted([e for e in events if e["kind"] == "note" and e["dur"] == "whole"], key=lambda e: e["x"])
                groups = []
                for event in wholes:
                    if groups and event["x"] - groups[-1][-1]["x"] < space * 3.6:
                        groups[-1].append(event)
                    else:
                        groups.append([event])
                for group in groups:
                    if len(group) > 1:
                        group[0]["heads"] = [h for e in group for h in e["heads"]]
                        for event in group[1:]:
                            events.remove(event)
                for event in events:
                    event["dots"] = 0
                    for head in event.get("heads", []):
                        atom = atoms[head["atom"]]
                        candidates = sorted([d for d in dots if atom["xx"] + 1 <= d["nx"] <= atom["xx"] + space * 1.2
                                             and abs(_cy(d) - head["cy"]) <= space * 0.2], key=lambda d: d["nx"])
                        count, expected = 0, None
                        for dot in candidates:
                            if expected is None or abs(dot["nx"] - expected) <= space * 0.16:
                                count += 1
                                expected = dot["nx"] + space * 0.54
                        event["dots"] = max(event["dots"], count)
                events.sort(key=lambda e: (e["x"], e.get("stem") or 0))
            output.append(record)
    return output, labels


def _key_for_system(system, staff_name, atoms, labels, space):
    staff = system[staff_name]
    key_glyphs = []
    for i, atom in enumerate(atoms):
        labs = labels[i]
        kind = "sharp" if "sharp" in labs else "flat" if "flat" in labs else None
        if not kind:
            continue
        if not (staff["x0"] - space <= atom["nx"] < staff["x0"] + space * 10):
            continue
        if staff["top"] - space * 3 < _cy(atom) < staff["bot"] + space * 3:
            key_glyphs.append((atom["nx"], kind, i))
    groups = []
    for x, kind, i in sorted(key_glyphs):
        if groups and x - groups[-1][-1][0] < space * 0.6 and groups[-1][-1][1] == kind:
            groups[-1].append((x, kind, i))
        else:
            groups.append([(x, kind, i)])
    if not groups:
        return 0, set()
    kind = groups[0][0][1]
    count = len(groups)
    if count > 7:
        return 0, {g[2] for group in groups for g in group}
    accidentals = count if kind == "sharp" else -count
    order = SHARP_ORDER[:count] if kind == "sharp" else FLAT_ORDER[:count]
    return accidentals, {g[2] for group in groups for g in group}


def _note_name(letter, accidental, octave):
    suffix = "#" * accidental if accidental > 0 else "b" * (-accidental)
    return f"{letter}{suffix}{octave}"


def resolve_pitches(page_records, page_data, rulebook, warnings):
    resolved = []
    global_number = 0
    arcs = []
    for page in page_data:
        atoms, systems = page["atoms"], page["systems"]
        records = [r for r in page_records if r["page"] == page["number"]]
        space = staff_space_for_page([s for sys in systems for s in (sys["top"], sys["bot"])])
        labels = [rulebook.labels_for(a, space) for a in atoms]
        clefs = []
        for i, atom in enumerate(atoms):
            kind = "treble" if "treble_clef" in labels[i] else "bass" if "bass_clef" in labels[i] else None
            if kind:
                clefs.append({"x": atom["nx"], "kind": kind, "cy": _cy(atom)})
        key_cache = {}
        for si, system in enumerate(systems):
            for st in ("treble", "bass"):
                key_cache[(si, st)] = _key_for_system(system, "top" if st == "treble" else "bot", atoms, labels, space)
        for record in records:
            global_number += 1
            system = systems[record["sys"]]
            key_acc = key_cache[(record["sys"], "treble")][0]
            bar = {"no": global_number, "page": record["page"], "sys": record["sys"],
                   "x0": record["x0"], "x1": record["x1"], "time": "4/4",
                   "key": {"accidentals": key_acc, "mode": "Major"}, "clef": {}, "staff": {}}
            for st in ("treble", "bass"):
                staff = system["top"] if st == "treble" else system["bot"]
                _, key_atom_ids = key_cache[(record["sys"], st)]
                staff_clefs = sorted([c for c in clefs if staff["top"] - 3 * space < c["cy"] < staff["bot"] + 3 * space], key=lambda c: c["x"])
                accidental_atoms = []
                for i, atom in enumerate(atoms):
                    if i in key_atom_ids:
                        continue
                    values = [ACC_VALUE[label] for label in labels[i] if label in ACC_VALUE]
                    if values and staff["top"] - 7 * space < _cy(atom) < staff["bot"] + 7 * space:
                        accidental_atoms.append({"x": atom["nx"], "xx": atom["xx"], "cy": _cy(atom), "value": values[0]})
                previous = {}
                output_events = []
                clef_sequence = []
                for event in record["staff"][st]:
                    if event["kind"] == "rest":
                        output_events.append({k: v for k, v in event.items() if k in ("kind", "dur", "dots", "x", "atom", "grace")})
                        continue
                    notes = []
                    for head in sorted(event["heads"], key=lambda h: -h["cy"]):
                        atom = atoms[head["atom"]]
                        clef = "treble" if st == "treble" else "bass"
                        for candidate in staff_clefs:
                            if candidate["x"] < head["cx"]:
                                clef = candidate["kind"]
                        if not clef_sequence or clef_sequence[-1] != clef:
                            clef_sequence.append(clef)
                        base = 38 if clef == "treble" else 26
                        position = (head["cy"] - staff["top"]) / staff["space"]
                        dia = base - round(position * 2)
                        letter, octave = LETTERS[dia % 7], dia // 7
                        bound = None
                        for accidental in accidental_atoms:
                            if accidental["xx"] - 1 <= atom["nx"] <= accidental["xx"] + space * 1.6 and abs(accidental["cy"] - head["cy"]) <= space * 0.36:
                                if bound is None or accidental["x"] > bound["x"]:
                                    bound = accidental
                        if bound:
                            value = bound["value"]
                        elif (letter, octave) in previous:
                            value = previous[(letter, octave)]
                        else:
                            if key_acc >= 0:
                                value = 1 if letter in SHARP_ORDER[:key_acc] else 0
                            else:
                                value = -1 if letter in FLAT_ORDER[:-key_acc] else 0
                        previous[(letter, octave)] = value
                        midi = 12 * (octave + 1) + SEMI[dia % 7] + value
                        notes.append({"midi": midi, "name": _note_name(letter, value, octave),
                                      "letter": letter, "oct": octave, "acc": value, "clef": clef,
                                      "cx": head["cx"], "cy": head["cy"], "atom": head["atom"],
                                      "hx0": atom["nx"], "hx1": atom["xx"], "hy0": atom["ny"], "hy1": atom["xy"]})
                    notes.sort(key=lambda n: n["midi"])
                    output_events.append({"kind": "note", "dur": event["dur"], "dots": event.get("dots", 0),
                                          "tuplet": event.get("tuplet"), "grace": event.get("grace", False),
                                          "x": event["x"], "dir": event.get("dir"), "nb": event.get("nb", 0),
                                          "stem": event.get("stem"), "notes": notes})
                for i, atom in enumerate(atoms):
                    if "tuplet_3" not in labels[i] or not (record["x0"] < atom["nx"] < record["x1"]):
                        continue
                    if not (system["top"]["top"] - 5 * space < _cy(atom) < system["bot"]["bot"] + 5 * space):
                        continue
                    candidates = [k for k, e in enumerate(output_events) if e["kind"] == "note" and e["dur"] == "16th"]
                    best = None
                    for k in range(len(candidates) - 2):
                        group = candidates[k:k+3]
                        if group[2] - group[1] != 1 or group[1] - group[0] != 1:
                            continue
                        xs = [output_events[n]["x"] for n in group]
                        cx = _cx(atom)
                        if xs[0] - 2.4 * space <= cx <= xs[2] + 2.4 * space:
                            distance = abs((xs[0] + xs[2]) / 2 - cx)
                            if best is None or distance < best[0]:
                                best = (distance, group)
                    if best:
                        for k in best[1]:
                            output_events[k]["tuplet"] = [3, 2]
                bar["staff"][st] = output_events
                bar["clef"][st] = clef_sequence[0] if clef_sequence else ("treble" if st == "treble" else "bass")
                if len(clef_sequence) > 1:
                    bar.setdefault("midbar_clefs", {})[st] = clef_sequence
            resolved.append(bar)
        for atom in atoms:
            if atom["op"] == "B*" and atom["nc"] == 2 and len(atom["pts"]) >= 4:
                pts = atom["pts"]
                arcs.append({"page": page["number"], "atom": atom["index"], "x0": atom["nx"], "x1": atom["xx"],
                             "ye": pts[0][1], "above": pts[1][1] < pts[0][1]})
    return resolved, arcs


def resolve_ties(bars, arcs):
    heads = []
    for bar in bars:
        for staff, events in bar["staff"].items():
            for event in events:
                if event["kind"] == "note":
                    for note in event["notes"]:
                        heads.append({"page": bar["page"], "bar": bar["no"], "staff": staff, "note": note})
    ties, unresolved = [], []
    for arc in arcs:
        def candidates(x):
            result = []
            for head in heads:
                note = head["note"]
                if head["page"] != arc["page"] or abs(note["cx"] - x) > 26:
                    continue
                if arc["above"]:
                    ok = arc["ye"] - 4 <= note["hy0"] <= arc["ye"] + 26
                else:
                    ok = arc["ye"] - 26 <= note["hy1"] <= arc["ye"] + 4
                if ok:
                    edge = note["hy0"] if arc["above"] else note["hy1"]
                    target = arc["ye"] + 2 if arc["above"] else arc["ye"] - 2
                    result.append((abs(note["cx"] - x) + 2 * abs(edge - target), head))
            return [h for _, h in sorted(result, key=lambda item: item[0])]
        left, right = candidates(arc["x0"]), candidates(arc["x1"])
        if left and right and left[0]["note"]["midi"] == right[0]["note"]["midi"]:
            ties.append({"from": {"bar": left[0]["bar"], "staff": left[0]["staff"],
                                  "midi": left[0]["note"]["midi"], "x": left[0]["note"]["cx"]},
                         "to": {"bar": right[0]["bar"], "staff": right[0]["staff"],
                                "midi": right[0]["note"]["midi"], "x": right[0]["note"]["cx"]}})
        else:
            unresolved.append({"page": arc["page"], "x0": round(arc["x0"], 2), "x1": round(arc["x1"], 2),
                               "left_candidates": len(left), "right_candidates": len(right)})
    return ties, unresolved


def infer_meters(bars, requested="auto"):
    if requested != "auto":
        for bar in bars:
            bar["time"] = requested
        return []
    totals = []
    for bar in bars:
        totals.append(sum(sum(event_ticks(e) for e in events) for events in bar["staff"].values()))
    scores = {}
    for ticks, meter in METER_CANDIDATES:
        scores[meter] = sum(1 for bar in bars for events in bar["staff"].values()
                            if sum(event_ticks(e) for e in events) == ticks)
    default = max(scores, key=scores.get) if bars and max(scores.values()) else "4/4"
    mixed = [m for m in ("4/4", "12/8") if scores.get(m, 0) >= max(2, len(bars) // 5)]
    warnings = []
    for bar in bars:
        bar["time"] = default
        if len(mixed) == 2:
            sums = [sum(event_ticks(e) for e in events) for events in bar["staff"].values()]
            if sums and all(t == 3840 for t in sums):
                bar["time"] = "4/4"
            elif sums and all(t == 5760 for t in sums):
                bar["time"] = "12/8"
    if default == "3/4":
        warnings.append("3/4 and 6/8 have identical tick capacity; confirm the printed time signature")
    if bars and scores[default] < len(bars):
        warnings.append(f"Only {scores[default]} staff-bars exactly support inferred meter {default}; review tick failures")
    if len(mixed) == 2:
        warnings.append("Mixed 4/4 and 12/8 inferred from tick totals; confirm bar-level time signatures")
    return warnings


def build_score_model(page_data, rulebook, metadata=None):
    warnings = []
    all_records, labels_by_page = [], {}
    for page in page_data:
        records, labels = extract_page_events(page, rulebook, warnings)
        all_records.extend(records)
        labels_by_page[page["number"]] = labels
    bars, arcs = resolve_pitches(all_records, page_data, rulebook, warnings)
    apply_midbar_clef_policy(bars, warnings)
    ties, unresolved = resolve_ties(bars, arcs)
    warnings.extend(infer_meters(bars))
    proposals = []
    for page in page_data:
        space = staff_space_for_page([s for sys in page["systems"] for s in (sys["top"], sys["bot"])])
        proposals.extend(unclassified_clusters(page["atoms"], rulebook, space))
    model = {"format": "guitar-pro-pdf-score/1", "meta": metadata or {}, "bars": bars,
             "ties": ties, "unresolved_arcs": unresolved, "proposals": proposals,
             "dynamics": [], "hairpins": [], "dims": [], "ottavas": [], "arpeggios": [],
             "pedals": [], "tempo": [], "warnings": warnings}
    return model
