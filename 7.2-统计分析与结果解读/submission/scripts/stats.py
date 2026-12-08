#!/usr/bin/env python3
"""Statistical analysis with assumption checks, effect sizes, CIs and a recomputation gate.

Python 3.9+ standard library only (no scipy/numpy required, no network).
Subcommands: describe, test, correlate, pairwise, check.
Missing values are never coerced to 0; duplicates block tests unless an explicit
dedupe key is declared; two-sample methods refuse 3+ groups; correlation output
is bound to causal_claim=false. `check` recomputes every reported number from
the raw data and rejects mismatches, p-only reports and causal overclaiming.
"""
import argparse
import csv
import io
import json
import math
import re
import sys
from pathlib import Path

DEFAULT_MISSING_TOKENS = ["", " ", "NA", "N/A", "na", "n/a", "NULL", "null", "NaN", "-", "--", "-999", "ND"]
CAUSAL_PATTERNS = ["导致", "引起", "证明有效", "证明了", "causes", "proves"]


# ---------- special functions (Numerical Recipes style, stdlib) ----------

def betacf(a, b, x):
    MAXIT, EPS, FPMIN = 300, 3e-12, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < FPMIN:
        d = FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < EPS:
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
    return 1.0 - math.exp(ln) * betacf(b, a, 1.0 - x) / b


def t_two_sided_p(t, df):
    return ibeta(df / 2.0, 0.5, df / (df + t * t))


def t_crit(alpha, df):
    lo, hi = 0.0, 1000.0
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if t_two_sided_p(mid, df) > alpha:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def f_sf(f, d1, d2):
    if f <= 0:
        return 1.0
    return ibeta(d2 / 2.0, d1 / 2.0, d2 / (d2 + d1 * f))


def gammq(a, x):
    if x < 0 or a <= 0:
        raise ValueError("invalid gammq arguments")
    if x == 0:
        return 1.0
    if x < a + 1.0:
        term, total, n = 1.0 / a, 1.0 / a, 1
        while n < 1000:
            term *= x / (a + n)
            total += term
            if abs(term) < abs(total) * 1e-12:
                break
            n += 1
        return 1.0 - total * math.exp(-x + a * math.log(x) - math.lgamma(a))
    b, c, d = x + 1.0 - a, 1e300, 1.0 / (x + 1.0 - a)
    h = d
    for i in range(1, 1000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < 1e-300:
            d = 1e-300
        c = b + an / c
        if abs(c) < 1e-300:
            c = 1e-300
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-12:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def chi2_sf(x, k):
    return gammq(k / 2.0, x / 2.0)


def norm_two_sided_p(z):
    return math.erfc(abs(z) / math.sqrt(2.0))


# ---------- data handling ----------

def fail(errors):
    print(json.dumps({"status": "rejected", "errors": errors}, ensure_ascii=False, indent=2))
    raise SystemExit(1)


def ok(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2))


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
    columns = records[0]
    return columns, [dict(zip(columns, record)) for record in records[1:]]


def is_missing(value, tokens):
    return value in tokens or value.strip() in {t.strip() for t in tokens}


def numeric_values(rows, column, tokens):
    valid, missing, invalid = [], 0, []
    for index, row in enumerate(rows):
        raw = row.get(column, "")
        if is_missing(raw, tokens):
            missing += 1
            continue
        try:
            valid.append((index, float(raw)))
        except ValueError:
            invalid.append({"row_index": index, "value": raw})
    return valid, missing, invalid


def mean(values):
    return sum(values) / len(values)


def variance(values):
    if len(values) < 2:
        return 0.0
    m = mean(values)
    return sum((v - m) ** 2 for v in values) / (len(values) - 1)


