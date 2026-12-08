#!/usr/bin/env python3
"""deckedit: academic deck generation plus guarded, versioned local editing.

Subcommands
  generate --plan plan.json --sources sources.json --out deck.pptx
      Validate the page plan (roles, verbatim evidence, numeric fidelity,
      density, notes) and write an editable pptx plus manifest/evidence map.
  edit     --deck in.pptx --ops ops.json --sources sources.json --out new.pptx --log changes.json
      Apply replace_text / set_bullets / retitle / set_notes to one slide at a
      time. Every op needs a reason; old text must match exactly one paragraph;
      new numbers must exist in the sources; master/layout/theme/media are
      never touched. The batch is atomic: any failure writes nothing.
  diff     --a old.pptx --b new.pptx --out diff.json
      Per-slide text/notes diff plus template-part tamper detection.
  check    --deck deck.pptx --plan plan.json --sources sources.json
           --result result.json [--baseline v1.pptx]
      Final gate: storyline coverage, grounded numbers, notes, density,
      template inheritance intact vs baseline, and the result contract.

Python 3.9+, standard library only, deterministic, no network access.
"""
import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pptxio
import slidecore as core

ACADEMIC_TEMPLATE = {
    "width": 12192000, "height": 6858000,
    "theme": {"name": "Academic", "latin": "Calibri", "ea": "SimSun", "accent1": "1F4E79"},
    "layouts": [
        {"name": "Title", "placeholders": [
            {"type": "title", "x": 838200, "y": 2200000, "cx": 10515600, "cy": 1600000, "sz": 3200},
            {"type": "body", "idx": 1, "x": 838200, "y": 4000000, "cx": 10515600, "cy": 1200000, "sz": 1600}]},
        {"name": "Content", "placeholders": [
            {"type": "title", "x": 457200, "y": 274638, "cx": 11277600, "cy": 900000, "sz": 2800},
            {"type": "body", "idx": 1, "x": 457200, "y": 1350000, "cx": 11277600, "cy": 4600000, "sz": 1800}]},
    ],
    "master_shapes": [
        {"name": "Footer", "text": "学术汇报 · 版本可追溯", "x": 457200, "y": 6450000,
         "cx": 8000000, "cy": 300000, "sz": 1000, "color": "808080"}],
}
LOCKED_TARGETS = ("master", "layout", "theme", "media")
LOCKED_SHAPE_NAMES = ("Footer", "Logo")
EDIT_OPS = ("replace_text", "set_bullets", "retitle", "set_notes")


def build_model(plan, sources):
    slides = []
    for slide in plan["slides"]:
        is_title = slide["role"] == "title"
        shapes = [{"name": "Title", "ph": "title", "paragraphs": [slide["title"]], "bold": True}]
        bullets = slide.get("bullets", [])
        if bullets or is_title:
            shapes.append({"name": "Content", "ph": "body", "idx": 1,
                           "paragraphs": bullets or [""]})
        for i, ref in enumerate(slide.get("figure_refs", [])):
            item = sources[ref["id"]]
            label = {"data": "数据图", "schematic": "示意图"}.get(item.get("kind", "data"), "图表")
            shapes.append({"name": "Ref-%s" % ref["id"],
                           "paragraphs": ["%s（%s）：%s" % (ref["id"], label, item["text"].split("\n")[0])],
                           "sz": 1200, "x": 457200, "y": 5600000 + i * 420000,
                           "cx": 11277600, "cy": 380000, "color": "404040"})
        slides.append({"layout": 0 if is_title else 1, "role": slide["role"],
                       "shapes": shapes, "notes": slide.get("notes", "")})
    model = dict(ACADEMIC_TEMPLATE)
    model["slides"] = slides
    return model


def cmd_generate(args):
    plan = core.load_json(args.plan)
    sources = core.normalize_sources(core.load_json(args.sources))
    errors, warnings = core.validate_outline(sources, plan, plan.get("task", {}))
    if errors:
        core.emit({"status": "rejected", "errors": errors, "warnings": warnings}, 1)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    pptxio.build_pptx(out, build_model(plan, sources))
    deck = pptxio.read_deck(out)
    manifest = {"case_id": plan.get("case_id", ""), "version": 1,
                "pptx": str(out), "sha256": pptxio.sha256(out.read_bytes()),
                "locked_parts": deck["template_parts"]}
    core.dump_json(out.with_suffix(".manifest.json"), manifest)
    evidence_map = {"case_id": plan.get("case_id", ""), "slides": [
        {"slide": i, "role": s["role"], "title": s["title"],
         "evidence": s.get("evidence", []), "figure_refs": s.get("figure_refs", [])}
        for i, s in enumerate(plan["slides"], start=1)]}
    core.dump_json(out.with_suffix(".evidence-map.json"), evidence_map)
    core.emit({"status": "generated", "slide_count": len(plan["slides"]),
               "pptx": str(out), "version": 1, "warnings": warnings})


