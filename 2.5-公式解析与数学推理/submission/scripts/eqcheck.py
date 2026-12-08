#!/usr/bin/env python3
"""Equation parsing (MathML -> LaTeX), symbol provenance and unit-aware numeric verification.

Subcommands:
  parse:     convert MathML formula nodes (publisher XML / derived subset) to LaTeX,
             keeping formula ids, source ids and symbol inventories; unknown nodes are
             honestly marked unparsed, never guessed.
  evaluate:  safe arithmetic evaluation with dimensional analysis; detects unit and
             magnitude errors against a pre-declared tolerance.
  check:     symbol coverage/provenance, evaluation traceability, missing-input honesty,
             result contract.
Standard library only; deterministic; no network.
"""
import argparse
import ast
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

GREEK = {name: "\\" + name for name in ("alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon phi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega".split())}
OPERATORS = {"\u2062": "", "\u00d7": r"\times", "\u00b7": r"\cdot", "\u2212": "-", "\u2264": r"\leq", "\u2265": r"\geq", "\u2260": r"\neq", "\u2248": r"\approx", "\u00b1": r"\pm", "\u221e": r"\infty", "\u2192": r"\to", "\u2211": r"\sum", "\u222b": r"\int", "\u2202": r"\partial", "\u2208": r"\in", "\u221d": r"\propto", "\u22c5": r"\cdot", "\u2061": "", "\u2063": ""}
BIG_OPERATORS = {r"\sum", r"\int", r"\prod", r"\lim"}
DIM_KEYS = ("kg", "m", "s", "mol", "K", "A")
BASE_UNITS = {
    "g": ((1, 0, 0, 0, 0, 0), 1e-3), "m": ((0, 1, 0, 0, 0, 0), 1.0),
    "s": ((0, 0, 1, 0, 0, 0), 1.0), "min": ((0, 0, 1, 0, 0, 0), 60.0),
    "h": ((0, 0, 1, 0, 0, 0), 3600.0), "mol": ((0, 0, 0, 1, 0, 0), 1.0),
    "K": ((0, 0, 0, 0, 1, 0), 1.0), "A": ((0, 0, 0, 0, 0, 1), 1.0),
    "L": ((0, 3, 0, 0, 0, 0), 1e-3), "Pa": ((1, -1, -2, 0, 0, 0), 1.0),
    "bar": ((1, -1, -2, 0, 0, 0), 1e5), "atm": ((1, -1, -2, 0, 0, 0), 101325.0),
    "J": ((1, 2, -2, 0, 0, 0), 1.0), "eV": ((1, 2, -2, 0, 0, 0), 1.602176634e-19),
    "W": ((1, 2, -3, 0, 0, 0), 1.0), "N": ((1, 1, -2, 0, 0, 0), 1.0),
    "V": ((1, 2, -3, 0, 0, -1), 1.0), "Hz": ((0, 0, -1, 0, 0, 0), 1.0),
    "C": ((0, 0, 1, 0, 0, 1), 1.0), "1": ((0, 0, 0, 0, 0, 0), 1.0),
    "dimensionless": ((0, 0, 0, 0, 0, 0), 1.0),
}
PREFIXES = {"n": 1e-9, "u": 1e-6, "\u00b5": 1e-6, "\u03bc": 1e-6, "m": 1e-3, "c": 1e-2, "d": 1e-1, "da": 10.0, "k": 1e3, "M": 1e6, "G": 1e9}
DEF_KINDS = {"stated", "inferred", "common_knowledge"}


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


def local(tag):
    return tag.rsplit("}", 1)[-1]


class ConversionError(Exception):
    pass


