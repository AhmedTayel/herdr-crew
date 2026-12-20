#!/usr/bin/env python3
"""The crew's one background loop. Run it in its own herdr tab:  python3 ~/orchestrator/scripts/relay.py

Every 5 seconds: route what agents and the PR watcher dropped in ~/orchestrator/inbox/new (board lines are
applied at once, the rest queues for the Orchestrator's /inbox), and nudge the Orchestrator once per URGENT item.
Every minute: the reconciler (board stages from PRs and herdr, Lead labels), due reminders, and the crew token meter
(board/usage.py: what running the crew cost, from Claude Code's transcripts).
Each loop writes ~/orchestrator/health/relay.json for the sidebar's health light. Plain Python: no model, no tokens.
Log: ~/orchestrator/inbox/relay.log"""
import os, pathlib, sys, time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "board"))
import common as C  # noqa: E402
import reconcile, reminders, router, usage  # noqa: E402,E401

EVERY = 5


def allow_me():
    """Only the board owner (first word of board/owner) and its delegates may write boards: add this tab."""
    me, owner = os.environ.get("HC_TERMINAL_ID"), C.BOARD_DIR / "owner"
    if not me or not owner.exists():
        return
    words = owner.read_text(encoding="utf-8").split()
    if words and me not in words:
        owner.write_text(" ".join(words[:1] + [me]) + "\n", encoding="utf-8")  # one relay at a time: replace any old delegate


def main():
    allow_me()
    C.log("relay", "relay started")
    print("crew relay running: inbox router every 5s, reconciler + reminders every minute. Ctrl+C stops.", flush=True)
    last_minute = 0.0
    code = C.CodeWatch()
    while True:
        code.check()
        error = None
        try:
            allow_me()  # the Orchestrator may register after the relay started
        except Exception:
            pass
        try:
            n = router.drain_local()
            router.flush()
            if n:
                print(f"{time.strftime('%H:%M:%S')} routed {n}", flush=True)
        except Exception as e:
            error = repr(e)[:200]
            C.log("relay", f"router error {error}")
        if time.time() - last_minute >= 60:
            last_minute = time.time()
            for name, job in (("reconcile", reconcile.tick), ("reminders", reminders.tick), ("usage", lambda: None if usage.tick() else None)):
                try:
                    for c in job() or []:
                        print(f"{time.strftime('%H:%M:%S')} {c}", flush=True)
                except Exception as e:
                    error = error or f"{name}: {e!r}"[:200]
                    C.log("relay", f"{name} error {e!r}")
        C.heartbeat("relay", "Inbox router", EVERY, error=error)
        time.sleep(EVERY)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
