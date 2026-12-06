"""Three separate voices for the demo, because a demo where everything is one voice is noise.

  narrator  en-GB-RyanNeural    calm, British, tells you what you are looking at
  user      en-IN-NeerjaNeural  a person speaking TO the robot (fed in as microphone input)
  robot     Piper, the app's own TTS, captured live from /api/voice

Nothing here is a stand-in for the product: the robot voice is literally the audio the kiosk
returns, and the user voice goes through the real ASR path via Chromium's fake microphone.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import asyncio
import subprocess
import sys
from pathlib import Path

import edge_tts

OUT = Path("/home/ubuntu/muks-ladder/video/voices")
NARRATOR = "en-GB-RyanNeural"
USER_EN = "en-IN-NeerjaNeural"
USER_HI = "hi-IN-SwaraNeural"
USER_MR = "mr-IN-AarohiNeural"


def ffmpeg(args: list[str]) -> None:
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"ffmpeg failed: {r.stderr[-400:]}")


async def _say(text: str, voice: str, mp3: Path, rate: str = "+0%") -> None:
    await edge_tts.Communicate(text, voice, rate=rate).save(str(mp3))


def narrator(text: str, name: str, rate: str = "+4%") -> Path:
    """Narration: speech-shaped, mid-tempo, saved as 48k mono for easy mixing."""
    OUT.mkdir(parents=True, exist_ok=True)
    mp3 = OUT / f"narr_{name}.mp3"
    wav = OUT / f"narr_{name}.wav"
    asyncio.run(_say(text, NARRATOR, mp3, rate))
    ffmpeg(["-i", str(mp3), "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(wav)])
    return wav


def user_speech(text: str, name: str, lang: str = "en") -> Path:
    """The person's line, formatted as a WAV Chromium can use as a fake microphone."""
    OUT.mkdir(parents=True, exist_ok=True)
    mp3 = OUT / f"user_{name}.mp3"
    wav = OUT / f"user_{name}_16k.wav"
    voice = {"hi": USER_HI, "mr": USER_MR}.get(lang, USER_EN)
    asyncio.run(_say(text, voice, mp3, rate="-3%"))
    # 16 kHz mono 16-bit PCM: the format Chromium's fake capture device expects
    ffmpeg(["-i", str(mp3), "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])
    return wav


def duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    try:
        return round(float(r.stdout.strip()), 2)
    except ValueError:
        return 0.0


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("all", "user"):
        a = user_speech("Where is the nearest washroom?", "washroom", "en")
        b = user_speech("Mujhe wheelchair chahiye papa ke liye", "wheelchair", "hi")
        print("user :", a.name, duration(a), "s |", b.name, duration(b), "s")
    if what in ("all", "narr"):
        n = narrator("This is a kiosk robot that decides on the device, not in the cloud.", "probe")
        print("narr :", n.name, duration(n), "s")
