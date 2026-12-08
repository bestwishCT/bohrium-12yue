#!/usr/bin/env python3
"""Constraint-aware experimental parameter advice gate.

Subcommands:
  domains   intersect finite parameter domains with device/material/safety bounds
  validate  mechanically validate a parameter proposal (values, evidence, cost, search)
  check     final delivery gate for /app/output/result.json

Python 3.9+ standard library only; deterministic; no network access.
"""
import argparse
import json
import re
import sys
from pathlib import Path

METHODS = {"grid", "sequential", "bayesian", "staged"}
PROPOSAL_STATUSES = {"executable", "needs_confirmation", "infeasible"}
CONFIRMATION_TOPICS = {"safety", "equipment", "expert", "budget", "schedule", "material"}
TOLERANCE = 0.01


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


def bounds_for(name, limits):
    """Collect (origin, low, high) bounds for a parameter from device/material/safety limits."""
    bounds = []
    key = name.casefold()
    device = (limits.get("device") or {}).get(name)
    if isinstance(device, list) and len(device) == 2 and all(is_number(v) for v in device):
        bounds.append(("device", float(device[0]), float(device[1])))
    for group in ("material", "safety"):
        entries = limits.get(group) or {}
        for suffix, direction in (("_max", "max"), ("_min", "min")):
            value = entries.get(name + suffix)
            if is_number(value):
                if direction == "max":
                    bounds.append((group, float("-inf"), float(value)))
                else:
                    bounds.append((group, float(value), float("inf")))
    return bounds


def compute_domains(case):
    errors = []
    parameters = case.get("parameters")
    if not isinstance(parameters, list) or not parameters:
        return None, ["no parameters defined; report insufficient_input honestly, do not invent domains"]
    limits = case.get("limits") or {}
    entries = []
    grid_size = 1
    infeasible = False
    for index, parameter in enumerate(parameters, 1):
        if not isinstance(parameter, dict):
            fail(errors, f"parameters[{index}]: not an object")
            continue
        name = clean_text(parameter.get("name"))
        unit = clean_text(parameter.get("unit"))
        domain = parameter.get("domain")
        if not name or not unit:
            fail(errors, f"parameters[{index}]: name and unit required")
            continue
        if not isinstance(domain, list) or not domain or not all(is_number(v) for v in domain):
            fail(errors, f"parameter {name!r}: a finite numeric domain is required")
            continue
        bounds = bounds_for(name, limits)
        low = max((b[1] for b in bounds), default=float("-inf"))
        high = min((b[2] for b in bounds), default=float("inf"))
        feasible = sorted({float(v) for v in domain if low <= v <= high})
        conflict = ""
        if not feasible:
            infeasible = True
            conflict = f"no domain value of {name} satisfies " + "; ".join(
                f"{origin} [{'-inf' if low == float('-inf') else low},{'inf' if high == float('inf') else high}]"
                for origin, low, high in bounds)
        entries.append({
            "name": name, "unit": unit, "domain": domain,
            "effective_bounds": [None if low == float("-inf") else low, None if high == float("inf") else high],
            "bound_origins": [{"origin": b[0], "low": None if b[1] == float("-inf") else b[1], "high": None if b[2] == float("inf") else b[2]} for b in bounds],
            "feasible_values": feasible, "conflict": conflict,
        })
        grid_size *= len(feasible)
    if errors:
        return None, errors
    payload = {"case_id": case_id_of(case), "status": "infeasible" if infeasible else "ok",
               "parameters": entries, "grid_size": grid_size}
    return payload, []


def command_domains(args):
    case = read_json(args.case)
    payload, errors = compute_domains(case)
    if errors:
        print(json.dumps({"status": "invalid", "errors": errors}, ensure_ascii=False))
        raise SystemExit(1)
    write_json(args.out, payload)
    print(json.dumps({"status": payload["status"], "grid_size": payload["grid_size"],
                      "feasible_values": {entry["name"]: entry["feasible_values"] for entry in payload["parameters"]},
                      "conflicts": [entry["conflict"] for entry in payload["parameters"] if entry["conflict"]],
                      "domains": args.out}, ensure_ascii=False, indent=2))


