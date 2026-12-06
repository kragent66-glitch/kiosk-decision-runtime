"""Find out why real speech transcribes badly. A/B the ASR configuration.

Suspicion: the `prompt` I added to bias away from Urdu ("Hindi, Marathi or Indian
English passenger request") makes Whisper lean Hindi/transliterate, which would
mangle plain English. Whisper prompts are known to steer output language, not just
vocabulary.

Also tested: browser-style webm/opus encoding instead of clean WAV, room noise,
temperature 0, VAD, and the slower-but-more-accurate whisper-large-v3.

Everything runs against the real Groq endpoint with the real key.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import subprocess
import tempfile
from pathlib import Path

import httpx

import voice as V

URL = V.GROQ_URL

SENTENCES = [
    "where is the nearest washroom",
    "my flight to delhi is delayed, which gate should i go to",
    "i need a wheelchair for my father please",
]

VARIANTS = {
    # name: (extra form fields)
    "current (prompt, auto)": {
        "prompt": ("Airport assistance kiosk. Hindi, Marathi or Indian English "
                   "passenger request.")},
    "no prompt, auto": {},
    "no prompt, language=en": {"language": "en"},
    "language=en + temp0 + vad": {"language": "en", "temperature": "0",
                                  "vad_filter": "true", "condition_on_previous_text": "false"},
    "prompt + temp0 + vad": {"prompt": ("Airport assistance kiosk. Hindi, Marathi or "
                                        "Indian English passenger request."),
                             "temperature": "0", "vad_filter": "true",
                             "condition_on_previous_text": "false"},
}

MODELS = ["whisper-large-v3-turbo", "whisper-large-v3"]


def make_audio(text: str, workdir: Path) -> dict:
    """Produce a clean wav plus a browser-ish webm/opus and a noisy wav."""
    wav = workdir / "clean.wav"
    V.speak_piper(text, "en", wav)

    webm = workdir / "browser.webm"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav),
                    "-c:a", "libopus", "-b:a", "32k", "-ar", "48000", "-ac", "1",
                    str(webm)], check=True)

    noisy = workdir / "noisy.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav),
                    "-af", "volume=0.55,highpass=f=120,lowpass=f=7000,"
                           "aecho=0.8:0.7:22:0.25,volume=1.6",
                    "-ar", "16000", "-ac", "1", str(noisy)], check=True)
    return {"clean": wav, "browser(webm)": webm, "noisy": noisy}


def call(path: Path, model: str, extra: dict) -> tuple[str, float, int]:
    import time
    data = {"model": model, "response_format": "verbose_json"}
    data.update(extra)
    t0 = time.perf_counter()
    with httpx.Client(timeout=120) as c:
        with path.open("rb") as f:
            r = c.post(URL, headers={"Authorization": f"Bearer {V._key()}"},
                       data=data, files={"file": (path.name, f, "application/octet-stream")})
    ms = 1000 * (time.perf_counter() - t0)
    if r.status_code >= 400:
        return f"HTTP {r.status_code}: {r.text[:120]}", ms, r.status_code
    body = r.json()
    return (body.get("text") or "").strip(), ms, r.status_code


def main() -> None:
    work = Path(tempfile.mkdtemp())
    print(f"workdir {work}\n")
    for sentence in SENTENCES:
        print(f"=== truth: {sentence!r}")
        audio = make_audio(sentence, work)
        for kind, path in audio.items():
            got, ms, code = call(path, "whisper-large-v3-turbo", VARIANTS["current (prompt, auto)"])
            print(f"   [{kind:13}] prompt/auto -> {got!r}  ({ms:.0f} ms)")
        print()
        for name, extra in VARIANTS.items():
            got, ms, code = call(audio["browser(webm)"], "whisper-large-v3-turbo", extra)
            flag = "OK " if got.lower().strip(" .?") == sentence.lower().strip(" .?") else "   "
            print(f"   {flag}{name:28} -> {got!r}  ({ms:.0f} ms)")
        for model in MODELS:
            got, ms, code = call(audio["browser(webm)"], model,
                                 {"language": "en", "temperature": "0",
                                  "vad_filter": "true"})
            flag = "OK " if got.lower().strip(" .?") == sentence.lower().strip(" .?") else "   "
            print(f"   {flag}{model:28} -> {got!r}  ({ms:.0f} ms)")
        print()


if __name__ == "__main__":
    main()
