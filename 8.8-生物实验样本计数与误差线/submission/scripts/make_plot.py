#!/usr/bin/env python3
"""make_plot.py <raw.csv> <design.json> <输出目录>

Biological sample counting, aggregation and error-bar plotting (S04).
Python 3.9+ stdlib only; deterministic; no network.
Outputs: figure.svg, figure.png (600 dpi), caption.txt, result.json.

Statistical rules (all driven by design.json, see references/design-schema.md):
- Technical replicates aggregate to the individual level FIRST (mean/median in
  the working scale); n counts independent individuals, never replicate rows.
- scale=log10: work on log10(raw) (all raw values must be > 0), aggregate and
  compute statistics there, display back-transformed original units.
- Paired design: an individual missing any condition is excluded entirely.
- Linear center = arithmetic mean; log center = geometric mean.
- Error bars: sample SD (ddof=1) or SEM = SD/sqrt(n), in the working scale.
"""
import csv
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import miniraster  # noqa: E402

MISSING = {"", "na", "n/a", "nan", "null", "none", "-"}


def fail(message):
    print(json.dumps({"status": "error", "errors": [message]}, ensure_ascii=False))
    sys.exit(2)


def load_design(path):
    design = json.loads(Path(path).read_text(encoding="utf-8"))
    errors = []
    for key in ("group_column", "individual_column", "value_column"):
        if not isinstance(design.get(key), str) or not design[key]:
            errors.append("design.%s must be a non-empty column name" % key)
    if not isinstance(design.get("groups"), list) or len(design["groups"]) < 1:
        errors.append("design.groups must be a non-empty list")
    if design.get("scale", "linear") not in ("linear", "log10"):
        errors.append("design.scale must be linear or log10")
    if design.get("error_bar") not in ("sd", "sem"):
        errors.append("design.error_bar must be sd or sem")
    if design.get("aggregation", "mean") not in ("mean", "median"):
        errors.append("design.aggregation must be mean or median")
    if not isinstance(design.get("paired", False), bool):
        errors.append("design.paired must be boolean")
    if errors:
        fail("; ".join(errors))
    return design


def read_rows(csv_path, design):
    with open(csv_path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
    if not rows:
        fail("raw.csv contains no data rows")
    needed = [design["group_column"], design["individual_column"], design["value_column"]]
    for column in needed:
        if column not in (reader.fieldnames or []):
            fail("column %r not found in raw.csv header %r" % (column, reader.fieldnames))
    return rows


def aggregate(rows, design):
    scale = design.get("scale", "linear")
    method = design.get("aggregation", "mean")
    groups = design["groups"]
    buckets = {}
    warnings = []
    replicate_count = 0
    for row in rows:
        group = (row.get(design["group_column"]) or "").strip()
        individual = (row.get(design["individual_column"]) or "").strip()
        raw_text = (row.get(design["value_column"]) or "").strip()
        if group not in groups:
            warnings.append("row with group %r outside design.groups skipped" % group)
            continue
        if not individual:
            warnings.append("row without individual id skipped")
            continue
        if raw_text.lower() in MISSING:
            warnings.append("missing measurement for %s/%s skipped (not imputed)" % (group, individual))
            continue
        try:
            value = float(raw_text)
        except ValueError:
            warnings.append("unreadable value %r for %s/%s skipped" % (raw_text, group, individual))
            continue
        if scale == "log10":
            if value <= 0 or math.isnan(value):
                fail("log10 scale requires every raw value > 0; got %r for %s/%s (no clamping or fabrication)"
                     % (value, group, individual))
            working = math.log10(value)
        else:
            if math.isnan(value):
                fail("NaN measurement for %s/%s" % (group, individual))
            working = value
        buckets.setdefault((group, individual), []).append(working)
        replicate_count += 1
    aggregated = {}
    for (group, individual), values in sorted(buckets.items()):
        if method == "mean":
            center = sum(values) / len(values)
        else:
            ordered = sorted(values)
            mid = len(ordered) // 2
            center = ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2.0
        aggregated.setdefault(group, {})[individual] = center
    return aggregated, warnings, replicate_count


def apply_pairing(aggregated, design):
    excluded = []
    if design.get("paired", False):
        groups = design["groups"]
        everyone = set()
        for group in groups:
            everyone |= set(aggregated.get(group, {}))
        complete = [ind for ind in sorted(everyone)
                    if all(ind in aggregated.get(group, {}) for group in groups)]
        excluded = sorted(everyone - set(complete))
        aggregated = {group: {ind: aggregated.get(group, {})[ind] for ind in complete}
                      for group in groups}
    return aggregated, excluded


def sample_sd(values):
    n = len(values)
    if n < 2:
        return None
    mean = sum(values) / n
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))


