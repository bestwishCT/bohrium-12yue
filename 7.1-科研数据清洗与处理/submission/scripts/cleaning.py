#!/usr/bin/env python3
"""Auditable research-table cleaning: profile, rule-driven clean, independent re-check.

Python 3.9+ standard library only. Deterministic, no network access.
Every modified cell is logged (original -> new + rule + reason); missing or
invalid source values are never imputed. The `check` subcommand replays the
change log against the original snapshot and rejects silent edits, fabricated
values, wrong unit factors, dropped rows/columns and inconsistent reports.
"""
import argparse
import csv
import io
import json
import re
import sys
from datetime import datetime
from pathlib import Path

DEFAULT_MISSING_TOKENS = ["", " ", "NA", "N/A", "na", "n/a", "NULL", "null", "NaN", "-", "--"]
ALLOWED_ACTIONS = {"to_missing", "convert_unit", "parse_number", "normalize_key", "normalize_date", "trim_text"}
FORBIDDEN_ACTIONS = {"impute", "fill", "fillna", "fill_missing", "interpolate", "mean_fill", "median_fill",
                     "drop_column", "delete_column", "smooth", "replace_value", "fabricate"}


def fail(errors):
    print(json.dumps({"status": "rejected", "errors": errors}, ensure_ascii=False, indent=2))
    raise SystemExit(1)


