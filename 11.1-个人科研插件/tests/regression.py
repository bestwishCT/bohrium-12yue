#!/usr/bin/env python3
"""11.1 个人科研插件（数值出处对照工作台）合成回归测试。

全部输入为合成样例；覆盖正常流程、权限与范围检查、操作留痕、
失败回退、空输入、坏路径/坏参数和漏项拒绝。python3 直接运行，全过 exit 0。
"""
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission" / "scripts" / "ledger.py"
SAMPLE = ROOT.parent / "submission" / "sample"


def load_module():
    spec = importlib.util.spec_from_file_location("ledger", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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
    module = load_module()
    base_sources = read(SAMPLE / "sources.json")
    base_entries = read(SAMPLE / "entries.json")
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary) / "ws"
        sources_path = Path(temporary) / "sources.json"
        entries_path = Path(temporary) / "entries.json"
        write(sources_path, base_sources)
        write(entries_path, base_entries)

        def init(ws=work, src=sources_path):
            return run(["init", "--sources", str(src), "--out", str(ws), "--actor", "owner"])

        def confirm(ws=work):
            return run(["confirm", "--workspace", str(ws), "--actor", "owner"])

        def build(entries=entries_path, ws=work, out=None, expected=0):
            args = ["build", "--workspace", str(ws), "--entries", str(entries), "--actor", "owner"]
            if out:
                args += ["--out", str(out)]
            return run(args, expected)

        # 1. 未确认盘点拦截
        init()
        build(expected=1)
        passed.append("unconfirmed inventory blocks build")

        # 2. 正常流程：confirm + build + check，换算与排序正确
        confirm()
        built = build()
        assert built["entry_count"] == 5 and built["variable_count"] == 3, built
        comparison = read(work / "comparison.json")
        pb = comparison["variables"]["Pb_concentration"]
        assert [e["entry_id"] for e in pb["entries"]] == ["E2", "E1"], pb
        assert abs(pb["entries"][0]["normalized_value"] - 4.0) < 1e-9 and pb["entries"][1]["normalized_value"] == 12.5
        zn = comparison["variables"]["Zn_concentration"]
        assert abs(zn["entries"][0]["normalized_value"] - 0.088) < 1e-12
        checked = run(["check", "--workspace", str(work)])
        assert checked["status"] == "checked" and checked["entry_count"] == 5
        passed.append("happy path: unit normalization, deterministic order, check passes")

        # 3. trace 回原文核对
        traced = run(["trace", "--workspace", str(work), "--entry", "E2"])
        assert traced["quote_offset"] == base_sources["sources"][1]["text"].find(base_entries[1]["quote"])
        assert traced["source_text"] == base_sources["sources"][1]["text"]
        run(["trace", "--workspace", str(work), "--entry", "NOPE"], 1)
        passed.append("trace returns verbatim offset and rejects unknown entry")

        # 4. 引文不逐字 → 拒绝
        bad = copy.deepcopy(base_entries)
        bad[0]["quote"] = "The mean Pb concentration was 12.5 mg/L in rural runoff."
        write(Path(temporary) / "bad-quote.json", bad)
        rejected = build(Path(temporary) / "bad-quote.json", expected=1)
        assert any("not verbatim" in e for e in errors_of(rejected)), rejected
        passed.append("non-verbatim quote rejected")

        # 5. 数值不在引文中 / 数字边界 → 拒绝
        bad = copy.deepcopy(base_entries)
        bad[0]["value"] = 12.6
        write(Path(temporary) / "bad-value.json", bad)
        rejected = build(Path(temporary) / "bad-value.json", expected=1)
        assert any("does not appear literally" in e for e in errors_of(rejected)), rejected
        bad = copy.deepcopy(base_entries)
        bad[0]["value"] = 2.5  # 引文含 12.5，不得把子串当独立数字
        write(Path(temporary) / "substring-value.json", bad)
        rejected = build(Path(temporary) / "substring-value.json", expected=1)
        assert any("does not appear literally" in e for e in errors_of(rejected)), rejected
        passed.append("value absent from quote and digit-substring match rejected")

        # 6. 未知单位 / 单位不在引文 → 拒绝
        bad = copy.deepcopy(base_entries)
        bad[0]["unit"] = "ppm"
        write(Path(temporary) / "bad-unit.json", bad)
        rejected = build(Path(temporary) / "bad-unit.json", expected=1)
        assert any("unknown unit" in e for e in errors_of(rejected)), rejected
        bad = copy.deepcopy(base_entries)
        bad[0]["unit"] = "kg"
        write(Path(temporary) / "unit-not-in-quote.json", bad)
        rejected = build(Path(temporary) / "unit-not-in-quote.json", expected=1)
        assert any("does not appear in its quote" in e for e in errors_of(rejected)), rejected
        passed.append("unknown unit and unit missing from quote rejected")

        # 7. 漏项：缺定位、缺引文、缺变量 → 拒绝
        for field, message in (("locator", "missing non-empty locator"),
                               ("quote", "missing non-empty verbatim quote"),
                               ("variable", "missing non-empty variable")):
            bad = copy.deepcopy(base_entries)
            bad[0][field] = ""
            write(Path(temporary) / "missing-field.json", bad)
            rejected = build(Path(temporary) / "missing-field.json", expected=1)
            assert any(message in e for e in errors_of(rejected)), (field, rejected)
        passed.append("missing locator/quote/variable rejected")

        # 8. 重复 entry_id 与未知 source_id → 拒绝
        bad = copy.deepcopy(base_entries)
        bad[1]["entry_id"] = "E1"
        write(Path(temporary) / "dup-entry.json", bad)
        rejected = build(Path(temporary) / "dup-entry.json", expected=1)
        assert any("duplicate entry_id" in e for e in errors_of(rejected)), rejected
        bad = copy.deepcopy(base_entries)
        bad[0]["source_id"] = "S9"
        write(Path(temporary) / "unknown-source.json", bad)
        rejected = build(Path(temporary) / "unknown-source.json", expected=1)
        assert any("unknown source_id" in e for e in errors_of(rejected)), rejected
        passed.append("duplicate entry id and unknown source rejected")

        # 9. 同一变量混量纲 → 显式标记不可比，不静默排序
        bad = copy.deepcopy(base_entries)
        bad.append({"entry_id": "E6", "source_id": "S1", "variable": "Pb_concentration",
                    "value": 12.5, "unit": "mg", "locator": "Methods, sediment",
                    "quote": "The dry mass of sediment was 12.5 mg per sample.", "note": ""})
        write(Path(temporary) / "mixed-dimension.json", bad)
        built = build(Path(temporary) / "mixed-dimension.json")
        mixed = read(work / "comparison.json")["variables"]["Pb_concentration"]
        assert mixed["comparable"] is False and mixed["conflict_reason"], mixed
        passed.append("mixed-dimension variable flagged incomparable instead of silently ranked")

        # 10. 失败回退：坏输入不得改动旧产物与审计
        restore = copy.deepcopy(base_entries)
        write(entries_path, restore)
        build()  # 恢复干净对照表
        before_bytes = (work / "comparison.json").read_bytes()
        before_audit = (work / "audit.jsonl").read_bytes()
        bad = copy.deepcopy(base_entries)
        bad[0]["quote"] = "fabricated quote"
        write(Path(temporary) / "rollback.json", bad)
        build(Path(temporary) / "rollback.json", expected=1)
        assert (work / "comparison.json").read_bytes() == before_bytes
        assert (work / "audit.jsonl").read_bytes() == before_audit
        passed.append("failed build rolls back: previous output and audit untouched")

        # 11. 范围检查：输出越界 / 覆盖只读输入 → 拒绝
        build(out=Path(temporary) / "outside.json", expected=1)
        build(out=sources_path, expected=1)
        build(out=work / "inventory.json", expected=1)
        build(out=work / "audit.jsonl", expected=1)
        passed.append("out-of-workspace output and read-only overwrite rejected")

        # 12. 只读证据保护：来源被改 → check/trace 失败
        tampered = copy.deepcopy(base_sources)
        tampered["sources"][0]["text"] = tampered["sources"][0]["text"].replace("12.5", "99.9")
        write(sources_path, tampered)
        rejected = run(["check", "--workspace", str(work)], 1)
        assert any("digest mismatch" in e for e in errors_of(rejected)), rejected
        run(["trace", "--workspace", str(work), "--entry", "E1"], 1)
        write(sources_path, base_sources)
        run(["check", "--workspace", str(work)])
        passed.append("source tampering detected by digest; restored sources pass again")

        # 13. 留痕链与产物篡改 → check 失败
        audit_lines = (work / "audit.jsonl").read_text(encoding="utf-8").splitlines()
        entry = json.loads(audit_lines[1])
        entry["actor"] = "intruder"
        audit_lines[1] = json.dumps(entry, ensure_ascii=False, sort_keys=True)
        (work / "audit.jsonl").write_text("\n".join(audit_lines) + "\n", encoding="utf-8")
        rejected = run(["check", "--workspace", str(work)], 1)
        assert any("tampered" in e or "chain broken" in e for e in errors_of(rejected)), rejected
        (work / "audit.jsonl").write_text("\n".join(
            json.dumps(json.loads(line), ensure_ascii=False, sort_keys=True)
            for line in (work / "audit.jsonl").read_text(encoding="utf-8").splitlines()) + "\n", encoding="utf-8")
        # 重新构建以恢复合法链（篡改行无法修复，重建工作区）
        work2 = Path(temporary) / "ws2"
        init(work2)
        confirm(work2)
        build(ws=work2)
        comparison2 = read(work2 / "comparison.json")
        comparison2["variables"]["Pb_concentration"]["entries"][0]["normalized_value"] = 999.0
        write(work2 / "comparison.json", comparison2)
        rejected = run(["check", "--workspace", str(work2)], 1)
        assert any("tampered" in e or "does not match" in e for e in errors_of(rejected)), rejected
        inventory_bytes = (work2 / "inventory.json").read_bytes()
        inventory2 = read(work2 / "inventory.json")
        inventory2["sources_digest"] = "f" * 64
        write(work2 / "inventory.json", inventory2)
        rejected = run(["check", "--workspace", str(work2)], 1)
        assert any("inventory was modified outside init/confirm" in e for e in errors_of(rejected)), rejected
        (work2 / "inventory.json").write_bytes(inventory_bytes)
        passed.append("audit-chain, comparison and inventory tamper detected by check")

        # 14. 确定性：重复 build 字节一致
        work3 = Path(temporary) / "ws3"
        init(work3)
        confirm(work3)
        build(ws=work3)
        first = hashlib.sha256((work3 / "comparison.json").read_bytes()).hexdigest()
        build(ws=work3)
        assert first == hashlib.sha256((work3 / "comparison.json").read_bytes()).hexdigest()
        passed.append("repeat build byte-identical")

        # 15. 空输入：空来源 + 空记录 → 合法空交付；非空来源 + 空记录 → 诚实空表
        empty_sources = {"project_id": "synthetic-empty", "sources": []}
        write(Path(temporary) / "empty-sources.json", empty_sources)
        write(Path(temporary) / "empty-entries.json", [])
        ws_empty = Path(temporary) / "ws-empty"
        init(ws_empty, Path(temporary) / "empty-sources.json")
        confirm(ws_empty)
        built = build(Path(temporary) / "empty-entries.json", ws=ws_empty)
        assert built["entry_count"] == 0
        run(["check", "--workspace", str(ws_empty)])
        ws_empty2 = Path(temporary) / "ws-empty2"
        init(ws_empty2)
        confirm(ws_empty2)
        built = build(Path(temporary) / "empty-entries.json", ws=ws_empty2)
        assert built["entry_count"] == 0
        empty_comparison = read(ws_empty2 / "comparison.json")
        assert empty_comparison["uncertainty"], empty_comparison
        run(["check", "--workspace", str(ws_empty2)])
        passed.append("empty inputs produce honest empty deliveries")

        # 16. 坏路径/坏参数：不存在的文件、坏 JSON、非有限数值
        run(["init", "--sources", str(Path(temporary) / "nope.json"), "--out", str(Path(temporary) / "ws-x"), "--actor", "owner"], 1)
        run(["build", "--workspace", str(Path(temporary) / "no-ws"), "--entries", str(entries_path), "--actor", "owner"], 1)
        (Path(temporary) / "broken.json").write_text("{not json", encoding="utf-8")
        run(["init", "--sources", str(Path(temporary) / "broken.json"), "--out", str(Path(temporary) / "ws-y"), "--actor", "owner"], 1)
        bad = copy.deepcopy(base_entries)
        bad[0]["value"] = "12.5"
        write(Path(temporary) / "string-value.json", bad)
        rejected = build(Path(temporary) / "string-value.json", expected=1)
        assert any("finite number" in e for e in errors_of(rejected)), rejected
        passed.append("bad paths, broken JSON and non-numeric value rejected")

        # 17. 模块级：换算因子与数字边界函数
        assert module.UNIT_LOOKUP["ng/mL"][2] == 1e-3
        assert module.number_in_quote(12.5, "was 12.50 mg/L") is True
        assert module.number_in_quote(12.5, "was 112.5 mg/L") is False
        assert module.number_in_quote(45, "45 min") is True
        passed.append("unit factors and number-boundary matcher unit checks")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
