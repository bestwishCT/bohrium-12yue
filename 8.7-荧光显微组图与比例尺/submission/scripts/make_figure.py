#!/usr/bin/env python3
"""make_figure.py <输入目录> <输出目录>

Multi-channel fluorescence microscopy montage with scale bars (S03).
Input: figure.json + multi-page 16-bit grayscale TIFFs; metadata from OME-XML
(ImageDescription) or a sidecar JSON with the same stem.
Python 3.9+ stdlib (uncompressed TIFF); Pillow used only if preinstalled for
compressed TIFF. Deterministic; no network.

Outputs: figure.svg (bitmap panels + editable text), figure.pdf,
figure.png (300 dpi), figure_info.json, result.json.

Rules:
- Same channel uses ONE display range across all samples (config or shared
  data min/max); pseudocolor per channel; Merge = additive clamp.
- Scale bar length = physical length / physical pixel size, strictly.
- Full field of view and original aspect ratio are preserved; no cropping,
  no non-uniform stretching, no generative redraw of microscopy content.
"""
import base64
import json
import struct
import sys
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import miniraster  # noqa: E402

UNIT_TO_UM = {"um": 1.0, "µm": 1.0, "micron": 1.0, "microns": 1.0, "nm": 1e-3, "mm": 1e3}


def fail(message):
    print(json.dumps({"status": "error", "errors": [message]}, ensure_ascii=False))
    sys.exit(2)


def read_tiff(path):
    """Return list of pages: {width,height,bits,data(array of int),description}."""
    raw = Path(path).read_bytes()
    if raw[:2] == b"II":
        endian = "<"
    elif raw[:2] == b"MM":
        endian = ">"
    else:
        fail("%s: not a TIFF file" % path)
    magic, offset = struct.unpack(endian + "HI", raw[2:8])
    if magic != 42:
        fail("%s: not a classic TIFF (magic %d)" % (path, magic))
    type_size = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8}
    pages = []
    while offset:
        count = struct.unpack(endian + "H", raw[offset:offset + 2])[0]
        tags = {}
        for i in range(count):
            base = offset + 2 + i * 12
            tag, typ, num = struct.unpack(endian + "HHI", raw[base:base + 8])
            size = type_size.get(typ, 1) * num
            payload = raw[base + 8:base + 12] if size <= 4 else raw[struct.unpack(endian + "I", raw[base + 8:base + 12])[0]:][:size]
            if typ == 3:
                values = list(struct.unpack(endian + "%dH" % num, payload[:num * 2]))
            elif typ in (1, 4):
                fmt = "B" if typ == 1 else "I"
                values = list(struct.unpack(endian + "%d%s" % (num, fmt), payload[:num * type_size[typ]]))
            elif typ == 2:
                values = payload.split(b"\x00")[0].decode("utf-8", "replace")
            else:
                values = payload
            tags[tag] = values
        next_offset = struct.unpack(endian + "I", raw[offset + 2 + count * 12:offset + 6 + count * 12])[0]
        width = tags[256][0]
        height = tags[257][0]
        bits = tags.get(258, [1])[0]
        compression = tags.get(259, [1])[0]
        samples = tags.get(277, [1])[0]
        if compression != 1 or samples != 1:
            try:
                from PIL import Image  # optional fallback, only if preinstalled
            except ImportError:
                fail("%s: compressed/multi-sample TIFF needs Pillow which is not installed" % path)
            image = Image.open(path)
            pages = []
            for page in range(getattr(image, "n_frames", 1)):
                image.seek(page)
                gray = image.convert("I;16") if image.mode not in ("I;16", "I") else image
                w, h = gray.size
                data = list(gray.getdata())
                pages.append({"width": w, "height": h, "bits": 16, "data": data, "description": ""})
            return pages
        offsets = tags[273]
        counts = tags[279]
        rows_per_strip = tags.get(278, [height])[0]
        blob = bytearray()
        for off, cnt in zip(offsets, counts):
            blob.extend(raw[off:off + cnt])
        if bits != 16:
            fail("%s: expected 16-bit grayscale TIFF, got %d-bit" % (path, bits))
        if len(blob) < width * height * 2:
            fail("%s: truncated strip data" % path)
        data = list(struct.unpack(endian + "%dH" % (width * height), bytes(blob[:width * height * 2])))
        description = tags.get(270, "")
        pages.append({"width": width, "height": height, "bits": bits, "data": data,
                      "description": description if isinstance(description, str) else ""})
        offset = next_offset
    if not pages:
        fail("%s: no TIFF pages found" % path)
    return pages


