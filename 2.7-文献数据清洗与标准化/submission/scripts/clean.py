#!/usr/bin/env python3
"""Rule-numbered literature data cleaning with full row-level traceability.

Rules (fixed ids, documented in references/rules.md):
  R01 field mapping via field_map (unmapped -> review, never guessed)
  R02 locale-aware number parsing; ranges kept as {min,max}; missing stays null
  R03 unit conversion by dimensional algebra (unknown/incompatible -> review)
  R04 duplicate merge only on identical (source, field, substance, condition, value, unit)
  R05 no imputation: missing input -> null output
Subcommands: clean (produce cleaned/changes/review/report), check (recompute and diff).
Standard library only; deterministic; no network.
"""
import argparse
import json
import re
import sys
from pathlib import Path

RULE_IDS = {"R01", "R02", "R03", "R04", "R05"}
MISSING_TOKENS = {"", "na", "n/a", "nr", "nd", "not reported", "missing", "-", "null"}
DIM_KEYS = ("kg", "m", "s", "mol", "K", "A")
BASE_UNITS = {
    "g": ((1, 0, 0, 0, 0, 0), 1e-3), "m": ((0, 1, 0, 0, 0, 0), 1.0),
    "s": ((0, 0, 1, 0, 0, 0), 1.0), "min": ((0, 0, 1, 0, 0, 0), 60.0),
    "h": ((0, 0, 1, 0, 0, 0), 3600.0), "mol": ((0, 0, 0, 1, 0, 0), 1.0),
    "K": ((0, 0, 0, 0, 1, 0), 1.0), "A": ((0, 0, 0, 0, 0, 1), 1.0),
    "L": ((0, 3, 0, 0, 0, 0), 1e-3), "Pa": ((1, -1, -2, 0, 0, 0), 1.0),
    "bar": ((1, -1, -2, 0, 0, 0), 1e5), "atm": ((1, -1, -2, 0, 0, 0), 101325.0),
    "J": ((1, 2, -2, 0, 0, 0), 1.0), "eV": ((1, 2, -2, 0, 0, 0), 1.602176634e-19),
    "W": ((1, 2, -3, 0, 0, 0), 1.0), "N": ((1, 1, -2, 0, 0, 0), 1.0),
    "V": ((1, 2, -3, 0, 0, -1), 1.0), "Hz": ((0, 0, -1, 0, 0, 0), 1.0),
    "C": ((0, 0, 1, 0, 0, 1), 1.0), "1": ((0, 0, 0, 0, 0, 0), 1.0),
    "dimensionless": ((0, 0, 0, 0, 0, 0), 1.0),
}
PREFIXES = {"n": 1e-9, "u": 1e-6, "\u00b5": 1e-6, "\u03bc": 1e-6, "m": 1e-3, "c": 1e-2, "d": 1e-1, "da": 10.0, "k": 1e3, "M": 1e6, "G": 1e9}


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


def parse_unit_token(token):
    token = token.strip()
    if token == "1":
        return (0,) * 6, 1.0
    if token in {"degC", "\u00b0C"}:
        return ("affine_c",)
    if token in {"degF", "\u00b0F"}:
        return ("affine_f",)
    match = re.fullmatch(r"([A-Za-z\u00b5\u03bc]+)(?:\^(-?\d+)|(-?\d+))?", token)
    if not match:
        raise ValueError(f"unparseable unit token {token!r}")
    name = match.group(1)
    exponent = int(next((group for group in match.groups()[1:] if group is not None), None) or 1)
    if name in BASE_UNITS:
        dims, factor = BASE_UNITS[name]
    else:
        prefix = next((prefix for prefix in sorted(PREFIXES, key=len, reverse=True) if name.startswith(prefix) and name[len(prefix):] in BASE_UNITS), None)
        if prefix is None:
            raise ValueError(f"unknown unit {name!r}")
        dims, base_factor = BASE_UNITS[name[len(prefix):]]
        factor = base_factor * PREFIXES[prefix]
    return tuple(value * exponent for value in dims), factor ** exponent


