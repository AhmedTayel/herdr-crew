---
name: inbox
description: Orchestrator only. Pull the Orchestrator's inbox digest (reports from Leads, workers and the PR watcher that the crew's inbox router queued) and clear it, then act on each message. Use when the user types /inbox, says "check the inbox", "what came in", or when an "[inbox] URGENT" nudge arrives.
---

# inbox

Reports are not pushed into your chat. The inbox router (the relay tab) applies `stage:` / `pr:` lines to the
boards itself and queues the rest. Pull it in one step:

```bash
python3 ~/orchestrator/board/router.py pull
```

(`peek` instead of `pull` looks without clearing. On Windows, not WSL: `python` instead of `python3`.) If it prints `[inbox] empty`, say so in one line and stop.

- **Board updates ALREADY APPLIED**: don't redo them. Fix one only if it is wrong (`board.py set <id> --board <name> ...`).
- **Messages for you**: answer, decide, or update the board where the router could not. One reply per agent:
  `hc send <address> "..."`. Repeats are already folded: act on the line you see, not on history.
- Anything that needs the user: `board.py set <id> --needs-you --note "..."`, and one short line in your answer.

End with one short summary: how many messages, what you did, what waits on the user.
Pulled items stay in `~/orchestrator/inbox/sent.jsonl` if you must look one up again.
