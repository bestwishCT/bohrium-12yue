#!/usr/bin/env python3
"""Synthetic positive/negative regression for make_figure.py (stdlib only).

Writes real 16-bit multi-page TIFFs, runs the montage script, and asserts
display-range sharing, pseudocolor/merge pixel values, scale-bar math,
aspect preservation and 300 dpi PNG metadata against known synthetic truth.
"""
import base64
import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/make_figure.py"
SVG = "{http://www.w3.org/2000/svg}"
XLINK = "{http://www.w3.org/1999/xlink}"
W, H = 64, 48


def write_tiff(path, pages, description=None):
    """Little-endian classic TIFF, uncompressed 16-bit gray, one strip/page."""
    out = bytearray(b"II")
    out += struct.pack("<HI", 42, 8)
    next_offsets = []
    for pi, values in enumerate(pages):
        data_offset = len(out)
        out += struct.pack("<%dH" % (W * H), *values)
        if len(out) % 2:
            out += b"\x00"
        ifd_offset = len(out)
        next_offsets.append(ifd_offset)
        entries = []
        desc_offset = None
        if description is not None and pi == 0:
            desc_bytes = description.encode() + b"\x00"
            desc_offset = ifd_offset + 2 + 12 * 10 + 4
            if len(desc_bytes) % 2:
                desc_bytes += b"\x00"
        entries.append((256, 4, 1, struct.pack("<I", W)))
        entries.append((257, 4, 1, struct.pack("<I", H)))
        entries.append((258, 3, 1, struct.pack("<H", 16) + b"\x00\x00"))
        entries.append((259, 3, 1, struct.pack("<H", 1) + b"\x00\x00"))
        entries.append((262, 3, 1, struct.pack("<H", 1) + b"\x00\x00"))
        if desc_offset is not None:
            entries.append((270, 2, len(desc_bytes), struct.pack("<I", desc_offset)))
        else:
            entries.append((270, 2, 1, b"\x00\x00\x00\x00"))
        entries.append((273, 4, 1, struct.pack("<I", data_offset)))
        entries.append((277, 3, 1, struct.pack("<H", 1) + b"\x00\x00"))
        entries.append((278, 4, 1, struct.pack("<I", H)))
        entries.append((279, 4, 1, struct.pack("<I", W * H * 2)))
        out += struct.pack("<H", len(entries))
        for tag, typ, num, payload in entries:
            out += struct.pack("<HHI", tag, typ, num) + payload
        out += struct.pack("<I", 0)  # patched below
        if desc_offset is not None:
            assert len(out) == desc_offset
            out += desc_bytes
    for pi, ifd_offset in enumerate(next_offsets):
        next_val = next_offsets[pi + 1] if pi + 1 < len(next_offsets) else 0
        pos = ifd_offset + 2 + 12 * 10
        out[pos:pos + 4] = struct.pack("<I", next_val)
    out[4:8] = struct.pack("<I", next_offsets[0])
    path.write_bytes(bytes(out))


def make_values(bg, spot, spot_xy):
    values = [bg] * (W * H)
    values[spot_xy[1] * W + spot_xy[0]] = spot
    return values


def config(**overrides):
    base = {
        "case_id": "synthetic-fluor-001",
        "samples": [{"name": "Control", "file": "control.tif"}, {"name": "Treat", "file": "treat.tif"}],
        "channels": [{"name": "DAPI", "color": "#0000ff", "page": 0}, {"name": "GFP", "color": "#00ff00", "page": 1}],
        "merge": True,
        "scale_bar": {"length": 10, "unit": "um"},
        "panel_width_mm": 30,
    }
    base.update(overrides)
    return base


OME = ('<OME xmlns="http://www.openmicroscopy.org/Schemas/OME/2016-06"><Image><Pixels '
       'SizeX="64" SizeY="48" SizeC="2" Type="uint16" PhysicalSizeX="325" PhysicalSizeXUnit="nm"/></Image></OME>')


