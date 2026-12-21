# Crew

> **Already installed?** If `mods/crew-sidebar/mod.json` already exists in this herdr home with
> `"repo": "AhmedTayel/herdr-crew"`, don't add a second copy or rename anything. Update it in place instead:
> `python3 <herdr home>/mods/crew-sidebar/kit/update.py` (`python` on native Windows). The updater asks first and
> backs up everything it replaces.

A herdr window for running a team of coding agents: Herdr's own layout, plus an Agents sidebar that shows
standing agents ("Leads") in a dock at its bottom, with each Lead's workers grouped under it in the list. Two panels on the right show the
Orchestrator's status board and your pull requests. Plain scripts keep both panels current, so the agents
spend tokens on the work, not on reporting status.

![Crew](preview.png)

## What you see

Left to right:

1. **Sidebar**, 268px, resizable, foldable to a rail (Herdr's `sheet-side`, cloned as `crew-sidebar`):
   - Top row, 46px: search/palette field and the fold button (just the fold button under macOS window lights).
   - **Spaces** (upper half): Herdr's space list, unchanged.
   - **Agents** (lower half). Heading "Agents N". One folding group per Lead that has workers. The header
     has a 16px mascot (click: focus the Lead), the Lead's name (red when a worker needs you), the worker
     count, and a chevron. Under it, the workers (core `parent`, else label `spawned_by`) are 26px rows with
     tree lines; workers they started nest further. Groups with a worker that needs you sort first and can't
     fold. Then **Other**: every agent without a Lead, in Herdr's priority order or grouped by space.
   - **Leads dock**, above the footer: a block that resizes itself to its rows (66px per row, 58px per tile;
     icons only, stacked, in the rail). One tile per Lead from `~/orchestrator/leads.json` plus live
     `lead=` terminals, in a fixed role order: a 38px rounded tile with a 30px mascot and the name below
     in 10.5px.
     - working: bobs 2px (native `.loop("top", 0→-2, 1400ms)`) with a `working` ring
     - needs you (itself or a worker): a `blocked` ring and a 14px "!" badge, no bob
     - idle/done: mascot at 0.6 opacity
     - not running: 0.35 opacity and a ×
     - a small worker-count badge shows when it has workers
     Hover: a tooltip with its workers first (each with status), then its own status and time, then its
     board row (ticket · stage · note). Hover and click also highlight its group in the list (shared
     `crew.leadHover` / `crew.leadFocus`). Click: focus its tab, or start it again when it isn't running
     (`claude --resume` from `tabs-snapshot.json` when there is one, else a fresh `claude`, told to
     `lead.py register` itself).
   - Footer, 32px, hairline on top: machine picker on the left. On the right: a 7px **health light**
     (green when the relay, PR watcher and reconciler beat recently, red when one is stale or reports an
     error, with a tooltip listing each), a **Claude usage meter** (26×5px bar plus the weekly %; green
     below 70, `working` color to 90, `blocked` above; tooltip with weekly and 5-hour resets), and settings.
2. **Work area**: Herdr's `main` layout unchanged (tabs row 46px, panes, Files/Changes panel 368px).
3. **Board**, 320px (220–560, resizable), `chrome` background, 12.5px text:
   - Header: board title with a chevron (click: a menu of boards with "N need you" and open counts, ✓ on
     the shown one), open count, a red 6px dot when another board has needs-you rows, "updated Nm ago".
     Second line: "Kept by the Orchestrator", plus an **Inbox N · Sync** pill when messages wait (red border
     when one is URGENT). Sync types `/inbox` into the Orchestrator's tab (`hc send <board/owner> /inbox`) and
     reads "Sent" for 5s. A › button folds the panel to a 40px rail: ‹, a layers icon, the open count, a red
     needs-you count, and ✉N. Click the rail to open it again at the remembered width.
   - Body: foldable stage groups in the configured order: **Needs you** first, the pipeline stages, side
     stages (Blocked, Standing by), and the done stage last, dimmed. Rows (px 8, py 5, radius 7) show a live
     mark (spinner = working, "!" = blocked, filled dot = done, ring = idle, × = no tab), the agent's app icon,
     its name, the ticket, an "agent gone" pill, a machine pill, and the age in the stage. Below that is **one**
     truncated line: the question (the text after "NEEDS YOU:") in `blocked` for Needs you rows, else the
     note. The full text is in the tooltip. Below that, the row's **PR chips**: `repo#N` with ✓/✗/●/○ and a
     border in the verdict's color. The tooltip has the title, verdict, branches and approvals; click opens it.
4. **PRs**, 320px (40–560; › folds it to a rail with the open count, ✓ready and ✗needs-a-fix): header "PRs · <board title> N", "N ready", "checked Nm ago" (red when the watcher is
   over 5 minutes stale), ↻ refresh, and a line saying whether GitHub pushes or it polls. Verdict groups in
   this order: Ready to merge, Needs approval, Changes requested, Checks failing, Conflicts, Checks running,
   Behind base, Blocked, Checking, Draft, Merged, Closed (the last two folded). A row shows repo#number,
   ticket, age, title, the verdict detail, chips "✓ 1/2" and "checks green/red/running", "→ base", and the agent
   with an "open tab" link. A **By ticket / By status** switch (default by ticket, remembered) groups PRs
   under their ticket (with the agent's name, colored by the worst open verdict, finished tickets last) or
   by verdict in the order above. Every group folds.

Settings > Look adds two switches: **Board panel** and **PR panel**.

## How it behaves

- First show: unless `~/orchestrator/crew-setup.json` says `done`, the sidebar footer shows a **Set up Crew**
  chip (accent text on `hover` background, 22px), next to the health light. The very first time (localStorage
  `crew.onboard.launched`), the sidebar also opens a focused tab "Crew onboarding" running
  `claude --model sonnet` with a first message pointing to `kit/ONBOARD.md`. If `claude` is missing, the tab
  says so and drops to a shell. Clicking the chip focuses the onboarder, or opens it again. The onboarder labels
  itself `lead=onboarder` (a Lead card "Crew onboarding"). It runs `kit/setup.py check`, asks one batch of
  questions, runs `kit/install.py` with the chosen flags, opens the Orchestrator, relay and PR watcher tabs,
  and runs `setup.py done`. That file write removes the chip.

- Agent statuses come from herdr: working = spinner in `working` color, blocked = "Needs you" chip in
  `blocked`, done = filled `done` dot, idle = hollow ring. A Lead's mascot tile rings in the same colors.
- Click a Lead card or a board row: focuses that agent's pane. Click a mascot: fold or show its workers.
- Right-click board rows: select them. The PR panel then shows only their PRs ("Only: …", "clear").
- Board title menu: picks the board shown. The choice is written to `~/orchestrator/board/active`, and the PR
  panel follows it.
- PR row click: opens the PR in the browser. ↻ pokes the watcher to check GitHub now.
- Both panels redraw on file changes (`watchFolder`) and re-render ages every 30–60s. They never poll a model.

### The scripts behind it (`~/orchestrator`, Python 3.9+, no model calls)

- `board/board.py`: the only writer of `board/boards/<name>.json`, refused unless the tab is the owner
  (`board/owner`, first word) or its delegate (the relay). It writes `stages` into each board and
  `board/index.json` (the board names) so the panel never runs a program.
- `scripts/report.py "<line>"`: what agents run instead of messaging the Orchestrator. It drops a file in
  `inbox/new`.
- `scripts/relay.py`: one tab, one loop. Every 5s the **inbox router** applies `stage: … | ticket | note`
  and `pr: <url> | ticket` lines to the board and queues everything else in `inbox/queue.jsonl`. It sends the
  Orchestrator one line per URGENT item, nothing else. Every 60s it runs the **reconciler** and **reminders**.
- `board/reconcile.py`: moves rows forward from facts. PR state comes from `prs/state.json`, mapped by
  config `pr_open`/`merged_into`, and only when the row's agent is not working. Rows get Needs you while their tab
  waits on a prompt, and "agent gone" when the tab closed. Lead labels are restored from `registry/`.
- `prs/prs.py watch`: one GraphQL query per check through `gh`. It covers the PRs on board rows plus your
  open PRs naming a board ticket. It caches branch rules for an hour, listens on 127.0.0.1:8787 for the refresh
  button and `gh webhook forward`, and queues verdict changes to the inbox.
- `board/router.py pull` (the `/inbox` skill): one digest of everything queued. Already-applied board updates
  are listed so they're not redone, and repeats are folded (latest line per row and per PR). It is cut at
  8000 characters.
- `scripts/lead.py register <role>`, `scripts/tabs.py save|restore`, `board/reminders.py`.
- `kit/orchestrator/CREW.md`: the rules for every Claude session in herdr. `install.py --rules` @imports it from
  `~/.claude/CLAUDE.md`. `scripts/spawn.py` starts helpers with `hc run --bg` from the parent's tab (core
  `parent`, plus labels `spawned_by`/`crew.parent`, and `herdr.space` with `--tab`) and a brief file with
  a reporting footer. `scripts/guard.py` is a PreToolUse hook (`install.py --hooks`) that denies the
  Agent/Task tool when `HC_TERMINAL_ID` is set, so no agent is invisible to herdr. Overrides: a description
  starting `[override: <reason>]` (logged to `inbox/guard.log`), env `CREW_ALLOW_SUBAGENTS=1`, or config
  `allow_subagents: true`.
- `scripts/resume.py`: SessionStart/SessionEnd hooks (also `install.py --hooks`, and `--upgrade` when the guard
  hook is there). Herdr's core brings back a lost "kept" terminal with the resume command its program last
  reported over OSC 7577 (the Program Resume Protocol), or with a bare shell. On SessionStart the hook finds its
  claude process (`~/.claude/sessions/<pid>.json`), then writes
  `ESC ] 7577 ; pid=<claude pid>:time=<unix s>:argv=<b64>,<b64>…:cwd=<b64>:mac=<sha256(body:$OSC7577_TOKEN)> ESC \`
  to that process's tty (Windows: `CONOUT$`), with argv `claude --resume <session>` plus its `--model`/`--effort`
  flags. SessionEnd clears the record only after `/exit`, Ctrl-D or logout. `spawn.py` passes `--keep`, so workers
  come back too. `resume.py backfill` reports the sessions already running, reading each one's token with
  `ps eww` (macOS) or `/proc` (Linux).

## Built from

- `layouts/crew.json`: Herdr `main` 0.1.20 with every `sheet-side` block switched to `crew-sidebar`
  (`props.part`: `top`, `spaces`, `agents`, `dock`, `foot`; `sidebar-dock` sits between the lists and the footer). Two columns are appended to the root row:
  `board` (block `board-body`, mod `crew-board`) and `prs` (block `prs-body`, mod `crew-prs`), each
  `px 320, min 40, max 560, resizable`. Root `options` add the switches `board_panel` and `prs_panel`, whose
  `off` sets `hidden: true` on `board` / `prs`.
- `mods/crew-sidebar`: a `sheet-side` clone. `agents.js` groups the list by Lead (`LEADS` table: key,
  name, tagline) and the mascots in `leads/<role>.svg` (28×28, built on Herdr's Claude icon). `lead.svg`
  is the fallback. `dock.js` draws the Leads dock. `main.js` adds `watchHealth` (`~/orchestrator/health/{relay,prs,reconcile}.json`, each
  `{at, every, name, error}`, stale after `max(3×every, 120s)`) and `watchUsage` (`~/.claude/usage/usage.json`).
- `mods/crew-board`, `mods/crew-prs`: views using `readTextFile`, `writeTextFile` (the board choice),
  `watchFolder`, `agents()`, `run("pane.focus")`, `shared`/`setShared("board.prFilter")`, and
  `window().platform`. Shipped assets used: `mods/workspace-chrome/{spinner,chevron-down,chevron-right}.svg`.
- Programs run: `crew-prs` runs `curl` (refresh) and `open`/`xdg-open`/`rundll32` (open a PR) on click only.
  The scripts run `hc` and `gh`, plus `osascript`/`notify-send` for reminders.
- `kit/orchestrator/board/usage.py`: the footer's Crew chip. It runs once a minute in the relay.
  - **Source:** it reads Claude Code's transcripts incrementally, from saved byte offsets, at most 40 MB a run.
  - **Whole turns that count:** turns started by `/inbox`, the inbox nudge or a pushed digest, `/crew`, reminders,
    Lead start-ups, and the whole onboarding session. A turn where the model ran the inbox skill itself counts too.
  - **Single replies that count:** inside normal work, a reply whose only tool calls are crew scripts, plus the
    size of what those scripts returned.
  - **Output:** `health/crew-usage.json`, by day and kind, kept for 31 days.
- `kit/claude/statusline_usage.py`: a Claude Code status line hook that saves `rate_limits` for the meter,
  then runs your own status line (its command kept in `~/.claude/usage/statusline-next.json`).
- `kit/claude/skills/inbox`, `kit/claude/skills/crew`: Claude Code skills for the Orchestrator and the agents.
- The kit (`orchestrator/`, `claude/`, `install.py`, `setup.py`, `ONBOARD.md`) lives in
  `mods/crew-sidebar/kit/`, because herdr's "add a layout" copies only `layouts/` and `mods/`. `setup.py`
  (self-contained Python) does every check in code: tools on PATH, `gh auth`, installed files against the
  kit, the CLAUDE.md import, the hook, the status line, a live owner, fresh relay/PR heartbeats. The
  onboarder reads one short list instead of exploring. `crew-sidebar/main.js` adds `watchSetup`,
  `startOnboarding` (`run("tab.new", {name, folder, argv, task?, focus})`) and `setupChip`.

## Updates

- `mods/crew-sidebar/mod.json` carries `version` and `repo`.
- **Update logic:** it lives in `crew.js`, shared by the footer and the Crew menu popup.
  - `checkForUpdate(force)` fetches the repo's raw `mod.json`: once a day, or right away when forced.
  - When the remote version is newer, it also fetches `CHANGELOG.md` and keeps the `## <version>` sections above
    the installed one.
  - It stores `{at, latest, notes, error}` in localStorage and shared state `crew.update`, so every view updates.
  - Herdr's `fetch` takes only method, headers and body, so it has no cache option.
- **The Crew chip:** shows today's crew tokens. When an update exists, it shows "Crew • Update" in the accent
  color instead. Click opens `openOverlay({mod: "crew-sidebar", kind: "popup", props: {menu: "crew"}})`, which
  renders `CrewMenu`:
  - version and status (up to date, checked when; or the new version with three changelog bullets)
  - Update to x.y.z, Check for updates, What's new, Open on GitHub
  - token use from `health/crew-usage.json`
  - `update_check: false` in config.json stops only the daily check
- **The updater:** clicking the chip opens a tab running `kit/update.py`:
  1. downloads the main branch as a zip from codeload.github.com
  2. lists the files that change and asks
  3. backs up the layout and mods to `<herdr home>/.crew-backup/<time>/`
  4. overwrites the mod folders in place and removes files the new version dropped
  5. runs the new `kit/install.py --upgrade`, then `herdr-app check` on each mod
- **Restarts:** `common.CodeWatch` makes the relay and PR watcher re-exec themselves once their code files
  have been unchanged for 10 seconds after a change.

## Watch out

- The sidebar contacts GitHub once a day (`raw.githubusercontent.com`) for the update check.
- **Windows and macOS alike.** Everything outside the mods is Python 3.9+ with no shell scripts:
  - installers, `setup.py`, and the status line hook
  - file I/O is UTF-8 explicitly, and output is reconfigured to UTF-8
  - file replaces retry while another process holds the file
  - `settings.json` hooks and the status line call the exact interpreter (`sys.executable`) by quoted
    forward-slash path, which works in bash, Git Bash and cmd
  The mods open URLs with `open`/`xdg-open`/`rundll32`. The onboarder starts `claude` directly on native
  Windows and through `sh -c` elsewhere. With WSL (`settings().wsl`), it gets the kit as a `/mnt/<drive>/…`
  path, because `appHome()` stays on Windows. Docs say `python3`; on native Windows that's `python`.

- Everything reads `~/orchestrator`. Mods can't read environment variables, so the folder is fixed.
- The board panel needs `board/index.json`. A board made by hand won't show until `board.py` saves once.
- `board.py` refuses writes from tabs other than the owner and the relay. Run `lead.py register orchestrator`
  in the Orchestrator's tab and start `relay.py` after that (it adds itself as delegate).
- Leads must be registered again after a restart if their addresses changed (`lead.py register <role>`).
  `lead.py relabel` is for when they didn't change.
- `tabs.py` and the reminders' "is the input empty" check read Claude Code's `❯` prompt. They only know
  Claude Code tabs.
- The PR watcher only lists PRs authored by the `gh` account. Others' PRs that agents review stay off.
- Herdr's `check` warns "a reload stranded script tasks" for both panels. That's the check reloading
  `watchFolder` loops, not a bug.

## Done when

- On a fresh home, switching to the layout opens "Crew onboarding" once, and the footer shows Set up Crew.
  After the onboarder runs `setup.py done`, the chip goes away.

- `herdr-app check` passes for the three mods, and `layout.switch crew` shows sidebar, work area, Board and PRs.
- In a tab: `lead.py register orchestrator` makes it a Lead card with the orchestrator mascot.
- `board.py set ENG-1 --agent demo --stage Working` adds a row under Working within a second.
- `report.py "stage: In review | ENG-1 | PR open"` from another tab moves the row with relay.py running, and
  `router.py pull` lists it under ALREADY APPLIED.
- A message with URGENT shows the Inbox pill with a red border and nudges the Orchestrator once.
- With `prs.py watch` running, the PR panel says "checked <1m ago" and the health light is green.
  Stopping the relay turns it red within 2 minutes.
- Settings > Look > Board panel off hides the board column.
- `spawn.py t1 --agent echo "hi"` from a Lead's tab: `hc get t1` shows `parent` = the Lead, the row nests
  under the Lead card, and the Lead's tab gets an exit note. In a herdr tab with `--hooks`, the Agent tool
  is refused with the spawn.py hint.
