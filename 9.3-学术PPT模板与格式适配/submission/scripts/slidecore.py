#!/usr/bin/env python3
"""Shared academic-slide rules: source grounding, outline validation,
JSON-Schema checking and the final result.json gate. Standard library only."""
import json
import re
from pathlib import Path

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
ROLES = ("title", "background", "question", "method", "results",
         "discussion", "limitations", "conclusion")
DEFAULT_REQUIRED_ROLES = ("question", "method", "results", "limitations")
MAX_TITLE_CHARS = 60
MAX_BULLETS = 5
MAX_BULLET_CHARS = 90
MIN_NOTES_CHARS = 10


def numbers(text):
    return set(NUMBER_RE.findall(text))


def normalize_sources(paper):
    """paper = {title?, sections:[{id,heading?,text}], figures:[{id,kind,caption}],
    tables:[{id,caption,cells?}]} -> id-indexed dict with full text per source."""
    sources = {}
    for section in paper.get("sections", []):
        sources[section["id"]] = {
            "type": "section", "heading": section.get("heading", ""),
            "text": section.get("text", ""),
            "locator": "section %s" % section["id"]}
    for figure in paper.get("figures", []):
        sources[figure["id"]] = {
            "type": "figure", "kind": figure.get("kind", "data"),
            "text": figure.get("caption", ""),
            "locator": "figure %s" % figure["id"]}
    for table in paper.get("tables", []):
        cells = table.get("cells", [])
        cell_text = "\n".join(" | ".join(str(cell) for cell in row) for row in cells)
        text = table.get("caption", "")
        if cell_text:
            text += "\n" + cell_text
        sources[table["id"]] = {
            "type": "table", "kind": "data", "text": text,
            "locator": "table %s" % table["id"]}
    return sources


def sources_empty(sources):
    return not any(item["text"].strip() for item in sources.values())


def all_source_text(sources):
    return "\n".join(item["text"] for item in sources.values())


def grounding_corpus(sources, slide):
    """Texts the slide is allowed to draw numbers from: cited sources plus
    captions of referenced figures/tables. Title slides may use the whole paper."""
    if slide.get("role") == "title":
        return all_source_text(sources)
    parts = []
    for evidence in slide.get("evidence", []):
        item = sources.get(evidence.get("source_id", ""))
        if item:
            parts.append(item["text"])
    for ref in slide.get("figure_refs", []):
        item = sources.get(ref.get("id", ""))
        if item:
            parts.append(item["text"])
    return "\n".join(parts)


def validate_outline(sources, outline, task):
    """Return (errors, warnings). Errors block building; nothing is patched."""
    errors, warnings = [], []
    slides = outline.get("slides", [])
    if not isinstance(slides, list) or not slides:
        return ["outline has no slides; empty input cannot produce a deck"], warnings
    if sources_empty(sources):
        errors.append("source material is empty; no grounded deck can be built")
    limit = task.get("slide_limit")
    if limit is not None and len(slides) > int(limit):
        errors.append("slide count %d exceeds task limit %d" % (len(slides), int(limit)))
    required = tuple(task.get("required_roles", DEFAULT_REQUIRED_ROLES))
    roles = [slide.get("role", "") for slide in slides]
    if roles[0] != "title":
        errors.append("first slide must have role 'title'")
    for role in required:
        if role not in roles:
            errors.append("required storyline role missing: %s" % role)
    for index, slide in enumerate(slides, start=1):
        where = "slide %d" % index
        role = slide.get("role", "")
        if role not in ROLES:
            errors.append("%s: unknown role %r" % (where, role))
        title = slide.get("title", "")
        if not title.strip():
            errors.append("%s: empty title/claim" % where)
        elif len(title) > MAX_TITLE_CHARS:
            errors.append("%s: title longer than %d chars" % (where, MAX_TITLE_CHARS))
        bullets = slide.get("bullets", [])
        if not isinstance(bullets, list):
            errors.append("%s: bullets must be a list" % where)
            bullets = []
        if len(bullets) > MAX_BULLETS:
            errors.append("%s: %d bullets exceed density cap %d" % (where, len(bullets), MAX_BULLETS))
        for bullet in bullets:
            if not str(bullet).strip():
                errors.append("%s: empty bullet" % where)
            elif len(bullet) > MAX_BULLET_CHARS:
                errors.append("%s: bullet longer than %d chars: %r" % (where, MAX_BULLET_CHARS, bullet[:30]))
        if role != "title":
            evidence = slide.get("evidence", [])
            if not evidence:
                errors.append("%s: content slide has no evidence mapping" % where)
            for item in evidence:
                sid = item.get("source_id", "")
                quote = item.get("quote", "")
                if sid not in sources:
                    errors.append("%s: evidence source_id %r not in paper" % (where, sid))
                    continue
                if not quote.strip():
                    errors.append("%s: empty evidence quote for %s" % (where, sid))
                elif quote not in sources[sid]["text"]:
                    errors.append("%s: evidence quote for %s is not verbatim in source" % (where, sid))
            notes = slide.get("notes", "")
            if len(notes.strip()) < MIN_NOTES_CHARS:
                errors.append("%s: speaker notes missing or shorter than %d chars" % (where, MIN_NOTES_CHARS))
            joined = "\n".join(bullets)
            if notes.strip() and (notes.strip() == joined.strip() or notes.strip() == title.strip()):
                errors.append("%s: notes merely repeat slide text" % where)
            elif bullets and all(bullet in notes for bullet in bullets):
                errors.append("%s: notes contain every bullet verbatim (copy, not guidance)" % where)
        for ref in slide.get("figure_refs", []):
            fid = ref.get("id", "")
            use = ref.get("use", "data")
            if fid not in sources or sources[fid]["type"] not in ("figure", "table"):
                errors.append("%s: figure/table ref %r does not exist in paper" % (where, fid))
                continue
            if use not in ("data", "schematic", "illustration"):
                errors.append("%s: unknown figure use %r for %s" % (where, use, fid))
            kind = sources[fid].get("kind", "data")
            if use == "data" and kind == "schematic":
                errors.append("%s: schematic %s presented as experimental data" % (where, fid))
        corpus = grounding_corpus(sources, slide)
        allowed = numbers(corpus)
        slide_text = title + "\n" + "\n".join(bullets)
        for number in sorted(numbers(slide_text) - allowed):
            errors.append("%s: number %s not found in cited source text (fabricated or mis-cited)" % (where, number))
    return errors, warnings


