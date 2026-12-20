#!/usr/bin/env python3
"""Claude Code PreToolUse hook: inside herdr, block Claude's built-in subagents (Agent/Task tool), so every
helper agent is a herdr terminal that nests under the tab that started it. Outside herdr it allows everything.
install.py --hooks registers it.

Overrides, narrowest first:
  - One call: start the Agent tool's `description` with  [override: <reason>]  (a reason is required).
    Allowed and logged to ~/orchestrator/inbox/guard.log with the tab and the reason.
  - One tab:  CREW_ALLOW_SUBAGENTS=1 in that tab's environment.
  - Everywhere: "allow_subagents": true in ~/orchestrator/config.json."""
import datetime, json, os, pathlib, re, sys

OVERRIDE = re.compile(r"^\s*\[override:\s*([^\]]*\S)\s*\]", re.I)
ROOT = pathlib.Path(__file__).resolve().parent.parent


def config_allows():
    try:
        return json.loads((ROOT / "config.json").read_text(encoding="utf-8")).get("allow_subagents") is True
    except Exception:
        return False


def log(line):
    try:
        (ROOT / "inbox").mkdir(parents=True, exist_ok=True)
        with (ROOT / "inbox" / "guard.log").open("a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {line}\n")
    except Exception:
        pass


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    me = os.environ.get("HC_TERMINAL_ID")
    if data.get("tool_name") not in ("Agent", "Task") or not me:
        return
    if os.environ.get("CREW_ALLOW_SUBAGENTS") == "1" or config_allows():
        return
    desc = str((data.get("tool_input") or {}).get("description") or "")
    m = OVERRIDE.match(desc)
    if m:
        log(f"override {me}: {m.group(1)} | {desc[m.end():].strip()[:120]}")
        return
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": "Crew rule: in herdr, start helper agents as herdr terminals so they nest under you: "
            'python3 ~/orchestrator/scripts/spawn.py <name> --cwd <repo> [--model sonnet] "<brief>" (see ~/orchestrator/CREW.md). '
            "If a built-in subagent is truly necessary, retry with the description starting with [override: <reason>]."}}))


if __name__ == "__main__":
    main()
