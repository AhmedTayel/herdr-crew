# Crew: a herdr layout for running a team of Claude Code agents

![Crew](preview.png)

Crew is [herdr](https://herdr.dev)'s own layout plus three panels:

- **Leads dock**: standing agents sit in a dock at the bottom of the sidebar, each shown as an icon with its name.
  A Lead that is working moves slightly. Hovering shows its workers. The agent list groups each Lead's workers
  under it.
- **Board**: what every agent is doing, grouped by stage, with a Needs you section at the top.
- **PRs**: your pull requests with approvals, checks and a merge verdict.
- **Sessions survive crashes**: each tab is tied to its Claude session. If herdr or your machine crashes, every
  tab comes back running `claude --resume <its session>` with the same model and effort. A session you quit
  with `/exit` stays closed.
- **Ticket links**: ticket keys such as `ENG-12` on the board, and ticket group names in the PR panel, are pills
  that open the ticket in your browser. Set where tickets live in `~/orchestrator/config.json`:
  `"ticket_url": "https://linear.app/<workspace>/issue/{id}"`. For Jira, use `"https://<site>.atlassian.net/browse/{id}"`.
  To use different trackers by key prefix: `{"ENG": "…/{id}", "*": "…/{id}"}`.

The footer has a health light for the background scripts and a Claude usage meter.

## Built to spend few tokens

The panels and scripts never call a model. Model turns go to the work itself:

| Usual habit | What Crew does instead |
|---|---|
| Agents message the Orchestrator for every status change, and each message costs it a turn | `report.py "stage: … \| ticket \| note"` goes to a file, and plain code applies it to the board. The Orchestrator isn't involved |
| The Orchestrator reads each message as it arrives | Messages wait in a queue. `/inbox` pulls **one** digest when the Orchestrator chooses. Already-applied updates are listed so they're not redone, repeats are folded, and the digest is capped at 8000 characters |
| Agents report review/CI/merge progress | The reconciler moves rows forward from the PR state on GitHub. Agents never report it |
| Someone polls tabs with `hc read` to see who's stuck | herdr's status shows up on the board: a tab waiting on a prompt goes to Needs you, and a closed tab shows "agent gone" |
| Checking PRs by asking an agent | `prs.py` makes one GraphQL query a minute (or on a GitHub webhook), with branch rules cached |
| Pasting long briefs into chats, which are paid for again every turn | Briefs go in `~/orchestrator/briefs/`, and the task is a one-line pointer (see the `crew` skill) |
| Reminders that interrupt a busy agent | Reminders type into a Lead's tab only when it's idle with an empty input |

The only push into the Orchestrator's chat is a one-line nudge for a message marked URGENT.

## Install

The footer's **Crew** chip shows today's tokens spent running Crew itself: inbox pulls, reports, board updates,
Lead start-ups, onboarding. The work agents do is not counted. Click it for 7 and 30 days and the main kinds. The relay counts
this from Claude Code's transcripts with plain code; `python3 ~/orchestrator/board/usage.py` prints the same numbers.

Works on **macOS, Linux and Windows** (native or WSL). Needs herdr (with `hc` on PATH), Claude Code, Python 3.9+, and the GitHub CLI `gh` (logged in) for the PR panel.

Add it like any herdr layout: ask your agent to add `herdr.dev/layouts/<you>/crew`, or copy `layouts/crew.json`
and the three `mods/` folders into `~/.config/herdr-app`. Then switch to it (`Ctrl+Shift+L`).

**The first time the layout is shown, it opens a "Crew onboarding" tab**: a Claude Code Lead (Sonnet) that
sets everything up with you. It runs a check script (`setup.py check`, plain code, so few tokens) and asks
**one** batch of questions. Then it installs the scripts and skills, wires the rules, hook and usage meter you
chose, opens the Orchestrator, relay and PR watcher tabs, and marks setup done. Until then, the sidebar
footer shows **Set up Crew** to reopen it. It never replaces files you already have without asking.

The setup kit ships inside `mods/crew-sidebar/kit/`, so it travels with the layout. It holds the scripts,
skills, installer, `setup.py` and the onboarder's brief `ONBOARD.md`. To do it all by hand instead:

```sh
git clone https://github.com/<you>/herdr-crew && cd herdr-crew
python3 install.py --rules --hooks --statusline   # layout + mods into herdr, then the kit; --upgrade replaces differing files (with backups)
python3 ~/.config/herdr-app/mods/crew-sidebar/kit/setup.py check
# Windows: the same with `python` instead of `python3`
```

The installer never touches your data (boards, inbox, registry, config) and backs up every file it edits.

**What runs programs:** `crew-sidebar` opens the onboarding tab (`claude`) once on first show and when you
click Set up Crew. `crew-prs` runs `curl` to 127.0.0.1 (refresh) and your URL opener (open a PR) on click.
The scripts run `hc` and `gh`.

## Rules every agent follows

`~/orchestrator/CREW.md` is the instruction file for every Claude Code session in a herdr tab: how to start
helper agents, how to report, and what Leads do. `install.py --rules --hooks` makes it binding:
- `--rules` adds `@~/orchestrator/CREW.md` to `~/.claude/CLAUDE.md`, so every session loads it. Outside herdr
  the file tells the agent to ignore it.
- `--hooks` adds a PreToolUse hook (`scripts/guard.py`) that blocks Claude's built-in subagents (Agent/Task)
  inside herdr. Herdr can't see those, so every helper must be a herdr terminal. Overrides:
  - one call: the agent starts the Agent tool's description with `[override: <reason>]` (allowed and logged to
    `~/orchestrator/inbox/guard.log`)
  - one tab: `CREW_ALLOW_SUBAGENTS=1`
  - everywhere: `"allow_subagents": true` in `config.json`
