#!/usr/bin/env python3
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/eqcheck.py"

XML = """<formulas>
 <formula id="EQ1" source_id="publisher-p4-eq1">
  <math xmlns="http://www.w3.org/1998/Math/MathML">
   <mrow><mi>E</mi><mo>=</mo><mfrac><mn>1</mn><mn>2</mn></mfrac><mi>m</mi><msup><mi>v</mi><mn>2</mn></msup></mrow>
  </math>
 </formula>
 <formula id="EQ2" source_id="publisher-p5-eq2">
  <math><mrow><mi>lambda</mi><mo>=</mo><mfrac><mi>h</mi><mrow><mi>m</mi><mi>v</mi></mrow></mfrac></mrow></math>
 </formula>
</formulas>
"""

SOURCE_TEXT = "The kinetic energy E is defined with mass m in kg and velocity v in m/s. Equation EQ1 gives the energy. Here h is the Planck constant and lambda the wavelength."


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    return json.loads(completed.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def base_variables():
    return {"variables": [
        {"formula_id": "EQ1", "symbol": "E", "definition_kind": "stated", "definition_quote": "The kinetic energy E is defined", "source_locator": "synthetic source sentence 1", "unit": "J", "notes": ""},
        {"formula_id": "EQ1", "symbol": "m", "definition_kind": "stated", "definition_quote": "mass m in kg", "source_locator": "synthetic source sentence 1", "unit": "kg", "notes": ""},
        {"formula_id": "EQ1", "symbol": "v", "definition_kind": "stated", "definition_quote": "velocity v in m/s", "source_locator": "synthetic source sentence 1", "unit": "m/s", "notes": ""},
        {"formula_id": "EQ2", "symbol": "lambda", "definition_kind": "stated", "definition_quote": "lambda the wavelength", "source_locator": "synthetic source sentence 3", "unit": "m", "notes": ""},
        {"formula_id": "EQ2", "symbol": "h", "definition_kind": "stated", "definition_quote": "h is the Planck constant", "source_locator": "synthetic source sentence 3", "unit": "J*s", "notes": ""},
        {"formula_id": "EQ2", "symbol": "m", "definition_kind": "inferred", "definition_quote": None, "source_locator": None, "unit": "kg", "notes": "same symbol role as EQ1 per surrounding text; needs author confirmation"},
        {"formula_id": "EQ2", "symbol": "v", "definition_kind": "inferred", "definition_quote": None, "source_locator": None, "unit": "m/s", "notes": "same symbol role as EQ1 per surrounding text; needs author confirmation"},
    ], "symbol_gaps": []}


def base_result():
    return {"case_id": "synthetic-eq-001", "status": "complete", "formulas": [{"formula_id": "EQ1"}, {"formula_id": "EQ2"}], "evaluations": [{"evaluation_id": "V1", "formula_id": "EQ1", "verdict": "within_tolerance"}], "uncertainty": ["EQ2 m/v definitions inferred"]}


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        (work / "formulas.xml").write_text(XML, encoding="utf-8")
        (work / "source.txt").write_text(SOURCE_TEXT, encoding="utf-8")
        parsed = run(["parse", "--xml", str(work / "formulas.xml"), "--out", str(work / "formulas.json"), "--case-id", "synthetic-eq-001"])
        formulas_doc = json.loads((work / "formulas.json").read_text(encoding="utf-8"))
        by_id = {item["formula_id"]: item for item in formulas_doc["formulas"]}
        assert parsed["formula_count"] == 2
        assert by_id["EQ1"]["latex"] == r"E = \frac{1}{2} m v^{2}", by_id["EQ1"]
        assert by_id["EQ2"]["latex"] == r"\lambda = \frac{h}{m v}", by_id["EQ2"]
        assert by_id["EQ1"]["symbols"] == ["E", "m", "v"]
        assert by_id["EQ1"]["source_id"] == "publisher-p4-eq1"
        first_hash = hashlib.sha256((work / "formulas.json").read_bytes()).hexdigest()
        run(["parse", "--xml", str(work / "formulas.xml"), "--out", str(work / "formulas.json"), "--case-id", "synthetic-eq-001"])
        assert first_hash == hashlib.sha256((work / "formulas.json").read_bytes()).hexdigest()
        passed.append("MathML fraction/superscript/greek conversion exact and deterministic")

        write(work / "bindings.json", {"m": {"value": 2, "unit": "kg"}, "v": {"value": 3, "unit": "m/s"}})
        write(work / "reported.json", {"value": 9, "unit": "J"})
        evaluation = run(["evaluate", "--expr", "0.5*m*v**2", "--bindings", str(work / "bindings.json"), "--reported", str(work / "reported.json"), "--tolerance", "0.01", "--out", str(work / "eval.json")])
        assert evaluation["verdict"] == "within_tolerance"
        record = json.loads((work / "eval.json").read_text(encoding="utf-8"))
        assert record["computed_si"] == 9.0 and record["computed_dimensions"] == "kg*m^2*s^-2"
        write(work / "reported-mj.json", {"value": 9000, "unit": "mJ"})
        evaluation = run(["evaluate", "--expr", "0.5*m*v**2", "--bindings", str(work / "bindings.json"), "--reported", str(work / "reported-mj.json"), "--tolerance", "0.01", "--out", str(work / "eval-mj.json")])
        assert evaluation["verdict"] == "within_tolerance"
        passed.append("kinetic energy recomputation and prefix unit conversion exact")

        write(work / "reported-bad-unit.json", {"value": 9, "unit": "kg"})
        evaluation = run(["evaluate", "--expr", "0.5*m*v**2", "--bindings", str(work / "bindings.json"), "--reported", str(work / "reported-bad-unit.json"), "--tolerance", "0.01", "--out", str(work / "eval-bad-unit.json")])
        assert evaluation["verdict"] == "unit_mismatch"
        passed.append("dimensional mismatch detected")

        write(work / "reported-magnitude.json", {"value": 90, "unit": "J"})
        evaluation = run(["evaluate", "--expr", "0.5*m*v**2", "--bindings", str(work / "bindings.json"), "--reported", str(work / "reported-magnitude.json"), "--tolerance", "0.01", "--out", str(work / "eval-magnitude.json")])
        assert evaluation["verdict"] == "deviation"
        passed.append("order-of-magnitude error detected")

        write(work / "bindings-zero.json", {"m": {"value": 2, "unit": "kg"}, "v": {"value": 0, "unit": "m/s"}})
        evaluation = run(["evaluate", "--expr", "m/v", "--bindings", str(work / "bindings-zero.json"), "--reported", str(work / "reported.json"), "--tolerance", "0.01", "--out", str(work / "eval-zero.json")])
        assert evaluation["verdict"] == "error"
        run(["evaluate", "--expr", "0.5*m*v**2", "--bindings", str(work / "bindings.json"), "--reported", str(work / "reported.json"), "--tolerance", "-0.1", "--out", str(work / "eval-neg.json")], 1)
        passed.append("division by zero honest error; negative tolerance rejected")

        formulas_doc["output_contract"] = {"required": ["case_id", "status", "formulas", "uncertainty"]}
        write(work / "formulas.json", formulas_doc)
        write(work / "variables.json", base_variables())
        write(work / "evaluations.json", {"evaluations": [{"evaluation_id": "V1", "formula_id": "EQ1", "verdict": "within_tolerance"}]})
        write(work / "result.json", base_result())

        def check(variables=None, evaluations=None, result=None, formulas=None, expected=0):
            write(work / "v.json", variables if variables is not None else base_variables())
            write(work / "e.json", evaluations if evaluations is not None else {"evaluations": [{"evaluation_id": "V1", "formula_id": "EQ1", "verdict": "within_tolerance"}]})
            write(work / "r.json", result if result is not None else base_result())
            write(work / "f.json", formulas if formulas is not None else formulas_doc)
            return run(["check", "--formulas", str(work / "f.json"), "--variables", str(work / "v.json"), "--evaluations", str(work / "e.json"), "--result", str(work / "r.json"), "--source-text", str(work / "source.txt")], expected)

        assert check()["status"] == "checked"
        passed.append("full symbol provenance and traceable evaluation accepted")

        bad = base_variables()
        bad["variables"].append({"formula_id": "EQ1", "symbol": "q", "definition_kind": "stated", "definition_quote": "The kinetic energy E is defined", "source_locator": "x", "unit": "C"})
        rejected = check(variables=bad, expected=1)
        assert any("fabricated symbol" in message for message in rejected["errors"])
        passed.append("symbol absent from formula rejected")

        bad = base_variables()
        bad["variables"][0]["definition_quote"] = "E is famously equal to mc squared"
        rejected = check(variables=bad, expected=1)
        assert any("verbatim quote" in message for message in rejected["errors"])
        passed.append("stated definition without verbatim source quote rejected")

        bad = base_variables()
        bad["variables"] = [item for item in bad["variables"] if not (item["formula_id"] == "EQ2" and item["symbol"] == "v")]
        rejected = check(variables=bad, expected=1)
        assert any("symbols without definition or declared gap" in message for message in rejected["errors"])
        passed.append("symbol coverage leak rejected")

        bad = base_variables()
        bad["variables"][5]["notes"] = ""
        rejected = check(variables=bad, expected=1)
        assert any("needs notes" in message for message in rejected["errors"])
        passed.append("inferred definition without basis rejected")

        rejected = check(evaluations={"evaluations": [{"evaluation_id": "V9", "formula_id": "EQ99", "verdict": "within_tolerance"}]}, expected=1)
        assert any("unknown/unparsed formula" in message for message in rejected["errors"])
        passed.append("evaluation of nonexistent formula rejected")

        empty_formulas = {"case_id": "synthetic-eq-001", "output_contract": formulas_doc["output_contract"], "formulas": [], "unparsed": []}
        empty_result = {"case_id": "synthetic-eq-001", "status": "partial", "formulas": [], "uncertainty": ["source snapshot has no formula representation"]}
        assert check(variables={"variables": [], "symbol_gaps": []}, evaluations={"evaluations": []}, result=empty_result, formulas=empty_formulas)["status"] in {"checked", "checked_with_warnings"}
        rejected = check(variables={"variables": [], "symbol_gaps": []}, evaluations={"evaluations": []}, result={**empty_result, "status": "complete"}, formulas=empty_formulas, expected=1)
        assert any("missing formula representation branch" in message for message in rejected["errors"])
        rejected = check(variables={"variables": [], "symbol_gaps": []}, evaluations={"evaluations": [{"evaluation_id": "V1", "formula_id": "EQ1", "verdict": "within_tolerance"}]}, result=empty_result, formulas=empty_formulas, expected=1)
        assert any("would be fabricated" in message for message in rejected["errors"])
        passed.append("missing-input branch: partial required, fabricated evaluation rejected")

        (work / "broken.xml").write_text("<formulas><formula id='X'>", encoding="utf-8")
        rejected = run(["parse", "--xml", str(work / "broken.xml"), "--out", str(work / "broken.json")], 1)
        assert any("XML parse error" in message for message in rejected["errors"])
        passed.append("malformed XML rejected")

        (work / "unsupported.xml").write_text('<formulas><formula id="EQ3"><math><maction actiontype="toggle"><mn>1</mn><mn>2</mn></maction></math></formula></formulas>', encoding="utf-8")
        run(["parse", "--xml", str(work / "unsupported.xml"), "--out", str(work / "unsupported.json"), "--case-id", "synthetic-eq-001"])
        unsupported = json.loads((work / "unsupported.json").read_text(encoding="utf-8"))
        assert unsupported["formula_count"] == 0 and unsupported["unparsed"][0]["formula_id"] == "EQ3"
        unsupported["output_contract"] = formulas_doc["output_contract"]
        partial_result = {"case_id": "synthetic-eq-001", "status": "partial", "formulas": [{"formula_id": "EQ3", "status": "unparsed"}], "uncertainty": ["unsupported MathML element"]}
        assert check(variables={"variables": [], "symbol_gaps": []}, evaluations={"evaluations": []}, result=partial_result, formulas=unsupported)["status"] in {"checked", "checked_with_warnings"}
        rejected = check(variables={"variables": [], "symbol_gaps": []}, evaluations={"evaluations": []}, result={**partial_result, "status": "complete"}, formulas=unsupported, expected=1)
        assert any("unparsed formulas exist" in message for message in rejected["errors"])
        passed.append("unsupported MathML honestly unparsed; complete blocked")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
