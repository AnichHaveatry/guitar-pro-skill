"""Fontless-vector PDF atoms, normalized glyph rules, and score geometry calibration."""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path


class RuleBook:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.data = json.loads(self.path.read_text(encoding="utf-8"))
        if self.data.get("format") != "guitar-pro-glyph-rules/1":
            raise ValueError(f"Unsupported rules format in {self.path}")
        self.rules = [r for r in self.data["rules"] if r.get("enabled", True)]

    @staticmethod
    def _in(value, bounds):
        return bounds is None or bounds[0] <= value <= bounds[1]

    def matches(self, rule, atom, staff_space):
        m = rule["match"]
        ops = m.get("op")
        if ops and atom["op"] not in (ops if isinstance(ops, list) else [ops]):
            return False
        w = (atom["xx"] - atom["nx"]) / staff_space
        h = (atom["xy"] - atom["ny"]) / staff_space
        for key, value in (("nc", atom["nc"]), ("nl", atom["nl"]), ("npts", atom["npts"]),
                           ("w", w), ("h", h), ("lw", atom.get("lw", 0) / staff_space)):
            if not self._in(value, m.get(key)):
                return False
        if "closed" in m and bool(atom["closed"]) != m["closed"]:
            return False
        if "fill" in m and bool(atom["fill"]) != m["fill"]:
            return False
        if "stroke" in m and bool(atom["stroke"]) != m["stroke"]:
            return False
        return True

    def labels_for(self, atom, staff_space):
        return {r["label"] for r in self.rules if self.matches(r, atom, staff_space)}

    def matching_rules(self, atom, staff_space):
        return [r for r in self.rules if self.matches(r, atom, staff_space)]


def _mul(m, n):
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return [a*A + c*B, b*A + d*B, a*C + c*D, b*C + d*D, a*E + c*F + e, b*E + d*F + f]


def parse_page_atoms(doc, page_number):
    page = doc[page_number]
    atoms = []
    stack = []
    ctm = [1, 0, 0, 1, 0, 0]
    gs = {"fill": (0, 0, 0), "stroke": (0, 0, 0), "lw": 1.0, "dash": "[] 0"}
    subpaths = []
    current = None
    for xref in page.get_contents():
        raw = doc.xref_stream(xref).decode("latin1")
        for line in raw.splitlines():
            parts = line.strip().split()
            if not parts:
                continue
            op, nums = parts[-1], parts[:-1]
            try:
                if op == "q":
                    stack.append((list(ctm), dict(gs)))
                elif op == "Q":
                    if stack:
                        ctm, gs = stack.pop()
                elif op == "cm":
                    # PDF concatenates the new matrix on the right (CTM' = CTM x M); the reverse order
                    # shifts every atom when a leading flip/translate is followed by another cm.
                    ctm = _mul(ctm, [float(x) for x in nums])
                elif op == "m":
                    current = {"pts": [(float(nums[0]), float(nums[1]))], "closed": False, "nc": 0, "nl": 0}
                    subpaths.append(current)
                elif op == "l" and current is not None:
                    current["pts"].append((float(nums[0]), float(nums[1])))
                    current["nl"] += 1
                elif op == "c" and current is not None:
                    v = [float(x) for x in nums]
                    current["pts"].extend([(v[0], v[1]), (v[2], v[3]), (v[4], v[5])])
                    current["nc"] += 1
                elif op in ("v", "y") and current is not None:
                    v = [float(x) for x in nums]
                    current["pts"].extend([(v[i], v[i+1]) for i in range(0, len(v), 2)])
                    current["nc"] += 1
                elif op == "h" and current is not None:
                    current["closed"] = True
                elif op == "re":
                    x, y, w, h = [float(v) for v in nums]
                    current = {"pts": [(x, y), (x+w, y), (x+w, y+h), (x, y+h)], "closed": True, "nc": 0, "nl": 4}
                    subpaths.append(current)
                elif op in ("SCN", "scn", "SC", "sc"):
                    target = "stroke" if op.startswith("S") else "fill"
                    if len(nums) == 1:
                        g = float(nums[0]); gs[target] = (g, g, g)
                    elif len(nums) >= 3:
                        gs[target] = tuple(float(x) for x in nums[:3])
                elif op in ("G", "g", "RG", "rg"):
                    target = "stroke" if op in ("G", "RG") else "fill"
                    if op in ("G", "g"):
                        g = float(nums[0]); gs[target] = (g, g, g)
                    else:
                        gs[target] = tuple(float(x) for x in nums[:3])
                elif op == "w":
                    gs["lw"] = float(nums[0])
                elif op == "d":
                    gs["dash"] = " ".join(nums)
                elif op in ("f", "f*", "S", "s", "B", "B*", "b", "b*"):
                    a, b, c, d, e, f = ctm
                    for sp in subpaths:
                        pts = [(a*x + c*y + e, page.rect.height - (b*x + d*y + f)) for x, y in sp["pts"]]
                        if not pts:
                            continue
                        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                        color = gs["stroke"] if op in ("S", "s") else gs["fill"]
                        atoms.append({
                            "op": op, "col": [round(v, 3) for v in color],
                            "stroke": op in ("S", "s", "B", "B*", "b", "b*"),
                            "fill": op not in ("S", "s"),
                            "nx": min(xs), "ny": min(ys), "xx": max(xs), "xy": max(ys),
                            "nc": sp["nc"], "nl": sp["nl"], "closed": sp["closed"],
                            "lw": gs["lw"] if op in ("S", "s") else 0,
                            "dash": gs.get("dash", "[] 0"), "npts": len(pts),
                            "pts": pts if len(pts) <= 16 else [],
                        })
                    subpaths = []
                    current = None
            except (ValueError, IndexError) as exc:
                raise ValueError(f"Cannot parse PDF operator {op!r} on page {page_number + 1}: {line[:160]}") from exc
    for i, atom in enumerate(atoms):
        atom["index"] = i
        atom["page"] = page_number
    return atoms


