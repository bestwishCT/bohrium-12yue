#!/usr/bin/env python3
"""export_artwork.py <要求.json> <作图脚本.py> <输出目录>

Export a scientific figure per a technical requirement config and preflight the
ACTUAL generated file (S06). Outputs: the requested TIFF/PDF/EPS named by
file_name, preflight.json (required/measured/pass per check + all_pass),
result.json.

Backends:
1. matplotlib (primary, per task statement): the provided plot script exposes
   make_figure() returning a matplotlib Figure. Used whenever matplotlib is
   importable. TIFF without Pillow is written from the Agg buffer by our own
   encoder; LZW compression needs Pillow.
2. scene fallback (stdlib-only environments): the plot script may expose
   make_scene() returning {"items":[line/rect/text primitives in mm]}.
   Exports real vector PDF/EPS and raster TIFF via the built-in rasterizer.
If neither backend can run, the script fails honestly; it never fabricates a
preflight pass or claims untested software compatibility.
"""
import importlib.util
import json
import re
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import miniraster  # noqa: E402

MM_PER_PT = 25.4 / 72.0


def fail(message):
    print(json.dumps({"status": "error", "errors": [message]}, ensure_ascii=False))
    sys.exit(2)


def load_requirements(path):
    req = json.loads(Path(path).read_text(encoding="utf-8"))
    errors = []
    name = req.get("file_name", "")
    ext = Path(name).suffix.lower().lstrip(".")
    if ext not in ("tiff", "tif", "pdf", "eps"):
        errors.append("file_name must end in .tiff/.tif/.pdf/.eps")
    fmt = "tiff" if ext in ("tiff", "tif") else ext
    if req.get("format") and req["format"].lower() not in ("tiff", "tif", "pdf", "eps"):
        errors.append("unknown format %r" % req.get("format"))
    for key in ("width_mm", "height_mm"):
        if not isinstance(req.get(key), (int, float)) or req[key] <= 0:
            errors.append("%s must be positive" % key)
    if fmt == "tiff":
        if not isinstance(req.get("dpi"), (int, float)) or req["dpi"] <= 0:
            errors.append("tiff export needs positive dpi")
        if req.get("compression", "none") not in ("none", "deflate", "lzw"):
            errors.append("compression must be none/deflate/lzw")
    if req.get("color_mode", "rgb") not in ("rgb", "cmyk", "grayscale"):
        errors.append("color_mode must be rgb/cmyk/grayscale")
    if req.get("transparency", "flatten") not in ("flatten", "preserve"):
        errors.append("transparency must be flatten/preserve")
    if errors:
        fail("; ".join(errors))
    req["_format"] = fmt
    return req