def parse_ome(description):
    if not description or "<OME" not in description:
        return None
    try:
        root = ET.fromstring(description)
    except ET.ParseError:
        return None
    for node in root.iter():
        if node.tag.split("}")[-1] == "Pixels":
            attrs = node.attrib
            try:
                meta = {"width": int(attrs["SizeX"]), "height": int(attrs["SizeY"]),
                        "pixel_size": float(attrs["PhysicalSizeX"]),
                        "pixel_unit": attrs.get("PhysicalSizeXUnit", "um"),
                        "bit_depth": 16 if attrs.get("Type", "uint16") == "uint16" else None}
                if "PhysicalSizeY" in attrs and abs(float(attrs["PhysicalSizeY"]) - meta["pixel_size"]) > 1e-9:
                    fail("non-square pixels (PhysicalSizeX != PhysicalSizeY) are not supported; refusing to stretch")
                return meta
            except (KeyError, ValueError):
                return None
    return None


def load_metadata(tif_path, pages):
    sidecar = tif_path.with_suffix(".json")
    meta = None
    if sidecar.is_file():
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        psize = meta.get("physical_pixel_size") or {}
        meta = {"width": meta.get("width"), "height": meta.get("height"),
                "pixel_size": psize.get("value"), "pixel_unit": psize.get("unit"),
                "bit_depth": meta.get("bit_depth"), "source": "sidecar-json"}
    else:
        meta = parse_ome(pages[0]["description"])
        if meta:
            meta["source"] = "ome-xml"
    if meta is None or meta.get("pixel_size") is None:
        fail("%s: no physical pixel size metadata (need OME-XML or sidecar JSON)" % tif_path.name)
    unit = str(meta.get("pixel_unit", "")).lower()
    if unit not in UNIT_TO_UM:
        fail("%s: unknown pixel size unit %r (supported um/nm/mm)" % (tif_path.name, meta.get("pixel_unit")))
    meta["pixel_size_um"] = float(meta["pixel_size"]) * UNIT_TO_UM[unit]
    if meta["pixel_size_um"] <= 0:
        fail("%s: pixel size must be positive" % tif_path.name)
    if meta.get("bit_depth") is not None and meta["bit_depth"] != pages[0]["bits"]:
        fail("%s: metadata bit depth %s contradicts TIFF %d-bit (no silent guess)" % (tif_path.name, meta["bit_depth"], pages[0]["bits"]))
    if meta.get("width") and meta["width"] != pages[0]["width"]:
        fail("%s: metadata width %s contradicts TIFF %d" % (tif_path.name, meta["width"], pages[0]["width"]))
    return meta


def display_value(value, lo, hi):
    if hi <= lo:
        return 0
    return max(0, min(255, int(round((value - lo) / (hi - lo) * 255.0))))


def pseudocolor(pages, channel_pages, ranges, colors):
    """Return {channel_index: rgb bytes} plus merge rgb bytes."""
    w, h = pages[0]["width"], pages[0]["height"]
    channel_rgb = []
    for ci, page_index in enumerate(channel_pages):
        data = pages[page_index]["data"]
        lo, hi = ranges[ci]
        r, g, b = colors[ci]
        buf = bytearray(w * h * 3)
        for i, value in enumerate(data):
            v = display_value(value, lo, hi)
            buf[i * 3] = r * v // 255
            buf[i * 3 + 1] = g * v // 255
            buf[i * 3 + 2] = b * v // 255
        channel_rgb.append(bytes(buf))
    merge = bytearray(w * h * 3)
    for buf in channel_rgb:
        for i in range(len(merge)):
            merge[i] = min(255, merge[i] + buf[i])
    return channel_rgb, bytes(merge)


def esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def pdf_escape(text):
    return str(text).replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def build_pdf(path, page_w_pt, page_h_pt, images, texts, bars):
    """images: [(name, rgb, w, h, x_pt, y_pt, w_pt, h_pt)]; y from bottom."""
    objects = []
    n_img = len(images)
    content_parts = []
    for index, (name, rgb, w, h, x, y, wp, hp) in enumerate(images):
        content_parts.append("q %.3f 0 0 %.3f %.3f %.3f cm /Im%d Do Q" % (wp, hp, x, y, index))
    for x, y, w, h in bars:
        content_parts.append("1 1 1 rg %.3f %.3f %.3f %.3f re f" % (x, y, w, h))
    for x, y, size, text in texts:
        content_parts.append("0 0 0 rg BT /F1 %.2f Tf %.3f %.3f Td (%s) Tj ET" % (size, x, y, pdf_escape(text)))
    content = "\n".join(content_parts).encode("latin-1", "replace")
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = "3 0 R"
    objects.append(("<< /Type /Pages /Kids [%s] /Count 1 >>" % kids).encode())
    img_refs = " ".join("%d 0 R" % (6 + i) for i in range(n_img))
    objects.append(("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.3f %.3f] /Resources << /XObject << %s >> /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
                    % (page_w_pt, page_h_pt, " ".join("/Im%d %d 0 R" % (i, 6 + i) for i in range(n_img)))).encode())
    objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for name, rgb, w, h, *_ in images:
        compressed = zlib.compress(rgb, 6)
        header = ("<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n" % (w, h, len(compressed))).encode()
        objects.append(header + compressed + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += ("%d 0 obj\n" % index).encode() + body + b"\nendobj\n"
    xref_pos = len(out)
    out += ("xref\n0 %d\n" % (len(objects) + 1)).encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += ("%010d 00000 n \n" % off).encode()
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref_pos)).encode()
    Path(path).write_bytes(bytes(out))


