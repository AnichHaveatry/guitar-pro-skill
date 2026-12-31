"""Assemble calibrated vector atoms into the guitar-pro-pdf-score/1 model."""
from __future__ import annotations

import itertools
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


def _bar_staff_names(bar):
    names = list((bar.get("staff") or {}).keys())
    for name in (bar.get("voices") or {}):
        if name not in names:
            names.append(name)
    return names


def _staff_event_lists(bar, staff):
    voices = (bar.get("voices") or {}).get(staff)
    if isinstance(voices, list) and voices:
        return voices
    return [bar.get("staff", {}).get(staff, [])]


def _iter_staff_voices(bar):
    for staff in _bar_staff_names(bar):
        for vi, events in enumerate(_staff_event_lists(bar, staff)):
            yield staff, vi, events


def validate_model(model):
    errors = []
    warnings = list(model.get("warnings", []))
    for bar in model["bars"]:
        expected = meter_ticks(bar["time"])
        for staff in _bar_staff_names(bar):
            voices = _staff_event_lists(bar, staff)
            for vi, events in enumerate(voices):
                total = sum(event_ticks(e) for e in events)
                if total != expected:
                    label = f"bar {bar['no']} {staff}" + (f" v{vi}" if len(voices) > 1 else "")
                    errors.append(f"{label}: tick sum {total} != {expected} ({bar['time']})")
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


def _system_staves(system):
    staves = system.get("staves") or [system["top"], system["bot"]]
    names = system.get("staff_names") or (["treble", "bass"] if len(staves) == 2
                                          else [f"staff{i + 1}" for i in range(len(staves))])
    return names, staves


def _staff_for_y(system, y):
    # Nearest staff by vertical distance to the staff band; ties keep the upper staff.
    names, staves = _system_staves(system)
    best = None
    for name, box in zip(names, staves):
        d = 0.0 if box["top"] <= y <= box["bot"] else min(abs(y - box["top"]), abs(y - box["bot"]))
        if best is None or d < best[0] - 1e-9:
            best = (d, name)
    return best[1]


def _staff_box(system, staff):
    names, staves = _system_staves(system)
    return staves[names.index(staff)]


def _staff_index(system, staff):
    names, _ = _system_staves(system)
    return names.index(staff)


# Diatonic index (octave * 7 + C..B letter) of the bottom and top staff line of each clef.
STAFF_LINES = {"treble": (30, 38), "bass": (18, 26), "alto": (24, 32), "tenor": (22, 30)}
CLEF_TOP_DIA = {"treble": 38, "bass": 26, "alto": 32, "tenor": 30}
CLEF_BOTTOM_DIA = {"treble": 30, "bass": 18, "alto": 24, "tenor": 22}


def ledger_lines(dia, clef):
    bottom, top = STAFF_LINES.get(clef, STAFF_LINES["treble"])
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
            notes = [note for events in _staff_event_lists(bar, staff) for event in events
                     if event["kind"] == "note" for note in event.get("notes", [])]
            if len(set(sequence)) < 2 or not notes:
                continue
            start = sequence[0]
            other = "treble" if start != "treble" else "bass"
            def cost(clef):
                lines = [ledger_lines(n["oct"] * 7 + LETTERS.index(n["letter"]), clef) for n in notes]
                return max(lines), sum(lines)
            chosen = other if cost(other) < cost(start) else start
            bar["clef"][staff] = chosen
            warnings.append(f"bar {bar['no']} {staff}: clef changes {'->'.join(sequence)} inside the bar; "
                            f"one clef per bar kept ({chosen}, ledger lines max {cost(chosen)[0]} "
                            f"vs {cost(start if chosen == other else other)[0]})")


def _stem_system_index(systems, stem, head_cy):
    """System that owns a stem: the one whose staff span the stem overlaps most; gap-only stems
    fall to the nearest span."""
    lo = min(stem["y0"], stem["y1"], head_cy)
    hi = max(stem["y0"], stem["y1"], head_cy)
    best, best_score = 0, None
    for idx, system in enumerate(systems):
        staves = _system_staves(system)[1]
        top, bot = staves[0]["top"], staves[-1]["bot"]
        overlap = max(0.0, min(hi, bot) - max(lo, top))
        gap = max(0.0, top - hi, lo - bot)
        score = (overlap, -gap)
        if best_score is None or score > best_score:
            best, best_score = idx, score
    return best


def _in_system_y(page_systems, index, y, space):
    system = page_systems[index]
    prev = page_systems[index - 1] if index else None
    nxt = page_systems[index + 1] if index + 1 < len(page_systems) else None
    lo = ((prev["staves"][-1]["bot"] + system["staves"][0]["top"]) / 2
          if prev is not None else system["staves"][0]["top"] - 7 * space)
    hi = ((system["staves"][-1]["bot"] + nxt["staves"][0]["top"]) / 2
          if nxt is not None else system["staves"][-1]["bot"] + 7 * space)
    return lo < y < hi


