#!/usr/bin/env python3
"""Synthetic regression for the incremental literature tracking skill (1.3).

Positive and negative cases only; no official case answers. Run: python3 regression.py
"""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/tracking.py"


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError:
        raise AssertionError(completed.stdout + completed.stderr)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def current_results():
    return [
        {"title": "Stable perovskite cells via additives", "doi": "10.1000/demo.001", "year": 2024, "version": 2, "indexed_date": "2025-01-03T00:00:00Z"},
        {"title": "Humidity resilience of perovskite films", "doi": "10.1000/demo.002", "year": 2025, "indexed_date": "2025-01-04T00:00:00Z"},
        {"title": "Stable perovskite cells via additives", "doi": "10.1000/demo.001", "year": 2024, "version": 2, "indexed_date": "2025-01-05T00:00:00Z"},
        {"title": "Stable perovskite cells via additives", "doi": "10.1000/demo.001", "year": 2024, "version": 1, "indexed_date": "2025-01-02T00:00:00Z"},
        {"title": "Machine learning electrolyte discovery", "arxiv_id": "2501.00003v1", "year": 2025, "indexed_date": "2024-12-30T00:00:00Z"},
        {"title": "Retracted: perovskite stability claims", "doi": "10.1000/demo.009", "year": 2023, "status": "retracted", "indexed_date": "2025-01-06T00:00:00Z"},
        {"title": "Undated perovskite note", "doi": "10.1000/demo.010", "year": 2025},
        {"title": "Future window perovskite report", "doi": "10.1000/demo.011", "year": 2025, "indexed_date": "2025-01-08T00:00:00Z"},
        {"title": "Battery cathode coatings unrelated", "doi": "10.1000/demo.012", "year": 2025, "indexed_date": "2025-01-05T00:00:00Z"},
    ]


def base_case():
    return {
        "case_id": "synthetic-tracking-001",
        "subscription": {
            "topic": "perovskite stability",
            "sources": ["crossref", "arxiv"],
            "queries": ["perovskite stability"],
            "window": {"start": "2025-01-01T00:00:00Z", "end": "2025-01-08T00:00:00Z"},
            "alert_policy": {"max_alerts": 3},
        },
        "previous_snapshot": {
            "watermark": "2025-01-01T00:00:00Z",
            "seen": [{"key": "10.1000/demo.001", "id_keys": ["10.1000/demo.001"], "aliases": ["stableperovskitecellsviaadditives"], "version": 1, "year": "2024", "first_seen_window": "2024-12-25T00:00:00Z"}],
        },
        "current_results": current_results(),
    }


def schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["case_id", "status", "records", "alerts", "new_snapshot", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "records": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["record_id", "disposition", "reason", "evidence"],
                    "properties": {
                        "record_id": {"type": "string"},
                        "disposition": {"type": "string", "enum": ["new", "version_update", "late_backfill", "duplicate_suppressed", "retraction_notice", "correction_notice", "undated_hold", "out_of_window", "off_topic"]},
                        "reason": {"type": "string", "minLength": 1},
                        "evidence": {"type": "object", "required": ["quote"], "properties": {"quote": {"type": "string", "minLength": 1}}},
                    },
                },
            },
            "alerts": {"type": "array"},
            "new_snapshot": {"type": "object", "required": ["watermark", "seen"]},
            "uncertainty": {"type": "array"},
        },
    }


def relevance_for(inventory):
    entries = []
    for item in inventory["records"]:
        off = item["record_id"] == "R009"
        entries.append({"record_id": item["record_id"], "relevance": "off_topic" if off else "relevant", "quote": item["title"], "rationale": "battery cathode topic, outside the perovskite subscription" if off else ""})
    return entries


def final_result(increment):
    return {
        "case_id": increment["case_id"],
        "status": "complete",
        "records": copy.deepcopy(increment["records"]),
        "alerts": copy.deepcopy(increment["alerts"]),
        "new_snapshot": copy.deepcopy(increment["new_snapshot"]),
        "uncertainty": copy.deepcopy(increment["uncertainty"]),
    }


