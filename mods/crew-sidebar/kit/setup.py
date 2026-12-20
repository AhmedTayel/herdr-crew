#!/usr/bin/env python3
"""Crew setup helper, used by the Crew onboarding Lead (ONBOARD.md). All the checking is done here, in code, so
the onboarder spends tokens only on talking to you.

  setup.py check              one line per item: ok / todo / optional, with what fixes it
  setup.py open-orchestrator  open an "Orchestrator" Claude tab that registers itself as the board owner
  setup.py start-lead <role>  open suggested Lead tabs: reviewer, tester, advisor, release-manager, bodyguard, resource-manager
  setup.py start-tabs         open the "Crew relay" and "PR watcher" tabs if they aren't running
  setup.py done               mark setup finished (the sidebar stops offering "Set up Crew")
  setup.py reset              forget that (the next layout switch starts the onboarder again)
Python 3.9+, no dependencies."""
import filecmp, json, os, pathlib, shutil, subprocess, sys, time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
PYNAME = "python" if os.name == "nt" else "python3"  # the command name people and agents type

KIT = pathlib.Path(__file__).resolve().parent
HOME = pathlib.Path.home()
ORCH = HOME / "orchestrator"
CLAUDE = HOME / ".claude"
STATE = ORCH / "crew-setup.json"
HC = shutil.which("hc") or str(HOME / ".local" / "bin" / "hc")
HERDR_APP = shutil.which("herdr-app") or "herdr-app"