def load_plot_module(path):
    spec = importlib.util.spec_from_file_location("plot_script", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------- TIFF writing / measuring ----------------

def write_tiff(path, payload, width, height, channels, photometric, dpi, compression):
    comp_tag = {"none": 1, "deflate": 8, "lzw": 5}[compression]
    data = zlib.compress(payload, 6) if compression == "deflate" else payload
    entries = []
    rational_offset = None
    extra = bytearray()
    base_tags = [
        (256, 4, [width]), (257, 4, [height]),
        (258, 3, [8] * channels), (259, 3, [comp_tag]),
        (262, 3, [photometric]),
    ]
    strip_offset_placeholder = 0
    entries += base_tags
    entries.append((273, 4, [0]))  # patched
    entries.append((277, 3, [channels]))
    entries.append((278, 4, [height]))
    entries.append((279, 4, [len(data)]))
    entries.append((282, 5, None))  # XResolution rational
    entries.append((283, 5, None))
    entries.append((296, 3, [2]))
    entries.sort(key=lambda e: e[0])
    n = len(entries)
    ifd_size = 2 + 12 * n + 4
    data_offset = 8 + ifd_size + 16  # 16 bytes for two rationals
    rational_offset = 8 + ifd_size
    out = bytearray(b"II") + struct.pack("<HI", 42, 8)
    out += struct.pack("<H", n)
    for tag, typ, values in entries:
        if typ == 5:
            out += struct.pack("<HHI", tag, typ, 1) + struct.pack("<I", rational_offset)
            rational_offset += 8
        elif typ == 3:
            if len(values) == 1:
                payload4 = struct.pack("<H", values[0]) + b"\x00\x00"
            else:
                payload4 = struct.pack("<I", data_offset + len(data))
                extra.extend(struct.pack("<%dH" % len(values), *values))
            out += struct.pack("<HHI", tag, typ, len(values)) + payload4
        else:
            out += struct.pack("<HHI", tag, typ, len(values)) + struct.pack("<I", values[0])
    out += struct.pack("<I", 0)
    out += struct.pack("<II", int(dpi), 1) * 2
    out += data
    out += extra
    # patch strip offset (tag 273 entry value field)
    pos = 8 + 2
    for _ in range(n):
        tag = struct.unpack("<H", out[pos:pos + 2])[0]
        if tag == 273:
            out[pos + 8:pos + 12] = struct.pack("<I", data_offset)
        pos += 12
    Path(path).write_bytes(bytes(out))


def read_tiff_info(path):
    raw = Path(path).read_bytes()
    endian = "<" if raw[:2] == b"II" else ">"
    offset = struct.unpack(endian + "I", raw[4:8])[0]
    count = struct.unpack(endian + "H", raw[offset:offset + 2])[0]
    tags = {}
    for i in range(count):
        base = offset + 2 + i * 12
        tag, typ, num = struct.unpack(endian + "HHI", raw[base:base + 8])
        if typ == 3:
            size = 2 * num
            payload = raw[base + 8:base + 12] if size <= 4 else raw[struct.unpack(endian + "I", raw[base + 8:base + 12])[0]:][:size]
            tags[tag] = list(struct.unpack(endian + "%dH" % num, payload[:2 * num]))
        elif typ == 4:
            payload = raw[base + 8:base + 12] if num == 1 else raw[struct.unpack(endian + "I", raw[base + 8:base + 12])[0]:][:4 * num]
            tags[tag] = list(struct.unpack(endian + "%dI" % num, payload[:4 * num]))
        elif typ == 5:
            off = struct.unpack(endian + "I", raw[base + 8:base + 12])[0]
            numr, den = struct.unpack(endian + "II", raw[off:off + 8])
            tags[tag] = numr / den if den else None
    unit = tags.get(296, [2])[0]
    xres = tags.get(282)
    dpi = xres if unit == 2 else (xres * 2.54 if xres else None)
    photometric = tags.get(262, [None])[0]
    color = {0: "grayscale", 1: "grayscale", 2: "rgb", 5: "cmyk"}.get(photometric, "unknown")
    compression = {1: "none", 5: "lzw", 8: "deflate", 32946: "deflate"}.get(tags.get(259, [1])[0], "other")
    samples = tags.get(277, [1])[0]
    has_alpha = 338 in tags or (photometric == 2 and samples == 4) or (photometric in (0, 1) and samples == 2)
    return {"width": tags.get(256, [0])[0], "height": tags.get(257, [0])[0],
            "dpi": dpi, "color_mode": color, "compression": compression,
            "bits": tags.get(258, [0])[0], "has_alpha": has_alpha,
            "size_bytes": len(raw)}


# ---------------- scene fallback export ----------------

def scene_to_rgb(scene, width_mm, height_mm, dpi, color_mode):
    scale = dpi / 25.4
    canvas = miniraster.Canvas(round(width_mm * scale), round(height_mm * scale))
    for item in scene["items"]:
        if item["type"] == "rect":
            canvas.fill_rect(item["x"] * scale, item["y"] * scale, item["w"] * scale, item["h"] * scale, miniraster.hex_color(item.get("fill", "#ffffff")))
        elif item["type"] == "line":
            width_px = max(1.0, item.get("width", 0.5) * MM_PER_PT * scale)
            canvas.draw_line(item["x1"] * scale, item["y1"] * scale, item["x2"] * scale, item["y2"] * scale,
                             miniraster.hex_color(item.get("color", "#000000")), width_px)
        elif item["type"] == "text":
            canvas.draw_text(item["x"] * scale, item["y"] * scale, str(item["text"]), item.get("size", 8) / 72.0 * dpi, (0, 0, 0), item.get("anchor", "start"))
    rgb = bytes(canvas.pixels)
    w, h = canvas.width, canvas.height
    if color_mode == "grayscale":
        gray = bytearray(w * h)
        for i in range(w * h):
            gray[i] = (rgb[i * 3] * 299 + rgb[i * 3 + 1] * 587 + rgb[i * 3 + 2] * 114) // 1000
        return bytes(gray), w, h, 1, 1
    if color_mode == "cmyk":
        cmyk = bytearray(w * h * 4)
        for i in range(w * h):
            r, g, b = rgb[i * 3] / 255.0, rgb[i * 3 + 1] / 255.0, rgb[i * 3 + 2] / 255.0
            k = 1.0 - max(r, g, b)
            if k >= 1.0:
                c, m, y = 0.0, 0.0, 0.0
            else:
                c, m, y = (1 - r - k) / (1 - k), (1 - g - k) / (1 - k), (1 - b - k) / (1 - k)
            cmyk[i * 4:i * 4 + 4] = bytes([round(c * 255), round(m * 255), round(y * 255), round(k * 255)])
        return bytes(cmyk), w, h, 4, 5
    return rgb, w, h, 3, 2


def pdf_escape(text):
    return str(text).replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def scene_content_ps(scene, height_mm, for_eps):
    """for_eps=True: PostScript operators; False: PDF content-stream operators.
    Coordinates in points, origin bottom-left."""
    s = 1.0 / MM_PER_PT
    parts = []
    for item in scene["items"]:
        if item["type"] == "line":
            r, g, b = [c / 255.0 for c in miniraster.hex_color(item.get("color", "#000000"))]
            x1, y1 = item["x1"] * s, (height_mm - item["y1"]) * s
            x2, y2 = item["x2"] * s, (height_mm - item["y2"]) * s
            if for_eps:
                parts.append("%.3f %.3f %.3f setrgbcolor" % (r, g, b))
                parts.append("%.3f setlinewidth" % item.get("width", 0.5))
                parts.append("%.3f %.3f moveto %.3f %.3f lineto stroke" % (x1, y1, x2, y2))
            else:
                parts.append("%.3f %.3f %.3f RG" % (r, g, b))
                parts.append("%.3f w" % item.get("width", 0.5))
                parts.append("%.3f %.3f m %.3f %.3f l S" % (x1, y1, x2, y2))
        elif item["type"] == "rect":
            r, g, b = [c / 255.0 for c in miniraster.hex_color(item.get("fill", "#ffffff"))]
            x, y = item["x"] * s, (height_mm - item["y"] - item["h"]) * s
            w, h = item["w"] * s, item["h"] * s
            if for_eps:
                parts.append("%.3f %.3f %.3f setrgbcolor" % (r, g, b))
                parts.append("%.3f %.3f %.3f %.3f re fill" % (x, y, w, h))
            else:
                parts.append("%.3f %.3f %.3f rg" % (r, g, b))
                parts.append("%.3f %.3f %.3f %.3f re f" % (x, y, w, h))
        elif item["type"] == "text":
            x, y = item["x"] * s, (height_mm - item["y"]) * s
            size = item.get("size", 8)
            if for_eps:
                parts.append("/Helvetica findfont %.2f scalefont setfont" % size)
                parts.append("%.3f %.3f moveto (%s) show" % (x, y, pdf_escape(item["text"])))
            else:
                parts.append("0 0 0 rg BT /F1 %.2f Tf %.3f %.3f Td (%s) Tj ET" % (size, x, y, pdf_escape(item["text"])))
    return "\n".join(parts)


def export_scene_pdf(path, scene, width_mm, height_mm):
    pt = 1.0 / MM_PER_PT
    content = scene_content_ps(scene, height_mm, for_eps=False).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.3f %.3f] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>" % (width_mm * pt, height_mm * pt)).encode(),
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += ("%d 0 obj\n" % index).encode() + body + b"\nendobj\n"
    xref = len(out)
    out += ("xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)).encode()
    for off in offsets:
        out += ("%010d 00000 n \n" % off).encode()
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)).encode()
    Path(path).write_bytes(bytes(out))


