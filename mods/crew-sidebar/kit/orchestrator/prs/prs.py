#!/usr/bin/env python3
"""PR watcher: the pull requests the workers opened, with their review and pipeline state.

Writes ~/orchestrator/prs/state.json, which herdr's right-hand "PRs" sidebar (mod crew-prs) shows.
Needs the GitHub CLI (gh), logged in. No model is involved: one GraphQL query per check.
Run it in its own herdr tab (never in the background):

  prs.py watch [--every SECONDS] [--port PORT] [--quiet]     (defaults from ../config.json)
      Poll GitHub every --every seconds. Also listens on 127.0.0.1:<port>: any POST there
      (a GitHub webhook forwarded by `gh webhook forward`, or the sidebar's refresh button)
      re-checks at once. Puts verdict changes (merged, checks failing, ready to merge...) in the
      Orchestrator's inbox (it pulls it with /inbox) unless --quiet.
  prs.py show       print the last state
  prs.py once       check once, print, exit

Which PRs (only ones opened by the GitHub account gh is logged in as, i.e. the user's): every URL the Orchestrator put on a row of any board (board.py set <id> --pr <url>), plus
every open PR by the GitHub user whose title or branch names a ticket on a board. Each PR
records its board; the sidebar shows only the PRs of the board on screen. A PR stays
tracked after it merges or closes, and drops off 24 hours later.

Verdicts, first match wins: Merged, Closed, Draft, Conflicts, Checks failing, Changes requested,
Needs approval, Checks running, Behind base, Ready to merge, Blocked, Checking.
Approvals needed = the branch rules' count, but at least config "min_approvals" (1), because branches
without rules would otherwise look mergeable with no review. Set "github_org" to only search one org.
"""
import datetime, http.server, json, pathlib, re, subprocess, sys, threading, time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "board"))
import common as C  # noqa: E402

STATE = HERE / "state.json"
BOARDS = HERE.parent / "board" / "boards"
ORG = C.CFG["github_org"]
MIN_APPROVALS = int(C.CFG["min_approvals"])
KEEP_GONE_H = 24
TICKET = re.compile(r"\b([A-Z][A-Z0-9]+-\d+)\b")
URL = re.compile(r"github\.com/([^/\s]+)/([^/\s]+)/pull/(\d+)")
FRAGMENT = """
fragment F on PullRequest {
  url number title state isDraft merged mergedAt closedAt mergeable mergeStateStatus reviewDecision
  baseRefName headRefName updatedAt author { login } repository { nameWithOwner name }
  latestOpinionatedReviews(first: 20) { nodes { state author { login } } }
  commits(last: 1) { nodes { commit { statusCheckRollup { state
    contexts(first: 60) { nodes { __typename
      ... on CheckRun { name status conclusion }
      ... on StatusContext { context state } } } } } } }
}"""
FAILED = {"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"}

wake = threading.Event()
required_cache = {}


def now():
    return datetime.datetime.now().astimezone()


def iso(t):
    return t.isoformat(timespec="seconds")


def log(msg):
    print(f"{now():%H:%M:%S} {msg}", flush=True)


def gh(args, timeout=60):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:300])
    return r.stdout


def graphql(query):
    out = json.loads(gh(["api", "graphql", "-f", f"query={query}"]))
    if out.get("errors") and not out.get("data"):
        raise RuntimeError(out["errors"][0].get("message"))
    return out.get("data") or {}


def required_approvals(repo, base):
    key = (repo, base)
    hit = required_cache.get(key)
    if hit and time.time() - hit[1] < 3600:
        return hit[0]
    n = 0
    try:
        rules = json.loads(gh(["api", f"repos/{repo}/rules/branches/{base}"]))
        n = max([r.get("parameters", {}).get("required_approving_review_count", 0)
                 for r in rules if r.get("type") == "pull_request"] or [0])
    except Exception as e:  # no access to rules: assume none
        log(f"rules {repo}@{base}: {e}")
    required_cache[key] = (n, time.time())
    return n


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def board_targets():
    """(explicit PR urls -> row, ticket -> row) from the Orchestrator's board."""
    explicit, tickets = {}, {}
    rows = []
    for f in sorted(BOARDS.glob("*.json")):
        for row in load(f, {}).get("items", []):
            rows.append(dict(row, _board=f.stem))
    for row in rows:
        for u in row.get("prs") or []:
            explicit[u.rstrip("/")] = row
        for t in TICKET.findall(f"{row.get('ticket') or ''} {row.get('id') or ''}".upper()):
            tickets.setdefault(t, row)
    return explicit, tickets


def checks_of(pr):
    nodes = ((pr.get("commits") or {}).get("nodes") or [{}])
    roll = ((nodes[0] or {}).get("commit") or {}).get("statusCheckRollup") or {}
    failing, running, total = [], [], 0
    for c in (roll.get("contexts") or {}).get("nodes") or []:
        total += 1
        if c["__typename"] == "CheckRun":
            name = c.get("name")
            if c.get("status") != "COMPLETED":
                running.append(name)
            elif c.get("conclusion") in FAILED:
                failing.append(name)
        else:
            name = c.get("context")
            if c.get("state") in ("PENDING", "EXPECTED"):
                running.append(name)
            elif c.get("state") in FAILED:
                failing.append(name)
    state = "failing" if failing else "running" if running else "passing" if total else "none"
    return state, failing, running, total


