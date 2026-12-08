#!/usr/bin/env python3
"""Synthetic regression for 9.1 论文转学术PPT.

Builds a fake battery-paper case, runs extract/build/check end to end, then
verifies that empty input, fabricated numbers, non-verbatim quotes, phantom
figure refs, schematic-as-data, missing storyline roles, page-limit overflow,
repeating notes, tampered slide XML and partial delivery are all rejected.
All pptx artifacts are generated in a temporary directory, never committed.
"""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/paper2ppt.py"
sys.path.insert(0, str(SCRIPT.parent))
import pptxio  # noqa: E402

PAPER = {
    "title": "高镍正极表面包覆改性研究",
    "sections": [
        {"id": "sec-abs", "heading": "摘要",
         "text": "本研究针对高镍正极材料在循环中的容量衰减问题，提出表面包覆改性策略。"},
        {"id": "sec-method", "heading": "方法",
         "text": "采用固相法合成 LiNi0.8Co0.1Mn0.1O2，并以 2 wt% Al2O3 进行表面包覆。电化学测试在 25 °C、2.8–4.3 V 条件下进行。"},
        {"id": "sec-results", "heading": "结果",
         "text": "包覆样品在 1 C 下循环 500 次后容量保持率为 92.3%，未包覆样品为 78.1%。"},
        {"id": "sec-limit", "heading": "限制",
         "text": "本研究仅评估了扣式电池体系，长循环日历寿命与高温性能尚未验证。"},
    ],
    "figures": [
        {"id": "fig1", "kind": "schematic", "caption": "图1 包覆层结构示意图。"},
        {"id": "fig2", "kind": "data", "caption": "图2 循环容量保持率曲线，包覆样品 500 次循环后保持 92.3%。"},
        {"id": "fig3", "kind": "data", "caption": "图3 倍率性能对比。"},
    ],
    "tables": [
        {"id": "tab1", "caption": "表1 不同倍率下的放电比容量。",
         "cells": [["倍率", "比容量 (mAh/g)"], ["1 C", "198.5"], ["5 C", "162.4"]]},
    ],
}
TASK = {"slide_limit": 8, "audience": "组会同行", "minutes": 10}


def outline():
    return {"case_id": "synthetic-ppt-001", "slides": [
        {"role": "title", "title": "高镍正极表面包覆改性研究", "bullets": [],
         "evidence": [], "figure_refs": [], "notes": ""},
        {"role": "question", "title": "高镍正极循环容量衰减亟待解决",
         "bullets": ["循环中的容量衰减限制高镍正极应用"],
         "evidence": [{"source_id": "sec-abs", "locator": "摘要第1句",
                       "quote": "本研究针对高镍正极材料在循环中的容量衰减问题"}],
         "figure_refs": [], "notes": "开场先讲问题背景，再引出包覆思路；被问机理时补充图1。"},
        {"role": "method", "title": "固相合成与表面包覆路线",
         "bullets": ["固相法合成高镍正极基体", "2 wt% Al2O3 表面包覆", "25 °C、2.8–4.3 V 电化学测试"],
         "evidence": [{"source_id": "sec-method", "locator": "方法段第1-2句",
                       "quote": "以 2 wt% Al2O3 进行表面包覆"}],
         "figure_refs": [{"id": "fig1", "use": "schematic"}],
         "notes": "强调包覆量与测试窗口，示意图只讲结构不当数据；随后过渡到结果页。"},
        {"role": "results", "title": "500 次循环后保持率 92.3%",
         "bullets": ["包覆样品 500 次循环保持率 92.3%", "未包覆对照仅 78.1%"],
         "evidence": [{"source_id": "sec-results", "locator": "结果段第1句",
                       "quote": "容量保持率为 92.3%，未包覆样品为 78.1%"}],
         "figure_refs": [{"id": "fig2", "use": "data"}],
         "notes": "先给结论再展开曲线；对照组差异是强调点，被问误差时回指结果段。"},
        {"role": "results", "title": "倍率性能：1 C 下 198.5 mAh/g",
         "bullets": ["1 C 比容量 198.5 mAh/g", "5 C 比容量 162.4 mAh/g"],
         "evidence": [{"source_id": "tab1", "locator": "表1数据行", "quote": "198.5"}],
         "figure_refs": [{"id": "tab1", "use": "data"}],
         "notes": "表格页只强调两个工况点，完整数据留给提问环节核对表1。"},
        {"role": "limitations", "title": "仅验证扣式电池体系",
         "bullets": ["长循环日历寿命未验证", "高温性能未验证"],
         "evidence": [{"source_id": "sec-limit", "locator": "限制段",
                       "quote": "长循环日历寿命与高温性能尚未验证"}],
         "figure_refs": [], "notes": "主动交代边界，避免评审追问时被动；引出结论页。"},
        {"role": "conclusion", "title": "表面包覆显著提升循环稳定性",
         "bullets": ["包覆策略有效缓解容量衰减"],
         "evidence": [{"source_id": "sec-abs", "locator": "摘要第1句",
                       "quote": "提出表面包覆改性策略"}],
         "figure_refs": [], "notes": "收束回研究问题，强调贡献与下一步工作。"},
    ]}


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments],
                               text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError("expected exit %d, got %d: %s\n%s"
                             % (expected, completed.returncode, completed.stdout, completed.stderr))
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError:
        raise AssertionError(completed.stdout + completed.stderr)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def result_for(deck_path, map_path, count, status="complete", render=None):
    return {"case_id": "synthetic-ppt-001", "status": status,
            "deck_pptx": str(deck_path), "evidence_map": str(map_path),
            "slide_count": count,
            "render": render or {"status": "unavailable", "tool": "none"},
            "uncertainty": ["合成验证环境未执行真实渲染导出，正式运行须用 office-renderer 导出"],
            "change_log": ["synthetic regression run"]}


