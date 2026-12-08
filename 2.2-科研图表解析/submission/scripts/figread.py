#!/usr/bin/env python3
"""Axis-calibrated scientific figure readout with explicit uncertainty and evidence gates.

Subcommands:
  calibrate: validate tick-based axis calibration (linear/log) and lock transforms.
  convert:   pixel points -> data coordinates with units, error bars, extrapolation flags.
  check:     validate table readings, claim evidence classes, series/gap coverage, result.
Standard library only; deterministic; no network.
"""
import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

AXIS_TYPES = {"linear", "log"}
EVIDENCE_KINDS = {"direct_read", "inferred", "undetermined"}
READ_BASIS = {"curve", "marker", "error_bar_end", "bar_top", "box_element"}


def read_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def clean_text(value):
    return re.sub(r"\s+", " ", value).strip() if isinstance(value, str) else ""


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    raise SystemExit(code)


def is_num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def axis_transform(axis, label):
    """Return (params dict) or raise ValueError with a specific reason."""
    if not isinstance(axis, dict):
        raise ValueError(f"{label}: axis must be an object")
    kind = axis.get("type")
    if kind not in AXIS_TYPES:
        raise ValueError(f"{label}: type must be linear or log")
    if not clean_text(axis.get("unit")):
        raise ValueError(f"{label}: unit required (use 'dimensionless' explicitly if truly unitless)")
    ticks = axis.get("ticks")
    if not isinstance(ticks, list) or len(ticks) < 2:
        raise ValueError(f"{label}: at least two calibration ticks required")
    for tick in ticks:
        if not isinstance(tick, dict) or not is_num(tick.get("pixel")) or not is_num(tick.get("value")):
            raise ValueError(f"{label}: every tick needs numeric pixel and value")
    ticks = sorted(ticks, key=lambda tick: tick["pixel"])
    if ticks[-1]["pixel"] - ticks[0]["pixel"] <= 0:
        raise ValueError(f"{label}: calibration ticks share the same pixel position")
    values = [tick["value"] for tick in ticks]
    increasing = all(values[i + 1] > values[i] for i in range(len(values) - 1))
    decreasing = all(values[i + 1] < values[i] for i in range(len(values) - 1))
    if not (increasing or decreasing):
        raise ValueError(f"{label}: tick values must be strictly monotonic with pixel (image y axes usually decrease)")
    if kind == "log" and any(value <= 0 for value in values):
        raise ValueError(f"{label}: log axis ticks must be positive")
    if kind == "linear":
        slopes = [(ticks[i + 1]["value"] - ticks[i]["value"]) / (ticks[i + 1]["pixel"] - ticks[i]["pixel"]) for i in range(len(ticks) - 1)]
        if max(slopes) - min(slopes) > 1e-6 * max(abs(s) for s in slopes):
            raise ValueError(f"{label}: ticks are not collinear; linear calibration invalid")
    else:
        logs = [math.log10(value) for value in values]
        slopes = [(logs[i + 1] - logs[i]) / (ticks[i + 1]["pixel"] - ticks[i]["pixel"]) for i in range(len(ticks) - 1)]
        if max(slopes) - min(slopes) > 1e-6 * max(abs(s) for s in slopes):
            raise ValueError(f"{label}: ticks are not log-linear; log calibration invalid")
    return {"type": kind, "unit": axis["unit"], "label": clean_text(axis.get("label")), "ticks": ticks, "pixel_min": ticks[0]["pixel"], "pixel_max": ticks[-1]["pixel"]}


def pixel_to_value(params, pixel):
    ticks = params["ticks"]
    lo, hi = ticks[0], ticks[-1]
    fraction = (pixel - lo["pixel"]) / (hi["pixel"] - lo["pixel"])
    if params["type"] == "linear":
        return lo["value"] + fraction * (hi["value"] - lo["value"])
    return lo["value"] * (hi["value"] / lo["value"]) ** fraction


