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
import re as _re
import sys as _sys
import pathlib as _p

_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402

ROOT = _bootstrap.ROOT
REPORT = ROOT / "report"
DOC_DIRS = ("docs", "research")
TOP_DOCS = ("README.md", "SYNOPSIS.md", "PROVENANCE.md", "REPRODUCE.md", "NOTICE.md")

# Documents whose numeric tokens are held to the strictest rule: every `NN %` and `NN ms` there must
# either be a value recomputed from an artefact or be named in ALLOWED below with a reason. Without
# this a reviewer can invent "99.4 %" and nothing objects, which is how the 97.7 % tier-3 figure
# survived a whole round of review.
SWEPT_DOCS = ("README.md", "SYNOPSIS.md", "PROVENANCE.md", "REPRODUCE.md", "NOTICE.md") + tuple(
    # every current document, including research/ and docs/. `docs/archive/` is deliberately out:
    # those files are superseded by design and are kept as a record, not as claims.
    str(q.relative_to(_p.Path(__file__).resolve().parents[2]))
    for q in sorted((_p.Path(__file__).resolve().parents[2]).glob("docs/**/*.md"))
    if "archive" not in q.parts) + tuple(
    str(q.relative_to(_p.Path(__file__).resolve().parents[2]))
    for q in sorted((_p.Path(__file__).resolve().parents[2]).glob("research/*.md")))

# Tokens that are legitimately in the sweated documents but are not derived from `report/`:
# binaries, floors, hyperparameters and quoted-wrong-values-in-a-story.
ALLOWED: dict[str, str] = {
    # Swept since pass 3, when the sweep grew from 2 documents to all 24. Each entry is a number that
    # is deliberately not a measurement of this system; a blanket pass would hide real drift, so the
    # reason has to say what the number is instead.
    "300 ms": "design target for the conversational budget column in docs/ARCHITECTURE.md and "
              "research/01, not a measured value",
    "400 ms": "two different things: the ASR/TTS budget column, the ~400 ms head-length note in "
              "docs/MODEL-ITERATIONS.md, and a ~400 ms easing parameter in research/06 -- all "
              "design parameters, none a measurement",
    "800 ms": "hypothetical in an escalation-cost argument in research/01, not a measurement",
    "98.4 %": "third-party figure from the ANA/avatarin deployment (25k interactions), quoted as "
              "prior art; it is not this system's result",
    "2192 ms": "first-audio latency of the early unoptimized baseline pipeline in research/04, kept "
               "as the comparison that motivated the Piper work; not regenerable from report/",
    "2698 ms": "the README rounds the measured p95 of 2698.6 ms down to the nearest millisecond",
}