# --------------------------------------------------------------------------
# Editing
# --------------------------------------------------------------------------

def slide_view(entries, part):
    root = ET.fromstring(entries[part])
    csld = root.find(pptxio.q("p:cSld"))
    shapes = pptxio._parse_shapes(csld.find(pptxio.q("p:spTree")))
    return csld.get("name", ""), shapes


def notes_text(entries, slide_part):
    notes_part = slide_part.rsplit("/", 1)[0] + "/_rels/" + slide_part.rsplit("/", 1)[1] + ".rels"
    rels = pptxio.parse_rels(entries[notes_part])
    for rid, (typ, target) in rels.items():
        if typ == pptxio.REL_TYPES["notes"]:
            npart = pptxio._norm(slide_part, target)
            root = ET.fromstring(entries[npart])
            lines = ["".join(t.text or "" for t in p.iter(pptxio.q("a:t")))
                     for p in root.iter(pptxio.q("a:p"))]
            return npart, "\n".join(lines)
    return None, ""


def grounded(text, sources):
    allowed = core.numbers(core.all_source_text(sources))
    return sorted(core.numbers(text) - allowed)


def cmd_edit(args):
    deck = pptxio.read_deck(args.deck)
    entries = dict(deck["entries"])
    sources = core.normalize_sources(core.load_json(args.sources))
    ops_doc = core.load_json(args.ops)
    ops = ops_doc.get("ops", [])
    errors, applied = [], []
    if not ops:
        core.emit({"status": "rejected", "errors": ["edit batch is empty"]}, 1)
    n_slides = len(deck["slides"])
    for index, op in enumerate(ops, start=1):
        where = "op %d" % index
        kind = op.get("op", "")
        reason = op.get("reason", "")
        if kind not in EDIT_OPS:
            errors.append("%s: unknown op %r" % (where, kind))
            continue
        if not str(reason).strip():
            errors.append("%s: every edit must record a reason" % where)
        target = op.get("target", "")
        slide_no = op.get("slide")
        if target in LOCKED_TARGETS or isinstance(slide_no, str):
            errors.append("%s: locked template element (%s) cannot be edited" % (where, target or slide_no))
            continue
        if not isinstance(slide_no, int) or not 1 <= slide_no <= n_slides:
            errors.append("%s: slide %r out of range 1..%d" % (where, slide_no, n_slides))
            continue
        part = deck["slides"][slide_no - 1]["part"]
        role, shapes = slide_view(entries, part)
        if kind == "replace_text":
            old, new = op.get("old", ""), op.get("new", "")
            if not old.strip() or not new.strip():
                errors.append("%s: old/new text must be non-empty" % where)
                continue
            hits = [(s, p) for s in shapes if s["kind"] == "sp"
                    for p in s["paragraphs"] if p == old]
            if len(hits) != 1:
                errors.append("%s: old text matches %d paragraphs on slide %d (need exactly 1)"
                              % (where, len(hits), slide_no))
                continue
            shape = hits[0][0]
            if shape["name"] in LOCKED_SHAPE_NAMES:
                errors.append("%s: shape %s is locked" % (where, shape["name"]))
                continue
            cap = core.MAX_TITLE_CHARS if shape.get("ph") == "title" else core.MAX_BULLET_CHARS
            if len(new) > cap:
                errors.append("%s: new text longer than %d chars" % (where, cap))
            missing = grounded(new, sources)
            if missing:
                errors.append("%s: numbers %s not found in sources (fabricated)" % (where, ",".join(missing)))
            if errors:
                continue
            entries[part] = pptxio.replace_paragraph(entries[part], old, new)
            applied.append({"op": kind, "slide": slide_no, "reason": reason,
                            "before": old, "after": new})
        elif kind in ("set_bullets", "retitle"):
            if kind == "retitle":
                new_title = op.get("new", "")
                if not new_title.strip() or len(new_title) > core.MAX_TITLE_CHARS:
                    errors.append("%s: title empty or longer than %d chars" % (where, core.MAX_TITLE_CHARS))
                    continue
                shape = next((s for s in shapes if s.get("ph") == "title"), None)
                paragraphs, cap = [new_title], core.MAX_TITLE_CHARS
            else:
                paragraphs = op.get("bullets", [])
                if not isinstance(paragraphs, list) or not paragraphs or len(paragraphs) > core.MAX_BULLETS:
                    errors.append("%s: bullets must be 1..%d items" % (where, core.MAX_BULLETS))
                    continue
                if any(not str(b).strip() or len(b) > core.MAX_BULLET_CHARS for b in paragraphs):
                    errors.append("%s: empty or over-long bullet" % where)
                    continue
                shape = next((s for s in shapes if s.get("ph") == "body"), None)
            if shape is None:
                errors.append("%s: target placeholder not found on slide %d" % (where, slide_no))
                continue
            missing = grounded("\n".join(paragraphs), sources)
            if missing:
                errors.append("%s: numbers %s not found in sources (fabricated)" % (where, ",".join(missing)))
                continue
            _, current_notes = notes_text(entries, part)
            if kind == "set_bullets" and current_notes.strip():
                joined = "\n".join(paragraphs)
                if current_notes.strip() == joined.strip() or all(b in current_notes for b in paragraphs):
                    errors.append("%s: notes would repeat the new bullets verbatim" % where)
                    continue
            before = "\n".join(shape["paragraphs"])
            entries[part] = pptxio.set_paragraphs(entries[part], shape["name"], paragraphs)
            applied.append({"op": kind, "slide": slide_no, "reason": reason,
                            "before": before, "after": "\n".join(paragraphs)})
        elif kind == "set_notes":
            text = op.get("text", "")
            npart, _ = notes_text(entries, part)
            if npart is None:
                errors.append("%s: slide %d has no notes part (title slide)" % (where, slide_no))
                continue
            body = next((s for s in shapes if s.get("ph") == "body"), None)
            bullets = [p for p in (body["paragraphs"] if body else []) if p]
            title = next((s for s in shapes if s.get("ph") == "title"), None)
            title_text = "\n".join(title["paragraphs"]) if title else ""
            if len(text.strip()) < core.MIN_NOTES_CHARS:
                errors.append("%s: notes shorter than %d chars" % (where, core.MIN_NOTES_CHARS))
                continue
            if text.strip() in ("\n".join(bullets).strip(), title_text.strip()) or (
                    bullets and all(b in text for b in bullets)):
                errors.append("%s: notes repeat slide text" % where)
                continue
            entries[npart] = pptxio.set_notes(entries[npart], text)
            applied.append({"op": kind, "slide": slide_no, "reason": reason,
                            "before": "(previous notes)", "after": text})
    if errors:
        core.emit({"status": "rejected", "errors": errors,
                   "note": "atomic batch: nothing was written"}, 1)
    # invariant: only slide/notes parts may differ
    changed_locked = [name for name in deck["template_parts"]
                      if entries.get(name) != deck["entries"].get(name)]
    changed_locked += [name for name in deck["entries"]
                       if name.startswith("ppt/media/") and entries.get(name) != deck["entries"][name]]
    if changed_locked:
        core.emit({"status": "rejected",
                   "errors": ["locked parts changed: %s" % ",".join(changed_locked)]}, 1)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    pptxio.write_zip(out, entries)
    log = {"input": str(args.deck), "output": str(out),
           "input_sha256": pptxio.sha256(Path(args.deck).read_bytes()),
           "output_sha256": pptxio.sha256(out.read_bytes()),
           "ops": applied, "locked_parts_unchanged": True}
    core.dump_json(args.log, log)
    core.emit({"status": "edited", "ops_applied": len(applied),
               "pptx": str(out), "log": str(args.log)})


