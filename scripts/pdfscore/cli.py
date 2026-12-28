"""CLI for probe, extraction, model audit, overlay review, and deterministic self-tests."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from . import smufl
from .atoms import RuleBook, calibrate_bars, detect_staves, detect_systems, parse_page_atoms
from .marks import _paired_p, _system_for_y, extract_marks
from .model import DUR_TICKS, build_score_model, event_ticks, infer_meters, meter_ticks, validate_model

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


def prepare(pdf_path, out_dir=None, write_atoms=False):
    doc = _load_pdf(pdf_path)
    pages, warnings = [], []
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
        systems, system_warnings = detect_systems(staves, int(__import__("os").environ.get("GP_STAVES_PER_SYSTEM", "2")))
        warnings.extend(f"page {number + 1}: {w}" for w in staff_warnings + system_warnings)
        warnings.extend(f"page {number + 1}: {w}" for w in calibrate_bars(systems, atoms))
        record = {"number": number, "width": page.rect.width, "height": page.rect.height,
                  "kind": kind, "atoms": atoms, "staves": staves, "systems": systems,
                  "text_chars": len(text), "font_count": len(fonts), "image_count": len(images)}
        pages.append(record)
        if write_atoms and out_dir:
            atom_dir = Path(out_dir) / "atoms"
            atom_dir.mkdir(parents=True, exist_ok=True)
            (atom_dir / f"page-{number:03d}.json").write_text(json.dumps(atoms), encoding="utf-8")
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
    _, pages, warnings = prepare(args.pdf)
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
    doc, pages, warnings = prepare(args.pdf, out, write_atoms=True)
    metadata = {"title": args.title or Path(args.pdf).stem, "artist": args.artist or "",
                "program": 0, "staves": ["treble", "bass"]}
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
            raise ValueError("No supported two-staff systems found; see probe.json. Scanned PDFs still require the visual workflow")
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
    dynamic_at = {(d["bar"], d["staff"], d["event"]): d["value"] for d in model.get("dynamics", [])}
    for page in pages:
        if args.page is not None and page["number"] != args.page:
            continue
        for si, system in enumerate(page["systems"]):
            if args.system is not None and si != args.system:
                continue
            x0 = system["top"]["x0"] - 20
            x1 = system["top"]["x1"] + 20
            y0 = system["top"]["top"] - 6 * system["space"]
            y1 = system["bot"]["bot"] + 10 * system["space"]
            pix = doc[page["number"]].get_pixmap(matrix=pymupdf.Matrix(args.scale, args.scale),
                                                  clip=pymupdf.Rect(x0, y0, x1, y1), alpha=False)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            draw = ImageDraw.Draw(image)
            point = lambda x, y: ((x - x0) * args.scale, (y - y0) * args.scale)
            for bar in [b for b in model["bars"] if b["page"] == page["number"] and b["sys"] == si]:
                draw.text(point(bar["x0"] + 5, y0 + 10), f"#{bar['no']}", fill=(0, 120, 0), font=font)
                for staff_name, staff_box in (("treble", system["top"]), ("bass", system["bot"])):
                    for ei, event in enumerate(bar["staff"][staff_name]):
                        if event["kind"] == "rest":
                            draw.text(point(event["x"] - 10, staff_box["top"] + 20), f"[R {event['dur']}]", fill=(0, 0, 220), font=small)
                            continue
                        for note in event["notes"]:
                            draw.text(point(note["cx"] + 8, note["cy"] - 20), note["name"], fill=(210, 0, 0), font=small)
                        dynamic = dynamic_at.get((bar["no"], staff_name, ei))
                        if dynamic:
                            draw.text(point(event["x"], staff_box["bot"] + 8), f"[{dynamic}]", fill=(0, 90, 190), font=small)
            path = out / f"p{page['number']:02d}-s{si:02d}.png"
            image.save(path)
            generated.append(str(path))
    print(json.dumps({"overlays": len(generated), "files": generated}, ensure_ascii=False))
    return 0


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
    print("PDF SELF-TEST PASS: normalized rules, staff calibration, meter and tick validation")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="pdf_transcribe.py", description=__doc__)
    parser.add_argument("--rules", default=str(DEFAULT_RULES), help="Normalized glyph rule JSON")
    sub = parser.add_subparsers(dest="command", required=True)
    probe = sub.add_parser("probe", help="Classify PDF and detect score geometry")
    probe.add_argument("pdf"); probe.add_argument("--out", required=True)
    probe.set_defaults(func=command_probe)
    extract = sub.add_parser("extract", help="Extract a pdf-score/1 model from a fontless vector PDF")
    extract.add_argument("pdf"); extract.add_argument("--out", required=True)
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
    overlay = sub.add_parser("overlay", help="Render source systems with transcription labels")
    overlay.add_argument("model"); overlay.add_argument("--pdf"); overlay.add_argument("--out", required=True)
    overlay.add_argument("--scale", type=float, default=1.0)
    overlay.add_argument("--page", type=int, help="Zero-based page number")
    overlay.add_argument("--system", type=int, help="Zero-based system number within the page")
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
