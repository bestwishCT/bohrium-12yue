#!/usr/bin/env python3
"""fix_figure.py <图稿包目录> <输出目录>

XRD dual-panel figure self-check and repair (S01).
Package: figure.svg, figure.png, data.json, tools/svg2png.py.
Python 3.9+ stdlib; deterministic; no network.

Principles:
- data.json is the only basis for every fix.
- Only annotation errors are repaired (peak labels, sample names, PDF card
  numbers, legend swatch colors). Curve geometry is NEVER modified; curve
  attribute strings are verified byte-identical before/after.
- Correct elements are not touched and not reported as issues.
- issues.json records element, before/after and the data basis for each fix.
- figure.png is regenerated from the FIXED svg via the package tool; if the
  tool cannot run, the failure is reported honestly (no stale copy).
"""
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SVG_NS = "http://www.w3.org/2000/svg"
PDF_RE = re.compile(r"PDF\s*#?\s*\d{2}-\d{3,4}", re.I)
HKL_RE = re.compile(r"^\(\d{3}\)$")
DEG_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*°$")
NUM_RE = re.compile(r"^\d+(?:\.\d+)?$")


def fail(message):
    print(json.dumps({"status": "error", "errors": [message]}, ensure_ascii=False))
    sys.exit(2)


def local(tag):
    return tag.split("}")[-1]


def text_content(node):
    return "".join(node.itertext()).strip()


def coords(node):
    try:
        return float(node.get("x", "0")), float(node.get("y", "0"))
    except ValueError:
        return 0.0, 0.0


def levenshtein(a, b):
    if a == b:
        return 0
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def norm_name(name):
    return re.sub(r"\s+", "", name.lower())


