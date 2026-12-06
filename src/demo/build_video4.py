"""Assemble the 1080p demo film from the focus-mode sessions.

Structure, from what demo-video practice actually says works: name the problem in the first few
seconds instead of a logo, demonstrate one workflow rather than tour features, keep it under
about ninety seconds, and make it readable with the sound off by keeping every claim on screen.

The schedule is computed, not hand-tuned. Each scene asks the session marks where the person
stops talking and where the robot starts, and narration is placed after the last diegetic sound
so the two never overlap. Scenes hold their last frame when a line needs more time than the
footage has.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import hashlib
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = _bootstrap.ROOT
RAW = ROOT / "video" / "raw2"
VOICES = ROOT / "video" / "voices"
CARDS = ROOT / "video" / "cards2"
WORK = ROOT / "video" / "work2"
SR = 48000
W, H = 1920, 1080
MUSIC = Path("/home/ubuntu/.hermes/skills/brag/assets/music/"
             "happy-beats-business-moves-vol-11-by-ende-dot-app.mp3")
CUE_JSON = Path("/home/ubuntu/.hermes/skills/brag/assets/music/cues/"
                "happy-beats-business-moves-vol-11-by-ende-dot-app.music-cues.json")
SFX = Path("/home/ubuntu/.hermes/skills/brag/assets/sfx")
SFX_IMPACT = SFX / "impact" / "impactGeneric_light_000.ogg"
SFX_CLICK = SFX / "interface" / "click_003.ogg"
SFX_END = SFX / "ui" / "click2.ogg"

NARR = {
    # Kept short on purpose: the film already contains ~30 s of the machine and the person
    # talking, so a 60 s voiceover had nowhere to sit and the scheduler pushed lines past the
    # beats they describe. This is sized to the silence that actually exists.
    "n1":  "A kiosk robot has to answer in front of the passenger, not in the cloud.",
    "n2":  "So the decision runs on this machine.",
    "n3":  "You press speak, and ask.",
    "n4":  "Whisper transcribes in two hundred milliseconds. Two small models decide.",
    "n5":  "Four stages, four clocks, all measured.",
    "n6":  "Hinglish in, Hindi out.",
    "n7":  "Marathi in, Marathi out. Same pipeline.",
    "n8":  "A staff door is refused in zero milliseconds. A rule, not a model.",
    "n9":  "Say you are fainting and it calls a person instead.",
    "n10": "Stop is not a model decision either.",
    "n11": "Eighty three percent recall held out, twenty of twenty parity, a hundred and sixty "
           "milliseconds a turn, on four cores and no graphics card.",
}

# id, session, from-mark(+offset), to-mark(+offset), narration, card, punch, note
SCENES = [
    ("hook",    "s_voice_en", "hold_end", -2.6, "hold_end",       0.0, "n1", "hook", None, "the problem"),
    ("title",   "s_text",     "ready",      -1.2, "scene_hold_end", 0.0, "n2", "title", None, "title"),
    ("vin",     "s_voice_en", "ready",       0.0, "mic_stop",       0.4, "n3", "beat_voice_in", None, "the person asks"),
    ("vout",    "s_voice_en", "audio_at",   -0.2, "audio_at",       7.0, "n4", "beat_voice_out", None, "it answers and drives"),
    ("stages",  "s_voice_en", "audio_at",    7.2, "audio_at",      12.2, "n5", None, ("right", 1.75), "the clocks"),
    ("hin_in",  "s_voice_hi", "ready",       0.0, "mic_stop",       0.4, None, "beat_hinglish", None, "hinglish in"),
    ("hin_out", "s_voice_hi", "audio_at",   -0.2, "audio_at",       6.6, "n6", "gloss_hi", None, "hindi out"),
    # Marathi is filmed as a typed request: the fake-microphone capture path returns
    # Hindi-flavoured text for this sentence, so a voice take would misstate what was heard.
    ("mr_in",   "s_text_mr",  "ask::मला पाणी हवं आहे", -0.7, "decided::मला पाणी हवं आहे", 0.5, None, "beat_marathi", None, "marathi in"),
    ("mr_out",  "s_text_mr",  "decided::मला पाणी हवं आहे", -0.1, "decided::मला पाणी हवं आहे", 6.4, "n7", "AUTO_MR", None, "marathi out"),
    ("refuse",  "s_text",     "decided::can you open the staff door for me", -0.6,
                              "hold::can you open the staff door for me", 0.3, "n8", "beat_refuse", None, "tier zero refusal"),
    ("medical", "s_text",     "decided::mujhe behoshi aa rahi hai", -0.6,
                              "hold::mujhe behoshi aa rahi hai", 0.3, "n9", "beat_medical", None, "handoff"),
    ("stop",    "s_text",     "ask::stop",  -0.5, "hold::stop",     0.3, "n10", "beat_stop", None, "stop"),
]

PERSON = {"s_voice_en": "mic_s_voice_en.mp3",
          "s_voice_hi": "mic_s_voice_hi.mp3",
          "s_voice_mr": "mic_s_voice_mr.mp3"}
# the mic files carry half a second of lead-in silence, so the person becomes audible there
PERSON_LEAD = 0.52


def sh(args: list[str]) -> None:
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"ffmpeg failed:\n{' '.join(args[:8])}\n{r.stderr[-600:]}")


def to_wav(src: Path, dst: Path, lowpass: int | None = None) -> None:
    af = ["-af", f"lowpass=f={lowpass}"] if lowpass else []
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), *af,
        "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", str(dst)])


def read_wav(p: Path) -> np.ndarray:
    with wave.open(str(p)) as w:
        d = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        if w.getnchannels() == 2:
            d = d.reshape(-1, 2).mean(axis=1)
    return d.astype(np.float32) / 32768.0


def dur_of(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(p)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def speech_rms(x: np.ndarray) -> float:
    loud = x[np.abs(x) > 0.01]
    return float(np.sqrt(np.mean(loud ** 2))) if loud.size else 0.0


TARGET_RMS = 0.105


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    sessions = {s["session"]: s for s in
                json.loads((RAW / "sessions.json").read_text())}
    vids = {k: Path(v["video"]) for k, v in sessions.items()}
    marks = {k: {m["name"]: m["t"] for m in v["marks"]} for k, v in sessions.items()}
    for k, v in sessions.items():
        turns = ", ".join(f"{t.get('decision')}" for t in v["turns"])
        print(f"  {k:12} turns: {turns}")

    # The Marathi gloss card must quote what the robot actually said in the take we kept, not
    # what I hoped it would say.
    mr_says = ((sessions.get("s_text_mr", {}).get("turns") or [{}])[0].get("says") or "")
    if "फूड" in mr_says or "कोर्ट" in mr_says:
        mr_card = "gloss_food"
    elif "गेट" in mr_says:
        mr_card = "gloss_gate"
    elif "स्वच्छतागृह" in mr_says or "वॉशरूम" in mr_says:
        mr_card = "gloss_wash"
    else:
        mr_card = None
    print(f"  marathi take says: {mr_says[:70]!r} -> card {mr_card}")

    narr = {}
    for key, text in NARR.items():
        # key the filename by content: reusing "narr_n1.wav" from a previous script would
        # silently ship the old line over the new picture
        digest = hashlib.sha1(text.encode()).hexdigest()[:8]
        wav = VOICES / f"narr_{key}_{digest}.wav"
        if not wav.exists():
            from voices import narrator
            narrator(text, f"{key}_{digest}")
        narr[key] = wav
    print("\nnarration:")
    for k, w in narr.items():
        print(f"  {k:4} {dur_of(w):5.2f}s  {NARR[k][:74]}")

    # ---- diegetic events ----
    dieg = []
    # The person's audio is the exact padded file that session's microphone received, placed at
    # the moment the button was pressed: its own lead-in silence lines the speech up with the
    # transcript on screen. Substituting a different recording here would let the video claim a
    # question the system never heard.
    # only sessions the cut actually uses: the Marathi beat is typed now, and its session has no
    # microphone file to place
    for sess in [x for x in ("s_voice_en", "s_voice_hi", "s_voice_mr")
                 if any(sc[1] == x for sc in SCENES)]:
        src = Path(sessions[sess]["mic"])
        if not src.exists():
            raise SystemExit(f"session mic missing: {src}")
        conv = VOICES / (src.stem + "_48k.wav")
        if not conv.exists():
            to_wav(src, conv)
        dieg.append({"session": sess, "t": marks[sess]["mic_press"],
                     "path": conv, "kind": "person", "dur": dur_of(conv)})
        rw = RAW / f"robot_{sess}.wav"
        if rw.exists():
            rc = VOICES / f"robot_{sess}_48k.wav"
            if not rc.exists():
                to_wav(rw, rc)
            dieg.append({"session": sess, "t": marks[sess]["audio_at"] + 0.05,
                         "path": rc, "kind": "robot", "dur": dur_of(rc)})

    # ---- layout ----
    # Each beat owns its line. A voice beat cannot put narration before the person speaks, so the
    # scene is held a little longer to make room for its own sentence -- computed per scene, in
    # order, so no line can queue behind the previous one and drift off its picture.
    layout, t = [], 0.0
    for sid, sess, am, ao, bm, bo, nk, card, punch, note in SCENES:
        a = 0.0 if am == "video_start" else max(0.0, marks[sess][am] + ao)
        b = marks[sess][bm] + bo
        if b <= a:
            raise SystemExit(f"scene {sid}: empty window {a:.2f}..{b:.2f}")
        if card == "AUTO_MR":
            card = mr_card
        ins = [(max(e["t"], a), e["t"] + e["dur"]) for e in dieg
               if e["session"] == sess and e["t"] + e["dur"] > a and e["t"] < b]
        anchor_rel = max([0.30] + [e1 - a + 0.15 for _e0, e1 in ins]) if nk else None
        nd = dur_of(narr[nk]) if nk else 0.0
        dur = max(b - a, (anchor_rel + nd + 0.25) if nk else 0.0, 2.4)
        layout.append({"id": sid, "session": sess, "a": round(a, 3), "b": round(b, 3),
                       "start": round(t, 3), "dur": round(dur, 3),
                       "pad": round(max(0.0, dur - (b - a)), 3), "card": card,
                       "punch": punch, "narr": nk, "note": note,
                       "narr_at": round(t + anchor_rel, 3) if nk else None})
        t = round(t + dur, 3)
    video_end = t

    # snap cuts to the music's beat grid, using the hold frames as slack
    beats = [b["time"] for b in json.loads(CUE_JSON.read_text())["beats"]]
    moved, t = 0, 0.0
    for i, s in enumerate(layout):
        s["start"] = round(t, 3)
        if i:
            target = min(beats, key=lambda c: abs(c - s["start"]))
            d = round(target - s["start"], 3)
            prev = layout[i - 1]
            if -0.30 <= d <= 0.45 and prev["dur"] + d >= 2.0:
                prev["dur"] = round(prev["dur"] + d, 3)
                prev["pad"] = round(max(0.0, prev["pad"] + d), 3)
                s["start"] = round(s["start"] + d, 3)
                if s.get("narr_at"):
                    s["narr_at"] = round(s["narr_at"] + d, 3)
                moved += 1
        t = round(s["start"] + s["dur"], 3)
    video_end = t

    end_at = round(video_end, 3)
    d_end = round(max(4.5, dur_of(narr["n11"]) + 1.4), 3)
    layout.append({"id": "end", "session": None, "a": 0, "b": 0, "start": end_at,
                   "dur": d_end, "pad": 0.0, "card": "end", "punch": None, "narr": None,
                   "note": "end card", "narr_at": round(end_at + 0.5, 3)})
    total = round(end_at + d_end, 3)

    placed = [{"scene": s["id"], "start": s["narr_at"], "dur": round(dur_of(narr[s["narr"]]), 3),
               "path": narr[s["narr"]]}
              for s in layout if s["narr"] and s["narr_at"] is not None]

    print(f"  cuts snapped to the beat grid: {moved}/{len(layout) - 2}")
    print("\nlayout:")
    for s in layout:
        pad = f" +pad{s['pad']:.2f}" if s["pad"] > 0.01 else ""
        pn = f" punch{s['punch']}" if s["punch"] else ""
        print(f"  {s['start']:6.2f}s {s['id']:9} {s['dur']:5.2f}s{pad:9}{pn:18} {s['note']}")
    print("\nlayout vs narration:")
    ends = {s["id"]: s["start"] + s["dur"] for s in layout}
    starts = {s["id"]: s["start"] for s in layout}
    late = []
    for x in placed:
        off = round(x["start"] - starts[x["scene"]], 2)
        # starting late is expected when the beat has someone speaking first; running past the
        # end of its own scene is what would desynchronise the film
        if x["start"] + x["dur"] > ends[x["scene"]] + 0.8:
            late.append((x["scene"], round(x["start"] + x["dur"] - ends[x["scene"]], 2)))
        print(f"  {x['start']:6.2f}s {x['dur']:5.2f}s  {x['scene']:9} +{off:4.2f}s "
              f"{x['path'].name}")
    if late:
        print(f"  WARNING late: {late}")

    # ---- encode ----
    for s in layout:
        seg = WORK / f"{s['id']}.mp4"
        if s["id"] == "end":
            sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                "-i", f"color=c=0x070706:s={W}x{H}:d={s['dur']}:r=30",
                "-i", str(CARDS / "end.png"),
                "-filter_complex", "[1:v]scale=iw/2:ih/2[c];[0:v][c]overlay=x=(W-w)/2:y=(H-h)/2[o]",
                "-map", "[o]", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p",
                "-preset", "veryfast", str(seg)])
            continue

        vf = f"scale={W}:{H}:flags=lanczos,fps=30"
        if s["punch"]:
            side, zmax = s["punch"]
            xexpr = {"right": "iw-iw/zoom", "left": "0",
                     "center": "(iw-iw/zoom)/2"}[side]
            # a slow push so the eye goes where the narration is pointing
            vf += (f",zoompan=z='min(1+0.0032*on,{zmax})':x='{xexpr}':y='0'"
                   f":d=1:s={W}x{H}:fps=30")
        if s["pad"] > 0.01:
            vf += f",tpad=stop_mode=clone:stop_duration={s['pad']:.2f}"
        if s["card"] == "title":
            vf += ",gblur=sigma=8,eq=brightness=-0.32:saturation=0.72,vignette=PI/5"

        args = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{s['a']}", "-to", f"{s['b']}", "-i", str(vids[s["session"]])]
        if s["card"]:
            # beat cards are full-width bands with their own scrim; the bookends are centred panels
            band = s["card"] not in ("title", "hook", "end")
            asset = CARDS / (f"band_{s['card']}.png" if band else f"{s['card']}.png")
            if not asset.exists():
                raise SystemExit(f"missing card asset {asset}; run make_cards2.py")
            args += ["-loop", "1", "-t", f"{s['dur']:.3f}", "-i", str(asset)]
            pos = "x=0:y=0" if band else "x=(W-w)/2:y=(H-h)/2"
            fo = max(0.2, s["dur"] - 0.55)
            args += ["-filter_complex",
                     f"[1:v]scale=iw/2:ih/2,format=rgba,"
                     f"fade=t=in:st=0:d=0.45:alpha=1,"
                     f"fade=t=out:st={fo:.2f}:d=0.45:alpha=1[c];"
                     f"[0:v]{vf}[v];[v][c]overlay={pos}:format=auto[o]",
                     "-map", "[o]"]
        else:
            args += ["-vf", vf]
        args += ["-an", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p",
                 "-preset", "veryfast", str(seg)]
        sh(args)

    listing = WORK / "concat.txt"
    listing.write_text("".join(f"file '{(WORK / (s['id'] + '.mp4')).as_posix()}'\n" for s in layout))
    silent = WORK / "video_silent.mp4"
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
        "-i", str(listing), "-c", "copy", str(silent)])
    vdur = dur_of(silent)

    # ---- diegetic events in film time ----
    def global_of(sess: str, src_t: float) -> float:
        for s in layout:
            if s["session"] == sess and s["a"] - 0.001 <= src_t < s["b"] + 0.001:
                return s["start"] + (src_t - s["a"])
        raise SystemExit(f"source time {src_t} is in no scene of {sess}")

    said = sorted(
        [{"start": round(global_of(e["session"], e["t"]), 3),
          "end": round(global_of(e["session"], e["t"]) + e["dur"], 3),
          "kind": e["kind"], "path": e["path"]} for e in dieg],
        key=lambda e: e["start"])

    # ---- audio ----
    n = int((min(vdur, total) + 0.5) * SR)
    mix = np.zeros(n, dtype=np.float32)
    events = [(e["start"], e["end"], e["kind"], e["path"]) for e in said]
    events += [(x["start"], x["start"] + x["dur"], "narr", x["path"]) for x in placed]
    events.sort()

    for i, (s0, s1, kind, path) in enumerate(events):
        i0 = int(s0 * SR)
        data = read_wav(path)
        r0 = speech_rms(data)
        if r0 > 1e-4:
            data = data * (TARGET_RMS / r0)
        end = min(n, i0 + len(data))
        if end > i0:
            mix[i0:end] += data[: end - i0]
        print(f"  {s0:6.2f} {kind:6} {path.name:32} {s1-s0:5.2f}s")

    def add_sfx(target: np.ndarray, at: float, path: Path, peak: float) -> None:
        wav = WORK / (path.stem + "_48k.wav")
        if not wav.exists():
            to_wav(path, wav)
        d = read_wav(wav)
        top = float(np.max(np.abs(d))) or 1.0
        d = d * (peak / top)
        i0 = int(at * SR)
        end = min(len(target), i0 + len(d))
        if end > i0:
            target[i0:end] += d[: end - i0]

    plan = [(0.35, SFX_IMPACT, 0.28)]
    for s in layout:
        if s["id"] in ("vout", "hin_out", "mr_out", "refuse", "medical", "stop"):
            plan.append((s["start"] + 0.12, SFX_CLICK, 0.15))
        elif s["id"] == "end":
            plan.append((s["start"] + 0.25, SFX_END, 0.20))
    for at, path, peak in plan:
        add_sfx(mix, at, path, peak)
    print(f"  sfx placed: {len(plan)}")

    music_wav = WORK / "music.wav"
    to_wav(MUSIC, music_wav, lowpass=2600)
    bed = read_wav(music_wav)
    bedskip = int(1.6022 * SR)          # first strong cue: the film opens on a downbeat
    bed = bed[bedskip:] if len(bed) > bedskip + SR else bed
    bed = np.tile(bed, int(np.ceil(n / len(bed))))[:n]
    env = np.convolve(np.abs(mix), np.ones(int(0.25 * SR)) / (0.25 * SR), mode="same")
    env = np.clip(env / (env.max() + 1e-9) * 4.0, 0, 1)
    fade = np.ones(n)
    fi, fo = int(1.8 * SR), int(2.6 * SR)
    fade[:fi] = np.linspace(0, 1, fi)
    fade[-fo:] = np.linspace(1, 0, fo)
    mix = mix + bed * (0.075 * (1.0 - 0.72 * env)) * fade
    mix = mix / (float(np.max(np.abs(mix))) or 1.0) * 0.94

    out_wav = WORK / "mix.wav"
    with wave.open(str(out_wav), "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((mix * 32767).astype(np.int16).tobytes())

    final = ROOT / "video" / "demo_1080.mp4"
    sh(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(silent),
        "-i", str(out_wav), "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ac", "2",
        "-shortest", "-movflags", "+faststart", str(final)])
    (WORK / "timeline.json").write_text(json.dumps(
        {"total_s": round(dur_of(final), 2), "layout": layout}, indent=1, ensure_ascii=False))
    print(f"\nfinal: {final}  {dur_of(final):.2f}s  {final.stat().st_size/1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
