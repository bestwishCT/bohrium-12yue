#!/usr/bin/env python3
"""Reproduction verification: pre-declared tolerances, real execution, tamper-evident comparison.

Subcommands:
  plan:    validate claims (verbatim source quotes), tolerances and material checklist;
           snapshot environment and hash method files BEFORE any run.
  run:     actually execute each candidate method script, capture metrics/exit/stderr.
  compare: recompute plan hash (tolerance tampering rejected), classify each claimed
           metric against the pre-declared tolerance.
  check:   coverage, attribution for every non-within entry, missing-material honesty,
           result contract.
Standard library only; deterministic classification; no network.
"""
import argparse
import hashlib
import json
import platform
import re
import subprocess
import sys
from pathlib import Path

TOLERANCE_KINDS = {"absolute", "relative"}
MATERIAL_STATUSES = {"provided", "missing"}
CAUSE_KINDS = {"environment", "data", "implementation", "underspecified", "execution_failure"}
ENTRY_STATUSES = {"within_tolerance", "deviation", "metric_missing", "execution_failed"}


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


def is_num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def plan_hash(plan):
    body = {key: value for key, value in plan.items() if key != "plan_hash"}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def command_plan(args):
    case = read_json(args.case)
    case_dir = Path(args.case_dir)
    errors = []
    if not isinstance(case, dict):
        emit({"status": "invalid", "errors": ["case must be an object"]}, 1)
    source_text = case.get("source_text", "")
    if not isinstance(source_text, str):
        errors.append("case.source_text must be a string")
        source_text = ""
    methods = case.get("methods", [])
    if not isinstance(methods, list):
        errors.append("case.methods must be an array")
        methods = []
    planned = []
    seen = set()
    for index, method in enumerate(methods):
        label = f"methods[{index}]"
        if not isinstance(method, dict) or not clean_text(method.get("method_id")):
            errors.append(f"{label}: method_id required")
            continue
        method_id = method["method_id"]
        if method_id in seen:
            errors.append(f"{label}: duplicate method_id {method_id}")
            continue
        seen.add(method_id)
        entry = method.get("entry")
        if not clean_text(entry):
            errors.append(f"{label}: entry script path required")
            continue
        entry_path = case_dir / entry
        if not entry_path.is_file():
            errors.append(f"{label}: entry file not found: {entry}")
            continue
        tolerance = method.get("tolerance")
        if not isinstance(tolerance, dict) or tolerance.get("kind") not in TOLERANCE_KINDS or not is_num(tolerance.get("value")) or tolerance["value"] < 0:
            errors.append(f"{label}: tolerance must be absolute/relative with value >= 0, declared before running")
            continue
        claims = method.get("claimed_metrics", [])
        if not isinstance(claims, list) or not claims:
            errors.append(f"{label}: at least one claimed metric required")
            continue
        valid_claims = []
        for cindex, claim in enumerate(claims):
            clabel = f"{label}.claimed_metrics[{cindex}]"
            if not isinstance(claim, dict) or not clean_text(claim.get("metric")) or not is_num(claim.get("value")):
                errors.append(f"{clabel}: metric and numeric value required")
                continue
            quote = claim.get("quote")
            if not isinstance(quote, str) or not quote.strip() or quote not in source_text:
                errors.append(f"{clabel}: claim quote must appear verbatim in case.source_text (no fabricated claims)")
                continue
            if not clean_text(claim.get("source_locator")):
                errors.append(f"{clabel}: source_locator required")
                continue
            valid_claims.append(claim)
        if not valid_claims:
            continue
        planned.append({"method_id": method_id, "entry": entry, "args": method.get("args", []), "entry_sha256": file_hash(entry_path), "claimed_metrics": valid_claims, "tolerance": tolerance})
    materials = case.get("materials", [])
    if not isinstance(materials, list):
        errors.append("case.materials must be an array")
        materials = []
    for index, material in enumerate(materials):
        if not isinstance(material, dict) or not clean_text(material.get("item")) or material.get("status") not in MATERIAL_STATUSES:
            errors.append(f"materials[{index}]: item and status provided/missing required")
    if errors:
        emit({"status": "invalid", "errors": errors[:40]}, 1)
    plan = {
        "case_id": clean_text(case.get("case_id")),
        "output_contract": case.get("output_contract"),
        "methods": planned,
        "materials": materials,
        "environment": {"python": sys.version.split()[0], "platform": platform.platform()},
        "execution_contract": "each method script must print a JSON object with a 'metrics' object to stdout; exit code 0 on success",
    }
    plan["plan_hash"] = plan_hash(plan)
    write_json(args.out, plan)
    emit({"status": "planned", "method_count": len(planned), "missing_materials": sum(1 for m in materials if isinstance(m, dict) and m.get("status") == "missing"), "plan_hash": plan["plan_hash"], "plan_output": args.out})


