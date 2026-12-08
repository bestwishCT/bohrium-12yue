#!/usr/bin/env python3
"""Evidence-bound literature knowledge graph with cross-paper alignment and real queries.

Subcommands:
  init:    index manifest + material files (JATS paragraph ids, per-source provenance).
  query:   execute entity / neighbors / concept_across_papers queries against the graph.
  check:   validate nodes/edges (verbatim evidence, correct source pointers, grounded
           relations, cross-paper merge basis), re-execute queries, coverage, contract.
Standard library only; deterministic; no network.
"""
import argparse
import json
import re
import sys
from pathlib import Path

NODE_TYPES = {"researcher", "material", "method", "task", "metric", "finding"}
EDGE_TYPES = {"uses", "compares", "outperforms", "supports", "contradicts", "measures", "part_of"}
STRENGTHS = {"direct", "indirect"}
QUERY_KINDS = {"entity", "neighbors", "concept_across_papers"}


def read_json(path):
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def clean_text(value):
    return re.sub(r"\s+", " ", value).strip() if isinstance(value, str) else ""


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    raise SystemExit(code)


def build_index(manifest, materials_dir):
    errors = []
    sources = {}
    if not isinstance(manifest, dict) or not isinstance(manifest.get("documents"), list):
        return ["manifest.documents must be an array"], sources
    for index, document in enumerate(manifest["documents"]):
        label = f"documents[{index}]"
        if not isinstance(document, dict) or not clean_text(document.get("source_id")) or not clean_text(document.get("file")):
            errors.append(f"{label}: source_id and file required")
            continue
        source_id = document["source_id"]
        if source_id in sources:
            errors.append(f"{label}: duplicate source_id {source_id}")
            continue
        path = Path(materials_dir) / document["file"]
        if not path.is_file():
            errors.append(f"{label}: material file not found: {document['file']}")
            continue
        material = read_json(path)
        if not isinstance(material, dict) or material.get("source_id") != source_id:
            errors.append(f"{label}: material source_id does not match manifest")
            continue
        paragraphs = {}
        for pindex, paragraph in enumerate(material.get("paragraphs", [])):
            if not isinstance(paragraph, dict) or not clean_text(paragraph.get("paragraph_id")) or not isinstance(paragraph.get("text"), str):
                errors.append(f"{label}.paragraphs[{pindex}]: paragraph_id and text required")
                continue
            if paragraph["paragraph_id"] in paragraphs:
                errors.append(f"{label}.paragraphs[{pindex}]: duplicate paragraph_id")
                continue
            paragraphs[paragraph["paragraph_id"]] = paragraph["text"]
        sources[source_id] = {"metadata": {key: document.get(key) for key in ("doi", "title", "authors", "license")}, "paragraphs": paragraphs}
    return errors, sources


def command_init(args):
    manifest = read_json(args.manifest)
    errors, sources = build_index(manifest, args.materials_dir)
    if errors:
        emit({"status": "invalid", "errors": errors[:40]}, 1)
    payload = {"case_id": clean_text(manifest.get("case_id")), "output_contract": manifest.get("output_contract"), "sources": sources}
    write_json(args.out + "/index.json", payload)
    write_json(args.out + "/graph.template.json", {"nodes": [], "edges": [], "no_merge_conflicts": []})
    emit({"status": "indexed", "source_count": len(sources), "paragraph_count": sum(len(s["paragraphs"]) for s in sources.values()), "index": args.out + "/index.json"})


def locator_problem(sources, item):
    if not isinstance(item, dict):
        return "locator must be an object"
    if "page" in item:
        return "page locators forbidden: this corpus has JATS paragraph ids, not PDF pages"
    source_id = item.get("source_id")
    if source_id not in sources:
        return f"unknown source_id {source_id!r}"
    paragraph_id = item.get("paragraph_id")
    if paragraph_id not in sources[source_id]["paragraphs"]:
        return f"paragraph {paragraph_id!r} does not belong to source {source_id}"
    quote = item.get("quote")
    if not isinstance(quote, str) or not quote.strip():
        return "empty quote"
    if quote not in sources[source_id]["paragraphs"][paragraph_id]:
        return f"quote not found verbatim in {source_id}/{paragraph_id}"
    return None


def names_of(node):
    return [node.get("label", "")] + list(node.get("aliases", []))


def quote_mentions_name(quote, node):
    folded = quote.casefold()
    return any(clean_text(name) and clean_text(name).casefold() in folded for name in names_of(node))


