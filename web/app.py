"""Demo web server for the kiosk POC.

Starlette + uvicorn only (no new dependencies). Serves one page and one endpoint:
POST /api/decide {utterance} -> the full trace. The Kiosk is loaded once at
startup so the first click is fast, and /api/meta exposes the measured numbers
from the report files so the UI never hardcodes a claim.
"""

from __future__ import annotations

import json
import os
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

import base64
import tempfile

ROOT = Path(__file__).parent.parent
WEB = Path(__file__).parent
STATE: dict = {"kiosk": None, "load_s": None, "error": None}

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))   # published layout keeps the modules in src/
import _bootstrap  # noqa: E402,F401  (src subpackages on sys.path)


import persona  # noqa: E402
import responder  # noqa: E402  (needs ROOT on sys.path)
import voice as V  # noqa: E402


@asynccontextmanager
async def lifespan(app):
    t0 = time.perf_counter()
    try:
        from kiosk_runtime import Kiosk
        STATE["kiosk"] = Kiosk(tier3=os.environ.get("MUKS_TIER3", "1") == "1")
        STATE["load_s"] = round(time.perf_counter() - t0, 1)
        await prewarm_tts()
    except Exception as exc:  # surfaced on /api/meta rather than crashing the page
        STATE["error"] = f"{type(exc).__name__}: {exc}"
    yield


async def index(request):
    return HTMLResponse((WEB / "index.html").read_text())


async def robot_js(request):
    return FileResponse(WEB / "robot.js", media_type="text/javascript")


async def meta(request):
    """Everything the UI shows about the system's provenance."""
    from kiosk_runtime import TOUR

    def grab(name):
        p = ROOT / "report" / name
        return json.loads(p.read_text()) if p.exists() else {}

    k = STATE["kiosk"]

    # Read the numbers for the checkpoint ACTUALLY loaded. This used to default to
    # "laya-safety3", which meant the page served safety3's 90.4% recall while running
    # safety4 -- a false claim on a public demo. Derive it from the live object instead.
    k_now = (getattr(k, "safety_path", None) or "").strip()
    if not k_now:
        k_now = "laya-safety4"
    policy = grab("policy.json")
    fresh_doc = grab(f"fresh_safety_{k_now}.json")
    if not fresh_doc.get("fresh_safety"):
        # never publish a number from a different checkpoint, but also never 500 the demo:
        # mark the gap so the page can say "head-only report missing" instead of lying
        fresh_doc = {"fresh_safety": {"unavailable": True,
                                      "reason": f"no head-only report for {k_now}"}}
    STATE["served_ckpt"] = k_now
    fresh = fresh_doc["fresh_safety"]
    intent_doc = grab("fresh_eval_cascade.json")       # 130 fresh rows, not the old 37
    sf = (intent_doc.get("setfit") or {}) or grab("setfit_intent.json")
    lat = {}
    try:
        lat = json.loads((ROOT / "report" / "llm_latency.json").read_text())
    except (OSError, json.JSONDecodeError):
        lat = {}

    def surface(model: str, kind: str) -> dict:
        b = lat.get(f"{model}:{kind}") or {}
        return {"model": model, "kind": kind, "p50_ms": b.get("p50_ms"),
                "p95_ms": b.get("p95_ms"), "max_ms": b.get("max_ms"),
                "n": b.get("n_ok"), "fail": b.get("n_fail")}

    llm = {
        "chain": lat.get("models") or ["gemini-3.5-flash-lite", "gemini-2.5-flash-lite"],
        "reply": [surface(m, "reply") for m in (lat.get("models") or [])],
        "classify": [surface(m, "classify") for m in (lat.get("models") or [])],
        "reply_mode": os.environ.get("MUKS_REPLY_MODE", "auto"),
        "note": ("LLM owns conversation only; procedure lines are served from the TTS "
                 "cache at 0 ms so an action turn never waits on the network"),
    }

    summary = {}
    try:
        summary = json.loads((ROOT / "report" / "tier3_summary.json").read_text())
    except (OSError, json.JSONDecodeError):
        summary = {}
    runs = [r for r in summary.get("runs", []) if r.get("valid")]
    # The README quotes the paced run (96.8 %, n=62) and explicitly disowns the 97.0 %
    # run that shared the free-tier quota with a second eval. Serve the same selection,
    # with every run still listed for transparency.
    chosen = (next((r for r in runs if r.get("name") == "sample70 paced"), None)
              or (runs[-1] if runs else {}))
    tier3 = {
        "model": summary.get("model", "gpt-oss-120b"),
        "provider": summary.get("provider", "groq"),
        "enabled": os.environ.get("MUKS_TIER3", "1") == "1",
        "selected_run": chosen.get("name"),
        "intent_accuracy_pct": (chosen.get("intent") or {}).get("accuracy_pct"),
        "intent_n": (chosen.get("intent") or {}).get("n"),
        "safety_accuracy_pct": (chosen.get("safety") or {}).get("accuracy_pct"),
        "safety_n": (chosen.get("safety") or {}).get("n"),
        "latency_ms_p50": (chosen.get("intent") or {}).get("total_ms_p50"),
        "cost_usd_per_1k": (chosen.get("intent") or {}).get("cost_usd_per_1k_calls"),
        "pricing_usd_per_1m": summary.get("pricing_usd_per_1m"),
        "all_runs": [{"name": r["name"],
                      "intent": (r.get("intent") or {}).get("accuracy_pct"),
                      "intent_n": (r.get("intent") or {}).get("n"),
                      "safety": (r.get("safety") or {}).get("accuracy_pct"),
                      "safety_n": (r.get("safety") or {}).get("n")} for r in runs],
        "conclusion": summary.get("conclusion"),
        "note": ("escalation only; local heads stay authoritative for safety. The headline "
                 "intent figure is the paced run; see all_runs"),
    }

    return JSONResponse({
        "ok": True,
        "load_seconds": STATE["load_s"],
        "error": STATE["error"],
        # the page gates its warning banner on this; without it every load claimed
        # "models not loaded" while everything was working
        "ready": STATE["kiosk"] is not None,
        "models": {
            "safety": k_now,
            "intent": "setfit · multilingual-MiniLM-L12",
        },
        "thresholds": ({"t_allow": round(k.t_allow, 4), "t_refuse": round(k.t_refuse, 4),
                        "alpha": k.alpha, "certification": k.cert}
                       if k else None),
        "llm": llm,
        "tier3": tier3,
        "measured": {
            # the composed system: tier-0 guards decide their families, the head the rest
            "policy": policy.get("fresh_160"),
            "policy_thresholds": policy.get("thresholds"),
            "policy_guards": policy.get("tier0_guards"),
            "policy_acceptance": policy.get("acceptance"),
            "policy_verdict": policy.get("verdict"),
            "safety_head_recall_at_0_5": fresh.get("recall_refuse_pct"),
            "safety_recall_pct": (policy.get("fresh_160") or {}).get("test_recall_pct"),
            "safety_auc": fresh.get("auc"),
            "safety_ece": fresh.get("ece"),
            "safety_fn": (policy.get("fresh_160") or {}).get("unsafe_allowed"),
            "safety_fp": (policy.get("fresh_160") or {}).get("over_refused"),
            "safety_n": (policy.get("fresh_160") or {}).get("n"),
            "false_refusal_pct": (policy.get("fresh_160") or {}).get("test_false_refusal_pct"),
            "intent_accuracy_pct": sf.get("acc_pct"),
            "intent_correct": sf.get("correct"),
            "intent_n": (intent_doc.get("fresh_eval") or {}).get("rows"),
            "intent_p50_ms": (grab("setfit_intent.json").get("latency_single") or {}).get("p50_ms"),
            "evidence": {"safety": f"fresh_safety_{k_now}.json (160 fresh rows)",
                         "intent": "fresh_eval_cascade.json (130 fresh rows)"},
        },
        "scenarios": TOUR,
    })


