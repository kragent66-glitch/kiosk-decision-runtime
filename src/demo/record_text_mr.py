"""Film the Marathi beat as a typed request.

The Marathi voice take cannot be shot reliably on this box: through Chromium's fake capture the
sentence "मला पाणी हवं आहे" comes back as Hindi-flavoured text ("मला पाणी होना है"), so the language
detector answers in Hindi. Over HTTP the same WAV is heard correctly, so this is the capture path,
not the pipeline -- and shipping a take that misstates what the machine heard would be worse than
showing Marathi through the keyboard, which is a real supported input.

Records a session named s_text_mr: the Marathi request typed, answered in Marathi.
"""
from __future__ import annotations
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from record_focus import RAW, Rec

QUESTION = "मला पाणी हवं आहे"          # "I need water" -- resolves to the food court


def main() -> int:
    with sync_playwright() as pw:
        r = Rec(pw, "s_text_mr", None)
        r.open()
        # the page's own language selector, set to Marathi: with "auto" the typed episode came
        # back answered in English, and the point of this beat is Marathi in, Marathi out
        r.pg.select_option("#vlang", "mr")
        r.turn_text(QUESTION, hold=9.0)
        out = r.close()

    path = RAW / "sessions.json"
    sessions = json.loads(path.read_text()) if path.exists() else []
    sessions = [s for s in sessions if s["session"] != out["session"]] + [out]
    sessions.sort(key=lambda s: s["session"])
    path.write_text(json.dumps(sessions, indent=1, ensure_ascii=False))

    t = out["turns"][0] if out["turns"] else {}
    print(f"\nasked={QUESTION!r}")
    print(f"heard={t.get('heard')!r} lang={t.get('lang')} decision={t.get('decision')}")
    print(f"verdict={t.get('verdict')!r}")
    print(f"says={t.get('says')!r}")
    print(f"video={Path(out['video']).stat().st_size / 1e6:.1f} MB")
    ok = (t.get("decision") == "ACT"
          and any(k in (t.get("says") or "") for k in ("आहे", "तुम्हाला", "घेऊन", "पुढे")))
    print("marathi reply:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
