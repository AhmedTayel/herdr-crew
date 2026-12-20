#!/usr/bin/env python3
"""Crew's own token use: what running the crew costs, apart from the work itself. Plain code, no model.

Reads Claude Code's transcripts (~/.claude/projects/**/*.jsonl; every reply carries its exact usage). Each read
starts where the last one stopped, so after the first catch-up a run only reads new lines. The relay runs it
once a minute. It writes ~/orchestrator/health/crew-usage.json, which the sidebar footer shows as "Crew N".

What counts as crew use:
  whole turns     every reply in a turn that crew started: /inbox (typed, or run by the model through the Skill
                  tool, from that reply on), the [inbox] nudge and pushed digests, /crew,
                  [reminder …] messages, the Sync button's /inbox, the Orchestrator/Lead start-up messages,
                  and the whole onboarding session
  inline calls    inside normal work, a reply whose only tool calls are crew scripts (report.py, board.py,
                  spawn.py, lead.py, router.py, reminders.py, tabs.py, setup.py): its output, plus its
                  result's size (~4 characters a token) as the input it adds later
Tokens = input + cache writes + output; cache reads are counted apart (cheaper, but they count toward limits).

  usage.py           update and print today / 7 days / all, by kind
  usage.py --reset   forget everything and count again from the transcripts of the last 7 days
Python 3.9+."""
import datetime, json, pathlib, re, sys, time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402

PROJECTS = pathlib.Path.home() / ".claude" / "projects"
STATE = C.HEALTH / "crew-usage-state.json"
OUT = C.HEALTH / "crew-usage.json"
BACKFILL_DAYS = 7
KEEP_DAYS = 31
MAX_BYTES = 40_000_000  # per run: a first catch-up spreads over a few runs instead of stalling the relay
SCRIPTS = re.compile(r"orchestrator[/\\](?:board|scripts|prs)[/\\](report|board|spawn|lead|router|reminders|tabs|reconcile)\.py"
                     r"|crew-sidebar[/\\]kit[/\\](setup|install)\.py")
KINDS = {"inbox": "Inbox pulls", "reminders": "Reminders", "onboarding": "Onboarding", "setup": "Starting Leads",
         "skill": "/crew skill", "report": "Reports", "board": "Board updates", "spawn": "Starting workers",
         "lead": "Lead registry", "other": "Other crew scripts"}


def turn_kind(text):
    t = text.strip()
    if "You are the Crew onboarder" in t:
        return "onboarding"
    if re.match(r"^(?:<command-name>)?/inbox\b", t) or t.startswith("[inbox") or "<command-name>/inbox" in t:
        return "inbox"
    if t.startswith("[reminder"):
        return "reminders"
    if re.match(r"^(?:<command-name>)?/crew\b", t) or "<command-name>/crew" in t:
        return "skill"
    if "of this Crew" in t and "lead.py register" in t:
        return "setup"
    return None


