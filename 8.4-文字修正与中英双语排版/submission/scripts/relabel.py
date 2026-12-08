#!/usr/bin/env python3
"""relabel.py — text correction and zh/en bilingual typesetting (G04).

Subcommands:
  apply --svg figure.svg --labels labels.json --out OUTDIR
      Replace ONLY the declared target <text> elements with the exact given
      zh/en strings (verbatim, no qualifier dropped), fit long labels by
      shrinking/wrapping, keep every non-target element byte-identical, and
      write label_report.json.
  check --svg figure.svg --labels labels.json [--original figure.svg]
      Verify language purity, verbatim completeness, non-target preservation
      and label overlap (text-text and text-vs-graphics).

Python 3.9+ stdlib; deterministic; no network. Translations come ONLY from the
input table; this script never invents terminology. SVG user units are treated
as mm; font sizes given in pt are converted (x25.4/72).
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SVG_NS = "http://www.w3.org/2000/svg"
CJK_RE = re.compile(r"[\u2e80-\u9fff\uf900-\ufaff]")
PT_TO_MM = 25.4 / 72.0


def fail(message):
    print(json.dumps({"status": "error", "errors": [message]}, ensure_ascii=False))
    sys.exit(2)


def local(tag):
    return tag.split("}")[-1]


def canon(node):
    return ET.tostring(node, encoding="unicode")


def has_cjk(text):
    return bool(CJK_RE.search(str(text)))


def est_width_mm(text, size_mm):
    return sum(size_mm * (1.0 if has_cjk(ch) else 0.55) for ch in str(text))


def load_labels(path):
    labels = json.loads(Path(path).read_text(encoding="utf-8"))
    errors = []
    lang = labels.get("target_language")
    if lang not in ("zh", "en", "bilingual"):
        errors.append("target_language must be zh/en/bilingual")
    reps = labels.get("replacements")
    if not isinstance(reps, list) or not reps:
        errors.append("replacements must be a non-empty list")
    else:
        for rep in reps:
            if not rep.get("element_id"):
                errors.append("replacement missing element_id")
            need = {"zh": ["zh"], "en": ["en"], "bilingual": ["zh", "en"]}.get(lang, [])
            for key in need:
                if not isinstance(rep.get(key), str) or not rep[key]:
                    errors.append("replacement %r missing %s text" % (rep.get("element_id"), key))
    if errors:
        fail("; ".join(errors))
    return labels


def find_text(root, element_id):
    for node in root.iter():
        if node.get("id") == element_id and local(node.tag) == "text":
            return node
    return None


def wrap_text(text, size_mm, max_width):
    if est_width_mm(text, size_mm) <= max_width:
        return [text]
    lines, current = [], ""
    tokens = str(text).split(" ") if " " in str(text) else list(str(text))
    sep = " " if " " in str(text) else ""
    for token in tokens:
        candidate = (current + sep + token) if current else token
        if est_width_mm(candidate, size_mm) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = token
    if current:
        lines.append(current)
    return lines


def fit_lines(content, size_pt, max_width):
    initial = size_pt
    size_mm = size_pt * PT_TO_MM
    if max_width is None:
        return [content], size_pt, "ok"
    while size_pt > 6 and est_width_mm(content, size_mm) > max_width:
        size_pt -= 0.5
        size_mm = size_pt * PT_TO_MM
    if est_width_mm(content, size_mm) <= max_width:
        return [content], size_pt, "shrunk" if size_pt < initial else "ok"
    lines = wrap_text(content, size_mm, max_width)
    return lines, size_pt, "wrapped"


def set_content(node, lines, size_pt, font_family):
    for child in list(node):
        node.remove(child)
    node.text = None
    node.set("font-size", "%.3f" % (size_pt * PT_TO_MM))
    if font_family:
        node.set("font-family", font_family)
    x = node.get("x", "0")
    if len(lines) == 1:
        node.text = lines[0]
    else:
        for index, line in enumerate(lines):
            tspan = ET.SubElement(node, "{%s}tspan" % SVG_NS)
            tspan.set("x", x)
            tspan.set("dy", "0" if index == 0 else "%.3f" % (size_pt * PT_TO_MM * 1.25))
            tspan.text = line


def elements_except(root, targets):
    skip = {id(root)}
    for target in targets:
        for child in target.iter():
            skip.add(id(child))
    return [canon(n) for n in root.iter() if id(n) not in skip]


def cmd_apply(args):
    labels = load_labels(args.labels)
    lang = labels["target_language"]
    font = labels.get("font") or {}
    size_pt = float(font.get("size_pt", 10))
    family = font.get("family")
    ET.register_namespace("", SVG_NS)
    tree = ET.parse(args.svg)
    root = tree.getroot()
    targets, report = [], []
    for rep in labels["replacements"]:
        node = find_text(root, rep["element_id"])
        if node is None:
            fail("target text element %r not found" % rep["element_id"])
        targets.append(node)
    base_others = elements_except(root, targets)
    root_attrs = dict(root.attrib)
    for rep in labels["replacements"]:
        node = find_text(root, rep["element_id"])
        before = "".join(node.itertext())
        max_width = rep.get("max_width_mm")
        if max_width is None and node.get("data-max-width"):
            max_width = float(node.get("data-max-width"))
        entry = {"element_id": rep["element_id"], "before": before, "language": lang}
        if lang == "bilingual":
            zh, en = rep["zh"], rep["en"]
            width = max(est_width_mm(zh, size_pt * PT_TO_MM), est_width_mm(en, size_pt * PT_TO_MM))
            used = size_pt
            if max_width is not None:
                while used > 5 and width > max_width:
                    used -= 0.5
                    width = max(est_width_mm(zh, used * PT_TO_MM), est_width_mm(en, used * PT_TO_MM))
            set_content(node, [zh, en], used, family)
            entry.update({"after_lines": [zh, en], "font_size_pt": used,
                          "fit": "ok" if width <= (max_width or 1e9) else "overflow_warn"})
        else:
            content = rep[lang]
            lines, used, fit = fit_lines(content, size_pt, max_width)
            set_content(node, lines, used, family)
            entry.update({"after_lines": lines, "font_size_pt": used, "fit": fit,
                          "estimated_width_mm": round(max(est_width_mm(l, used * PT_TO_MM) for l in lines), 3),
                          "max_width_mm": max_width})
        report.append(entry)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_svg = out_dir / "figure.svg"
    tree.write(out_svg, encoding="utf-8", xml_declaration=True)
    written = ET.parse(out_svg).getroot()
    written_targets = [find_text(written, rep["element_id"]) for rep in labels["replacements"]]
    if dict(written.attrib) != root_attrs or elements_except(written, written_targets) != base_others:
        fail("non-target content changed; output discarded")
    (out_dir / "label_report.json").write_text(json.dumps(
        {"case_id": labels.get("case_id", "unspecified"), "target_language": lang,
         "replacements": report, "non_target_preserved": True}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "applied", "language": lang, "labels": len(report),
                      "non_target_preserved": True}, ensure_ascii=False))


def text_lines(node):
    tspans = [c for c in node if local(c.tag) == "tspan"]
    if tspans:
        return [(t.text or "") for t in tspans]
    return [(node.text or "")]


def text_bbox(node):
    lines = text_lines(node)
    try:
        size = float(node.get("font-size", "3.5"))
        x = float(node.get("x", "0"))
        y = float(node.get("y", "0"))
    except ValueError:
        return None
    width = max((est_width_mm(l, size) for l in lines), default=0)
    anchor = node.get("text-anchor", "start")
    if anchor == "middle":
        x -= width / 2
    elif anchor == "end":
        x -= width
    height = size * 1.25 * len(lines)
    return {"x": x, "y": y - size, "w": width, "h": height}


def overlap(a, b):
    return not (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or
                a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"])


def cmd_check(args):
    labels = load_labels(args.labels)
    lang = labels["target_language"]
    root = ET.parse(args.svg).getroot()
    violations = []
    target_ids = {rep["element_id"] for rep in labels["replacements"]}
    for rep in labels["replacements"]:
        node = find_text(root, rep["element_id"])
        if node is None:
            violations.append("target %s missing" % rep["element_id"])
            continue
        lines = text_lines(node)
        joined = " ".join(lines)
        if lang == "en":
            if has_cjk(joined):
                violations.append("%s: CJK found in English version" % rep["element_id"])
            if joined != rep["en"]:
                violations.append("%s: English text not verbatim (truncated or altered): %r" % (rep["element_id"], joined))
        elif lang == "zh":
            if joined.replace(" ", "") != rep["zh"].replace(" ", ""):
                violations.append("%s: Chinese text not verbatim: %r" % (rep["element_id"], joined))
        else:
            if len(lines) < 2 or lines[0] != rep["zh"] or " ".join(lines[1:]) != rep["en"]:
                violations.append("%s: bilingual lines must be exact zh then en" % rep["element_id"])
    if args.original:
        orig = ET.parse(args.original).getroot()
        orig_targets = [find_text(orig, rid) for rid in target_ids]
        cur_targets = [find_text(root, rid) for rid in target_ids]
        if elements_except(orig, [t for t in orig_targets if t is not None]) != elements_except(root, [t for t in cur_targets if t is not None]):
            violations.append("non-target graphics/text were modified")
    boxes = []
    for node in root.iter():
        if local(node.tag) == "text":
            box = text_bbox(node)
            if box:
                boxes.append((node.get("id") or "".join(node.itertext())[:12], box))
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if overlap(boxes[i][1], boxes[j][1]):
                violations.append("label overlap: %s / %s" % (boxes[i][0], boxes[j][0]))
    shapes = []
    for node in root.iter():
        if local(node.tag) == "rect" and float(node.get("width", 0)) < 0.9 * float(root.get("width", "1e9").replace("mm", "") or 1e9):
            try:
                shapes.append({"x": float(node.get("x")), "y": float(node.get("y")),
                               "w": float(node.get("width")), "h": float(node.get("height"))})
            except (TypeError, ValueError):
                continue
    for name, box in boxes:
        for shape in shapes:
            if overlap(box, shape):
                violations.append("label %s overlaps a graphic element" % name)
    report = {"status": "consistent" if not violations else "violations", "violations": violations}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if not violations else 1)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("apply")
    p.add_argument("--svg", required=True)
    p.add_argument("--labels", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("check")
    p.add_argument("--svg", required=True)
    p.add_argument("--labels", required=True)
    p.add_argument("--original")
    args = parser.parse_args()
    {"apply": cmd_apply, "check": cmd_check}[args.command](args)


if __name__ == "__main__":
    main()
