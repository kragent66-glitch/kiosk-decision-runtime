import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)
import importlib, subprocess, sys

print("python:", sys.version.split()[0])
for m in ("torch", "numpy", "transformers", "laya", "vegaml", "safetensors"):
    try:
        mod = importlib.import_module(m)
        print(f"  {m:14} OK  {getattr(mod, '__version__', '?')}")
    except Exception as e:
        print(f"  {m:14} MISSING ({type(e).__name__}: {str(e)[:60]})")

try:
    import laya
    print("\nlaya exports:", [n for n in dir(laya) if not n.startswith("_")][:25])
except Exception:
    pass

print("\n--- ollama resident models ---")
try:
    out = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=30)
    print(out.stdout.strip() or out.stderr.strip())
except Exception as e:
    print("ollama ps failed:", e)
