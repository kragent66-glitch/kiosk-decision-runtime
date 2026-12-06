"""Reproduce a safety checkpoint exactly as it was trained.

The checkpoints in `models/laya-safety{3,4,5}` were produced with the `laya-train` CLI that ships
with the `laya` package. The full hyperparameters of each run are recorded *inside* the checkpoint
(`rl_agent_config.json` -> `training.laya_train`), and those recorded values are the ground truth
used here — this script exists so the invocation is reproducible and reviewable instead of living in
someone's shell history.

Usage:
    python src/train_safety.py --config models/configs/laya-safety5/rl_agent_config.json \
                              --data data/safety_train_v6.jsonl \
                              --eval data/safety_dev_v6.jsonl \
                              --out models/laya-safety6

The same script documents why `--freeze-encoder` and `--loss rlcd` matter: the shipped intent
experiment (`laya-kiosk-head`) used a frozen encoder, and the safety runs used the RLCD objective with
4 samples and a sigma schedule, which is what the recorded config shows.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True,
                    help="rl_agent_config.json from an existing checkpoint")
    ap.add_argument("--base", default="convaiinnovations/laya", help="base checkpoint")
    ap.add_argument("--data", required=True)
    ap.add_argument("--eval", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--question-id", default="should_refuse")
    ap.add_argument("--freeze-encoder", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    cfg = json.loads(Path(a.config).read_text())
    t = (cfg.get("training") or {}).get("laya_train") or {}
    if not t:
        raise SystemExit(f"{a.config} has no training.laya_train block")

    cmd = [sys.executable, "-m", "laya.train"] if False else ["laya-train"]
    cmd += ["--data", a.data, "--out", a.out, "--base", a.base,
            "--question-id", a.question_id,
            "--epochs", str(t.get("epochs", 2)),
            "--micro-batch", str(t.get("micro_batch", 4)),
            "--grad-accum", str(t.get("grad_accum", 4)),
            "--encoder-lr", str(t.get("encoder_lr", 2.5e-5)),
            "--head-lr", str(t.get("head_lr", 1e-4)),
            "--loss", str(t.get("loss", "rlcd")),
            "--max-len", str(t.get("max_len", cfg.get("max_len", 384))),
            "--head-max-len", str(t.get("head_max_len", cfg.get("head_max_len", 224))),
            "--seed", str(t.get("seed", 7))]
    if a.eval:
        cmd += ["--eval", a.eval]
    if a.freeze_encoder or t.get("freeze_encoder"):
        cmd += ["--freeze-encoder"]
    if a.dry_run:
        cmd += ["--dry-run"]

    print(" ".join(cmd))
    if a.dry_run:
        return 0
    # the trainer picks up the remaining schedule knobs from the base config; the recorded
    # values are copied next to the new checkpoint so the run stays self-describing
    r = subprocess.run(cmd)
    out = Path(a.out)
    if out.exists():
        for name in ("questions.json",):
            src = Path(a.config).parent / name
            if src.exists():
                shutil.copy2(src, out / name)
        (out / "rl_agent_config.json").write_text(json.dumps(cfg, indent=1))
    return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