- `--hooks` also adds SessionStart and SessionEnd hooks (`scripts/resume.py`). They tell herdr how to resume
  each tab's session after a crash. Sessions that were already running when you installed: run
  `python3 ~/orchestrator/scripts/resume.py backfill` once (macOS and Linux). `resume.py show` lists each
  tab and its session.

Agents start helpers with `spawn.py`. That makes the helper a child of the tab that started it (`hc run --bg`
from that tab, plus `spawned_by`/`crew.parent` labels), so it nests under its Lead in the Agents sidebar,
its exit is noted in the Lead's tab, and it ends with the Lead:

```sh
spawn.py fix-login --cwd ~/code/app --model sonnet "Fix ENG-12: … Read src/auth/*.ts first."
spawn.py docs --tab --brief-file ~/notes/docs-task.md      # --tab: a visible tab, still nested
```

The brief goes to `~/orchestrator/briefs/<name>.md` with a footer saying whom to report to and how. Workers of
the Orchestrator use `report.py`; workers of other Leads report to their Lead with `hc send`.

## Updates

Herdr copies a shared layout once and never updates it, so Crew checks for updates itself:
- **The Crew chip:** in the sidebar footer, it shows today's tokens spent running Crew. Click it for the Crew
  menu: the installed version and whether it's up to date, **Check for updates**, **Update to x.y.z** when there
  is one, token use for today, 7 days and 30 days, and links to the changelog and the repo.
- **Daily check:** once a day the sidebar reads `mods/crew-sidebar/mod.json` from this repo on GitHub. It is one
  small request, uses no tokens, and sends nothing about you. When a newer version exists, the chip turns into
  **Crew • Update**.
- **Updating:** runs `kit/update.py` in a tab, a plain script with no agent and no tokens. It lists the files
  that change and asks first. Then it backs up your layout and mods to `~/.config/herdr-app/.crew-backup/<time>/`
  and installs the new version.
- **After an update:** the relay and PR watcher restart on the new code by themselves.
- **Turning it off:** set `"update_check": false` in `~/orchestrator/config.json` to stop the daily check.
  **Check for updates** still works.

To update by hand: `python3 ~/.config/herdr-app/mods/crew-sidebar/kit/update.py`.

**Releasing** (for the maintainer): bump `version` in `mods/crew-sidebar/mod.json`, add a `## <version>`
section to `CHANGELOG.md`, and push to `main`.

## Suggested Leads

A Lead is a standing Claude tab with one job. The onboarder offers these, and you can start more at any time with
`python3 ~/.config/herdr-app/mods/crew-sidebar/kit/setup.py start-lead <role>`:

| Lead | Job |
|---|---|
| Orchestrator | plans the work, hands it out, owns the board (always) |
| Reviewer | reviews pull requests before they merge |
| Tester | tests changes once they are deployed |
| Advisor | answers approach and design questions before agents build |
| Release manager | cuts and ships releases |
| Bodyguard | watches for security risks |
| Resource manager | watches machine load, open agents and Claude usage |

Any other role works too: in its own tab, a Claude session runs `lead.py register <role>` and appears in the dock
with a generic icon.

## Daily use

```sh
# the Orchestrator (only it, and the relay, may write boards)
board.py set ENG-12 --agent "fix login" --address t14 --ticket ENG-12 --stage Working
board.py set ENG-12 --needs-you --note "OK to drop the old column?"
board.py new-board side --title "Side projects";  board.py move ENG-12 --to side
/inbox                                  # in Claude: pull the digest and act on it

# every agent
report.py "stage: In review | ENG-12 | PR open"
report.py "pr: https://github.com/owner/repo/pull/7 | ENG-12"
report.py "Done: fixed, tests green. One question: …"

# housekeeping
tabs.py save / tabs.py restore          # around a restart
reminders.py add 2026-12-23T10:00 reviewer "Review the stale PRs" --weekly
```

The scripts are in `~/orchestrator/{board,prs,scripts}`. Each one has `--help`.

## Configure

Copy `~/orchestrator/config.example.json` to `config.json` and keep only what you change:
- `stages`: the pipeline (the last one counts as done)
- `merged_into`: which base branch means which stage
- `pr_open`: which stage an open PR means
- `github_org`, `min_approvals`, the watcher's poll and port, and the digest size

Settings > Look has switches to hide the Board and PR panels.

## Files

```
layouts/crew.json                 the window
mods/crew-sidebar/                spaces + agents with Leads, health light, usage meter
mods/crew-board/                  the status board panel
mods/crew-prs/                    the PR panel
mods/crew-sidebar/kit/            the setup kit that travels with the layout:
  ONBOARD.md, setup.py              the onboarding Lead's brief and its check/setup script
  install.py                        installs the kit (--rules --hooks --statusline --upgrade)
  orchestrator/                     -> ~/orchestrator: board/, prs/, scripts/, CREW.md, config.example.json
  claude/                           -> ~/.claude: skills inbox + crew, usage status line
install.py                        layout + mods into herdr, then the kit (for git clones)
RECIPE.md                         the brief to rebuild it from scratch
```