def build_input(path, with_metadata=True, pixel_unit="um", bit_depth=16):
    path.mkdir(parents=True, exist_ok=True)
    control = [make_values(100, 2000, (10, 10)), make_values(50, 4000, (20, 20))]
    treat = [make_values(200, 3000, (10, 10)), make_values(100, 2000, (20, 20))]
    write_tiff(path / "control.tif", control)
    write_tiff(path / "treat.tif", treat, description=OME if with_metadata else None)
    if with_metadata:
        (path / "control.json").write_text(json.dumps({
            "physical_pixel_size": {"value": 0.325, "unit": pixel_unit},
            "bit_depth": bit_depth, "width": W, "height": H}), encoding="utf-8")
    (path / "figure.json").write_text(json.dumps(config()), encoding="utf-8")
    return path


def run(in_dir, out_dir, expected=0):
    done = subprocess.run([sys.executable, str(SCRIPT), str(in_dir), str(out_dir)], text=True, capture_output=True)
    if done.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s%s" % (expected, done.returncode, done.stdout, done.stderr))
    return json.loads(done.stdout)


def decode_png(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    offset = 8
    width = height = None
    idat = bytearray()
    ppm = None
    while offset < len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        tag = data[offset + 4:offset + 8]
        body = data[offset + 8:offset + 8 + length]
        if tag == b"IHDR":
            width, height = struct.unpack(">II", body[:8])
        elif tag == b"pHYs":
            ppm = struct.unpack(">I", body[:4])[0]
        elif tag == b"IDAT":
            idat.extend(body)
        offset += 12 + length
    raw = zlib.decompress(bytes(idat))
    stride = width * 3
    pixels = []
    for y in range(height):
        assert raw[y * (stride + 1)] == 0
        row = raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)]
        pixels.append([tuple(row[x * 3:x * 3 + 3]) for x in range(width)])
    return width, height, ppm, pixels


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="reg-", dir=ROOT) as tmp:
        work = Path(tmp)
        in_dir = build_input(work / "in")
        out = work / "out"
        run(in_dir, out)
        info = json.loads((out / "figure_info.json").read_text(encoding="utf-8"))
        assert info["display_ranges"] == {"DAPI": [100, 3000], "GFP": [50, 4000]}
        assert info["display_range_source"] == {"DAPI": "data_shared_minmax", "GFP": "data_shared_minmax"}
        for sample in info["samples"]:
            assert sample["bit_depth"] == 16 and sample["width"] == W and sample["height"] == H
            assert abs(sample["physical_pixel_size_um"] - 0.325) < 1e-9
            assert abs(sample["scale_bar_px"] - 10 / 0.325) < 0.001
            assert abs(sample["panel_height_mm"] - 22.5) < 1e-6
        assert info["samples"][1]["metadata_source"] == "ome-xml"
        passed.append("shared per-channel display ranges, 16-bit read, nm->um conversion, aspect 30x22.5mm")

        tree = ET.parse(out / "figure.svg")
        images = list(tree.iter(SVG + "image"))
        assert len(images) == 6
        bars = list(tree.iter(SVG + "line"))
        bars = [b for b in bars if b.get("data-role") == "scalebar"]
        assert len(bars) == 6  # one scale bar on every panel (2 samples x 3 columns)
        for bar in bars:
            assert abs(float(bar.get("data-px")) - 30.769) < 0.01
            length = float(bar.get("x2")) - float(bar.get("x1"))
            assert abs(length - 30.769 * 30 / 64) < 0.01
        texts = [n.text for n in tree.iter(SVG + "text")]
        assert "DAPI" in texts and "GFP" in texts and "Merge" in texts
        assert "Control" in texts and "Treat" in texts and "10 um" in texts
        passed.append("SVG: 6 bitmap panels, editable labels, scale-bar length = 10um/0.325um exactly")

        def panel(sample, channel):
            for node in images:
                if node.get("data-sample") == sample and node.get("data-channel") == channel:
                    return decode_png(base64.b64decode(node.get(XLINK + "href").split(",", 1)[1]))
            raise AssertionError("panel not found")

        w, h, _, dapi = panel("Control", "DAPI")
        assert (w, h) == (W, H)  # full FOV, no crop
        assert dapi[10][10] == (0, 0, 167)  # (2000-100)/(3000-100)*255 = 167
        assert dapi[0][0] == (0, 0, 0)
        _, _, _, treat_dapi = panel("Treat", "DAPI")
        assert treat_dapi[10][10] == (0, 0, 255)  # same shared range, brighter sample
        _, _, _, merge = panel("Control", "Merge")
        assert merge[10][10] == (0, 0, 167) and merge[20][20] == (0, 255, 0)
        passed.append("pseudocolor + additive merge pixel values match shared-range math exactly")

        cw, ch, ppm, _ = decode_png((out / "figure.png").read_bytes())
        assert ppm == round(300 / 0.0254)
        assert cw == round(info["layout"]["total_width_mm"] * 300 / 25.4)
        passed.append("figure.png composite carries real 300 dpi pHYs metadata")

        pdf = (out / "figure.pdf").read_bytes()
        assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF")
        assert b"/FlateDecode" in pdf and b"/MediaBox" in pdf and b"/Helvetica" in pdf
        passed.append("figure.pdf is a real PDF with embedded images and text font")

        cfg = config(display_range={"DAPI": [0, 4000]})
        (in_dir / "figure.json").write_text(json.dumps(cfg), encoding="utf-8")
        out_cfg = work / "out_cfg"
        run(in_dir, out_cfg)
        info_cfg = json.loads((out_cfg / "figure_info.json").read_text(encoding="utf-8"))
        assert info_cfg["display_range_source"]["DAPI"] == "config"
        assert info_cfg["display_range_source"]["GFP"] == "data_shared_minmax"
        assert info_cfg["display_ranges"]["DAPI"] == [0, 4000]
        assert info_cfg["display_ranges"]["GFP"] == [50, 4000]
        tree2 = ET.parse(out_cfg / "figure.svg")
        for node in tree2.iter(SVG + "image"):
            if node.get("data-sample") == "Control" and node.get("data-channel") == "DAPI":
                _, _, _, px = decode_png(base64.b64decode(node.get(XLINK + "href").split(",", 1)[1]))
                assert px[10][10] == (0, 0, 128)  # 2000/4000*255 = 127.5 -> 128
        passed.append("config display_range overrides data min/max and changes pixels accordingly")

        empty = work / "empty"
        empty.mkdir()
        payload = run(empty, work / "o1", expected=2)
        assert any("figure.json" in e for e in payload["errors"])
        passed.append("empty input directory rejected")

        missing = build_input(work / "missing")
        (missing / "treat.tif").unlink()
        payload = run(missing, work / "o2", expected=2)
        assert any("missing" in e for e in payload["errors"])
        passed.append("missing sample TIFF rejected (no invented image)")

        nometa = build_input(work / "nometa", with_metadata=False)
        payload = run(nometa, work / "o3", expected=2)
        assert any("metadata" in e for e in payload["errors"])
        passed.append("missing physical pixel size metadata rejected (no guessed scale bar)")

        badbit = build_input(work / "badbit", bit_depth=8)
        payload = run(badbit, work / "o4", expected=2)
        assert any("bit depth" in e for e in payload["errors"])
        badunit = build_input(work / "badunit", pixel_unit="inch")
        payload = run(badunit, work / "o5", expected=2)
        assert any("unit" in e for e in payload["errors"])
        passed.append("metadata contradictions (bit depth, unknown unit) rejected, not silently converted")

        longbar = build_input(work / "longbar")
        cfg = config(scale_bar={"length": 100, "unit": "um"})
        (longbar / "figure.json").write_text(json.dumps(cfg), encoding="utf-8")
        payload = run(longbar, work / "o6", expected=2)
        assert any("longer than image" in e for e in payload["errors"])
        badrange = build_input(work / "badrange")
        cfg = config(display_range={"DAPI": [500, 500]})
        (badrange / "figure.json").write_text(json.dumps(cfg), encoding="utf-8")
        payload = run(badrange, work / "o7", expected=2)
        assert any("hi > lo" in e for e in payload["errors"])
        passed.append("oversized scale bar and degenerate display range rejected")

        (in_dir / "figure.json").write_text(json.dumps(config()), encoding="utf-8")
        first = hashlib.sha256((out / "figure_info.json").read_bytes()).hexdigest()
        run(in_dir, out)
        assert first == hashlib.sha256((out / "figure_info.json").read_bytes()).hexdigest()
        passed.append("repeat run byte-identical (deterministic)")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
