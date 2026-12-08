#!/usr/bin/env python3
"""Versioned experimental-plan feasibility review gate.

Subcommands:
  extract   inventory plan versions, resources and emit a seven-category review template
  validate  mechanically validate review items, resource claims, time arithmetic and conclusions
  check     final delivery gate for /app/output/result.json

Python 3.9+ standard library only; deterministic; no network access.
"""
import argparse
import json
import re
import sys
from pathlib import Path

CATEGORIES = ("hypotheses_variables", "controls", "equipment_materials", "time_cost", "parameter_ranges", "risk_anomaly", "ethics_safety")
VERDICTS = {"pass", "conditional", "fail", "missing_info", "not_applicable"}
RESOURCE_STATUSES = {"available", "outsource", "procure", "unavailable"}
CONCLUSIONS = {"feasible", "conditional", "infeasible"}
TIME_COMPONENTS = ("equipment_days", "labor_days", "waiting_days", "detection_days")
TOLERANCE = 1e-6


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


def quote_in(quote, texts):
    return isinstance(quote, str) and bool(quote.strip()) and any(quote in text for text in texts)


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


def plan_versions(case):
    versions = {}
    for plan in case.get("plans") or []:
        if not isinstance(plan, dict):
            continue
        for version in plan.get("versions") or []:
            if isinstance(version, dict):
                versions[(clean_text(plan.get("plan_id")), clean_text(version.get("version")))] = version
    return versions


def command_extract(args):
    case = read_json(args.case)
    if not isinstance(case, dict):
        raise ValueError("case must be a JSON object")
    versions = plan_versions(case)
    if not versions:
        print(json.dumps({"status": "invalid", "errors": ["no plan versions found; nothing to review, report insufficient_input honestly"]}, ensure_ascii=False))
        raise SystemExit(1)
    resources = case.get("resources") or {}
    missing = []
    if not resources.get("equipment"):
        missing.append("resources.equipment inventory")
    if not resources.get("materials"):
        missing.append("resources.materials/lead-time list")
    if not isinstance(resources.get("ethics"), dict):
        missing.append("resources.ethics approval status")
    if not is_number(resources.get("window_end_day")):
        missing.append("resources.window_end_day")
    inventory = {
        "case_id": case_id_of(case),
        "input_verified": False,
        "plan_versions": [{"plan_id": key[0], "version": key[1],
                           "empty_sections": sorted(name for name in CATEGORIES if not clean_text((version.get("sections") or {}).get(name)))}
                          for key, version in sorted(versions.items())],
        "missing_inputs": missing,
        "output_contract": case.get("output_contract"),
    }
    template = {"reviews": []}
    for key, _version in sorted(versions.items()):
        template["reviews"].append({
            "plan_id": key[0], "version": key[1],
            "items": [{"item_id": f"{key[0]}-{key[1]}-{name}", "category": name, "verdict": "missing_info",
                       "locator": {"section": name, "quote": ""}, "evidence": [], "basis": "",
                       "conditions": [], "required_action": "", "missing_fields": [], "reason": ""} for name in CATEGORIES],
            "resource_claims": [], "time_estimate": {}, "conclusion": "conditional", "conclusion_reason": "",
        })
    write_json(args.out + "/inventory.json", inventory)
    write_json(args.out + "/review.template.json", template)
    print(json.dumps({"status": "extracted", "case_id": inventory["case_id"], "requires_input_verification": True,
                      "plan_version_count": len(versions), "missing_inputs": missing,
                      "inventory": args.out + "/inventory.json", "review_template": args.out + "/review.template.json"}, ensure_ascii=False))


def parameter_bounds(name, resources):
    bounds = []
    key = name.casefold()
    for device in resources.get("equipment") or []:
        for limit_key, limit_value in ((device or {}).get("limits") or {}).items():
            if limit_key.casefold().startswith(key) and isinstance(limit_value, list) and len(limit_value) == 2 and all(is_number(v) for v in limit_value):
                bounds.append((f"device {clean_text(device.get('equipment_id'))}:{limit_key}", float(limit_value[0]), float(limit_value[1])))
    for safety_key, safety_value in (resources.get("safety") or {}).items():
        if safety_key.casefold().startswith("max_") and safety_key.casefold()[4:].startswith(key) and is_number(safety_value):
            bounds.append((f"safety:{safety_key}", float("-inf"), float(safety_value)))
    return bounds


