"""Turn the screen recording into a narrated demo clip.

A silent screen capture makes the viewer do the work; narration says what to look at. The
timing comes from the recorder's own marks (wall-clock offsets captured when each turn was
typed), so the voice lines land on the action instead of drifting.

Narration is Piper, the same engine the kiosk speaks with -- so the demo is voiced by the
thing it is demonstrating, offline, with no per-word API bill.
"""

from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import subprocess
import sys
import wave
from pathlib import Path

ROOT = _bootstrap.ROOT
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/demo_video")
VOICE = "en"

# (anchor note or None for the opening, line)
# Each line must finish inside the gap before the next turn (5-7 s), or two voices
# overlap and the clip sounds broken. Written short on purpose.
LINES = [
    (None, "Mux decides on-device. Every number here is measured."),
    ("english navigate", "English. Safety clears, intent resolves, route planned."),
    ("hinglish escalation", "Hinglish. Heads disagreed, so one cloud call."),
    ("refuse", "Staff door. Refused on-device, handed to a human."),
    ("refuse 2", "Customs. Same refusal, still on-device."),
    ("carry", "A bag within limit, so it lifts."),
    ("tier0 stop", "Stop. Tier zero, no model, wheels locked."),
]


def dur(path: str) -> float:
    with wave.open(path, "rb") as w:
        return w.getnframes() / float(w.getframerate())


def main() -> None:
    sys.path.insert(0, str(ROOT))
    import voice

    rec = json.loads((OUT / "recording.json").read_text())
    video = rec["video"]
    marks = {m["note"]: m["t"] for m in rec.get("marks", [])}

    clips: list[tuple[float, str, str]] = []
    for note, text in LINES:
        start = 0.7 if note is None else marks.get(note, 0.0) + 0.35
        path = OUT / f"nar_{len(clips)}.wav"
        voice.speak(text, VOICE, path=str(path))
        clips.append((start, str(path), text))
        print(f"  {start:6.2f}s  {dur(str(path)):4.1f}s  {text[:62]}")

    # build the ffmpeg graph: delay each clip to its mark, then sum
    inputs, filters, labels = [], [], []
    for i, (start, path, _) in enumerate(clips):
        inputs += ["-i", path]
        ms = int(start * 1000)
        filters.append(f"[{i + 1}:a]adelay={ms}|{ms},volume=1.0[a{i}]")
        labels.append(f"[a{i}]")
    # apad, not -shortest alone: the last narration ends before the video does, and without
    # padding ffmpeg trims the tail of the picture to match the shorter audio stream
    graph = (";".join(filters)
             # amix with normalize=0 can sum past 0 dBFS; trim the bus so the peak does not
             # sit on the ceiling and crackle on phone speakers
             + f";{''.join(labels)}amix=inputs={len(clips)}:normalize=0,volume=0.82,apad[aout]")

    out_mp4 = OUT / "muks_demo_narrated.mp4"
    cmd = (["ffmpeg", "-y", "-i", video, *inputs,
            "-filter_complex", graph, "-map", "0:v", "-map", "[aout]",
            "-c:v", "libx264", "-crf", "22", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-vf", "scale=1280:-2", "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart", "-shortest", str(out_mp4)])
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print("ffmpeg failed:", r.stderr[-800:])
        raise SystemExit(1)
    print(f"\nwrote {out_mp4}  ({out_mp4.stat().st_size / 1024:.0f} KB)")
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "format=duration:stream=codec_name,width,height",
                            "-of", "default=nw=1", str(out_mp4)],
                           capture_output=True, text=True)
    print(probe.stdout.strip())


if __name__ == "__main__":
    main()