def validate_proposal(case, proposal):
    errors, warnings = [], []
    domains, domain_errors = compute_domains(case)
    if domain_errors:
        return domain_errors, [], {}
    case_texts = scalar_strings(case)
    costs = case.get("costs") or {}
    responses = {clean_text(item.get("metric_id")): item for item in case.get("responses") or [] if isinstance(item, dict)}
    history = {clean_text(item.get("run_id")): item for item in case.get("history") or [] if isinstance(item, dict)}
    by_name = {entry["name"]: entry for entry in domains["parameters"]}
    if not isinstance(proposal, dict):
        return ["proposal must be a JSON object"], [], {}
    confirmations = proposal.get("confirmation_items")
    if not isinstance(confirmations, list):
        fail(errors, "confirmation_items must be an array (may be empty)")
        confirmations = []
    for index, item in enumerate(confirmations, 1):
        if not isinstance(item, dict) or item.get("topic") not in CONFIRMATION_TOPICS or not clean_text(item.get("description")) or not isinstance(item.get("blocking"), bool):
            fail(errors, f"confirmation_items[{index}]: topic/description/blocking invalid")
    status = proposal.get("status")
    if status not in PROPOSAL_STATUSES:
        fail(errors, "proposal.status must be executable, needs_confirmation or infeasible")
    recommendations = proposal.get("recommendations")
    if not isinstance(recommendations, list):
        fail(errors, "recommendations must be an array")
        recommendations = []
    if domains["status"] == "infeasible":
        if status != "infeasible":
            fail(errors, "feasible domain is empty; proposal.status must be infeasible, not a fabricated workable value")
        if recommendations:
            fail(errors, "no feasible solution exists; recommendations must be empty and conflicts explained")
        explanation = clean_text(proposal.get("conflict_explanation"))
        if not explanation:
            fail(errors, "infeasible proposal requires conflict_explanation")
        else:
            for entry in domains["parameters"]:
                if entry["conflict"] and entry["name"] not in explanation:
                    fail(errors, f"conflict_explanation must name conflicting parameter {entry['name']!r}")
        return errors, warnings, {"grid_size": 0, "feasible_values": {name: entry["feasible_values"] for name, entry in by_name.items()}}
    if status == "infeasible":
        fail(errors, "feasible domain is non-empty; infeasible status needs a documented constraint conflict, not a guess")
    if not recommendations:
        fail(errors, "at least one parameter recommendation required")
    for index, recommendation in enumerate(recommendations, 1):
        label = f"recommendations[{index}]"
        if not isinstance(recommendation, dict):
            fail(errors, f"{label}: not an object")
            continue
        name = clean_text(recommendation.get("param"))
        entry = by_name.get(name)
        if entry is None:
            fail(errors, f"{label}: unknown parameter {name!r}")
            continue
        value = recommendation.get("value")
        if not is_number(value):
            fail(errors, f"{label}: numeric value required")
            continue
        if clean_text(recommendation.get("unit")) != entry["unit"]:
            fail(errors, f"{label}: unit must be {entry['unit']!r} as declared in the case")
        if float(value) not in entry["feasible_values"]:
            held = (clean_text(recommendation.get("status")) == "needs_human_confirmation" and status == "needs_confirmation"
                    and any(item.get("blocking") and name in clean_text(item.get("description")) for item in confirmations if isinstance(item, dict)))
            if held:
                warnings.append(f"{label}: value {value} outside feasible domain {entry['feasible_values']}; held as needs_human_confirmation")
            else:
                fail(errors, f"{label}: value {value} outside feasible domain {entry['feasible_values']}; refuse or mark needs_human_confirmation with a blocking confirmation")
        check = recommendation.get("constraint_check")
        expected_low, expected_high = entry["effective_bounds"]
        if not isinstance(check, dict):
            fail(errors, f"{label}: constraint_check required")
        else:
            for field, expected in (("lower", expected_low), ("upper", expected_high)):
                declared = check.get(field)
                if expected is None:
                    if declared is not None:
                        fail(errors, f"{label}: constraint_check.{field} must be null (no bound)")
                elif not is_number(declared) or abs(declared - expected) > TOLERANCE:
                    fail(errors, f"{label}: constraint_check.{field} {declared} != recomputed bound {expected}")
            within = True if expected_low is None and expected_high is None else ((expected_low is None or value >= expected_low) and (expected_high is None or value <= expected_high))
            if check.get("within") is not within:
                fail(errors, f"{label}: constraint_check.within must be {within} for value {value}")
        basis = recommendation.get("basis") or {}
        if not quote_in_case(basis.get("quote"), case_texts):
            fail(errors, f"{label}: basis.quote must appear verbatim in the case inputs")
        link = recommendation.get("response_link")
        if not isinstance(link, dict) or clean_text(link.get("metric_id")) not in responses:
            fail(errors, f"{label}: response_link.metric_id must reference a declared response metric")
        else:
            if not clean_text(link.get("expected_effect")):
                fail(errors, f"{label}: response_link.expected_effect required")
            kind = link.get("kind")
            refs = link.get("history_refs") or []
            if not isinstance(refs, list) or not refs or any(clean_text(ref) not in history for ref in refs):
                fail(errors, f"{label}: response_link.history_refs must reference existing history runs")
            elif kind == "predicted":
                if not clean_text(link.get("uncertainty")):
                    fail(errors, f"{label}: predicted response must disclose uncertainty")
            elif kind == "measured":
                metric = clean_text(link.get("metric_id"))
                claimed = link.get("value")
                actual = [history[clean_text(ref)].get("responses", {}).get(metric) for ref in refs]
                if not is_number(claimed) or not any(is_number(a) and abs(a - claimed) <= TOLERANCE for a in actual):
                    fail(errors, f"{label}: measured value {claimed} not found in referenced history; do not fabricate experimental results")
            else:
                fail(errors, f"{label}: response_link.kind must be predicted or measured")
    strategy = proposal.get("search_strategy")
    if not isinstance(strategy, dict):
        fail(errors, "search_strategy required (method, initial points, rounds, stopping criterion)")
        strategy = {}
    if strategy.get("method") not in METHODS:
        fail(errors, "search_strategy.method must be grid/sequential/bayesian/staged")
    if not clean_text(strategy.get("stopping_criterion")):
        fail(errors, "search_strategy.stopping_criterion required; convergence must be checkable")
    rounds = strategy.get("rounds")
    per_round = strategy.get("points_per_round")
    if not isinstance(rounds, int) or isinstance(rounds, bool) or rounds < 1 or not isinstance(per_round, int) or isinstance(per_round, bool) or per_round < 1:
        fail(errors, "search_strategy.rounds and points_per_round must be positive integers")
    initial = strategy.get("initial_points")
    if not isinstance(initial, list) or not initial:
        fail(errors, "search_strategy.initial_points required")
    else:
        for p_index, point in enumerate(initial, 1):
            if not isinstance(point, dict) or not point:
                fail(errors, f"initial_points[{p_index}]: must be a non-empty parameter assignment")
                continue
            for name, value in point.items():
                entry = by_name.get(name)
                if entry is None or not is_number(value) or float(value) not in entry["feasible_values"]:
                    fail(errors, f"initial_points[{p_index}]: {name}={value} outside feasible domain")
    budget_plan = proposal.get("budget_plan")
    if not isinstance(budget_plan, dict):
        fail(errors, "budget_plan required (n_runs, per_run_cost, total_cost, total_hours)")
        budget_plan = {}
    n_runs = budget_plan.get("n_runs")
    computed = {"grid_size": domains["grid_size"], "feasible_values": {name: entry["feasible_values"] for name, entry in by_name.items()}}
    if not isinstance(n_runs, int) or isinstance(n_runs, bool) or n_runs < 1:
        fail(errors, "budget_plan.n_runs must be a positive integer")
    else:
        if isinstance(rounds, int) and isinstance(per_round, int) and not isinstance(rounds, bool) and not isinstance(per_round, bool) and n_runs != rounds * per_round:
            fail(errors, f"budget_plan.n_runs {n_runs} != rounds*points_per_round {rounds * per_round}")
        if strategy.get("method") == "grid" and n_runs != domains["grid_size"] and not clean_text(strategy.get("subset_reason")):
            fail(errors, f"grid search must cover grid_size {domains['grid_size']} or give subset_reason")
        rate = costs.get("machine_hour_rate")
        hours_per_run = costs.get("machine_hours_per_run")
        consumables = costs.get("consumables_per_run")
        if all(is_number(v) for v in (rate, hours_per_run, consumables)):
            per_run = hours_per_run * rate + consumables
            total = n_runs * per_run
            total_hours = n_runs * hours_per_run
            computed.update({"per_run_cost": per_run, "total_cost": total, "total_hours": total_hours})
            for field, expected in (("per_run_cost", per_run), ("total_cost", total), ("total_hours", total_hours)):
                declared = budget_plan.get(field)
                if not is_number(declared) or abs(declared - expected) > TOLERANCE:
                    fail(errors, f"budget_plan.{field} {declared} != recomputed {expected} from the case cost contract")
            over = []
            if is_number(costs.get("budget")) and total > costs["budget"] + TOLERANCE:
                over.append(("budget", f"total cost {total} exceeds budget {costs['budget']}"))
            if is_number(costs.get("max_runs")) and n_runs > costs["max_runs"]:
                over.append(("equipment", f"n_runs {n_runs} exceeds max_runs {costs['max_runs']}"))
            if is_number(costs.get("time_window_hours")) and total_hours > costs["time_window_hours"] + TOLERANCE:
                over.append(("schedule", f"total hours {total_hours} exceeds time window {costs['time_window_hours']}"))
            for topic, message in over:
                held = status == "needs_confirmation" and any(item.get("topic") == topic and item.get("blocking") for item in confirmations if isinstance(item, dict))
                if held:
                    warnings.append(f"{message}; held as blocking {topic} confirmation")
                else:
                    fail(errors, f"{message}; reduce scope or add a blocking {topic} confirmation with needs_confirmation status")
        else:
            fail(errors, "case costs contract incomplete (machine_hour_rate/machine_hours_per_run/consumables_per_run); cannot compute cost honestly")
    return errors, warnings, computed