def extract_metrics(stdout):
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and isinstance(value.get("metrics"), dict):
            return value["metrics"]
    return None


def command_run(args):
    plan = read_json(args.plan)
    case_dir = Path(args.case_dir)
    results = []
    for method in plan.get("methods", []):
        entry_path = case_dir / method["entry"]
        record = {"method_id": method["method_id"], "entry_sha256_at_run": file_hash(entry_path) if entry_path.is_file() else None}
        if record["entry_sha256_at_run"] != method["entry_sha256"]:
            record.update({"exit_code": None, "metrics": None, "error": "method file changed after plan; re-plan required"})
            results.append(record)
            continue
        try:
            completed = subprocess.run([sys.executable, str(entry_path), *[str(arg) for arg in method.get("args", [])]], cwd=str(case_dir), text=True, capture_output=True, timeout=args.timeout)
            record["exit_code"] = completed.returncode
            record["metrics"] = extract_metrics(completed.stdout) if completed.returncode == 0 else None
            record["stdout_tail"] = completed.stdout[-2000:]
            record["stderr_tail"] = completed.stderr[-2000:]
            if completed.returncode == 0 and record["metrics"] is None:
                record["error"] = "script exited 0 but printed no JSON metrics object"
        except subprocess.TimeoutExpired:
            record.update({"exit_code": None, "metrics": None, "error": f"timeout after {args.timeout}s"})
        except OSError as error:
            record.update({"exit_code": None, "metrics": None, "error": str(error)})
        results.append(record)
    payload = {"plan_hash": plan.get("plan_hash"), "results": results}
    write_json(args.out, payload)
    emit({"status": "executed", "method_count": len(results), "success_count": sum(1 for r in results if r.get("exit_code") == 0 and r.get("metrics") is not None), "run_output": args.out})


def classify(claim, tolerance, observed):
    claimed = claim["value"]
    if tolerance["kind"] == "absolute":
        deviation = abs(observed - claimed)
    else:
        deviation = abs(observed - claimed) / max(abs(claimed), 1e-12)
    return deviation, ("within_tolerance" if deviation <= tolerance["value"] else "deviation")


def command_compare(args):
    plan = read_json(args.plan)
    run = read_json(args.run)
    errors = []
    if run.get("plan_hash") != plan_hash(plan):
        errors.append("plan changed after run (tolerance/claims tampering); re-run with the original plan")
    case_dir = Path(args.case_dir) if args.case_dir else None
    if case_dir:
        for method in plan.get("methods", []):
            entry_path = case_dir / method["entry"]
            if not entry_path.is_file() or file_hash(entry_path) != method["entry_sha256"]:
                errors.append(f"method {method['method_id']}: entry file changed after plan")
    if errors:
        emit({"status": "invalid", "errors": errors}, 1)
    runs = {record.get("method_id"): record for record in run.get("results", []) if isinstance(record, dict)}
    entries = []
    for method in plan.get("methods", []):
        record = runs.get(method["method_id"])
        for claim in method["claimed_metrics"]:
            entry = {"method_id": method["method_id"], "metric": claim["metric"], "claimed": claim["value"], "tolerance": method["tolerance"], "source_locator": claim["source_locator"]}
            if record is None:
                entry.update({"observed": None, "deviation": None, "status": "execution_failed", "note": "no run record"})
            elif record.get("exit_code") != 0 or not isinstance(record.get("metrics"), dict):
                entry.update({"observed": None, "deviation": None, "status": "execution_failed", "note": record.get("error") or f"exit code {record.get('exit_code')}"})
            elif claim["metric"] not in record["metrics"] or not is_num(record["metrics"][claim["metric"]]):
                entry.update({"observed": None, "deviation": None, "status": "metric_missing", "note": "metric not reported by the executed script"})
            else:
                observed = record["metrics"][claim["metric"]]
                deviation, status = classify(claim, method["tolerance"], observed)
                entry.update({"observed": observed, "deviation": deviation, "status": status})
            entries.append(entry)
    summary = {status: sum(1 for entry in entries if entry["status"] == status) for status in sorted(ENTRY_STATUSES)}
    payload = {"plan_hash": plan.get("plan_hash"), "entries": entries, "summary": summary}
    write_json(args.out, payload)
    emit({"status": "compared", "entry_count": len(entries), "summary": summary, "comparison_output": args.out})