def parse_unit(unit):
    unit = clean_text(unit)
    if not unit:
        raise ValueError("empty unit")
    if unit in {"degC", "\u00b0C", "degF", "\u00b0F"}:
        return parse_unit_token(unit)
    parts = re.split(r"([*/])", unit.replace("**", "^"))
    dims = [0] * 6
    factor = 1.0
    sign = 1
    for token in parts:
        if token == "*":
            sign = 1
        elif token == "/":
            sign = -1
        elif token.strip():
            token_dims, token_factor = parse_unit_token(token)
            dims = [left + sign * right for left, right in zip(dims, token_dims)]
            factor *= token_factor ** sign
    return tuple(dims), factor


def conversion_factor(source_unit, target_unit):
    source = parse_unit(source_unit)
    target = parse_unit(target_unit)
    if isinstance(source[0], str) or isinstance(target[0], str):
        if source_unit in {"degC", "\u00b0C"} and target_unit == "K":
            return ("affine_c",)
        if source_unit in {"degF", "\u00b0F"} and target_unit == "K":
            return ("affine_f",)
        raise ValueError("affine temperature units cannot be compounded")
    if source[0] != target[0]:
        raise ValueError(f"incompatible dimensions: {source_unit} -> {target_unit}")
    return source[1] / target[1]


def apply_factor(value, factor):
    if factor == "affine_c":
        return value + 273.15
    if factor == "affine_f":
        return (value - 32.0) * 5.0 / 9.0 + 273.15
    return value * factor


def parse_number(text, locale):
    token = clean_text(text)
    if locale == "de-DE":
        token = token.replace(".", "").replace(",", ".")
    else:
        token = token.replace(",", "")
    if not re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", token):
        raise ValueError(f"unparseable number {text!r} under locale {locale}")
    return float(token)


def parse_value(raw, locale):
    if raw is None:
        return None
    text = clean_text(raw)
    if text.casefold() in MISSING_TOKENS:
        return None
    for separator in ("\u2013", "\u2014", "~", " to ", " - ", "-"):
        if separator in text:
            left, right = text.split(separator, 1)
            try:
                lo, hi = parse_number(left, locale), parse_number(right, locale)
            except ValueError:
                continue
            if lo > hi:
                lo, hi = hi, lo
            return {"min": lo, "max": hi}
    return parse_number(text, locale)


def normalize_field(field_raw, field_map):
    if field_raw in field_map:
        return field_raw
    folded = {clean_text(key).casefold(): key for key in field_map}
    return folded.get(clean_text(field_raw).casefold())


def dedup_key(row, mapping, value, unit):
    context = row.get("context", {})
    return (row.get("source_id"), mapping["target_field"], clean_text(context.get("substance")), clean_text(context.get("condition")), json.dumps(value, sort_keys=True), unit)


