#!/usr/bin/env python3
"""Installs Crew's scripts (~/orchestrator) and Claude Code skills. Works on macOS, Linux, Windows and WSL.
The layout and mods are already in herdr's home: this kit ships inside mods/crew-sidebar so it travels with the
layout. The Crew onboarding Lead runs it for you; you can also run it yourself (python3, or python on Windows):

  install.py               install; a file that already exists and differs is left alone and reported
  install.py --upgrade     replace differing files, keeping each old one as <file>.bak-<time>
  install.py --statusline  wire the usage meters into Claude Code's status line (your own one keeps running)
  install.py --rules       load ~/orchestrator/CREW.md in every Claude Code session (an @import line in
                           ~/.claude/CLAUDE.md; the rules only apply inside herdr)
  install.py --hooks       inside herdr: block Claude's built-in subagents so every agent is a herdr terminal
                           nested under its parent (PreToolUse), and tie each tab to its Claude session so a
                           crash or restart resumes it (SessionStart/SessionEnd) - hooks in ~/.claude/settings.json

Never touches your data: boards, inbox, registry, config.json, reminders.json. Backs up every file it edits.
Python 3.9+, no dependencies."""
import filecmp, json, os, pathlib, shutil, sys, time

KIT = pathlib.Path(__file__).resolve().parent
HOME = pathlib.Path.home()
ORCH = HOME / "orchestrator"
CLAUDE = HOME / ".claude"
STAMP = time.strftime("%Y%m%d-%H%M%S")
PY = pathlib.Path(sys.executable).as_posix()  # the exact interpreter: "python3" may not exist on Windows
kept = []

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def q(path):
    """A path for a command line run by Claude Code (bash, also Git Bash on Windows): forward slashes, quoted."""
    return '"' + pathlib.Path(path).as_posix() + '"'


def put(src, dst, upgrade):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if filecmp.cmp(src, dst, shallow=False):
            return
        if not upgrade:
            kept.append(dst)
            print(f"  kept (differs): {dst}")
            return
        shutil.copy2(dst, dst.with_name(f"{dst.name}.bak-{STAMP}"))
    shutil.copy2(src, dst)
    print(f"  {dst}")