def command_check(args):
    plan = read_json(args.plan)
    run = read_json(args.run)
    comparison = read_json(args.comparison)
    result = read_json(args.result)
    attribution = read_json(args.attribution) if args.attribution else []
    errors = []
    warnings = []
    if not isinstance(result, dict):
        emit({"status": "invalid", "errors": ["result must be an object"]}, 1)
    if run.get("plan_hash") != plan_hash(plan) or comparison.get("plan_hash") != plan_hash(plan):
        errors.append("plan/run/comparison hashes inconsistent; tolerance or claims were changed after execution")
    expected = {(method["method_id"], claim["metric"]) for method in plan.get("methods", []) for claim in method["claimed_metrics"]}
    entries = comparison.get("entries", [])
    if not isinstance(entries, list):
        errors.append("comparison.entries must be an array")
        entries = []
    seen = set()
    for index, entry in enumerate(entries):
        label = f"entries[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{label}: not an object")
            continue
        key = (entry.get("method_id"), entry.get("metric"))
        if key not in expected:
            errors.append(f"{label}: unknown method/metric pair {key}")
            continue
        if key in seen:
            errors.append(f"{label}: duplicate entry {key}")
            continue
        seen.add(key)
        if entry.get("status") not in ENTRY_STATUSES:
            errors.append(f"{label}: invalid status")
    missing = sorted(expected - seen)
    if missing:
        errors.append(f"comparison missing claimed metrics: {missing}")
    attributed = set()
    if not isinstance(attribution, list):
        errors.append("attribution must be an array")
        attribution = []
    for index, item in enumerate(attribution):
        if not isinstance(item, dict) or item.get("cause_kind") not in CAUSE_KINDS or not clean_text(item.get("explanation")):
            errors.append(f"attribution[{index}]: cause_kind {sorted(CAUSE_KINDS)} and explanation required")
            continue
        attributed.add((item.get("method_id"), item.get("metric")))
    for entry in entries:
        if isinstance(entry, dict) and entry.get("status") in {"deviation", "metric_missing", "execution_failed"}:
            if (entry.get("method_id"), entry.get("metric")) not in attributed:
                errors.append(f"{entry.get('method_id')}/{entry.get('metric')}: {entry.get('status')} requires an attribution entry")
    case_id = clean_text(plan.get("case_id"))
    if case_id and result.get("case_id") != case_id:
        errors.append("result case_id does not match plan")
    status = clean_text(result.get("status"))
    if status not in {"complete", "partial", "insufficient_evidence", "failed"}:
        errors.append("result.status must be complete/partial/insufficient_evidence/failed")
    all_within = all(isinstance(entry, dict) and entry.get("status") == "within_tolerance" for entry in entries)
    if status == "complete" and not all_within:
        errors.append("complete reproduction claimed while deviations/failures exist; use partial")
    result_text = json.dumps(result, ensure_ascii=False)
    for material in plan.get("materials", []):
        if isinstance(material, dict) and material.get("status") == "missing" and material.get("item") not in result_text:
            errors.append(f"missing material {material.get('item')!r} not registered in result")
    contract = plan.get("output_contract")
    if isinstance(contract, dict):
        for key in contract.get("required", []):
            if key not in result:
                errors.append(f"result missing output_contract field: {key}")
    if not any(key in result for key in ("uncertainty", "limitations", "uncertainties")):
        warnings.append("no uncertainty/limitations field; confirm output_contract")
    emit({"status": "invalid" if errors else ("checked_with_warnings" if warnings else "checked"), "entry_count": len(entries), "errors": errors[:60], "warnings": warnings}, 1 if errors else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--case", required=True)
    plan.add_argument("--case-dir", required=True)
    plan.add_argument("--out", required=True)
    plan.set_defaults(func=command_plan)
    run = sub.add_parser("run")
    run.add_argument("--plan", required=True)
    run.add_argument("--case-dir", required=True)
    run.add_argument("--out", required=True)
    run.add_argument("--timeout", type=float, default=120.0)
    run.set_defaults(func=command_run)
    compare = sub.add_parser("compare")
    compare.add_argument("--plan", required=True)
    compare.add_argument("--run", required=True)
    compare.add_argument("--out", required=True)
    compare.add_argument("--case-dir", default=None)
    compare.set_defaults(func=command_compare)
    check = sub.add_parser("check")
    check.add_argument("--plan", required=True)
    check.add_argument("--run", required=True)
    check.add_argument("--comparison", required=True)
    check.add_argument("--result", required=True)
    check.add_argument("--attribution", default=None)
    check.set_defaults(func=command_check)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError) as error:
        emit({"status": "error", "message": str(error)}, 2)


if __name__ == "__main__":
    main()
