#!/usr/bin/env python3
"""local_edit.py — localized edits with continuous version protection (G03).

Subcommands:
  init --svg base.svg --version-id v1 --registry reg.json
  apply --base base.svg --base-id v1 --registry reg.json --edit edit.json --out OUTDIR
  verify --registry reg.json --dir DIR

Guarantees:
- Each round is based on the SPECIFIED version: the base file's SHA-256 must
  match the registry entry, otherwise the edit is rejected (wrong base).
- Only the declared target element changes; every other element is verified
  byte-identical after re-parsing the written file.
- Protected ids can never be the target; prior confirmed edits are inherited
  because each round starts from the registered previous output.
- The version chain (parent links + hashes) is auditable via verify.

Python 3.9+ stdlib; deterministic; no network. For bitmap photos the Skill
guides an image-generation model with masks; this script encodes the
version/protection rules and the deterministic vector path.
"""
import argparse
import copy
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SVG_NS = "http://www.w3.org/2000/svg"
ALLOWED = {"fill", "stroke", "stroke-width", "opacity", "text", "shape"}
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
SHAPES = {"rect", "circle", "ellipse"}


def fail(message):
    print(json.dumps({"status": "error", "errors": [message]}, ensure_ascii=False))
    sys.exit(2)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canon(node):
    return ET.tostring(node, encoding="unicode")


def load_registry(path):
    p = Path(path)
    if not p.is_file():
        return {"versions": []}
    return json.loads(p.read_text(encoding="utf-8"))


def save_registry(path, registry):
    Path(path).write_text(json.dumps(registry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def find_by_id(root, element_id):
    for node in root.iter():
        if node.get("id") == element_id:
            return node
    return None


def elements_except(root, target):
    skip = {id(root)}
    if target is not None:
        for child in target.iter():
            skip.add(id(child))
    return [canon(n) for n in root.iter() if id(n) not in skip]


def cmd_init(args):
    registry = load_registry(args.registry)
    if any(v["version_id"] == args.version_id for v in registry["versions"]):
        fail("version id %r already registered" % args.version_id)
    if not Path(args.svg).is_file():
        fail("base svg missing")
    registry["versions"].append({"version_id": args.version_id, "file": str(Path(args.svg).name),
                                 "sha256": sha256(args.svg), "parent": None, "summary": "initial base"})
    save_registry(args.registry, registry)
    print(json.dumps({"status": "registered", "version_id": args.version_id}, ensure_ascii=False))


def apply_changes(node, changes):
    before = {"tag": node.tag.split("}")[-1], "attrs": dict(node.attrib), "text": node.text}
    for key, value in changes.items():
        if key in ("fill", "stroke"):
            if not HEX_RE.match(str(value)):
                fail("invalid color %r for %s" % (value, key))
            node.set(key, value)
        elif key in ("stroke-width", "opacity"):
            try:
                number = float(value)
            except (TypeError, ValueError):
                fail("invalid numeric %r for %s" % (value, key))
            if key == "stroke-width" and number <= 0:
                fail("stroke-width must be positive")
            if key == "opacity" and not 0 <= number <= 1:
                fail("opacity must be within 0..1")
            node.set(key, str(value))
        elif key == "text":
            if node.tag.split("}")[-1] != "text":
                fail("text change requires a <text> target")
            node.text = str(value)
        elif key == "shape":
            if value not in SHAPES:
                fail("shape must be one of %s" % sorted(SHAPES))
            convert_shape(node, value)
    after = {"tag": node.tag.split("}")[-1], "attrs": dict(node.attrib), "text": node.text}
    return before, after


def convert_shape(node, shape):
    tag = node.tag.split("}")[-1]
    if tag not in SHAPES:
        fail("shape conversion only between rect/circle/ellipse")
    if tag == "rect":
        x, y = float(node.get("x", 0)), float(node.get("y", 0))
        w, h = float(node.get("width", 0)), float(node.get("height", 0))
        cx, cy = x + w / 2, y + h / 2
    elif tag == "circle":
        cx, cy = float(node.get("cx", 0)), float(node.get("cy", 0))
        w = h = 2 * float(node.get("r", 0))
    else:
        cx, cy = float(node.get("cx", 0)), float(node.get("cy", 0))
        w, h = 2 * float(node.get("rx", 0)), 2 * float(node.get("ry", 0))
    keep = {k: v for k, v in node.attrib.items() if k not in ("x", "y", "width", "height", "cx", "cy", "r", "rx", "ry")}
    node.attrib.clear()
    node.attrib.update(keep)
    node.tag = "{%s}%s" % (SVG_NS, shape) if node.tag.startswith("{") else shape
    if shape == "rect":
        node.set("x", "%.3f" % (cx - w / 2))
        node.set("y", "%.3f" % (cy - h / 2))
        node.set("width", "%.3f" % w)
        node.set("height", "%.3f" % h)
    elif shape == "circle":
        node.set("cx", "%.3f" % cx)
        node.set("cy", "%.3f" % cy)
        node.set("r", "%.3f" % (min(w, h) / 2))
    else:
        node.set("cx", "%.3f" % cx)
        node.set("cy", "%.3f" % cy)
        node.set("rx", "%.3f" % (w / 2))
        node.set("ry", "%.3f" % (h / 2))


def cmd_apply(args):
    registry = load_registry(args.registry)
    edit = json.loads(Path(args.edit).read_text(encoding="utf-8"))
    base_entry = next((v for v in registry["versions"] if v["version_id"] == args.base_id), None)
    if base_entry is None:
        fail("base version %r not in registry; cannot guess a base" % args.base_id)
    if not Path(args.base).is_file():
        fail("base svg file missing")
    if sha256(args.base) != base_entry["sha256"]:
        fail("base file hash does not match registered version %r (wrong base image); refusing edit" % args.base_id)
    new_id = edit.get("new_version_id")
    if not new_id or any(v["version_id"] == new_id for v in registry["versions"]):
        fail("new_version_id missing or already exists")
    target_spec = edit.get("target") or {}
    element_id = target_spec.get("element_id")
    changes = target_spec.get("changes") or {}
    if not element_id or not changes:
        fail("edit needs target.element_id and non-empty target.changes")
    illegal = set(changes) - ALLOWED
    if illegal:
        fail("disallowed change keys %s; allowed: %s" % (sorted(illegal), sorted(ALLOWED)))
    protected = edit.get("protected", "all_other")
    if isinstance(protected, list) and element_id in protected:
        fail("target %r is inside the protected list" % element_id)
    ET.register_namespace("", SVG_NS)
    tree = ET.parse(args.base)
    root = tree.getroot()
    node = find_by_id(root, element_id)
    if node is None:
        fail("target element %r not found in base" % element_id)
    base_others = elements_except(root, node)
    before, after = apply_changes(copy.deepcopy(node), changes)  # validate on a copy first
    apply_changes(node, changes)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_svg = out_dir / ("%s.svg" % new_id)
    tree.write(out_svg, encoding="utf-8", xml_declaration=True)
    # re-parse and verify protection: everything except the target byte-identical
    written = ET.parse(out_svg).getroot()
    written_target = find_by_id(written, element_id)
    if dict(written.attrib) != dict(root.attrib) or elements_except(written, written_target) != base_others:
        fail("internal protection violation: non-target content changed; output discarded")
    registry["versions"].append({"version_id": new_id, "file": str(out_svg.name), "sha256": sha256(out_svg),
                                 "parent": args.base_id, "summary": edit.get("summary", "")})
    save_registry(args.registry, registry)
    log = {"base_id": args.base_id, "new_version_id": new_id, "target": element_id,
           "before": before, "after": after, "protected": protected,
           "protected_verified": True, "summary": edit.get("summary", "")}
    (out_dir / ("%s.edit-log.json" % new_id)).write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "applied", "new_version_id": new_id, "parent": args.base_id,
                      "protected_verified": True}, ensure_ascii=False))