def validate_graph(index, graph):
    errors = []
    sources = index.get("sources", {})
    if not isinstance(graph, dict):
        return ["graph must be an object"], {}, {}
    nodes = {}
    for nindex, node in enumerate(graph.get("nodes", [])):
        label = f"nodes[{nindex}]"
        if not isinstance(node, dict) or not clean_text(node.get("node_id")) or not clean_text(node.get("label")):
            errors.append(f"{label}: node_id and label required")
            continue
        node_id = node["node_id"]
        if node_id in nodes:
            errors.append(f"{label}: duplicate node_id {node_id}")
            continue
        if node.get("type") not in NODE_TYPES:
            errors.append(f"{label}: type must be one of {sorted(NODE_TYPES)}")
        mentions = node.get("mentions", [])
        if not isinstance(mentions, list) or not mentions:
            errors.append(f"{label}: at least one evidence-backed mention required")
            continue
        nodes[node_id] = node
        spanned = set()
        for mention in mentions:
            problem = locator_problem(sources, mention)
            if problem:
                errors.append(f"{label}: {problem}")
                continue
            spanned.add(mention["source_id"])
            if not quote_mentions_name(mention["quote"], node):
                errors.append(f"{label}: mention quote does not contain label/alias {node['label']!r}")
        if len(spanned) >= 2:
            basis = node.get("merge_basis", [])
            if not isinstance(basis, list) or not basis:
                errors.append(f"{label}: cross-paper node requires merge_basis quotes from each source")
                continue
            covered = set()
            for item in basis:
                problem = locator_problem(sources, item)
                if problem:
                    errors.append(f"{label}: merge_basis: {problem}")
                    continue
                if not quote_mentions_name(item["quote"], node):
                    errors.append(f"{label}: merge_basis quote does not contain the concept name")
                    continue
                covered.add(item["source_id"])
            if not spanned <= covered:
                errors.append(f"{label}: merge_basis missing sources {sorted(spanned - covered)}")
    edges = {}
    for eindex, edge in enumerate(graph.get("edges", [])):
        label = f"edges[{eindex}]"
        if not isinstance(edge, dict) or not clean_text(edge.get("edge_id")):
            errors.append(f"{label}: edge_id required")
            continue
        edge_id = edge["edge_id"]
        if edge_id in edges:
            errors.append(f"{label}: duplicate edge_id {edge_id}")
            continue
        if edge.get("type") not in EDGE_TYPES:
            errors.append(f"{label}: type must be one of {sorted(EDGE_TYPES)}")
        source_node, target_node = edge.get("source"), edge.get("target")
        if source_node not in nodes or target_node not in nodes:
            errors.append(f"{label}: edge endpoints must reference existing nodes")
            continue
        if source_node == target_node:
            errors.append(f"{label}: self-loop not allowed")
            continue
        edges[edge_id] = edge
        if edge.get("strength") not in STRENGTHS:
            errors.append(f"{label}: strength must be direct/indirect")
        elif edge["strength"] == "indirect" and not clean_text(edge.get("conditions")):
            errors.append(f"{label}: indirect edge requires conditions/basis")
        evidence = edge.get("evidence", [])
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{label}: at least one evidence item required")
            continue
        grounded = False
        for item in evidence:
            problem = locator_problem(sources, item)
            if problem:
                errors.append(f"{label}: {problem}")
                continue
            if quote_mentions_name(item["quote"], nodes[source_node]) and quote_mentions_name(item["quote"], nodes[target_node]):
                grounded = True
        if not grounded:
            errors.append(f"{label}: no single evidence quote mentions both endpoints; relation is not grounded (co-occurrence is not evidence)")
    for cindex, conflict in enumerate(graph.get("no_merge_conflicts", [])):
        label = f"no_merge_conflicts[{cindex}]"
        if not isinstance(conflict, dict) or not clean_text(conflict.get("reason")):
            errors.append(f"{label}: reason required")
            continue
        evidence = conflict.get("evidence", [])
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{label}: evidence required")
            continue
        for item in evidence:
            problem = locator_problem(sources, item)
            if problem:
                errors.append(f"{label}: {problem}")
    return errors, nodes, edges


def resolve_node(nodes, target):
    folded = clean_text(target).casefold()
    matches = [node for node in nodes.values() if any(clean_text(name).casefold() == folded for name in names_of(node))]
    if len(matches) == 1:
        return matches[0], None
    if len(matches) > 1:
        return None, "ambiguous label matches multiple nodes; not merged automatically"
    return None, "no node matches the target label/alias"


