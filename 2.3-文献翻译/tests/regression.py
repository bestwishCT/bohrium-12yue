#!/usr/bin/env python3
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/transcheck.py"


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    return json.loads(completed.stdout)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def base_source():
    return {
        "case_id": "synthetic-trans-001", "source_language": "en", "target_language": "zh",
        "output_contract": {"required": ["case_id", "status", "pairs", "glossary", "uncertainty"]},
        "paragraphs": [
            {"para_id": "P001", "page": 1, "locator": "Abstract", "text": "Graphene oxide membranes show a permeance of 12.5 L m-2 h-1 under 2 bar, consistent with prior reports [12]."},
            {"para_id": "P002", "page": 2, "locator": "Section 3.1", "text": "As shown in Figure 2, the rejection rate reaches 98.2% at pH 7, while Equation 3 predicts the flux decline."},
            {"para_id": "P003", "page": 3, "locator": "Section 4", "text": "The graphene oxide layer is not delaminated after 30 days; see Table 1 and Ref. [5, 6]."},
        ],
    }


def base_glossary():
    return [
        {"source_term": "graphene oxide", "target_term": "氧化石墨烯", "rejected_variants": ["石墨烯氧化物"]},
        {"source_term": "permeance", "target_term": "渗透通量"},
    ]


def base_translation():
    return [
        {"para_id": "P001", "source_text": base_source()["paragraphs"][0]["text"], "target_text": "氧化石墨烯膜在 2 bar 下的渗透通量为 12.5 L m-2 h-1，与先前报道 [12] 一致。", "status": "translated", "number_exemptions": [], "notes": ""},
        {"para_id": "P002", "source_text": base_source()["paragraphs"][1]["text"], "target_text": "如图2所示，在 pH 7 时截留率达到 98.2%，而式3预测了通量下降。", "status": "translated", "number_exemptions": [], "notes": ""},
        {"para_id": "P003", "source_text": base_source()["paragraphs"][2]["text"], "target_text": "30 天后氧化石墨烯层未发生分层；见表1及文献 [5, 6]。", "status": "translated", "number_exemptions": [], "notes": ""},
    ]


