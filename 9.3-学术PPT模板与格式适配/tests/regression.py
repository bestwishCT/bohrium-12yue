#!/usr/bin/env python3
"""Synthetic regression for 9.3 学术PPT模板与格式适配.

Builds a real master/layout/theme template and an old-template starting deck
in a temporary directory, then verifies: full-deck adaptation with auditable
inheritance, locked-element protection, readable font ladder, aspect-preserving
figure fit, and rejection of empty input, partial coverage, overflow,
fabricated numbers, master tampering, old-layout残留 and stretched pictures.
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
SCRIPT = ROOT.parent / "submission/scripts/templatefit.py"
sys.path.insert(0, str(SCRIPT.parent))
import pptxio  # noqa: E402

TEMPLATE_SPEC = {
    "name": "UnitSeminar", "width": 12192000, "height": 6858000,
    "theme": {"name": "UnitSeminar", "latin": "Calibri", "ea": "SimSun", "accent1": "1F4E79"},
    "layouts": [
        {"name": "Title", "placeholders": [
            {"type": "title", "x": 838200, "y": 2200000, "cx": 10515600, "cy": 1600000, "sz": 3200}]},
        {"name": "Content", "placeholders": [
            {"type": "title", "x": 457200, "y": 274638, "cx": 11277600, "cy": 900000, "sz": 2800},
            {"type": "body", "idx": 1, "x": 457200, "y": 1350000, "cx": 11277600, "cy": 4600000, "sz": 1800}]},
    ],
    "master_shapes": [
        {"name": "Footer", "text": "某某单位 学术汇报模板 · 统一版式", "x": 457200, "y": 6450000,
         "cx": 8000000, "cy": 300000, "sz": 1000, "color": "808080"},
        {"name": "Logo", "text": "UNIT", "x": 10800000, "y": 6450000,
         "cx": 900000, "cy": 300000, "sz": 1000, "color": "1F4E79"}],
}
SOURCES = {
    "sections": [
        {"id": "s1", "heading": "结果",
         "text": "改性样品循环 500 次后容量保持率为 92.3%，对照组为 78.1%。"},
        {"id": "s2", "heading": "方法", "text": "采用固相法合成基体并进行表面包覆。"},
        {"id": "s3", "heading": "限制", "text": "仅评估扣式电池体系，高温性能尚未验证。"},
    ],
    "figures": [{"id": "fig2", "kind": "data", "caption": "图2 循环保持率曲线。"}],
    "tables": [],
}
ROLES = ["title", "question", "method", "results", "limitations"]


def spec(fig_media):
    return {"case_id": "synthetic-fit-001",
            "layout_map": {"title": "Title", "default": "Content"},
            "font_ladder": [2800, 2400, 2000, 1800, 1600, 1400], "min_font": 1400,
            "content": [
        {"slide": 1, "title": "高镍正极表面包覆改性研究", "bullets": [], "notes": ""},
        {"slide": 2, "title": "循环容量衰减亟待解决",
         "bullets": ["容量衰减限制高镍正极应用"], "notes": "开场讲问题背景，再引出包覆思路。"},
        {"slide": 3, "title": "固相合成与表面包覆路线",
         "bullets": ["固相法合成基体", "表面包覆改性"], "notes": "强调工艺路线，过渡到结果页。"},
        {"slide": 4, "title": "500 次循环后保持率 92.3%",
         "bullets": ["改性样品保持率 92.3%", "对照组仅 78.1%"],
         "notes": "先给结论再展开曲线；对照差异是强调点。",
         "figure": {"media": str(fig_media), "x": 6500000, "y": 1600000,
                    "cx": 5000000, "cy": 3500000}},
        {"slide": 5, "title": "仅验证扣式电池体系",
         "bullets": ["高温性能尚未验证"], "notes": "主动交代边界，引出结论与展望。"},
    ]}


def old_deck_model():
    old_template = {
        "width": 12192000, "height": 6858000,
        "theme": {"name": "OldDefault", "latin": "Arial", "ea": "SimHei", "accent1": "8B0000"},
        "layouts": [
            {"name": "OldTitle", "placeholders": [
                {"type": "title", "x": 500000, "y": 2500000, "cx": 11000000, "cy": 1500000, "sz": 3000}]},
            {"name": "OldContent", "placeholders": [
                {"type": "title", "x": 500000, "y": 300000, "cx": 11000000, "cy": 800000, "sz": 2600},
                {"type": "body", "idx": 1, "x": 500000, "y": 1200000, "cx": 11000000, "cy": 5000000, "sz": 2000}]},
        ],
        "master_shapes": [],
        "slides": [],
    }
    for i, role in enumerate(ROLES):
        shapes = [{"name": "Title", "ph": "title", "paragraphs": ["旧标题 %d" % (i + 1)]},
                  {"name": "Content", "ph": "body", "idx": 1, "paragraphs": ["旧段落整段粘贴"]}]
        if role == "results":
            shapes.append({"name": "Footer", "paragraphs": ["旧模板页脚（锁定元素覆盖）"],
                           "sz": 1000, "x": 500000, "y": 6450000, "cx": 8000000, "cy": 300000})
        old_template["slides"].append({"layout": 0 if role == "title" else 1,
                                       "role": role, "shapes": shapes,
                                       "notes": "旧备注占位说明文字" if role != "title" else ""})
    return old_template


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


def result_for(deck, report, count, status="complete"):
    return {"case_id": "synthetic-fit-001", "status": status,
            "deck_pptx": str(deck), "fit_report": str(report), "slide_count": count,
            "render": {"status": "unavailable", "tool": "none"},
            "uncertainty": ["合成验证未执行真实渲染导出"],
            "change_log": ["synthetic regression run"]}


def fit(work, name, deck, template, spec_path, sources_path, expected=0):
    out = work / (name + ".pptx")
    report = work / (name + ".report.json")
    summary = run(["fit", "--deck", str(deck), "--template", str(template),
                   "--spec", str(spec_path), "--out", str(out),
                   "--report", str(report), "--sources", str(sources_path)], expected)
    return summary, out, report


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        template_spec_path = work / "template.json"
        write(template_spec_path, TEMPLATE_SPEC)
        template = work / "template.pptx"
        built = run(["maketemplate", "--spec", str(template_spec_path), "--out", str(template)])
        assert built["status"] == "template_built" and built["locked_shapes"] == ["Footer", "Logo"]
        inspected = run(["inspect", "--template", str(template), "--out", str(work / "inspect.json")])
        assert inspected["layout_count"] == 2 and inspected["locked_names"] == ["Footer", "Logo"]
        report = json.loads((work / "inspect.json").read_text(encoding="utf-8"))
        assert report["theme"]["accent1"] == "1F4E79"
        passed.append("maketemplate + inspect expose layouts, theme and locked master shapes")

        start = work / "start.pptx"
        pptxio.build_pptx(start, old_deck_model())
        fig = work / "fig2.png"
        fig.write_bytes(pptxio.png_bytes(400, 300))
        sources_path = work / "sources.json"
        write(sources_path, SOURCES)
        spec_path = work / "spec.json"
        write(spec_path, spec(fig))
        summary, out, fit_report = fit(work, "fitted", start, template, spec_path, sources_path)
        assert summary["status"] == "fitted" and summary["slide_count"] == 5
        assert summary["locked_overrides_removed"] == 1
        with zipfile.ZipFile(out) as archive, zipfile.ZipFile(template) as tarchive:
            for name in archive.namelist():
                if name.startswith(("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")):
                    assert archive.read(name) == tarchive.read(name), name
            slide4 = archive.read("ppt/slides/slide4.xml").decode("utf-8")
            assert "<p:pic>" in slide4 and "92.3" in slide4
            assert "Footer" not in archive.read("ppt/slides/slide4.xml").decode("utf-8")
        freport = json.loads(fit_report.read_text(encoding="utf-8"))
        assert freport["slides"][3]["figure"]["aspect_error"] < 0.01
        assert freport["locked_overrides_removed"][0]["shape"] == "Footer"
        passed.append("fit adapts all 5 slides with verbatim template inheritance and aspect-fit figure")

        result_path = work / "result.json"
        write(result_path, result_for(out, fit_report, 5))
        checked = run(["check", "--pptx", str(out), "--template", str(template),
                       "--spec", str(spec_path), "--result", str(result_path),
                       "--sources", str(sources_path)])
        assert checked["status"] == "checked"
        passed.append("adapted deck passes full audit and result gate")

        # empty inputs
        empty_spec = dict(spec(fig), content=[])
        write(work / "empty-spec.json", empty_spec)
        rejected, _, _ = fit(work, "empty", start, template, work / "empty-spec.json", sources_path, 1)
        assert any("content is empty" in e for e in rejected["errors"]), rejected
        empty_start = work / "empty-start.pptx"
        model = old_deck_model()
        model["slides"] = []
        pptxio.build_pptx(empty_start, model)
        rejected, _, _ = fit(work, "empty2", empty_start, template, spec_path, sources_path, 1)
        assert any("no slides" in e for e in rejected["errors"]), rejected
        passed.append("empty spec and empty starting deck rejected")

        # partial coverage: only first three pages adapted
        partial_spec = spec(fig)
        partial_spec["content"] = partial_spec["content"][:3]
        write(work / "partial-spec.json", partial_spec)
        rejected, _, _ = fit(work, "partial", start, template, work / "partial-spec.json", sources_path, 1)
        assert any("not covered by spec" in e for e in rejected["errors"]), rejected
        passed.append("cover-and-first-three-pages-only adaptation rejected")

        # locked overrides requested
        locked_spec = spec(fig)
        locked_spec["locked_overrides"] = [{"slide": 2, "shape": "Footer", "text": "新页脚"}]
        write(work / "locked-spec.json", locked_spec)
        rejected, _, _ = fit(work, "locked", start, template, work / "locked-spec.json", sources_path, 1)
        assert any("locked template elements cannot be modified" in e for e in rejected["errors"]), rejected
        passed.append("requests to modify locked elements refused")

        # overflow: compact template body cannot hold 5x90 CJK chars even at 14pt
        compact = copy.deepcopy(TEMPLATE_SPEC)
        compact["layouts"][1]["placeholders"][1]["cy"] = 1800000
        write(work / "compact.json", compact)
        compact_template = work / "compact.pptx"
        run(["maketemplate", "--spec", str(work / "compact.json"), "--out", str(compact_template)])
        over_spec = spec(fig)
        over_spec["content"][1]["bullets"] = ["循" * 90] * 5
        write(work / "over-spec.json", over_spec)
        rejected, _, _ = fit(work, "over", start, compact_template, work / "over-spec.json", sources_path, 1)
        assert any("min readable font" in e for e in rejected["errors"]), rejected
        passed.append("overflow refused instead of shrinking below readable size")

        # font ladder: dense page drops to a smaller readable size
        dense_spec = spec(fig)
        dense_spec["content"][1]["bullets"] = ["循" * 90] * 5
        write(work / "dense-spec.json", dense_spec)
        _, dense_out, dense_report = fit(work, "dense", start, template, work / "dense-spec.json", sources_path)
        dreport = json.loads(dense_report.read_text(encoding="utf-8"))
        assert dreport["slides"][1]["body_font_sz"] == 1800, dreport["slides"][1]
        write(work / "dense-result.json", result_for(dense_out, dense_report, 5))
        run(["check", "--pptx", str(dense_out), "--template", str(template),
             "--spec", str(work / "dense-spec.json"), "--result", str(work / "dense-result.json"),
             "--sources", str(sources_path)])
        passed.append("font ladder picks smaller readable size and passes audit")

        # fabricated numbers vs sources
        fab_spec = spec(fig)
        fab_spec["content"][3]["bullets"][0] = "改性样品保持率 95.0%"
        write(work / "fab-spec.json", fab_spec)
        rejected, _, _ = fit(work, "fab", start, template, work / "fab-spec.json", sources_path, 1)
        assert any("number 95.0 not grounded" in e for e in rejected["errors"]), rejected
        passed.append("fabricated numbers rejected against sources")

        # missing notes
        nonotes_spec = spec(fig)
        nonotes_spec["content"][4]["notes"] = ""
        write(work / "nonotes-spec.json", nonotes_spec)
        rejected, _, _ = fit(work, "nonotes", start, template, work / "nonotes-spec.json", sources_path, 1)
        assert any("speaker notes missing" in e for e in rejected["errors"]), rejected
        passed.append("missing speaker notes rejected")

        # master/theme tampering in the delivered file
        tampered = work / "tampered.pptx"
        with zipfile.ZipFile(out) as archive:
            entries = {n: archive.read(n) for n in archive.namelist()}
        entries["ppt/theme/theme1.xml"] = entries["ppt/theme/theme1.xml"].replace(b"1F4E79", b"FF0000")
        pptxio.write_zip(tampered, entries)
        write(work / "tampered-result.json", result_for(tampered, fit_report, 5))
        rejected = run(["check", "--pptx", str(tampered), "--template", str(template),
                        "--spec", str(spec_path), "--result", str(work / "tampered-result.json")], 1)
        assert any("template part modified" in e for e in rejected["errors"]), rejected
        passed.append("theme/master tampering caught by byte-level inheritance audit")

        # old template残留: last page rebound to a foreign layout
        residual = work / "residual.pptx"
        with zipfile.ZipFile(out) as archive:
            entries = {n: archive.read(n) for n in archive.namelist()}
        with zipfile.ZipFile(start) as archive:
            entries["ppt/slideLayouts/slideLayoutOld.xml"] = archive.read("ppt/slideLayouts/slideLayout2.xml")
        entries["ppt/slides/_rels/slide5.xml.rels"] = entries["ppt/slides/_rels/slide5.xml.rels"].replace(
            b"slideLayout2.xml", b"slideLayoutOld.xml")
        pptxio.write_zip(residual, entries)
        write(work / "residual-result.json", result_for(residual, fit_report, 5))
        rejected = run(["check", "--pptx", str(residual), "--template", str(template),
                        "--spec", str(spec_path), "--result", str(work / "residual-result.json")], 1)
        assert any("not bound to a template layout" in e for e in rejected["errors"]), rejected
        assert any("foreign template part injected" in e for e in rejected["errors"]), rejected
        passed.append("old-template residual on later pages caught")

        # stretched picture
        stretched = work / "stretched.pptx"
        with zipfile.ZipFile(out) as archive:
            entries = {n: archive.read(n) for n in archive.namelist()}
        entries["ppt/slides/slide4.xml"] = entries["ppt/slides/slide4.xml"].replace(
            b'<a:ext cx="4666666"', b'<a:ext cx="5000000"', 1)
        pptxio.write_zip(stretched, entries)
        write(work / "stretched-result.json", result_for(stretched, fit_report, 5))
        rejected = run(["check", "--pptx", str(stretched), "--template", str(template),
                        "--spec", str(spec_path), "--result", str(work / "stretched-result.json")], 1)
        assert any("picture stretched" in e or "picture exceeds" in e for e in rejected["errors"]), rejected
        passed.append("stretched figure caught by aspect audit")

        # locked element override injected into a slide
        override = work / "override.pptx"
        with zipfile.ZipFile(out) as archive:
            entries = {n: archive.read(n) for n in archive.namelist()}
        footer_sp = pptxio._sp_xml(9, "Footer", None, 0, 457200, 6450000, 8000000, 300000,
                                   ["被改写的页脚"], 1000)
        entries["ppt/slides/slide2.xml"] = entries["ppt/slides/slide2.xml"].replace(
            b"</p:spTree>", footer_sp.encode("utf-8") + b"</p:spTree>")
        pptxio.write_zip(override, entries)
        write(work / "override-result.json", result_for(override, fit_report, 5))
        rejected = run(["check", "--pptx", str(override), "--template", str(template),
                        "--spec", str(spec_path), "--result", str(work / "override-result.json")], 1)
        assert any("locked element Footer overridden" in e for e in rejected["errors"]), rejected
        passed.append("locked footer override on a slide caught")

        # partial delivery
        write(work / "partial-result.json", result_for(out, fit_report, 5, status="partial"))
        rejected = run(["check", "--pptx", str(out), "--template", str(template),
                        "--spec", str(spec_path), "--result", str(work / "partial-result.json")], 1)
        assert any("partial or unfinished" in e for e in rejected["errors"]), rejected
        passed.append("partial delivery blocked at final gate")

        # determinism
        first = hashlib.sha256(out.read_bytes()).hexdigest()
        fit(work, "fitted", start, template, spec_path, sources_path)
        assert first == hashlib.sha256(out.read_bytes()).hexdigest()
        passed.append("repeated fit is byte-identical")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