def build_cleaned(records):
    """Pure function: returns (cleaned_rows, changes, review, report) or raises ValueError."""
    errors = []
    rows = records.get("rows", [])
    field_map = records.get("field_map", {})
    if not isinstance(rows, list) or not isinstance(field_map, dict):
        raise ValueError("records.rows must be an array and field_map an object")
    seen_ids = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or not clean_text(row.get("row_id")) or not clean_text(row.get("source_id")):
            raise ValueError(f"rows[{index}]: row_id and source_id required")
        if row["row_id"] in seen_ids:
            raise ValueError(f"rows[{index}]: duplicate row_id {row['row_id']}")
        seen_ids.add(row["row_id"])
    cleaned = []
    changes = []
    review = []
    by_key = {}
    for row in rows:
        row_id = row["row_id"]
        mapping_key = normalize_field(row.get("field_raw", ""), field_map)
        if mapping_key is None:
            review.append({"row_id": row_id, "source_id": row["source_id"], "reason": "unmapped_field", "field_raw": row.get("field_raw"), "raw_value": row.get("raw_value"), "raw_unit": row.get("raw_unit")})
            continue
        mapping = field_map[mapping_key]
        if not isinstance(mapping, dict) or not clean_text(mapping.get("target_field")) or not clean_text(mapping.get("target_unit")):
            review.append({"row_id": row_id, "source_id": row["source_id"], "reason": "invalid_field_map_entry", "field_raw": row.get("field_raw"), "raw_value": row.get("raw_value"), "raw_unit": row.get("raw_unit")})
            continue
        changes.append({"row_id": row_id, "rule_id": "R01", "field": "field", "before": row.get("field_raw"), "after": mapping["target_field"], "formula": "field_map lookup"})
        locale = row.get("locale", "en-US")
        try:
            value = parse_value(row.get("raw_value"), locale)
        except ValueError as error:
            review.append({"row_id": row_id, "source_id": row["source_id"], "reason": "unparseable_value", "field_raw": row.get("field_raw"), "raw_value": row.get("raw_value"), "raw_unit": row.get("raw_unit"), "detail": str(error)})
            continue
        if value is None:
            changes.append({"row_id": row_id, "rule_id": "R05", "field": "value", "before": row.get("raw_value"), "after": None, "formula": "missing token kept null; no imputation"})
            cleaned.append({"row_id": row_id, "source_id": row["source_id"], "locator": row.get("locator"), "target_field": mapping["target_field"], "value": None, "unit": mapping["target_unit"], "status": "missing", "context": row.get("context", {}), "merged_row_ids": [], "rules_applied": ["R01", "R05"]})
            continue
        changes.append({"row_id": row_id, "rule_id": "R02", "field": "value", "before": row.get("raw_value"), "after": value, "formula": f"locale {locale} parse; ranges kept as min/max"})
        raw_unit = clean_text(row.get("raw_unit"))
        target_unit = mapping["target_unit"]
        try:
            factor = conversion_factor(raw_unit, target_unit) if raw_unit else None
            if factor is None:
                raise ValueError("empty raw unit")
        except ValueError as error:
            review.append({"row_id": row_id, "source_id": row["source_id"], "reason": "unknown_or_incompatible_unit", "field_raw": row.get("field_raw"), "raw_value": row.get("raw_value"), "raw_unit": row.get("raw_unit"), "detail": str(error)})
            continue
        if isinstance(value, dict):
            converted = {"min": apply_factor(value["min"], factor), "max": apply_factor(value["max"], factor)}
        else:
            converted = apply_factor(value, factor)
        formula = f"{raw_unit} -> {target_unit}: value * {factor}" if isinstance(factor, float) else f"{raw_unit} -> {target_unit}: affine offset"
        changes.append({"row_id": row_id, "rule_id": "R03", "field": "value+unit", "before": {"value": value, "unit": raw_unit}, "after": {"value": converted, "unit": target_unit}, "formula": formula})
        key = dedup_key(row, mapping, converted, target_unit)
        if key in by_key:
            primary = by_key[key]
            primary["merged_row_ids"].append(row_id)
            primary["rules_applied"] = sorted(set(primary["rules_applied"]) | {"R04"})
            changes.append({"row_id": primary["row_id"], "rule_id": "R04", "field": "merged_row_ids", "before": None, "after": row_id, "formula": "identical source/field/substance/condition/value/unit key"})
            continue
        entry = {"row_id": row_id, "source_id": row["source_id"], "locator": row.get("locator"), "target_field": mapping["target_field"], "value": converted, "unit": target_unit, "status": "ok", "context": row.get("context", {}), "merged_row_ids": [], "rules_applied": ["R01", "R02", "R03"]}
        cleaned.append(entry)
        by_key[key] = entry
    report = {
        "input_rows": len(rows),
        "cleaned_rows": len(cleaned),
        "merged_rows": sum(len(entry["merged_row_ids"]) for entry in cleaned),
        "missing_values": sum(1 for entry in cleaned if entry["status"] == "missing"),
        "review_rows": len(review),
        "rule_ids": sorted(RULE_IDS),
    }
    if report["cleaned_rows"] + report["merged_rows"] + report["review_rows"] != report["input_rows"]:
        raise ValueError("internal coverage invariant violated")
    return cleaned, changes, review, report


def command_clean(args):
    records = read_json(args.records)
    try:
        cleaned, changes, review, report = build_cleaned(records)
    except ValueError as error:
        emit({"status": "invalid", "errors": [str(error)]}, 1)
    write_json(args.out + "/cleaned.json", {"case_id": clean_text(records.get("case_id")), "output_contract": records.get("output_contract"), "rows": cleaned})
    with Path(args.out + "/changes.jsonl").open("w", encoding="utf-8") as handle:
        for change in changes:
            handle.write(json.dumps(change, ensure_ascii=False) + "\n")
    write_json(args.out + "/review.json", review)
    write_json(args.out + "/report.json", report)
    emit({"status": "cleaned", **report, "out_dir": args.out})