def build(work, name, case, ol):
    case_path = work / (name + ".case.json")
    write(case_path, case)
    summary = run(["extract", "--case", str(case_path), "--out", str(work / name)])
    inv = work / name / "inventory.json"
    ol_path = work / (name + ".outline.json")
    write(ol_path, ol)
    return summary, inv, ol_path


def main():
    passed = []
    base_case = {"case_id": "synthetic-ppt-001", "task": TASK, "paper": PAPER}
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        summary, inv, ol_path = build(work, "base", base_case, outline())
        assert summary["status"] == "extracted" and summary["section_count"] == 4
        assert summary["figure_count"] == 3 and summary["table_count"] == 1
        template = json.loads((work / "base/outline.template.json").read_text(encoding="utf-8"))
        assert all("<" in s["title"] for s in template["slides"]), "template must be placeholders"
        passed.append("extract inventories full source set and emits placeholder template")

        deck = work / "deck.pptx"
        built = run(["build", "--inventory", str(inv), "--outline", str(ol_path), "--out", str(deck)])
        assert built["status"] == "built" and built["slide_count"] == 7
        with zipfile.ZipFile(deck) as archive:
            names = archive.namelist()
            assert "ppt/slides/slide7.xml" in names and "ppt/notesSlides/notesSlide4.xml" in names
            assert "92.3" in archive.read("ppt/slides/slide4.xml").decode("utf-8")
            assert "对照组差异" in archive.read("ppt/notesSlides/notesSlide4.xml").decode("utf-8")
            assert "示意图" in archive.read("ppt/slides/slide3.xml").decode("utf-8")
        emap = json.loads(deck.with_suffix(".evidence-map.json").read_text(encoding="utf-8"))
        assert [s["slide"] for s in emap["slides"]] == list(range(1, 8))
        passed.append("build produces editable pptx with notes, figure labels and full evidence map")

        result_path = work / "result.json"
        write(result_path, result_for(deck, deck.with_suffix(".evidence-map.json"), 7))
        checked = run(["check", "--pptx", str(deck), "--inventory", str(inv),
                       "--outline", str(ol_path), "--result", str(result_path)])
        assert checked["status"] == "checked"
        passed.append("valid delivery passes final gate")

        # empty input
        empty_case = {"case_id": "synthetic-ppt-001", "task": TASK,
                      "paper": {"title": "", "sections": [], "figures": [], "tables": []}}
        empty_summary, empty_inv, empty_ol = build(work, "empty", empty_case,
                                                   {"case_id": "synthetic-ppt-001", "slides": []})
        assert empty_summary["status"] == "empty_source"
        rejected = run(["build", "--inventory", str(empty_inv), "--outline", str(empty_ol),
                        "--out", str(work / "empty.pptx")], 1)
        assert any("no slides" in e for e in rejected["errors"]), rejected
        passed.append("empty paper and empty outline rejected without fabrication")

        # fabricated number
        bad = outline()
        bad["slides"][3]["bullets"][0] = "包覆样品 500 次循环保持率 95.0%"
        write(work / "fab.json", bad)
        rejected = run(["build", "--inventory", str(inv), "--outline", str(work / "fab.json"),
                        "--out", str(work / "fab.pptx")], 1)
        assert any("number 95.0 not found" in e for e in rejected["errors"]), rejected
        passed.append("fabricated number rejected against cited source text")

        # non-verbatim quote
        bad = outline()
        bad["slides"][3]["evidence"][0]["quote"] = "容量保持率约为 92.3%"
        write(work / "quote.json", bad)
        rejected = run(["build", "--inventory", str(inv), "--outline", str(work / "quote.json"),
                        "--out", str(work / "quote.pptx")], 1)
        assert any("not verbatim" in e for e in rejected["errors"]), rejected
        passed.append("paraphrased evidence quote rejected")

        # phantom figure ref
        bad = outline()
        bad["slides"][3]["figure_refs"] = [{"id": "fig9", "use": "data"}]
        write(work / "fig9.json", bad)
        rejected = run(["build", "--inventory", str(inv), "--outline", str(work / "fig9.json"),
                        "--out", str(work / "fig9.pptx")], 1)
        assert any("fig9" in e and "does not exist" in e for e in rejected["errors"]), rejected
        passed.append("phantom figure reference rejected")

        # schematic presented as data
        bad = outline()
        bad["slides"][2]["figure_refs"] = [{"id": "fig1", "use": "data"}]
        write(work / "schema.json", bad)
        rejected = run(["build", "--inventory", str(inv), "--outline", str(work / "schema.json"),
                        "--out", str(work / "schema.pptx")], 1)
        assert any("schematic fig1 presented as experimental data" in e for e in rejected["errors"]), rejected
        passed.append("schematic-as-data rejected")

        # missing required storyline role
        bad = outline()
        bad["slides"] = [s for s in bad["slides"] if s["role"] != "limitations"]
        write(work / "norole.json", bad)
        rejected = run(["build", "--inventory", str(inv), "--outline", str(work / "norole.json"),
                        "--out", str(work / "norole.pptx")], 1)
        assert any("required storyline role missing: limitations" in e for e in rejected["errors"]), rejected
        passed.append("missing limitations page rejected")

        # slide limit overflow
        bad = outline()
        extra = copy.deepcopy(bad["slides"][3])
        bad["slides"].extend([extra, extra])
        write(work / "over.json", bad)
        rejected = run(["build", "--inventory", str(inv), "--outline", str(work / "over.json"),
                        "--out", str(work / "over.pptx")], 1)
        assert any("exceeds task limit" in e for e in rejected["errors"]), rejected
        passed.append("slide-count limit enforced")

        # notes repeating bullets
        bad = outline()
        bad["slides"][3]["notes"] = "\n".join(bad["slides"][3]["bullets"])
        write(work / "rep.json", bad)
        rejected = run(["build", "--inventory", str(inv), "--outline", str(work / "rep.json"),
                        "--out", str(work / "rep.pptx")], 1)
        assert any("repeat slide text" in e for e in rejected["errors"]), rejected
        passed.append("notes that copy slide text rejected")

        # tampered deck: slide XML no longer matches paper facts
        tampered = work / "tampered.pptx"
        with zipfile.ZipFile(deck) as archive:
            entries = {n: archive.read(n) for n in archive.namelist()}
        entries["ppt/slides/slide4.xml"] = pptxio.replace_paragraph(
            entries["ppt/slides/slide4.xml"], "包覆样品 500 次循环保持率 92.3%",
            "包覆样品 500 次循环保持率 95.0%")
        pptxio.write_zip(tampered, entries)
        write(work / "tampered-result.json",
              result_for(tampered, deck.with_suffix(".evidence-map.json"), 7))
        rejected = run(["check", "--pptx", str(tampered), "--inventory", str(inv),
                        "--outline", str(ol_path), "--result", str(work / "tampered-result.json")], 1)
        assert any("bullet text does not match outline" in e for e in rejected["errors"]), rejected
        passed.append("post-build slide tampering caught by final gate")

        # evidence map missing a page
        full_map = json.loads(deck.with_suffix(".evidence-map.json").read_text(encoding="utf-8"))
        short_map = {"case_id": "synthetic-ppt-001", "slides": full_map["slides"][:5]}
        write(work / "short-map.json", short_map)
        rejected = run(["check", "--pptx", str(deck), "--inventory", str(inv),
                        "--outline", str(ol_path), "--result", str(result_path),
                        "--evidence-map", str(work / "short-map.json")], 1)
        assert any("evidence map missing slide 6" in e for e in rejected["errors"]), rejected
        passed.append("evidence map must cover every slide")

        # partial delivery cannot pass
        write(work / "partial.json", result_for(deck, deck.with_suffix(".evidence-map.json"), 7, status="partial"))
        rejected = run(["check", "--pptx", str(deck), "--inventory", str(inv),
                        "--outline", str(ol_path), "--result", str(work / "partial.json")], 1)
        assert any("partial or unfinished" in e for e in rejected["errors"]), rejected
        passed.append("partial delivery blocked at final gate")

        # render claims must be backed by a real file
        write(work / "fake-render.json",
              result_for(deck, deck.with_suffix(".evidence-map.json"), 7,
                         render={"status": "rendered", "pdf": str(work / "missing.pdf"), "tool": "office-renderer"}))
        rejected = run(["check", "--pptx", str(deck), "--inventory", str(inv),
                        "--outline", str(ol_path), "--result", str(work / "fake-render.json")], 1)
        assert any("pdf export is missing" in e for e in rejected["errors"]), rejected
        pdf = work / "preview.pdf"
        pdf.write_bytes(b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")
        write(work / "render.json",
              result_for(deck, deck.with_suffix(".evidence-map.json"), 7,
                         render={"status": "rendered", "pdf": str(pdf), "tool": "office-renderer"}))
        run(["check", "--pptx", str(deck), "--inventory", str(inv),
             "--outline", str(ol_path), "--result", str(work / "render.json")])
        passed.append("rendered status requires an existing export file")

        # custom output contract is honoured
        contract_case = dict(base_case)
        contract_case["output_contract"] = {
            "type": "object", "additionalProperties": False,
            "required": ["case_id", "status", "deck_pptx", "evidence_map", "slide_count",
                         "render", "uncertainty", "change_log", "storyline"],
            "properties": {"case_id": {"type": "string"}, "status": {"type": "string", "enum": ["complete"]},
                           "deck_pptx": {"type": "string"}, "evidence_map": {"type": "string"},
                           "slide_count": {"type": "integer"}, "render": {"type": "object"},
                           "uncertainty": {"type": "array"}, "change_log": {"type": "array"},
                           "storyline": {"type": "string", "minLength": 1}}}
        c_summary, c_inv, c_ol = build(work, "contract", contract_case, outline())
        bad_result = result_for(deck, deck.with_suffix(".evidence-map.json"), 7)
        write(work / "contract-result.json", bad_result)
        rejected = run(["check", "--pptx", str(deck), "--inventory", str(c_inv),
                        "--outline", str(c_ol), "--result", str(work / "contract-result.json")], 1)
        assert any("missing required field storyline" in e for e in rejected["errors"]), rejected
        good_result = dict(bad_result, storyline="问题-方法-证据-限制")
        write(work / "contract-good.json", good_result)
        run(["check", "--pptx", str(deck), "--inventory", str(c_inv),
             "--outline", str(c_ol), "--result", str(work / "contract-good.json")])
        passed.append("case-specific output contract enforced recursively")

        # determinism
        first = hashlib.sha256(deck.read_bytes()).hexdigest()
        run(["build", "--inventory", str(inv), "--outline", str(ol_path), "--out", str(deck)])
        assert first == hashlib.sha256(deck.read_bytes()).hexdigest()
        passed.append("repeated build is byte-identical")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
