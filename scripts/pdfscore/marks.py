"""Extract performance marks onto an existing pdf-score model."""
from __future__ import annotations

from .atoms import staff_space_for_page
from .model import (_bar_staff_names, _cx, _cy, _h, _staff_box, _staff_event_lists,
                    _staff_for_y, _system_staves, _w, event_ticks, meter_ticks)


def _bar_at(model, page, system, x, y, space, x_slack=0.4, y_slack=7):
    candidates = [b for b in model["bars"] if b["page"] == page and b["sys"] == system
                  and b["x0"] - x_slack * space <= x <= b["x1"] + x_slack * space]
    if not candidates:
        return None
    return candidates[0]


def _system_for_y(page, y, space, above=7, below=7):
    best = None
    for i, system in enumerate(page["systems"]):
        names, staves = _system_staves(system)
        top_y, bot_y = staves[0]["top"], staves[-1]["bot"]
        if not (top_y - above * space < y < bot_y + below * space):
            continue
        d = 0.0 if top_y <= y <= bot_y else (top_y - y if y < top_y else y - bot_y)
        if best is None or d < best[0]:
            best = (d, i)
    return best[1] if best else None


def _nearest_bar(model, page, system, x, space, slack=2.5):
    bars = [b for b in model["bars"] if b["page"] == page and b["sys"] == system]
    exact = [b for b in bars if b["x0"] <= x < b["x1"]]
    if exact:
        return exact[-1]
    inside = [b for b in bars if b["x0"] - slack * space <= x <= b["x1"] + slack * space]
    if inside:
        return min(inside, key=lambda b: min(abs(x - b["x0"]), abs(x - b["x1"])))
    return min(bars, key=lambda b: min(abs(x - b["x0"]), abs(x - b["x1"]))) if bars else None


def _dynamics_staff(system, y):
    # Dynamics sit below the staff they govern: prefer the nearest staff whose bottom edge is
    # above the mark; a mark inside a staff belongs to that staff.
    names, staves = _system_staves(system)
    inside = [name for name, box in zip(names, staves) if box["top"] - 0.2 * system.get("space", 10) <= y <= box["bot"] + 0.6 * system.get("space", 10)]
    if inside:
        return inside[-1]
    above = [(y - box["bot"], name) for name, box in zip(names, staves) if box["bot"] <= y]
    if above:
        return min(above)[1]
    return _staff_for_y(system, y)


def _event_index(bar, staff, x, space):
    events = bar["staff"][staff]
    for i, event in enumerate(events):
        if event["x"] >= x - 2.2 * space:
            return i
    return max(0, len(events) - 1) if events else None


def _paired_m(atoms, labels, atom, space):
    # The m of mp/mf is printed left of the p/f; align either on the top edge (same baseline renderer)
    # or on the vertical centre (italic f rises above the m, so its top is lower than the m's top).
    return any("dynamic_m" in labels[j] and 0 < atom["nx"] - other["nx"] < space * 1.6
               and (abs(other["ny"] - atom["ny"]) < space * 0.48
                    or abs(_cy(other) - _cy(atom)) < space * 0.5)
               for j, other in enumerate(atoms))


def _paired_p(atoms, labels, index, space):
    # Some music fonts draw pp as two separate p glyphs on one baseline, ~1.5 spaces apart.
    atom = atoms[index]
    for j, other in enumerate(atoms):
        if j == index or "dynamic_p" not in labels[j] or _paired_m(atoms, labels, other, space):
            continue
        if 0.8 * space <= other["nx"] - atom["nx"] <= 2.2 * space and abs(_cy(other) - _cy(atom)) < 0.5 * space:
            return j
    return None


def _dash_period(atom):
    dash = atom.get("dash", "")
    if not dash.startswith("[") or dash.startswith("[]"):
        return None
    try:
        return float(dash[1:].split()[0])
    except ValueError:
        return None