def validate_reviews(case, reviews):
    errors, warnings = [], []
    case_texts = scalar_strings(case)
    resources = case.get("resources") or {}
    versions = plan_versions(case)
    devices = {clean_text(item.get("equipment_id")): item for item in resources.get("equipment") or [] if isinstance(item, dict)}
    materials = {clean_text(item.get("material_id")): item for item in resources.get("materials") or [] if isinstance(item, dict)}
    ethics = resources.get("ethics") or {}
    window_end = resources.get("window_end_day")
    if not isinstance(reviews, list):
        return ["reviews must be a JSON array"], []
    seen = set()
    computed = {}
    for position, review in enumerate(reviews, 1):
        if not isinstance(review, dict):
            fail(errors, f"reviews[{position}]: not an object")
            continue
        key = (clean_text(review.get("plan_id")), clean_text(review.get("version")))
        label = f"{key[0]}@{key[1]}"
        if key not in versions:
            fail(errors, f"{label}: unknown plan version")
            continue
        if key in seen:
            fail(errors, f"{label}: duplicate review")
            continue
        seen.add(key)
        version = versions[key]
        sections = version.get("sections") or {}
        section_texts = [clean_text(value) for value in sections.values() if clean_text(value)]
        requirements = version.get("requirements") or {}
        items = review.get("items")
        if not isinstance(items, list) or not items:
            fail(errors, f"{label}: items array required")
            items = []
        covered = set()
        verdict_by_category = {name: [] for name in CATEGORIES}
        any_fail = False
        any_soft = False
        for index, item in enumerate(items, 1):
            i_label = f"{label}.items[{index}]"
            if not isinstance(item, dict):
                fail(errors, f"{i_label}: not an object")
                continue
            category = item.get("category")
            if category not in CATEGORIES:
                fail(errors, f"{i_label}: invalid category")
                continue
            covered.add(category)
            verdict = item.get("verdict")
            if verdict not in VERDICTS:
                fail(errors, f"{i_label}: invalid verdict")
                continue
            verdict_by_category[category].append(verdict)
            if verdict == "fail":
                any_fail = True
            if verdict in {"conditional", "missing_info"}:
                any_soft = True
            if not clean_text(item.get("basis")):
                fail(errors, f"{i_label}: basis required (SOP/manual/ethics rule/inventory row the judgment rests on)")
            locator = item.get("locator") or {}
            if verdict in {"pass", "conditional", "fail"}:
                if not quote_in(locator.get("quote"), section_texts):
                    fail(errors, f"{i_label}: locator.quote must appear verbatim in this plan version's sections")
                evidence = item.get("evidence")
                if not isinstance(evidence, list) or not evidence or not all(isinstance(e, dict) and quote_in(e.get("quote"), case_texts) for e in evidence):
                    fail(errors, f"{i_label}: at least one verbatim evidence quote from the case inputs required")
            if verdict == "missing_info":
                if not item.get("missing_fields"):
                    fail(errors, f"{i_label}: missing_info must name the missing fields; 'not stated' is not 'satisfied'")
            if verdict == "not_applicable" and not clean_text(item.get("reason")):
                fail(errors, f"{i_label}: not_applicable requires a reason")
            if verdict == "conditional":
                conditions = item.get("conditions")
                if not isinstance(conditions, list) or not conditions or not all(clean_text(c) for c in conditions):
                    fail(errors, f"{i_label}: conditional verdict requires concrete conditions")
            if verdict == "pass" and not clean_text(sections.get(category)):
                fail(errors, f"{i_label}: section {category!r} is empty in the plan; absence of text cannot be judged pass")
        for name in CATEGORIES:
            if name not in covered:
                fail(errors, f"{label}: category {name} has no review item")

        claims = review.get("resource_claims")
        if not isinstance(claims, list):
            fail(errors, f"{label}: resource_claims must be an array")
            claims = []
        time_estimate = review.get("time_estimate") or {}
        start_day = time_estimate.get("start_day")
        declared_start = (requirements.get("start_day"))
        if is_number(declared_start):
            if start_day != declared_start:
                fail(errors, f"{label}: time_estimate.start_day {start_day} != plan requirement {declared_start}")
        arrivals = {}
        for index, claim in enumerate(claims, 1):
            c_label = f"{label}.resource_claims[{index}]"
            if not isinstance(claim, dict) or claim.get("claimed_status") not in RESOURCE_STATUSES:
                fail(errors, f"{c_label}: invalid claim or claimed_status")
                continue
            kind = claim.get("kind")
            identifier = clean_text(claim.get("id"))
            status = claim["claimed_status"]
            if status in {"outsource", "procure", "unavailable"} and not clean_text(claim.get("required_action")):
                fail(errors, f"{c_label}: {status} requires a required_action")
            if status == "unavailable":
                any_fail = True
            if kind == "equipment":
                device = devices.get(identifier)
                if status == "available":
                    if device is None:
                        fail(errors, f"{c_label}: equipment {identifier!r} not in resource inventory; cannot claim available")
                    elif is_number(device.get("available_from_day")) and is_number(start_day) and device["available_from_day"] > start_day:
                        fail(errors, f"{c_label}: equipment {identifier!r} available from day {device['available_from_day']} after start day {start_day}; cannot claim available")
            elif kind == "material":
                material = materials.get(identifier)
                quantity = claim.get("quantity")
                need_by = claim.get("need_by_day")
                if material is None:
                    if status in {"available", "procure"}:
                        fail(errors, f"{c_label}: material {identifier!r} not in resource list; no stock or lead-time basis")
                else:
                    if status == "available" and is_number(quantity) and is_number(material.get("stock")) and quantity > material["stock"]:
                        fail(errors, f"{c_label}: quantity {quantity} exceeds stock {material['stock']}; cannot claim available")
                    if status == "procure":
                        if not is_number(material.get("lead_time_days")):
                            fail(errors, f"{c_label}: material {identifier!r} has no lead_time_days; procure claim has no basis")
                        elif is_number(need_by):
                            order_day = material.get("order_day", 0)
                            arrival = order_day + material["lead_time_days"]
                            arrivals[identifier] = arrival
                            if arrival > need_by:
                                fail(errors, f"{c_label}: arrival day {arrival} (order {order_day} + lead {material['lead_time_days']}) misses need_by_day {need_by}; downgrade the claim and add an action")
            else:
                fail(errors, f"{c_label}: kind must be equipment or material")

        components = version.get("time_components")
        total = None
        if isinstance(components, dict):
            for component in TIME_COMPONENTS:
                if time_estimate.get(component) != components.get(component):
                    fail(errors, f"{label}: time_estimate.{component} != plan time_components; estimation must trace to the plan")
        else:
            if not quote_in(time_estimate.get("estimation_basis"), case_texts):
                fail(errors, f"{label}: plan has no time_components; time_estimate needs a verbatim estimation_basis")
            if "pass" in verdict_by_category["time_cost"]:
                fail(errors, f"{label}: time_cost cannot be pass without plan time components; use conditional/missing_info")
        if all(is_number(time_estimate.get(component)) for component in TIME_COMPONENTS):
            total = max(time_estimate["equipment_days"], time_estimate["labor_days"]) + time_estimate["waiting_days"] + time_estimate["detection_days"]
            declared_total = time_estimate.get("total_days")
            if not is_number(declared_total) or abs(declared_total - total) > TOLERANCE:
                fail(errors, f"{label}: total_days {declared_total} != recomputed {total} (max(equipment,labor)+waiting+detection)")
        else:
            fail(errors, f"{label}: time_estimate must give numeric {', '.join(TIME_COMPONENTS)}")
        finish_day = None
        if is_number(start_day) and is_number(total):
            finish_day = start_day + total
            if is_number(window_end) and finish_day > window_end + TOLERANCE:
                if "fail" not in verdict_by_category["time_cost"] and "conditional" not in verdict_by_category["time_cost"]:
                    fail(errors, f"{label}: finish day {finish_day} exceeds window end {window_end}; time_cost needs a conditional/fail item")
        involves = clean_text((requirements.get("samples") or {}).get("involves"))
        if involves in {"animal", "human"}:
            approval = clean_text(ethics.get(involves))
            if approval != "approved":
                if "pass" in verdict_by_category["ethics_safety"]:
                    fail(errors, f"{label}: {involves} work with ethics status {approval!r} cannot be judged pass")
                any_soft = True
        for index, parameter in enumerate(requirements.get("parameters") or [], 1):
            if not isinstance(parameter, dict):
                continue
            name = clean_text(parameter.get("name"))
            value = parameter.get("value")
            if not name or not is_number(value):
                continue
            bounds = parameter_bounds(name, resources)
            if not bounds:
                if "pass" in verdict_by_category["parameter_ranges"]:
                    fail(errors, f"{label}: parameter {name!r} has no device/safety bound in resources; parameter_ranges cannot be pass")
            else:
                violations = [origin for origin, low, high in bounds if not (low <= value <= high)]
                if violations and "fail" not in verdict_by_category["parameter_ranges"] and "conditional" not in verdict_by_category["parameter_ranges"]:
                    fail(errors, f"{label}: parameter {name!r} value {value} exceeds {', '.join(violations)}; parameter_ranges needs a conditional/fail item")
        derived = "infeasible" if any_fail else "conditional" if any_soft else "feasible"
        if is_number(finish_day) and is_number(window_end) and finish_day > window_end + TOLERANCE and derived == "feasible":
            derived = "conditional"
        declared_conclusion = review.get("conclusion")
        if declared_conclusion not in CONCLUSIONS:
            fail(errors, f"{label}: invalid conclusion")
        elif declared_conclusion != derived:
            fail(errors, f"{label}: conclusion {declared_conclusion!r} != derived {derived!r} from item verdicts and resource claims")
        if not clean_text(review.get("conclusion_reason")):
            fail(errors, f"{label}: conclusion_reason required")
        computed[f"{key[0]}@{key[1]}"] = {"derived_conclusion": derived, "total_days": total, "finish_day": finish_day, "material_arrivals": arrivals}
    missing = sorted(set(versions) - seen)
    for key in missing:
        fail(errors, f"missing review for plan version {key[0]}@{key[1]}")
    return errors, computed