def verdict(pr, approvals, need, changes, checks, failing, running):
    ms = pr.get("mergeStateStatus")
    if pr.get("merged"):
        return "Merged", f"into {pr['baseRefName']}"
    if pr.get("state") == "CLOSED":
        return "Closed", "closed without merging"
    if pr.get("isDraft"):
        return "Draft", "still a draft"
    if pr.get("mergeable") == "CONFLICTING" or ms == "DIRTY":
        return "Conflicts", f"conflicts with {pr['baseRefName']}"
    if checks == "failing":
        return "Checks failing", ", ".join(failing[:4])
    if changes:
        return "Changes requested", "by " + ", ".join(changes)
    if approvals < need:
        return "Needs approval", f"{approvals}/{need} approvals"
    if checks == "running":
        return "Checks running", ", ".join(running[:4])
    if ms == "BEHIND":
        return "Behind base", f"update from {pr['baseRefName']} first"
    if ms in ("CLEAN", "HAS_HOOKS", "UNSTABLE"):
        return "Ready to merge", f"{approvals}/{need} approvals, " + ("checks green" if checks == "passing" else "no checks ran")
    if ms == "BLOCKED":
        return "Blocked", "GitHub blocks the merge (a required check or rule)"
    return "Checking", "GitHub is still working out mergeability"


def fetch(prev):
    explicit, tickets = board_targets()
    known = {p["url"]: p for p in prev.get("prs", [])}
    cutoff = now() - datetime.timedelta(hours=KEEP_GONE_H)
    # Re-fetch: the board's PRs, and every PR we already track that is open or ended recently.
    want = set(explicit)
    for url, p in known.items():
        gone = p.get("ended_at")
        if not gone or datetime.datetime.fromisoformat(gone.replace("Z", "+00:00")) > cutoff:
            want.add(url)
    parts = []
    for i, url in enumerate(sorted(want)):
        m = URL.search(url)
        if m:
            parts.append(f'p{i}: repository(owner: "{m[1]}", name: "{m[2]}") {{ pullRequest(number: {m[3]}) {{ ...F }} }}')
    q = "is:pr is:open author:@me" + (f" org:{ORG}" if ORG else "")
    query = "query { viewer { login } " + " ".join(parts) + f' s: search(query: "{q}", type: ISSUE, first: 100) {{ nodes {{ ... on PullRequest {{ ...F }} }} }} }}' + FRAGMENT
    data = graphql(query)
    me = ((data.get("viewer") or {}).get("login") or "").lower()
    found = {}
    for k, v in data.items():
        if k.startswith("p") and v and v.get("pullRequest"):
            pr = v["pullRequest"]
            found[pr["url"]] = pr
    for pr in (data.get("s") or {}).get("nodes") or []:
        if not pr:
            continue
        text = f"{pr['title']} {pr['headRefName']}".upper().replace("_", "-")
        if pr["url"] in found or pr["url"] in known or any(t in text for t in tickets):
            found.setdefault(pr["url"], pr)

    # Only PRs the user opened (their GitHub account, which the workers use too); PRs of other
    # people that agents review or talk about stay off the sidebar.
    found = {u: pr for u, pr in found.items() if ((pr.get("author") or {}).get("login") or "").lower() == me}
    out = []
    for url, pr in found.items():
        row = explicit.get(url.rstrip("/"))
        text = f"{pr['title']} {pr['headRefName']}".upper()
        ticket_hits = [t for t in TICKET.findall(text)]
        if not row:
            row = next((tickets[t] for t in ticket_hits if t in tickets), None)
        old = known.get(url, {})
        repo = pr["repository"]["nameWithOwner"]
        reviews = (pr.get("latestOpinionatedReviews") or {}).get("nodes") or []
        approvals = sum(1 for r in reviews if r["state"] == "APPROVED")
        changes = [r["author"]["login"] for r in reviews if r["state"] == "CHANGES_REQUESTED" and r.get("author")]
        need = max(required_approvals(repo, pr["baseRefName"]), MIN_APPROVALS)
        checks, failing, running, total = checks_of(pr)
        v, detail = verdict(pr, approvals, need, changes, checks, failing, running)
        ended = (pr.get("mergedAt") or pr.get("closedAt")) if pr["state"] != "OPEN" else None
        out.append({
            "url": url, "repo": repo, "repo_name": pr["repository"]["name"], "number": pr["number"],
            "title": pr["title"], "base": pr["baseRefName"], "head": pr["headRefName"],
            "author": (pr.get("author") or {}).get("login"),
            "ticket": (row or {}).get("ticket") or (ticket_hits[0] if ticket_hits else None),
            "agent": (row or {}).get("agent"), "address": (row or {}).get("address"),
            "board_id": (row or {}).get("id"), "board": (row or {}).get("_board"),
            "source": "board" if url.rstrip("/") in explicit else "ticket" if row else old.get("source", "tracked"),
            "state": pr["state"], "draft": pr["isDraft"], "mergeable": pr.get("mergeable"),
            "merge_state": pr.get("mergeStateStatus"), "approvals": approvals, "required": need,
            "changes_requested": changes, "checks": checks, "checks_total": total,
            "failing": failing, "running": running, "verdict": v, "detail": detail,
            "verdict_since": old.get("verdict_since") if old.get("verdict") == v else iso(now()),
            "updated_at": pr["updatedAt"], "ended_at": ended,
        })
    return out


