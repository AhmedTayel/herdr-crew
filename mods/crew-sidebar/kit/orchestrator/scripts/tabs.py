#!/usr/bin/env python3
"""Save every herdr tab running Claude Code before a restart, and bring them all back afterwards.

  tabs.py save       -> ~/orchestrator/tabs-snapshot.json (tab name, folder, Claude session id, --model/--effort);
                        the previous snapshot is kept as tabs-snapshot.prev.json
  tabs.py restore    -> resumes each one with `claude --resume <id>`: typed into its old tab when herdr kept
                        that tab as an empty shell, else in a new tab of the same name and folder
  tabs.py show       -> print the snapshot

Tabs without Claude are skipped. The tab you run it from is skipped by restore (resume that one yourself).
Then `lead.py relabel` so Leads show as Lead cards again."""
import json, os, pathlib, re, shutil, subprocess, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "board"))
import common as C  # noqa: E402

OUT = C.ROOT / "tabs-snapshot.json"
SESSIONS = pathlib.Path.home() / ".claude" / "sessions"
SHELLS = {"zsh", "bash", "sh", "fish", "pwsh", "powershell", "powershell.exe", "pwsh.exe", "cmd.exe", "nu"}


def run(*a):
    return subprocess.run(list(a), capture_output=True, text=True).stdout


def hc_json(*a):
    try:
        return json.loads(run(C.HC, *a))
    except Exception:
        return {}


def claude_children(pid):
    """The claude processes under a terminal's shell: [(pid, command line)]."""
    if os.name == "nt":
        ps = ("Get-CimInstance Win32_Process -Filter 'ParentProcessId=%d' | Where-Object Name -eq 'claude.exe' | "
              "Select-Object ProcessId,CommandLine | ConvertTo-Json") % pid
        raw = run("powershell.exe", "-NoProfile", "-Command", ps).strip()
        d = json.loads(raw) if raw else []
        return [(x["ProcessId"], x.get("CommandLine") or "") for x in (d if isinstance(d, list) else [d])]
    out = []
    for k in run("pgrep", "-P", str(pid)).split():
        line = run("ps", "-o", "args=", "-p", k).strip()
        exe = line.split(" ", 1)[0]
        if exe.endswith("claude") or " claude " in f" {line} ":
            out.append((int(k), line))
    return out


def flags(cmdline):
    keep = []
    for f in ("--model", "--effort"):
        m = re.search(re.escape(f) + r"[ =]['\"]?([\w.\-\[\]]+)", cmdline or "")
        if m:
            keep += [f, m.group(1)]
    return keep


def save():
    me = os.environ.get("HC_TERMINAL_ID")
    tabs, skipped = [], []
    for t in hc_json("ls", "--json").get("terminals", []):
        if "/" in t["address"]:
            continue  # other machines: save there
        if t.get("agent") != "claude-code":
            continue
        info = hc_json("get", t["address"])
        name = info.get("labels", {}).get("where", "").split(" / ", 1)[-1] or t["address"]
        sess = argv = None
        for pid, cmd in claude_children(info.get("pid", 0)):
            f = SESSIONS / f"{pid}.json"
            if f.exists():
                sess, argv = json.loads(f.read_text(encoding="utf-8"))["sessionId"], flags(cmd)
                break
        if not sess:
            skipped.append(f"{t['address']} {name} (no session file)")
            continue
        tabs.append({"tab": name, "old_terminal": t["address"], "folder": (info.get("foreground") or {}).get("cwd") or info.get("cwd"),
                     "session": sess, "argv": argv, "lead": (info.get("labels") or {}).get("lead"), "me": t["address"] == me})
    if not tabs:
        sys.exit("no Claude tabs found; is herdr running?")
    if OUT.exists():
        shutil.copy(OUT, OUT.with_name("tabs-snapshot.prev.json"))
    C.write_json(OUT, {"taken": C.now(), "tabs": tabs}, indent=2)
    show()
    print("skipped:", ", ".join(skipped) or "none")


def show():
    snap = C.load_json(OUT, {})
    print(f"snapshot {snap.get('taken')}")
    for e in snap.get("tabs", []):
        print(f"{e['old_terminal']:<6} {e['tab'][:34]:<34} {e['session']} {' '.join(e['argv'])}{'  (this tab)' if e.get('me') else ''}")


def restore():
    snap = C.load_json(OUT, {})
    live = {t["address"]: t for t in hc_json("ls", "--json").get("terminals", [])}
    me = os.environ.get("HC_TERMINAL_ID")
    for e in snap.get("tabs", []):
        if e.get("me"):
            print(f"{e['tab']}: skipped (the tab that saved; resume it with: claude --resume {e['session']})")
            continue
        argv = ["claude", "--resume", e["session"], *e["argv"]]
        t = live.get(e["old_terminal"])
        fg = ((hc_json("get", e["old_terminal"]).get("foreground") or {}).get("name") or "") if t else ""
        if t and e["old_terminal"] != me and t.get("agent") is None and fg.lower() in SHELLS:
            r = subprocess.run([C.HC, "send", e["old_terminal"], " ".join(argv)], capture_output=True, text=True)
            print(f"{e['tab']}: resumed in its old tab {e['old_terminal']}" + ("" if r.returncode == 0 else f" FAILED {r.stderr.strip()}"))
            continue
        args = ["herdr-app", "do", "tab.new", "--name", e["tab"], "--argv", json.dumps(argv), "--focus", "false"]
        if e.get("folder"):
            args += ["--folder", e["folder"]]
        r = subprocess.run(args, capture_output=True, text=True)
        print(f"{e['tab']}: new tab" + ("" if r.returncode == 0 else f" FAILED {r.stderr.strip()}"))
    print("Addresses may have changed: run lead.py register <role> in each Lead tab, or lead.py relabel if they did not.")


if __name__ == "__main__":
    cmd = (sys.argv[1:] or [""])[0]
    {"save": save, "restore": restore, "show": show}.get(cmd, lambda: sys.exit(__doc__))()
