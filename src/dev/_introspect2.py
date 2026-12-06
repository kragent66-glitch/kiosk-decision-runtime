import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)
import inspect
import json

import laya

print("=== decide signature ===")
print(" ", str(inspect.signature(laya.Agent.decide)))
print("\n=== decide_batch signature ===")
print(" ", str(inspect.signature(laya.Agent.decide_batch)))
print("\n=== load signature ===")
print(" ", str(inspect.signature(laya.load)))
print("\n=== load docstring ===")
print(" ", (laya.load.__doc__ or "").strip()[:600].replace("\n", " "))

for fn in ("triage_questions", "router_questions", "guard_questions", "moderation_questions"):
    f = getattr(laya, fn, None)
    if f is None:
        continue
    try:
        print(f"\n=== {fn}() ===")
        print(json.dumps(f(), indent=2)[:900])
    except Exception as e:
        print(f"  {fn} failed: {e}")

g = getattr(laya, "LayaGuardrail", None)
if g:
    print("\n=== LayaGuardrail signature ===")
    print(" ", str(inspect.signature(g)))
    print(" doc:", (g.__doc__ or "").strip()[:400].replace("\n", " "))
