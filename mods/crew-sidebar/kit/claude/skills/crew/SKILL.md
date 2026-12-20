---
name: crew
description: How to run several Claude Code agents in herdr with the crew layout - the Orchestrator's status board, the inbox router, reports from agents, Leads, and the PR watcher - while spending as few tokens as possible. Use when the user says orchestrator, board, "start an agent/worker", "what's running", "what needs me", or when you are a worker told to report with report.py.
---

# crew

The binding rules are in `~/orchestrator/CREW.md`: read it first. Start helpers only with
`~/orchestrator/scripts/spawn.py` (never the Agent/Task tool), so they nest under you.
Everything lives in `~/orchestrator`. On Windows (not WSL), type `python` wherever this says `python3`. The sidebar panels only read files; plain Python keeps them current.
Models are only spent where judgment is needed.

## Roles
- **Orchestrator**: one Claude tab. It owns the boards: `python3 ~/orchestrator/scripts/lead.py register orchestrator` once per tab.
- **Leads**: standing agents (reviewer, tester, advisor...): `lead.py register <role>` in their own tab.
- **Workers**: short-lived agents the Orchestrator or a Lead starts with `spawn.py <name> --cwd <repo> "<brief>"`.
- **Relay tab**: `python3 ~/orchestrator/scripts/relay.py` (inbox router + reconciler + reminders).
- **PR watcher tab**: `python3 ~/orchestrator/prs/prs.py watch` (needs `gh` logged in).

## Orchestrator
- Start a worker with `spawn.py`: it saves the brief to `~/orchestrator/briefs/<name>.md` and passes a one-line
  pointer as the task. Long briefs pasted into chats are paid for again on every turn of that chat.
  Then: `python3 ~/orchestrator/board/board.py set <id> --agent <name> --address <tNN> --ticket <T> --stage Working`.
- Read reports with `/inbox` when you choose to, not on every message. Board lines never need you.
- Don't poll workers with `hc read`; the board and the inbox already say what they are doing.
- Needs-you items: `board.py set <id> --needs-you --note "<the question>"`. `board.py --help` for the rest.

## Every agent (put this line in each brief)
Report only with `python3 ~/orchestrator/scripts/report.py "<line>"`, never `hc send` to the Orchestrator:
- `stage: <stage> | <ticket> | <short note>`  when your stage changes (`board.py stages` lists them)
- `stage: Blocked | <ticket> | NEEDS YOU: <question>`  when you need the user
- `pr: <url> | <ticket>`  when you open a PR
- anything else as plain text, one message with everything, when you finish or are stuck; `URGENT` only if it can't wait.
You do not need to report PR progress (review, checks, merge): the reconciler moves your row from the PR itself.
