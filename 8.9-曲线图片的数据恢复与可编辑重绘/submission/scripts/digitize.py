#!/usr/bin/env python3
"""digitize.py <图片> <meta.json> <输出目录>

Recover visually readable curve/bar data from a PNG (or JPG when Pillow is
available) chart image and redraw it as an editable SVG (S05).
Python 3.9+ stdlib PNG decoding; deterministic; no network.
Outputs: data.csv (header series,x,y), figure.svg, result.json.

The recovery is an estimate read from the picture, NOT the lost original
measurement record. The original bitmap is never embedded into the SVG.
"""
import csv
import json
import math
import struct
import sys
import zlib
from pathlib import Path


def fail(message):
    print(json.dumps({"status": "error", "errors": [message]}, ensure_ascii=False))
    sys.exit(2)


def decode_png(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file")
    offset = 8
    width = height = None
    bit_depth = color_type = interlace = None
    palette = []
    idat = bytearray()
    while offset < len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        tag = data[offset + 4:offset + 8]
        body = data[offset + 8:offset + 8 + length]
        if tag == b"IHDR":
            width, height, bit_depth, color_type, _, _, interlace = struct.unpack(">IIBBBBB", body)
        elif tag == b"PLTE":
            palette = [tuple(body[i:i + 3]) for i in range(0, len(body), 3)]
        elif tag == b"IDAT":
            idat.extend(body)
        elif tag == b"IEND":
            break
        offset += 12 + length
    if bit_depth != 8:
        raise ValueError("only 8-bit PNG channels supported (got bit depth %s)" % bit_depth)
    if interlace:
        raise ValueError("interlaced PNG not supported")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    if channels is None:
        raise ValueError("unsupported PNG color type %s" % color_type)
    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    if len(raw) < (stride + 1) * height:
        raise ValueError("truncated PNG pixel data")
    out = bytearray(stride * height)
    previous = bytearray(stride)
    pos = 0
    for y in range(height):
        filt = raw[pos]
        pos += 1
        line = bytearray(raw[pos:pos + stride])
        pos += stride
        if filt == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif filt == 2:
            for i in range(stride):
                line[i] = (line[i] + previous[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + previous[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(stride):
                a = line[i - channels] if i >= channels else 0
                b = previous[i]
                c = previous[i - channels] if i >= channels else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 0xFF
        elif filt != 0:
            raise ValueError("unknown PNG filter %d" % filt)
        out[y * stride:(y + 1) * stride] = line
        previous = line

    def pixel(x, y):
        base = y * stride + x * channels
        if color_type == 0:
            g = out[base]
            return (g, g, g)
        if color_type == 4:
            g = out[base]
            return (g, g, g)
        if color_type == 2:
            return (out[base], out[base + 1], out[base + 2])
        if color_type == 6:
            return (out[base], out[base + 1], out[base + 2])
        return palette[out[base]]

    return width, height, pixel


def load_image(path):
    data = Path(path).read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        try:
            return decode_png(data)
        except ValueError as exc:
            fail("PNG decode failed: %s" % exc)
    if data[:3] == b"\xff\xd8\xff":
        try:
            from PIL import Image  # optional, only if preinstalled
        except ImportError:
            fail("JPG input requires Pillow which is not installed; provide PNG or install Pillow (no network fetch performed)")
        image = Image.open(path).convert("RGB")
        width, height = image.size
        pixels = image.load()
        return width, height, lambda x, y: pixels[x, y]
    fail("unsupported image format: expected PNG or JPG")


def hex_color(text):
    text = str(text).lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6:
        raise ValueError("bad color %r" % text)
    return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))


def load_meta(path, width, height):
    meta = json.loads(Path(path).read_text(encoding="utf-8"))
    errors = []
    box = meta.get("plot_box") or {}
    try:
        x0, y0, x1, y1 = (float(box[k]) for k in ("x0", "y0", "x1", "y1"))
    except (KeyError, TypeError, ValueError):
        fail("meta.plot_box must define numeric x0,y0,x1,y1")
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        errors.append("plot_box outside image or inverted")
    xaxis, yaxis = meta.get("x_axis") or {}, meta.get("y_axis") or {}
    if xaxis.get("type") != "linear":
        errors.append("x_axis.type must be linear per task scope")
    if yaxis.get("type") not in ("linear", "log", "fraction"):
        errors.append("y_axis.type must be linear, log or fraction")
    for axis, name in ((xaxis, "x_axis"), (yaxis, "y_axis")):
        if axis.get("type") in ("linear", "log"):
            amin, amax = axis.get("min"), axis.get("max")
            if not isinstance(amin, (int, float)) or not isinstance(amax, (int, float)) or amin >= amax:
                errors.append("%s needs numeric min < max" % name)
            elif axis.get("type") == "log" and amin <= 0:
                errors.append("%s log axis needs min > 0" % name)
    series = meta.get("series")
    if not isinstance(series, list) or not series:
        errors.append("meta.series must be a non-empty list")
    else:
        for item in series:
            if item.get("kind") not in ("line", "bar"):
                errors.append("series kind must be line or bar: %r" % item.get("name"))
            try:
                hex_color(item.get("color", ""))
            except ValueError:
                errors.append("series %r has invalid color" % item.get("name"))
    if errors:
        fail("; ".join(errors))
    return meta


def y_value(yaxis, py, y0, y1):
    fraction = (y1 - py) / (y1 - y0)
    kind = yaxis["type"]
    if kind == "fraction":
        return fraction
    if kind == "linear":
        return yaxis["min"] + fraction * (yaxis["max"] - yaxis["min"])
    lo, hi = math.log10(yaxis["min"]), math.log10(yaxis["max"])
    return 10.0 ** (lo + fraction * (hi - lo))


def extract(pixel, meta):
    box = meta["plot_box"]
    x0, y0, x1, y1 = (float(box[k]) for k in ("x0", "y0", "x1", "y1"))
    xaxis, yaxis = meta["x_axis"], meta["y_axis"]
    tolerance = float(meta.get("color_tolerance", 40))
    ix0, ix1 = int(math.ceil(x0)), int(math.floor(x1))
    iy0, iy1 = int(math.ceil(y0)), int(math.floor(y1))
    results, warnings = [], []
    for item in meta["series"]:
        target = hex_color(item["color"])
        columns = {}
        for px in range(ix0, ix1 + 1):
            matches = []
            for py in range(iy0, iy1 + 1):
                r, g, b = pixel(px, py)
                if abs(r - target[0]) <= tolerance and abs(g - target[1]) <= tolerance and abs(b - target[2]) <= tolerance:
                    matches.append(py)
            if matches:
                columns[px] = matches
        points = []
        if item["kind"] == "line":
            for px in sorted(columns):
                ys = sorted(columns[px])
                py = ys[len(ys) // 2] if len(ys) % 2 else (ys[len(ys) // 2 - 1] + ys[len(ys) // 2]) / 2.0
                xv = xaxis["min"] + (px - x0) / (x1 - x0) * (xaxis["max"] - xaxis["min"])
                points.append((xv, y_value(yaxis, py, y0, y1)))
        else:
            runs, current = [], []
            for px in sorted(columns):
                if current and px > current[-1] + 1:
                    runs.append(current)
                    current = []
                current.append(px)
            if current:
                runs.append(current)
            for run in runs:
                top = min(min(columns[px]) for px in run)
                center = (run[0] + run[-1]) / 2.0
                xv = xaxis["min"] + (center - x0) / (x1 - x0) * (xaxis["max"] - xaxis["min"])
                points.append((xv, y_value(yaxis, top, y0, y1)))
        if not points:
            warnings.append("series %r color %s not visible in plot box; no data recovered (none fabricated)" % (item["name"], item["color"]))
        results.append({"name": item["name"], "kind": item["kind"], "color": item["color"], "points": points})
    return results, warnings


def esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_svg(meta, results):
    width, height = 640.0, 440.0
    left, right, top, bottom = 70.0, 20.0, 24.0, 56.0
    plot_w, plot_h = width - left - right, height - top - bottom
    xaxis, yaxis = meta["x_axis"], meta["y_axis"]
    xmin, xmax = xaxis["min"], xaxis["max"]
    if yaxis["type"] == "fraction":
        ymin, ymax = 0.0, 1.0
    else:
        ymin, ymax = yaxis["min"], yaxis["max"]

    def sx(x):
        return left + (x - xmin) / (xmax - xmin) * plot_w

    def sy(y):
        if yaxis["type"] == "log":
            frac = (math.log10(max(y, ymin)) - math.log10(ymin)) / (math.log10(ymax) - math.log10(ymin))
        else:
            frac = (y - ymin) / (ymax - ymin)
        return top + plot_h - frac * plot_h

    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<svg xmlns="http://www.w3.org/2000/svg" width="%.0f" height="%.0f" viewBox="0 0 %.0f %.0f" font-family="Arial, Helvetica, sans-serif">' % (width, height, width, height),
             '<rect x="0" y="0" width="%.0f" height="%.0f" fill="#ffffff"/>' % (width, height),
             '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#000000" stroke-width="1"/>' % (left, top, left, top + plot_h),
             '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#000000" stroke-width="1"/>' % (left, top + plot_h, left + plot_w, top + plot_h)]
    xticks = xaxis.get("ticks") or [xmin + (xmax - xmin) * i / 5.0 for i in range(6)]
    for tick in xticks:
        parts.append('<line x1="%.2f" y1="%.1f" x2="%.2f" y2="%.1f" stroke="#000000" stroke-width="0.8"/>' % (sx(tick), top + plot_h, sx(tick), top + plot_h + 4))
        parts.append('<text x="%.2f" y="%.1f" font-size="10" text-anchor="middle">%s</text>' % (sx(tick), top + plot_h + 16, esc("%.4g" % tick)))
    if yaxis["type"] == "log":
        yticks = yaxis.get("ticks") or [10.0 ** k for k in range(int(math.log10(ymin)), int(math.log10(ymax)) + 1)]
    elif yaxis.get("ticks"):
        yticks = yaxis["ticks"]
    else:
        yticks = [ymin + (ymax - ymin) * i / 5.0 for i in range(6)]
    for tick in yticks:
        parts.append('<line x1="%.1f" y1="%.2f" x2="%.1f" y2="%.2f" stroke="#000000" stroke-width="0.8"/>' % (left - 4, sy(tick), left, sy(tick)))
        parts.append('<text x="%.1f" y="%.2f" font-size="10" text-anchor="end">%s</text>' % (left - 6, sy(tick) + 3, esc("%.4g" % tick)))
    parts.append('<text x="%.1f" y="%.1f" font-size="12" text-anchor="middle">%s</text>' % (left + plot_w / 2, height - 14, esc(xaxis.get("name", "x"))))
    parts.append('<text x="16" y="%.1f" font-size="12" text-anchor="middle" transform="rotate(-90 16 %.1f)">%s</text>' % (top + plot_h / 2, top + plot_h / 2, esc(yaxis.get("name", "y"))))
    bar_series = [r for r in results if r["kind"] == "bar"]
    for index, series in enumerate(results):
        color = series["color"]
        if series["kind"] == "line" and series["points"]:
            points = " ".join("%.3f,%.3f" % (sx(x), sy(y)) for x, y in series["points"])
            parts.append('<polyline data-series="%s" points="%s" fill="none" stroke="%s" stroke-width="1.5"/>' % (esc(series["name"]), points, color))
        elif series["kind"] == "bar":
            all_bars = [p for r in bar_series for p in r["points"]]
            gaps = sorted({round(b[0], 6) for b in all_bars})
            step = min((b - a for a, b in zip(gaps, gaps[1:])), default=(xmax - xmin) / 4.0)
            bar_w = step * 0.6 / max(1, len(bar_series))
            bar_index = bar_series.index(series)
            for x, y in series["points"]:
                offset = (bar_index - (len(bar_series) - 1) / 2.0) * bar_w
                x_left = sx(x + offset) - bar_w * (sx(xmin + 1) - sx(xmin)) / 2.0
                w_px = bar_w * (sx(xmin + 1) - sx(xmin))
                parts.append('<rect data-series="%s" data-x="%.6f" data-y="%.6f" x="%.3f" y="%.3f" width="%.3f" height="%.3f" fill="%s"/>' % (esc(series["name"]), x, y, x_left, sy(y), w_px, top + plot_h - sy(y), color))
        ly = top + 12 + 14 * index
        parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="3"/>' % (left + plot_w - 110, ly, left + plot_w - 92, ly, color))
        parts.append('<text x="%.1f" y="%.1f" font-size="10">%s</text>' % (left + plot_w - 88, ly + 3, esc(series["name"])))
    parts.append('</svg>')
    return "\n".join(parts) + "\n"


def main():
    if len(sys.argv) != 4:
        fail("usage: digitize.py <image> <meta.json> <output_dir>")
    image_path, meta_path, out_dir = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    width, height, pixel = load_image(image_path)
    meta = load_meta(meta_path, width, height)
    results, warnings = extract(pixel, meta)
    if not any(series["points"] for series in results):
        fail("no series pixels found inside plot_box: image appears blank or colors mismatch; nothing recovered, nothing fabricated")
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "data.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["series", "x", "y"])
        for series in results:
            for x, y in series["points"]:
                writer.writerow([series["name"], round(x, 6), round(y, 6)])
    (out_dir / "figure.svg").write_text(render_svg(meta, results), encoding="utf-8")
    result = {
        "case_id": meta.get("case_id", "unspecified"),
        "status": "complete",
        "image": {"width": width, "height": height},
        "calibration": {"plot_box": meta["plot_box"], "x_axis": meta["x_axis"], "y_axis": meta["y_axis"]},
        "series_summary": [{"name": s["name"], "kind": s["kind"], "points": len(s["points"]),
                            "x_range": [round(min(p[0] for p in s["points"]), 6), round(max(p[0] for p in s["points"]), 6)] if s["points"] else None,
                            "y_range": [round(min(p[1] for p in s["points"]), 6), round(max(p[1] for p in s["points"]), 6)] if s["points"] else None}
                           for s in results],
        "warnings": warnings,
        "files": {"data": "data.csv", "figure": "figure.svg"},
        "notes": "Values are visual estimates digitized from the image, not the original measurement record; the bitmap is not embedded in the SVG.",
    }
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "complete", "series": {s["name"]: len(s["points"]) for s in results},
                      "warnings": warnings}, ensure_ascii=False))


if __name__ == "__main__":
    main()
