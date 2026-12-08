#!/usr/bin/env python3
"""Synthetic regression for the 4.4 annotation-to-knowledge skill. Standard library only."""
import copy
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/notes.py"

PAPER_TEXT = "钙钛矿太阳能电池的效率达到 24.5%。\f氯化甲胺添加剂改善钙钛矿薄膜的结晶质量。\f老化测试在 65 摄氏度下进行。"
V2_TEXT = "器件 A 修订稿：效率复核为 24.1%。"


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
        "required": ["case_id", "status", "notes", "uncertainty"],
        "properties": {
            "case_id": {"type": "string"},
            "status": {"type": "string", "enum": ["complete"]},
            "notes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["note_id", "kind", "claim"],
                    "properties": {
                        "note_id": {"type": "string"},
                        "kind": {"type": "string", "enum": ["question", "method", "conclusion", "reusable_point", "open_doubt"]},
                        "claim": {"type": "string", "minLength": 1},
                    },
                },
            },
            "uncertainty": {"type": "array"},
        },
    }


def build_materials(root):
    files = {
        "papers/paper-a.txt": PAPER_TEXT,
        "papers/zz-copy.txt": PAPER_TEXT,
        "papers/paper-a_v2.txt": V2_TEXT,
        "locked.txt": "restricted content\n",
    }
    for rel, text in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    os.chmod(root / "locked.txt", 0)


def annotations():
    return {"annotations": [
        {"annotation_id": "A1", "file": "papers/paper-a.txt", "page": 1, "type": "highlight", "color": "yellow",
         "quote": "钙钛矿太阳能电池的效率达到 24.5%", "comment": "关键指标"},
        {"annotation_id": "A2", "file": "papers/paper-a.txt", "page": 2, "type": "underline", "color": "green",
         "quote": "氯化甲胺添加剂改善钙钛矿薄膜的结晶质量", "comment": "方法要点"},
        {"annotation_id": "A3", "file": "papers/zz-copy.txt", "page": 2, "type": "margin_note", "color": "",
         "quote": "改善钙钛矿薄膜的结晶质量", "comment": "副本上的批注"},
        {"annotation_id": "A4", "file": "papers/paper-a.txt", "page": 3, "type": "handwritten", "color": "red",
         "quote": "65 摄氏度", "comment": "待验证"},
        {"annotation_id": "A5", "file": "papers/paper-a.txt", "page": 1, "type": "highlight", "color": "yellow",
         "quote": "氯化甲胺添加剂", "comment": "锚点错位的批注"},
        {"annotation_id": "A6", "file": "papers/paper-a.txt", "page": 1, "type": "highlight", "color": "yellow",
         "quote": "效率达到 99%", "comment": "编造的批注"},
        {"annotation_id": "A7", "file": "locked.txt", "page": 1, "type": "highlight", "color": "yellow",
         "quote": "restricted", "comment": "无权限文件上的批注"},
        {"annotation_id": "A8", "file": "papers/paper-a_v2.txt", "page": 1, "type": "highlight", "color": "blue",
         "quote": "效率复核为 24.1%", "comment": "修订版批注"},
    ]}


def notes_doc():
    return {
        "notes": [
            {"note_id": "N1", "kind": "conclusion", "title": "效率指标",
             "claim": "电池效率达到百分之二十四点五", "annotation_ids": ["A1"],
             "evidence": [{"annotation_id": "A1", "quote": "效率达到 24.5%"}]},
            {"note_id": "N2", "kind": "method", "title": "添加剂方法",
             "claim": "氯化甲胺添加剂用于改善结晶质量", "annotation_ids": ["A2", "A3"],
             "evidence": [{"annotation_id": "A2", "quote": "氯化甲胺添加剂"},
                          {"annotation_id": "A3", "quote": "改善钙钛矿薄膜的结晶质量"}]},
            {"note_id": "N3", "kind": "open_doubt", "title": "老化条件",
             "claim": "老化温度条件需复核", "annotation_ids": ["A4"],
             "evidence": [{"annotation_id": "A4", "quote": "65 摄氏度"}]},
        ],
        "links": [
            {"from_note": "N1", "to_note": "N2", "entity": "钙钛矿",
             "from_quote": "钙钛矿太阳能电池的效率达到 24.5%",
             "to_quote": "氯化甲胺添加剂改善钙钛矿薄膜的结晶质量"},
        ],
        "parked": [
            {"annotation_id": "A5", "reason": "anchor_mismatch：引文实际在第 2 页，待人工校正锚点"},
            {"annotation_id": "A6", "reason": "quote_not_in_document：原文无此句，疑似编造，待人工确认"},
            {"annotation_id": "A7", "reason": "文件无读取权限，无法核对锚点"},
            {"annotation_id": "A8", "reason": "修订版批注与主版本数值冲突，版本关系未裁定前单独搁置"},
        ],
    }


