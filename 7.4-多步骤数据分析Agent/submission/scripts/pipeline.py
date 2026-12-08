#!/usr/bin/env python3
"""Multistep scientific analysis pipeline: import -> clean -> stats -> figure -> report.

Python 3.9+ standard library only; deterministic; no network.
Every step writes an artifact plus a checkpoint (input/output sha256, row counts).
`run --resume` skips completed steps whose inputs and outputs are unchanged.
`verify` recomputes every artifact from its upstream inputs and rejects silent
row drops, fabricated values, wrong unit factors, tampered report numbers and
correlation reports without the causality caveat.
"""
import argparse
import csv
import hashlib
import io
import json
import math
import re
import sys
from pathlib import Path

DEFAULT_MISSING_TOKENS = ["", " ", "NA", "N/A", "na", "n/a", "NULL", "null", "NaN", "-", "--", "-999", "ND"]
CAVEAT = "Correlation does not imply causation; confounding and reverse causation are not ruled out."
W, H = 640, 400
X0, Y0, X1, Y1 = 80, 40, 620, 330


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def read_table(path):
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        value = json.loads(text)
        rows_raw = value["rows"] if isinstance(value, dict) and "rows" in value else value
        columns = []
        for row in rows_raw:
            for key in row:
                if key not in columns:
                    columns.append(key)
        return columns, [{c: ("" if row.get(c) is None else str(row.get(c, ""))) for c in columns} for row in rows_raw]
    records = list(csv.reader(io.StringIO(text)))
    if not records:
        return [], []
    return records[0], [dict(zip(records[0], record)) for record in records[1:]]


def is_missing(value, tokens):
    return value in tokens or value.strip() in {t.strip() for t in tokens}


def mean(values):
    return sum(values) / len(values)


def variance(values):
    if len(values) < 2:
        return 0.0
    m = mean(values)
    return sum((v - m) ** 2 for v in values) / (len(values) - 1)


def betacf(a, b, x):
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < 1e-300:
        d = 1e-300
    d = 1.0 / d
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + aa / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-300:
            d = 1e-300
        c = 1.0 + aa / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3e-12:
            return h
    raise ValueError("betacf failed to converge")


def ibeta(a, b, x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x)
    front = math.exp(ln)
    if x < (a + 1.0) / (a + b + 2.0):
        return front * betacf(a, b, x) / a
    return 1.0 - front * betacf(b, a, 1.0 - x) / b


def t_two_sided_p(t, df):
    return ibeta(df / 2.0, 0.5, df / (df + t * t))


# ---------- step engines (pure functions of upstream artifacts) ----------

def engine_clean(import_artifact, step):
    columns = import_artifact["columns"]
    rows = import_artifact["rows"]
    tokens = step.get("missing_tokens", DEFAULT_MISSING_TOKENS)
    for column in step.get("numeric_columns", []):
        if column not in columns:
            raise ValueError(f"numeric_columns references unknown column '{column}'")
    convert = step.get("convert")
    if convert:
        if convert["column"] not in columns:
            raise ValueError(f"convert references unknown column '{convert['column']}'")
        if not isinstance(convert.get("factor"), (int, float)) or convert["factor"] <= 0:
            raise ValueError("convert needs a positive numeric factor")
        if not convert.get("reason"):
            raise ValueError("convert needs a reason")
    changes, working = [], [dict(row) for row in rows]
    for index, row in enumerate(working):
        for column in columns:
            original = row[column]
            if is_missing(original, tokens):
                if original != "":
                    changes.append({"row_index": index, "column": column, "original": original, "new": "",
                                    "rule": "to_missing", "reason": "declared missing token normalized to empty"})
                    row[column] = ""
                continue
            if convert and column == convert["column"]:
                try:
                    number = float(original)
                except ValueError:
                    changes.append({"row_index": index, "column": column, "original": original, "new": original,
                                    "rule": "skipped_unparseable", "reason": "left untouched; needs manual review"})
                    continue
                new = repr(number * float(convert["factor"]))
                if new != original:
                    changes.append({"row_index": index, "column": column, "original": original, "new": new,
                                    "rule": "convert_unit", "reason": convert["reason"]})
                row[column] = new
    removed = []
    dedupe_key = step.get("dedupe_key")
    if dedupe_key:
        if any(k not in columns for k in dedupe_key):
            raise ValueError(f"dedupe_key columns not in table: {dedupe_key}")
        seen, kept = {}, []
        for index, row in enumerate(working):
            signature = tuple(re.sub(r"\s+", " ", row[k].strip()).casefold() for k in dedupe_key)
            if signature in seen:
                removed.append({"row_index": index, "kept_row_index": seen[signature],
                                "key": dict(zip(dedupe_key, [row[k] for k in dedupe_key])),
                                "reason": step.get("dedupe_reason", "duplicate of earlier row by declared key")})
                continue
            seen[signature] = index
            kept.append(row)
        working = kept
    return {"columns": columns, "rows": working, "n_rows_in": len(rows), "n_rows_out": len(working),
            "changes": changes, "removed_rows": removed, "missing_tokens": tokens,
            "note": "Missing values are never imputed; every change is logged original->new with a reason."}


