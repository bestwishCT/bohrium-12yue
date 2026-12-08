#!/usr/bin/env python3
"""Synthetic regression for 9.2 学术PPT生成与编辑.

Covers generation, guarded local editing (exact-match targeting, numeric
grounding, locked template protection, atomic batches, reason logging),
version diff/rollback determinism, and the final delivery gate. All pptx
artifacts live in a temporary directory and are asserted via unzipped XML.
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
SCRIPT = ROOT.parent / "submission/scripts/deckedit.py"
sys.path.insert(0, str(SCRIPT.parent))
import pptxio  # noqa: E402

SOURCES = {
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
    ],
    "tables": [
        {"id": "tab1", "caption": "表1 不同倍率下的放电比容量。",
         "cells": [["倍率", "比容量 (mAh/g)"], ["1 C", "198.5"], ["5 C", "162.4"]]},
    ],
}


def plan():
    return {"case_id": "synthetic-edit-001",
            "task": {"slide_limit": 8, "audience": "导师", "minutes": 10},
            "slides": [
        {"role": "title", "title": "高镍正极表面包覆改性研究", "bullets": [],
         "evidence": [], "figure_refs": [], "notes": ""},
        {"role": "question", "title": "高镍正极循环容量衰减亟待解决",
         "bullets": ["循环中的容量衰减限制高镍正极应用"],
         "evidence": [{"source_id": "sec-abs", "locator": "摘要第1句",
                       "quote": "本研究针对高镍正极材料在循环中的容量衰减问题"}],
         "figure_refs": [], "notes": "开场先讲问题背景，再引出包覆思路；被问机理时补充图1。"},
        {"role": "method", "title": "固相合成与表面包覆路线",
         "bullets": ["固相法合成高镍正极基体", "2 wt% Al2O3 表面包覆", "25 °C、2.8–4.3 V 电化学测试"],
         "evidence": [{"source_id": "sec-method", "locator": "方法段",
                       "quote": "以 2 wt% Al2O3 进行表面包覆"}],
         "figure_refs": [{"id": "fig1", "use": "schematic"}],
         "notes": "强调包覆量与测试窗口，示意图只讲结构；随后过渡到结果页。"},
        {"role": "results", "title": "500 次循环后保持率 92.3%",
         "bullets": ["包覆样品 500 次循环保持率 92.3%", "未包覆对照仅 78.1%"],
         "evidence": [{"source_id": "sec-results", "locator": "结果段第1句",
                       "quote": "容量保持率为 92.3%，未包覆样品为 78.1%"}],
         "figure_refs": [{"id": "fig2", "use": "data"}],
         "notes": "先给结论再展开曲线；对照组差异是强调点。"},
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


def result_for(deck, count, status="complete"):
    return {"case_id": "synthetic-edit-001", "status": status,
            "deck_pptx": str(deck),
            "evidence_map": str(deck.with_suffix(".evidence-map.json")),
            "slide_count": count,
            "render": {"status": "unavailable", "tool": "none"},
            "uncertainty": ["合成验证未执行真实渲染导出"],
            "change_log": ["synthetic regression run"]}


def edit(work, name, deck, sources_path, ops, expected=0):
    ops_path = work / (name + ".ops.json")
    write(ops_path, {"ops": ops})
    out = work / (name + ".pptx")
    log = work / (name + ".log.json")
    summary = run(["edit", "--deck", str(deck), "--ops", str(ops_path),
                   "--sources", str(sources_path), "--out", str(out),
                   "--log", str(log)], expected)
    return summary, out, log


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        sources_path = work / "sources.json"
        write(sources_path, SOURCES)
        plan_path = work / "plan.json"
        write(plan_path, plan())
        v1 = work / "v1.pptx"
        generated = run(["generate", "--plan", str(plan_path), "--sources", str(sources_path),
                         "--out", str(v1)])
        assert generated["status"] == "generated" and generated["slide_count"] == 7
        manifest = json.loads(v1.with_suffix(".manifest.json").read_text(encoding="utf-8"))
        assert manifest["version"] == 1 and manifest["locked_parts"]
        with zipfile.ZipFile(v1) as archive:
            assert "92.3" in archive.read("ppt/slides/slide4.xml").decode("utf-8")
            assert "ppt/notesSlides/notesSlide4.xml" in archive.namelist()
        passed.append("generate builds validated 7-slide deck with manifest and evidence map")

        result_path = work / "result.json"
        write(result_path, result_for(v1, 7))
        checked = run(["check", "--deck", str(v1), "--plan", str(plan_path),
                       "--sources", str(sources_path), "--result", str(result_path),
                       "--baseline", str(v1)])
        assert checked["status"] == "checked"
        passed.append("valid delivery passes final gate")

        # empty inputs
        write(work / "empty-plan.json", {"case_id": "synthetic-edit-001", "slides": []})
        rejected = run(["generate", "--plan", str(work / "empty-plan.json"),
                        "--sources", str(sources_path), "--out", str(work / "e.pptx")], 1)
        assert any("no slides" in e for e in rejected["errors"]), rejected
        write(work / "empty-sources.json", {"sections": [], "figures": [], "tables": []})
        rejected = run(["generate", "--plan", str(plan_path),
                        "--sources", str(work / "empty-sources.json"),
                        "--out", str(work / "e2.pptx")], 1)
        assert any("source material is empty" in e for e in rejected["errors"]), rejected
        passed.append("empty plan and empty sources rejected")

        # valid guarded edit -> v2
        v1_hash = hashlib.sha256(v1.read_bytes()).hexdigest()
        ops = [{"op": "replace_text", "slide": 4, "old": "未包覆对照仅 78.1%",
                "new": "未包覆对照保持率 78.1%", "reason": "评审要求明确对照指标含义"}]
        summary, v2, log_path = edit(work, "v2", v1, sources_path, ops)
        assert summary["status"] == "edited" and summary["ops_applied"] == 1
        log = json.loads(log_path.read_text(encoding="utf-8"))
        assert log["ops"][0]["before"] == "未包覆对照仅 78.1%"
        assert log["input_sha256"] == v1_hash and log["locked_parts_unchanged"]
        assert hashlib.sha256(v1.read_bytes()).hexdigest() == v1_hash, "v1 must stay untouched"
        with zipfile.ZipFile(v2) as archive:
            assert "未包覆对照保持率 78.1%" in archive.read("ppt/slides/slide4.xml").decode("utf-8")
        passed.append("guarded edit writes v2 with before/after log; v1 preserved for rollback")

        # diff v1 -> v2
        diff_summary = run(["diff", "--a", str(v1), "--b", str(v2), "--out", str(work / "diff.json")])
        assert diff_summary["changed_slides"] == 1 and diff_summary["template_parts_changed"] == 0
        diff = json.loads((work / "diff.json").read_text(encoding="utf-8"))
        assert diff["slides"][3]["changes"][0]["shape"] == "Content"
        passed.append("per-slide diff isolates the single edited page")

        # rollback determinism: re-edit from v1 reproduces v2 byte-identically
        _, v2_again, _ = edit(work, "v2again", v1, sources_path, ops)
        assert v2.read_bytes() == v2_again.read_bytes()
        passed.append("rollback to v1 and re-edit reproduces v2 byte-identically")

        # old-text mismatch + atomic batch
        bad_ops = [ops[0], {"op": "replace_text", "slide": 4, "old": "不存在的句子",
                            "new": "任意文本", "reason": "测试"}]
        rejected, out_path, _ = edit(work, "atomic", v1, sources_path, bad_ops, 1)
        assert any("matches 0 paragraphs" in e for e in rejected["errors"]), rejected
        assert not out_path.exists(), "failed batch must not write output"
        passed.append("mismatched old text rejected; failed batch is atomic")

        # fabricated number in edit
        rejected, _, _ = edit(work, "fab", v1, sources_path,
                              [{"op": "replace_text", "slide": 4, "old": "未包覆对照仅 78.1%",
                                "new": "未包覆对照仅 80.0%", "reason": "取整"}], 1)
        assert any("numbers 80.0 not found in sources" in e for e in rejected["errors"]), rejected
        passed.append("edit fabricating/rounding numbers rejected")

        # locked template targets
        rejected, _, _ = edit(work, "locked", v1, sources_path,
                              [{"op": "replace_text", "target": "master", "slide": 1,
                                "old": "x", "new": "y", "reason": "改母版"}], 1)
        assert any("locked template element" in e for e in rejected["errors"]), rejected
        rejected, _, _ = edit(work, "locked2", v1, sources_path,
                              [{"op": "set_notes", "slide": "theme", "text": "x" * 20,
                                "reason": "改主题"}], 1)
        assert any("locked template element" in e for e in rejected["errors"]), rejected
        passed.append("edits aimed at master/layout/theme refused")

        # missing reason
        rejected, _, _ = edit(work, "noreason", v1, sources_path,
                              [{"op": "replace_text", "slide": 4, "old": "未包覆对照仅 78.1%",
                                "new": "未包覆对照保持率 78.1%"}], 1)
        assert any("record a reason" in e for e in rejected["errors"]), rejected
        passed.append("edit without reason rejected")

        # notes repeating bullets
        rejected, _, _ = edit(work, "repnotes", v1, sources_path,
                              [{"op": "set_notes", "slide": 4,
                                "text": "包覆样品 500 次循环保持率 92.3%\n未包覆对照仅 78.1%",
                                "reason": "复制"}], 1)
        assert any("notes repeat slide text" in e for e in rejected["errors"]), rejected
        passed.append("notes copying slide text rejected")

        # density violation via set_bullets
        rejected, _, _ = edit(work, "dense", v1, sources_path,
                              [{"op": "set_bullets", "slide": 4,
                                "bullets": ["要点"] * 6, "reason": "塞满"}], 1)
        assert any("bullets must be 1..5" in e for e in rejected["errors"]), rejected
        passed.append("bullet density cap enforced on edits")

        # tampered layout detected by check and diff
        tampered = work / "tampered.pptx"
        with zipfile.ZipFile(v2) as archive:
            entries = {n: archive.read(n) for n in archive.namelist()}
        entries["ppt/slideLayouts/slideLayout2.xml"] = entries["ppt/slideLayouts/slideLayout2.xml"].replace(
            b"Content", b"Hacked")
        pptxio.write_zip(tampered, entries)
        write(work / "tampered-result.json", result_for(tampered, 7))
        rejected = run(["check", "--deck", str(tampered), "--plan", str(plan_path),
                        "--sources", str(sources_path), "--result", str(work / "tampered-result.json"),
                        "--baseline", str(v1)], 1)
        assert any("locked template part changed" in e for e in rejected["errors"]), rejected
        diff_summary = run(["diff", "--a", str(v1), "--b", str(tampered), "--out", str(work / "diff2.json")])
        assert diff_summary["template_parts_changed"] >= 1
        passed.append("layout tampering caught by baseline check and diff")

        # lost page: shorter deck checked against full plan
        short_plan = copy.deepcopy(plan())
        short_plan["slides"] = [s for s in short_plan["slides"] if s["role"] != "conclusion"]
        write(work / "short-plan.json", short_plan)
        short_deck = work / "short.pptx"
        run(["generate", "--plan", str(work / "short-plan.json"), "--sources", str(sources_path),
             "--out", str(short_deck)])
        write(work / "short-result.json", result_for(short_deck, 6))
        rejected = run(["check", "--deck", str(short_deck), "--plan", str(plan_path),
                        "--sources", str(sources_path), "--result", str(work / "short-result.json")], 1)
        assert any("pages lost or added" in e for e in rejected["errors"]), rejected
        passed.append("lost page caught against the full plan")

        # fabricated number smuggled into deck XML bypassing edit
        smuggled = work / "smuggled.pptx"
        with zipfile.ZipFile(v1) as archive:
            entries = {n: archive.read(n) for n in archive.namelist()}
        entries["ppt/slides/slide4.xml"] = pptxio.replace_paragraph(
            entries["ppt/slides/slide4.xml"], "包覆样品 500 次循环保持率 92.3%",
            "包覆样品 500 次循环保持率 95.0%")
        pptxio.write_zip(smuggled, entries)
        write(work / "smuggled-result.json", result_for(smuggled, 7))
        rejected = run(["check", "--deck", str(smuggled), "--plan", str(plan_path),
                        "--sources", str(sources_path), "--result", str(work / "smuggled-result.json")], 1)
        assert any("number 95.0 not grounded" in e for e in rejected["errors"]), rejected
        passed.append("final gate re-grounds every visible number even if edit was bypassed")

        # partial delivery
        write(work / "partial.json", result_for(v1, 7, status="partial"))
        rejected = run(["check", "--deck", str(v1), "--plan", str(plan_path),
                        "--sources", str(sources_path), "--result", str(work / "partial.json")], 1)
        assert any("partial or unfinished" in e for e in rejected["errors"]), rejected
        passed.append("partial delivery blocked at final gate")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