def cmd_diff(args):
    a, b = pptxio.read_deck(args.a), pptxio.read_deck(args.b)
    slides = []
    for i in range(max(len(a["slides"]), len(b["slides"]))):
        sa = a["slides"][i] if i < len(a["slides"]) else None
        sb = b["slides"][i] if i < len(b["slides"]) else None
        entry = {"slide": i + 1, "changes": [], "notes_changed": False}
        if sa is None or sb is None:
            entry["added_or_removed"] = "added" if sa is None else "removed"
        else:
            names = sorted({s["name"] for s in sa["shapes"] + sb["shapes"]})
            for name in names:
                fa, fb = pptxio.find_shape(sa, name), pptxio.find_shape(sb, name)
                pa = fa.get("paragraphs", []) if fa and fa["kind"] == "sp" else []
                pb = fb.get("paragraphs", []) if fb and fb["kind"] == "sp" else []
                if pa != pb:
                    entry["changes"].append({"shape": name, "removed": pa, "added": pb})
            entry["notes_changed"] = sa["notes"] != sb["notes"]
        slides.append(entry)
    tampered = [name for name in sorted(set(a["template_parts"]) | set(b["template_parts"]))
                if a["entries"].get(name) != b["entries"].get(name)]
    media_tampered = [name for name in sorted(set(a["entries"]) | set(b["entries"]))
                      if name.startswith("ppt/media/")
                      and a["entries"].get(name) != b["entries"].get(name)]
    report = {"slides": slides, "template_parts_changed": tampered,
              "media_changed": media_tampered,
              "slide_count": [len(a["slides"]), len(b["slides"])]}
    core.dump_json(args.out, report)
    core.emit({"status": "diffed", "changed_slides":
               sum(1 for s in slides if s["changes"] or s["notes_changed"] or "added_or_removed" in s),
               "template_parts_changed": len(tampered), "diff": str(args.out)})


