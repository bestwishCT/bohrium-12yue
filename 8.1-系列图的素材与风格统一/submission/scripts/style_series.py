#!/usr/bin/env python3
"""style_series.py — series-figure asset reuse and style unification (G01).

Subcommands:
  profile --case case.json --out profile.json
      Normalize the confirmed reference style + asset mapping into a reusable
      profile. Rejects empty/invalid palettes or asset entries.
  render --scene scene.json --profile profile.json --out figure.svg
      Deterministic stdlib SVG renderer: every object is drawn with the
      profile's color/shape/font/stroke for its type; asset ids must match the
      object type. Guarantees cross-figure consistency by construction.
  check --profile profile.json --pairs scene.json figure.svg [scene.json figure.svg ...]
      [--baseline figure.svg]
      Verify a series: object counts/ids, palette-only colors, unified font and
      stroke, asset mapping, and locked elements byte-identical to baseline.

Python 3.9+ stdlib; deterministic; no network. For bitmap figures the Skill
guides an image-generation model; this script encodes the checkable rules and
provides the deterministic vector path.
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SVG_NS = "http://www.w3.org/2000/svg"
NEUTRALS = {"#000000", "#ffffff", "none"}
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def fail(message):
    print(json.dumps({"status": "error", "errors": [message]}, ensure_ascii=False))
    sys.exit(2)


def local(tag):
    return tag.split("}")[-1]


def esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def canon(node):
    return ET.tostring(node, encoding="unicode")


def cmd_profile(args):
    case = json.loads(Path(args.case).read_text(encoding="utf-8"))
    style = case.get("reference_style") or {}
    palette = style.get("palette")
    errors = []
    if not isinstance(palette, dict) or not palette:
        errors.append("reference_style.palette must be a non-empty object-type -> color map")
    else:
        for obj_type, color in palette.items():
            if not HEX_RE.match(str(color)):
                errors.append("palette[%s] invalid color %r" % (obj_type, color))
    font = style.get("font_family")
    if not isinstance(font, str) or not font:
        errors.append("reference_style.font_family required")
    stroke = style.get("stroke_width", 1.5)
    if not isinstance(stroke, (int, float)) or stroke <= 0:
        errors.append("stroke_width must be positive")
    assets = {}
    for asset in case.get("assets", []):
        if not asset.get("asset_id") or not asset.get("object_type"):
            errors.append("asset entries need asset_id and object_type")
            continue
        if asset["object_type"] not in (palette or {}):
            errors.append("asset %s object_type %r not in palette" % (asset["asset_id"], asset["object_type"]))
        assets[asset["asset_id"]] = {"object_type": asset["object_type"], "stage": asset.get("stage", "")}
    if errors:
        fail("; ".join(errors))
    profile = {
        "case_id": case.get("case_id", "unspecified"),
        "font_family": font,
        "font_size": style.get("font_size", {"title": 14, "label": 10}),
        "stroke_width": stroke,
        "background": style.get("background", "#ffffff"),
        "palette": palette,
        "shapes": style.get("shapes", {}),
        "assets": assets,
    }
    Path(args.out).write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "profiled", "types": len(palette), "assets": len(assets)}, ensure_ascii=False))


def load_profile(path):
    profile = json.loads(Path(path).read_text(encoding="utf-8"))
    if not profile.get("palette"):
        fail("profile has empty palette")
    return profile


def cmd_render(args):
    profile = load_profile(args.profile)
    scene = json.loads(Path(args.scene).read_text(encoding="utf-8"))
    objects = scene.get("objects")
    if not isinstance(objects, list) or not objects:
        fail("scene.objects must be a non-empty list (empty figure rejected)")
    width = float(scene.get("width_mm", 120))
    height = float(scene.get("height_mm", 80))
    by_id = {}
    for obj in objects:
        if obj.get("id") in by_id:
            fail("duplicate object id %r" % obj.get("id"))
        obj_type = obj.get("type")
        if obj_type not in profile["palette"]:
            fail("object %r type %r not in confirmed palette; cannot invent a style" % (obj.get("id"), obj_type))
        asset_id = obj.get("asset_id")
        if asset_id is not None:
            asset = profile["assets"].get(asset_id)
            if asset is None:
                fail("object %r references unknown asset %r" % (obj["id"], asset_id))
            if asset["object_type"] != obj_type:
                fail("asset %s belongs to type %r but object %r is %r (asset misuse)" % (asset_id, asset["object_type"], obj["id"], obj_type))
        by_id[obj["id"]] = obj
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<svg xmlns="http://www.w3.org/2000/svg" width="%.2fmm" height="%.2fmm" viewBox="0 0 %.2f %.2f" font-family="%s">' % (width, height, width, height, esc(profile["font_family"])),
             '<rect x="0" y="0" width="%.2f" height="%.2f" fill="%s"/>' % (width, height, profile["background"])]
    if scene.get("title"):
        parts.append('<text data-role="title" x="%.2f" y="8" font-size="%s" text-anchor="middle">%s</text>' % (width / 2, profile["font_size"].get("title", 14) * 25.4 / 72.0, esc(scene["title"])))
    for link in scene.get("links", []):
        a, b = by_id.get(link["from"]), by_id.get(link["to"])
        if a is None or b is None:
            fail("link references unknown object: %r" % link)
        parts.append('<line data-role="link" x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="#000000" stroke-width="%.2f"/>' % (a["x"], a["y"], b["x"], b["y"], profile["stroke_width"]))
    for obj in objects:
        color = profile["palette"][obj["type"]]
        shape = profile["shapes"].get(obj["type"], "rect")
        w = float(obj.get("w", 16))
        h = float(obj.get("h", 10))
        attrs = ' data-object-id="%s" data-type="%s"' % (esc(obj["id"]), esc(obj["type"]))
        if obj.get("asset_id"):
            attrs += ' data-asset="%s"' % esc(obj["asset_id"])
        common = 'fill="%s" stroke="#000000" stroke-width="%.2f"%s' % (color, profile["stroke_width"], attrs)
        if shape == "circle":
            parts.append('<circle cx="%.2f" cy="%.2f" r="%.2f" %s/>' % (obj["x"], obj["y"], min(w, h) / 2, common))
        elif shape == "ellipse":
            parts.append('<ellipse cx="%.2f" cy="%.2f" rx="%.2f" ry="%.2f" %s/>' % (obj["x"], obj["y"], w / 2, h / 2, common))
        else:
            parts.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" %s/>' % (obj["x"] - w / 2, obj["y"] - h / 2, w, h, common))
        parts.append('<text data-label-for="%s" x="%.2f" y="%.2f" font-size="%s" text-anchor="middle">%s</text>' % (esc(obj["id"]), obj["x"], obj["y"] + h / 2 + 4, profile["font_size"].get("label", 10) * 25.4 / 72.0, esc(obj.get("label", obj["id"]))))
    parts.append('</svg>')
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text("\n".join(parts) + "\n", encoding="utf-8")
    print(json.dumps({"status": "rendered", "figure_id": scene.get("figure_id", "unspecified"), "objects": len(objects)}, ensure_ascii=False))


def cmd_check(args):
    profile = load_profile(args.profile)
    if len(args.pairs) % 2 != 0 or not args.pairs:
        fail("check needs scene.json figure.svg pairs")
    baseline_tree = ET.parse(args.baseline) if args.baseline else None
    violations = []
    allowed = {c.lower() for c in profile["palette"].values()} | NEUTRALS
    for index in range(0, len(args.pairs), 2):
        scene_path, svg_path = args.pairs[index], args.pairs[index + 1]
        scene = json.loads(Path(scene_path).read_text(encoding="utf-8"))
        tree = ET.parse(svg_path)
        root = tree.getroot()
        tag = "%s:%s" % (scene.get("figure_id", index), Path(svg_path).name)
        nodes = {n.get("data-object-id"): n for n in root.iter() if n.get("data-object-id")}
        expected = {o["id"]: o for o in scene.get("objects", [])}
        if set(nodes) != set(expected):
            violations.append("%s: object id set mismatch (missing %s, extra %s)" % (tag, sorted(set(expected) - set(nodes)), sorted(set(nodes) - set(expected))))
        for oid, obj in expected.items():
            node = nodes.get(oid)
            if node is None:
                continue
            if node.get("fill", "").lower() != profile["palette"][obj["type"]].lower():
                violations.append("%s: object %s fill %s != palette %s" % (tag, oid, node.get("fill"), profile["palette"][obj["type"]]))
            if node.get("data-type") != obj["type"]:
                violations.append("%s: object %s type changed" % (tag, oid))
            if obj.get("asset_id") and node.get("data-asset") != obj["asset_id"]:
                violations.append("%s: object %s asset mapping changed" % (tag, oid))
            if abs(float(node.get("stroke-width", "0")) - profile["stroke_width"]) > 1e-6:
                violations.append("%s: object %s stroke width off-profile" % (tag, oid))
        for node in root.iter():
            for attr in ("fill", "stroke"):
                value = node.get(attr)
                if value and value.lower() not in allowed and not value.startswith("url("):
                    violations.append("%s: off-palette color %s on %s" % (tag, value, local(node.tag)))
            if node.get("font-family") and node.get("font-family") != profile["font_family"]:
                violations.append("%s: foreign font %s" % (tag, node.get("font-family")))
        if root.get("font-family") != profile["font_family"]:
            violations.append("%s: root font-family != profile" % tag)
        if baseline_tree is not None:
            base_nodes = {n.get("data-object-id"): n for n in baseline_tree.getroot().iter() if n.get("data-object-id")}
            base_labels = {n.get("data-label-for"): n for n in baseline_tree.getroot().iter() if n.get("data-label-for")}
            cur_labels = {n.get("data-label-for"): n for n in root.iter() if n.get("data-label-for")}
            for locked in scene.get("locked", []):
                a, b = base_nodes.get(locked), nodes.get(locked)
                if a is None or b is None:
                    violations.append("%s: locked object %s missing in baseline or current" % (tag, locked))
                elif canon(a) != canon(b):
                    violations.append("%s: locked object %s was modified" % (tag, locked))
                la, lb = base_labels.get(locked), cur_labels.get(locked)
                if la is not None and lb is not None and canon(la) != canon(lb):
                    violations.append("%s: locked label of %s was modified" % (tag, locked))
    report = {"status": "consistent" if not violations else "violations", "violations": violations}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if not violations else 1)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("profile")
    p.add_argument("--case", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("render")
    p.add_argument("--scene", required=True)
    p.add_argument("--profile", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("check")
    p.add_argument("--profile", required=True)
    p.add_argument("--pairs", nargs="+", required=True)
    p.add_argument("--baseline")
    args = parser.parse_args()
    {"profile": cmd_profile, "render": cmd_render, "check": cmd_check}[args.command](args)


if __name__ == "__main__":
    main()