def write(state):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    C.replace(tmp, STATE)


def heartbeat(every, error=None):
    """~/orchestrator/health/prs.json: the sidebar footer turns red when this goes stale or has an error."""
    C.heartbeat("prs", "PR watcher", every, error=error or None)


NOTIFY = {"Merged", "Closed", "Checks failing", "Changes requested", "Conflicts", "Ready to merge"}


def notify(prev, prs, quiet):
    before = {p["url"]: p["verdict"] for p in prev.get("prs", [])}
    for p in prs:
        was = before.get(p["url"])
        if was is None or was == p["verdict"]:
            continue
        line = f"{p['repo_name']}#{p['number']} ({p.get('ticket') or '-'}): {was} -> {p['verdict']} ({p['detail']})"
        log(line)
        if quiet or p["verdict"] not in NOTIFY:
            continue
        # Into the Orchestrator's inbox: the Orchestrator pulls it with /inbox, not as its own chat turn.
        import router
        router.drop("pr-watcher", f"{line}. {p['url']}" + (f" (board row {p['board_id']} on {p.get('board')})" if p.get("board_id") else ""), kind="pr")


def check(prev, quiet, listening):
    try:
        prs = fetch(prev)
        err = None
    except Exception as e:
        prs, err = prev.get("prs", []), str(e)
        log(f"error: {err}")
    if not err:
        notify(prev, prs, quiet)
    order = {"Ready to merge": 0}
    prs.sort(key=lambda p: (order.get(p["verdict"], 1), p["repo_name"], p["number"]))
    state = {"updated": iso(now()), "error": err, "listening": listening,
             "push": prev.get("push", False), "prs": prs}
    write(state)
    return state


class Hook(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n:
            self.rfile.read(n)
        event = self.headers.get("X-GitHub-Event")
        if event:
            Hook.last_event = time.time()
        log(f"nudge: {event or 'refresh'}")
        wake.set()
        self.send_response(204)
        self.end_headers()

    do_GET = do_POST
    last_event = 0.0

    def log_message(self, *a):
        pass


def watch(every, port, quiet):
    listening, srv = False, None
    try:
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Hook)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        listening = True
        log(f"listening on http://127.0.0.1:{port} for webhooks and refreshes")
    except OSError as e:
        log(f"cannot listen on {port} ({e}); polling only. Is another watcher running?")
    log(f"polling GitHub every {every}s; Ctrl+C stops")
    state = load(STATE, {})
    again = 0.0
    code = C.CodeWatch()
    while True:
        code.check(lambda: srv and srv.server_close())  # free the port for the restarted watcher
        prev = state
        prev["push"] = time.time() - Hook.last_event < 3600
        state = check(prev, quiet, listening)
        heartbeat(every, state.get("error"))
        open_ = [p for p in state["prs"] if p["state"] == "OPEN"]
        log(f"{len(open_)} open, " + ", ".join(f"{v}: {sum(1 for p in open_ if p['verdict'] == v)}"
                                             for v in sorted({p['verdict'] for p in open_})))
        # GitHub works out mergeability after a push lazily: look again soon while it is unknown.
        soon = any(p["verdict"] in ("Checking", "Checks running") for p in open_)
        timeout = min(every, 20) if soon else every
        if again and time.time() < again:
            timeout = min(timeout, again - time.time())
        if wake.wait(timeout):
            wake.clear()
            time.sleep(3)  # webhooks arrive in bursts
            wake.clear()
            again = time.time() + 15  # mergeability settles a few seconds after the event
        else:
            again = 0.0


def show(state):
    print(f"updated {state.get('updated')}  error={state.get('error')}  push={state.get('push')}")
    for p in state.get("prs", []):
        print(f"- {p['verdict']:<17} {p['repo_name']}#{p['number']} -> {p['base']} | {p.get('ticket') or '-'} | "
              f"{p.get('agent') or '-'} | {p['detail']}")


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd, args = argv[0], argv[1:]
    def opt(name, default):
        return type(default)(args[args.index(name) + 1]) if name in args else default
    if cmd == "watch":
        watch(opt("--every", int(C.CFG["pr_poll_seconds"])), opt("--port", int(C.CFG["pr_port"])), "--quiet" in args)
    elif cmd == "once":
        show(check(load(STATE, {}), True, False))
    elif cmd == "show":
        show(load(STATE, {}))
    else:
        sys.exit(f"unknown command {cmd!r}; see prs.py --help")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt:
        pass
