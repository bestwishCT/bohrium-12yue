#!/usr/bin/env python3
"""Synthetic regression for the 4.2 classification/naming/dedup skill. Standard library only."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/classify.py"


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
        "required": ["case_id", "status", "documents", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "documents": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["doc_id", "category", "target_path", "rationale"],
                    "properties": {
                        "doc_id": {"type": "string"},
                        "category": {"type": "string"},
                        "target_path": {"type": "string", "minLength": 1},
                        "rationale": {"type": "string", "minLength": 1},
                    },
                },
            },
            "uncertainty": {"type": "array"},
        },
    }


def documents():
    long_title = "Additive engineering for perovskite solar cells: a comprehensive review of strategies part "
    return [
        {"doc_id": "D1", "filename": "paper_final.pdf", "title": "Perovskite solar cells with additive engineering",
         "authors": ["Zhang Wei", "Li Na"], "year": 2024, "doi": "10.1000/demo.2024", "type": "journal",
         "content": "Published version text about perovskite solar cells and additive engineering."},
        {"doc_id": "D2", "filename": "paper_preprint.pdf", "title": "Perovskite solar cells with additive engineering",
         "authors": ["Zhang Wei", "Li Na"], "year": 2023, "doi": "10.1000/demo.2024", "type": "preprint",
         "content": "Preprint version text about perovskite solar cells, earlier analysis."},
        {"doc_id": "D3", "filename": "download (1).pdf", "title": "Perovskite solar cells with additive engineering",
         "authors": ["Zhang Wei", "Li Na"], "year": 2024, "doi": "10.1000/demo.2024", "type": "journal",
         "content": "Published version text about perovskite solar cells and additive engineering."},
        {"doc_id": "D4", "filename": "数据 原始#1.csv", "title": "XRD raw patterns for perovskite films",
         "type": "dataset", "content": "xrd,counts\n30,120\n"},
        {"doc_id": "D5", "filename": "review_a.pdf", "title": long_title + "alpha",
         "authors": ["Zhang Wei"], "year": 2024, "type": "review", "content": "Review text alpha about additive strategies."},
        {"doc_id": "D6", "filename": "review_b.pdf", "title": long_title + "beta",
         "authors": ["Zhang Wei"], "year": 2024, "type": "review", "content": "Review text beta about additive strategies."},
    ]


def name_fields(author, year):
    return {
        "first_author": {"value": author, "field": "authors", "quote": author} if author else {"value": None, "field": "", "quote": ""},
        "year": {"value": year, "field": "year", "quote": year} if year else {"value": None, "field": "", "quote": ""},
    }


def decisions():
    return [
        {"doc_id": "D1", "category": "太阳能电池",
         "category_evidence": {"field": "title", "quote": "Perovskite solar cells"},
         "tags": [{"tag": "perovskite", "field": "title", "quote": "Perovskite"},
                  {"tag": "additive engineering", "field": "content", "quote": "additive engineering"}],
         "name_fields": name_fields("Zhang Wei", "2024"),
         "duplicate_action": "canonical", "version_kind": "published", "canonical_doc_id": "D1",
         "rationale": "正式版期刊论文，作为该作品规范副本", "uncertainty": []},
        {"doc_id": "D2", "category": "太阳能电池",
         "category_evidence": {"field": "title", "quote": "Perovskite solar cells"},
         "tags": [{"tag": "perovskite", "field": "title", "quote": "Perovskite"}],
         "name_fields": name_fields("Zhang Wei", "2023"),
         "duplicate_action": "variant", "version_kind": "preprint", "canonical_doc_id": "D1",
         "rationale": "同 DOI 预印本，归档保留版本链", "uncertainty": []},
        {"doc_id": "D3", "category": "太阳能电池",
         "category_evidence": {"field": "title", "quote": "Perovskite solar cells"},
         "tags": [{"tag": "perovskite", "field": "title", "quote": "Perovskite"}],
         "name_fields": name_fields("Zhang Wei", "2024"),
         "duplicate_action": "variant", "version_kind": "published", "canonical_doc_id": "D1",
         "rationale": "内容哈希与 D1 完全一致的重复下载，归档不删除", "uncertainty": []},
        {"doc_id": "D4", "category": "表征数据",
         "category_evidence": {"field": "title", "quote": "XRD raw patterns"},
         "tags": [{"tag": "XRD", "field": "content", "quote": "xrd"}],
         "name_fields": name_fields(None, None),
         "duplicate_action": "unique", "version_kind": "unknown", "canonical_doc_id": "D4",
         "rationale": "数据集，作者年份缺失按 NA 降级命名", "uncertainty": ["作者与年份缺失，未补造"]},
        {"doc_id": "D5", "category": "综述",
         "category_evidence": {"field": "content", "quote": "Review text alpha"},
         "tags": [{"tag": "additive strategies", "field": "content", "quote": "additive strategies"}],
         "name_fields": name_fields("Zhang Wei", "2024"),
         "duplicate_action": "unique", "version_kind": "unknown", "canonical_doc_id": "D5",
         "rationale": "独立综述 alpha", "uncertainty": []},
        {"doc_id": "D6", "category": "综述",
         "category_evidence": {"field": "content", "quote": "Review text beta"},
         "tags": [{"tag": "additive strategies", "field": "content", "quote": "additive strategies"}],
         "name_fields": name_fields("Zhang Wei", "2024"),
         "duplicate_action": "unique", "version_kind": "unknown", "canonical_doc_id": "D6",
         "rationale": "独立综述 beta，标题前缀相同但内容不同", "uncertainty": []},
    ]


def final_result(inventory, plan):
    return {
        "case_id": inventory["case_id"],
        "status": "complete",
        "documents": [
            {"doc_id": entry["doc_id"], "category": entry["category"], "target_path": entry["target_path"],
             "duplicate_action": entry["duplicate_action"], "rationale": entry["rationale"],
             "evidence": [entry["category_evidence"]["quote"]]}
            for entry in plan["entries"]
        ],
        "uncertainty": ["D4 作者与年份缺失，命名降级为 NA"],
    }


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        docs = documents()
        case = {"case_id": "synthetic-classify-001", "output_contract": contract(),
                "taxonomy": ["太阳能电池", "表征数据", "综述"], "documents": docs}
        write(work / "case.json", case)
        src = work / "src"
        src.mkdir()
        for doc in docs:
            (src / doc["filename"]).write_text(doc["content"], encoding="utf-8")
        extracted = run(["extract", "--case", str(work / "case.json"), "--out", str(work / "scan"), "--root", str(src)])
        assert extracted["document_count"] == 6 and extracted["exact_duplicate_groups"] == 1 and extracted["identity_groups"] == 1, extracted
        inventory_path = work / "scan/inventory.json"
        inventory = read(inventory_path)
        by_id = {item["doc_id"]: item for item in inventory["documents"]}
        assert by_id["D1"]["exact_duplicate_group"] == by_id["D3"]["exact_duplicate_group"] != ""
        assert not by_id["D5"]["identity_group"] and not by_id["D6"]["identity_group"]
        assert by_id["D4"]["metadata_missing"] == ["first_author", "year"]
        assert by_id["D1"]["content_sha256"] == hashlib.sha256(docs[0]["content"].encode("utf-8")).hexdigest()
        passed.append("extract: hash dedup independent of filename, DOI identity group, missing fields flagged")

        base_decisions = decisions()
        write(work / "decisions.json", base_decisions)
        run(["organize", "--inventory", str(inventory_path), "--decisions", str(work / "decisions.json"), "--out", str(work / "plan.json")], 1)
        passed.append("unverified documents block organize")

        inventory["documents_verified"] = True
        write(inventory_path, inventory)
        organized = run(["organize", "--inventory", str(inventory_path), "--decisions", str(work / "decisions.json"), "--out", str(work / "plan.json")])
        plan = read(work / "plan.json")
        entries = {entry["doc_id"]: entry for entry in plan["entries"]}
        assert entries["D4"]["target_path"] == "表征数据/NA-NA-XRD-raw-patterns-for-perovskite-films.csv", entries["D4"]
        assert entries["D2"]["target_path"].startswith("_archive/太阳能电池/")
        assert entries["D3"]["target_path"].startswith("_archive/太阳能电池/")
        assert organized["summary"]["collision_count"] == 1
        assert entries["D5"]["target_path"] != entries["D6"]["target_path"]
        assert entries["D6"]["target_path"].endswith("-2.pdf")
        assert not any(ch in entries["D4"]["target_path"] for ch in '#\\:*?"<>|')
        first_bytes = (work / "plan.json").read_bytes()
        run(["organize", "--inventory", str(inventory_path), "--decisions", str(work / "decisions.json"), "--out", str(work / "plan.json")])
        assert (work / "plan.json").read_bytes() == first_bytes
        passed.append("organize: NA degradation, version archiving, deterministic collision suffix, byte-identical rerun")

        def reject(mutate, needle):
            bad = copy.deepcopy(base_decisions)
            mutate(bad)
            write(work / "bad-decisions.json", bad)
            rejected = run(["organize", "--inventory", str(inventory_path), "--decisions", str(work / "bad-decisions.json"), "--out", str(work / "bad-plan.json")], 1)
            assert any(needle in message for message in rejected["errors"]), (needle, rejected)

        reject(lambda d: d[0]["name_fields"]["year"].update(quote="1999"), "not found verbatim")
        reject(lambda d: d[0]["name_fields"]["first_author"].update(quote="Li Na"), "value must appear inside its evidence quote")
        reject(lambda d: d[3]["name_fields"]["first_author"].update(value="Unknown Lab"), "do not invent it")
        reject(lambda d: d[0].update(category="量子计算"), "outside the task taxonomy")
        reject(lambda d: d[0]["tags"][0].update(quote="quantum dots"), "not found verbatim")
        reject(lambda d: d.pop(), "missing decisions: D6")
        reject(lambda d: d[1].update(canonical_doc_id="D4"), "share an exact-hash or identity group")
        reject(lambda d: d[1].update(version_kind="unknown"), "explicit version_kind")
        reject(lambda d: d[2].update(duplicate_action="unreviewed"), "remains unreviewed")
        reject(lambda d: d[0]["tags"].clear(), "at least one tag")
        passed.append("fabricated metadata/tags, out-of-taxonomy category, 漏项, bad variant and unreviewed duplicates rejected")

        dest = work / "organized"
        applied = run(["apply", "--plan", str(work / "plan.json"), "--root", str(src), "--dest", str(dest), "--out", str(work / "log.json")])
        assert applied["summary"] == {"planned_count": 6, "copied": 6, "already_present": 0, "failed": 0}, applied
        for entry in read(work / "log.json")["entries"]:
            assert hashlib.sha256((dest / entry["target"]).read_bytes()).hexdigest() == entry["sha256_expected"]
        rerun = run(["apply", "--plan", str(work / "plan.json"), "--root", str(src), "--dest", str(dest), "--out", str(work / "log.json")])
        assert rerun["summary"]["already_present"] == 6 and rerun["summary"]["copied"] == 0
        passed.append("apply: hash-verified batch organization, idempotent rerun")

        guarded = work / "guarded"
        target = guarded / entries["D1"]["target_path"]
        target.parent.mkdir(parents=True)
        target.write_text("DIFFERENT EXISTING CONTENT", encoding="utf-8")
        run(["apply", "--plan", str(work / "plan.json"), "--root", str(src), "--dest", str(guarded), "--out", str(work / "guarded-log.json")])
        guarded_log = read(work / "guarded-log.json")
        d1_log = next(e for e in guarded_log["entries"] if e["doc_id"] == "D1")
        assert d1_log["status"] == "failed" and "refusing to overwrite" in d1_log["error"]
        assert target.read_text(encoding="utf-8") == "DIFFERENT EXISTING CONTENT"
        assert guarded_log["status"] == "partial"
        passed.append("existing different-content destination never overwritten; failure recorded honestly")

        stale = work / "stale-src"
        stale.mkdir()
        for doc in docs:
            (stale / doc["filename"]).write_text(doc["content"], encoding="utf-8")
        (stale / docs[0]["filename"]).write_text("tampered after extract", encoding="utf-8")
        run(["apply", "--plan", str(work / "plan.json"), "--root", str(stale), "--dest", str(work / "stale-dest"), "--out", str(work / "stale-log.json")])
        stale_log = read(work / "stale-log.json")
        assert next(e for e in stale_log["entries"] if e["doc_id"] == "D1")["error"].startswith("source hash changed")
        passed.append("source changed after extract is detected and refused")

        result = final_result(inventory, plan)
        write(work / "result.json", result)
        checked = run(["check", "--inventory", str(inventory_path), "--plan", str(work / "plan.json"), "--result", str(work / "result.json"), "--log", str(work / "log.json")])
        assert checked["status"] == "checked", checked
        passed.append("valid contract-bound result accepted")

        dropped = copy.deepcopy(result)
        dropped["documents"] = dropped["documents"][:-1]
        write(work / "dropped.json", dropped)
        rejected = run(["check", "--inventory", str(inventory_path), "--plan", str(work / "plan.json"), "--result", str(work / "dropped.json"), "--log", str(work / "log.json")], 1)
        assert any("covers 5 of 6" in message for message in rejected["errors"]), rejected
        wrong_category = copy.deepcopy(result)
        wrong_category["documents"][0]["category"] = "综述"
        write(work / "wrong-category.json", wrong_category)
        rejected = run(["check", "--inventory", str(inventory_path), "--plan", str(work / "plan.json"), "--result", str(work / "wrong-category.json"), "--log", str(work / "log.json")], 1)
        assert any("category mismatch" in message for message in rejected["errors"]), rejected
        no_evidence = copy.deepcopy(result)
        no_evidence["documents"][0]["evidence"] = ["paraphrased, not a quote"]
        write(work / "no-evidence.json", no_evidence)
        rejected = run(["check", "--inventory", str(inventory_path), "--plan", str(work / "plan.json"), "--result", str(work / "no-evidence.json"), "--log", str(work / "log.json")], 1)
        assert any("no verbatim evidence quote" in message for message in rejected["errors"]), rejected
        partial = copy.deepcopy(result)
        partial["status"] = "partial"
        write(work / "partial.json", partial)
        run(["check", "--inventory", str(inventory_path), "--plan", str(work / "plan.json"), "--result", str(work / "partial.json"), "--log", str(work / "log.json")], 1)
        rejected = run(["check", "--inventory", str(inventory_path), "--plan", str(work / "plan.json"), "--result", str(work / "result.json"), "--log", str(work / "guarded-log.json")], 1)
        assert any("claims complete" in message for message in rejected["errors"]), rejected
        passed.append("result 漏项, category drift, paraphrased evidence, partial status and complete-with-failures rejected")

        empty_case = {"case_id": "synthetic-classify-empty", "output_contract": contract(), "taxonomy": ["综述"], "documents": []}
        write(work / "empty-case.json", empty_case)
        empty = run(["extract", "--case", str(work / "empty-case.json"), "--out", str(work / "empty")])
        assert empty["document_count"] == 0
        empty_inventory = read(work / "empty/inventory.json")
        empty_inventory["documents_verified"] = True
        write(work / "empty/inventory.json", empty_inventory)
        run(["organize", "--inventory", str(work / "empty/inventory.json"), "--decisions", str(work / "empty/decisions.template.json"), "--out", str(work / "empty/plan.json")])
        empty_plan = read(work / "empty/plan.json")
        write(work / "empty/result.json", final_result(empty_inventory, empty_plan))
        run(["check", "--inventory", str(work / "empty/inventory.json"), "--plan", str(work / "empty/plan.json"), "--result", str(work / "empty/result.json")])
        passed.append("empty batch produces valid honest empty delivery")

        run(["extract", "--case", str(work / "case.json"), "--out", str(work / "bad-path"), "--documents-path", "$.nope"], 2)
        run(["extract", "--case", str(work / "case.json"), "--out", str(work / "bad-path"), "--documents-path", "documents"], 2)
        passed.append("bad or nonexistent documents path rejected")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
