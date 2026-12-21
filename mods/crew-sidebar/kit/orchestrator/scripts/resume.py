#!/usr/bin/env python3
"""Tie each herdr terminal to its Claude Code session, so a crash or restart brings the session back.

herdr recovers a lost terminal ("keep", on by default) with the resume command its program last reported
over OSC 7577 (the Program Resume Protocol), or with a bare shell when there is none. Claude Code reports
nothing, so this reports `claude --resume <session> [--model M --effort E ...]` for it.

  resume.py            Claude Code hook (SessionStart / SessionEnd, JSON on stdin). install.py --hooks adds it.
                       SessionStart (new, resumed, /clear, compact): report the current session.
                       SessionEnd after /exit, Ctrl-D or logout: clear it, so a session you quit stays closed.
  resume.py backfill [t..]  report every Claude session already running in a local herdr terminal (they started
                       before the hook existed) and turn keep on for terminals that have it off. macOS/Linux.
  resume.py show       print what each terminal would resume

Does nothing outside herdr (no OSC7577_TOKEN). Never blocks Claude Code: errors go to health/resume.log."""
import base64, hashlib, json, os, pathlib, re, shutil, subprocess, sys, time

HOME = pathlib.Path.home()
SESSIONS = HOME / ".claude" / "sessions"
LOG = HOME / "orchestrator" / "health" / "resume.log"
HC = shutil.which("hc") or str(HOME / ".local" / "bin" / "hc")
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{22,64}")
QUIT = {"prompt_input_exit", "logout", "exit"}
# Flags worth keeping on resume. Values are kept for the ones that take one.
KEEP = {"--model": 1, "--effort": 1, "--permission-mode": 1, "--agent": 1, "--add-dir": 1,
        "--dangerously-skip-permissions": 0, "--verbose": 0}


def log(msg):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def b64(s):
    if re.search("[\x00-\x1f\x7f-\x9f]", s):
        raise ValueError("control character")
    return base64.b64encode(s.encode("utf-8")).decode("ascii")


def sequence(token, pid, argv=None, cwd=None):
    """ESC ] 7577 ; pid=..:time=..:argv=b64,b64:cwd=b64:mac=sha256(body:token) ST. argv None = clear."""
    pairs = [f"pid={pid}", f"time={int(time.time())}"]
    if argv is None:
        pairs.append("clear=1")
    else:
        pairs.append("argv=" + ",".join(b64(a) for a in argv))
        if cwd and os.path.isabs(cwd):
            pairs.append("cwd=" + b64(cwd))
    body = ":".join(pairs)
    mac = hashlib.sha256(f"{body}:{token}".encode("utf-8")).hexdigest()
    seq = f"\x1b]7577;{body}:mac={mac}\x1b\\"
    if len(seq.encode("utf-8")) > 2048:
        raise ValueError("too long")
    return seq


