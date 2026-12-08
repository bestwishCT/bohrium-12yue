#!/usr/bin/env python3
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/clean.py"


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    return json.loads(completed.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def row(row_id, field, raw, unit, substance="biochar A", condition="pH 7", locale="en-US", source="P1"):
    return {"row_id": row_id, "source_id": source, "locator": f"synthetic table row {row_id}", "field_raw": field, "raw_value": raw, "raw_unit": unit, "locale": locale, "context": {"substance": substance, "condition": condition}}


def base_records():
    return {
        "case_id": "synthetic-clean-001",
        "output_contract": {"required": ["case_id", "status", "report", "uncertainty"]},
        "field_map": {
            "adsorption capacity": {"target_field": "q_e", "target_unit": "mg/g"},
            "capacity": {"target_field": "q_e", "target_unit": "mg/g"},
            "reaction time": {"target_field": "t", "target_unit": "min"},
        },
        "rows": [
            row("R001", "adsorption capacity", "12.5", "mg/g"),
            row("R002", "capacity", "1.234,5", "mg/g", locale="de-DE"),
            row("R003", "adsorption capacity", "12,5", "mg/g", locale="de-DE"),
            row("R004", "adsorption capacity", "12.5", "mg/g", condition="pH 3"),
            row("R005", "adsorption capacity", "12.5", "mg/g", source="P2"),
            row("R006", "adsorption capacity", "10\u201315", "mg/g", substance="biochar B"),
            row("R007", "adsorption capacity", "", "mg/g"),
            row("R008", "adsorption capacity", "5", "furlong/fortnight"),
            row("R009", "adsorption capacity", "5", "s"),
            row("R010", "mystery column", "3", "mg/g"),
            row("R011", "reaction time", "2", "h"),
            row("R012", "adsorption capacity", "1,234.5", "mg/g", substance="biochar C"),
            row("R013", "adsorption capacity", "0.0125", "g/g", substance="biochar D"),
        ],
    }


def base_result():
    return {"case_id": "synthetic-clean-001", "status": "partial", "report": {"input_rows": 13, "cleaned_rows": 9, "merged_rows": 1, "missing_values": 1, "review_rows": 3}, "uncertainty": ["3 rows quarantined for human confirmation"]}


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        write(work / "records.json", base_records())
        cleaned_summary = run(["clean", "--records", str(work / "records.json"), "--out", str(work)])
        assert cleaned_summary["input_rows"] == 13 and cleaned_summary["cleaned_rows"] == 9 and cleaned_summary["merged_rows"] == 1 and cleaned_summary["review_rows"] == 3
        cleaned = json.loads((work / "cleaned.json").read_text(encoding="utf-8"))
        by_id = {item["row_id"]: item for item in cleaned["rows"]}
        assert by_id["R001"]["merged_row_ids"] == ["R003"]
        assert by_id["R002"]["value"] == 1234.5
        assert by_id["R004"]["value"] == 12.5 and by_id["R005"]["value"] == 12.5
        assert by_id["R006"]["value"] == {"min": 10.0, "max": 15.0}
        assert by_id["R007"]["value"] is None and by_id["R007"]["status"] == "missing"
        assert by_id["R011"]["value"] == 120.0 and by_id["R011"]["unit"] == "min"
        assert abs(by_id["R013"]["value"] - 12.5) < 1e-9
        review = json.loads((work / "review.json").read_text(encoding="utf-8"))
        assert {item["row_id"] for item in review} == {"R008", "R009", "R010"}
        passed.append("locale parsing, unit conversion, range, missing-null, conservative dedup exact")

        first_hash = hashlib.sha256((work / "cleaned.json").read_bytes()).hexdigest()
        run(["clean", "--records", str(work / "records.json"), "--out", str(work)])
        assert first_hash == hashlib.sha256((work / "cleaned.json").read_bytes()).hexdigest()
        passed.append("repeat cleaning byte-identical")

        write(work / "result.json", base_result())

        def check(cleaned_doc=None, review_doc=None, changes_text=None, result=None, records=None, expected=0):
            write(work / "c.json", cleaned_doc if cleaned_doc is not None else cleaned)
            write(work / "rev.json", review_doc if review_doc is not None else review)
            write(work / "res.json", result if result is not None else base_result())
            write(work / "rec.json", records if records is not None else base_records())
            changes_path = work / "ch.jsonl"
            if changes_text is not None:
                changes_path.write_text(changes_text, encoding="utf-8")
            else:
                changes_path.write_text((work / "changes.jsonl").read_text(encoding="utf-8"), encoding="utf-8")
            return run(["check", "--records", str(work / "rec.json"), "--cleaned", str(work / "c.json"), "--changes", str(changes_path), "--review", str(work / "rev.json"), "--result", str(work / "res.json")], expected)

        assert check()["status"] == "checked"
        passed.append("full traceability recomputation gate accepted")

        bad = copy.deepcopy(cleaned)
        next(item for item in bad["rows"] if item["row_id"] == "R007")["value"] = 0.0
        rejected = check(cleaned_doc=bad, expected=1)
        assert any("differs from rule recomputation" in message for message in rejected["errors"])
        passed.append("fabricated fill for missing value rejected")

        bad = copy.deepcopy(cleaned)
        primary = next(item for item in bad["rows"] if item["row_id"] == "R001")
        primary["merged_row_ids"].append("R004")
        bad["rows"] = [item for item in bad["rows"] if item["row_id"] != "R004"]
        rejected = check(cleaned_doc=bad, expected=1)
        assert any("differs from rule recomputation" in message for message in rejected["errors"])
        passed.append("merging different-condition rows rejected")

        bad = copy.deepcopy(cleaned)
        bad["rows"] = [item for item in bad["rows"] if item["row_id"] != "R005"]
        rejected = check(cleaned_doc=bad, expected=1)
        assert any("unaccounted" in message or "differs" in message for message in rejected["errors"])
        passed.append("dropped row (coverage leak) rejected")

        rejected = check(review_doc=[item for item in review if item["row_id"] != "R008"], expected=1)
        assert any("review list differs" in message for message in rejected["errors"])
        passed.append("silently dropping quarantined row rejected")

        changes_text = (work / "changes.jsonl").read_text(encoding="utf-8").replace('"R03"', '"R99"', 1)
        rejected = check(changes_text=changes_text, expected=1)
        assert any("invalid rule_id" in message or "differs from rule recomputation" in message for message in rejected["errors"])
        passed.append("change without valid rule id rejected")

        rejected = check(result={**base_result(), "status": "complete"}, expected=1)
        assert any("quarantined review rows" in message for message in rejected["errors"])
        passed.append("complete status with pending review rows rejected")

        locale_records = {
            "case_id": "synthetic-clean-001", "output_contract": base_records()["output_contract"],
            "field_map": {"x": {"target_field": "x", "target_unit": "mg/g"}},
            "rows": [row("L1", "x", "1,234", "mg/g", locale="en-US"), row("L2", "x", "1,234", "mg/g", locale="de-DE", substance="other")],
        }
        write(work / "locale-records.json", locale_records)
        run(["clean", "--records", str(work / "locale-records.json"), "--out", str(work / "locale")])
        locale_cleaned = json.loads((work / "locale/cleaned.json").read_text(encoding="utf-8"))
        values = {item["row_id"]: item["value"] for item in locale_cleaned["rows"]}
        assert values["L1"] == 1234.0 and values["L2"] == 1.234
        passed.append("same literal parsed differently per declared locale")

        empty_records = base_records()
        empty_records["rows"] = []
        write(work / "empty-records.json", empty_records)
        empty_summary = run(["clean", "--records", str(work / "empty-records.json"), "--out", str(work / "empty")])
        assert empty_summary["input_rows"] == 0
        empty_result = {"case_id": "synthetic-clean-001", "status": "complete", "report": {"input_rows": 0}, "uncertainty": ["empty input"]}
        assert check(cleaned_doc={"rows": []}, review_doc=[], changes_text="", result=empty_result, records=empty_records)["status"] in {"checked", "checked_with_warnings"}
        passed.append("empty table yields valid empty delivery")

        bad_records = base_records()
        bad_records["rows"].append(copy.deepcopy(bad_records["rows"][0]))
        write(work / "bad-records.json", bad_records)
        rejected = run(["clean", "--records", str(work / "bad-records.json"), "--out", str(work / "bad")], 1)
        assert any("duplicate row_id" in message for message in rejected["errors"])
        passed.append("duplicate input row identity rejected")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
