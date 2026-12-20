#!/usr/bin/env python3
"""Orchestrator inbox router: keeps routine reports out of the Orchestrator's chat.

Every report meant for the Orchestrator comes through here (agents: scripts/report.py; the PR watcher:
inbox events). The router, run by the relay tab (scripts/relay.py), does this with each message, no model
involved:

  stage: <stage> | [board: <name>] | <ticket> | <note> | [NEEDS YOU: <question>]
      -> applied to the board row at once (matched by ticket, else by the sender's address; a new row
         is made when nothing matches). NEEDS YOU sets the row's needs-you flag and is passed on.
  pr: <url> | <ticket>
      -> the PR is attached to the matching row.
  anything else (questions, results, requests)
      -> queued for the Orchestrator.

Nothing is pushed into the Orchestrator's chat: the Orchestrator PULLS the queue with its /inbox skill, which
runs `router.py pull` and gets ONE digest (board updates already applied + the messages), and the queue is
cleared. The digest folds repeats: one line per board row and per PR, the latest. The only push is a one-line
nudge when a message contains "URGENT", once per item. The board's header shows how many messages wait.

  router.py status        show the queue
  router.py peek          print the digest without clearing it
  router.py pull          print the digest and clear the queue (what /inbox runs)
  router.py route FROM TEXT   route one message by hand (testing)
"""
import datetime, json, pathlib, re, subprocess, sys, time, uuid

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402
from common import HC, INBOX, load_json  # noqa: E402

NEW = INBOX / "new"
DONE = INBOX / "done"
QUEUE = INBOX / "queue.jsonl"
STATE = INBOX / "state.json"
BOARD = [sys.executable, str(HERE / "board.py")]
MAX_DIGEST = C.CFG["digest_max_chars"]
KEEP_DONE_DAYS = 7
TICKET = re.compile(r"\b[A-Z][A-Z0-9]+-\d+\b")
STAGES = C.ALL_STAGES
QUIET_STAGES = (C.FIRST, C.DONE, "Standing by")  # setting these clears a needs-you flag

for d in (NEW, DONE):
    d.mkdir(parents=True, exist_ok=True)


def now():
    return datetime.datetime.now().astimezone()


def log(s):
    C.log("router", s)


def owner():
    p = HERE / "owner"
    return p.read_text(encoding="utf-8").split()[0].strip() if p.exists() else None


def norm_addr(a):
    return (a or "").strip()


def boards():
    out = {}
    for f in sorted((HERE / "boards").glob("*.json")):
        out[f.stem] = load_json(f, {}).get("items", [])
    return out


def find_row(ticket, sender, board_hint):
    """(board, row id) of the row this report is about, or (None, None)."""
    all_rows = [(b, r) for b, rows in boards().items() for r in rows]
    if board_hint:
        all_rows.sort(key=lambda br: br[0] != board_hint)
    if ticket:
        keys = set(TICKET.findall(ticket.upper())) or {ticket.strip()}
        for b, r in all_rows:
            have = set(TICKET.findall(f"{r.get('ticket') or ''} {r['id']}".upper())) | {r["id"]}
            if keys & have:
                return b, r["id"], norm_addr(r.get("address"))
    if sender:
        live = [(b, r) for b, r in all_rows if norm_addr(r.get("address")) == sender and r.get("stage") != C.DONE]
        if len(live) == 1:
            return live[0][0], live[0][1]["id"], sender
    return None, None, None


def tab_name(addr):
    try:
        d = json.loads(subprocess.run([HC, "get", addr], capture_output=True, text=True, timeout=10).stdout)
        where = d.get("labels", {}).get("where", "")
        return where.split(" / ")[-1] if where else None
    except Exception:
        return None


def stage_name(s):
    s = s.strip()
    for k in STAGES:
        if s.lower() == k.lower():
            return k
    return s


def board_cmd(args):
    r = subprocess.run(BOARD + args, capture_output=True, text=True, timeout=30)
    return r.returncode == 0, (r.stdout or r.stderr).strip()


