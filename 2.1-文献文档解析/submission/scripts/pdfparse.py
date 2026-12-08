#!/usr/bin/env python3
"""Deterministic reading-order reconstruction and evidence gate for research PDF parsing.

Input lines.json uses top-left origin, y increasing downward, one entry per text line:
{"case_id", "source_file", "extractor", "degraded", "pages":
  [{"page": 1, "width": 612.0, "height": 792.0,
    "lines": [{"text": "...", "x0": .., "y0": .., "x1": .., "y1": ..}]}]}
Standard library only; no network; byte-identical output on repeated runs.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

HEADING_RE = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+\S|abstract\b|introduction\b|methods?\b|materials?\b|results?\b|discussion\b|conclusions?\b|references\b|acknowledg|appendix|supplementary)", re.I)
CAPTION_RE = re.compile(r"^(?:fig(?:ure)?\.?\s*\d+|table\s*\d+|scheme\s*\d+|chart\s*\d+)", re.I)
PAGE_NUMBER_RE = re.compile(r"^(?:page\s*)?\d+(?:\s*(?:of|/)\s*\d+)?$|^[-–—]\s*\d+\s*[-–—]$", re.I)
EQUATION_TAG_RE = re.compile(r"\((\d+[a-z]?)\)\s*$")


def read_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def clean_text(value):
    return re.sub(r"\s+", " ", value).strip() if isinstance(value, str) else ""


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    raise SystemExit(code)


def validate_lines(doc):
    errors = []
    if not isinstance(doc, dict):
        return ["lines document must be an object"]
    pages = doc.get("pages")
    if not isinstance(pages, list):
        return ["pages must be an array"]
    seen = set()
    for index, page in enumerate(pages):
        label = f"pages[{index}]"
        if not isinstance(page, dict):
            errors.append(f"{label}: not an object")
            continue
        number = page.get("page")
        if not isinstance(number, int) or isinstance(number, bool) or number < 1:
            errors.append(f"{label}: page must be a positive integer")
        elif number in seen:
            errors.append(f"{label}: duplicate page number {number}")
        else:
            seen.add(number)
        width, height = page.get("width"), page.get("height")
        if not isinstance(width, (int, float)) or not isinstance(height, (int, float)) or width <= 0 or height <= 0:
            errors.append(f"{label}: width/height must be positive numbers")
            continue
        lines = page.get("lines")
        if not isinstance(lines, list):
            errors.append(f"{label}: lines must be an array")
            continue
        for li, line in enumerate(lines):
            tag = f"{label}.lines[{li}]"
            if not isinstance(line, dict) or not clean_text(line.get("text")):
                errors.append(f"{tag}: text must be a non-empty string")
                continue
            box = [line.get(k) for k in ("x0", "y0", "x1", "y1")]
            if any(not isinstance(v, (int, float)) or isinstance(v, bool) for v in box):
                errors.append(f"{tag}: bbox values must be numbers")
                continue
            x0, y0, x1, y1 = box
            if x1 <= x0 or y1 <= y0:
                errors.append(f"{tag}: degenerate bbox")
            if x0 < -0.5 or y0 < -0.5 or x1 > width + 0.5 or y1 > height + 0.5:
                errors.append(f"{tag}: bbox out of page bounds")
    return errors


def normalized_band_text(text):
    return re.sub(r"\d+", "#", clean_text(text).casefold())


def classify_headers_footers(pages):
    """Return set of (page_index, line_index) treated as running header/footer."""
    band = 0.07
    counts = {}
    locations = []
    for pi, page in enumerate(pages):
        height = page["height"]
        for li, line in enumerate(page["lines"]):
            top = line["y1"] <= band * height
            bottom = line["y0"] >= (1 - band) * height
            if top or bottom:
                key = ("top" if top else "bottom", normalized_band_text(line["text"]))
                counts[key] = counts.get(key, 0) + 1
                locations.append((pi, li, key, line))
    threshold = max(2, math.ceil(len(pages) / 2))
    marked = set()
    for pi, li, key, line in locations:
        if counts[key] >= threshold or PAGE_NUMBER_RE.match(clean_text(line["text"])):
            marked.add((pi, li))
    return marked


def band_split_points(span_lines):
    return [item[1]["y1"] for item in span_lines]


def order_page(page, kept_lines):
    """kept_lines: list of (line_index, line). Return ordered groups (column-major)."""
    width = page["width"]
    spans = [item for item in kept_lines if (item[1]["x1"] - item[1]["x0"]) >= 0.6 * width]
    spans.sort(key=lambda item: (item[1]["y0"], item[1]["x0"]))
    cuts = band_split_points(spans)
    bands = {}
    for item in kept_lines:
        if item in spans:
            continue
        center = (item[1]["y0"] + item[1]["y1"]) / 2
        band = sum(1 for cut in cuts if cut <= center)
        bands.setdefault(band, []).append(item)
    ordered = []
    for band_index in range(len(cuts) + 1):
        members = bands.get(band_index, [])
        if members:
            xs = sorted(item[1]["x0"] for item in members)
            split = None
            if len(members) >= 4:
                gaps = [(xs[i + 1] - xs[i], (xs[i] + xs[i + 1]) / 2) for i in range(len(xs) - 1)]
                gap, midpoint = max(gaps)
                left = [item for item in members if item[1]["x0"] < midpoint]
                right = [item for item in members if item[1]["x0"] >= midpoint]
                if left and right:
                    left_edge = max(item[1]["x1"] for item in left)
                    right_edge = min(item[1]["x0"] for item in right)
                    if gap > 0.08 * width and left_edge < right_edge and len(left) >= 2 and len(right) >= 2:
                        split = (left_edge + right_edge) / 2
            if split is None:
                ordered.append(("col", sorted(members, key=lambda item: (item[1]["y0"], item[1]["x0"]))))
            else:
                left = sorted((item for item in members if item[1]["x0"] < split), key=lambda item: (item[1]["y0"], item[1]["x0"]))
                right = sorted((item for item in members if item[1]["x0"] >= split), key=lambda item: (item[1]["y0"], item[1]["x0"]))
                ordered.append(("col", left))
                ordered.append(("col", right))
        if band_index < len(spans):
            ordered.append(("span", [spans[band_index]]))
    return ordered


def line_kind(text, in_references):
    stripped = clean_text(text)
    if CAPTION_RE.match(stripped):
        return "caption"
    if in_references:
        return "reference"
    if len(stripped) <= 90 and HEADING_RE.match(stripped):
        return "heading"
    return "body"


def command_order(args):
    doc = read_json(args.lines)
    errors = validate_lines(doc)
    if errors:
        emit({"status": "invalid", "errors": errors[:40]}, 1)
    if doc.get("degraded"):
        emit({"status": "invalid", "errors": ["degraded input has no coordinates; build blocks.json manually per references/lines-format.md and keep degraded=true"]}, 1)
    pages = doc["pages"]
    marked = classify_headers_footers(pages)
    blocks = []
    excluded = []
    in_references = False
    for pi, page in enumerate(pages):
        kept = [(li, line) for li, line in enumerate(page["lines"]) if (pi, li) not in marked]
        dropped = [(li, line) for li, line in enumerate(page["lines"]) if (pi, li) in marked]
        for li, line in sorted(dropped, key=lambda item: (item[1]["y0"], item[1]["x0"])):
            excluded.append({"page": page["page"], "kind": "header" if line["y1"] <= 0.5 * page["height"] else "footer", "text": line["text"], "bbox": [line["x0"], line["y0"], line["x1"], line["y1"]], "line_index": li})
        groups = order_page(page, kept)
        for group_kind, members in groups:
            current = []
            heights = [item[1]["y1"] - item[1]["y0"] for item in members]
            median_height = sorted(heights)[len(heights) // 2] if heights else 10.0
            for item in members:
                if current:
                    prev = current[-1][1]
                    gap = item[1]["y0"] - prev["y1"]
                    indent = abs(item[1]["x0"] - current[0][1]["x0"])
                    prev_kind = line_kind(current[0][1]["text"], in_references)
                    new_kind = line_kind(item[1]["text"], in_references)
                    kind_break = prev_kind in {"heading", "caption"} or new_kind in {"heading", "caption"}
                    if kind_break or gap > 1.6 * median_height or indent > 0.05 * page["width"] or gap < -0.5 * median_height:
                        blocks.append(finish_block(page, group_kind, current, in_references))
                        if blocks[-1]["kind"] == "heading" and clean_text(blocks[-1]["text"]).casefold().startswith("references"):
                            in_references = True
                        current = []
                current.append(item)
            if current:
                blocks.append(finish_block(page, group_kind, current, in_references))
                if blocks[-1]["kind"] == "heading" and clean_text(blocks[-1]["text"]).casefold().startswith("references"):
                    in_references = True
    for index, block in enumerate(blocks, 1):
        block["block_id"] = f"B{index:03d}"
    payload = {
        "case_id": clean_text(doc.get("case_id")),
        "source_file": clean_text(doc.get("source_file")),
        "extractor": clean_text(doc.get("extractor")),
        "degraded": False,
        "block_count": len(blocks),
        "reading_order_rule": "per page: full-width bands top-to-bottom; within band left column then right column; lines top-to-bottom; paragraphs split on vertical gap > 1.6x median line height or indent shift > 5% page width",
        "blocks": blocks,
        "excluded_running_elements": excluded,
    }
    write_json(args.out, payload)
    emit({"status": "ordered", "block_count": len(blocks), "excluded_running_elements": len(excluded), "blocks_output": args.out})


def finish_block(page, group_kind, members, in_references):
    text = "\n".join(item[1]["text"] for item in members)
    first = members[0][1]
    kind = "body" if group_kind == "span" and len(members) > 1 else line_kind(members[0][1]["text"], in_references)
    if group_kind == "span" and len(members) == 1:
        kind = line_kind(first["text"], in_references)
    return {
        "page": page["page"],
        "column": group_kind,
        "bbox": [min(item[1]["x0"] for item in members), min(item[1]["y0"] for item in members), max(item[1]["x1"] for item in members), max(item[1]["y1"] for item in members)],
        "kind": kind,
        "text": text,
        "line_indices": [item[0] for item in members],
    }


def contract_errors(result, contract):
    errors = []
    if not isinstance(contract, dict):
        return errors
    required = contract.get("required", [])
    if isinstance(required, list):
        for key in required:
            if key not in result:
                errors.append(f"result missing output_contract field: {key}")
    properties = contract.get("properties")
    if isinstance(properties, dict):
        types = {"object": dict, "array": list, "string": str, "boolean": bool}
        for key, spec in properties.items():
            if key in result and isinstance(spec, dict) and "type" in spec:
                expected = spec["type"]
                value = result[key]
                ok = isinstance(value, types.get(expected, object)) if expected in types else (isinstance(value, (int, float)) and not isinstance(value, bool) if expected == "number" else True)
                if expected == "integer":
                    ok = isinstance(value, int) and not isinstance(value, bool)
                if not ok:
                    errors.append(f"result.{key}: expected type {expected}")
                if "enum" in spec and value not in spec["enum"]:
                    errors.append(f"result.{key}: value not in enum")
    return errors


def command_check(args):
    blocks_doc = read_json(args.blocks)
    structure = read_json(args.structure)
    result = read_json(args.result)
    errors = []
    warnings = []
    blocks = {block["block_id"]: block for block in blocks_doc.get("blocks", []) if isinstance(block, dict) and "block_id" in block}
    if len(blocks) != len(blocks_doc.get("blocks", [])):
        errors.append("blocks.json contains duplicate or malformed block_id")
    degraded = bool(blocks_doc.get("degraded"))
    if not degraded:
        for block in blocks.values():
            if not isinstance(block.get("bbox"), list) or len(block["bbox"]) != 4:
                errors.append(f"{block['block_id']}: bbox required when not degraded")
    assignments = {}

    def claim(block_id, owner):
        if block_id not in blocks:
            errors.append(f"{owner}: unknown block_id {block_id!r}")
            return
        if block_id in assignments:
            errors.append(f"{block_id}: assigned twice ({assignments[block_id]} and {owner})")
            return
        assignments[block_id] = owner

    sections = structure.get("sections", [])
    if not isinstance(sections, list):
        errors.append("structure.sections must be an array")
        sections = []
    for si, section in enumerate(sections):
        owner = f"sections[{si}]"
        if not isinstance(section, dict) or not clean_text(section.get("title")):
            errors.append(f"{owner}: title required")
            continue
        member_ids = section.get("block_ids", [])
        if not isinstance(member_ids, list):
            errors.append(f"{owner}: block_ids must be an array")
            continue
        heading = section.get("heading_block_id")
        if heading is not None:
            if heading not in member_ids:
                errors.append(f"{owner}: heading_block_id must be inside block_ids")
            elif heading in blocks and blocks[heading]["kind"] != "heading":
                warnings.append(f"{owner}: heading block {heading} was not auto-detected as heading; confirm manually")
        for block_id in member_ids:
            claim(block_id, owner)
    for group_key, number_key in (("tables", "number"), ("equations", "number")):
        entries = structure.get(group_key, [])
        if not isinstance(entries, list):
            errors.append(f"structure.{group_key} must be an array")
            continue
        for ei, entry in enumerate(entries):
            owner = f"{group_key}[{ei}]"
            if not isinstance(entry, dict):
                errors.append(f"{owner}: not an object")
                continue
            page = entry.get("page")
            member_ids = entry.get("block_ids", [])
            if not isinstance(member_ids, list) or not member_ids:
                errors.append(f"{owner}: non-empty block_ids required")
                continue
            for block_id in member_ids:
                claim(block_id, owner)
                if block_id in blocks and isinstance(page, int) and blocks[block_id]["page"] != page:
                    errors.append(f"{owner}: page {page} does not match block {block_id} page {blocks[block_id]['page']}")
            if group_key == "tables" and not clean_text(entry.get(number_key)):
                errors.append(f"{owner}: table number required (use 'unnumbered' only if the source truly has none)")
            if group_key == "equations":
                if "latex" not in entry or not clean_text(entry.get("latex")):
                    errors.append(f"{owner}: latex required; if unreadable, move to structure.unreadable instead")
    figures = structure.get("figures", [])
    if not isinstance(figures, list):
        errors.append("structure.figures must be an array")
        figures = []
    for fi, figure in enumerate(figures):
        owner = f"figures[{fi}]"
        if not isinstance(figure, dict):
            errors.append(f"{owner}: not an object")
            continue
        caption_id = figure.get("caption_block_id")
        quote = figure.get("caption_quote")
        if caption_id not in blocks:
            errors.append(f"{owner}: unknown caption_block_id {caption_id!r}")
            continue
        if caption_id not in assignments:
            errors.append(f"{owner}: caption block must also belong to a section")
        if not isinstance(quote, str) or not quote.strip() or quote not in blocks[caption_id]["text"]:
            errors.append(f"{owner}: caption_quote must appear verbatim in the caption block")
        if isinstance(figure.get("page"), int) and figure["page"] != blocks[caption_id]["page"]:
            errors.append(f"{owner}: page locator does not match caption block page")
    unreadable = structure.get("unreadable", [])
    if not isinstance(unreadable, list):
        errors.append("structure.unreadable must be an array")
        unreadable = []
    for ui, item in enumerate(unreadable):
        if not isinstance(item, dict) or not clean_text(item.get("reason")) or not isinstance(item.get("page"), int):
            errors.append(f"unreadable[{ui}]: page and reason required")
    missing = sorted(set(blocks) - set(assignments))
    if missing:
        errors.append("unassigned blocks (full coverage required): " + ", ".join(missing[:20]))
    if not isinstance(result, dict):
        errors.append("result.json must be an object")
        result = {}
    case_id = clean_text(blocks_doc.get("case_id"))
    if case_id and result.get("case_id") != case_id:
        errors.append("result case_id does not match input")
    status = clean_text(result.get("status"))
    if status not in {"complete", "partial", "insufficient_evidence", "failed"}:
        errors.append("result.status must be complete/partial/insufficient_evidence/failed")
    if status == "complete" and unreadable:
        errors.append("complete status with unreadable regions; use partial and list limits")
    if status == "complete" and degraded:
        errors.append("degraded extraction cannot be delivered as complete")
    errors.extend(contract_errors(result, blocks_doc.get("output_contract")))
    if not any(key in result for key in ("uncertainty", "limitations", "uncertainties")):
        warnings.append("no uncertainty/limitations field; confirm against the case output_contract")
    payload = {"status": "invalid" if errors else ("checked_with_warnings" if warnings else "checked"), "block_count": len(blocks), "assigned_blocks": len(assignments), "errors": errors[:60], "warnings": warnings}
    emit(payload, 1 if errors else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    order = sub.add_parser("order", help="reconstruct reading order and blocks from line boxes")
    order.add_argument("--lines", required=True)
    order.add_argument("--out", required=True)
    order.set_defaults(func=command_order)
    check = sub.add_parser("check", help="validate structure coverage, verbatim locators and result contract")
    check.add_argument("--blocks", required=True)
    check.add_argument("--structure", required=True)
    check.add_argument("--result", required=True)
    check.set_defaults(func=command_check)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError) as error:
        emit({"status": "error", "message": str(error)}, 2)


if __name__ == "__main__":
    main()
