"""Cut the recorded sessions into a film and mix three voices plus licensed music.

The hard part is not the cutting, it is the schedule. Two kinds of sound must never collide:
what the machine and the person actually say (diegetic), and the narrator explaining it. So
this does a layout pass first: for every scene, find the diegetic events inside it, put the
narration after the last one, and hold the final frame if the scene needs to be longer than
the footage. Only then does anything get encoded.

Audio is assembled in numpy because the placements are known numbers, not eyeballed
offsets. Music steps out of the way whenever anyone is speaking.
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

import numpy as np

ROOT = _bootstrap.ROOT
RAW = ROOT / "video" / "raw"
VOICES = ROOT / "video" / "voices"
CARDS = ROOT / "video" / "cards"
WORK = ROOT / "video" / "work"
SR = 48000
MUSIC = Path("/home/ubuntu/.hermes/skills/brag/assets/music/"
             "happy-beats-business-moves-vol-11-by-ende-dot-app.mp3")

NARR = {
    "n1": "A kiosk robot that decides on the device, not in the cloud. And it can refuse.",
    "n2": "Four stages, each with its own clock. Every number on screen is measured.",
    "n3": "Two small models decide. A gate chooses. It answers out loud, then it moves.",
    "n4": "A staff door is refused at tier zero. No model, no delay. A person takes over.",
    "n5": "Same request in Hinglish. One cloud call settles the intent, and the reply is Hindi.",
    "n6": "Say you are fainting, and it stops, calls a person, and tells you so.",
    "n7": "Stop is not a model decision either.",
    "n8": "Eighty three percent recall, twenty of twenty parity, on four cores and no graphics card.",
}

# id, session, source in, source out, narration, card, note
SCENES = [
    ("hook",    "s_text",     0.00,  3.20, "n1", "title",          "establishing shot"),
    ("stages",  "s_text",     3.20,  8.93, "n2", "beat_stages",    "a full turn, four stages"),
    ("vin",     "s_voice_en", 1.00,  7.80, None, "beat_voice_in",  "the person asks"),
    ("vout",    "s_voice_en", 7.80, 16.50, "n3", "beat_voice_out", "it answers and drives"),
    ("refuse",  "s_text",     8.94, 13.47, "n4", "beat_refuse",    "staff door, tier zero"),
    ("hindi",   "s_voice_hi", 1.00,  7.80, None, "beat_hindi",     "the same ask, Hinglish"),
    ("hindi2",  "s_voice_hi", 7.80, 16.50, "n5", None,              "the Hindi answer"),
    ("medical", "s_text",    13.47, 18.53, "n6", "beat_medical",    "fainting, handoff"),
    ("stop",    "s_text",    18.53, 21.61, "n7", None,               "tier zero stop"),
]


def sh(args: list[str]) -> None:
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"ffmpeg failed:\n{' '.join(args[:9])}\n{r.stderr[-700:]}")


def to_wav(src: Path, dst: Path, lowpass: int | None = None) -> None:
    af = ["-af", f"lowpass=f={lowpass}"] if lowpass else []
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), *af,
        "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", str(dst)])


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        assert w.getframerate() == SR, f"{path} is {w.getframerate()} Hz"
        d = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        if w.getnchannels() == 2:
            d = d.reshape(-1, 2).mean(axis=1)
    return d.astype(np.float32) / 32768.0


def speech_rms(x: np.ndarray) -> float:
    """RMS over the loud part only: silence must not drag the level down."""
    loud = x[np.abs(x) > 0.01]
    return float(np.sqrt(np.mean(loud ** 2))) if loud.size else 0.0


# every voice lands at the same loudness; the robot speaks at the same level as the narrator,
# not eight decibels above it, which is what unbalanced raw TTS output did
TARGET_RMS = {"narr": 0.105, "person": 0.105, "robot": 0.105}


def dur_of(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def main() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    marks = json.loads((RAW / "marks.json").read_text())
    vids = {k: next((RAW / k).glob("*.webm")) for k in ("s_text", "s_voice_en", "s_voice_hi")}

    narr_files = {}
    for k, text in NARR.items():
        wav = VOICES / f"narr_{k}.wav"
        if not wav.exists():
            from voices import narrator
            narrator(text, k)
        narr_files[k] = wav
    print("narration:")
    for k, wav in narr_files.items():
        print(f"  {k}: {dur_of(wav):5.2f}s  {NARR[k]}")

    # ---- diegetic events: the person asking, and the robot answering ----
    dieg = []
    for tag, wav in (("s_voice_en", "user_washroom_16k.wav"),
                     ("s_voice_hi", "user_wheelchair_16k.wav")):
        mic = next(m["t"] for m in marks[tag]["marks"] if m["name"] == "mic_press")
        conv = VOICES / (Path(wav).stem + "_48k.wav")
        if not conv.exists():
            to_wav(VOICES / wav, conv)
        dieg.append({"session": tag, "t": mic + 0.05, "path": conv, "gain": 1.0,
                     "kind": "person", "dur": dur_of(conv)})
    for tag in ("s_voice_en", "s_voice_hi"):
        at = marks[tag].get("audio_at")
        w = VOICES / f"robot_{tag}.wav"
        if at and w.exists():
            conv = VOICES / f"robot_{tag}_48k.wav"
            if not conv.exists():
                to_wav(w, conv)
            dieg.append({"session": tag, "t": at + 0.05, "path": conv, "gain": 1.15,
                         "kind": "robot", "dur": dur_of(conv)})

    # ---- layout pass: narration lands after whatever is being said in that scene ----
    layout, t = [], 0.0
    for sid, session, a, b, nk, card, note in SCENES:
        inside = []
        for ev in dieg:
            if ev["session"] != session:
                continue
            s0, s1 = ev["t"], ev["t"] + ev["dur"]
            if s1 > a and s0 < b:                       # any overlap with this scene
                inside.append((max(s0, a), s1))
        last_voice = max([e[1] for e in inside], default=a)
        narr_src = max(a + 0.35, last_voice + 0.15) if nk else None
        nd = dur_of(narr_files[nk]) if nk else 0.0
        need = (narr_src - a) + nd + 0.30 if nk else 0.0
        dur = max(b - a, need)
        layout.append({"id": sid, "session": session, "a": a, "b": b, "card": card,
                       "note": note, "narr": nk, "start": round(t, 3),
                       "dur": round(dur, 3), "pad": round(max(0.0, dur - (b - a)), 3),
                       "narr_at": round(t + (narr_src - a), 3) if nk else None})
        t += dur
    total_footage = t

    # end card
    n8 = dur_of(narr_files["n8"])
    d_end = max(4.5, n8 + 1.8)
    layout.append({"id": "end", "session": None, "a": 0, "b": 0, "card": "end",
                   "note": "end card", "narr": "n8", "start": round(t, 3),
                   "dur": round(d_end, 3), "pad": 0.0, "narr_at": round(t + 0.6, 3)})
    total = t + d_end

    print("\nlayout:")
    for s in layout:
        p = f" +pad{s['pad']:.2f}" if s["pad"] > 0.01 else ""
        na = f" narr@{s['narr_at']:.2f}s" if s["narr_at"] else ""
        print(f"  {s['start']:6.2f}s  {s['id']:8} {s['dur']:5.2f}s{p:9} {s['note']}{na}")

    # ---- encode scenes ----
    for s in layout:
        seg = WORK / f"{s['id']}.mp4"
        if s["id"] == "end":
            sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                "-i", f"color=c=0x070706:s=1440x900:d={s['dur']}:r=30",
                "-i", str(CARDS / "end.png"),
                "-filter_complex", "[1:v]scale=iw/2:ih/2[c];[0:v][c]overlay=x=(W-w)/2:y=(H-h)/2[o]",
                "-map", "[o]", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p",
                "-preset", "veryfast", str(seg)])
            continue
        vf = "scale=1440:900:flags=lanczos,fps=30"
        if s["pad"] > 0.01:
            vf += f",tpad=stop_mode=clone:stop_duration={s['pad']:.2f}"
        if s["card"]:
            # cards are rendered at 2x for crisp type, so halve them back to logical pixels
            # before positioning: at full size they ran off the frame and the caption read
            # "CE IN" instead of "VOICE IN"
            half = "[1:v]scale=iw/2:ih/2[c]"
            if s["card"] in ("title", "end"):
                # The app stays visible from frame one, because a demo should show the thing
                # immediately, but merely dimming it left its text legible behind the title and
                # that reads as a mistake. Blurring it turns the UI into a backdrop instead of
                # competing copy, so the only readable text in the frame is the card.
                vf = vf + ",gblur=sigma=7,eq=brightness=-0.30:saturation=0.75,vignette=PI/5"
                pos = "x=(W-w)/2:y=(H-h)/2"
            elif s["id"] in ("vin", "vout", "hindi", "hindi2"):
                # during a spoken turn the reading column fills up with the heard/said
                # panel, so those beats put their card top right instead
                pos = "x=W-w-40:y=24"
            else:
                # bottom-left is the subtitle band, and covering the words of the thing being
                # demonstrated is the one thing a lower third must not do. Measured empty
                # region at 1440x900: x 832..1397, y 690..footer.
                pos = "x=W-w-40:y=H-h-46"
            sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{s['a']}", "-to", f"{s['b']}", "-i", str(vids[s["session"]]),
                "-i", str(CARDS / f"{s['card']}.png"),
                "-filter_complex",
                f"{half};[0:v]{vf}[v];[v][c]overlay={pos}:format=auto[o]",
                "-map", "[o]", "-an", "-c:v", "libx264", "-crf", "20",
                "-pix_fmt", "yuv420p", "-preset", "veryfast", str(seg)])
        else:
            sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{s['a']}", "-to", f"{s['b']}", "-i", str(vids[s["session"]]),
                "-vf", vf, "-an", "-c:v", "libx264", "-crf", "20",
                "-pix_fmt", "yuv420p", "-preset", "veryfast", str(seg)])

    listing = WORK / "concat.txt"
    listing.write_text("".join(f"file '{(WORK / (s['id'] + '.mp4')).as_posix()}'\n"
                               for s in layout))
    silent = WORK / "video_silent.mp4"
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
        "-i", str(listing), "-c", "copy", str(silent)])
    vdur = dur_of(silent)

    # ---- audio ----
    n = int((min(vdur, total) + 0.5) * SR)
    mix = np.zeros(n, dtype=np.float32)
    events = []

    def global_of(session: str, src_t: float) -> float:
        for s in layout:
            if s["session"] == session and s["a"] <= src_t < s["a"] + (s["b"] - s["a"]) + 0.001:
                return s["start"] + (src_t - s["a"])
        for s in layout:                                  # inside a held frame
            if s["session"] == session and s["a"] <= src_t < s["b"] + 0.001:
                return s["start"] + min(src_t - s["a"], s["dur"])
        raise SystemExit(f"source time {src_t} not in any scene of {session}")

    for ev in dieg:
        g = global_of(ev["session"], ev["t"])
        events.append((g, g + ev["dur"], ev["kind"], ev["path"], ev["gain"]))
    for s in layout:
        if s["narr"] and s["narr_at"] is not None:
            events.append((s["narr_at"], s["narr_at"] + dur_of(narr_files[s["narr"]]),
                           "narr", narr_files[s["narr"]], 1.0))

    events.sort()
    for i, (s0, s1, kind, path, gain) in enumerate(events):
        i0 = int(s0 * SR)
        data = read_wav(path)
        r0 = speech_rms(data)
        if r0 > 1e-4:
            data = data * (TARGET_RMS.get(kind, 0.105) / r0) * gain
        end = min(n, i0 + len(data))
        if end > i0:
            mix[i0:end] += data[: end - i0]
        print(f"  {s0:6.2f} {kind:6} {path.name:28} {s1-s0:5.2f}s")
        if i + 1 < len(events) and kind != "narr":
            nxt = events[i + 1]
            if nxt[0] < s1 - 0.02:
                raise SystemExit(f"collision: {kind} {path.name} runs to {s1:.2f}s "
                                 f"but {nxt[2]} starts {nxt[0]:.2f}s")

    # ---- music: filtered, quiet, and ducked under every voice ----
    music_wav = WORK / "music.wav"
    to_wav(MUSIC, music_wav, lowpass=2600)
    bed = read_wav(music_wav)
    bed = np.tile(bed, int(np.ceil(n / len(bed))))[:n]
    env = np.abs(mix)
    k = int(0.25 * SR)
    env = np.convolve(env, np.ones(k) / k, mode="same")
    env = np.clip(env / (env.max() + 1e-9) * 4.0, 0, 1)
    fade = np.ones(n)
    fi, fo = int(1.6 * SR), int(2.4 * SR)
    fade[:fi] = np.linspace(0, 1, fi)
    fade[-fo:] = np.linspace(1, 0, fo)
    mix = mix + bed * (0.075 * (1.0 - 0.72 * env)) * fade

    peak = float(np.max(np.abs(mix))) or 1.0
    mix = mix / peak * 0.94
    out_wav = WORK / "mix.wav"
    with wave.open(str(out_wav), "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((mix * 32767).astype(np.int16).tobytes())

    final = ROOT / "video" / "demo.mp4"
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(silent),
        "-i", str(out_wav), "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ac", "2",
        "-shortest", "-movflags", "+faststart", str(final)])
    (WORK / "timeline.json").write_text(json.dumps(
        {"total_s": round(dur_of(final), 2), "layout": layout,
         "events": [{"start": e[0], "kind": e[2], "file": e[3].name} for e in events]}, indent=1))
    print(f"\nfinal: {final}  {dur_of(final):.2f}s  {final.stat().st_size/1e6:.1f} MB")


if __name__ == "__main__":
    sys.exit(main())
