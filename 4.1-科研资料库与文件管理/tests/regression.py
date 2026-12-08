#!/usr/bin/env python3
"""Synthetic regression for the 4.1 research library skill. Standard library only."""
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/library.py"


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


def contract():
    return {
        "type": "object",
        "required": ["case_id", "status", "files", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "files": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["file_id", "action"],
                    "properties": {
                        "file_id": {"type": "string"},
                        "action": {"type": "string", "enum": ["ingest", "duplicate", "skip"]},
                    },
                },
            },
            "uncertainty": {"type": "array"},
        },
    }


def build_tree(src):
    contents = {
        "PRJ01-2024_光谱数据.csv": "wavelength,intensity\n400,12.5\n",
        "copy of data.csv": "wavelength,intensity\n400,12.5\n",
        "分析稿_v1.md": "# 分析稿\n第一版结论：峰位在 400 nm。\n",
        "分析稿_v2.md": "# 分析稿\n第二版结论：峰位修正为 405 nm。\n",
        "深层/仪器 原始#1.dat": "RAW-DEVICE-XRD-0001\n",
        "locked.bin": "restricted instrument export\n",
    }
    for rel, text in contents.items():
        target = src / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    os.chmod(src / "locked.bin", 0)
    return contents


def base_plan(inventory):
    ids = {entry["relpath"]: entry["file_id"] for entry in inventory["files"]}
    csv_id = ids["PRJ01-2024_光谱数据.csv"]
    v1 = ids["分析稿_v1.md"]
    v2 = ids["分析稿_v2.md"]
    return {"files": [
        {"file_id": csv_id, "action": "ingest", "target_path": "PRJ01/2024/data/光谱数据.csv",
         "metadata": {"project": {"value": "PRJ01", "source": "filename", "evidence": "PRJ01"},
                      "year": {"value": "2024", "source": "filename", "evidence": "2024"},
                      "instrument": {"value": None, "source": "missing", "evidence": ""}}},
        {"file_id": ids["copy of data.csv"], "action": "duplicate", "canonical_file_id": csv_id},
        {"file_id": v1, "action": "ingest", "target_path": "PRJ01/2024/analysis/分析稿_v1.md", "metadata": {}},
        {"file_id": v2, "action": "ingest", "target_path": "PRJ01/2024/analysis/分析稿_v2.md",
         "version_of": v1, "version_note": "峰位由 400 nm 修正为 405 nm", "metadata": {}},
        {"file_id": ids["深层/仪器 原始#1.dat"], "action": "ingest", "target_path": "PRJ01/2024/raw/仪器原始1.dat", "metadata": {}},
        {"file_id": ids["locked.bin"], "action": "skip", "skip_reason": "permission denied: cannot read source file"},
    ]}