def prompt_text(msg):
    """The text of a real prompt (not a tool result), else None."""
    c = msg.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        texts = [b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text"]
        if texts and not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            return "\n".join(texts)
    return None


def crew_only_calls(content):
    """The script kind when every tool call in this reply is a crew script, else None."""
    calls = [b for b in content or [] if isinstance(b, dict) and b.get("type") == "tool_use"]
    if not calls:
        return None
    kinds = []
    for b in calls:
        m = SCRIPTS.search(json.dumps(b.get("input", {})))
        if not m:
            return None
        kinds.append(m.group(1) or "setup")
    k = kinds[0]
    return k if k in KINDS else "other"


def add(days, day, kind, fresh, cached):
    d = days.setdefault(day, {})
    e = d.setdefault(kind, [0, 0])
    e[0] += fresh
    e[1] += cached


def scan(state):
    files = state.setdefault("files", {})
    days = state.setdefault("days", {})
    cutoff = time.time() - BACKFILL_DAYS * 86400
    budget = MAX_BYTES
    if not PROJECTS.exists():
        return
    for f in sorted(PROJECTS.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime):
        st = f.stat()
        key = str(f)
        info = files.get(key)
        if info is None:
            if st.st_mtime < cutoff:
                continue
            info = files[key] = {"off": 0, "kind": None, "session": None, "ids": []}
        if st.st_size <= info["off"] or budget <= 0:
            continue
        pending = {}  # tool_use id -> kind, for counting the result's size
        with f.open("rb") as fh:
            fh.seek(info["off"])
            chunk = fh.read(min(st.st_size - info["off"], budget))
        end = chunk.rfind(b"\n") + 1  # only whole lines; the rest waits for the next run
        if end == 0:
            continue
        budget -= end
        info["off"] += end
        ids = set(info["ids"])
        for raw in chunk[:end].split(b"\n"):
            if not raw or (b'"usage"' not in raw and b'"type":"user"' not in raw):
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            msg = d.get("message") or {}
            day = (d.get("timestamp") or "")[:10] or datetime.date.today().isoformat()
            if d.get("type") == "user":
                text = prompt_text(msg)
                if text is not None and not d.get("isMeta"):
                    k = turn_kind(text)
                    if k == "onboarding":
                        info["session"] = "onboarding"
                    info["kind"] = info["session"] or k
                elif isinstance(msg.get("content"), list):
                    for b in msg["content"]:
                        if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("tool_use_id") in pending:
                            add(days, day, pending.pop(b["tool_use_id"]), len(json.dumps(b.get("content", ""))) // 4, 0)
                continue
            u = msg.get("usage")
            if d.get("type") != "assistant" or not u or msg.get("id") in ids:
                continue
            ids.add(msg.get("id"))
            fresh = (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0) + (u.get("output_tokens") or 0)
            cached = u.get("cache_read_input_tokens") or 0
            skill = next((b.get("input", {}).get("skill") for b in msg.get("content") or []
                          if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Skill"
                          and b.get("input", {}).get("skill") in ("inbox", "crew")), None)
            if skill and not info["kind"]:
                info["kind"] = "inbox" if skill == "inbox" else "skill"  # the model ran /inbox itself: the rest of the turn is crew's
            if info["kind"]:
                add(days, day, info["kind"], fresh, cached)
            else:
                k = crew_only_calls(msg.get("content"))
                if k:
                    add(days, day, k, u.get("output_tokens") or 0, 0)
                    for b in msg.get("content") or []:
                        if isinstance(b, dict) and b.get("type") == "tool_use":
                            pending[b.get("id")] = k
        info["ids"] = list(ids)[-50:]  # replies split over lines share an id; only recent ones matter
    for day in [d for d in days if d < (datetime.date.today() - datetime.timedelta(days=KEEP_DAYS)).isoformat()]:
        del days[day]
    for key in [k for k, v in files.items() if not pathlib.Path(k).exists()]:
        del files[key]


def totals(days, since):
    out = {"total": 0, "cached": 0, "by": {}}
    for day, kinds in days.items():
        if day >= since:
            for k, (fresh, cached) in kinds.items():
                out["total"] += fresh
                out["cached"] += cached
                out["by"][k] = out["by"].get(k, 0) + fresh
    return out


def tick():
    state = C.load_json(STATE, {})
    scan(state)
    C.write_json(STATE, state)
    today = datetime.date.today()
    rules = C.ROOT / "CREW.md"
    days = state.get("days", {})
    first = min(days) if days else today.isoformat()
    out = {"at": time.time(), "since": first, "labels": KINDS,
           "today": totals(days, today.isoformat()),
           "week": totals(days, (today - datetime.timedelta(days=6)).isoformat()),
           "month": totals(days, (today - datetime.timedelta(days=30)).isoformat()),
           "rules_tokens": len(rules.read_text(encoding="utf-8")) // 4 if rules.exists() else 0,
           "catching_up": any(pathlib.Path(k).exists() and pathlib.Path(k).stat().st_size > v["off"] + 1_000_000
                              for k, v in state.get("files", {}).items())}
    C.write_json(OUT, out)
    return out


def show(out):
    for name in ("today", "week", "month"):
        t = out[name]
        by = ", ".join(f"{KINDS.get(k, k)} {v:,}" for k, v in sorted(t["by"].items(), key=lambda kv: -kv[1]))
        print(f"{name:<6} {t['total']:>10,} tokens (+{t['cached']:,} cache reads)  {by}")
    print(f"CREW.md adds ~{out['rules_tokens']:,} tokens to each herdr session's context" + ("; still catching up" if out["catching_up"] else ""))


if __name__ == "__main__":
    if "--reset" in sys.argv:
        STATE.unlink(missing_ok=True)
    show(tick())