def _width(atom):
    return atom["xx"] - atom["nx"]


def _height(atom):
    return atom["xy"] - atom["ny"]


def detect_staves(atoms, page_width):
    horizontal = [a for a in atoms if a["op"] in ("S", "s") and a["nc"] == 0 and a["nl"] == 1
                  and _height(a) < 1 and _width(a) > page_width * 0.12]
    if not horizontal:
        return [], ["No long horizontal staff-line candidates found"]
    widest = max(_width(a) for a in horizontal)
    lines = sorted([a for a in horizontal if _width(a) >= widest * 0.15], key=lambda a: (a["ny"], a["nx"]))
    staves = []
    i = 0
    while i + 4 < len(lines):
        found = None
        for j in range(i, len(lines) - 4):
            group = lines[j:j+5]
            gaps = [group[k+1]["ny"] - group[k]["ny"] for k in range(4)]
            if min(gaps) <= 1:
                continue
            space = sorted(gaps)[2]
            if all(abs(g - space) <= max(1.0, space * 0.20) for g in gaps):
                x0 = min(a["nx"] for a in group); x1 = max(a["xx"] for a in group)
                found = {"top": group[0]["ny"], "bot": group[-1]["ny"], "x0": x0, "x1": x1,
                         "ys": [a["ny"] for a in group], "space": space}
                i = j + 5
                break
        if found is None:
            break
        staves.append(found)
    warnings = []
    if not staves:
        warnings.append("No five-line staves with uniform spacing found")
    return staves, warnings


def staff_names_for_count(count):
    if count == 2:
        return ["treble", "bass"]
    if count == 1:
        return ["staff1"]
    return [f"staff{i + 1}" for i in range(count)]


