#!/usr/bin/env python3
"""数值出处对照工作台（个人科研插件）。

把文献摘录中的数值连同单位、逐字引文和定位存入对照表，
写作时可按条目回到原文核对。仅依赖 Python 3.9+ 标准库，无网络访问。

子命令：
  init     盘点来源摘录，生成只读证据盘点（含 SHA-256 摘要）
  confirm  人工核对来源全集后确认盘点
  build    校验逐条数值记录并生成确定性对照表
  trace    按条目返回原文全文、引文偏移与定位，供写作时回原处核对
  check    复核来源完整性、记录合法性、换算正确性与操作留痕链

安全约定（编码为检查）：
  - 来源摘录是只读证据：任何输出不得覆盖来源/盘点/输入文件；
    check 与 trace 会重算摘要，来源被改动即失败。
  - 所有写操作只允许落在声明的工作目录内（范围检查）。
  - 每次成功写操作追加一条哈希链审计记录（操作留痕，append-only）。
  - 校验失败时不写任何输出、不追加审计（失败回退，旧产物保持原样）。
"""
import argparse
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

# 单位注册表：unit -> (dimension, factor_to_canonical)
# 换算只做线性乘法；带偏移的单位（如摄氏度）不在支持范围内。
UNIT_TABLE = {
    "mass": ("g", {"kg": 1000.0, "g": 1.0, "mg": 1e-3, "ug": 1e-6, "ng": 1e-9, "µg": 1e-6}),
    "volume": ("L", {"L": 1.0, "mL": 1e-3, "uL": 1e-6, "µL": 1e-6}),
    "length": ("m", {"m": 1.0, "cm": 1e-2, "mm": 1e-3, "um": 1e-6, "nm": 1e-9, "µm": 1e-6}),
    "time": ("s", {"s": 1.0, "min": 60.0, "h": 3600.0, "d": 86400.0}),
    "amount": ("mol", {"mol": 1.0, "mmol": 1e-3, "umol": 1e-6, "nmol": 1e-9, "µmol": 1e-6}),
    "mass_concentration": ("mg/L", {
        "g/L": 1000.0, "mg/L": 1.0, "ug/L": 1e-3, "ng/L": 1e-6,
        "mg/mL": 1000.0, "ug/mL": 1.0, "ng/mL": 1e-3,
        "µg/L": 1e-3, "µg/mL": 1.0,
    }),
}
UNIT_LOOKUP = {}
for _dim, (_canonical, _units) in UNIT_TABLE.items():
    for _unit, _factor in _units.items():
        UNIT_LOOKUP[_unit] = (_dim, _canonical, _factor)

GENESIS = "0" * 64


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def digest_value(value):
    return digest_text(canonical_json(value))


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    sys.exit(code)


def fail(errors):
    if isinstance(errors, str):
        errors = [errors]
    emit({"status": "error", "errors": errors}, 1)


def load_json(path, label):
    p = Path(path)
    if not p.is_file():
        fail(f"{label} file not found: {p}")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        fail(f"{label} is not valid UTF-8 JSON: {p} ({exc})")


def atomic_write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def audit_path(workspace):
    return Path(workspace) / "audit.jsonl"


def read_audit(workspace):
    p = audit_path(workspace)
    if not p.is_file():
        return []
    entries = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            entries.append(json.loads(line))
    return entries


def append_audit(workspace, action, actor, payload):
    entries = read_audit(workspace)
    prev = entries[-1]["entry_hash"] if entries else GENESIS
    entry = {"seq": len(entries) + 1, "action": action, "actor": actor}
    entry.update(payload)
    entry["prev_hash"] = prev
    entry["entry_hash"] = digest_value(entry)
    with audit_path(workspace).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
    return entry


def verify_audit_chain(workspace):
    errors = []
    entries = read_audit(workspace)
    prev = GENESIS
    for index, entry in enumerate(entries):
        claimed = entry.get("entry_hash")
        body = {k: v for k, v in entry.items() if k != "entry_hash"}
        if entry.get("seq") != index + 1:
            errors.append(f"audit seq broken at line {index + 1}")
        if entry.get("prev_hash") != prev:
            errors.append(f"audit hash chain broken at line {index + 1}")
        if digest_value(body) != claimed:
            errors.append(f"audit entry tampered at line {index + 1}")
        prev = claimed
    return errors, entries