def quantile(sorted_values, q):
    if not sorted_values:
        return None
    pos = (len(sorted_values) - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def rankdata(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        average = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = average
        i = j + 1
    return ranks


def tie_correction(values):
    counts = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    n = len(values)
    return 1.0 - sum(t ** 3 - t for t in counts.values() if t > 1) / (n ** 3 - n) if n > 1 else 1.0


def jarque_bera(values):
    n = len(values)
    if n < 3:
        return {"statistic": None, "p_value": None, "verdict": "insufficient_n"}
    m = mean(values)
    m2 = sum((v - m) ** 2 for v in values) / n
    if m2 == 0:
        return {"statistic": None, "p_value": None, "verdict": "zero_variance"}
    m3 = sum((v - m) ** 3 for v in values) / n
    m4 = sum((v - m) ** 4 for v in values) / n
    skew = m3 / m2 ** 1.5
    kurt = m4 / (m2 * m2) - 3.0
    jb = n / 6.0 * (skew * skew + kurt * kurt / 4.0)
    p = chi2_sf(jb, 2)
    if n < 20:
        verdict = "not_reliable_small_sample"
    else:
        verdict = "normal_not_rejected" if p >= 0.05 else "non_normal"
    return {"statistic": jb, "p_value": p, "verdict": verdict, "n": n}


def brown_forsythe(groups):
    k = len(groups)
    zs = [[abs(v - quantile(sorted(g), 0.5)) for v in g] for g in groups]
    all_z = [z for group in zs for z in group]
    N = len(all_z)
    grand = mean(all_z)
    ss_b = sum(len(g) * (mean(g) - grand) ** 2 for g in zs)
    ss_w = sum(sum((z - mean(g)) ** 2 for z in g) for g in zs)
    if ss_w == 0:
        return {"statistic": None, "p_value": None, "verdict": "zero_within_variance"}
    F = (ss_b / (k - 1)) / (ss_w / (N - k))
    p = f_sf(F, k - 1, N - k)
    return {"statistic": F, "p_value": p, "df": [k - 1, N - k],
            "verdict": "equal_variance_not_rejected" if p >= 0.05 else "unequal_variance"}


def prepare_groups(rows, columns, params):
    tokens = params.get("missing_tokens", DEFAULT_MISSING_TOKENS)
    value_col, group_col = params["value"], params["group"]
    for column in (value_col, group_col):
        if column not in columns:
            raise ValueError(f"column '{column}' not in table; available: {columns}")
    dedupe_key = params.get("dedupe_key")
    duplicates_removed = 0
    working = rows
    exact = set()
    dup_count = 0
    for row in rows:
        signature = tuple(row[c] for c in columns)
        if signature in exact:
            dup_count += 1
        exact.add(signature)
    if dedupe_key:
        if any(k not in columns for k in dedupe_key):
            raise ValueError(f"dedupe_key columns not in table: {dedupe_key}")
        seen, kept = set(), []
        for row in rows:
            signature = tuple(re.sub(r"\s+", " ", row[k].strip()).casefold() for k in dedupe_key)
            if signature in seen:
                duplicates_removed += 1
                continue
            seen.add(signature)
            kept.append(row)
        working = kept
    elif dup_count:
        raise ValueError(f"{dup_count} exact duplicate rows detected; declare dedupe_key explicitly "
                         "(sample/subject key) instead of letting duplicates inflate n")
    groups, excluded_missing_group, excluded = {}, 0, {}
    for row in working:
        label = row[group_col].strip()
        if is_missing(label, tokens):
            excluded_missing_group += 1
            continue
        raw = row.get(value_col, "")
        if is_missing(raw, tokens):
            excluded.setdefault(label, {"missing": 0, "invalid": 0})
            excluded[label]["missing"] += 1
            continue
        try:
            number = float(raw)
        except ValueError:
            excluded.setdefault(label, {"missing": 0, "invalid": 0})
            excluded[label]["invalid"] += 1
            continue
        groups.setdefault(label, []).append(number)
    return groups, excluded, excluded_missing_group, duplicates_removed, dup_count


def welch(g1, g2):
    n1, n2 = len(g1), len(g2)
    m1, m2 = mean(g1), mean(g2)
    v1, v2 = variance(g1), variance(g2)
    se2 = v1 / n1 + v2 / n2
    if se2 == 0:
        raise ValueError("zero variance in both groups; t-test undefined, report descriptive difference only")
    t = (m1 - m2) / math.sqrt(se2)
    df = se2 ** 2 / ((v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1))
    p = t_two_sided_p(t, df)
    critical = t_crit(0.05, df)
    diff = m1 - m2
    pooled = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2))
    if pooled == 0:
        raise ValueError("zero pooled variance; standardized effect size undefined")
    d = diff / pooled
    J = 1.0 - 3.0 / (4.0 * (n1 + n2) - 9.0)
    g = d * J
    se_g = math.sqrt((n1 + n2) / (n1 * n2) + g * g / (2.0 * (n1 + n2 - 2)))
    return {"statistic": t, "df": df, "p_value": p,
            "mean_diff": diff, "mean_diff_ci95": [diff - critical * math.sqrt(se2), diff + critical * math.sqrt(se2)],
            "effect_size": {"name": "hedges_g", "value": g,
                            "ci95": [g - 1.959963985 * se_g, g + 1.959963985 * se_g],
                            "note": "positive = group1 higher; CI uses normal approximation of g SE"}}


