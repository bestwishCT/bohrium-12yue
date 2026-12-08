#!/usr/bin/env python3
import json
import re
import subprocess
import sys
from pathlib import Path

CREDENTIAL_PATTERNS = (
    r"sk-[A-Za-z0-9]{16,}",
    r"AKIA[0-9A-Z]{16}",
    r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----",
    r"(?:api[_-]?key|token|password)\s*[:=]\s*['\"][A-Za-z0-9_\-]{20,}['\"]",
)


def check(submission_dir):
    root = Path(submission_dir)
    errors = []
    warnings = []
    if not root.is_dir():
        return {"status": "invalid", "errors": [f"not a directory: {root}"], "warnings": []}
    for name in ("SKILL.md", "SUBMISSION.md"):
        if not (root / name).is_file():
            errors.append(f"missing required file: {name}")
    skill = root / "SKILL.md"
    if skill.is_file():
        text = skill.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            errors.append("SKILL.md missing YAML frontmatter")
        else:
            parts = text.split("---", 2)
            if len(parts) < 3:
                errors.append("SKILL.md frontmatter not closed")
            else:
                front = parts[1]
                if not re.search(r"^name: [a-z0-9-]+$", front, re.M):
                    errors.append("invalid or missing name in frontmatter")
                descriptions = re.findall(r"^description: (.+)$", front, re.M)
                if len(descriptions) != 1 or len(descriptions[0]) > 1024:
                    errors.append("description must be single line <= 1024 chars")
        if len(text.splitlines()) >= 500:
            errors.append("SKILL.md must be under 500 lines")
    files = [p for p in root.rglob("*") if p.is_file()]
    if len(files) > 50:
        errors.append(f"too many files: {len(files)} > 50")
    if any(p.is_symlink() for p in root.rglob("*")):
        errors.append("symlinks are forbidden")
    total = 0
    for path in files:
        data = path.read_bytes()
        try:
            value = data.decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"non-UTF-8 file: {path.relative_to(root)}")
            continue
        if b"\x00" in data:
            errors.append(f"binary content: {path.relative_to(root)}")
        if len(data) > 500 * 1024:
            errors.append(f"file over 500KB: {path.relative_to(root)}")
        if "TODO:" in value:
            errors.append(f"unresolved TODO: {path.relative_to(root)}")
        for pattern in CREDENTIAL_PATTERNS:
            if re.search(pattern, value, re.I):
                errors.append(f"credential-like pattern: {path.relative_to(root)}")
                break
        total += len(data)
    if total > 2 * 1024 * 1024:
        errors.append(f"total size {total} > 2MB")
    submission_md = root / "SUBMISSION.md"
    if submission_md.is_file():
        body = submission_md.read_text(encoding="utf-8")
        for section in ("好任务", "好作品", "好效果"):
            if section not in body:
                errors.append(f"SUBMISSION.md missing section: {section}")
    regression = root.parent / "tests" / "regression.py"
    test_result = None
    if regression.is_file():
        completed = subprocess.run([sys.executable, str(regression)], text=True, capture_output=True, timeout=600)
        test_result = {"exit_code": completed.returncode, "tail": (completed.stdout + completed.stderr)[-2000:]}
        if completed.returncode != 0:
            errors.append("tests/regression.py failed")
    else:
        warnings.append("no tests/regression.py found")
    status = "invalid" if errors else "checked_with_warnings" if warnings else "checked"
    return {"status": status, "files": len(files), "bytes": total, "errors": errors, "warnings": warnings, "tests": test_result}


def main():
    targets = sys.argv[1:]
    if not targets:
        print(json.dumps({"status": "error", "message": "usage: check_submission.py DIR [DIR ...]"}, ensure_ascii=False))
        raise SystemExit(2)
    results = {}
    failed = False
    for target in targets:
        result = check(target)
        results[target] = result
        if result["status"] == "invalid":
            failed = True
    print(json.dumps(results, ensure_ascii=False, indent=2))
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
