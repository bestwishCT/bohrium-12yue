#!/usr/bin/env python3
"""Cross-paper common-field comparison gate.

Reads a comparison workorder (documents + paragraphs + field definitions), builds a
field x document matrix template, and validates: verbatim per-cell evidence bound to the
exact source_document_id/paragraph_id, unreported honesty, six-dimension comparability
before any quantitative synthesis, and conflict attribution with per-document evidence.
Standard library only; deterministic; no network.
"""
import argparse
import json
import re
import sys
from pathlib import Path

DIMENSIONS = ("task", "metric", "units", "material", "pollutant", "budget")
CELL_STATUSES = {"reported", "unreported"}
GROUP_KINDS = {"quantitative", "qualitative"}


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


def value_text(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def index_workorder(workorder):
    errors = []
    documents = {}
    paragraphs = {}
    if not isinstance(workorder, dict):
        return ["workorder must be an object"], documents, paragraphs, []
    docs = workorder.get("documents", [])
    if not isinstance(docs, list):
        return ["workorder.documents must be an array"], documents, paragraphs, []
    for index, document in enumerate(docs):
        label = f"documents[{index}]"
        if not isinstance(document, dict) or not clean_text(document.get("source_document_id")):
            errors.append(f"{label}: source_document_id required")
            continue
        doc_id = document["source_document_id"]
        if doc_id in documents:
            errors.append(f"{label}: duplicate source_document_id {doc_id}")
            continue
        documents[doc_id] = document
        plist = document.get("paragraphs", [])
        if not isinstance(plist, list):
            errors.append(f"{label}: paragraphs must be an array")
            continue
        for pindex, paragraph in enumerate(plist):
            if not isinstance(paragraph, dict) or not clean_text(paragraph.get("paragraph_id")) or not isinstance(paragraph.get("text"), str):
                errors.append(f"{label}.paragraphs[{pindex}]: paragraph_id and text required")
                continue
            pid = paragraph["paragraph_id"]
            if pid in paragraphs:
                errors.append(f"{label}.paragraphs[{pindex}]: duplicate paragraph_id {pid}")
                continue
            paragraphs[pid] = {"source_document_id": doc_id, "text": paragraph["text"]}
    fields = workorder.get("fields", [])
    if not isinstance(fields, list):
        errors.append("workorder.fields must be an array")
        fields = []
    field_ids = []
    for index, field in enumerate(fields):
        if not isinstance(field, dict) or not clean_text(field.get("field_id")) or not clean_text(field.get("definition")):
            errors.append(f"fields[{index}]: field_id and definition required")
            continue
        if field["field_id"] in field_ids:
            errors.append(f"fields[{index}]: duplicate field_id {field['field_id']}")
            continue
        field_ids.append(field["field_id"])
    return errors, documents, paragraphs, field_ids


def quote_ok(paragraphs, doc_id, paragraph_id, quote):
    if paragraph_id not in paragraphs:
        return f"unknown paragraph_id {paragraph_id!r}"
    record = paragraphs[paragraph_id]
    if record["source_document_id"] != doc_id:
        return f"paragraph {paragraph_id} belongs to {record['source_document_id']}, not {doc_id}"
    if not isinstance(quote, str) or not quote.strip():
        return "empty quote"
    if quote not in record["text"]:
        return f"quote not found verbatim in paragraph {paragraph_id}"
    return None


def command_init(args):
    workorder = read_json(args.workorder)
    errors, documents, paragraphs, field_ids = index_workorder(workorder)
    if errors:
        emit({"status": "invalid", "errors": errors[:40]}, 1)
    cells = []
    for field_id in field_ids:
        for doc_id in documents:
            cells.append({"field_id": field_id, "source_document_id": doc_id, "status": "unreported", "value": None, "unit": None, "paragraph_id": None, "quote": None})
    write_json(args.out + "/matrix.template.json", {"case_id": clean_text(workorder.get("case_id")), "output_contract": workorder.get("output_contract"), "cells": cells})
    write_json(args.out + "/synthesis.template.json", {"groups": [], "conflicts": []})
    emit({"status": "initialized", "document_count": len(documents), "field_count": len(field_ids), "cell_count": len(cells), "matrix_template": args.out + "/matrix.template.json"})


def validate_matrix(workorder, matrix, documents, paragraphs, field_ids):
    errors = []
    cells = matrix.get("cells") if isinstance(matrix, dict) else None
    if not isinstance(cells, list):
        return ["matrix.cells must be an array"], {}
    expected = {(field_id, doc_id) for field_id in field_ids for doc_id in documents}
    seen = {}
    for index, cell in enumerate(cells):
        label = f"cells[{index}]"
        if not isinstance(cell, dict):
            errors.append(f"{label}: not an object")
            continue
        key = (cell.get("field_id"), cell.get("source_document_id"))
        if key not in expected:
            errors.append(f"{label}: unknown field/document pair {key}")
            continue
        if key in seen:
            errors.append(f"{label}: duplicate cell {key}")
            continue
        seen[key] = cell
        status = cell.get("status")
        if status not in CELL_STATUSES:
            errors.append(f"{label}: status must be reported/unreported")
            continue
        if status == "unreported":
            if cell.get("value") is not None or cell.get("quote") is not None or cell.get("paragraph_id") is not None:
                errors.append(f"{label}: unreported cell must keep value/quote/paragraph_id null (no fabrication)")
            continue
        if cell.get("value") is None:
            errors.append(f"{label}: reported cell needs a value")
            continue
        problem = quote_ok(paragraphs, cell.get("source_document_id"), cell.get("paragraph_id"), cell.get("quote"))
        if problem:
            errors.append(f"{label}: {problem}")
            continue
        if value_text(cell["value"]) not in cell["quote"]:
            errors.append(f"{label}: value {cell['value']!r} does not appear in its verbatim quote")
        if isinstance(cell["value"], (int, float)) and not isinstance(cell["value"], bool) and not clean_text(cell.get("unit")):
            errors.append(f"{label}: numeric value requires unit (use 'dimensionless' explicitly if needed)")
    missing = sorted(expected - set(seen))
    if missing:
        errors.append("missing matrix cells (full field x document coverage required): " + ", ".join(str(pair) for pair in missing[:15]))
    return errors, seen


def validate_synthesis(synthesis, seen, paragraphs, documents):
    errors = []
    if not isinstance(synthesis, dict):
        return ["synthesis must be an object"]
    groups = synthesis.get("groups", [])
    if not isinstance(groups, list):
        return ["synthesis.groups must be an array"]
    for index, group in enumerate(groups):
        label = f"groups[{index}]"
        if not isinstance(group, dict) or not clean_text(group.get("group_id")):
            errors.append(f"{label}: group_id required")
            continue
        kind = group.get("kind")
        if kind not in GROUP_KINDS:
            errors.append(f"{label}: kind must be quantitative/qualitative")
            continue
        members = group.get("document_ids", [])
        if not isinstance(members, list) or len(members) < 2 or any(doc_id not in documents for doc_id in members) or len(set(members)) != len(members):
            errors.append(f"{label}: needs >=2 distinct known document_ids (single-paper summary is not comparison)")
            continue
        field_id = group.get("field_id")
        comparability = group.get("comparability")
        if not isinstance(comparability, dict) or any(dim not in comparability for dim in DIMENSIONS):
            errors.append(f"{label}: comparability must cover all six dimensions {DIMENSIONS}")
            continue
        all_comparable = True
        for dim in DIMENSIONS:
            entry = comparability[dim]
            if not isinstance(entry, dict) or not isinstance(entry.get("comparable"), bool):
                errors.append(f"{label}: comparability.{dim} needs boolean comparable")
                all_comparable = False
                continue
            basis = entry.get("basis", [])
            if not isinstance(basis, list):
                errors.append(f"{label}: comparability.{dim}.basis must be an array")
                all_comparable = False
                continue
            for item in basis:
                if not isinstance(item, dict):
                    errors.append(f"{label}: comparability.{dim} basis item must be an object")
                    continue
                problem = quote_ok(paragraphs, item.get("source_document_id"), item.get("paragraph_id"), item.get("quote"))
                if problem:
                    errors.append(f"{label}: comparability.{dim}: {problem}")
            if not entry["comparable"]:
                all_comparable = False
                if not basis or not clean_text(entry.get("note")):
                    errors.append(f"{label}: noncomparable dimension {dim} needs evidence basis and note (preserve, do not drop)")
        if kind == "quantitative":
            if not all_comparable:
                errors.append(f"{label}: quantitative synthesis forbidden while any dimension is noncomparable; use qualitative or a comparable subset")
            for doc_id in members:
                cell = seen.get((field_id, doc_id))
                if cell is None or cell.get("status") != "reported":
                    errors.append(f"{label}: quantitative group member {doc_id} has no reported value for field {field_id!r}")
    conflicts = synthesis.get("conflicts", [])
    if not isinstance(conflicts, list):
        return errors + ["synthesis.conflicts must be an array"]
    for index, conflict in enumerate(conflicts):
        label = f"conflicts[{index}]"
        if not isinstance(conflict, dict) or not clean_text(conflict.get("conflict_id")) or not clean_text(conflict.get("attribution")):
            errors.append(f"{label}: conflict_id and attribution required")
            continue
        members = conflict.get("document_ids", [])
        if not isinstance(members, list) or len(members) < 2 or any(doc_id not in documents for doc_id in members):
            errors.append(f"{label}: needs >=2 known document_ids")
            continue
        evidence = conflict.get("evidence", [])
        if not isinstance(evidence, list):
            errors.append(f"{label}: evidence must be an array")
            continue
        covered = set()
        for item in evidence:
            if not isinstance(item, dict):
                errors.append(f"{label}: evidence item must be an object")
                continue
            problem = quote_ok(paragraphs, item.get("source_document_id"), item.get("paragraph_id"), item.get("quote"))
            if problem:
                errors.append(f"{label}: {problem}")
            else:
                covered.add(item["source_document_id"])
        missing_docs = set(members) - covered
        if missing_docs:
            errors.append(f"{label}: conflict evidence missing for documents {sorted(missing_docs)}")
    return errors


def command_check(args):
    workorder = read_json(args.workorder)
    matrix = read_json(args.matrix)
    synthesis = read_json(args.synthesis)
    result = read_json(args.result)
    errors, documents, paragraphs, field_ids = index_workorder(workorder)
    errors = [f"workorder: {message}" for message in errors]
    if not isinstance(result, dict):
        errors.append("result must be an object")
        result = {}
    matrix_errors, seen = validate_matrix(workorder, matrix, documents, paragraphs, field_ids)
    errors.extend(f"matrix: {message}" for message in matrix_errors)
    errors.extend(f"synthesis: {message}" for message in validate_synthesis(synthesis, seen, paragraphs, documents))
    case_id = clean_text(workorder.get("case_id"))
    if case_id and result.get("case_id") != case_id:
        errors.append("result case_id does not match workorder")
    status = clean_text(result.get("status"))
    if status not in {"complete", "partial", "insufficient_evidence", "failed"}:
        errors.append("result.status must be complete/partial/insufficient_evidence/failed")
    unreported = sum(1 for cell in seen.values() if cell.get("status") == "unreported")
    declared = result.get("unreported_count")
    if declared is not None and declared != unreported:
        errors.append("result.unreported_count does not match matrix")
    if len(documents) >= 2 and isinstance(synthesis, dict) and not synthesis.get("groups") and not synthesis.get("conflicts"):
        errors.append("multi-document input requires at least one comparison group or conflict (single-paper summary does not satisfy the task)")
    contract = workorder.get("output_contract")
    if isinstance(contract, dict):
        for key in contract.get("required", []):
            if key not in result:
                errors.append(f"result missing output_contract field: {key}")
    warnings = []
    if not any(key in result for key in ("uncertainty", "limitations", "uncertainties")):
        warnings.append("no uncertainty/limitations field; confirm output_contract")
    emit({"status": "invalid" if errors else ("checked_with_warnings" if warnings else "checked"), "document_count": len(documents), "field_count": len(field_ids), "cell_count": len(seen), "unreported_count": unreported, "errors": errors[:60], "warnings": warnings}, 1 if errors else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--workorder", required=True)
    init.add_argument("--out", required=True)
    init.set_defaults(func=command_init)
    check = sub.add_parser("check")
    check.add_argument("--workorder", required=True)
    check.add_argument("--matrix", required=True)
    check.add_argument("--synthesis", required=True)
    check.add_argument("--result", required=True)
    check.set_defaults(func=command_check)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError) as error:
        emit({"status": "error", "message": str(error)}, 2)


if __name__ == "__main__":
    main()