def compute_stats(aggregated, design):
    scale = design.get("scale", "linear")
    back = (lambda v: 10.0 ** v) if scale == "log10" else (lambda v: v)
    stats = {}
    for group in design["groups"]:
        individuals = sorted(aggregated.get(group, {}))
        values = [aggregated[group][ind] for ind in individuals]
        n = len(values)
        if n == 0:
            fail("group %r has no valid independent samples after aggregation/pairing" % group)
        mean = sum(values) / n
        sd = sample_sd(values)
        err = None if sd is None else (sd if design["error_bar"] == "sd" else sd / math.sqrt(n))
        stats[group] = {
            "n": n,
            "individuals": individuals,
            "values_display": [round(back(v), 6) for v in values],
            "center_display": round(back(mean), 6),
            "center_working": round(mean, 6),
            "error_working": None if err is None else round(err, 6),
            "error_lo_display": None if err is None else round(back(mean - err), 6),
            "error_hi_display": None if err is None else round(back(mean + err), 6),
        }
    return stats


def build_caption(stats, design, excluded, replicate_count):
    scale = design.get("scale", "linear")
    method = design.get("aggregation", "mean")
    parts = []
    ns = ", ".join("%s n = %d" % (g, stats[g]["n"]) for g in design["groups"])
    parts.append("Individual-level data with %s (%s)." % (ns, "paired design" if design.get("paired") else "unpaired design"))
    parts.append("Each dot is one independent biological sample; %d technical measurement rows were aggregated to the individual level by %s before any statistics, so technical replicates are not counted as samples." % (replicate_count, method))
    if design.get("paired"):
        parts.append("Individuals missing any condition were excluded entirely (%d excluded); lines connect the same individual across conditions." % len(excluded))
    if scale == "log10":
        parts.append("All values were log10-transformed before aggregation and statistics; centers are geometric means and results are displayed back-transformed in original units on a log10 axis.")
    else:
        parts.append("Statistics use the linear scale; centers are arithmetic means.")
    label = "SD" if design["error_bar"] == "sd" else "SEM"
    if any(stats[g]["error_working"] is None for g in design["groups"]):
        parts.append("Error bars show %s where n >= 2; groups with n < 2 have no error bar." % label)
    else:
        extra = " on the log10 scale, back-transformed to asymmetric bounds in original units" if scale == "log10" else ""
        parts.append("Error bars show %s (sample SD with ddof=1%s)." % (label, extra) if design["error_bar"] == "sd"
                     else "Error bars show SEM = SD/sqrt(n)%s." % extra)
    parts.append("No significance tests are reported; all rules follow design.json.")
    return " ".join(parts) + "\n"


