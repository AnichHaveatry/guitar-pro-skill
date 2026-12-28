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
                    # PDF concatenates the new matrix on the right of the current CTM (column-vector
                    # form): CTM' = CTM x M.  The old order broke streams whose leading flip/translate
                    # was followed by further cm operators (all atoms shifted by a constant y offset).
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
                  and _height(a) < 1 and _width(a) > page_width * 0.30]
    if not horizontal:
        return [], ["No long horizontal staff-line candidates found"]
    widest = max(_width(a) for a in horizontal)
    lines = sorted([a for a in horizontal if _width(a) >= widest * 0.60], key=lambda a: (a["ny"], a["nx"]))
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


STAFF_NAMES_BY_COUNT = {2: ["treble", "bass"], 4: ["treble", "bass", "violin", "clarinet"]}


def detect_systems(staves, staves_per_system=2):
    """Group staves into systems.  Two-staff grouping keeps the original x-overlap/brace test;
    an N-staff ensemble (staves_per_system > 2) is grouped sequentially in blocks of N."""
    systems, warnings = [], []
    if staves_per_system > 2:
        names = STAFF_NAMES_BY_COUNT.get(staves_per_system, [f"staff{i + 1}" for i in range(staves_per_system)])
        if len(staves) % staves_per_system:
            warnings.append(f"{len(staves)} staves is not a multiple of {staves_per_system}; final system incomplete")
        for i in range(0, len(staves), staves_per_system):
            group = staves[i:i + staves_per_system]
            if not group:
                continue
            space = group[0]["space"]
            systems.append({"top": group[0], "bot": group[-1], "staves": group, "space": space,
                            "staff_names": names[:len(group)]})
        return systems, warnings
    i = 0
    while i + 1 < len(staves):
        top, bot = staves[i], staves[i+1]
        space = (top["space"] + bot["space"]) / 2
        x_overlap = min(top["x1"], bot["x1"]) - max(top["x0"], bot["x0"])
        gap = bot["top"] - top["bot"]
        if x_overlap > (top["x1"] - top["x0"]) * 0.8 and -2 * space < gap < 20 * space:
            systems.append({"top": top, "bot": bot, "staves": [top, bot], "space": space,
                            "staff_names": ["treble", "bass"]})
            i += 2
        else:
            warnings.append(f"Unpaired staff at y={top['top']:.1f}; only two-staff systems are supported")
            i += 1
    if len(staves) % 2:
        warnings.append(f"Unpaired final staff at y={staves[-1]['top']:.1f}")
    return systems, warnings


def calibrate_bars(systems, atoms):
    warnings = []
    for si, system in enumerate(systems):
        top, bot, space = system["top"], system["bot"], system["space"]
        candidates = [a for a in atoms if a["op"] in ("B", "S", "s", "b") and a["nc"] == 0 and a["nl"] == 1
                      and _width(a) < space * 0.16 and _height(a) >= space * 8
                      and a["ny"] >= top["top"] - space * 0.4 and a["xy"] <= bot["bot"] + space * 0.4]
        # Barlines are drawn heavier than note stems; when the heavier strokes exist use them so tall
        # stems crossing several staves are not mistaken for bar boundaries.
        heavy = [a for a in candidates if a.get("lw", 0) >= space * 0.5]
        if heavy:
            candidates = heavy
        xs = sorted((a["nx"] + a["xx"]) / 2 for a in candidates)
        groups = []
        for x in xs:
            if groups and x - groups[-1][-1] <= space * 1.1:
                groups[-1].append(x)
            else:
                groups.append([x])
        boundaries = [sum(g) / len(g) for g in groups]
        for edge in (top["x0"], top["x1"]):
            if not any(abs(edge - x) <= space * 1.2 for x in boundaries):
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