def run(*a):
    try:
        return subprocess.run(list(a), capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def proc(pid):
    """(ppid, tty, command line) of a process, or None."""
    if os.name == "nt":
        ps = f"$p=Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}'; if($p){{\"$($p.ParentProcessId)`t$($p.CommandLine)\"}}"
        out = run("powershell.exe", "-NoProfile", "-Command", ps).strip()
        if not out:
            return None
        ppid, _, cmd = out.partition("\t")
        return int(ppid or 0), None, cmd
    out = run("ps", "-o", "ppid=,tty=,args=", "-p", str(pid)).strip()
    parts = out.split(None, 2)
    if len(parts) < 3:
        return None
    return int(parts[0]), (None if parts[1] in ("?", "??", "-") else "/dev/" + parts[1]), parts[2]


def session_file(pid):
    try:
        return json.loads((SESSIONS / f"{pid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def find_claude(session_id):
    """The claude process running this hook: the session file naming this session, else the nearest
    ancestor that has a session file. Returns (pid, tty, command line) or None."""
    for f in SESSIONS.glob("*.json"):
        d = session_file(f.stem)
        if d and d.get("sessionId") == session_id and f.stem.isdigit():
            info = proc(int(f.stem))
            if info:
                return int(f.stem), info[1], info[2]
    pid = os.getppid()
    for _ in range(6):
        info = proc(pid)
        if not info:
            break
        if (SESSIONS / f"{pid}.json").exists():
            return pid, info[1], info[2]
        if info[0] <= 1:
            break
        pid = info[0]
    return None


def flags(cmdline):
    words, out = (cmdline or "").split(), []
    i = 0
    while i < len(words):
        w = words[i]
        name, eq, val = w.partition("=")
        if name in KEEP:
            if KEEP[name] and eq:
                out += [name, val]
            elif KEEP[name] and i + 1 < len(words):
                out += [name, words[i + 1]]
                i += 1
            elif not KEEP[name]:
                out.append(name)
        i += 1
    return out


def printing(cmdline):
    return bool(re.search(r"(^|\s)(-p|--print)(\s|$)", cmdline or ""))


def write(seq, tty):
    targets = ["CONOUT$"] if os.name == "nt" else [t for t in (tty, "/dev/tty") if t]
    for t in targets:
        try:
            with open(t, "w", encoding="utf-8") as f:
                f.write(seq)
            return True
        except OSError:
            continue
    return False


def hook():
    token = os.environ.get("OSC7577_TOKEN", "")
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    if not TOKEN_RE.fullmatch(token) or not isinstance(event, dict):
        return
    name, sid = event.get("hook_event_name"), event.get("session_id")
    if not isinstance(sid, str) or not sid:
        return
    if name == "SessionEnd" and event.get("reason") not in QUIT:
        return  # killed, crashed, /clear (a new SessionStart follows): keep the record
    found = find_claude(sid)
    if not found:
        log(f"{name} {sid}: claude process not found")
        return
    pid, tty, cmdline = found
    if name == "SessionStart":
        if printing(cmdline):
            return
        argv = ["claude", "--resume", sid] + flags(cmdline)
        seq = sequence(token, pid, argv, event.get("cwd"))
    elif name == "SessionEnd":
        seq = sequence(token, pid)
    else:
        return
    if not write(seq, tty):
        log(f"{name} {sid}: no terminal to write to (pid {pid})")


def env_of(pid):
    """A process's OSC7577_TOKEN: /proc on Linux, `ps eww` on macOS (same user only)."""
    p = pathlib.Path(f"/proc/{pid}/environ")
    if p.exists():
        try:
            for kv in p.read_bytes().split(b"\0"):
                if kv.startswith(b"OSC7577_TOKEN="):
                    return kv.split(b"=", 1)[1].decode()
        except OSError:
            return None
    m = re.search(r"(?:^|\s)OSC7577_TOKEN=([A-Za-z0-9_-]{22,64})(?:\s|$)", run("ps", "eww", "-o", "command=", "-p", str(pid)))
    return m.group(1) if m else None


def terminals():
    try:
        ts = json.loads(run(HC, "ls", "--json")).get("terminals", [])
    except ValueError:
        return []
    out = []
    for t in ts:
        if "/" in t["address"] or t.get("agent") != "claude-code":
            continue
        try:
            out.append(json.loads(run(HC, "get", t["address"], "--json")))
        except ValueError:
            pass
    return out


def plan():
    rows = []
    for g in terminals():
        fg = g.get("foreground") or {}
        pid = fg.get("pid")
        s = session_file(pid) if pid else None
        rows.append((g, pid, s))
    return rows


def where(g):
    return (g.get("labels") or {}).get("where") or g.get("name") or ""


def backfill(only=None):
    if os.name == "nt":
        sys.exit("backfill needs macOS or Linux. On Windows, sessions report themselves from their next start.")
    done = 0
    for g, pid, s in plan():
        addr = g["address"]
        if only and addr not in only:
            continue
        if not g.get("keep"):
            run(HC, "keep", addr)
            print(f"{addr}: keep turned on")
        if not s:
            print(f"{addr}: no Claude session found, skipped ({where(g)})")
            continue
        token = env_of(pid)
        info = proc(pid)
        if not token or not info:
            print(f"{addr}: cannot read its terminal token, skipped ({where(g)}); it reports itself on its next start")
            continue
        argv = ["claude", "--resume", s["sessionId"]] + flags(info[2])
        if write(sequence(token, pid, argv, s.get("cwd")), info[1]):
            done += 1
            print(f"{addr}: {' '.join(argv)}  ({where(g)})")
        else:
            print(f"{addr}: could not write to {info[1]}, skipped")
    print(f"{done} session(s) tied to their terminal.")


def show():
    for g, pid, s in plan():
        sid = s.get("sessionId") if s else "-"
        print(f"{g['address']:6} keep={'on ' if g.get('keep') else 'OFF'} {sid}  {where(g)}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        if cmd == "backfill":
            backfill(sys.argv[2:])
        elif cmd == "show":
            show()
        elif cmd in ("-h", "--help"):
            print(__doc__)
        else:
            hook()
    except Exception as e:  # a hook must never break Claude Code
        log(f"{cmd or 'hook'}: {type(e).__name__}: {e}")
        if cmd:
            raise
