#!/usr/bin/env python3
"""paper2ppt: turn a research paper into an evidence-mapped academic deck.

Subcommands
  extract  --case case.json --out DIR
      Inventory the paper (sections/figures/tables) and emit an outline template.
  build    --inventory inventory.json --outline outline.json --out deck.pptx
      Validate storyline roles, verbatim evidence, figure refs and numeric
      fidelity, then write an editable pptx with speaker notes plus an
      evidence map and build report next to the deck.
  check    --pptx deck.pptx --inventory inventory.json --outline outline.json
           --result result.json
      Re-verify the delivered package: slide XML matches the outline, notes
      exist, evidence quotes are verbatim, and result.json passes the contract.

Python 3.9+, standard library only, deterministic, no network access.
"""
import argparse
import sys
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
        {"name": "Footer", "text": "学术汇报 · 证据可追溯", "x": 457200, "y": 6450000,
         "cx": 8000000, "cy": 300000, "sz": 1000, "color": "808080"}],
}
KIND_LABEL = {"data": "数据图", "schematic": "示意图"}


def cmd_extract(args):
    case = core.load_json(args.case)
    paper = case.get("paper", {})
    sources = core.normalize_sources(paper)
    task = case.get("task", {})
    out = Path(args.out)
    inventory = {"case_id": case.get("case_id", ""), "task": task,
                 "paper_title": paper.get("title", ""),
                 "sources": sources,
                 "output_contract": case.get("output_contract"),
                 "source_index": [{"id": sid, "type": item["type"], "locator": item["locator"]}
                                  for sid, item in sorted(sources.items())]}
    core.dump_json(out / "inventory.json", inventory)
    required = list(task.get("required_roles", core.DEFAULT_REQUIRED_ROLES))
    template_slides = [{"role": "title", "title": "<论文标题（示例占位，必须替换）>",
                        "bullets": [], "evidence": [], "figure_refs": [], "notes": ""}]
    for role in required:
        template_slides.append({"role": role, "title": "<页级主张，必须替换>",
                                "bullets": ["<要点，必须替换>"],
                                "evidence": [{"source_id": "<真实来源ID>", "locator": "<章节/图/表定位>",
                                              "quote": "<逐字引文，必须替换>"}],
                                "figure_refs": [], "notes": "<讲解备注：过渡、强调点、补充证据>"})
    core.dump_json(out / "outline.template.json", {"case_id": case.get("case_id", ""),
                                                   "slides": template_slides})
    empty = core.sources_empty(sources)
    core.emit({"status": "empty_source" if empty else "extracted",
               "case_id": case.get("case_id", ""),
               "section_count": len(paper.get("sections", [])),
               "figure_count": len(paper.get("figures", [])),
               "table_count": len(paper.get("tables", [])),
               "note": "模板是占位骨架，不是答案；必须逐页替换并核对来源全集" if not empty
               else "输入材料为空：按契约输出诚实的部分结果，不得编造论文内容"})


def build_model(outline, sources, paper_title):
    slides = []
    for slide in outline["slides"]:
        is_title = slide["role"] == "title"
        refs = slide.get("figure_refs", [])
        shapes = [{"name": "Title", "ph": "title", "paragraphs": [slide["title"]],
                   "bold": True}]
        bullets = slide.get("bullets", [])
        if bullets or is_title:
            body = {"name": "Content", "ph": "body", "idx": 1,
                    "paragraphs": bullets or [slide.get("subtitle", "")]}
            if refs and not is_title:
                body["cy"] = 4600000 - len(refs) * 420000
            shapes.append(body)
        for i, ref in enumerate(refs):
            item = sources[ref["id"]]
            label = KIND_LABEL.get(item.get("kind", "data"), "数据表" if item["type"] == "table" else "图")
            shapes.append({"name": "Ref-%s" % ref["id"],
                           "paragraphs": ["%s（%s，%s）：%s" % (ref["id"], label, ref.get("use", "data"), item["text"].split("\n")[0])],
                           "sz": 1200, "x": 457200, "y": 5600000 + i * 420000,
                           "cx": 11277600, "cy": 380000, "color": "404040"})
        slides.append({"layout": 0 if is_title else 1, "role": slide["role"],
                       "shapes": shapes, "notes": slide.get("notes", "")})
    model = dict(ACADEMIC_TEMPLATE)
    model["slides"] = slides
    return model


