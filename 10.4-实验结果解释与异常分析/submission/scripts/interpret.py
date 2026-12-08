#!/usr/bin/env python3
"""Evidence-bound experimental result interpretation and anomaly gate.

Subcommands:
  stats     recompute per-series statistics, robust-z anomalies, saturation and data issues
  validate  mechanically validate a five-section interpretation against recomputed stats
  check     final delivery gate for /app/output/result.json

Python 3.9+ standard library only; deterministic; no network access.
"""
import argparse
import json
import re
import statistics
import sys
from pathlib import Path

SECTIONS = ("trends", "anomalies", "causes", "recheck_steps", "followups")
DIRECTIONS = {"increasing", "decreasing", "flat"}
EXPLANATION = {"explained", "unexplained"}
DEFAULT_THRESHOLD = 3.5
SLOPE_EPS = 1e-9
DEVIATION_TOLERANCE = 0.01
SLOPE_TOLERANCE = 1e-4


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
    if isinstance(value, str):
        return re.sub(r"\s+", " ", value).strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return ""


def scalar_strings(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return [clean_text(value)]
    if isinstance(value, dict):
        return [text for child in value.values() for text in scalar_strings(child)]
    if isinstance(value, list):
        return [text for child in value for text in scalar_strings(child)]
    return []


def quote_in_case(quote, case_texts):
    return isinstance(quote, str) and bool(quote.strip()) and any(quote in text for text in case_texts)


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def fail(errors, message):
    errors.append(message)


def matches_json_type(value, expected):
    types = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
    if expected == "number":
        return is_number(value)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    return expected in types and isinstance(value, types[expected])


def validate_schema(value, schema, path, errors, root=None):
    if root is None:
        root = schema
    if schema is True:
        return
    if schema is False:
        fail(errors, f"{path}: schema forbids value")
        return
    if not isinstance(schema, dict):
        fail(errors, f"{path}: schema must be an object or boolean")
        return
    if "$ref" in schema:
        reference = schema["$ref"]
        if not isinstance(reference, str) or not reference.startswith("#/"):
            fail(errors, f"{path}: only local JSON Schema references are supported")
            return
        target = root
        for token in reference[2:].split("/"):
            token = token.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or token not in target:
                fail(errors, f"{path}: unresolved schema reference {reference}")
                return
            target = target[token]
        validate_schema(value, target, path, errors, root)
        return
    for part in schema.get("allOf", []):
        validate_schema(value, part, path, errors, root)
    for keyword in ("anyOf", "oneOf"):
        if keyword in schema:
            branches = schema[keyword]
            matches = 0
            if isinstance(branches, list):
                for branch in branches:
                    branch_errors = []
                    validate_schema(value, branch, path, branch_errors, root)
                    if not branch_errors:
                        matches += 1
            valid = matches >= 1 if keyword == "anyOf" else matches == 1
            if not valid:
                fail(errors, f"{path}: {keyword} did not match the required branches")
    expected = schema.get("type")
    if expected is not None:
        expected_types = expected if isinstance(expected, list) else [expected]
        if not any(matches_json_type(value, item) for item in expected_types):
            fail(errors, f"{path}: expected type {expected}, got {type(value).__name__}")
            return
    if "enum" in schema and value not in schema["enum"]:
        fail(errors, f"{path}: value is not in enum")
    if "const" in schema and value != schema["const"]:
        fail(errors, f"{path}: value does not match const")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            fail(errors, f"{path}: shorter than minLength")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            fail(errors, f"{path}: longer than maxLength")
        if "pattern" in schema:
            try:
                if not re.search(schema["pattern"], value):
                    fail(errors, f"{path}: does not match pattern")
            except re.error:
                fail(errors, f"{path}: invalid schema pattern")
    if is_number(value):
        if "minimum" in schema and value < schema["minimum"]:
            fail(errors, f"{path}: below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            fail(errors, f"{path}: above maximum")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            fail(errors, f"{path}: fewer than minItems")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            fail(errors, f"{path}: more than maxItems")
        items = schema.get("items")
        if isinstance(items, (dict, bool)):
            for index, child in enumerate(value):
                validate_schema(child, items, f"{path}[{index}]", errors, root)
        elif isinstance(items, list):
            for index, child_schema in enumerate(items[:len(value)]):
                validate_schema(value[index], child_schema, f"{path}[{index}]", errors, root)
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                fail(errors, f"{path}: missing required property {key}")
        properties = schema.get("properties", {})
        if isinstance(properties, dict):
            for key, child_schema in properties.items():
                if key in value:
                    validate_schema(value[key], child_schema, f"{path}.{key}", errors, root)
            if schema.get("additionalProperties") is False:
                for key in sorted(set(value) - set(properties)):
                    fail(errors, f"{path}: additional property forbidden: {key}")


def case_id_of(case):
    return clean_text(case.get("case_id")) or clean_text(case.get("id"))


def least_squares_slope(xs, ys):
    n = len(xs)
    if n < 2:
        return 0.0
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom == 0:
        return 0.0
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denom


def compute_stats(case):
    series_list = case.get("series")
    if not isinstance(series_list, list) or not series_list:
        return None, ["no measurement series found; report insufficient_input honestly, do not fabricate readings"]
    threshold = (case.get("thresholds") or {}).get("robust_z", DEFAULT_THRESHOLD)
    if not is_number(threshold) or threshold <= 0:
        return None, ["thresholds.robust_z must be a positive number"]
    instrument_range = (case.get("instrument") or {}).get("range")
    has_range = isinstance(instrument_range, list) and len(instrument_range) == 2 and all(is_number(v) for v in instrument_range)
    errors = []
    series_out = []
    issues = []
    for index, series in enumerate(series_list, 1):
        if not isinstance(series, dict):
            fail(errors, f"series[{index}]: not an object")
            continue
        series_id = clean_text(series.get("series_id"))
        unit = clean_text(series.get("unit"))
        points = series.get("points")
        if not series_id or not isinstance(points, list) or not points:
            fail(errors, f"series[{index}]: series_id and non-empty points required")
            continue
        numeric = []
        missing_values = []
        unit_inconsistencies = []
        groups = {}
        point_index = {}
        for point in points:
            if not isinstance(point, dict):
                continue
            point_id = clean_text(point.get("point_id"))
            point_index[point_id] = point
            value = point.get("value")
            x = point.get("x")
            if not is_number(value):
                missing_values.append(point_id)
                continue
            if is_number(x):
                numeric.append((point_id, float(x), float(value)))
            if clean_text(point.get("unit")) and unit and clean_text(point.get("unit")) != unit:
                unit_inconsistencies.append(point_id)
            group = clean_text(point.get("replicate_group"))
            if group:
                groups[group] = groups.get(group, 0) + 1
        values = [v for _, _, v in numeric]
        n = len(values)
        mean = statistics.fmean(values) if n else 0.0
        stdev = statistics.stdev(values) if n >= 2 else 0.0
        median = statistics.median(values) if n else 0.0
        mad = statistics.median([abs(v - median) for v in values]) if n else 0.0
        if mad > 0:
            method = "robust_z"
        elif stdev > 0:
            method = "z_score"
        else:
            method = "none"
        point_stats = []
        flagged_outliers = []
        saturated = []
        for point_id, x, value in numeric:
            if method == "robust_z":
                z = 0.6745 * (value - median) / mad
            elif method == "z_score":
                z = (value - mean) / stdev
            else:
                z = 0.0
            point_stats.append({"point_id": point_id, "x": x, "value": value, "z": round(z, 6)})
            if abs(z) > threshold:
                flagged_outliers.append(point_id)
            if has_range and (value >= instrument_range[1] or value <= instrument_range[0]):
                saturated.append(point_id)
        xs = [x for _, x, _ in numeric]
        slope = least_squares_slope(xs, values)
        direction = "increasing" if slope > SLOPE_EPS else "decreasing" if slope < -SLOPE_EPS else "flat"
        insufficient = sorted(group for group, count in groups.items() if count < 3)
        for point_id in missing_values:
            issues.append({"series_id": series_id, "issue": "missing_value", "object_id": point_id})
        for point_id in unit_inconsistencies:
            issues.append({"series_id": series_id, "issue": "unit_inconsistency", "object_id": point_id})
        for group in insufficient:
            issues.append({"series_id": series_id, "issue": "insufficient_replicates", "object_id": group})
        series_out.append({
            "series_id": series_id, "unit": unit, "n": n,
            "mean": round(mean, 6), "stdev": round(stdev, 6), "median": round(median, 6), "mad": round(mad, 6),
            "method": method, "slope": round(slope, 6), "direction": direction,
            "min": round(min(values), 6) if n else None, "max": round(max(values), 6) if n else None,
            "points": point_stats, "flagged_outliers": flagged_outliers, "saturated": saturated,
            "missing_values": missing_values, "unit_inconsistencies": unit_inconsistencies,
            "insufficient_replicate_groups": insufficient, "point_ids": sorted(point_index),
        })
    if errors:
        return None, errors
    payload = {"case_id": case_id_of(case), "threshold": threshold, "series": series_out, "data_issues": issues,
               "flagged_total": sum(len(s["flagged_outliers"]) + len(s["saturated"]) for s in series_out)}
    return payload, []


def command_stats(args):
    case = read_json(args.case)
    payload, errors = compute_stats(case)
    if errors:
        print(json.dumps({"status": "invalid", "errors": errors}, ensure_ascii=False))
        raise SystemExit(1)
    write_json(args.out, payload)
    print(json.dumps({"status": "ok", "series_count": len(payload["series"]), "flagged_total": payload["flagged_total"],
                      "directions": {s["series_id"]: s["direction"] for s in payload["series"]},
                      "flagged_outliers": {s["series_id"]: s["flagged_outliers"] for s in payload["series"]},
                      "saturated": {s["series_id"]: s["saturated"] for s in payload["series"]},
                      "data_issues": payload["data_issues"], "stats": args.out}, ensure_ascii=False, indent=2))


def known_identifiers(case):
    identifiers = set()
    for series in case.get("series") or []:
        if not isinstance(series, dict):
            continue
        identifiers.add(clean_text(series.get("series_id")))
        for point in series.get("points") or []:
            if isinstance(point, dict):
                identifiers.add(clean_text(point.get("point_id")))
                for field in ("batch", "replicate_group", "channel", "sample"):
                    if clean_text(point.get(field)):
                        identifiers.add(clean_text(point.get(field)))
    for log in case.get("logs") or []:
        if isinstance(log, dict):
            identifiers.add(clean_text(log.get("log_id")))
    identifiers.discard("")
    return identifiers


def validate_interpretation(case, interpretation):
    errors, warnings = [], []
    stats, stats_errors = compute_stats(case)
    if stats_errors:
        return stats_errors, [], {}
    case_texts = scalar_strings(case)
    identifiers = known_identifiers(case)
    by_series = {s["series_id"]: s for s in stats["series"]}
    flagged = {}
    for series in stats["series"]:
        for point in series["points"]:
            if point["point_id"] in series["flagged_outliers"] or point["point_id"] in series["saturated"]:
                flagged[point["point_id"]] = {"series_id": series["series_id"], "z": point["z"], "method": series["method"]}
    if not isinstance(interpretation, dict):
        return ["interpretation must be a JSON object"], [], {}
    for section in SECTIONS:
        if section not in interpretation:
            fail(errors, f"missing interpretation section: {section}")
    trends = interpretation.get("trends")
    if not isinstance(trends, list):
        fail(errors, "trends must be an array")
        trends = []
    seen_series = set()
    for index, trend in enumerate(trends, 1):
        label = f"trends[{index}]"
        if not isinstance(trend, dict):
            fail(errors, f"{label}: not an object")
            continue
        series_id = clean_text(trend.get("series_id"))
        series = by_series.get(series_id)
        if series is None:
            fail(errors, f"{label}: unknown series {series_id!r}")
            continue
        if series_id in seen_series:
            fail(errors, f"{label}: duplicate trend for {series_id}")
        seen_series.add(series_id)
        if trend.get("direction") not in DIRECTIONS:
            fail(errors, f"{label}: invalid direction")
        elif trend["direction"] != series["direction"]:
            fail(errors, f"{label}: direction {trend['direction']!r} != recomputed {series['direction']!r} from the readings")
        slope = trend.get("slope")
        if not is_number(slope) or abs(slope - series["slope"]) > SLOPE_TOLERANCE:
            fail(errors, f"{label}: slope {slope} != recomputed {series['slope']}")
        if not clean_text(trend.get("statement")):
            fail(errors, f"{label}: statement required")
        basis = trend.get("basis_points")
        if not isinstance(basis, list) or len(basis) < 2 or any(clean_text(p) not in series["point_ids"] for p in basis):
            fail(errors, f"{label}: basis_points must cite >=2 real points of this series")
    for series_id in sorted(set(by_series) - seen_series):
        fail(errors, f"series {series_id} has no trend; every series must be interpreted")

    anomalies = interpretation.get("anomalies")
    if not isinstance(anomalies, list):
        fail(errors, "anomalies must be an array")
        anomalies = []
    claimed = set()
    unexplained_list = interpretation.get("unexplained")
    if not isinstance(unexplained_list, list):
        unexplained_list = []
    unexplained_text = " ".join(clean_text(item) for item in unexplained_list)
    for index, anomaly in enumerate(anomalies, 1):
        label = f"anomalies[{index}]"
        if not isinstance(anomaly, dict):
            fail(errors, f"{label}: not an object")
            continue
        point_id = clean_text(anomaly.get("point_id"))
        info = flagged.get(point_id)
        if info is None:
            fail(errors, f"{label}: point {point_id!r} is not anomalous under the declared threshold; do not label normal variation as anomaly")
            continue
        if point_id in claimed:
            fail(errors, f"{label}: duplicate anomaly for {point_id}")
        claimed.add(point_id)
        if clean_text(anomaly.get("series_id")) != info["series_id"]:
            fail(errors, f"{label}: series_id does not match the point's series")
        deviation = anomaly.get("deviation")
        if not is_number(deviation) or abs(deviation - abs(info["z"])) > DEVIATION_TOLERANCE:
            fail(errors, f"{label}: deviation {deviation} != recomputed |z| {round(abs(info['z']), 6)}")
        if anomaly.get("method") != info["method"]:
            fail(errors, f"{label}: method must be {info['method']!r} as recomputed")
        if anomaly.get("threshold") != stats["threshold"]:
            fail(errors, f"{label}: threshold must equal the declared {stats['threshold']}")
        if not clean_text(anomaly.get("comparison_basis")):
            fail(errors, f"{label}: comparison_basis required (control/replicate/median reference)")
        explanation = anomaly.get("explanation_status")
        if explanation not in EXPLANATION:
            fail(errors, f"{label}: explanation_status must be explained or unexplained")
        elif explanation == "explained":
            refs = anomaly.get("cause_refs")
            if not isinstance(refs, list) or not refs:
                fail(errors, f"{label}: explained anomaly must reference >=1 cause")
        elif explanation == "unexplained" and point_id not in unexplained_text:
            fail(errors, f"{label}: unexplained anomaly must be listed in unexplained")
    for point_id in sorted(set(flagged) - claimed):
        fail(errors, f"flagged anomaly {point_id} silently ignored; every flagged point must be addressed")

    causes = interpretation.get("causes")
    if not isinstance(causes, list):
        fail(errors, "causes must be an array")
        causes = []
    cause_ids = set()
    ranks = []
    for index, cause in enumerate(causes, 1):
        label = f"causes[{index}]"
        if not isinstance(cause, dict):
            fail(errors, f"{label}: not an object")
            continue
        cause_id = clean_text(cause.get("cause_id"))
        if not cause_id or cause_id in cause_ids:
            fail(errors, f"{label}: cause_id required and unique")
        cause_ids.add(cause_id)
        rank = cause.get("rank")
        if not isinstance(rank, int) or isinstance(rank, bool) or rank < 1:
            fail(errors, f"{label}: rank must be a positive integer")
        else:
            ranks.append(rank)
        if not clean_text(cause.get("hypothesis")):
            fail(errors, f"{label}: hypothesis required")
        evidence = cause.get("supporting_evidence")
        if not isinstance(evidence, list) or not evidence or not all(isinstance(e, dict) and quote_in_case(e.get("quote"), case_texts) for e in evidence):
            fail(errors, f"{label}: supporting_evidence must cite verbatim case evidence")
        if not isinstance(cause.get("excluding_evidence"), list):
            fail(errors, f"{label}: excluding_evidence array required (may be empty)")
        if not clean_text(cause.get("correlation_causation_risk")):
            fail(errors, f"{label}: correlation_causation_risk required")
        if not clean_text(cause.get("testable_check")):
            fail(errors, f"{label}: testable_check required so the cause is falsifiable")
    if len(ranks) != len(set(ranks)):
        fail(errors, "cause ranks must be unique")

    recheck = interpretation.get("recheck_steps")
    if not isinstance(recheck, list) or not recheck:
        fail(errors, "at least one executable recheck step required")
        recheck = []
    for index, step in enumerate(recheck, 1):
        label = f"recheck_steps[{index}]"
        if not isinstance(step, dict) or not clean_text(step.get("action")) or not clean_text(step.get("purpose")):
            fail(errors, f"{label}: action and purpose required")
            continue
        target = clean_text(step.get("target"))
        if not target or not any(identifier and identifier in target for identifier in identifiers):
            fail(errors, f"{label}: target must name a real data locator (series/point/batch/log); vague steps like 'check data quality' are rejected")

    followups = interpretation.get("followups")
    if not isinstance(followups, list):
        fail(errors, "followups must be an array")
        followups = []
    if (cause_ids or unexplained_list) and not followups:
        fail(errors, "followup experiments required when causes or unexplained anomalies exist")
    allowed_addresses = cause_ids | set(flagged)
    for index, followup in enumerate(followups, 1):
        label = f"followups[{index}]"
        if not isinstance(followup, dict) or not clean_text(followup.get("change")) or not clean_text(followup.get("expected_discrimination")):
            fail(errors, f"{label}: change and expected_discrimination required")
            continue
        addresses = followup.get("addresses")
        if not isinstance(addresses, list) or not addresses or any(clean_text(a) not in allowed_addresses for a in addresses):
            fail(errors, f"{label}: addresses must reference existing causes or flagged points")

    claimed_issues = interpretation.get("data_issues")
    if not isinstance(claimed_issues, list):
        fail(errors, "data_issues must be an array covering computed data issues")
        claimed_issues = []
    claimed_set = set()
    for issue in claimed_issues:
        if isinstance(issue, dict):
            claimed_set.add((clean_text(issue.get("series_id")), clean_text(issue.get("issue")), clean_text(issue.get("object_id"))))
    computed_set = {(i["series_id"], i["issue"], i["object_id"]) for i in stats["data_issues"]}
    for missing in sorted(computed_set - claimed_set):
        fail(errors, f"data issue {missing} not surfaced in data_issues; missing/insufficient/inconsistent data cannot be hidden")
    for extra in sorted(claimed_set - computed_set):
        fail(errors, f"data_issues claims unknown issue {extra}")
    if not isinstance(interpretation.get("uncertainty"), list):
        fail(errors, "uncertainty array required")
    computed = {"flagged_total": stats["flagged_total"], "directions": {s["series_id"]: s["direction"] for s in stats["series"]},
                "data_issue_count": len(stats["data_issues"])}
    return errors, warnings, computed


def command_validate(args):
    case = read_json(args.case)
    interpretation = read_json(args.interpretation)
    errors, warnings, computed = validate_interpretation(case, interpretation)
    audit = {"case_id": case_id_of(case), "status": "invalid" if errors else "ok", "errors": errors, "warnings": warnings, "computed": computed}
    write_json(args.out, audit)
    print(json.dumps({"status": audit["status"], "error_count": len(errors), "errors": errors[:30], "computed": computed, "audit": args.out}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


def command_check(args):
    case = read_json(args.case)
    audit = read_json(args.audit)
    result = read_json(args.result)
    errors, warnings = [], []
    if not isinstance(result, dict):
        fail(errors, "result.json must be a JSON object")
        result = {}
    if clean_text(result.get("case_id")) != case_id_of(case):
        fail(errors, "result case_id does not match the input case")
    status = clean_text(result.get("status", result.get("run_status")))
    if not status:
        fail(errors, "missing honest status field")
    elif status.casefold() in {"partial", "incomplete", "failed", "running", "pending"}:
        fail(errors, "partial or unfinished result cannot pass the final delivery gate")
    if audit.get("errors"):
        fail(errors, "audit still contains validation errors; fix the interpretation, do not bypass the gate")
    interpretation = result.get("interpretation")
    interp_errors, _warnings, computed = validate_interpretation(case, interpretation)
    errors.extend(f"result.interpretation: {message}" for message in interp_errors)
    if not interp_errors:
        if result.get("flagged_total") != computed.get("flagged_total"):
            fail(errors, f"result.flagged_total does not match recomputed {computed.get('flagged_total')}")
    if not any(key in result for key in ("uncertainty", "uncertainties", "limitations")):
        warnings.append("no recognizable uncertainty/limitations field; confirm output_contract")
    contract = case.get("output_contract")
    if isinstance(contract, dict) and any(key in contract for key in ("type", "properties", "required", "items", "$ref", "oneOf", "anyOf", "allOf")):
        validate_schema(result, contract, "$", errors)
    else:
        warnings.append("no machine-readable output_contract; manually verify every original required field")
    final = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    print(json.dumps({"status": final, "error_count": len(errors), "errors": errors[:60], "warnings": warnings}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Evidence-bound result interpretation and anomaly gate")
    subparsers = parser.add_subparsers(dest="command", required=True)
    stats = subparsers.add_parser("stats")
    stats.add_argument("--case", required=True)
    stats.add_argument("--out", required=True)
    stats.set_defaults(func=command_stats)
    validate = subparsers.add_parser("validate")
    validate.add_argument("--case", required=True)
    validate.add_argument("--interpretation", required=True)
    validate.add_argument("--out", required=True)
    validate.set_defaults(func=command_validate)
    check = subparsers.add_parser("check")
    check.add_argument("--case", required=True)
    check.add_argument("--audit", required=True)
    check.add_argument("--result", required=True)
    check.set_defaults(func=command_check)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as error:
        print(json.dumps({"status": "error", "message": str(error)}, ensure_ascii=False))
        raise SystemExit(2)


if __name__ == "__main__":
    main()
