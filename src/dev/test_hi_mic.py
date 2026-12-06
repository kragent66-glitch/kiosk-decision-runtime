"""Which Hindi microphone file does the system actually transcribe correctly?

Three generations of the same sentence exist on disk (different rate, sample rate and padding),
and they do not behave the same through the capture path. This posts each through the browser's
own voice route and reports the transcript, so the take that gets filmed is one where the machine
genuinely heard the request.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import sys
from pathlib import Path

import httpx

VOICES = Path("/home/ubuntu/muks-ladder/video/voices")
CANDIDATES = sorted(VOICES.glob("mic_s_voice_hi*_48k_pad.wav")) + \
             sorted(VOICES.glob("user_wheelchair_hi_16k_pad16k.wav"))


def main() -> int:
    rows = []
    for f in CANDIDATES:
        try:
            r = httpx.post("http://127.0.0.1:8099/api/voice?lang=auto",
                           content=f.read_bytes(), headers={"content-type": "audio/wav"},
                           timeout=180)
            d = r.json()
        except Exception as e:
            print(f"{f.name:44} ERROR {e}")
            continue
        says = d.get("reply_text") or ""
        row = {"file": f.name, "heard": d.get("transcript"), "lang": d.get("lang"),
               "says": says[:70]}
        rows.append(row)
        print(f"{f.name:44} heard={row['heard']!r}")
        print(f"{'':44} lang={row['lang']} says={row['says']!r}")
    (VOICES / "hi_mic_results.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    ok = [r for r in rows if any(k in (r["heard"] or "").lower()
                                 for k in ("wheel", "व्हील", "वील", "chair"))]
    print("\nusable:", [r["file"] for r in ok])
    return 0


if __name__ == "__main__":
    sys.exit(main())
