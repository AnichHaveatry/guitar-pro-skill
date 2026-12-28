"""CLI for probe, extraction, model audit, diagnostics, overlay review, and deterministic self-tests."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import sys
from pathlib import Path

from . import smufl
from .atoms import RuleBook, _detect_staves_per_system, calibrate_bars, detect_staves, detect_systems, parse_page_atoms
from .marks import _paired_p, _system_for_y, extract_marks
from .model import (DUR_TICKS, _bar_staff_names, _iter_staff_voices, build_score_model, event_ticks,
                    extract_page_events, infer_meters, meter_ticks, validate_model)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RULES = ROOT / "data" / "glyph-rules.json"


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_pdf(path):
    try:
        import pymupdf
    except ImportError as exc:
        raise RuntimeError("PyMuPDF is required for PDF commands: python -m pip install pymupdf") from exc
    doc = pymupdf.open(path)
    if doc.needs_pass:
        raise ValueError("Encrypted PDF is not supported")
    return doc


def prepare(pdf_path, out_dir=None, write_atoms=False, staves_per_system=None):
    doc = _load_pdf(pdf_path)
    pages, warnings = [], []
    fontless = []
    for number in range(len(doc)):
        page = doc[number]
        text = page.get_text().strip()
        fonts = page.get_fonts()
        images = page.get_images(full=True)
        if smufl.looks_like_smufl(page):
            lay = smufl.page_layout(page, number, warnings)
            pages.append({"number": number, "width": page.rect.width, "height": page.rect.height,
                          "kind": "smufl-text-pdf", "atoms": [], "staves": lay["staves"],
                          "systems": lay["systems"], "text_chars": len(text),
                          "font_count": len(fonts), "image_count": len(images)})
            continue
        try:
            atoms = parse_page_atoms(doc, number)
        except Exception as exc:
            warnings.append(f"page {number + 1}: vector atom parser failed ({exc}); page skipped")
            atoms = []
        kind = "fontless-vector" if atoms and not fonts and not images else "scanned-image" if images and not text else "text-or-mixed-pdf"
        staves, staff_warnings = detect_staves(atoms, page.rect.width)
        warnings.extend(f"page {number + 1}: {w}" for w in staff_warnings)
        record = {"number": number, "width": page.rect.width, "height": page.rect.height,
                  "kind": kind, "atoms": atoms, "staves": staves, "systems": [],
                  "text_chars": len(text), "font_count": len(fonts), "image_count": len(images)}
        pages.append(record)
        if atoms:
            fontless.append(record)
        if write_atoms and out_dir:
            atom_dir = Path(out_dir) / "atoms"
            atom_dir.mkdir(parents=True, exist_ok=True)
            (atom_dir / f"page-{number:03d}.json").write_text(json.dumps(atoms), encoding="utf-8")
    # One staff count per document: short final pages can fool per-page gap heuristics.
    count = staves_per_system
    if count is None and os.environ.get("GP_STAVES_PER_SYSTEM"):
        count = int(os.environ["GP_STAVES_PER_SYSTEM"])
    if count is None and fontless:
        votes = {}
        for rec in fontless:
            k = _detect_staves_per_system(rec["staves"]) if len(rec["staves"]) > 1 else None
            if k:
                votes[k] = votes.get(k, 0) + len(rec["staves"])
        if votes:
            count = max(votes, key=lambda k: (votes[k], -k))
    for rec in fontless:
        systems, system_warnings = detect_systems(rec["staves"], rec["atoms"], count)
        warnings.extend(f"page {rec['number'] + 1}: {w}" for w in system_warnings)
        warnings.extend(f"page {rec['number'] + 1}: {w}" for w in calibrate_bars(systems, rec["atoms"]))
        rec["systems"] = systems
    return doc, pages, warnings


def _probe_data(pdf_path, pages, warnings):
    return {"format": "guitar-pro-pdf-probe/1", "source": {"path": str(Path(pdf_path).resolve())},
            "pages": [{"page": p["number"] + 1, "kind": p["kind"], "width": p["width"], "height": p["height"],
                       "atoms": len(p["atoms"]), "staves": len(p["staves"]), "systems": len(p["systems"]),
                       "bars": sum(len(s.get("bars", [])) for s in p["systems"]),
                       "text_chars": p["text_chars"], "fonts": p["font_count"], "images": p["image_count"]}
                      for p in pages],
            "warnings": warnings}


def command_probe(args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    _, pages, warnings = prepare(args.pdf, staves_per_system=args.staves_per_system)
    data = _probe_data(args.pdf, pages, warnings)
    (out / "probe.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"pages": len(pages), "systems": sum(len(p["systems"]) for p in pages),
                      "bars": sum(len(s.get("bars", [])) for p in pages for s in p["systems"]),
                      "kinds": sorted({p["kind"] for p in pages}), "warnings": len(warnings),
                      "output": str(out / "probe.json")}, ensure_ascii=False))
    return 0


def command_extract(args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    doc, pages, warnings = prepare(args.pdf, out, write_atoms=True,
                                   staves_per_system=args.staves_per_system)
    first_system = next((p["systems"][0] for p in pages if p.get("systems")), None)
    staff_names = list(first_system.get("staff_names", ["treble", "bass"])) if first_system else ["treble", "bass"]
    metadata = {"title": args.title or Path(args.pdf).stem, "artist": args.artist or "",
                "program": 0, "staves": staff_names}
    if getattr(args, "parts_json", None):
        metadata["parts"] = json.loads(Path(args.parts_json).read_text(encoding="utf-8"))
    for key, value in (("subTitle", args.subtitle), ("album", args.album), ("words", args.words),
                       ("music", args.music), ("copyright", args.copyright), ("tab", args.tab),
                       ("instructions", args.instructions), ("notices", args.notices)):
        if value:
            metadata[key] = value
    smufl_pages = [p for p in pages if p["kind"] == "smufl-text-pdf"]
    if smufl_pages and len(smufl_pages) == len(pages):
        model = smufl.extract_model(args.pdf, doc, metadata)
        tool = "pdf_transcribe.py/smufl-1"
        if args.meter != "auto":
            for bar in model["bars"]:
                bar["time"] = args.meter
            model["warnings"].append(f"--meter {args.meter} overrides the printed time signatures")
    else:
        supported = [p for p in pages if p["kind"] == "fontless-vector" and p["systems"]]
        if not supported:
            probe = _probe_data(args.pdf, pages, warnings)
            (out / "probe.json").write_text(json.dumps(probe, ensure_ascii=False, indent=2), encoding="utf-8")
            raise ValueError("No supported fontless-vector systems found; see probe.json. Scanned PDFs still require the visual workflow")
        if smufl_pages:
            warnings.append(f"{len(smufl_pages)} SMuFL text-layer pages ignored (mixed document)")
        rulebook = RuleBook(args.rules)
        model = build_score_model(pages, rulebook, metadata)
        model["warnings"] = warnings + model["warnings"]
        if args.meter != "auto":
            model["warnings"].extend(infer_meters(model["bars"], args.meter))
        extract_marks(model, pages, rulebook)
        tool = "pdf_transcribe.py/1"
    if args.mode:
        for bar in model["bars"]:
            bar["key"]["mode"] = args.mode
    if args.tempo:
        if model["tempo"]:
            model["warnings"].append("Detected tempo marks kept; --tempo only supplies a missing initial tempo")
        else:
            model["tempo"] = [{"bar": 1, "bpm": args.tempo}]
    model["source"] = {"path": str(Path(args.pdf).resolve()), "sha256": _sha256(args.pdf), "pages": len(pages)}
    if tool == "pdf_transcribe.py/smufl-1":
        model["provenance"] = {"tool": tool, "rules": "scripts/pdfscore/smufl.py (SMuFL text layer + vector geometry)"}
    else:
        model["provenance"] = {"tool": tool, "rules": str(Path(args.rules).resolve()),
                               "rules_sha256": _sha256(args.rules)}
    if not model["tempo"]:
        model["warnings"].append("No tempo detected; set meta tempo before building (builder defaults to 120 with a warning)")
    audit = validate_model(model)
    (out / "score.json").write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "proposals.json").write_text(json.dumps(model["proposals"], ensure_ascii=False, indent=2), encoding="utf-8")
    notes = sum(len(e["notes"]) for b in model["bars"] for events in b["staff"].values() for e in events if e["kind"] == "note")
    print(json.dumps({"tool": tool, "bars": len(model["bars"]), "notes": notes, "ties": len(model["ties"]),
                      "slurs": len(model.get("slurs", [])),
                      "dynamics": len(model["dynamics"]), "hairpins": len(model["hairpins"]),
                      "ottavas": len(model["ottavas"]), "arpeggios": len(model["arpeggios"]),
                      "pedal_markers": len(model["pedals"]), "tempo": len(model["tempo"]),
                      "fermatas": len((model.get("master") or {}).get("fermatas", [])),
                      "text_marks": len(model.get("text_marks", [])),
                      "unsupported_marks": len(model.get("unsupported_marks", [])),
                      "tick_errors": len(audit["errors"]), "warnings": len(audit["warnings"]),
                      "unclassified_clusters": len(model["proposals"]),
                      "model": str(out / "score.json"), "audit": str(out / "audit.json")}, ensure_ascii=False))
    if audit["errors"]:
        for error in audit["errors"][:8]:
            print("  ERROR " + error, file=sys.stderr)
    return 0 if audit["pass"] else 2


def command_audit(args):
    model = json.loads(Path(args.model).read_text(encoding="utf-8"))
    if model.get("format") != "guitar-pro-pdf-score/1":
        raise ValueError("Expected guitar-pro-pdf-score/1 model")
    report = validate_model(model)
    if args.out:
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(("PASS" if report["pass"] else "FAIL") + f": {len(model['bars'])} bars, {len(report['errors'])} errors, {len(report['warnings'])} warnings")
    for error in report["errors"][:20]:
        print("  ERROR " + error)
    for warning in report["warnings"][:20]:
        print("  WARN " + warning)
    return 0 if report["pass"] else 2


def _parse_bars(spec):
    if not spec:
        return None
    out = set()
    for piece in str(spec).split(","):
        piece = piece.strip()
        if not piece:
            continue
        if "-" in piece:
            a, b = piece.split("-", 1)
            out.update(range(int(a), int(b) + 1))
        else:
            out.add(int(piece))
    return out


def _system_boxes(system):
    names = system.get("staff_names")
    staves = system.get("staves")
    if staves:
        if not names:
            names = [f"staff{i + 1}" for i in range(len(staves))]
        return names, staves
    return ["treble", "bass"], [system["top"], system["bot"]]


def command_events(args):
    model = json.loads(Path(args.model).read_text(encoding="utf-8"))
    if model.get("format") != "guitar-pro-pdf-score/1":
        raise ValueError("Expected guitar-pro-pdf-score/1 model")
    bars_filter = _parse_bars(args.bars)
    staff_filter = set(s.strip() for s in args.staff.split(",") if s.strip()) if args.staff else None
    rows = []
    for bar in model["bars"]:
        if bars_filter is not None and bar["no"] not in bars_filter:
            continue
        for staff, voice, events in _iter_staff_voices(bar):
            if staff_filter is not None and staff not in staff_filter:
                continue
            if args.voice is not None and voice != args.voice:
                continue
            for index, event in enumerate(events):
                if event["kind"] == "note":
                    notes = " ".join(f"{n.get('name') or '?'}({n['midi']})" for n in event.get("notes", []))
                else:
                    notes = "-"
                lyric = event.get("lyric")
                if lyric is None and isinstance(event.get("lyrics"), list):
                    lyric = " | ".join("" if v is None else str(v) for v in event["lyrics"])
                rows.append({"bar": bar["no"], "page": bar.get("page"), "sys": bar.get("sys"),
                             "staff": staff, "voice": voice, "idx": index, "kind": event["kind"],
                             "dur": event["dur"], "dots": event.get("dots", 0),
                             "tuplet": event.get("tuplet"), "grace": bool(event.get("grace")),
                             "ticks": event_ticks(event), "x": event.get("x"),
                             "notes": notes, "lyric": lyric or ""})
    if args.format == "json":
        text = json.dumps(rows, ensure_ascii=False, indent=2)
    elif args.format == "csv":
        buf = io.StringIO()
        fields = ["bar", "page", "sys", "staff", "voice", "idx", "kind", "dur", "dots", "tuplet",
                  "grace", "ticks", "x", "notes", "lyric"]
        writer = csv.DictWriter(buf, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "tuplet": "" if row["tuplet"] is None else ":".join(map(str, row["tuplet"]))})
        text = buf.getvalue()
    else:
        header = f"{'bar':>4} {'p':>2} {'s':>2} {'staff':<8} {'v':>2} {'idx':>3} {'dur':<16} {'ticks':>5} {'x':>7}  notes"
        lines = [header]
        for row in rows:
            dur = row["dur"] + "." * row["dots"]
            if row["tuplet"]:
                dur += f" {row['tuplet'][0]}:{row['tuplet'][1]}"
            if row["grace"]:
                dur = "grace " + dur
            note_text = row["notes"]
            if row["lyric"]:
                note_text += f"  [{row['lyric']}]"
            x = "" if row["x"] is None else f"{row['x']:.2f}"
            lines.append(f"{row['bar']:>4} {row['page'] if row['page'] is not None else '':>2} "
                         f"{row['sys'] if row['sys'] is not None else '':>2} {row['staff']:<8} {row['voice']:>2} "
                         f"{row['idx']:>3} {dur:<16} {row['ticks']:>5} {x:>7}  {note_text}")
        text = "\n".join(lines) + "\n"
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(json.dumps({"events": len(rows), "bars": len(model["bars"]), "output": str(out)}, ensure_ascii=False))
    else:
        sys.stdout.write(text)
    return 0


def command_raw(args):
    doc, pages, warnings = prepare(args.pdf, staves_per_system=args.staves_per_system)
    if args.page is not None:
        pages = [p for p in pages if p["number"] == args.page]
    smufl_pages = [p for p in pages if p["kind"] == "smufl-text-pdf"]
    fontless_pages = [p for p in pages if p["kind"] == "fontless-vector" and p.get("systems")]
    if not smufl_pages and not fontless_pages:
        raise ValueError("No supported SMuFL or fontless-vector pages found; run probe first")
    data = {"format": "guitar-pro-pdf-raw/1",
            "source": {"path": str(Path(args.pdf).resolve()), "pages": len(pages)},
            "kind": "mixed" if smufl_pages and fontless_pages else "smufl-text-pdf" if smufl_pages else "fontless-vector",
            "warnings": list(warnings), "systems": [], "bars": []}
    if smufl_pages:
        raw = smufl.raw_events(doc)
        data["warnings"].extend(raw["warnings"])
        allowed = {p["number"] for p in smufl_pages}
        data["systems"] = [s for s in raw["systems"] if s["page"] in allowed]
    if fontless_pages:
        rulebook = RuleBook(args.rules)
        for page in fontless_pages:
            records, _ = extract_page_events(page, rulebook, data["warnings"])
            data["bars"].extend(records)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    events = sum(len(s["events"]) for s in data["systems"]) + sum(
        len(events) for bar in data["bars"] for events in bar["staff"].values())
    print(json.dumps({"kind": data["kind"], "systems": len(data["systems"]), "bars": len(data["systems"]) and sum(len(s["bars"]) for s in data["systems"]) or len(data["bars"]),
                      "raw_events": events, "warnings": len(data["warnings"]), "output": str(out)}, ensure_ascii=False))
    return 0


def command_crop(args):
    import pymupdf
    model = json.loads(Path(args.model).read_text(encoding="utf-8"))
    if model.get("format") != "guitar-pro-pdf-score/1":
        raise ValueError("Expected guitar-pro-pdf-score/1 model")
    pdf = args.pdf or model.get("source", {}).get("path")
    if not pdf:
        raise ValueError("Pass --pdf when the model has no source.path")
    doc, pages, _ = prepare(pdf, staves_per_system=args.staves_per_system)
    page_by_no = {p["number"]: p for p in pages}
    bars_filter = _parse_bars(args.bars)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for bar in model["bars"]:
        if bars_filter is not None and bar["no"] not in bars_filter:
            continue
        page = page_by_no.get(bar.get("page"))
        if page is None:
            continue
        systems = page.get("systems") or []
        si = bar.get("sys", 0)
        if not (0 <= si < len(systems)):
            continue
        system = systems[si]
        _, boxes = _system_boxes(system)
        space = system.get("space") or boxes[0].get("space") or 5.0
        x0 = max(0.0, bar["x0"] - 1.5 * space)
        x1 = min(page["width"], bar["x1"] + 1.5 * space)
        y0 = max(0.0, min(box["top"] for box in boxes) - 7 * space)
        y1 = min(page["height"], max(box["bot"] for box in boxes) + 11 * space)
        if x1 <= x0 or y1 <= y0:
            continue
        pix = doc[page["number"]].get_pixmap(matrix=pymupdf.Matrix(args.scale, args.scale),
                                              clip=pymupdf.Rect(x0, y0, x1, y1), alpha=False)
        path = out / f"bar-{bar['no']:04d}.png"
        pix.save(str(path))
        written.append({"bar": bar["no"], "page": page["number"] + 1, "sys": si + 1,
                        "rect": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
                        "width": pix.width, "height": pix.height, "file": str(path)})
    print(json.dumps({"crops": len(written), "files": written}, ensure_ascii=False))
    return 0


def command_overlay(args):
    import pymupdf
    from PIL import Image, ImageDraw, ImageFont
    model = json.loads(Path(args.model).read_text(encoding="utf-8"))
    pdf = args.pdf or model.get("source", {}).get("path")
    if not pdf:
        raise ValueError("Pass --pdf when the model has no source.path")
    doc = pymupdf.open(pdf)
    _, pages, _ = prepare(pdf)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        font = ImageFont.truetype("arialbd.ttf", max(12, round(20 * args.scale)))
        small = ImageFont.truetype("arial.ttf", max(11, round(16 * args.scale)))
    except OSError:
        font = small = ImageFont.load_default()
    generated = []
    bars_filter = _parse_bars(args.bars)
    dynamic_at = {(d["bar"], d["staff"], d.get("voice", 0), d["event"]): d["value"]
                  for d in model.get("dynamics", [])}
    voice_colors = [(210, 0, 0), (150, 0, 170), (205, 110, 0), (0, 140, 140)]
    for page in pages:
        if args.page is not None and page["number"] != args.page:
            continue
        for si, system in enumerate(page["systems"]):
            if args.system is not None and si != args.system:
                continue
            system_bars = [b for b in model["bars"] if b["page"] == page["number"] and b["sys"] == si
                           and (bars_filter is None or b["no"] in bars_filter)]
            if bars_filter is not None and not system_bars:
                continue
            names, boxes = _system_boxes(system)
            box_by_staff = dict(zip(names, boxes))
            space = system.get("space") or boxes[0].get("space") or 5.0
            x0 = min(box["x0"] for box in boxes) - 20
            x1 = max(box["x1"] for box in boxes) + 20
            y0 = min(box["top"] for box in boxes) - 6 * space
            y1 = max(box["bot"] for box in boxes) + 10 * space
            pix = doc[page["number"]].get_pixmap(matrix=pymupdf.Matrix(args.scale, args.scale),
                                                  clip=pymupdf.Rect(x0, y0, x1, y1), alpha=False)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            draw = ImageDraw.Draw(image)
            point = lambda x, y: ((x - x0) * args.scale, (y - y0) * args.scale)
            for bar in system_bars:
                draw.text(point(bar["x0"] + 5, y0 + 10), f"#{bar['no']}", fill=(0, 120, 0), font=font)
                for staff_name, staff_box in box_by_staff.items():
                    if staff_name not in _bar_staff_names(bar):
                        continue
                    for voice, events in enumerate(_staff_voices_of(bar, staff_name)):
                        color = voice_colors[voice % len(voice_colors)]
                        for ei, event in enumerate(events):
                            if event["kind"] == "rest":
                                prefix = f"v{voice} " if len(_staff_voices_of(bar, staff_name)) > 1 else ""
                                label = f"[{prefix}R {event['dur']}{'.' * event.get('dots', 0)}]"
                                draw.text(point(event["x"] - 10, staff_box["top"] + 20 + voice * 14), label,
                                          fill=(0, 0, 220), font=small)
                                continue
                            for note in event["notes"]:
                                label = note.get("name") or str(note["midi"])
                                draw.text(point(note["cx"] + 8, note["cy"] - 20 - voice * 13), label,
                                          fill=color, font=small)
                            dynamic = dynamic_at.get((bar["no"], staff_name, voice, ei))
                            if dynamic:
                                draw.text(point(event["x"], staff_box["bot"] + 8 + voice * 14), f"[{dynamic}]",
                                          fill=(0, 90, 190), font=small)
            path = out / f"p{page['number']:02d}-s{si:02d}.png"
            image.save(path)
            generated.append(str(path))
    print(json.dumps({"overlays": len(generated), "files": generated}, ensure_ascii=False))
    return 0


def _staff_voices_of(bar, staff):
    voices = (bar.get("voices") or {}).get(staff)
    if isinstance(voices, list) and voices:
        return voices
    return [bar.get("staff", {}).get(staff, [])]


def command_self_test(args):
    rulebook = RuleBook(DEFAULT_RULES)
    atom = {"op": "f", "nc": 8, "nl": 0, "npts": 24, "nx": 0, "xx": 32.5, "ny": 0, "xy": 26,
            "closed": True, "fill": True, "stroke": False, "lw": 0}
    assert "filled_head" in rulebook.labels_for(atom, 25)
    atom["xx"], atom["xy"] = 65, 52
    assert "filled_head" in rulebook.labels_for(atom, 50)
    lines = []
    for i in range(5):
        lines.append({"op": "S", "nc": 0, "nl": 1, "nx": 100, "xx": 2100,
                      "ny": 100 + i * 25, "xy": 100 + i * 25})
    staves, warnings = detect_staves(lines, 2200)
    assert len(staves) == 1 and staves[0]["space"] == 25, (staves, warnings)
    assert meter_ticks("12/8") == 5760
    triplet = {"kind": "note", "dur": "16th", "tuplet": [3, 2], "dots": 0}
    assert event_ticks(triplet) == 160
    model = {"bars": [{"no": 1, "time": "4/4", "staff": {"treble": [dict(triplet) for _ in range(24)],
             "bass": [{"kind": "note", "dur": "whole", "dots": 0}]}}],
             "warnings": [], "proposals": [], "unresolved_arcs": []}
    assert validate_model(model)["pass"]
    page = {"number": 0, "systems": [
        {"top": {"top": 63.1}, "bot": {"bot": 145.6}},
        {"top": {"top": 220.6}, "bot": {"bot": 293.1}}]}
    # A hairpin wedge ~6 spaces below a bass staff belongs to that system (the old 3-space window dropped it).
    assert _system_for_y(page, 175.0, 5.0, above=6, below=7) == 0
    assert _system_for_y(page, 175.0, 5.0, above=6, below=3) is None
    p_atoms = [{"nx": 345.2, "ny": 100.0, "xy": 112.0}, {"nx": 352.3, "ny": 100.0, "xy": 112.0}]
    p_labels = [["dynamic_p"], ["dynamic_p"]]
    assert _paired_p(p_atoms, p_labels, 0, 5.0) == 1 and _paired_p(p_atoms, p_labels, 1, 5.0) is None
    # PDF matrix composition is old CTM x new matrix (point transform applies the new one first).
    from .atoms import _mul
    assert _mul([1, 0, 0, 1, 10, 0], [2, 0, 0, 2, 0, 0]) == [2, 0, 0, 2, 10, 0]
    # Fontless multi-staff: 4-staff systems with a brace over the first two staves.
    boxes = []
    for sys_i in range(3):
        base = 100 + sys_i * 355
        for j in range(4):
            gap = 25 if j else 0
            top = boxes[-1]["bot"] + gap if j else base
            boxes.append({"top": top, "bot": top + 40, "x0": 100, "x1": 1000, "space": 10})
    assert _detect_staves_per_system(boxes) == 4
    brace = {"nx": 92, "ny": 96, "xx": 100, "xy": 190}
    systems, _ = detect_systems(boxes, [brace], None)
    assert len(systems) == 3 and systems[0]["staff_names"] == ["staff1", "staff2", "staff3", "staff4"]
    assert systems[0]["part_groups"] == [[0, 1], [2], [3]], systems[0]["part_groups"]
    # Multi-voice model validation reports the faulty voice slot.
    bad = {"bars": [{"no": 1, "time": "4/4", "staff": {"treble": [{"kind": "rest", "dur": "whole"}],
           "bass": [{"kind": "rest", "dur": "whole"}]},
           "voices": {"treble": [[{"kind": "rest", "dur": "whole"}], [{"kind": "rest", "dur": "quarter"}]]}}],
           "warnings": [], "proposals": [], "unresolved_arcs": []}
    bad_report = validate_model(bad)
    assert not bad_report["pass"] and any("bar 1 treble v1" in e for e in bad_report["errors"])
    # SMuFL: two voices split by stem direction with flex rests balancing the ticks.
    def ev(kind, dur, anchor, direction=None):
        e = {"kind": kind, "dur": dur, "dots": 0, "grace": False, "anchor": anchor}
        if kind == "note":
            e["dir"] = direction
        return e
    split = smufl._split_two_voices([ev("note", "quarter", 1, "up"), ev("note", "quarter", 1, "down"),
                                      ev("rest", "quarter", 1), ev("note", "quarter", 2, "down")], 1920)
    assert split and [sum(event_ticks(e) for e in v) for v in split] == [1920, 1920]
    rest_parts, rem = smufl._split_rest(320)
    assert rem == 0 and any(p.get("tuplet") == [3, 2] for p in rest_parts), rest_parts
    assert sum(event_ticks({"kind": "rest", **p}) for p in rest_parts) == 320
    bars_x = [{"x0": 100, "x1": 300}, {"x0": 300, "x1": 500}]
    assert smufl._bar_index_for_x(bars_x, 297, 5) == 0 and smufl._bar_index_for_x(bars_x, 299.5, 5) == 1
    # A pedal mark without a drawn continuation line closes at the system end instead of crashing.
    sysd = {"top": {"top": 100, "bot": 140, "x0": 100, "x1": 400},
            "bot": {"top": 200, "bot": 240, "x0": 100, "x1": 400},
            "space": 5, "x0": 100, "x1": 400,
            "bars": [{"x0": 100, "x1": 400, "left": "none", "right": "none"}]}
    sy = {"pno": 0, "si": 0, "sysd": sysd, "sg": [],
          "lay": {"glyphs": [{"name": "keyboardPedalPed", "x": 150, "y": 255, "size": 20}],
                  "texts": [], "draw": {"hlines": [], "vlines": [], "brackets": []}}}
    pedal_model = {"bars": [{"no": 1, "page": 0, "sys": 0, "x0": 100, "x1": 400, "time": "4/4",
                             "key": {"accidentals": 0, "mode": "Major"}, "clef": {},
                             "staff": {"treble": [{"kind": "rest", "dur": "whole", "dots": 0, "x": 150}],
                                       "bass": [{"kind": "rest", "dur": "whole", "dots": 0, "x": 150}]}}]}
    from collections import defaultdict
    pedal_ctx = {"systems": [sy], "sys_by_key": {(0, 0): sy},
                 "by_page": defaultdict(list, {0: [sy]})}
    pedal_warnings = []
    pedal_marks = smufl._extract_pedals(pedal_model, pedal_ctx, pedal_warnings)
    assert len(pedal_marks) == 2 and pedal_marks[0]["type"] == "down" and pedal_marks[1]["type"] == "up"
    assert any("never released" in w for w in pedal_warnings)
    print("PDF SELF-TEST PASS: normalized rules, staff calibration, meter, multi-voice, pedal and tick validation")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="pdf_transcribe.py", description=__doc__)
    parser.add_argument("--rules", default=str(DEFAULT_RULES), help="Normalized glyph rule JSON")
    sub = parser.add_subparsers(dest="command", required=True)
    for sub_parser in (probe_parser := sub.add_parser("probe", help="Classify PDF and detect score geometry"),):
        sub_parser.add_argument("pdf"); sub_parser.add_argument("--out", required=True)
        sub_parser.add_argument("--staves-per-system", type=int, default=None,
                                help="Explicit staves per system (default: auto-detect)")
        sub_parser.set_defaults(func=command_probe)
    extract = sub.add_parser("extract", help="Extract a pdf-score/1 model from a SMuFL or fontless-vector PDF")
    extract.add_argument("pdf"); extract.add_argument("--out", required=True)
    extract.add_argument("--staves-per-system", type=int, default=None,
                         help="Explicit staves per system (default: auto-detect)")
    extract.add_argument("--parts-json", help="JSON file with meta.parts (name/program/transposition/staves)")
    extract.add_argument("--meter", default="auto", help="auto or a literal meter such as 4/4, 3/4, 12/8")
    extract.add_argument("--mode", choices=["Major", "Minor"], help="Key-signature mode; pitches are unchanged")
    extract.add_argument("--tempo", type=int, help="Initial BPM used only when no tempo is detected")
    extract.add_argument("--title"); extract.add_argument("--artist")
    extract.add_argument("--subtitle"); extract.add_argument("--album")
    extract.add_argument("--music", "--composer", dest="music", help="Composer credit (GP 'Music' field)")
    extract.add_argument("--words", "--lyricist", dest="words", help="Lyricist credit (GP 'Words' field)")
    extract.add_argument("--copyright"); extract.add_argument("--tab", help="Tablature/arrangement credit (GP 'Tabber')")
    extract.add_argument("--instructions"); extract.add_argument("--notices")
    extract.set_defaults(func=command_extract)
    audit = sub.add_parser("audit", help="Validate every staff-bar tick sum and report unresolved items")
    audit.add_argument("model"); audit.add_argument("--out")
    audit.set_defaults(func=command_audit)
    events = sub.add_parser("events", help="Print a per-event note-name table (text, csv or json)")
    events.add_argument("model")
    events.add_argument("--bars", help="Bar numbers or ranges such as 1-4,7")
    events.add_argument("--staff", help="Comma-separated staff names")
    events.add_argument("--voice", type=int, help="Only this voice index")
    events.add_argument("--format", choices=["text", "json", "csv"], default="text")
    events.add_argument("--out", help="Write to a file instead of stdout")
    events.set_defaults(func=command_events)
    raw = sub.add_parser("raw", help="Export uncropped raw parser events before trimming/padding")
    raw.add_argument("pdf"); raw.add_argument("--out", required=True)
    raw.add_argument("--page", type=int, help="Zero-based page number")
    raw.add_argument("--staves-per-system", type=int, default=None,
                     help="Explicit staves per system (default: auto-detect)")
    raw.set_defaults(func=command_raw)
    crop = sub.add_parser("crop", help="Render high-resolution PNG crops of individual bars")
    crop.add_argument("model"); crop.add_argument("--pdf"); crop.add_argument("--out", required=True)
    crop.add_argument("--scale", type=float, default=3.0)
    crop.add_argument("--bars", help="Bar numbers or ranges such as 1-4,7 (default: all)")
    crop.add_argument("--staves-per-system", type=int, default=None,
                      help="Explicit staves per system for fontless scores")
    crop.set_defaults(func=command_crop)
    overlay = sub.add_parser("overlay", help="Render source systems with transcription labels")
    overlay.add_argument("model"); overlay.add_argument("--pdf"); overlay.add_argument("--out", required=True)
    overlay.add_argument("--scale", type=float, default=1.0)
    overlay.add_argument("--page", type=int, help="Zero-based page number")
    overlay.add_argument("--system", type=int, help="Zero-based system number within the page")
    overlay.add_argument("--bars", help="Bar numbers or ranges such as 1-4,7")
    overlay.set_defaults(func=command_overlay)
    self_test = sub.add_parser("self-test", help="Run deterministic tests without external files")
    self_test.set_defaults(func=command_self_test)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        if __import__("os").environ.get("GP_DEBUG"):
            raise
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
