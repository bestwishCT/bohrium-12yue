#!/usr/bin/env python3
"""Synthetic positive/negative regression for export_artwork.py (stdlib only).

Local environment has no matplotlib, so end-to-end runs use the documented
scene-fallback backend; measurement/preflight honesty is additionally tested
against tampered files. The matplotlib backend is exercised on the platform.
"""
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/export_artwork.py"

SCENE = {"items": [
    {"type": "rect", "x": 0, "y": 0, "w": 85, "h": 60, "fill": "#ffffff"},
    {"type": "line", "x1": 10, "y1": 50, "x2": 75, "y2": 50, "width": 0.75, "color": "#000000"},
    {"type": "line", "x1": 10, "y1": 50, "x2": 10, "y2": 10, "width": 0.75, "color": "#000000"},
    {"type": "line", "x1": 10, "y1": 45, "x2": 70, "y2": 20, "width": 1.0, "color": "#1f77b4"},
    {"type": "text", "x": 12, "y": 8, "text": "Voltage (V)", "size": 8},
    {"type": "text", "x": 40, "y": 57, "text": "Cycle number", "size": 8},
]}


def load_module():
    spec = importlib.util.spec_from_file_location("export_artwork", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def requirements(**overrides):
    base = {"case_id": "synthetic-export-001", "file_name": "figure.tiff",
            "width_mm": 85, "height_mm": 60, "dpi": 300, "color_mode": "rgb",
            "compression": "deflate", "transparency": "flatten",
            "min_line_width_pt": 0.5, "max_file_size_kb": 5000}
    base.update(overrides)
    return base


def run(req, out_dir, expected=0, plot_src=None):
    out_dir.mkdir(parents=True, exist_ok=True)
    req_path = out_dir / "req.json"
    req_path.write_text(json.dumps(req), encoding="utf-8")
    plot_path = out_dir / "plot.py"
    if plot_src is None:
        plot_src = "SCENE = %r\ndef make_scene():\n    return SCENE\n" % SCENE
    plot_path.write_text(plot_src, encoding="utf-8")
    done = subprocess.run([sys.executable, str(SCRIPT), str(req_path), str(plot_path), str(out_dir)],
                          text=True, capture_output=True)
    if done.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s%s" % (expected, done.returncode, done.stdout, done.stderr))
    return json.loads(done.stdout)


def preflight(out_dir):
    return json.loads((out_dir / "preflight.json").read_text(encoding="utf-8"))


def check_by_name(report, name):
    return next(c for c in report["checks"] if c["name"] == name)


def main():
    passed = []
    module = load_module()
    with tempfile.TemporaryDirectory(prefix="reg-", dir=ROOT) as tmp:
        work = Path(tmp)

        out = work / "tiff"
        payload = run(requirements(), out)
        assert payload["all_pass"] and payload["backend"] == "scene-fallback"
        report = preflight(out)
        assert report["all_pass"] and report["file"] == "figure.tiff"
        info = module.read_tiff_info(out / "figure.tiff")
        assert info["width"] == round(85 * 300 / 25.4) and info["height"] == round(60 * 300 / 25.4)
        assert info["dpi"] == 300 and info["compression"] == "deflate" and info["color_mode"] == "rgb"
        assert check_by_name(report, "dpi")["measured"] == 300
        assert check_by_name(report, "physical_size_mm")["pass"]
        passed.append("TIFF export: real tags (size/dpi/compression/color) match preflight measured values")

        out_pdf = work / "pdf"
        run(requirements(file_name="figure.pdf", font_embed=False), out_pdf)
        report_pdf = preflight(out_pdf)
        assert report_pdf["all_pass"]
        measured = module.measure_pdf(out_pdf / "figure.pdf")
        assert abs(measured["width_mm"] - 85) < 0.01 and abs(measured["height_mm"] - 60) < 0.01
        assert "Helvetica" in measured["fonts"] and measured["min_line_width_pt"] == 0.75
        assert "Voltage \\(V\\)" in measured["raw_text"] and "Cycle number" in measured["raw_text"]
        passed.append("PDF export: MediaBox physical size, fonts, line widths and texts measured from file")

        out_eps = work / "eps"
        run(requirements(file_name="figure.eps"), out_eps)
        report_eps = preflight(out_eps)
        assert report_eps["all_pass"]
        eps_meas = module.measure_eps(out_eps / "figure.eps")
        assert abs(eps_meas["width_mm"] - 85) < 0.02 and eps_meas["has_text"]
        passed.append("EPS export: HiResBoundingBox and show-text verified")

        run(requirements(file_name="figure.pdf", font_embed=True), work / "embed")
        rep = preflight(work / "embed")
        assert not rep["all_pass"] and not check_by_name(rep, "font_embed")["pass"]
        assert check_by_name(rep, "font_embed")["measured"] is False
        passed.append("font embedding required but absent -> honest FAIL (no fake pass)")

        run(requirements(min_line_width_pt=1.5), work / "lw")
        rep = preflight(work / "lw")
        assert not check_by_name(rep, "min_line_width_pt")["pass"]
        assert check_by_name(rep, "min_line_width_pt")["measured"] == 0.75
        passed.append("line width below requirement detected from actual content")

        run(requirements(max_file_size_kb=1), work / "size")
        rep = preflight(work / "size")
        assert not rep["all_pass"] and not check_by_name(rep, "max_file_size_kb")["pass"]
        passed.append("file size limit enforced against real byte count")

        run(requirements(file_name="figure.pdf", transparency="preserve"), work / "trans")
        rep = preflight(work / "trans")
        assert not check_by_name(rep, "transparency")["pass"]
        run(requirements(file_name="figure.eps", transparency="preserve"), work / "trans_eps")
        assert not check_by_name(preflight(work / "trans_eps"), "transparency")["pass"]
        passed.append("transparency=preserve unsupported by fallback -> honest FAIL, not claimed")

        run(requirements(color_mode="grayscale", compression="none"), work / "gray")
        info = module.read_tiff_info(work / "gray" / "figure.tiff")
        assert info["color_mode"] == "grayscale" and info["compression"] == "none"
        assert preflight(work / "gray")["all_pass"]
        run(requirements(color_mode="cmyk"), work / "cmyk")
        info = module.read_tiff_info(work / "cmyk" / "figure.tiff")
        assert info["color_mode"] == "cmyk" and info["bits"] == 8
        assert preflight(work / "cmyk")["all_pass"]
        passed.append("grayscale/CMYK color modes and none compression written and measured correctly")

        payload = run(requirements(compression="lzw"), work / "lzw", expected=2)
        assert any("LZW" in e for e in payload["errors"])
        passed.append("LZW without Pillow rejected honestly instead of mislabeled compression")

        payload = run(requirements(), work / "nompl", expected=2,
                      plot_src="def make_figure():\n    return object()\n")
        assert any("matplotlib" in e for e in payload["errors"])
        assert not (work / "nompl" / "preflight.json").exists()
        passed.append("no usable backend -> honest failure, no fabricated preflight")

        payload = run(requirements(file_name="figure.png"), work / "badfmt", expected=2)
        assert any("file_name" in e for e in payload["errors"])
        payload = run(requirements(dpi=None), work / "baddpi", expected=2)
        assert any("dpi" in e for e in payload["errors"])
        passed.append("illegal requirements (format, missing dpi) rejected")

        # measurement honesty on a tampered file: dpi tag says 150, requirement 300
        tampered = work / "tampered.tif"
        module.write_tiff(tampered, b"\xff" * (4 * 4 * 3), 4, 4, 3, 2, 150, "none")
        measured = module.read_tiff_info(tampered)
        measured["format"] = "tiff"
        measured["width_mm"] = measured["width"] / measured["dpi"] * 25.4
        measured["height_mm"] = measured["height"] / measured["dpi"] * 25.4
        rep = module.build_preflight(requirements(), measured, {"texts": [], "inside_bounds": True}, "tiff", "")
        assert not check_by_name(rep, "dpi")["pass"] and check_by_name(rep, "dpi")["measured"] == 150
        assert not rep["all_pass"]
        passed.append("preflight reports the file's REAL dpi (150) against required 300 -> fail")

        # tampered PDF content: a label removed -> content_complete must fail
        pdf_path = work / "pdf" / "figure.pdf"
        original = pdf_path.read_bytes()
        pdf_path.write_bytes(original.replace(b"Voltage \\(V\\)", b"XXXXXXXXXXX"))
        measured = module.measure_pdf(pdf_path)
        measured["format"] = "pdf"
        rep = module.build_preflight(requirements(file_name="figure.pdf"), measured,
                                     {"texts": ["Voltage (V)", "Cycle number"], "inside_bounds": True, "min_line_width_pt": 0.75},
                                     "pdf", measured["raw_text"])
        cc = check_by_name(rep, "content_complete")
        assert not cc["pass"] and "Voltage (V)" in cc["measured"]["missing"]
        passed.append("missing label in actual file detected by content completeness check")

        out_scene_bad = work / "oob"
        bad_scene = {"items": SCENE["items"] + [{"type": "text", "x": 200, "y": 30, "text": "Outside", "size": 8}]}
        run(requirements(file_name="figure.pdf"), out_scene_bad,
            plot_src="SCENE = %r\ndef make_scene():\n    return SCENE\n" % bad_scene)
        rep = preflight(out_scene_bad)
        assert not check_by_name(rep, "content_complete")["pass"]
        passed.append("out-of-bounds content flagged (edge clipping protection)")

        first = hashlib.sha256((out / "figure.tiff").read_bytes()).hexdigest()
        run(requirements(), out)
        assert first == hashlib.sha256((out / "figure.tiff").read_bytes()).hexdigest()
        passed.append("repeat export byte-identical (deterministic)")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
