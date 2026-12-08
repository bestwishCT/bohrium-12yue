#!/usr/bin/env python3
"""Patent and technical literature search: number normalization, family grouping,
legal-status verification with staleness, authorization tiers and evidence anchors.

Python 3.9+ standard library only. Subcommands: extract -> analyze -> check.
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

TIERS = {"green", "yellow", "red"}
FAMILY_BASES = {"shared_priority", "declared_equivalent", "manual"}
FAMILY_SCOPES = {"simple", "extended"}
LEGAL_STATUSES = {"granted", "pending", "withdrawn", "rejected", "expired", "unknown"}
STRENGTHS = {"official_record", "secondary_aggregator", "unverified"}
COUNTRY_DIGITS = {"US": (7, 11), "EP": (7, 8), "WO": (8, 10), "CN": (9, 12), "JP": (6, 10), "KR": (7, 10), "DE": (9, 11), "GB": (7, 8), "FR": (7, 8)}
KIND_ROLES = {"A": "publication", "B": "grant", "U": "utility_model"}
STALE_DAYS = 30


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
    if value is None:
        return ""
    if isinstance(value, str):
        return re.sub(r"\s+", " ", value).strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return ""


def parse_date(value, label):
    text = clean_text(value)
    if not text:
        return None
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", text):
        raise ValueError(f"{label}: date must be YYYY-MM-DD, got {value!r}")
    return date.fromisoformat(text)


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


def iter_nodes(value, path="$"):
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from iter_nodes(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from iter_nodes(child, f"{path}[{index}]")


def resolve_path(case, path):
    if not isinstance(path, str) or not path.startswith("$"):
        raise ValueError("path must be a JSON path starting with $")
    current = case
    for match in re.finditer(r"\.([^.[\]]+)|\[(\d+)\]", path):
        key, index = match.groups()
        if key is not None:
            if not isinstance(current, dict) or key not in current:
                raise ValueError(f"path does not exist: {path}")
            current = current[key]
        else:
            if not isinstance(current, list) or int(index) >= len(current):
                raise ValueError(f"path does not exist: {path}")
            current = current[int(index)]
    return current


def locate_list(case, leaf_names, explicit, marker):
    if explicit:
        value = resolve_path(case, explicit)
        if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
            raise ValueError(f"{explicit} must identify an array of objects")
        return explicit, value
    choices = []
    for path, value in iter_nodes(case):
        if isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
            if path.rsplit(".", 1)[-1] in leaf_names and all(marker(item) for item in value):
                choices.append((len(value), len(path), path, value))
    if not choices:
        for path, value in iter_nodes(case):
            if isinstance(value, list) and not value and path.rsplit(".", 1)[-1] in leaf_names:
                return path, value
        raise ValueError(f"Cannot locate {sorted(leaf_names)}; rerun with the explicit JSON path option")
    _, _, path, value = max(choices, key=lambda item: (item[0], -item[1]))
    return path, value


def normalize_number(value, declared_type=""):
    """Normalize a patent number; return parsed fields plus validation issues."""
    text = clean_text(value).upper()
    issues = []
    result = {"input": clean_text(value), "country": "", "number": "", "kind": "", "role": declared_type or "unknown", "normalized": "", "valid": False, "issues": issues}
    if not text:
        issues.append("empty number")
        return result
    compact = re.sub(r"[\s,.\-]", "", text)
    wo_match = re.match(r"^WO(\d{4})/(\d{6})$", compact)
    app_match = re.match(r"^([A-Z]{2})(\d{1,4})/(\d{4,8})$", compact)
    pub_match = re.match(r"^([A-Z]{2})(\d+)([A-Z]\d?)?$", compact)
    if wo_match:
        country, digits, kind = "WO", wo_match.group(1) + wo_match.group(2), ""
        role = "publication"
        normalized = f"WO{digits}"
    elif app_match and (declared_type in {"application", "priority"} or app_match.group(1) != "WO"):
        country = app_match.group(1)
        digits = app_match.group(2) + "/" + app_match.group(3)
        kind = ""
        role = declared_type if declared_type in {"application", "priority"} else "application"
        normalized = f"{country}{digits}"
    elif pub_match:
        country, digits, kind = pub_match.group(1), pub_match.group(2), pub_match.group(3) or ""
        role = KIND_ROLES.get(kind[:1], "unknown") if kind else "unknown"
        normalized = f"{country}{digits}{kind}"
        if declared_type in {"application", "priority"}:
            issues.append(f"declared {declared_type} but the number has publication/grant shape")
        if declared_type in {"publication", "grant"} and kind and KIND_ROLES.get(kind[:1]) != declared_type:
            issues.append(f"declared {declared_type} contradicts kind code {kind}")
    else:
        issues.append("number does not match any recognized publication/application pattern")
        return result
    if country not in COUNTRY_DIGITS:
        issues.append(f"country {country} is outside the verified format table; treat as unverified")
    elif "/" not in digits:
        low, high = COUNTRY_DIGITS[country]
        if not low <= len(digits) <= high:
            issues.append(f"{country} number length {len(digits)} outside verified range {low}-{high}")
    if role == "unknown":
        issues.append("role unknown: no kind code and no declared number_type")
    result.update({"country": country, "number": digits, "kind": kind, "role": role, "normalized": normalized, "valid": not issues})
    return result


def normalize_classification(value):
    text = re.sub(r"\s+", "", clean_text(value).upper())
    match = re.match(r"^([A-H]\d{2}[A-Z])(\d{1,4})/(\d{2,6})$", text)
    if match:
        return {"input": clean_text(value), "normalized": f"{match.group(1)} {match.group(2)}/{match.group(3)}", "valid": True}
    return {"input": clean_text(value), "normalized": text, "valid": False}


def command_extract(args):
    case = read_json(args.case)
    if not isinstance(case, dict):
        raise ValueError("case must be a JSON object")
    as_of = parse_date(case.get("as_of"), "as_of")
    if as_of is None:
        raise ValueError("case.as_of (YYYY-MM-DD) is required to compute status staleness")
    sources_path, raw_sources = locate_list(case, {"sources", "databases"}, args.sources_path, lambda item: "name" in item and "tier" in item)
    sources = []
    source_names = set()
    for index, raw in enumerate(raw_sources):
        name = clean_text(raw.get("name"))
        tier = clean_text(raw.get("tier")).casefold()
        if not name or name in source_names:
            raise ValueError(f"source #{index + 1}: missing or duplicate name")
        if tier not in TIERS:
            raise ValueError(f"source {name}: tier must be green/yellow/red")
        source_names.add(name)
        query_date = parse_date(raw.get("query_date"), f"source {name}.query_date") if raw.get("query_date") else None
        if query_date and query_date > as_of:
            raise ValueError(f"source {name}: query_date is after as_of")
        sources.append({"name": name, "tier": tier, "license_note": clean_text(raw.get("license_note")), "query_date": query_date.isoformat() if query_date else "", "version": clean_text(raw.get("version")), "source_path": f"{sources_path}[{index}]"})
    tier_by_name = {item["name"]: item["tier"] for item in sources}
    patents_path, raw_patents = locate_list(case, {"patent_records", "patents"}, args.patents_path, lambda item: "number" in item or "publication_number" in item)
    patents = []
    for index, raw in enumerate(raw_patents):
        source = clean_text(raw.get("source"))
        if source not in tier_by_name:
            raise ValueError(f"patent #{index + 1}: source {source!r} is not a declared authorized source")
        number_raw = raw.get("number") or raw.get("publication_number") or ""
        declared = clean_text(raw.get("number_type"))
        if declared and declared not in {"publication", "application", "grant", "priority", "utility_model"}:
            raise ValueError(f"patent #{index + 1}: invalid number_type {declared!r}")
        number = normalize_number(number_raw, declared)
        priorities = [normalize_number(value, "priority") for value in raw.get("priority_numbers", []) if clean_text(value)]
        classifications = {"ipc": [normalize_classification(v) for v in raw.get("ipc", [])], "cpc": [normalize_classification(v) for v in raw.get("cpc", [])]}
        claims = []
        for claim in raw.get("claims", []) if isinstance(raw.get("claims", []), list) else []:
            if isinstance(claim, dict) and clean_text(claim.get("text")):
                claims.append({"claim_id": clean_text(claim.get("claim_id")) or str(len(claims) + 1), "text": claim["text"]})
        patents.append({
            "record_id": f"P{index + 1:03d}",
            "source": source,
            "source_tier": tier_by_name[source],
            "source_path": f"{patents_path}[{index}]",
            "raw": raw,
            "title": clean_text(raw.get("title")),
            "number": number,
            "priority_numbers": priorities,
            "classifications": classifications,
            "claims": claims,
            "has_legal_status_text": bool(scalar_strings(raw.get("legal_status"))),
        })
    tech_path, raw_tech = locate_list(case, {"technical_records", "technical_literature", "papers"}, None, lambda item: "title" in item or "doi" in item)
    technical = []
    for index, raw in enumerate(raw_tech):
        source = clean_text(raw.get("source"))
        if source not in tier_by_name:
            raise ValueError(f"technical record #{index + 1}: source {source!r} is not a declared authorized source")
        technical.append({"record_id": f"T{index + 1:03d}", "source": source, "source_tier": tier_by_name[source], "source_path": f"{tech_path}[{index}]", "raw": raw, "title": clean_text(raw.get("title")), "doi": clean_text(raw.get("doi") or raw.get("DOI")), "year": clean_text(raw.get("year"))})
    queries = []
    raw_queries = case.get("queries", []) if isinstance(case.get("queries", []), list) else []
    for index, raw in enumerate(raw_queries):
        if not isinstance(raw, dict) or not clean_text(raw.get("expression")):
            raise ValueError(f"query #{index + 1}: expression required")
        queries.append({"query_id": clean_text(raw.get("query_id")) or f"Q{index + 1:03d}", "type": clean_text(raw.get("type")) or "topic", "expression": raw.get("expression"), "sources": raw.get("sources", []), "source_path": f"$.queries[{index}]"})
    case_id = clean_text(case.get("case_id")) or clean_text(case.get("id"))
    inventory = {
        "case_id": case_id,
        "inventory_verified": False,
        "output_contract": case.get("output_contract"),
        "as_of": as_of.isoformat(),
        "sources": sources,
        "patents": patents,
        "technical": technical,
        "queries": queries,
    }
    template = {"families": [], "standalone": [], "legal_status": [], "claim_annotations": [], "topic_findings": [], "authorization": [], "manual_flags": []}
    write_json(args.out + "/inventory.json", inventory)
    write_json(args.out + "/analysis.template.json", template)
    number_issues = {item["record_id"]: item["number"]["issues"] for item in patents if item["number"]["issues"]}
    print(json.dumps({"status": "extracted", "requires_inventory_verification": True, "case_id": case_id, "as_of": as_of.isoformat(), "source_count": len(sources), "patent_count": len(patents), "technical_count": len(technical), "query_count": len(queries), "number_issues": number_issues, "inventory": args.out + "/inventory.json", "analysis_template": args.out + "/analysis.template.json"}, ensure_ascii=False))


def quote_check(errors, owner, record, quote, attribution, haystack=None):
    tier = record["source_tier"]
    if tier == "red":
        errors.append(f"{owner}: restricted (red) source text must not be quoted; report existence only")
        return
    texts = scalar_strings(record["raw"]) if haystack is None else haystack
    if not isinstance(quote, str) or not quote.strip() or not any(quote in text for text in texts):
        errors.append(f"{owner}: quote not found verbatim in record {record['record_id']}")
    if tier == "yellow" and clean_text(attribution) != record["source"]:
        errors.append(f"{owner}: yellow-source evidence requires attribution equal to the source name")


def validate_analysis(inventory, analysis):
    errors = []
    patents = {item["record_id"]: item for item in inventory["patents"]}
    technical = {item["record_id"]: item for item in inventory["technical"]}
    all_records = {**patents, **technical}
    queries = {item["query_id"]: item for item in inventory["queries"]}
    sources = {item["name"]: item for item in inventory["sources"]}
    as_of = parse_date(inventory["as_of"], "as_of")
    if not isinstance(analysis, dict):
        return ["analysis must be a JSON object"], {}
    families = analysis.get("families", [])
    standalone = analysis.get("standalone", [])
    legal = analysis.get("legal_status", [])
    claims = analysis.get("claim_annotations", [])
    findings = analysis.get("topic_findings", [])
    authorization = analysis.get("authorization", [])
    manual_flags = analysis.get("manual_flags", [])
    for name, value in (("families", families), ("standalone", standalone), ("legal_status", legal), ("claim_annotations", claims), ("topic_findings", findings), ("authorization", authorization), ("manual_flags", manual_flags)):
        if not isinstance(value, list):
            return [f"analysis.{name} must be a JSON array"], {}
    assigned = {}
    checked_families = []
    seen_family_ids = set()
    for position, family in enumerate(families, 1):
        if not isinstance(family, dict):
            errors.append(f"family #{position}: not an object")
            continue
        fid = clean_text(family.get("family_id"))
        if not fid or fid in seen_family_ids:
            errors.append(f"family #{position}: missing or duplicate family_id")
            continue
        seen_family_ids.add(fid)
        members = family.get("members")
        if not isinstance(members, list) or len(members) < 2:
            errors.append(f"{fid}: family needs >=2 members")
            continue
        member_records = []
        ok = True
        for rid in members:
            if rid not in patents:
                errors.append(f"{fid}: unknown patent member {rid!r}")
                ok = False
            elif rid in assigned:
                errors.append(f"{fid}: patent {rid} already in family {assigned[rid]}")
                ok = False
            else:
                assigned[rid] = fid
                member_records.append(patents[rid])
        if not ok:
            continue
        scope = family.get("scope")
        if scope not in FAMILY_SCOPES:
            errors.append(f"{fid}: scope must be simple or extended (declare the family口径)")
        if scope == "extended" and not clean_text(family.get("notes")):
            errors.append(f"{fid}: extended family requires notes stating the extension criterion")
        basis = family.get("basis")
        if basis not in FAMILY_BASES:
            errors.append(f"{fid}: invalid basis {basis!r}")
            continue
        if basis == "shared_priority":
            priority_sets = [{p["normalized"] for p in record["priority_numbers"] if p["normalized"]} for record in member_records]
            common = set.intersection(*priority_sets) if priority_sets else set()
            if not common:
                errors.append(f"{fid}: shared_priority basis requires a common normalized priority number across all members")
        else:
            proofs = family.get("evidence")
            if not clean_text(family.get("notes")) or not isinstance(proofs, list) or not proofs:
                errors.append(f"{fid}: {basis} basis requires notes and verbatim evidence")
                continue
            for proof in proofs:
                if not isinstance(proof, dict) or proof.get("record_id") not in patents:
                    errors.append(f"{fid}: evidence must reference a known patent")
                    continue
                if proof["record_id"] not in members:
                    errors.append(f"{fid}: evidence record outside the family")
                quote_check(errors, fid, patents[proof["record_id"]], proof.get("quote"), proof.get("attribution"))
        checked_families.append(family)
    standalone_ids = set()
    for position, entry in enumerate(standalone, 1):
        if not isinstance(entry, dict) or entry.get("record_id") not in patents:
            errors.append(f"standalone #{position}: unknown patent")
            continue
        rid = entry["record_id"]
        if rid in assigned or rid in standalone_ids:
            errors.append(f"standalone {rid}: patent already grouped")
            continue
        if not clean_text(entry.get("reason")):
            errors.append(f"standalone {rid}: reason required")
        standalone_ids.add(rid)
    missing_patents = sorted(set(patents) - set(assigned) - standalone_ids)
    if missing_patents:
        errors.append("patents without family or standalone disposition: " + ", ".join(missing_patents))
    legal_by_id = {}
    for position, entry in enumerate(legal, 1):
        if not isinstance(entry, dict) or entry.get("record_id") not in patents:
            errors.append(f"legal_status #{position}: unknown patent")
            continue
        rid = entry["record_id"]
        if rid in legal_by_id:
            errors.append(f"legal_status {rid}: duplicate entry")
            continue
        patent = patents[rid]
        status = entry.get("status")
        if status not in LEGAL_STATUSES:
            errors.append(f"legal_status {rid}: invalid status {status!r}")
            continue
        strength = entry.get("strength")
        if strength not in STRENGTHS:
            errors.append(f"legal_status {rid}: invalid strength {strength!r}")
            continue
        query_date = parse_date(entry.get("query_date"), f"legal_status {rid}.query_date") if entry.get("query_date") else None
        if query_date is None:
            errors.append(f"legal_status {rid}: query_date required (status without a query date is not verifiable)")
        elif query_date > as_of:
            errors.append(f"legal_status {rid}: query_date is after as_of")
        if patent["source_tier"] == "red" and status != "unknown":
            errors.append(f"legal_status {rid}: restricted source cannot substantiate a legal status; keep unknown or verify from an authorized public record")
        if strength == "unverified" and status != "unknown":
            errors.append(f"legal_status {rid}: unverified strength requires status unknown")
        if strength == "official_record" and patent["source_tier"] != "green":
            errors.append(f"legal_status {rid}: official_record strength requires a green-tier source")
        if status == "unknown":
            if not clean_text(entry.get("note")):
                errors.append(f"legal_status {rid}: unknown status requires a note explaining what is missing")
        else:
            if not patent["has_legal_status_text"]:
                errors.append(f"legal_status {rid}: record carries no legal_status text; a non-unknown status would be fabricated")
            proof = entry.get("evidence")
            if not isinstance(proof, dict):
                errors.append(f"legal_status {rid}: evidence object with a verbatim quote required")
            else:
                quote_check(errors, f"legal_status {rid}", patent, proof.get("quote"), proof.get("attribution"), scalar_strings(patent["raw"].get("legal_status")))
        legal_by_id[rid] = entry
    missing_legal = sorted(set(patents) - set(legal_by_id))
    if missing_legal:
        errors.append("patents without legal_status entry: " + ", ".join(missing_legal))
    checked_claims = []
    for position, entry in enumerate(claims, 1):
        if not isinstance(entry, dict) or entry.get("record_id") not in patents:
            errors.append(f"claim_annotation #{position}: unknown patent")
            continue
        patent = patents[entry["record_id"]]
        claim = next((item for item in patent["claims"] if item["claim_id"] == clean_text(entry.get("claim_id"))), None)
        if claim is None:
            errors.append(f"claim_annotation #{position}: claim_id not found in the patent")
            continue
        if not clean_text(entry.get("summary")):
            errors.append(f"claim_annotation #{position}: summary required")
        quote_check(errors, f"claim {entry['record_id']}#{entry.get('claim_id')}", patent, entry.get("quote"), entry.get("attribution"), [claim["text"]])
        checked_claims.append(entry)
    checked_findings = []
    for position, finding in enumerate(findings, 1):
        if not isinstance(finding, dict) or not clean_text(finding.get("expression")):
            errors.append(f"topic_finding #{position}: expression required")
            continue
        query_id = clean_text(finding.get("query_id"))
        if query_id and query_id not in queries:
            errors.append(f"topic_finding #{position}: unknown query_id {query_id!r}")
        matched = finding.get("matched")
        if not isinstance(matched, list) or not matched:
            errors.append(f"topic_finding #{position}: matched records required")
            continue
        ok = True
        for match in matched:
            if not isinstance(match, dict) or match.get("record_id") not in all_records:
                errors.append(f"topic_finding #{position}: unknown matched record")
                ok = False
                continue
            record = all_records[match["record_id"]]
            if record["source_tier"] == "red":
                if match.get("quote") or match.get("display") != "restricted_existence_only":
                    errors.append(f"topic_finding #{position}: red-source record may only be listed as restricted_existence_only without quotes")
                    ok = False
            else:
                quote_check(errors, f"topic_finding #{position}", record, match.get("quote"), match.get("attribution"))
        if ok:
            checked_findings.append(finding)
    auth_by_name = {}
    for position, entry in enumerate(authorization, 1):
        if not isinstance(entry, dict) or entry.get("source") not in sources:
            errors.append(f"authorization #{position}: unknown source")
            continue
        name = entry["source"]
        if name in auth_by_name:
            errors.append(f"authorization {name}: duplicate entry")
            continue
        if entry.get("tier") != sources[name]["tier"]:
            errors.append(f"authorization {name}: tier contradicts the declared source tier")
        if not clean_text(entry.get("permitted_use")):
            errors.append(f"authorization {name}: permitted_use required")
        if sources[name]["tier"] == "red" and not clean_text(entry.get("degradation")):
            errors.append(f"authorization {name}: red source requires a degradation plan")
        auth_by_name[name] = entry
    missing_auth = sorted(set(sources) - set(auth_by_name))
    if missing_auth:
        errors.append("sources without authorization entry: " + ", ".join(missing_auth))
    for position, flag in enumerate(manual_flags, 1):
        if not isinstance(flag, dict) or not clean_text(flag.get("target")) or not clean_text(flag.get("flag")) or not clean_text(flag.get("recommendation")):
            errors.append(f"manual_flag #{position}: target, flag and recommendation required")
    return errors, {"families": checked_families, "standalone": standalone, "legal": legal_by_id, "claims": checked_claims, "findings": checked_findings, "authorization": auth_by_name, "manual_flags": manual_flags}


def compute_report(inventory, analysis, context):
    as_of = parse_date(inventory["as_of"], "as_of")
    patents = {item["record_id"]: item for item in inventory["patents"]}
    legal_out = []
    risk_flags = []
    for rid in sorted(context["legal"]):
        entry = context["legal"][rid]
        patent = patents[rid]
        query_date = parse_date(entry.get("query_date"), "query_date")
        staleness = (as_of - query_date).days if query_date else None
        legal_out.append({
            "record_id": rid,
            "status": entry["status"],
            "effective_date": clean_text(entry.get("effective_date")),
            "strength": entry["strength"],
            "query_date": entry.get("query_date", ""),
            "staleness_days": staleness,
            "evidence": entry.get("evidence"),
            "note": clean_text(entry.get("note")),
        })
        if entry["strength"] == "secondary_aggregator":
            risk_flags.append({"target": rid, "flag": "legal status from a secondary aggregator, not the official registry", "severity": "warning", "origin": "computed", "recommendation": "verify against the official register before any R&D decision"})
        if staleness is not None and staleness > STALE_DAYS:
            risk_flags.append({"target": rid, "flag": f"status query is {staleness} days old (>{STALE_DAYS})", "severity": "warning", "origin": "computed", "recommendation": "re-query the register; status may have changed"})
        if entry["status"] == "unknown":
            risk_flags.append({"target": rid, "flag": "legal status unknown", "severity": "info", "origin": "computed", "recommendation": "obtain an authorized status record; do not assume active"})
    for patent in inventory["patents"]:
        for issue in patent["number"]["issues"]:
            risk_flags.append({"target": patent["record_id"], "flag": f"number validation: {issue}", "severity": "warning", "origin": "computed", "recommendation": "verify the number against the official register before citing"})
        for group in ("ipc", "cpc"):
            for item in patent["classifications"][group]:
                if not item["valid"]:
                    risk_flags.append({"target": patent["record_id"], "flag": f"{group} classification {item['input']!r} does not match the verified pattern", "severity": "info", "origin": "computed", "recommendation": "confirm the classification symbol"})
    for source in inventory["sources"]:
        if source["tier"] == "red":
            risk_flags.append({"target": source["name"], "flag": "restricted source in scope", "severity": "critical", "origin": "computed", "recommendation": "existence-only handling; no restricted text displayed; follow the recorded degradation plan"})
    for flag in context["manual_flags"]:
        risk_flags.append({"target": flag["target"], "flag": flag["flag"], "severity": clean_text(flag.get("severity")) or "info", "origin": "manual", "recommendation": flag["recommendation"]})
    uncertainty = []
    for patent in inventory["patents"]:
        if not patent["number"]["valid"]:
            uncertainty.append(f"{patent['record_id']}: number format issues {patent['number']['issues']}")
    if any(entry["strength"] == "secondary_aggregator" for entry in context["legal"].values()):
        uncertainty.append("some legal statuses come from secondary aggregators; they are not official registry entries")
    uncertainty.append("family grouping reflects only the provided records and declared口径; observed links are not exhaustive families")
    uncertainty.append("legal status is a snapshot at the recorded query dates; current official status may differ")
    return {
        "case_id": inventory["case_id"],
        "status": "complete",
        "as_of": inventory["as_of"],
        "number_validation": {item["record_id"]: item["number"] for item in inventory["patents"]},
        "families": sorted(context["families"], key=lambda item: item["family_id"]),
        "standalone": sorted(context["standalone"], key=lambda item: item["record_id"]),
        "legal_status": legal_out,
        "claim_annotations": context["claims"],
        "topic_findings": context["findings"],
        "technical_literature": [{"record_id": item["record_id"], "title": item["title"], "doi": item["doi"], "year": item["year"], "source": item["source"]} for item in inventory["technical"]],
        "authorization": [context["authorization"][name] for name in sorted(context["authorization"])],
        "risk_flags": risk_flags,
        "uncertainty": uncertainty,
    }


def command_analyze(args):
    inventory = read_json(args.inventory)
    if inventory.get("inventory_verified") is not True:
        print(json.dumps({"status": "invalid", "errors": ["inventory_verified must be true after comparing sources, numbers, records and queries with the input"]}, ensure_ascii=False))
        raise SystemExit(1)
    analysis = read_json(args.analysis)
    errors, context = validate_analysis(inventory, analysis)
    if errors:
        print(json.dumps({"status": "invalid", "error_count": len(errors), "errors": errors[:40]}, ensure_ascii=False, indent=2))
        raise SystemExit(1)
    report = compute_report(inventory, analysis, context)
    write_json(args.out, report)
    print(json.dumps({"status": "ok", "family_count": len(report["families"]), "legal_status_count": len(report["legal_status"]), "risk_flag_count": len(report["risk_flags"]), "report_output": args.out}, ensure_ascii=False))


def matches_json_type(value, expected):
    types = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    return expected in types and isinstance(value, types[expected])


def validate_schema(value, schema, path, errors, root=None):
    if root is None:
        root = schema
    if schema is True:
        return
    if schema is False:
        errors.append(f"{path}: schema forbids value")
        return
    if not isinstance(schema, dict):
        errors.append(f"{path}: schema must be an object or boolean")
        return
    if "$ref" in schema:
        reference = schema["$ref"]
        if not isinstance(reference, str) or not reference.startswith("#/"):
            errors.append(f"{path}: only local JSON Schema references are supported")
            return
        target = root
        for token in reference[2:].split("/"):
            token = token.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or token not in target:
                errors.append(f"{path}: unresolved schema reference {reference}")
                return
            target = target[token]
        validate_schema(value, target, path, errors, root)
        return
    for part in schema.get("allOf", []):
        validate_schema(value, part, path, errors, root)
    for keyword in ("anyOf", "oneOf"):
        if keyword in schema:
            matches = 0
            for branch in schema[keyword] if isinstance(schema[keyword], list) else []:
                branch_errors = []
                validate_schema(value, branch, path, branch_errors, root)
                if not branch_errors:
                    matches += 1
            valid = matches >= 1 if keyword == "anyOf" else matches == 1
            if not valid:
                errors.append(f"{path}: {keyword} did not match the required branches")
    expected = schema.get("type")
    if expected is not None:
        expected_types = expected if isinstance(expected, list) else [expected]
        if not any(matches_json_type(value, item) for item in expected_types):
            errors.append(f"{path}: expected type {expected}, got {type(value).__name__}")
            return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: value is not in enum")
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: value does not match const")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than minLength")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: longer than maxLength")
        if "pattern" in schema:
            try:
                if not re.search(schema["pattern"], value):
                    errors.append(f"{path}: does not match pattern")
            except re.error:
                errors.append(f"{path}: invalid schema pattern")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above maximum")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: fewer than minItems")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: more than maxItems")
        items = schema.get("items")
        if isinstance(items, (dict, bool)):
            for index, child in enumerate(value):
                validate_schema(child, items, f"{path}[{index}]", errors, root)
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required property {key}")
        properties = schema.get("properties", {})
        if isinstance(properties, dict):
            for key, child_schema in properties.items():
                if key in value:
                    validate_schema(value[key], child_schema, f"{path}.{key}", errors, root)
            if schema.get("additionalProperties") is False:
                for key in sorted(set(value) - set(properties)):
                    errors.append(f"{path}: additional property forbidden: {key}")


def command_check(args):
    inventory = read_json(args.inventory)
    report = read_json(args.report)
    result = read_json(args.result)
    errors = []
    warnings = []
    if inventory.get("inventory_verified") is not True:
        errors.append("inventory has not been explicitly verified against the input")
    if not isinstance(report, dict):
        errors.append("report must be a JSON object")
    else:
        legal_analysis = [{key: value for key, value in entry.items() if key != "staleness_days"} for entry in report.get("legal_status", []) if isinstance(entry, dict)]
        analysis = {
            "families": report.get("families", []),
            "standalone": report.get("standalone", []),
            "legal_status": legal_analysis,
            "claim_annotations": report.get("claim_annotations", []),
            "topic_findings": report.get("topic_findings", []),
            "authorization": report.get("authorization", []),
            "manual_flags": [{key: value for key, value in flag.items() if key != "origin"} for flag in report.get("risk_flags", []) if isinstance(flag, dict) and flag.get("origin") == "manual"],
        }
        validation_errors, context = validate_analysis(inventory, analysis)
        errors.extend(f"report re-verification: {message}" for message in validation_errors)
        if not validation_errors:
            recomputed = compute_report(inventory, analysis, context)
            if recomputed != report:
                errors.append("report does not match recomputation from the inventory (numbers, families, status, staleness or risk flags were altered)")
    if not isinstance(result, dict):
        errors.append("result.json must contain a JSON object")
    else:
        if "case_id" not in result:
            errors.append("missing case_id")
        elif inventory["case_id"] and result["case_id"] != inventory["case_id"]:
            errors.append("case_id does not match input")
        status = clean_text(result.get("status", result.get("run_status")))
        if not status:
            errors.append("missing honest status field")
        elif status.casefold() in {"partial", "incomplete", "failed", "running", "pending"}:
            errors.append("partial or unfinished result cannot pass final delivery check")
        if not any(key in result for key in ("uncertainty", "uncertainties", "limitations")):
            warnings.append("no recognizable uncertainty/limitations field; confirm output_contract")
        contract = inventory.get("output_contract")
        if isinstance(contract, dict) and any(key in contract for key in ("type", "properties", "required", "items", "$ref", "oneOf", "anyOf", "allOf")):
            validate_schema(result, contract, "$", errors)
        elif isinstance(contract, dict):
            warnings.append("output_contract is not machine-readable JSON Schema; manually verify every original field")
        else:
            warnings.append("no machine-readable output_contract; manually verify every original required field")
        result_strings = set(scalar_strings(result))
        for record in inventory["patents"] + inventory["technical"]:
            if record["record_id"] not in result_strings:
                errors.append(f"result.json has no traceable record_id {record['record_id']}")
        if isinstance(report, dict):
            if "as_of" in result and result["as_of"] != report.get("as_of"):
                errors.append("result.as_of differs from the inventory snapshot date")
            if "legal_status" in result:
                entries = result["legal_status"]
                if not isinstance(entries, list):
                    errors.append("result.legal_status must be an array")
                else:
                    if len(entries) != len(inventory["patents"]):
                        errors.append(f"result.legal_status covers {len(entries)} of {len(inventory['patents'])} patents")
                    by_id = {item["record_id"]: item for item in report.get("legal_status", []) if isinstance(item, dict)}
                    for entry in entries:
                        if not isinstance(entry, dict):
                            errors.append("result.legal_status entry is not an object")
                            continue
                        rid = clean_text(entry.get("record_id"))
                        if rid not in by_id:
                            errors.append(f"result.legal_status contains unknown patent {rid!r}")
                            continue
                        if "status" in entry and entry["status"] != by_id[rid]["status"]:
                            errors.append(f"result legal status mismatch for {rid}")
                        if "staleness_days" in entry and entry["staleness_days"] != by_id[rid]["staleness_days"]:
                            errors.append(f"result staleness mismatch for {rid}")
            else:
                warnings.append("result has no standard legal_status array; per-patent status semantics need manual verification")
    status = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    print(json.dumps({"status": status, "errors": errors[:60], "error_count": len(errors), "warnings": warnings}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Authorization-aware patent and technical literature search audit")
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract = subparsers.add_parser("extract")
    extract.add_argument("--case", required=True)
    extract.add_argument("--out", required=True)
    extract.add_argument("--patents-path")
    extract.add_argument("--sources-path")
    extract.set_defaults(func=command_extract)
    analyze = subparsers.add_parser("analyze")
    analyze.add_argument("--inventory", required=True)
    analyze.add_argument("--analysis", required=True)
    analyze.add_argument("--out", required=True)
    analyze.set_defaults(func=command_analyze)
    check = subparsers.add_parser("check")
    check.add_argument("--inventory", required=True)
    check.add_argument("--report", required=True)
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