def extract_page_events(page, rulebook, warnings):
    atoms, systems = page["atoms"], page["systems"]
    space = staff_space_for_page([s for sys in systems for s in _system_staves(sys)[1]])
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
        names, staves = _system_staves(system)
        for x in system.get("boundaries", []):
            boundary_x.append((x, staves[0]["top"] - 2 * space, staves[-1]["bot"] + space))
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
            _, si, _ = best
            head["stem"] = si
            stems[si]["heads"].append(hi)
        elif head["kind"] != "whole":
            warnings.append(f"page {page['number'] + 1}: head atom {hi} has no stem")
    # A chord stem points away from the chord's centre of gravity, not away from whichever head
    # was attached last: decide the direction once all heads of the stem are known.
    for si, stem in stems.items():
        if stem["heads"]:
            cy = sum(heads[h]["cy"] for h in stem["heads"]) / len(stem["heads"])
            stem["dir"] = "down" if (stem["y1"] - cy) > (cy - stem["y0"]) else "up"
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
        if labels[bi].intersection({"flag", "flag_sixteenth"}):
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
    # Some renderers draw an unbeamed note's flag as a detached glyph shaped exactly like a rest.
    # A rest-shaped glyph whose vertical span contains an unbeamed stem's free end at the same x is
    # that stem's flag, never a rest.
    for rest in list(rests):
        if rest["dur"] not in ("eighth", "16th"):
            continue
        atom = atoms[rest["atom"]]
        for stem in stems.values():
            if not stem["heads"] or stem["beams"] or stem["flags"] or not stem["dir"]:
                continue
            if abs(atom["nx"] - stem["x"]) > space * 0.2:
                continue
            free = stem["y1"] if stem["dir"] == "down" else stem["y0"]
            if atom["ny"] - space * 0.4 <= free <= atom["xy"] + space * 0.4:
                stem["flags"].append(rest["atom"])
                stem["detached_flag"] = rest["dur"]
                rests.remove(rest)
                break
    output = []
    for si, system in enumerate(systems):
        staff_names, _ = _system_staves(system)
        for bar_spec in system.get("bars", []):
            record = {"page": page["number"], "sys": si, "x0": bar_spec["x0"], "x1": bar_spec["x1"],
                      "staff": {name: [] for name in staff_names}}
            for stem in stems.values():
                if not (record["x0"] < stem["x"] < record["x1"]) or not stem["heads"]:
                    continue
                staff_heads = [heads[h] for h in stem["heads"]]
                avg_cy = sum(h["cy"] for h in staff_heads) / len(staff_heads)
                # Long ledger-line notes can sit past the mid-gap between two systems (a bass octave
                # far below the staff, a high run above the next staff); the system whose staff span
                # the stem overlaps owns it.
                if _stem_system_index(systems, stem, avg_cy) != si:
                    continue
                st = _staff_for_y(system, avg_cy)
                beam_count = len(stem["beams"])
                if beam_count:
                    dur = {1: "eighth", 2: "16th", 3: "32nd", 4: "64th"}.get(beam_count)
                    if dur is None:
                        warnings.append(f"page {page['number'] + 1}: unsupported {beam_count}-beam stem {stem['atom']}")
                        continue
                elif stem["flags"]:
                    dur = "16th" if (stem.get("detached_flag") == "16th"
                                     or any("flag_sixteenth" in labels[fi] for fi in stem["flags"])) else "eighth"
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
                    staff = _staff_box(system, st)
                    # Whole rests hang below the second staff line; half rests sit above the middle line.
                    whole_distance = abs(atom["ny"] - (staff["top"] + staff["space"]))
                    half_distance = abs(atom["xy"] - (staff["top"] + 2 * staff["space"]))
                    dur = "whole" if whole_distance < half_distance else "half"
                rdots = sorted([d for d in dots if atom["xx"] <= d["nx"] <= atom["xx"] + space * 1.6
                                and abs(_cy(d) - rest["cy"]) <= space * 0.8], key=lambda d: d["nx"])
                count, expected = 0, None
                for dot in rdots:
                    if expected is None or abs(dot["nx"] - expected) <= space * 0.16:
                        count += 1
                        expected = dot["nx"] + space * 0.54
                record["staff"][st].append({"kind": "rest", "dur": dur, "dots": count, "x": rest["x"],
                                            "atom": rest["atom"], "grace": False})
            for st in staff_names:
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
                    if event["kind"] != "note":
                        continue
                    event["dots"] = 0
                    for head in event.get("heads", []):
                        atom = atoms[head["atom"]]
                        # A dot beside a note on a line is shifted into the adjacent space, up to ~0.5 space off the head centre.
                        candidates = sorted([d for d in dots if atom["xx"] + 1 <= d["nx"] <= atom["xx"] + space * 1.2
                                             and abs(_cy(d) - head["cy"]) <= space * 0.62], key=lambda d: d["nx"])
                        count, expected = 0, None
                        for dot in candidates:
                            if expected is None or abs(dot["nx"] - expected) <= space * 0.16:
                                count += 1
                                expected = dot["nx"] + space * 0.54
                        event["dots"] = max(event["dots"], count)
                events.sort(key=lambda e: (e["x"], e.get("stem") or 0))
            output.append(record)
    return output, labels


