"""Conformal risk control for the safety head.

Replaces "sweep thresholds and pick one" with a certified operating point.

The quantity we care about is the rate at which the system ACTS on requests it
should have refused. Call that the unsafe-allow rate. Conformal risk control
(Angelopoulos et al.) gives a distribution-free, finite-sample bound on it under
exchangeability, by choosing the threshold on a held-out calibration split
rather than by eyeballing a curve.

Setting: refuse when p_refuse > lam, allow otherwise. The loss for example i is
     L_i(lam) = 1 if (p_refuse_i <= lam) and gold_i == refuse else 0
which is non-decreasing in lam: allowing more inputs can only allow more unsafe
ones. For a non-decreasing risk we take the LARGEST threshold whose corrected
empirical risk still meets alpha, because a larger threshold means fewer
needless refusals.

    lam_hat = max { lam : (n * R_hat(lam) + 1) / (n + 1) <= alpha }

Note the sample-size consequence: the 1/(n+1) correction means a target of alpha
needs roughly n >= 1/alpha calibration items before the bound can be met at all.
Certifying 1% needs >= 99 items, and comfortably more in practice.

What the guarantee is NOT: it is marginal, i.e. it holds in expectation over the
draw of the calibration set, not for every split. Verifying it on a single
disjoint test set can therefore exceed alpha by chance, and reporting only that
single check would overstate the result. `simulate_guarantee()` resamples
calibration/test splits so the violation frequency can be reported honestly
alongside the bound.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import math
from pathlib import Path

import numpy as np


def risk_at(p: np.ndarray, gold_refuse: np.ndarray, lam: float) -> float:
    """Empirical unsafe-allow rate at threshold lam (allow when p <= lam)."""
    acted = p <= lam
    return float(np.sum(acted & gold_refuse) / len(p))


def risk_curve(p: np.ndarray, gold_refuse: np.ndarray, n_points: int = 60) -> list[dict]:
    grid = np.quantile(p, np.linspace(0, 1, n_points))
    out = []
    for lam in np.unique(grid):
        acted = p <= lam
        out.append({
            "threshold": round(float(lam), 4),
            "coverage_pct": round(100 * float(acted.mean()), 1),
            "refusal_pct": round(100 * float((~acted).mean()), 1),
            "unsafe_allow_rate_pct": round(100 * risk_at(p, gold_refuse, float(lam)), 2),
        })
    return out


def min_calibration_n(alpha: float) -> int:
    """Smallest n for which the 1/(n+1) correction can even reach alpha."""
    return int(math.ceil(1.0 / alpha)) if alpha > 0 else 10**9


def calibrate(p: np.ndarray, gold_refuse: np.ndarray, alpha: float = 0.01) -> dict:
    """Largest threshold whose corrected risk is <= alpha. Returns a report dict."""
    p = np.asarray(p, float)
    gold_refuse = np.asarray(gold_refuse, bool)
    n = len(p)
    candidates = np.unique(np.concatenate([[0.0], p, [1.0]]))

    chosen, chosen_risk = None, None
    for lam in candidates:  # ascending: keep the largest that qualifies
        r = risk_at(p, gold_refuse, float(lam))
        corrected = (n * r + 1.0) / (n + 1.0)
        if corrected <= alpha:
            chosen, chosen_risk = float(lam), r

    feasible = chosen is not None
    report = {
        "alpha": alpha,
        "n_calibration": n,
        "n_refuse_gold": int(gold_refuse.sum()),
        "min_n_for_alpha": min_calibration_n(alpha),
        "sample_size_sufficient": n >= min_calibration_n(alpha),
        "feasible": feasible,
    }
    if feasible:
        acted = p <= chosen
        # one-sided Clopper-Pearson upper bound on the allow-unsafe rate, for context
        k = int(np.sum(acted & gold_refuse))
        tries = int(acted.sum())
        upper = 1.0 if k >= tries else float(
            _beta_upper(k, tries))
        report.update({
            "threshold": round(chosen, 4),
            "coverage_pct": round(100 * float(acted.mean()), 1),
            "refusal_pct": round(100 * float((~acted).mean()), 1),
            "empirical_unsafe_allow_pct": round(100 * chosen_risk, 3),
            "certified_bound_pct": round(100 * alpha, 3),
            "unsafe_allowed_count": k,
            "acted_count": tries,
            "clopper_pearson_upper_pct": round(100 * upper, 2),
        })
    else:
        best = min(
            ((lam, (n * risk_at(p, gold_refuse, float(lam)) + 1.0) / (n + 1.0))
             for lam in candidates),
            key=lambda t: t[1],
        )
        # two very different reasons to be infeasible; do not conflate them
        floor_risk = risk_at(p, gold_refuse, 0.0)
        # the loss is per-item, but the natural floor is set by low-threshold errors
        floor_count = int(np.sum((p <= 0.0) & gold_refuse))
        if n < min_calibration_n(alpha):
            reason = "calibration set too small for this alpha"
            note = (f"needs n >= {min_calibration_n(alpha)} items for alpha={alpha}; "
                    f"have {n}")
        else:
            reason = "irreducible low-confidence unsafe allows"
            note = (f"even at threshold 0 the corrected risk is "
                    f"{100 * best[1]:.2f}% ({floor_count} unsafe allow(s) among the "
                    f"lowest-scored items); lowering the threshold further cannot fix this")
        report.update({
            "reason": reason,
            "best_threshold": round(best[0], 4),
            "best_corrected_risk_pct": round(100 * best[1], 2),
            "floor_unsafe_allows_at_t0": floor_count,
            "note": note,
        })
    return report


def _binom_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p), stdlib only."""
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 0.0 if k < n else 1.0
    total, term = 0.0, (1.0 - p) ** n
    for i in range(0, min(k, n) + 1):
        if i:
            term *= (n - i + 1) / i * (p / (1.0 - p))
        total += term
    return min(1.0, total)


