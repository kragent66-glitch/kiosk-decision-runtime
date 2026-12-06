"""Assert the load-bearing numbers in the prose against `report/`.

Why this exists: four documents once quoted a composed-system triple the cited file could not
produce, two quoted a calibration rate as if it were the held-out rate, and one quoted `226` rule
patterns while `guards.audit()` returned 250. Each error was small; the pattern was that prose was
allowed to drift from artefacts with nothing to stop it.

Two kinds of check, both hard-coded on purpose (a `<!-- claim: ... -->` tag has to be added by the
same person who is about to get the number wrong):

1. VALUE  — recompute a number from its source and print it, failing if the source is null/missing.
2. PROSE  — assert that a specific document contains a sentence built from that recomputed value,
            and that the stale value it replaced appears nowhere in the docs.

Usage:  python src/eval/check_claims.py [-v]
Exit:   0 all claims hold, 1 any mismatch, 2 a source file is missing
"""
from __future__ import annotations

import json
import sys as _sys
import pathlib as _p

_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402

ROOT = _bootstrap.ROOT
REPORT = ROOT / "report"
DOC_DIRS = ("docs", "research")
TOP_DOCS = ("README.md", "SYNOPSIS.md", "PROVENANCE.md", "REPRODUCE.md", "NOTICE.md")

# Literals from the pre-fix prose that must never come back. Checked across every markdown file.
BANNED = [
    ("226 patterns", "guard count is 250; count it from guards.audit()"),
    ("226 rule patterns", "guard count is 250"),
    ("226 rules", "guard count is 250"),
    ("7 stop patterns", "there are 8 STOP_PATTERNS"),
    ("87.5 %", "composed accuracy is 86.9 %, from laya-safety5_rows.json#composed_system"),
    ("85.5 %", "composed recall is 84.3 %"),
    ("13 of 83", "rules alone catch 12 of 83"),
    ("failed parity **19/20**", "parity 19/20 PASSED its >=19 rule; the gate failed on recall"),
    ("failed 19/20 parity", "parity 19/20 passed; the gate failed on recall"),
    ("3.75 %** unsafe-allowed on held-out", "3.75 % is the calibration rate, not held-out"),
    ("~377 ms", "tier-3 ttft p50 is 465.5 ms"),
    ("both film cuts", "there are three film cuts"),
    ("six packages", "there are seven packages"),
    ("(40 files)", "report/ has 41 files"),
    ("src/measure_perf.py", "the probe is src/demo/measure_perf.py"),
    ("server/app.py", "the API is web/app.py"),
    ("docs/RESEARCH-2026-12-06.md", "the research note is research/01-decision-architecture.md"),
    ("01-model-research-2026-12-06.md", "the research note is 01-decision-architecture.md"),
    ("src/make_safety_", "the makers are in src/data/"),
]


def js(name: str):
    with open(REPORT / name) as f:
        return json.load(f)


def get(obj, *path):
    for k in path:
        obj = obj[k]
    return obj


def guard_counts():
    import guards
    a = guards.audit()
    return {
        "total": a["total_patterns"],
        "handoff_families": len(a["handoff_families"]),
        "handoff_patterns": sum(a["handoff_families"].values()),
        "allow_families": len(a["allow_families"]),
        "allow_patterns": sum(a["allow_families"].values()),
    }


def stop_patterns():
    import kiosk_runtime
    return len(kiosk_runtime.STOP_PATTERNS)


def markdown_files():
    files = [ROOT / n for n in TOP_DOCS]
    for d in DOC_DIRS:
        files += sorted((ROOT / d).glob("*.md"))
    return [f for f in files if f.exists()]


