"""Re-record one voice session with a different utterance, then patch it into sessions.json.

Marathi needed a second take: the first line ("मला जेवणाची जागा सांगा") is heard by Whisper as
"जेमनाची", which is not a word the food guard knows, so the turn ended in a refusal. asked the
live endpoint which Marathi lines actually resolve; "मला पाणी हवं आहे" comes back as a Marathi
answer that drives to the food court, so that is the one that gets shot.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import shutil
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from record_focus import RAW, Rec

VOICES = Path("/home/ubuntu/muks-ladder/video/voices")
SRC = VOICES / "mrtest" / "water_16k.wav"
TARGET = VOICES / "user_marathi_16k.wav"


def main() -> int:
    if not SRC.exists():
        raise SystemExit(f"missing {SRC}; run test_marathi.py first")
    shutil.copyfile(SRC, TARGET)
    print(f"mic: {TARGET.name} ({TARGET.stat().st_size/1024:.0f} KB)")

    with sync_playwright() as pw:
        r = Rec(pw, "s_voice_mr", TARGET)
        r.open()
        r.turn_voice()
        out = r.close()

    path = RAW / "sessions.json"
    sessions = json.loads(path.read_text()) if path.exists() else []
    sessions = [s for s in sessions if s["session"] != out["session"]] + [out]
    sessions.sort(key=lambda s: s["session"])
    path.write_text(json.dumps(sessions, indent=1, ensure_ascii=False))

    t = out["turns"][0] if out["turns"] else {}
    print(f"\nheard={t.get('heard')!r} lang={t.get('lang')} "
          f"decision={t.get('decision')} verdict={t.get('verdict')!r}")
    print(f"says={t.get('says')!r}")
    print(f"video={Path(out['video']).stat().st_size/1e6:.1f} MB")
    return 0 if t.get("decision") == "ACT" else 1


if __name__ == "__main__":
    sys.exit(main())