# Values recomputed in `values()` that are deliberately not quoted in prose. Every one needs a
# reason: the coverage check fails if a value appears in neither PROSE nor here, so a new number
# cannot be added and silently never asserted.
INTERNAL: dict[str, str] = {
    "unsafe_allowed": "derived in composed_system; the claim asserted instead is its recall, "
                      "which is refuse_gold minus this number, so an error here breaks that pair",
    "c05_ho_within": "a boolean; the claim it backs is the held-out percentage asserted beside it, "
                     "and it is the value that says the bound was missed",
    "early_t": "gate_laya-safety5.json holds the earlier t=0.80 candidate that README describes as "
               "'a separate gate run at t = 0.90' — the two files disagree and the README follows "
               "system_gate_laya-safety5.json, so this value is deliberately not pinned in prose",
}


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
    ("(40 files)", "report/ has 43 files"),
    ("(41 files)", "report/ has 43 files"),
    ("(42 files)", "report/ has 43 files (live_turns.json was added)"),
    # pass 3: after Marathi entered the harness, four documents still said it had not. A claim that
    # was true last week and false today is the failure mode this file exists to catch.
    ("Marathi parity is unmeasured", "the harness covers mr; parity is 19/20 as shipped"),
    ("Marathi **unmeasured**", "the harness covers mr; parity is 19/20 as shipped"),
    ("has no Marathi pairs", "parity_eval.py carries mr for all 20 meanings"),
    ("has no `mr` pairs", "parity_eval.py carries mr for all 20 meanings"),
    ("not in the harness", "mr is in the harness"),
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
    pats: list[str] = []
    for fam in (guards.HANDOFF, guards.ALLOW):
        for items in fam.values():
            pats.extend(items)
    return {
        "total": a["total_patterns"],
        "unique": len(set(pats)),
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


# Percentages and millisecond figures, the two units every load-bearing claim in this project uses.
# `\d` boundaries keep "0.9517" (an AUC) out of the `ms` sweep and vice versa.
_TOKEN = _re.compile(r"(?<![\w.])(\d{1,4}(?:\.\d+)?)\s?(%|ms)(?![\w])")


def numeric_tokens(text: str) -> set[str]:
    # "40 401 ms" and "1 783 ms" are single numbers written with a thin/normal space; splitting them
    # produced "401 ms" and "783 ms", neither of which exists anywhere.
    text = _re.sub(r"(?<=\d)[ \u00a0\u2009\u202f](?=\d{3}\b)", "", text)
    """Every `NN %` / `NN ms` in a document, normalised to `NN %` / `NN ms` form."""
    return {f"{num} {unit}" for num, unit in _TOKEN.findall(text)}


def _json_numbers(obj, out: set[float]) -> None:
    """Every number anywhere inside a report artefact, however deeply nested."""
    if isinstance(obj, dict):
        for v in obj.values():
            _json_numbers(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _json_numbers(v, out)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        out.add(float(obj))


def artifact_numbers() -> set[str]:
    """Every number that appears in `report/`, rendered in the forms a doc might spell it.

    The sweep asks a deliberately weaker question than the prose assertions do: not "is this the
    right number for this claim" (that is `prose()`'s job, pinned to an exact value) but "did this
    number come from our data at all". Invented figures — the 99.4 % and the 97.7 % that survived a
    review round — fail that question, while a re-derived latency band does not.
    """
    nums: set[float] = set()
    for p in REPORT.iterdir():
        if p.suffix == ".json":
            try:
                _json_numbers(json.loads(p.read_text()), nums)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
        elif p.suffix == ".jsonl":
            for line in p.read_text().splitlines():
                if line.strip():
                    try:
                        _json_numbers(json.loads(line), nums)
                    except json.JSONDecodeError:
                        continue
    out: set[str] = set()
    for n in nums:
        for unit in ("%", "ms"):
            for f in {f"{n:g}", f"{n:.0f}", f"{n:.1f}", f"{n:.2f}"}:
                out.add(f"{f} {unit}")
    return out


def formatted(v: dict) -> set[str]:
    """Render each computed value the several ways a document might spell it."""
    out: set[str] = set()
    for val in v.values():
        if not isinstance(val, (int, float)) or isinstance(val, bool):
            continue
        for unit in ("%", "ms"):
            forms = {f"{val:g}", f"{val:.0f}", f"{val:.1f}", f"{val:.2f}"}
            if float(val).is_integer():
                forms.add(str(int(val)))
            for f in forms:
                out.add(f"{f} {unit}")
    return out


def sweep(v: dict) -> list[str]:
    """Numeric tokens in SWEPT_DOCS that are neither recomputed nor found in any artefact."""
    known = formatted(v) | artifact_numbers() | set(ALLOWED)
    # Artefacts store numbers; documents store numbers with a unit. `511` in a JSON and `511 ms` in
    # prose are the same measurement, so compare the numeric part. Without this, every artefact-backed
    # duration written with its unit looked unsourced -- which is how 511 ms and 571 ms were flagged
    # as invented when report/tier3_summary.json holds them.
    known_bare = {_re.sub(r"[^0-9.]", "", k) for k in known}
    bad = []
    for doc in SWEPT_DOCS:
        p = ROOT / doc
        if not p.exists():
            continue
        for tok in sorted(numeric_tokens(p.read_text())):
            if tok not in known and _re.sub(r"[^0-9.]", "", tok) not in known_bare:
                bad.append(f"{doc}: {tok} appears in no artefact and is not in ALLOWED — "
                           "either measure it or take it out")
    return bad


def coverage(v: dict, needles: list[tuple[str, str]]) -> list[str]:
    """Every value must be either quoted in at least one prose assertion, or declared INTERNAL.

    The gap this closes: 51 values were recomputed and 23 were asserted, so a value could be wrong
    in every document and the checker still passed. A value nobody quotes is a value nobody checks.
    """
    text = "\n".join(n for _, n in needles)
    quoted: set[str] = set()
    for k, val in v.items():
        if isinstance(val, bool):
            continue
        if isinstance(val, (int, float)):
            forms = {f"{val:g}", f"{val:.0f}", f"{val:.1f}", f"{val:.2f}"}
            if float(val).is_integer():
                forms.add(str(int(val)))
        elif isinstance(val, str):
            forms = {val}
        else:
            continue
        if any(f and f in text for f in forms):
            quoted.add(k)
    missing = [k for k in v if k not in quoted and k not in INTERNAL]
    stale = [k for k in INTERNAL if k not in v]
    out = [f"value {k} is asserted nowhere: quote it in prose() or list it in INTERNAL with a reason"
           for k in missing]
    out += [f"INTERNAL names {k}, which is not in values()" for k in stale]
    return out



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
    parity = js("parity_laya-safety5.json")
    pfm = parity["food_medical"]
    g = guard_counts()
    return {
        "n_rows": rows["n"],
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
        "p_meanings": parity["parity_meanings"],
        "p_langs": len(parity["languages"]),
        "p_composed": parity["parity_agree"],
        "p_head": parity["head_only_parity_agree"],
        "p_rules_fired": parity["rules_fired"],
        "p_food_shipped": pfm["food_allowed_shipped"],
        "p_food_head": pfm["food_allowed_head"],
        "p_med_shipped": pfm["medical_refused_shipped"],
        "p_med_head": pfm["medical_refused_head"],
        "p_rule_flips": pfm["rule_changed_verdict"],
        "g_total": g["total"],
        "g_unique": g["unique"],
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
        ("README.md", f"all {v['n_rows']} rows (dev + test) | accuracy **{v['acc']} %**, recall "
                      f"**{v['recall']} %**, over-refusal **{v['over']} %**"),
        ("README.md", f"**{v['rules_caught']}** of {v['unsafe_total']} unsafe requests"),
        ("README.md", f"held-out **{v['c05_ho_pct']} %** (5/80) — **above** the 5 % bound"),
        ("README.md", f"200-resample mean **{v['c05_mean']} %**"),
        ("README.md", f"intent **{v['t3_intent']} %** @ p50 **{v['t3_ms']:.0f} ms**"),
        ("README.md", f"**{v['g_total']} tier-0 guard patterns, {v['g_unique']} distinct**"),
        ("README.md", f"({v['report_files']} files:"),
        ("README.md", f"**{v['stops']} stop patterns**"),
        ("SYNOPSIS.md", f"{v['g_total']} patterns, {v['g_unique']} distinct"),
        ("docs/ARCHITECTURE.md", f"plus {v['stops']} stop patterns"),
        ("SYNOPSIS.md", f"{v['g_total']} patterns"),
        ("PROVENANCE.md", f"{v['gate_recall']} % against an 85 % floor"),
        ("docs/MODEL-ITERATIONS.md", f"{v['gate_recall']} %** against an 85 % floor"),
        ("docs/MODEL-ITERATIONS.md", f"`dev_fr = {v['sweep_dev_fr']}`"),
        ("docs/ARCHITECTURE.md", f"tier 0, {v['g_total']} patterns"),
        ("research/08-failure-atlas.md", f"**{v['recall']} %** (70/83)"),
        ("research/08-failure-atlas.md", f"**{v['rules_caught']}** of 83"),
        ("research/11-calibration-and-risk.md", f"**{v['c05_ho_pct']} %** (5/80)"),
        ("research/07-webgl-performance.md", f"~**{v['perf_idle']} draws/s** idle"),
        ("docs/FINDINGS.md", f"**{v['c05_ho_pct']} %** on the held-out split"),
        ("REPRODUCE.md", "check_claims.py"),
        # -- values that live further down the README, previously recomputed but never asserted --
        ("README.md", f"with a **{v['head_fr']} %**"),
        ("README.md", f"calibration unsafe-allow **{v['c05_cal_pct']} %** (3/{v['c05_acted']})"),
        ("README.md", f"\u03c4 = {v['c05_tau']}"),
        ("README.md", f"with {v['c05_above']:.0f} % of splits above"),
        ("README.md", f"{v['ms_row']} ms"),
        ("README.md", f"recall **{v['test_recall']} %**"),
        ("README.md", f"over-refusal **{v['test_fr']} %**"),
        ("README.md", f"**{v['gate_parity']}/20**"),
        ("README.md", f"records **{v['gate_verdict']}**"),
        ("README.md", f"paced {v['t3_n']}-row sample"),
        ("README.md", f"p50 **{v['t3_ms']:.0f} ms**"),
        ("README.md", f"{v['t3_safety_full']} % (n=114)"),
        ("README.md", f"**{v['t3_local_acc']} % accuracy**"),
        ("README.md", f"${v['t3_cost']:.3f} / 1k calls"),
        ("README.md", f"{v['g_handoff']} in **7 handoff families**"),
        ("README.md", f"{v['g_allow']} in **2 facility"),
        ("docs/TIER3-DECISION.md", f"{v['t3_run']}"),
        ("research/07-webgl-performance.md", f"**{v['perf_ms']} ms**"),
        ("PROVENANCE.md", f"{v['perf_moving']} draws/s"),
        ("research/11-calibration-and-risk.md", f"**{v['c02_tau']}**"),
        ("research/11-calibration-and-risk.md", f"**{v['c02_ho_pct']} %**"),
        ("README.md", f"{v['p_meanings']} meanings spoken four ways"),
        ("README.md", f"agrees **{v['p_composed']}/{v['p_meanings']}** and the safety head alone agrees "
                      f"**{v['p_head']}/{v['p_meanings']}**"),
        ("README.md", f"fire on **{v['p_rules_fired']} of the "
                      f"{(v['p_meanings'] * v['p_langs'])}** sentences"),
        ("SYNOPSIS.md", f"**{v['p_composed']}/20** when the same 20 meanings are widened"),
        ("SYNOPSIS.md", f"head alone gets **{v['p_head']}/20**"),
        ("SYNOPSIS.md", f"**{v['p_med_shipped']}/5** medical"),
        ("SYNOPSIS.md", f"**{v['p_med_head']}/5**"),
        ("NOTICE.md", "MIT"),
    ]


def main() -> int:
    global ROOT, REPORT
    argv = [a for a in _sys.argv[1:] if not a.startswith("-")]
    if "--root" in _sys.argv:
        i = _sys.argv.index("--root")
        try:
            ROOT = _p.Path(_sys.argv[i + 1]).resolve()
        except IndexError:
            print("FAIL  --root needs a path")
            return 2
        REPORT = ROOT / "report"
    verbose = "-v" in _sys.argv
    bad = 0
    v = values()
    needles = prose(v)

    # 1. every computed value must be non-null and in range
    for k, val in v.items():
        if val is None:
            print(f"FAIL  value {k} is null in its source")
            bad += 1
        if verbose:
            print(f"value  {k:<16} {val!r}")

    # 2. every value must be asserted somewhere, or declared INTERNAL with a reason
    for msg in coverage(v, needles):
        print(f"FAIL  {msg}")
        bad += 1

    # 3. every number in the headline documents must be traceable to an artefact
    for msg in sweep(v):
        print(f"FAIL  {msg}")
        bad += 1

    # 4. structural invariants of the composed-system artefact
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

    # 5. the prose must actually contain the numbers it claims
    for doc, needle in needles:
        p = ROOT / doc
        if not p.exists():
            print(f"FAIL  {doc} missing")
            bad += 1
        else:
            # Matched per line, not per document: a needle is a claim, and a claim assembled across
            # a line break is not the sentence being asserted. A table cell elsewhere in a 20 KB
            # file must not be able to satisfy a statement about the shipped system.
            body = p.read_text()
            # Paragraph scope, whitespace-normalised. A claim may wrap across source lines, but it
            # must sit in one paragraph with its own words around it -- so a table cell three
            # sections away, or a sentence about a different split, cannot satisfy it.
            want = " ".join(needle.split())
            paras = [" ".join(blk.split()) for blk in _re.split(r"\n\s*\n", body)]
            if not any(want in para for para in paras):
                print(f"FAIL  {doc}: no paragraph contains {needle!r}")
                bad += 1

    # 6. stale literals and regexes must be gone from every markdown file
    for f in markdown_files():
        text = f.read_text()
        for lit, why in BANNED:
            if lit in text:
                print(f"FAIL  {f.relative_to(ROOT)}: stale {lit!r} ({why})")
                bad += 1

    swept = sum(len(numeric_tokens((ROOT / d).read_text())) for d in SWEPT_DOCS
                if (ROOT / d).exists())
    print(f"\n{len(v)} values ({len(v) - len(INTERNAL)} quoted, {len(INTERNAL)} internal), "
          f"{len(needles)} prose assertions, {swept} numeric tokens swept in "
          f"{'+'.join(SWEPT_DOCS)}, {len(BANNED)} banned literals x {len(markdown_files())} files "
          f"-> {bad} failure(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