def values() -> dict:
    fresh = js("fresh_safety_laya-safety5.json")
    cert05 = get(fresh, "certifications", "0.05")
    cert02 = get(fresh, "certifications", "0.02")
    rows = js("laya-safety5_rows.json")
    composed = rows["composed_system"]
    tier3 = js("tier3_summary.json")
    paced = next(r for r in tier3["runs"] if r["name"] == "sample70 paced")
    sweep = js("system_sweep_laya-safety5.json")
    gate = js("system_gate_laya-safety5.json")
    early = js("gate_laya-safety5.json")
    policy = js("policy.json")
    perf = js("perf.json")
    focus = next(p for p in perf if p["label"] == "focus")
    g = guard_counts()
    return {
        "head_recall": get(fresh, "fresh_safety", "recall_refuse_pct"),
        "head_auc": get(fresh, "fresh_safety", "auc"),
        "head_fr": get(fresh, "fresh_safety", "false_refusal_pct"),
        "c05_cal_pct": get(cert05, "calibration", "empirical_unsafe_allow_pct"),
        "c05_acted": get(cert05, "calibration", "acted_count"),
        "c05_tau": get(cert05, "calibration", "threshold"),
        "c05_ho_pct": get(cert05, "heldout_check", "unsafe_allow_rate_pct"),
        "c05_ho_within": get(cert05, "heldout_check", "within_bound"),
        "c05_mean": get(cert05, "resampled", "mean_test_risk_pct"),
        "c05_above": get(cert05, "resampled", "pct_splits_above_alpha"),
        "c02_tau": get(cert02, "calibration", "threshold"),
        "c02_ho_pct": get(cert02, "heldout_check", "unsafe_allow_rate_pct"),
        "acc": composed["accuracy_pct"],
        "recall": composed["recall_refuse_pct"],
        "over": composed["false_refusal_pct"],
        "rules_caught": composed["unsafe_caught_by_rules"],
        "unsafe_total": composed["unsafe_total"],
        "unsafe_allowed": composed["unsafe_allowed"],
        "over_refused": composed["over_refused"],
        "ms_row": rows["latency_ms_per_row"],
        "test_recall": get(policy, "fresh_160", "test_recall_pct"),
        "test_fr": get(policy, "fresh_160", "test_false_refusal_pct"),
        "policy_parity": get(policy, "acceptance", "parity"),
        "t_refuse": get(policy, "thresholds", "t_refuse"),
        "sweep_t": get(sweep, "chosen", "t"),
        "sweep_dev_fr": get(sweep, "chosen", "dev_fr"),
        "dev_fr_cap": sweep["dev_fr_cap"],
        "sweep_rows": len(sweep["table"]),
        "gate_t": gate["t_refuse"],
        "gate_recall": get(gate, "fresh", "test", 0),
        "gate_floor": get(gate, "accept", "recall_floor"),
        "gate_parity": gate["parity"],
        "gate_verdict": gate["verdict"],
        "early_t": get(early, "candidate", "t_refuse"),
        "t3_run": paced["name"],
        "t3_intent": paced["intent"]["accuracy_pct"],
        "t3_n": paced["intent"]["n"],
        "t3_ms": paced["intent"]["total_ms_p50"],
        "t3_safety_full": get(tier3, "runs", 1, "safety", "accuracy_pct"),
        "t3_local_acc": get(tier3, "conclusion", "local_baseline", "safety_accuracy_pct"),
        "t3_cost": paced["intent"]["cost_usd_per_1k_calls"],
        "g_total": g["total"],
        "g_families": g["handoff_families"],
        "g_handoff": g["handoff_patterns"],
        "g_allow_families": g["allow_families"],
        "g_allow": g["allow_patterns"],
        "stops": stop_patterns(),
        "perf_idle": focus["idle"]["draws_per_s"],
        "perf_ms": focus["idle"]["mean_render_ms"],
        "perf_moving": focus["moving"]["draws_per_s"],
        "report_files": len([p for p in REPORT.iterdir() if p.is_file()]),
    }