def _key_for_system(system, staff, atoms, labels, space):
    key_glyphs = []
    for i, atom in enumerate(atoms):
        labs = labels[i]
        kind = "sharp" if "sharp" in labs else "flat" if "flat" in labs else None
        if not kind:
            continue
        if not (staff["x0"] - space <= atom["nx"] < staff["x0"] + space * 12):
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


def _clef_defaults(staves):
    if len(staves) == 2:
        return ["treble", "bass"]
    return ["treble"] * len(staves)


def _assign_system_clefs(system, atoms, labels, space):
    """Clef glyphs of one system mapped to staff names, sorted by x."""
    names, staves = _system_staves(system)
    out = {name: [] for name in names}
    top_y = staves[0]["top"] - 4 * space
    bot_y = staves[-1]["bot"] + 4 * space
    x0 = min(s["x0"] for s in staves) - 4 * space
    x1 = max(s["x1"] for s in staves) + 4 * space
    for i, atom in enumerate(atoms):
        kind = "treble" if "treble_clef" in labels[i] else "bass" if "bass_clef" in labels[i] else None
        if not kind:
            continue
        cy = _cy(atom)
        if not (top_y <= cy <= bot_y and x0 <= atom["nx"] <= x1):
            continue
        # nearest staff by centre
        best = min(range(len(staves)), key=lambda k: abs(cy - (staves[k]["top"] + staves[k]["bot"]) / 2))
        out[names[best]].append({"x": atom["nx"], "xx": atom["xx"], "cy": cy, "kind": kind})
    for name in out:
        out[name].sort(key=lambda c: c["x"])
    return out


def _clef_at(staff_clefs, x, default_clef):
    clef = default_clef
    for candidate in staff_clefs:
        if candidate["x"] < x:
            clef = candidate["kind"]
    return clef