def engine_stats(clean_artifact, step):
    rows = clean_artifact["rows"]
    tokens = clean_artifact.get("missing_tokens", DEFAULT_MISSING_TOKENS)
    value_col = step["value"]
    if value_col not in clean_artifact["columns"]:
        raise ValueError(f"value column '{value_col}' not in cleaned table")
    valid, missing, invalid = [], 0, 0
    for row in rows:
        raw = row.get(value_col, "")
        if is_missing(raw, tokens):
            missing += 1
            continue
        try:
            valid.append(float(raw))
        except ValueError:
            invalid += 1
    if not valid:
        raise ValueError("empty table: no valid observations for statistics; nothing to report")
    result = {"value_column": value_col,
              "overall": {"n_valid": len(valid), "n_missing": missing, "n_invalid": invalid,
                          "mean": mean(valid), "sd": math.sqrt(variance(valid))},
              "missing_never_counted_as_zero": True}
    group_col = step.get("group")
    if group_col:
        if group_col not in clean_artifact["columns"]:
            raise ValueError(f"group column '{group_col}' not in cleaned table")
        groups = {}
        for row in rows:
            label = row.get(group_col, "").strip()
            raw = row.get(value_col, "")
            if label == "" or is_missing(raw, tokens):
                continue
            try:
                groups.setdefault(label, []).append(float(raw))
            except ValueError:
                continue
        result["groups"] = {label: {"n": len(values), "mean": mean(values), "sd": math.sqrt(variance(values))}
                            for label, values in sorted(groups.items())}
        labels = sorted(groups)
        if len(labels) == 2 and all(len(groups[l]) >= 2 for l in labels):
            g1, g2 = groups[labels[0]], groups[labels[1]]
            n1, n2 = len(g1), len(g2)
            v1, v2 = variance(g1), variance(g2)
            se2 = v1 / n1 + v2 / n2
            if se2 > 0:
                t = (mean(g1) - mean(g2)) / math.sqrt(se2)
                df = se2 ** 2 / ((v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1))
                result["comparison"] = {"method": "welch_t", "group1": labels[0], "group2": labels[1],
                                        "statistic": t, "df": df, "p_value": t_two_sided_p(t, df),
                                        "mean_diff": mean(g1) - mean(g2),
                                        "note": "observational comparison; no causal claim"}
            else:
                result["comparison"] = {"method": "none", "note": "zero variance; descriptive difference only"}
        elif len(labels) > 2:
            result["comparison"] = {"method": "none",
                                    "note": f"{len(labels)} groups: two-sample test not applicable; use a k-sample method (out of pipeline scope)"}
        else:
            result["comparison"] = {"method": "none", "note": "fewer than 2 usable groups"}
    correlation = step.get("correlation")
    if correlation:
        xcol, ycol = correlation["x"], correlation["y"]
        xs, ys, excluded = [], [], 0
        for row in rows:
            rx, ry = row.get(xcol, ""), row.get(ycol, "")
            if is_missing(rx, tokens) or is_missing(ry, tokens):
                excluded += 1
                continue
            try:
                xs.append(float(rx))
                ys.append(float(ry))
            except ValueError:
                excluded += 1
        if len(xs) < 3:
            raise ValueError(f"correlation needs >=3 complete pairs, found {len(xs)}")
        mx, my = mean(xs), mean(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        syy = sum((y - my) ** 2 for y in ys)
        if sxx == 0 or syy == 0:
            raise ValueError("zero variance; correlation undefined")
        r = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(sxx * syy)
        r = max(-1.0, min(1.0, r))
        n = len(xs)
        if abs(r) == 1.0:
            p = 0.0
        else:
            t = r * math.sqrt((n - 2) / (1 - r * r))
            p = t_two_sided_p(t, n - 2)
        result["correlation"] = {"x": xcol, "y": ycol, "n_complete_pairs": n, "excluded_rows": excluded,
                                 "pearson_r": r, "p_value": p, "causal_claim": False, "required_caveat": CAVEAT}
    return result


def fmt(value):
    return f"{value:.6g}"


def esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def engine_figure(clean_artifact, step):
    rows = clean_artifact["rows"]
    tokens = clean_artifact.get("missing_tokens", DEFAULT_MISSING_TOKENS)
    xcol, ycol, unit = step["x"], step["y"], step.get("unit")
    if not unit:
        raise ValueError("figure requires an explicit unit")
    if xcol not in clean_artifact["columns"] or ycol not in clean_artifact["columns"]:
        raise ValueError("figure x/y column not in cleaned table")
    groups, excluded = {}, 0
    for row in rows:
        category = row.get(xcol, "").strip()
        raw = row.get(ycol, "")
        if category == "" or is_missing(raw, tokens):
            excluded += 1
            continue
        try:
            groups.setdefault(category, []).append(float(raw))
        except ValueError:
            excluded += 1
    if not groups:
        raise ValueError("no valid observations for the figure")
    categories = sorted(groups)
    means = {c: mean(groups[c]) for c in categories}
    ymin = min(0.0, min(means.values()))
    ymax = max(means.values())
    span = ymax - ymin or 1.0
    ymax += span * 0.08
    ymap = lambda v: Y1 - (v - ymin) / (ymax - ymin) * (Y1 - Y0)
    baseline = ymap(0.0)
    slot = (X1 - X0) / len(categories)
    parts = [f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>',
             f'<line x1="{X0}" y1="{Y0}" x2="{X0}" y2="{Y1}" stroke="#000000" stroke-width="1"/>',
             f'<line x1="{X0}" y1="{Y1}" x2="{X1}" y2="{Y1}" stroke="#000000" stroke-width="1"/>']
    elements = []
    for i, category in enumerate(categories):
        cx = X0 + slot * (i + 0.5)
        width = slot * 0.6
        top = ymap(means[category])
        y, height = min(top, baseline), abs(top - baseline)
        parts.append(f'<rect id="bar-{i}" x="{fmt(cx - width / 2)}" y="{fmt(y)}" width="{fmt(width)}" '
                     f'height="{fmt(height)}" fill="#0072B2" stroke="#000000" stroke-width="0.5"/>')
        parts.append(f'<text x="{fmt(cx)}" y="{Y1 + 18}" font-size="11" text-anchor="middle">{esc(category)}</text>')
        elements.append({"id": f"bar-{i}", "category": category, "n": len(groups[category]),
                         "value": means[category], "rect": {"x": cx - width / 2, "y": y, "width": width, "height": height}})
    step_tick = (ymax - ymin) / 5.0
    for k in range(6):
        tick = ymin + step_tick * k
        y = ymap(tick)
        parts.append(f'<line x1="{X0 - 4}" y1="{fmt(y)}" x2="{X0}" y2="{fmt(y)}" stroke="#000000" stroke-width="1"/>')
        parts.append(f'<text x="{X0 - 8}" y="{fmt(y + 4)}" font-size="11" text-anchor="end">{fmt(tick)}</text>')
    parts.append(f'<text x="{(X0 + X1) / 2}" y="{H - 40}" font-size="13" text-anchor="middle">{esc(xcol)}</text>')
    parts.append(f'<text x="16" y="{(Y0 + Y1) / 2}" font-size="13" text-anchor="middle" '
                 f'transform="rotate(-90 16 {fmt((Y0 + Y1) / 2)})">{esc(ycol)} ({esc(unit)})</text>')
    caption = (f"Bars: mean of {ycol} [{unit}] by {xcol}; zero baseline; N={len(rows)} cleaned rows, "
               f"{excluded} excluded (missing/invalid); n per category in sidecar.")
    parts.append(f'<text x="{X0}" y="{H - 16}" font-size="10">{esc(caption)}</text>')
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">\n' + "\n".join(parts) + "\n</svg>\n"
    sidecar = {"chart": "bar", "n_rows": len(rows), "excluded_rows": excluded, "unit": unit,
               "axis": {"y_min": ymin, "y_max": ymax, "baseline_y": baseline}, "elements": elements}
    return svg, sidecar


PLACEHOLDER = re.compile(r"\{\{([A-Za-z0-9_.\-]+):([A-Za-z0-9_.\-]+)\}\}")


def resolve_pointer(artifact, pointer):
    current = artifact
    for part in pointer.split("."):
        if isinstance(current, list):
            current = current[int(part)]
        else:
            current = current[part]
    return current


def engine_report(template_text, artifacts):
    numbers, unresolved = {}, []

    def substitute(match):
        artifact_id, pointer = match.group(1), match.group(2)
        if artifact_id not in artifacts:
            unresolved.append(match.group(0))
            return match.group(0)
        try:
            value = resolve_pointer(artifacts[artifact_id], pointer)
        except (KeyError, IndexError, ValueError, TypeError):
            unresolved.append(match.group(0))
            return match.group(0)
        if isinstance(value, (dict, list)):
            unresolved.append(match.group(0))
            return match.group(0)
        numbers[match.group(0)] = {"value": value, "source_artifact": artifact_id, "pointer": pointer}
        return str(value)

    rendered = PLACEHOLDER.sub(substitute, template_text)
    if unresolved:
        raise ValueError(f"unresolved placeholders (refusing to fabricate numbers): {sorted(set(unresolved))}")
    stats = artifacts.get("stats", {})
    if "correlation" in stats and stats["correlation"]["required_caveat"] not in rendered:
        raise ValueError("report contains correlation results but omits the required causality caveat; "
                         "add {{stats:correlation.required_caveat}} to the template")
    return rendered, {"numbers": numbers, "n_numbers": len(numbers)}


# ---------- orchestration ----------

def load_plan(path):
    plan = json.loads(Path(path).read_text(encoding="utf-8"))
    if not plan.get("steps"):
        raise ValueError("plan needs a non-empty steps list")
    ids = [step["id"] for step in plan["steps"]]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate step ids in plan")
    return plan


def step_input_hash(step, plan_dir, artifacts):
    payload = {"step": step}
    if step["action"] == "import":
        payload["source_bytes_sha256"] = sha256_bytes((plan_dir / step["source"]).read_bytes())
    elif step["action"] == "report":
        payload["template_bytes_sha256"] = sha256_bytes((plan_dir / step["template"]).read_bytes())
        payload["upstream"] = {key: artifacts[key] for key in sorted(artifacts)}
    else:
        upstream = step.get("input")
        if upstream not in artifacts:
            raise ValueError(f"step '{step['id']}' references missing upstream artifact '{upstream}'")
        payload["upstream"] = artifacts[upstream]
    return sha256_bytes(canonical(payload).encode("utf-8"))


def output_files(step, out):
    action = step["action"]
    if action == "figure":
        return [out / f"{step['id']}.json", out / f"{step['id']}.svg"]
    if action == "report":
        return [out / "report.md", out / "report.numbers.json"]
    return [out / f"{step['id']}.json"]


def execute_step(step, plan_dir, out, artifacts):
    action = step["action"]
    if action == "import":
        columns, rows = read_table(plan_dir / step["source"])
        artifact = {"columns": columns, "rows": rows, "n_rows": len(rows),
                    "source": step["source"],
                    "source_sha256": sha256_bytes((plan_dir / step["source"]).read_bytes())}
        (out / f"{step['id']}.json").write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return artifact, len(rows), len(rows)
    if action == "clean":
        artifact = engine_clean(artifacts[step["input"]], step)
        (out / f"{step['id']}.json").write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return artifact, artifact["n_rows_in"], artifact["n_rows_out"]
    if action == "stats":
        artifact = engine_stats(artifacts[step["input"]], step)
        (out / f"{step['id']}.json").write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        n = artifacts[step["input"]]["n_rows_out"]
        return artifact, n, n
    if action == "figure":
        svg, artifact = engine_figure(artifacts[step["input"]], step)
        (out / f"{step['id']}.svg").write_text(svg, encoding="utf-8")
        (out / f"{step['id']}.json").write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        n = artifacts[step["input"]]["n_rows_out"]
        return artifact, n, n
    if action == "report":
        template_text = (plan_dir / step["template"]).read_text(encoding="utf-8")
        rendered, artifact = engine_report(template_text, artifacts)
        (out / "report.md").write_text(rendered, encoding="utf-8")
        (out / "report.numbers.json").write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return artifact, None, None
    raise ValueError(f"unknown action '{action}'")


def output_hash(step, out):
    return sha256_bytes(b"".join(path.read_bytes() for path in output_files(step, out)))


def cmd_run(args):
    plan = load_plan(args.plan)
    plan_dir = Path(args.plan).resolve().parent
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    checkpoint_path = out / "checkpoints.json"
    previous = {}
    if args.resume and checkpoint_path.is_file():
        previous = {entry["id"]: entry for entry in json.loads(checkpoint_path.read_text(encoding="utf-8"))["steps"]}
    artifacts, entries = {}, []
    for step in plan["steps"]:
        try:
            input_hash = step_input_hash(step, plan_dir, artifacts)
        except (ValueError, OSError) as error:
            entries.append({"id": step["id"], "action": step["action"], "status": "failed", "error": str(error)})
            checkpoint_path.write_text(json.dumps({"case_id": plan.get("case_id"), "steps": entries},
                                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            break
        prior = previous.get(step["id"])
        files_exist = all(path.is_file() for path in output_files(step, out))
        if (args.resume and prior and prior.get("status") == "completed" and files_exist
                and prior.get("input_sha256") == input_hash
                and prior.get("output_sha256") == output_hash(step, out)):
            artifact = json.loads((out / f"{step['id']}.json").read_text(encoding="utf-8")) if step["action"] != "report" \
                else json.loads((out / "report.numbers.json").read_text(encoding="utf-8"))
            artifacts[step["id"]] = artifact
            entries.append({**prior, "resumed": True})
            checkpoint_path.write_text(json.dumps({"case_id": plan.get("case_id"), "steps": entries},
                                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            continue
        try:
            artifact, rows_in, rows_out = execute_step(step, plan_dir, out, artifacts)
        except (ValueError, OSError, KeyError) as error:
            entries.append({"id": step["id"], "action": step["action"], "status": "failed",
                            "input_sha256": input_hash, "error": f"{type(error).__name__}: {error}"})
            checkpoint_path.write_text(json.dumps({"case_id": plan.get("case_id"), "steps": entries},
                                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps({"status": "failed", "failed_step": step["id"],
                              "errors": [entries[-1]["error"]],
                              "completed_steps": [e["id"] for e in entries if e.get("status") == "completed"],
                              "note": "prior artifacts preserved; fix the cause and rerun with --resume"},
                             ensure_ascii=False, indent=2))
            raise SystemExit(1)
        artifacts[step["id"]] = artifact
        entries.append({"id": step["id"], "action": step["action"], "status": "completed",
                        "input_sha256": input_hash, "output_sha256": output_hash(step, out),
                        "rows_in": rows_in, "rows_out": rows_out})
        checkpoint_path.write_text(json.dumps({"case_id": plan.get("case_id"), "steps": entries},
                                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    failed = [e for e in entries if e["status"] == "failed"]
    payload = {"status": "failed" if failed else "completed",
               "case_id": plan.get("case_id"), "steps": len(entries),
               "resumed_steps": [e["id"] for e in entries if e.get("resumed")],
               "checkpoints": str(checkpoint_path)}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if failed:
        raise SystemExit(1)


def compare(expected, reported, path, errors):
    if isinstance(expected, dict):
        if not isinstance(reported, dict) or set(expected) != set(reported):
            errors.append(f"{path}: object keys differ")
            return
        for key in expected:
            compare(expected[key], reported[key], f"{path}.{key}", errors)
    elif isinstance(expected, list):
        if not isinstance(reported, list) or len(expected) != len(reported):
            errors.append(f"{path}: list length differs (silent row/element drop?)")
            return
        for i, (e, r) in enumerate(zip(expected, reported)):
            compare(e, r, f"{path}[{i}]", errors)
    elif isinstance(expected, (int, float)) and not isinstance(expected, bool):
        if not isinstance(reported, (int, float)) or abs(reported - expected) > 1e-6 * max(1.0, abs(expected)):
            errors.append(f"{path}: artifact {reported!r} != recomputed {expected!r}")
    elif expected != reported:
        errors.append(f"{path}: artifact {reported!r} != recomputed {expected!r}")


def cmd_verify(args):
    plan = load_plan(args.plan)
    plan_dir = Path(args.plan).resolve().parent
    out = Path(args.out)
    errors = []
    checkpoint_path = out / "checkpoints.json"
    if not checkpoint_path.is_file():
        fail(["no checkpoints.json: pipeline was never run"])
    checkpoints = json.loads(checkpoint_path.read_text(encoding="utf-8"))
    entries = {entry["id"]: entry for entry in checkpoints["steps"]}
    artifacts = {}
    for step in plan["steps"]:
        entry = entries.get(step["id"])
        if entry is None:
            errors.append(f"step '{step['id']}' has no checkpoint (skipped silently?)")
            continue
        if entry.get("status") != "completed":
            errors.append(f"step '{step['id']}' is not completed: {entry.get('error', 'unknown')}")
            continue
        files = output_files(step, out)
        if not all(path.is_file() for path in files):
            errors.append(f"step '{step['id']}' output files missing")
            continue
        if output_hash(step, out) != entry.get("output_sha256"):
            errors.append(f"step '{step['id']}' output was modified after the checkpoint (tampered artifact)")
        artifact_file = out / "report.numbers.json" if step["action"] == "report" else out / f"{step['id']}.json"
        artifacts[step["id"]] = json.loads(artifact_file.read_text(encoding="utf-8"))
    if errors:
        fail(errors)
    for step in plan["steps"]:
        action = step["action"]
        artifact = artifacts[step["id"]]
        try:
            if action == "import":
                columns, rows = read_table(plan_dir / step["source"])
                expected = {"columns": columns, "rows": rows, "n_rows": len(rows), "source": step["source"],
                            "source_sha256": sha256_bytes((plan_dir / step["source"]).read_bytes())}
                compare(expected, artifact, step["id"], errors)
            elif action == "clean":
                expected = engine_clean(artifacts[step["input"]], step)
                compare(expected, artifact, step["id"], errors)
                upstream = artifacts[step["input"]]
                if artifact["n_rows_out"] + len(artifact["removed_rows"]) != upstream["n_rows"]:
                    errors.append(f"{step['id']}: row conservation violated "
                                  f"({artifact['n_rows_out']} + {len(artifact['removed_rows'])} != {upstream['n_rows']})")
            elif action == "stats":
                compare(engine_stats(artifacts[step["input"]], step), artifact, step["id"], errors)
            elif action == "figure":
                svg, sidecar = engine_figure(artifacts[step["input"]], step)
                compare(sidecar, artifact, step["id"], errors)
                if (out / f"{step['id']}.svg").read_text(encoding="utf-8") != svg:
                    errors.append(f"{step['id']}: SVG differs from deterministic re-render (figure/data mismatch)")
            elif action == "report":
                template_text = (plan_dir / step["template"]).read_text(encoding="utf-8")
                rendered, numbers = engine_report(template_text, artifacts)
                if (out / "report.md").read_text(encoding="utf-8") != rendered:
                    errors.append("report.md differs from re-resolved template (numbers edited by hand?)")
                compare(numbers, artifact, "report.numbers", errors)
        except (ValueError, KeyError, OSError) as error:
            errors.append(f"{step['id']}: cannot recompute: {error}")
    if errors:
        fail(errors)
    ok({"status": "verified", "steps_verified": len(plan["steps"]),
        "case_id": plan.get("case_id")})


def fail(errors):
    print(json.dumps({"status": "rejected", "errors": errors}, ensure_ascii=False, indent=2))
    raise SystemExit(1)


def ok(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run")
    p.add_argument("--plan", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--resume", action="store_true")
    p = sub.add_parser("verify")
    p.add_argument("--plan", required=True)
    p.add_argument("--out", required=True)
    args = parser.parse_args()
    try:
        if args.command == "run":
            cmd_run(args)
        else:
            cmd_verify(args)
    except (ValueError, OSError, json.JSONDecodeError) as error:
        fail([f"{type(error).__name__}: {error}"])


if __name__ == "__main__":
    main()