def command_check(args):
    records = read_json(args.records)
    cleaned_doc = read_json(args.cleaned)
    review = read_json(args.review)
    changes = []
    with Path(args.changes).open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                changes.append(json.loads(line))
    result = read_json(args.result) if args.result else None
    errors = []
    warnings = []
    try:
        expected_cleaned, expected_changes, expected_review, report = build_cleaned(records)
    except ValueError as error:
        emit({"status": "invalid", "errors": [f"records: {error}"]}, 1)
    provided = cleaned_doc.get("rows", [])
    if provided != expected_cleaned:
        provided_by_id = {row.get("row_id"): row for row in provided if isinstance(row, dict)}
        expected_by_id = {row["row_id"]: row for row in expected_cleaned}
        for row_id in sorted(set(provided_by_id) | set(expected_by_id)):
            if provided_by_id.get(row_id) != expected_by_id.get(row_id):
                errors.append(f"cleaned row {row_id} differs from rule recomputation (fabricated fill, wrong conversion or illegal merge)")
        if len(provided) != len(expected_cleaned):
            errors.append("cleaned row count differs from recomputation")
    if review != expected_review:
        errors.append("review list differs from recomputation (quarantined rows must not be silently dropped or guessed)")
    input_ids = {row["row_id"] for row in records.get("rows", []) if isinstance(row, dict)}
    if changes != expected_changes:
        errors.append("changes.jsonl differs from rule recomputation (every change must carry a valid rule id and match the applied rules)")
    for index, change in enumerate(changes):
        if not isinstance(change, dict) or change.get("rule_id") not in RULE_IDS:
            errors.append(f"changes[{index}]: invalid rule_id")
        elif change.get("row_id") not in input_ids:
            errors.append(f"changes[{index}]: change references unknown row {change.get('row_id')!r}")
    accounted = set()
    for row in provided if isinstance(provided, list) else []:
        if isinstance(row, dict):
            accounted.add(row.get("row_id"))
            accounted.update(row.get("merged_row_ids", []))
    if isinstance(review, list):
        accounted.update(item.get("row_id") for item in review if isinstance(item, dict))
    missing = sorted(input_ids - accounted)
    if missing:
        errors.append("rows unaccounted for (cleaned/merged/review): " + ", ".join(missing[:20]))
    if result is not None:
        if not isinstance(result, dict):
            errors.append("result must be an object")
        else:
            case_id = clean_text(records.get("case_id"))
            if case_id and result.get("case_id") != case_id:
                errors.append("result case_id does not match records")
            status = clean_text(result.get("status"))
            if status not in {"complete", "partial", "insufficient_evidence", "failed"}:
                errors.append("result.status must be complete/partial/insufficient_evidence/failed")
            if status == "complete" and report["review_rows"]:
                errors.append("complete status with quarantined review rows; use partial and list pending items")
            contract = records.get("output_contract")
            if isinstance(contract, dict):
                for key in contract.get("required", []):
                    if key not in result:
                        errors.append(f"result missing output_contract field: {key}")
            if not any(key in result for key in ("uncertainty", "limitations", "uncertainties")):
                warnings.append("no uncertainty/limitations field; confirm output_contract")
    emit({"status": "invalid" if errors else ("checked_with_warnings" if warnings else "checked"), "report": report, "errors": errors[:60], "warnings": warnings}, 1 if errors else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    clean = sub.add_parser("clean")
    clean.add_argument("--records", required=True)
    clean.add_argument("--out", required=True)
    clean.set_defaults(func=command_clean)
    check = sub.add_parser("check")
    check.add_argument("--records", required=True)
    check.add_argument("--cleaned", required=True)
    check.add_argument("--changes", required=True)
    check.add_argument("--review", required=True)
    check.add_argument("--result", default=None)
    check.set_defaults(func=command_check)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError) as error:
        emit({"status": "error", "message": str(error)}, 2)


if __name__ == "__main__":
    main()
