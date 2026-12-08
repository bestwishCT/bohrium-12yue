#!/usr/bin/env python3
"""Deterministic OOXML .pptx read/write using only the Python standard library.

A deck is a plain JSON-friendly model; the writer emits a fixed, sorted ZIP
with fixed timestamps so identical input always yields byte-identical output.
The reader exposes slides, shapes, placeholder geometry, notes, layout/master
bindings and raw package entries so downstream checks can audit inheritance.
"""
import hashlib
import struct
import zipfile
import zlib
import xml.etree.ElementTree as ET

NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
EMU_PER_PT = 12700
ZIP_DATE = (2020, 1, 1, 0, 0, 0)
XML_DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'

for _prefix, _uri in NS.items():
    ET.register_namespace(_prefix, _uri)


def q(tag):
    prefix, local = tag.split(":")
    return "{%s}%s" % (NS[prefix], local)


def esc(text):
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def write_zip(path, entries):
    with zipfile.ZipFile(path, "w") as archive:
        for name in sorted(entries):
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, entries[name])


def png_bytes(width, height, rgb=(31, 78, 121)):
    """Minimal valid RGB PNG, generated deterministically (runtime only)."""
    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def png_size(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file")
    return struct.unpack(">II", data[16:24])


# --------------------------------------------------------------------------
# XML part templates
# --------------------------------------------------------------------------

def _root(tag, extra=""):
    return ('<%s xmlns:a="%s" xmlns:p="%s" xmlns:r="%s"%s>'
            % (tag, NS["a"], NS["p"], NS["r"], extra))


def _sp_xml(shape_id, name, ph, idx, x, y, cx, cy, paragraphs, sz,
            color=None, bold=False):
    ph_xml = ""
    if ph:
        idx_attr = ' idx="%d"' % idx if ph != "title" and idx else ""
        ph_xml = '<p:ph type="%s"%s/>' % (ph, idx_attr)
    runs = []
    for paragraph in paragraphs:
        rpr = ' lang="zh-CN" sz="%d" dirty="0"' % sz
        if bold:
            rpr += ' b="1"'
        if color:
            rpr += '><a:solidFill><a:srgbClr val="%s"/></a:solidFill></a:rPr>' % color
            run = "<a:r><a:rPr%s<a:t>%s</a:t></a:r>" % (rpr, esc(paragraph))
        else:
            run = '<a:r><a:rPr%s/><a:t>%s</a:t></a:r>' % (rpr, esc(paragraph))
        runs.append("<a:p>%s</a:p>" % run)
    if not runs:
        runs = ["<a:p/>"]
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/>'
        '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
        '<p:nvPr>%s</p:nvPr></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
        '<p:txBody><a:bodyPr wrap="square" rtlCol="0"/><a:lstStyle/>%s</p:txBody></p:sp>'
        % (shape_id, esc(name), ph_xml, x, y, cx, cy, "".join(runs)))


def _pic_xml(shape_id, name, rid, x, y, cx, cy):
    return (
        '<p:pic><p:nvPicPr><p:cNvPr id="%d" name="%s"/>'
        '<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
        '<p:blipFill><a:blip r:embed="%s"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
        '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
        % (shape_id, esc(name), rid, x, y, cx, cy))


