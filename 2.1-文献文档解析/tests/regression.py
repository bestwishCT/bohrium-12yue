#!/usr/bin/env python3
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/pdfparse.py"


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    return json.loads(completed.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def line(text, x0, y0, x1, y1):
    return {"text": text, "x0": x0, "y0": y0, "x1": x1, "y1": y1}


def base_lines():
    page1 = {"page": 1, "width": 600, "height": 800, "lines": [
        line("Journal of Demo Studies", 200, 10, 400, 20),
        line("A Study of Demo Materials", 60, 60, 540, 74),
        line("1. Introduction", 60, 100, 200, 112),
        line("Left column first line.", 60, 120, 280, 132),
        line("Left column second line.", 60, 134, 280, 146),
        line("Left column third line.", 60, 148, 280, 160),
        line("Right column first line.", 320, 120, 540, 132),
        line("Right column second line.", 320, 134, 540, 146),
        line("Right column third line.", 320, 148, 540, 160),
        line("1", 290, 780, 310, 790),
    ]}
    page2 = {"page": 2, "width": 600, "height": 800, "lines": [
        line("Journal of Demo Studies", 200, 10, 400, 20),
        line("2. Results", 60, 100, 180, 112),
        line("Measured left line one.", 60, 120, 280, 132),
        line("Measured left line two.", 60, 134, 280, 146),
        line("Figure 1. Demo intensity curve.", 60, 200, 280, 212),
        line("Measured right line one.", 320, 120, 540, 132),
        line("Measured right line two.", 320, 134, 540, 146),
        line("2", 290, 780, 310, 790),
    ]}
    return {"case_id": "synthetic-pdf-001", "source_file": "demo.pdf", "extractor": "synthetic-fixture", "degraded": False, "pages": [page1, page2]}


def base_structure():
    return {
        "sections": [
            {"section_id": "S0", "title": "Title", "level": 0, "heading_block_id": None, "block_ids": ["B001"]},
            {"section_id": "S1", "title": "1. Introduction", "level": 1, "heading_block_id": "B002", "block_ids": ["B002", "B003", "B004"]},
            {"section_id": "S2", "title": "2. Results", "level": 1, "heading_block_id": "B005", "block_ids": ["B005", "B006", "B007", "B008"]},
        ],
        "tables": [],
        "equations": [],
        "figures": [{"figure_id": "F1", "number": "Figure 1", "page": 2, "caption_block_id": "B007", "caption_quote": "Figure 1. Demo intensity curve."}],
        "unreadable": [],
    }


def base_result():
    return {"case_id": "synthetic-pdf-001", "status": "complete", "parsed": {"section_count": 3}, "uncertainty": []}


CONTRACT = {"required": ["case_id", "status", "parsed", "uncertainty"], "properties": {"status": {"type": "string", "enum": ["complete", "partial"]}, "parsed": {"type": "object"}}}


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        write(work / "lines.json", base_lines())
        ordered = run(["order", "--lines", str(work / "lines.json"), "--out", str(work / "blocks.json")])
        blocks_doc = json.loads((work / "blocks.json").read_text(encoding="utf-8"))
        texts = [block["text"] for block in blocks_doc["blocks"]]
        assert ordered["block_count"] == 8, ordered
        assert texts[0] == "A Study of Demo Materials"
        assert texts[1] == "1. Introduction"
        assert texts[2] == "Left column first line.\nLeft column second line.\nLeft column third line."
        assert texts[3].startswith("Right column first line.")
        assert texts[4] == "2. Results"
        assert texts[6] == "Figure 1. Demo intensity curve."
        assert blocks_doc["blocks"][6]["kind"] == "caption"
        assert len(blocks_doc["excluded_running_elements"]) == 4
        assert {item["kind"] for item in blocks_doc["excluded_running_elements"]} == {"header", "footer"}
        passed.append("two-column reading order, span title first, headers/footers isolated")

        first_hash = hashlib.sha256((work / "blocks.json").read_bytes()).hexdigest()
        run(["order", "--lines", str(work / "lines.json"), "--out", str(work / "blocks.json")])
        assert first_hash == hashlib.sha256((work / "blocks.json").read_bytes()).hexdigest()
        passed.append("repeat order byte-identical")

        blocks_doc["output_contract"] = CONTRACT
        write(work / "blocks.json", blocks_doc)
        write(work / "structure.json", base_structure())
        write(work / "result.json", base_result())

        def check(structure=None, result=None, expected=0):
            write(work / "s.json", structure if structure is not None else base_structure())
            write(work / "r.json", result if result is not None else base_result())
            return run(["check", "--blocks", str(work / "blocks.json"), "--structure", str(work / "s.json"), "--result", str(work / "r.json")], expected)

        assert check()["status"] == "checked"
        passed.append("full-coverage structure with verbatim caption accepted")

        bad = base_structure()
        bad["figures"][0]["caption_quote"] = "Figure 1. Fabricated caption never in source."
        rejected = check(structure=bad, expected=1)
        assert any("verbatim" in message for message in rejected["errors"])
        passed.append("fabricated caption quote rejected")

        bad = base_structure()
        bad["sections"][1]["block_ids"] = ["B002", "B003"]
        rejected = check(structure=bad, expected=1)
        assert any("unassigned blocks" in message for message in rejected["errors"])
        passed.append("missing block (coverage leak) rejected")

        bad = base_structure()
        bad["sections"][2]["block_ids"].append("B003")
        rejected = check(structure=bad, expected=1)
        assert any("assigned twice" in message for message in rejected["errors"])
        passed.append("double-assigned block rejected")

        bad = base_structure()
        bad["sections"][0]["block_ids"] = ["B999"]
        rejected = check(structure=bad, expected=1)
        assert any("unknown block_id" in message for message in rejected["errors"])
        passed.append("unknown block pointer rejected")

        bad_lines = base_lines()
        bad_lines["pages"][0]["lines"][2]["x1"] = 900
        write(work / "bad-lines.json", bad_lines)
        rejected = run(["order", "--lines", str(work / "bad-lines.json"), "--out", str(work / "bad-blocks.json")], 1)
        assert any("out of page bounds" in message for message in rejected["errors"])
        passed.append("out-of-bounds line bbox rejected")

        bad = base_structure()
        bad["sections"][2]["block_ids"] = ["B005", "B006", "B007"]
        bad["equations"] = [{"equation_id": "E1", "number": "(1)", "page": 1, "block_ids": ["B008"], "latex": "y = mx"}]
        rejected = check(structure=bad, expected=1)
        assert any("does not match block" in message for message in rejected["errors"])
        passed.append("equation page locator mismatch rejected")

        bad = base_structure()
        bad["unreadable"] = [{"page": 2, "region": "blurred equation", "reason": "OCR confidence too low"}]
        rejected = check(structure=bad, expected=1)
        assert any("complete status with unreadable" in message for message in rejected["errors"])
        partial_result = base_result()
        partial_result["status"] = "partial"
        assert check(structure=bad, result=partial_result)["status"] in {"checked", "checked_with_warnings"}
        passed.append("unreadable forces partial; honest partial accepted")

        bad_result = base_result()
        del bad_result["parsed"]
        rejected = check(result=bad_result, expected=1)
        assert any("output_contract field: parsed" in message for message in rejected["errors"])
        passed.append("missing contract field rejected")

        empty_lines = base_lines()
        empty_lines["pages"] = []
        write(work / "empty-lines.json", empty_lines)
        run(["order", "--lines", str(work / "empty-lines.json"), "--out", str(work / "empty-blocks.json")])
        empty_blocks = json.loads((work / "empty-blocks.json").read_text(encoding="utf-8"))
        empty_blocks["output_contract"] = CONTRACT
        write(work / "empty-blocks.json", empty_blocks)
        write(work / "empty-structure.json", {"sections": [], "tables": [], "equations": [], "figures": [], "unreadable": []})
        write(work / "empty-result.json", base_result())
        assert run(["check", "--blocks", str(work / "empty-blocks.json"), "--structure", str(work / "empty-structure.json"), "--result", str(work / "empty-result.json")])["status"] in {"checked", "checked_with_warnings"}
        passed.append("empty document yields valid empty delivery")

        degraded_lines = base_lines()
        degraded_lines["degraded"] = True
        write(work / "degraded-lines.json", degraded_lines)
        rejected = run(["order", "--lines", str(work / "degraded-lines.json"), "--out", str(work / "d-blocks.json")], 1)
        assert any("degraded" in message for message in rejected["errors"])
        manual = {"case_id": "synthetic-pdf-001", "degraded": True, "output_contract": CONTRACT, "blocks": [{"block_id": "B001", "page": 1, "column": "manual", "bbox": None, "kind": "body", "text": "Plain text without coordinates.", "line_indices": []}], "excluded_running_elements": []}
        write(work / "manual-blocks.json", manual)
        manual_structure = {"sections": [{"section_id": "S1", "title": "All", "level": 1, "heading_block_id": None, "block_ids": ["B001"]}], "tables": [], "equations": [], "figures": [], "unreadable": []}
        write(work / "ms.json", manual_structure)
        write(work / "r-complete.json", base_result())
        rejected = run(["check", "--blocks", str(work / "manual-blocks.json"), "--structure", str(work / "ms.json"), "--result", str(work / "r-complete.json")], 1)
        assert any("degraded extraction cannot be delivered as complete" in message for message in rejected["errors"])
        write(work / "r-partial.json", {**base_result(), "status": "partial"})
        assert run(["check", "--blocks", str(work / "manual-blocks.json"), "--structure", str(work / "ms.json"), "--result", str(work / "r-partial.json")])["status"] in {"checked", "checked_with_warnings"}
        passed.append("degraded manual blocks: complete rejected, partial accepted")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