def final_result(inventory, log):
    actions = {entry["file_id"]: entry["action"] for entry in log["entries"]}
    return {
        "case_id": inventory["case_id"],
        "status": "complete",
        "files": [{"file_id": entry["file_id"], "relpath": entry["relpath"], "sha256": entry["sha256"],
                   "action": actions[entry["file_id"]]} for entry in inventory["files"]],
        "uncertainty": ["locked.bin 无读取权限，未入库，已记录跳过原因"],
    }


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        src = work / "src"
        src.mkdir()
        build_tree(src)
        case = {"case_id": "synthetic-library-001", "output_contract": contract()}
        write(work / "case.json", case)
        scanned = run(["scan", "--root", str(src), "--out", str(work / "scan"), "--case", str(work / "case.json")])
        assert scanned["file_count"] == 6 and scanned["unreadable_count"] == 1, scanned
        inventory_path = work / "scan/inventory.json"
        inventory = read(inventory_path)
        by_rel = {entry["relpath"]: entry for entry in inventory["files"]}
        assert by_rel["PRJ01-2024_光谱数据.csv"]["duplicate_group_id"] == by_rel["copy of data.csv"]["duplicate_group_id"] != ""
        assert by_rel["分析稿_v1.md"]["version_candidate_group"] == by_rel["分析稿_v2.md"]["version_candidate_group"] != ""
        assert not by_rel["分析稿_v1.md"]["duplicate_group_id"]
        assert by_rel["locked.bin"]["readable"] is False and "PermissionError" in by_rel["locked.bin"]["error"]
        passed.append("scan: content-hash duplicates, version candidates and unreadable file recorded honestly")

        plan = base_plan(inventory)
        write(work / "plan.json", plan)
        dest = work / "library"
        run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "plan.json"), "--dest", str(dest), "--out", str(work / "log.json")], 1)
        passed.append("unverified scan blocks apply")

        inventory["scan_verified"] = True
        write(inventory_path, inventory)
        applied = run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "plan.json"), "--dest", str(dest), "--out", str(work / "log.json")])
        assert applied["summary"] == {"input_count": 6, "logged_count": 6, "copied": 4, "already_present": 0, "duplicate_recorded": 1, "skipped": 1, "failed": 0}, applied
        log = read(work / "log.json")
        for entry in log["entries"]:
            if entry["status"] == "copied":
                copied = hashlib.sha256((dest / entry["target"]).read_bytes()).hexdigest()
                assert copied == entry["sha256_expected"] == entry["sha256_after"]
        assert not (dest / "PRJ01/2024/data/copy of data.csv").exists()
        passed.append("apply: hash-verified ingestion, duplicate alias recorded without copy, honest skip")

        def tree_state(root):
            return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in sorted(root.rglob("*")) if p.is_file()}

        before = tree_state(dest)
        rerun = run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "plan.json"), "--dest", str(dest), "--out", str(work / "log.json")])
        assert rerun["summary"]["already_present"] == 4 and rerun["summary"]["copied"] == 0
        assert tree_state(dest) == before
        third = run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "plan.json"), "--dest", str(dest), "--out", str(work / "log3.json")])
        assert (work / "log3.json").read_bytes() == (work / "log.json").read_bytes()
        passed.append("re-apply is idempotent: library unchanged, repeat logs byte-identical")

        for bad_target in ("../escape.csv", "/tmp/escape.csv", "a/../../b.csv", "C:/x.csv"):
            bad = copy.deepcopy(plan)
            bad["files"][0]["target_path"] = bad_target
            write(work / "bad-path.json", bad)
            rejected = run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "bad-path.json"), "--dest", str(dest), "--out", str(work / "bad-log.json")], 1)
            assert any("target_path" in message for message in rejected["errors"]), rejected
        assert not (work / "escape.csv").exists()
        passed.append("path traversal, absolute and drive paths rejected")

        missing = copy.deepcopy(plan)
        missing["files"] = missing["files"][:-1]
        write(work / "missing.json", missing)
        rejected = run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "missing.json"), "--dest", str(dest), "--out", str(work / "bad-log.json")], 1)
        assert any("missing plan entries" in message for message in rejected["errors"]), rejected
        passed.append("dropped file (漏项) rejected: full coverage enforced")

        collision = copy.deepcopy(plan)
        collision["files"][2]["target_path"] = collision["files"][0]["target_path"]
        write(work / "collision.json", collision)
        rejected = run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "collision.json"), "--dest", str(dest), "--out", str(work / "bad-log.json")], 1)
        assert any("collision" in message for message in rejected["errors"]), rejected
        passed.append("two files mapped to one target rejected")

        guarded = work / "guarded"
        (guarded / "PRJ01/2024/data").mkdir(parents=True)
        (guarded / "PRJ01/2024/data/光谱数据.csv").write_text("OLD DIFFERENT CONTENT", encoding="utf-8")
        rejected = run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "plan.json"), "--dest", str(guarded), "--out", str(work / "bad-log.json")], 1)
        assert any("refusing to overwrite" in message for message in rejected["errors"]), rejected
        assert (guarded / "PRJ01/2024/data/光谱数据.csv").read_text(encoding="utf-8") == "OLD DIFFERENT CONTENT"
        passed.append("existing different-content destination never overwritten")

        fabricated = copy.deepcopy(plan)
        fabricated["files"][0]["metadata"]["project"] = {"value": "PRJ99", "source": "filename", "evidence": "PRJ99"}
        write(work / "fabricated.json", fabricated)
        rejected = run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "fabricated.json"), "--dest", str(dest), "--out", str(work / "bad-log.json")], 1)
        assert any("not found verbatim" in message for message in rejected["errors"]), rejected
        invented = copy.deepcopy(plan)
        invented["files"][0]["metadata"]["instrument"] = {"value": "XRD-9000", "source": "missing", "evidence": ""}
        write(work / "invented.json", invented)
        rejected = run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "invented.json"), "--dest", str(dest), "--out", str(work / "bad-log.json")], 1)
        assert any("do not invent values" in message for message in rejected["errors"]), rejected
        passed.append("fabricated metadata evidence and invented missing values rejected")

        ids = {entry["relpath"]: entry["file_id"] for entry in inventory["files"]}
        wrong_dup = copy.deepcopy(plan)
        wrong_dup["files"][1]["canonical_file_id"] = ids["分析稿_v1.md"]
        write(work / "wrong-dup.json", wrong_dup)
        rejected = run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "wrong-dup.json"), "--dest", str(dest), "--out", str(work / "bad-log.json")], 1)
        assert any("identical content hash" in message for message in rejected["errors"]), rejected
        skipped_canonical = copy.deepcopy(plan)
        skipped_canonical["files"][0] = {"file_id": ids["PRJ01-2024_光谱数据.csv"], "action": "skip", "skip_reason": "lazy"}
        write(work / "skip-canonical.json", skipped_canonical)
        rejected = run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "skip-canonical.json"), "--dest", str(dest), "--out", str(work / "bad-log.json")], 1)
        assert any("must be ingested" in message for message in rejected["errors"]), rejected
        passed.append("duplicate must share hash with an ingested canonical")

        for mutate, needle in (
            (lambda p: p["files"][3].update(version_of=p["files"][3]["file_id"]), "itself"),
            (lambda p: p["files"][2].update(version_of=p["files"][3]["file_id"], version_note="cyclic"), "cycle"),
            (lambda p: p["files"][0].update(version_of=ids["copy of data.csv"], version_note="same content"), "duplicate, not a version"),
        ):
            bad = copy.deepcopy(plan)
            mutate(bad)
            write(work / "bad-version.json", bad)
            rejected = run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "bad-version.json"), "--dest", str(dest), "--out", str(work / "bad-log.json")], 1)
            assert any(needle in message for message in rejected["errors"]), (needle, rejected)
        passed.append("version self-reference, cycles and same-hash pseudo-versions rejected")

        unreadable_ingest = copy.deepcopy(plan)
        unreadable_ingest["files"][5] = {"file_id": ids["locked.bin"], "action": "ingest", "target_path": "x/locked.bin"}
        write(work / "unreadable.json", unreadable_ingest)
        rejected = run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "unreadable.json"), "--dest", str(dest), "--out", str(work / "bad-log.json")], 1)
        assert any("unreadable file must be skipped" in message for message in rejected["errors"]), rejected
        no_reason = copy.deepcopy(plan)
        no_reason["files"][5]["skip_reason"] = ""
        write(work / "no-reason.json", no_reason)
        run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "no-reason.json"), "--dest", str(dest), "--out", str(work / "bad-log.json")], 1)
        passed.append("unreadable ingest and reasonless skip rejected")

        run(["manifest", "--root", str(dest), "--out", str(work / "manifest.json")])
        verified = run(["verify", "--manifest", str(work / "manifest.json"), "--root", str(dest)])
        assert verified["status"] == "ok" and verified["checked"] == 4
        corrupted = dest / "PRJ01/2024/analysis/分析稿_v1.md"
        original = corrupted.read_text(encoding="utf-8")
        corrupted.write_text(original + "tampered\n", encoding="utf-8")
        rejected = run(["verify", "--manifest", str(work / "manifest.json"), "--root", str(dest)], 1)
        assert rejected["hash_mismatch"] == ["PRJ01/2024/analysis/分析稿_v1.md"], rejected
        corrupted.write_text(original, encoding="utf-8")
        (dest / "PRJ01/2024/raw/仪器原始1.dat").unlink()
        rejected = run(["verify", "--manifest", str(work / "manifest.json"), "--root", str(dest)], 1)
        assert rejected["missing"] == ["PRJ01/2024/raw/仪器原始1.dat"], rejected
        run(["apply", "--inventory", str(inventory_path), "--plan", str(work / "plan.json"), "--dest", str(dest), "--out", str(work / "log.json")])
        passed.append("archive manifest verify detects corruption and missing files; recovery re-copies")

        result = final_result(inventory, read(work / "log.json"))
        write(work / "result.json", result)
        checked = run(["check", "--inventory", str(inventory_path), "--log", str(work / "log.json"), "--result", str(work / "result.json")])
        assert checked["status"] == "checked", checked
        passed.append("valid contract-bound result accepted")

        dropped = copy.deepcopy(result)
        dropped["files"] = dropped["files"][:-1]
        write(work / "dropped.json", dropped)
        rejected = run(["check", "--inventory", str(inventory_path), "--log", str(work / "log.json"), "--result", str(work / "dropped.json")], 1)
        assert any("no traceable identifier" in message for message in rejected["errors"]), rejected
        partial = copy.deepcopy(result)
        partial["status"] = "partial"
        write(work / "partial.json", partial)
        run(["check", "--inventory", str(inventory_path), "--log", str(work / "log.json"), "--result", str(work / "partial.json")], 1)
        failed_log = read(work / "log.json")
        failed_log["entries"][0]["status"] = "failed"
        failed_log["entries"][0]["error"] = "disk full"
        write(work / "failed-log.json", failed_log)
        rejected = run(["check", "--inventory", str(inventory_path), "--log", str(work / "failed-log.json"), "--result", str(work / "result.json")], 1)
        assert any("claims complete" in message for message in rejected["errors"]), rejected
        passed.append("result 漏项, partial status and complete-with-failures all rejected")

        empty_src = work / "empty-src"
        empty_src.mkdir()
        empty_case = {"case_id": "synthetic-library-empty", "output_contract": contract()}
        write(work / "empty-case.json", empty_case)
        empty_scan = run(["scan", "--root", str(empty_src), "--out", str(work / "empty"), "--case", str(work / "empty-case.json")])
        assert empty_scan["file_count"] == 0
        empty_inventory = read(work / "empty/inventory.json")
        empty_inventory["scan_verified"] = True
        write(work / "empty/inventory.json", empty_inventory)
        write(work / "empty/plan.json", {"files": []})
        run(["apply", "--inventory", str(work / "empty/inventory.json"), "--plan", str(work / "empty/plan.json"), "--dest", str(work / "empty-library"), "--out", str(work / "empty/log.json")])
        write(work / "empty/result.json", {"case_id": "synthetic-library-empty", "status": "complete", "files": [], "uncertainty": ["输入目录为空"]})
        run(["check", "--inventory", str(work / "empty/inventory.json"), "--log", str(work / "empty/log.json"), "--result", str(work / "empty/result.json")])
        passed.append("empty input produces valid honest empty delivery")

        run(["scan", "--root", str(src), "--out", str(work / "bad-max"), "--max-bytes", "0"], 2)
        run(["scan", "--root", str(work / "does-not-exist"), "--out", str(work / "bad-root")], 2)
        passed.append("zero max-bytes and nonexistent root rejected")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
