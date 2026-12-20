#!/usr/bin/env python3
"""Scheduled reminders for Leads, checked once a minute by the relay tab (scripts/relay.py): no cron, no model.

~/orchestrator/reminders.json is a list of:
  {"id": "...", "at": "2026-12-23T10:00:00+02:00", "lead": "<role in ~/orchestrator/registry>",
   "message": "...", "repeat": "daily" | "weekly" | "monthly" | null, "fired": null}
When "at" has passed, the relay types the message into the Lead's tab, but only while that tab is idle with an
empty input line (it never interrupts a turn), shows a desktop notification, then marks it fired (or moves
"at" on when it repeats).

  reminders.py list
  reminders.py add <at ISO-8601> <lead> <message> [--daily|--weekly|--monthly]
  reminders.py rm <id>
  reminders.py fire <id>       fire one now (test)
Python 3.9: no 3.10+ syntax."""
import datetime, json, pathlib, shutil, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402
from common import HC, load_json, write_json  # noqa: E402

FILE = C.ROOT / "reminders.json"


def log(s):
    C.log("reminders", s)


def load():
    return load_json(FILE, [])


def later(at, repeat):
    d = datetime.datetime.fromisoformat(at)
    if repeat == "daily":
        return (d + datetime.timedelta(days=1)).isoformat()
    if repeat == "weekly":
        return (d + datetime.timedelta(days=7)).isoformat()
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    for day in (d.day, 30, 29, 28):  # 31 Jan -> 28/29 Feb
        try:
            return d.replace(year=y, month=m, day=day).isoformat()
        except ValueError:
            pass


def ready(addr):
    """Tab live, not working, and nothing typed in its input line (Claude Code's ❯ prompt)."""
    try:
        ls = json.loads(subprocess.run([HC, "ls", "--json"], capture_output=True, text=True, timeout=20).stdout)
        t = next((x for x in ls["terminals"] if x["address"] == addr), None)
        if not t or t.get("status") == "working":
            return False
        tail = subprocess.run([HC, "read", "--lines", "8", addr], capture_output=True, text=True, timeout=20).stdout
        prompt = [l for l in tail.splitlines() if l.strip().startswith("❯")]
        return not prompt or prompt[-1].strip() == "❯"
    except Exception:
        return False


def notify(text):
    if not C.CFG["notify"]:
        return
    t = text.replace('"', "'")[:200]
    if sys.platform == "darwin":
        cmd = ["osascript", "-e", f'display notification "{t}" with title "Reminder"']
    elif shutil.which("notify-send"):
        cmd = ["notify-send", "Reminder", t]
    else:
        return
    subprocess.run(cmd, capture_output=True, timeout=10)


def fire(r, force=False):
    addr = C.registry().get(r["lead"])
    if not addr:
        log(f"{r['id']}: no address for lead {r['lead']} (lead.py register {r['lead']})")
        return False
    if not force and not ready(addr):
        return False
    res = subprocess.run([HC, "send", addr, f"[reminder {r['id']}] {r['message']}"], capture_output=True, text=True, timeout=20)
    if res.returncode != 0:
        log(f"{r['id']}: hc send {addr} failed: {res.stderr.strip()[:200]}")
        return False
    notify(r["message"])
    log(f"{r['id']}: sent to {r['lead']} ({addr})")
    return True


def tick():
    items = load()
    changed = False
    now = datetime.datetime.now().astimezone()
    for r in items:
        if r.get("fired") and not r.get("repeat"):
            continue
        if datetime.datetime.fromisoformat(r["at"]) > now:
            continue
        if fire(r):
            r["fired"] = now.isoformat(timespec="seconds")
            if r.get("repeat"):
                r["at"] = later(r["at"], r["repeat"])
            changed = True
    if changed:
        write_json(FILE, items, indent=2)


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] == "list":
        for r in load():
            print(f"{r['id']:<28} {r['at']}  -> {r['lead']}  repeat={r.get('repeat')}  fired={r.get('fired')}\n    {r['message']}")
    elif a[0] == "add" and len(a) >= 4:
        at, lead, message = a[1], a[2], a[3]
        if datetime.datetime.fromisoformat(at).tzinfo is None:
            at = datetime.datetime.fromisoformat(at).astimezone().isoformat()
        repeat = next((f[2:] for f in a[4:] if f in ("--daily", "--weekly", "--monthly")), None)
        items = load()
        rid = f"{lead}-{at[:16].replace(':', '')}"
        items.append({"id": rid, "at": at, "lead": lead, "message": message, "repeat": repeat, "fired": None})
        write_json(FILE, items, indent=2)
        print("added", rid)
    elif a[0] == "rm" and len(a) == 2:
        items = load()
        write_json(FILE, [r for r in items if r["id"] != a[1]], indent=2)
        print("removed" if any(r["id"] == a[1] for r in items) else "no such reminder")
    elif a[0] == "fire" and len(a) == 2:
        r = next((x for x in load() if x["id"] == a[1]), None)
        if not r:
            sys.exit("no such reminder")
        print("sent" if fire(r, force=True) else "not sent (see inbox/reminders.log)")
    else:
        sys.exit(__doc__)