def cmd_verify(args):
    registry = load_registry(args.registry)
    versions = {v["version_id"]: v for v in registry["versions"]}
    problems = []
    directory = Path(args.dir)
    for vid, entry in versions.items():
        path = directory / entry["file"]
        if not path.is_file():
            problems.append("%s: file missing" % vid)
            continue
        if sha256(path) != entry["sha256"]:
            problems.append("%s: file hash mismatch (tampered or wrong base)" % vid)
        parent = entry.get("parent")
        if parent is not None and parent not in versions:
            problems.append("%s: parent %s missing from chain" % (vid, parent))
    seen = set()
    for vid in versions:
        chain = set()
        current = vid
        while current is not None:
            if current in chain:
                problems.append("%s: cycle in version chain" % vid)
                break
            chain.add(current)
            current = versions.get(current, {}).get("parent")
        seen.add(vid)
    report = {"status": "intact" if not problems else "broken", "problems": problems, "versions": len(versions)}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if not problems else 1)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init")
    p.add_argument("--svg", required=True)
    p.add_argument("--version-id", required=True)
    p.add_argument("--registry", required=True)
    p = sub.add_parser("apply")
    p.add_argument("--base", required=True)
    p.add_argument("--base-id", required=True)
    p.add_argument("--registry", required=True)
    p.add_argument("--edit", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("verify")
    p.add_argument("--registry", required=True)
    p.add_argument("--dir", required=True)
    args = parser.parse_args()
    {"init": cmd_init, "apply": cmd_apply, "verify": cmd_verify}[args.command](args)


if __name__ == "__main__":
    main()
