#!/usr/bin/env python3
"""Synthetic regression for latex-author-compile (3.2).

Uses invented projects and an explicitly synthetic stub compiler to exercise the
compile loop deterministically without a TeX distribution. No formal case answers.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT.parent / "submission" / "scripts" / "latexbuild.py"

MAIN = """\\documentclass{article}
\\usepackage{amsmath}
\\input{sections/results}
\\begin{document}
As shown in Eq.~\\eqref{eq:cap}, retention follows prior work \\cite{zhang2021}.
\\begin{equation}
R = 88\\% \\label{eq:cap}
\\end{equation}
\\end{document}
"""
RESULTS = "The sample shows 120 mAh/g at 300 K.\n"
BIB = "@article{zhang2021, title={Capacity retention}, year={2021}}\n"


def run(arguments, expected=0, env=None):
    completed = subprocess.run([sys.executable, str(SCRIPT), *arguments], text=True, capture_output=True, env=env)
    if completed.returncode != expected:
        raise AssertionError("expected exit %d got %d: %s\n%s" % (expected, completed.returncode, completed.stdout, completed.stderr))
    return json.loads(completed.stdout)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json(path, value):
    write(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def make_project(root, main=MAIN):
    proj = root / "proj"
    write(proj / "main.tex", main)
    write(proj / "sections" / "results.tex", RESULTS)
    write(proj / "refs.bib", BIB)
    return proj


def isolated_env(root):
    """PATH with no TeX binaries so compiler resolution is deterministic."""
    bindir = root / "emptybin"
    bindir.mkdir(exist_ok=True)
    env = dict(os.environ)
    env["PATH"] = str(bindir)
    return env


def make_stub(root, name, body):
    path = root / name
    write(path, "#!%s\n%s\n" % (sys.executable, body))
    path.chmod(0o755)
    return path


STUB_OK = """
import sys
from pathlib import Path
tex = [a for a in sys.argv[1:] if a.endswith('.tex')][0]
stem = Path(tex).stem
Path(stem + '.pdf').write_text('SYNTHETIC-PDF-FOR-TEST', encoding='utf-8')
Path(stem + '.log').write_text('This is a synthetic test log.\\nOutput written on %s.pdf.\\n' % stem, encoding='utf-8')
"""
STUB_FAIL = """
import sys
from pathlib import Path
tex = [a for a in sys.argv[1:] if a.endswith('.tex')][0]
stem = Path(tex).stem
Path(stem + '.log').write_text('! Undefined control sequence.\\nl.5 \\\\badmacro\\n', encoding='utf-8')
sys.exit(1)
"""


def main():
    passed = []
    with tempfile.TemporaryDirectory(prefix="reg32-", dir=ROOT) as tmp:
        work = Path(tmp)
        proj = make_project(work)
        report = run(["lint", "--project", str(proj), "--main", "main.tex", "--out", str(work / "lint.json")])
        assert report["errors"] == [] and report["needs_bibtex"] and report["needs_rerun"]
        assert "sections/results.tex" in report["files"]
        passed.append("clean project lints with resolved refs/citations/includes")

        bad = MAIN.replace("\\end{equation}", "\\end{align}")
        badproj = make_project(work / "bad", bad)
        report = run(["lint", "--project", str(badproj), "--main", "main.tex", "--out", str(work / "bad-lint.json")])
        assert any(e["code"] == "env_mismatch" and e["line"] > 0 for e in report["errors"])
        passed.append("environment mismatch located with line number")

        bad = MAIN.replace("\\eqref{eq:cap}", "\\eqref{eq:missing}").replace(
            "\\label{eq:cap}", "\\label{eq:cap}\\label{eq:cap}")
        badproj = make_project(work / "bad2", bad)
        report = run(["lint", "--project", str(badproj), "--main", "main.tex", "--out", str(work / "bad2-lint.json")])
        codes = {e["code"] for e in report["errors"]}
        assert "undefined_ref" in codes and "duplicate_label" in codes
        passed.append("undefined reference and duplicate label detected")

        bad = MAIN.replace("\\cite{zhang2021}", "\\cite{ghost2099}")
        badproj = make_project(work / "bad3", bad)
        report = run(["lint", "--project", str(badproj), "--main", "main.tex", "--out", str(work / "bad3-lint.json")])
        assert any(e["code"] == "undefined_citation" for e in report["errors"])
        passed.append("undefined citation key detected against .bib")

        bad = MAIN.replace("\\input{sections/results}", "\\input{sections/missing}")
        badproj = make_project(work / "bad4", bad)
        report = run(["lint", "--project", str(badproj), "--main", "main.tex", "--out", str(work / "bad4-lint.json")])
        assert any(e["code"] == "missing_input" for e in report["errors"])
        passed.append("missing included file detected")

        bad = MAIN.replace("retention follows", "$x$ retention follows $")
        badproj = make_project(work / "bad5", bad)
        report = run(["lint", "--project", str(badproj), "--main", "main.tex", "--out", str(work / "bad5-lint.json")])
        assert any(e["code"] == "math_unbalanced" for e in report["errors"])
        passed.append("unbalanced math delimiters detected")

        ctexproj = make_project(work / "ctex", MAIN.replace("\\usepackage{amsmath}", "\\usepackage{amsmath}\n\\usepackage{ctex}"))
        report = run(["lint", "--project", str(ctexproj), "--main", "main.tex", "--out", str(work / "ctex-lint.json")])
        plan = run(["plan", "--report", str(work / "ctex-lint.json"), "--out", str(work / "plan.json")])
        assert plan["engine"] == "xelatex"
        assert any(s["tool"] == "bibtex" for s in plan["steps"]) and len(plan["steps"]) == 4
        passed.append("plan selects xelatex for ctex and schedules bibtex + convergence passes")

        env = isolated_env(work)
        build = run(["compile", "--project", str(proj), "--main", "main.tex", "--out", str(work / "build-none"),
                     "--resources", str(work / "no-resources.yaml")], env=env)
        assert build["status"] == "compiler_unavailable" and build["compiled"] is False and build["pdf"] is None
        passed.append("no compiler: honest compiler_unavailable fallback, exit 0")

        write_json(work / "fake-result.json", {"status": "success", "compiled": True, "engine": "pdflatex",
                                               "pdf": str(proj / "main.pdf")})
        rejected = run(["verify", "--build", str(work / "build-none" / "build.json"),
                        "--result", str(work / "fake-result.json")], 1, env=env)
        assert any("fabricated success" in e for e in rejected["errors"])
        passed.append("fabricated compile success rejected without real build/PDF")

        honest = {"status": "partial", "compiled": False, "engine": "none",
                  "limitations": ["环境无 TeX 编译器，仅交付静态检查与构建计划"]}
        write_json(work / "honest-result.json", honest)
        run(["verify", "--build", str(work / "build-none" / "build.json"), "--result", str(work / "honest-result.json")], env=env)
        passed.append("honest partial delivery with limitations accepted")

        stub = make_stub(work, "stub-ok", STUB_OK)
        build = run(["compile", "--project", str(proj), "--main", "main.tex", "--out", str(work / "build-ok"),
                     "--compiler", str(stub)], env=env)
        assert build["status"] == "compiled" and build["compiled"] and Path(build["pdf"]).is_file()
        assert len(build["passes"]) >= 2
        write_json(work / "ok-result.json", {"status": "compiled", "compiled": True, "engine": "stub (synthetic test)",
                                             "pdf": build["pdf"]})
        run(["verify", "--build", str(work / "build-ok" / "build.json"), "--result", str(work / "ok-result.json")], env=env)
        passed.append("synthetic stub compiler: real pass records + PDF accepted by gate")

        stub_fail = make_stub(work, "stub-fail", STUB_FAIL)
        build = run(["compile", "--project", str(proj), "--main", "main.tex", "--out", str(work / "build-fail"),
                     "--compiler", str(stub_fail)], env=env)
        assert build["status"] == "failed" and not build["compiled"]
        assert build["passes"][0]["log_errors"][0]["line"] == 5
        write_json(work / "lie-result.json", {"status": "compiled", "compiled": True, "engine": "stub"})
        rejected = run(["verify", "--build", str(work / "build-fail" / "build.json"), "--result", str(work / "lie-result.json")], 1, env=env)
        assert any("fabricated success" in e for e in rejected["errors"])
        passed.append("failed compile parsed to line 5; success claim rejected")

        original = proj / "main.tex"
        revised = work / "revised.tex"
        write(revised, MAIN.replace("R = 88\\%", "R = 92\\%"))
        write_json(work / "locks.json", {"locked_environments": ["equation"], "locked_blocks": []})
        rejected = run(["guard", "--original", str(original), "--revised", str(revised), "--locks", str(work / "locks.json")], 1)
        assert any("locked equation block" in e for e in rejected["errors"])
        write(revised, MAIN.replace("retention follows prior work", "retention is consistent with prior work"))
        run(["guard", "--original", str(original), "--revised", str(revised), "--locks", str(work / "locks.json")])
        passed.append("locked equation protected; authorized prose edit allowed")

        empty = make_project(work / "empty", "")
        report = run(["lint", "--project", str(empty), "--main", "main.tex", "--out", str(work / "empty-lint.json")])
        codes = {e["code"] for e in report["errors"]}
        assert "no_documentclass" in codes and "no_document_env" in codes
        passed.append("empty main file reported honestly without crash")

        args = ["lint", "--project", str(proj), "--main", "main.tex", "--out", str(work / "lint-a.json")]
        a = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        b = subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True).stdout
        assert hashlib.sha256(a.encode()).hexdigest() == hashlib.sha256(b.encode()).hexdigest()
        passed.append("repeat lint byte-identical")

    print("PASS: %d regression groups" % len(passed))
    for message in passed:
        print("  - " + message)


if __name__ == "__main__":
    main()
