# Changelog

The sidebar reads this file to show what's new when an update is available. Each release has a `## <version>` heading.

## 1.2.0 — 2026-12-20

- **Crew menu:** click the Crew chip in the sidebar footer. It shows your version and whether it's up to date,
  with **Check for updates** (checks GitHub right away), **Update to x.y.z** when there is one, token use for
  today, 7 days and 30 days, and links to the changelog and the repo.
- **Update notice:** an available update now turns the chip into "Crew • Update", instead of a separate chip
  that didn't fit narrow sidebars.
- **Sessions survive crashes:** each herdr tab is now tied to its Claude session. After a crash or restart,
  herdr brings every tab back running `claude --resume <its session>` with the same model and effort, instead
  of an empty shell. Workers started by `spawn.py` come back too. Quitting with `/exit` still closes a session for
  good. The updater adds the hooks. For sessions that were already running, run
  `python3 ~/orchestrator/scripts/resume.py backfill` once.
- **Fix:** the daily update check failed because herdr's `fetch` rejected an option. 1.0.0 and 1.1.0 never
  showed updates, so update this one with `python3 ~/.config/herdr-app/mods/crew-sidebar/kit/update.py`.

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