def command_validate(args):
    case = read_json(args.case)
    inventory = read_json(args.inventory)
    if inventory.get("input_verified") is not True:
        print(json.dumps({"status": "invalid", "errors": ["input_verified must be true after comparing the inventory with the actual case inputs"]}, ensure_ascii=False))
        raise SystemExit(1)
    review_file = read_json(args.review)
    reviews = review_file.get("reviews") if isinstance(review_file, dict) else review_file
    errors, computed = validate_reviews(case, reviews)
    audit = {"case_id": case_id_of(case), "status": "invalid" if errors else "ok", "errors": errors, "computed": computed}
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
        fail(errors, "audit still contains validation errors; fix the review, do not bypass the gate")
    reviews = result.get("reviews")
    review_errors, computed = validate_reviews(case, reviews)
    errors.extend(f"result.reviews: {message}" for message in review_errors)
    if not review_errors and isinstance(reviews, list):
        for review in reviews:
            if not isinstance(review, dict):
                continue
            key = f"{clean_text(review.get('plan_id'))}@{clean_text(review.get('version'))}"
            expected = computed.get(key, {})
            declared = (result.get("computed") or {}).get(key, {})
            for field in ("derived_conclusion", "finish_day"):
                if expected.get(field) is not None and declared.get(field) != expected.get(field):
                    fail(errors, f"result.computed.{key}.{field} does not match the recomputed value {expected.get(field)!r}")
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
    parser = argparse.ArgumentParser(description="Versioned experimental-plan feasibility review gate")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract")
    extract.add_argument("--case", required=True)
    extract.add_argument("--out", required=True)
    extract.set_defaults(func=command_extract)
    validate = subparsers.add_parser("validate")
    validate.add_argument("--case", required=True)
    validate.add_argument("--inventory", required=True)
    validate.add_argument("--review", required=True)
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