def safe_output(workspace, out, protected):
    """范围检查：输出必须在工作目录内，且不得覆盖任何只读输入。"""
    work = Path(workspace).resolve()
    target = Path(out).resolve()
    if work not in target.parents:
        fail(f"output path outside workspace is forbidden: {target}")
    blocked = {Path(p).resolve() for p in protected if p}
    blocked.add(audit_path(work).resolve())
    blocked.add((work / "inventory.json").resolve())
    if target in blocked:
        fail(f"output would overwrite a read-only input or audit file: {target}")
    return target


def number_in_quote(value, quote):
    """数值必须在引文中以独立数字逐字出现（允许小数尾随零）。"""
    forms = set()
    if isinstance(value, int):
        forms.add(str(value))
    else:
        forms.add(repr(value))
        if float(value).is_integer():
            forms.add(str(int(value)))
    for form in forms:
        pattern = re.escape(form)
        if "." in form:
            pattern += "0*"
        if re.search(r"(?<![0-9.])" + pattern + r"(?![0-9])", quote):
            return True
    return False


def validate_sources(data):
    errors = []
    if not isinstance(data, dict) or not isinstance(data.get("sources"), list):
        return ["sources file must be an object with a 'sources' list"], []
    seen = set()
    sources = []
    for index, item in enumerate(data["sources"]):
        if not isinstance(item, dict):
            errors.append(f"source #{index} must be an object")
            continue
        sid = item.get("source_id")
        if not isinstance(sid, str) or not sid.strip():
            errors.append(f"source #{index} missing non-empty source_id")
            continue
        if sid in seen:
            errors.append(f"duplicate source_id: {sid}")
        seen.add(sid)
        if not isinstance(item.get("text"), str):
            errors.append(f"source {sid} missing string 'text'")
            continue
        sources.append({
            "source_id": sid,
            "title": item.get("title", ""),
            "text": item["text"],
            "digest": digest_text(item["text"]),
        })
    return errors, sources


def validate_entries(sources_by_id, entries):
    errors = []
    records = []
    if not isinstance(entries, list):
        return ["entries file must be a JSON list"], []
    seen = set()
    for index, item in enumerate(entries):
        if not isinstance(item, dict):
            errors.append(f"entry #{index} must be an object")
            continue
        eid = item.get("entry_id")
        if not isinstance(eid, str) or not eid.strip():
            errors.append(f"entry #{index} missing non-empty entry_id")
            continue
        if eid in seen:
            errors.append(f"duplicate entry_id: {eid}")
        seen.add(eid)
        sid = item.get("source_id")
        if sid not in sources_by_id:
            errors.append(f"entry {eid} references unknown source_id: {sid}")
            continue
        variable = item.get("variable")
        if not isinstance(variable, str) or not variable.strip():
            errors.append(f"entry {eid} missing non-empty variable")
        locator = item.get("locator")
        if not isinstance(locator, str) or not locator.strip():
            errors.append(f"entry {eid} missing non-empty locator")
        quote = item.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            errors.append(f"entry {eid} missing non-empty verbatim quote")
            continue
        source_text = sources_by_id[sid]["text"]
        if quote not in source_text:
            errors.append(f"entry {eid} quote is not verbatim in source {sid}")
        value = item.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            errors.append(f"entry {eid} value must be a finite number")
            continue
        if not number_in_quote(value, quote):
            errors.append(f"entry {eid} value {value} does not appear literally in its quote")
        unit = item.get("unit")
        if not isinstance(unit, str) or unit not in UNIT_LOOKUP:
            errors.append(f"entry {eid} unknown unit: {unit!r} (see references/value-rules.md)")
            continue
        dimension, canonical, factor = UNIT_LOOKUP[unit]
        if unit not in quote:
            errors.append(f"entry {eid} unit {unit} does not appear in its quote")
        records.append({
            "entry_id": eid,
            "source_id": sid,
            "variable": variable,
            "value": value,
            "unit": unit,
            "dimension": dimension,
            "canonical_unit": canonical,
            "normalized_value": value * factor,
            "locator": locator,
            "quote": quote,
            "note": item.get("note", ""),
        })
    return errors, records