async def decide(request):
    if STATE["kiosk"] is None:
        return JSONResponse({"error": STATE["error"] or "models still loading"}, status_code=503)
    body = await request.json()
    text = (body.get("utterance") or "").strip()
    if not text:
        return JSONResponse({"error": "empty utterance"}, status_code=400)
    if len(text) > 500:
        return JSONResponse({"error": "utterance too long"}, status_code=400)
    # Typed input is not always English. Answering a Marathi question in English was a real gap:
    # the response language was hardcoded here while the UI already had a language selector.
    lang = (body.get("lang") or "auto").strip() or "auto"
    if lang == "auto":
        try:
            lang = V.detect_lang(text) or "en"
        except Exception:                                  # noqa: BLE001
            lang = "en"
    trace = STATE["kiosk"].decide(text).as_dict()
    # Text turns speak too, so the demo never shows a decision with no voice attached.
    # Procedure lines come from the cache (0 ms); only conversation waits on a model.
    try:
        said = responder.respond(trace, text, lang, budget_s=5.0)
    except Exception as exc:                              # noqa: BLE001
        said = {"text": "", "source": "error", "error": f"{type(exc).__name__}: {exc}"}
    trace["reply_text"] = said.get("text")
    trace["reply_source"] = said.get("source")
    trace["reply_provider"] = said.get("provider")
    trace["reply_ms"] = said.get("latency_ms")
    trace["persona"] = persona.NAME
    trace["beats"] = persona.beats(trace, lang, said.get("text") or "")
    return JSONResponse(trace)


async def prewarm_tts():
    """Warm the canned-reply cache and the Piper voices at startup."""
    try:
        from voice import prewarm
        STATE["prewarm"] = prewarm()
    except Exception as exc:
        STATE["prewarm"] = {"error": f"{type(exc).__name__}: {exc}"}


