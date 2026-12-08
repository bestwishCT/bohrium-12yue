#!/usr/bin/env python3
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/compare.py"


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    return json.loads(completed.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def base_workorder():
    def paragraphs(doc):
        return [
            {"paragraph_id": f"{doc}-P01", "text": "We study photocatalytic degradation of methylene blue under UV light."},
            {"paragraph_id": f"{doc}-P02", "text": f"The TiO2 catalyst loading was 1.0 g/L and the removal efficiency reached {'92' if doc == 'D1' else '88'}% after 60 min."},
            {"paragraph_id": f"{doc}-P03", "text": "The initial dye concentration was 10 mg/L and the budget cost was 5 USD per batch."},
        ]
    return {
        "case_id": "synthetic-cmp-001",
        "output_contract": {"required": ["case_id", "status", "matrix_summary", "comparability", "uncertainty"]},
        "documents": [
            {"source_document_id": "D1", "title": "Synthetic paper one", "paragraphs": paragraphs("D1")},
            {"source_document_id": "D2", "title": "Synthetic paper two", "paragraphs": paragraphs("D2")},
        ],
        "fields": [
            {"field_id": "removal_efficiency", "definition": "Percent removal of the target dye at 60 min."},
            {"field_id": "catalyst_loading", "definition": "Catalyst mass per solution volume."},
            {"field_id": "limitation", "definition": "Stated main limitation."},
        ],
    }


def cell(field, doc, status="reported", value=None, unit=None, pid=None, quote=None):
    return {"field_id": field, "source_document_id": doc, "status": status, "value": value, "unit": unit, "paragraph_id": pid, "quote": quote}


def base_matrix():
    return {"cells": [
        cell("removal_efficiency", "D1", value=92, unit="%", pid="D1-P02", quote="removal efficiency reached 92% after 60 min"),
        cell("removal_efficiency", "D2", value=88, unit="%", pid="D2-P02", quote="removal efficiency reached 88% after 60 min"),
        cell("catalyst_loading", "D1", value=1.0, unit="g/L", pid="D1-P02", quote="catalyst loading was 1.0 g/L"),
        cell("catalyst_loading", "D2", value=1.0, unit="g/L", pid="D2-P02", quote="catalyst loading was 1.0 g/L"),
        cell("limitation", "D1", status="unreported"),
        cell("limitation", "D2", status="unreported"),
    ]}


def basis(doc, pid, quote):
    return {"source_document_id": doc, "paragraph_id": pid, "quote": quote}


def base_synthesis():
    dims = {}
    pairs = {
        "task": ("P01", "photocatalytic degradation of methylene blue under UV light"),
        "metric": ("P02", "removal efficiency reached"),
        "units": ("P02", "% after 60 min"),
        "material": ("P02", "TiO2 catalyst"),
        "pollutant": ("P01", "methylene blue"),
        "budget": ("P03", "budget cost was 5 USD per batch"),
    }
    for dim, (pid_suffix, quote) in pairs.items():
        dims[dim] = {"comparable": True, "basis": [basis(doc, f"{doc}-{pid_suffix}", quote) for doc in ("D1", "D2")]}
    return {
        "groups": [{"group_id": "G1", "field_id": "removal_efficiency", "document_ids": ["D1", "D2"], "kind": "quantitative", "comparability": dims}],
        "conflicts": [{"conflict_id": "C1", "field_id": "removal_efficiency", "document_ids": ["D1", "D2"], "attribution": "values differ under nominally identical conditions; reactor geometry unreported in both papers", "evidence": [basis("D1", "D1-P02", "removal efficiency reached 92%"), basis("D2", "D2-P02", "removal efficiency reached 88%")]}],
    }


def base_result():
    return {"case_id": "synthetic-cmp-001", "status": "complete", "matrix_summary": {"cells": 6, "reported": 4, "unreported": 2}, "unreported_count": 2, "comparability": {"G1": "all six dimensions comparable"}, "uncertainty": ["limitation unreported in both papers"]}


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        write(work / "workorder.json", base_workorder())
        initialized = run(["init", "--workorder", str(work / "workorder.json"), "--out", str(work)])
        assert initialized["cell_count"] == 6 and initialized["document_count"] == 2
        first_hash = hashlib.sha256((work / "matrix.template.json").read_bytes()).hexdigest()
        run(["init", "--workorder", str(work / "workorder.json"), "--out", str(work)])
        assert first_hash == hashlib.sha256((work / "matrix.template.json").read_bytes()).hexdigest()
        passed.append("field x document template full coverage, deterministic")

        write(work / "matrix.json", base_matrix())
        write(work / "synthesis.json", base_synthesis())
        write(work / "result.json", base_result())

        def check(matrix=None, synthesis=None, result=None, workorder=None, expected=0):
            write(work / "m.json", matrix if matrix is not None else base_matrix())
            write(work / "s.json", synthesis if synthesis is not None else base_synthesis())
            write(work / "r.json", result if result is not None else base_result())
            write(work / "w.json", workorder if workorder is not None else base_workorder())
            return run(["check", "--workorder", str(work / "w.json"), "--matrix", str(work / "m.json"), "--synthesis", str(work / "s.json"), "--result", str(work / "r.json")], expected)

        assert check()["status"] == "checked"
        passed.append("aligned quantitative comparison with verbatim cells accepted")

        bad = base_matrix()
        bad["cells"][0]["paragraph_id"] = "D2-P02"
        bad["cells"][0]["quote"] = "removal efficiency reached 88% after 60 min"
        bad["cells"][0]["value"] = 88
        rejected = check(matrix=bad, expected=1)
        assert any("belongs to D2, not D1" in message for message in rejected["errors"])
        passed.append("cell citing another document's paragraph rejected")

        bad = base_matrix()
        bad["cells"][0]["quote"] = "removal efficiency reached 99% after 60 min"
        rejected = check(matrix=bad, expected=1)
        assert any("not found verbatim" in message for message in rejected["errors"])
        passed.append("fabricated cell quote rejected")

        bad = base_matrix()
        bad["cells"][4]["value"] = "no limitation discussed"
        rejected = check(matrix=bad, expected=1)
        assert any("no fabrication" in message for message in rejected["errors"])
        passed.append("unreported cell with invented value rejected")

        bad = base_matrix()
        del bad["cells"][2]
        rejected = check(matrix=bad, expected=1)
        assert any("missing matrix cells" in message for message in rejected["errors"])
        passed.append("missing cell (coverage leak) rejected")

        bad = base_matrix()
        bad["cells"][0]["value"] = 95
        rejected = check(matrix=bad, expected=1)
        assert any("does not appear in its verbatim quote" in message for message in rejected["errors"])
        passed.append("value contradicting its quote rejected")

        bad = base_matrix()
        bad["cells"][2]["unit"] = None
        rejected = check(matrix=bad, expected=1)
        assert any("numeric value requires unit" in message for message in rejected["errors"])
        passed.append("numeric cell without unit rejected")

        bad = base_synthesis()
        bad["groups"][0]["comparability"]["units"] = {"comparable": False, "note": "D2 reports fraction, not percent", "basis": [basis("D2", "D2-P02", "removal efficiency reached 88%")]}
        rejected = check(synthesis=bad, expected=1)
        assert any("quantitative synthesis forbidden" in message for message in rejected["errors"])
        bad["groups"][0]["kind"] = "qualitative"
        assert check(synthesis=bad)["status"] in {"checked", "checked_with_warnings"}
        passed.append("unlike units block quantitative pooling; qualitative preserved")

        bad = base_synthesis()
        bad["groups"][0]["comparability"]["budget"] = {"comparable": False}
        rejected = check(synthesis=bad, expected=1)
        assert any("needs evidence basis and note" in message for message in rejected["errors"])
        passed.append("noncomparable dimension must keep evidence and note")

        bad = base_synthesis()
        bad["groups"][0]["document_ids"] = ["D1"]
        rejected = check(synthesis=bad, expected=1)
        assert any("single-paper summary is not comparison" in message for message in rejected["errors"])
        passed.append("single-document group rejected")

        bad = base_synthesis()
        bad["groups"][0]["comparability"]["task"]["basis"][0]["quote"] = "a completely fabricated sentence"
        rejected = check(synthesis=bad, expected=1)
        assert any("not found verbatim" in message for message in rejected["errors"])
        passed.append("fabricated comparability evidence rejected")

        bad = base_synthesis()
        bad["conflicts"][0]["evidence"] = bad["conflicts"][0]["evidence"][:1]
        rejected = check(synthesis=bad, expected=1)
        assert any("conflict evidence missing" in message for message in rejected["errors"])
        passed.append("conflict without per-document evidence rejected")

        bad = base_result()
        bad["unreported_count"] = 0
        rejected = check(result=bad, expected=1)
        assert any("unreported_count does not match" in message for message in rejected["errors"])
        passed.append("dropping unreported conditions from summary rejected")

        rejected = check(synthesis={"groups": [], "conflicts": []}, expected=1)
        assert any("single-paper summary does not satisfy" in message for message in rejected["errors"])
        passed.append("multi-document input without any comparison rejected")

        empty_workorder = base_workorder()
        empty_workorder["documents"] = []
        empty_workorder["fields"] = []
        empty_result = {"case_id": "synthetic-cmp-001", "status": "complete", "matrix_summary": {"cells": 0}, "comparability": {}, "uncertainty": ["empty corpus"]}
        assert check(matrix={"cells": []}, synthesis={"groups": [], "conflicts": []}, result=empty_result, workorder=empty_workorder)["status"] in {"checked", "checked_with_warnings"}
        passed.append("empty corpus yields valid empty delivery")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