def command_calibrate(args):
    doc = read_json(args.calibration)
    errors = []
    figures = doc.get("figures", [])
    gaps = doc.get("gap_figures", [])
    if not isinstance(figures, list) or not isinstance(gaps, list):
        emit({"status": "invalid", "errors": ["figures and gap_figures must be arrays"]}, 1)
    locked = []
    seen = set()
    for index, figure in enumerate(figures):
        label = f"figures[{index}]"
        if not isinstance(figure, dict) or not clean_text(figure.get("figure_id")):
            errors.append(f"{label}: figure_id required")
            continue
        figure_id = figure["figure_id"]
        if figure_id in seen:
            errors.append(f"{label}: duplicate figure_id {figure_id}")
            continue
        seen.add(figure_id)
        if not clean_text(figure.get("image_file")):
            errors.append(f"{label}: image_file required (actual pixels must exist)")
        axes = figure.get("axes")
        if not isinstance(axes, dict) or "x" not in axes or "y" not in axes:
            errors.append(f"{label}: axes.x and axes.y required")
            continue
        try:
            locked_axes = {name: axis_transform(axis, f"{label}.axes.{name}") for name, axis in axes.items()}
        except ValueError as error:
            errors.append(str(error))
            continue
        legend = figure.get("legend_series")
        if not isinstance(legend, list) or not all(clean_text(item) for item in legend):
            errors.append(f"{label}: legend_series must be a list of names (empty list only if the figure truly has no legend; record that in notes)")
            continue
        locked.append({"figure_id": figure_id, "image_file": figure["image_file"], "subfigure": figure.get("subfigure"), "axes": locked_axes, "legend_series": legend})
    gap_ids = set()
    for index, gap in enumerate(gaps):
        if not isinstance(gap, dict) or not clean_text(gap.get("figure_id")) or not clean_text(gap.get("reason")):
            errors.append(f"gap_figures[{index}]: figure_id and reason required")
            continue
        if gap["figure_id"] in seen:
            errors.append(f"gap_figures[{index}]: {gap['figure_id']} has pixels; cannot also be a gap")
        gap_ids.add(gap["figure_id"])
    if errors:
        emit({"status": "invalid", "errors": errors[:40]}, 1)
    payload = {"case_id": clean_text(doc.get("case_id")), "output_contract": doc.get("output_contract"), "figures": locked, "gap_figures": gaps, "transform_rule": "linear: v = v0 + (p-p0)/(p1-p0)*(v1-v0); log: v = v0*(v1/v0)^((p-p0)/(p1-p0))"}
    write_json(args.out, payload)
    emit({"status": "calibrated", "figure_count": len(locked), "gap_count": len(gap_ids), "lock_output": args.out})


def command_convert(args):
    lock = read_json(args.calibration)
    points_doc = read_json(args.points)
    figures = {figure["figure_id"]: figure for figure in lock.get("figures", [])}
    gap_ids = {gap["figure_id"] for gap in lock.get("gap_figures", [])}
    points = points_doc.get("points", [])
    if not isinstance(points, list):
        emit({"status": "invalid", "errors": ["points must be an array"]}, 1)
    errors = []
    converted = []
    seen_ids = set()
    for index, point in enumerate(points):
        label = f"points[{index}]"
        if not isinstance(point, dict) or not clean_text(point.get("point_id")):
            errors.append(f"{label}: point_id required")
            continue
        point_id = point["point_id"]
        if point_id in seen_ids:
            errors.append(f"{label}: duplicate point_id {point_id}")
            continue
        seen_ids.add(point_id)
        figure_id = point.get("figure_id")
        if figure_id in gap_ids:
            errors.append(f"{label}: figure {figure_id} is a declared gap without pixels; constructing data is forbidden")
            continue
        if figure_id not in figures:
            errors.append(f"{label}: unknown figure_id {figure_id!r}")
            continue
        figure = figures[figure_id]
        series = point.get("series")
        if series not in figure["legend_series"]:
            errors.append(f"{label}: series {series!r} not in figure legend; add legend evidence or list as series gap")
            continue
        if point.get("read_basis") not in READ_BASIS:
            errors.append(f"{label}: read_basis must be one of {sorted(READ_BASIS)}")
        if not is_num(point.get("x_pixel")) or not is_num(point.get("y_pixel")):
            errors.append(f"{label}: numeric x_pixel/y_pixel required")
            continue
        try:
            x_value = pixel_to_value(figure["axes"]["x"], point["x_pixel"])
            y_value = pixel_to_value(figure["axes"]["y"], point["y_pixel"])
        except (ValueError, ZeroDivisionError, OverflowError) as error:
            errors.append(f"{label}: conversion failed: {error}")
            continue
        entry = {
            "point_id": point_id, "figure_id": figure_id, "series": series,
            "x_pixel": point["x_pixel"], "y_pixel": point["y_pixel"],
            "x": round(x_value, 10), "y": round(y_value, 10),
            "x_unit": figure["axes"]["x"]["unit"], "y_unit": figure["axes"]["y"]["unit"],
            "read_basis": point.get("read_basis"),
            "extrapolated": not (figure["axes"]["x"]["pixel_min"] <= point["x_pixel"] <= figure["axes"]["x"]["pixel_max"] and figure["axes"]["y"]["pixel_min"] <= point["y_pixel"] <= figure["axes"]["y"]["pixel_max"]),
        }
        errors_px = point.get("y_error_pixels")
        if errors_px is not None:
            if not isinstance(errors_px, list) or len(errors_px) != 2 or not all(is_num(value) for value in errors_px):
                errors.append(f"{label}: y_error_pixels must be [lo_pixel, hi_pixel]")
            else:
                lo, hi = sorted(pixel_to_value(figure["axes"]["y"], pixel) for pixel in errors_px)
                entry["y_error"] = [round(lo, 10), round(hi, 10)]
                entry["y_error_unit"] = figure["axes"]["y"]["unit"]
        converted.append(entry)
    if errors:
        emit({"status": "invalid", "errors": errors[:40]}, 1)
    payload = {"case_id": lock.get("case_id"), "point_count": len(converted), "points": converted, "precision_note": "values rounded to 10 decimal places; pixel reading precision limits real accuracy; extrapolated points fall outside calibrated tick range"}
    write_json(args.out, payload)
    csv_path = Path(args.out).with_suffix(".csv")
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["point_id", "figure_id", "series", "x", "x_unit", "y", "y_unit", "y_error_lo", "y_error_hi", "extrapolated", "x_pixel", "y_pixel"])
        for entry in converted:
            error = entry.get("y_error", ["", ""])
            writer.writerow([entry["point_id"], entry["figure_id"], entry["series"], entry["x"], entry["x_unit"], entry["y"], entry["y_unit"], error[0], error[1], entry["extrapolated"], entry["x_pixel"], entry["y_pixel"]])
    emit({"status": "converted", "point_count": len(converted), "extrapolated_count": sum(entry["extrapolated"] for entry in converted), "data_output": args.out, "csv_output": str(csv_path)})