def apply_stage(line, sender):
    parts = [p.strip() for p in line.split("|")]
    stage = stage_name(parts[0].split(":", 1)[1])
    board_hint = ticket = needs = None
    notes = []
    for p in parts[1:]:
        low = p.lower()
        if low.startswith("board:"):
            board_hint = p.split(":", 1)[1].strip().lower()
        elif low.startswith("needs you:"):
            needs = p.split(":", 1)[1].strip()
        elif ticket is None and p and (TICKET.search(p) or (len(p) <= 40 and not notes)):
            ticket = p
        elif p:
            notes.append(p)
    note = " | ".join(notes)
    if needs:
        note = f"{note} | NEEDS YOU: {needs}" if note else f"NEEDS YOU: {needs}"
    b, rid, row_addr = find_row(ticket, sender, board_hint)
    if rid and row_addr and row_addr != sender:
        # Someone else's row (e.g. the Reviewer reporting on a worker's ticket): the Orchestrator decides.
        log(f"stage {sender}: row {rid} belongs to {row_addr}; queued instead")
        return False, f"not applied: {rid} ({b}) belongs to {row_addr}", needs
    args = ["set"]
    if rid:
        args += [rid, "--board", b]
        made = False
    else:
        b = board_hint or "main"
        rid = (TICKET.findall((ticket or "").upper()) or [ticket or sender])[0]
        args += [rid, "--board", b, "--agent", tab_name(sender) or sender, "--address", sender]
        if ticket:
            args += ["--ticket", ticket]
        made = True
    args += ["--stage", stage]
    if note:
        args += ["--note", note[:600]]
    args += ["--needs-you"] if needs else (["--no-needs-you"] if stage in QUIET_STAGES else [])
    ok, out = board_cmd(args)
    log(f"stage {sender}: {'ok' if ok else 'FAILED'} {args[1:]} -> {out}")
    what = f"{rid} ({b}) -> {stage}{' [new row]' if made else ''}" + (f"; NEEDS YOU: {needs}" if needs else "")
    return ok, what, needs


def apply_pr(line, sender):
    parts = [p.strip() for p in line.split("|")]
    url = parts[0].split(":", 1)[1].strip()
    ticket = parts[1] if len(parts) > 1 else None
    if "/pull/" not in url:
        return False, f"bad pr line: {line}"
    b, rid, _ = find_row(ticket, sender, None)
    if not rid:
        return False, f"pr {url}: no board row for {ticket or sender}"
    ok, out = board_cmd(["set", rid, "--board", b, "--pr", url])
    log(f"pr {sender}: {'ok' if ok else 'FAILED'} {rid} {url} -> {out}")
    return ok, f"{rid} ({b}) + {url}"


def enqueue(item):
    with QUEUE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(item) + "\n")


def route(sender, text, at=None, kind="agent"):
    """Apply what can be applied; queue the rest. Returns a short summary."""
    sender = norm_addr(sender)
    at = at or now().isoformat(timespec="seconds")
    applied, rest, urgent = [], [], "URGENT" in text
    for raw in text.splitlines() or [text]:
        line = raw.strip()
        low = line.lower()
        if low.startswith("stage:"):
            ok, what, needs = apply_stage(line, sender)
            if ok:
                applied.append(what)
            if needs or not ok:
                rest.append(line)
        elif low.startswith("pr:"):
            ok, what = apply_pr(line, sender)
            applied.append(what if ok else f"FAILED to apply: {line} ({what})")
            if not ok:
                rest.append(line)
        elif line:
            rest.append(line)
    enqueue({"at": at, "from": sender, "kind": kind, "applied": applied,
             "text": "\n".join(rest), "urgent": urgent})
    log(f"routed {kind} from {sender}: {len(applied)} applied, {len(rest)} lines queued{' URGENT' if urgent else ''}")
    return applied, rest


def queued():
    if not QUEUE.exists():
        return []
    return [json.loads(l) for l in QUEUE.read_text(encoding="utf-8").splitlines() if l.strip()]


PR_KEY = re.compile(r"^(\S+#\d+) ")


def digest_text(items):
    """One compact digest. Repeats fold to the latest: one line per board row, one per PR, one per identical text."""
    head = f"[inbox digest {now():%H:%M}, {len(items)} message{'s' if len(items) != 1 else ''}]"
    rows = {}
    for it in items:
        for a in it["applied"]:
            key = a.split(" -> ", 1)[0] if " -> " in a else a  # "<row> (<board>) -> <stage>": latest stage wins
            rows.pop(key, None)
            rows[key] = f"- {a}  (from {it['from']})"
    applied = list(rows.values())
    msgs, seen = {}, set()
    for it in items:
        text = it["text"].strip()
        if not text:
            continue
        m = PR_KEY.match(text) if it["kind"] == "pr" else None
        key = ("pr", m.group(1)) if m else ("msg", it["from"], text)
        if key in seen:
            msgs.pop(key, None)  # keep the latest position
        seen.add(key)
        msgs[key] = it
    folded = len(items) - len(msgs) - sum(1 for it in items if not it["text"].strip())
    out = [head]
    if applied:
        out += ["Board updates ALREADY APPLIED by the router (don't redo; fix only if wrong):"] + applied
    if msgs:
        out += ["Messages for you (reply with: hc send <address> \"...\"; one reply per agent):"]
        for it in msgs.values():
            tag = "PR watcher" if it["kind"] == "pr" else it["from"]
            out.append(f"- [{it['at'][11:16]} {tag}] {it['text']}")
        if folded > 0:
            out.append(f"({folded} older repeat{'s' if folded != 1 else ''} folded into the lines above)")
    if not msgs:
        out.append("Nothing needs an answer: no reply needed.")
    text = "\n".join(out)
    if len(text) > MAX_DIGEST:
        f = INBOX / f"digest-{now():%Y%m%d-%H%M%S}.txt"
        f.write_text(text, encoding="utf-8")
        text = text[:MAX_DIGEST - 200] + f"\n... (cut; full digest in {f})"
    return text