def cmd_build(args):
    inventory = core.load_json(args.inventory)
    outline = core.load_json(args.outline)
    sources = inventory["sources"]
    if outline.get("case_id") != inventory.get("case_id"):
        core.emit({"status": "rejected", "errors": ["outline case_id does not match inventory"]}, 1)
    errors, warnings = core.validate_outline(sources, outline, inventory.get("task", {}))
    if errors:
        core.emit({"status": "rejected", "errors": errors, "warnings": warnings}, 1)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    model = build_model(outline, sources, inventory.get("paper_title", ""))
    pptxio.build_pptx(out, model)
    evidence_map = {"case_id": inventory["case_id"], "slides": [
        {"slide": i, "role": slide["role"], "title": slide["title"],
         "evidence": slide.get("evidence", []), "figure_refs": slide.get("figure_refs", [])}
        for i, slide in enumerate(outline["slides"], start=1)]}
    map_path = out.with_suffix(".evidence-map.json")
    core.dump_json(map_path, evidence_map)
    report = {"case_id": inventory["case_id"], "slide_count": len(outline["slides"]),
              "roles": [slide["role"] for slide in outline["slides"]],
              "checks_passed": ["required_roles", "verbatim_evidence", "figure_refs",
                                "numeric_fidelity", "density", "notes_not_repeating"],
              "pptx_sha256": pptxio.sha256(out.read_bytes()),
              "warnings": warnings}
    core.dump_json(out.with_suffix(".build-report.json"), report)
    core.emit({"status": "built", "slide_count": len(outline["slides"]),
               "pptx": str(out), "evidence_map": str(map_path), "warnings": warnings})


def cmd_check(args):
    inventory = core.load_json(args.inventory)
    outline = core.load_json(args.outline)
    result = core.load_json(args.result)
    sources = inventory["sources"]
    errors, _ = core.validate_outline(sources, outline, inventory.get("task", {}))
    deck = pptxio.read_deck(args.pptx)
    slides = deck["slides"]
    if len(slides) != len(outline["slides"]):
        errors.append("pptx has %d slides, outline has %d" % (len(slides), len(outline["slides"])))
    for i, (actual, expected) in enumerate(zip(slides, outline["slides"]), start=1):
        where = "slide %d" % i
        if actual["role"] != expected["role"]:
            errors.append("%s: role %r != outline %r" % (where, actual["role"], expected["role"]))
        title = pptxio.title_shape(actual)
        if title is None or pptxio.shape_text(title) != expected["title"]:
            errors.append("%s: title text does not match outline" % where)
        body = pptxio.body_shape(actual)
        actual_bullets = [p for p in (body["paragraphs"] if body else []) if p]
        if actual_bullets != expected.get("bullets", []):
            errors.append("%s: bullet text does not match outline" % where)
        if expected["role"] != "title" and actual["notes"].strip() != expected.get("notes", "").strip():
            errors.append("%s: speaker notes missing or altered" % where)
        if not actual["layout_part"] or actual["layout_part"] not in deck["entries"]:
            errors.append("%s: slide is not bound to a layout (template inheritance broken)" % where)
    for part in ("ppt/slideMasters/slideMaster1.xml", "ppt/theme/theme1.xml"):
        if part not in deck["entries"]:
            errors.append("package missing %s" % part)
    # evidence map coverage and verbatim re-verification
    map_path = args.evidence_map or result.get("evidence_map", "")
    if map_path:
        mp = Path(map_path)
        if not mp.is_absolute():
            mp = Path(args.result).resolve().parent / mp
        if not mp.is_file():
            errors.append("evidence map file missing: %s" % map_path)
        else:
            emap = core.load_json(mp)
            mapped = {item["slide"]: item for item in emap.get("slides", [])}
            for i, slide in enumerate(outline["slides"], start=1):
                if i not in mapped:
                    errors.append("evidence map missing slide %d" % i)
                    continue
                if mapped[i].get("evidence", []) != slide.get("evidence", []):
                    errors.append("evidence map slide %d differs from outline evidence" % i)
                for item in mapped[i].get("evidence", []):
                    src = sources.get(item.get("source_id", ""))
                    if not src or item.get("quote", "") not in src["text"]:
                        errors.append("evidence map slide %d: quote not verbatim for %s"
                                      % (i, item.get("source_id")))
    else:
        errors.append("no evidence map provided")
    contract = inventory.get("output_contract") or core.default_contract(extra_required=["evidence_map"])
    errors.extend(core.check_result(result, contract, inventory["case_id"],
                                    len(slides), Path(args.result).resolve().parent))
    if errors:
        core.emit({"status": "rejected", "errors": errors}, 1)
    core.emit({"status": "checked", "slide_count": len(slides),
               "case_id": inventory["case_id"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("extract")
    p.add_argument("--case", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_extract)
    p = sub.add_parser("build")
    p.add_argument("--inventory", required=True)
    p.add_argument("--outline", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_build)
    p = sub.add_parser("check")
    p.add_argument("--pptx", required=True)
    p.add_argument("--inventory", required=True)
    p.add_argument("--outline", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--evidence-map", dest="evidence_map")
    p.set_defaults(func=cmd_check)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