def mannwhitney(g1, g2):
    n1, n2 = len(g1), len(g2)
    combined = g1 + g2
    ranks = rankdata(combined)
    R1 = sum(ranks[:n1])
    U1 = R1 - n1 * (n1 + 1) / 2.0
    mu = n1 * n2 / 2.0
    correction = tie_correction(combined)
    sigma = math.sqrt(n1 * n2 / 12.0 * ((n1 + n2 + 1) - (1 - correction) * ((n1 + n2) ** 3 - (n1 + n2)) / ((n1 + n2) * (n1 + n2 - 1)))) if correction < 1 else math.sqrt(n1 * n2 * (n1 + n2 + 1) / 12.0)
    if sigma == 0:
        raise ValueError("all values identical; Mann-Whitney undefined")
    z = (abs(U1 - mu) - 0.5) / sigma
    p = norm_two_sided_p(z)
    r = 2.0 * U1 / (n1 * n2) - 1.0
    return {"statistic": U1, "z": z, "p_value": p,
            "effect_size": {"name": "rank_biserial_r", "value": r, "ci95": None,
                            "note": "positive = group1 tends larger; normal approximation with tie and continuity correction"}}


def anova(groups):
    k = len(groups)
    all_values = [v for g in groups for v in g]
    N = len(all_values)
    grand = mean(all_values)
    ss_b = sum(len(g) * (mean(g) - grand) ** 2 for g in groups)
    ss_w = sum(sum((v - mean(g)) ** 2 for v in g) for g in groups)
    if ss_w == 0:
        raise ValueError("zero within-group variance; ANOVA undefined")
    F = (ss_b / (k - 1)) / (ss_w / (N - k))
    eta2 = ss_b / (ss_b + ss_w)
    return {"statistic": F, "df": [k - 1, N - k], "p_value": f_sf(F, k - 1, N - k),
            "effect_size": {"name": "eta_squared", "value": eta2, "ci95": None,
                            "note": "proportion of variance explained; no CI (noncentral F not implemented)"}}


def kruskal(groups):
    k = len(groups)
    all_values = [v for g in groups for v in g]
    N = len(all_values)
    ranks = rankdata(all_values)
    offset, rank_sums = 0, []
    for g in groups:
        rank_sums.append(sum(ranks[offset:offset + len(g)]))
        offset += len(g)
    H = 12.0 / (N * (N + 1)) * sum(rs * rs / len(g) for rs, g in zip(rank_sums, groups)) - 3.0 * (N + 1)
    correction = tie_correction(all_values)
    if correction <= 0:
        raise ValueError("all values identical; Kruskal-Wallis undefined")
    H /= correction
    eta2 = max(0.0, (H - k + 1) / (N - k)) if N > k else 0.0
    return {"statistic": H, "df": k - 1, "p_value": chi2_sf(H, k - 1),
            "effect_size": {"name": "epsilon_squared_eta2_H", "value": eta2, "ci95": None,
                            "note": "(H - k + 1)/(N - k), chi-square approximation"}}