def flush(force=False):
    """No digest push any more. Only URGENT items get a one-line nudge, once each."""
    items = queued()
    st = load_json(STATE, {})
    nudged = set(st.get("nudged", []))
    fresh = [i for i in items if i.get("urgent") and f"{i['at']}|{i['from']}" not in nudged]
    if not fresh:
        return None
    to = owner()
    if not to:
        return None
    who = ", ".join(sorted({i["from"] for i in fresh}))
    d = subprocess.run([HC, "send", to, f"[inbox] URGENT from {who}; {len(items)} waiting in all. Run /inbox to read them."],
                       capture_output=True, text=True, timeout=30)
    if d.returncode != 0:
        log(f"urgent nudge to {to} failed: {d.stderr.strip()}")
        return None
    st["nudged"] = (list(nudged) + [f"{i['at']}|{i['from']}" for i in fresh])[-200:]
    STATE.write_text(json.dumps(st), encoding="utf-8")
    log(f"urgent nudge sent to {to}: {who}")
    return len(fresh)


def pull(clear=True):
    """The digest of everything queued; with clear, the queue is emptied (atomically: new reports keep landing)."""
    if not QUEUE.exists() or not QUEUE.read_text(encoding="utf-8").strip():
        return "[inbox] empty: nothing waiting."
    if not clear:
        return digest_text(queued())
    taking = INBOX / f"pulling-{time.time_ns()}.jsonl"
    C.replace(QUEUE, taking)  # appends after this go to a fresh queue.jsonl
    items = [json.loads(l) for l in taking.read_text(encoding="utf-8").splitlines() if l.strip()]
    text = digest_text(items)
    with (INBOX / "sent.jsonl").open("a", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it) + "\n")
    taking.unlink()
    st = load_json(STATE, {})
    st["last_pull"] = time.time()
    st["nudged"] = []
    STATE.write_text(json.dumps(st), encoding="utf-8")
    log(f"pulled {len(items)} items")
    prune()
    return text


def prune():
    """Keep inbox/done and sent.jsonl from growing forever."""
    cutoff = time.time() - KEEP_DONE_DAYS * 86400
    for f in DONE.glob("*.json"):
        if f.stat().st_mtime < cutoff:
            f.unlink()
    sent = INBOX / "sent.jsonl"
    if sent.exists() and sent.stat().st_size > 2_000_000:
        lines = sent.read_text(encoding="utf-8").splitlines()[-2000:]
        sent.write_text("\n".join(lines) + "\n", encoding="utf-8")


def drain_local():
    """Route the files agents (report.py) and the PR watcher dropped in inbox/new."""
    n = 0
    for f in sorted(NEW.glob("*.json")):
        try:
            m = json.loads(f.read_text(encoding="utf-8"))
            route(m.get("from") or "?", m.get("text", ""), m.get("at"), m.get("kind", "agent"))
        except Exception as e:
            log(f"bad inbox file {f.name}: {e!r}")
        C.replace(f, DONE / f.name)
        n += 1
    return n


def drop(sender, text, kind="agent"):
    """Write a message into inbox/new (used by report.py and the PR watcher)."""
    m = {"from": sender, "text": text, "kind": kind, "at": now().isoformat(timespec="seconds")}
    tmp = NEW / f".{uuid.uuid4().hex}.tmp"
    tmp.write_text(json.dumps(m), encoding="utf-8")
    C.replace(tmp, NEW / f"{time.time_ns()}-{uuid.uuid4().hex[:6]}.json")


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
    elif argv[0] == "status":
        items = queued()
        last = load_json(STATE, {}).get("last_pull")
        print(f"{len(items)} queued; last pulled {time.strftime('%H:%M', time.localtime(last)) if last else 'never'}")
        for it in items:
            print(f"- {it['at']} {it['from']} applied={len(it['applied'])} text={it['text'][:100]!r}")
    elif argv[0] == "pull":
        print(pull(True))
    elif argv[0] == "peek":
        print(pull(False))
    elif argv[0] == "route" and len(argv) >= 3:
        print(route(argv[1], argv[2]))
    else:
        sys.exit("see router.py --help")


if __name__ == "__main__":
    main(sys.argv[1:])