def _attach_articulations(model, page, atoms, labels, systems, space, warnings):
    # Filled-path accents and staccato dots are placed above or below a chord, centred on it.
    for i, atom in enumerate(atoms):
        is_accent, is_staccato = "accent" in labels[i], "staccato_dot" in labels[i]
        if not (is_accent or is_staccato):
            continue
        system = _system_for_y(page, _cy(atom), space, above=6, below=6)
        if system is None:
            continue
        cx = _cx(atom)
        bar = _nearest_bar(model, page["number"], system, cx, space)
        if not bar:
            continue
        hit = None
        for staff in _bar_staff_names(bar):
            for ei, event in enumerate(bar["staff"][staff]):
                if event["kind"] != "note" or not event.get("notes"):
                    continue
                xs = [n["cx"] for n in event["notes"]]
                if abs(sum(xs) / len(xs) - cx) > space * 0.7:
                    continue
                top = min(n["cy"] for n in event["notes"])
                bottom = max(n["cy"] for n in event["notes"])
                gap = max(top - _cy(atom), _cy(atom) - bottom)
                if space * 0.45 <= gap <= space * (2.4 if is_accent else 1.6):
                    if hit is None or gap < hit[0]:
                        hit = (gap, event)
        if hit is None:
            kind = "accent" if is_accent else "staccato dot"
            warnings.append(f"bar {bar['no']}: {kind} atom at x={cx:.0f}, y={_cy(atom):.0f} has no note to attach to")
            continue
        for note in hit[1]["notes"]:
            if is_accent:
                note["accent"] = "normal"
            if is_staccato:
                note["staccato"] = True


def _coverage(model, page, system, staff, x0, x1, space):
    covered = []
    for bar in model["bars"]:
        if bar["page"] != page or bar["sys"] != system:
            continue
        voices = _staff_event_lists(bar, staff)
        for vi, events in enumerate(voices):
            for i, event in enumerate(events):
                if x0 <= event["x"] <= x1:
                    item = {"bar": bar["no"], "event": i}
                    if len(voices) > 1:
                        item["voice"] = vi
                    covered.append(item)
    return covered


def _dims_word_left(atoms, line, space):
    # cresc./dim. word letters sit just left of the dashed line on its baseline; the range starts at
    # the leftmost letter, not at the line. Walk left from the glyph nearest the line while the
    # letters stay contiguous.
    near = [a for a in atoms
            if a["op"] in ("f", "f*") and _w(a) <= 3.0 * space and _h(a) <= 2.2 * space
            and line["nx"] - 12 * space <= a["nx"] and a["xx"] <= line["nx"] - 0.1 * space
            and a["ny"] < line["ny"] + 0.4 * space and a["xy"] > line["ny"] - 1.6 * space]
    if not near:
        return None
    near.sort(key=lambda a: a["xx"])
    cluster = [near[-1]]
    for a in reversed(near[:-1]):
        if cluster[-1]["nx"] - a["xx"] <= 1.0 * space:
            cluster.append(a)
        else:
            break
    return min(a["nx"] for a in cluster)


def _dims_coverage(model, page, system, staff, x0, x1, space):
    # Every event of the staff framed between the word start and the dashed line's right end,
    # like the sustain pedal range (both staves of a grand staff are marked).
    covered = []
    for bar in model["bars"]:
        if bar["page"] != page or bar["sys"] != system:
            continue
        voices = _staff_event_lists(bar, staff)
        for vi, events in enumerate(voices):
            for i, event in enumerate(events):
                pos = min((note["cx"] for note in event.get("notes") or []), default=event["x"])
                if x0 - 0.05 * space <= pos <= x1 + 0.05 * space:
                    item = {"bar": bar["no"], "event": i}
                    if len(voices) > 1:
                        item["voice"] = vi
                    covered.append(item)
    return covered