def sh(*a, timeout=20):
    try:
        r = subprocess.run(list(a), capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def terminals():
    code, out = sh(HC, "ls", "--json")
    try:
        return json.loads(out).get("terminals", []) if code == 0 else []
    except ValueError:
        return []


def fresh(name, factor=3):
    try:
        h = json.loads((ORCH / "health" / f"{name}.json").read_text(encoding="utf-8"))
        return time.time() - h["at"] < max(h.get("every", 60) * factor, 120) and not h.get("error"), h.get("error")
    except Exception:
        return False, None


def tree_state(src, dst):
    """missing / outdated (n files differ) / ok, for a kit folder against its installed copy."""
    if not dst.exists():
        return "missing", []
    differ = []
    for f in src.rglob("*"):
        if f.is_file() and "__pycache__" not in f.parts:
            g = dst / f.relative_to(src)
            if not g.exists() or not filecmp.cmp(f, g, shallow=False):
                differ.append(str(g))
    return ("outdated" if differ else "ok"), differ


def check():
    rows = []

    def row(state, name, fix=""):
        rows.append((state, name, fix))

    v = sys.version_info
    row("ok" if v >= (3, 9) else "todo", f"python3 {v.major}.{v.minor}", "" if v >= (3, 9) else "install Python 3.9+")
    row("ok" if os.path.exists(HC) else "todo", "hc (herdr-core) on PATH", "" if os.path.exists(HC) else "install herdr-core")
    row("ok" if shutil.which("claude") else "todo", "claude on PATH", "" if shutil.which("claude") else "install Claude Code")
    if not shutil.which("gh"):
        row("optional", "gh (GitHub CLI) for the PR panel", "install gh, then: gh auth login")
    else:
        code, _ = sh("gh", "auth", "status")
        row("ok" if code == 0 else "optional", "gh logged in (PR panel)", "" if code == 0 else "user runs: ! gh auth login")

    st, differ = tree_state(KIT / "orchestrator", ORCH)
    fix = {"missing": f"{PYNAME} {KIT}/install.py",
           "outdated": f"{len(differ)} installed file(s) differ from this kit: show the user, then {PYNAME} {KIT}/install.py --upgrade only if they agree"}.get(st, "")
    row("ok" if st == "ok" else "todo", f"scripts in {ORCH}", fix)
    for f in differ[:8]:
        row("info", f"  differs: {f}")
    for sk in ("inbox", "crew"):
        st, _ = tree_state(KIT / "claude" / "skills" / sk, CLAUDE / "skills" / sk)
        row("ok" if st == "ok" else "todo", f"skill /{sk}", "" if st == "ok" else f"{PYNAME} {KIT}/install.py" + (" --upgrade (ask first)" if st == "outdated" else ""))

    md = CLAUDE / "CLAUDE.md"
    has_rules = md.exists() and "@~/orchestrator/CREW.md" in md.read_text(errors="ignore", encoding="utf-8")
    row("ok" if has_rules else "todo", "agents load CREW.md (rules)", "" if has_rules else f"{PYNAME} {KIT}/install.py --rules")
    try:
        settings = json.loads((CLAUDE / "settings.json").read_text(encoding="utf-8"))
    except Exception:
        settings = {}
    hooked = any("guard.py" in h.get("command", "") for e in settings.get("hooks", {}).get("PreToolUse", []) for h in e.get("hooks", []))
    row("ok" if hooked else "todo", "subagent guard hook (agents nest under their Lead)", "" if hooked else f"{PYNAME} {KIT}/install.py --hooks")
    wired = "statusline_usage.py" in ((settings.get("statusLine") or {}).get("command") or "")
    row("ok" if wired else "optional", "usage meter (status line)", "" if wired else f"{PYNAME} {KIT}/install.py --statusline (keeps their status line)")
    row("ok" if (ORCH / "config.json").exists() else "optional", "config.json (stages, branches, GitHub org)",
        "" if (ORCH / "config.json").exists() else "defaults are fine; write only the keys the user changes")

    live = {t["address"]: t for t in terminals()}
    owner = (ORCH / "board" / "owner").read_text(encoding="utf-8").split()[:1] if (ORCH / "board" / "owner").exists() else []
    orch_live = bool(owner) and owner[0] in live
    row("ok" if orch_live else "todo", "Orchestrator tab registered and live", "" if orch_live else f"{PYNAME} {KIT}/setup.py open-orchestrator (or lead.py register orchestrator in their own tab)")
    for name, label in (("relay", "Crew relay tab"), ("prs", "PR watcher tab")):
        ok, err = fresh(name)
        row("ok" if ok else ("todo" if name == "relay" else "optional"), label,
            "" if ok else (f"error: {err}" if err else f"{PYNAME} {KIT}/setup.py start-tabs"))
    done = json.loads(STATE.read_text(encoding="utf-8")).get("done") if STATE.exists() else False
    row("ok" if done else "todo", "setup marked done", "" if done else f"{PYNAME} {KIT}/setup.py done (when nothing above says todo)")
    for state, name, fix in rows:
        print(f"{state:<8} {name}" + (f"  ->  {fix}" if fix else ""))
    return sum(1 for r in rows if r[0] == "todo" and r[1] != "setup marked done")


def new_tab(name, argv, task=None):
    args = [HERDR_APP, "do", "tab.new", "--name", name, "--folder", str(HOME), "--argv", json.dumps(argv), "--focus", "false"]
    if task:
        args += ["--task", task]
    code, out = sh(*args)
    print(f"{name}: {'opened' if code == 0 else 'FAILED ' + out.strip()}")


def running(script):
    return any(script in " ".join(t.get("argv") or []) and t.get("state") == "live" for t in terminals())


def start_tabs():
    """Opens only what isn't running. "Running" = a fresh heartbeat (health/*.json), which any relay or watcher
    writes whatever its file name, or a live terminal running the script."""
    py = sys.executable
    if fresh("relay")[0] or running("relay.py"):
        print("Crew relay: already running")
    else:
        new_tab("Crew relay", [py, str(ORCH / "scripts" / "relay.py")])
    if fresh("prs")[0] or running("prs/prs.py"):
        print("PR watcher: already running")
    elif shutil.which("gh"):
        new_tab("PR watcher", [py, str(ORCH / "prs" / "prs.py"), "watch"])
    else:
        print("PR watcher: skipped (gh is not installed)")


# Suggested Leads: standing agents with one job each. The dock shows them; spawn.py nests their workers under them.
LEADS = {
    "reviewer": "Review pull requests the Orchestrator or a Lead sends you: correctness first, then the repo's own rules. "
                "Comment on the PR; report a verdict line per PR.",
    "tester": "Test changes once they are deployed or runnable: follow the ticket's acceptance criteria, try the edge cases, "
              "report pass/fail with what you ran.",
    "advisor": "Answer approach and design questions from any agent before it builds: short, decisive answers with the reason. "
               "Read the code you need; don't write it.",
    "release-manager": "Cut and ship releases when asked: collect what is merged, open the release PR, watch it through, "
                       "report what shipped.",
    "bodyguard": "Watch for security risks: review risky changes and dependency alerts, and report what needs the user.",
    "resource-manager": "Watch capacity: machine load, open agents, and Claude usage (~/.claude/usage/usage.json). "
                        "Suggest what to stop or move to a cheaper model.",
}


def start_lead(role):
    if role not in LEADS:
        sys.exit(f"unknown Lead {role!r}; suggested: {', '.join(LEADS)} (any other role works with lead.py register)")
    name = role.replace("-", " ").capitalize()
    new_tab(name, ["claude", "--model", "sonnet"],
            f"You are the {name} Lead of this Crew. First run: {PYNAME} ~/orchestrator/scripts/lead.py register {role} "
            f"Your job: {LEADS[role]} Follow ~/orchestrator/CREW.md. Start helpers only with spawn.py. "
            "Say in one line that you are ready, then wait for work.")


def open_orchestrator():
    new_tab("Orchestrator", ["claude"],
            f"You are the Orchestrator of this Crew. First run: {PYNAME} ~/orchestrator/scripts/lead.py register orchestrator "
            "Then read ~/orchestrator/CREW.md and the crew skill, say in two lines that you are ready, and wait for the user.")


if __name__ == "__main__":
    cmd = (sys.argv[1:] or [""])[0]
    if cmd == "check":
        sys.exit(1 if check() else 0)
    elif cmd == "start-tabs":
        start_tabs()
    elif cmd == "open-orchestrator":
        open_orchestrator()
    elif cmd == "start-lead":
        for role in sys.argv[2:] or sys.exit("usage: setup.py start-lead <role>... (" + ", ".join(LEADS) + ")"):
            start_lead(role)
    elif cmd == "done":
        ORCH.mkdir(exist_ok=True)
        STATE.write_text(json.dumps({"done": True, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}) + "\n", encoding="utf-8")
        print("setup marked done")
    elif cmd == "reset":
        STATE.unlink(missing_ok=True)
        print("setup reset: the sidebar footer shows \"Set up Crew\" again; click it to start the onboarder")
    else:
        sys.exit(__doc__)