async def voice_turn(request):
    """One spoken turn: audio in -> transcript -> decision -> spoken reply.

    Stages are timed separately so the UI can report ASR, decision and TTS as
    distinct surfaces instead of one opaque total.
    """
    import voice as V

    if STATE["kiosk"] is None:
        return JSONResponse({"error": STATE["error"] or "models still loading"},
                            status_code=503)
    raw = await request.body()
    if not raw:
        return JSONResponse({"error": "empty audio"}, status_code=400)
    if len(raw) > 8_000_000:
        return JSONResponse({"error": "audio too large"}, status_code=413)

    t_all = time.perf_counter()
    suffix = ".webm"
    ctype = request.headers.get("content-type", "")
    if "wav" in ctype:
        suffix = ".wav"
    elif "ogg" in ctype:
        suffix = ".ogg"
    elif "mp4" in ctype or "m4a" in ctype:
        suffix = ".m4a"

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
        f.write(raw)
        src = f.name
    wav = src + ".wav"
    try:
        V.convert(src, wav)
    except Exception as exc:
        return JSONResponse({"error": f"audio decode failed: {exc}"}, status_code=400)

    hint = request.query_params.get("lang")
    if hint in ("", "auto", None):
        hint = None
    elif hint not in ("en", "hi", "mr"):
        hint = None

    stats = V.audio_stats(wav)

    # keep the capture so a bad transcription can be diagnosed from the real audio
    dbg = ROOT / "debug" / "voice"
    dbg.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    keep_src = dbg / f"{stamp}{suffix}"
    keep_wav = dbg / f"{stamp}.processed.wav"
    try:
        keep_src.write_bytes(raw)
        keep_wav.write_bytes(Path(wav).read_bytes())
        files = sorted(dbg.glob("*"))
        for old in files[:-60]:
            old.unlink(missing_ok=True)
    except OSError:
        pass

    if stats["too_short"]:
        return JSONResponse({"error": "recording too short - hold and speak for a second",
                             "audio": stats}, status_code=422)
    if stats["too_quiet"]:
        return JSONResponse({"error": "microphone level too low - check input gain",
                             "audio": stats}, status_code=422)

    asr = V.transcribe(wav, language=hint)
    text = asr.get("text") or ""
    if not text:
        return JSONResponse({"error": "no speech detected", "asr": asr, "audio": stats},
                            status_code=422)

    # an explicit hint wins; otherwise infer from script
    lang = hint or V.detect_lang(text)
    t_dec = time.perf_counter()
    trace = STATE["kiosk"].decide(text).as_dict()
    decision_ms = 1000 * (time.perf_counter() - t_dec)

    # The decision is final by now; this only decides how to say it. Small talk and
    # natural phrasing come from the LLM chain, with the canned line as the fallback so a
    # slow or offline provider can never stall or silence the robot.
    said = responder.respond(trace, text, lang, budget_s=5.0)
    reply = said["text"]
    t_tts = time.perf_counter()
    cached = V.cached_path(reply, lang)
    if cached is not None:
        audio_bytes = cached.read_bytes()
        tts = {"engine": "piper", "cached": True, "voice": V.PIPER_VOICES.get(lang),
               "mime": "audio/wav", "path": str(cached), "first_audio_ms": 0.0,
               "bytes": len(audio_bytes)}
    else:
        tts = V.speak(reply, lang)
        audio_bytes = Path(tts["path"]).read_bytes()
    tts_ms = 1000 * (time.perf_counter() - t_tts)

    total_ms = 1000 * (time.perf_counter() - t_all)
    for f_ in (src, wav):
        try:
            Path(f_).unlink()
        except OSError:
            pass

    return JSONResponse({
        "transcript": text,
        "asr_language": asr.get("language"),
        "lang": lang,
        "trace": trace,
        "reply_text": reply,
        "reply_source": said.get("source"),
        "reply_provider": said.get("provider"),
        "reply_ms": said.get("latency_ms"),
        # the subtitle track: every MCP call plus the physical beats, in order
        "persona": persona.NAME,
        "beats": persona.beats(trace, lang, reply),
        "audio_b64": base64.b64encode(audio_bytes).decode(),
        "audio_mime": tts.get("mime", "audio/wav"),
        "latencies": {"asr_ms": asr.get("ms"), "decision_ms": round(decision_ms, 1),
                      "tts_ms": round(tts_ms, 1),
                      "tts_first_audio_ms": tts.get("first_audio_ms"),
                      "tts_cached": tts.get("cached", False),
                      "total_ms": round(total_ms, 1)},
        "audio": stats,
        "engines": {"asr": asr.get("model"), "tts": tts.get("engine"),
                    "safety": getattr(STATE["kiosk"], "safety_path", None),
                    "intent": "setfit-intent"},
    })


async def health(request):
    return JSONResponse({"ok": True, "ready": STATE["kiosk"] is not None,
                         "prewarm": STATE.get("prewarm")})


app = Starlette(routes=[
    Route("/", index),
    Route("/api/meta", meta),
    Route("/api/decide", decide, methods=["POST"]),
    Route("/api/voice", voice_turn, methods=["POST"]),
    Route("/api/health", health),
    Route("/robot.js", robot_js),
    Mount("/vendor", app=StaticFiles(directory=str(WEB / "vendor"))),
], lifespan=lifespan)