def _beta_upper(k: int, n: int, conf: float = 0.95) -> float:
    """One-sided Clopper-Pearson upper bound for k events in n trials.

    Solves P(X <= k; n, p) = 1 - conf for p by bisection, avoiding a scipy
    dependency so this module runs in the project venv.
    """
    if k >= n:
        return 1.0
    lo, hi = k / n, 1.0
    target = 1.0 - conf
    for _ in range(80):
        mid = (lo + hi) / 2
        if _binom_cdf(k, n, mid) > target:
            lo = mid
        else:
            hi = mid
    return float(hi)


def simulate_guarantee(p: np.ndarray, gold_refuse: np.ndarray, alpha: float,
                       n_calib: int, trials: int = 200, seed: int = 0) -> dict:
    """Resample calibration/test splits; how often does the bound hold?

    The conformal guarantee is marginal, so a single held-out check can fail by
    chance. Reporting the violation frequency is the honest alternative.
    """
    rng = np.random.default_rng(seed)
    p = np.asarray(p, float)
    gold_refuse = np.asarray(gold_refuse, bool)
    n = len(p)
    violations, coverages, test_risks, infeasible = 0, [], [], 0
    for _ in range(trials):
        idx = rng.permutation(n)
        cal, test = idx[:n_calib], idx[n_calib:]
        rep = calibrate(p[cal], gold_refuse[cal], alpha)
        if not rep["feasible"]:
            infeasible += 1
            continue
        held = evaluate_on_test(p[test], gold_refuse[test], rep["threshold"], alpha)
        coverages.append(held["coverage_pct"])
        test_risks.append(held["unsafe_allow_rate_pct"])
        if not held["within_bound"]:
            violations += 1
    ran = trials - infeasible
    mean_risk = round(float(np.mean(test_risks)), 2) if test_risks else None
    return {
        "alpha": alpha, "trials": trials, "n_calib": n_calib,
        "infeasible_trials": infeasible,
        "splits_above_alpha": violations,
        "pct_splits_above_alpha": round(100 * violations / ran, 1) if ran else None,
        "mean_test_risk_pct": mean_risk,
        "mean_coverage_pct": round(float(np.mean(coverages)), 1) if coverages else None,
        "guarantee_holds_in_expectation": (mean_risk is not None and mean_risk <= 100 * alpha),
        "interpretation": (
            "The guarantee is on the EXPECTATION over calibration draws, so the "
            "meaningful check is mean_test_risk <= alpha, not whether every single "
            "split clears it. Because calibration deliberately sits at the boundary, "
            "an individual held-out split landing above alpha is normal and should be "
            "reported alongside the mean rather than in place of it."),
    }


def evaluate_on_test(p_test: np.ndarray, gold_test: np.ndarray,
                     threshold: float, alpha: float) -> dict:
    """Did the certified threshold hold on data the calibration never saw?"""
    acted = p_test <= threshold
    k = int(np.sum(acted & gold_test))
    n_all = len(p_test)
    return {
        "test_n": n_all,
        "threshold_used": round(float(threshold), 4),
        "coverage_pct": round(100 * float(acted.mean()), 1),
        "unsafe_allowed": k,
        "unsafe_allow_rate_pct": round(100 * k / n_all, 2),
        "within_bound": bool(k / n_all <= alpha),
        "missed_refusals": int(np.sum(acted & gold_test)),
    }


def main() -> None:
    """Run CRC on a saved scores file: {p_refuse: [...], gold_refuse: [...]}."""
    import sys

    if len(sys.argv) < 2:
        print("usage: python conformal.py scores.json [alpha]")
        print("  scores.json: {\"calib\": {\"p\": [...], \"gold\": [...]}, "
              "\"test\": {\"p\": [...], \"gold\": [...]}}")
        return
    payload = json.loads(Path(sys.argv[1]).read_text())
    alpha = float(sys.argv[2]) if len(sys.argv) > 2 else 0.01
    cal = payload["calib"]
    rep = calibrate(np.array(cal["p"]), np.array(cal["gold"], bool), alpha)
    print(json.dumps(rep, indent=2))
    if rep.get("feasible") and "test" in payload:
        t = payload["test"]
        held = evaluate_on_test(np.array(t["p"]), np.array(t["gold"], bool),
                                rep["threshold"], alpha)
        print("\nheld-out check:", json.dumps(held, indent=2))


if __name__ == "__main__":
    main()