def load_package(package):
    svg_path = package / "figure.svg"
    data_path = package / "data.json"
    if not svg_path.is_file():
        fail("package missing figure.svg")
    if not data_path.is_file():
        fail("package missing data.json: no basis for any fix")
    try:
        data = json.loads(data_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        fail("data.json unreadable: %s" % exc)
    panels = data.get("panels")
    if not isinstance(panels, list) or not panels:
        fail("data.json has no panels: nothing to check against")
    for panel in panels:
        if not panel.get("samples"):
            fail("data.json panel %r has no samples" % panel.get("id"))
        for sample in panel["samples"]:
            for key in ("name", "color"):
                if not sample.get(key):
                    fail("data.json sample missing %s" % key)
    return svg_path, data


def curve_signature(root):
    sig = []
    for node in root.iter():
        if local(node.tag) in ("polyline", "path"):
            sig.append(node.get("points") or node.get("d") or "")
    return sig


def polyline_bbox(node):
    xs, ys = [], []
    for pair in (node.get("points") or "").split():
        try:
            x, y = map(float, pair.split(","))
            xs.append(x)
            ys.append(y)
        except ValueError:
            continue
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def assign_panels(root, panel_count):
    boxes = [polyline_bbox(n) for n in root.iter() if local(n.tag) == "polyline"]
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    ordered = sorted(boxes, key=lambda b: (b[0] + b[2]) / 2.0)
    groups = [[b] for b in ordered]
    while len(groups) > panel_count:
        gaps = [groups[i + 1][0][0] - groups[i][-1][2] for i in range(len(groups) - 1)]
        merge_at = gaps.index(max(gaps))
        groups[merge_at:merge_at + 2] = [groups[merge_at] + groups[merge_at + 1]]
    bounds = [(min(b[0] for b in g), max(b[2] for b in g), max(b[3] for b in g)) for g in groups]
    return bounds


def panel_of(x, bounds):
    if bounds is None:
        return 0
    for index, (lo, hi, _ymax) in enumerate(bounds):
        if lo - 40 <= x <= hi + 40:
            return index
    return min(range(len(bounds)), key=lambda i: min(abs(x - bounds[i][0]), abs(x - bounds[i][1])))


def calibrate(texts, bounds, panel_index):
    ticks = []
    lo, hi, ymax = bounds[panel_index] if bounds else (0.0, 1e9, 0.0)
    for node, content, x, y in texts:
        # x-axis ticks sit BELOW the panel curves and inside the panel x span;
        # y-axis (intensity) ticks sit left of the plot and are excluded
        if NUM_RE.match(content) and panel_of(x, bounds) == panel_index and y > ymax and lo - 5 <= x <= hi + 15:
            ticks.append((x, float(content)))
    if len(ticks) < 2:
        return None
    xs = [t[0] for t in ticks]
    vs = [t[1] for t in ticks]
    mean_x = sum(xs) / len(xs)
    mean_v = sum(vs) / len(vs)
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom == 0:
        return None
    slope = sum((x - mean_x) * (v - mean_v) for x, v in ticks) / denom
    intercept = mean_v - slope * mean_x
    return lambda px: slope * px + intercept


def color_of(node):
    for attr in ("stroke", "fill"):
        value = node.get(attr)
        if value and value.lower() not in ("none", "black", "#000000", "white", "#ffffff"):
            return value.lower()
    return None


def is_swatch(node):
    tag = local(node.tag)
    if tag == "line":
        try:
            length = abs(float(node.get("x2", 0)) - float(node.get("x1", 0)))
        except ValueError:
            return False
        return 0 < length <= 45 and color_of(node) is not None
    if tag == "rect":
        try:
            w, h = float(node.get("width", 0)), float(node.get("height", 0))
        except ValueError:
            return False
        return 0 < w <= 32 and 0 < h <= 14 and color_of(node) is not None
    return False


def swatch_center(node):
    if local(node.tag) == "line":
        return ((float(node.get("x1", 0)) + float(node.get("x2", 0))) / 2.0,
                (float(node.get("y1", 0)) + float(node.get("y2", 0))) / 2.0)
    return (float(node.get("x", 0)) + float(node.get("width", 0)) / 2.0,
            float(node.get("y", 0)) + float(node.get("height", 0)) / 2.0)


def nearest_swatch(swatches, x, y):
    best, best_d = None, 1e9
    for node in swatches:
        sx, sy = swatch_center(node)
        if sx < x and abs(sy - y) <= 9 and x - sx <= 80:
            d = (x - sx) ** 2 + (y - sy) ** 2
            if d < best_d:
                best, best_d = node, d
    return best


def set_color(node, color):
    changed = []
    for attr in ("stroke", "fill"):
        value = node.get(attr)
        if value and value.lower() not in ("none",):
            if value.lower() != color.lower():
                changed.append((attr, value))
                node.set(attr, color)
    return changed


def main():
    if len(sys.argv) != 3:
        fail("usage: fix_figure.py <package_dir> <output_dir>")
    package, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    svg_path, data = load_package(package)
    ET.register_namespace("", SVG_NS)
    tree = ET.parse(svg_path)
    root = tree.getroot()
    before_curves = curve_signature(root)
    panels = data["panels"]
    bounds = assign_panels(root, len(panels))
    texts = []
    for node in root.iter():
        if local(node.tag) == "text":
            content = text_content(node)
            x, y = coords(node)
            texts.append((node, content, x, y))
    swatches = [n for n in root.iter() if is_swatch(n)]
    issues, unmatched, warnings = [], [], []
    tolerance = float(data.get("peak_match_tolerance", 2.0))

    def record(node, kind, before, after, basis):
        issues.append({"element": node.get("id") or "%s@%.0f,%.0f" % (local(node.tag), coords(node)[0], coords(node)[1]),
                       "type": kind, "before": before, "after": after, "basis": basis})

    # 1) sample names (with legend-color evidence), then swatch colors
    name_nodes = {}
    known = {norm_name(s["name"]): (pi, si, s) for pi, p in enumerate(panels) for si, s in enumerate(p["samples"])}
    for node, content, x, y in texts:
        if PDF_RE.search(content) or HKL_RE.match(content) or DEG_RE.match(content) or NUM_RE.match(content):
            continue
        pi = panel_of(x, bounds)
        if pi >= len(panels):
            continue
        panel_samples = panels[pi]["samples"]
        exact = [s for s in panel_samples if s["name"] == content]
        if exact:
            name_nodes[node] = (pi, exact[0])
            swatch = nearest_swatch(swatches, x, y)
            if swatch is not None and color_of(swatch) != exact[0]["color"].lower():
                before = color_of(swatch)
                set_color(swatch, exact[0]["color"])
                record(swatch, "legend_color", before, exact[0]["color"],
                       "data.json panels[%d] sample %r color" % (pi, exact[0]["name"]))
            continue
        swatch = nearest_swatch(swatches, x, y)
        target = None
        if swatch is not None:
            scolor = color_of(swatch)
            matches = [s for s in panel_samples if s["color"].lower() == scolor]
            if len(matches) == 1:
                target = matches[0]
        if target is None:
            fuzzy = [(levenshtein(norm_name(content), norm_name(s["name"])), s) for s in panel_samples]
            fuzzy = [f for f in fuzzy if f[0] <= 2]
            if len(fuzzy) == 1:
                target = fuzzy[0][1]
        if target is not None:
            record(node, "sample_name", content, target["name"],
                   "data.json panels[%d] sample name (legend color/fuzzy evidence)" % pi)
            node.text = target["name"]
            name_nodes[node] = (pi, target)
            if swatch is not None and color_of(swatch) != target["color"].lower():
                before = color_of(swatch)
                set_color(swatch, target["color"])
                record(swatch, "legend_color", before, target["color"],
                       "data.json panels[%d] sample %r color" % (pi, target["name"]))
        elif norm_name(content) in known and known[norm_name(content)][0] != pi:
            unmatched.append({"element": node.get("id"), "text": content,
                              "reason": "known sample name in wrong panel but no legend-color evidence to resolve"})
        # unrelated prose (titles, axis names) is left untouched

    # 2) PDF card numbers, associated with nearest resolved sample-name text
    for node, content, x, y in texts:
        match = PDF_RE.search(content)
        if not match:
            continue
        best, best_d = None, 1e9
        for name_node, (pi, sample) in name_nodes.items():
            nx, ny = coords(name_node)
            if panel_of(nx, bounds) != panel_of(x, bounds):
                continue
            d = (nx - x) ** 2 + (ny - y) ** 2
            if d < best_d:
                best, best_d = (pi, sample), d
        if best is None:
            unmatched.append({"element": node.get("id"), "text": content, "reason": "no resolved sample name nearby"})
            continue
        pi, sample = best
        expected = sample.get("pdf_card")
        if expected and match.group(0).replace(" ", "").lower() != expected.replace(" ", "").lower():
            fixed = PDF_RE.sub(expected, content)
            record(node, "pdf_card", content, fixed, "data.json panels[%d] sample %r pdf_card" % (pi, sample["name"]))
            node.text = fixed

    # 3) peak labels via tick calibration
    fits = {pi: calibrate(texts, bounds, pi) for pi in range(len(panels))}
    for node, content, x, y in texts:
        hkl = HKL_RE.match(content)
        deg = DEG_RE.match(content)
        if not hkl and not deg:
            continue
        pi = panel_of(x, bounds)
        fit = fits.get(pi)
        if fit is None:
            unmatched.append({"element": node.get("id"), "text": content, "reason": "panel has <2 numeric axis ticks; cannot calibrate"})
            continue
        value = fit(x)
        candidates = [(abs(p["two_theta"] - value), s, p) for s in panels[pi]["samples"] for p in s.get("peaks", [])]
        candidates = [c for c in candidates if c[0] <= tolerance]
        if not candidates:
            unmatched.append({"element": node.get("id"), "text": content,
                              "reason": "no data peak within %.2f deg of label position (value %.2f); left unchanged" % (tolerance, value)})
            continue
        _, sample, peak = min(candidates, key=lambda c: c[0])
        if hkl:
            expected = peak.get("hkl")
            if expected and content != expected:
                record(node, "peak_label", content, expected,
                       "data.json panels[%d] %s peak %.2f° hkl" % (pi, sample["name"], peak["two_theta"]))
                node.text = expected
        else:
            label_value = float(deg.group(1))
            if abs(label_value - peak["two_theta"]) > 0.05:
                decimals = len(deg.group(1).split(".")[1]) if "." in deg.group(1) else 0
                fixed = ("%.*f°" % (decimals, peak["two_theta"]))
                record(node, "peak_label", content, fixed,
                       "data.json panels[%d] %s peak at %.2f°" % (pi, sample["name"], peak["two_theta"]))
                node.text = fixed

    after_curves = curve_signature(root)
    if before_curves != after_curves:
        fail("internal error: curve geometry changed; refusing to write output")
    if not before_curves:
        warnings.append("no polyline curves found in figure.svg; template may differ from the agreed dual-panel layout")

    out_dir.mkdir(parents=True, exist_ok=True)
    fixed_svg = out_dir / "figure.svg"
    tree.write(fixed_svg, encoding="utf-8", xml_declaration=True)

    # regenerate PNG from the FIXED svg using the package tool
    png_status, png_detail = "failed", "tools/svg2png.py not found"
    tool = package / "tools" / "svg2png.py"
    png_path = out_dir / "figure.png"
    if tool.is_file():
        png_detail = "tool invocation failed"
        for args in ([sys.executable, str(tool), str(fixed_svg), str(png_path)],
                     [sys.executable, str(tool), "--input", str(fixed_svg), "--output", str(png_path)]):
            done = subprocess.run(args, capture_output=True, text=True, timeout=120)
            if done.returncode == 0 and png_path.is_file():
                png_status, png_detail = "regenerated", " ".join(args[1:])
                break
            png_detail = (done.stderr or done.stdout or "non-zero exit").strip()[-300:]
    if png_status != "regenerated":
        warnings.append("figure.png NOT regenerated: %s; no stale bitmap is passed off as consistent" % png_detail)

    report = {
        "case_id": data.get("case_id", "unspecified"),
        "issues": issues,
        "unmatched": unmatched,
        "curves_unchanged": True,
        "curve_elements": len(before_curves),
        "texts_checked": len(texts),
        "warnings": warnings,
    }
    (out_dir / "issues.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = {
        "case_id": data.get("case_id", "unspecified"),
        "status": "complete" if png_status == "regenerated" else "partial",
        "issues_found": len(issues),
        "issues_fixed": len(issues),
        "unmatched": len(unmatched),
        "curves_unchanged": True,
        "png_status": png_status,
        "files": {"figure_svg": "figure.svg", "issues": "issues.json", "figure_png": "figure.png" if png_status == "regenerated" else None},
        "notes": "Every fix cites data.json; curve geometry verified unchanged; PNG regenerated from the fixed SVG or honestly reported failed.",
    }
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "issues_fixed": len(issues), "unmatched": len(unmatched),
                      "png_status": png_status}, ensure_ascii=False))


if __name__ == "__main__":
    main()