def _detect_staves_per_system(staves):
    n = len(staves)
    if n < 2:
        return 1
    gaps = [staves[i + 1]["top"] - staves[i]["bot"] for i in range(n - 1)]
    best_k, best_score = None, 1.0
    for k in range(2, min(6, n) + 1):
        intra = [gaps[i] for i in range(n - 1) if (i + 1) % k != 0]
        inter = [gaps[i] for i in range(n - 1) if (i + 1) % k == 0]
        if not intra or not inter:
            continue
        hi = max(intra)
        if hi <= 0:
            continue
        score = min(inter) / hi
        if score > best_score:
            best_k, best_score = k, score
    if best_k is not None:
        return best_k
    return n if n <= 6 else 2


def _detect_part_groups(staves, atoms, space):
    """Group staves of one system into parts using piano-style braces at the left edge."""
    if len(staves) <= 1:
        return [[i] for i in range(len(staves))]
    left = min(s["x0"] for s in staves)
    groups = []
    for a in atoms:
        w, h = _width(a), _height(a)
        if not (left - 10 * space <= a["nx"] and a["xx"] <= left + 0.5 * space):
            continue
        if not (0.2 * space <= w <= 3.0 * space):
            continue
        if not (6.0 * space <= h <= 30.0 * space):
            continue
        covered = [i for i, s in enumerate(staves)
                   if a["ny"] - 0.8 * space <= (s["top"] + s["bot"]) / 2 <= a["xy"] + 0.8 * space]
        if len(covered) >= 2:
            groups.append(covered)
    merged = []
    for g in sorted(groups, key=lambda g: (g[0], len(g))):
        if merged and g[0] <= merged[-1][-1]:
            merged[-1] = sorted(set(merged[-1]) | set(g))
        else:
            merged.append(list(g))
    covered_set = {i for g in merged for i in g}
    for i in range(len(staves)):
        if i not in covered_set:
            merged.append([i])
    merged.sort(key=lambda g: g[0])
    return merged


