import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)
import inspect

import laya

print("=== module-level callables with signatures ===")
for n in dir(laya):
    if n.startswith("_"):
        continue
    o = getattr(laya, n)
    if inspect.isfunction(o) or inspect.isclass(o):
        try:
            sig = str(inspect.signature(o))[:160]
        except (ValueError, TypeError):
            sig = "(?)"
        print(f"  {n}{sig}")

print("\n=== QTYPES / QTYPE_NAMES ===")
print(" ", getattr(laya, "QTYPES", None))
print(" ", getattr(laya, "QTYPE_NAMES", None))

print("\n=== GATE_STATES ===")
print(" ", getattr(laya, "GATE_STATES", None))

print("\n=== DEFAULT_MODELS / PINNED_REVISIONS ===")
print(" ", str(getattr(laya, "DEFAULT_MODELS", None))[:400])
print(" ", str(getattr(laya, "PINNED_REVISIONS", None))[:200])

for cls_name in ("Agent", "LayaDecision", "DecisionResult", "LayaGuardrail"):
    cls = getattr(laya, cls_name, None)
    if cls is None:
        continue
    print(f"\n=== {cls_name} public methods ===")
    for n in dir(cls):
        if n.startswith("_"):
            continue
        o = getattr(cls, n)
        if callable(o):
            try:
                print(f"  .{n}{str(inspect.signature(o))[:150]}")
            except (ValueError, TypeError):
                print(f"  .{n}(?)")
    doc = (cls.__doc__ or "").strip()
    if doc:
        print("  docstring:", doc[:300].replace("\n", " "))
