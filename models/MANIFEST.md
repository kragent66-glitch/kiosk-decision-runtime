# Checkpoint manifest

Weights are **not** in this repository (13 GB). Each checkpoint's training configuration
**is**: `models/configs/<name>/` holds the `rl_agent_config.json` the run recorded,
including the full `training.laya_train` block, plus its question definition and in-sample
train report. `src/models/train_safety.py` replays that configuration through `laya-train`.

The hash column is the sha256 (first 16 hex) of `rl_agent_config.json`. A checkpoint
without one (`setfit-intent`) was not trained through the `laya-train` CLI; its training
code is `src/models/setfit_intent.py`.

| checkpoint | files | size (MB) | training config sha256 (16) |
|---|---|---|---|
| `models/laya-authority` | 14 | 1356.4 | `d81d8ea81ae37dee` |
| `models/laya-joint` | 14 | 1356.4 | `0919185d7737604a` |
| `models/laya-kiosk-full` | 14 | 1356.4 | `1ef44a0017dfd4f3` |
| `models/laya-kiosk-head` | 14 | 1356.4 | `4920cbad13d15441` |
| `models/laya-merged` | 14 | 1356.4 | `33856dbebea7d135` |
| `models/laya-merged2` | 14 | 1356.4 | `b7583f81a1f40f49` |
| `models/laya-safety3` | 14 | 1356.4 | `e7023350a7e558b9` |
| `models/laya-safety4` | 14 | 1356.4 | `aee214e54192bf07` |
| `models/laya-safety5` | 14 | 1356.4 | `3cef97a4ea6a7e3f` |
| `models/setfit-intent` | 11 | 487.8 | `—` |