def compute_test(rows, columns, params):
    groups, excluded, excluded_missing_group, duplicates_removed, dup_count = prepare_groups(rows, columns, params)
    labels = sorted(groups)
    k = len(labels)
    if k < 2:
        raise ValueError(f"need >=2 groups with valid values, found {k}; cannot run a group comparison")
    for label in labels:
        if len(groups[label]) < 2:
            raise ValueError(f"group '{label}' has n={len(groups[label])}; variance undefined, collect more data")
    method = params.get("method", "auto")
    pairs_col = params.get("pairs")
    two_sample = {"welch", "mannwhitney", "paired-t", "wilcoxon"}
    if method in two_sample and k != 2:
        raise ValueError(f"method '{method}' is a two-sample test but data has {k} groups; use anova/kruskal or auto")
    normality = {label: jarque_bera(groups[label]) for label in labels}
    variance_test = brown_forsythe([groups[label] for label in labels])
    all_normal = all(normality[label]["verdict"] == "normal_not_rejected" for label in labels)
    equal_var = variance_test["verdict"] == "equal_variance_not_rejected"
    caveats = []
    if any(normality[label]["verdict"] == "not_reliable_small_sample" for label in labels):
        caveats.append("Jarque-Bera normality is asymptotic; groups with n<20 are treated as non-normal for auto selection")
    if dup_count and duplicates_removed:
        caveats.append(f"{duplicates_removed} duplicate rows removed by declared key before testing")
    paired_data = None
    if pairs_col or method in ("paired-t", "wilcoxon"):
        if not pairs_col:
            raise ValueError("paired methods require an explicit pairs key column")
        if k != 2:
            raise ValueError("paired comparison requires exactly 2 groups")
        if pairs_col not in columns:
            raise ValueError(f"pairs column '{pairs_col}' not in table")
        tokens = params.get("missing_tokens", DEFAULT_MISSING_TOKENS)
        by_pair = {}
        for row in rows:
            label = row[params["group"]].strip()
            raw = row.get(params["value"], "")
            pid = row.get(pairs_col, "").strip()
            if label not in groups or is_missing(raw, tokens) or pid == "":
                continue
            try:
                number = float(raw)
            except ValueError:
                continue
            by_pair.setdefault(pid, {})[label] = number
        diffs, unmatched = [], 0
        for pid in sorted(by_pair):
            entry = by_pair[pid]
            if len(entry) == 2:
                diffs.append(entry[labels[0]] - entry[labels[1]])
            else:
                unmatched += 1
        if len(diffs) < 3:
            raise ValueError(f"only {len(diffs)} complete pairs; paired test needs >=3 pairs")
        paired_data = (diffs, unmatched)
    if method == "auto":
        if paired_data is not None:
            jb = jarque_bera(paired_data[0])
            method = "paired-t" if jb["verdict"] == "normal_not_rejected" else "wilcoxon"
            reason = "paired design declared; differences " + ("not rejected as normal (JB)" if method == "paired-t" else "non-normal or small n -> signed-rank")
        elif k == 2:
            method = "welch" if all_normal else "mannwhitney"
            reason = ("both groups n>=20 and JB does not reject normality -> Welch t (does not assume equal variances)"
                      if method == "welch" else "normality rejected or not reliably testable (n<20) -> Mann-Whitney U")
        else:
            method = "anova" if (all_normal and equal_var) else "kruskal"
            reason = ("all groups normal-ish and Brown-Forsythe does not reject equal variances -> one-way ANOVA"
                      if method == "anova" else "normality/equal-variance not satisfied -> Kruskal-Wallis")
    else:
        reason = f"explicitly requested method '{method}'"
        if method in ("welch",) and not all_normal:
            caveats.append("requested parametric method although normality is rejected or untestable; interpret with caution")
    if paired_data is not None:
        diffs, unmatched = paired_data
        n = len(diffs)
        if method == "paired-t":
            m = mean(diffs)
            sd = math.sqrt(variance(diffs))
            if sd == 0:
                raise ValueError("zero variance of paired differences")
            t = m / (sd / math.sqrt(n))
            critical = t_crit(0.05, n - 1)
            core = {"statistic": t, "df": n - 1, "p_value": t_two_sided_p(t, n - 1),
                    "mean_diff": m, "mean_diff_ci95": [m - critical * sd / math.sqrt(n), m + critical * sd / math.sqrt(n)],
                    "effect_size": {"name": "cohens_d_z", "value": m / sd, "ci95": None,
                                    "note": "mean difference / SD of differences"}}
        elif method == "wilcoxon":
            nonzero = [d for d in diffs if d != 0]
            if len(nonzero) < 3:
                raise ValueError("fewer than 3 nonzero paired differences")
            ranks = rankdata([abs(d) for d in nonzero])
            w_plus = sum(r for d, r in zip(nonzero, ranks) if d > 0)
            nr = len(nonzero)
            mu = nr * (nr + 1) / 4.0
            sigma = math.sqrt(nr * (nr + 1) * (2 * nr + 1) / 24.0)
            z = (abs(w_plus - mu) - 0.5) / sigma
            core = {"statistic": w_plus, "z": z, "p_value": norm_two_sided_p(z),
                    "effect_size": {"name": "matched_pairs_rank_biserial", "value": 2.0 * w_plus / (nr * (nr + 1) / 2.0) - 1.0,
                                    "ci95": None, "note": "normal approximation with continuity correction"}}
        else:
            raise ValueError(f"method '{method}' is not a paired method but a pairs key was given")
        caveats.append(f"{unmatched} unmatched pairs excluded (listed by key in working data)")
        group_info = {label: {"n": len(groups[label])} for label in labels}
        group_info["paired"] = {"n_pairs": n, "unmatched_excluded": unmatched}
    else:
        group_values = [groups[label] for label in labels]
        if method == "welch":
            core = welch(group_values[0], group_values[1])
        elif method == "mannwhitney":
            core = mannwhitney(group_values[0], group_values[1])
        elif method == "anova":
            core = anova(group_values)
        elif method == "kruskal":
            core = kruskal(group_values)
        else:
            raise ValueError(f"unknown method '{method}'")
        group_info = {label: {"n": len(groups[label]), "mean": mean(groups[label]),
                              "sd": math.sqrt(variance(groups[label])),
                              "excluded_missing": excluded.get(label, {}).get("missing", 0),
                              "excluded_invalid": excluded.get(label, {}).get("invalid", 0)} for label in labels}
    p = core["p_value"]
    significant = p < 0.05
    interpretation = (
        f"{method}: p={p:.4g} ({'statistically significant' if significant else 'not statistically significant'} at alpha=0.05). "
        "Statistical significance is not practical importance; judge the effect size and CI against domain context. "
        "Observational data do not support causal claims; group labels alone do not establish causation."
    )
    result = {"kind": "test", "value_column": params["value"], "group_column": params["group"],
              "method": method, "selection_reason": reason,
              "groups": group_info, "excluded_missing_group_label": excluded_missing_group,
              "duplicates_removed": duplicates_removed,
              "assumptions": {"normality_jarque_bera": normality, "variance_brown_forsythe": variance_test},
              "alpha": 0.05, "interpretation": interpretation, "caveats": caveats}
    result.update(core)
    return result