def ok(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def read_table(path):
    """Return (columns, rows) with every cell kept as its original string."""
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        value = json.loads(text)
        rows_raw = value["rows"] if isinstance(value, dict) and "rows" in value else value
        if not isinstance(rows_raw, list):
            raise ValueError("JSON table must be a list of row objects or {'rows': [...]}")
        columns = []
        for row in rows_raw:
            if not isinstance(row, dict):
                raise ValueError("JSON table rows must be objects")
            for key in row:
                if key not in columns:
                    columns.append(key)
        rows = [{c: ("" if row.get(c) is None else str(row.get(c, ""))) for c in columns} for row in rows_raw]
        return columns, rows
    reader = csv.reader(io.StringIO(text))
    records = list(reader)
    if not records:
        return [], []
    columns = records[0]
    if len(set(columns)) != len(columns):
        raise ValueError("duplicate column names in header")
    rows = []
    for record in records[1:]:
        if len(record) != len(columns):
            raise ValueError(f"row width {len(record)} != header width {len(columns)}")
        rows.append(dict(zip(columns, record)))
    return columns, rows


def write_csv(path, columns, rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([row[c] for c in columns])
    Path(path).write_text(buffer.getvalue(), encoding="utf-8")


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def is_missing(value, tokens):
    return value.strip() in {t.strip() for t in tokens} or value in tokens


def parse_number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_rules(path):
    rules = json.loads(Path(path).read_text(encoding="utf-8"))
    errors = []
    for column, spec in rules.get("columns", {}).items():
        for op in spec.get("operations", []):
            action = op.get("action", "")
            if action in FORBIDDEN_ACTIONS:
                errors.append(f"forbidden action '{action}' on column '{column}': imputing or fabricating source values is not allowed")
            elif action not in ALLOWED_ACTIONS:
                errors.append(f"unknown action '{action}' on column '{column}'; allowed: {sorted(ALLOWED_ACTIONS)}")
            if not str(op.get("reason", "")).strip():
                errors.append(f"operation '{action}' on column '{column}' has no reason")
            if action == "convert_unit":
                factor = op.get("factor")
                if not isinstance(factor, (int, float)) or factor <= 0:
                    errors.append(f"convert_unit on '{column}' needs a positive numeric factor")
                if not op.get("from") or not op.get("to"):
                    errors.append(f"convert_unit on '{column}' needs explicit from/to units")
    dedupe = rules.get("dedupe")
    if dedupe is not None:
        if not dedupe.get("key"):
            errors.append("dedupe requires an explicit key column list")
        if dedupe.get("keep", "first") not in ("first", "last"):
            errors.append("dedupe keep must be 'first' or 'last'")
        if not str(dedupe.get("reason", "")).strip():
            errors.append("dedupe requires a reason")
    if errors:
        fail(errors)
    return rules


def apply_operation(value, op, tokens):
    """Return (new_value, changed, note). Missing values are never given content."""
    action = op["action"]
    if action == "to_missing":
        extra = op.get("tokens", [])
        if value in extra or value.strip() in {t.strip() for t in extra}:
            return "", value != "", "missing_token"
        return value, False, None
    if is_missing(value, tokens):
        return value, False, "skipped_missing"
    if action == "trim_text":
        new = value.strip()
        return new, new != value, "trim"
    if action == "normalize_key":
        new = value.strip()
        new = re.sub(r"\s+", " ", new)
        if op.get("case") == "upper":
            new = new.upper()
        elif op.get("case") == "lower":
            new = new.lower()
        return new, new != value, "key_normalization"
    if action == "parse_number":
        cleaned = value
        for strip in op.get("strip", []):
            cleaned = cleaned.replace(strip, "")
        number = parse_number(cleaned)
        if number is None:
            return value, False, "unparseable_left_untouched"
        new = cleaned.strip()
        return new, new != value, "number_format"
    if action == "convert_unit":
        number = parse_number(value)
        if number is None:
            return value, False, "unparseable_left_untouched"
        factor = float(op["factor"])
        decimals = op.get("decimals")
        converted = number * factor
        new = repr(round(converted, decimals)) if isinstance(decimals, int) else repr(converted)
        if new.endswith(".0") and isinstance(decimals, int) and decimals == 0:
            new = new[:-2]
        return new, new != value, "unit_conversion"
    if action == "normalize_date":
        for fmt in op.get("formats", ["%Y-%m-%d"]):
            try:
                parsed = datetime.strptime(value.strip(), fmt)
                new = parsed.strftime("%Y-%m-%d")
                return new, new != value, "date_normalization"
            except ValueError:
                continue
        return value, False, "unparseable_left_untouched"
    return value, False, None


def cmd_profile(args):
    columns, rows = read_table(args.data)
    dictionary = json.loads(Path(args.dictionary).read_text(encoding="utf-8")) if args.dictionary else {}
    tokens = dictionary.get("missing_tokens", DEFAULT_MISSING_TOKENS)
    fields = {}
    for column in columns:
        spec = dictionary.get("columns", {}).get(column, {})
        values = [row[column] for row in rows]
        missing_counts = {}
        for value in values:
            if is_missing(value, tokens):
                missing_counts[value] = missing_counts.get(value, 0) + 1
        invalid, out_of_range = [], []
        if spec.get("type") == "number":
            for index, value in enumerate(values):
                if is_missing(value, tokens):
                    continue
                number = parse_number(value)
                if number is None:
                    invalid.append({"row_index": index, "value": value})
                    continue
                lo, hi = spec.get("physical_min"), spec.get("physical_max")
                if (lo is not None and number < lo) or (hi is not None and number > hi):
                    out_of_range.append({"row_index": index, "value": value, "bounds": [lo, hi]})
        fields[column] = {
            "declared_type": spec.get("type", "unknown"),
            "declared_unit": spec.get("unit"),
            "n_rows": len(rows),
            "missing_count": sum(missing_counts.values()),
            "missing_token_counts": missing_counts,
            "invalid_numeric": invalid,
            "out_of_physical_range": out_of_range,
        }
    key = dictionary.get("duplicate_key") or []
    duplicate_groups = []
    if key and all(k in columns for k in key):
        seen = {}
        for index, row in enumerate(rows):
            norm = tuple(re.sub(r"\s+", " ", row[k].strip()).casefold() for k in key)
            seen.setdefault(norm, []).append(index)
        duplicate_groups = [{"normalized_key": list(norm), "row_indices": idx}
                            for norm, idx in sorted(seen.items()) if len(idx) > 1]
    payload = {"status": "profiled", "n_rows": len(rows), "n_columns": len(columns),
               "fields": fields, "duplicate_groups": duplicate_groups,
               "note": "Profile only flags issues; it never modifies data or imputes values."}
    if args.out:
        write_json(args.out, payload)
    ok({k: payload[k] for k in ("status", "n_rows", "n_columns")} | {"duplicate_groups": len(duplicate_groups)})


def compute_clean(columns, rows, rules):
    """Pure engine: returns (cleaned_rows, changes, removed, flags). Raises ValueError."""
    tokens = list(dict.fromkeys(rules.get("missing_tokens", DEFAULT_MISSING_TOKENS)))
    unknown = [c for c in rules.get("columns", {}) if c not in columns]
    if unknown:
        raise ValueError(f"rules reference unknown columns: {unknown}")
    changes, flags = [], []
    working = [dict(row) for row in rows]
    for column, spec in rules.get("columns", {}).items():
        for op in spec.get("operations", []):
            for index, row in enumerate(working):
                original = row[column]
                new, changed, note = apply_operation(original, op, tokens)
                if changed:
                    if is_missing(original, tokens) and not is_missing(new, tokens) and new != "":
                        raise ValueError(f"operation would fabricate a value for missing cell row {index} column {column}")
                    changes.append({"row_index": index, "column": column, "original": original,
                                    "new": new, "rule": op["action"], "reason": op["reason"], "note": note})
                    row[column] = new
    for column, bounds in rules.get("outlier_flags", {}).items():
        if column not in columns:
            raise ValueError(f"outlier_flags references unknown column '{column}'")
        for index, row in enumerate(working):
            number = parse_number(row[column])
            if number is None:
                continue
            lo, hi = bounds.get("min"), bounds.get("max")
            if (lo is not None and number < lo) or (hi is not None and number > hi):
                flags.append({"row_index": index, "column": column, "value": row[column],
                              "bounds": [lo, hi], "action": "flag_only",
                              "reason": bounds.get("reason", "outside declared physical bounds; kept unchanged")})
    removed = []
    dedupe = rules.get("dedupe")
    if dedupe:
        key = dedupe["key"]
        missing_key = [k for k in key if k not in columns]
        if missing_key:
            raise ValueError(f"dedupe key columns not in table: {missing_key}")
        groups = {}
        for index, row in enumerate(working):
            groups.setdefault(tuple(row[k] for k in key), []).append(index)
        drop = set()
        for key_values, indices in sorted(groups.items()):
            if len(indices) < 2:
                continue
            kept = indices[0] if dedupe.get("keep", "first") == "first" else indices[-1]
            for index in indices:
                if index != kept:
                    drop.add(index)
                    removed.append({"row_index": index, "kept_row_index": kept,
                                    "key": dict(zip(key, key_values)), "reason": dedupe["reason"]})
        working = [row for index, row in enumerate(working) if index not in drop]
    cleaned_rows = [{c: row[c] for c in columns} for row in working]
    return cleaned_rows, changes, removed, flags


def cmd_clean(args):
    columns, rows = read_table(args.data)
    rules = load_rules(args.rules)
    tokens = list(dict.fromkeys(rules.get("missing_tokens", DEFAULT_MISSING_TOKENS)))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cleaned_rows, changes, removed, flags = compute_clean(columns, rows, rules)
    write_csv(out / "cleaned.csv", columns, cleaned_rows)
    write_json(out / "changes.json", changes)
    write_json(out / "removed_rows.json", removed)
    write_json(out / "flags.json", flags)
    (out / ("original" + Path(args.data).suffix.lower())).write_bytes(Path(args.data).read_bytes())
    report = build_report(columns, rows, cleaned_rows, tokens, changes, removed, flags)
    write_json(out / "report.json", report)
    ok({"status": "cleaned", "rows_in": len(rows), "rows_out": len(cleaned_rows),
        "changes": len(changes), "duplicates_removed": len(removed), "outliers_flagged": len(flags)})


def build_report(columns, original_rows, cleaned_rows, tokens, changes, removed, flags):
    per_column = {}
    for column in columns:
        per_column[column] = {
            "missing_in": sum(1 for row in original_rows if is_missing(row[column], tokens)),
            "missing_out": sum(1 for row in cleaned_rows if is_missing(row.get(column, ""), tokens)),
            "cells_changed": sum(1 for change in changes if change["column"] == column),
            "unit_conversions": sum(1 for change in changes if change["column"] == column and change["rule"] == "convert_unit"),
            "outliers_flagged": sum(1 for flag in flags if flag["column"] == column),
        }
    return {"rows_in": len(original_rows), "rows_out": len(cleaned_rows),
            "duplicates_removed": len(removed), "cells_changed": len(changes),
            "outliers_flagged": len(flags), "columns": columns, "per_column": per_column}


def cmd_check(args):
    errors = []
    orig_columns, orig_rows = read_table(args.original)
    clean_columns, clean_rows = read_table(args.cleaned)
    changes = json.loads(Path(args.changes).read_text(encoding="utf-8"))
    removed = json.loads(Path(args.removed).read_text(encoding="utf-8")) if args.removed else []
    rules = json.loads(Path(args.rules).read_text(encoding="utf-8")) if args.rules else {}
    tokens = rules.get("missing_tokens", DEFAULT_MISSING_TOKENS)
    if clean_columns != orig_columns:
        missing_cols = [c for c in orig_columns if c not in clean_columns]
        extra_cols = [c for c in clean_columns if c not in orig_columns]
        errors.append(f"column set changed silently: missing={missing_cols} extra={extra_cols}")
    replay = [dict(row) for row in orig_rows]
    seen = set()
    for change in changes:
        index, column = change.get("row_index"), change.get("column")
        if not isinstance(index, int) or not (0 <= index < len(orig_rows)) or column not in orig_columns:
            errors.append(f"change record points outside original table: row={index} column={column}")
            continue
        if (index, column) in seen:
            errors.append(f"duplicate change records for row {index} column {column}")
        seen.add((index, column))
        actual_original = orig_rows[index][column]
        if change.get("original") != actual_original:
            errors.append(f"change log original mismatch at row {index} column {column}: "
                          f"log={change.get('original')!r} actual={actual_original!r}")
        if not str(change.get("reason", "")).strip():
            errors.append(f"change at row {index} column {column} has no reason")
        if is_missing(actual_original, tokens) and str(change.get("new", "")) != "" \
                and not is_missing(str(change.get("new", "")), tokens):
            errors.append(f"fabricated value for missing cell row {index} column {column}: "
                          f"{actual_original!r} -> {change.get('new')!r} (imputation is forbidden)")
        if change.get("rule") == "convert_unit":
            op = next((o for o in rules.get("columns", {}).get(column, {}).get("operations", [])
                       if o.get("action") == "convert_unit"), None)
            before, after = parse_number(actual_original), parse_number(str(change.get("new")))
            if op is None:
                errors.append(f"unit conversion at row {index} column {column} has no declared rule")
            elif before is None or after is None:
                errors.append(f"unit conversion at row {index} column {column} on non-numeric values")
            else:
                expected = before * float(op["factor"])
                decimals = op.get("decimals")
                if isinstance(decimals, int):
                    expected = round(expected, decimals)
                if abs(after - expected) > max(1e-9, abs(expected) * 1e-9):
                    errors.append(f"unit conversion factor mismatch at row {index} column {column}: "
                                  f"{before} * {op['factor']} = {expected}, logged new={after}")
        replay[index][column] = str(change.get("new", ""))
    drop = set()
    dedupe = rules.get("dedupe")
    for record in removed:
        index = record.get("row_index")
        kept = record.get("kept_row_index")
        if not isinstance(index, int) or not (0 <= index < len(orig_rows)):
            errors.append(f"removed row index out of range: {index}")
            continue
        if dedupe is None:
            errors.append(f"row {index} removed without a declared dedupe rule")
        elif not str(record.get("reason", "")).strip():
            errors.append(f"removed row {index} has no reason")
        elif isinstance(kept, int) and 0 <= kept < len(orig_rows) and kept != index:
            key = dedupe["key"]
            if any(replay[index][k] != replay[kept][k] for k in key):
                errors.append(f"removed row {index} does not share dedupe key with kept row {kept}")
        drop.add(index)
    expected_rows = [{c: row[c] for c in orig_columns} for i, row in enumerate(replay) if i not in drop]
    if args.rules:
        try:
            exp_clean, exp_changes, exp_removed, _ = compute_clean(orig_columns, orig_rows, rules)
        except ValueError as error:
            errors.append(f"rules cannot be replayed on original: {error}")
        else:
            if changes != exp_changes:
                errors.append("change log does not match deterministic recomputation from rules + original")
            if removed != exp_removed:
                errors.append("removed_rows log does not match deterministic recomputation from rules + original")
            expected_rows = exp_clean
            drop = {record["row_index"] for record in exp_removed}
    if len(clean_rows) != len(expected_rows):
        errors.append(f"row coverage mismatch: cleaned has {len(clean_rows)} rows, "
                      f"original {len(orig_rows)} minus {len(drop)} logged removals = {len(expected_rows)}")
    else:
        for position, (expected, actual) in enumerate(zip(expected_rows, clean_rows)):
            for column in orig_columns:
                if column not in actual:
                    continue
                if expected[column] != actual[column]:
                    errors.append(f"silent edit at cleaned row {position} column {column}: "
                                  f"expected {expected[column]!r} from replay, found {actual[column]!r}")
    if args.report:
        report = json.loads(Path(args.report).read_text(encoding="utf-8"))
        expected_report = build_report(orig_columns, orig_rows, clean_rows, tokens, changes, removed,
                                       json.loads(Path(args.flags).read_text(encoding="utf-8")) if args.flags else [])
        for field in ("rows_in", "rows_out", "duplicates_removed", "cells_changed", "outliers_flagged"):
            if report.get(field) != expected_report[field]:
                errors.append(f"report field '{field}' = {report.get(field)} but recomputed = {expected_report[field]}")
        for column in orig_columns:
            reported = report.get("per_column", {}).get(column, {})
            for field, value in expected_report["per_column"][column].items():
                if reported.get(field) != value:
                    errors.append(f"report per_column['{column}'].{field} = {reported.get(field)} but recomputed = {value}")
    if errors:
        fail(errors)
    ok({"status": "checked", "rows_in": len(orig_rows), "rows_out": len(clean_rows),
        "changes_verified": len(changes), "removals_verified": len(removed)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("profile")
    p.add_argument("--data", required=True)
    p.add_argument("--dictionary")
    p.add_argument("--out")
    p = sub.add_parser("clean")
    p.add_argument("--data", required=True)
    p.add_argument("--rules", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("check")
    p.add_argument("--original", required=True)
    p.add_argument("--cleaned", required=True)
    p.add_argument("--changes", required=True)
    p.add_argument("--removed")
    p.add_argument("--flags")
    p.add_argument("--rules")
    p.add_argument("--report")
    args = parser.parse_args()
    try:
        {"profile": cmd_profile, "clean": cmd_clean, "check": cmd_check}[args.command](args)
    except (ValueError, OSError, json.JSONDecodeError, KeyError) as error:
        fail([f"{type(error).__name__}: {error}"])


if __name__ == "__main__":
    main()