def extract_case(work, case, name="case.json", out="work"):
    case_path = work / name
    write(case_path, case)
    payload = run(["extract", "--case", str(case_path), "--out", str(work / out)])
    inventory_path = work / out / "inventory.json"
    return payload, inventory_path


def verify(inventory_path):
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    inventory["inventory_verified"] = True
    write(inventory_path, inventory)
    return inventory


def diff_with(work, inventory_path, relevance, name="increment.json", expected=0):
    relevance_path = work / f"{name}.relevance.json"
    write(relevance_path, relevance)
    out = work / name
    payload = run(["diff", "--inventory", str(inventory_path), "--relevance", str(relevance_path), "--out", str(out)], expected)
    return payload, out


def main():
    passed = []
    case = base_case()
    case["output_contract"] = schema()
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        extracted, inventory_path = extract_case(work, case)
        assert extracted["record_count"] == 9 and extracted["first_run"] is False
        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        relevance = relevance_for(inventory)
        passed.append("extract parses window, snapshot and 9 fetched records")

        diff_with(work, inventory_path, relevance, "blocked.json", 1)
        passed.append("unverified inventory blocks diff")

        verify(inventory_path)
        payload, increment_path = diff_with(work, inventory_path, relevance)
        increment = json.loads(increment_path.read_text(encoding="utf-8"))
        by_id = {item["record_id"]: item for item in increment["records"]}
        assert by_id["R001"]["disposition"] == "version_update"
        assert by_id["R002"]["disposition"] == "new"
        assert by_id["R004"]["disposition"] == "duplicate_suppressed"
        assert by_id["R005"]["disposition"] == "late_backfill"
        assert by_id["R006"]["disposition"] == "retraction_notice"
        assert by_id["R007"]["disposition"] == "undated_hold"
        assert by_id["R008"]["disposition"] == "out_of_window"
        assert by_id["R009"]["disposition"] == "off_topic"
        assert increment["summary"]["alert_count"] == 3 and increment["summary"]["deferred_count"] == 1
        assert [alert["category"] for alert in increment["alerts"]] == ["retraction_notice", "version_update", "new"]
        assert increment["alerts"][1]["record_ids"] == ["R001", "R003"]
        assert increment["deferred"][0]["category"] == "late_backfill"
        assert increment["new_snapshot"]["watermark"] == "2025-01-08T00:00:00Z"
        seen_keys = {entry["key"] for entry in increment["new_snapshot"]["seen"]}
        assert seen_keys == {"10.1000/demo.001", "10.1000/demo.002", "2501.00003", "10.1000/demo.009"}
        passed.append("window diff: new/update/duplicate/backfill/retraction/undated/out-of-window/off-topic with alert grouping and deferral")

        result_path = work / "result.json"
        write(result_path, final_result(increment))
        checked = run(["check", "--inventory", str(inventory_path), "--increment", str(increment_path), "--result", str(result_path)])
        assert checked["status"] == "checked", checked
        passed.append("valid recursive-schema delivery accepted")

        first_hash = hashlib.sha256(increment_path.read_bytes()).hexdigest()
        diff_with(work, inventory_path, relevance)
        assert first_hash == hashlib.sha256(increment_path.read_bytes()).hexdigest()
        passed.append("repeat diff byte-identical (idempotent rerun)")

        replay_case = base_case()
        replay_case["case_id"] = "synthetic-tracking-002"
        replay_case["subscription"]["window"] = {"start": "2025-01-08T00:00:00Z", "end": "2025-01-15T00:00:00Z"}
        replay_case["previous_snapshot"] = increment["new_snapshot"]
        replay_case["output_contract"] = schema()
        _, replay_inventory_path = extract_case(work, replay_case, "replay-case.json", "replay")
        replay_inventory = verify(replay_inventory_path)
        _, replay_path = diff_with(work, replay_inventory_path, relevance_for(replay_inventory), "replay-increment.json")
        replay = json.loads(replay_path.read_text(encoding="utf-8"))
        replay_by_id = {item["record_id"]: item for item in replay["records"]}
        assert replay_by_id["R006"]["disposition"] == "duplicate_suppressed"
        assert replay_by_id["R008"]["disposition"] == "new"
        assert replay["summary"]["alert_count"] == 1
        assert replay["summary"]["version_update"] == 0 and replay["summary"]["late_backfill"] == 0
        write(work / "replay-result.json", final_result(replay))
        run(["check", "--inventory", str(replay_inventory_path), "--increment", str(replay_path), "--result", str(work / "replay-result.json")])
        passed.append("next-window replay: no re-alerts, boundary record picked up, retraction notice suppressed")

        bad = copy.deepcopy(relevance)
        bad[1]["quote"] = "This sentence does not exist in the record"
        payload, _ = diff_with(work, inventory_path, bad, "fake-quote.json", 1)
        assert any("not found verbatim" in message for message in payload["errors"])
        passed.append("fabricated relevance evidence rejected")

        bad = copy.deepcopy(relevance)
        bad.pop()
        payload, _ = diff_with(work, inventory_path, bad, "missing-entry.json", 1)
        assert any("missing relevance entries" in message for message in payload["errors"])
        passed.append("missing relevance entry rejected")

        template = json.loads((work / "work/relevance.template.json").read_text(encoding="utf-8"))
        diff_with(work, inventory_path, template, "unreviewed.json", 1)
        passed.append("unreviewed relevance template rejected")

        bad_case = base_case()
        bad_case["subscription"]["window"]["end"] = "2024-12-31T00:00:00Z"
        write(work / "bad-window.json", bad_case)
        run(["extract", "--case", str(work / "bad-window.json"), "--out", str(work / "bad-window")], 2)
        passed.append("window end before start rejected")

        bad_case = base_case()
        bad_case["subscription"]["window"]["start"] = "2025-01-02T00:00:00Z"
        _, gap_path = extract_case(work, bad_case, "gap-case.json", "gap")
        verify(gap_path)
        gap_inventory = json.loads(gap_path.read_text(encoding="utf-8"))
        payload, _ = diff_with(work, gap_path, relevance_for(gap_inventory), "gap.json", 1)
        assert any("silently skipped" in message for message in payload["errors"])
        passed.append("window gap without backfill declaration rejected")

        bad_case = base_case()
        bad_case["subscription"]["window"]["start"] = "2024-12-31T00:00:00Z"
        _, overlap_path = extract_case(work, bad_case, "overlap-case.json", "overlap")
        verify(overlap_path)
        overlap_inventory = json.loads(overlap_path.read_text(encoding="utf-8"))
        payload, _ = diff_with(work, overlap_path, relevance_for(overlap_inventory), "overlap.json", 1)
        assert any("re-alert" in message for message in payload["errors"])
        passed.append("window overlap without backfill declaration rejected")

        backfill_case = base_case()
        backfill_case["subscription"]["window"]["start"] = "2025-01-02T00:00:00Z"
        backfill_case["subscription"]["allow_backfill"] = True
        _, backfill_path = extract_case(work, backfill_case, "backfill-case.json", "backfill")
        verify(backfill_path)
        backfill_inventory = json.loads(backfill_path.read_text(encoding="utf-8"))
        _, backfill_out = diff_with(work, backfill_path, relevance_for(backfill_inventory), "backfill.json")
        backfill = json.loads(backfill_out.read_text(encoding="utf-8"))
        assert any("backfill" in note for note in backfill["uncertainty"])
        passed.append("declared backfill accepted and recorded in uncertainty")

        bad_case = base_case()
        bad_case["current_results"][0]["indexed_date"] = "2025-01-03T00:00:00"
        write(work / "naive-case.json", bad_case)
        run(["extract", "--case", str(work / "naive-case.json"), "--out", str(work / "naive")], 2)
        passed.append("timezone-naive timestamp rejected")

        tampered = copy.deepcopy(increment)
        tampered["records"][6]["disposition"] = "new"
        write(work / "tampered-increment.json", tampered)
        write(work / "tampered-result.json", final_result(tampered))
        rejected = run(["check", "--inventory", str(inventory_path), "--increment", str(work / "tampered-increment.json"), "--result", str(work / "tampered-result.json")], 1)
        assert any("recomputation" in message for message in rejected["errors"])
        passed.append("tampered disposition rejected by recomputation")

        dropped = final_result(increment)
        dropped["records"] = dropped["records"][:5]
        write(work / "dropped-result.json", dropped)
        rejected = run(["check", "--inventory", str(inventory_path), "--increment", str(increment_path), "--result", str(work / "dropped-result.json")], 1)
        assert any("covers 5 of 9" in message for message in rejected["errors"])
        passed.append("result dropping fetched records rejected")

        partial = final_result(increment)
        partial["status"] = "partial"
        write(work / "partial-result.json", partial)
        rejected = run(["check", "--inventory", str(inventory_path), "--increment", str(increment_path), "--result", str(work / "partial-result.json")], 1)
        assert any("partial or unfinished" in message for message in rejected["errors"])
        passed.append("partial delivery cannot pass final gate")

        empty_case = base_case()
        empty_case["case_id"] = "synthetic-tracking-empty"
        empty_case["current_results"] = []
        empty_case["output_contract"] = schema()
        _, empty_path = extract_case(work, empty_case, "empty-case.json", "empty")
        verify(empty_path)
        _, empty_increment_path = diff_with(work, empty_path, [], "empty-increment.json")
        empty_increment = json.loads(empty_increment_path.read_text(encoding="utf-8"))
        assert empty_increment["summary"]["record_count"] == 0 and empty_increment["summary"]["alert_count"] == 0
        assert empty_increment["new_snapshot"]["watermark"] == "2025-01-08T00:00:00Z"
        assert len(empty_increment["new_snapshot"]["seen"]) == 1
        write(work / "empty-result.json", final_result(empty_increment))
        run(["check", "--inventory", str(empty_path), "--increment", str(empty_increment_path), "--result", str(work / "empty-result.json")])
        passed.append("empty window: valid empty increment, watermark advances, snapshot preserved")

        zero_case = base_case()
        zero_case["subscription"]["alert_policy"]["max_alerts"] = 0
        zero_case["output_contract"] = schema()
        _, zero_path = extract_case(work, zero_case, "zero-case.json", "zero")
        verify(zero_path)
        zero_inventory = json.loads(zero_path.read_text(encoding="utf-8"))
        _, zero_out = diff_with(work, zero_path, relevance_for(zero_inventory), "zero-increment.json")
        zero = json.loads(zero_out.read_text(encoding="utf-8"))
        assert zero["summary"]["alert_count"] == 0 and zero["summary"]["deferred_count"] == 4
        passed.append("max_alerts=0 defers all alert groups without dropping them")

        title_case = {
            "case_id": "synthetic-tracking-title",
            "subscription": {"topic": "t", "window": {"start": "2025-01-01T00:00:00Z", "end": "2025-01-08T00:00:00Z"}},
            "previous_snapshot": {"watermark": "2025-01-01T00:00:00Z", "seen": [{"key": "identicaltitlelongenough", "aliases": [], "id_keys": [], "version": 1, "year": "2023"}]},
            "current_results": [
                {"title": "Identical title long enough", "year": 2024, "indexed_date": "2025-01-02"},
                {"title": "Identical title long enough", "year": 2023, "indexed_date": "2025-01-03"},
            ],
        }
        _, title_path = extract_case(work, title_case, "title-case.json", "title")
        verify(title_path)
        title_inventory = json.loads(title_path.read_text(encoding="utf-8"))
        title_relevance = [{"record_id": item["record_id"], "relevance": "relevant", "quote": item["title"], "rationale": ""} for item in title_inventory["records"]]
        _, title_out = diff_with(work, title_path, title_relevance, "title-increment.json")
        title_increment = json.loads(title_out.read_text(encoding="utf-8"))
        assert title_increment["records"][0]["disposition"] == "new"
        assert title_increment["records"][1]["disposition"] == "duplicate_suppressed"
        passed.append("title-only dedup requires equal year; different year stays new")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
