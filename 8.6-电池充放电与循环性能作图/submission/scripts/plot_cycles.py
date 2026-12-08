#!/usr/bin/env python3
"""plot_cycles.py <数据.csv> <要求.json> <输出目录>

Battery charge/discharge and cycling-performance plotting.
Pure Python 3.9+ standard library; deterministic; no network.
Outputs: figure.svg, result.json in the output directory.

Rules (see references/config-schema.md):
- Units are converted strictly per config (active mass mg/g/ug, capacity mAh/Ah/uAh).
- Retention baseline cycle, capacity type and CE definition come from config only.
- Missing measurements are never fabricated: gaps stay gaps, are listed in
  result.json, and capacity polylines are split at gaps instead of bridged.
"""
import csv
import json
import math
import re
import sys
from pathlib import Path

MASS_TO_G = {"g": 1.0, "mg": 1e-3, "ug": 1e-6, "µg": 1e-6}
CAP_TO_MAH = {"mah": 1.0, "ah": 1000.0, "uah": 1e-3, "µah": 1e-3}

CYCLE_ALIASES = {"cycle", "cycle_number", "cycle_index", "cyclenumber", "循环", "循环数", "圈数"}
STEP_ALIASES = {"step", "state", "step_type", "steptype", "mode", "status", "工步", "状态", "步骤"}
CAP_ALIASES = {"capacity", "cap", "capacity_mah", "容量", "比容量原始值"}
CHARGE_CAP_ALIASES = {"charge_capacity", "charge_cap", "charging_capacity", "chargecapacity", "充电容量"}
DISCHARGE_CAP_ALIASES = {"discharge_capacity", "discharge_cap", "discharging_capacity", "dischargecapacity", "放电容量"}
CHARGE_WORDS = {"charge", "charging", "chg", "c", "充电", "恒流充电", "cc_charge"}
DISCHARGE_WORDS = {"discharge", "discharging", "dis", "d", "放电", "恒流放电", "cc_discharge"}
MISSING_WORDS = {"", "na", "n/a", "nan", "null", "none", "-", "--"}


def norm_header(name):
    return re.sub(r"[\s_\-()（）\[\]]+", "", name.strip().lower())


def fail(message, code=2):
    print(json.dumps({"status": "error", "errors": [message]}, ensure_ascii=False))
    sys.exit(code)


def load_config(path):
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    errors = []
    mass = cfg.get("active_mass")
    if not isinstance(mass, dict) or not isinstance(mass.get("value"), (int, float)) or mass["value"] <= 0:
        errors.append("active_mass.value must be a positive number")
    elif str(mass.get("unit", "")).lower() not in MASS_TO_G:
        errors.append("active_mass.unit must be one of g/mg/ug, got %r" % mass.get("unit"))
    cap_unit = str(cfg.get("capacity_unit", "")).lower()
    if cap_unit not in CAP_TO_MAH:
        errors.append("capacity_unit must be one of mAh/Ah/uAh, got %r" % cfg.get("capacity_unit"))
    if cfg.get("capacity_type") not in ("charge", "discharge"):
        errors.append("capacity_type must be 'charge' or 'discharge'")
    baseline = cfg.get("retention_baseline_cycle")
    if not isinstance(baseline, int) or baseline < 1:
        errors.append("retention_baseline_cycle must be a positive integer cycle number")
    if cfg.get("coulombic_efficiency") not in ("discharge_over_charge", "charge_over_discharge"):
        errors.append("coulombic_efficiency must be discharge_over_charge or charge_over_discharge")
    width = cfg.get("figure_width_mm", 160)
    if not isinstance(width, (int, float)) or not (40 <= width <= 400):
        errors.append("figure_width_mm must be within 40..400")
    if errors:
        fail("; ".join(errors))
    return cfg


def parse_capacity(text):
    value = (text or "").strip()
    if value.lower() in MISSING_WORDS:
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    if math.isnan(number) or number < 0:
        return None
    return number