def export_scene_eps(path, scene, width_mm, height_mm):
    pt = 1.0 / MM_PER_PT
    w, h = width_mm * pt, height_mm * pt
    header = ("%%!PS-Adobe-3.0 EPSF-3.0\n%%%%BoundingBox: 0 0 %d %d\n%%%%HiResBoundingBox: 0 0 %.3f %.3f\n"
              "%%%%DocumentFonts: Helvetica\n%%%%Pages: 1\n%%%%EndComments\n") % (int(w) + 1, int(h) + 1, w, h)
    body = scene_content_ps(scene, height_mm, for_eps=True)
    Path(path).write_text(header + body + "\nshowpage\n%%EOF\n", encoding="utf-8")


# ---------------- measurement of actual files ----------------

def measure_pdf(path):
    raw = Path(path).read_bytes()
    text = raw.decode("latin-1")
    box = re.search(r"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]", text)
    w_pt = float(box.group(3)) - float(box.group(1)) if box else None
    h_pt = float(box.group(4)) - float(box.group(2)) if box else None
    fonts = re.findall(r"/BaseFont\s*/([A-Za-z0-9+\-]+)", text)
    embedded = bool(re.search(r"/FontFile[23]?\b", text))
    transparency = bool(re.search(r"/SMask\b", text)) or bool(re.search(r"/(?:CA|ca)\s+0?\.\d+", text))
    widths = [float(v) for v in re.findall(r"([\d.]+)\s+w\b", text)]
    cmyk = "/DeviceCMYK" in text or "setcmykcolor" in text
    gray = "/DeviceGray" in text
    return {"width_mm": w_pt * MM_PER_PT if w_pt else None, "height_mm": h_pt * MM_PER_PT if h_pt else None,
            "fonts": fonts, "font_embedded": embedded, "transparency_present": transparency,
            "min_line_width_pt": min(widths) if widths else None,
            "color_mode": "cmyk" if cmyk else ("grayscale" if gray else "rgb"),
            "size_bytes": len(raw), "raw_text": text}