# --------------------------------------------------------------------------
# Minimal recursive JSON Schema checker (subset used by output contracts)
# --------------------------------------------------------------------------

def schema_errors(value, schema, path="$"):
    errors = []
    kind = schema.get("type")
    type_map = {"object": dict, "array": list, "string": str,
                "integer": int, "number": (int, float), "boolean": bool}
    if kind:
        expected = type_map[kind]
        ok = isinstance(value, expected) and not (kind in ("integer", "number") and isinstance(value, bool))
        if not ok:
            errors.append("%s: expected type %s" % (path, kind))
            return errors
    if "enum" in schema and value not in schema["enum"]:
        errors.append("%s: value %r not in enum %r" % (path, value, schema["enum"]))
    if isinstance(value, str) and len(value) < schema.get("minLength", 0):
        errors.append("%s: shorter than minLength %d" % (path, schema["minLength"]))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append("%s: below minimum %s" % (path, schema["minimum"]))
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append("%s: fewer than minItems %d" % (path, schema["minItems"]))
        if "items" in schema:
            for i, item in enumerate(value):
                errors.extend(schema_errors(item, schema["items"], "%s[%d]" % (path, i)))
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append("%s: missing required field %s" % (path, key))
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in properties:
                    errors.append("%s: additional property %s not allowed" % (path, key))
        for key, subschema in properties.items():
            if key in value:
                errors.extend(schema_errors(value[key], subschema, "%s.%s" % (path, key)))
    return errors


def default_contract(extra_required=(), extra_properties=None):
    properties = {
        "case_id": {"type": "string", "minLength": 1},
        "status": {"type": "string", "enum": ["complete", "partial"]},
        "deck_pptx": {"type": "string", "minLength": 1},
        "slide_count": {"type": "integer", "minimum": 0},
        "render": {"type": "object", "required": ["status"],
                   "properties": {"status": {"type": "string", "enum": ["rendered", "unavailable"]},
                                  "pdf": {"type": "string"}, "tool": {"type": "string"}}},
        "uncertainty": {"type": "array"},
        "change_log": {"type": "array"},
    }
    required = ["case_id", "status", "deck_pptx", "slide_count", "render",
                "uncertainty", "change_log"]
    for key in extra_required:
        required.append(key)
        properties.setdefault(key, {"type": "string", "minLength": 1})
    if extra_properties:
        properties.update(extra_properties)
    return {"type": "object", "required": required, "properties": properties}


def check_result(result, contract, case_id, actual_slide_count, result_dir):
    errors = schema_errors(result, contract)
    if result.get("case_id") != case_id:
        errors.append("result case_id %r does not match input %r" % (result.get("case_id"), case_id))
    if result.get("status") != "complete":
        errors.append("partial or unfinished delivery cannot pass the final gate")
    if result.get("slide_count") != actual_slide_count:
        errors.append("result slide_count %r != actual %d" % (result.get("slide_count"), actual_slide_count))
    deck = result.get("deck_pptx", "")
    if isinstance(deck, str) and deck:
        deck_path = Path(deck)
        if not deck_path.is_absolute():
            deck_path = Path(result_dir) / deck_path
        if not deck_path.is_file():
            errors.append("declared deck_pptx does not exist: %s" % deck)
    render = result.get("render", {})
    if isinstance(render, dict):
        if render.get("status") == "rendered":
            pdf = render.get("pdf", "")
            pdf_path = Path(pdf)
            if not pdf_path.is_absolute():
                pdf_path = Path(result_dir) / pdf_path
            if not pdf or not pdf_path.is_file() or pdf_path.stat().st_size == 0:
                errors.append("render marked rendered but pdf export is missing or empty")
        elif render.get("status") == "unavailable" and not result.get("uncertainty"):
            errors.append("render unavailable must be declared in uncertainty")
    return errors


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump_json(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    raise SystemExit(code)