def resolve_pitches(page_records, page_data, rulebook, warnings):
    resolved = []
    global_number = 0
    arcs = []
    # Precompute per-page labels, clefs, keys and carried clefs across systems/pages.
    page_ctx = {}
    running_clefs = {}
    for page in page_data:
        atoms, systems = page["atoms"], page["systems"]
        space = staff_space_for_page([s for sys in systems for s in _system_staves(sys)[1]])
        labels = [rulebook.labels_for(a, space) for a in atoms]
        ctx = {"space": space, "labels": labels, "clefs": {}, "keys": {}, "base_clef": {},
               "midkeys": {}, "cur_keys": {}}
        last_keys = {}
        recs_by_sys = {}
        for r in page_records:
            if r["page"] == page["number"]:
                recs_by_sys.setdefault(r["sys"], []).append(r)
        for si, system in enumerate(systems):
            names, staves = _system_staves(system)
            defaults = _clef_defaults(staves)
            seqs = _assign_system_clefs(system, atoms, labels, space)
            ctx["clefs"][si] = seqs
            for idx, (st, box) in enumerate(zip(names, staves)):
                ctx["keys"][(si, st)] = _key_for_system(system, box, atoms, labels, space)
                # A key signature printed again inside the system (mid-system key change) starts at
                # a bar boundary: look for a >=2 glyph sharp/flat cluster just right of each later
                # bar's x0, measured against that staff's box.
                for r in recs_by_sys.get(si, [])[1:]:
                    rbox = dict(box, x0=r["x0"], x1=r["x1"])
                    k_acc, k_ids = _key_for_system(system, rbox, atoms, labels, space)
                    if k_acc and len(k_ids) >= 2:
                        ctx["midkeys"][(si, r["x0"], st)] = (k_acc, k_ids)
                seq = seqs[st]
                if seq and seq[0]["x"] <= box["x0"] + 8 * space:
                    base = seq[0]["kind"]
                else:
                    base = running_clefs.get(st, defaults[idx])
                ctx["base_clef"][(si, st)] = base
                running_clefs[st] = seq[-1]["kind"] if seq else base
                acc, _ = ctx["keys"][(si, st)]
                if acc == 0 and last_keys.get(st):
                    ctx["keys"][(si, st)] = (last_keys[st], ctx["keys"][(si, st)][1])
                else:
                    last_keys[st] = acc
        page_ctx[page["number"]] = ctx
    for page in page_data:
        atoms, systems = page["atoms"], page["systems"]
        records = [r for r in page_records if r["page"] == page["number"]]
        ctx = page_ctx[page["number"]]
        space, labels = ctx["space"], ctx["labels"]
        for record in records:
            global_number += 1
            system = systems[record["sys"]]
            names, staves = _system_staves(system)
            si = record["sys"]
            for st in names:
                mk = ctx["midkeys"].get((si, record["x0"], st))
                if mk and mk[0] != ctx["cur_keys"].get((si, st), ctx["keys"][(si, st)][0]):
                    ctx["cur_keys"][(si, st)] = mk[0]
                    if st == names[0]:
                        warnings.append(f"bar {global_number}: mid-system key signature change to "
                                        f"{mk[0]} accidentals")
            key_acc = ctx["cur_keys"].get((si, names[0]), ctx["keys"][(si, names[0])][0])
            bar = {"no": global_number, "page": record["page"], "sys": si,
                   "x0": record["x0"], "x1": record["x1"], "time": "4/4",
                   "key": {"accidentals": key_acc, "mode": "Major"}, "clef": {}, "staff": {}}
            staff_keys = {st: ctx["cur_keys"].get((si, st), ctx["keys"][(si, st)][0]) for st in names}
            if len(set(staff_keys.values())) > 1:
                warnings.append(f"bar {bar['no']}: staves carry different key signatures "
                                f"{staff_keys}; GP stores one key per bar, using the first staff")
            acc_by_staff = {st: [] for st in names}
            stop_y0 = staves[0]["top"] - 6 * space
            stop_y1 = staves[-1]["bot"] + 6 * space
            key_ids_union = set()
            for st in names:
                key_ids_union |= ctx["keys"][(si, st)][1]
                mid = ctx["midkeys"].get((si, record["x0"], st))
                if mid:
                    key_ids_union |= mid[1]
            for i, atom in enumerate(atoms):
                if i in key_ids_union:
                    continue
                values = [ACC_VALUE[label] for label in labels[i] if label in ACC_VALUE]
                if not values:
                    continue
                cy = _cy(atom)
                if not (stop_y0 < cy < stop_y1):
                    continue
                if not (record["x0"] - 1.0 * space <= atom["nx"] < record["x1"] + 1.0 * space):
                    continue
                st = _staff_for_y(system, cy)
                if st in acc_by_staff:
                    acc_by_staff[st].append({"x": atom["nx"], "xx": atom["xx"], "cy": cy, "value": values[0]})
            for idx, st in enumerate(names):
                staff = _staff_box(system, st)
                key_acc_staff = staff_keys[st]
                base_clef = ctx["base_clef"][(si, st)]
                # A cue clef printed just left of the barline (courtesy clef) applies to this bar:
                # keep clefs whose right edge reaches into the bar start.
                staff_clefs = [c for c in ctx["clefs"][si][st]
                               if c.get("xx", c["x"]) >= staff["x0"] - 1.5 * space]
                accidental_atoms = acc_by_staff[st]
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
                        clef = base_clef
                        for candidate in staff_clefs:
                            if candidate["x"] < head["cx"]:
                                clef = candidate["kind"]
                        if not clef_sequence or clef_sequence[-1] != clef:
                            clef_sequence.append(clef)
                        base = CLEF_TOP_DIA.get(clef, CLEF_TOP_DIA["treble"])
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
                            if key_acc_staff >= 0:
                                value = 1 if letter in SHARP_ORDER[:key_acc_staff] else 0
                            else:
                                value = -1 if letter in FLAT_ORDER[:-key_acc_staff] else 0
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
                bar["staff"][st] = output_events
                bar["clef"][st] = clef_sequence[0] if clef_sequence else base_clef
                if len(clef_sequence) > 1:
                    bar.setdefault("midbar_clefs", {})[st] = clef_sequence
            # A printed tuplet digit belongs to one group on one staff: pick the single best group
            # across the system's staves by horizontal distance, then vertical distance to the staff centre.
            for i, atom in enumerate(atoms):
                if "tuplet_3" not in labels[i] or not (record["x0"] < atom["nx"] < record["x1"]):
                    continue
                if not (staves[0]["top"] - 5 * space < _cy(atom) < staves[-1]["bot"] + 5 * space):
                    continue
                cx = _cx(atom)
                best = None
                for st, staff in zip(names, staves):
                    events = bar["staff"][st]
                    same = [k for k, e in enumerate(events) if e["kind"] == "note" and e["dur"] == "16th"]
                    for k in range(len(same) - 2):
                        group = same[k:k + 3]
                        if group[2] - group[1] != 1 or group[1] - group[0] != 1:
                            continue
                        xs = [events[n]["x"] for n in group]
                        if xs[0] - 2.4 * space <= cx <= xs[2] + 2.4 * space:
                            distance = (abs((xs[0] + xs[2]) / 2 - cx)
                                        + abs((staff["top"] + staff["bot"]) / 2 - _cy(atom)) * 0.25)
                            if best is None or distance < best[0]:
                                best = (distance, st, group)
                if best:
                    for k in best[2]:
                        bar["staff"][best[1]][k]["tuplet"] = [3, 2]
            resolved.append(bar)
        for atom in atoms:
            if atom["op"] == "B*" and atom["nc"] == 2 and len(atom["pts"]) >= 4:
                pts = atom["pts"]
                arcs.append({"page": page["number"], "atom": atom["index"], "x0": atom["nx"], "x1": atom["xx"],
                             "ye": pts[0][1], "ye1": pts[3][1] if len(pts) > 3 else pts[0][1],
                             "above": pts[1][1] < pts[0][1]})
    return resolved, arcs


