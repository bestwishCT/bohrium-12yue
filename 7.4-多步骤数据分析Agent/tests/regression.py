#!/usr/bin/env python3
"""Synthetic regression for the multistep pipeline skill (no formal case answers)."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/pipeline.py"

DATA_CSV = (
    "id,group,x,y\n"
    "a1,A,1,10\n"
    "a2,A,2,12\n"
    "a3,A,3,11\n"
    "b1,B,4,15\n"
    "b2,B,5,17\n"
    "b3,B,6,16\n"
    "a1,A,1,10\n"
    "m1,A,7,NA\n"
)

TEMPLATE = (
    "# Synthetic analysis report\n\n"
    "Imported rows: {{import:n_rows}}. Cleaned rows: {{clean:n_rows_out}}.\n"
    "Overall mean of y: {{stats:overall.mean}} (SD {{stats:overall.sd}}).\n"
    "Group A mean: {{stats:groups.A.mean}}; group B mean: {{stats:groups.B.mean}}.\n"
    "Welch p: {{stats:comparison.p_value}}.\n"
    "Correlation r(x,y): {{stats:correlation.pearson_r}}.\n"
    "{{stats:correlation.required_caveat}}\n"
    "First bar value: {{figure:elements.0.value}}.\n"
)


def plan():
    return {
        "case_id": "synthetic-pipeline-001",
        "steps": [
            {"id": "import", "action": "import", "source": "data.csv"},
            {"id": "clean", "action": "clean", "input": "import",
             "numeric_columns": ["x", "y"], "dedupe_key": ["id"],
             "dedupe_reason": "same id is a re-export; keep first",
             "convert": {"column": "x", "factor": 10, "from": "cm", "to": "mm",
                         "reason": "dictionary: x recorded in cm, report in mm (1 cm = 10 mm)"}},
            {"id": "stats", "action": "stats", "input": "clean", "value": "y", "group": "group",
             "correlation": {"x": "x", "y": "y"}},
            {"id": "figure", "action": "figure", "input": "clean", "x": "group", "y": "y", "unit": "MPa"},
            {"id": "report", "action": "report", "template": "report.template.md"},
        ],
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


def setup(work, data=DATA_CSV, template=TEMPLATE, plan_value=None):
    work.mkdir(parents=True, exist_ok=True)
    (work / "data.csv").write_text(data, encoding="utf-8")
    (work / "report.template.md").write_text(template, encoding="utf-8")
    write_json(work / "plan.json", plan_value or plan())
    return work / "plan.json"


def refresh_checkpoint(out, step_id, files):
    checkpoint_path = out / "checkpoints.json"
    checkpoints = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    digest = hashlib.sha256(b"".join((out / name).read_bytes() for name in files)).hexdigest()
    for entry in checkpoints["steps"]:
        if entry["id"] == step_id:
            entry["output_sha256"] = digest
    write_json(checkpoint_path, checkpoints)


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        plan_path = setup(work)
        out = work / "out"
        summary = run(["run", "--plan", str(plan_path), "--out", str(out)])
        assert summary["status"] == "completed" and summary["steps"] == 5
        run(["verify", "--plan", str(plan_path), "--out", str(out)])
        clean = json.loads((out / "clean.json").read_text(encoding="utf-8"))
        stats = json.loads((out / "stats.json").read_text(encoding="utf-8"))
        report = (out / "report.md").read_text(encoding="utf-8")
        assert clean["n_rows_in"] == 8 and clean["n_rows_out"] == 7 and len(clean["removed_rows"]) == 1
        assert clean["removed_rows"][0]["kept_row_index"] == 0
        m1 = next(row for row in clean["rows"] if row["id"] == "m1")
        assert m1["y"] == ""
        a1 = next(row for row in clean["rows"] if row["id"] == "a1")
        assert a1["x"] == "10.0"
        assert any(c["rule"] == "convert_unit" and c["original"] == "1" and c["new"] == "10.0" for c in clean["changes"])
        assert stats["overall"]["n_valid"] == 6 and stats["overall"]["n_missing"] == 1
        assert str(stats["overall"]["mean"]) in report and str(stats["groups"]["A"]["mean"]) in report
        assert "Correlation does not imply causation" in report
        sidecar = json.loads((out / "figure.json").read_text(encoding="utf-8"))
        assert abs(sidecar["elements"][0]["value"] - stats["groups"]["A"]["mean"]) < 1e-9
        passed.append("full chain import->clean->stats->figure->report runs, verifies, and report numbers match artifacts")

        silent = work / "silent"
        silent.mkdir()
        for path in out.iterdir():
            (silent / path.name).write_bytes(path.read_bytes())
        tampered = json.loads((silent / "clean.json").read_text(encoding="utf-8"))
        tampered["rows"] = tampered["rows"][:-1]
        tampered["n_rows_out"] = len(tampered["rows"])
        write_json(silent / "clean.json", tampered)
        refresh_checkpoint(silent, "clean", ["clean.json"])
        rejected = run(["verify", "--plan", str(plan_path), "--out", str(silent)], 1)
        assert any("clean" in message for message in rejected["errors"]), rejected
        passed.append("silently dropped cleaned row rejected even with a refreshed checkpoint hash")

        wrong_unit = work / "wrong-unit"
        wrong_unit.mkdir()
        for path in out.iterdir():
            (wrong_unit / path.name).write_bytes(path.read_bytes())
        tampered = json.loads((wrong_unit / "clean.json").read_text(encoding="utf-8"))
        for row in tampered["rows"]:
            if row["id"] == "a1":
                row["x"] = "0.1"
        for change in tampered["changes"]:
            if change["rule"] == "convert_unit" and change["original"] == "1":
                change["new"] = "0.1"
        write_json(wrong_unit / "clean.json", tampered)
        refresh_checkpoint(wrong_unit, "clean", ["clean.json"])
        rejected = run(["verify", "--plan", str(plan_path), "--out", str(wrong_unit)], 1)
        assert any("clean" in message for message in rejected["errors"]), rejected
        passed.append("inverted cm->mm factor (divide instead of multiply) rejected by recomputation")

        fabricated = work / "fabricated"
        fabricated.mkdir()
        for path in out.iterdir():
            (fabricated / path.name).write_bytes(path.read_bytes())
        tampered = json.loads((fabricated / "clean.json").read_text(encoding="utf-8"))
        for row in tampered["rows"]:
            if row["id"] == "m1":
                row["y"] = "0"
        write_json(fabricated / "clean.json", tampered)
        refresh_checkpoint(fabricated, "clean", ["clean.json"])
        rejected = run(["verify", "--plan", str(plan_path), "--out", str(fabricated)], 1)
        assert any("clean" in message for message in rejected["errors"]), rejected
        passed.append("filling a missing value with 0 in the cleaned artifact rejected")

        edited_report = work / "edited-report"
        edited_report.mkdir()
        for path in out.iterdir():
            (edited_report / path.name).write_bytes(path.read_bytes())
        mean = stats["overall"]["mean"]
        (edited_report / "report.md").write_text(
            (edited_report / "report.md").read_text(encoding="utf-8").replace(str(mean), "99.9"), encoding="utf-8")
        refresh_checkpoint(edited_report, "report", ["report.md", "report.numbers.json"])
        rejected = run(["verify", "--plan", str(plan_path), "--out", str(edited_report)], 1)
        assert any("report.md differs" in message for message in rejected["errors"]), rejected
        passed.append("hand-edited report number rejected by template re-resolution")

        bad_template = TEMPLATE.replace("{{stats:overall.mean}}", "{{stats:overall.nonexistent}}")
        work2 = work / "unresolved"
        plan_path2 = setup(work2, template=bad_template)
        out2 = work2 / "out"
        failed = run(["run", "--plan", str(plan_path2), "--out", str(out2)], 1)
        assert failed["failed_step"] == "report" and any("unresolved placeholders" in e for e in failed["errors"])
        assert (out2 / "stats.json").is_file() and not (out2 / "report.md").exists()
        passed.append("unresolved placeholder fails the report step without fabricating numbers; prior artifacts preserved")

        bad_plan = plan()
        bad_plan["steps"][1]["numeric_columns"] = ["nope"]
        work3 = work / "missing-col"
        plan_path3 = setup(work3, plan_value=bad_plan)
        failed = run(["run", "--plan", str(plan_path3), "--out", str(work3 / "out")], 1)
        assert failed["failed_step"] == "clean" and any("unknown column" in e for e in failed["errors"])
        passed.append("missing column fails the clean step with an explicit error")

        work4 = work / "empty"
        plan_path4 = setup(work4, data="id,group,x,y\n")
        out4 = work4 / "out"
        failed = run(["run", "--plan", str(plan_path4), "--out", str(out4)], 1)
        assert failed["failed_step"] == "stats" and any("empty table" in e for e in failed["errors"])
        checkpoints = json.loads((out4 / "checkpoints.json").read_text(encoding="utf-8"))
        statuses = {entry["id"]: entry["status"] for entry in checkpoints["steps"]}
        assert statuses["import"] == "completed" and statuses["clean"] == "completed" and statuses["stats"] == "failed"
        assert not (out4 / "report.md").exists()
        passed.append("empty data: honest failure at stats, checkpoints record progress, no fabricated report")

        no_caveat = TEMPLATE.replace("{{stats:correlation.required_caveat}}\n", "")
        work5 = work / "no-caveat"
        plan_path5 = setup(work5, template=no_caveat)
        failed = run(["run", "--plan", str(plan_path5), "--out", str(work5 / "out")], 1)
        assert failed["failed_step"] == "report" and any("causality caveat" in e for e in failed["errors"])
        passed.append("correlation report without the causality caveat refused")

        resumed = run(["run", "--plan", str(plan_path), "--out", str(out), "--resume"])
        assert resumed["status"] == "completed" and len(resumed["resumed_steps"]) == 5
        run(["verify", "--plan", str(plan_path), "--out", str(out)])
        passed.append("resume with unchanged inputs skips all completed steps and still verifies")

        stats_path = out / "stats.json"
        corrupted = json.loads(stats_path.read_text(encoding="utf-8"))
        corrupted["overall"]["mean"] = 0.0
        write_json(stats_path, corrupted)
        resumed = run(["run", "--plan", str(plan_path), "--out", str(out), "--resume"])
        assert "stats" not in resumed["resumed_steps"]
        restored = json.loads((out / "stats.json").read_text(encoding="utf-8"))
        assert restored["overall"]["mean"] == stats["overall"]["mean"]
        run(["verify", "--plan", str(plan_path), "--out", str(out)])
        passed.append("resume detects tampered stats output and recomputes it; unchanged downstream steps resume safely")

        fresh = work / "fresh"
        run(["run", "--plan", str(plan_path), "--out", str(fresh)])
        for name in ("import.json", "clean.json", "stats.json", "figure.json", "figure.svg", "report.md", "report.numbers.json"):
            assert (fresh / name).read_bytes() == (out / name).read_bytes(), name
        passed.append("fresh rerun is byte-identical across all artifacts (deterministic)")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