def run_queries(graph, nodes, edges, queries):
    results = []
    for query in queries:
        if not isinstance(query, dict) or not clean_text(query.get("query_id")) or query.get("kind") not in QUERY_KINDS:
            results.append({"query_id": query.get("query_id") if isinstance(query, dict) else None, "error": "invalid query"})
            continue
        node, problem = resolve_node(nodes, query.get("target", ""))
        result = {"query_id": query["query_id"], "kind": query["kind"], "target": query.get("target")}
        if node is None:
            result.update({"found": False, "reason": problem})
            results.append(result)
            continue
        result["found"] = True
        result["node_id"] = node["node_id"]
        if query["kind"] == "entity":
            result["node"] = node
        elif query["kind"] == "neighbors":
            touching = []
            for edge in edges.values():
                if edge.get("source") == node["node_id"] or edge.get("target") == node["node_id"]:
                    touching.append({"edge_id": edge["edge_id"], "type": edge["type"], "direction": "outgoing" if edge["source"] == node["node_id"] else "incoming", "other": edge["target"] if edge["source"] == node["node_id"] else edge["source"], "conditions": edge.get("conditions"), "evidence": edge["evidence"], "strength": edge.get("strength")})
            result["edges"] = touching
        else:
            per_source = {}
            for mention in node.get("mentions", []):
                per_source.setdefault(mention["source_id"], []).append({"paragraph_id": mention["paragraph_id"], "quote": mention["quote"]})
            result["per_source"] = per_source
            result["note"] = "mentions kept per paper; no pooling of conditions, samples or numeric results across papers"
        results.append(result)
    return results


def command_query(args):
    index = read_json(args.index)
    graph = read_json(args.graph)
    queries_doc = read_json(args.queries)
    errors, nodes, edges = validate_graph(index, graph)
    if errors:
        emit({"status": "invalid", "errors": errors[:60]}, 1)
    queries = queries_doc.get("queries", [])
    if not isinstance(queries, list):
        emit({"status": "invalid", "errors": ["queries.queries must be an array"]}, 1)
    results = run_queries(graph, nodes, edges, queries)
    write_json(args.out, {"case_id": index.get("case_id"), "results": results})
    emit({"status": "queried", "query_count": len(results), "found_count": sum(1 for r in results if r.get("found")), "results_output": args.out})


def command_check(args):
    index = read_json(args.index)
    graph = read_json(args.graph)
    queries_doc = read_json(args.queries)
    query_results = read_json(args.query_results)
    result = read_json(args.result)
    errors = []
    warnings = []
    if not isinstance(result, dict):
        emit({"status": "invalid", "errors": ["result must be an object"]}, 1)
    graph_errors, nodes, edges = validate_graph(index, graph)
    errors.extend(graph_errors)
    queries = queries_doc.get("queries", [])
    if not isinstance(queries, list) or len(queries) < 3:
        errors.append("at least 3 actually executed queries required")
        queries = queries if isinstance(queries, list) else []
    expected_results = run_queries(graph, nodes, edges, queries)
    if query_results.get("results") != expected_results:
        errors.append("query results differ from re-execution (queries must be really run, not hand-written)")
    sources = index.get("sources", {})
    mentioned_sources = set()
    for node in nodes.values():
        for mention in node.get("mentions", []):
            if isinstance(mention, dict):
                mentioned_sources.add(mention.get("source_id"))
    gaps = result.get("document_gaps", [])
    if not isinstance(gaps, list):
        errors.append("result.document_gaps must be an array")
        gaps = []
    declared = {item.get("source_id") for item in gaps if isinstance(item, dict) and clean_text(item.get("reason"))}
    for source_id in sources:
        if source_id not in mentioned_sources and source_id not in declared:
            errors.append(f"source {source_id} contributes no node and is not declared in document_gaps")
    case_id = clean_text(index.get("case_id"))
    if case_id and result.get("case_id") != case_id:
        errors.append("result case_id does not match index")
    status = clean_text(result.get("status"))
    if status not in {"complete", "partial", "insufficient_evidence", "failed"}:
        errors.append("result.status must be complete/partial/insufficient_evidence/failed")
    contract = index.get("output_contract")
    if isinstance(contract, dict):
        for key in contract.get("required", []):
            if key not in result:
                errors.append(f"result missing output_contract field: {key}")
    if not any(key in result for key in ("uncertainty", "limitations", "uncertainties")):
        warnings.append("no uncertainty/limitations field; confirm output_contract")
    emit({"status": "invalid" if errors else ("checked_with_warnings" if warnings else "checked"), "node_count": len(nodes), "edge_count": len(edges), "query_count": len(queries), "errors": errors[:60], "warnings": warnings}, 1 if errors else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--manifest", required=True)
    init.add_argument("--materials-dir", required=True)
    init.add_argument("--out", required=True)
    init.set_defaults(func=command_init)
    query = sub.add_parser("query")
    query.add_argument("--index", required=True)
    query.add_argument("--graph", required=True)
    query.add_argument("--queries", required=True)
    query.add_argument("--out", required=True)
    query.set_defaults(func=command_query)
    check = sub.add_parser("check")
    check.add_argument("--index", required=True)
    check.add_argument("--graph", required=True)
    check.add_argument("--queries", required=True)
    check.add_argument("--query-results", required=True)
    check.add_argument("--result", required=True)
    check.set_defaults(func=command_check)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError) as error:
        emit({"status": "error", "message": str(error)}, 2)


if __name__ == "__main__":
    main()
