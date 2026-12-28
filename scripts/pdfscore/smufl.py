"""MuseScore / SMuFL text-layer extraction into the guitar-pro-pdf-score/1 model.

MuseScore 3.x PDF exports keep every music glyph (noteheads, rests, accidentals, flags, dynamics,
pedal text ...) as real text in an embedded SMuFL font (Leland / Bravura) with exact origins, and
the engraving geometry (staff lines, barlines, stems, beams, pedal/ottava lines, slurs/ties,
tuplet brackets) as vector paths. This module reads that information directly instead of running
optical recognition, so the result is exact for the supported symbol set.

Entry points:
    looks_like_smufl(page) -> bool
    page_layout(page)      -> dict with glyphs / drawings / staves / systems / bars for probe
    extract_model(path, doc, metadata) -> guitar-pro-pdf-score/1 model dict
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .model import (DUR_TICKS, FLAT_ORDER, LETTERS, SEMI, SHARP_ORDER, _bar_staff_names,
                    _staff_event_lists, _iter_staff_voices, event_ticks, meter_ticks, validate_model)

NORMAL_HEAD_SIZE = 19.84
SMALL_SIZE_LIMIT = 16.0

NAMES = {
    0xE043: "repeatDots", 0xE044: "repeatDot", 0xE047: "segno", 0xE048: "coda",
    0xE050: "gClef", 0xE052: "gClef8vb", 0xE053: "gClef8va", 0xE054: "gClef15ma",
    0xE05C: "cClef", 0xE05D: "cClef8vb",
    0xE062: "fClef", 0xE064: "fClef8vb", 0xE065: "fClef8va", 0xE066: "fClef15ma",
    0xE080: "timeSig0", 0xE081: "timeSig1", 0xE082: "timeSig2", 0xE083: "timeSig3",
    0xE084: "timeSig4", 0xE085: "timeSig5", 0xE086: "timeSig6", 0xE087: "timeSig7",
    0xE088: "timeSig8", 0xE089: "timeSig9", 0xE08A: "timeSigCommon", 0xE08B: "timeSigCutCommon",
    0xE0A0: "noteheadDoubleWhole", 0xE0A1: "noteheadDoubleWholeSquare", 0xE0A2: "noteheadWhole",
    0xE0A3: "noteheadHalf", 0xE0A4: "noteheadBlack", 0xE0F5: "noteheadParenthesisLeft",
    0xE0F6: "noteheadParenthesisRight",
    0xE1E7: "augmentationDot",
    0xE240: "flag8thUp", 0xE241: "flag8thDown", 0xE242: "flag16thUp", 0xE243: "flag16thDown",
    0xE244: "flag32ndUp", 0xE245: "flag32ndDown", 0xE246: "flag64thUp", 0xE247: "flag64thDown",
    0xE248: "flag128thUp", 0xE249: "flag128thDown", 0xE24A: "flag256thUp", 0xE24B: "flag256thDown",
    0xE260: "accidentalFlat", 0xE261: "accidentalNatural", 0xE262: "accidentalSharp",
    0xE263: "accidentalDoubleSharp", 0xE264: "accidentalDoubleFlat",
    0xE4A0: "articAccentAbove", 0xE4A1: "articAccentBelow", 0xE4A2: "articStaccatoAbove",
    0xE4A3: "articStaccatoBelow", 0xE4A4: "articTenutoAbove", 0xE4A5: "articTenutoBelow",
    0xE4A6: "articStaccatissimoAbove", 0xE4A7: "articStaccatissimoBelow",
    0xE4AC: "articMarcatoAbove", 0xE4AD: "articMarcatoBelow",
    0xE4B0: "articAccentStaccatoAbove", 0xE4B1: "articAccentStaccatoBelow",
    0xE4B2: "articTenutoStaccatoAbove", 0xE4B3: "articTenutoStaccatoBelow",
    0xE4B4: "articTenutoAccentAbove", 0xE4B5: "articTenutoAccentBelow",
    0xE4C0: "fermataAbove", 0xE4C1: "fermataBelow", 0xE4C2: "fermataVeryShortAbove",
    0xE4C3: "fermataVeryShortBelow", 0xE4C4: "fermataShortAbove", 0xE4C5: "fermataShortBelow",
    0xE4C6: "fermataLongAbove", 0xE4C7: "fermataLongBelow",
    0xE4E2: "restDoubleWhole", 0xE4E3: "restWhole", 0xE4E4: "restHalf", 0xE4E5: "restQuarter",
    0xE4E6: "rest8th", 0xE4E7: "rest16th", 0xE4E8: "rest32nd", 0xE4E9: "rest64th",
    0xE4EA: "rest128th", 0xE4EB: "rest256th", 0xE4F4: "restWholeLegerLine", 0xE4F5: "restHalfLegerLine",
    0xE510: "ottava", 0xE511: "ottavaAlta", 0xE512: "ottavaBassa", 0xE513: "ottavaBassaBa",
    0xE514: "quindicesima", 0xE515: "quindicesimaAlta", 0xE516: "quindicesimaBassa",
    0xE51C: "ottavaBassaVb", 0xE51A: "octaveParensLeft", 0xE51B: "octaveParensRight",
    0xE520: "dynamicPiano", 0xE522: "dynamicForte", 0xE523: "dynamicRinforzando",
    0xE524: "dynamicSforzando", 0xE525: "dynamicZ", 0xE526: "dynamicNiente",
    0xE52A: "dynamicPPP", 0xE52B: "dynamicPP", 0xE52C: "dynamicMP", 0xE52D: "dynamicMF",
    0xE52E: "dynamicPF", 0xE52F: "dynamicFF", 0xE530: "dynamicFFF",
    0xE534: "dynamicFortePiano", 0xE535: "dynamicForzando", 0xE536: "dynamicSforzando1",
    0xE537: "dynamicSforzandoPiano", 0xE538: "dynamicSforzandoPianissimo", 0xE539: "dynamicSforzato",
    0xE53A: "dynamicSforzatoPiano", 0xE53B: "dynamicSforzatoFF",
    0xE650: "keyboardPedalPed", 0xE655: "keyboardPedalUp", 0xE659: "keyboardPedalSost",
    0xE66E: "keyboardPlayWithRH", 0xE670: "keyboardPlayWithLH",
    0xEAA9: "wiggleArpeggiatoUp", 0xEAAA: "wiggleArpeggiatoDown",
    0xEAAB: "wiggleArpeggiatoUpSwash", 0xEAAC: "wiggleArpeggiatoDownSwash",
    0xEAAD: "wiggleArpeggiatoUpArrow", 0xEAAE: "wiggleArpeggiatoDownArrow",
    0xECA0: "metNoteDoubleWhole", 0xECA2: "metNoteWhole", 0xECA3: "metNoteHalfUp",
    0xECA4: "metNoteHalfDown", 0xECA5: "metNoteQuarterUp", 0xECA6: "metNoteQuarterDown",
    0xECA7: "metNote8thUp", 0xECA8: "metNote8thDown", 0xECA9: "metNote16thUp",
    0xECAA: "metNote16thDown", 0xECA1: "metNoteDoubleWholeSquare", 0xECB7: "metAugmentationDot",
    0xE1F1: "textBlackNoteLongStem", 0xE1F5: "textBlackNoteFrac16thLongStem",
    0xE1F8: "textCont8thBeamLongStem", 0xE1FA: "textCont16thBeamLongStem",
    0xE202: "textTuplet3LongStem",
}

HEADS = {"noteheadWhole": "whole", "noteheadHalf": "half", "noteheadBlack": "black",
         "noteheadDoubleWhole": "whole", "noteheadDoubleWholeSquare": "whole"}
RESTS = {"restWhole": "whole", "restHalf": "half", "restQuarter": "quarter", "rest8th": "eighth",
         "rest16th": "16th", "rest32nd": "32nd", "rest64th": "64th", "rest128th": "128th",
         "restHalfLegerLine": "half", "restWholeLegerLine": "whole", "restDoubleWhole": "whole"}
FLAG_LEVEL = {"flag8thUp": 1, "flag8thDown": 1, "flag16thUp": 2, "flag16thDown": 2,
              "flag32ndUp": 3, "flag32ndDown": 3, "flag64thUp": 4, "flag64thDown": 4,
              "flag128thUp": 5, "flag128thDown": 5, "flag256thUp": 6, "flag256thDown": 6}
BEAM_DUR = {1: "eighth", 2: "16th", 3: "32nd", 4: "64th", 5: "128th", 6: "256th"}
ALTER = {"accidentalSharp": 1, "accidentalFlat": -1, "accidentalNatural": 0,
         "accidentalDoubleSharp": 2, "accidentalDoubleFlat": -2}
DYNAMIC_VALUE = {"dynamicPiano": "p", "dynamicForte": "f", "dynamicPPP": "ppp", "dynamicPP": "pp",
                 "dynamicMP": "mp", "dynamicMF": "mf", "dynamicFF": "ff", "dynamicFFF": "fff"}
DYNAMIC_UNSUPPORTED = {"dynamicRinforzando": "rf", "dynamicSforzando": "sfz", "dynamicZ": "z",
                       "dynamicNiente": "n", "dynamicPF": "pf", "dynamicFortePiano": "fp",
                       "dynamicForzando": "fz", "dynamicSforzando1": "sf",
                       "dynamicSforzandoPiano": "sfp", "dynamicSforzandoPianissimo": "spp",
                       "dynamicSforzato": "sfz", "dynamicSforzatoPiano": "sfp",
                       "dynamicSforzatoFF": "sffz"}
TIME_DIGITS = {"timeSig0": 0, "timeSig1": 1, "timeSig2": 2, "timeSig3": 3, "timeSig4": 4,
               "timeSig5": 5, "timeSig6": 6, "timeSig7": 7, "timeSig8": 8, "timeSig9": 9}
CLEF_GLYPHS = {"gClef": ("G", 0), "gClef8vb": ("G", -1), "gClef8va": ("G", 1),
               "gClef15ma": ("G", 2), "fClef": ("F", 0), "fClef8vb": ("F", -1),
               "fClef8va": ("F", 1), "fClef15ma": ("F", 2), "cClef": ("C", 0)}
# Diatonic index (octave * 7 + letter, C4 = 28) of the bottom staff line for each clef.
CLEF_BASE = {"G": 30, "F": 18, "C": 24}
CLEF_STAFF_LINES = {"G": (30, 38), "F": (18, 26), "C": (24, 32)}


def _is_music_font(font):
    return any(k in font for k in ("Leland", "Bravura"))


def looks_like_smufl(page):
    """True when the page text layer carries SMuFL music-font glyphs."""
    try:
        count = 0
        for span in page.get_texttrace():
            if _is_music_font(span.get("font", "")) and span.get("type", 0) != 3:
                count += len(span.get("chars", []))
                if count >= 20:
                    return True
        return False
    except Exception:
        return False


def _read_glyphs(page):
    glyphs = []
    for span in page.get_texttrace():
        if not _is_music_font(span.get("font", "")):
            continue
        if span.get("type", 0) == 3:
            continue
        size = float(span.get("size", 0))
        for ch in span["chars"]:
            uni = ch[0]
            origin = ch[2]
            cp = uni if isinstance(uni, int) else ord(uni)
            glyphs.append({"name": NAMES.get(cp, "U+%04X" % cp), "cp": cp, "font": span["font"],
                           "size": size, "x": float(origin[0]), "y": float(origin[1])})
    return glyphs


def _read_texts(page):
    out = []
    for block in page.get_text("rawdict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                if _is_music_font(span.get("font", "")):
                    continue
                text = "".join(ch["c"] for ch in span["chars"]).strip()
                if not text:
                    continue
                x0, y0, x1, y1 = span["bbox"]
                out.append({"font": span["font"], "size": float(span["size"]), "text": text,
                            "x0": float(x0), "y0": float(y0), "x1": float(x1), "y1": float(y1)})
    return out


def _poly_area(pts):
    s = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


def _read_drawings(page):
    out = {"staff_segments": [], "hlines": [], "vlines": [], "diagonals": [], "quads": [],
           "curves": [], "brackets": []}
    for path in page.get_drawings():
        items = path["items"]
        rect = path["rect"]
        kind = path["type"]
        w = float(path.get("width") or 0.0)
        dash = path.get("dashes") or "[] 0"
        kinds = "".join(it[0] for it in items)
        if kind == "s" and len(items) == 5 and kinds == "lllll":
            ys = sorted(round(float(it[1].y), 2) for it in items)
            gaps = [ys[i + 1] - ys[i] for i in range(4)]
            if min(gaps) > 1.0 and max(gaps) - min(gaps) <= 0.35 and rect.width > 20:
                out["staff_segments"].append({"x0": rect.x0, "x1": rect.x1, "ys": ys})
        elif kind == "s" and len(items) == 1 and items[0][0] == "l":
            a, b = items[0][1], items[0][2]
            dx, dy = b.x - a.x, b.y - a.y
            if abs(dy) <= 0.06 and abs(dx) >= 1.0:
                out["hlines"].append({"x0": min(a.x, b.x), "x1": max(a.x, b.x),
                                      "y": (a.y + b.y) / 2, "w": w, "dash": dash})
            elif abs(dx) <= 0.06 and abs(dy) >= 1.0:
                out["vlines"].append({"x": (a.x + b.x) / 2, "y0": min(a.y, b.y),
                                      "y1": max(a.y, b.y), "w": w})
            elif abs(dx) > 0.8 and abs(dy) > 0.3:
                if a.x <= b.x:
                    out["diagonals"].append({"x0": a.x, "y0": a.y, "x1": b.x, "y1": b.y, "w": w})
                else:
                    out["diagonals"].append({"x0": b.x, "y0": b.y, "x1": a.x, "y1": a.y, "w": w})
        elif kind == "s" and len(items) == 2 and kinds == "ll":
            out["brackets"].append({"x0": rect.x0, "y0": rect.y0, "x1": rect.x1, "y1": rect.y1,
                                    "w": w})
        elif kind == "f" and len(items) == 4 and kinds == "llll":
            pts = []
            for it in items:
                pts.append((it[1].x, it[1].y))
                pts.append((it[2].x, it[2].y))
            uniq = []
            for p in pts:
                if not any(abs(p[0] - q[0]) < 0.05 and abs(p[1] - q[1]) < 0.05 for q in uniq):
                    uniq.append(p)
            if len(uniq) < 3:
                continue
            cx = sum(p[0] for p in uniq) / len(uniq)
            cy = sum(p[1] for p in uniq) / len(uniq)
            ring = sorted(uniq, key=lambda p: __import__("math").atan2(p[1] - cy, p[0] - cx))
            out["quads"].append({"x0": rect.x0, "y0": rect.y0, "x1": rect.x1, "y1": rect.y1,
                                 "pts": ring, "area": _poly_area(ring)})
        elif kind in ("f", "fs", "s") and "c" in kinds:
            seq = []
            first_start = first_end = None
            for it in items:
                if it[0] == "c":
                    if first_start is None:
                        first_start = (it[1].x, it[1].y)
                        first_end = (it[4].x, it[4].y)
                    seq.extend(list(it[1:]))
                elif it[0] == "l":
                    seq.extend([it[1], it[2]])
            if seq and first_start is not None:
                out["curves"].append({
                    "x0": min(p.x for p in seq), "y0": min(p.y for p in seq),
                    "x1": max(p.x for p in seq), "y1": max(p.y for p in seq),
                    "start": first_start, "end": first_end,
                    "w": w, "kind": kind})
    return out


def _build_staves(drawings):
    groups = []
    for seg in drawings["staff_segments"]:
        for g in groups:
            if all(abs(a - b) < 0.5 for a, b in zip(g["ys"], seg["ys"])):
                g["segs"].append(seg)
                break
        else:
            groups.append({"ys": list(seg["ys"]), "segs": [seg]})
    staves = []
    for g in groups:
        ys = g["ys"]
        space = (ys[-1] - ys[0]) / 4
        staves.append({"ys": list(ys), "top": ys[0], "bot": ys[-1], "space": space,
                       "x0": min(s["x0"] for s in g["segs"]), "x1": max(s["x1"] for s in g["segs"])})
    staves.sort(key=lambda s: (s["top"], s["x0"]))
    return staves


def _pair_systems(staves, warnings):
    systems, i = [], 0
    while i + 1 < len(staves):
        top, bot = staves[i], staves[i + 1]
        sp = (top["space"] + bot["space"]) / 2
        overlap = min(top["x1"], bot["x1"]) - max(top["x0"], bot["x0"])
        width = max(top["x1"] - top["x0"], 1)
        gap = bot["top"] - top["bot"]
        if overlap > 0.6 * width and -1.5 * sp < gap < 18 * sp:
            systems.append({"top": top, "bot": bot, "space": sp,
                            "x0": min(top["x0"], bot["x0"]), "x1": max(top["x1"], bot["x1"])})
            i += 2
        else:
            warnings.append(f"unpaired staff at y={top['top']:.1f}; only two-staff systems are supported")
            i += 1
    if i < len(staves):
        warnings.append(f"unpaired final staff at y={staves[-1]['top']:.1f}")
    return systems


def _system_bars(system, drawings, repeat_dots, page_no, warnings):
    top, bot, sp = system["top"], system["bot"], system["space"]
    xs = []
    for v in drawings["vlines"]:
        if 0.6 <= v["w"] <= 4.2 and v["y0"] <= top["top"] + 0.45 * sp and v["y1"] >= bot["top"] - 0.45 * sp:
            xs.append((v["x"], v["w"]))
    xs.sort()
    clusters = []
    for x, w in xs:
        if clusters and x - clusters[-1]["xs"][-1] <= 1.25 * sp:
            clusters[-1]["xs"].append(x)
            clusters[-1]["ws"].append(w)
        else:
            clusters.append({"xs": [x], "ws": [w]})
    bounds = []
    for c in clusters:
        bounds.append({"x0": min(c["xs"]), "x1": max(c["xs"]), "x": sum(c["xs"]) / len(c["xs"]),
                       "ws": sorted(c["ws"]), "thick": any(w >= 1.6 for w in c["ws"]),
                       "thin": sum(1 for w in c["ws"] if w < 1.6)})
    if not bounds or bounds[0]["x0"] - top["x0"] > 1.5 * sp:
        edge = top["x0"] + 0.05
        bounds.insert(0, {"x0": edge, "x1": edge, "x": edge, "ws": [], "thick": False, "thin": 0, "edge": True})
    if top["x1"] - bounds[-1]["x1"] > 1.5 * sp:
        edge = top["x1"] - 0.05
        bounds.append({"x0": edge, "x1": edge, "x": edge, "ws": [], "thick": False, "thin": 0, "edge": True})
    for b in bounds:
        left = [d for d in repeat_dots if b["x0"] - 2.4 * sp <= d["x"] <= b["x0"] - 0.15 * sp]
        right = [d for d in repeat_dots if b["x1"] + 0.15 * sp <= d["x"] <= b["x1"] + 2.4 * sp]
        b["repeat"] = "backward" if left and not right else "forward" if right and not left else None
        if left and right:
            warnings.append(f"page {page_no + 1}: repeat dots on both sides of boundary x={b['x']:.1f}")
        b["double"] = (b["thin"] >= 2 and not b["thick"] and b["repeat"] is None and not b.get("edge"))
    bars = []
    for k in range(len(bounds) - 1):
        if bounds[k + 1]["x"] - bounds[k]["x"] > 2.0 * sp:
            bars.append({"x0": bounds[k]["x"], "x1": bounds[k + 1]["x"],
                         "left": bounds[k], "right": bounds[k + 1]})
    return bounds, bars


def page_layout(page, page_no=0, warnings=None):
    """Read SMuFL glyphs, vector primitives, staves, systems and bar boundaries of one page."""
    warnings = warnings if warnings is not None else []
    glyphs = _read_glyphs(page)
    texts = _read_texts(page)
    drawings = _read_drawings(page)
    staves = _build_staves(drawings)
    systems = _pair_systems(staves, warnings)
    repeat_dots = [g for g in glyphs if g["name"] == "repeatDot"]
    for si, system in enumerate(systems):
        system["si"] = si
        top, bot, sp = system["top"], system["bot"], system["space"]
        dots = []
        for g in repeat_dots:
            if top["top"] - 1.2 * sp <= g["y"] <= bot["bot"] + 1.2 * sp and top["x0"] - 3 * sp <= g["x"] <= top["x1"] + 3 * sp:
                dots.append(g)
        bounds, bars = _system_bars(system, drawings, dots, page_no, warnings)
        system["boundaries"] = bounds
        system["bars"] = bars
    return {"glyphs": glyphs, "texts": texts, "draw": drawings, "staves": staves, "systems": systems}


def _y_range_at(pts, x):
    ys = []
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if (x1 - x) * (x2 - x) <= 0 and abs(x1 - x2) > 1e-9:
            t = (x - x1) / (x2 - x1)
            ys.append(y1 + t * (y2 - y1))
    return (min(ys), max(ys)) if len(ys) >= 2 else None


def _event_staff(sysd, y):
    """0 = treble (upper staff), 1 = bass (lower staff): nearest staff by y."""
    top, bot = sysd["top"], sysd["bot"]
    def dist(staff):
        if staff["top"] <= y <= staff["bot"]:
            return 0.0
        return min(abs(y - staff["top"]), abs(y - staff["bot"]))
    return 0 if dist(top) < dist(bot) else 1


def _mark_staff(sysd, y):
    """Staff for a mark sitting between or outside the staves."""
    top, bot, sp = sysd["top"], sysd["bot"], sysd["space"]
    if y < bot["top"] - 0.5 * sp:
        return 0
    return 1


def _sys_glyphs(layout, sysd, pad_top=12, pad_bottom=12, pad_x=5):
    sp = sysd["space"]
    top, bot = sysd["top"], sysd["bot"]
    lo, hi = top["top"] - pad_top * sp, bot["bot"] + pad_bottom * sp
    xl, xr = top["x0"] - pad_x * sp, top["x1"] + pad_x * sp
    return [g for g in layout["glyphs"] if lo <= g["y"] <= hi and xl <= g["x"] <= xr]


def _text_owner_system(by_page, pno, y0, y1, x0, x1):
    """System that a text/expression mark above or below the staves belongs to."""
    best = None
    for sy in by_page.get(pno, []):
        sysd = sy["sysd"]
        sp = sysd["space"]
        if x1 < sysd["x0"] - 4 * sp or x0 > sysd["x1"] + 4 * sp:
            continue
        top = sysd["top"]["top"]
        bot = sysd["bot"]["bot"]
        if y1 < top:
            cost = top - y1
        elif y0 > bot:
            # Marks below a staff (lyrics, pedal text) lose to the next system's marks above it.
            cost = y0 - bot + 3.0 * sp
        else:
            cost = 0.0
        if best is None or cost < best[0]:
            best = (cost, sy)
    return best[1] if best else None


def _below_staff_owner(by_page, pno, y):
    """System whose bottom staff is the nearest one above y (pedal glyphs/lines sit below it)."""
    best = None
    for sy in by_page.get(pno, []):
        sysd = sy["sysd"]
        sp = sysd["space"]
        d = y - sysd["bot"]["bot"]
        if d < -1.5 * sp or d > 14 * sp:
            continue
        cost = d if d >= 0 else -d + 0.5 * sp
        if best is None or cost < best[0]:
            best = (cost, sy)
    if best is not None:
        return best[1]
    for sy in by_page.get(pno, []):
        d = abs(y - sy["sysd"]["bot"]["bot"])
        if best is None or d < best[0]:
            best = (d, sy)
    return best[1] if best else None


def _system_events(sysd, layout, sys_glyphs, warnings, page_no):
    """Build stem/head/beam/flag based raw events and rests for one system."""
    sp = sysd["space"]
    top, bot = sysd["top"], sysd["bot"]
    drawings = layout["draw"]
    stems = []
    for v in drawings["vlines"]:
        if (0.38 <= v["w"] <= 0.72 and (v["y1"] - v["y0"]) >= 1.5 * sp
                and v["y1"] > top["top"] - 6 * sp and v["y0"] < bot["bot"] + 6 * sp
                and top["x0"] - 1.5 <= v["x"] <= top["x1"] + 1.5):
            stems.append({"x": v["x"], "y0": v["y0"], "y1": v["y1"], "dir": None, "heads": [],
                          "beam_ids": [], "flag": 0, "uid": len(stems)})
    heads = []
    seen = set()
    duplicates = 0
    for g in sys_glyphs:
        kind = HEADS.get(g["name"])
        if not kind:
            continue
        key = (g["name"], round(g["x"], 1), round(g["y"], 1), round(g["size"], 1))
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        scale = 0.7 if g["size"] < SMALL_SIZE_LIMIT else 1.0
        heads.append({"x": g["x"], "y": g["y"], "kind": kind, "scale": scale,
                      "staff": _event_staff(sysd, g["y"]), "stem": None, "glyph": g})
    if duplicates:
        warnings.append(f"page {page_no + 1}: {duplicates} duplicate notehead glyphs at identical positions ignored")
    # attach heads to stems: MuseScore puts a notehead either left of the stem (stem.x - 1.25sp) or
    # right at the stem (stem.x - 0.05sp, down-stem and displaced cluster notes); a cluster chord
    # mixes both on one stem, so both positions are accepted and the direction comes from geometry.
    for h in heads:
        if h["kind"] == "whole":
            continue
        s = h["scale"]
        best = None
        for st in stems:
            dxs = (st["x"] - h["x"]) / sp
            for target, tol in ((1.25 * s, 0.14), (0.05 * s, 0.10)):
                if abs(dxs - target) > tol:
                    continue
                if not (st["y0"] - 0.6 * sp <= h["y"] <= st["y1"] + 0.6 * sp):
                    continue
                vert = max(st["y0"] - h["y"], h["y"] - st["y1"], 0.0) / sp
                score = abs(dxs - target) * 10 + vert
                if best is None or score < best[0]:
                    best = (score, st)
        if best is not None:
            st = best[1]
            st["heads"].append(h)
            h["stem"] = st
    for st in stems:
        if not st["heads"]:
            continue
        mid = (st["y0"] + st["y1"]) / 2
        mean_y = sum(h["y"] for h in st["heads"]) / len(st["heads"])
        st["dir"] = "up" if mean_y > mid else "down"
    # beams: thin convex quads
    beams = []
    for q in drawings["quads"]:
        length = max(q["x1"] - q["x0"], q["y1"] - q["y0"], 1e-6)
        thick = q["area"] / length
        if 0.22 * sp <= thick <= 0.85 * sp and (q["x1"] - q["x0"]) >= 0.55 * sp:
            if q["y1"] < top["top"] - 7 * sp or q["y0"] > bot["bot"] + 7 * sp:
                continue
            beams.append({"id": len(beams), "x0": q["x0"], "x1": q["x1"], "y0": q["y0"], "y1": q["y1"],
                          "pts": q["pts"]})
    for b in beams:
        for st in stems:
            if not (b["x0"] - 0.25 * sp <= st["x"] <= b["x1"] + 0.25 * sp):
                continue
            if st["dir"] is None:
                continue
            yr = _y_range_at(b["pts"], st["x"])
            if yr is None:
                continue
            tip = st["y0"] if st["dir"] == "up" else st["y1"]
            center = (yr[0] + yr[1]) / 2
            if abs(tip - center) <= 0.8 * sp and yr[0] - 0.55 * sp <= tip <= yr[1] + 0.55 * sp:
                st["beam_ids"].append(b["id"])
    # flags
    for g in sys_glyphs:
        lvl = FLAG_LEVEL.get(g["name"])
        if not lvl:
            continue
        up = g["name"].endswith("Up")
        best = None
        for st in stems:
            if st["dir"] not in (None, "up" if up else "down"):
                continue
            tip = st["y0"] if up else st["y1"]
            d = abs(tip - g["y"]) + abs(st["x"] - g["x"])
            if abs(tip - g["y"]) <= 1.2 * sp and abs(st["x"] - g["x"]) <= 1.0 * sp:
                if best is None or d < best[0]:
                    best = (d, st)
        if best is not None:
            best[1]["flag"] = max(best[1]["flag"], lvl)
    # stem events
    events = []
    orphan_stems = 0
    unattached = []
    for st in stems:
        hs = st["heads"]
        if not hs:
            orphan_stems += 1
            continue
        kinds = {h["kind"] for h in hs}
        nb = len(set(st["beam_ids"]))
        level = max(nb, st["flag"])
        grace = all(h["scale"] < 1.0 for h in hs)
        if kinds == {"black"}:
            dur = BEAM_DUR.get(level) if level else "quarter"
        elif kinds == {"half"}:
            dur = "half"
        else:
            dur = (BEAM_DUR.get(level) if level else ("half" if "half" in kinds else "quarter"))
        if dur is None:
            warnings.append(f"page {page_no + 1}: unsupported beam/flag count {level} at x={st['x']:.1f}; using 64th")
            dur = "64th"
        if grace and dur == "whole":
            dur = "quarter"
        events.append({"kind": "note", "dur": dur, "grace": grace, "staff": hs[0]["staff"],
                       "anchor": min(h["x"] for h in hs), "heads": hs, "dir": st["dir"],
                       "level": level, "stem_uid": st["uid"], "dots": 0, "tuplet": None})
    whole_groups = []
    for h in sorted([h for h in heads if h["kind"] == "whole" and h["stem"] is None],
                    key=lambda h: (h["staff"], h["x"], h["y"])):
        if whole_groups and whole_groups[-1]["staff"] == h["staff"] and abs(whole_groups[-1]["x"] - h["x"]) <= 0.5 * sp:
            whole_groups[-1]["heads"].append(h)
        else:
            whole_groups.append({"staff": h["staff"], "x": h["x"], "heads": [h]})
    for g in whole_groups:
        events.append({"kind": "note", "dur": "whole", "grace": all(h["scale"] < 1.0 for h in g["heads"]),
                       "staff": g["staff"], "anchor": g["x"], "heads": g["heads"], "dir": None, "level": 0,
                       "stem_uid": None, "dots": 0, "tuplet": None})
    for h in heads:
        if h["stem"] is None and h["kind"] != "whole":
            unattached.append(h)
    if orphan_stems:
        warnings.append(f"page {page_no + 1}: {orphan_stems} stems without noteheads ignored")
    if unattached:
        sample = ", ".join(f"({h['x']:.0f},{h['y']:.0f})" for h in unattached[:6])
        warnings.append(f"page {page_no + 1}: {len(unattached)} noteheads without stems ({sample}) treated as quarter notes")
        for h in unattached:
            events.append({"kind": "note", "dur": "half" if h["kind"] == "half" else "quarter",
                           "grace": h["scale"] < 1.0, "staff": h["staff"], "anchor": h["x"],
                           "heads": [h], "dir": None, "level": 0, "stem_uid": None, "dots": 0,
                           "tuplet": None})
    rests = []
    for g in sys_glyphs:
        rd = RESTS.get(g["name"])
        if not rd:
            continue
        small = g["size"] < SMALL_SIZE_LIMIT
        if small:
            continue
        if rd in ("128th", "256th"):
            warnings.append(f"page {page_no + 1}: rest {g['name']} shortened to 64th")
            rd = "64th"
        rests.append({"kind": "rest", "dur": rd, "grace": False, "staff": _event_staff(sysd, g["y"]),
                      "anchor": g["x"], "heads": [], "dir": None, "level": 0, "stem_uid": None,
                      "dots": 0, "tuplet": None, "glyph": g})
    return stems, beams, events, rests


def _apply_tuplets(sysd, layout, sys_glyphs, events, stems, sp, warnings, page_no):
    """Attach tuplet ratios to events from Edwin-Italic size-9 digits and brackets or beams."""
    texts = layout["texts"]
    top, bot = sysd["top"], sysd["bot"]
    cand = [t for t in texts
            if abs(t["size"] - 9.0) < 0.5 and re.fullmatch(r"\d", t["text"])
            and top["top"] - 5 * sp <= (t["y0"] + t["y1"]) / 2 <= bot["bot"] + 5 * sp
            and top["x0"] - 2 * sp <= (t["x0"] + t["x1"]) / 2 <= top["x1"] + 2 * sp
            and ("Italic" in t["font"] or "BdIta" in t["font"])]
    if not cand:
        return
    # union-find over stems through shared beams for beamed tuplet groups
    parent = {st["uid"]: st["uid"] for st in stems}
    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    by_beam = defaultdict(list)
    for st in stems:
        for bid in st["beam_ids"]:
            by_beam[bid].append(st["uid"])
    for ids in by_beam.values():
        for other in ids[1:]:
            parent[find(other)] = find(ids[0])
    groups = defaultdict(list)
    for st in stems:
        groups[find(st["uid"])].append(st)
    stem_event = {e["stem_uid"]: e for e in events if e.get("stem_uid") is not None}
    stem_x = {st["uid"]: st["x"] for st in stems}
    pieces = [b for b in layout["draw"]["brackets"] if 0.3 <= b["w"] <= 0.7 and (b["y1"] - b["y0"]) <= 1.2 * sp]
    ratios = {2: [3], 3: [2], 4: [3], 5: [4], 6: [4], 7: [4], 8: [6], 9: [8]}
    applied = set()

    def plain_scale(run, n):
        if any(r["grace"] or r.get("tuplet") for r in run):
            return None
        base = sum(event_ticks(r) for r in run)
        if base <= 0:
            return None
        for m in (ratios.get(n) or list(range(2, n + 1))):
            if base * m % n == 0 and base * m // n in PLAIN_TICKS:
                return base * m // n
        return None

    def runs_of(evs, n, cx):
        """Contiguous chronological sub-runs whose tuplet-adjusted total is a plain duration."""
        evs = sorted(evs, key=lambda e: e["anchor"])
        best = None
        for i in range(len(evs)):
            for j in range(i + 1, len(evs) + 1):
                run = evs[i:j]
                if plain_scale(run, n) is None:
                    continue
                xs = [stem_x[e["stem_uid"]] for e in run if e.get("stem_uid") in stem_x]
                if not xs:
                    continue
                mid = (min(xs) + max(xs)) / 2
                pen = 0.0 if run[0]["anchor"] - 0.5 * sp <= cx <= run[-1]["anchor"] + 0.5 * sp else 4 * sp
                d = abs(mid - cx) + pen
                if d < 3.0 * sp and (best is None or d < best[0]):
                    best = (d, run)
        return best

    for t in sorted(cand, key=lambda t: (t["x0"], t["y0"])):
        n = int(t["text"])
        cx = (t["x0"] + t["x1"]) / 2
        cy = (t["y0"] + t["y1"]) / 2
        staff = _mark_staff(sysd, cy)
        group = None
        source = None
        near = [b for b in pieces if b["y0"] - 0.8 * sp <= cy <= b["y1"] + 0.8 * sp]
        left = [b for b in near if b["x1"] <= cx + 0.4 * sp and b["x1"] >= cx - 2.4 * sp]
        right = [b for b in near if b["x0"] >= cx - 0.4 * sp and b["x0"] <= cx + 2.4 * sp]
        if left and right:
            l, r = max(left, key=lambda b: b["x1"]), min(right, key=lambda b: b["x0"])
            group = [e for e in events if e["staff"] == staff and l["x0"] - 1.0 * sp <= e["anchor"] <= r["x1"] + 0.5 * sp]
            source = "bracket"
        if not group:
            best = None
            for members in groups.values():
                if not any(st["beam_ids"] for st in members):
                    continue
                evs = [stem_event[st["uid"]] for st in members if st["uid"] in stem_event]
                evs = [e for e in evs if e["staff"] == staff]
                if not evs:
                    continue
                x0 = min(st["x"] for st in members)
                x1 = max(st["x"] for st in members)
                if not (x0 - 1.0 * sp <= cx <= x1 + 1.0 * sp):
                    continue
                got = runs_of(evs, n, cx)
                if got is not None and (best is None or got[0] < best[0]):
                    best = got
            if best is not None:
                group = best[1]
                source = "beam"
        if not group:
            bins = sysd.get("bars") or []
            lo_x, hi_x = (bins[_bar_index_for_x(bins, cx, sp)]["x0"] - sp, bins[_bar_index_for_x(bins, cx, sp)]["x1"] + sp) if bins else (-1e9, 1e9)
            row = [e for e in events if e["staff"] == staff and lo_x <= e["anchor"] <= hi_x]
            got = runs_of(row, n, cx)
            if got is not None:
                group = got[1]
                source = "inferred"
                warnings.append(f"page {page_no + 1}: tuplet {n} at x={cx:.1f} grouped by position ({len(group)} events)")
        if not group:
            warnings.append(f"page {page_no + 1}: tuplet {n} at x={cx:.1f}, y={cy:.1f} could not be attached")
            continue
        fresh = [e for e in group if not e["grace"] and id(e) not in applied]
        if not fresh:
            continue
        base_ticks = sum(event_ticks(e) for e in fresh)
        chosen = None
        for m in (ratios.get(n) or list(range(2, n + 1))):
            if base_ticks * m % n:
                continue
            trial = all(event_ticks({**e, "tuplet": [n, m]}) is not None for e in fresh)
            if trial:
                chosen = m
                break
        if chosen is None:
            warnings.append(f"page {page_no + 1}: tuplet {n} at x={cx:.1f} does not divide its group ticks ({base_ticks})")
            continue
        for e in fresh:
            e["tuplet"] = [n, chosen]
            applied.add(id(e))


# ---------------------------------------------------------------------------------------------
# time signatures, keys, clefs
# ---------------------------------------------------------------------------------------------

def _cluster_positions(items, key, tol):
    items = sorted(items, key=key)
    groups = []
    for it in items:
        if groups and key(it) - key(groups[-1][-1]) <= tol:
            groups[-1].append(it)
        else:
            groups.append([it])
    return groups


def _parse_time_sigs(sysd, sys_glyphs, sp):
    """Return clusters [{'staff','x','meter'}] of printed time signatures of one system."""
    top, bot = sysd["top"], sysd["bot"]
    out = []
    for staff, box in ((0, top), (1, bot)):
        gl = [g for g in sys_glyphs if g["name"].startswith("timeSig")
              and box["top"] - 2.0 * sp <= g["y"] <= box["bot"] + 2.0 * sp
              and box["x0"] - 1 * sp <= g["x"] <= box["x1"] + 1 * sp]
        for cl in _cluster_positions(gl, lambda g: g["x"], 2.3 * sp):
            names = [g["name"] for g in cl]
            cx = (min(g["x"] for g in cl) + max(g["x"] for g in cl)) / 2
            if "timeSigCommon" in names:
                out.append({"staff": staff, "x": cx, "meter": "4/4"})
                continue
            if "timeSigCutCommon" in names:
                out.append({"staff": staff, "x": cx, "meter": "2/2"})
                continue
            digits = [g for g in cl if g["name"] in TIME_DIGITS]
            if not digits:
                continue
            rows = []
            for g in sorted(digits, key=lambda g: g["y"]):
                if rows and g["y"] - rows[-1][-1]["y"] <= 0.4 * sp:
                    rows[-1].append(g)
                else:
                    rows.append([g])
            if len(rows) != 2:
                continue
            num = "".join(str(TIME_DIGITS[g["name"]]) for g in sorted(rows[0], key=lambda g: g["x"]))
            den = "".join(str(TIME_DIGITS[g["name"]]) for g in sorted(rows[1], key=lambda g: g["x"]))
            out.append({"staff": staff, "x": cx, "meter": f"{int(num)}/{int(den)}"})
    return out


def _parse_keys(sysd, sys_glyphs, clefs, sp, warnings, page_no):
    """Key signature of each staff at the system start: (accidentals, set of glyph ids)."""
    top, bot = sysd["top"], sysd["bot"]
    out = {}
    for staff, box in ((0, top), (1, bot)):
        staff_clefs = sorted([c for c in clefs if c["staff"] == staff and box["x0"] - 2 * sp <= c["x"] <= box["x0"] + 5 * sp],
                             key=lambda c: c["x"])
        clef_x = staff_clefs[0]["x"] if staff_clefs else box["x0"]
        accs = sorted([g for g in sys_glyphs if g["name"] in ALTER
                       and box["top"] - 3.0 * sp <= g["y"] <= box["bot"] + 3.0 * sp
                       and g["x"] > clef_x + 0.9 * sp and g["x"] < box["x0"] + 11 * sp],
                      key=lambda g: g["x"])
        run = []
        for g in accs:
            if not run:
                if g["x"] - clef_x <= 5.2 * sp:
                    run = [g]
            elif g["x"] - run[-1]["x"] <= 1.35 * sp:
                run.append(g)
            elif len(run) == 0 and g["x"] - clef_x <= 5.2 * sp:
                run = [g]
            else:
                break
        kinds = [ALTER[g["name"]] for g in run]
        sharps = sum(1 for k in kinds if k > 0)
        flats = sum(1 for k in kinds if k < 0)
        if sharps and flats:
            warnings.append(f"page {page_no + 1}: mixed sharp/flat key signature at staff {staff + 1}; using majority")
            acc = sharps if sharps >= flats else -flats
        else:
            acc = sharps if sharps else -flats
        out[staff] = (acc, set(id(g) for g in run))
    return out


def _parse_clefs(sysd, sys_glyphs, sp, warnings, page_no):
    """All clefs of the system: [{'staff','x','kind','shift'}] sorted by x."""
    top, bot = sysd["top"], sysd["bot"]
    out = []
    for g in sys_glyphs:
        if g["name"] not in CLEF_GLYPHS:
            continue
        kind, oct_shift = CLEF_GLYPHS[g["name"]]
        # clef origin sits on its reference line: G line = 2nd from bottom (ys[3]), F = ys[1], C = ys[2]
        ref_index = {"G": 3, "F": 1, "C": 2}[kind]
        best = None
        for staff, box in ((0, top), (1, bot)):
            d = abs(g["y"] - box["ys"][ref_index])
            if best is None or d < best[0]:
                best = (d, staff)
        d, staff = best
        box = top if staff == 0 else bot
        if d > 1.3 * sp and not (box["top"] - 4 * sp <= g["y"] <= box["bot"] + 4 * sp):
            continue
        out.append({"staff": staff, "x": g["x"], "kind": kind, "shift": -12 * oct_shift, "glyph": g})
    out.sort(key=lambda c: c["x"])
    # a clef drawn between the two staves belongs to the staff whose reference line fits best; warning if ambiguous
    return out


def _active_clef(clefs, staff, x, sp, default_kind):
    kind, shift = default_kind, 0
    for c in clefs:
        if c["staff"] == staff and c["x"] <= x + 0.45 * sp:
            kind, shift = c["kind"], c["shift"]
    return kind, shift


# ---------------------------------------------------------------------------------------------
# small geometry / beat helpers on the assembled bars
# ---------------------------------------------------------------------------------------------

def _bar_index_for_x(bars, x, sp):
    tol = 0.35 * sp
    for i, b in enumerate(bars):
        right = b["x1"] - tol if i + 1 < len(bars) else b["x1"]
        if b["x0"] - tol <= x < right:
            return i
    if x < bars[0]["x0"]:
        return 0
    return len(bars) - 1


def _event_center_x(event, sp):
    if event["kind"] == "note" and event.get("notes"):
        return sum(n["cx"] for n in event["notes"]) / len(event["notes"])
    return event["x"] + 0.5 * sp


def _staff_voices(bar, staff):
    voices = (bar.get("voices") or {}).get(staff)
    if isinstance(voices, list) and voices:
        return voices
    return [bar.get("staff", {}).get(staff, [])]


def _beat_anchors(bar, staff, sp):
    groups = {}
    for events in _staff_voices(bar, staff):
        tick = 0
        for event in events:
            if event["kind"] == "note" and event.get("notes"):
                x = min(n["cx"] for n in event["notes"])
            else:
                x = event["x"] + 0.52 * sp
            groups.setdefault(tick, []).append(x)
            tick += event_ticks(event)
    return [(t, min(groups[t]), max(groups[t])) for t in sorted(groups)]


def _tick_down(anchors, x, sp):
    group = 0
    for k, (_, left, _) in enumerate(anchors):
        if x >= left - sp:
            group = k
    return anchors[group][0]


def _tick_up(anchors, x, sp):
    group = -1
    for k, (_, left, _) in enumerate(anchors):
        if x + sp * 0.48 >= left:
            group = k
    if group < 0:
        return anchors[0][0]
    return anchors[group + 1][0] if group + 1 < len(anchors) else None


def _event_index_for_x(bar, staff, x, sp, before=0.6, voice=0):
    voices = _staff_voices(bar, staff)
    events = voices[voice] if voice < len(voices) else []
    for i, event in enumerate(events):
        if event["x"] >= x - before * sp:
            return i
    return max(0, len(events) - 1) if events else None


def _bar_anchors(bar, sp):
    groups = {}
    for staff_name in _bar_staff_names(bar):
        for events in _staff_voices(bar, staff_name):
            tick = 0
            for event in events:
                if event["kind"] == "note" and event.get("notes"):
                    x = min(n["cx"] for n in event["notes"])
                else:
                    x = event["x"] + 0.52 * sp
                groups.setdefault(tick, []).append(x)
                tick += event_ticks(event)
    return [(t, min(groups[t]), max(groups[t])) for t in sorted(groups)]


def _bars_of_system(model, pno, si):
    return [b for b in model["bars"] if b["page"] == pno and b["sys"] == si]


def _coverage(bars, staff, x0, x1, sp, notes_only=False):
    covered = []
    for bar in bars:
        voices = _staff_voices(bar, staff)
        for vi, events in enumerate(voices):
            for i, event in enumerate(events):
                if notes_only and event["kind"] != "note":
                    continue
                cx = _event_center_x(event, sp)
                if x0 - 0.6 * sp <= cx <= x1 + 0.6 * sp:
                    entry = {"bar": bar["no"], "event": i}
                    if len(voices) > 1:
                        entry["voice"] = vi
                    covered.append(entry)
    return covered


def _ottava_position(sysd, y):
    top, bot = sysd["top"], sysd["bot"]
    if y < top["top"]:
        return 0, "up"
    if y > bot["bot"]:
        return 1, "down"
    if y < (top["bot"] + bot["top"]) / 2:
        return 0, "down"
    return 1, "up"


def _is_parenthesized(texts, g, sp):
    left = any("(" in t["text"] and abs(t["y0"] - g["y"]) <= 1.2 * sp and -1.2 * sp <= t["x0"] - g["x"] <= 0.5 * sp
               for t in texts)
    right = any(")" in t["text"] and abs(t["y0"] - g["y"]) <= 1.2 * sp and 0.2 * sp <= t["x0"] - g["x"] <= 2.6 * sp
                for t in texts)
    return left and right


def _has_end_hook(drawings, line, sp):
    return any(0.3 <= v["w"] <= 0.72 and abs(v["x"] - line["x1"]) <= 0.3 * sp
               and line["y"] - 1.6 * sp <= v["y0"] <= line["y"] + 0.5 and line["y"] - 0.5 <= v["y1"] <= line["y"] + 0.6
               for v in drawings["vlines"])


def _extract_dynamics(model, ctx, warnings):
    out = []
    unsupported = []
    for sy in ctx["systems"]:
        sysd, sg = sy["sysd"], sy["sg"]
        sp = sysd["space"]
        bars = _bars_of_system(model, sy["pno"], sy["si"])
        if not bars:
            continue
        for g in sg:
            if g["name"] in DYNAMIC_VALUE:
                staff = "treble" if _mark_staff(sysd, g["y"]) == 0 else "bass"
                bar = bars[_bar_index_for_x(bars, g["x"], sp)]
                voices = _staff_voices(bar, staff)
                for vi in range(len(voices)):
                    idx = _event_index_for_x(bar, staff, g["x"], sp, voice=vi)
                    if idx is not None:
                        entry = {"bar": bar["no"], "staff": staff, "event": idx,
                                 "value": DYNAMIC_VALUE[g["name"]], "x": g["x"]}
                        if len(voices) > 1:
                            entry["voice"] = vi
                        out.append(entry)
            elif g["name"] in DYNAMIC_UNSUPPORTED:
                bar = bars[_bar_index_for_x(bars, g["x"], sp)]
                unsupported.append({"kind": "dynamic", "value": DYNAMIC_UNSUPPORTED[g["name"]],
                                    "page": sy["pno"], "sys": sy["si"], "bar": bar["no"],
                                    "x": round(g["x"], 1), "y": round(g["y"], 1)})
    return out, unsupported


def _extract_hairpins(model, ctx, warnings):
    out = []
    for sy in ctx["systems"]:
        sysd = sy["sysd"]
        sp = sysd["space"]
        bars = _bars_of_system(model, sy["pno"], sy["si"])
        lo, hi = sy["band"]
        diags = [d for d in sy["lay"]["draw"]["diagonals"]
                 if 0.4 <= d["w"] <= 0.85 and (d["x1"] - d["x0"]) >= 1.8 * sp
                 and abs(d["y1"] - d["y0"]) <= 3.0 * sp and lo <= d["y0"] <= hi and lo <= d["y1"] <= hi]
        used = set()
        for i, a in enumerate(diags):
            if i in used:
                continue
            best = None
            for j, b in enumerate(diags):
                if j == i or j in used:
                    continue
                if abs(a["x0"] - b["x0"]) <= 0.3 * sp and abs(a["x1"] - b["x1"]) <= 0.3 * sp:
                    gl = abs(a["y0"] - b["y0"])
                    gr = abs(a["y1"] - b["y1"])
                    low, high = min(gl, gr), max(gl, gr)
                    if low <= 0.9 and 1.3 <= high <= 3.8 * sp and high - low >= 1.0:
                        if best is None or high - low > best[0]:
                            best = (high - low, j, gl, gr)
            if best is None:
                continue
            _, j, gl, gr = best
            used.add(i)
            used.add(j)
            b = diags[j]
            typ = "cresc" if gr > gl else "decresc"
            x0 = min(a["x0"], b["x0"])
            x1 = max(a["x1"], b["x1"])
            y = (a["y0"] + b["y0"] + a["y1"] + b["y1"]) / 4
            staff = "treble" if _mark_staff(sysd, y) == 0 else "bass"
            covered = _coverage(bars, staff, x0, x1, sp)
            if covered:
                out.append({"staff": staff, "type": typ, "beats": covered, "x0": x0, "x1": x1})
    return out


def _extract_ottavas(model, ctx, warnings):
    spans = []
    open_span = None
    last_sys = None
    for sy in ctx["systems"]:
        pno, si, sysd, sg, sp = sy["pno"], sy["si"], sy["sysd"], sy["sg"], sy["sysd"]["space"]
        lay = sy["lay"]
        lo, hi = sy["band"]
        dashed = [h for h in lay["draw"]["hlines"]
                  if h["dash"] not in ("[] 0", "") and 0.3 <= h["w"] <= 0.8 and (h["x1"] - h["x0"]) >= 1.5 * sp
                  and lo <= h["y"] <= hi]
        glyphs = [g for g in sg if g["name"] in ("ottava", "ottavaAlta", "ottavaBassa", "ottavaBassaVb",
                                                 "ottavaBassaBa", "quindicesima", "quindicesimaAlta",
                                                 "quindicesimaBassa")]
        if last_sys is not None and (open_span is None or last_sys["pno"] != pno or last_sys["si"] != si - 1):
            if open_span is not None and last_sys is not None and sysd["sys_index_global"] > last_sys["sys_index_global"] + 1:
                open_span = None
        for line in sorted(dashed, key=lambda h: h["x0"]):
            near = [g for g in glyphs if abs(g["y"] - line["y"]) <= 1.4 * sp and -3.6 * sp <= g["x"] - line["x0"] <= 0.7 * sp
                    and g["x"] > line["x0"] - 3.6 * sp]
            if near:
                g = min(near, key=lambda g: abs(g["x"] - line["x0"]))
                staff, direction = _ottava_position(sysd, line["y"])
                if g["name"].startswith("quindicesima"):
                    direction += ":15"
                clear = [g for g in glyphs if g is g]
                glyphs = [x for x in glyphs if x is not g]
                span = {"staff": staff, "direction": direction,
                        "segments": [[pno, si, line["x0"], line["x1"]]], "open": False,
                        "last_x1": line["x1"]}
                spans.append(span)
                open_span = span
                if line["x1"] < sysd["x1"] - 1.2 * sp:
                    open_span = None
                last_sys = {"pno": pno, "si": si, "sys_index_global": sysd["sys_index_global"]}
                continue
            # continuation line at the start of a system
            if open_span is not None and line["x0"] <= sysd["x0"] + 4.0 * sp:
                staff, _ = _ottava_position(sysd, line["y"])
                if staff == open_span["staff"] and last_sys is not None and sysd["sys_index_global"] == last_sys["sys_index_global"] + 1:
                    open_span["segments"].append([pno, si, line["x0"], line["x1"]])
                    if line["x1"] < sysd["x1"] - 1.2 * sp:
                        open_span = None
                    last_sys = {"pno": pno, "si": si, "sys_index_global": sysd["sys_index_global"]}
                    continue
            warnings.append(f"page {pno + 1}: dashed line at y={line['y']:.1f}, x={line['x0']:.0f}..{line['x1']:.0f} is not an ottava line")
        last_sys = {"pno": pno, "si": si, "sys_index_global": sysd["sys_index_global"]}
    out = []
    for span in spans:
        beats = []
        for pno, si, x0, x1 in span["segments"]:
            bars = _bars_of_system(model, pno, si)
            sp = ctx["sys_by_key"][(pno, si)]["sysd"]["space"]
            beats.extend(_coverage(bars, "treble" if span["staff"] == 0 else "bass", x0 - 2.0 * sp, x1 + 0.6 * sp, sp,
                                   notes_only=True))
        if beats:
            direction = "up" if span["direction"].startswith("up") else "down"
            entry = {"staff": "treble" if span["staff"] == 0 else "bass", "direction": direction,
                     "beats": beats, "x0": span["segments"][0][2], "x1": span["segments"][-1][3]}
            if span["direction"].endswith(":15"):
                entry["shift"] = 24 if direction == "up" else -24
            out.append(entry)
    return out


def _extract_arpeggios(model, ctx, warnings):
    out = []
    for sy in ctx["systems"]:
        sysd, sg, sp = sy["sysd"], sy["sg"], sy["sysd"]["space"]
        bars = _bars_of_system(model, sy["pno"], sy["si"])
        if not bars:
            continue
        wiggles = sorted([g for g in sg if g["name"].startswith("wiggleArpeggiato")], key=lambda g: (g["x"], g["y"]))
        groups = []
        for g in wiggles:
            for grp in groups:
                if abs(g["x"] - grp[-1]["x"]) <= 0.5 * sp and 0 < g["y"] - grp[-1]["y"] <= 1.6 * sp:
                    grp.append(g)
                    break
            else:
                groups.append([g])
        for grp in groups:
            gx = sum(g["x"] for g in grp) / len(grp)
            gy0 = min(g["y"] for g in grp)
            gy1 = max(g["y"] for g in grp) + 0.7 * sp
            arrows = [g for g in grp if "Arrow" in g["name"]]
            if arrows:
                direction = "up" if arrows[0]["y"] <= (gy0 + gy1) / 2 else "down"
            else:
                direction = "up"
            bar = bars[_bar_index_for_x(bars, gx, sp)]
            best = None
            for staff in (0, 1):
                staff_name = "treble" if staff == 0 else "bass"
                for vi, evs in enumerate(_staff_voices(bar, staff_name)):
                    for i, ev in enumerate(evs):
                        if ev["kind"] != "note" or not ev.get("notes"):
                            continue
                        ys = [n["cy"] for n in ev["notes"]]
                        xs = [n["cx"] for n in ev["notes"]]
                        if max(ys) < gy0 - 1.5 * sp or min(ys) > gy1 + 1.5 * sp:
                            continue
                        dx = max(0.0, min(abs(xs[0] - 0.65 * sp - gx), abs(xs[0] + 0.65 * sp - gx)))
                        if xs[0] - 2.5 * sp <= gx <= xs[-1] + 1.0 * sp:
                            dx = 0.0
                        score = dx + 0.3 * abs((min(ys) + max(ys)) / 2 - (gy0 + gy1) / 2)
                        if dx <= 2.2 * sp and (best is None or score < best[0]):
                            best = (score, staff, i, vi)
            if best is not None:
                _, staff, idx, vi = best
                entry = {"bar": bar["no"], "staff": "treble" if staff == 0 else "bass",
                         "event": idx, "direction": direction, "x": gx}
                if len(_staff_voices(bar, entry["staff"])) > 1:
                    entry["voice"] = vi
                out.append(entry)
            else:
                warnings.append(f"page {sy['pno'] + 1}: arpeggio at x={gx:.0f}, y={gy0:.0f} has no matching chord")
    return out


def _extract_pedals(model, ctx, warnings):
    spans = []
    open_span = None
    by_page = ctx["by_page"]
    for sy in ctx["systems"]:
        pno, si, sysd, sg, sp = sy["pno"], sy["si"], sy["sysd"], sy["sg"], sy["sysd"]["space"]
        lay = sy["lay"]
        drawings = lay["draw"]
        bot = sysd["bot"]
        lines = [h for h in drawings["hlines"]
                 if h["dash"] in ("[] 0", "") and 0.4 <= h["w"] <= 0.72 and (h["x1"] - h["x0"]) >= 0.4 * sp
                 and bot["bot"] + 0.6 * sp <= h["y"] <= bot["bot"] + 9 * sp
                 and sysd["x0"] - 1.5 * sp <= h["x0"] <= sysd["x1"] + 1.5 * sp
                 and _below_staff_owner(by_page, pno, h["y"]) is sy]
        glyphs = [g for g in lay["glyphs"] if g["name"] in ("keyboardPedalPed", "keyboardPedalUp")
                  and bot["bot"] - 1.5 * sp <= g["y"] <= bot["bot"] + 12 * sp
                  and sysd["x0"] - 2 * sp <= g["x"] <= sysd["x1"] + 2 * sp
                  and _below_staff_owner(by_page, pno, g["y"]) is sy]
        events = []
        attached = set()
        for g in glyphs:
            if g["name"] == "keyboardPedalUp":
                events.append({"type": "up", "x": g["x"]})
                continue
            paren = _is_parenthesized(lay["texts"], g, sp)
            near = [h for h in lines if abs(h["y"] - g["y"]) <= 0.7 * sp and -1.0 * sp <= h["x0"] - g["x"] <= 8.0 * sp]
            line = min(near, key=lambda h: abs(h["x0"] - g["x"])) if near else None
            if line is not None:
                attached.add(id(line))
            events.append({"type": "ped", "x": g["x"], "paren": paren, "line": line})
        for h in lines:
            if id(h) not in attached:
                events.append({"type": "line", "x": h["x0"], "line": h})
        events.sort(key=lambda e: e["x"])
        for e in events:
            if e["type"] == "ped":
                line = e["line"]
                hook = line is not None and _has_end_hook(drawings, line, sp)
                if e["paren"] and open_span is not None:
                    if line is not None:
                        open_span["end"] = (pno, si, line["x1"])
                        if hook:
                            open_span["release"] = True
                            open_span = None
                    continue
                if open_span is not None:
                    warnings.append(f"page {pno + 1}: pedal at x={e['x']:.0f} starts before the previous pedal is released")
                    if open_span.get("end") is None:
                        open_span["end"] = (pno, si, max(0.0, e["x"] - 0.1))
                    open_span["release"] = True
                    open_span = None
                span = {"start": (pno, si, e["x"]),
                        "end": (pno, si, line["x1"]) if line is not None else None,
                        "release": bool(line is not None and hook)}
                spans.append(span)
                open_span = None if span["release"] else span
            elif e["type"] == "up":
                if open_span is not None:
                    open_span["end"] = (pno, si, e["x"])
                    open_span["release"] = True
                    open_span = None
                else:
                    warnings.append(f"page {pno + 1}: pedal release glyph without an open pedal at x={e['x']:.0f}")
            else:
                line = e["line"]
                hook = _has_end_hook(drawings, line, sp)
                if open_span is not None and line["x0"] <= sysd["x0"] + 4.5 * sp:
                    open_span["end"] = (pno, si, line["x1"])
                    if hook:
                        open_span["release"] = True
                        open_span = None
                else:
                    warnings.append(f"page {pno + 1}: pedal line at x={line['x0']:.0f}..{line['x1']:.0f} has no Ped. text")
    closed_spans = []
    for span in spans:
        if span.get("end") is None:
            pno, si, _ = span["start"]
            bars = _bars_of_system(model, pno, si)
            if not bars:
                warnings.append(f"page {pno + 1}: pedal at x={span['start'][2]:.0f} has no line and no bars; skipped")
                continue
            span["end"] = (pno, si, bars[-1]["x1"] - 0.5)
            warnings.append(f"pedal at page {pno + 1} is never released; held to the end of the system")
        closed_spans.append(span)
    spans = closed_spans
    markers = []

    def locate(p0, s0, x):
        bars = _bars_of_system(model, p0, s0)
        sp = ctx["sys_by_key"][(p0, s0)]["sysd"]["space"]
        return bars[_bar_index_for_x(bars, x, sp)], sp

    for span in spans:
        if span.get("end") is None:
            continue
        p0, s0, x0 = span["start"]
        p1, s1, x1 = span["end"]
        b0, sp0 = locate(p0, s0, x0)
        b1, sp1 = locate(p1, s1, x1)
        total0, total1 = meter_ticks(b0["time"]), meter_ticks(b1["time"])
        t0 = _tick_down(_bar_anchors(b0, sp0), x0, sp0)
        t1 = _tick_up(_bar_anchors(b1, sp1), x1, sp1)
        r0 = t0 / total0
        r1 = min((total1 if t1 is None else t1) / total1, 0.999)
        markers.append({"bar": b0["no"], "ratio": round(max(0.0, min(0.999, r0)), 4), "type": "down"})
        markers.append({"bar": b1["no"], "ratio": round(max(0.0, min(0.999, r1)), 4), "type": "up"})
    from .marks import merge_pedal_changes
    merge_pedal_changes(markers)
    return markers


FERMATA_TYPE = {"fermataAbove": "Medium", "fermataBelow": "Medium",
                "fermataVeryShortAbove": "Short", "fermataVeryShortBelow": "Short",
                "fermataShortAbove": "Short", "fermataShortBelow": "Short",
                "fermataLongAbove": "Long", "fermataLongBelow": "Long"}


def _extract_fermatas(model, ctx, warnings):
    out = {}
    for sy in ctx["systems"]:
        sysd, sg, sp = sy["sysd"], sy["sg"], sy["sysd"]["space"]
        bars = _bars_of_system(model, sy["pno"], sy["si"])
        if not bars:
            continue
        for g in sg:
            typ = FERMATA_TYPE.get(g["name"])
            if not typ:
                continue
            staff = "treble" if _event_staff(sysd, g["y"]) == 0 else "bass"
            bar = bars[_bar_index_for_x(bars, g["x"], sp)]
            best = None
            for events in _staff_voices(bar, staff):
                if not events:
                    continue
                for i, ev in enumerate(events):
                    score = abs(_event_center_x(ev, sp) - g["x"])
                    if best is None or score < best[0]:
                        best = (score, events, i)
            if best is None:
                continue
            _, events, idx = best
            offset = sum(event_ticks(e) for e in events[:idx])
            key = (bar["no"], offset)
            out.setdefault(key, typ)
    return [{"bar": bar, "type": typ, "offset": off} for (bar, off), typ in sorted(out.items())]


ARTIC = {
    "articStaccatoAbove": {"staccato": True}, "articStaccatoBelow": {"staccato": True},
    "articAccentAbove": {"accent": "normal"}, "articAccentBelow": {"accent": "normal"},
    "articTenutoAbove": {"accent": "tenuto"}, "articTenutoBelow": {"accent": "tenuto"},
    "articMarcatoAbove": {"accent": "heavy"}, "articMarcatoBelow": {"accent": "heavy"},
    "articAccentStaccatoAbove": {"staccato": True, "accent": "normal"},
    "articAccentStaccatoBelow": {"staccato": True, "accent": "normal"},
    "articTenutoStaccatoAbove": {"staccato": True, "accent": "tenuto"},
    "articTenutoStaccatoBelow": {"staccato": True, "accent": "tenuto"},
    "articTenutoAccentAbove": {"accent": "tenuto"}, "articTenutoAccentBelow": {"accent": "tenuto"},
}
ARTIC_UNSUPPORTED = {"articStaccatissimoAbove": "staccatissimo", "articStaccatissimoBelow": "staccatissimo",
                     "articStaccatissimoWedgeAbove": "staccatissimo", "articStaccatissimoWedgeBelow": "staccatissimo",
                     "articStaccatissimoStrokeAbove": "staccatissimo", "articStaccatissimoStrokeBelow": "staccatissimo",
                     "articMarcatoStaccatoAbove": "marcato+staccato", "articMarcatoStaccatoBelow": "marcato+staccato",
                     "articMarcatoTenutoAbove": "marcato+tenuto", "articMarcatoTenutoBelow": "marcato+tenuto"}


def _apply_articulations(model, ctx, warnings):
    unsupported = []
    for sy in ctx["systems"]:
        sysd, sg, sp = sy["sysd"], sy["sg"], sy["sysd"]["space"]
        bars = _bars_of_system(model, sy["pno"], sy["si"])
        if not bars:
            continue
        for g in sg:
            marks = ARTIC.get(g["name"])
            if marks is None:
                if g["name"] in ARTIC_UNSUPPORTED:
                    bar = bars[_bar_index_for_x(bars, g["x"], sp)]
                    unsupported.append({"kind": "articulation", "value": ARTIC_UNSUPPORTED[g["name"]],
                                        "page": sy["pno"], "bar": bar["no"], "x": round(g["x"], 1),
                                        "y": round(g["y"], 1)})
                continue
            above = g["name"].endswith("Above")
            bar = bars[_bar_index_for_x(bars, g["x"], sp)]
            ax = g["x"] + 0.55 * sp
            best = None
            for staff_name in _bar_staff_names(bar):
                for events in _staff_voices(bar, staff_name):
                    for i, ev in enumerate(events):
                        if ev["kind"] != "note" or not ev.get("notes"):
                            continue
                        ys = [n["cy"] for n in ev["notes"]]
                        edge = min(ys) if above else max(ys)
                        dy = (edge - g["y"]) if above else (g["y"] - edge)
                        if dy < -0.35 * sp or dy > 4.6 * sp:
                            continue
                        dx = abs(_event_center_x(ev, sp) - ax)
                        if dx > 2.4 * sp:
                            continue
                        score = dx + 0.35 * max(0.0, dy)
                        if best is None or score < best[0]:
                            best = (score, ev)
            if best is None:
                warnings.append(f"bar {bar['no']}: articulation {g['name']} at x={g['x']:.0f} has no matching note")
                continue
            for n in best[1]["notes"]:
                if marks.get("staccato"):
                    n["staccato"] = True
                if marks.get("accent"):
                    n["accent"] = marks["accent"]
    return unsupported


MET_BASE = {"metNoteQuarterUp": 1.0, "metNoteQuarterDown": 1.0, "metNoteHalfUp": 2.0, "metNoteHalfDown": 2.0,
            "metNoteWhole": 4.0, "metNoteDoubleWhole": 8.0, "metNoteDoubleWholeSquare": 8.0,
            "metNote8thUp": 0.5, "metNote8thDown": 0.5, "metNote16thUp": 0.25, "metNote16thDown": 0.25,
            "metNote32ndUp": 0.125, "metNote32ndDown": 0.125,
            "textBlackNoteLongStem": 1.0, "textBlackNoteFrac8thLongStem": 0.5,
            "textBlackNoteFrac16thLongStem": 0.25}
MET_DOT = {"metAugmentationDot", "textAugmentationDot"}
# Quarter-note factors the GPIF tempo reference can carry (alphaTab references [1, .5, 1, 1.5, 2, 3]):
# the printed number stays as printed and the note value selects the reference index.
MET_NOTE_NAMES = {0.5: "eighth", 1.0: "quarter", 1.5: "dotted_quarter", 2.0: "half", 3.0: "dotted_half"}


def _extract_tempo(model, ctx, warnings):
    out = []
    for sy in ctx["systems"]:
        sysd, sg, sp = sy["sysd"], sy["sg"], sy["sysd"]["space"]
        bars = _bars_of_system(model, sy["pno"], sy["si"])
        if not bars:
            continue
        for t in sy["lay"]["texts"]:
            m = re.fullmatch(r"\s*=\s*(\d+)\s*", t["text"])
            if not m:
                continue
            if _text_owner_system(ctx["by_page"], sy["pno"], t["y0"], t["y1"], t["x0"], t["x1"]) is not sy:
                continue
            if sysd["x0"] - 3 * sp > t["x0"] or t["x0"] > sysd["x1"] + 3 * sp:
                continue
            near = [g for g in sy["lay"]["glyphs"] if t["x0"] - 6.0 * sp <= g["x"] <= t["x0"] + 0.2 * sp
                    and t["y0"] - 1.6 * sp <= g["y"] <= t["y1"] + 1.6 * sp]
            base = None
            dots = 0
            tuplet = False
            anchor = t["x0"]
            for g in near:
                if g["name"] in MET_BASE:
                    base = MET_BASE[g["name"]]
                    anchor = min(anchor, g["x"])
                elif g["name"] in MET_DOT or g["cp"] == 0xE1FC:
                    dots += 1
                elif g["name"] == "textTuplet3LongStem":
                    tuplet = True
            printed = int(m.group(1))
            factor = base if base is not None else 1.0
            if base is None:
                warnings.append(f"page {sy['pno'] + 1}: tempo {t['text'].strip()!r} has no metronome-note glyph; assuming quarter")
            if dots == 1:
                factor *= 1.5
            elif dots >= 2:
                factor *= 1.75
            if tuplet:
                factor *= 2.0 / 3.0
            bpm = int(round(printed * factor))
            bar = bars[_bar_index_for_x(bars, anchor, sp)]
            note = MET_NOTE_NAMES.get(round(factor, 4)) if base is not None else None
            if note:
                # keep the printed metronome unit: bpm is the printed number for that note value
                out.append({"bar": bar["no"], "bpm": printed, "note": note, "x": anchor})
                continue
            if base is not None:
                warnings.append(f"page {sy['pno'] + 1}: tempo {printed}: metronome note value {factor:g} quarter(s) "
                                f"has no GPIF tempo reference; written as quarter = {bpm}")
            out.append({"bar": bar["no"], "bpm": bpm, "x": anchor})
    out.sort(key=lambda e: (e["bar"], e["x"]))
    # one tempo per bar position: drop exact duplicates only
    unique = []
    for e in out:
        if unique and (unique[-1]["bar"], unique[-1]["bpm"], unique[-1].get("note")) == (e["bar"], e["bpm"], e.get("note")):
            continue
        unique.append(e)
    return unique


def _extract_master(model, ctx, warnings):
    master = {"repeatStart": [], "repeatEnd": [], "alternateEndings": [], "doubleBars": []}
    for sy in ctx["systems"]:
        bars = _bars_of_system(model, sy["pno"], sy["si"])
        for k, bar in enumerate(bars):
            left, right = bar.get("_left", {}), bar.get("_right", {})
            if left.get("repeat") == "forward":
                master["repeatStart"].append(bar["no"])
            if right.get("repeat") == "backward":
                master["repeatEnd"].append({"bar": bar["no"], "count": 2})
            if right.get("double"):
                master["doubleBars"].append(bar["no"])
    # alternate endings: brackets above the top staff, chained across systems
    labels, brackets = [], []
    for sy in ctx["systems"]:
        sysd, sp = sy["sysd"], sy["sysd"]["space"]
        top = sysd["top"]
        bars = _bars_of_system(model, sy["pno"], sy["si"])
        if not bars:
            continue
        for t in sy["lay"]["texts"]:
            if re.fullmatch(r"\d+\.", t["text"]) and "Bold" in t["font"] and 9.5 <= t["size"] <= 12.5:
                if top["top"] - 10 * sp <= t["y0"] <= top["top"] and sysd["x0"] - 2 * sp <= t["x0"] <= sysd["x1"]:
                    labels.append({"pno": sy["pno"], "si": sy["si"], "x": t["x0"], "y0": t["y0"], "y1": t["y1"],
                                   "n": int(t["text"][:-1])})
        for h in sy["lay"]["draw"]["hlines"]:
            if (h["dash"] in ("[] 0", "") and 0.4 <= h["w"] <= 0.75 and (h["x1"] - h["x0"]) >= 1.5 * sp
                    and top["top"] - 9.5 * sp <= h["y"] <= top["top"] - 1.0 * sp
                    and sysd["x0"] - 1.5 * sp <= h["x0"] <= sysd["x1"]):
                brackets.append({"pno": sy["pno"], "si": sy["si"], "x0": h["x0"], "x1": h["x1"], "y": h["y"]})
    brackets.sort(key=lambda b: (ctx["sys_by_key"][(b["pno"], b["si"])]["sysd"]["sys_index_global"], b["x0"]))
    chains = []
    for b in brackets:
        sy = ctx["sys_by_key"][(b["pno"], b["si"])]
        sp = sy["sysd"]["space"]
        near_labels = [l for l in labels if l["pno"] == b["pno"] and l["si"] == b["si"]
                       and abs(l["x"] - b["x0"]) <= 2.2 * sp and -1.5 * sp <= l["y0"] - b["y"] <= 2.5 * sp]
        b["n"] = min(near_labels, key=lambda l: abs(l["x"] - b["x0"]))["n"] if near_labels else None
        if chains:
            last = chains[-1][-1]
            last_sy = ctx["sys_by_key"][(last["pno"], last["si"])]
            if (sy["sysd"]["sys_index_global"] == last_sy["sysd"]["sys_index_global"] + 1
                    and last["x1"] >= last_sy["sysd"]["x1"] - 1.5 * sp
                    and b["x0"] <= sy["sysd"]["x0"] + 2.5 * sp):
                chains[-1].append(b)
                continue
        chains.append([b])
    covered = {}
    for chain in chains:
        ns = [b["n"] for b in chain if b["n"] is not None]
        if not ns:
            warnings.append(f"page {chain[0]['pno'] + 1}: ending bracket without a number label skipped")
            continue
        value = 1 << (ns[0] - 1)
        for b in chain:
            sy = ctx["sys_by_key"][(b["pno"], b["si"])]
            sp = sy["sysd"]["space"]
            for bar in _bars_of_system(model, b["pno"], b["si"]):
                if bar["x1"] > b["x0"] + 0.25 * sp and bar["x0"] < b["x1"] - 0.25 * sp:
                    covered.setdefault(bar["no"], value)
    master["alternateEndings"] = [{"bar": bar, "value": value} for bar, value in sorted(covered.items())]
    return master


JUMP_WORDS = ("coda", "d.s.", "d.c.", "fine", "segno", "v.s.", "to coda")


def _extract_text_marks(model, ctx, warnings):
    marks = []
    for sy in ctx["systems"]:
        sysd, sg, sp = sy["sysd"], sy["sg"], sy["sysd"]["space"]
        bars = _bars_of_system(model, sy["pno"], sy["si"])
        lo, hi = sy["band"]
        if bars:
            for g in sg:
                if g["name"] == "segno":
                    bar = bars[_bar_index_for_x(bars, g["x"], sp)]
                    marks.append({"kind": "segno", "text": "segno", "page": sy["pno"], "bar": bar["no"],
                                  "x": round(g["x"], 1), "y": round(g["y"], 1)})
                elif g["name"] == "coda":
                    bar = bars[_bar_index_for_x(bars, g["x"], sp)]
                    marks.append({"kind": "coda", "text": "coda", "page": sy["pno"], "bar": bar["no"],
                                  "x": round(g["x"], 1), "y": round(g["y"], 1)})
        for t in sy["lay"]["texts"]:
            if _text_owner_system(ctx["by_page"], sy["pno"], t["y0"], t["y1"], t["x0"], t["x1"]) is not sy:
                continue
            if not (sysd["top"]["top"] - 12 * sp <= t["y0"] <= sysd["bot"]["bot"] + 12 * sp):
                continue
            if not (sysd["x0"] - 12 * sp <= t["x0"] <= sysd["x1"] + 2 * sp):
                continue
            font, size, text = t["font"], t["size"], t["text"]
            low = text.lower()
            kind = None
            if re.fullmatch(r"\d+", text) and "Italic" in font and size < 8.8:
                continue  # measure number
            if re.fullmatch(r"\d", text) and abs(size - 9.0) < 0.5 and "Italic" in font:
                continue  # tuplet digit
            if re.fullmatch(r"\d+\.", text) and "Bold" in font and 9.5 <= size <= 12.5 and t["y0"] < sysd["top"]["top"]:
                continue  # ending label
            if re.fullmatch(r"\d+", text) and "Bold" in font and size <= 11.5:
                continue  # page number
            if re.fullmatch(r"\s*=\s*\d+\s*", text):
                continue  # tempo handled separately
            if text in ("(", ")"):
                continue
            if any(w in low for w in JUMP_WORDS):
                kind = "jump"
            elif "Bold" in font and 13.0 <= size <= 15.0 and len(text) <= 4:
                kind = "rehearsal"
            elif font in ("Edwin-Italic", "Edwin-BdIta") and 9.0 <= size <= 11.5:
                kind = "expression"
            elif font in ("Edwin-Bold", "Edwin-BdIta") and 10.5 <= size <= 13.0 and not text.startswith("="):
                kind = "expression"
            elif font == "Edwin-Roman" and 12.5 <= size <= 15.0:
                kind = "expression"
            if kind is None:
                continue
            bar_no = None
            if bars:
                bar_no = bars[_bar_index_for_x(bars, t["x0"], sp)]["no"]
            marks.append({"kind": kind, "text": text, "page": sy["pno"], "bar": bar_no,
                          "x": round(t["x0"], 1), "y": round(t["y0"], 1)})
    return marks


# ---------------------------------------------------------------------------------------------
# ties / slurs, and the extraction driver
# ---------------------------------------------------------------------------------------------

def _slur_entry(page_number, x0, x1, left, right):
    entry = {"page": page_number, "x0": round(x0, 1), "x1": round(x1, 1),
             "from_bar": left["bar"], "to_bar": right["bar"],
             "from_staff": left["staff"], "to_staff": right["staff"],
             "from_midi": left["midi"], "to_midi": right["midi"],
             "from_x": round(left["cx"], 2), "to_x": round(right["cx"], 2)}
    if left.get("voice", 0) or right.get("voice", 0):
        entry["from_voice"] = left.get("voice", 0)
        entry["to_voice"] = right.get("voice", 0)
    return entry


def _resolve_curves(model, ctx, warnings):
    heads_by = defaultdict(list)
    bars_by_no = {bar["no"]: bar for bar in model["bars"]}

    def intervening_same_midi(left, right):
        """True when a note of the same pitch sits between the two endpoints (so the curve is a slur)."""
        if left["staff"] != right["staff"] or right["bar"] < left["bar"]:
            return False
        for bar_no in range(left["bar"], right["bar"] + 1):
            bar = bars_by_no.get(bar_no)
            if bar is None:
                continue
            voices = _staff_event_lists(bar, left["staff"])
            vi = left.get("voice", 0)
            evs = voices[vi] if vi < len(voices) else voices[0]
            lo = left["event"] + 1 if bar_no == left["bar"] else 0
            hi = right["event"] if bar_no == right["bar"] else len(evs)
            for i in range(max(lo, 0), min(hi, len(evs))):
                if any(n["midi"] == left["midi"] for n in evs[i].get("notes") or []):
                    return True
        return False

    for bar in model["bars"]:
        for staff_name in _bar_staff_names(bar):
            for vi, evs in enumerate(_staff_event_lists(bar, staff_name)):
                for i, ev in enumerate(evs):
                    if ev["kind"] != "note":
                        continue
                    for n in ev["notes"]:
                        heads_by[(bar["page"], bar["sys"])].append(
                            {"bar": bar["no"], "staff": staff_name, "voice": vi, "event": i, "midi": n["midi"],
                             "cx": n["cx"], "cy": n["cy"]})
    order = [(sy["pno"], sy["si"]) for sy in ctx["systems"]]
    pos = {k: i for i, k in enumerate(order)}
    ties, slurs, unresolved = [], [], []
    seen_ties = set()
    for sy in ctx["systems"]:
        key = (sy["pno"], sy["si"])
        sysd = sy["sysd"]
        sp = sysd["space"]
        idx = pos[key]

        def nearest(px, py, page_key):
            best = None
            for h in heads_by.get(page_key, []):
                dx = abs(h["cx"] - px)
                if dx > 2.6 * sp:
                    continue
                dy = abs(h["cy"] - py)
                if dy > 3.2 * sp:
                    continue
                score = dx + 0.7 * dy
                if best is None or score < best[0]:
                    best = (score, h)
            return best[1] if best else None

        for c in sy["lay"]["draw"]["curves"]:
            sx, sy0 = c["start"]
            ex, ey = c["end"]
            if not (sy["band"][0] <= sy0 <= sy["band"][1] and sy["band"][0] <= ey <= sy["band"][1]):
                continue
            if min(sx, ex) < sysd["x0"] - 5 * sp or max(sx, ex) > sysd["x1"] + 5 * sp:
                continue
            if sx > ex:
                sx, sy0, ex, ey = ex, ey, sx, sy0
            if abs(ex - sx) < 0.6 * sp:
                continue
            left = nearest(sx, sy0, key)
            right = nearest(ex, ey, key)
            if left is not None and right is None and ex >= sysd["x1"] - 4.5 * sp and idx + 1 < len(order):
                right = nearest(ex, ey, order[idx + 1])
            if left is None and sx <= sysd["x0"] + 4.5 * sp and idx > 0:
                left = nearest(sx, sy0, order[idx - 1])
            if left is not None and right is not None and (
                    left["staff"] != right["staff"] or left.get("voice", 0) != right.get("voice", 0)):
                alt = None
                for h in heads_by.get(key, []):
                    if h["staff"] == left["staff"] and h.get("voice", 0) == left.get("voice", 0):
                        dx, dy = abs(h["cx"] - ex), abs(h["cy"] - ey)
                        if dx <= 2.4 * sp and dy <= 2.4 * sp:
                            score = dx + 0.7 * dy
                            if alt is None or score < alt[0]:
                                alt = (score, h)
                if alt is not None:
                    right = alt[1]
            if left is not None and right is not None and (
                    left["staff"] != right["staff"] or left.get("voice", 0) != right.get("voice", 0)):
                unresolved.append({"page": sy["pno"], "x0": round(sx, 1), "x1": round(ex, 1),
                                   "left": True, "right": True, "reason": "different staff voices"})
                continue
            if (left is not None and right is not None and left["midi"] == right["midi"]
                    and left["staff"] == right["staff"] and left.get("voice", 0) == right.get("voice", 0)):
                if (left["bar"], left["event"]) == (right["bar"], right["event"]):
                    continue
                if intervening_same_midi(left, right):
                    slurs.append(_slur_entry(sy["pno"], sx, ex, left, right))
                    continue
                tk = (left["bar"], left["staff"], left.get("voice", 0), left["event"],
                      right["bar"], right["event"], left["midi"])
                if tk in seen_ties:
                    continue
                seen_ties.add(tk)
                from_ref = {"bar": left["bar"], "staff": left["staff"], "midi": left["midi"], "x": left["cx"]}
                to_ref = {"bar": right["bar"], "staff": right["staff"], "midi": right["midi"], "x": right["cx"]}
                if left.get("voice", 0):
                    from_ref["voice"] = left["voice"]
                    to_ref["voice"] = right.get("voice", left["voice"])
                ties.append({"from": from_ref, "to": to_ref})
            elif left is not None and right is not None:
                slurs.append(_slur_entry(sy["pno"], sx, ex, left, right))
            else:
                unresolved.append({"page": sy["pno"], "x0": round(sx, 1), "x1": round(ex, 1),
                                   "left": left is not None, "right": right is not None})
    return ties, slurs, unresolved


REST_FILL = [(5760, "whole", 1), (3840, "whole", 0), (2880, "half", 1), (1920, "half", 0),
             (1440, "quarter", 1), (960, "quarter", 0), (480, "eighth", 0), (240, "16th", 0),
             (120, "32nd", 0), (60, "64th", 0)]
# tuplet-adjusted group totals that are ordinary note values (plain, dotted and their doubles)
PLAIN_TICKS = {60, 120, 180, 240, 360, 420, 480, 720, 960, 1440, 1920, 2880, 3840, 5760, 7680}


TUPLET_REST_FILL = [(640, "quarter", [3, 2]), (320, "eighth", [3, 2]), (160, "16th", [3, 2]),
                    (80, "32nd", [3, 2]), (40, "64th", [3, 2])]


def _split_rest(ticks):
    out = []
    left = ticks
    for t, dur, dots in REST_FILL:
        while left >= t:
            out.append({"dur": dur, "dots": dots})
            left -= t
    if left == 0:
        return out, 0
    # A tuplet fills 2/3 of a plain value (320 ticks = tuplet eighth); retry with tuplet rest coins.
    coins = [(t, dur, dots, None) for t, dur, dots in REST_FILL]
    coins += [(t, dur, 0, ratio) for t, dur, ratio in TUPLET_REST_FILL]
    coins.sort(key=lambda c: -c[0])
    dp = {0: ()}
    for i, (t, _, _, _) in enumerate(coins):
        for s, ids in list(dp.items()):
            ns = s + t
            if ns <= ticks and ns not in dp:
                dp[ns] = ids + (i,)
        if ticks in dp:
            break
    if ticks not in dp:
        return out, left
    return [{"dur": coins[i][1], "dots": coins[i][2],
             **({"tuplet": coins[i][3]} if coins[i][3] else {})} for i in dp[ticks]], 0


def _note_name(letter, acc, octave):
    suffix = {1: "#", 2: "##", -1: "b", -2: "bb"}.get(acc, "")
    return f"{letter}{suffix}{octave}"


def _key_alters(acc, letter):
    if acc > 0:
        return 1 if letter in SHARP_ORDER[:acc] else 0
    if acc < 0:
        return -1 if letter in FLAT_ORDER[:-acc] else 0
    return 0


def _select_removal(events, excess):
    """Subset of events summing to `excess` ticks, preferring many short events (a stray voice)."""
    cand = sorted(events, key=lambda e: (event_ticks(e), -e["anchor"]))
    dp = {0: (0, 0, ())}
    for idx, e in enumerate(cand):
        t = event_ticks(e)
        if t <= 0 or t > excess:
            continue
        for s, (cnt, nmd, ids) in list(dp.items()):
            ns = s + t
            if ns > excess:
                continue
            score = (cnt + 1, max(nmd, -t))
            cur = dp.get(ns)
            if cur is None or score > (cur[0], cur[1]):
                dp[ns] = (score[0], score[1], ids + (idx,))
    if excess not in dp:
        return None
    return {id(cand[i]) for i in dp[excess][2]}


def _voice_items(ordered):
    items, pending = [], []
    for e in ordered:
        if e.get("grace"):
            pending.append(e)
        else:
            items.append({"events": pending + [e], "anchor": e["anchor"],
                          "tick": event_ticks(e), "kind": e["kind"],
                          "dir": e.get("dir") if e["kind"] == "note" else None})
            pending = []
    if pending and items:
        items[-1]["events"].extend(pending)
    return items


def _pick_subset(items, target):
    if target < 0:
        return None
    dp = {0: ()}
    for i, it in enumerate(items):
        t = it["tick"]
        if t <= 0:
            continue
        for s, idxs in list(dp.items()):
            ns = s + t
            if ns <= target and ns not in dp:
                dp[ns] = idxs + (i,)
        if target in dp:
            break
    return dp.get(target)


def _split_two_voices(ordered, expected):
    """Split a staff bar into two voices by stem direction; rests/whole notes balance the sums."""
    items = _voice_items(ordered)
    up, down, flex = [], [], []
    for it in items:
        if it["kind"] == "note" and it["dir"] == "up":
            up.append(it)
        elif it["kind"] == "note" and it["dir"] == "down":
            down.append(it)
        else:
            flex.append(it)
    sum_flex = sum(it["tick"] for it in flex)

    def expand(group):
        out = []
        for it in sorted(group, key=lambda it: it["anchor"]):
            out.extend(it["events"])
        return out

    if up and down:
        su, sd = sum(it["tick"] for it in up), sum(it["tick"] for it in down)
        if su > expected or sd > expected:
            return None
        need_up, need_down = expected - su, expected - sd
        if need_up + need_down != sum_flex:
            return None
        sub = _pick_subset(flex, need_up)
        if sub is None:
            return None
        sub_set = set(sub)
        v0 = expand(up + [it for i, it in enumerate(flex) if i in sub_set])
        v1 = expand(down + [it for i, it in enumerate(flex) if i not in sub_set])
        if sum(event_ticks(e) for e in v0) != expected or sum(event_ticks(e) for e in v1) != expected:
            return None
        return [v0, v1]
    if up or down:
        fixed, fixed_dir = (up, "up") if up else (down, "down")
        sf = sum(it["tick"] for it in fixed)
        need_fixed = expected - sf
        if need_fixed < 0 or sum_flex != expected + need_fixed:
            return None
        sub = _pick_subset(flex, expected)
        if sub is None:
            return None
        sub_set = set(sub)
        other = [flex[i] for i in sub]
        fixed_group = fixed + [it for i, it in enumerate(flex) if i not in sub_set]
        if fixed_dir == "up":
            v0, v1 = expand(fixed_group), expand(other)
        else:
            v0, v1 = expand(other), expand(fixed_group)
        if sum(event_ticks(e) for e in v0) != expected or sum(event_ticks(e) for e in v1) != expected:
            return None
        return [v0, v1]
    return None


def _bind_accidentals(heads, accs, sp):
    """One-to-one binding of accidental glyphs to noteheads inside one bar and staff."""
    pairs = []
    for ev_i, h in heads:
        for gi, g in enumerate(accs):
            dy = abs(g["y"] - h["y"])
            if dy > 0.55 * sp:
                continue
            off = h["x"] - g["x"]
            if off < -0.2 * sp or off > 2.5 * sp:
                continue
            pairs.append((dy * 2.0 + 0.25 * abs(off - 1.1 * sp), ev_i, id(h), gi))
    pairs.sort()
    bound = {}
    used_heads, used_glyphs = set(), set()
    for _, ev_i, hid, gi in pairs:
        if hid in used_heads or gi in used_glyphs:
            continue
        used_heads.add(hid)
        used_glyphs.add(gi)
        bound[hid] = accs[gi]
    return bound


def raw_events(doc):
    """Export raw SMuFL events (before bar trimming, voice splitting and padding)."""
    warnings = []
    layouts = [page_layout(doc[pno], pno, warnings) for pno in range(len(doc))]
    out = []
    for pno, lay in enumerate(layouts):
        sysd_list = lay["systems"]
        for si, sysd in enumerate(sysd_list):
            sp = sysd["space"]
            lo = sysd["top"]["top"] - 12 * sp
            hi = sysd["bot"]["bot"] + 12 * sp
            if si > 0:
                lo = max(lo, (sysd_list[si - 1]["bot"]["bot"] + sysd["top"]["top"]) / 2)
            if si + 1 < len(sysd_list):
                hi = min(hi, (sysd["bot"]["bot"] + sysd_list[si + 1]["top"]["top"]) / 2)
            xl, xr = sysd["x0"] - 5 * sp, sysd["x1"] + 5 * sp
            sg = [g for g in lay["glyphs"] if lo <= g["y"] <= hi and xl <= g["x"] <= xr]
            stems, beams, events, rests = _system_events(sysd, lay, sg, warnings, pno)
            _apply_tuplets(sysd, lay, sg, events, stems, sp, warnings, pno)
            bl = sysd["bars"]
            items = []
            for e in events + rests:
                bar_k = next((k for k, b in enumerate(bl) if b["x0"] <= e["anchor"] < b["x1"]), None)
                item = {"kind": e["kind"], "dur": e["dur"], "dots": e.get("dots", 0),
                        "grace": e["grace"], "staff": e["staff"], "anchor": round(e["anchor"], 2),
                        "bar": bar_k}
                if e.get("tuplet"):
                    item["tuplet"] = e["tuplet"]
                if e.get("level"):
                    item["level"] = e["level"]
                if e.get("dir"):
                    item["dir"] = e["dir"]
                if e["kind"] == "note":
                    item["heads"] = [{"x": round(h["x"], 2), "y": round(h["y"], 2),
                                      "kind": h["kind"], "scale": h["scale"]} for h in e["heads"]]
                else:
                    g = e["glyph"]
                    item.update({"x": round(g["x"], 2), "y": round(g["y"], 2)})
                items.append(item)
            items.sort(key=lambda d: (d["staff"], d["anchor"], d["kind"]))
            out.append({"page": pno, "system": si, "space": sp,
                        "bars": [{"x0": b["x0"], "x1": b["x1"]} for b in bl], "events": items})
    return {"systems": out, "warnings": warnings}


def extract_model(pdf_path, doc, metadata=None):
    warnings = []
    layouts = [page_layout(doc[pno], pno, warnings) for pno in range(len(doc))]
    systems = []
    gidx = 0
    for pno, lay in enumerate(layouts):
        sysd_list = lay["systems"]
        for si, sysd in enumerate(sysd_list):
            sp = sysd["space"]
            lo = sysd["top"]["top"] - 12 * sp
            hi = sysd["bot"]["bot"] + 12 * sp
            if si > 0:
                lo = max(lo, (sysd_list[si - 1]["bot"]["bot"] + sysd["top"]["top"]) / 2)
            if si + 1 < len(sysd_list):
                hi = min(hi, (sysd["bot"]["bot"] + sysd_list[si + 1]["top"]["top"]) / 2)
            sysd["sys_index_global"] = gidx
            gidx += 1
            xl, xr = sysd["x0"] - 5 * sp, sysd["x1"] + 5 * sp
            sg = [g for g in lay["glyphs"] if lo <= g["y"] <= hi and xl <= g["x"] <= xr]
            systems.append({"pno": pno, "si": si, "sysd": sysd, "lay": lay, "band": (lo, hi), "sg": sg})
    if not systems:
        raise ValueError("No two-staff systems found in the SMuFL text layer")
    ctx = {"systems": systems, "sys_by_key": {(sy["pno"], sy["si"]): sy for sy in systems},
           "by_page": defaultdict(list)}
    for sy in systems:
        ctx["by_page"][sy["pno"]].append(sy)

    # 1. raw events, rests and tuplets per system
    for sy in systems:
        sysd = sy["sysd"]
        sp = sysd["space"]
        stems, beams, events, rests = _system_events(sysd, sy["lay"], sy["sg"], warnings, sy["pno"])
        _apply_tuplets(sysd, sy["lay"], sy["sg"], events, stems, sp, warnings, sy["pno"])
        sy["events"], sy["rests"], sy["stems"] = events, rests, stems

    # 2. bars (a stub narrower than 3.5 space after the final barline is staff-line overhang)
    bars = []
    for sy in systems:
        bl = sy["sysd"]["bars"]
        sp = sy["sysd"]["space"]
        for k, b in enumerate(bl):
            if k == len(bl) - 1 and k > 0 and (b["x1"] - b["x0"]) < 3.5 * sp:
                warnings.append(f"page {sy['pno'] + 1}: {b['x1'] - b['x0']:.1f}pt stub after the final barline ignored")
                continue
            bars.append({"no": len(bars) + 1, "page": sy["pno"], "sys": sy["si"], "x0": b["x0"], "x1": b["x1"],
                         "time": "4/4", "key": {"accidentals": 0, "mode": "Major"}, "clef": {},
                         "staff": {"treble": [], "bass": []},
                         "_left": b["left"], "_right": b["right"], "_ev": {"treble": [], "bass": []}})
    model = {"bars": bars}

    # 2b. attach events and rests to bars, then drop trailing eventless stubs
    for sy in systems:
        sysd = sy["sysd"]
        sp = sysd["space"]
        bl = _bars_of_system(model, sy["pno"], sy["si"])
        if not bl:
            if sy["events"] or sy["rests"]:
                warnings.append(f"page {sy['pno'] + 1}: system {sy['si'] + 1} has no bars; its notes are ignored")
            continue
        for ev in sy["events"] + sy["rests"]:
            bi = _bar_index_for_x(bl, ev["anchor"], sp)
            ev["_bar"] = bl[bi]
            ev["_sy"] = sy
            bl[bi]["_ev"]["treble" if ev["staff"] == 0 else "bass"].append(ev)
    for sy in systems:
        sp = sy["sysd"]["space"]
        bl = _bars_of_system(model, sy["pno"], sy["si"])
        while len(bl) > 1:
            last = bl[-1]
            if last["_ev"]["treble"] or last["_ev"]["bass"] or (last["x1"] - last["x0"]) >= 8.0 * sp:
                break
            warnings.append(f"page {sy['pno'] + 1}: trailing {last['x1'] - last['x0']:.1f}pt bar without notes ignored")
            bars.remove(last)
            bl = _bars_of_system(model, sy["pno"], sy["si"])
    for i, bar in enumerate(bars):
        bar["no"] = i + 1

    # 3. time signatures
    meter_changes = {}
    cur = "4/4"
    any_time = False
    for sy in systems:
        sysd = sy["sysd"]
        sp = sysd["space"]
        bl = _bars_of_system(model, sy["pno"], sy["si"])
        if not bl:
            continue
        for t in _parse_time_sigs(sysd, sy["sg"], sp):
            bi = _bar_index_for_x(bl, t["x"], sp)
            bar = bl[bi]
            if bi == len(bl) - 1 and (bar["x1"] - t["x"]) <= 3.4 * sp and t["x"] > (bar["x0"] + bar["x1"]) / 2:
                continue
            meter_changes[bar["no"]] = t["meter"]
            any_time = True
    for bar in bars:
        if bar["no"] in meter_changes:
            cur = meter_changes[bar["no"]]
        bar["time"] = cur
    if not any_time:
        warnings.append("no time signature found; assuming 4/4")

    # 4. clefs and keys
    key_changes = {}
    cur_keys = {0: 0, 1: 0}
    for sy in systems:
        sysd = sy["sysd"]
        sp = sysd["space"]
        bl = _bars_of_system(model, sy["pno"], sy["si"])
        clefs = _parse_clefs(sysd, sy["sg"], sp, warnings, sy["pno"])
        sy["clefs"] = clefs
        keys = _parse_keys(sysd, sy["sg"], clefs, sp, warnings, sy["pno"])
        sy["key_glyph_ids"] = keys[0][1] | keys[1][1]
        if not bl:
            continue
        first = bl[0]
        cur_keys = {0: keys[0][0], 1: keys[1][0]}
        key_changes[first["no"]] = dict(cur_keys)
        for bar in bl[1:]:
            for staff_i, box in ((0, sysd["top"]), (1, sysd["bot"])):
                accs = sorted([g for g in sy["sg"] if g["name"] in ALTER and id(g) not in sy["key_glyph_ids"]
                               and box["top"] - 3.0 * sp <= g["y"] <= box["bot"] + 3.0 * sp
                               and bar["x0"] <= g["x"] <= bar["x0"] + 5.0 * sp], key=lambda g: g["x"])
                if not accs:
                    continue
                run = [accs[0]]
                for g in accs[1:]:
                    if g["x"] - run[-1]["x"] <= 1.35 * sp:
                        run.append(g)
                    else:
                        break
                if len(run) < 2:
                    continue
                kinds = [ALTER[g["name"]] for g in run]
                sharps = sum(1 for k in kinds if k > 0)
                flats = sum(1 for k in kinds if k < 0)
                acc = (sharps if sharps >= flats else -flats) if (sharps or flats) else 0
                sy["key_glyph_ids"] |= set(id(g) for g in run)
                key_changes.setdefault(bar["no"], {})[staff_i] = acc
                warnings.append(f"bar {bar['no']} {'treble' if staff_i == 0 else 'bass'}: mid-system key signature change to {acc:+d}")
    for bar in bars:
        ch = key_changes.get(bar["no"])
        if ch:
            for k, v in ch.items():
                cur_keys[k] = v
        bar["_key_by_staff"] = (cur_keys[0], cur_keys[1])
        bar["key"] = {"accidentals": cur_keys[0], "mode": "Major"}
        if cur_keys[0] != cur_keys[1]:
            warnings.append(f"bar {bar['no']}: staves carry different key signatures ({cur_keys[0]:+d}/{cur_keys[1]:+d}); model keeps the treble one")

    # 5. (events were attached in 2b)

    # 6. augmentation dots
    for sy in systems:
        sysd = sy["sysd"]
        sp = sysd["space"]
        dots = [g for g in sy["sg"] if g["name"] == "augmentationDot"]
        if not dots:
            continue
        pool = []
        for ev in sy["events"]:
            for h in ev["heads"]:
                pool.append((ev, h["x"], h["scale"], h["y"]))
        for ev in sy["rests"]:
            pool.append((ev, ev["glyph"]["x"], 1.0, ev["glyph"]["y"]))
        unmatched = 0
        for d in dots:
            best = None
            for ev, ax, s, ay in pool:
                dx = d["x"] - ax
                for idx, target in ((1, 1.82 * s * sp), (2, 2.42 * s * sp)):
                    err = abs(dx - target)
                    if err > 0.42 * s * sp:
                        continue
                    if ev["kind"] == "rest":
                        dy = abs(d["y"] - ay)
                        if dy > 0.9 * sp:
                            continue
                        dycost = dy * 0.2
                    else:
                        dy = min(abs(d["y"] - ay), abs(d["y"] - (ay - 0.5 * sp)))
                        if dy > 0.32 * sp:
                            continue
                        dycost = dy
                    score = err + dycost
                    if best is None or score < best[0]:
                        best = (score, ev, idx)
            if best is None:
                unmatched += 1
            else:
                best[1]["dots"] = max(best[1]["dots"], best[2])
        if unmatched:
            warnings.append(f"page {sy['pno'] + 1}: {unmatched} augmentation dots not matched to a note or rest")

    # 7. per-bar ordering, grace placement, measure-rest expansion
    for bar in bars:
        expected = meter_ticks(bar["time"])
        for staff_name in ("treble", "bass"):
            raw = sorted(bar["_ev"][staff_name], key=lambda e: (e["anchor"], 0 if e["grace"] else 1))
            ordered, pending = [], []
            for e in raw:
                if e["grace"]:
                    pending.append(e)
                else:
                    ordered.extend(pending)
                    pending = []
                    ordered.append(e)
            ordered.extend(pending)
            if not ordered:
                warnings.append(f"bar {bar['no']} {staff_name}: no events found; filled with a measure rest")
                ordered = [{"kind": "rest", "dur": "whole", "dots": 0, "tuplet": None, "grace": False,
                            "staff": 0 if staff_name == "treble" else 1, "anchor": (bar["x0"] + bar["x1"]) / 2,
                            "heads": []}]
            total = sum(event_ticks(e) for e in ordered)
            voices_raw = None
            if (total != expected and total == 3840 and len(ordered) == 1 and ordered[0]["kind"] == "rest"
                    and ordered[0]["dur"] == "whole" and not ordered[0]["dots"] and not ordered[0].get("tuplet")):
                parts, rem = _split_rest(expected)
                if rem:
                    warnings.append(f"bar {bar['no']} {staff_name}: measure rest for {bar['time']} left {rem} ticks")
                ordered = [{**ordered[0], "dur": p["dur"], "dots": p["dots"],
                            **({"tuplet": p["tuplet"]} if p.get("tuplet") else {})} for p in parts]
            elif total > expected:
                voices_raw = _split_two_voices(ordered, expected)
                if voices_raw is None:
                    removed = _select_removal(ordered, total - expected)
                    if removed is None:
                        rem = set()
                        cur = total
                        for e in reversed(ordered):
                            t = event_ticks(e)
                            if cur - t >= expected:
                                rem.add(id(e))
                                cur -= t
                            if cur == expected:
                                break
                        removed = rem if cur == expected else None
                    if removed:
                        warnings.append(f"bar {bar['no']} {staff_name}: overlapping voices or overfull measure "
                                        f"({total} > {expected} ticks at {bar['time']}); dropped {len(removed)} shorter events "
                                        f"to match the printed meter")
                        ordered = [e for e in ordered if id(e) not in removed]
                    else:
                        warnings.append(f"bar {bar['no']} {staff_name}: overfull measure ({total} > {expected} ticks) could not be trimmed")
            elif total < expected:
                missing = expected - total
                parts, rem = _split_rest(missing)
                last_x = ordered[-1]["anchor"] if ordered else bar["x0"]
                at = (last_x + bar["x1"]) / 2
                warnings.append(f"bar {bar['no']} {staff_name}: {missing} ticks missing at {bar['time']}; padded with rests")
                for p in parts:
                    ordered.append({"kind": "rest", "dur": p["dur"], "dots": p["dots"],
                                    "tuplet": p.get("tuplet"), "grace": False,
                                    "staff": 0 if staff_name == "treble" else 1,
                                    "anchor": at, "heads": []})
            if voices_raw is None:
                voices_raw = [ordered]
            out_voices = []
            for voice_raw in voices_raw:
                out = []
                for e in voice_raw:
                    item = {"kind": e["kind"], "dur": e["dur"], "dots": e["dots"], "grace": e["grace"],
                            "x": round(e["anchor"], 2)}
                    if e.get("tuplet"):
                        item["tuplet"] = e["tuplet"]
                    if e["kind"] == "note":
                        item["notes"] = []
                    out.append(item)
                out_voices.append(out)
            if len(out_voices) > 1:
                bar.setdefault("voices", {})[staff_name] = out_voices
            bar["staff"][staff_name] = out_voices[0]
            bar.setdefault("_links", {})[staff_name] = voices_raw

    # 8. pitches
    for sy in systems:
        sysd = sy["sysd"]
        sp = sysd["space"]
        clefs = sy["clefs"]
        key_ids = sy["key_glyph_ids"]
        for bar in _bars_of_system(model, sy["pno"], sy["si"]):
            key_t, key_b = bar["_key_by_staff"]
            free_accs = [g for g in sy["sg"] if g["name"] in ALTER and id(g) not in key_ids
                         and bar["x0"] - 0.3 * sp <= g["x"] <= bar["x1"] + 0.3 * sp]
            links = bar.get("_links", {})
            for staff_i, staff_name in ((0, "treble"), (1, "bass")):
                box = sysd["top"] if staff_i == 0 else sysd["bot"]
                key_acc = key_t if staff_i == 0 else key_b
                accs = [g for g in free_accs if box["top"] - 6 * sp <= g["y"] <= box["bot"] + 6 * sp]
                voice_outs = _staff_voices(bar, staff_name)
                raw_voices = links.get(staff_name) or []
                if raw_voices and not isinstance(raw_voices[0], list):
                    raw_voices = [raw_voices]
                while len(raw_voices) < len(voice_outs):
                    raw_voices.append([])
                all_heads = []
                for vi, events_out in enumerate(voice_outs):
                    raw = raw_voices[vi] if vi < len(raw_voices) else []
                    for i, ev in enumerate(events_out):
                        if ev["kind"] == "note" and i < len(raw):
                            for h in raw[i].get("heads", []):
                                all_heads.append((vi * 100000 + i, h))
                bound = _bind_accidentals(all_heads, accs, sp)
                kinds_x = []
                default_kind = "G" if staff_i == 0 else "F"
                for vi, events_out in enumerate(voice_outs):
                    raw = raw_voices[vi] if vi < len(raw_voices) else []
                    state = {}
                    for i, ev in enumerate(events_out):
                        if ev["kind"] != "note":
                            continue
                        src = raw[i] if i < len(raw) else None
                        notes = []
                        for h in (src.get("heads", []) if src is not None else []):
                            kind, shift = _active_clef(clefs, staff_i, h["x"], sp, default_kind)
                            kinds_x.append((h["x"], kind))
                            dia = CLEF_BASE[kind] + round((box["bot"] - h["y"]) / (sp / 2))
                            letter, octave = LETTERS[dia % 7], dia // 7
                            g = bound.get(id(h))
                            if g is not None:
                                val = ALTER[g["name"]]
                                state[(letter, octave)] = val
                            elif (letter, octave) in state:
                                val = state[(letter, octave)]
                            else:
                                val = _key_alters(key_acc, letter)
                            midi = 12 * (octave + 1) + SEMI[LETTERS.index(letter)] + val + shift
                            notes.append({"midi": midi, "name": _note_name(letter, val, octave), "letter": letter,
                                          "oct": octave, "acc": val,
                                          "clef": "treble" if kind == "G" else "bass" if kind == "F" else "treble",
                                          "cx": round(h["x"] + 0.6 * sp * h["scale"], 2), "cy": round(h["y"], 2)})
                        notes.sort(key=lambda n: (n["midi"], n["cx"]))
                        ev["notes"] = notes
                kinds_seq = []
                for _, kind in sorted(kinds_x, key=lambda item: item[0]):
                    if not kinds_seq or kinds_seq[-1] != kind:
                        kinds_seq.append(kind)
                start = kinds_seq[0] if kinds_seq else default_kind
                bar["clef"][staff_name] = "bass" if start == "F" else "treble"
                if len(set(kinds_seq)) > 1:
                    bar.setdefault("midbar_clefs", {})[staff_name] = [
                        "bass" if k == "F" else "treble" for k in kinds_seq]

    # 9. curves, marks, master
    ties, slurs, unresolved = _resolve_curves(model, ctx, warnings)
    model.update({"format": "guitar-pro-pdf-score/1", "meta": metadata or {}, "ties": ties,
                  "unresolved_arcs": unresolved, "slurs": slurs, "proposals": [],
                  "dynamics": [], "hairpins": [], "dims": [], "ottavas": [], "arpeggios": [],
                  "pedals": [], "tempo": [], "master": {}, "text_marks": [], "unsupported_marks": [],
                  "warnings": warnings})
    model["dynamics"], dyn_unsupported = _extract_dynamics(model, ctx, warnings)
    model["hairpins"] = _extract_hairpins(model, ctx, warnings)
    model["ottavas"] = _extract_ottavas(model, ctx, warnings)
    model["arpeggios"] = _extract_arpeggios(model, ctx, warnings)
    model["pedals"] = _extract_pedals(model, ctx, warnings)
    model["tempo"] = _extract_tempo(model, ctx, warnings)
    model["master"] = _extract_master(model, ctx, warnings)
    fermatas = _extract_fermatas(model, ctx, warnings)
    if fermatas:
        model["master"]["fermatas"] = fermatas
    art_unsupported = _apply_articulations(model, ctx, warnings)
    model["unsupported_marks"] = dyn_unsupported + art_unsupported
    model["text_marks"] = _extract_text_marks(model, ctx, warnings)
    from .model import apply_midbar_clef_policy
    apply_midbar_clef_policy(bars, warnings)
    for bar in bars:
        for k in [k for k in bar if k.startswith("_")]:
            bar.pop(k)
    return model