def tree(src, dst, upgrade):
    for f in sorted(src.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts and f.name != ".DS_Store":
            put(f, dst / f.relative_to(src), upgrade)


def backup(path):
    if path.exists() and not path.with_name(f"{path.name}.bak-{STAMP}").exists():  # first copy of this run wins
        shutil.copy2(path, path.with_name(f"{path.name}.bak-{STAMP}"))


def load_settings():
    p = CLAUDE / "settings.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def save_settings(s):
    p = CLAUDE / "settings.json"
    backup(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")
    print(f"  {p} (backup: {p.name}.bak-{STAMP})")


def rules():
    line = "@~/orchestrator/CREW.md"
    md = CLAUDE / "CLAUDE.md"
    text = md.read_text(encoding="utf-8") if md.exists() else ""
    if line in text.splitlines():
        print("rules: already loaded from", md)
        return
    backup(md)
    md.parent.mkdir(parents=True, exist_ok=True)
    md.write_text(text + ("\n" if text and not text.endswith("\n") else "")
                  + "\n# herdr crew: rules for agents running in herdr (ignored outside it)\n" + line + "\n", encoding="utf-8")
    print("rules: added", line, "to", md)


def guard_registered():
    return any("guard.py" in h.get("command", "") for e in load_settings().get("hooks", {}).get("PreToolUse", [])
               for h in e.get("hooks", []))


def resume_hooks():
    s = load_settings()
    cmd = f"{q(PY)} {q(ORCH / 'scripts' / 'resume.py')}"
    changed = False
    for event in ("SessionStart", "SessionEnd"):
        lst = s.setdefault("hooks", {}).setdefault(event, [])
        mine = [h for e in lst for h in e.get("hooks", []) if "resume.py" in h.get("command", "")]
        if mine:
            for h in mine:
                if h["command"] != cmd:
                    h["command"], changed = cmd, True
        else:
            lst.append({"hooks": [{"type": "command", "command": cmd}]})
            changed = True
    if changed:
        save_settings(s)
        print("hook: each herdr tab resumes its Claude session after a crash or restart")
        print(f"  sessions already running: {'python' if os.name == 'nt' else 'python3'} {ORCH / 'scripts' / 'resume.py'} backfill")
    else:
        print("hook: session resume already registered")


def hooks():
    s = load_settings()
    cmd = f"{q(PY)} {q(ORCH / 'scripts' / 'guard.py')}"
    pre = s.setdefault("hooks", {}).setdefault("PreToolUse", [])
    for e in pre:
        for h in e.get("hooks", []):
            if "guard.py" in h.get("command", "") and "orchestrator" in h.get("command", ""):
                if h["command"] == cmd:
                    print("hook: already registered")
                    return
                h["command"] = cmd  # same hook, other interpreter path: update it
                save_settings(s)
                print("hook: updated")
                return
    pre.append({"matcher": "Agent|Task", "hooks": [{"type": "command", "command": cmd}]})
    save_settings(s)
    print("hook: built-in subagents are blocked inside herdr")


def statusline():
    s = load_settings()
    script = CLAUDE / "usage" / "statusline_usage.py"
    cmd = f"{q(PY)} {q(script)}"
    cur = (s.get("statusLine") or {}).get("command")
    if cur == cmd:
        print("status line: already wired")
        return
    nxt = CLAUDE / "usage" / "statusline-next.json"
    if cur and "usage/statusline.sh" in cur:
        # The earlier shell wrapper: keep whatever it ran after itself.
        old = next((f for f in (CLAUDE / "usage" / "statusline-next.sh", CLAUDE / "usage" / "statusline-orig.sh") if f.exists()), None)
        cur = f"/bin/sh {q(old)}" if old else None
    if cur and "statusline_usage.py" not in cur:
        nxt.write_text(json.dumps({"command": cur}) + "\n", encoding="utf-8")
        print("status line: your old one keeps running after the meter (saved in", nxt, ")")
    s["statusLine"] = {"type": "command", "command": cmd}
    save_settings(s)
    print("status line: wired")


def main(argv):
    flags = set(argv)
    unknown = flags - {"--upgrade", "--statusline", "--rules", "--hooks", "-h", "--help"}
    if unknown or {"-h", "--help"} & flags:
        print(__doc__)
        sys.exit(2 if unknown else 0)
    upgrade = "--upgrade" in flags
    if sys.version_info < (3, 9):
        sys.exit("needs Python 3.9 or newer")
    for tool, why in (("hc", "herdr-core: the scripts look for ~/.local/bin/hc otherwise"), ("gh", "the PR watcher needs it"),
                      ("claude", "Claude Code runs the agents")):
        if not shutil.which(tool):
            print(f"note: {tool} is not on PATH ({why})")

    print("scripts ->", ORCH)
    tree(KIT / "orchestrator", ORCH, upgrade)
    for d in ("board/boards", "inbox/new", "inbox/done", "health", "registry", "briefs"):
        (ORCH / d).mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        for f in list((ORCH / "board").glob("*.py")) + list((ORCH / "scripts").glob("*.py")) + [ORCH / "prs" / "prs.py"]:
            f.chmod(f.stat().st_mode | 0o111)

    print("Claude Code skills ->", CLAUDE / "skills")
    for sk in ("inbox", "crew"):
        tree(KIT / "claude" / "skills" / sk, CLAUDE / "skills" / sk, upgrade)
    put(KIT / "claude" / "statusline_usage.py", CLAUDE / "usage" / "statusline_usage.py", upgrade)

    if "--rules" in flags:
        rules()
    if "--hooks" in flags:
        hooks()
    if "--hooks" in flags or (upgrade and guard_registered()):  # upgrades bring the newer hooks along
        resume_hooks()
    if "--statusline" in flags:
        statusline()
    if kept:
        print(f"{len(kept)} file(s) differ and were kept; run with --upgrade to replace them (backups are made).")
    if not os.environ.get("CREW_UPDATING"):  # the updater prints its own ending
        print(f"done. What is left: {'python' if os.name == 'nt' else 'python3'} {KIT / 'setup.py'} check")


if __name__ == "__main__":
    main(sys.argv[1:])
