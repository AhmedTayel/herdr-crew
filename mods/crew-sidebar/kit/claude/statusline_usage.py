#!/usr/bin/env python3
"""Claude Code status line hook for the crew sidebar's usage meter (macOS, Linux, Windows).

Saves Claude's plan usage (rate_limits: 5-hour and weekly) from the status line input to
~/.claude/usage/usage.json: at most every 5 minutes unless it changed. Then it runs your own status line, if
you had one, with the same input. Your old command is kept in ~/.claude/usage/statusline-next.json
({"command": "..."}). install.py --statusline sets this up."""
import json, os, pathlib, subprocess, sys, time

DIR = pathlib.Path.home() / ".claude" / "usage"
raw = sys.stdin.buffer.read()
try:
    rl = json.loads(raw.decode("utf-8")).get("rate_limits")
except Exception:
    rl = None
if rl:
    p = DIR / "usage.json"
    try:
        old = json.loads(p.read_text(encoding="utf-8"))
        fresh = old.get("rate_limits") == rl and time.time() - old.get("at", 0) < 300
    except Exception:
        fresh = False
    if not fresh:
        try:
            DIR.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(f".usage.{os.getpid()}.tmp")
            tmp.write_text(json.dumps({"rate_limits": rl, "at": int(time.time())}), encoding="utf-8")
            os.replace(tmp, p)
        except OSError:
            pass
try:
    cmd = json.loads((DIR / "statusline-next.json").read_text(encoding="utf-8")).get("command")
except Exception:
    cmd = None
if cmd:
    r = subprocess.run(cmd, shell=True, input=raw, stdout=subprocess.PIPE)
    sys.stdout.buffer.write(r.stdout)
