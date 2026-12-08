#!/usr/bin/env python3
"""Synthetic regression for the auditable cleaning skill (no formal case answers)."""
import copy
import csv
import hashlib
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/cleaning.py"

ORIGINAL_CSV = (
    "sample_id,site,date,conc,unit\n"
    "S-01 ,east,2024/03/05,0.52,mg/L\n"
    "s-01,east,2024/03/05,0.52,mg/L\n"
    "S-02,west,2024/03/06,-999,mg/L\n"
    "S-03,west,2024/03/07,ND,mg/L\n"
    "S-04,east,2024/03/08,1.5,mg/L\n"
    "S-05,east,2024/03/09,250,mg/L\n"
    "S-06,west,2024/03/10,,mg/L\n"
)

RULES = {
    "missing_tokens": ["", " ", "NA", "N/A", "NULL", "NaN", "-999", "ND"],
    "columns": {
        "sample_id": {"operations": [
            {"action": "normalize_key", "case": "upper", "reason": "dictionary: sample id is uppercase, stray spaces are storage faults"}]},
        "date": {"operations": [
            {"action": "normalize_date", "formats": ["%Y-%m-%d", "%Y/%m/%d"], "reason": "workorder: unify ISO dates, keep original in log"}]},
        "conc": {"operations": [
            {"action": "to_missing", "tokens": ["-999", "ND"], "reason": "dictionary: -999 and ND encode missing, not measured values"},
            {"action": "convert_unit", "from": "mg/L", "to": "ug/L", "factor": 1000, "decimals": 3,
             "reason": "workorder: report concentrations in ug/L; 1 mg/L = 1000 ug/L"}]},
    },
    "dedupe": {"key": ["sample_id", "date"], "keep": "first",
               "reason": "same sample+date is a re-export; keep first occurrence per workorder"},
    "outlier_flags": {"conc": {"min": 0, "max": 100000,
                               "reason": "published physical range 0-100 mg/L expressed in ug/L; flag only, never delete"}},
}

DICTIONARY = {
    "missing_tokens": RULES["missing_tokens"],
    "duplicate_key": ["sample_id", "date"],
    "columns": {
        "conc": {"type": "number", "unit": "mg/L", "physical_min": 0, "physical_max": 100},
        "sample_id": {"type": "text"},
        "date": {"type": "date"},
    },
}


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError:
        raise AssertionError(completed.stdout + completed.stderr)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        records = list(reader)
    return records[0], [dict(zip(records[0], record)) for record in records[1:]]


