#!/usr/bin/env python3
"""Deterministic, data-consistent scientific SVG figures (stdlib only).

Subcommands:
  plan  -- recommend chart types from column types + analysis purpose
  plot  -- render bar/scatter/line/histogram to SVG + a numeric sidecar
  check -- re-render from data+spec and compare every SVG element and sidecar
           number; rejects truncated bar baselines, missing units/labels,
           undefined error bars, dropped categories and value tampering.

No matplotlib required (pure standard library); SVG is text, no binaries.
"""
import argparse
import csv
import io
import json
import math
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

DEFAULT_MISSING_TOKENS = ["", " ", "NA", "N/A", "na", "n/a", "NULL", "null", "NaN", "-", "--", "-999", "ND"]
OKABE_ITO = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#000000"]
W, H = 640, 440
X0, Y0, X1, Y1 = 80, 40, 620, 370
FONT = "DejaVu Sans, Arial, sans-serif"
ERROR_LABELS = {"sd": "Error bars: +/-1 SD (sample standard deviation)",
                "sem": "Error bars: +/-1 SEM (SD/sqrt(n))",
                "ci95": "Error bars: 95% CI of the mean (normal approximation, 1.96*SEM)"}


def fail(errors):
    print(json.dumps({"status": "rejected", "errors": errors}, ensure_ascii=False, indent=2))
    raise SystemExit(1)