def merge_pedal_changes(pedals):
    # A pedal change (release, then a new press on the same beat) keeps every note between the two
    # drawn spans under the pedal, but Guitar Pro keeps one pedal automation per position, so the
    # re-press was lost and the rest of the bar played without pedal. Merge the touching spans into
    # one continuous pedal from the first press to the last release.
    by_bar = {}
    for marker in pedals:
        by_bar.setdefault(marker["bar"], []).append(marker)
    merged = []
    for bar in sorted(by_bar):
        markers = sorted(by_bar[bar], key=lambda m: (m["ratio"], 0 if m["type"] == "up" else 1))
        k = 0
        while k < len(markers):
            if (k + 1 < len(markers) and markers[k]["type"] == "up" and markers[k + 1]["type"] == "down"
                    and abs(markers[k + 1]["ratio"] - markers[k]["ratio"]) < 1e-9):
                k += 2
                continue
            merged.append(markers[k])
            k += 1
    pedals[:] = merged


def _double_bars(model, page_data):
    # A thin pair of vertical strokes (gap about half a staff space) at a bar's right edge is a
    # section double barline. Wider pairs belong to repeat signs or the final barline.
    found = set()
    for page in page_data:
        atoms, systems = page["atoms"], page["systems"]
        space = staff_space_for_page([s for sys in systems for s in _system_staves(sys)[1]])
        verticals = [a for a in atoms if a["op"] in ("B", "S", "s", "b") and a["nc"] == 0 and a["nl"] == 1
                     and _w(a) < space * 0.16 and _h(a) >= space * 8]
        for si, system in enumerate(systems):
            sboxes = _system_staves(system)[1]
            top, bot = sboxes[0]["top"], sboxes[-1]["bot"]
            lines = sorted(a["nx"] for a in verticals if a["ny"] >= top - space * 0.4 and a["xy"] <= bot + space * 0.4)
            for bar in model["bars"]:
                if bar["page"] != page["number"] or bar["sys"] != si:
                    continue
                near = [x for x in lines if abs(x - bar["x1"]) <= space * 0.9]
                clusters = []
                for x in near:
                    if clusters and x - clusters[-1][-1] < space * 0.2:
                        clusters[-1].append(x)
                    else:
                        clusters.append([x])
                if len(clusters) == 2:
                    gap = sum(clusters[1]) / len(clusters[1]) - sum(clusters[0]) / len(clusters[0])
                    if 0.35 * space <= gap <= 0.62 * space:
                        found.add(bar["no"])
    return sorted(found)


def _has_end_hook(atoms, line, space):
    # A pedal that actually releases at the end of its line has a short vertical hook there; a line
    # that stops flush at the system edge without one carries the pedal on into the next line.
    return any(atom["op"] in ("B", "S", "s", "b") and atom["nc"] == 0 and atom["nl"] == 1
               and abs(atom["nx"] - line["xx"]) <= space * 0.15 and _w(atom) < space * 0.3
               and space * 0.6 <= _h(atom) <= space * 2
               and line["ny"] - space * 0.3 <= atom["xy"] <= line["ny"] + space * 0.3
               for atom in atoms)


def _next_event_index(bar, staff, x, space):
    # Marks that sit to the left of a beat (arpeggio, dynamics) belong to the first event at/right of them.
    for i, event in enumerate(bar["staff"][staff]):
        if event["x"] >= x - space * 0.3:
            return i
    return None


def _bar_anchors(bar, space):
    # Beat tick -> x range of the visible glyphs starting there, pooled over all staves/voices.
    # Pedal spans are measured in beats this way: a proportion of the bar's x width lands mid-beat
    # whenever the horizontal spacing is uneven (engraved scores space beats by their note values).
    groups = {}
    for staff in _bar_staff_names(bar):
        for events in _staff_event_lists(bar, staff):
            tick = 0
            for event in events:
                if event["kind"] == "note" and event.get("notes"):
                    x = min(note["cx"] for note in event["notes"])
                else:
                    x = event["x"] + space * 0.52
                groups.setdefault(tick, []).append(x)
                tick += event_ticks(event)
    return [(tick, min(groups[tick]), max(groups[tick])) for tick in sorted(groups)]


def _tick_down(anchors, x, space):
    group = 0
    for k, (_, left, _) in enumerate(anchors):
        if x >= left - space:
            group = k
    return anchors[group][0]


