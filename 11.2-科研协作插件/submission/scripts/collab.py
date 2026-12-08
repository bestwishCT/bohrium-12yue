#!/usr/bin/env python3
"""双人独立筛选对账插件（科研协作）。

两位研究者各自记录每篇文献的保留/排除决定与理由，插件按文献编号合并，
只列出意见不同的文章供讨论；讨论后的最终决定记录在文献下并锁定。
仅依赖 Python 3.9+ 标准库，无网络访问，材料通过工作目录文件交接。

子命令：
  init     建立协作工作区：成员名册、共享候选集（此后只读）、审计链
  submit   成员提交/更新本人的全量筛选决定（不得代写他人）
  merge    按编号合并，输出一致/分歧/缺交报告
  resolve  把讨论后的最终决定记在文献下，并锁定该条
  unlock   仅锁的创建者可解锁重议（留痕）
  check    复核共享集完整性、决定合法性、锁定范围与审计链

权限与锁定（编码为检查）：
  - 只有名册成员可操作；submit 只能写本人决定表，禁止代写。
  - 共享候选集 init 后只读；任何改动都会被 check 的摘要比对发现。
  - resolve 后该文献锁定：成员改该条决定、他人再次 resolve、
    非创建者 unlock 一律拒绝。
  - 每次成功写操作追加哈希链审计（操作留痕，append-only）。
  - 校验失败不写任何文件、不追加审计（失败回退）。
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

GENESIS = "0" * 64
DECISIONS = ("keep", "exclude")
ROLES = ("reviewer", "coordinator")


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest_value(value):
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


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


def read_audit(work):
    p = Path(work) / "audit.jsonl"
    if not p.is_file():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_audit(work, action, actor, payload):
    entries = read_audit(work)
    prev = entries[-1]["entry_hash"] if entries else GENESIS
    entry = {"seq": len(entries) + 1, "action": action, "actor": actor}
    entry.update(payload)
    entry["prev_hash"] = prev
    entry["entry_hash"] = digest_value(entry)
    with (Path(work) / "audit.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")


def verify_audit_chain(work):
    errors = []
    entries = read_audit(work)
    prev = GENESIS
    for index, entry in enumerate(entries):
        body = {k: v for k, v in entry.items() if k != "entry_hash"}
        if entry.get("seq") != index + 1:
            errors.append(f"audit seq broken at line {index + 1}")
        if entry.get("prev_hash") != prev:
            errors.append(f"audit hash chain broken at line {index + 1}")
        if digest_value(body) != entry.get("entry_hash"):
            errors.append(f"audit entry tampered at line {index + 1}")
        prev = entry.get("entry_hash")
    return errors, entries


def load_state(workspace):
    work = Path(workspace)
    if not work.is_dir():
        fail(f"workspace not found: {work}")
    state = load_json(work / "state.json", "state")
    return work, state


def require_member(state, actor):
    if actor not in state["members"]:
        fail(f"actor is not a project member: {actor}")


def safe_output(work, out, state, extra=()):
    target = Path(out).resolve()
    if work.resolve() not in target.parents:
        fail(f"output path outside workspace is forbidden: {target}")
    blocked = {(work / "state.json").resolve(), (work / "audit.jsonl").resolve(),
               Path(state["project_path"]).resolve()}
    for member in state["sheets"]:
        blocked.add((work / "sheets" / f"{member}.json").resolve())
    blocked.update(Path(p).resolve() for p in extra)
    if target in blocked:
        fail(f"output would overwrite shared or read-only content: {target}")
    return target


def position_digest(position):
    return digest_value({k: position[k] for k in ("record_id", "decision", "reason", "quote")})


def validate_project(data):
    errors = []
    if not isinstance(data, dict):
        return ["project must be a JSON object"], None
    members = data.get("members")
    if not isinstance(members, list) or not members:
        return ["project must list at least one member"], None
    roster = {}
    for index, item in enumerate(members):
        if not isinstance(item, dict) or not isinstance(item.get("member_id"), str) or not item["member_id"].strip():
            errors.append(f"member #{index} missing non-empty member_id")
            continue
        mid = item["member_id"]
        if mid in roster:
            errors.append(f"duplicate member_id: {mid}")
        if item.get("role") not in ROLES:
            errors.append(f"member {mid} role must be one of {ROLES}")
        roster[mid] = item.get("role")
    if not any(role == "reviewer" for role in roster.values()):
        errors.append("project needs at least one reviewer")
    candidates = data.get("candidates")
    if not isinstance(candidates, list):
        errors.append("project must contain a 'candidates' list (may be empty)")
        candidates = []
    seen = set()
    clean = []
    for index, item in enumerate(candidates):
        if not isinstance(item, dict) or not isinstance(item.get("record_id"), str) or not item["record_id"].strip():
            errors.append(f"candidate #{index} missing non-empty record_id")
            continue
        rid = item["record_id"]
        if rid in seen:
            errors.append(f"duplicate record_id: {rid}")
        seen.add(rid)
        if not isinstance(item.get("abstract"), str):
            errors.append(f"candidate {rid} missing string abstract")
            continue
        clean.append({"record_id": rid, "title": item.get("title", ""), "abstract": item["abstract"]})
    return errors, {"members": roster, "candidates": clean, "project_id": data.get("project_id", "")}


def validate_decisions(state, member, decisions):
    errors = []
    if not isinstance(decisions, list):
        return ["decisions file must be a JSON list"], {}
    by_id = {c["record_id"]: c for c in state["candidates"]}
    expected = set(by_id)
    seen = set()
    positions = {}
    for index, item in enumerate(decisions):
        if not isinstance(item, dict):
            errors.append(f"decision #{index} must be an object")
            continue
        rid = item.get("record_id")
        if rid not in by_id:
            errors.append(f"decision #{index} references unknown record_id: {rid!r}")
            continue
        if rid in seen:
            errors.append(f"duplicate decision for record: {rid}")
        seen.add(rid)
        if item.get("decision") not in DECISIONS:
            errors.append(f"record {rid} decision must be one of {DECISIONS}")
        if not isinstance(item.get("reason"), str) or not item["reason"].strip():
            errors.append(f"record {rid} missing non-empty reason")
        quote = item.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            errors.append(f"record {rid} missing non-empty verbatim quote")
        elif quote not in by_id[rid]["abstract"]:
            errors.append(f"record {rid} quote is not verbatim in the shared abstract")
        positions[rid] = {"record_id": rid, "decision": item.get("decision"),
                          "reason": item.get("reason"), "quote": quote}
    missing = expected - seen
    if missing:
        errors.append(f"sheet must cover every candidate; missing: {sorted(missing)}")
    for rid, lock in state["locks"].items():
        snapshot = lock["positions"].get(member)
        if snapshot is not None and rid in positions and position_digest(positions[rid]) != snapshot:
            errors.append(f"record {rid} is locked by {lock['owner']}; member {member} cannot change a locked position")
    return errors, positions


def cmd_init(args):
    data = load_json(args.project, "project")
    errors, project = validate_project(data)
    if errors:
        fail(errors)
    if args.actor not in project["members"]:
        fail(f"actor is not a project member: {args.actor}")
    work = Path(args.out)
    if (work / "state.json").exists():
        fail("workspace already initialized; refusing to overwrite shared state")
    work.mkdir(parents=True, exist_ok=True)
    state = {
        "project_id": project["project_id"],
        "project_path": str(Path(args.project).resolve()),
        "members": project["members"],
        "reviewers": sorted(mid for mid, role in project["members"].items() if role == "reviewer"),
        "candidates": project["candidates"],
        "candidates_digest": digest_value(project["candidates"]),
        "roster_digest": digest_value(project["members"]),
        "sheets": {},
        "locks": {},
        "finals": {},
    }
    atomic_write(work / "state.json", state)
    append_audit(work, "init", args.actor, {
        "candidates_digest": state["candidates_digest"],
        "output_digest": digest_value(state),
    })
    emit({"status": "initialized", "member_count": len(state["members"]),
          "candidate_count": len(state["candidates"]), "workspace": str(work)})


def cmd_submit(args):
    work, state = load_state(args.workspace)
    require_member(state, args.actor)
    member = args.member or args.actor
    if member != args.actor:
        fail(f"proxy writes are forbidden: {args.actor} cannot submit the sheet of {member}")
    if member not in state["members"]:
        fail(f"target member is not in the roster: {member}")
    decisions = load_json(args.decisions, "decisions")
    errors, positions = validate_decisions(state, member, decisions)
    if errors:
        fail(errors)
    sheet = {"member_id": member, "decisions": [positions[c["record_id"]] for c in state["candidates"]]}
    atomic_write(work / "sheets" / f"{member}.json", sheet)
    state["sheets"][member] = {"status": "submitted", "digest": digest_value(sheet)}
    atomic_write(work / "state.json", state)
    append_audit(work, "submit", args.actor, {"member": member, "sheet_digest": digest_value(sheet),
                                              "output_digest": digest_value(state)})
    emit({"status": "submitted", "member": member, "decision_count": len(sheet["decisions"])})


def build_merge(state, work):
    sheets = {}
    for member in state["reviewers"]:
        info = state["sheets"].get(member)
        if info and info["status"] == "submitted":
            sheet = load_json(work / "sheets" / f"{member}.json", f"sheet of {member}")
            sheets[member] = {p["record_id"]: p for p in sheet["decisions"]}
    missing = [m for m in state["reviewers"] if m not in sheets]
    agreements, disagreements, pending = [], [], []
    for candidate in state["candidates"]:
        rid = candidate["record_id"]
        positions = {m: sheets[m][rid] for m in sheets if rid in sheets[m]}
        if len(positions) != len(state["reviewers"]):
            pending.append(rid)
            continue
        verdicts = {p["decision"] for p in positions.values()}
        if len(verdicts) == 1:
            agreements.append(rid)
        else:
            disagreements.append({"record_id": rid, "title": candidate["title"],
                                  "abstract": candidate["abstract"], "positions": positions})
    return {
        "project_id": state["project_id"],
        "status": "incomplete" if missing else "complete",
        "missing_members": missing,
        "candidate_count": len(state["candidates"]),
        "agreement_count": len(agreements),
        "agreements": agreements,
        "disagreements": disagreements,
        "pending_records": pending,
        "finals": state["finals"],
    }


def cmd_merge(args):
    work, state = load_state(args.workspace)
    require_member(state, args.actor)
    report = build_merge(state, work)
    out = safe_output(work, args.out or work / "merge-report.json", state)
    atomic_write(out, report)
    append_audit(work, "merge", args.actor, {"output_digest": digest_value(report), "output_path": str(out)})
    emit({"status": report["status"], "disagreement_count": len(report["disagreements"]),
          "agreement_count": report["agreement_count"], "missing_members": report["missing_members"],
          "output": str(out)})


def cmd_resolve(args):
    work, state = load_state(args.workspace)
    require_member(state, args.actor)
    by_id = {c["record_id"]: c for c in state["candidates"]}
    if args.record not in by_id:
        fail(f"unknown record_id: {args.record}")
    if args.record in state["locks"]:
        fail(f"record {args.record} is locked by {state['locks'][args.record]['owner']}; unlock first to re-discuss")
    if args.decision not in DECISIONS:
        fail(f"final decision must be one of {DECISIONS}")
    if not args.reason.strip():
        fail("final decision requires a non-empty discussion reason")
    positions = {}
    for member in state["reviewers"]:
        info = state["sheets"].get(member)
        if not info or info["status"] != "submitted":
            fail(f"cannot resolve before every reviewer submits; missing: {member}")
        sheet = load_json(work / "sheets" / f"{member}.json", f"sheet of {member}")
        match = [p for p in sheet["decisions"] if p["record_id"] == args.record]
        if not match:
            fail(f"reviewer {member} has no position for {args.record}")
        positions[member] = position_digest(match[0])
    state["finals"][args.record] = {"decision": args.decision, "reason": args.reason, "resolved_by": args.actor}
    state["locks"][args.record] = {"owner": args.actor, "scope": "final_decision_and_reviewer_positions",
                                   "positions": positions}
    atomic_write(work / "state.json", state)
    append_audit(work, "resolve", args.actor, {"record": args.record, "decision": args.decision,
                                               "output_digest": digest_value(state)})
    emit({"status": "resolved", "record": args.record, "decision": args.decision, "locked_by": args.actor})


def cmd_unlock(args):
    work, state = load_state(args.workspace)
    require_member(state, args.actor)
    lock = state["locks"].get(args.record)
    if lock is None:
        fail(f"record is not locked: {args.record}")
    if lock["owner"] != args.actor:
        fail(f"only the lock owner {lock['owner']} can unlock {args.record}")
    if not args.reason.strip():
        fail("unlock requires a non-empty reason")
    del state["locks"][args.record]
    del state["finals"][args.record]
    atomic_write(work / "state.json", state)
    append_audit(work, "unlock", args.actor, {"record": args.record, "output_digest": digest_value(state)})
    emit({"status": "unlocked", "record": args.record})


def cmd_check(args):
    work, state = load_state(args.workspace)
    errors = []
    project = load_json(args.project or state["project_path"], "project")
    proj_errors, clean = validate_project(project)
    errors.extend(proj_errors)
    if clean:
        if digest_value(clean["candidates"]) != state["candidates_digest"]:
            errors.append("shared candidate set was modified after init (read-only violation)")
        if digest_value(clean["members"]) != state["roster_digest"]:
            errors.append("member roster was modified after init")
    if digest_value(state["candidates"]) != state["candidates_digest"]:
        errors.append("shared candidate set was modified after init (read-only violation)")
    if digest_value(state["members"]) != state["roster_digest"]:
        errors.append("member roster was modified after init")
    for member, info in state["sheets"].items():
        sheet_path = work / "sheets" / f"{member}.json"
        sheet = load_json(sheet_path, f"sheet of {member}")
        if digest_value(sheet) != info["digest"]:
            errors.append(f"sheet of {member} was modified outside submit")
        dec_errors, _ = validate_decisions(state, member, sheet["decisions"])
        errors.extend(f"[{member}] {e}" for e in dec_errors)
    if set(state["locks"]) != set(state["finals"]):
        errors.append("locks and final decisions are inconsistent")
    for rid, lock in state["locks"].items():
        final = state["finals"].get(rid, {})
        if final.get("decision") not in DECISIONS or not str(final.get("reason", "")).strip():
            errors.append(f"final decision for {rid} invalid")
        for member, snapshot in lock["positions"].items():
            sheet = load_json(work / "sheets" / f"{member}.json", f"sheet of {member}")
            match = [p for p in sheet["decisions"] if p["record_id"] == rid]
            if not match or position_digest(match[0]) != snapshot:
                errors.append(f"locked position of {member} for {rid} was changed")
    chain_errors, entries = verify_audit_chain(work)
    errors.extend(chain_errors)
    state_ops = [e for e in entries if e["action"] in ("init", "submit", "resolve", "unlock")]
    if state_ops and digest_value(state) != state_ops[-1]["output_digest"]:
        errors.append("state was modified outside audited operations")
    report_path = work / "merge-report.json"
    merges = [e for e in entries if e["action"] == "merge"]
    if report_path.is_file():
        if not merges:
            errors.append("merge report exists without an audited merge")
        elif digest_value(load_json(report_path, "merge report")) != merges[-1]["output_digest"]:
            errors.append("merge report does not match the last audited merge output")
    if errors:
        fail(errors)
    emit({"status": "checked", "candidate_count": len(state["candidates"]),
          "submitted_sheets": len(state["sheets"]), "locked_records": len(state["locks"]),
          "audit_entries": len(entries)})


def main():
    parser = argparse.ArgumentParser(description="双人独立筛选对账插件")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init")
    p.add_argument("--project", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--actor", required=True)
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("submit")
    p.add_argument("--workspace", required=True)
    p.add_argument("--actor", required=True)
    p.add_argument("--member")
    p.add_argument("--decisions", required=True)
    p.set_defaults(func=cmd_submit)

    p = sub.add_parser("merge")
    p.add_argument("--workspace", required=True)
    p.add_argument("--actor", required=True)
    p.add_argument("--out")
    p.set_defaults(func=cmd_merge)

    p = sub.add_parser("resolve")
    p.add_argument("--workspace", required=True)
    p.add_argument("--actor", required=True)
    p.add_argument("--record", required=True)
    p.add_argument("--decision", required=True)
    p.add_argument("--reason", required=True)
    p.set_defaults(func=cmd_resolve)

    p = sub.add_parser("unlock")
    p.add_argument("--workspace", required=True)
    p.add_argument("--actor", required=True)
    p.add_argument("--record", required=True)
    p.add_argument("--reason", required=True)
    p.set_defaults(func=cmd_unlock)

    p = sub.add_parser("check")
    p.add_argument("--workspace", required=True)
    p.add_argument("--project")
    p.set_defaults(func=cmd_check)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