def parse_cell_number(text):
    cleaned = clean_text(text).replace(" ", "")
    match = re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", cleaned)
    return float(match.group(0)) if match else None


def command_check(args):
    lock = read_json(args.calibration)
    data = read_json(args.data)
    tables_doc = read_json(args.tables)
    result = read_json(args.result)
    if not isinstance(result, dict):
        emit({"status": "invalid", "errors": ["result must be a JSON object"]}, 1)
    errors = []
    warnings = []
    figures = {figure["figure_id"]: figure for figure in lock.get("figures", [])}
    gap_ids = {gap["figure_id"] for gap in lock.get("gap_figures", [])}
    points = {point["point_id"]: point for point in data.get("points", []) if isinstance(point, dict)}
    tables = {}
    for index, table in enumerate(tables_doc.get("tables", [])):
        label = f"tables[{index}]"
        if not isinstance(table, dict) or not clean_text(table.get("table_id")) or not clean_text(table.get("source_locator")):
            errors.append(f"{label}: table_id and source_locator required")
            continue
        columns, rows = table.get("columns"), table.get("rows")
        if not isinstance(columns, list) or not columns or not isinstance(rows, list):
            errors.append(f"{label}: columns and rows required")
            continue
        if any(not isinstance(row, list) or len(row) != len(columns) or not all(isinstance(cell, str) for cell in row) for row in rows):
            errors.append(f"{label}: every row must match column count and contain verbatim string cells")
            continue
        tables[table["table_id"]] = table
    readings = result.get("table_readings", [])
    if not isinstance(readings, list):
        errors.append("result.table_readings must be an array")
        readings = []
    for index, reading in enumerate(readings):
        label = f"table_readings[{index}]"
        if not isinstance(reading, dict):
            errors.append(f"{label}: not an object")
            continue
        table = tables.get(reading.get("table_id"))
        if table is None:
            errors.append(f"{label}: unknown table_id")
            continue
        row, col = reading.get("row"), reading.get("col")
        if not isinstance(row, int) or not isinstance(col, int) or isinstance(row, bool) or isinstance(col, bool) or not (0 <= row < len(table["rows"])) or not (0 <= col < len(table["columns"])):
            errors.append(f"{label}: row/col out of bounds")
            continue
        cell = table["rows"][row][col]
        cell_value = parse_cell_number(cell)
        if not is_num(reading.get("value")) or cell_value is None or abs(cell_value - reading["value"]) > 1e-9 * max(1.0, abs(cell_value)):
            errors.append(f"{label}: value does not match verbatim cell {cell!r}")
        if not clean_text(reading.get("unit")):
            errors.append(f"{label}: unit required")
    claims = result.get("claims", [])
    if not isinstance(claims, list):
        errors.append("result.claims must be an array")
        claims = []
    for index, claim in enumerate(claims):
        label = f"claims[{index}]"
        if not isinstance(claim, dict) or not clean_text(claim.get("statement")):
            errors.append(f"{label}: statement required")
            continue
        kind = claim.get("evidence_kind")
        if kind not in EVIDENCE_KINDS:
            errors.append(f"{label}: evidence_kind must be direct_read/inferred/undetermined")
            continue
        evidence = claim.get("evidence", [])
        if kind == "direct_read":
            if not isinstance(evidence, list) or not evidence:
                errors.append(f"{label}: direct_read requires at least one locatable evidence item")
                continue
            for item in evidence:
                if not isinstance(item, dict):
                    errors.append(f"{label}: evidence item must be an object")
                    continue
                if "point_id" in item:
                    point = points.get(item["point_id"])
                    if point is None:
                        errors.append(f"{label}: unknown point_id {item['point_id']!r}")
                    elif point["figure_id"] in gap_ids:
                        errors.append(f"{label}: gap figure used as direct evidence")
                elif "table_id" in item:
                    table = tables.get(item["table_id"])
                    if table is None:
                        errors.append(f"{label}: unknown table_id in evidence")
                    elif not isinstance(item.get("row"), int) or not isinstance(item.get("col"), int) or not (0 <= item["row"] < len(table["rows"])) or not (0 <= item["col"] < len(table["columns"])):
                        errors.append(f"{label}: evidence row/col out of bounds")
                elif "caption_quote" in item:
                    if not clean_text(item.get("caption_quote")) or not clean_text(item.get("source_locator")):
                        errors.append(f"{label}: caption evidence needs quote and source_locator")
                else:
                    errors.append(f"{label}: evidence must reference point_id, table cell, or caption quote")
        if kind == "inferred" and not clean_text(claim.get("basis")):
            errors.append(f"{label}: inferred claim requires basis explaining the inference")
        if kind == "undetermined" and claim.get("value") is not None:
            errors.append(f"{label}: undetermined claim must not assert a numeric value")
    series_gaps = {gap.get("series") for gap in result.get("series_gaps", []) if isinstance(gap, dict)}
    for figure_id, figure in figures.items():
        covered = {point["series"] for point in points.values() if point["figure_id"] == figure_id}
        for series in figure["legend_series"]:
            if series not in covered and series not in series_gaps:
                errors.append(f"figure {figure_id}: legend series {series!r} has no points and no declared series gap")
    result_gaps = {gap.get("figure_id") for gap in result.get("figure_gaps", []) if isinstance(gap, dict)}
    for figure_id in gap_ids:
        if figure_id not in result_gaps:
            errors.append(f"gap figure {figure_id} must be preserved in result.figure_gaps")
    if lock.get("case_id") and result.get("case_id") != lock["case_id"]:
        errors.append("result case_id does not match input")
    status = clean_text(result.get("status"))
    if status not in {"complete", "partial", "insufficient_evidence", "failed"}:
        errors.append("result.status must be complete/partial/insufficient_evidence/failed")
    if status == "complete" and (gap_ids or any(point.get("extrapolated") for point in points.values())):
        warnings.append("complete status with gap figures or extrapolated points; confirm limits are stated in result")
    contract = lock.get("output_contract")
    if isinstance(contract, dict):
        for key in contract.get("required", []):
            if key not in result:
                errors.append(f"result missing output_contract field: {key}")
    if not any(key in result for key in ("uncertainty", "limitations", "uncertainties")):
        warnings.append("no uncertainty/limitations field; confirm output_contract")
    emit({"status": "invalid" if errors else ("checked_with_warnings" if warnings else "checked"), "errors": errors[:60], "warnings": warnings}, 1 if errors else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    calibrate = sub.add_parser("calibrate")
    calibrate.add_argument("--calibration", required=True)
    calibrate.add_argument("--out", required=True)
    calibrate.set_defaults(func=command_calibrate)
    convert = sub.add_parser("convert")
    convert.add_argument("--calibration", required=True)
    convert.add_argument("--points", required=True)
    convert.add_argument("--out", required=True)
    convert.set_defaults(func=command_convert)
    check = sub.add_parser("check")
    check.add_argument("--calibration", required=True)
    check.add_argument("--data", required=True)
    check.add_argument("--tables", required=True)
    check.add_argument("--result", required=True)
    check.set_defaults(func=command_check)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError) as error:
        emit({"status": "error", "message": str(error)}, 2)


if __name__ == "__main__":
    main()
