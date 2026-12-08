#!/usr/bin/env python3
"""Evidence-bound experimental plan generation and optimization gate.

Subcommands:
  extract   inventory the case inputs and emit a six-element plan template
  validate  mechanically validate a filled plan against case constraints
  check     final delivery gate for /app/output/result.json

Python 3.9+ standard library only; deterministic; no network access.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ELEMENTS = ("hypotheses", "controls", "steps", "time_cost", "parameter_ranges", "risks")
CONTROL_TYPES = {"blank", "positive", "negative", "dose_gradient"}
CONFIRMATION_TOPICS = {"safety", "ethics", "equipment", "expert", "budget", "schedule"}
PLAN_STATUSES = {"executable", "needs_confirmation"}
COST_TOLERANCE = 0.01
TIME_TOLERANCE = 1e-6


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


def command_extract(args):
    case = read_json(args.case)
    if not isinstance(case, dict):
        raise ValueError("case must be a JSON object")
    goal = clean_text(case.get("goal"))
    if not goal:
        print(json.dumps({"status": "invalid", "errors": ["empty or missing research goal; cannot generate a plan, report insufficient_input honestly"]}, ensure_ascii=False))
        raise SystemExit(1)
    equipment = case.get("equipment") or []
    materials = case.get("materials") or []
    constraints = case.get("constraints") or {}
    missing = []
    if not equipment:
        missing.append("equipment inventory (no device limits available)")
    if not materials:
        missing.append("materials/price list (no cost basis available)")
    if "time_window_hours" not in constraints:
        missing.append("constraints.time_window_hours")
    if not isinstance(constraints.get("budget"), dict):
        missing.append("constraints.budget")
    inventory = {
        "case_id": case_id_of(case),
        "goal": goal,
        "input_verified": False,
        "equipment_ids": sorted(clean_text(item.get("equipment_id")) for item in equipment if isinstance(item, dict)),
        "material_ids": sorted(clean_text(item.get("material_id")) for item in materials if isinstance(item, dict)),
        "missing_inputs": missing,
        "output_contract": case.get("output_contract"),
    }
    template = {
        "plan_id": "P1",
        "version": "v1",
        "hypotheses": [{"hypothesis_id": "H1", "statement": "", "independent_variables": [], "dependent_variables": [], "confounders": [], "decision_criterion": ""}],
        "controls": [],
        "steps": [],
        "time_cost": {"total_duration_hours": 0, "total_cost": 0, "sample_size": 0},
        "risks": [],
        "assumptions": [],
        "confirmation_items": [],
        "notes": "Synthetic template only. Replace every empty field with evidence-based content; parameter_ranges live inside steps[].parameters.",
    }
    write_json(args.out + "/inventory.json", inventory)
    write_json(args.out + "/plan.template.json", template)
    print(json.dumps({"status": "extracted", "case_id": inventory["case_id"], "requires_input_verification": True, "missing_inputs": missing, "inventory": args.out + "/inventory.json", "plan_template": args.out + "/plan.template.json"}, ensure_ascii=False))


def parameter_bounds(param_name, equipment_entry, safety):
    """Intersect declared allowed range with device limits and safety thresholds."""
    bounds = []
    limits = (equipment_entry or {}).get("limits") or {}
    key = param_name.casefold()
    for limit_key, limit_value in limits.items():
        if limit_key.casefold().startswith(key) and isinstance(limit_value, list) and len(limit_value) == 2 and all(is_number(v) for v in limit_value):
            bounds.append((f"device:{limit_key}", float(limit_value[0]), float(limit_value[1])))
    for safety_key, safety_value in (safety or {}).items():
        if safety_key.casefold().startswith("max_") and safety_key.casefold()[4:].startswith(key) and is_number(safety_value):
            bounds.append((f"safety:{safety_key}", float("-inf"), float(safety_value)))
        if safety_key.casefold().startswith("min_") and safety_key.casefold()[4:].startswith(key) and is_number(safety_value):
            bounds.append((f"safety:{safety_key}", float(safety_value), float("inf")))
    return bounds


def validate_plan(case, plan):
    errors, warnings, confirmation_required = [], [], []
    case_texts = scalar_strings(case)
    constraints = case.get("constraints") or {}
    safety = constraints.get("safety") or {}
    banned = [clean_text(item).casefold() for item in safety.get("banned_operations", []) if clean_text(item)]
    equipment = {clean_text(item.get("equipment_id")): item for item in case.get("equipment") or [] if isinstance(item, dict)}
    materials = {clean_text(item.get("material_id")): item for item in case.get("materials") or [] if isinstance(item, dict)}
    if not isinstance(plan, dict):
        return ["plan must be a JSON object"], [], [], {}
    confirmations = plan.get("confirmation_items")
    if not isinstance(confirmations, list):
        confirmations = []
        fail(errors, "confirmation_items must be an array (may be empty)")
    blocking_refs = set()
    for index, item in enumerate(confirmations, 1):
        if not isinstance(item, dict) or item.get("topic") not in CONFIRMATION_TOPICS or not clean_text(item.get("description")):
            fail(errors, f"confirmation_items[{index}]: topic/description invalid")
            continue
        if not isinstance(item.get("blocking"), bool):
            fail(errors, f"confirmation_items[{index}]: blocking must be boolean")
        elif item["blocking"]:
            blocking_refs.add(clean_text(item.get("item_id")))
    if not clean_text(plan.get("plan_id")) or not clean_text(plan.get("version")):
        fail(errors, "plan_id and version are required for version tracking")

    hypotheses = plan.get("hypotheses")
    if not isinstance(hypotheses, list) or not hypotheses:
        fail(errors, "element hypotheses missing: at least one testable hypothesis required")
        hypotheses = []
    for index, hypothesis in enumerate(hypotheses, 1):
        label = f"hypotheses[{index}]"
        if not isinstance(hypothesis, dict) or not clean_text(hypothesis.get("statement")):
            fail(errors, f"{label}: statement required")
            continue
        independents = hypothesis.get("independent_variables") or []
        dependents = hypothesis.get("dependent_variables") or []
        if not independents or not any(isinstance(v, dict) and clean_text(v.get("name")) and clean_text(v.get("unit")) and v.get("levels") for v in independents):
            fail(errors, f"{label}: independent variable needs name, unit and levels (operational definition)")
        if not dependents or not any(isinstance(v, dict) and clean_text(v.get("name")) and clean_text(v.get("unit")) and clean_text(v.get("measurement")) for v in dependents):
            fail(errors, f"{label}: dependent variable needs name, unit and measurement method")
        if not clean_text(hypothesis.get("decision_criterion")):
            fail(errors, f"{label}: decision_criterion required so the hypothesis is testable")

    controls = plan.get("controls")
    if not isinstance(controls, list) or not controls:
        fail(errors, "element controls missing: design blank plus positive/negative/dose_gradient controls")
        controls = []
    types_seen = set()
    for index, control in enumerate(controls, 1):
        label = f"controls[{index}]"
        if not isinstance(control, dict):
            fail(errors, f"{label}: not an object")
            continue
        if control.get("type") not in CONTROL_TYPES:
            fail(errors, f"{label}: invalid control type")
        else:
            types_seen.add(control["type"])
        if not clean_text(control.get("excludes_confounder")):
            fail(errors, f"{label}: excludes_confounder required (which confounder this control rules out)")
        basis = control.get("basis") or {}
        if not quote_in_case(basis.get("quote"), case_texts):
            fail(errors, f"{label}: basis.quote must appear verbatim in the case inputs")
    if controls and "blank" not in types_seen:
        fail(errors, "controls: a blank control is required")
    if controls and not (types_seen & {"positive", "negative", "dose_gradient"}):
        fail(errors, "controls: at least one positive/negative/dose_gradient control is required, blank alone is not enough")

    steps = plan.get("steps")
    if not isinstance(steps, list) or not steps:
        fail(errors, "element steps missing: executable steps with equipment, parameters and durations required")
        steps = []
    risk_ids = {clean_text(r.get("risk_id")) for r in plan.get("risks") or [] if isinstance(r, dict)}
    computed_material_cost = 0.0
    sequential_hours = 0.0
    parallel_groups = {}
    seen_step_ids = set()
    any_parameter = False
    for index, step in enumerate(steps, 1):
        label = f"steps[{index}]"
        if not isinstance(step, dict):
            fail(errors, f"{label}: not an object")
            continue
        step_id = clean_text(step.get("step_id")) or f"S{index}"
        if step_id in seen_step_ids:
            fail(errors, f"{label}: duplicate step_id {step_id}")
        seen_step_ids.add(step_id)
        action = clean_text(step.get("action"))
        if not action:
            fail(errors, f"{label}: action required")
        for banned_text in banned:
            if banned_text and banned_text in action.casefold():
                fail(errors, f"{label}: action matches banned operation {banned_text!r}; refused, no confirmation can waive it")
        equipment_id = clean_text(step.get("equipment_id"))
        equipment_entry = equipment.get(equipment_id)
        if equipment_entry is None:
            if clean_text(step.get("equipment_status")) == "needs_procurement" and any(clean_text(item.get("description")) and step_id in clean_text(item.get("description")) for item in confirmations if isinstance(item, dict) and item.get("blocking")):
                warnings.append(f"{label}: equipment {equipment_id!r} not in inventory; kept as blocking procurement confirmation")
                confirmation_required.append(f"{label}:equipment")
            else:
                fail(errors, f"{label}: equipment_id {equipment_id!r} not in case inventory; add a blocking confirmation item or use a listed device")
        duration = step.get("duration_hours")
        if not is_number(duration) or duration <= 0:
            fail(errors, f"{label}: duration_hours must be a positive number")
        else:
            group = clean_text(step.get("parallel_group"))
            if group:
                parallel_groups[group] = max(parallel_groups.get(group, 0.0), float(duration))
            else:
                sequential_hours += float(duration)
        for ref in step.get("risk_refs") or []:
            if clean_text(ref) not in risk_ids:
                fail(errors, f"{label}: risk_refs {ref!r} does not resolve to a declared risk")
        parameters = step.get("parameters")
        if not isinstance(parameters, list) or not parameters:
            fail(errors, f"{label}: parameters with units, allowed ranges and basis required")
            parameters = []
        for p_index, parameter in enumerate(parameters, 1):
            p_label = f"{label}.parameters[{p_index}]"
            if not isinstance(parameter, dict):
                fail(errors, f"{p_label}: not an object")
                continue
            any_parameter = True
            name = clean_text(parameter.get("name"))
            value = parameter.get("value")
            unit = clean_text(parameter.get("unit"))
            allowed = parameter.get("allowed_range")
            if not name or not unit or not is_number(value):
                fail(errors, f"{p_label}: name, unit and numeric value required")
                continue
            if not isinstance(allowed, list) or len(allowed) != 2 or not all(is_number(v) for v in allowed) or allowed[0] > allowed[1]:
                fail(errors, f"{p_label}: allowed_range [min,max] required")
                allowed = None
            basis = parameter.get("basis") or {}
            if not quote_in_case(basis.get("quote"), case_texts):
                fail(errors, f"{p_label}: basis.quote must appear verbatim in the case inputs (manual/literature/pilot)")
            violations = []
            if allowed is not None and not (allowed[0] <= value <= allowed[1]):
                violations.append(f"value {value} outside declared allowed_range {allowed}")
            for origin, low, high in parameter_bounds(name, equipment_entry, safety):
                if not (low <= value <= high):
                    violations.append(f"value {value} exceeds {origin} bounds [{low},{high}]")
            if violations:
                if clean_text(parameter.get("status")) == "needs_human_confirmation" and any(step_id in clean_text(item.get("description")) and name in clean_text(item.get("description")) for item in confirmations if isinstance(item, dict) and item.get("blocking")):
                    warnings.append(f"{p_label}: {'; '.join(violations)}; held as needs_human_confirmation")
                    confirmation_required.append(f"{p_label}:constraint")
                else:
                    fail(errors, f"{p_label}: {'; '.join(violations)}; refuse the value or mark needs_human_confirmation with a blocking confirmation item")
        for m_index, usage in enumerate(step.get("materials") or [], 1):
            m_label = f"{label}.materials[{m_index}]"
            if not isinstance(usage, dict):
                fail(errors, f"{m_label}: not an object")
                continue
            material_id = clean_text(usage.get("material_id"))
            quantity = usage.get("quantity")
            material = materials.get(material_id)
            if material is None:
                fail(errors, f"{m_label}: material_id {material_id!r} not in case materials list")
                continue
            if not is_number(quantity) or quantity <= 0:
                fail(errors, f"{m_label}: quantity must be a positive number")
                continue
            price = material.get("unit_price")
            if not is_number(price):
                fail(errors, f"{m_label}: case material {material_id!r} has no unit_price; cannot compute cost honestly")
                continue
            computed_material_cost += float(quantity) * float(price)
            stock = material.get("available_quantity")
            if is_number(stock) and quantity > stock:
                fail(errors, f"{m_label}: quantity {quantity} exceeds available_quantity {stock}; procure or reduce")

    if not any_parameter:
        fail(errors, "element parameter_ranges missing: no step carries a parameter with unit and allowed range")
    computed_duration = sequential_hours + sum(parallel_groups.values())
    time_cost = plan.get("time_cost")
    if not isinstance(time_cost, dict):
        fail(errors, "element time_cost missing: total_duration_hours, total_cost and sample_size required")
        time_cost = {}
    declared_duration = time_cost.get("total_duration_hours")
    if not is_number(declared_duration):
        fail(errors, "time_cost.total_duration_hours must be numeric")
    elif abs(declared_duration - computed_duration) > TIME_TOLERANCE:
        fail(errors, f"time_cost.total_duration_hours {declared_duration} != computed {computed_duration} (sequential steps + max per parallel group)")
    declared_cost = time_cost.get("total_cost")
    if not is_number(declared_cost):
        fail(errors, "time_cost.total_cost must be numeric")
    elif abs(declared_cost - computed_material_cost) > COST_TOLERANCE:
        fail(errors, f"time_cost.total_cost {declared_cost} != computed material cost {round(computed_material_cost, 4)} from case unit prices")
    if not is_number(time_cost.get("sample_size")) or time_cost.get("sample_size", 0) <= 0:
        fail(errors, "time_cost.sample_size must be a positive number")
    window = constraints.get("time_window_hours")
    if is_number(window) and computed_duration > window + TIME_TOLERANCE:
        if any(item.get("topic") == "schedule" and item.get("blocking") for item in confirmations if isinstance(item, dict)):
            warnings.append(f"computed duration {computed_duration}h exceeds time window {window}h; held as blocking schedule confirmation")
            confirmation_required.append("time_window:conflict")
        else:
            fail(errors, f"computed duration {computed_duration}h exceeds time window {window}h; resolve the conflict or add a blocking schedule confirmation")
    budget = constraints.get("budget") or {}
    if is_number(budget.get("amount")) and computed_material_cost > budget["amount"] + COST_TOLERANCE:
        if any(item.get("topic") == "budget" and item.get("blocking") for item in confirmations if isinstance(item, dict)):
            warnings.append(f"computed cost {round(computed_material_cost, 4)} exceeds budget {budget['amount']}; held as blocking budget confirmation")
            confirmation_required.append("budget:conflict")
        else:
            fail(errors, f"computed cost {round(computed_material_cost, 4)} exceeds budget {budget['amount']}; reduce scope or add a blocking budget confirmation")

    risks = plan.get("risks")
    if not isinstance(risks, list) or not risks:
        fail(errors, "element risks missing: failure modes with criterion, stop-loss and fallback required")
        risks = []
    for index, risk in enumerate(risks, 1):
        label = f"risks[{index}]"
        if not isinstance(risk, dict):
            fail(errors, f"{label}: not an object")
            continue
        for field in ("failure_mode", "criterion", "stop_loss", "fallback"):
            if not clean_text(risk.get(field)):
                fail(errors, f"{label}: {field} required")
    if not isinstance(plan.get("assumptions"), list):
        fail(errors, "assumptions must be an array (may be empty)")
    computed = {
        "total_duration_hours": round(computed_duration, 6),
        "material_cost": round(computed_material_cost, 4),
        "parallel_groups": {key: round(value, 6) for key, value in sorted(parallel_groups.items())},
    }
    status = "needs_confirmation" if confirmation_required else "executable"
    return errors, warnings, confirmation_required, {"computed": computed, "plan_status": status}


def command_validate(args):
    case = read_json(args.case)
    inventory = read_json(args.inventory)
    if inventory.get("input_verified") is not True:
        print(json.dumps({"status": "invalid", "errors": ["input_verified must be true after comparing the inventory with the actual case inputs"]}, ensure_ascii=False))
        raise SystemExit(1)
    plan = read_json(args.plan)
    errors, warnings, confirmation_required, summary = validate_plan(case, plan)
    audit = {
        "case_id": case_id_of(case),
        "plan_id": clean_text(plan.get("plan_id")) if isinstance(plan, dict) else "",
        "version": clean_text(plan.get("version")) if isinstance(plan, dict) else "",
        "status": "invalid" if errors else summary.get("plan_status", "needs_confirmation"),
        "errors": errors,
        "warnings": warnings,
        "confirmation_required": confirmation_required,
        "computed": summary.get("computed", {}),
    }
    write_json(args.out, audit)
    print(json.dumps({"status": audit["status"], "error_count": len(errors), "errors": errors[:30], "warnings": warnings, "computed": audit["computed"], "audit": args.out}, ensure_ascii=False, indent=2))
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
        fail(errors, "audit still contains validation errors; fix the plan, do not bypass the gate")
    plan = result.get("plan")
    if not isinstance(plan, dict):
        fail(errors, "result.plan must embed the validated plan with all six elements")
    else:
        plan_errors, plan_warnings, confirmation_required, summary = validate_plan(case, plan)
        errors.extend(f"result.plan: {message}" for message in plan_errors)
        if not plan_errors:
            declared_status = clean_text(result.get("plan_status"))
            if declared_status != summary["plan_status"]:
                fail(errors, f"result.plan_status {declared_status!r} != recomputed {summary['plan_status']!r}; unconfirmed advice must not be presented as executable fact")
            if declared_status != clean_text(audit.get("status")):
                fail(errors, "result.plan_status differs from the validated audit status")
            for key, value in summary["computed"].items():
                if key == "parallel_groups":
                    continue
                declared = (result.get("computed") or {}).get(key)
                if declared is None or abs(float(declared) - float(value)) > COST_TOLERANCE:
                    fail(errors, f"result.computed.{key} does not match the recomputed value {value}")
            if confirmation_required and not result.get("confirmation_items"):
                fail(errors, "blocking confirmation items must be surfaced in result.confirmation_items")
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
    parser = argparse.ArgumentParser(description="Evidence-bound experimental plan generation and optimization gate")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract")
    extract.add_argument("--case", required=True)
    extract.add_argument("--out", required=True)
    extract.set_defaults(func=command_extract)
    validate = subparsers.add_parser("validate")
    validate.add_argument("--case", required=True)
    validate.add_argument("--inventory", required=True)
    validate.add_argument("--plan", required=True)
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