def main():
    if len(sys.argv) != 3:
        fail("usage: make_figure.py <input_dir> <output_dir>")
    in_dir, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    config_path = in_dir / "figure.json"
    if not config_path.is_file():
        fail("input directory missing figure.json")
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    samples = cfg.get("samples")
    channels = cfg.get("channels")
    if not samples or not channels:
        fail("figure.json needs non-empty samples and channels")
    for channel in channels:
        if "name" not in channel or "color" not in channel:
            fail("channel entries need name and color")
    bar = cfg.get("scale_bar") or {}
    bar_unit = str(bar.get("unit", "um")).lower()
    if bar_unit not in UNIT_TO_UM or not isinstance(bar.get("length"), (int, float)) or bar["length"] <= 0:
        fail("scale_bar needs positive length and unit um/nm/mm")
    bar_um = bar["length"] * UNIT_TO_UM[bar_unit]
    colors = [miniraster.hex_color(c["color"]) for c in channels]
    channel_pages = [c.get("page", i) for i, c in enumerate(channels)]

    loaded = []
    for sample in samples:
        tif = in_dir / sample["file"]
        if not tif.is_file():
            fail("sample file missing: %s" % tif)
        pages = read_tiff(tif)
        if max(channel_pages) >= len(pages):
            fail("%s: channel page index exceeds TIFF page count %d" % (tif.name, len(pages)))
        meta = load_metadata(tif, pages)
        loaded.append({"name": sample["name"], "file": sample["file"], "pages": pages, "meta": meta})

    # ONE display range per channel across ALL samples
    ranges, range_source = [], {}
    configured = cfg.get("display_range") or {}
    for ci, channel in enumerate(channels):
        if channel["name"] in configured:
            lo, hi = configured[channel["name"]]
            if not (isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and hi > lo):
                fail("display_range[%s] must be numeric [lo, hi] with hi > lo" % channel["name"])
            range_source[channel["name"]] = "config"
        else:
            range_source[channel["name"]] = "data_shared_minmax"
            values = [v for item in loaded for v in item["pages"][channel_pages[ci]]["data"]]
            lo, hi = min(values), max(values)
            if hi == lo:
                hi = lo + 1
        ranges.append((lo, hi))

    panel_w_mm = float(cfg.get("panel_width_mm", 30))
    gap = 3.0
    left_label = 20.0
    header_h = 8.0
    col_names = [c["name"] for c in channels] + (["Merge"] if cfg.get("merge", True) else [])
    n_cols = len(col_names)
    panel_infos, row_heights = [], []
    for item in loaded:
        w, h = item["pages"][0]["width"], item["pages"][0]["height"]
        panel_h_mm = panel_w_mm * h / w  # aspect preserved exactly
        row_heights.append(panel_h_mm)
        channel_rgb, merge_rgb = pseudocolor(item["pages"], channel_pages, ranges, colors)
        panels = channel_rgb + ([merge_rgb] if cfg.get("merge", True) else [])
        bar_px = bar_um / item["meta"]["pixel_size_um"]
        if bar_px > w:
            fail("%s: scale bar %.2f px longer than image width %d" % (item["file"], bar_px, w))
        panel_infos.append({"item": item, "w": w, "h": h, "panels": panels,
                            "panel_h_mm": panel_h_mm, "bar_px": bar_px,
                            "bar_mm": bar_px * panel_w_mm / w})
    total_w = left_label + n_cols * panel_w_mm + (n_cols + 1) * gap
    total_h = header_h + sum(row_heights) + (len(row_heights) + 1) * gap

    def panel_origin(row, col):
        x = left_label + gap + col * (panel_w_mm + gap)
        y = header_h + gap + sum(row_heights[:row]) + row * gap
        return x, y

    out_dir.mkdir(parents=True, exist_ok=True)
    # ---- SVG (bitmap panels + editable text + vector scale bars) ----
    svg = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="%.2fmm" height="%.2fmm" viewBox="0 0 %.2f %.2f" font-family="Arial, Helvetica, sans-serif">' % (total_w, total_h, total_w, total_h),
           '<rect x="0" y="0" width="%.2f" height="%.2f" fill="#ffffff"/>' % (total_w, total_h)]
    for col, name in enumerate(col_names):
        x, _ = panel_origin(0, col)
        svg.append('<text x="%.2f" y="%.2f" font-size="3.2" text-anchor="middle">%s</text>' % (x + panel_w_mm / 2, header_h - 2, esc(name)))
    for row, info in enumerate(panel_infos):
        x0, y0 = panel_origin(row, 0)
        svg.append('<text x="%.2f" y="%.2f" font-size="3.2" text-anchor="end">%s</text>' % (left_label, y0 + info["panel_h_mm"] / 2, esc(info["item"]["name"])))
        for col, rgb in enumerate(info["panels"]):
            x, y = panel_origin(row, col)
            png = miniraster.png_bytes(info["w"], info["h"], rgb)
            href = "data:image/png;base64," + base64.b64encode(png).decode()
            svg.append('<image data-sample="%s" data-channel="%s" x="%.2f" y="%.2f" width="%.2f" height="%.2f" xlink:href="%s"/>' % (esc(info["item"]["name"]), esc(col_names[col]), x, y, panel_w_mm, info["panel_h_mm"], href))
            bx = x + panel_w_mm - info["bar_mm"] - 2.0
            by = y + info["panel_h_mm"] - 2.6
            svg.append('<line data-role="scalebar" data-sample="%s" data-px="%.3f" x1="%.3f" y1="%.3f" x2="%.3f" y2="%.3f" stroke="#ffffff" stroke-width="0.9"/>' % (esc(info["item"]["name"]), info["bar_px"], bx, by, bx + info["bar_mm"], by))
            svg.append('<text x="%.3f" y="%.3f" font-size="2.4" fill="#ffffff" text-anchor="middle">%s</text>' % (bx + info["bar_mm"] / 2, by - 0.8, esc("%g %s" % (bar["length"], bar.get("unit", "um")))))
    svg.append('</svg>')
    (out_dir / "figure.svg").write_text("\n".join(svg) + "\n", encoding="utf-8")

    # ---- PNG composite at 300 dpi ----
    dpi = 300
    scale = dpi / 25.4
    canvas = miniraster.Canvas(round(total_w * scale), round(total_h * scale))
    for col, name in enumerate(col_names):
        x, _ = panel_origin(0, col)
        canvas.draw_text((x + panel_w_mm / 2) * scale, (header_h - 2) * scale, name, 3.2 / 72 * dpi, (0, 0, 0), "middle")
    for row, info in enumerate(panel_infos):
        _, y0 = panel_origin(row, 0)
        canvas.draw_text(left_label * scale, (y0 + info["panel_h_mm"] / 2) * scale, info["item"]["name"], 3.2 / 72 * dpi, (0, 0, 0), "end")
        for col, rgb in enumerate(info["panels"]):
            x, y = panel_origin(row, col)
            canvas.blit(rgb, info["w"], info["h"], x * scale, y * scale, panel_w_mm * scale, info["panel_h_mm"] * scale)
            bx = x + panel_w_mm - info["bar_mm"] - 2.0
            by = y + info["panel_h_mm"] - 2.6
            canvas.fill_rect(bx * scale, (by - 0.45) * scale, info["bar_mm"] * scale, 0.9 * scale, (255, 255, 255))
            canvas.draw_text((bx + info["bar_mm"] / 2) * scale, (by - 0.8) * scale, "%g %s" % (bar["length"], bar.get("unit", "um")), 2.4 / 72 * dpi, (255, 255, 255), "middle")
    miniraster.save_png(out_dir / "figure.png", canvas, dpi=dpi)

    # ---- PDF (embedded panel images, vector bars, real text) ----
    pt = 72 / 25.4
    images, texts, bars_pdf = [], [], []
    for col, name in enumerate(col_names):
        x, _ = panel_origin(0, col)
        texts.append(((x + panel_w_mm / 2 - len(name) * 0.8) * pt, (total_h - header_h + 2) * pt, 3.2 * pt, name))
    for row, info in enumerate(panel_infos):
        _, y0 = panel_origin(row, 0)
        texts.append(((left_label - len(info["item"]["name"]) * 1.6 - 1) * pt, (total_h - y0 - info["panel_h_mm"] / 2) * pt, 3.2 * pt, info["item"]["name"]))
        for col, rgb in enumerate(info["panels"]):
            x, y = panel_origin(row, col)
            images.append(("Im%d" % len(images), rgb, info["w"], info["h"], x * pt, (total_h - y - info["panel_h_mm"]) * pt, panel_w_mm * pt, info["panel_h_mm"] * pt))
            bx = x + panel_w_mm - info["bar_mm"] - 2.0
            by = y + info["panel_h_mm"] - 2.6
            bars_pdf.append((bx * pt, (total_h - by - 0.45) * pt, info["bar_mm"] * pt, 0.9 * pt))
    build_pdf(out_dir / "figure.pdf", total_w * pt, total_h * pt, images, texts, bars_pdf)

    # ---- figure_info.json / result.json ----
    info = {
        "case_id": cfg.get("case_id", "unspecified"),
        "layout": {"rows": len(panel_infos), "cols": n_cols, "columns": col_names,
                   "panel_width_mm": panel_w_mm, "total_width_mm": round(total_w, 3), "total_height_mm": round(total_h, 3)},
        "channels": [{"name": c["name"], "color": c["color"], "page": channel_pages[i]} for i, c in enumerate(channels)],
        "display_range_source": range_source,
        "display_ranges": {channels[i]["name"]: list(ranges[i]) for i in range(len(channels))},
        "scale_bar": {"length": bar["length"], "unit": bar.get("unit", "um"), "length_um": bar_um},
        "samples": [{"name": p["item"]["name"], "file": p["item"]["file"],
                     "width": p["w"], "height": p["h"], "bit_depth": p["item"]["pages"][0]["bits"],
                     "physical_pixel_size_um": p["item"]["meta"]["pixel_size_um"],
                     "metadata_source": p["item"]["meta"]["source"],
                     "panel_height_mm": round(p["panel_h_mm"], 4),
                     "scale_bar_px": round(p["bar_px"], 3), "scale_bar_mm": round(p["bar_mm"], 4)} for p in panel_infos],
        "rules": "one display range per channel across samples; merge=additive clamp; full FOV and aspect preserved",
    }
    (out_dir / "figure_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = {"case_id": cfg.get("case_id", "unspecified"), "status": "complete",
              "files": {"figure_svg": "figure.svg", "figure_pdf": "figure.pdf", "figure_png": "figure.png", "figure_info": "figure_info.json"},
              "samples": len(panel_infos), "channels": len(channels), "warnings": [],
              "notes": "Microscopy panels remain bitmaps; SVG text is editable; scale bars computed from physical pixel size; no cropping or generative redraw."}
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "complete", "samples": len(panel_infos), "cols": n_cols,
                      "display_ranges": info["display_ranges"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
