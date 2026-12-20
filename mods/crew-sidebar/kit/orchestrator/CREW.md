# Crew rules (every Claude Code session in a herdr tab)

These rules apply only when `$HC_TERMINAL_ID` is set (you run in herdr). Otherwise ignore this file.
On Windows (not WSL), type `python` wherever this says `python3`.

## When to start a helper
A new agent costs 15–30k tokens before it does anything: system prompt, tools and rules, plus files it re-reads.
It saves tokens only when its work is bigger than its answer.
- Start one when the reading is much bigger than the answer (logs, many files, a codebase sweep), when a cheaper
  model can do it, when it can run in parallel or for a long time, or when you want a review that isn't
  anchored on your own reasoning.
- Do it yourself when it's a handful of commands, when it depends on what this conversation already knows
  (decisions, things ruled out, the user's preferences), or when you need the result for your next step.
- Briefs lose context: write in what was decided and ruled out. Check a worker's report before you trust it.

## Starting agents
- Start every helper agent as a herdr terminal with the spawn script. Never use Claude's built-in
  subagents (the Agent/Task tool): herdr can't see them, so they don't show up nested under you.
  A hook blocks them. If one is truly necessary (for example, it needs something only a built-in subagent
  has), start the Agent tool's description with `[override: <reason>]`. It is allowed and logged.
  ```sh
  python3 ~/orchestrator/scripts/spawn.py <name> --cwd <repo> [--model sonnet] [--tab] "<brief>"
  ```
  The brief is saved to `~/orchestrator/briefs/<name>.md` with the reporting rules added, and the agent's
  first message is a one-line pointer to it. A worker started this way is your child: it nests under you
  in the Agents sidebar, its exit is noted in your tab, and it ends when you end. Use `--outlive` only
  for work that must survive you. Use `--tab` for a visible tab, which still nests under you.
- Never start agents with `claude` in a shell, `herdr-app do tab.new`, or `hc run` without the spawn script.
  Those either lose the link to you or start without the rules.
- Pick the cheapest model that can do the job (`--model haiku` for lookups, `sonnet` for most work).
  Give each worker one narrow job and the files to read. Don't paste context it can read itself.
- Talk to your workers with `hc send <name> "..."`. Don't watch them with `hc read`: they report to you.

## Reporting (workers and Leads)
- Report to the Orchestrator only with `python3 ~/orchestrator/scripts/report.py "<line>"`:
  - `stage: <stage> | <ticket> | <short note>` when your stage changes (`board.py stages` lists them)
  - `stage: Blocked | <ticket> | NEEDS YOU: <question>` when the user must decide
  - `pr: <url> | <ticket>` when you open a PR
  - plain text, one message with everything, when you finish or are stuck. Add `URGENT` only if it can't wait.
- A worker started by a Lead (not the Orchestrator) reports to that Lead instead: the footer of its brief
  gives the address and the command.
- Don't report review, CI or merge progress: the board follows the PR by itself.

## Leads
- In a Lead's own tab, run `python3 ~/orchestrator/scripts/lead.py register <role>` once, and again after
  a restart. Only the Orchestrator (and the relay) edit boards; see `board.py --help`.
