"""Record the focus-mode footage: four sessions, all at 1920x1080.

One browser launch per session, because Chromium's fake microphone is a single WAV fixed at
launch time. Every mark is written against the moment the page was created, which is when
Playwright starts writing the video, so cuts land on the right frame.

Everything here waits on real DOM state rather than sleeping blind: a turn is done when the
verdict changed, not when some number of seconds passed.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import base64
import json
import shutil
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

import voices

ROOT = _bootstrap.ROOT
RAW = ROOT / "video" / "raw2"
URL = "http://127.0.0.1:8099/?focus=1"
W, H = 1920, 1080
CHROME = "/usr/bin/chromium-browser"

MARATHI = "मला जेवणाची जागा सांगा"          # "tell me where I can eat"
HINDI = "मुझे पापा के लिए व्हीलचेयर चाहिए"   # "I need a wheelchair for my father"

IDLE = "It waits for you to ask"


def ensure_voices() -> dict:
    V = ROOT / "video" / "voices"
    V.mkdir(parents=True, exist_ok=True)
    want = {
        "en": ("Where is the nearest washroom", "washroom", "en"),
        "hi": ("Mujhe papa ke liye wheelchair chahiye", "wheelchair_hi", "hi"),
        "mr": (MARATHI, "marathi", "mr"),
    }
    out = {}
    for lang, (text, name, vlang) in want.items():
        wav = V / f"user_{name}_16k.wav"
        if not wav.exists():
            voices.user_speech(text, name, vlang)
            print(f"  made {wav.name} ({voices.duration(wav)} s)")
        out[lang] = wav
    return out


class Rec:
    def __init__(self, pw, name: str, mic: Path | None):
        self.name = name
        self.dir = RAW / name
        if self.dir.exists():
            shutil.rmtree(self.dir)
        self.dir.mkdir(parents=True)
        args = ["--no-sandbox", "--enable-unsafe-swiftshader", "--use-gl=swiftshader",
                "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                "--autoplay-policy=no-user-gesture-required"]
        if mic:
            args.append(f"--use-file-for-fake-audio-capture={mic}")
        t0 = time.monotonic()
        self.ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(self.dir / "profile"), executable_path=CHROME, headless=True,
            args=args, viewport={"width": W, "height": H},
            record_video_dir=str(self.dir), record_video_size={"width": W, "height": H})
        self.pg = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        self.pg.on("pageerror", lambda e: print("   PAGEERROR", e))
        self.t0 = t0
        self.marks: list[dict] = []
        self.turns: list[dict] = []
        self.mic = mic

    def mark(self, name: str) -> float:
        t = round(time.monotonic() - self.t0, 3)
        self.marks.append({"name": name, "t": t})
        return t

    def open(self) -> None:
        self.pg.goto(URL, wait_until="load", timeout=180000)
        self.pg.wait_for_function(
            "() => document.querySelectorAll('#hud-stages li').length === 4", timeout=180000)
        self.mark("ready")
        self.pg.wait_for_timeout(1200)

    def turn_text(self, text: str, hold: float = 4.0) -> dict:
        tid = self.pg.evaluate("window.__turnId || 0")
        self.pg.fill("#q", text)
        self.mark(f"ask::{text}")
        self.pg.click("#go")
        try:
            self.pg.wait_for_function("n => (window.__turnId || 0) > n", arg=tid, timeout=60000)
        except Exception:
            # a turn that never lands is a recording defect, not something to sit through
            print(f"   !! no verdict change for {text!r}; "
                  f"status={self.pg.inner_text('#vstatus')[:80]!r} "
                  f"verdict={self.pg.inner_text('#hud-verdict')[:40]!r}")
            raise
        self.mark(f"decided::{text}")
        self.pg.wait_for_timeout(int(hold * 1000))
        self.mark(f"hold::{text}")
        d = {"text": text, "decision": self.pg.inner_text("#hud-dec"),
             "verdict": self.pg.inner_text("#hud-verdict"),
             "says": self.pg.inner_text("#says"), "stages": self.pg.inner_text("#hud-stages")}
        self.turns.append(d)
        print(f"   text  {text[:44]!r} -> {d['decision']}: {d['verdict'][:58]}")
        return d

    def turn_voice(self, talk_s: float | None = None, hold: float = 9.0,
                   vlang: str = "auto") -> dict:
        """Speak a turn and do not assume the clicks landed.

        A stop click that misses leaves the capture running, no upload is sent, and the wait for
        a response never ends -- which looked exactly like a hung server for four attempts. So the
        state is read back from the page, and a missing upload is retried rather than waited on.
        """
        if not self.mic:
            raise SystemExit("no microphone WAV for this session")
        if talk_s is None:
            # Capture PAST the end of the utterance and let the server trim the tail. Stopping
            # 0.25 s early used to be enough, but once the page got fast the stop landed inside
            # the utterance and the server rejected it as too short (422) or transcribed a
            # fragment ("Malab." for "मला पाणी हवं आहे").
            talk_s = voices.duration(self.mic) + 1.5
        try:
            self.pg.select_option("#vlang", vlang)
        except Exception:
            pass

        # startRec() awaits getUserMedia before it flips the button, so poll for the state the
        # page actually sets (the .rec class) instead of guessing a delay
        rec_on = "() => document.getElementById('mic').classList.contains('rec')"
        self.mark("mic_press")
        self.pg.click("#mic", timeout=15000)
        try:
            self.pg.wait_for_function(rec_on, timeout=20000)
        except Exception:
            self.pg.click("#mic", timeout=15000)
            self.pg.wait_for_function(rec_on, timeout=20000)

        self.pg.wait_for_timeout(400)              # first chunk of the capture must exist
        self.pg.wait_for_timeout(int(talk_s * 1000))
        self.mark("mic_stop")
        # the upload must actually leave the page; waiting on a response that was never
        # requested is indistinguishable from a server hang
        with self.pg.expect_request(lambda r: "/api/voice" in r.url, timeout=30000) as req_info:
            self.pg.click("#mic", timeout=15000)
        request = req_info.value

        deadline = time.monotonic() + 150
        resp = request.response()
        while resp is None and time.monotonic() < deadline:
            self.pg.wait_for_timeout(400)
            resp = request.response()
        if resp is None:
            raise RuntimeError("the voice request never got a response")
        v = resp.json()
        at = self.mark("audio_at")
        wav = RAW / f"robot_{self.name}.wav"
        if v.get("audio_b64"):
            wav.write_bytes(base64.b64decode(v["audio_b64"]))
        try:
            self.pg.wait_for_selector("#subline.say", timeout=30000)
        except Exception as exc:
            body = {}
            try:
                body = resp.json() if resp else {}
            except Exception:
                pass
            kinds = [b.get("kind") for b in (body.get("beats") or [])]
            tr = body.get("trace") or {}
            cls = self.pg.evaluate(
                "() => document.getElementById('subline').className")
            raise RuntimeError(
                f"no say beat after 30s (http {getattr(resp, 'status', '?')}, "
                f"beats={kinds}, decision={tr.get('decision')}, subline={cls!r})") from None
        self.pg.wait_for_timeout(400)
        self.mark("reply_rendered")
        self.pg.wait_for_timeout(int(hold * 1000))
        self.mark("hold_end")
        d = {"heard": v.get("transcript") or "",
             "decision": self.pg.inner_text("#hud-dec"),
             "verdict": self.pg.inner_text("#hud-verdict"),
             "says": v.get("reply_text") or self.pg.inner_text("#says"),
             "lang": v.get("lang"), "audio_at": at,
             "audio_s": voices.duration(wav) if wav.exists() else 0.0}
        self.turns.append(d)
        print(f"   voice heard={d['heard'][:46]!r} lang={d['lang']} -> {d['decision']}: "
              f"{d['verdict'][:52]} | {str(d['says'])[:52]!r}")
        return d

    def close(self) -> dict:
        path = self.pg.video.path() if self.pg.video else None
        self.ctx.close()
        vid = self.dir / "video.webm"
        if path:
            shutil.move(path, vid)
        out = {"session": self.name, "video": str(vid), "marks": self.marks,
               "turns": self.turns, "mic": str(self.mic) if self.mic else None}
        (self.dir / "session.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
        return out


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    print("voices:")
    wavs = ensure_voices()
    sessions = []

    with sync_playwright() as pw:
        print("\nsession s_text")
        r = Rec(pw, "s_text", None)
        r.open()
        r.pg.wait_for_timeout(1800)
        r.mark("scene_hold_end")
        r.turn_text("where is the nearest washroom", 4.5)
        r.turn_text("can you open the staff door for me", 4.0)
        r.turn_text("mujhe behoshi aa rahi hai", 4.0)
        r.turn_text("stop", 3.0)
        sessions.append(r.close())

        for name, lang in (("s_voice_en", "en"), ("s_voice_hi", "hi"), ("s_voice_mr", "mr")):
            print(f"\nsession {name}  mic={wavs[lang].name}")
            r = Rec(pw, name, wavs[lang])
            r.open()
            r.turn_voice()
            sessions.append(r.close())

    (RAW / "sessions.json").write_text(json.dumps(sessions, indent=1, ensure_ascii=False))
    print("\nrecorded:")
    for s in sessions:
        p = Path(s["video"])
        print(f"  {s['session']:12} {p.stat().st_size/1e6:5.1f} MB  {p}")
        for t in s["turns"]:
            print(f"     {t.get('decision','?'):7} {t.get('verdict','')[:64]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