def detect_systems(staves, atoms=None, staves_per_system=None):
    """Group staves into systems (auto-detecting the staff count, or using an explicit override)."""
    systems, warnings = [], []
    if not staves:
        return systems, warnings
    count = staves_per_system or _detect_staves_per_system(staves)
    if count < 1:
        count = 1
    if len(staves) % count:
        warnings.append(f"{len(staves)} staves is not a multiple of {count}; final system incomplete")
    for i in range(0, len(staves), count):
        group = staves[i:i + count]
        if not group:
            continue
        space = sorted(s["space"] for s in group)[len(group) // 2]
        names = staff_names_for_count(len(group))
        x0 = min(s["x0"] for s in group)
        x1 = max(s["x1"] for s in group)
        system = {"top": group[0], "bot": group[-1], "staves": group, "space": space,
                  "staff_names": names, "x0": x0, "x1": x1}
        # A two-staff page only counts as a system when the staves are really paired (x overlap).
        if count == 2 and len(group) == 2:
            top, bot = group
            overlap = min(top["x1"], bot["x1"]) - max(top["x0"], bot["x0"])
            width = max(top["x1"] - top["x0"], 1)
            gap = bot["top"] - top["bot"]
            if not (overlap > 0.6 * width and -1.5 * space < gap < 20 * space):
                warnings.append(f"Unpaired staff at y={top['top']:.1f}; check --staves-per-system")
        if atoms is not None:
            system["part_groups"] = _detect_part_groups(group, atoms, space)
        else:
            system["part_groups"] = [list(range(len(group)))] if len(group) == 2 else [[k] for k in range(len(group))]
        systems.append(system)
    return systems, warnings


def calibrate_bars(systems, atoms):
    warnings = []
    for si, system in enumerate(systems):
        staves = system.get("staves") or [system["top"], system["bot"]]
        top, bot, space = staves[0], staves[-1], system["space"]
        verticals = [a for a in atoms if a["op"] in ("B", "S", "s", "b") and a["nc"] == 0 and a["nl"] == 1
                     and _width(a) < space * 0.16 and _height(a) >= space * 0.8
                     and a["ny"] >= top["top"] - space * 0.4 and a["xy"] <= bot["bot"] + space * 0.4]
        # A barline spans the whole system. Some profiles draw it as stacked pieces (one per staff), so
        # merge the verticals of one x column before testing coverage; tall note stems and beams cross
        # only one staff plus the gap and never reach both the top line of the first staff and the
        # bottom line of the last staff.
        columns = []
        for a in sorted(verticals, key=lambda a: a["nx"]):
            if columns and a["nx"] - columns[-1][0]["nx"] <= space * 1.1:
                columns[-1].append(a)
            else:
                columns.append([a])

        def _spans_system(column):
            seg = sorted((a["ny"], a["xy"]) for a in column)
            lo, hi = seg[0]
            for y0, y1 in seg[1:]:
                if y0 > hi + space * 0.5:
                    return False
                hi = max(hi, y1)
            return lo <= top["top"] + space * 0.6 and hi >= bot["bot"] - space * 0.6

        candidates = [sum((a["nx"] + a["xx"]) / 2 for a in col) / len(col)
                      for col in columns if _spans_system(col)]
        xs = sorted(candidates)
        groups = []
        for x in xs:
            if groups and x - groups[-1][-1] <= space * 1.1:
                groups[-1].append(x)
            else:
                groups.append([x])
        boundaries = [sum(g) / len(g) for g in groups]
        # The right staff edge is not a bar when a final barline sits just inside it (courtesy key
        # signatures continue the staff lines past the last barline); only insert a missing right
        # boundary when the remaining stretch is wide enough to be a bar.
        right_tol = max(space * 1.2, (top["x1"] - top["x0"]) * 0.12)
        for edge, tol in ((top["x0"], space * 1.2), (top["x1"], right_tol)):
            if not any(abs(edge - x) <= tol for x in boundaries):
                boundaries.append(edge)
                warnings.append(f"System {si + 1}: inserted missing bar boundary at x={edge:.1f}")
        boundaries = sorted(boundaries)
        system["boundaries"] = boundaries
        system["bars"] = [{"x0": boundaries[k], "x1": boundaries[k+1]} for k in range(len(boundaries) - 1)
                          if boundaries[k+1] - boundaries[k] > space * 2]
        if not system["bars"]:
            warnings.append(f"System {si + 1}: no bars detected")
    return warnings


def staff_space_for_page(staves):
    spaces = [s["space"] for s in staves]
    return sorted(spaces)[len(spaces) // 2] if spaces else 25.0


def unclassified_clusters(atoms, rulebook, staff_space, limit=30):
    ignored = set()
    for i, atom in enumerate(atoms):
        if rulebook.labels_for(atom, staff_space):
            ignored.add(i)
            continue
        if atom["op"] in ("S", "s") and atom["nc"] == 0 and atom["nl"] == 1:
            ignored.add(i)
        if atom["op"] in ("B", "S", "s", "b") and atom["nc"] == 0 and atom["nl"] == 1 and _height(atom) >= staff_space * 8:
            ignored.add(i)
        if _width(atom) > staff_space * 80 and _height(atom) > staff_space * 0.6:
            ignored.add(i)
        if atom["op"] == "f" and atom["nc"] == 17 and atom["nl"] == 2:
            ignored.add(i)
    clusters = {}
    for i, atom in enumerate(atoms):
        if i in ignored:
            continue
        signature = (atom["op"], atom["nc"], atom["nl"],
                     round(_width(atom) / staff_space, 1), round(_height(atom) / staff_space, 1))
        rec = clusters.setdefault(signature, {"count": 0, "examples": []})
        rec["count"] += 1
        if len(rec["examples"]) < 3:
            rec["examples"].append({"page": atom["page"], "atom": atom["index"],
                                    "bbox": [round(atom[k], 2) for k in ("nx", "ny", "xx", "xy")]})
    result = []
    for signature, rec in clusters.items():
        result.append({"signature": {"op": signature[0], "nc": signature[1], "nl": signature[2],
                                     "w": signature[3], "h": signature[4]},
                       "status": "unclassified", **rec})
    result.sort(key=lambda r: (-r["count"], r["signature"]["op"]))
    return result[:limit]