def command_validate(args):
    case = read_json(args.case)
    proposal = read_json(args.proposal)
    errors, warnings, computed = validate_proposal(case, proposal)
    status = "invalid" if errors else (proposal.get("status") if isinstance(proposal, dict) else "invalid")
    audit = {"case_id": case_id_of(case), "status": status, "errors": errors, "warnings": warnings, "computed": computed}
    write_json(args.out, audit)
    print(json.dumps({"status": status, "error_count": len(errors), "errors": errors[:30], "warnings": warnings, "computed": computed, "audit": args.out}, ensure_ascii=False, indent=2))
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
        fail(errors, "audit still contains validation errors; fix the proposal, do not bypass the gate")
    proposal = result.get("proposal")
    proposal_errors, _warnings, computed = validate_proposal(case, proposal)
    errors.extend(f"result.proposal: {message}" for message in proposal_errors)
    if not proposal_errors:
        if clean_text(proposal.get("status")) != clean_text(audit.get("status")):
            fail(errors, "result.proposal.status differs from the validated audit status")
        if result.get("grid_size") != computed.get("grid_size"):
            fail(errors, f"result.grid_size does not match recomputed {computed.get('grid_size')}")
        if result.get("feasible_values") != computed.get("feasible_values"):
            fail(errors, "result.feasible_values do not match the recomputed feasible domains")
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
    parser = argparse.ArgumentParser(description="Constraint-aware experimental parameter advice gate")
    subparsers = parser.add_subparsers(dest="command", required=True)
    domains = subparsers.add_parser("domains")
    domains.add_argument("--case", required=True)
    domains.add_argument("--out", required=True)
    domains.set_defaults(func=command_domains)
    validate = subparsers.add_parser("validate")
    validate.add_argument("--case", required=True)
    validate.add_argument("--proposal", required=True)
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