def ok(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def read_table(path):
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        value = json.loads(text)
        rows_raw = value["rows"] if isinstance(value, dict) and "rows" in value else value
        columns = []
        for row in rows_raw:
            for key in row:
                if key not in columns:
                    columns.append(key)
        return columns, [{c: ("" if row.get(c) is None else str(row.get(c, ""))) for c in columns} for row in rows_raw]
    records = list(csv.reader(io.StringIO(text)))
    if not records:
        return [], []
    return records[0], [dict(zip(records[0], record)) for record in records[1:]]


def is_missing(value, tokens):
    return value in tokens or value.strip() in {t.strip() for t in tokens}


def parse_float(raw, tokens):
    if is_missing(raw, tokens):
        return None, "missing"
    try:
        return float(raw), None
    except ValueError:
        return None, "invalid"


def parse_date(raw):
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m"):
        try:
            return datetime.strptime(raw.strip(), fmt)
        except ValueError:
            continue
    return None


def mean(values):
    return sum(values) / len(values)


def sd(values):
    if len(values) < 2:
        return 0.0
    m = mean(values)
    return math.sqrt(sum((v - m) ** 2 for v in values) / (len(values) - 1))


def nice_step(rough):
    exponent = math.floor(math.log10(rough)) if rough > 0 else 0
    fraction = rough / (10 ** exponent)
    for nice in (1, 2, 2.5, 5, 10):
        if fraction <= nice:
            return nice * (10 ** exponent)
    return 10 ** (exponent + 1)


def fmt(value):
    return f"{value:.6g}"


def esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


class Figure:
    def __init__(self):
        self.parts = []
        self.sidecar_elements = []

    def text(self, x, y, content, size=12, anchor="start", extra=""):
        self.parts.append(f'<text x="{fmt(x)}" y="{fmt(y)}" font-family="{FONT}" font-size="{size}" '
                          f'text-anchor="{anchor}" fill="#000000"{extra}>{esc(content)}</text>')

    def line(self, x1, y1, x2, y2, stroke="#000000", width=1, ident=None):
        ident_attr = f' id="{ident}"' if ident else ""
        self.parts.append(f'<line{ident_attr} x1="{fmt(x1)}" y1="{fmt(y1)}" x2="{fmt(x2)}" y2="{fmt(y2)}" '
                          f'stroke="{stroke}" stroke-width="{width}"/>')

    def rect(self, x, y, w, h, fill, ident):
        self.parts.append(f'<rect id="{ident}" x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" '
                          f'fill="{fill}" stroke="#000000" stroke-width="0.5"/>')

    def circle(self, cx, cy, r, fill, ident):
        self.parts.append(f'<circle id="{ident}" cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(r)}" fill="{fill}"/>')

    def svg(self):
        body = "\n".join(self.parts)
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">\n'
                f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>\n{body}\n</svg>\n')


def make_y_mapper(ymin, ymax, yscale):
    if yscale == "log":
        lo, hi = math.log10(ymin), math.log10(ymax)
        return lambda v: Y1 - (math.log10(v) - lo) / (hi - lo) * (Y1 - Y0)
    return lambda v: Y1 - (v - ymin) / (ymax - ymin) * (Y1 - Y0)


def draw_frame(fig, spec, ymin, ymax, yscale, ymap, xlabel, ylabel):
    fig.line(X0, Y0, X0, Y1)
    fig.line(X0, Y1, X1, Y1)
    if yscale == "log":
        ticks = [10.0 ** e for e in range(math.floor(math.log10(ymin)), math.ceil(math.log10(ymax)) + 1)
                 if ymin <= 10.0 ** e <= ymax]
    else:
        step = nice_step((ymax - ymin) / 5.0)
        start = math.ceil(ymin / step) * step
        ticks = []
        value = start
        while value <= ymax + step * 1e-9:
            ticks.append(value)
            value += step
    for tick in ticks:
        y = ymap(tick)
        fig.line(X0 - 4, y, X0, y)
        fig.text(X0 - 8, y + 4, fmt(tick), size=11, anchor="end")
    fig.text((X0 + X1) / 2, H - 12, xlabel, size=13, anchor="middle")
    fig.text(16, (Y0 + Y1) / 2, ylabel, size=13, anchor="middle",
             extra=f' transform="rotate(-90 16 {fmt((Y0 + Y1) / 2)})"')
    if spec.get("title"):
        fig.text((X0 + X1) / 2, 24, spec["title"], size=15, anchor="middle")


def aggregate(values, how):
    if how == "mean":
        return mean(values)
    if how == "sum":
        return sum(values)
    if how == "median":
        ordered = sorted(values)
        mid = len(ordered) // 2
        return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2
    raise ValueError(f"unknown aggregate '{how}'")


def build_figure(columns, rows, spec, source_name):
    tokens = spec.get("missing_tokens", DEFAULT_MISSING_TOKENS)
    chart = spec.get("chart")
    if chart not in ("bar", "scatter", "line", "histogram"):
        raise ValueError(f"unsupported chart '{chart}'; allowed: bar, scatter, line, histogram")
    if not rows:
        raise ValueError("empty data: refusing to draw a figure without observations")
    unit = spec.get("unit")
    if chart != "histogram" and not unit:
        raise ValueError("numeric y axis requires an explicit unit in the spec")
    yscale = spec.get("yscale", "linear")
    if yscale not in ("linear", "log"):
        raise ValueError(f"unknown yscale '{yscale}'")
    fig = Figure()
    sidecar = {"chart": chart, "source": source_name, "n_rows": len(rows),
               "axis": {"yscale": yscale, "plot": [X0, Y0, X1, Y1]}, "elements": []}
    excluded = 0
    if chart == "bar":
        xcol, ycol = spec["x"], spec["y"]
        if xcol not in columns or ycol not in columns:
            raise ValueError("x/y column not in table")
        if spec.get("y_min") not in (None, 0) or spec.get("y_max") is not None:
            raise ValueError("bar charts must keep the zero baseline; axis range overrides are not allowed")
        how = spec.get("aggregate", "mean")
        error = spec.get("error")
        if error is not None and error not in ERROR_LABELS:
            raise ValueError(f"error must be one of {sorted(ERROR_LABELS)} or null")
        if how != "mean" and error is not None:
            raise ValueError("error bars are only defined for mean aggregation")
        groups = {}
        for row in rows:
            category = row.get(xcol, "").strip()
            value, problem = parse_float(row.get(ycol, ""), tokens)
            if category == "" or problem:
                excluded += 1
                continue
            groups.setdefault(category, []).append(value)
        if not groups:
            raise ValueError("no valid (category, value) observations after excluding missing/invalid rows")
        categories = sorted(groups)
        stats = {c: aggregate(groups[c], how) for c in categories}
        errors = {}
        for c in categories:
            if error:
                spread = sd(groups[c])
                delta = spread if error == "sd" else (spread / math.sqrt(len(groups[c]))) * (1.96 if error == "ci95" else 1.0)
                errors[c] = delta
        lows = [stats[c] - errors.get(c, 0.0) for c in categories]
        highs = [stats[c] + errors.get(c, 0.0) for c in categories]
        ymin = min(0.0, min(lows))
        ymax = max(highs + [0.0])
        span = ymax - ymin
        if span == 0:
            raise ValueError("all values and error bars are zero; nothing to plot")
        ymax += span * 0.08
        ymin -= span * 0.08 if ymin < 0 else 0.0
        if yscale == "log":
            if min(lows) <= 0:
                raise ValueError("log axis requires strictly positive values including error bar lows")
            ymin, ymax = min(lows) * 0.9, ymax * 1.1
        ymap = make_y_mapper(ymin, ymax, yscale)
        sidecar["axis"].update({"y_min": ymin, "y_max": ymax})
        sidecar["excluded_rows"] = excluded
        sidecar["aggregate"] = how
        sidecar["error"] = error
        slot = (X1 - X0) / len(categories)
        baseline = ymap(0.0) if yscale == "linear" else Y1
        for i, category in enumerate(categories):
            value = stats[category]
            cx = X0 + slot * (i + 0.5)
            width = slot * 0.6
            top = ymap(value)
            y = min(top, baseline)
            height = abs(top - baseline)
            fig.rect(cx - width / 2, y, width, height, OKABE_ITO[0], f"bar-{i}")
            element = {"id": f"bar-{i}", "category": category, "n": len(groups[category]), "value": value,
                       "rect": {"x": cx - width / 2, "y": y, "width": width, "height": height},
                       "baseline_y": baseline}
            if error:
                low, high = value - errors[category], value + errors[category]
                fig.line(cx, ymap(low), cx, ymap(high), ident=f"err-{i}")
                fig.line(cx - 6, ymap(low), cx + 6, ymap(low))
                fig.line(cx - 6, ymap(high), cx + 6, ymap(high))
                element["error"] = {"type": error, "low": low, "high": high,
                                    "y_low": ymap(low), "y_high": ymap(high)}
            sidecar["elements"].append(element)
            fig.text(cx, Y1 + 18, category, size=11, anchor="middle")
        draw_frame(fig, spec, ymin, ymax, yscale, ymap, spec.get("xlabel", xcol),
                   spec.get("ylabel", f"{ycol} ({unit})"))
        legend = f"{how} of {ycol}"
        fig.rect(X1 - 150, Y0 + 6, 12, 12, OKABE_ITO[0], "legend-swatch")
        fig.text(X1 - 132, Y0 + 16, legend, size=11)
        if error:
            fig.text(X0, Y0 - 8 if spec.get("title") else Y0 + 16, ERROR_LABELS[error], size=10)
        caption = (f"Bars: {how} of {ycol} [{unit}] by {xcol}; N={len(rows)} rows, {excluded} excluded (missing/invalid); "
                   f"n per category in sidecar; zero baseline; source: {source_name}.")
        fig.text(X0, H - 34, caption, size=10)
    elif chart in ("scatter", "line"):
        xcol, ycol = spec["x"], spec["y"]
        if xcol not in columns or ycol not in columns:
            raise ValueError("x/y column not in table")
        points = []
        for index, row in enumerate(rows):
            xv, xp = parse_float(row.get(xcol, ""), tokens)
            yv, yp = parse_float(row.get(ycol, ""), tokens)
            if xp or yp:
                excluded += 1
                continue
            points.append((index, xv, yv))
        if chart == "line":
            dates = [parse_date(row.get(xcol, "")) for row in rows]
            if all(d is not None for d in dates) and any(parse_float(row.get(xcol, ""), tokens)[0] is None for row in rows):
                points = []
                for index, row in enumerate(rows):
                    yv, yp = parse_float(row.get(ycol, ""), tokens)
                    if yp or dates[index] is None:
                        excluded += 1
                        continue
                    points.append((index, dates[index].timestamp(), yv))
            points.sort(key=lambda p: p[1])
        if len(points) < 2:
            raise ValueError("fewer than 2 valid points; refusing to plot")
        xs = [p[1] for p in points]
        ys = [p[2] for p in points]
        xmin, xmax = min(xs), max(xs)
        ymin, ymax = min(ys), max(ys)
        if yscale == "log" and ymin <= 0:
            raise ValueError("log axis requires strictly positive y values")
        xpad = (xmax - xmin) * 0.05 or 1.0
        ypad = (ymax - ymin) * 0.08 or 1.0
        xmin, xmax = xmin - xpad, xmax + xpad
        if yscale == "log":
            ymin, ymax = ymin * 0.9, ymax * 1.1
        else:
            ymin, ymax = ymin - ypad, ymax + ypad
        ymap = make_y_mapper(ymin, ymax, yscale)
        xmap = lambda v: X0 + (v - xmin) / (xmax - xmin) * (X1 - X0)
        sidecar["axis"].update({"y_min": ymin, "y_max": ymax, "x_min": xmin, "x_max": xmax})
        sidecar["excluded_rows"] = excluded
        if chart == "line":
            path = " ".join(f"{fmt(xmap(x))},{fmt(ymap(y))}" for _, x, y in points)
            fig.parts.append(f'<polyline id="line-0" points="{path}" fill="none" stroke="{OKABE_ITO[0]}" stroke-width="1.5"/>')
        for i, (index, xv, yv) in enumerate(points):
            cx, cy = xmap(xv), ymap(yv)
            fig.circle(cx, cy, 3.5, OKABE_ITO[0], f"pt-{i}")
            sidecar["elements"].append({"id": f"pt-{i}", "row_index": index, "x": xv, "y": yv, "cx": cx, "cy": cy})
        step = nice_step((xmax - xmin) / 5.0)
        tick = math.ceil(xmin / step) * step
        while tick <= xmax + step * 1e-9:
            px = xmap(tick)
            fig.line(px, Y1, px, Y1 + 4)
            fig.text(px, Y1 + 18, fmt(tick), size=11, anchor="middle")
            tick += step
        draw_frame(fig, spec, ymin, ymax, yscale, ymap, spec.get("xlabel", xcol),
                   spec.get("ylabel", f"{ycol} ({unit})"))
        fig.rect(X1 - 150, Y0 + 6, 12, 12, OKABE_ITO[0], "legend-swatch")
        fig.text(X1 - 132, Y0 + 16, ycol, size=11)
        caption = (f"{chart}: {ycol} [{unit}] vs {xcol}; N={len(rows)} rows, {excluded} excluded (missing/invalid); "
                   f"{len(points)} points plotted; source: {source_name}.")
        fig.text(X0, H - 34, caption, size=10)
    else:  # histogram
        ycol = spec["y"]
        if ycol not in columns:
            raise ValueError("y column not in table")
        values = []
        for row in rows:
            value, problem = parse_float(row.get(ycol, ""), tokens)
            if problem:
                excluded += 1
                continue
            values.append(value)
        if len(values) < 2:
            raise ValueError("fewer than 2 valid values for a histogram")
        bins = int(spec.get("bins", 10))
        if bins < 1:
            raise ValueError("bins must be >=1")
        lo, hi = min(values), max(values)
        if hi == lo:
            raise ValueError("zero range; histogram undefined")
        width = (hi - lo) / bins
        counts = [0] * bins
        for value in values:
            counts[min(bins - 1, int((value - lo) / width))] += 1
        ymax = max(counts) * 1.1
        ymap = make_y_mapper(0.0, ymax, "linear")
        sidecar["axis"].update({"y_min": 0.0, "y_max": ymax, "x_min": lo, "x_max": hi})
        sidecar["excluded_rows"] = excluded
        sidecar["bins"] = bins
        slot = (X1 - X0) / bins
        for i, count in enumerate(counts):
            x = X0 + slot * i
            top = ymap(count)
            fig.rect(x, top, slot, Y1 - top, OKABE_ITO[2], f"bin-{i}")
            sidecar["elements"].append({"id": f"bin-{i}", "bin_lo": lo + i * width, "bin_hi": lo + (i + 1) * width,
                                        "count": count, "rect": {"x": x, "y": top, "width": slot, "height": Y1 - top}})
            fig.text(x + slot / 2, Y1 + 18, fmt(lo + i * width), size=10, anchor="middle")
        draw_frame(fig, spec, 0.0, ymax, "linear", ymap, spec.get("xlabel", ycol),
                   spec.get("ylabel", "count"))
        fig.rect(X1 - 150, Y0 + 6, 12, 12, OKABE_ITO[2], "legend-swatch")
        fig.text(X1 - 132, Y0 + 16, f"count of {ycol}", size=11)
        caption = (f"Histogram of {ycol}; {bins} bins over [{fmt(lo)}, {fmt(hi)}]; N={len(rows)} rows, "
                   f"{excluded} excluded (missing/invalid); source: {source_name}.")
        fig.text(X0, H - 34, caption, size=10)
    if spec.get("panel_label"):
        fig.text(8, 20, spec["panel_label"], size=16)
    return fig.svg(), sidecar


def column_kind(rows, column, tokens):
    values = [row.get(column, "") for row in rows if not is_missing(row.get(column, ""), tokens)]
    if not values:
        return "empty"
    numeric = all(parse_float(v, tokens)[0] is not None for v in values)
    if numeric:
        return "numeric"
    if all(parse_date(v) is not None for v in values):
        return "date"
    return "categorical"


def cmd_plan(args):
    columns, rows = read_table(args.data)
    params = json.loads(Path(args.params).read_text(encoding="utf-8"))
    tokens = params.get("missing_tokens", DEFAULT_MISSING_TOKENS)
    purpose = params.get("purpose", "comparison")
    xcol, ycol = params.get("x"), params.get("y")
    kinds = {c: column_kind(rows, c, tokens) for c in columns}
    recommended, rejected = [], []
    n_categories = len({row.get(xcol, "").strip() for row in rows}) if xcol else 0
    if purpose == "comparison":
        if xcol and kinds.get(xcol) == "categorical" and ycol and kinds.get(ycol) == "numeric":
            recommended.append({"chart": "bar", "reason": "unordered categories compared on a numeric outcome; position/length encoding with mandatory zero baseline"})
            recommended.append({"chart": "histogram", "reason": "use per-group histograms or box summaries when distribution shape matters more than means"})
            rejected.append({"chart": "pie", "reason": f"angle/area encoding is hard to compare; {n_categories} categories is not a parts-of-a-whole question"})
            rejected.append({"chart": "truncated-bar", "reason": "non-zero baseline exaggerates differences"})
        else:
            recommended.append({"chart": "scatter", "reason": "x is not categorical; inspect the relationship before choosing a comparison encoding"})
    elif purpose == "relationship":
        recommended.append({"chart": "scatter", "reason": "two numeric variables; show every observation, no aggregation hiding spread"})
        rejected.append({"chart": "line", "reason": "connecting unordered observations implies a sequence that does not exist"})
        rejected.append({"chart": "dual-axis", "reason": "dual y axes fabricate visual correlation; use separate panels"})
    elif purpose == "trend":
        if xcol and kinds.get(xcol) in ("date", "numeric"):
            recommended.append({"chart": "line", "reason": "ordered x (date/numeric); lines encode change along the order"})
            rejected.append({"chart": "bar", "reason": "dense ordered bars obscure trend and waste space"})
        else:
            rejected.append({"chart": "line", "reason": "x is not ordered; a line would imply a false sequence"})
    elif purpose == "distribution":
        recommended.append({"chart": "histogram", "reason": "single numeric variable; bin counts show shape, center and spread"})
    elif purpose == "composition":
        if n_categories <= 5:
            recommended.append({"chart": "bar", "reason": "stacked/absolute bars keep a common scale; pie only acceptable for <=5 parts summing to a meaningful whole"})
        else:
            rejected.append({"chart": "pie", "reason": f"{n_categories} categories exceed readable angle encoding; group small parts first"})
    else:
        fail([f"unknown purpose '{purpose}'"])
    payload = {"status": "planned", "purpose": purpose, "column_types": kinds,
               "recommended": recommended, "not_recommended": rejected}
    if args.out:
        Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ok({"status": "planned", "recommended": [r["chart"] for r in recommended]})


def cmd_plot(args):
    columns, rows = read_table(args.data)
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    svg, sidecar = build_figure(columns, rows, spec, Path(args.data).name)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    sidecar_path = out.with_suffix(".data.json")
    sidecar_path.write_text(json.dumps(sidecar, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ok({"status": "plotted", "svg": str(out), "sidecar": str(sidecar_path),
        "elements": len(sidecar["elements"]), "excluded_rows": sidecar["excluded_rows"]})


def walk(element, path, acc):
    acc.append((path, element.tag, dict(element.attrib), (element.text or "").strip()))
    for index, child in enumerate(element):
        walk(child, f"{path}/{element.tag}[{index}]", acc)


def numeric_attr_compare(expected, actual, path, errors):
    if set(expected) != set(actual):
        errors.append(f"{path}: attribute sets differ ({sorted(expected)} vs {sorted(actual)})")
        return
    for key in expected:
        e, a = expected[key], actual[key]
        try:
            ef, af = float(e), float(a)
            if abs(ef - af) > 0.01:
                errors.append(f"{path}@{key}: svg {a} != recomputed {e}")
        except ValueError:
            if e != a:
                errors.append(f"{path}@{key}: svg {a!r} != recomputed {e!r}")


def compare_numbers(expected, reported, path, errors):
    if isinstance(expected, dict):
        if not isinstance(reported, dict) or set(expected) != set(reported):
            errors.append(f"{path}: sidecar object keys differ")
            return
        for key in expected:
            compare_numbers(expected[key], reported[key], f"{path}.{key}", errors)
    elif isinstance(expected, list):
        if not isinstance(reported, list) or len(expected) != len(reported):
            errors.append(f"{path}: sidecar list length differs (dropped/added elements?)")
            return
        for i, (e, r) in enumerate(zip(expected, reported)):
            compare_numbers(e, r, f"{path}[{i}]", errors)
    elif isinstance(expected, (int, float)) and not isinstance(expected, bool):
        if not isinstance(reported, (int, float)) or abs(reported - expected) > 1e-6 * max(1.0, abs(expected)):
            errors.append(f"{path}: sidecar {reported!r} != recomputed {expected!r}")
    elif expected != reported:
        errors.append(f"{path}: sidecar {reported!r} != recomputed {expected!r}")


def cmd_check(args):
    columns, rows = read_table(args.data)
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    errors = []
    try:
        expected_svg, expected_sidecar = build_figure(columns, rows, spec, Path(args.data).name)
    except ValueError as error:
        fail([f"spec cannot be rendered from data: {error}"])
    try:
        actual_tree = ET.parse(args.svg).getroot()
    except ET.ParseError as error:
        fail([f"SVG is not well-formed XML: {error}"])
    expected_tree = ET.fromstring(expected_svg)
    actual_acc, expected_acc = [], []
    walk(actual_tree, "", actual_acc)
    walk(expected_tree, "", expected_acc)
    if len(actual_acc) != len(expected_acc):
        errors.append(f"SVG element count {len(actual_acc)} != recomputed {len(expected_acc)} (missing/extra marks or labels)")
    else:
        for (pa, ta, aa, xa), (pe, te, ae, xe) in zip(actual_acc, expected_acc):
            if ta != te:
                errors.append(f"{pa}: tag {ta} != {te}")
                continue
            numeric_attr_compare(ae, aa, pa, errors)
            if xa != xe:
                errors.append(f"{pa}: text {xa!r} != recomputed {xe!r} (labels/units/caption must match data)")
    reported_sidecar = json.loads(Path(args.sidecar).read_text(encoding="utf-8"))
    compare_numbers(expected_sidecar, reported_sidecar, "sidecar", errors)
    if errors:
        fail(errors)
    ok({"status": "checked", "elements_verified": len(expected_sidecar["elements"]),
        "excluded_rows": expected_sidecar["excluded_rows"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--data", required=True)
    p.add_argument("--params", required=True)
    p.add_argument("--out")
    p = sub.add_parser("plot")
    p.add_argument("--data", required=True)
    p.add_argument("--spec", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("check")
    p.add_argument("--data", required=True)
    p.add_argument("--spec", required=True)
    p.add_argument("--svg", required=True)
    p.add_argument("--sidecar", required=True)
    args = parser.parse_args()
    try:
        {"plan": cmd_plan, "plot": cmd_plot, "check": cmd_check}[args.command](args)
    except (ValueError, OSError, json.JSONDecodeError, KeyError) as error:
        fail([f"{type(error).__name__}: {error}"])


if __name__ == "__main__":
    main()
