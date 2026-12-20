# Changelog

The sidebar reads this file to show what's new when an update is available. Each release has a `## <version>` heading.

## 1.1.0 — 2026-12-20

- **Ticket pills:** ticket keys on the board, and ticket group names in the PR panel, open the ticket in your
  browser. Set `ticket_url` in `~/orchestrator/config.json`, for example
  `"https://linear.app/<workspace>/issue/{id}"`, or a map by key prefix.
- **Inbox count:** the board no longer shows one message when the inbox is empty.
- **CREW.md:** a new section on when to start a helper agent and when to do the work yourself.

## 1.0.0 — 2026-12-20

- First release: the Leads dock, the board, the PR panel, the inbox router and the onboarding Lead.
- **Updates:** once a day the sidebar checks GitHub for a newer Crew. If there is one, the footer shows a
  "Crew update" chip. Clicking it runs the updater in a tab, without an AI agent. The relay and PR watcher
  restart themselves on new code.
- Crew token meter in the footer.
- Windows (native and WSL), macOS and Linux.