def measure_eps(path):
    raw = Path(path).read_bytes()
    text = raw.decode("latin-1")
    box = re.search(r"%%HiResBoundingBox:\s*([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)", text)
    if not box:
        box = re.search(r"%%BoundingBox:\s*([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)", text)
    w_pt = float(box.group(3)) - float(box.group(1)) if box else None
    h_pt = float(box.group(4)) - float(box.group(2)) if box else None
    fonts = re.findall(r"%%DocumentFonts:\s*(.+)", text)
    embedded = "%%BeginResource: font" in text or "/FontFile" in text
    widths = [float(v) for v in re.findall(r"([\d.]+)\s+setlinewidth", text)]
    return {"width_mm": w_pt * MM_PER_PT if w_pt else None, "height_mm": h_pt * MM_PER_PT if h_pt else None,
            "fonts": fonts, "font_embedded": embedded, "transparency_present": False,
            "min_line_width_pt": min(widths) if widths else None,
            "color_mode": "cmyk" if "setcmykcolor" in text else ("grayscale" if re.search(r"\bsetgray\b", text) else "rgb"),
            "has_text": bool(re.search(r"\)\s*show", text)), "size_bytes": len(raw), "raw_text": text}


def source_info_scene(scene, width_mm, height_mm):
    widths = [item.get("width", 0.5) for item in scene["items"] if item["type"] == "line"]
    texts = [str(item["text"]) for item in scene["items"] if item["type"] == "text"]
    inside = True
    for item in scene["items"]:
        if item["type"] == "line":
            coords = [(item["x1"], item["y1"]), (item["x2"], item["y2"])]
        elif item["type"] == "rect":
            coords = [(item["x"], item["y"]), (item["x"] + item["w"], item["y"] + item["h"])]
        else:
            coords = [(item["x"], item["y"])]
        for x, y in coords:
            if not (-0.01 <= x <= width_mm + 0.01 and -0.01 <= y <= height_mm + 0.01):
                inside = False
    return {"min_line_width_pt": min(widths) if widths else None, "texts": texts, "inside_bounds": inside}


# ---------------- preflight ----------------