def build_scene(stats, design):
    width = float(design.get("figure_width_mm", 90))
    height = width * 0.78
    left, right, top, bottom = 17.0, 4.0, 6.0, 15.0
    plot_w, plot_h = width - left - right, height - top - bottom
    scale = design.get("scale", "linear")
    groups = design["groups"]
    lows, highs = [], []
    for group in groups:
        s = stats[group]
        lows.extend(s["values_display"] and [s["center_working"]] or [])
        lows.append(s["center_working"])
        highs.append(s["center_working"])
        for v in s["values_display"]:
            w = math.log10(v) if scale == "log10" else v
            lows.append(w)
            highs.append(w)
        if s["error_working"] is not None:
            lows.append(s["center_working"] - s["error_working"])
            highs.append(s["center_working"] + s["error_working"])
    ymin, ymax = min(lows), max(highs)
    pad = (ymax - ymin) * 0.10 or 0.5
    ymin -= pad
    ymax += pad

    def y_of(working):
        return top + plot_h - (working - ymin) / (ymax - ymin) * plot_h

    def x_of(index):
        return left + plot_w * (index + 0.5) / len(groups)

    colors = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#8c564b", "#e377c2"]
    scene = [{"type": "rect", "x": 0, "y": 0, "w": width, "h": height, "fill": "#ffffff"}]
    scene.append({"type": "line", "x1": left, "y1": top, "x2": left, "y2": top + plot_h, "color": "#000000", "width": 0.3})
    scene.append({"type": "line", "x1": left, "y1": top + plot_h, "x2": left + plot_w, "y2": top + plot_h, "color": "#000000", "width": 0.3})
    for tick in range(5):
        working = ymin + (ymax - ymin) * tick / 4.0
        display = 10.0 ** working if scale == "log10" else working
        y = y_of(working)
        scene.append({"type": "line", "x1": left - 1.2, "y1": y, "x2": left, "y2": y, "color": "#000000", "width": 0.25})
        scene.append({"type": "text", "x": left - 1.8, "y": y + 1.0, "text": "%.4g" % display, "size": 7, "anchor": "end"})
    scene.append({"type": "text", "x": 3.5, "y": top + plot_h / 2, "text": design.get("ylabel", "Value"),
                  "size": 8, "anchor": "middle", "rotate": -90})
    if design.get("paired"):
        for ind in stats[groups[0]]["individuals"]:
            for gi in range(len(groups) - 1):
                v1 = stats[groups[gi]]["values_display"][stats[groups[gi]]["individuals"].index(ind)]
                v2 = stats[groups[gi + 1]]["values_display"][stats[groups[gi + 1]]["individuals"].index(ind)]
                w1 = math.log10(v1) if scale == "log10" else v1
                w2 = math.log10(v2) if scale == "log10" else v2
                scene.append({"type": "line", "x1": x_of(gi), "y1": y_of(w1), "x2": x_of(gi + 1), "y2": y_of(w2),
                              "color": "#bbbbbb", "width": 0.25, "role": "pair", "individual": ind})
    for gi, group in enumerate(groups):
        s = stats[group]
        color = colors[gi % len(colors)]
        cx = x_of(gi)
        if s["error_working"] is not None:
            ylo = y_of(s["center_working"] - s["error_working"])
            yhi = y_of(s["center_working"] + s["error_working"])
            scene.append({"type": "line", "x1": cx, "y1": ylo, "x2": cx, "y2": yhi, "color": "#000000", "width": 0.35,
                          "role": "errorbar", "group": group,
                          "lo": s["error_lo_display"], "hi": s["error_hi_display"]})
            for yy in (ylo, yhi):
                scene.append({"type": "line", "x1": cx - 1.2, "y1": yy, "x2": cx + 1.2, "y2": yy, "color": "#000000", "width": 0.3})
        scene.append({"type": "line", "x1": cx - 3.5, "y1": y_of(s["center_working"]), "x2": cx + 3.5, "y2": y_of(s["center_working"]),
                      "color": "#000000", "width": 0.5, "role": "mean", "group": group, "value": s["center_display"]})
        for k, (ind, value) in enumerate(zip(s["individuals"], s["values_display"])):
            working = math.log10(value) if scale == "log10" else value
            jitter = ((k % 5) - 2) * 0.9
            scene.append({"type": "circle", "cx": cx + jitter, "cy": y_of(working), "r": 0.9,
                          "fill": color, "stroke": "#000000", "role": "point",
                          "group": group, "individual": ind, "value": value})
        scene.append({"type": "text", "x": cx, "y": top + plot_h + 4.5, "text": group, "size": 8, "anchor": "middle"})
        scene.append({"type": "text", "x": cx, "y": top + plot_h + 8.5, "text": "n = %d" % s["n"], "size": 7, "anchor": "middle"})
    return scene, width, height


def esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_svg(scene, width, height):
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<svg xmlns="http://www.w3.org/2000/svg" width="%.2fmm" height="%.2fmm" viewBox="0 0 %.2f %.2f" font-family="Arial, Helvetica, sans-serif">' % (width, height, width, height)]
    for item in scene:
        attrs = ""
        if item.get("role"):
            attrs += ' data-role="%s"' % item["role"]
            for key in ("group", "individual", "value", "lo", "hi"):
                if key in item:
                    attrs += ' data-%s="%s"' % (key, item[key])
        if item["type"] == "rect":
            parts.append('<rect x="%.3f" y="%.3f" width="%.3f" height="%.3f" fill="%s"%s/>' % (item["x"], item["y"], item["w"], item["h"], item["fill"], attrs))
        elif item["type"] == "line":
            parts.append('<line x1="%.3f" y1="%.3f" x2="%.3f" y2="%.3f" stroke="%s" stroke-width="%.3f"%s/>' % (item["x1"], item["y1"], item["x2"], item["y2"], item["color"], item["width"], attrs))
        elif item["type"] == "circle":
            parts.append('<circle cx="%.3f" cy="%.3f" r="%.3f" fill="%s" stroke="%s" stroke-width="0.2"%s/>' % (item["cx"], item["cy"], item["r"], item["fill"], item["stroke"], attrs))
        elif item["type"] == "text":
            transform = ' transform="rotate(%d %.3f %.3f)"' % (item["rotate"], item["x"], item["y"]) if item.get("rotate") else ""
            parts.append('<text x="%.3f" y="%.3f" font-size="%.2f" text-anchor="%s"%s%s>%s</text>' % (item["x"], item["y"], item["size"] * 25.4 / 72.0 * 1.0, item.get("anchor", "start"), transform, attrs, esc(item["text"])))
    parts.append('</svg>')
    return "\n".join(parts) + "\n"


def render_png(scene, width, height, path, dpi=600):
    scale = dpi / 25.4
    canvas = miniraster.Canvas(round(width * scale), round(height * scale))
    for item in scene:
        color = miniraster.hex_color(item.get("color", item.get("fill", "#000000")))
        if item["type"] == "rect":
            canvas.fill_rect(item["x"] * scale, item["y"] * scale, item["w"] * scale, item["h"] * scale, miniraster.hex_color(item["fill"]))
        elif item["type"] == "line":
            canvas.draw_line(item["x1"] * scale, item["y1"] * scale, item["x2"] * scale, item["y2"] * scale, color, max(1.0, item["width"] * scale))
        elif item["type"] == "circle":
            canvas.draw_circle(item["cx"] * scale, item["cy"] * scale, item["r"] * scale, miniraster.hex_color(item["fill"]))
        elif item["type"] == "text":
            size_px = item["size"] / 72.0 * dpi
            canvas.draw_text(item["x"] * scale, (item["y"] + 0.8) * scale, str(item["text"]), size_px, (0, 0, 0), item.get("anchor", "start"))
    miniraster.save_png(path, canvas, dpi=dpi)


def main():
    if len(sys.argv) != 4:
        fail("usage: make_plot.py <raw.csv> <design.json> <output_dir>")
    csv_path, design_path, out_dir = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    design = load_design(design_path)
    rows = read_rows(csv_path, design)
    aggregated, warnings, replicate_count = aggregate(rows, design)
    aggregated, excluded = apply_pairing(aggregated, design)
    stats = compute_stats(aggregated, design)
    caption = build_caption(stats, design, excluded, replicate_count)
    scene, width, height = build_scene(stats, design)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "figure.svg").write_text(render_svg(scene, width, height), encoding="utf-8")
    render_png(scene, width, height, out_dir / "figure.png", dpi=600)
    (out_dir / "caption.txt").write_text(caption, encoding="utf-8")
    result = {
        "case_id": design.get("case_id", "unspecified"),
        "status": "complete",
        "scale": design.get("scale", "linear"),
        "error_bar": design["error_bar"],
        "aggregation": design.get("aggregation", "mean"),
        "paired": design.get("paired", False),
        "groups": stats,
        "excluded_individuals": excluded,
        "technical_measurement_rows": replicate_count,
        "warnings": warnings,
        "files": {"figure_svg": "figure.svg", "figure_png": "figure.png", "caption": "caption.txt"},
        "notes": "n counts independent individuals after technical-replicate aggregation; missing measurements are skipped, never imputed.",
    }
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "complete", "n": {g: stats[g]["n"] for g in stats},
                      "excluded": excluded, "warnings": len(warnings)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
