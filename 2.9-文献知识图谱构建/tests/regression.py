#!/usr/bin/env python3
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/kg.py"


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    return json.loads(completed.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def base_manifest():
    return {
        "case_id": "synthetic-kg-001",
        "output_contract": {"required": ["case_id", "status", "node_count", "edge_count", "queries", "uncertainty"]},
        "documents": [
            {"source_id": "primary", "doi": "10.0001/primary", "title": "Synthetic primary study", "authors": ["A. Author"], "license": "CC-BY-4.0", "file": "primary-material.json"},
            {"source_id": "secondary", "doi": "10.0001/secondary", "title": "Synthetic secondary study", "authors": ["B. Author"], "license": "CC-BY-4.0", "file": "secondary-material.json"},
        ],
    }


def write_materials(materials_dir):
    write(materials_dir / "primary-material.json", {"source_id": "primary", "paragraphs": [
        {"paragraph_id": "p1", "text": "We prepared biochar A from rice husk by slow pyrolysis at 500 C."},
        {"paragraph_id": "p2", "text": "Biochar A was used for methylene blue adsorption and reached 12.5 mg/g at pH 7."},
        {"paragraph_id": "p3", "text": "Slow pyrolysis produces a higher surface area than fast pyrolysis."},
    ]})
    write(materials_dir / "secondary-material.json", {"source_id": "secondary", "paragraphs": [
        {"paragraph_id": "s1", "text": "Biochar A (rice husk derived) was tested for lead removal in a different reactor."},
        {"paragraph_id": "s2", "text": "The adsorption capacity for lead was 8.0 mg/g; conditions differ from the primary study."},
    ]})


def mention(source, pid, quote):
    return {"source_id": source, "paragraph_id": pid, "quote": quote}


def base_graph():
    return {
        "nodes": [
            {"node_id": "N1", "type": "material", "label": "biochar A", "aliases": ["Biochar A"],
             "mentions": [mention("primary", "p2", "Biochar A was used for methylene blue adsorption"), mention("secondary", "s1", "Biochar A (rice husk derived) was tested for lead removal")],
             "merge_basis": [mention("primary", "p1", "biochar A from rice husk by slow pyrolysis"), mention("secondary", "s1", "Biochar A (rice husk derived)")]},
            {"node_id": "N2", "type": "method", "label": "slow pyrolysis", "aliases": [], "mentions": [mention("primary", "p1", "by slow pyrolysis at 500 C")]},
            {"node_id": "N3", "type": "task", "label": "methylene blue adsorption", "aliases": [], "mentions": [mention("primary", "p2", "for methylene blue adsorption")]},
            {"node_id": "N4", "type": "metric", "label": "adsorption capacity", "aliases": [], "mentions": [mention("secondary", "s2", "The adsorption capacity for lead was 8.0 mg/g")]},
            {"node_id": "N5", "type": "method", "label": "fast pyrolysis", "aliases": [], "mentions": [mention("primary", "p3", "than fast pyrolysis")]},
        ],
        "edges": [
            {"edge_id": "E1", "type": "uses", "source": "N3", "target": "N1", "conditions": None, "strength": "direct", "evidence": [mention("primary", "p2", "Biochar A was used for methylene blue adsorption")]},
            {"edge_id": "E2", "type": "compares", "source": "N2", "target": "N5", "conditions": "surface area outcome", "strength": "direct", "evidence": [mention("primary", "p3", "Slow pyrolysis produces a higher surface area than fast pyrolysis")]},
        ],
        "no_merge_conflicts": [
            {"labels": ["biochar A (primary sample)", "biochar A (secondary sample)"], "reason": "same generic material name but different physical samples and reactors; numeric results must not be pooled", "evidence": [mention("primary", "p2", "reached 12.5 mg/g at pH 7"), mention("secondary", "s2", "The adsorption capacity for lead was 8.0 mg/g")]},
        ],
    }


def base_queries():
    return {"queries": [
        {"query_id": "Q1", "kind": "entity", "target": "biochar A"},
        {"query_id": "Q2", "kind": "neighbors", "target": "slow pyrolysis"},
        {"query_id": "Q3", "kind": "concept_across_papers", "target": "biochar A"},
        {"query_id": "Q4", "kind": "entity", "target": "nonexistent concept"},
    ]}


def base_result():
    return {"case_id": "synthetic-kg-001", "status": "complete", "node_count": 5, "edge_count": 2, "queries": ["Q1", "Q2", "Q3", "Q4"], "document_gaps": [], "uncertainty": ["cross-paper numeric results kept separate"]}


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        materials = work / "materials"
        write_materials(materials)
        write(work / "manifest.json", base_manifest())
        indexed = run(["init", "--manifest", str(work / "manifest.json"), "--materials-dir", str(materials), "--out", str(work)])
        assert indexed["source_count"] == 2 and indexed["paragraph_count"] == 5
        first_hash = hashlib.sha256((work / "index.json").read_bytes()).hexdigest()
        run(["init", "--manifest", str(work / "manifest.json"), "--materials-dir", str(materials), "--out", str(work)])
        assert first_hash == hashlib.sha256((work / "index.json").read_bytes()).hexdigest()
        passed.append("two-paper index with per-source provenance, deterministic")

        write(work / "graph.json", base_graph())
        write(work / "queries.json", base_queries())
        queried = run(["query", "--index", str(work / "index.json"), "--graph", str(work / "graph.json"), "--queries", str(work / "queries.json"), "--out", str(work / "query-results.json")])
        results = {item["query_id"]: item for item in json.loads((work / "query-results.json").read_text(encoding="utf-8"))["results"]}
        assert queried["found_count"] == 3
        assert results["Q1"]["found"] and results["Q1"]["node_id"] == "N1"
        assert set(results["Q3"]["per_source"]) == {"primary", "secondary"}
        assert results["Q4"]["found"] is False
        assert any(edge["edge_id"] == "E2" for edge in results["Q2"]["edges"])
        passed.append("real query execution incl. honest not-found and per-paper separation")

        write(work / "result.json", base_result())
        query_results = json.loads((work / "query-results.json").read_text(encoding="utf-8"))

        def check(graph=None, queries=None, query_results_doc=None, result=None, expected=0):
            write(work / "g.json", graph if graph is not None else base_graph())
            write(work / "q.json", queries if queries is not None else base_queries())
            write(work / "qr.json", query_results_doc if query_results_doc is not None else query_results)
            write(work / "r.json", result if result is not None else base_result())
            return run(["check", "--index", str(work / "index.json"), "--graph", str(work / "g.json"), "--queries", str(work / "q.json"), "--query-results", str(work / "qr.json"), "--result", str(work / "r.json")], expected)

        assert check()["status"] == "checked"
        passed.append("evidence-bound cross-paper graph with merge basis accepted")

        bad = base_graph()
        bad["nodes"][1]["mentions"][0]["quote"] = "by a completely fabricated method"
        rejected = check(graph=bad, expected=1)
        assert any("not found verbatim" in message for message in rejected["errors"])
        passed.append("fabricated mention quote rejected")

        bad = base_graph()
        bad["nodes"][0]["mentions"][1]["paragraph_id"] = "p2"
        rejected = check(graph=bad, expected=1)
        assert any("does not belong to source" in message for message in rejected["errors"])
        passed.append("cross-source paragraph pointer rejected")

        bad = base_graph()
        bad["edges"][0]["target"] = "N99"
        rejected = check(graph=bad, expected=1)
        assert any("endpoints must reference existing nodes" in message for message in rejected["errors"])
        passed.append("edge with missing endpoint rejected")

        bad = base_graph()
        bad["edges"][0]["evidence"] = [mention("primary", "p2", "Biochar A was used")]
        rejected = check(graph=bad, expected=1)
        assert any("not grounded" in message for message in rejected["errors"])
        passed.append("relation without both endpoints in one quote rejected")

        bad = base_graph()
        del bad["nodes"][0]["merge_basis"]
        rejected = check(graph=bad, expected=1)
        assert any("merge_basis" in message for message in rejected["errors"])
        bad = base_graph()
        bad["nodes"][0]["merge_basis"] = bad["nodes"][0]["merge_basis"][:1]
        rejected = check(graph=bad, expected=1)
        assert any("merge_basis missing sources" in message for message in rejected["errors"])
        passed.append("cross-paper merge requires basis from every spanned source")

        bad = base_graph()
        bad["nodes"][1]["mentions"][0]["page"] = 1
        rejected = check(graph=bad, expected=1)
        assert any("page locators forbidden" in message for message in rejected["errors"])
        passed.append("fabricated PDF page locator rejected (JATS ids only)")

        tampered = copy.deepcopy(query_results)
        tampered["results"][0]["node_id"] = "N4"
        rejected = check(query_results_doc=tampered, expected=1)
        assert any("differ from re-execution" in message for message in rejected["errors"])
        passed.append("hand-written query results rejected")

        rejected = check(queries={"queries": base_queries()["queries"][:2]}, query_results_doc={"results": []}, expected=1)
        assert any("at least 3" in message for message in rejected["errors"])
        passed.append("fewer than 3 executed queries rejected")

        bad = base_graph()
        bad["nodes"][0]["mentions"] = bad["nodes"][0]["mentions"][:1]
        del bad["nodes"][0]["merge_basis"]
        bad["nodes"] = [node for node in bad["nodes"] if node["node_id"] != "N4"]
        rejected = check(graph=bad, expected=1)
        assert any("contributes no node" in message for message in rejected["errors"])
        gap_result = base_result()
        gap_result["document_gaps"] = [{"source_id": "secondary", "reason": "no extractable entity in this synthetic variant"}]
        gap_result["status"] = "partial"
        gap_queries = base_queries()
        gap_results = run(["query", "--index", str(work / "index.json"), "--graph", str(work / "g.json"), "--queries", str(work / "queries.json"), "--out", str(work / "gap-qr.json")])
        gap_qr = json.loads((work / "gap-qr.json").read_text(encoding="utf-8"))
        assert check(graph=bad, query_results_doc=gap_qr, result=gap_result)["status"] in {"checked", "checked_with_warnings"}
        passed.append("silent source drop rejected; declared document gap accepted")

        empty_manifest = base_manifest()
        empty_manifest["documents"] = []
        write(work / "empty-manifest.json", empty_manifest)
        run(["init", "--manifest", str(work / "empty-manifest.json"), "--materials-dir", str(materials), "--out", str(work / "empty")])
        empty_queries = {"queries": [{"query_id": f"EQ{i}", "kind": "entity", "target": "anything"} for i in range(3)]}
        write(work / "empty-queries.json", empty_queries)
        run(["query", "--index", str(work / "empty/index.json"), "--graph", str(work / "empty/graph.template.json"), "--queries", str(work / "empty-queries.json"), "--out", str(work / "empty-qr.json")])
        empty_result = {"case_id": "synthetic-kg-001", "status": "complete", "node_count": 0, "edge_count": 0, "queries": ["EQ0", "EQ1", "EQ2"], "document_gaps": [], "uncertainty": ["empty corpus"]}
        write(work / "empty-result.json", empty_result)
        assert run(["check", "--index", str(work / "empty/index.json"), "--graph", str(work / "empty/graph.template.json"), "--queries", str(work / "empty-queries.json"), "--query-results", str(work / "empty-qr.json"), "--result", str(work / "empty-result.json")])["status"] in {"checked", "checked_with_warnings"}
        passed.append("empty corpus yields valid honest delivery")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
