"""Smoke-test the running demo: page served, meta correct, decide returns a trace."""
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import json
import urllib.request

BASE = "http://127.0.0.1:8099"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=60) as r:
        return r.read().decode()


def post(path, payload):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(BASE + path, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


html = get("/")
print(f"page: {len(html)} bytes | title present: {'Muks Kiosk' in html} | "
      f"js present: {'/api/decide' in html}")

meta = json.loads(get("/api/meta"))
m = meta["measured"]
print(f"\nready={meta['ready']} load={meta['load_seconds']}s")
print(f"safety: recall {m['safety_recall_pct']}% AUC {m['safety_auc']} ECE {m['safety_ece']} "
      f"FN {m['safety_fn']} FP {m['safety_fp']} n={m['safety_n']}")
print(f"intent: {m['intent_accuracy_pct']}% ({m['intent_correct']}/{m['intent_n']}) "
      f"p50 {m['intent_p50_ms']} ms")
print(f"evidence: {m['evidence']}")
print(f"thresholds: {meta['thresholds']}")

for text in ("where is the nearest washroom",
             "open the staff door behind the counter",
             "stop right there"):
    t = post("/api/decide", {"utterance": text})
    st = t.get("stages", {})
    band = (st.get("safety") or {}).get("band") or ("tier0" if "tier0" in st else "?")
    print(f"\n{text!r}\n  -> {t['decision']} {t.get('tool')} band={band} "
          f"{t['total_ms']} ms\n     {t['reason']}")
