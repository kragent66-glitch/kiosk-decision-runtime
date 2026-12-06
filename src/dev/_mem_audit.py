"""Attribute memory to browser process trees.

RSS summed across processes double-counts chromium's shared pages, so PSS
(proportional set size) from smaps_rollup is the honest number. Falls back to
RSS where PSS is unreadable (owned by another user).
"""
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import os
import subprocess
from collections import defaultdict


def ps_table():
    out = subprocess.run(
        ["ps", "-eo", "pid,ppid,rss,etimes,args", "--no-headers"],
        capture_output=True, text=True, check=True).stdout
    rows = []
    for line in out.splitlines():
        parts = line.split(None, 4)
        if len(parts) < 5:
            continue
        pid, ppid, rss, etimes, args = parts
        rows.append((int(pid), int(ppid), int(rss), int(etimes), args))
    return rows


def pss_kb(pid):
    try:
        with open(f"/proc/{pid}/smaps_rollup") as fh:
            for line in fh:
                if line.startswith("Pss:"):
                    return int(line.split()[1])
    except OSError:
        pass
    return None


def main():
    rows = ps_table()
    children = defaultdict(list)
    for pid, ppid, *_ in rows:
        children[ppid].append(pid)

    info = {pid: (ppid, rss, etimes, args) for pid, ppid, rss, etimes, args in rows}
    chrome = [pid for pid, (_, _, _, args) in info.items() if "chrome" in args or "chromium" in args]

    # a browser tree root is a chrome proc whose parent is not chrome
    roots = []
    for pid in chrome:
        ppid = info[pid][0]
        if ppid not in chrome:
            roots.append(pid)

    def tree(root):
        out, stack = [], [root]
        while stack:
            p = stack.pop()
            out.append(p)
            stack.extend(children.get(p, []))
        return out

    def tree_rss(pids):
        total = 0
        for p in pids:
            v = pss_kb(p)  # PSS already accounts for sharing
            total += v if v is not None else info[p][1]
        return total

    print(f"chrome/chromium procs: {len(chrome)}   browser trees: {len(roots)}\n")

    entries = []
    for r in roots:
        pids = tree(r)
        entries.append((tree_rss(pids), r, len(pids), info[r][2], info[r][3]))
    entries.sort(reverse=True)

    print(f"{'PSS':>9} {'procs':>6} {'age':>9}  tree root")
    for kb, r, n, etimes, args in entries[:12]:
        age = f"{etimes / 86400:.0f}d" if etimes > 86400 else f"{etimes / 3600:.1f}h"
        print(f"{kb / 1024:>8.0f}M {n:>6} {age:>9}  pid {r}: {args[:60]}")

    stale = [e for e in entries if e[3] > 7 * 86400]
    fresh = [e for e in entries if e[3] <= 7 * 86400]
    print(f"\ntrees older than 7 days : {len(stale):4d}  PSS {sum(e[0] for e in stale) / 1048576:.2f} GB")
    print(f"trees 7 days or newer   : {len(fresh):4d}  PSS {sum(e[0] for e in fresh) / 1048576:.2f} GB")
    print(f"all chrome trees        : {len(entries):4d}  PSS {sum(e[0] for e in entries) / 1048576:.2f} GB")

    with open("/tmp/browser_trees.txt", "w") as fh:
        for kb, r, n, etimes, _ in entries:
            fh.write(f"{r}\t{n}\t{etimes}\t{kb}\n")
    print("\nwrote /tmp/browser_trees.txt (root pid, procs, age_s, PSS_kb)")


if __name__ == "__main__":
    main()