def convert(node, symbols):
    tag = local(node.tag)
    children = [child for child in node if local(child.tag) not in {"annotation", "annotation-xml"}]
    if tag in {"math", "mrow", "mstyle", "mpadded", "mphantom", "semantics"}:
        if tag == "semantics":
            children = children[:1]
        return " ".join(part for part in (convert(child, symbols) for child in children) if part)
    if tag == "mi":
        text = (node.text or "").strip()
        if not text:
            raise ConversionError("empty mi")
        symbols.add(text)
        if text in GREEK:
            return GREEK[text]
        if len(text) == 1:
            return text
        return r"\mathrm{" + text + "}"
    if tag == "mn":
        text = (node.text or "").strip()
        if not re.fullmatch(r"[-+]?\d+(?:\.\d+)?", text):
            raise ConversionError(f"non-numeric mn: {text!r}")
        return text
    if tag == "mo":
        text = (node.text or "").strip()
        if text in OPERATORS:
            return OPERATORS[text]
        if len(text) == 1:
            return text
        raise ConversionError(f"unknown operator {text!r}")
    if tag == "mtext":
        return r"\text{" + (node.text or "") + "}"
    if tag == "mspace":
        return ""
    if tag == "mfrac":
        if len(children) != 2:
            raise ConversionError("mfrac needs exactly 2 children")
        return r"\frac{" + convert(children[0], symbols) + "}{" + convert(children[1], symbols) + "}"
    if tag in {"msup", "msub", "msubsup"}:
        expected = {"msup": 2, "msub": 2, "msubsup": 3}[tag]
        if len(children) != expected:
            raise ConversionError(f"{tag} needs {expected} children")
        base = convert(children[0], symbols)
        if tag == "msup":
            return base + "^{" + convert(children[1], symbols) + "}"
        if tag == "msub":
            return base + "_{" + convert(children[1], symbols) + "}"
        return base + "_{" + convert(children[1], symbols) + "}^{" + convert(children[2], symbols) + "}"
    if tag == "msqrt":
        return r"\sqrt{" + " ".join(convert(child, symbols) for child in children) + "}"
    if tag == "mroot":
        if len(children) != 2:
            raise ConversionError("mroot needs base and index")
        return r"\sqrt[" + convert(children[1], symbols) + "]{" + convert(children[0], symbols) + "}"
    if tag == "mfenced":
        if not children:
            raise ConversionError("empty mfenced")
        open_char = node.get("open", "(")
        close_char = node.get("close", ")")
        separators = node.get("separators", ",")
        parts = [convert(child, symbols) for child in children]
        joined = parts[0]
        for index, part in enumerate(parts[1:]):
            sep = separators[index] if index < len(separators) else (separators[-1] if separators else "")
            joined += sep + " " + part
        return r"\left" + open_char + " " + joined + " " + r"\right" + close_char
    if tag in {"munder", "mover", "munderover"}:
        if len(children) < 2:
            raise ConversionError(f"{tag} needs base and script")
        base = convert(children[0], symbols)
        if base in BIG_OPERATORS:
            out = base
            if tag in {"munder", "munderover"}:
                out += "_{" + convert(children[1], symbols) + "}"
            if tag == "mover":
                out += "^{" + convert(children[1], symbols) + "}"
            if tag == "munderover" and len(children) == 3:
                out += "^{" + convert(children[2], symbols) + "}"
            return out
        if tag == "munder":
            return r"\underset{" + convert(children[1], symbols) + "}{" + base + "}"
        if tag == "mover":
            return r"\overset{" + convert(children[1], symbols) + "}{" + base + "}"
        return r"\underset{" + convert(children[1], symbols) + "}{\overset{" + convert(children[2], symbols) + "}{" + base + "}}"
    if tag == "mtable":
        rows = []
        for row in children:
            if local(row.tag) not in {"mtr", "mlabeledtr"}:
                raise ConversionError("mtable children must be mtr")
            cells = [convert(cell, symbols) for cell in row if local(cell.tag) == "mtd"]
            rows.append(" & ".join(cells))
        return r"\begin{matrix} " + r" \\ ".join(rows) + r" \end{matrix}"
    raise ConversionError(f"unsupported MathML element <{tag}>")