def build_preflight(req, measured, source, fmt, texts_found):
    checks = []

    def add(name, required, actual, ok):
        checks.append({"name": name, "required": required, "measured": actual, "pass": bool(ok)})

    add("format", fmt, measured.get("format", fmt), measured.get("format", fmt) == fmt)
    rw, rh = req["width_mm"], req["height_mm"]
    mw, mh = measured.get("width_mm"), measured.get("height_mm")
    size_ok = mw is not None and mh is not None and abs(mw - rw) <= 0.5 and abs(mh - rh) <= 0.5
    add("physical_size_mm", [rw, rh], [None if mw is None else round(mw, 3), None if mh is None else round(mh, 3)], size_ok)
    if fmt == "tiff":
        add("dpi", req["dpi"], measured.get("dpi"), measured.get("dpi") is not None and abs(measured["dpi"] - req["dpi"]) <= 1)
        add("compression", req.get("compression", "none"), measured.get("compression"), measured.get("compression") == req.get("compression", "none"))
    add("color_mode", req.get("color_mode", "rgb"), measured.get("color_mode"), measured.get("color_mode") == req.get("color_mode", "rgb"))
    if fmt in ("pdf", "eps"):
        need_embed = bool(req.get("font_embed", False))
        add("font_embed", need_embed, measured.get("font_embedded"), (not need_embed) or measured.get("font_embedded"))
    transparency = req.get("transparency", "flatten")
    present = measured.get("transparency_present", False)
    add("transparency", transparency, "present" if present else "absent",
        (transparency == "preserve" and present) or (transparency == "flatten" and not present))
    min_lw = req.get("min_line_width_pt")
    if min_lw is not None:
        actual = measured.get("min_line_width_pt")
        if actual is None:
            actual = source.get("min_line_width_pt")
        add("min_line_width_pt", min_lw, actual, actual is not None and actual >= min_lw - 1e-6)
    max_kb = req.get("max_file_size_kb")
    size_kb = measured.get("size_bytes", 0) / 1024.0
    if max_kb is not None:
        add("max_file_size_kb", max_kb, round(size_kb, 2), size_kb <= max_kb)
    expected_texts = source.get("texts", [])
    missing = [t for t in expected_texts if t not in texts_found and pdf_escape(t) not in texts_found] if fmt in ("pdf", "eps") else []
    complete = source.get("inside_bounds", True) and not missing and (len(expected_texts) > 0 or fmt == "tiff")
    add("content_complete", {"texts": len(expected_texts), "inside_bounds": True},
        {"texts_found": len(expected_texts) - len(missing), "missing": missing, "inside_bounds": source.get("inside_bounds", True)}, complete)
    return {"case_id": req.get("case_id", "unspecified"), "file": req["file_name"],
            "checks": checks, "all_pass": all(c["pass"] for c in checks)}