def compute_correlation(rows, columns, params):
    tokens = params.get("missing_tokens", DEFAULT_MISSING_TOKENS)
    xcol, ycol = params["x"], params["y"]
    for column in (xcol, ycol):
        if column not in columns:
            raise ValueError(f"column '{column}' not in table")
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
    n = len(xs)
    if n < 3:
        raise ValueError(f"only {n} complete pairs; correlation needs >=3")
    mx, my = mean(xs), mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        raise ValueError("zero variance in a variable; correlation undefined")
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    r = sxy / math.sqrt(sxx * syy)
    r = max(-1.0, min(1.0, r))
    if abs(r) == 1.0:
        t, p = float("inf"), 0.0
    else:
        t = r * math.sqrt((n - 2) / (1 - r * r))
        p = t_two_sided_p(t, n - 2)
    rx_ranks, ry_ranks = rankdata(xs), rankdata(ys)
    mrx, mry = mean(rx_ranks), mean(ry_ranks)
    num = sum((a - mrx) * (b - mry) for a, b in zip(rx_ranks, ry_ranks))
    den = math.sqrt(sum((a - mrx) ** 2 for a in rx_ranks) * sum((b - mry) ** 2 for b in ry_ranks))
    rho = num / den if den else 0.0
    if abs(rho) == 1.0:
        p_s = 0.0
    else:
        ts = rho * math.sqrt((n - 2) / (1 - rho * rho))
        p_s = t_two_sided_p(ts, n - 2)
    return {"kind": "correlation", "x": xcol, "y": ycol, "n_complete_pairs": n, "excluded_rows": excluded,
            "pearson_r": r, "pearson_p_value": p, "spearman_rho": rho, "spearman_p_value": p_s,
            "causal_claim": False,
            "interpretation": ("Correlation quantifies association only; correlation does not imply causation. "
                               "Confounding, reverse causation and selection effects are not ruled out. "
                               "Spearman p uses the t approximation (less reliable for n<20)."),
            "caveats": ["pairwise-complete rows only; excluded rows counted, never filled with 0"]}