def check_args(work, out, rules=True, report=True):
    arguments = ["check", "--original", str(work / "original.csv"), "--cleaned", str(out / "cleaned.csv"),
                 "--changes", str(out / "changes.json"), "--removed", str(out / "removed_rows.json"),
                 "--flags", str(out / "flags.json")]
    if rules:
        arguments += ["--rules", str(work / "rules.json")]
    if report:
        arguments += ["--report", str(out / "report.json")]
    return arguments


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        (work / "original.csv").write_text(ORIGINAL_CSV, encoding="utf-8")
        write_json(work / "rules.json", RULES)
        write_json(work / "dictionary.json", DICTIONARY)

        profile = run(["profile", "--data", str(work / "original.csv"),
                       "--dictionary", str(work / "dictionary.json"), "--out", str(work / "profile.json")])
        detail = json.loads((work / "profile.json").read_text(encoding="utf-8"))
        assert profile["n_rows"] == 7
        assert detail["fields"]["conc"]["missing_count"] == 3
        assert detail["fields"]["conc"]["out_of_physical_range"][0]["value"] == "250"
        assert any(group["row_indices"] == [0, 1] for group in detail["duplicate_groups"])
        passed.append("profile flags missing tokens, near-duplicate keys and physical-range outliers")

        out = work / "clean"
        cleaned = run(["clean", "--data", str(work / "original.csv"), "--rules", str(work / "rules.json"), "--out", str(out)])
        assert cleaned["rows_in"] == 7 and cleaned["rows_out"] == 6 and cleaned["duplicates_removed"] == 1
        columns, rows = read_csv(out / "cleaned.csv")
        assert columns == ["sample_id", "site", "date", "conc", "unit"]
        assert rows[0]["sample_id"] == "S-01" and rows[0]["date"] == "2024-03-05"
        assert rows[0]["conc"] == "520.0"
        assert rows[1]["conc"] == "" and rows[2]["conc"] == "" and rows[5]["conc"] == ""
        changes = json.loads((out / "changes.json").read_text(encoding="utf-8"))
        assert all(change["reason"].strip() for change in changes)
        assert any(c["row_index"] == 2 and c["column"] == "conc" and c["original"] == "-999" and c["new"] == ""
                   for c in changes)
        assert not any(c["column"] == "conc" and c["original"] in ("", " ") for c in changes)
        flags = json.loads((out / "flags.json").read_text(encoding="utf-8"))
        assert len(flags) == 1 and flags[0]["value"] == "250000.0" and flags[0]["action"] == "flag_only"
        passed.append("clean keeps missing as missing, logs every original->new with reason, flags outlier without deleting")

        run(check_args(work, out))
        passed.append("independent check accepts genuine pipeline output")

        bad_rules = copy.deepcopy(RULES)
        bad_rules["columns"]["conc"]["operations"].append(
            {"action": "impute", "strategy": "column_mean", "reason": "fill gaps"})
        write_json(work / "bad-rules.json", bad_rules)
        rejected = run(["clean", "--data", str(work / "original.csv"), "--rules", str(work / "bad-rules.json"),
                        "--out", str(work / "bad-clean")], 1)
        assert any("forbidden action 'impute'" in message for message in rejected["errors"]), rejected
        passed.append("imputation rule rejected: missing source values must not be filled")

        fabricated = work / "fabricated"
        fabricated.mkdir()
        for name in ("changes.json", "removed_rows.json", "flags.json", "report.json"):
            (fabricated / name).write_bytes((out / name).read_bytes())
        tampered = [dict(row) for row in rows]
        tampered[1]["conc"] = "0.0"
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(columns)
        for row in tampered:
            writer.writerow([row[c] for c in columns])
        (fabricated / "cleaned.csv").write_text(buffer.getvalue(), encoding="utf-8")
        rejected = run(check_args(work, fabricated), 1)
        assert any("silent edit" in message or "recomputation" in message for message in rejected["errors"]), rejected
        passed.append("filling a missing cell with 0 in the cleaned table is rejected")

        forged_log = json.loads((out / "changes.json").read_text(encoding="utf-8"))
        forged_log.append({"row_index": 2, "column": "conc", "original": "-999", "new": "0.0",
                           "rule": "to_missing", "reason": "filled for convenience", "note": "x"})
        write_json(fabricated / "changes.json", forged_log)
        rejected = run(check_args(work, fabricated), 1)
        assert any("fabricated value for missing cell" in message for message in rejected["errors"]), rejected
        passed.append("forged change log turning missing into a value is rejected as fabrication")

        wrong_unit = work / "wrong-unit"
        wrong_unit.mkdir()
        for name in ("removed_rows.json", "flags.json", "report.json"):
            (wrong_unit / name).write_bytes((out / name).read_bytes())
        wrong_rows = [dict(row) for row in rows]
        wrong_rows[0]["conc"] = "0.00052"
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(columns)
        for row in wrong_rows:
            writer.writerow([row[c] for c in columns])
        (wrong_unit / "cleaned.csv").write_text(buffer.getvalue(), encoding="utf-8")
        wrong_changes = json.loads((out / "changes.json").read_text(encoding="utf-8"))
        for change in wrong_changes:
            if change["row_index"] == 0 and change["column"] == "conc" and change["rule"] == "convert_unit":
                change["new"] = "0.00052"
        write_json(wrong_unit / "changes.json", wrong_changes)
        rejected = run(check_args(work, wrong_unit), 1)
        assert any("unit conversion factor mismatch" in message for message in rejected["errors"]), rejected
        passed.append("inverted mg/L->ug/L factor (divide instead of multiply) rejected by reversibility check")

        silent = work / "silent"
        silent.mkdir()
        (silent / "cleaned.csv").write_text(
            (out / "cleaned.csv").read_text(encoding="utf-8").replace("1500.0", "1499.0"), encoding="utf-8")
        (silent / "changes.json").write_bytes((out / "changes.json").read_bytes())
        (silent / "removed_rows.json").write_bytes((out / "removed_rows.json").read_bytes())
        rejected = run(check_args(work, silent, rules=False, report=False), 1)
        assert any("silent edit" in message for message in rejected["errors"]), rejected
        passed.append("unlogged cell edit rejected even without rules (log replay mode)")

        dropped_row = work / "dropped-row"
        dropped_row.mkdir()
        for name in ("changes.json", "removed_rows.json", "flags.json", "report.json"):
            (dropped_row / name).write_bytes((out / name).read_bytes())
        lines = (out / "cleaned.csv").read_text(encoding="utf-8").splitlines(keepends=True)
        (dropped_row / "cleaned.csv").write_text("".join(lines[:-1]), encoding="utf-8")
        rejected = run(check_args(work, dropped_row), 1)
        assert any("row coverage mismatch" in message for message in rejected["errors"]), rejected
        passed.append("silently dropped row rejected by row coverage")

        dropped_col = work / "dropped-col"
        dropped_col.mkdir()
        for name in ("changes.json", "removed_rows.json", "flags.json", "report.json"):
            (dropped_col / name).write_bytes((out / name).read_bytes())
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(columns[:-1])
        for row in rows:
            writer.writerow([row[c] for c in columns[:-1]])
        (dropped_col / "cleaned.csv").write_text(buffer.getvalue(), encoding="utf-8")
        rejected = run(check_args(work, dropped_col), 1)
        assert any("column set changed silently" in message for message in rejected["errors"]), rejected
        passed.append("silently dropped column rejected")

        bad_report = work / "bad-report"
        bad_report.mkdir()
        for name in ("cleaned.csv", "changes.json", "removed_rows.json", "flags.json"):
            (bad_report / name).write_bytes((out / name).read_bytes())
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        report["rows_out"] = 7
        report["per_column"]["conc"]["missing_out"] = 0
        write_json(bad_report / "report.json", report)
        rejected = run(check_args(work, bad_report), 1)
        assert any("report field 'rows_out'" in message for message in rejected["errors"]), rejected
        assert any("missing_out" in message for message in rejected["errors"]), rejected
        passed.append("quality report numbers inconsistent with the cleaned table rejected")

        no_key = copy.deepcopy(RULES)
        no_key["dedupe"] = {"keep": "first", "reason": "dedupe somehow"}
        write_json(work / "no-key.json", no_key)
        rejected = run(["clean", "--data", str(work / "original.csv"), "--rules", str(work / "no-key.json"),
                        "--out", str(work / "no-key-clean")], 1)
        assert any("explicit key" in message for message in rejected["errors"]), rejected
        passed.append("dedupe without a declared real key rejected")

        empty = work / "empty"
        empty.mkdir()
        (empty / "empty.csv").write_text("sample_id,site,date,conc,unit\n", encoding="utf-8")
        summary = run(["clean", "--data", str(empty / "empty.csv"), "--rules", str(work / "rules.json"),
                       "--out", str(empty / "out")])
        assert summary["rows_in"] == 0 and summary["rows_out"] == 0 and summary["changes"] == 0
        run(["check", "--original", str(empty / "empty.csv"), "--cleaned", str(empty / "out/cleaned.csv"),
             "--changes", str(empty / "out/changes.json"), "--removed", str(empty / "out/removed_rows.json"),
             "--flags", str(empty / "out/flags.json"), "--rules", str(work / "rules.json"),
             "--report", str(empty / "out/report.json")])
        passed.append("empty table yields honest empty output and passes check")

        hashes = {name: hashlib.sha256((out / name).read_bytes()).hexdigest()
                  for name in ("cleaned.csv", "changes.json", "removed_rows.json", "report.json")}
        run(["clean", "--data", str(work / "original.csv"), "--rules", str(work / "rules.json"), "--out", str(out)])
        for name, digest in hashes.items():
            assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest, name
        passed.append("repeat cleaning is byte-identical (deterministic)")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
