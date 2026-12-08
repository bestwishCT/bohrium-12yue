#!/usr/bin/env python3
"""templatefit: apply a real master/layout-based template to a whole deck.

Subcommands
  maketemplate --spec template.json --out template.pptx
      Build a template pptx (master + layouts + theme + locked master shapes)
      from a text spec, so templates themselves are reviewable text resources.
  inspect  --template template.pptx --out report.json
      Report layouts, placeholder geometry, theme fonts/colors, locked shapes.
  fit      --deck start.pptx --template template.pptx --spec spec.json
           --out out.pptx --report report.json [--sources sources.json]
      Rebuild EVERY slide inside the template: copy master/layout/theme parts
      verbatim (real inheritance), bind each slide to a template layout, fill
      placeholders with a readable font ladder (no shrink below min_font),
      aspect-fit pictures, keep notes, drop locked-element overrides.
  check    --pptx out.pptx --template template.pptx --spec spec.json
           --result result.json [--sources sources.json]
      Audit inheritance byte-for-byte, full-deck coverage, locked elements,
      overflow/font ladder/hierarchy, picture aspect, notes, numeric fidelity
      and the result contract.

Python 3.9+, standard library only, deterministic, no network access.
"""
import argparse
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pptxio
import slidecore as core

q = pptxio.q
DEFAULT_LADDER = [2800, 2400, 2000, 1800, 1600, 1400]
DEFAULT_MIN_FONT = 1400
ASPECT_TOLERANCE = 0.01
TEMPLATE_PREFIXES = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/", "ppt/notesMasters/")


# --------------------------------------------------------------------------
# Geometry / overflow model (shared by fit and check, deterministic)
# --------------------------------------------------------------------------

def weighted_len(text):
    return sum(1.0 if ord(ch) > 0x2E80 else 0.5 for ch in text)


def estimate_height(paragraphs, sz, cx):
    """Conservative fixed-box estimate: CJK char = 1 em, ASCII = 0.5 em,
    line height = 1.25 em. sz is in hundredths of a point (OOXML), so
    1 em = sz/100 pt = sz*127 EMU. No autofit shrink is assumed."""
    em_emu = sz * pptxio.EMU_PER_PT / 100.0
    capacity = cx / em_emu
    lines = sum(max(1, math.ceil(weighted_len(p) / capacity)) for p in paragraphs)
    return int(lines * em_emu * 1.25)


def choose_font(paragraphs, ladder, min_font, cx, cy):
    for sz in ladder:
        if sz < min_font:
            continue
        if estimate_height(paragraphs, sz, cx) <= cy:
            return sz
    return None