def read_records(csv_path, cfg):
    with open(csv_path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle)
        rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        fail("CSV is empty: no header and no records")
    header = [norm_header(cell) for cell in rows[0]]
    explicit = {k: norm_header(v) for k, v in (cfg.get("columns") or {}).items()}

    def find_column(role, aliases):
        if role in explicit:
            if explicit[role] in header:
                return header.index(explicit[role])
            fail("config columns.%s=%r not found in CSV header" % (role, cfg["columns"][role]))
        for index, name in enumerate(header):
            if name in {norm_header(a) for a in aliases}:
                return index
        return None

    cycle_col = find_column("cycle", CYCLE_ALIASES)
    if cycle_col is None:
        fail("cannot locate cycle column in header %r; set columns.cycle explicitly" % rows[0])
    charge_col = find_column("charge_capacity", CHARGE_CAP_ALIASES)
    discharge_col = find_column("discharge_capacity", DISCHARGE_CAP_ALIASES)
    wide = charge_col is not None and discharge_col is not None
    step_col = cap_col = None
    if not wide:
        step_col = find_column("step", STEP_ALIASES)
        cap_col = find_column("capacity", CAP_ALIASES)
        if step_col is None or cap_col is None:
            fail("CSV needs either charge/discharge capacity columns or step+capacity columns; header=%r" % rows[0])

    charge, discharge = {}, {}
    warnings, ignored_steps = [], set()

    def put(table, cycle, value, label):
        if value is None:
            return
        if cycle in table and table[cycle] != value:
            warnings.append("cycle %d has multiple %s records; kept max (cumulative logging assumed)" % (cycle, label))
            table[cycle] = max(table[cycle], value)
        else:
            table[cycle] = value

    for row in rows[1:]:
        try:
            cycle = int(float(row[cycle_col].strip()))
        except (ValueError, IndexError):
            warnings.append("skipped row with unreadable cycle number: %r" % row)
            continue
        if cycle < 1:
            warnings.append("skipped non-positive cycle number %d" % cycle)
            continue
        if wide:
            put(charge, cycle, parse_capacity(row[charge_col] if charge_col < len(row) else ""), "charge")
            put(discharge, cycle, parse_capacity(row[discharge_col] if discharge_col < len(row) else ""), "discharge")
        else:
            step = row[step_col].strip().lower() if step_col < len(row) else ""
            value = parse_capacity(row[cap_col] if cap_col < len(row) else "")
            if step in CHARGE_WORDS:
                put(charge, cycle, value, "charge")
            elif step in DISCHARGE_WORDS:
                put(discharge, cycle, value, "discharge")
            else:
                ignored_steps.add(step)
    if ignored_steps:
        warnings.append("ignored non-charge/discharge steps: %s" % ", ".join(sorted(ignored_steps)))
    if not charge and not discharge:
        fail("no usable charge/discharge capacity records found in CSV")
    return charge, discharge, warnings


def compute_metrics(charge, discharge, cfg):
    mass_g = cfg["active_mass"]["value"] * MASS_TO_G[str(cfg["active_mass"]["unit"]).lower()]
    cap_factor = CAP_TO_MAH[str(cfg["capacity_unit"]).lower()]
    cycle_range = cfg.get("cycle_range")
    all_cycles = sorted(set(charge) | set(discharge))
    if cycle_range:
        lo, hi = cycle_range
        all_cycles = [c for c in all_cycles if lo <= c <= hi]
        charge = {c: v for c, v in charge.items() if lo <= c <= hi}
        discharge = {c: v for c, v in discharge.items() if lo <= c <= hi}
    if not all_cycles:
        fail("cycle_range excludes every record; nothing to plot")

    def specific(table, cycle):
        if cycle not in table:
            return None
        return table[cycle] * cap_factor / mass_g

    baseline = cfg["retention_baseline_cycle"]
    ctype = cfg["capacity_type"]
    type_table = charge if ctype == "charge" else discharge
    baseline_specific = specific(type_table, baseline)
    if baseline_specific is None or baseline_specific <= 0:
        fail("retention baseline cycle %d has no valid %s capacity; cannot substitute another baseline" % (baseline, ctype))

    metrics = {"cycles": [], "charge_specific": [], "discharge_specific": [], "retention": [], "ce": []}
    missing_cycles, missing_ce_cycles = [], []
    expected = list(range(min(all_cycles), max(all_cycles) + 1))
    present = set(all_cycles)
    missing_cycles = [c for c in expected if c not in present]
    for cycle in expected:
        cs, ds = specific(charge, cycle), specific(discharge, cycle)
        ts = specific(type_table, cycle)
        retention = (ts / baseline_specific * 100.0) if ts is not None else None
        ce = None
        if cs is not None and ds is not None and cs > 0 and ds > 0:
            if cfg["coulombic_efficiency"] == "discharge_over_charge":
                ce = ds / cs * 100.0
            else:
                ce = cs / ds * 100.0
        else:
            missing_ce_cycles.append(cycle)
        metrics["cycles"].append(cycle)
        metrics["charge_specific"].append(cs)
        metrics["discharge_specific"].append(ds)
        metrics["retention"].append(retention)
        metrics["ce"].append(ce)
    return metrics, missing_cycles, missing_ce_cycles