def cmd_check(args):
    plan = core.load_json(args.plan)
    sources = core.normalize_sources(core.load_json(args.sources))
    result = core.load_json(args.result)
    deck = pptxio.read_deck(args.deck)
    slides = deck["slides"]
    errors, _ = core.validate_outline(sources, plan, plan.get("task", {}))
    if len(slides) != len(plan["slides"]):
        errors.append("deck has %d slides, plan has %d (pages lost or added)"
                      % (len(slides), len(plan["slides"])))
    allowed = core.numbers(core.all_source_text(sources))
    for i, actual in enumerate(slides, start=1):
        where = "slide %d" % i
        expected = plan["slides"][i - 1] if i <= len(plan["slides"]) else None
        if expected and actual["role"] != expected["role"]:
            errors.append("%s: role %r != plan %r" % (where, actual["role"], expected["role"]))
        title = pptxio.title_shape(actual)
        body = pptxio.body_shape(actual)
        title_text = pptxio.shape_text(title) if title else ""
        bullets = [p for p in (body["paragraphs"] if body else []) if p]
        if not title_text.strip():
            errors.append("%s: empty title" % where)
        elif len(title_text) > core.MAX_TITLE_CHARS:
            errors.append("%s: title over %d chars" % (where, core.MAX_TITLE_CHARS))
        if len(bullets) > core.MAX_BULLETS or any(len(b) > core.MAX_BULLET_CHARS for b in bullets):
            errors.append("%s: bullet density violated" % where)
        visible = title_text + "\n" + "\n".join(bullets) + "\n" + "\n".join(
            pptxio.shape_text(s) for s in actual["shapes"]
            if s["kind"] == "sp" and s["name"].startswith("Ref-"))
        for number in sorted(core.numbers(visible) - allowed):
            errors.append("%s: number %s not grounded in sources" % (where, number))
        if actual["role"] != "title":
            notes = actual["notes"]
            if len(notes.strip()) < core.MIN_NOTES_CHARS:
                errors.append("%s: speaker notes missing" % where)
            elif notes.strip() in ("\n".join(bullets).strip(), title_text.strip()) or (
                    bullets and all(b in notes for b in bullets)):
                errors.append("%s: notes repeat slide text" % where)
        if not actual["layout_part"] or actual["layout_part"] not in deck["entries"]:
            errors.append("%s: layout binding broken" % where)
        for s in actual["shapes"]:
            if s["name"] in LOCKED_SHAPE_NAMES:
                errors.append("%s: locked shape %s overridden on slide" % (where, s["name"]))
    if args.baseline:
        base = pptxio.read_deck(args.baseline)
        for name in base["template_parts"]:
            if deck["entries"].get(name) != base["entries"].get(name):
                errors.append("locked template part changed vs baseline: %s" % name)
        for name in base["entries"]:
            if name.startswith("ppt/media/") and deck["entries"].get(name) != base["entries"][name]:
                errors.append("media changed vs baseline: %s" % name)
    contract = plan.get("output_contract") or core.default_contract(extra_required=["evidence_map"])
    errors.extend(core.check_result(result, contract, plan.get("case_id", ""),
                                    len(slides), Path(args.result).resolve().parent))
    if errors:
        core.emit({"status": "rejected", "errors": errors}, 1)
    core.emit({"status": "checked", "slide_count": len(slides), "case_id": plan.get("case_id", "")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("generate")
    p.add_argument("--plan", required=True)
    p.add_argument("--sources", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_generate)
    p = sub.add_parser("edit")
    p.add_argument("--deck", required=True)
    p.add_argument("--ops", required=True)
    p.add_argument("--sources", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--log", required=True)
    p.set_defaults(func=cmd_edit)
    p = sub.add_parser("diff")
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_diff)
    p = sub.add_parser("check")
    p.add_argument("--deck", required=True)
    p.add_argument("--plan", required=True)
    p.add_argument("--sources", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--baseline")
    p.set_defaults(func=cmd_check)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