def command_parse(args):
    try:
        tree = ET.parse(args.xml)
    except ET.ParseError as error:
        emit({"status": "invalid", "errors": [f"XML parse error: {error}"]}, 1)
    formulas = []
    unparsed = []
    seen = set()
    math_nodes = []
    for element in tree.iter():
        if local(element.tag) == "formula":
            inner = [child for child in element.iter() if local(child.tag) == "math"]
            if not inner:
                unparsed.append({"formula_id": element.get("id", ""), "reason": "formula node contains no math element"})
                continue
            for math_node in inner:
                math_nodes.append((element.get("id", ""), element.get("source_id", element.get("source-id", "")), math_node))
        elif local(element.tag) == "math":
            parent_ids = element.get("id", "")
            math_nodes.append((parent_ids, element.get("source_id", element.get("source-id", "")), element))
    deduped = []
    seen_nodes = set()
    for formula_id, source_id, math_node in math_nodes:
        if id(math_node) in seen_nodes:
            continue
        seen_nodes.add(id(math_node))
        deduped.append((formula_id, source_id, math_node))
    for formula_id, source_id, math_node in deduped:
        if not formula_id:
            formula_id = math_node.get("id", "")
        if not formula_id:
            unparsed.append({"formula_id": "", "reason": "math node has no id; cannot bind provenance"})
            continue
        if formula_id in seen:
            unparsed.append({"formula_id": formula_id, "reason": "duplicate formula id"})
            continue
        seen.add(formula_id)
        symbols = set()
        try:
            latex = convert(math_node, symbols)
        except ConversionError as error:
            unparsed.append({"formula_id": formula_id, "source_id": source_id, "reason": str(error)})
            continue
        formulas.append({"formula_id": formula_id, "source_id": source_id, "latex": latex, "symbols": sorted(symbols), "status": "parsed"})
    payload = {"case_id": clean_text(args.case_id), "output_contract": None, "formula_count": len(formulas), "formulas": formulas, "unparsed": unparsed}
    write_json(args.out, payload)
    emit({"status": "parsed", "formula_count": len(formulas), "unparsed_count": len(unparsed), "formulas_output": args.out})


def parse_unit_token(token):
    token = token.strip()
    if token == "1":
        return (0,) * 6, 1.0
    if token in {"degC", "\u00b0C"}:
        return ("affine_c",)
    if token in {"degF", "\u00b0F"}:
        return ("affine_f",)
    match = re.fullmatch(r"([A-Za-z\u00b5\u03bc]+)(?:\*\*(-?\d+)|\^(-?\d+)|(-?\d+))?", token)
    if not match:
        raise ValueError(f"unparseable unit token {token!r}")
    name = match.group(1)
    exponent = int(next((group for group in match.groups()[1:] if group is not None), None) or 1)
    if name in BASE_UNITS:
        dims, factor = BASE_UNITS[name]
    else:
        prefix = next((prefix for prefix in sorted(PREFIXES, key=len, reverse=True) if name.startswith(prefix) and name[len(prefix):] in BASE_UNITS), None)
        if prefix is None:
            raise ValueError(f"unknown unit {name!r}")
        dims, base_factor = BASE_UNITS[name[len(prefix):]]
        factor = base_factor * PREFIXES[prefix]
    return tuple(value * exponent for value in dims), factor ** exponent


def parse_unit(unit):
    unit = clean_text(unit)
    if not unit:
        raise ValueError("empty unit")
    if unit in {"degC", "\u00b0C", "degF", "\u00b0F"}:
        return parse_unit_token(unit)
    parts = re.split(r"([*/])", unit.replace("**", "^"))
    dims = [0] * 6
    factor = 1.0
    sign = 1
    index = 0
    while index < len(parts):
        token = parts[index]
        if token == "*":
            sign = 1
        elif token == "/":
            sign = -1
        elif token.strip():
            token_dims, token_factor = parse_unit_token(token)
            dims = [left + sign * right for left, right in zip(dims, token_dims)]
            factor *= token_factor ** sign
        index += 1
    return tuple(dims), factor