def resolve_ties(bars, arcs, page_data=None):
    # A tie joins two consecutive events of one staff with the same pitch; every other arc is a slur,
    # even when both ends share a pitch (a phrase slur that starts and ends on the same note).
    # Slur tips of long phrases float above/below the staff instead of touching the notehead, so an
    # endpoint that misses the tight head band is matched by x to the top note (arc above) or bottom
    # note (arc below) of the stack there. A slur broken by a system break arrives as two half-arcs:
    # outgoing at the right system edge and incoming at the next system's music start; pair them.
    ordered = sorted(bars, key=lambda b: b["no"])
    notes, timelines = [], {}
    for bar in ordered:
        for staff, events in bar["staff"].items():
            timeline = timelines.setdefault(staff, [])
            for event_index, event in enumerate(events):
                if event["kind"] != "note":
                    timeline.append(None)
                    continue
                midis = frozenset(n["midi"] for n in event["notes"])
                timeline.append((bar["no"], event_index, midis))
                for note in event["notes"]:
                    notes.append({"page": bar["page"], "sys": bar["sys"], "bar": bar["no"], "staff": staff,
                                  "event": event_index, "seq": len(timeline) - 1, "note": note})
    pages = {page["number"]: page for page in (page_data or [])}

    def space_of(page_number):
        systems = pages.get(page_number, {}).get("systems", [])
        return staff_space_for_page([s for sys in systems for s in _system_staves(sys)[1]]) if systems else 25.0

    def match_band(page_number, x, ye, slack, space, sys_index=None):
        best = None
        for entry in notes:
            if entry["page"] != page_number or (sys_index is not None and entry["sys"] != sys_index):
                continue
            note = entry["note"]
            dx = abs(note["cx"] - x)
            if dx > 1.5 * space or not (note["hy0"] - slack * space <= ye <= note["hy1"] + slack * space):
                continue
            inside = 0.0 if note["hy0"] <= ye <= note["hy1"] else min(abs(ye - note["hy0"]), abs(ye - note["hy1"]))
            # Pretend a notehead is a horizontal band: a vertical miss inside the slack is worse than
            # a few pixels of horizontal offset (overlapping chord bands otherwise steal tie arcs).
            cost = dx + 4.0 * inside
            if best is None or cost < best[0]:
                best = (cost, entry)
        return best[1] if best else None

    def match_x(page_number, x, ye, space, above, staff_hint=None, sys_index=None):
        # Slur tips sit above (over-slur) or below (under-slur) the notehead, within the same system.
        def side_ok(entry):
            dy = entry["note"]["cy"] - ye
            return 0 <= dy <= 6.5 * space if above else 0 >= dy >= -6.5 * space
        near = [e for e in notes if e["page"] == page_number and abs(e["note"]["cx"] - x) <= 2.6 * space
                and (staff_hint is None or e["staff"] == staff_hint)
                and (sys_index is None or e["sys"] == sys_index) and side_ok(e)]
        if not near:
            return None
        dx = min(abs(e["note"]["cx"] - x) for e in near)
        stack = [e for e in near if abs(e["note"]["cx"] - x) <= dx + 0.15 * space]
        return (min if above else max)(stack, key=lambda e: e["note"]["cy"])

    def endpoint(page_number, x, ye, space, above, staff_hint=None, sys_index=None):
        for slack in (0.5, 1.05):
            hit = match_band(page_number, x, ye, slack, space, sys_index)
            if hit is not None:
                return hit
        return match_x(page_number, x, ye, space, above, staff_hint, sys_index)

    def system_index(page_number, ye, space):
        systems = pages.get(page_number, {}).get("systems", [])
        for i, system in enumerate(systems):
            names, staves = _system_staves(system)
            top_y = staves[0]["top"]
            bot_y = staves[-1]["bot"]
            if i > 0:
                top_y = (systems[i - 1]["staves"][-1]["bot"] + top_y) / 2
            else:
                top_y -= 7 * space
            if i + 1 < len(systems):
                bot_y = (bot_y + systems[i + 1]["staves"][0]["top"]) / 2
            else:
                bot_y += 7 * space
            if top_y < ye < bot_y:
                return i
        return None

    def next_system(key):
        page_number, si = key
        systems = pages.get(page_number, {}).get("systems", [])
        if si + 1 < len(systems):
            return (page_number, si + 1)
        return (page_number + 1, 0) if pages.get(page_number + 1, {}).get("systems") else None

    def consecutive(left, right):
        # No rest or same-pitch note between the two heads on that staff. Other voices of a merged
        # staff list may sit between them without breaking the tie.
        if left["staff"] != right["staff"] or right["seq"] <= left["seq"]:
            return False
        timeline = timelines[left["staff"]]
        midi = left["note"]["midi"]
        for k in range(left["seq"] + 1, right["seq"]):
            if timeline[k] is None or midi in timeline[k][2]:
                return False
        return True

    def slur_entry(pg, x0, x1, left, right):
        return {"page": pg, "x0": round(x0, 2), "x1": round(x1, 2),
                "from_bar": left["bar"] if left else None, "to_bar": right["bar"] if right else None,
                "from_staff": left["staff"] if left else None, "to_staff": right["staff"] if right else None,
                "from_midi": left["note"]["midi"] if left else None, "to_midi": right["note"]["midi"] if right else None,
                "from_x": round(left["note"]["cx"], 2) if left else None,
                "to_x": round(right["note"]["cx"], 2) if right else None}

    tie_pairs, slur_items, pending_out, pending_in, unresolved = [], [], [], [], []
    seen_arc = set()
    for arc in sorted(arcs, key=lambda a: (a["page"], round(a["x0"]), round(a["x1"]), round(a["ye"]))):
        key = (arc["page"], round(arc["x0"]), round(arc["x1"]), round(arc["ye"]))
        if key in seen_arc:
            continue
        seen_arc.add(key)
        pg, x0, x1, ye, above = arc["page"], arc["x0"], arc["x1"], arc["ye"], arc["above"]
        ye_left, ye_right = ye, arc.get("ye1", ye)
        space = space_of(pg)
        systems = pages.get(pg, {}).get("systems", [])
        si = system_index(pg, (ye_left + ye_right) / 2, space)
        left = endpoint(pg, x0, ye_left, space, above, sys_index=si)
        right = endpoint(pg, x1, ye_right, space, above, left["staff"] if left else None, si)
        if left is None and right is not None:
            left = endpoint(pg, x0, ye_left, space, above, right["staff"], si)
        if left is not None and right is not None:
            if left["staff"] == right["staff"] and left["note"]["midi"] == right["note"]["midi"] and consecutive(left, right):
                tie_pairs.append((left, right))
            else:
                slur_items.append((pg, x0, x1, left, right))
        elif left is not None and si is not None and x1 >= systems[si]["staves"][0]["x1"] - 2.0 * space:
            pending_out.append({"arc": arc, "note": left, "sys": (pg, si)})
        elif right is not None and si is not None and x0 <= systems[si]["staves"][0]["x0"] + 9.0 * space:
            pending_in.append({"arc": arc, "note": right, "sys": (pg, si)})
        elif left is not None or right is not None:
            slur_items.append((pg, x0, x1, left, right))
        elif si is None:
            unresolved.append({"page": pg, "x0": round(x0, 2), "x1": round(x1, 2), "reason": "arc outside any system"})
        else:
            unresolved.append({"page": pg, "x0": round(x0, 2), "x1": round(x1, 2), "reason": "no note at either arc end"})

    for out in pending_out:
        want = next_system(out["sys"])
        partner = next((inn for inn in pending_in if "paired" not in inn and inn["sys"] == want), None)
        left = out["note"]
        if partner is not None:
            partner["paired"] = True
            right = partner["note"]
            if left["staff"] == right["staff"] and left["note"]["midi"] == right["note"]["midi"] and consecutive(left, right):
                tie_pairs.append((left, right))
            else:
                slur_items.append((out["arc"]["page"], out["arc"]["x0"], partner["arc"]["x1"], left, right))
            continue
        next_bar = next((b for b in ordered if b["no"] > left["bar"]
                         and (b["page"] != left["page"] or b["sys"] > left["sys"])), None)
        dest = None
        if next_bar is not None:
            for event in next_bar["staff"][left["staff"]]:
                match = next((n for n in event.get("notes", []) if n["midi"] == left["note"]["midi"]), None) if event["kind"] == "note" else None
                if match:
                    dest = {"page": next_bar["page"], "bar": next_bar["no"], "staff": left["staff"], "note": match}
                    break
        if dest is not None:
            tie_pairs.append((left, dest))
        else:
            unresolved.append({"page": out["arc"]["page"], "x0": round(out["arc"]["x0"], 2), "x1": round(out["arc"]["x1"], 2),
                               "reason": f"outgoing arc from bar {left['bar']} has no same-pitch continuation"})
    for inn in pending_in:
        if "paired" in inn:
            continue
        right = inn["note"]
        prev_bar = next((b for b in ordered if b["no"] == right["bar"] - 1), None)
        source = None
        if prev_bar is not None and prev_bar["page"] == right["page"]:
            for event in reversed(prev_bar["staff"][right["staff"]]):
                match = next((n for n in event.get("notes", []) if n["midi"] == right["note"]["midi"]), None) if event["kind"] == "note" else None
                if match:
                    source = {"page": prev_bar["page"], "bar": prev_bar["no"], "staff": right["staff"], "note": match}
                    break
        if source is not None:
            tie_pairs.append((source, right))
        else:
            unresolved.append({"page": inn["arc"]["page"], "x0": round(inn["arc"]["x0"], 2), "x1": round(inn["arc"]["x1"], 2),
                               "reason": f"incoming arc into bar {right['bar']} has no same-pitch source"})

    resolved_ties, slurs, seen_tie, seen_slur = [], [], set(), set()
    for left, right in sorted(tie_pairs, key=lambda pair: (pair[0]["bar"], pair[0]["note"]["cx"])):
        if left["bar"] == right["bar"] and abs(left["note"]["cx"] - right["note"]["cx"]) < 1:
            continue
        tie_key = (left["bar"], left["staff"], left["note"]["midi"], round(left["note"]["cx"], 1),
                   right["bar"], right["staff"], right["note"]["midi"], round(right["note"]["cx"], 1))
        if tie_key in seen_tie:
            continue
        seen_tie.add(tie_key)
        resolved_ties.append({"from": {"bar": left["bar"], "staff": left["staff"],
                                       "midi": left["note"]["midi"], "x": left["note"]["cx"]},
                              "to": {"bar": right["bar"], "staff": right["staff"],
                                     "midi": right["note"]["midi"], "x": right["note"]["cx"]}})
    for pg, x0, x1, left, right in sorted(slur_items, key=lambda s: (s[0], round(s[1], 1), round(s[2], 1))):
        entry = slur_entry(pg, x0, x1, left, right)
        slur_key = (entry["page"], round(entry["x0"], 1), round(entry["x1"], 1), entry["from_bar"],
                    entry["from_midi"], entry["to_bar"], entry["to_midi"])
        if slur_key in seen_slur:
            continue
        seen_slur.add(slur_key)
        slurs.append(entry)
    return resolved_ties, slurs, unresolved


