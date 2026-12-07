"""Measure the voice path's components on this box and write `report/voice_latency.json`.

Why: the README used to quote a Piper figure (111-124 ms) that appeared in no artefact, and
an end-to-end band that was below ASR+TTS with zero model time. A derived band is only
honest if its components are measured and stored next to it, so this script times:

  * ASR      -- the real Groq whisper-large-v3 call on a clip this box synthesised
  * TTS      -- Piper first-audio, per language, on the sentences the runtime actually speaks
  * head     -- read from report/laya-safety5_rows.json (per-row cost of the safety head)
  * intent   -- read from report/setfit_intent.json (single-row p50)

and stores raw samples plus the derived bands. `src/eval/check_claims.py` recomputes the
bands from these components and fails if the prose disagrees, so no latency number in the
docs exists without a field here.

Usage:  .venv/bin/python src/demo/measure_voice_latency.py [--reps 7] [--asr-reps 5]
        (needs GROQ_API_KEY for the ASR half; Piper voices in models/piper for the TTS half)
"""
from __future__ import annotations

import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import argparse
import json
import statistics
import time
from pathlib import Path

ROOT = _bootstrap.ROOT
LANGS = ("en", "hi", "mr")
LANG_INDEX = {"en": 0, "hi": 1, "mr": 2}


def stats(ms: list[float]) -> dict:
    return {"ms": [round(x, 1) for x in ms], "n": len(ms),
            "p50_ms": round(statistics.median(ms), 1),
            "min_ms": round(min(ms), 1), "max_ms": round(max(ms), 1)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=7, help="TTS repetitions per cell")
    ap.add_argument("--asr-reps", type=int, default=5, help="ASR repetitions")
    args = ap.parse_args()

    import voice
    from voice import REPLY, STOP_REPLY

    probe = "where is the nearest washroom"
    tts = {"engine": "piper", "note": ("first-audio wall time per sentence; the model is loaded "
                                       "once and kept resident, so these are warm figures"),
           "action": {}, "stop": {}}
    for lang in LANGS:
        i = LANG_INDEX[lang]
        for kind, text, bucket in (("action", REPLY["restroom"][i], tts["action"]),
                                   ("stop", STOP_REPLY[i], tts["stop"])):
            ms, got = [], None
            for _ in range(args.reps):
                got = voice.speak_piper(text, lang)
                if got is None:
                    break
                ms.append(got["first_audio_ms"])
            if not ms:
                bucket[lang] = {"error": "voice not installed"}
                continue
            bucket[lang] = dict(stats(ms), text=text, voice=got["voice"])
            print(f"tts {kind:6} {lang}: p50 {bucket[lang]['p50_ms']:.1f} ms "
                  f"({bucket[lang]['min_ms']:.1f}-{bucket[lang]['max_ms']:.1f})", flush=True)

    wav = Path("/tmp") / "voice_latency_probe.wav"
    got = voice.speak_piper(probe, "en", path=str(wav))
    if got is None:
        return print("piper en voice missing; cannot build the ASR clip") or 1
    ms = []
    for _ in range(args.asr_reps):
        t = voice.transcribe(wav)
        ms.append(t["ms"])
        print(f"asr: {t['text']!r} {t['language']} {t['ms']:.1f} ms", flush=True)
    asr = dict(stats(ms), model=voice.ASR_MODEL, provider="Groq", clip=probe,
               clip_s=round(wav.stat().st_size / 32000, 2))

    rows = json.loads((ROOT / "report" / "laya-safety5_rows.json").read_text())
    setfit = json.loads((ROOT / "report" / "setfit_intent.json").read_text())
    head = rows["latency_ms_per_row"]
    intent = setfit["latency_single"]["p50_ms"]
    components = {
        "head_ms_per_row": head,
        "head_source": "report/laya-safety5_rows.json#latency_ms_per_row "
                       "(batch per-row; a single-turn trace on this box is 152-173 ms)",
        "intent_p50_ms": intent,
        "intent_source": "report/setfit_intent.json#latency_single.p50_ms",
    }

    def band(tts_cell: dict, model_ms: float) -> list[float]:
        return [round(asr["min_ms"] + model_ms + tts_cell["min_ms"], 1),
                round(asr["max_ms"] + model_ms + tts_cell["max_ms"], 1)]

    derived = {
        "formula": ("ASR (measured min/max) + head per-row + intent p50 + TTS first-audio "
                    "(measured min/max). No network jitter is modelled; it is inside the "
                    "ASR min/max."),
        "tier0_stop_en_ms": band(tts["stop"]["en"], 0.0),
        "action_en_ms": band(tts["action"]["en"], head + intent),
        "action_hi_ms": band(tts["action"]["hi"], head + intent),
        "action_mr_ms": band(tts["action"]["mr"], head + intent),
    }
    out = {
        "box": "4-core ARM, no GPU, SwiftShader-free voice path (CPU only)",
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "script": "src/demo/measure_voice_latency.py",
        "reps": {"tts": args.reps, "asr": args.asr_reps},
        "asr": asr, "tts": tts, "components": components, "derived": derived,
        "notes": ("Component measurements, not one end-to-end recording: each stage is timed "
                  "in isolation on this box. The band is their sum, so it is a derived figure "
                  "and says so wherever it is quoted."),
    }
    path = ROOT / "report" / "voice_latency.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"\nwrote {path.relative_to(ROOT)}")
    for k, v in derived.items():
        if isinstance(v, list):
            print(f"  {k:18} {v[0]:.0f}-{v[1]:.0f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