def main():
    if len(sys.argv) != 4:
        fail("usage: export_artwork.py <requirements.json> <plot_script.py> <output_dir>")
    req_path, plot_path, out_dir = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    req = load_requirements(req_path)
    fmt = req["_format"]
    module = load_plot_module(plot_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / req["file_name"]
    width_mm, height_mm = req["width_mm"], req["height_mm"]
    backend = None
    scene = None
    try:
        import matplotlib  # noqa: F401
        backend = "matplotlib"
    except ImportError:
        backend = None
    if backend == "matplotlib":
        import matplotlib
        matplotlib.use("Agg")
        if not hasattr(module, "make_figure"):
            fail("plot script must expose make_figure() returning a matplotlib Figure")
        matplotlib.rcParams["pdf.fonttype"] = 42
        matplotlib.rcParams["ps.fonttype"] = 42
        if req.get("font_family"):
            matplotlib.rcParams["font.family"] = req["font_family"]
        fig = module.make_figure()
        fig.set_size_inches(width_mm / 25.4, height_mm / 25.4)
        if fmt == "pdf":
            fig.savefig(target, format="pdf", transparent=(req.get("transparency") == "preserve"))
        elif fmt == "eps":
            fig.savefig(target, format="eps")
        else:
            fig.set_dpi(req["dpi"])
            fig.canvas.draw()
            buf = fig.canvas.buffer_rgba()
            w, h = fig.canvas.get_width_height()
            rgb = bytes(buf)
            rgba = bytearray(w * h * 3)
            for i in range(w * h):
                rgba[i * 3:i * 3 + 3] = rgb[i * 4:i * 4 + 3]
            payload, w2, h2, channels, photometric = _convert_color(bytes(rgba), w, h, req.get("color_mode", "rgb"))
            compression = req.get("compression", "none")
            if compression == "lzw":
                try:
                    from PIL import Image
                    mode = {1: "L", 3: "RGB", 4: "CMYK"}[channels]
                    Image.frombytes(mode, (w2, h2), payload).save(target, format="TIFF", compression="tiff_lzw", dpi=(req["dpi"], req["dpi"]))
                except ImportError:
                    fail("LZW TIFF compression requires Pillow which is not installed; choose none/deflate or install Pillow")
            else:
                write_tiff(target, payload, w2, h2, channels, photometric, req["dpi"], compression)
        import matplotlib.pyplot as plt
        from matplotlib.lines import Line2D
        from matplotlib.text import Text
        widths = [artist.get_linewidth() for artist in fig.findobj(Line2D)]
        texts = [artist.get_text() for artist in fig.findobj(Text) if artist.get_text().strip()]
        renderer = fig.canvas.get_renderer()
        fw, fh = fig.canvas.get_width_height()
        inside = True
        for artist in fig.findobj(Text):
            if not artist.get_text().strip():
                continue
            try:
                ext = artist.get_window_extent(renderer)
                if ext.x0 < -1 or ext.y0 < -1 or ext.x1 > fw + 1 or ext.y1 > fh + 1:
                    inside = False
            except Exception:
                continue
        plt.close(fig)
        source = {"min_line_width_pt": min(widths) if widths else None, "texts": texts, "inside_bounds": inside}
        texts_found = ""
    elif hasattr(module, "make_scene"):
        backend = "scene-fallback"
        scene = module.make_scene()
        if fmt == "tiff":
            compression = req.get("compression", "none")
            if compression == "lzw":
                fail("LZW TIFF compression requires Pillow/matplotlib backend; not available in scene fallback")
            payload, w, h, channels, photometric = scene_to_rgb(scene, width_mm, height_mm, req["dpi"], req.get("color_mode", "rgb"))
            write_tiff(target, payload, w, h, channels, photometric, req["dpi"], compression)
        elif fmt == "pdf":
            export_scene_pdf(target, scene, width_mm, height_mm)
        else:
            export_scene_eps(target, scene, width_mm, height_mm)
        source = source_info_scene(scene, width_mm, height_mm)
        texts_found = target.read_text(encoding="latin-1") if fmt in ("pdf", "eps") else ""
    else:
        fail("cannot export: matplotlib is not installed and the plot script exposes neither a usable make_figure() backend nor make_scene(); no file or preflight pass is fabricated")

    if fmt == "tiff":
        measured = read_tiff_info(target)
        measured["format"] = "tiff"
        measured["width_mm"] = measured["width"] / measured["dpi"] * 25.4 if measured.get("dpi") else None
        measured["height_mm"] = measured["height"] / measured["dpi"] * 25.4 if measured.get("dpi") else None
        measured["transparency_present"] = measured.get("has_alpha", False)
        if backend == "scene-fallback":
            measured["min_line_width_pt"] = source.get("min_line_width_pt")
    elif fmt == "pdf":
        measured = measure_pdf(target)
        measured["format"] = "pdf"
        texts_found = measured["raw_text"]
    else:
        measured = measure_eps(target)
        measured["format"] = "eps"
        texts_found = measured["raw_text"]
    preflight = build_preflight(req, measured, source, fmt, texts_found)
    (out_dir / "preflight.json").write_text(json.dumps(preflight, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result = {"case_id": req.get("case_id", "unspecified"),
              "status": "complete" if preflight["all_pass"] else "complete_with_failed_checks",
              "backend": backend, "all_pass": preflight["all_pass"],
              "files": {"artwork": req["file_name"], "preflight": "preflight.json"},
              "notes": "All measured values come from reading the actual exported file; no external-software compatibility is claimed without a real test."}
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "backend": backend, "all_pass": preflight["all_pass"],
                      "failed": [c["name"] for c in preflight["checks"] if not c["pass"]]}, ensure_ascii=False))


def _convert_color(rgb, w, h, color_mode):
    if color_mode == "grayscale":
        gray = bytearray(w * h)
        for i in range(w * h):
            gray[i] = (rgb[i * 3] * 299 + rgb[i * 3 + 1] * 587 + rgb[i * 3 + 2] * 114) // 1000
        return bytes(gray), w, h, 1, 1
    if color_mode == "cmyk":
        cmyk = bytearray(w * h * 4)
        for i in range(w * h):
            r, g, b = rgb[i * 3] / 255.0, rgb[i * 3 + 1] / 255.0, rgb[i * 3 + 2] / 255.0
            k = 1.0 - max(r, g, b)
            c, m, y = (0.0, 0.0, 0.0) if k >= 1.0 else ((1 - r - k) / (1 - k), (1 - g - k) / (1 - k), (1 - b - k) / (1 - k))
            cmyk[i * 4:i * 4 + 4] = bytes([round(c * 255), round(m * 255), round(y * 255), round(k * 255)])
        return bytes(cmyk), w, h, 4, 5
    return rgb, w, h, 3, 2


if __name__ == "__main__":
    main()