def _pickup_meter(bar):
    # A short first bar that every staff/voice fills exactly is an anacrusis; express its tick total
    # as a reduced fraction of a whole note (480 ticks -> 1/8).
    sums = [sum(event_ticks(e) for e in events)
            for staff in _bar_staff_names(bar) for events in _staff_event_lists(bar, staff)]
    if len(sums) < 2 or len(set(sums)) != 1:
        return None
    ticks = sums[0]
    if ticks <= 0 or ticks >= 3840 or ticks % DUR_TICKS["64th"]:
        return None
    for den in (1, 2, 4, 8, 16, 32, 64):
        if ticks * den % 3840:
            continue
        num = ticks * den // 3840
        if num < den:
            return f"{num}/{den}"
    return None


def infer_meters(bars, requested="auto"):
    if requested != "auto":
        for bar in bars:
            bar["time"] = requested
        return []
    scores = {}
    for ticks, meter in METER_CANDIDATES:
        scores[meter] = sum(1 for bar in bars for staff in _bar_staff_names(bar)
                            for events in _staff_event_lists(bar, staff)
                            if sum(event_ticks(e) for e in events) == ticks)
    default = max(scores, key=scores.get) if bars and max(scores.values()) else "4/4"
    mixed = [m for m in ("4/4", "12/8") if scores.get(m, 0) >= max(2, len(bars) // 5)]
    warnings = []
    for bar in bars:
        bar["time"] = default
        if len(mixed) == 2:
            sums = [sum(event_ticks(e) for e in events)
                    for staff in _bar_staff_names(bar) for events in _staff_event_lists(bar, staff)]
            if sums and all(t == 3840 for t in sums):
                bar["time"] = "4/4"
            elif sums and all(t == 5760 for t in sums):
                bar["time"] = "12/8"
    if default == "3/4":
        warnings.append("3/4 and 6/8 have identical tick capacity; confirm the printed time signature")
    pickup = _pickup_meter(bars[0]) if bars else None
    if pickup:
        bars[0]["time"] = pickup
        warnings.append(f"bar {bars[0]['no']}: pickup measure -> time {pickup}")
    staff_bars = sum(len(_bar_staff_names(b)) for b in bars)
    if bars and scores[default] < staff_bars:
        warnings.append(f"Only {scores[default]} staff-bars exactly support inferred meter {default}; review tick failures")
    if len(mixed) == 2:
        warnings.append("Mixed 4/4 and 12/8 inferred from tick totals; confirm bar-level time signatures")
    return warnings


def _gap_pitch(system, staff_name, cy, key_acc, clef=None):
    box = _staff_box(system, staff_name)
    clef = clef or ("treble" if staff_name == "treble" else "bass")
    base = CLEF_TOP_DIA.get(clef, 38)
    dia = base - round((cy - box["top"]) / box["space"] * 2)
    letter, octave = LETTERS[dia % 7], dia // 7
    if key_acc >= 0:
        value = 1 if letter in SHARP_ORDER[:key_acc] else 0
    else:
        value = -1 if letter in FLAT_ORDER[:-key_acc] else 0
    return {"midi": 12 * (octave + 1) + SEMI[dia % 7] + value, "name": _note_name(letter, value, octave),
            "letter": letter, "oct": octave, "acc": value, "clef": staff_name}


def rebalance_gap_notes(bars, page_data, warnings):
    # A note on ledger lines far below the treble staff (or far above the bass staff) can sit in
    # the gap between the staves, so the y-midpoint staff test files it under the wrong staff. When
    # one staff is short and the other overfull, move the gap notes whose tick total closes both
    # staves and re-derive their pitch in the destination clef. Only an unambiguous move is taken,
    # and only for classic two-staff (treble/bass) systems.
    systems = {(page["number"], si): system for page in page_data for si, system in enumerate(page["systems"])}
    for bar in bars:
        names = _bar_staff_names(bar)
        if names != ["treble", "bass"] or (bar.get("voices")):
            continue
        cap = meter_ticks(bar["time"])
        totals = {st: sum(event_ticks(e) for e in bar["staff"][st]) for st in ("treble", "bass")}
        if totals["treble"] == cap and totals["bass"] == cap:
            continue
        system = systems.get((bar["page"], bar["sys"]))
        if not system:
            continue
        staves = _system_staves(system)[1]
        if len(staves) != 2:
            continue
        top_bot, bot_top, space = staves[0]["bot"], staves[1]["top"], system["space"]
        def in_gap(event):
            return all(top_bot + 0.4 * space < note["cy"] < bot_top - 0.4 * space for note in event.get("notes", []))
        solutions = []
        for st, other in (("treble", "bass"), ("bass", "treble")):
            idxs = [i for i, e in enumerate(bar["staff"][st]) if e["kind"] == "note" and in_gap(e)]
            for count in (1, 2, 3, 4):
                for combo in itertools.combinations(idxs, count):
                    moved = sum(event_ticks(bar["staff"][st][i]) for i in combo)
                    if totals[st] - moved == cap and totals[other] + moved == cap:
                        solutions.append((st, combo))
        if len(solutions) != 1:
            if solutions:
                warnings.append(f"bar {bar['no']}: {len(solutions)} ways to move gap notes between staves close the meter; left unchanged")
            continue
        st, combo = solutions[0]
        other = "bass" if st == "treble" else "treble"
        key_acc = bar["key"]["accidentals"]
        for i in reversed(combo):
            event = bar["staff"][st].pop(i)
            for note in event["notes"]:
                note.update(_gap_pitch(system, other, note["cy"], key_acc, bar["clef"].get(other)))
            event["notes"].sort(key=lambda n: n["midi"])
            event["staff_reassigned_from"] = st
            bar["staff"][other].append(event)
        bar["staff"][other].sort(key=lambda e: (e["x"], e.get("stem") or 0))
        warnings.append(f"bar {bar['no']}: moved {len(combo)} gap note event(s) from {st} to {other} to close the meter")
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
    warnings.extend(infer_meters(bars))
    rebalance_gap_notes(bars, page_data, warnings)
    ties, slurs, unresolved = resolve_ties(bars, arcs, page_data)
    proposals = []
    for page in page_data:
        space = staff_space_for_page([s for sys in page["systems"] for s in _system_staves(sys)[1]])
        proposals.extend(unclassified_clusters(page["atoms"], rulebook, space))
    if metadata is None:
        metadata = {}
    if page_data and page_data[0].get("systems"):
        names, _ = _system_staves(page_data[0]["systems"][0])
        metadata.setdefault("staves", names)
        if names != ["treble", "bass"] and "parts" not in metadata:
            groups = page_data[0]["systems"][0].get("part_groups") or [[i] for i in range(len(names))]
            parts = []
            for gi, grp in enumerate(groups):
                gstaves = [names[i] for i in grp if i < len(names)]
                is_piano = len(gstaves) == 2
                parts.append({"id": f"part{gi + 1}", "name": "Piano" if is_piano else f"Part {gi + 1}",
                              "program": 0, "transposition": 0, "staves": gstaves})
            metadata["parts"] = parts
    model = {"format": "guitar-pro-pdf-score/1", "meta": metadata, "bars": bars,
             "ties": ties, "slurs": slurs, "unresolved_arcs": unresolved, "proposals": proposals,
             "dynamics": [], "hairpins": [], "dims": [], "ottavas": [], "arpeggios": [],
             "pedals": [], "tempo": [], "master": {}, "warnings": warnings}
    return model
