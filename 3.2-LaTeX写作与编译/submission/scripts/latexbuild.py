#!/usr/bin/env python3
"""LaTeX authoring guard: static lint, build plan, bounded compile loop, honesty gate, scope guard.

Subcommands:
  lint    --project DIR --main main.tex --out report.json
  plan    --report report.json --out plan.json
  compile --project DIR --main main.tex --out DIR [--compiler PATH] [--resources resources.yaml]
  verify  --build build.json --result result.json
  guard   --original a.tex --revised b.tex --locks locks.json

Python 3.9+ standard library only. If no TeX compiler exists, compile returns an honest
compiler_unavailable status with the static lint fallback; it never fabricates success.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ENV_RE = re.compile(r"\\(begin|end)\{([^}]+)\}")
LABEL_RE = re.compile(r"\\label\{([^}]+)\}")
REF_RE = re.compile(r"\\(?:ref|eqref|pageref|autoref|cref|Cref)\{([^}]+)\}")
CITE_RE = re.compile(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]+)\}")
INPUT_RE = re.compile(r"\\(?:input|include)\{([^}]+)\}")
USEPKG_RE = re.compile(r"\\usepackage(?:\[[^\]]*\])?\{([^}]+)\}")
BIB_RE = re.compile(r"@\w+\{\s*([^,\s]+)\s*,")
NUMBER_LINE_RE = re.compile(r"^l\.(\d+)")


def emit(payload, code=0):
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    sys.exit(code)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump(path, value):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def strip_comments(text):
    out = []
    for line in text.splitlines():
        buf = []
        i = 0
        while i < len(line):
            ch = line[i]
            if ch == "\\" and i + 1 < len(line):
                buf.append(line[i:i + 2])
                i += 2
                continue
            if ch == "%":
                break
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return "\n".join(out)


def read_sources(project, main):
    """Return [(relpath, raw_text)] for main plus recursively included files, and missing list."""
    project = Path(project)
    seen, files, missing = set(), [], []
    queue = [main]
    while queue:
        rel = queue.pop(0)
        if rel in seen:
            continue
        seen.add(rel)
        candidates = [project / rel, project / (rel + ".tex")]
        path = next((p for p in candidates if p.is_file()), None)
        if path is None:
            missing.append(rel)
            continue
        text = path.read_text(encoding="utf-8")
        files.append((str(path.relative_to(project)), text))
        for target in INPUT_RE.findall(strip_comments(text)):
            queue.append(target.strip())
    return files, missing


def lint_project(project, main):
    errors, warnings = [], []
    files, missing = read_sources(project, main)
    for rel in missing:
        errors.append({"file": rel, "line": 0, "code": "missing_input", "message": "included file not found: %s" % rel})
    labels, refs, cites, packages = {}, [], [], []
    engine_hint = "pdflatex"
    has_docclass = has_document = False
    for rel, raw in files:
        text = strip_comments(raw)
        lines = text.splitlines()
        if re.search(r"\\documentclass", text):
            has_docclass = True
        if re.search(r"\\begin\{document\}", text):
            has_document = True
        stack = []
        for match in ENV_RE.finditer(text):
            kind, env = match.group(1), match.group(2)
            line = text.count("\n", 0, match.start()) + 1
            if kind == "begin":
                stack.append((env, line))
            else:
                if not stack:
                    errors.append({"file": rel, "line": line, "code": "env_unopened",
                                   "message": "\\end{%s} without matching \\begin" % env})
                elif stack[-1][0] != env:
                    open_env, open_line = stack.pop()
                    errors.append({"file": rel, "line": line, "code": "env_mismatch",
                                   "message": "\\end{%s} closes \\begin{%s} opened at line %d" % (env, open_env, open_line)})
                else:
                    stack.pop()
        for env, line in stack:
            errors.append({"file": rel, "line": line, "code": "env_unclosed",
                           "message": "\\begin{%s} never closed" % env})
        depth = 0
        for i, ch in enumerate(text):
            if ch in "{}" and (i == 0 or text[i - 1] != "\\"):
                depth += 1 if ch == "{" else -1
                if depth < 0:
                    errors.append({"file": rel, "line": text.count("\n", 0, i) + 1, "code": "brace_extra_close",
                                   "message": "unexpected closing brace"})
                    depth = 0
        if depth != 0:
            errors.append({"file": rel, "line": len(lines), "code": "brace_unclosed",
                           "message": "%d unclosed braces at end of file" % depth})
        dollars = len(re.findall(r"(?<!\\)\$", text))
        if dollars % 2 != 0:
            errors.append({"file": rel, "line": 0, "code": "math_unbalanced",
                           "message": "odd number of unescaped $ delimiters (%d)" % dollars})
        if len(re.findall(r"\\\[", text)) != len(re.findall(r"\\\]", text)):
            errors.append({"file": rel, "line": 0, "code": "math_display_unbalanced",
                           "message": "\\[ and \\] counts differ"})
        for label in LABEL_RE.findall(text):
            if label in labels:
                errors.append({"file": rel, "line": 0, "code": "duplicate_label",
                               "message": "label %s already defined in %s" % (label, labels[label])})
            else:
                labels[label] = rel
        for ref in REF_RE.findall(text):
            for key in ref.split(","):
                refs.append((key.strip(), rel))
        for cite in CITE_RE.findall(text):
            for key in cite.split(","):
                cites.append((key.strip(), rel))
        for pkg in USEPKG_RE.findall(text):
            for name in pkg.split(","):
                name = name.strip()
                if name in packages:
                    warnings.append({"file": rel, "code": "duplicate_package", "message": "package %s loaded twice" % name})
                packages.append(name)
                if name in ("fontspec", "ctex", "xeCJK", "unicode-math"):
                    engine_hint = "xelatex"
    bib_keys = set()
    bib_files = sorted(str(p.relative_to(project)) for p in Path(project).rglob("*.bib"))
    for bib in bib_files:
        bib_keys |= set(BIB_RE.findall((Path(project) / bib).read_text(encoding="utf-8")))
    for key, rel in refs:
        if key not in labels:
            errors.append({"file": rel, "line": 0, "code": "undefined_ref", "message": "reference to undefined label %s" % key})
    for key, rel in cites:
        if not bib_files:
            errors.append({"file": rel, "line": 0, "code": "no_bib", "message": "citation %s but no .bib file in project" % key})
        elif key not in bib_keys:
            errors.append({"file": rel, "line": 0, "code": "undefined_citation", "message": "citation key %s not in any .bib" % key})
    if files and not has_docclass:
        errors.append({"file": main, "line": 0, "code": "no_documentclass", "message": "no \\documentclass found"})
    if files and not has_document:
        errors.append({"file": main, "line": 0, "code": "no_document_env", "message": "no \\begin{document} found"})
    if not files:
        errors.append({"file": main, "line": 0, "code": "empty_project", "message": "main file missing or empty project"})
    return {
        "status": "linted",
        "main": main,
        "files": [rel for rel, _ in files],
        "errors": errors,
        "warnings": warnings,
        "labels": sorted(labels),
        "citation_keys": sorted({k for k, _ in cites}),
        "bib_files": bib_files,
        "engine_hint": engine_hint,
        "needs_bibtex": bool(cites and bib_files),
        "needs_rerun": bool(refs or cites),
    }


def cmd_lint(args):
    report = lint_project(args.project, args.main)
    dump(args.out, report)
    emit(report)


def cmd_plan(args):
    report = load(args.report)
    engine = report.get("engine_hint", "pdflatex")
    steps = [{"tool": engine, "args": ["-interaction=nonstopmode", "-halt-on-error", report["main"]], "purpose": "first pass"}]
    if report.get("needs_bibtex"):
        steps.append({"tool": "bibtex", "args": [Path(report["main"]).stem], "purpose": "resolve bibliography"})
    if report.get("needs_rerun"):
        steps.append({"tool": engine, "args": ["-interaction=nonstopmode", "-halt-on-error", report["main"]], "purpose": "resolve refs/citations"})
        steps.append({"tool": engine, "args": ["-interaction=nonstopmode", "-halt-on-error", report["main"]], "purpose": "convergence check"})
    plan = {
        "engine": engine,
        "steps": steps,
        "max_passes": 4,
        "compiler_resolution": ["--compiler override", "environment/resources.yaml declared latex-compiler path",
                                "PATH: latex-compiler, latexmk, tectonic, xelatex, pdflatex"],
        "fallback": "if no compiler is available, deliver static lint + plan with status compiler_unavailable; never claim a PDF exists",
        "lint_error_count": len(report.get("errors", [])),
    }
    dump(args.out, plan)
    emit(plan)


def find_compiler(explicit, resources):
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return str(p)
        found = shutil.which(explicit)
        if found:
            return found
        return None
    if resources and Path(resources).is_file():
        text = Path(resources).read_text(encoding="utf-8")
        for match in re.finditer(r"path:\s*[\"']?([^\s\"']+)", text):
            candidate = match.group(1)
            if ("latex" in candidate or "tex" in candidate) and Path(candidate).is_file():
                return candidate
    for name in ("latex-compiler", "latexmk", "tectonic", "xelatex", "pdflatex"):
        found = shutil.which(name)
        if found:
            return found
    return None


def parse_log(log_path):
    errors = []
    if not log_path.is_file():
        return errors
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    for i, line in enumerate(lines):
        if line.startswith("!"):
            location = None
            for follow in lines[i + 1:i + 6]:
                m = NUMBER_LINE_RE.match(follow)
                if m:
                    location = int(m.group(1))
                    break
            errors.append({"message": line[1:].strip(), "line": location})
    return errors


def cmd_compile(args):
    project = Path(args.project)
    out = Path(args.out)
    report = lint_project(args.project, args.main)
    dump(out / "lint.json", report)
    compiler = find_compiler(args.compiler, args.resources)
    if compiler is None:
        build = {"status": "compiler_unavailable", "compiled": False, "compiler": None,
                 "pdf": None, "passes": [],
                 "fallback": "static lint delivered; no PDF was produced and none is claimed",
                 "lint_errors": report["errors"], "lint_warnings": report["warnings"]}
        dump(out / "build.json", build)
        emit(build)
    stem = Path(args.main).stem
    base = Path(compiler).name
    if base == "latexmk":
        commands = [[compiler, "-pdf", "-interaction=nonstopmode", args.main]]
    elif base == "tectonic":
        commands = [[compiler, args.main]]
    else:
        engine_args = [compiler, "-interaction=nonstopmode", "-halt-on-error", args.main]
        commands = [engine_args]
        if report["needs_bibtex"] and shutil.which("bibtex"):
            commands.append(["bibtex", stem])
        if report["needs_rerun"]:
            commands.append(engine_args)
            commands.append(engine_args)
    commands = commands[:4]
    passes, failed = [], False
    for cmd in commands:
        try:
            completed = subprocess.run(cmd, cwd=str(project), text=True, capture_output=True, timeout=120)
            code = completed.returncode
            tail = (completed.stdout + completed.stderr)[-400:]
        except subprocess.TimeoutExpired:
            code, tail = -1, "timeout after 120s"
        log_errors = parse_log(project / (stem + ".log"))
        passes.append({"command": cmd, "exit_code": code, "log_errors": log_errors, "output_tail": tail})
        if code != 0 or log_errors:
            failed = True
            break
    pdf_path = project / (stem + ".pdf")
    compiled = (not failed) and pdf_path.is_file()
    build = {"status": "compiled" if compiled else "failed", "compiled": compiled,
             "compiler": compiler, "pdf": str(pdf_path) if compiled else None,
             "passes": passes, "lint_errors": report["errors"], "lint_warnings": report["warnings"]}
    if not compiled and not failed:
        build["status"] = "failed"
        build["note"] = "compiler exited 0 but no PDF found; not claiming success"
    dump(out / "build.json", build)
    emit(build)


def cmd_verify(args):
    build = load(args.build)
    result = load(args.result)
    errors, warnings = [], []
    claims_compiled = bool(result.get("compiled")) or result.get("status") in ("compiled", "success")
    if claims_compiled:
        if build.get("status") != "compiled":
            errors.append("result claims compilation success but build status is %s (fabricated success)" % build.get("status"))
        if not build.get("pdf") or not Path(build["pdf"]).is_file():
            errors.append("result claims a PDF but no actual PDF file exists at the recorded path")
        if not build.get("passes"):
            errors.append("result claims compilation without any recorded compiler pass")
    else:
        if build.get("status") == "compiled":
            errors.append("build actually compiled but result denies it; report the real state")
        if build.get("status") == "compiler_unavailable":
            if not result.get("limitations"):
                errors.append("compiler unavailable: result must state limitations and the static fallback")
            if result.get("status") not in ("partial", "compiler_unavailable", "failed"):
                errors.append("compiler unavailable: result status must be partial/compiler_unavailable/failed")
    if not isinstance(result.get("engine"), str) or not result.get("engine"):
        warnings.append("result does not record the engine/compiler actually used or attempted")
    if errors:
        emit({"status": "rejected", "errors": errors, "warnings": warnings}, 1)
    emit({"status": "verified", "errors": [], "warnings": warnings})


def extract_env_blocks(text, env):
    pattern = re.compile(r"\\begin\{%s\}.*?\\end\{%s\}" % (re.escape(env), re.escape(env)), re.S)
    return pattern.findall(text)


def cmd_guard(args):
    original = Path(args.original).read_text(encoding="utf-8")
    revised = Path(args.revised).read_text(encoding="utf-8")
    locks = load(args.locks)
    errors = []
    for env in locks.get("locked_environments", []):
        blocks = extract_env_blocks(original, env)
        for i, block in enumerate(blocks):
            if block not in revised:
                errors.append("locked %s block #%d altered or removed" % (env, i + 1))
    for i, block in enumerate(locks.get("locked_blocks", [])):
        if block not in original:
            errors.append("locked_blocks[%d] does not exist in the original; fix the lock list" % i)
        elif block not in revised:
            errors.append("locked_blocks[%d] altered or removed: %.40s..." % (i, block))
    if errors:
        emit({"status": "rejected", "errors": errors}, 1)
    emit({"status": "guarded", "errors": [],
          "locked_environments": locks.get("locked_environments", []),
          "locked_block_count": len(locks.get("locked_blocks", []))})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("lint"); p.add_argument("--project", required=True); p.add_argument("--main", required=True); p.add_argument("--out", required=True)
    p = sub.add_parser("plan"); p.add_argument("--report", required=True); p.add_argument("--out", required=True)
    p = sub.add_parser("compile"); p.add_argument("--project", required=True); p.add_argument("--main", required=True); p.add_argument("--out", required=True); p.add_argument("--compiler"); p.add_argument("--resources")
    p = sub.add_parser("verify"); p.add_argument("--build", required=True); p.add_argument("--result", required=True)
    p = sub.add_parser("guard"); p.add_argument("--original", required=True); p.add_argument("--revised", required=True); p.add_argument("--locks", required=True)
    args = parser.parse_args()
    {"lint": cmd_lint, "plan": cmd_plan, "compile": cmd_compile, "verify": cmd_verify, "guard": cmd_guard}[args.command](args)


if __name__ == "__main__":
    main()
