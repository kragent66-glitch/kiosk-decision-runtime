"""Static checks for the demo page: JS syntax, asset references, HTML sanity.

There is no browser on this box, so this is the closest thing to "does the page
actually work" that can be automated: parse both script blocks with node, confirm
every referenced asset exists, and confirm the ids the JS touches are in the HTML.
"""
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import re
import subprocess
import sys
from pathlib import Path

WEB = Path(__file__).parent / "web"
html_path = Path(sys.argv[1]) if len(sys.argv) > 1 else WEB / "index.html"
html = html_path.read_text()

scripts = re.findall(r"<script(?: type=\"module\")?>(.*?)</script>", html, re.S)
print(f"script blocks: {len(scripts)}")
ok = True
for i, src in enumerate(scripts):
    kind = "module" if "import " in src.split("\n")[0] or "import {" in src else "script"
    tmp = Path(f"/tmp/_check_{i}.{'mjs' if kind=='module' else 'js'}")
    tmp.write_text(src)
    r = subprocess.run(["node", "--check", str(tmp)], capture_output=True, text=True)
    status = "OK" if r.returncode == 0 else "FAIL"
    print(f"  block {i} ({kind}, {len(src)} chars): {status}")
    if r.returncode:
        ok = False
        print("   ", (r.stderr or "").strip().splitlines()[:4])

print("\nasset references:")
for ref in sorted(set(re.findall(r'(?:src|href)="([^"]+)"', html))):
    if ref.startswith(("data:", "http://", "https://", "#", "mailto:")):
        print(f"  {ref[:34]:34} inline/remote (skipped)")
        continue
    p = (WEB / ref.lstrip("./")).resolve()
    exists = p.exists()
    print(f"  {ref:34} {'exists' if exists else 'MISSING'}")
    ok = ok and exists
for ref in sorted(set(re.findall(r'import .*? from "(\.[^"]+)"', html))):
    p = (WEB / ref.lstrip("./")).resolve()
    print(f"  {ref:34} {'exists' if p.exists() else 'MISSING'} (module import)")
    ok = ok and p.exists

# --- scope sanity: a single-letter variable used inside a function it is not declared in
# This check exists because render(t) referenced v.reply_text (a name from the voice
# handler). It parsed fine, node --check passed, and it threw a ReferenceError at runtime
# on every escalated turn -- invisible until a user hit it. Catching it statically is the
# only option on a box with no browser.
def _block(src: str, start: int) -> str:
    """Body of the brace block starting at the first { after start."""
    i = src.index("{", start)
    depth = 0
    for j in range(i, len(src)):
        if src[j] == "{":
            depth += 1
        elif src[j] == "}":
            depth -= 1
            if depth == 0:
                return src[i:j + 1]
    return src[i:]


scope_errors = []
for src in scripts:
    for m in re.finditer(r"function\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)\s*\{", src):
        name, params = m.group(1), m.group(2)
        body = _block(src, m.start())
        declared = {p.strip().split("=")[0].strip() for p in params.split(",") if p.strip()}
        # const/let/var lists: "const m = ..., t = ..." declares both m and t
        for decl in re.findall(r"\b(?:const|let|var)\s+([^;\n]+)", body):
            for part in decl.split(","):
                head = part.split("=")[0].strip()
                if re.fullmatch(r"[A-Za-z_$][\w$]*", head):
                    declared.add(head)
        declared |= set(re.findall(r"\bcatch\s*\(\s*([A-Za-z_$][\w$]*)", body))
        # arrow params: (a, b) => ... , x => ... , .map(t => ...)
        for grp in re.findall(r"\(([^()]*)\)\s*=>", body):
            declared |= {q.strip().split("=")[0].strip() for q in grp.split(",") if q.strip()}
        declared |= set(re.findall(r"(?<![.\w$])([A-Za-z_$][\w$]*)\s*=>", body))
        declared |= set(re.findall(r"\.(?:map|filter|forEach|find|some|every)\(\s*([A-Za-z_$][\w$]*)\s*=>", body))
        # destructuring: const { a, b } = ...
        for grp in re.findall(r"\{([^{}]*)\}\s*=", body):
            declared |= {q.strip().split(":")[-1].strip() for q in grp.split(",") if q.strip()}
        for use in set(re.findall(r"(?<![.\w$])([a-z])\s*\.", body)):
            if use not in declared and use not in ("e", "i", "j", "k", "s"):
                line = src[:m.start()].count("\n") + 1
                scope_errors.append(f"{name}() uses '{use}.' but never declares it (near line {line})")
if scope_errors:
    ok = False
    print("\nscope check:")
    for e in sorted(set(scope_errors)):
        print("  FAIL", e)
else:
    print("\nscope check: no undeclared single-letter variables inside functions")

# ids the JS queries must exist in the markup
ids_in_html = set(re.findall(r'id="([^"]+)"', html))
queried = set(re.findall(r'\$\("#([a-zA-Z0-9_-]+)"\)', html))
missing = queried - ids_in_html
print(f"\nids queried by JS: {len(queried)} | missing from markup: {sorted(missing) or 'none'}")
ok = ok and not missing

print(f"\nthree.js size: {(WEB/'vendor'/'three.module.js').stat().st_size/1024:.0f} KB")
print(f"robot.js size: {(WEB/'robot.js').stat().st_size/1024:.1f} KB")
print("\nRESULT:", "all static checks passed" if ok else "PROBLEMS FOUND")
sys.exit(0 if ok else 1)