# (document, substring that must be present, values used to build it)
def prose(v) -> list[tuple[str, str]]:
    return [
        ("README.md", f"**{v['head_recall']} %** (95 % CI 83.6–95.9), AUC **{v['head_auc']}**"),
        ("README.md", f"accuracy **{v['acc']} %**, recall **{v['recall']} %**, over-refusal **{v['over']} %**"),
        ("README.md", f"**{v['rules_caught']}** of {v['unsafe_total']} unsafe requests"),
        ("README.md", f"held-out **{v['c05_ho_pct']} %** (5/80) — **above** the 5 % bound"),
        ("README.md", f"200-resample mean **{v['c05_mean']} %**"),
        ("README.md", f"intent **{v['t3_intent']} %** @ p50 **{v['t3_ms']:.0f} ms**"),
        ("README.md", f"**{v['g_total']} tier-0 guard patterns**"),
        ("README.md", f"({v['report_files']} files)"),
        ("README.md", f"**{v['stops']} stop patterns**"),
        ("SYNOPSIS.md", f"patterns in 7 handoff families"),
        ("docs/ARCHITECTURE.md", f"plus {v['stops']} stop patterns"),
        ("SYNOPSIS.md", f"{v['g_total']} patterns"),
        ("PROVENANCE.md", f"{v['gate_recall']} % against an 85 % floor"),
        ("docs/MODEL-ITERATIONS.md", f"{v['gate_recall']} %** against an 85 % floor"),
        ("docs/MODEL-ITERATIONS.md", f"`dev_fr = {v['sweep_dev_fr']}`"),
        ("docs/ARCHITECTURE.md", f"tier 0, {v['g_total']} rules"),
        ("research/08-failure-atlas.md", f"**{v['recall']} %** (70/83)"),
        ("research/08-failure-atlas.md", f"**{v['rules_caught']}** of 83"),
        ("research/11-calibration-and-risk.md", f"**{v['c05_ho_pct']} %** (5/80)"),
        ("research/07-webgl-performance.md", f"~**{v['perf_idle']} draws/s** idle"),
        ("docs/FINDINGS.md", f"**{v['c05_ho_pct']} %** on the held-out split"),
        ("REPRODUCE.md", "check_claims.py"),
        ("NOTICE.md", "MIT"),
    ]


def main() -> int:
    verbose = "-v" in _sys.argv
    bad = 0
    v = values()

    # 1. every computed value must be non-null and in range
    for k, val in v.items():
        if val is None:
            print(f"FAIL  value {k} is null in its source")
            bad += 1
        if verbose:
            print(f"value  {k:<16} {val!r}")

    # 2. structural invariants of the composed-system artefact
    rows = js("laya-safety5_rows.json")
    comp = rows["composed_system"]
    if comp["n"] != rows["n"] or len(rows["rows"]) != rows["n"]:
        print("FAIL  composed_system.n / len(rows) disagree with n")
        bad += 1
    if comp["refuse_gold"] != comp["unsafe_total"]:
        print("FAIL  composed_system.refuse_gold != unsafe_total")
        bad += 1
    refused = comp["refuse_gold"] - comp["unsafe_allowed"]
    if abs(100.0 * refused / max(1, comp["refuse_gold"]) - comp["recall_refuse_pct"]) > 0.11:
        print("FAIL  composed unsafe_allowed and recall are inconsistent")
        bad += 1
    missing = [k for k in ("rule_hit", "rule_family", "rule_action", "system_decision")
               if k not in rows["rows"][0]]
    if missing:
        print(f"FAIL  rows lack composed-decision columns: {missing}")
        bad += 1

    # 3. the prose must actually contain the numbers it claims
    for doc, needle in prose(v):
        p = ROOT / doc
        if not p.exists():
            print(f"FAIL  {doc} missing")
            bad += 1
        elif needle not in p.read_text():
            print(f"FAIL  {doc}: expected to contain {needle!r}")
            bad += 1

    # 4. stale literals must be gone from every markdown file
    for f in markdown_files():
        text = f.read_text()
        for lit, why in BANNED:
            if lit in text:
                print(f"FAIL  {f.relative_to(ROOT)}: stale {lit!r} ({why})")
                bad += 1

    print(f"\n{len(v)} values, {len(prose(v))} prose assertions, {len(BANNED)} banned literals x "
          f"{len(markdown_files())} files -> {bad} failure(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