def segments(cycles, values):
    """Split a series into contiguous runs; None values break the line (no bridging gaps)."""
    runs, current = [], []
    for cycle, value in zip(cycles, values):
        if value is None:
            if current:
                runs.append(current)
                current = []
        else:
            current.append((cycle, value))
    if current:
        runs.append(current)
    return runs


def fmt(value, digits=6):
    return None if value is None else round(value, digits)


def esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_svg(metrics, cfg, annotations):
    width_mm = float(cfg.get("figure_width_mm", 160))
    width = width_mm * 96.0 / 25.4
    height = width * 0.46
    panel_w = (width - 30) / 2.0
    plot_h = height - 70
    top = 24
    cycles = metrics["cycles"]
    xmin, xmax = min(cycles), max(cycles)
    if xmax == xmin:
        xmax = xmin + 1

    def panel_x(index, cycle):
        left = 15 + index * (panel_w + 15) + 42
        return left + (cycle - xmin) / (xmax - xmin) * (panel_w - 52)

    def make_y(values, floor_zero=True):
        present = [v for v in values if v is not None]
        vmax = max(present) if present else 1.0
        vmax = vmax * 1.12 if vmax > 0 else 1.0
        vmin = 0.0 if floor_zero else min(present)
        return vmin, vmax

    def y_map(index, value, vmin, vmax):
        return top + plot_h - (value - vmin) / (vmax - vmin) * plot_h

    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<svg xmlns="http://www.w3.org/2000/svg" width="%.2fmm" viewBox="0 0 %.2f %.2f" font-family="Arial, Helvetica, sans-serif">' % (width_mm, width, height),
             '<rect x="0" y="0" width="%.2f" height="%.2f" fill="#ffffff"/>' % (width, height)]
    series_specs = [
        (0, [("charge_specific", "#1f77b4", "Charge"), ("discharge_specific", "#d62728", "Discharge")],
         "Specific capacity (mAh/g)"),
        (1, [("retention", "#2ca02c", "Retention (%s)" % cfg["capacity_type"]), ("ce", "#9467bd", "Coulombic efficiency")],
         "Retention / CE (%)"),
    ]
    for index, series, ylabel in series_specs:
        values_all = [v for key, _, _ in series for v in metrics[key]]
        vmin, vmax = make_y(values_all)
        left_axis = 15 + index * (panel_w + 15) + 42
        parts.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="#000000" stroke-width="1"/>' % (left_axis, top, left_axis, top + plot_h))
        parts.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="#000000" stroke-width="1"/>' % (left_axis, top + plot_h, left_axis + panel_w - 52, top + plot_h))
        for tick in range(5):
            value = vmin + (vmax - vmin) * tick / 4.0
            y = y_map(index, value, vmin, vmax)
            parts.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="#000000" stroke-width="0.8"/>' % (left_axis - 4, y, left_axis, y))
            parts.append('<text x="%.2f" y="%.2f" font-size="8" text-anchor="end">%.4g</text>' % (left_axis - 6, y + 3, value))
        for tick in range(5):
            cycle = xmin + (xmax - xmin) * tick / 4.0
            x = panel_x(index, cycle)
            parts.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="#000000" stroke-width="0.8"/>' % (x, top + plot_h, x, top + plot_h + 4))
            parts.append('<text x="%.2f" y="%.2f" font-size="8" text-anchor="middle">%d</text>' % (x, top + plot_h + 14, round(cycle)))
        parts.append('<text x="%.2f" y="%.2f" font-size="9" text-anchor="middle">Cycle number</text>' % (left_axis + (panel_w - 52) / 2, top + plot_h + 28))
        parts.append('<text x="%.2f" y="%.2f" font-size="9" text-anchor="middle" transform="rotate(-90 %.2f %.2f)">%s</text>' % (left_axis - 34, top + plot_h / 2, left_axis - 34, top + plot_h / 2, esc(ylabel)))
        for key, color, label in series:
            for run in segments(cycles, metrics[key]):
                points = " ".join("%.3f,%.3f" % (panel_x(index, c), y_map(index, v, vmin, vmax)) for c, v in run)
                parts.append('<polyline data-series="%s" points="%s" fill="none" stroke="%s" stroke-width="1.6"/>' % (key, points, color))
            ly = top + 10 + 12 * [s[0] for s in series].index(key)
            parts.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s" stroke-width="2"/>' % (left_axis + panel_w - 48, ly, left_axis + panel_w - 34, ly, color))
            parts.append('<text x="%.2f" y="%.2f" font-size="8">%s</text>' % (left_axis + panel_w - 31, ly + 3, esc(label)))
    parts.append('<text id="annotation-retention" x="%.2f" y="%.2f" font-size="9">%s</text>' % (15, height - 8, esc(annotations["retention_text"])))
    parts.append('<text id="annotation-ce" x="%.2f" y="%.2f" font-size="9">%s</text>' % (width / 2, height - 8, esc(annotations["ce_text"])))
    parts.append('</svg>')
    return "\n".join(parts) + "\n"


