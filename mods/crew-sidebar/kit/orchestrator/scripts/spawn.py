#!/usr/bin/env python3
"""Start a helper agent as a herdr terminal that nests under you (the tab you run this from).

  spawn.py <name> [--cwd DIR] [--model M] [--effort E] [--tab] [--outlive] [--agent CMD] "<brief>"
  spawn.py <name> ... --brief-file PATH

- The brief goes to ~/orchestrator/briefs/<name>.md with the crew reporting rules added. The agent's first
  message only points to it, so the brief isn't pasted into chats.
- `hc run --bg` makes you its parent: it nests under you in the Agents sidebar, its exit is noted in your
  tab, and it ends when your program ends (`--outlive` keeps it running). The labels spawned_by=<you> and
  crew.parent are set too, so the nesting survives a restart.
- --tab: a visible tab in your space (still your child). Without it, the worker runs headless and shows
  only in the sidebar, nested under you.
- --agent: the program to start (default: claude). Any CLI agent that takes its task as the last argument works.
Prints the worker's address."""
import json, os, pathlib, re, subprocess, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "board"))
import common as C  # noqa: E402

FOOTER = """

---
Crew rules: you run in herdr as a worker of {parent}. Follow ~/orchestrator/CREW.md.
Start your own helpers only with ~/orchestrator/scripts/spawn.py (never the Agent/Task tool).
Report to {who} with: {how}
"""


def opt(args, name, flag=False):
    if name not in args:
        return None
    i = args.index(name)
    if flag:
        del args[i]
        return True
    if i + 1 >= len(args):
        sys.exit(f"{name} needs a value")
    val = args[i + 1]
    del args[i:i + 2]
    return val


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    me = os.environ.get("HC_TERMINAL_ID")
    if not me:
        sys.exit("spawn.py: run it from a herdr tab (HC_TERMINAL_ID is empty)")
    args = list(argv)
    name = args.pop(0)
    if not re.fullmatch(r"[a-z0-9_-]{1,32}", name):
        sys.exit("name: 1-32 of a-z 0-9 - _ (unique among live terminals)")
    cwd = opt(args, "--cwd") or os.getcwd()
    model, effort, agent = opt(args, "--model"), opt(args, "--effort"), opt(args, "--agent") or "claude"
    tab, outlive = opt(args, "--tab", True), opt(args, "--outlive", True)
    brief_file = opt(args, "--brief-file")
    brief = pathlib.Path(brief_file).expanduser().read_text(encoding="utf-8") if brief_file else " ".join(args).strip()
    if not brief:
        sys.exit("give the brief as text or with --brief-file")

    # Leads and the Orchestrator get reports through report.py; everyone else reports to its parent directly.
    me_info = json.loads(subprocess.run([C.HC, "get", me], capture_output=True, text=True).stdout or "{}")
    my_labels = me_info.get("labels") or {}
    if my_labels.get("lead") in (None, "orchestrator"):
        who, how = "the Orchestrator", 'python3 ~/orchestrator/scripts/report.py "<line>" (see CREW.md)'
    else:
        who, how = f"your Lead ({my_labels['lead']}, {me})", f'hc send {me} "..." (one message when done or stuck)'
    briefs = C.ROOT / "briefs"
    briefs.mkdir(parents=True, exist_ok=True)
    path = briefs / f"{name}.md"
    path.write_text(brief + FOOTER.format(parent=me, who=who, how=how), encoding="utf-8")

    argv_agent = [agent]
    if agent == "claude":
        argv_agent += (["--model", model] if model else []) + (["--effort", effort] if effort else [])
    argv_agent.append(f"Read {path} and do what it says.")
    # --keep: after a crash or restart herdr brings the terminal back and resumes the session (resume.py)
    run = [C.HC, "run", "--bg", "--keep", "--json", "--name", name, "--cwd", cwd,
           "--label", f"spawned_by={me}", "--label", f"crew.parent={me}"]
    if tab and my_labels.get("herdr.space"):
        run += ["--label", f"herdr.space={my_labels['herdr.space']}"]
    if outlive:
        run.append("--outlive-parent")
    r = subprocess.run(run + ["--"] + argv_agent, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"hc run failed: {(r.stderr or r.stdout).strip()}")
    try:
        addr = json.loads(r.stdout).get("address") or r.stdout.strip()
    except ValueError:
        addr = r.stdout.strip()
    print(f"{name} started as {addr} (child of {me}); brief: {path}")


if __name__ == "__main__":
    main(sys.argv[1:])