def base_result(translation=None):
    translation = translation if translation is not None else base_translation()
    return {
        "case_id": "synthetic-trans-001", "status": "complete",
        "pairs": [{"para_id": item["para_id"], "target_text": item.get("target_text", "")} for item in translation],
        "glossary": base_glossary(), "uncertainty": [],
    }


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        write(work / "source.json", base_source())
        segmented = run(["segment", "--source", str(work / "source.json"), "--out", str(work)])
        assert segmented["paragraph_count"] == 3
        template = json.loads((work / "translation.template.json").read_text(encoding="utf-8"))
        assert [item["para_id"] for item in template] == ["P001", "P002", "P003"]
        segments = json.loads((work / "segments.json").read_text(encoding="utf-8"))
        assert segments["segments"][1]["protected_tokens"]["references"] == ["fig:2", "eq:3"]
        first_hash = hashlib.sha256((work / "segments.json").read_bytes()).hexdigest()
        run(["segment", "--source", str(work / "source.json"), "--out", str(work)])
        assert first_hash == hashlib.sha256((work / "segments.json").read_bytes()).hexdigest()
        passed.append("segmentation, protected token inventory, deterministic template")

        write(work / "glossary.json", base_glossary())
        write(work / "translation.json", base_translation())
        write(work / "result.json", base_result())

        def check(translation=None, glossary=None, result=None, source=None, expected=0):
            write(work / "t.json", translation if translation is not None else base_translation())
            write(work / "g.json", glossary if glossary is not None else base_glossary())
            write(work / "s.json", source if source is not None else base_source())
            write(work / "r.json", result if result is not None else base_result(translation))
            return run(["check", "--source", str(work / "s.json"), "--glossary", str(work / "g.json"), "--translation", str(work / "t.json"), "--result", str(work / "r.json")], expected)

        assert check()["status"] == "checked"
        passed.append("glossary-locked full translation with preserved numbers/citations/refs accepted")

        bad = base_translation()
        del bad[1]
        rejected = check(translation=bad, expected=1)
        assert any("missing paragraphs" in message for message in rejected["errors"])
        passed.append("missing paragraph rejected")

        bad = base_translation()
        bad.append(copy.deepcopy(bad[0]))
        rejected = check(translation=bad, expected=1)
        assert any("duplicate paragraph" in message for message in rejected["errors"])
        passed.append("duplicate paragraph rejected")

        bad = base_translation()
        bad[0], bad[1] = bad[1], bad[0]
        rejected = check(translation=bad, expected=1)
        assert any("order differs" in message for message in rejected["errors"])
        passed.append("paragraph order mismatch rejected")

        bad = base_glossary()
        bad.append({"source_term": "quantum entanglement", "target_term": "量子纠缠"})
        rejected = check(glossary=bad, expected=1)
        assert any("fabricated term" in message for message in rejected["errors"])
        passed.append("glossary term absent from source rejected")

        bad = base_translation()
        bad[0]["target_text"] = bad[0]["target_text"].replace("氧化石墨烯", "石墨烯氧化物")
        rejected = check(translation=bad, expected=1)
        assert any("locked translation" in message for message in rejected["errors"])
        assert any("rejected variant" in message for message in rejected["errors"])
        passed.append("glossary inconsistency and rejected variant caught")

        bad = base_translation()
        bad[0]["target_text"] = bad[0]["target_text"].replace("12.5", "十二点五")
        rejected = check(translation=bad, expected=1)
        assert any("numbers lost" in message for message in rejected["errors"])
        bad[0]["number_exemptions"] = [{"source_token": "99.9", "reason": "spelled out"}]
        rejected = check(translation=bad, expected=1)
        assert any("not present in source" in message for message in rejected["errors"])
        bad[0]["number_exemptions"] = [{"source_token": "12.5", "reason": "spelled out in Chinese numerals"}]
        assert check(translation=bad)["status"] in {"checked", "checked_with_warnings"}
        passed.append("lost number rejected; exemption must be real and justified")

        bad = base_translation()
        bad[0]["target_text"] = bad[0]["target_text"].replace(" [12]", "")
        rejected = check(translation=bad, expected=1)
        assert any("citations lost" in message for message in rejected["errors"])
        passed.append("dropped citation marker rejected")

        bad = base_translation()
        bad[1]["target_text"] = bad[1]["target_text"].replace("如图2所示", "如上图所示")
        rejected = check(translation=bad, expected=1)
        assert any("references lost" in message for message in rejected["errors"])
        passed.append("figure reference replaced by vague pointer rejected")

        bad = base_translation()
        bad[2]["status"] = "untranslated"
        bad[2]["target_text"] = ""
        bad[2]["notes"] = ""
        rejected = check(translation=bad, expected=1)
        assert any("requires reason" in message for message in rejected["errors"])
        bad[2]["notes"] = "source paragraph garbled in extraction; needs manual confirmation"
        rejected = check(translation=bad, expected=1)
        assert any("cannot be complete" in message for message in rejected["errors"])
        partial_result = base_result(bad)
        partial_result["status"] = "partial"
        assert check(translation=bad, result=partial_result)["status"] in {"checked", "checked_with_warnings"}
        passed.append("untranslated honesty: reason required, complete blocked, partial accepted")

        bad = base_translation()
        bad[0]["target_text"] = bad[0]["source_text"]
        rejected = check(translation=bad, expected=1)
        assert any("not a translation" in message for message in rejected["errors"])
        passed.append("source copied as target rejected")

        bad_result = base_result()
        del bad_result["glossary"]
        rejected = check(result=bad_result, expected=1)
        assert any("output_contract field: glossary" in message for message in rejected["errors"])
        bad_result = base_result()
        bad_result["pairs"] = [bad_result["pairs"][0]]
        rejected = check(result=bad_result, expected=1)
        assert any("no traceable reference to paragraph P002" in message for message in rejected["errors"])
        passed.append("contract field and per-paragraph traceability enforced")

        empty_source = base_source()
        empty_source["paragraphs"] = []
        empty_result = {"case_id": "synthetic-trans-001", "status": "complete", "pairs": [], "glossary": [], "uncertainty": ["empty source"]}
        assert check(translation=[], glossary=[], result=empty_result, source=empty_source)["status"] in {"checked", "checked_with_warnings"}
        passed.append("empty source yields valid empty delivery")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