def build_annotations(metrics, cfg):
    cycles = metrics["cycles"]
    retention_pairs = [(c, r) for c, r in zip(cycles, metrics["retention"]) if r is not None]
    last_cycle, last_retention = retention_pairs[-1]
    ce_values = [v for v in metrics["ce"] if v is not None]
    mean_ce = sum(ce_values) / len(ce_values) if ce_values else None
    retention_text = "Retention@cycle%d = %.1f%% (baseline cycle %d, %s capacity)" % (
        last_cycle, last_retention, cfg["retention_baseline_cycle"], cfg["capacity_type"])
    ce_text = ("Mean CE = %.1f%% (%s, n=%d)" % (mean_ce, cfg["coulombic_efficiency"], len(ce_values))
               if mean_ce is not None else "Mean CE = n/a (no complete charge/discharge pairs)")
    return {"retention_cycle": last_cycle, "retention_value": fmt(last_retention),
            "mean_ce": fmt(mean_ce), "ce_n": len(ce_values),
            "retention_text": retention_text, "ce_text": ce_text}


def main():
    if len(sys.argv) != 4:
        fail("usage: plot_cycles.py <data.csv> <config.json> <output_dir>")
    csv_path, cfg_path, out_dir = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    cfg = load_config(cfg_path)
    charge, discharge, warnings = read_records(csv_path, cfg)
    metrics, missing_cycles, missing_ce_cycles = compute_metrics(charge, discharge, cfg)
    if missing_cycles:
        warnings.append("missing cycles left as gaps (no interpolation): %s" % missing_cycles)
    annotations = build_annotations(metrics, cfg)
    svg = render_svg(metrics, cfg, annotations)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "figure.svg").write_text(svg, encoding="utf-8")
    result = {
        "case_id": cfg.get("case_id", "unspecified"),
        "status": "complete",
        "config_echo": {k: cfg[k] for k in ("active_mass", "capacity_unit", "capacity_type",
                                            "retention_baseline_cycle", "coulombic_efficiency")},
        "metrics": {key: [fmt(v) if key != "cycles" else v for v in values] for key, values in metrics.items()},
        "missing_cycles": missing_cycles,
        "missing_ce_cycles": missing_ce_cycles,
        "annotations": annotations,
        "warnings": warnings,
        "files": {"figure": "figure.svg"},
        "notes": "Missing measurements are reported, never fabricated; polylines are split at gaps.",
    }
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "complete", "cycles": len(metrics["cycles"]),
                      "missing_cycles": missing_cycles, "warnings": len(warnings)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