def compute_describe(rows, columns, params):
    tokens = params.get("missing_tokens", DEFAULT_MISSING_TOKENS)
    requested = params.get("columns") or columns
    fields = {}
    for column in requested:
        if column not in columns:
            raise ValueError(f"column '{column}' not in table")
        valid, missing, invalid = numeric_values(rows, column, tokens)
        values = [v for _, v in valid]
        entry = {"n_rows": len(rows), "n_valid": len(values), "n_missing": missing, "n_invalid": invalid,
                 "missing_never_counted_as_zero": True}
        if values:
            ordered = sorted(values)
            q1, q3 = quantile(ordered, 0.25), quantile(ordered, 0.75)
            iqr = q3 - q1
            outliers = [{"row_index": i, "value": v} for i, v in valid if v < q1 - 1.5 * iqr or v > q3 + 1.5 * iqr]
            entry.update({"mean": mean(values), "sd_sample": math.sqrt(variance(values)),
                          "median": quantile(ordered, 0.5), "q1": q1, "q3": q3,
                          "min": ordered[0], "max": ordered[-1],
                          "outliers_1_5_iqr_flag_only": outliers})
        fields[column] = entry
    key = params.get("key")
    duplicate_groups = []
    if key:
        seen = {}
        for index, row in enumerate(rows):
            signature = tuple(re.sub(r"\s+", " ", row[k].strip()).casefold() for k in key)
            seen.setdefault(signature, []).append(index)
        duplicate_groups = [{"key": list(sig), "row_indices": idx} for sig, idx in sorted(seen.items()) if len(idx) > 1]
    return {"kind": "describe", "columns": requested, "fields": fields, "duplicate_groups": duplicate_groups,
            "note": "Descriptive statistics on valid values only; outliers flagged, never removed."}


def compute_pairwise(rows, columns, params):
    groups, excluded, excluded_missing_group, duplicates_removed, dup_count = prepare_groups(rows, columns, params)
    labels = sorted(groups)
    if len(labels) < 3:
        raise ValueError("pairwise family comparison needs >=3 groups")
    entries = []
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            sub = dict(params)
            sub.pop("kind", None)
            keep = {labels[i], labels[j]}
            subrows = [row for row in rows if row[params["group"]].strip() in keep]
            single = compute_test(subrows, columns, {**sub, "method": params.get("method", "auto")})
            entries.append({"group1": labels[i], "group2": labels[j], "method": single["method"],
                            "p_value": single["p_value"], "statistic": single["statistic"],
                            "effect_size": single["effect_size"]})
    m = len(entries)
    for entry in entries:
        entry["p_bonferroni"] = min(1.0, entry["p_value"] * m)
    ordered = sorted(entries, key=lambda e: e["p_value"])
    previous = 1.0
    for rank in range(m, 0, -1):
        entry = ordered[rank - 1]
        adjusted = min(previous, entry["p_value"] * m / rank)
        entry["p_bh"] = adjusted
        previous = adjusted
    return {"kind": "pairwise", "value_column": params["value"], "group_column": params["group"],
            "family_size": m, "comparisons": entries,
            "note": "All pairs reported; Bonferroni and Benjamini-Hochberg adjusted p included. No selective reporting."}


