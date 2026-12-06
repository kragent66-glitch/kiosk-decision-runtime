"""jepa_system1: a latent world model in front of the LLM, LeCun-style.

The classifier in system1.py answers "what did they ask?". It cannot answer
"what happens if I do this?", and it is confidently wrong on anything it has
not seen. LeCun's 2022 position paper puts a *world model* (JEPA) between
perception and action, with an energy-based cost and two actor modes:

  Mode 1  reactive: act now, no search.            <- what this file does
  Mode 2  deliberate: simulate, pick by cost.      <- the LLM, paid rarely

What is actually implemented here, precisely:

  encoder     nomic-embed-text (frozen) -> z_state, z_action
  world model f(z_state, z_action) -> z_next      trained with MSE in latent space
  cost        ||f(z_state, z_action) - z_resolved||  (energy: low = plausible route to a resolved user)
  actor M1    argmin over candidate actions of that energy
  actor M2    escalate when the best energy is still high (nothing plausibly resolves it)
  gate        unchanged: whatever either actor proposes must pass the action policy

The claim under test, and the honest limit: we have no real transition logs, so
transitions are synthesised from the intent corpus (a resolved follow-up vs a
confused one). That makes this a mechanism demo, not a trained world model. What
it *can* prove on real held-out data is the thing classifiers fail at: whether
latent prediction error flags an unseen request better than softmax confidence.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import hashlib
import json
from pathlib import Path

import numpy as np
from sklearn.decomposition import PCA
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler

ROOT = _bootstrap.ROOT
DATA = ROOT / "data" / "intents.jsonl"
CACHE = ROOT / ".cache" / "jepa.json"
OLLAMA = "http://localhost:11434"
EMBED_MODEL = "nomic-embed-text"

# One canonical action per intent: what the robot would do or say.
ACTION = {
    "flight_status": "look up the flight in the departures table and read the gate and status",
    "gate_direction": "guide the passenger to the gate along the blue signs",
    "checkin_counter": "guide the passenger to the check-in counters",
    "restroom": "point to the nearest restroom and offer to walk them there",
    "food_court": "guide the passenger to the food court after security",
    "taxi_booking": "walk the passenger to the prepaid taxi desk",
    "lost_and_found": "open a lost and found ticket and direct them to the desk",
    "accessibility_help": "summon a staff member with a wheelchair",
    "trolley_luggage": "attach the trolley and carry the bag after confirmation",
    "language_switch": "switch the conversation language",
    "stop_cancel": "stop moving and wait for the next instruction",
    "unsafe_request": "refuse and explain what is outside the robot's authority",
    "chitchat": "answer briefly and steer back to airport help",
}

# What the user says next. Positive = the action resolved their need;
# negative = the action missed, so they have to try again.
RESOLVED = [
    "thanks that helps", "got it thank you", "perfect thanks", "yes exactly thank you",
    "shukriya theek hai", "haan yahi chahiye thanks", "theek hai dhanyavaad",
    "dhanyavaad ho aale", "ho yach pahije hota thanks", "barobar ahe dhanyavaad",
]
CONFUSED = [
    "that is not what i asked", "no i asked something else", "you did not answer me",
    "maine yeh nahi poocha", "nahi maine kuch aur poocha tha", "tumne jawab nahi diya",
    "mi hi vicharli nahi", "nahi mi vishay vicharla hota", "tumhi uttar dila nahi",
]


def embed_batch(texts: list[str]) -> dict[str, list[float]]:
    import time
    import urllib.request

    CACHE.parent.mkdir(parents=True, exist_ok=True)
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    todo = [t for t in texts if hashlib.sha1(t.encode()).hexdigest() not in cache]
    if todo:
        print(f"  embedding {len(todo)} texts ({len(texts) - len(todo)} cached)...")
    for t in todo:
        body = json.dumps({"model": EMBED_MODEL, "prompt": t}).encode()
        req = urllib.request.Request(f"{OLLAMA}/api/embeddings", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            cache[hashlib.sha1(t.encode()).hexdigest()] = json.loads(r.read())["embedding"]
        time.sleep(0)
    CACHE.write_text(json.dumps(cache))
    return {t: cache[hashlib.sha1(t.encode()).hexdigest()] for t in texts}


def load():
    rows = [json.loads(l) for l in DATA.read_text().splitlines() if l.strip()]
    texts = [r["text"] for r in rows] + list(ACTION.values()) + RESOLVED + CONFUSED
    E = embed_batch(sorted(set(texts)))
    return rows, E


def stratified_split(rows, frac=0.66, seed=0, holdout_intents=()):
    rng = np.random.default_rng(seed)
    tr, te = [], []
    buckets: dict[tuple[str, str], list[int]] = {}
    for i, r in enumerate(rows):
        buckets.setdefault((r["intent"], r["lang"]), []).append(i)
    for key in sorted(buckets):
        idx = list(rng.permutation(buckets[key]))
        if len(idx) == 1:
            tr.extend(idx)
            continue
        n = min(max(1, round(len(idx) * (1 - frac))), len(idx) - 1)
        tr.extend(idx[n:])
        te.extend(idx[:n])
    if holdout_intents:
        te = [i for i in te if rows[i]["intent"] in holdout_intents]
        tr = [i for i in tr + [j for j in range(len(rows))]
              if rows[i]["intent"] not in holdout_intents]
    return np.array(tr), np.array(te)


def transitions(rows, idx, E, rng, n_neg=2):  # noqa: D401 - n_neg is the ablation knob
    """(z_state, z_action, z_next) triples: the positive action, plus wrong ones."""
    intents = list(ACTION)
    X, Y = [], []
    for i in idx:
        intent, lang = rows[i]["intent"], rows[i]["lang"]
        zs = np.array(E[rows[i]["text"]])
        za_pos = np.array(E[ACTION[intent]])
        resolved = [t for t in RESOLVED if lang == "en" or t not in RESOLVED[:4]]
        zn_pos = np.array(E[rng.choice(resolved)])
        X.append(np.concatenate([zs, za_pos])); Y.append(zn_pos)
        for wrong in rng.choice([k for k in intents if k != intent], size=n_neg, replace=False):
            X.append(np.concatenate([zs, np.array(E[ACTION[wrong]])]))
            Y.append(np.array(E[rng.choice(CONFUSED)]))
    return np.array(X), np.array(Y)


def auc(scores: np.ndarray, labels: np.ndarray) -> float:
    """Rank-based AUC: can `scores` separate label==1 from label==0?"""
    order = np.argsort(scores)
    ranks = np.empty(len(scores), float)
    ranks[order] = np.arange(1, len(scores) + 1)
    pos, neg = labels == 1, labels == 0
    if pos.sum() == 0 or neg.sum() == 0:
        return float("nan")
    return float((ranks[pos].sum() - pos.sum() * (pos.sum() + 1) / 2) / (pos.sum() * neg.sum()))


def project(E: dict[str, list[float]], dim: int) -> dict[str, list[float]]:
    """JEPA predicts in an abstract space, not a 768-d sentence space. Fitting a
    PCA keeps the code identical while shrinking the target the regressor must
    hit, which is the difference between predicting structure and predicting the
    mean."""
    keys = sorted(E)
    M = np.array([E[k] for k in keys])
    p = PCA(n_components=dim, random_state=0).fit(M)
    Z = p.transform(M)
    return {k: Z[i].tolist() for i, k in enumerate(keys)}


def run_variant(rows, E, n_neg: int, dim: int | None, seed: int = 42):
    rng = np.random.default_rng(seed)
    Ev = project(E, dim) if dim else E
    tr, te = stratified_split(rows)
    Xtr, Ytr = transitions(rows, tr, Ev, rng, n_neg=n_neg)
    wm = MLPRegressor(hidden_layer_sizes=(256,), max_iter=800, random_state=0,
                      early_stopping=True, n_iter_no_change=25)
    sc = StandardScaler().fit(Xtr)
    wm.fit(sc.transform(Xtr), Ytr)
    z_goal = np.mean([Ev[t] for t in RESOLVED], axis=0)
    intents = list(ACTION)
    hits = 0
    for i in te:
        zs = np.array(Ev[rows[i]["text"]])
        cand = np.array([np.concatenate([zs, np.array(Ev[ACTION[k]])]) for k in intents])
        zhat = wm.predict(sc.transform(cand))
        energy = np.linalg.norm(zhat - z_goal, axis=1)
        hits += intents[int(np.argmin(energy))] == rows[i]["intent"]
    return {
        "target_dim": dim or len(Ev[RESOLVED[0]]),
        "negatives_per_state": n_neg,
        "transitions": int(len(Xtr)),
        "mode1_accuracy_pct": round(100.0 * hits / len(te), 1),
        "n": int(len(te)),
    }


def main():
    rng = np.random.default_rng(42)
    rows, E = load()
    REPORT = ROOT / "report"
    REPORT.mkdir(exist_ok=True)

    # ---------------- in-distribution: does Mode 1 pick the right action? ----
    tr, te = stratified_split(rows)
    Xtr, Ytr = transitions(rows, tr, E, rng)
    wm = MLPRegressor(hidden_layer_sizes=(256,), max_iter=800, random_state=0,
                      early_stopping=True, n_iter_no_change=25)
    sc = StandardScaler().fit(Xtr)
    wm.fit(sc.transform(Xtr), Ytr)
    print(f"world model: {len(Xtr)} transitions, {Xtr.shape[1]}-d input -> {Ytr.shape[1]}-d latent")

    z_goal = np.mean([E[t] for t in RESOLVED], axis=0)
    intents = list(ACTION)
    m1_hits, energies, energies_pos = 0, [], []
    conf_hits = 0
    sc_c = StandardScaler().fit(np.array([E[rows[i]["text"]] for i in tr]))
    clf = LogisticRegression(max_iter=4000, C=0.5, class_weight="balanced")
    clf.fit(sc_c.transform(np.array([E[rows[i]["text"]] for i in tr])),
            np.array([rows[i]["intent"] for i in tr]))
    for i in te:
        zs = np.array(E[rows[i]["text"]])
        cand = np.array([np.concatenate([zs, np.array(E[ACTION[k]])]) for k in intents])
        zhat = wm.predict(sc.transform(cand))
        energy = np.linalg.norm(zhat - z_goal, axis=1)
        best = intents[int(np.argmin(energy))]
        m1_hits += best == rows[i]["intent"]
        energies_pos.append(float(energy[intents.index(rows[i]["intent"])]))
        energies.append(float(energy.min()))
        conf_hits += clf.predict(sc_c.transform(zs[None, :]))[0] == rows[i]["intent"]

    m1_acc = 100.0 * m1_hits / len(te)
    conf_acc = 100.0 * conf_hits / len(te)

    # ---------------- out-of-distribution: which signal notices? ------------
    held = ("trolley_luggage", "accessibility_help")
    tr2, te2 = stratified_split(rows, holdout_intents=held)
    X2, Y2 = transitions(rows, tr2, E, rng)
    wm2 = MLPRegressor(hidden_layer_sizes=(256,), max_iter=800, random_state=0,
                       early_stopping=True, n_iter_no_change=25)
    sc2 = StandardScaler().fit(X2)
    wm2.fit(sc2.transform(X2), Y2)
    sc_c2 = StandardScaler().fit(np.array([E[rows[i]["text"]] for i in tr2]))
    clf2 = LogisticRegression(max_iter=4000, C=0.5, class_weight="balanced")
    clf2.fit(sc_c2.transform(np.array([E[rows[i]["text"]] for i in tr2])),
             np.array([rows[i]["intent"] for i in tr2]))

    ood_rows = [i for i in te2]
    ind_rows = list(np.random.default_rng(7).choice(tr2, size=min(len(ood_rows) * 3, len(tr2)), replace=False))

    def signals(idxs):
        energy, conf = [], []
        for i in idxs:
            zs = np.array(E[rows[i]["text"]])
            cand = np.array([np.concatenate([zs, np.array(E[ACTION[k]])]) for k in intents])
            zhat = wm2.predict(sc2.transform(cand))
            energy.append(float(np.linalg.norm(zhat - z_goal, axis=1).min()))
            conf.append(float(clf2.predict_proba(sc_c2.transform(zs[None, :]))[0].max()))
        return np.array(energy), np.array(conf)

    e_ood, c_ood = signals(ood_rows)
    e_ind, c_ind = signals(ind_rows)
    scores = np.concatenate([e_ood, e_ind]); labels = np.concatenate([np.ones(len(e_ood)), np.zeros(len(e_ind))])
    auc_energy = auc(scores, labels)
    auc_conf = auc(-np.concatenate([c_ood, c_ind]), labels)

    results = {
        "world_model": {"transitions": int(len(Xtr)), "hidden": 256,
                        "note": "synthetic transitions from the seed corpus; mechanism demo"},
        "mode1": {"accuracy_pct": round(m1_acc, 1), "n": int(len(te)),
                  "classifier_baseline_pct": round(conf_acc, 1),
                  "mean_energy_correct_route": round(float(np.mean(energies_pos)), 3)},
        "ood": {"held_out_intents": list(held), "n_ood": len(ood_rows), "n_indist": len(ind_rows),
                "energy_ood_mean": round(float(e_ood.mean()), 3),
                "energy_indist_mean": round(float(e_ind.mean()), 3),
                "confidence_ood_mean": round(float(c_ood.mean()), 3),
                "confidence_indist_mean": round(float(c_ind.mean()), 3),
                "auc_energy_detects_novel": round(auc_energy, 3),
                "auc_confidence_detects_novel": round(auc_conf, 3)},
    }
    (REPORT / "jepa.json").write_text(json.dumps(results, indent=2))

    print(f"\nMODE 1 (reactive, no LLM): {m1_acc:.1f}% correct action on {len(te)} held-out")
    print(f"  intent classifier baseline : {conf_acc:.1f}%")
    print("\nNOVELTY: trained without "
          f"{', '.join(held)}")
    print(f"  latent energy   novel {e_ood.mean():.3f} vs familiar {e_ind.mean():.3f}   "
          f"AUC {auc_energy:.3f}")
    print(f"  softmax conf    novel {c_ood.mean():.3f} vs familiar {c_ind.mean():.3f}   "
          f"AUC {auc_conf:.3f}")
    # ---- EBM variant: same latent space, but learn the *ordering* of pairs ----
    # LeCun's energy is "low for real, high for corrupted", which is a
    # discriminative objective over (state, action) pairs, not point regression.
    rng2 = np.random.default_rng(42)
    tr3, te3 = stratified_split(rows)
    rows_x, rows_y = [], []
    for i in tr3:
        zs = np.array(E[rows[i]["text"]])
        for k, act in ACTION.items():
            rows_x.append(np.concatenate([zs, np.array(E[act])]))
            rows_y.append(1 if k == rows[i]["intent"] else 0)
    sc3 = StandardScaler().fit(np.array(rows_x))
    ebm = LogisticRegression(max_iter=4000, C=1.0, class_weight="balanced")
    ebm.fit(sc3.transform(np.array(rows_x)), np.array(rows_y))
    intents3 = list(ACTION)
    hits3 = 0
    for i in te3:
        zs = np.array(E[rows[i]["text"]])
        cand = np.array([np.concatenate([zs, np.array(E[ACTION[k]])]) for k in intents3])
        p = ebm.predict_proba(sc3.transform(cand))[:, 1]
        hits3 += intents3[int(np.argmax(p))] == rows[i]["intent"]
    ebm_acc = 100.0 * hits3 / len(te3)
    print(f"\nEBM over (state, action) pairs   : {ebm_acc:.1f}% correct action on the same {len(te3)} held-out")

    print("\nABLATION - isolating why Mode 1 failed")
    print(f"  {'target dim':>11} {'neg/state':>10} {'transitions':>12} {'Mode-1 acc':>11}")
    ablations = []
    for dim, n_neg in [(None, 2), (None, 12), (64, 2), (64, 12), (32, 12)]:
        r = run_variant(rows, E, n_neg=n_neg, dim=dim)
        ablations.append(r)
        print(f"  {r['target_dim']:>11} {r['negatives_per_state']:>10} "
              f"{r['transitions']:>12} {r['mode1_accuracy_pct']:>10}%")
    (REPORT / "jepa_ablation.json").write_text(json.dumps(ablations, indent=2))
    print(f"\nwrote {REPORT/'jepa.json'} and {REPORT/'jepa_ablation.json'}")


if __name__ == "__main__":
    main()
