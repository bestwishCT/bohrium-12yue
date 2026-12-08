#!/usr/bin/env python3
"""11.2 科研协作插件（双人独立筛选对账）合成回归测试。

全部输入为合成样例；覆盖正常协作流程、权限与锁定范围检查、
操作留痕、失败回退、空输入、坏路径/坏参数和漏项拒绝。
python3 直接运行，全过 exit 0。
"""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission" / "scripts" / "collab.py"
SAMPLE = ROOT.parent / "submission" / "sample"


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


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def errors_of(payload):
    return payload.get("errors", [])


def main():
    base_project = read(SAMPLE / "project.json")
    alice = read(SAMPLE / "alice-decisions.json")
    bob = read(SAMPLE / "bob-decisions.json")
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        tmp = Path(temporary)
        project_path = tmp / "project.json"
        alice_path = tmp / "alice.json"
        bob_path = tmp / "bob.json"
        write(project_path, base_project)
        write(alice_path, alice)
        write(bob_path, bob)

        def init(ws, project=project_path, actor="carol", expected=0):
            return run(["init", "--project", str(project), "--out", str(ws), "--actor", actor], expected)

        def submit(ws, actor, decisions, member=None, expected=0):
            args = ["submit", "--workspace", str(ws), "--actor", actor, "--decisions", str(decisions)]
            if member:
                args += ["--member", member]
            return run(args, expected)

        def merge(ws, actor="carol", out=None, expected=0):
            args = ["merge", "--workspace", str(ws), "--actor", actor]
            if out:
                args += ["--out", str(out)]
            return run(args, expected)

        def resolve(ws, actor, record, decision, reason, expected=0):
            return run(["resolve", "--workspace", str(ws), "--actor", actor, "--record", record,
                        "--decision", decision, "--reason", reason], expected)

        def unlock(ws, actor, record, reason, expected=0):
            return run(["unlock", "--workspace", str(ws), "--actor", actor, "--record", record,
                        "--reason", reason], expected)

        def check(ws, project=None, expected=0):
            args = ["check", "--workspace", str(ws)]
            if project:
                args += ["--project", str(project)]
            return run(args, expected)

        work = tmp / "ws"

        # 1. 正常协作流程：init → 双方 submit → merge 只列分歧 → check
        init(work)
        submit(work, "alice", alice_path)
        submit(work, "bob", bob_path)
        merged = merge(work)
        assert merged["status"] == "complete" and merged["disagreement_count"] == 2, merged
        report = read(work / "merge-report.json")
        assert [d["record_id"] for d in report["disagreements"]] == ["R2", "R4"], report
        assert report["agreements"] == ["R1", "R3"]
        assert report["disagreements"][0]["positions"]["alice"]["decision"] == "keep"
        assert report["disagreements"][0]["positions"]["bob"]["decision"] == "exclude"
        assert report["disagreements"][0]["abstract"] == base_project["candidates"][1]["abstract"]
        checked = check(work)
        assert checked["status"] == "checked" and checked["submitted_sheets"] == 2
        passed.append("happy path: merge lists only disagreements with both positions and abstract")

        # 2. 越权：代写他人决定表、非名册成员操作
        rejected = submit(work, "bob", bob_path, member="alice", expected=1)
        assert any("proxy writes are forbidden" in e for e in errors_of(rejected)), rejected
        submit(work, "mallory", bob_path, expected=1)
        merge(work, actor="mallory", expected=1)
        resolve(work, "mallory", "R2", "keep", "intruder", expected=1)
        passed.append("proxy sheet writes and non-member operations rejected")

        # 3. 漏项：决定表必须全量覆盖；空表对非空候选集拒绝
        partial = [d for d in bob if d["record_id"] != "R4"]
        write(tmp / "partial.json", partial)
        rejected = submit(work, "bob", tmp / "partial.json", expected=1)
        assert any("missing: ['R4']" in e for e in errors_of(rejected)), rejected
        write(tmp / "empty-decisions.json", [])
        rejected = submit(work, "bob", tmp / "empty-decisions.json", expected=1)
        assert any("missing" in e for e in errors_of(rejected)), rejected
        passed.append("partial and empty sheets rejected for non-empty candidate set")

        # 4. 坏参数：未知编号、重复编号、非法决定、空理由、引文不逐字
        bad_cases = []
        bad = copy.deepcopy(bob); bad[0]["record_id"] = "R9"; bad_cases.append((bad, "unknown record_id"))
        bad = copy.deepcopy(bob); bad.append(copy.deepcopy(bob[0])); bad_cases.append((bad, "duplicate decision"))
        bad = copy.deepcopy(bob); bad[0]["decision"] = "maybe"; bad_cases.append((bad, "decision must be one of"))
        bad = copy.deepcopy(bob); bad[0]["reason"] = "  "; bad_cases.append((bad, "missing non-empty reason"))
        bad = copy.deepcopy(bob); bad[0]["quote"] = "fabricated abstract text"; bad_cases.append((bad, "not verbatim"))
        for index, (bad, message) in enumerate(bad_cases):
            write(tmp / f"bad-{index}.json", bad)
            rejected = submit(work, "bob", tmp / f"bad-{index}.json", expected=1)
            assert any(message in e for e in errors_of(rejected)), (message, rejected)
        passed.append("unknown/duplicate record, invalid decision, empty reason, non-verbatim quote rejected")

        # 5. 缺交：只有一人提交时 merge 诚实报缺，resolve 被拒
        work2 = tmp / "ws-incomplete"
        init(work2)
        submit(work2, "alice", alice_path)
        merged = merge(work2)
        assert merged["status"] == "incomplete" and merged["missing_members"] == ["bob"], merged
        report2 = read(work2 / "merge-report.json")
        assert report2["disagreements"] == [] and report2["pending_records"] == ["R1", "R2", "R3", "R4"]
        rejected = resolve(work2, "carol", "R1", "keep", "too early", expected=1)
        assert any("before every reviewer submits" in e for e in errors_of(rejected)), rejected
        submit(work2, "bob", bob_path)
        assert merge(work2)["status"] == "complete"
        passed.append("missing submission reported honestly; resolve blocked until both submit")

        # 6. 锁定范围：resolve 后他人改该条、重复 resolve、非创建者 unlock 均拒绝
        resolve(work, "carol", "R2", "exclude", "讨论后认定居住区暴露不在范围内")
        changed = copy.deepcopy(bob)
        changed[1]["decision"] = "keep"
        write(tmp / "bob-changed.json", changed)
        rejected = submit(work, "bob", tmp / "bob-changed.json", expected=1)
        assert any("is locked by carol" in e for e in errors_of(rejected)), rejected
        rejected = submit(work, "alice", alice_path, expected=0)  # 未改动锁定条目的重交允许
        rejected = resolve(work, "alice", "R2", "keep", "reopen attempt", expected=1)
        assert any("unlock first" in e for e in errors_of(rejected)), rejected
        rejected = unlock(work, "bob", "R2", "not my lock", expected=1)
        assert any("only the lock owner" in e for e in errors_of(rejected)), rejected
        unlock(work, "carol", "R2", "重新讨论暴露定义")
        resolve(work, "carol", "R2", "exclude", "重议后维持排除")
        check(work)
        passed.append("lock scope: locked position frozen, re-resolve and foreign unlock rejected, owner reopen works")

        # 7. 失败回退：失败操作不得改动 state、决定表或审计
        state_before = (work / "state.json").read_bytes()
        audit_before = (work / "audit.jsonl").read_bytes()
        sheet_before = (work / "sheets" / "bob.json").read_bytes()
        resolve(work, "carol", "R3", "keep", "   ", expected=1)
        resolve(work, "carol", "R9", "keep", "unknown record", expected=1)
        write(tmp / "bad-quote.json", [{**d, "quote": "no such text"} for d in bob])
        submit(work, "bob", tmp / "bad-quote.json", expected=1)
        assert (work / "state.json").read_bytes() == state_before
        assert (work / "audit.jsonl").read_bytes() == audit_before
        assert (work / "sheets" / "bob.json").read_bytes() == sheet_before
        passed.append("failed resolve/submit roll back: state, sheets and audit untouched")

        # 8. 篡改检测：共享候选集、决定表、审计链、合并报告
        state_bytes = (work / "state.json").read_bytes()
        state = read(work / "state.json")
        state["candidates"][0]["abstract"] = "tampered abstract"
        write(work / "state.json", state)
        rejected = check(work, expected=1)
        assert any("read-only violation" in e for e in errors_of(rejected)), rejected
        (work / "state.json").write_bytes(state_bytes)

        sheet_bytes = (work / "sheets" / "alice.json").read_bytes()
        sheet = read(work / "sheets" / "alice.json")
        sheet["decisions"][0]["reason"] = "tampered reason"
        write(work / "sheets" / "alice.json", sheet)
        rejected = check(work, expected=1)
        assert any("modified outside submit" in e for e in errors_of(rejected)), rejected
        (work / "sheets" / "alice.json").write_bytes(sheet_bytes)

        audit_bytes = (work / "audit.jsonl").read_bytes()
        lines = audit_bytes.decode("utf-8").splitlines()
        entry = json.loads(lines[1]); entry["actor"] = "intruder"
        lines[1] = json.dumps(entry, ensure_ascii=False, sort_keys=True)
        (work / "audit.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        rejected = check(work, expected=1)
        assert any("tampered" in e or "chain broken" in e for e in errors_of(rejected)), rejected
        (work / "audit.jsonl").write_bytes(audit_bytes)

        report_bytes = (work / "merge-report.json").read_bytes()
        report = read(work / "merge-report.json")
        report["agreement_count"] = 99
        write(work / "merge-report.json", report)
        rejected = check(work, expected=1)
        assert any("does not match the last audited merge" in e for e in errors_of(rejected)), rejected
        (work / "merge-report.json").write_bytes(report_bytes)

        state = read(work / "state.json")
        state["sheets"]["alice"]["digest"] = "f" * 64
        write(work / "state.json", state)
        rejected = check(work, expected=1)
        assert any("state was modified outside audited operations" in e for e in errors_of(rejected)), rejected
        (work / "state.json").write_bytes(state_bytes)
        check(work)
        passed.append("tampering of shared set, sheets, audit chain, merge report and state all detected")

        # 9. 输出范围：越界输出与覆盖共享/只读文件拒绝
        merge(work, out=tmp / "outside.json", expected=1)
        merge(work, out=work / "state.json", expected=1)
        merge(work, out=project_path, expected=1)
        merge(work, out=work / "sheets" / "alice.json", expected=1)
        passed.append("out-of-workspace merge output and shared-file overwrite rejected")

        # 10. 坏路径/坏 JSON
        run(["init", "--project", str(tmp / "nope.json"), "--out", str(tmp / "ws-x"), "--actor", "carol"], 1)
        submit(tmp / "no-ws", "alice", alice_path, expected=1)
        submit(work, "alice", tmp / "nope.json", expected=1)
        (tmp / "broken.json").write_text("{not json", encoding="utf-8")
        submit(work, "alice", tmp / "broken.json", expected=1)
        passed.append("missing workspace/project/decisions and broken JSON rejected")

        # 11. 空候选集：合法空协作交付
        empty_project = copy.deepcopy(base_project)
        empty_project["candidates"] = []
        write(tmp / "empty-project.json", empty_project)
        ws_empty = tmp / "ws-empty"
        init(ws_empty, tmp / "empty-project.json")
        write(tmp / "empty-sheet.json", [])
        submit(ws_empty, "alice", tmp / "empty-sheet.json")
        submit(ws_empty, "bob", tmp / "empty-sheet.json")
        merged = merge(ws_empty)
        assert merged["status"] == "complete" and merged["disagreement_count"] == 0
        check(ws_empty, tmp / "empty-project.json")
        passed.append("empty candidate set produces valid empty collaboration delivery")

        # 12. 确定性：重复 merge 报告字节一致
        merge(work)
        first = hashlib.sha256((work / "merge-report.json").read_bytes()).hexdigest()
        merge(work)
        assert first == hashlib.sha256((work / "merge-report.json").read_bytes()).hexdigest()
        passed.append("repeat merge byte-identical")

        # 13. 重复 init 拒绝覆盖共享状态；名册篡改被发现
        init(work, expected=1)
        roster_tampered = copy.deepcopy(base_project)
        roster_tampered["members"].append({"member_id": "mallory", "role": "reviewer"})
        write(tmp / "roster-tampered.json", roster_tampered)
        rejected = check(work, tmp / "roster-tampered.json", expected=1)
        assert any("roster was modified" in e for e in errors_of(rejected)), rejected
        passed.append("re-init refused and roster tampering detected")

        # 14. 最终决定必须合法且留痕：审计链包含全部关键操作
        check(work)
        audit = [json.loads(line) for line in (work / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
        actions = [e["action"] for e in audit]
        for expected_action in ("init", "submit", "merge", "resolve", "unlock"):
            assert expected_action in actions, actions
        assert all(e["actor"] for e in audit)
        state = read(work / "state.json")
        assert state["finals"]["R2"]["decision"] == "exclude" and state["finals"]["R2"]["resolved_by"] == "carol"
        passed.append("audit trail records every key operation with actor; final decision persisted")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