def _sp_tree(shapes_xml):
    return ('<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            + "".join(shapes_xml) + "</p:spTree>")


def _rels_xml(pairs):
    body = "".join('<Relationship Id="%s" Type="%s" Target="%s"/>' % (rid, typ, target)
                   for rid, typ, target in pairs)
    return XML_DECL + '<Relationships xmlns="%s">%s</Relationships>' % (REL_NS, body)


REL_TYPES = {
    "master": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster",
    "layout": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout",
    "slide": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide",
    "notes": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide",
    "notesMaster": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster",
    "theme": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme",
    "image": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image",
    "office": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument",
    "core": "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties",
    "app": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties",
}


def _theme_xml(theme):
    latin = esc(theme.get("latin", "Calibri"))
    ea = esc(theme.get("ea", "SimSun"))
    accent = theme.get("accent1", "1F4E79")
    name = esc(theme.get("name", "Academic"))
    accents = "".join('<a:accent%d><a:srgbClr val="%s"/></a:accent%d>' % (i, accent, i)
                      for i in range(1, 7))
    solid = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    line = '<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
    return XML_DECL + (
        '<a:theme xmlns:a="%s" name="%s"><a:themeElements>'
        '<a:clrScheme name="%s">'
        '<a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>'
        '<a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>'
        '<a:dk2><a:srgbClr val="%s"/></a:dk2><a:lt2><a:srgbClr val="EEECE1"/></a:lt2>'
        '%s<a:hlink><a:srgbClr val="0563C1"/></a:hlink><a:folHlink><a:srgbClr val="954F72"/></a:folHlink>'
        '</a:clrScheme>'
        '<a:fontScheme name="%s">'
        '<a:majorFont><a:latin typeface="%s"/><a:ea typeface="%s"/><a:cs typeface=""/></a:majorFont>'
        '<a:minorFont><a:latin typeface="%s"/><a:ea typeface="%s"/><a:cs typeface=""/></a:minorFont>'
        '</a:fontScheme>'
        '<a:fmtScheme name="Office">'
        '<a:fillStyleLst>%s%s%s</a:fillStyleLst>'
        '<a:lnStyleLst>%s%s%s</a:lnStyleLst>'
        '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle>'
        '<a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
        '<a:bgFillStyleLst>%s%s%s</a:bgFillStyleLst>'
        '</a:fmtScheme></a:themeElements></a:theme>'
        % (NS["a"], name, name, accent, accents, name, latin, ea, latin, ea,
           solid, solid, solid, line, line, line, solid, solid, solid))


CLR_MAP = ('<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" '
           'accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" '
           'accent6="accent6" hlink="hlink" folHlink="folHlink"/>')


def _placeholder(shape):
    return {"type": shape.get("type", "body"), "idx": shape.get("idx", 0),
            "x": shape["x"], "y": shape["y"], "cx": shape["cx"], "cy": shape["cy"],
            "sz": shape.get("sz", 1800)}


def build_pptx(path, model):
    """Write a complete, editable pptx from a plain dict model.

    model = {width, height, theme, layouts:[{name, placeholders:[...]}],
             master_shapes:[{name,text,x,y,cx,cy,sz,color}],
             slides:[{layout:int, role:str, shapes:[...], notes:str}]}
    text shape = {name, ph?, idx?, paragraphs:[str], sz?, x?, y?, cx?, cy?, color?, bold?}
    picture    = {name, pic:{file, x, y, cx, cy}}
    """
    width = int(model.get("width", 12192000))
    height = int(model.get("height", 6858000))
    layouts = model["layouts"]
    slides = model.get("slides", [])
    entries = {}
    media = {}

    # theme
    entries["ppt/theme/theme1.xml"] = _theme_xml(model.get("theme", {})).encode("utf-8")

    # slide master: locked shapes + standard placeholders
    master_shapes = []
    sid = 2
    for ph in (layouts[0]["placeholders"] if layouts else []):
        master_shapes.append(_sp_xml(sid, "Master %s" % ph["type"], ph["type"],
                                     ph.get("idx", 0), ph["x"], ph["y"], ph["cx"],
                                     ph["cy"], [""], ph.get("sz", 1800)))
        sid += 1
    for shape in model.get("master_shapes", []):
        master_shapes.append(_sp_xml(sid, shape["name"], None, 0, shape["x"], shape["y"],
                                     shape["cx"], shape["cy"], [shape.get("text", "")],
                                     shape.get("sz", 1000), color=shape.get("color")))
        sid += 1
    layout_ids = "".join('<p:sldLayoutId id="%d" r:id="rId%d"/>' % (2147483649 + i, i + 1)
                         for i in range(len(layouts)))
    entries["ppt/slideMasters/slideMaster1.xml"] = (
        XML_DECL + _root("p:sldMaster") + "<p:cSld>" + _sp_tree(master_shapes)
        + "</p:cSld>" + CLR_MAP + '<p:sldLayoutIdLst>%s</p:sldLayoutIdLst></p:sldMaster>'
        % layout_ids).encode("utf-8")
    master_rels = [("rId%d" % (i + 1), REL_TYPES["layout"],
                    "../slideLayouts/slideLayout%d.xml" % (i + 1)) for i in range(len(layouts))]
    master_rels.append(("rId%d" % (len(layouts) + 1), REL_TYPES["theme"], "../theme/theme1.xml"))
    entries["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = _rels_xml(master_rels).encode("utf-8")

    # layouts
    for i, layout in enumerate(layouts):
        shapes = []
        sid = 2
        for ph in layout["placeholders"]:
            shapes.append(_sp_xml(sid, "%s Placeholder" % ph["type"], ph["type"],
                                  ph.get("idx", 0), ph["x"], ph["y"], ph["cx"], ph["cy"],
                                  [""], ph.get("sz", 1800)))
            sid += 1
        entries["ppt/slideLayouts/slideLayout%d.xml" % (i + 1)] = (
            XML_DECL + _root("p:sldLayout", ' type="obj" preserve="1"')
            + '<p:cSld name="%s">' % esc(layout["name"]) + _sp_tree(shapes)
            + "</p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>").encode("utf-8")
        entries["ppt/slideLayouts/_rels/slideLayout%d.xml.rels" % (i + 1)] = _rels_xml(
            [("rId1", REL_TYPES["master"], "../slideMasters/slideMaster1.xml")]).encode("utf-8")

    # notes master
    entries["ppt/notesMasters/notesMaster1.xml"] = (
        XML_DECL + _root("p:notesMaster") + "<p:cSld>" + _sp_tree([]) + "</p:cSld>"
        + CLR_MAP + "</p:notesMaster>").encode("utf-8")
    entries["ppt/notesMasters/_rels/notesMaster1.xml.rels"] = _rels_xml(
        [("rId1", REL_TYPES["theme"], "../theme/theme1.xml")]).encode("utf-8")

    # slides
    for i, slide in enumerate(slides):
        layout = layouts[slide.get("layout", 0)]
        ph_lookup = {}
        for ph in layout["placeholders"]:
            ph_lookup[(ph["type"], ph.get("idx", 0) if ph["type"] != "title" else 0)] = ph
        shapes_xml = []
        rels = [("rId1", REL_TYPES["layout"], "../slideLayouts/slideLayout%d.xml" % (slide.get("layout", 0) + 1))]
        sid = 2
        for shape in slide.get("shapes", []):
            if "pic" in shape:
                pic = shape["pic"]
                with open(pic["file"], "rb") as handle:
                    data = handle.read()
                digest = sha256(data)
                if digest not in media:
                    media[digest] = data
                media_index = sorted(media).index(digest) + 1
                rid = "rId%d" % (len(rels) + 1)
                rels.append((rid, REL_TYPES["image"], "../media/image%d.png" % media_index))
                shapes_xml.append(_pic_xml(sid, shape["name"], rid, pic["x"], pic["y"],
                                           pic["cx"], pic["cy"]))
            else:
                ph = shape.get("ph")
                idx = shape.get("idx", 0)
                base = ph_lookup.get((ph, idx if ph != "title" else 0), {}) if ph else {}
                x = shape.get("x", base.get("x", 457200))
                y = shape.get("y", base.get("y", 1300000))
                cx = shape.get("cx", base.get("cx", 11277600))
                cy = shape.get("cy", base.get("cy", 4800000))
                sz = shape.get("sz", base.get("sz", 1800))
                shapes_xml.append(_sp_xml(sid, shape["name"], ph, idx, x, y, cx, cy,
                                          shape.get("paragraphs", [""]), sz,
                                          color=shape.get("color"), bold=shape.get("bold", False)))
            sid += 1
        entries["ppt/slides/slide%d.xml" % (i + 1)] = (
            XML_DECL + _root("p:sld") + '<p:cSld name="%s">' % esc(slide.get("role", ""))
            + _sp_tree(shapes_xml)
            + "</p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>").encode("utf-8")
        notes = slide.get("notes", "")
        if notes:
            notes_paras = "".join(
                "<a:p><a:r><a:rPr lang=\"zh-CN\" dirty=\"0\"/><a:t>%s</a:t></a:r></a:p>" % esc(line)
                for line in notes.split("\n"))
            entries["ppt/notesSlides/notesSlide%d.xml" % (i + 1)] = (
                XML_DECL + _root("p:notes") + "<p:cSld>" + _sp_tree([
                    '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder"/>'
                    '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
                    '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/>'
                    '<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>' % notes_paras])
                + "</p:cSld></p:notes>").encode("utf-8")
            rels.append(("rId%d" % (len(rels) + 1), REL_TYPES["notes"],
                         "../notesSlides/notesSlide%d.xml" % (i + 1)))
            entries["ppt/notesSlides/_rels/notesSlide%d.xml.rels" % (i + 1)] = _rels_xml([
                ("rId1", REL_TYPES["notesMaster"], "../notesMasters/notesMaster1.xml"),
                ("rId2", REL_TYPES["slide"], "../slides/slide%d.xml" % (i + 1))]).encode("utf-8")
        entries["ppt/slides/_rels/slide%d.xml.rels" % (i + 1)] = _rels_xml(rels).encode("utf-8")

    for index, digest in enumerate(sorted(media)):
        entries["ppt/media/image%d.png" % (index + 1)] = media[digest]

    # presentation
    pres_rels = [("rId1", REL_TYPES["master"], "slideMasters/slideMaster1.xml")]
    slide_ids = []
    for i in range(len(slides)):
        rid = "rId%d" % (i + 2)
        pres_rels.append((rid, REL_TYPES["slide"], "slides/slide%d.xml" % (i + 1)))
        slide_ids.append('<p:sldId id="%d" r:id="%s"/>' % (256 + i, rid))
    nm_rid = "rId%d" % (len(slides) + 2)
    pres_rels.append((nm_rid, REL_TYPES["notesMaster"], "notesMasters/notesMaster1.xml"))
    th_rid = "rId%d" % (len(slides) + 3)
    pres_rels.append((th_rid, REL_TYPES["theme"], "theme/theme1.xml"))
    entries["ppt/presentation.xml"] = (
        XML_DECL + _root("p:presentation")
        + '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        + '<p:notesMasterIdLst><p:notesMasterId r:id="%s"/></p:notesMasterIdLst>' % nm_rid
        + "<p:sldIdLst>%s</p:sldIdLst>" % "".join(slide_ids)
        + '<p:sldSz cx="%d" cy="%d"/><p:notesSz cx="%d" cy="%d"/>' % (width, height, height, width)
        + "</p:presentation>").encode("utf-8")
    entries["ppt/_rels/presentation.xml.rels"] = _rels_xml(pres_rels).encode("utf-8")
    entries["_rels/.rels"] = _rels_xml([
        ("rId1", REL_TYPES["office"], "ppt/presentation.xml"),
        ("rId2", REL_TYPES["core"], "docProps/core.xml"),
        ("rId3", REL_TYPES["app"], "docProps/app.xml")]).encode("utf-8")
    entries["docProps/core.xml"] = (
        XML_DECL + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<dc:title>Academic Deck</dc:title><dc:creator>academic-skill</dc:creator>"
        "</cp:coreProperties>").encode("utf-8")
    entries["docProps/app.xml"] = (
        XML_DECL + '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        "<Application>stdlib-pptxio</Application></Properties>").encode("utf-8")

    overrides = [("/ppt/presentation.xml", "presentationml.presentation.main+xml"),
                 ("/ppt/slideMasters/slideMaster1.xml", "presentationml.slideMaster+xml"),
                 ("/ppt/notesMasters/notesMaster1.xml", "presentationml.notesMaster+xml"),
                 ("/ppt/theme/theme1.xml", "theme+xml")]
    for i in range(len(layouts)):
        overrides.append(("/ppt/slideLayouts/slideLayout%d.xml" % (i + 1), "presentationml.slideLayout+xml"))
    for i in range(len(slides)):
        overrides.append(("/ppt/slides/slide%d.xml" % (i + 1), "presentationml.slide+xml"))
        if "ppt/notesSlides/notesSlide%d.xml" % (i + 1) in entries:
            overrides.append(("/ppt/notesSlides/notesSlide%d.xml" % (i + 1), "presentationml.notesSlide+xml"))
    base = "application/vnd.openxmlformats-officedocument."
    ct = ['<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
          '<Default Extension="xml" ContentType="application/xml"/>']
    if media:
        ct.append('<Default Extension="png" ContentType="image/png"/>')
    for part, suffix in overrides:
        ctype = base + suffix if not suffix.startswith("theme") else base + suffix
        ct.append('<Override PartName="%s" ContentType="%s"/>' % (part, ctype))
    ct.append('<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>')
    ct.append('<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>')
    entries["[Content_Types].xml"] = (
        XML_DECL + '<Types xmlns="%s">%s</Types>' % (CT_NS, "".join(ct))).encode("utf-8")
    write_zip(path, entries)
    return entries


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------

def parse_rels(data):
    root = ET.fromstring(data)
    return {rel.get("Id"): (rel.get("Type"), rel.get("Target"))
            for rel in root.findall("{%s}Relationship" % REL_NS)}


def _norm(base_part, target):
    base_dir = base_part.rsplit("/", 1)[0]
    parts = (base_dir + "/" + target).split("/")
    out = []
    for piece in parts:
        if piece == "..":
            out.pop()
        elif piece not in (".", ""):
            out.append(piece)
    return "/".join(out)


def _parse_shapes(sp_tree):
    shapes = []
    for child in sp_tree:
        if child.tag == q("p:sp"):
            nv = child.find(q("p:nvSpPr"))
            cnv = nv.find(q("p:cNvPr"))
            ph_el = nv.find(q("p:nvPr") + "/" + q("p:ph"))
            xfrm = child.find(q("p:spPr") + "/" + q("a:xfrm"))
            geo = {}
            if xfrm is not None:
                off = xfrm.find(q("a:off"))
                ext = xfrm.find(q("a:ext"))
                if off is not None and ext is not None:
                    geo = {"x": int(off.get("x")), "y": int(off.get("y")),
                           "cx": int(ext.get("cx")), "cy": int(ext.get("cy"))}
            paragraphs = []
            sizes = []
            tx = child.find(q("p:txBody"))
            if tx is not None:
                for para in tx.findall(q("a:p")):
                    text = "".join(t.text or "" for t in para.iter(q("a:t")))
                    paragraphs.append(text)
                    for rpr in para.iter(q("a:rPr")):
                        if rpr.get("sz"):
                            sizes.append(int(rpr.get("sz")))
            shapes.append({"kind": "sp", "name": cnv.get("name", ""),
                           "id": int(cnv.get("id", "0")),
                           "ph": ph_el.get("type") if ph_el is not None else None,
                           "idx": int(ph_el.get("idx", "0")) if ph_el is not None else 0,
                           "paragraphs": paragraphs, "sizes": sizes, **geo})
        elif child.tag == q("p:pic"):
            nv = child.find(q("p:nvPicPr"))
            cnv = nv.find(q("p:cNvPr"))
            blip = child.find(q("p:blipFill") + "/" + q("a:blip"))
            xfrm = child.find(q("p:spPr") + "/" + q("a:xfrm"))
            off = xfrm.find(q("a:off"))
            ext = xfrm.find(q("a:ext"))
            shapes.append({"kind": "pic", "name": cnv.get("name", ""),
                           "id": int(cnv.get("id", "0")),
                           "rid": blip.get(q("r:embed")),
                           "x": int(off.get("x")), "y": int(off.get("y")),
                           "cx": int(ext.get("cx")), "cy": int(ext.get("cy"))})
    return shapes


def read_deck(path):
    with zipfile.ZipFile(path) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    pres_rels = parse_rels(entries["ppt/_rels/presentation.xml.rels"])
    pres = ET.fromstring(entries["ppt/presentation.xml"])
    slides = []
    for sld_id in pres.iter(q("p:sldId")):
        target = pres_rels[sld_id.get(q("r:id"))][1]
        part = _norm("ppt/presentation.xml", target)
        root = ET.fromstring(entries[part])
        csld = root.find(q("p:cSld"))
        rels_part = part.rsplit("/", 1)[0] + "/_rels/" + part.rsplit("/", 1)[1] + ".rels"
        rels = parse_rels(entries[rels_part]) if rels_part in entries else {}
        layout_part = None
        notes_part = None
        media_targets = {}
        for rid, (typ, tgt) in rels.items():
            if typ == REL_TYPES["layout"]:
                layout_part = _norm(part, tgt)
            elif typ == REL_TYPES["notes"]:
                notes_part = _norm(part, tgt)
            elif typ == REL_TYPES["image"]:
                media_targets[rid] = _norm(part, tgt)
        notes = ""
        if notes_part and notes_part in entries:
            notes_root = ET.fromstring(entries[notes_part])
            lines = []
            for para in notes_root.iter(q("a:p")):
                lines.append("".join(t.text or "" for t in para.iter(q("a:t"))))
            notes = "\n".join(lines)
        shapes = _parse_shapes(csld.find(q("p:spTree")))
        for shape in shapes:
            if shape["kind"] == "pic":
                shape["media_part"] = media_targets.get(shape["rid"])
        slides.append({"part": part, "role": csld.get("name", ""), "shapes": shapes,
                       "notes": notes, "notes_part": notes_part, "layout_part": layout_part})
    template_parts = sorted(name for name in entries
                            if name.startswith(("ppt/slideMasters/", "ppt/slideLayouts/",
                                                "ppt/theme/", "ppt/notesMasters/")))
    return {"entries": entries, "slides": slides, "template_parts": template_parts}


def shape_text(shape):
    return "\n".join(shape.get("paragraphs", []))


def find_shape(slide, name):
    for shape in slide["shapes"]:
        if shape["name"] == name:
            return shape
    return None


def title_shape(slide):
    for shape in slide["shapes"]:
        if shape.get("ph") == "title":
            return shape
    return None


def body_shape(slide):
    for shape in slide["shapes"]:
        if shape.get("ph") == "body":
            return shape
    return None


# --------------------------------------------------------------------------
# Surgical edits (slides / notes only; template parts never touched)
# --------------------------------------------------------------------------

def replace_paragraph(xml_data, old, new):
    """Replace the single paragraph whose joined text equals old exactly."""
    root = ET.fromstring(xml_data)
    matches = []
    for para in root.iter(q("a:p")):
        text = "".join(t.text or "" for t in para.iter(q("a:t")))
        if text == old:
            matches.append(para)
    if len(matches) != 1:
        raise ValueError("expected exactly one paragraph matching %r, found %d" % (old, len(matches)))
    para = matches[0]
    runs = para.findall(q("a:r"))
    if not runs:
        raise ValueError("matched paragraph has no runs")
    first = runs[0]
    t_el = first.find(q("a:t"))
    t_el.text = new
    for run in runs[1:]:
        para.remove(run)
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def set_notes(xml_data, text):
    root = ET.fromstring(xml_data)
    tx = None
    for body in root.iter(q("p:txBody")):
        tx = body
        break
    if tx is None:
        raise ValueError("notes part has no txBody")
    for para in tx.findall(q("a:p")):
        tx.remove(para)
    for line in text.split("\n"):
        para = ET.SubElement(tx, q("a:p"))
        run = ET.SubElement(para, q("a:r"))
        ET.SubElement(run, q("a:rPr"), {"lang": "zh-CN", "dirty": "0"})
        t_el = ET.SubElement(run, q("a:t"))
        t_el.text = line
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def set_paragraphs(xml_data, shape_name, paragraphs, sz=None):
    """Rewrite the txBody of the named shape with new paragraphs."""
    root = ET.fromstring(xml_data)
    for sp in root.iter(q("p:sp")):
        cnv = sp.find(q("p:nvSpPr") + "/" + q("p:cNvPr"))
        if cnv is None or cnv.get("name") != shape_name:
            continue
        tx = sp.find(q("p:txBody"))
        template_rpr = None
        for para in tx.findall(q("a:p")):
            rpr = para.find(q("a:r") + "/" + q("a:rPr"))
            if rpr is not None and template_rpr is None:
                template_rpr = rpr
            tx.remove(para)
        for line in paragraphs:
            para = ET.SubElement(tx, q("a:p"))
            run = ET.SubElement(para, q("a:r"))
            if template_rpr is not None:
                import copy as _copy
                rpr = _copy.deepcopy(template_rpr)
                if sz is not None:
                    rpr.set("sz", str(sz))
                run.append(rpr)
            else:
                ET.SubElement(run, q("a:rPr"), {"lang": "zh-CN", "sz": str(sz or 1800)})
            t_el = ET.SubElement(run, q("a:t"))
            t_el.text = line
        return ET.tostring(root, encoding="UTF-8", xml_declaration=True)
    raise ValueError("shape %r not found" % shape_name)