def _tick_up(anchors, x, space):
    group = -1
    for k, (_, left, _) in enumerate(anchors):
        if x + space * 0.48 >= left:
            group = k
    if group < 0:
        return anchors[0][0]
    return anchors[group + 1][0] if group + 1 < len(anchors) else None


def extract_marks(model, page_data, rulebook):
    warnings = []
    dynamics, hairpins, ottavas, arpeggios, pedals, tempos, dims = [], [], [], [], [], [], []
    pedal_carry = None
    for page in page_data:
        atoms, systems = page["atoms"], page["systems"]
        space = staff_space_for_page([s for sys in systems for s in _system_staves(sys)[1]])
        labels = [rulebook.labels_for(a, space) for a in atoms]
        pp_left = {}
        for i, atom in enumerate(atoms):
            if "dynamic_p" in labels[i] and not _paired_m(atoms, labels, atom, space):
                j = _paired_p(atoms, labels, i, space)
                if j is not None and j not in pp_left.values():
                    pp_left[i] = j
        pp_right = set(pp_left.values())
        for i, atom in enumerate(atoms):
            if i in pp_right:
                continue
            labs = labels[i]
            value = None
            if "dynamic_pp" in labs:
                value = "pp"
            elif "dynamic_ff" in labs:
                value = "ff"
            elif "dynamic_p" in labs:
                if _paired_m(atoms, labels, atom, space):
                    value = "mp"
                else:
                    value = "pp" if i in pp_left else "p"
            elif "dynamic_f" in labs:
                value = "mf" if _paired_m(atoms, labels, atom, space) else "f"
            if not value:
                continue
            system = _system_for_y(page, _cy(atom), space, above=3, below=6)
            if system is None:
                continue
            bar = _nearest_bar(model, page["number"], system, atom["nx"], space)
            if not bar:
                continue
            staff = _dynamics_staff(systems[system], _cy(atom))
            event = _event_index(bar, staff, atom["nx"], space)
            if event is not None:
                dynamics.append({"bar": bar["no"], "staff": staff, "event": event,
                                 "value": value, "x": atom["nx"]})
        slants = [(i, a) for i, a in enumerate(atoms) if a["op"] in ("S", "s") and a["nc"] == 0
                  and a["nl"] == 1 and 3.2 * space <= _w(a) <= 60 * space and 0.2 * space <= abs(_h(a)) <= 1.2 * space]
        used = set()
        for i, atom in slants:
            if i in used:
                continue
            mate = next(((j, other) for j, other in slants if j != i and j not in used
                         and abs(other["nx"] - atom["nx"]) < space * 0.08
                         and abs(other["xx"] - atom["xx"]) < space * 0.08 and other["ny"] != atom["ny"]), None)
            if not mate:
                continue
            j, other = mate
            used.update((i, j))
            if len(atom["pts"]) < 2 or len(other["pts"]) < 2:
                continue
            gap_left = abs(atom["pts"][0][1] - other["pts"][0][1])
            gap_right = abs(atom["pts"][-1][1] - other["pts"][-1][1])
            y = (_cy(atom) + _cy(other)) / 2
            # Wedges sit up to ~6 spaces under a bass staff when low ledger notes push them down.
            system = _system_for_y(page, y, space, above=6, below=7)
            if system is None:
                continue
            x0, x1 = min(atom["nx"], other["nx"]), max(atom["xx"], other["xx"])
            staff = _dynamics_staff(systems[system], y)
            covered = _coverage(model, page["number"], system, staff, x0 - space, x1 + space, space)
            if covered:
                hairpins.append({"staff": staff, "type": "cresc" if gap_right > gap_left else "decresc",
                                 "beats": covered, "x0": x0, "x1": x1})
        eights = [(i, a) for i, a in enumerate(atoms) if "ottava_8" in labels[i]]
        lines = [a for a in atoms if a["op"] in ("S", "s") and a["nc"] == 0 and a["nl"] == 1
                 and abs(_h(a)) < 1 and 2.5 * space <= _w(a) <= 100 * space
                 and a.get("dash", "[] 0") not in ("", "[] 0")]
        seen_ottava_lines = set()
        for line in lines:
            line_key = (round(line["nx"]), round(line["xx"]), round(line["ny"]))
            if line_key in seen_ottava_lines:
                continue
            seen_ottava_lines.add(line_key)
            digits = [a for _, a in eights if -4 * space <= a["nx"] - line["nx"] <= space * 0.2
                      and abs(_cy(a) - line["ny"]) < space]
            if not digits:
                continue
            digit = min(digits, key=lambda a: abs(a["nx"] - line["nx"]))
            y = line["ny"]
            system = _system_for_y(page, y, space, above=7, below=7)
            if system is None:
                continue
            staff = _staff_for_y(systems[system], y)
            staff_box = _staff_box(systems[system], staff)
            direction = "up" if y < (staff_box["top"] + staff_box["bot"]) / 2 else "down"
            x0, x1 = digit["nx"] - space, line["xx"] + space
            covered = _coverage(model, page["number"], system, staff, x0, x1, space)
            covered = [ref for ref in covered
                       if _staff_event_lists(model["bars"][ref["bar"] - 1], staff)[ref.get("voice", 0)][ref["event"]]["kind"] == "note"]
            if covered:
                ottavas.append({"staff": staff, "direction": direction, "beats": covered,
                                "x0": x0, "x1": x1})
        for i, atom in enumerate(atoms):
            if "arpeggio" not in labels[i]:
                continue
            system = _system_for_y(page, _cy(atom), space, above=8, below=3)
            if system is None:
                continue
            bar = _nearest_bar(model, page["number"], system, atom["nx"], space)
            if not bar:
                continue
            staff = _staff_for_y(systems[system], _cy(atom))
            event = _next_event_index(bar, staff, atom["nx"], space)
            bodies = [other for j, other in enumerate(atoms) if "arpeggio_body" in labels[j]
                      and abs(_cx(other) - _cx(atom)) <= space * 1.2
                      and abs(_cy(other) - _cy(atom)) <= space * 4.5]
            direction = None
            if bodies:
                body_cy = sum(_cy(other) for other in bodies) / len(bodies)
                direction = "up" if _cy(atom) < body_cy else "down"
            if event is not None:
                arpeggios.append({"bar": bar["no"], "staff": staff, "event": event,
                                  "direction": direction, "x": atom["nx"]})
                if direction is None:
                    warnings.append(f"bar {bar['no']} {staff}: arpeggio arrowhead has no body segment; direction unresolved")
        # Rolled chords drawn as a bare squiggle have no arrowhead; stack the wavy segments vertically.
        bodies = sorted(((j, a) for j, a in enumerate(atoms) if "arpeggio_body" in labels[j]),
                        key=lambda item: (round(item[1]["nx"]), item[1]["ny"]))
        stacks = []
        for j, a in bodies:
            if (stacks and abs(stacks[-1][-1][1]["nx"] - a["nx"]) <= 4
                    and 0 < a["ny"] - stacks[-1][-1][1]["ny"] < space * 1.2):
                stacks[-1].append((j, a))
            else:
                stacks.append([(j, a)])
        arrowheads = [a for j, a in enumerate(atoms) if "arpeggio" in labels[j]]
        for stack in stacks:
            x = min(a["nx"] for _, a in stack)
            cy = (min(a["ny"] for _, a in stack) + max(a["xy"] for _, a in stack)) / 2
            if any(abs(arrow["nx"] - x) <= space * 1.2 and abs(_cy(arrow) - cy) <= space * 4.5 for arrow in arrowheads):
                continue
            system = _system_for_y(page, cy, space, above=8, below=3)
            if system is None:
                continue
            bar = _nearest_bar(model, page["number"], system, x, space)
            if not bar:
                continue
            staff = _staff_for_y(systems[system], cy)
            event = _next_event_index(bar, staff, x, space)
            if event is None:
                continue
            arpeggios.append({"bar": bar["no"], "staff": staff, "event": event, "direction": "up", "x": x})
            warnings.append(f"bar {bar['no']} {staff}: arpeggio squiggle has no arrowhead; low-to-high roll assumed")
        pedal_lines = []
        for atom in atoms:
            if not (atom["op"] in ("S", "s") and atom["nc"] == 0 and atom["nl"] in (1, 2)
                    and abs(_h(atom)) < 2.0 * space and 0.3 * space <= _w(atom) <= 52 * space
                    and atom.get("dash", "[] 0") == "[] 0"):
                continue
            # A two-segment polyline is the horizontal pedal line plus its inline release hook:
            # (x0, y) - (x1, y) - (x1, y - hook).
            if atom["nl"] == 2:
                pts = atom.get("pts") or []
                if len(pts) < 3:
                    continue
                hook = abs(pts[1][1] - pts[2][1]) >= 0.5 * space and abs(pts[2][0] - pts[1][0]) <= 0.15 * space
                line = {"nx": atom["nx"], "xx": atom["xx"], "ny": max(p[1] for p in pts), "hook": hook}
            elif _h(atom) <= 1.0 and _w(atom) >= 4 * space:
                # Short horizontal strokes under a staff in the pedal zone are ledger lines, not pedal lines.
                line = {"nx": atom["nx"], "xx": atom["xx"], "ny": atom["ny"], "hook": None}
            else:
                continue
            best = None
            for si, system in enumerate(systems):
                for st, box in zip(*_system_staves(system)):
                    if box["bot"] + 2.4 * space < line["ny"] < box["bot"] + 9.2 * space:
                        d = line["ny"] - box["bot"]
                        if best is None or d < best[0]:
                            best = (d, si, st)
            if best is not None:
                pedal_lines.append((best[1], line, best[2]))
        seen_pedal_lines = set()
        pedal_lines.sort(key=lambda item: (item[0], item[1]["nx"]))
        multi_part = any(len(_bar_staff_names(b)) > 2 for b in model["bars"])
        for si, line, pedal_staff in pedal_lines:
            key = (page["number"], si, round(line["nx"]), round(line["xx"]), round(line["ny"]))
            if key in seen_pedal_lines:
                continue
            seen_pedal_lines.add(key)
            text_candidates = [atom for i, atom in enumerate(atoms) if "pedal_text" in labels[i]
                               and atom["nx"] <= line["nx"] + space * 1.2 and line["nx"] - atom["nx"] < 5 * space
                               and abs(_cy(atom) - line["ny"]) < 4 * space]
            if text_candidates:
                pedal_text = max(text_candidates, key=lambda atom: atom["nx"])
                down_x = pedal_text["nx"]
            elif pedal_carry is not None:
                down_x = line["nx"]
            else:
                warnings.append(f"page {page['number'] + 1} system {si + 1}: horizontal line below the staff has no Ped. text; not treated as pedal")
                continue
            start_bar = _nearest_bar(model, page["number"], si, down_x, space, slack=0.2)
            end_bar = _nearest_bar(model, page["number"], si, line["xx"], space, slack=0.2)
            if not start_bar or not end_bar:
                continue
            total0 = meter_ticks(start_bar["time"])
            total1 = meter_ticks(end_bar["time"])
            t0 = _tick_down(_bar_anchors(start_bar, space), down_x, space)
            t1 = _tick_up(_bar_anchors(end_bar, space), line["xx"], space)
            r0 = t0 / total0
            r1 = min((total1 if t1 is None else t1) / total1, 0.999)
            if pedal_carry is None:
                pedal_carry = {"bar": start_bar["no"], "ratio": round(max(0, min(0.999, r0)), 4), "type": "down"}
                if multi_part:
                    pedal_carry["staff"] = pedal_staff
            # A line that reaches the system edge without a release hook holds the pedal into the
            # next line: its (parenthesized) Ped. text is a reminder, not a new press.
            has_hook = line["hook"] if line.get("hook") is not None else _has_end_hook(atoms, line, space)
            if has_hook:
                pedals.append(pedal_carry)
                marker = {"bar": end_bar["no"], "ratio": round(max(0, min(0.999, r1)), 4), "type": "up"}
                if multi_part:
                    marker["staff"] = pedal_carry.get("staff") or pedal_staff
                pedals.append(marker)
                pedal_carry = None
        dashed = [a for a in atoms if a["op"] in ("S", "s") and a["nc"] == 0 and a["nl"] == 1
                  and abs(_h(a)) < 1 and 6 * space <= _w(a) <= 100 * space
                  and (_dash_period(a) or 0) >= 10]
        for line in dashed:
            system = _system_for_y(page, line["ny"], space, above=3, below=6)
            if system is None:
                continue
            word_left = _dims_word_left(atoms, line, space)
            x0 = word_left if word_left is not None else line["nx"]
            staff_names = _bar_staff_names(model["bars"][0]) if model["bars"] else ["treble", "bass"]
            if staff_names == ["treble", "bass"]:
                dim_staves = ["treble", "bass"]
            else:
                sysd = systems[system]
                dim_staves = [_dynamics_staff(sysd, line["ny"])]
            for staff in dim_staves:
                covered = _dims_coverage(model, page["number"], system, staff, x0, line["xx"], space)
                if covered:
                    dims.append({"staff": staff, "type": "decresc", "beats": covered,
                                 "x0": x0, "x1": line["xx"], "text": "dim."})
        _attach_articulations(model, page, atoms, labels, systems, space, warnings)
        for i, atom in enumerate(atoms):
            if "tempo_note" not in labels[i]:
                continue
            digits = sorted([other for other in atoms if atom["nx"] < other["nx"] < atom["nx"] + 10.4 * space
                             and abs(other["ny"] - atom["ny"]) < 1.2 * space
                             and 1.6 * space <= _h(other) <= 1.8 * space and 0.96 * space <= _w(other) <= 1.28 * space],
                            key=lambda other: other["nx"])
            text = ""
            for digit in digits:
                holes = [z for z in atoms if digit["nx"] <= z["nx"] and z["xx"] <= digit["xx"]
                         and digit["ny"] <= z["ny"] and z["xy"] <= digit["xy"] and z["nc"] <= 8
                         and z["nl"] == 0 and 0.32 * space <= _w(z) <= 0.8 * space]
                if _w(digit) < 1.08 * space:
                    text += "1"
                elif len(holes) >= 2:
                    text += "8"
                elif holes and _cy(holes[0]) < _cy(digit) - space * 0.08:
                    text += "9"
                else:
                    text += "0"
            if not text.isdigit():
                continue
            system = _system_for_y(page, atom["ny"], space, above=8, below=0)
            if system is None:
                continue
            bar = _nearest_bar(model, page["number"], system, atom["nx"], space, slack=1.6)
            if bar:
                tempos.append({"bar": bar["no"], "bpm": int(text), "x": atom["nx"]})
                # The tempo_note glyph rules only describe a plain quarter note (no flag/dot shapes):
                # the printed metronome note value is assumed quarter, so re-check it on the page.
                warnings.append(f"page {page['number'] + 1}: tempo {text} at x={atom['nx']:.0f} modelled as quarter-note "
                                f"metronome; check the printed note glyph (eighth/dotted note shapes are not classified)")
    if pedal_carry is not None:
        warnings.append(f"pedal line at the end of the score has no release hook; held from bar {pedal_carry['bar']}")
    merge_pedal_changes(pedals)
    double_bars = _double_bars(model, page_data)
    if double_bars:
        model.setdefault("master", {})["doubleBars"] = double_bars
    model.update({"dynamics": dynamics, "hairpins": hairpins, "dims": dims, "ottavas": ottavas,
                  "arpeggios": arpeggios, "pedals": pedals, "tempo": tempos})
    model["warnings"].extend(warnings)
    return model