def dims_text(dims):
    parts = [f"{key}^{value}" if value != 1 else key for key, value in zip(DIM_KEYS, dims) if value]
    return "*".join(parts) if parts else "dimensionless"


def convert_to_si(value, unit):
    parsed = parse_unit(unit)
    if parsed[0] == "affine_c":
        return value + 273.15, (0, 0, 0, 0, 1, 0), 1.0
    if parsed[0] == "affine_f":
        return (value - 32.0) * 5.0 / 9.0 + 273.15, (0, 0, 0, 0, 1, 0), 1.0
    dims, factor = parsed
    return value * factor, dims, factor


ALLOWED_FUNCS = {"sqrt": math.sqrt, "exp": math.exp, "log": math.log, "log10": math.log10, "sin": math.sin, "cos": math.cos, "tan": math.tan, "abs": abs}


def eval_expr(node, bindings):
    """Return (si_value, dims). bindings: name -> (si_value, dims)."""
    if isinstance(node, ast.Expression):
        return eval_expr(node.body, bindings)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value), (0,) * 6
    if isinstance(node, ast.Name):
        if node.id not in bindings:
            raise ValueError(f"symbol {node.id!r} has no binding")
        return bindings[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value, dims = eval_expr(node.operand, bindings)
        return (-value if isinstance(node.op, ast.USub) else value), dims
    if isinstance(node, ast.BinOp):
        left, left_dims = eval_expr(node.left, bindings)
        right, right_dims = eval_expr(node.right, bindings)
        if isinstance(node.op, (ast.Add, ast.Sub)):
            if left_dims != right_dims:
                raise ValueError(f"unit mismatch in +/-: {dims_text(left_dims)} vs {dims_text(right_dims)}")
            return (left + right if isinstance(node.op, ast.Add) else left - right), left_dims
        if isinstance(node.op, ast.Mult):
            return left * right, tuple(a + b for a, b in zip(left_dims, right_dims))
        if isinstance(node.op, ast.Div):
            if right == 0:
                raise ValueError("division by zero")
            return left / right, tuple(a - b for a, b in zip(left_dims, right_dims))
        if isinstance(node.op, ast.Pow):
            if right_dims != (0,) * 6 or right != int(right):
                raise ValueError("exponent must be a dimensionless integer")
            exponent = int(right)
            return left ** exponent, tuple(value * exponent for value in left_dims)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ALLOWED_FUNCS and len(node.args) == 1 and not node.keywords:
        value, dims = eval_expr(node.args[0], bindings)
        name = node.func.id
        if name == "sqrt":
            if any(part % 2 for part in dims):
                raise ValueError("sqrt of dimensional quantity with odd exponents")
            if value < 0:
                raise ValueError("sqrt of negative value")
            return math.sqrt(value), tuple(part // 2 for part in dims)
        if dims != (0,) * 6:
            raise ValueError(f"{name} requires a dimensionless argument")
        return ALLOWED_FUNCS[name](value), dims
    raise ValueError(f"unsupported expression element: {ast.dump(node)[:80]}")


def command_evaluate(args):
    bindings_doc = read_json(args.bindings)
    reported = read_json(args.reported)
    if args.tolerance < 0:
        emit({"status": "invalid", "errors": ["tolerance must be >= 0"]}, 1)
    payload = {"expression": args.expr, "tolerance": args.tolerance, "bindings": bindings_doc}
    try:
        tree = ast.parse(args.expr, mode="eval")
        bindings = {}
        for name, entry in bindings_doc.items():
            if not isinstance(entry, dict) or not isinstance(entry.get("value"), (int, float)) or isinstance(entry.get("value"), bool):
                raise ValueError(f"binding {name!r} needs numeric value")
            si_value, dims, _ = convert_to_si(entry["value"], entry.get("unit", "dimensionless"))
            bindings[name] = (si_value, dims)
        computed_si, computed_dims = eval_expr(tree, bindings)
        if not isinstance(reported, dict) or not isinstance(reported.get("value"), (int, float)) or isinstance(reported.get("value"), bool):
            raise ValueError("reported needs numeric value")
        reported_si, reported_dims, reported_factor = convert_to_si(reported["value"], reported.get("unit", "dimensionless"))
        payload.update({"computed_si": computed_si, "computed_dimensions": dims_text(computed_dims), "reported_si": reported_si, "reported_dimensions": dims_text(reported_dims)})
        if computed_dims != reported_dims:
            payload["verdict"] = "unit_mismatch"
            payload["reason"] = f"computed {dims_text(computed_dims)} but reported {dims_text(reported_dims)}"
        else:
            scale = max(abs(computed_si), abs(reported_si), 1e-300)
            relative_error = abs(computed_si - reported_si) / scale
            payload["relative_error"] = relative_error
            payload["computed_in_reported_unit"] = computed_si / reported_factor if reported_factor else None
            payload["verdict"] = "within_tolerance" if relative_error <= args.tolerance else "deviation"
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError) as error:
        payload["verdict"] = "error"
        payload["reason"] = str(error)
    write_json(args.out, payload)
    emit({"status": "evaluated", "verdict": payload["verdict"], "evaluation_output": args.out})


def command_check(args):
    formulas_doc = read_json(args.formulas)
    variables_doc = read_json(args.variables)
    evaluations_doc = read_json(args.evaluations)
    result = read_json(args.result)
    errors = []
    warnings = []
    if not isinstance(result, dict):
        emit({"status": "invalid", "errors": ["result must be an object"]}, 1)
    formulas = {item["formula_id"]: item for item in formulas_doc.get("formulas", []) if isinstance(item, dict)}
    unparsed_ids = {item.get("formula_id") for item in formulas_doc.get("unparsed", []) if isinstance(item, dict)}
    source_text = Path(args.source_text).read_text(encoding="utf-8") if args.source_text else ""
    variables = variables_doc.get("variables", [])
    if not isinstance(variables, list):
        errors.append("variables.variables must be an array")
        variables = []
    covered = set()
    for index, entry in enumerate(variables):
        label = f"variables[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{label}: not an object")
            continue
        formula_id, symbol = entry.get("formula_id"), entry.get("symbol")
        if formula_id not in formulas:
            errors.append(f"{label}: unknown formula_id {formula_id!r}")
            continue
        if symbol not in formulas[formula_id]["symbols"]:
            errors.append(f"{label}: symbol {symbol!r} does not occur in formula {formula_id} (fabricated symbol)")
            continue
        kind = entry.get("definition_kind")
        if kind not in DEF_KINDS:
            errors.append(f"{label}: definition_kind must be stated/inferred/common_knowledge")
            continue
        if kind == "stated":
            quote = entry.get("definition_quote")
            if not isinstance(quote, str) or not quote.strip() or quote not in source_text:
                errors.append(f"{label}: stated definition needs a verbatim quote from the source text")
            if not clean_text(entry.get("source_locator")):
                errors.append(f"{label}: stated definition needs source_locator")
        elif not clean_text(entry.get("notes")):
            errors.append(f"{label}: {kind} definition needs notes explaining the basis")
        covered.add((formula_id, symbol))
    gaps = variables_doc.get("symbol_gaps", [])
    if not isinstance(gaps, list):
        errors.append("variables.symbol_gaps must be an array")
        gaps = []
    for index, gap in enumerate(gaps):
        if not isinstance(gap, dict) or gap.get("formula_id") not in formulas or not clean_text(gap.get("symbol")) or not clean_text(gap.get("reason")):
            errors.append(f"symbol_gaps[{index}]: known formula_id, symbol and reason required")
            continue
        covered.add((gap["formula_id"], gap["symbol"]))
    for formula_id, formula in formulas.items():
        missing = [symbol for symbol in formula["symbols"] if (formula_id, symbol) not in covered]
        if missing:
            errors.append(f"formula {formula_id}: symbols without definition or declared gap: {missing}")
    evaluations = evaluations_doc.get("evaluations", [])
    if not isinstance(evaluations, list):
        errors.append("evaluations.evaluations must be an array")
        evaluations = []
    for index, evaluation in enumerate(evaluations):
        label = f"evaluations[{index}]"
        if not isinstance(evaluation, dict) or not clean_text(evaluation.get("evaluation_id")):
            errors.append(f"{label}: evaluation_id required")
            continue
        if evaluation.get("formula_id") not in formulas:
            errors.append(f"{label}: evaluation references unknown/unparsed formula {evaluation.get('formula_id')!r}")
        if evaluation.get("verdict") not in {"within_tolerance", "deviation", "unit_mismatch", "error"}:
            errors.append(f"{label}: invalid verdict")
    case_id = clean_text(formulas_doc.get("case_id"))
    if case_id and result.get("case_id") != case_id:
        errors.append("result case_id does not match input")
    status = clean_text(result.get("status"))
    if status not in {"complete", "partial", "insufficient_evidence", "failed"}:
        errors.append("result.status must be complete/partial/insufficient_evidence/failed")
    if not formulas:
        if evaluations:
            errors.append("no source formulas available; evaluations would be fabricated")
        if status not in {"partial", "insufficient_evidence", "failed"}:
            errors.append("missing formula representation branch must report partial/insufficient_evidence, not complete")
    if unparsed_ids and status == "complete":
        errors.append("unparsed formulas exist; result cannot be complete")
    contract = formulas_doc.get("output_contract")
    if isinstance(contract, dict):
        for key in contract.get("required", []):
            if key not in result:
                errors.append(f"result missing output_contract field: {key}")
    result_text = json.dumps(result, ensure_ascii=False)
    for formula_id in list(formulas) + [fid for fid in unparsed_ids if fid]:
        if formula_id not in result_text:
            errors.append(f"result has no traceable reference to formula {formula_id}")
    if not any(key in result for key in ("uncertainty", "limitations", "uncertainties")):
        warnings.append("no uncertainty/limitations field; confirm output_contract")
    emit({"status": "invalid" if errors else ("checked_with_warnings" if warnings else "checked"), "formula_count": len(formulas), "unparsed_count": len(unparsed_ids), "evaluation_count": len(evaluations), "errors": errors[:60], "warnings": warnings}, 1 if errors else 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    parse = sub.add_parser("parse")
    parse.add_argument("--xml", required=True)
    parse.add_argument("--out", required=True)
    parse.add_argument("--case-id", default="")
    parse.set_defaults(func=command_parse)
    evaluate = sub.add_parser("evaluate")
    evaluate.add_argument("--expr", required=True)
    evaluate.add_argument("--bindings", required=True)
    evaluate.add_argument("--reported", required=True)
    evaluate.add_argument("--tolerance", type=float, required=True)
    evaluate.add_argument("--out", required=True)
    evaluate.set_defaults(func=command_evaluate)
    check = sub.add_parser("check")
    check.add_argument("--formulas", required=True)
    check.add_argument("--variables", required=True)
    check.add_argument("--evaluations", required=True)
    check.add_argument("--result", required=True)
    check.add_argument("--source-text", default=None)
    check.set_defaults(func=command_check)
    args = parser.parse_args()
    try:
        args.func(args)
    except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError) as error:
        emit({"status": "error", "message": str(error)}, 2)


if __name__ == "__main__":
    main()
