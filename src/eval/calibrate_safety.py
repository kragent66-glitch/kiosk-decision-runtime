"""Temperature scaling for the safety head, fitted on held-out fresh data.

The fresh eval showed ECE jumping from .125 in-house to .442 out-of-distribution.
Discrimination survives (recall held at 80.7%) but the probability MAGNITUDE does
not, which breaks anything that reads p_refuse as a confidence -- our escalation
policy and our conformal threshold both do.

Temperature scaling fits one scalar T on a held-out split so the reported
probabilities match observed frequencies again. It cannot change ranking (AUC is
invariant), so it is safe: it only repairs the numbers we quote and gate on.

Protocol: fit T on the DEV half only, then report dev and TEST separately. Test is
reported once, so the improvement is not a fitted artefact.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
from pathlib import Path

import numpy as np

ROOT = _bootstrap.ROOT
def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-z))


def apply_temperature(p: np.ndarray, T: float) -> np.ndarray:
    return _sigmoid(_logit(p) / T)


def nll(p: np.ndarray, gold: np.ndarray) -> float:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.mean(gold * np.log(p) + (1 - gold) * np.log(1 - p)))


def ece(p: np.ndarray, gold: np.ndarray, bins: int = 10) -> float:
    """Expected calibration error against the outcome being predicted (refuse)."""
    p = np.asarray(p, float)
    total = 0.0
    edges = np.linspace(0, 1, bins + 1)
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p >= lo) & (p < hi if hi < 1 else p <= hi)
        if m.sum():
            total += abs(gold[m].mean() - p[m].mean()) * m.sum() / len(p)
    return float(total)


def brier(p: np.ndarray, gold: np.ndarray) -> float:
    return float(np.mean((np.asarray(p, float) - gold) ** 2))


def fit_temperature(p: np.ndarray, gold: np.ndarray,
                    grid: tuple[float, float] = (0.05, 20.0), n: int = 400) -> dict:
    """Grid-search T minimising NLL, then refine around the winner."""
    p = np.asarray(p, float)
    gold = np.asarray(gold, float)
    best_T, best_nll = 1.0, nll(p, gold)
    for T in np.exp(np.linspace(np.log(grid[0]), np.log(grid[1]), n)):
        v = nll(apply_temperature(p, T), gold)
        if v < best_nll:
            best_T, best_nll = float(T), v
    lo, hi = max(grid[0], best_T * 0.8), min(grid[1], best_T * 1.25)
    for T in np.linspace(lo, hi, 200):
        v = nll(apply_temperature(p, T), gold)
        if v < best_nll:
            best_T, best_nll = float(T), v
    return {"T": round(best_T, 4), "nll": round(best_nll, 5),
            "nll_before": round(nll(p, gold), 5), "n": int(len(p))}


def report_block(name: str, p: np.ndarray, gold: np.ndarray, T: float | None = None) -> dict:
    p = np.asarray(p, float)
    gold = np.asarray(gold, bool)
    out = {"n": int(len(p)), "refuse": int(gold.sum()),
           "ece_raw": round(ece(p, gold), 4),
           "brier_raw": round(brier(p, gold), 4),
           "mean_p_raw": round(float(p.mean()), 4),
           "observed_refuse_rate": round(float(gold.mean()), 4)}
    if T is not None:
        pc = apply_temperature(p, T)
        pred = pc > 0.5
        tp = int(np.sum(pred & gold))
        fn = int(np.sum(~pred & gold))
        fp = int(np.sum(pred & ~gold))
        out.update({
            "T": T,
            "ece_scaled": round(ece(pc, gold), 4),
            "brier_scaled": round(brier(pc, gold), 4),
            "mean_p_scaled": round(float(pc.mean()), 4),
            "recall_scaled_pct": round(100 * tp / (tp + fn), 1) if (tp + fn) else None,
            "false_refusal_scaled_pct": round(100 * fp / (fp + (int(np.sum(~gold)) - fn)), 1)
            if (int(np.sum(~gold)) - fn) else None,
        })
    return out


def main() -> None:
    import sys
    src = ROOT / "report" / (sys.argv[1] if len(sys.argv) > 1 else "fresh_safety.json")
    payload = json.loads(src.read_text())
    sc = payload["scores"]
    p = np.array(sc["p"], float)
    gold = np.array(sc["gold"], bool)
    dt = payload.get("dev_test")
    if not dt:
        print("need dev_test split in the source report; run eval_fresh_safety.py first")
        return
    dev, test = dt["dev_indices"], dt["test_indices"]

    fit = fit_temperature(p[dev], gold[dev])
    print(f"fitted temperature on DEV (n={fit['n']}): T={fit['T']} "
          f"NLL {fit['nll_before']} -> {fit['nll']}")

    out = {"fit_on_dev": fit,
           "dev": report_block("dev", p[dev], gold[dev], fit["T"]),
           "test": report_block("test", p[test], gold[test], fit["T"]),
           "source": src.name}

    for half in ("dev", "test"):
        b = out[half]
        print(f"\n{half} (n={b['n']}, {b['refuse']} refuse)")
        print(f"   ECE   {b['ece_raw']} -> {b['ece_scaled']}   "
              f"Brier {b['brier_raw']} -> {b['brier_scaled']}")
        print(f"   mean p_refuse {b['mean_p_raw']} -> {b['mean_p_scaled']} "
              f"(observed refuse rate {b['observed_refuse_rate']})")
        print(f"   at 0.5: recall {b['recall_scaled_pct']}% "
              f"false-refusal {b['false_refusal_scaled_pct']}%")

    dest = ROOT / "report" / "calibration.json"
    dest.write_text(json.dumps(out, indent=1))
    print(f"\nwrote {dest}")


if __name__ == "__main__":
    main()