def aspect_fit(native_w, native_h, box):
    scale = min(box["cx"] / native_w, box["cy"] / native_h)
    cx, cy = int(native_w * scale), int(native_h * scale)
    return {"x": box["x"] + (box["cx"] - cx) // 2,
            "y": box["y"] + (box["cy"] - cy) // 2, "cx": cx, "cy": cy}


# --------------------------------------------------------------------------
# Template parsing
# --------------------------------------------------------------------------

def parse_template(template):
    layouts = []
    for part in template["template_parts"]:
        if not (part.startswith("ppt/slideLayouts/") and part.endswith(".xml")
                and "/_rels/" not in part):
            continue
        root = ET.fromstring(template["entries"][part])
        placeholders = []
        for sp in root.iter(q("p:sp")):
            ph = sp.find(q("p:nvSpPr") + "/" + q("p:nvPr") + "/" + q("p:ph"))
            if ph is None:
                continue
            xfrm = sp.find(q("p:spPr") + "/" + q("a:xfrm"))
            off, ext = xfrm.find(q("a:off")), xfrm.find(q("a:ext"))
            sz = 1800
            for rpr in sp.iter(q("a:rPr")):
                if rpr.get("sz"):
                    sz = int(rpr.get("sz"))
                    break
            placeholders.append({"type": ph.get("type"), "idx": int(ph.get("idx", "0")),
                                 "x": int(off.get("x")), "y": int(off.get("y")),
                                 "cx": int(ext.get("cx")), "cy": int(ext.get("cy")), "sz": sz})
        layouts.append({"part": part, "name": root.find(q("p:cSld")).get("name", ""),
                        "placeholders": placeholders})
    masters = [p for p in template["template_parts"]
               if p.startswith("ppt/slideMasters/") and p.endswith(".xml") and "/_rels/" not in p]
    locked = []
    for part in masters:
        root = ET.fromstring(template["entries"][part])
        for sp in root.iter(q("p:sp")):
            ph = sp.find(q("p:nvSpPr") + "/" + q("p:nvPr") + "/" + q("p:ph"))
            if ph is not None:
                continue
            name = sp.find(q("p:nvSpPr") + "/" + q("p:cNvPr")).get("name", "")
            text = "\n".join("".join(t.text or "" for t in p.iter(q("a:t")))
                             for p in sp.iter(q("a:p")))
            locked.append({"name": name, "text": text, "part": part})
    theme = {}
    if "ppt/theme/theme1.xml" in template["entries"]:
        root = ET.fromstring(template["entries"]["ppt/theme/theme1.xml"])
        major = root.find(q("a:themeElements") + "/" + q("a:fontScheme") + "/" + q("a:majorFont"))
        if major is not None:
            theme["latin"] = major.find(q("a:latin")).get("typeface")
            theme["ea"] = major.find(q("a:ea")).get("typeface")
        accent = root.find(q("a:themeElements") + "/" + q("a:clrScheme") + "/" + q("a:accent1")
                           + "/" + q("a:srgbClr"))
        if accent is not None:
            theme["accent1"] = accent.get("val")
    pres = ET.fromstring(template["entries"]["ppt/presentation.xml"])
    size = pres.find(q("p:sldSz"))
    return {"layouts": layouts, "masters": masters, "locked": locked, "theme": theme,
            "width": int(size.get("cx")), "height": int(size.get("cy"))}


def layout_by_name(info, name):
    for layout in info["layouts"]:
        if layout["name"] == name:
            return layout
    return None


def placeholder(layout, ph_type, idx=0):
    for ph in layout["placeholders"]:
        if ph["type"] == ph_type and (ph_type == "title" or ph["idx"] == idx):
            return ph
    return None


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def cmd_maketemplate(args):
    spec = core.load_json(args.spec)
    if not spec.get("layouts"):
        core.emit({"status": "rejected", "errors": ["template spec has no layouts"]}, 1)
    model = {"width": spec.get("width", 12192000), "height": spec.get("height", 6858000),
             "theme": spec.get("theme", {}), "layouts": spec["layouts"],
             "master_shapes": spec.get("master_shapes", []),
             "slides": [{"layout": 0, "role": "title",
                         "shapes": [{"name": "Title", "ph": "title",
                                     "paragraphs": ["模板示例页（套用时整页替换）"]}],
                         "notes": ""}]}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    pptxio.build_pptx(out, model)
    core.emit({"status": "template_built", "pptx": str(out),
               "layouts": [l["name"] for l in spec["layouts"]],
               "locked_shapes": [s["name"] for s in spec.get("master_shapes", [])]})


def cmd_inspect(args):
    template = pptxio.read_deck(args.template)
    info = parse_template(template)
    report = {"layouts": info["layouts"], "masters": info["masters"],
              "locked_shapes": info["locked"], "theme": info["theme"],
              "slide_size": [info["width"], info["height"]],
              "locked_names": sorted({s["name"] for s in info["locked"]})}
    core.dump_json(args.out, report)
    core.emit({"status": "inspected", "layout_count": len(info["layouts"]),
               "locked_names": report["locked_names"], "report": str(args.out)})


def validate_spec(start, info, spec, sources):
    errors = []
    content = spec.get("content", [])
    n = len(start["slides"])
    if n == 0:
        errors.append("starting deck has no slides")
    if not content:
        errors.append("spec content is empty; nothing to adapt")
        return errors
    if spec.get("locked_overrides"):
        errors.append("locked_overrides requested: locked template elements cannot be modified")
    seen = set()
    ladder = spec.get("font_ladder", DEFAULT_LADDER)
    min_font = spec.get("min_font", DEFAULT_MIN_FONT)
    if not ladder or min(ladder) < min_font:
        errors.append("font ladder must not go below min_font %d" % min_font)
    layout_map = spec.get("layout_map", {"title": "Title", "default": "Content"})
    for name in set(layout_map.values()):
        if layout_by_name(info, name) is None:
            errors.append("layout_map target %r not in template" % name)
    for item in content:
        no = item.get("slide")
        where = "spec slide %r" % no
        if not isinstance(no, int) or not 1 <= no <= n:
            errors.append("%s: out of range 1..%d" % (where, n))
            continue
        if no in seen:
            errors.append("%s: duplicate content entry" % where)
        seen.add(no)
        title = item.get("title", "")
        bullets = item.get("bullets", [])
        if not title.strip() or len(title) > core.MAX_TITLE_CHARS:
            errors.append("%s: title empty or over %d chars" % (where, core.MAX_TITLE_CHARS))
        if len(bullets) > core.MAX_BULLETS or any(not str(b).strip() or len(b) > core.MAX_BULLET_CHARS for b in bullets):
            errors.append("%s: bullets must be <=%d items of <=%d chars" % (where, core.MAX_BULLETS, core.MAX_BULLET_CHARS))
        role = start["slides"][no - 1]["role"]
        if role != "title" and len(item.get("notes", "").strip()) < core.MIN_NOTES_CHARS:
            errors.append("%s: speaker notes missing" % where)
        if sources is not None:
            allowed = core.numbers(core.all_source_text(sources))
            for number in sorted(core.numbers(title + "\n" + "\n".join(bullets)) - allowed):
                errors.append("%s: number %s not grounded in sources" % (where, number))
        figure = item.get("figure")
        if figure:
            media = Path(figure.get("media", ""))
            if not media.is_file():
                errors.append("%s: figure media missing: %s" % (where, figure.get("media")))
            else:
                try:
                    pptxio.png_size(media.read_bytes())
                except ValueError:
                    errors.append("%s: figure media is not a readable PNG" % where)
            for key in ("x", "y", "cx", "cy"):
                if not isinstance(figure.get(key), int) or figure.get(key, 0) <= 0:
                    errors.append("%s: figure container needs positive int %s" % (where, key))
    missing = sorted(set(range(1, n + 1)) - seen)
    if missing and n:
        errors.append("slides not covered by spec (batch adaptation must cover every page): %s"
                      % ",".join(str(m) for m in missing))
    return errors


def cmd_fit(args):
    start = pptxio.read_deck(args.deck)
    template = pptxio.read_deck(args.template)
    spec = core.load_json(args.spec)
    sources = core.normalize_sources(core.load_json(args.sources)) if args.sources else None
    info = parse_template(template)
    if len(info["masters"]) != 1:
        core.emit({"status": "rejected",
                   "errors": ["template must contain exactly one slide master, found %d" % len(info["masters"])]}, 1)
    errors = validate_spec(start, info, spec, sources)
    if errors:
        core.emit({"status": "rejected", "errors": errors}, 1)
    ladder = spec.get("font_ladder", DEFAULT_LADDER)
    min_font = spec.get("min_font", DEFAULT_MIN_FONT)
    layout_map = spec.get("layout_map", {"title": "Title", "default": "Content"})
    locked_names = {s["name"] for s in info["locked"]}
    content = {item["slide"]: item for item in spec["content"]}

    # copy template structural parts verbatim -> real, auditable inheritance
    entries = {name: data for name, data in template["entries"].items()
               if name.startswith(TEMPLATE_PREFIXES)}
    for name in ("docProps/core.xml", "docProps/app.xml"):
        if name in template["entries"]:
            entries[name] = template["entries"][name]
    media = {}
    slide_reports, removed_overrides = [], []
    for i, start_slide in enumerate(start["slides"], start=1):
        item = content[i]
        role = start_slide["role"] or ("title" if i == 1 else "")
        layout = layout_by_name(info, layout_map.get(role, layout_map["default"]))
        title_ph = placeholder(layout, "title")
        body_ph = placeholder(layout, "body", 1)
        if title_ph is None:
            core.emit({"status": "rejected",
                       "errors": ["layout %s has no title placeholder" % layout["name"]]}, 1)
        title_sz = title_ph["sz"]
        if estimate_height([item["title"]], title_sz, title_ph["cx"]) > title_ph["cy"]:
            core.emit({"status": "rejected",
                       "errors": ["slide %d: title overflows template title box at %d; shorten the claim"
                                  % (i, title_sz)]}, 1)
        shapes = [pptxio._sp_xml(2, "Title", "title", 0, title_ph["x"], title_ph["y"],
                                 title_ph["cx"], title_ph["cy"], [item["title"]], title_sz, bold=True)]
        rels = [("rId1", pptxio.REL_TYPES["layout"],
                 "../slideLayouts/" + layout["part"].rsplit("/", 1)[1])]
        body_sz = None
        bullets = item.get("bullets", [])
        if bullets and body_ph is not None:
            body_sz = choose_font(bullets, [s for s in ladder if s < title_sz],
                                  min_font, body_ph["cx"], body_ph["cy"])
            if body_sz is None:
                core.emit({"status": "rejected",
                           "errors": ["slide %d: body overflows even at min readable font %d; "
                                      "split the page instead of shrinking" % (i, min_font)]}, 1)
            shapes.append(pptxio._sp_xml(3, "Content", "body", 1, body_ph["x"], body_ph["y"],
                                         body_ph["cx"], body_ph["cy"], bullets, body_sz))
        figure_report = None
        figure = item.get("figure")
        if figure:
            data = Path(figure["media"]).read_bytes()
            native_w, native_h = pptxio.png_size(data)
            digest = pptxio.sha256(data)
            if digest not in media:
                media[digest] = data
            media_index = sorted(media).index(digest) + 1
            drawn = aspect_fit(native_w, native_h, figure)
            rid = "rId%d" % (len(rels) + 1)
            rels.append((rid, pptxio.REL_TYPES["image"], "../media/image%d.png" % media_index))
            shapes.append(pptxio._pic_xml(4, "Figure-%d" % i, rid, drawn["x"], drawn["y"],
                                          drawn["cx"], drawn["cy"]))
            figure_report = {"native": [native_w, native_h],
                             "drawn": [drawn["cx"], drawn["cy"]],
                             "aspect_error": abs((drawn["cx"] / drawn["cy"]) / (native_w / native_h) - 1)}
        for shape in start_slide["shapes"]:
            if shape["name"] in locked_names:
                removed_overrides.append({"slide": i, "shape": shape["name"],
                                          "action": "removed; inherited from master instead"})
        entries["ppt/slides/slide%d.xml" % i] = (
            pptxio.XML_DECL + pptxio._root("p:sld") + '<p:cSld name="%s">' % pptxio.esc(role)
            + pptxio._sp_tree(shapes)
            + "</p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>").encode("utf-8")
        notes = item.get("notes", "")
        if notes:
            paras = "".join('<a:p><a:r><a:rPr lang="zh-CN" dirty="0"/><a:t>%s</a:t></a:r></a:p>'
                            % pptxio.esc(line) for line in notes.split("\n"))
            entries["ppt/notesSlides/notesSlide%d.xml" % i] = (
                pptxio.XML_DECL + pptxio._root("p:notes") + "<p:cSld>" + pptxio._sp_tree([
                    '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder"/>'
                    '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
                    '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/>'
                    '<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>' % paras])
                + "</p:cSld></p:notes>").encode("utf-8")
            rels.append(("rId%d" % (len(rels) + 1), pptxio.REL_TYPES["notes"],
                         "../notesSlides/notesSlide%d.xml" % i))
            entries["ppt/notesSlides/_rels/notesSlide%d.xml.rels" % i] = pptxio._rels_xml([
                ("rId1", pptxio.REL_TYPES["notesMaster"], "../notesMasters/notesMaster1.xml"),
                ("rId2", pptxio.REL_TYPES["slide"], "../slides/slide%d.xml" % i)]).encode("utf-8")
        entries["ppt/slides/_rels/slide%d.xml.rels" % i] = pptxio._rels_xml(rels).encode("utf-8")
        slide_reports.append({"slide": i, "role": role, "layout": layout["name"],
                              "title_font_sz": title_sz, "body_font_sz": body_sz,
                              "overflow": False, "figure": figure_report})
    for index, digest in enumerate(sorted(media)):
        entries["ppt/media/image%d.png" % (index + 1)] = media[digest]

    n = len(start["slides"])
    pres_rels = [("rId1", pptxio.REL_TYPES["master"], "slideMasters/slideMaster1.xml")]
    slide_ids = []
    for i in range(n):
        rid = "rId%d" % (i + 2)
        pres_rels.append((rid, pptxio.REL_TYPES["slide"], "slides/slide%d.xml" % (i + 1)))
        slide_ids.append('<p:sldId id="%d" r:id="%s"/>' % (256 + i, rid))
    nm_rid = "rId%d" % (n + 2)
    pres_rels.append((nm_rid, pptxio.REL_TYPES["notesMaster"], "notesMasters/notesMaster1.xml"))
    th_rid = "rId%d" % (n + 3)
    pres_rels.append((th_rid, pptxio.REL_TYPES["theme"], "theme/theme1.xml"))
    entries["ppt/presentation.xml"] = (
        pptxio.XML_DECL + pptxio._root("p:presentation")
        + '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        + '<p:notesMasterIdLst><p:notesMasterId r:id="%s"/></p:notesMasterIdLst>' % nm_rid
        + "<p:sldIdLst>%s</p:sldIdLst>" % "".join(slide_ids)
        + '<p:sldSz cx="%d" cy="%d"/><p:notesSz cx="%d" cy="%d"/>'
        % (info["width"], info["height"], info["height"], info["width"])
        + "</p:presentation>").encode("utf-8")
    entries["ppt/_rels/presentation.xml.rels"] = pptxio._rels_xml(pres_rels).encode("utf-8")
    entries["_rels/.rels"] = pptxio._rels_xml([
        ("rId1", pptxio.REL_TYPES["office"], "ppt/presentation.xml"),
        ("rId2", pptxio.REL_TYPES["core"], "docProps/core.xml"),
        ("rId3", pptxio.REL_TYPES["app"], "docProps/app.xml")]).encode("utf-8")
    base = "application/vnd.openxmlformats-officedocument."
    ct = ['<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
          '<Default Extension="xml" ContentType="application/xml"/>']
    if media:
        ct.append('<Default Extension="png" ContentType="image/png"/>')
    overrides = [("/ppt/presentation.xml", base + "presentationml.presentation.main+xml"),
                 ("/docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml"),
                 ("/docProps/app.xml", base + "extended-properties+xml")]
    for name in sorted(entries):
        if name.startswith("ppt/slideMasters/") and name.endswith(".xml") and "/_rels/" not in name:
            overrides.append(("/" + name, base + "presentationml.slideMaster+xml"))
        elif name.startswith("ppt/slideLayouts/") and name.endswith(".xml") and "/_rels/" not in name:
            overrides.append(("/" + name, base + "presentationml.slideLayout+xml"))
        elif name.startswith("ppt/notesMasters/") and name.endswith(".xml") and "/_rels/" not in name:
            overrides.append(("/" + name, base + "presentationml.notesMaster+xml"))
        elif name.startswith("ppt/theme/") and name.endswith(".xml"):
            overrides.append(("/" + name, base + "theme+xml"))
        elif name.startswith("ppt/slides/") and name.endswith(".xml") and "/_rels/" not in name:
            overrides.append(("/" + name, base + "presentationml.slide+xml"))
        elif name.startswith("ppt/notesSlides/") and name.endswith(".xml") and "/_rels/" not in name:
            overrides.append(("/" + name, base + "presentationml.notesSlide+xml"))
    entries["[Content_Types].xml"] = (
        pptxio.XML_DECL + '<Types xmlns="%s">%s</Types>' % (pptxio.CT_NS, "".join(ct))).encode("utf-8")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    pptxio.write_zip(out, entries)
    report = {"case_id": spec.get("case_id", ""), "slide_count": n,
              "template_part_sha256": {name: pptxio.sha256(data) for name, data in
                                       sorted(template["entries"].items())
                                       if name.startswith(TEMPLATE_PREFIXES)},
              "slides": slide_reports, "locked_overrides_removed": removed_overrides,
              "font_ladder": ladder, "min_font": min_font, "deviations": [],
              "output_sha256": pptxio.sha256(out.read_bytes())}
    core.dump_json(args.report, report)
    core.emit({"status": "fitted", "slide_count": n, "pptx": str(out),
               "report": str(args.report),
               "locked_overrides_removed": len(removed_overrides)})


def cmd_check(args):
    deck = pptxio.read_deck(args.pptx)
    template = pptxio.read_deck(args.template)
    spec = core.load_json(args.spec)
    sources = core.normalize_sources(core.load_json(args.sources)) if args.sources else None
    info = parse_template(template)
    errors = []
    # 1. real inheritance: structural parts byte-identical to the template
    template_struct = {name: data for name, data in template["entries"].items()
                       if name.startswith(TEMPLATE_PREFIXES)}
    for name, data in sorted(template_struct.items()):
        if deck["entries"].get(name) != data:
            errors.append("template part modified or missing in deck: %s" % name)
    extra_struct = [name for name in deck["entries"]
                    if name.startswith(TEMPLATE_PREFIXES) and name not in template_struct]
    for name in extra_struct:
        errors.append("foreign template part injected: %s" % name)
    layout_parts = {layout["part"] for layout in info["layouts"]}
    locked_names = {s["name"] for s in info["locked"]}
    content = {item["slide"]: item for item in spec.get("content", [])}
    n = len(deck["slides"])
    if n != len(content):
        errors.append("deck has %d slides, spec covers %d (batch coverage broken)" % (n, len(content)))
    ladder = spec.get("font_ladder", DEFAULT_LADDER)
    min_font = spec.get("min_font", DEFAULT_MIN_FONT)
    allowed = core.numbers(core.all_source_text(sources)) if sources is not None else None
    for i, slide in enumerate(deck["slides"], start=1):
        where = "slide %d" % i
        if slide["layout_part"] not in layout_parts:
            errors.append("%s: not bound to a template layout (old template残留): %r"
                          % (where, slide["layout_part"]))
            continue
        for shape in slide["shapes"]:
            if shape["name"] in locked_names:
                errors.append("%s: locked element %s overridden on slide" % (where, shape["name"]))
        item = content.get(i)
        if item is None:
            errors.append("%s: no spec content (page not adapted)" % where)
            continue
        layout = next(l for l in info["layouts"] if l["part"] == slide["layout_part"])
        title = pptxio.title_shape(slide)
        body = pptxio.body_shape(slide)
        title_ph = placeholder(layout, "title")
        if title is None or pptxio.shape_text(title) != item["title"]:
            errors.append("%s: title differs from spec content" % where)
        elif title_ph:
            if title.get("cx") != title_ph["cx"] or title.get("cy") != title_ph["cy"]:
                errors.append("%s: title box geometry differs from template placeholder" % where)
            sz = title["sizes"][0] if title["sizes"] else title_ph["sz"]
            if estimate_height([item["title"]], sz, title_ph["cx"]) > title_ph["cy"]:
                errors.append("%s: title text overflows template box" % where)
        bullets = [p for p in (body["paragraphs"] if body else []) if p]
        if bullets != item.get("bullets", []):
            errors.append("%s: bullets differ from spec content" % where)
        if bullets:
            body_ph = placeholder(layout, "body", 1)
            if body is None or body_ph is None:
                errors.append("%s: body placeholder missing" % where)
            else:
                sz = body["sizes"][0] if body["sizes"] else 0
                if sz not in ladder or sz < min_font:
                    errors.append("%s: body font %d outside readable ladder" % (where, sz))
                if title and title["sizes"] and sz >= title["sizes"][0]:
                    errors.append("%s: font hierarchy broken (body >= title)" % where)
                if estimate_height(bullets, sz, body_ph["cx"]) > body_ph["cy"]:
                    errors.append("%s: body text overflows template box" % where)
                if body.get("cx") != body_ph["cx"] or body.get("cy") != body_ph["cy"]:
                    errors.append("%s: body box geometry differs from template placeholder" % where)
        if slide["role"] != "title":
            if len(slide["notes"].strip()) < core.MIN_NOTES_CHARS:
                errors.append("%s: speaker notes missing" % where)
            elif slide["notes"].strip() != item.get("notes", "").strip():
                errors.append("%s: notes differ from spec" % where)
        if allowed is not None:
            visible = pptxio.shape_text(title) if title else ""
            visible += "\n" + "\n".join(bullets)
            for number in sorted(core.numbers(visible) - allowed):
                errors.append("%s: number %s not grounded in sources" % (where, number))
        figure = item.get("figure")
        if figure:
            pics = [s for s in slide["shapes"] if s["kind"] == "pic"]
            if len(pics) != 1:
                errors.append("%s: expected exactly one figure picture" % where)
            else:
                pic = pics[0]
                media_part = pic.get("media_part")
                data = deck["entries"].get(media_part)
                if not data:
                    errors.append("%s: figure media missing from package" % where)
                else:
                    native_w, native_h = pptxio.png_size(data)
                    ratio = (pic["cx"] / pic["cy"]) / (native_w / native_h)
                    if abs(ratio - 1) > ASPECT_TOLERANCE:
                        errors.append("%s: picture stretched (aspect error %.3f)" % (where, abs(ratio - 1)))
                    if pic["cx"] > figure["cx"] or pic["cy"] > figure["cy"]:
                        errors.append("%s: picture exceeds its container" % where)
    if args.result:
        result = core.load_json(args.result)
        contract = spec.get("output_contract") or core.default_contract(extra_required=["fit_report"])
        errors.extend(core.check_result(result, contract, spec.get("case_id", ""),
                                        n, Path(args.result).resolve().parent))
        report_path = result.get("fit_report", "")
        if report_path:
            rp = Path(report_path)
            if not rp.is_absolute():
                rp = Path(args.result).resolve().parent / rp
            if not rp.is_file():
                errors.append("fit_report file missing: %s" % report_path)
    if errors:
        core.emit({"status": "rejected", "errors": errors}, 1)
    core.emit({"status": "checked", "slide_count": n, "case_id": spec.get("case_id", "")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("maketemplate")
    p.add_argument("--spec", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_maketemplate)
    p = sub.add_parser("inspect")
    p.add_argument("--template", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser("fit")
    p.add_argument("--deck", required=True)
    p.add_argument("--template", required=True)
    p.add_argument("--spec", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--report", required=True)
    p.add_argument("--sources")
    p.set_defaults(func=cmd_fit)
    p = sub.add_parser("check")
    p.add_argument("--pptx", required=True)
    p.add_argument("--template", required=True)
    p.add_argument("--spec", required=True)
    p.add_argument("--result")
    p.add_argument("--sources")
    p.set_defaults(func=cmd_check)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
