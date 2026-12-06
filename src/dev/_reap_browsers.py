"""Reap browser process trees older than 7 days.

Keeps any tree whose root is 7 days old or younger (that's the live session).
SIGTERM the roots first so chromium can tear its own children down, then
SIGKILL whatever survives in those trees.
"""
import sys as _sys, pathlib as _p
_sys.path.insert(0, str(_p.Path(__file__).resolve().parents[1]))
import _bootstrap  # noqa: F401,E402  (repo root + src subpackages on sys.path)

import os
import signal
import subprocess
import time
from collections import defaultdict

TREES = "/tmp/browser_trees.txt"
MAX_AGE_S = 7 * 86400


def ps_table():
    out = subprocess.run(
        ["ps", "-eo", "pid,ppid,args", "--no-headers"],
        capture_output=True, text=True, check=True).stdout
    rows = []
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3:
            continue
        rows.append((int(parts[0]), int(parts[1]), parts[2]))
    return rows


def main():
    roots = []
    with open(TREES) as fh:
        for line in fh:
            root, nprocs, age_s, pss_kb = line.split("\t")
            if int(age_s) > MAX_AGE_S:
                roots.append((int(root), int(nprocs), int(age_s), int(pss_kb)))
    print(f"stale trees to reap: {len(roots)}  "
          f"(expected PSS {sum(r[3] for r in roots) / 1048576:.2f} GB)")

    # walk the CURRENT process table so we catch children born after the audit
    rows = ps_table()
    children = defaultdict(list)
    alive = set()
    for pid, ppid, args in rows:
        children[ppid].append(pid)
        alive.add(pid)

    targets = set()
    for root, *_ in roots:
        stack = [root]
        while stack:
            p = stack.pop()
            if p in alive:
                targets.add(p)
                stack.extend(children.get(p, []))
    print(f"processes in those trees: {len(targets)}")

    root_pids = [r[0] for r in roots if r[0] in alive]
    killed_term = 0
    for pid in root_pids:
        try:
            os.kill(pid, signal.SIGTERM)
            killed_term += 1
        except OSError:
            pass
    print(f"SIGTERM sent to {killed_term} roots; waiting 8s for teardown")
    time.sleep(8)

    rows = ps_table()
    alive_after = {pid for pid, _, _ in rows}
    survivors = sorted(t for t in targets if t in alive_after)
    print(f"survivors after SIGTERM: {len(survivors)}")
    killed_kill = 0
    for pid in survivors:
        try:
            os.kill(pid, signal.SIGKILL)
            killed_kill += 1
        except OSError:
            pass
    print(f"SIGKILL sent to {killed_kill} survivors")
    if killed_kill:
        time.sleep(3)

    rows = ps_table()
    still = sum(1 for pid, _, args in rows
                if ("chrome" in args or "chromium" in args) and pid in targets)
    chrome_now = sum(1 for _, _, args in rows if "chrome" in args or "chromium" in args)
    print(f"stale procs remaining: {still}")
    print(f"chrome/chromium procs still running: {chrome_now}")


if __name__ == "__main__":
    main()