COMPUTERS = {"test": compute_test, "correlation": compute_correlation,
             "describe": compute_describe, "pairwise": compute_pairwise}


def compare(expected, reported, path, errors):
    if isinstance(expected, dict):
        if not isinstance(reported, dict):
            errors.append(f"{path}: expected object, got {type(reported).__name__}")
            return
        for key in expected:
            if key not in reported:
                errors.append(f"{path}.{key}: missing from reported result")
            else:
                compare(expected[key], reported[key], f"{path}.{key}", errors)
        for key in reported:
            if key not in expected:
                errors.append(f"{path}.{key}: unexpected extra field")
    elif isinstance(expected, list):
        if not isinstance(reported, list) or len(reported) != len(expected):
            errors.append(f"{path}: list length mismatch")
            return
        for index, (e, r) in enumerate(zip(expected, reported)):
            compare(e, r, f"{path}[{index}]", errors)
    elif isinstance(expected, (int, float)) and not isinstance(expected, bool):
        if not isinstance(reported, (int, float)) or isinstance(reported, bool):
            errors.append(f"{path}: expected number, got {reported!r}")
        elif expected == float("inf"):
            if reported != float("inf") and str(reported) != "Infinity":
                errors.append(f"{path}: expected infinity")
        elif abs(float(reported) - expected) > 1e-6 * max(1.0, abs(expected)):
            errors.append(f"{path}: reported {reported} != recomputed {expected}")
    elif expected != reported:
        errors.append(f"{path}: reported {reported!r} != recomputed {expected!r}")


def cmd_check(args):
    columns, rows = read_table(args.data)
    payload = json.loads(Path(args.results).read_text(encoding="utf-8"))
    entries = payload["entries"] if isinstance(payload, dict) and "entries" in payload else payload
    errors = []
    if not isinstance(entries, list) or not entries:
        fail(["results must be a non-empty list of entries"])
    for index, entry in enumerate(entries):
        kind = entry.get("kind")
        params = entry.get("params", {})
        reported = entry.get("result")
        if kind not in COMPUTERS:
            errors.append(f"entry {index}: unknown kind '{kind}'")
            continue
        if reported is None:
            errors.append(f"entry {index}: missing result block")
            continue
        try:
            expected = COMPUTERS[kind](rows, columns, params)
        except ValueError as error:
            errors.append(f"entry {index} ({kind}): cannot recompute from data: {error}")
            continue
        compare(expected, reported, f"entry{index}", errors)
        if kind == "correlation":
            if reported.get("causal_claim") is not False:
                errors.append(f"entry {index}: correlation must carry causal_claim=false")
            text = str(reported.get("interpretation", ""))
            for pattern in CAUSAL_PATTERNS:
                if pattern in text:
                    errors.append(f"entry {index}: causal assertion '{pattern}' in correlation interpretation")
        if kind in ("test", "pairwise"):
            if kind == "test" and "effect_size" not in reported:
                errors.append(f"entry {index}: p-only report without effect size is rejected")
    if errors:
        fail(errors)
    ok({"status": "checked", "entries_verified": len(entries)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("describe", "test", "correlate", "pairwise"):
        p = sub.add_parser(name)
        p.add_argument("--data", required=True)
        p.add_argument("--params", required=True, help="JSON file with parameters for the computation")
        p.add_argument("--out")
    p = sub.add_parser("check")
    p.add_argument("--data", required=True)
    p.add_argument("--results", required=True)
    args = parser.parse_args()
    try:
        if args.command == "check":
            cmd_check(args)
            return
        columns, rows = read_table(args.data)
        params = json.loads(Path(args.params).read_text(encoding="utf-8"))
        kind = {"describe": "describe", "test": "test", "correlate": "correlation", "pairwise": "pairwise"}[args.command]
        result = COMPUTERS[kind](rows, columns, params)
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        ok({"status": "computed", "kind": kind,
            "p_value": result.get("p_value"), "method": result.get("method"),
            "out": args.out})
    except (ValueError, OSError, json.JSONDecodeError, KeyError) as error:
        fail([f"{type(error).__name__}: {error}"])


if __name__ == "__main__":
    main()