def final_result(inventory, store):
    return {
        "case_id": inventory["case_id"],
        "status": "complete",
        "notes": [
            {"note_id": note["note_id"], "kind": note["kind"], "claim": note["claim"],
             "annotation_ids": list(note["annotation_ids"]),
             "evidence": [proof["quote"] for proof in note["evidence"]],
             "sources": copy.deepcopy(note["sources"])}
            for note in store["notes"]
        ],
        "links": copy.deepcopy(store["links"]),
        "parked": copy.deepcopy(store["parked"]),
        "uncertainty": ["A5 锚点错位、A6 疑似编造、A7 无权限、A8 版本冲突均已搁置并记录原因"],
    }


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        materials = work / "materials"
        materials.mkdir()
        build_materials(materials)
        case = {"case_id": "synthetic-notes-001", "output_contract": contract()}
        write(work / "case.json", case)
        write(work / "annotations.json", annotations())
        extracted = run(["extract", "--annotations", str(work / "annotations.json"), "--root", str(materials),
                         "--out", str(work / "scan"), "--case", str(work / "case.json")])
        assert extracted["annotation_count"] == 8 and extracted["valid_count"] == 5 and extracted["invalid_count"] == 3, extracted
        assert extracted["merged_duplicates"] == 1
        inventory_path = work / "scan/inventory.json"
        inventory = read(inventory_path)
        by_id = {item["annotation_id"]: item for item in inventory["annotations"]}
        assert by_id["A3"]["file"] == "papers/paper-a.txt" and by_id["A3"]["original_file"] == "papers/zz-copy.txt"
        assert by_id["A1"]["type"] == "highlight" and by_id["A1"]["color"] == "yellow"
        assert by_id["A4"]["type"] == "handwritten" and by_id["A4"]["color"] == "red"
        invalid = {item["annotation_id"]: item["reason"] for item in inventory["invalid_annotations"]}
        assert "page 2" in invalid["A5"] and "anchor_mismatch" in invalid["A5"]
        assert "quote_not_in_document" in invalid["A6"]
        assert "unreadable" in invalid["A7"]
        passed.append("extract: page-verbatim anchors, type/color preserved, duplicate merge, mismatch/fabrication/unreadable flagged")

        base_notes = notes_doc()
        write(work / "notes.json", base_notes)
        run(["build", "--inventory", str(inventory_path), "--notes", str(work / "notes.json"), "--out", str(work / "store.json")], 1)
        passed.append("unverified extract blocks build")

        inventory["extract_verified"] = True
        write(inventory_path, inventory)
        built = run(["build", "--inventory", str(inventory_path), "--notes", str(work / "notes.json"), "--out", str(work / "store.json")])
        assert built["summary"] == {"annotation_count": 8, "valid_count": 5, "note_count": 3, "link_count": 1, "parked_count": 4}, built
        assert any("version candidate group" in warning for warning in built["warnings"]), built
        store = read(work / "store.json")
        assert store["notes"][0]["sources"][0]["file"] == "papers/paper-a.txt" and store["notes"][0]["sources"][0]["page"] == 1
        first_bytes = (work / "store.json").read_bytes()
        run(["build", "--inventory", str(inventory_path), "--notes", str(work / "notes.json"), "--out", str(work / "store.json")])
        assert (work / "store.json").read_bytes() == first_bytes
        passed.append("build: full annotation coverage, explainable link, version warning, byte-identical rerun")

        found = run(["search", "--store", str(work / "store.json"), "--query", "效率", "--topk", "3"])
        assert found["hits"] and found["hits"][0]["note_id"] == "N1", found
        assert found["hits"][0]["sources"][0]["page"] == 1
        again = run(["search", "--store", str(work / "store.json"), "--query", "效率", "--topk", "3"])
        assert again == found
        run(["search", "--store", str(work / "store.json"), "--query", "效率", "--topk", "0"], 2)
        passed.append("search: seeded note retrievable with source coordinates, deterministic; topk<=0 rejected")

        def reject(mutate, needle):
            bad = copy.deepcopy(base_notes)
            mutate(bad)
            write(work / "bad-notes.json", bad)
            rejected = run(["build", "--inventory", str(inventory_path), "--notes", str(work / "bad-notes.json"), "--out", str(work / "bad-store.json")], 1)
            assert any(needle in message for message in rejected["errors"]), (needle, rejected)

        reject(lambda n: n["notes"][0].update(annotation_ids=[]), "at least one supporting annotation")
        reject(lambda n: n["notes"][0]["evidence"][0].update(quote="效率约四分之一"), "not found verbatim in annotation")
        reject(lambda n: n["notes"][0]["evidence"][0].update(annotation_id="A4"), "among the note's annotation_ids")
        reject(lambda n: n["notes"][0]["annotation_ids"].append("A99"), "unknown annotation_id")
        reject(lambda n: n["notes"][0]["annotation_ids"].append("A5"), "failed anchor verification")
        reject(lambda n: n["notes"].pop(), "not covered")
        reject(lambda n: n["parked"][0].update(reason=""), "reason required")
        reject(lambda n: n["links"][0].update(entity="摄氏度"), "must appear verbatim at both ends")
        reject(lambda n: n["links"][0].update(entity="方法"), "generic stopword")
        reject(lambda n: n["links"][0].update(to_note="N1"), "self-link")
        reject(lambda n: n["links"][0].update(from_quote="凭空想出来的依据"), "not found verbatim")
        reject(lambda n: n["notes"][0].update(kind="summary"), "invalid kind")
        passed.append("unsupported note, paraphrased evidence, invalid/unknown annotation, 漏项, reasonless park, over-linking and bad kind rejected")

        result = final_result(inventory, store)
        write(work / "result.json", result)
        checked = run(["check", "--inventory", str(inventory_path), "--store", str(work / "store.json"), "--result", str(work / "result.json")])
        assert checked["status"] == "checked", checked
        passed.append("valid contract-bound result accepted")

        dropped = copy.deepcopy(result)
        dropped["parked"] = [item for item in dropped["parked"] if item["annotation_id"] != "A7"]
        write(work / "dropped.json", dropped)
        rejected = run(["check", "--inventory", str(inventory_path), "--store", str(work / "store.json"), "--result", str(work / "dropped.json")], 1)
        assert any("no traceable identifier for annotation A7" in message for message in rejected["errors"]), rejected
        drifted = copy.deepcopy(result)
        drifted["notes"][0]["claim"] = "电池效率达到百分之九十"
        write(work / "drifted.json", drifted)
        rejected = run(["check", "--inventory", str(inventory_path), "--store", str(work / "store.json"), "--result", str(work / "drifted.json")], 1)
        assert any("claim drift" in message for message in rejected["errors"]), rejected
        stripped = copy.deepcopy(result)
        stripped["notes"][0]["evidence"] = ["转述而非原文片段"]
        write(work / "stripped.json", stripped)
        rejected = run(["check", "--inventory", str(inventory_path), "--store", str(work / "store.json"), "--result", str(work / "stripped.json")], 1)
        assert any("no verbatim supporting fragment" in message for message in rejected["errors"]), rejected
        missing_note = copy.deepcopy(result)
        missing_note["notes"] = missing_note["notes"][:-1]
        write(work / "missing-note.json", missing_note)
        rejected = run(["check", "--inventory", str(inventory_path), "--store", str(work / "store.json"), "--result", str(work / "missing-note.json")], 1)
        assert any("covers 2 of 3" in message for message in rejected["errors"]), rejected
        partial = copy.deepcopy(result)
        partial["status"] = "partial"
        write(work / "partial.json", partial)
        run(["check", "--inventory", str(inventory_path), "--store", str(work / "store.json"), "--result", str(work / "partial.json")], 1)
        passed.append("result 漏项, claim drift, stripped evidence and partial status rejected")

        empty_case = {"case_id": "synthetic-notes-empty", "output_contract": contract()}
        write(work / "empty-case.json", empty_case)
        write(work / "empty-annotations.json", {"annotations": []})
        empty_extract = run(["extract", "--annotations", str(work / "empty-annotations.json"), "--root", str(materials),
                             "--out", str(work / "empty"), "--case", str(work / "empty-case.json")])
        assert empty_extract["annotation_count"] == 0
        empty_inventory = read(work / "empty/inventory.json")
        empty_inventory["extract_verified"] = True
        write(work / "empty/inventory.json", empty_inventory)
        run(["build", "--inventory", str(work / "empty/inventory.json"), "--notes", str(work / "empty/notes.template.json"), "--out", str(work / "empty/store.json")])
        empty_store = read(work / "empty/store.json")
        write(work / "empty/result.json", final_result(empty_inventory, empty_store))
        run(["check", "--inventory", str(work / "empty/inventory.json"), "--store", str(work / "empty/store.json"), "--result", str(work / "empty/result.json")])
        passed.append("empty annotation set produces valid honest empty delivery")

        write(work / "bad-path-annotations.json", {"annotations": [
            {"annotation_id": "X1", "file": "../evil.txt", "page": 1, "type": "highlight", "color": "yellow", "quote": "x", "comment": ""}]})
        bad_extract = run(["extract", "--annotations", str(work / "bad-path-annotations.json"), "--root", str(materials), "--out", str(work / "badpath")])
        assert bad_extract["invalid_count"] == 1 and bad_extract["valid_count"] == 0
        bad_inventory = read(work / "badpath/inventory.json")
        assert "not inside the materials root" in bad_inventory["invalid_annotations"][0]["reason"]
        run(["extract", "--annotations", str(work / "annotations.json"), "--root", str(work / "no-such-dir"), "--out", str(work / "badroot")], 2)
        passed.append("path traversal annotation and nonexistent root rejected")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
