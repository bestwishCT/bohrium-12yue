#!/usr/bin/env python3
"""Synthetic regression for the statistics skill (no formal case answers)."""
import copy
import hashlib
import importlib.util
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission/scripts/stats.py"


def load_module():
    spec = importlib.util.spec_from_file_location("stats", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(arguments, expected=0):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"expected exit {expected}, got {completed.returncode}: {completed.stdout}\n{completed.stderr}")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError:
        raise AssertionError(completed.stdout + completed.stderr)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_csv(path, header, rows):
    lines = [",".join(header)] + [",".join(str(cell) for cell in row) for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def entry(kind, params, result):
    return {"kind": kind, "params": params, "result": result}


def main():
    module = load_module()
    passed = []
    assert abs(module.chi2_sf(3.841459, 1) - 0.05) < 1e-4
    assert abs(module.f_sf(4.9646, 1, 10) - 0.05) < 1e-3
    assert abs(module.t_two_sided_p(2.228139, 10) - 0.05) < 1e-4
    assert abs(module.t_crit(0.05, 10) - 2.228139) < 1e-4
    passed.append("stdlib special functions match textbook critical values (chi2/F/t)")

    with tempfile.TemporaryDirectory(prefix="regression-", dir=ROOT) as temporary:
        work = Path(temporary)
        rng = random.Random(42)
        rows = []
        for i in range(25):
            rows.append((f"A{i}", "A", round(rng.gauss(10, 2), 4)))
        for i in range(25):
            rows.append((f"B{i}", "B", round(rng.gauss(13, 2), 4)))
        rows.append(("M1", "A", ""))
        rows.append(("M2", "A", "NA"))
        write_csv(work / "two-groups.csv", ["id", "group", "y"], rows)
        params = {"value": "y", "group": "group", "method": "auto"}
        write_json(work / "params.json", params)
        run(["test", "--data", str(work / "two-groups.csv"), "--params", str(work / "params.json"),
             "--out", str(work / "test.json")])
        result = json.loads((work / "test.json").read_text(encoding="utf-8"))
        assert result["method"] == "welch", result["method"]
        assert result["groups"]["A"]["n"] == 25 and result["groups"]["A"]["excluded_missing"] == 2
        assert result["p_value"] < 0.001 and result["effect_size"]["value"] < 0
        lo, hi = result["mean_diff_ci95"]
        assert lo < result["mean_diff"] < hi and hi < 0
        assert result["effect_size"]["ci95"] is not None
        passed.append("auto selects Welch for normal-ish groups; missing excluded not zero-filled; effect size + CI present")

        results_path = work / "results.json"
        write_json(results_path, {"entries": [entry("test", params, result)]})
        run(["check", "--data", str(work / "two-groups.csv"), "--results", str(results_path)])
        passed.append("check accepts genuine recomputed test result")

        tampered = copy.deepcopy(result)
        tampered["p_value"] = 0.049 if result["p_value"] >= 0.049 else 0.2
        write_json(work / "tampered-p.json", {"entries": [entry("test", params, tampered)]})
        rejected = run(["check", "--data", str(work / "two-groups.csv"), "--results", str(work / "tampered-p.json")], 1)
        assert any("p_value" in message for message in rejected["errors"]), rejected
        passed.append("fabricated p-value rejected by recomputation")

        zero_filled = copy.deepcopy(result)
        zero_filled["groups"]["A"]["n"] = 27
        zero_filled["groups"]["A"]["excluded_missing"] = 0
        write_json(work / "zero-filled.json", {"entries": [entry("test", params, zero_filled)]})
        rejected = run(["check", "--data", str(work / "two-groups.csv"), "--results", str(work / "zero-filled.json")], 1)
        assert any("groups.A.n" in message for message in rejected["errors"]), rejected
        passed.append("counting missing values as observations (n inflated) rejected")

        p_only = copy.deepcopy(result)
        del p_only["effect_size"]
        write_json(work / "p-only.json", {"entries": [entry("test", params, p_only)]})
        rejected = run(["check", "--data", str(work / "two-groups.csv"), "--results", str(work / "p-only.json")], 1)
        assert any("effect_size" in message for message in rejected["errors"]), rejected
        passed.append("p-only report without effect size rejected")

        small = [("C%d" % i, "C", round(rng.expovariate(0.2), 4)) for i in range(8)]
        small += [("D%d" % i, "D", round(rng.expovariate(0.05), 4)) for i in range(8)]
        write_csv(work / "small.csv", ["id", "group", "y"], small)
        run(["test", "--data", str(work / "small.csv"), "--params", str(work / "params.json"),
             "--out", str(work / "small-test.json")])
        small_result = json.loads((work / "small-test.json").read_text(encoding="utf-8"))
        assert small_result["method"] == "mannwhitney"
        assert any("n<20" in caveat for caveat in small_result["caveats"])
        passed.append("small skewed samples auto-select Mann-Whitney with small-sample caveat")

        three = [(f"{g}{i}", g, round(rng.gauss(mu, 2), 4)) for g, mu in (("A", 10), ("B", 12), ("C", 15)) for i in range(25)]
        write_csv(work / "three.csv", ["id", "group", "y"], three)
        write_json(work / "params-welch.json", {"value": "y", "group": "group", "method": "welch"})
        rejected = run(["test", "--data", str(work / "three.csv"), "--params", str(work / "params-welch.json"),
                        "--out", str(work / "misuse.json")], 1)
        assert any("two-sample" in message for message in rejected["errors"]), rejected
        passed.append("three groups cannot be forced into a two-sample test")

        write_json(work / "params-anova.json", {"value": "y", "group": "group", "method": "auto"})
        run(["test", "--data", str(work / "three.csv"), "--params", str(work / "params-anova.json"),
             "--out", str(work / "anova.json")])
        anova_result = json.loads((work / "anova.json").read_text(encoding="utf-8"))
        assert anova_result["method"] in ("anova", "kruskal")
        assert anova_result["effect_size"]["value"] > 0
        write_json(work / "pairwise-params.json", {"value": "y", "group": "group"})
        run(["pairwise", "--data", str(work / "three.csv"), "--params", str(work / "pairwise-params.json"),
             "--out", str(work / "pairwise.json")])
        pairwise = json.loads((work / "pairwise.json").read_text(encoding="utf-8"))
        assert pairwise["family_size"] == 3
        assert all("p_bonferroni" in c and "p_bh" in c for c in pairwise["comparisons"])
        write_json(work / "pairwise-results.json", {"entries": [entry("pairwise", {"value": "y", "group": "group"}, pairwise)]})
        run(["check", "--data", str(work / "three.csv"), "--results", str(work / "pairwise-results.json")])
        bad_pairwise = copy.deepcopy(pairwise)
        bad_pairwise["comparisons"][0]["p_bh"] = 0.0001
        write_json(work / "bad-pairwise.json", {"entries": [entry("pairwise", {"value": "y", "group": "group"}, bad_pairwise)]})
        rejected = run(["check", "--data", str(work / "three.csv"), "--results", str(work / "bad-pairwise.json")], 1)
        assert any("p_bh" in message for message in rejected["errors"]), rejected
        passed.append("pairwise family reports all pairs with corrections; tampered adjusted p rejected")

        dup_rows = rows + [rows[0]]
        write_csv(work / "dup.csv", ["id", "group", "y"], dup_rows)
        rejected = run(["test", "--data", str(work / "dup.csv"), "--params", str(work / "params.json"),
                        "--out", str(work / "dup-test.json")], 1)
        assert any("duplicate" in message for message in rejected["errors"]), rejected
        write_json(work / "params-dedupe.json", {"value": "y", "group": "group", "dedupe_key": ["id"]})
        run(["test", "--data", str(work / "dup.csv"), "--params", str(work / "params-dedupe.json"),
             "--out", str(work / "dedupe-test.json")])
        dedupe_result = json.loads((work / "dedupe-test.json").read_text(encoding="utf-8"))
        assert dedupe_result["duplicates_removed"] == 1 and dedupe_result["groups"]["A"]["n"] == 25
        passed.append("duplicates block testing unless an explicit key removes them with a count")

        corr_rows = []
        for i in range(40):
            x = round(rng.uniform(0, 10), 4)
            corr_rows.append((i, x, round(2.5 * x + rng.gauss(0, 3), 4)))
        corr_rows.append((99, "", 5.0))
        write_csv(work / "corr.csv", ["id", "x", "y"], corr_rows)
        corr_params = {"x": "x", "y": "y"}
        write_json(work / "corr-params.json", corr_params)
        run(["correlate", "--data", str(work / "corr.csv"), "--params", str(work / "corr-params.json"),
             "--out", str(work / "corr.json")])
        corr = json.loads((work / "corr.json").read_text(encoding="utf-8"))
        assert corr["causal_claim"] is False and corr["n_complete_pairs"] == 40 and corr["excluded_rows"] == 1
        assert corr["pearson_r"] > 0.8
        write_json(work / "corr-results.json", {"entries": [entry("correlation", corr_params, corr)]})
        run(["check", "--data", str(work / "corr.csv"), "--results", str(work / "corr-results.json")])
        causal = copy.deepcopy(corr)
        causal["causal_claim"] = True
        write_json(work / "causal.json", {"entries": [entry("correlation", corr_params, causal)]})
        rejected = run(["check", "--data", str(work / "corr.csv"), "--results", str(work / "causal.json")], 1)
        assert any("causal_claim=false" in message for message in rejected["errors"]), rejected
        causal2 = copy.deepcopy(corr)
        causal2["interpretation"] = "X 导致 Y 增加，相关系数证明了因果方向。"
        write_json(work / "causal2.json", {"entries": [entry("correlation", corr_params, causal2)]})
        rejected = run(["check", "--data", str(work / "corr.csv"), "--results", str(work / "causal2.json")], 1)
        assert any("causal assertion" in message for message in rejected["errors"]), rejected
        passed.append("correlation-as-causation rejected both as flag and as interpretation text")

        desc_params = {"columns": ["y"]}
        write_json(work / "desc-params.json", desc_params)
        run(["describe", "--data", str(work / "two-groups.csv"), "--params", str(work / "desc-params.json"),
             "--out", str(work / "desc.json")])
        desc = json.loads((work / "desc.json").read_text(encoding="utf-8"))
        assert desc["fields"]["y"]["n_valid"] == 50 and desc["fields"]["y"]["n_missing"] == 2
        wrong_scale = copy.deepcopy(desc)
        wrong_scale["fields"]["y"]["mean"] = desc["fields"]["y"]["mean"] * 1000
        write_json(work / "wrong-scale.json", {"entries": [entry("describe", desc_params, wrong_scale)]})
        rejected = run(["check", "--data", str(work / "two-groups.csv"), "--results", str(work / "wrong-scale.json")], 1)
        assert any("mean" in message for message in rejected["errors"]), rejected
        passed.append("unit/scale misreporting (mean x1000) rejected against raw data")

        paired_rows = []
        for i in range(15):
            base = rng.gauss(10, 2)
            paired_rows.append((f"S{i}", "pre", round(base, 4), f"S{i}"))
            paired_rows.append((f"S{i}", "post", round(base + rng.gauss(1.5, 1), 4), f"S{i}"))
        paired_rows.append(("SX", "pre", 9.0, "SX"))
        write_csv(work / "paired.csv", ["id", "group", "y", "subject"], paired_rows)
        paired_params = {"value": "y", "group": "group", "pairs": "subject", "method": "auto"}
        write_json(work / "paired-params.json", paired_params)
        run(["test", "--data", str(work / "paired.csv"), "--params", str(work / "paired-params.json"),
             "--out", str(work / "paired.json")])
        paired = json.loads((work / "paired.json").read_text(encoding="utf-8"))
        assert paired["method"] in ("paired-t", "wilcoxon")
        assert paired["groups"]["paired"]["n_pairs"] == 15 and paired["groups"]["paired"]["unmatched_excluded"] == 1
        write_json(work / "paired-results.json", {"entries": [entry("test", paired_params, paired)]})
        run(["check", "--data", str(work / "paired.csv"), "--results", str(work / "paired-results.json")])
        passed.append("paired design uses pairing key, excludes unmatched pairs with a count, and passes check")

        write_csv(work / "empty.csv", ["id", "group", "y"], [])
        rejected = run(["test", "--data", str(work / "empty.csv"), "--params", str(work / "params.json"),
                        "--out", str(work / "empty-test.json")], 1)
        assert any(">=2 groups" in message or "found 0" in message for message in rejected["errors"]), rejected
        run(["describe", "--data", str(work / "empty.csv"), "--params", str(work / "desc-params.json"),
             "--out", str(work / "empty-desc.json")])
        empty_desc = json.loads((work / "empty-desc.json").read_text(encoding="utf-8"))
        assert empty_desc["fields"]["y"]["n_valid"] == 0
        write_json(work / "empty-results.json", {"entries": [entry("describe", desc_params, empty_desc)]})
        run(["check", "--data", str(work / "empty.csv"), "--results", str(work / "empty-results.json")])
        passed.append("empty data: test refuses honestly, describe yields honest zero counts and passes check")

        digest = hashlib.sha256((work / "test.json").read_bytes()).hexdigest()
        run(["test", "--data", str(work / "two-groups.csv"), "--params", str(work / "params.json"),
             "--out", str(work / "test.json")])
        assert hashlib.sha256((work / "test.json").read_bytes()).hexdigest() == digest
        passed.append("repeat computation is byte-identical (deterministic)")

    print(f"PASS: {len(passed)} regression groups")
    for message in passed:
        print(f"  - {message}")


if __name__ == "__main__":
    main()