def group_variables(records):
    variables = {}
    for record in records:
        variables.setdefault(record["variable"], []).append(record)
    groups = {}
    for name in sorted(variables):
        items = variables[name]
        dimensions = sorted({r["dimension"] for r in items})
        comparable = len(dimensions) == 1
        ordered = sorted(items, key=lambda r: (r["normalized_value"], r["entry_id"])) if comparable \
            else sorted(items, key=lambda r: r["entry_id"])
        groups[name] = {
            "dimensions": dimensions,
            "comparable": comparable,
            "conflict_reason": "" if comparable else "entries mix dimensions; normalize manually before comparing",
            "entries": ordered,
        }
    return groups


def load_workspace(workspace):
    work = Path(workspace)
    if not work.is_dir():
        fail(f"workspace not found: {work}")
    inventory = load_json(work / "inventory.json", "inventory")
    return work, inventory


def cmd_init(args):
    data = load_json(args.sources, "sources")
    errors, sources = validate_sources(data)
    if errors:
        fail(errors)
    work = Path(args.out)
    work.mkdir(parents=True, exist_ok=True)
    inventory = {
        "project_id": data.get("project_id", ""),
        "sources_path": str(Path(args.sources).resolve()),
        "source_count": len(sources),
        "sources_verified": False,
        "sources": [{k: s[k] for k in ("source_id", "title", "digest")} for s in sources],
        "sources_digest": digest_value(sources),
    }
    atomic_write(work / "inventory.json", inventory)
    append_audit(work, "init", args.actor, {
        "sources_digest": inventory["sources_digest"],
        "output_digest": digest_value(inventory),
    })
    emit({"status": "initialized", "source_count": len(sources),
          "sources_verified": False, "workspace": str(work)})


def cmd_confirm(args):
    work, inventory = load_workspace(args.workspace)
    if inventory.get("sources_verified"):
        fail("inventory already confirmed")
    inits = [e for e in read_audit(work) if e["action"] == "init"]
    if not inits or digest_value(inventory) != inits[-1]["output_digest"]:
        fail("inventory was modified outside init; re-run init instead of editing it")
    inventory["sources_verified"] = True
    atomic_write(work / "inventory.json", inventory)
    append_audit(work, "confirm", args.actor, {"output_digest": digest_value(inventory)})
    emit({"status": "confirmed", "source_count": inventory["source_count"]})


def cmd_build(args):
    work, inventory = load_workspace(args.workspace)
    if not inventory.get("sources_verified"):
        fail("inventory not confirmed: verify source list against originals, then run confirm")
    sources_data = load_json(args.sources or inventory["sources_path"], "sources")
    errors, sources = validate_sources(sources_data)
    if errors:
        fail(errors)
    if digest_value(sources) != inventory["sources_digest"]:
        fail("sources changed after init; re-run init and confirm instead of editing evidence")
    sources_by_id = {s["source_id"]: s for s in sources}
    entries = load_json(args.entries, "entries")
    errors, records = validate_entries(sources_by_id, entries)
    if errors:
        fail(errors)
    out = safe_output(work, args.out or work / "comparison.json",
                      [args.entries, inventory["sources_path"], work / "inventory.json"])
    comparison = {
        "project_id": inventory["project_id"],
        "status": "complete",
        "source_count": len(sources),
        "entry_count": len(records),
        "entries_digest": digest_value(entries),
        "variables": group_variables(records),
        "uncertainty": [] if records else ["no entries recorded; comparison is honestly empty"],
    }
    atomic_write(out, comparison)
    append_audit(work, "build", args.actor, {
        "entries_digest": comparison["entries_digest"],
        "output_digest": digest_value(comparison),
        "output_path": str(out),
    })
    emit({"status": "built", "entry_count": len(records),
          "variable_count": len(comparison["variables"]), "output": str(out)})


def flatten_comparison(comparison):
    records = []
    variables = comparison.get("variables")
    if not isinstance(variables, dict):
        return records
    for group in variables.values():
        if isinstance(group, dict) and isinstance(group.get("entries"), list):
            records.extend(r for r in group["entries"] if isinstance(r, dict))
    return records


def cmd_trace(args):
    work, inventory = load_workspace(args.workspace)
    sources_data = load_json(args.sources or inventory["sources_path"], "sources")
    errors, sources = validate_sources(sources_data)
    if errors:
        fail(errors)
    if digest_value(sources) != inventory["sources_digest"]:
        fail("sources digest mismatch: evidence text was modified after init")
    sources_by_id = {s["source_id"]: s for s in sources}
    comparison = load_json(args.comparison or work / "comparison.json", "comparison")
    for record in flatten_comparison(comparison):
        if record["entry_id"] == args.entry:
            source = sources_by_id.get(record["source_id"])
            if source is None:
                fail(f"comparison references unknown source: {record['source_id']}")
            emit({"status": "traced", "entry": record, "source_title": source["title"],
                  "source_text": source["text"], "quote_offset": source["text"].find(record["quote"])})
    fail(f"entry not found in comparison: {args.entry}")


def cmd_check(args):
    work, inventory = load_workspace(args.workspace)
    errors = []
    if not inventory.get("sources_verified"):
        errors.append("inventory was never confirmed against originals")
    sources_data = load_json(args.sources or inventory["sources_path"], "sources")
    src_errors, sources = validate_sources(sources_data)
    errors.extend(src_errors)
    if digest_value(sources) != inventory["sources_digest"]:
        errors.append("sources digest mismatch: read-only evidence was modified")
    sources_by_id = {s["source_id"]: s for s in sources}
    comparison_path = Path(args.comparison or work / "comparison.json")
    comparison = load_json(comparison_path, "comparison")
    records = flatten_comparison(comparison)
    rebuilt = [{k: r.get(k) for k in ("entry_id", "source_id", "variable", "value", "unit", "locator", "quote", "note")}
               for r in records]
    val_errors, valid_records = validate_entries(sources_by_id, rebuilt)
    errors.extend(val_errors)
    if len({r.get("entry_id") for r in records}) != len(records):
        errors.append("duplicate entry_id across comparison groups")
    if comparison.get("entry_count") != len(records):
        errors.append("entry_count does not match flattened entries")
    valid_by_id = {r["entry_id"]: r for r in valid_records}
    for record in records:
        fresh = valid_by_id.get(record.get("entry_id"))
        if fresh and (record.get("normalized_value") != fresh["normalized_value"]
                      or record.get("dimension") != fresh["dimension"]):
            errors.append(f"entry {record['entry_id']} normalization was tampered")
    chain_errors, entries = verify_audit_chain(work)
    errors.extend(chain_errors)
    inventory_ops = [e for e in entries if e["action"] in ("init", "confirm")]
    if inventory_ops and digest_value(inventory) != inventory_ops[-1]["output_digest"]:
        errors.append("inventory was modified outside init/confirm")
    builds = [e for e in entries if e["action"] == "build"]
    if builds:
        last = builds[-1]
        if digest_value(comparison) != last["output_digest"]:
            errors.append("comparison file does not match the last audited build output")
    elif records:
        errors.append("comparison has entries but no audited build exists")
    if errors:
        fail(errors)
    emit({"status": "checked", "entry_count": len(records),
          "source_count": len(sources), "audit_entries": len(entries)})


def main():
    parser = argparse.ArgumentParser(description="数值出处对照工作台")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init")
    p.add_argument("--sources", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--actor", required=True)
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("confirm")
    p.add_argument("--workspace", required=True)
    p.add_argument("--actor", required=True)
    p.set_defaults(func=cmd_confirm)

    p = sub.add_parser("build")
    p.add_argument("--workspace", required=True)
    p.add_argument("--entries", required=True)
    p.add_argument("--sources")
    p.add_argument("--out")
    p.add_argument("--actor", required=True)
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("trace")
    p.add_argument("--workspace", required=True)
    p.add_argument("--entry", required=True)
    p.add_argument("--sources")
    p.add_argument("--comparison")
    p.set_defaults(func=cmd_trace)

    p = sub.add_parser("check")
    p.add_argument("--workspace", required=True)
    p.add_argument("--sources")
    p.add_argument("--comparison")
    p.set_defaults(func=cmd_check)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
