#!/usr/bin/env python3
"""The Orchestrator's status boards: what every agent is doing, shown in herdr's right sidebar (mod crew-board).

There can be several boards (for example "main" for requested, important work and "side" for the
user's side projects). The sidebar shows one at a time; the user picks it from the board menu at
the top of the sidebar (that choice is stored in ./active). The PR sidebar only shows the PRs of
the board on screen.

Only the Orchestrator writes boards: this script refuses any other terminal (owner in ./owner).
Everyone else reports to the Orchestrator, and the Orchestrator updates the board.

Every command takes --board NAME (default: main).

  board.py set <id> [--agent NAME] [--address tNN|machine/tNN] [--ticket T] [--stage S]
                    [--note TEXT] [--needs-you | --no-needs-you] [--pr URL ...] [--no-pr URL ...]
      Add or update one row (<id> is usually the ticket or the agent name). Fields you leave out
      keep their value. Changing --stage restarts the row's "since" clock.
      --pr adds a pull request URL to the row (repeat it for several); --no-pr removes one.
  board.py rm <id> ...          remove rows
  board.py move <id> ... --to NAME   move rows to another board (made if missing)
  board.py clear-done           remove every row in the done stage
  board.py show                 print the board
  board.py boards               list the boards; * marks the one on screen
  board.py new-board NAME [--title TITLE]   make an empty board
  board.py rename-board NAME --title TITLE
  board.py rm-board NAME        delete an empty board (not main)
  board.py stages               print the stage names the sidebar orders by (set them in ../config.json)

--needs-you puts the row in "Needs you" at the top, whatever its stage. Use it for questions,
approvals, Slack drafts to send, permission prompts: anything waiting on the user.
"""
import json, os, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import ALL_STAGES, DONE, now, write_json  # noqa: E402

BOARDS = HERE / "boards"
ACTIVE = HERE / "active"
OWNER = HERE / "owner"
TITLES = {"main": "Main"}


def path(name):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", name):
        sys.exit(f"board names are lowercase letters, digits and '-': {name!r}")
    return BOARDS / f"{name}.json"


def load(name):
    p = path(name)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"title": TITLES.get(name, name.replace("-", " ").capitalize()), "updated": None, "by": None, "items": []}


def check_owner():
    # First word of ./owner is the Orchestrator; more words are its delegates (the inbox router's relay tab).
    allowed = OWNER.read_text(encoding="utf-8").split() if OWNER.exists() else []
    owner = allowed[0] if allowed else None
    me = os.environ.get("HC_TERMINAL_ID")
    if allowed and me not in allowed:
        sys.exit(f"refused: only the Orchestrator ({owner}) edits the boards; you are {me or 'not in a herdr tab'}. "
                 "Send your status to the Orchestrator instead.")
    return me


def save(name, board):
    me = check_owner()
    board["updated"], board["by"] = now(), me
    board["stages"] = ALL_STAGES  # the sidebar orders its groups by this
    write_json(path(name), board, indent=2)
    write_index()


def write_index():
    """index.json: the board names, so the sidebar can list them without running a program."""
    want = {"boards": names()}
    if (HERE / "index.json").exists() and json.loads((HERE / "index.json").read_text(encoding="utf-8")) == want:
        return
    write_json(HERE / "index.json", want)


def names():
    return sorted(p.stem for p in BOARDS.glob("*.json"))


def active():
    a = ACTIVE.read_text(encoding="utf-8").strip() if ACTIVE.exists() else "main"
    return a or "main"


def opt(args, name, flag=False):
    if name not in args:
        return None
    i = args.index(name)
    if flag:
        del args[i]
        return True
    if i + 1 >= len(args):
        sys.exit(f"{name} needs a value")
    val = args[i + 1]
    del args[i:i + 2]
    return val


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd, args = argv[0], argv[1:]
    if "-h" in args or "--help" in args:
        print(__doc__)
        return
    bname = opt(args, "--board") or "main"
    if cmd in ("set", "rm", "move") and args and args[0].startswith("-"):
        sys.exit(f"usage: board.py {cmd} <id> ...: the row id comes first and cannot start with '-'")
    board = load(bname)
    items = board["items"]
    if cmd == "stages":
        print("\n".join(["Needs you (set with --needs-you)"] + ALL_STAGES))
    elif cmd == "boards":
        a = active()
        for n in names():
            b = load(n)
            open_ = sum(1 for it in b["items"] if it.get("stage") != DONE)
            print(f"{'*' if n == a else ' '} {n:<16} {b.get('title', n):<20} {open_} open")
    elif cmd == "new-board":
        if not args:
            sys.exit("usage: board.py new-board NAME [--title TITLE]")
        n = args.pop(0)
        title = opt(args, "--title")
        if path(n).exists():
            sys.exit(f"board {n} exists")
        b = load(n)
        if title:
            b["title"] = title
        save(n, b)
        print(f"made board {n} ({b['title']})")
    elif cmd == "rename-board":
        if not args:
            sys.exit("usage: board.py rename-board NAME --title TITLE")
        n = args.pop(0)
        title = opt(args, "--title")
        if not title or not path(n).exists():
            sys.exit("usage: board.py rename-board NAME --title TITLE (board must exist)")
        b = load(n)
        b["title"] = title
        save(n, b)
        print(f"{n} is now titled {title}")
    elif cmd == "rm-board":
        n = args[0] if args else ""
        if n == "main" or not path(n).exists():
            sys.exit("usage: board.py rm-board NAME (an existing board other than main)")
        if load(n)["items"]:
            sys.exit(f"board {n} still has rows: move or remove them first")
        check_owner()
        path(n).unlink()
        write_index()
        if active() == n:
            ACTIVE.write_text("main", encoding="utf-8")
        print(f"deleted board {n}")
    elif cmd == "show":
        print(f"board {bname} ({board.get('title')}): updated {board['updated']} by {board['by']}")
        for it in items:
            flag = " [NEEDS YOU]" if it.get("needs_you") else ""
            print(f"- {it['id']}: {it.get('agent','')} {it.get('address','')} | {it.get('ticket','')} | "
                  f"{it.get('stage','')}{flag} since {it.get('since','')} | {it.get('note','')}")
            for u in it.get("prs", []):
                print(f"    pr {u}")
    elif cmd == "set":
        if not args:
            sys.exit("usage: board.py set <id> [--agent ..] [--address ..] [--ticket ..] [--stage ..] [--note ..] [--needs-you|--no-needs-you] [--pr URL]")
        rid = args.pop(0)
        fields = {k: opt(args, f"--{k}") for k in ("agent", "address", "ticket", "stage", "note")}
        yes, no = opt(args, "--needs-you", True), opt(args, "--no-needs-you", True)
        add_pr, drop_pr = [], []
        while "--pr" in args:
            add_pr.append(opt(args, "--pr").rstrip("/"))
        while "--no-pr" in args:
            drop_pr.append(opt(args, "--no-pr").rstrip("/"))
        bad = [u for u in add_pr if "/pull/" not in u]
        if bad:
            sys.exit(f"--pr wants a full PR URL like https://github.com/owner/repo/pull/12, got {bad}")
        if args:
            sys.exit(f"unknown arguments: {args}")
        elsewhere = [n for n in names() if n != bname and any(it["id"] == rid for it in load(n)["items"])]
        if elsewhere and not any(it["id"] == rid for it in items):
            sys.exit(f"row {rid} is on board {elsewhere[0]}: add --board {elsewhere[0]}, or move it with board.py move")
        row = next((it for it in items if it["id"] == rid), None)
        if row is None:
            row = {"id": rid, "agent": rid, "since": now()}
            items.append(row)
        if fields["stage"] and fields["stage"] != row.get("stage"):
            row["since"] = now()
        row.update({k: v for k, v in fields.items() if v is not None})
        if yes:
            row["needs_you"] = True
        if no:
            row["needs_you"] = False
        if add_pr or drop_pr:
            prs = [u for u in row.get("prs", []) if u not in drop_pr]
            row["prs"] = prs + [u for u in add_pr if u not in prs]
        row["changed"] = now()
        save(bname, board)
        print(f"set {rid} on {bname}: {row.get('stage','')}{' [needs you]' if row.get('needs_you') else ''}")
    elif cmd == "rm":
        before = len(items)
        board["items"] = [it for it in items if it["id"] not in args]
        save(bname, board)
        print(f"removed {before - len(board['items'])} from {bname}")
    elif cmd == "move":
        to = opt(args, "--to")
        if not to or not args:
            sys.exit("usage: board.py move <id> ... --to NAME [--board FROM]")
        if to == bname:
            sys.exit("already on that board")
        moving = [it for it in items if it["id"] in args]
        missing = set(args) - {it["id"] for it in moving}
        if missing:
            sys.exit(f"not on board {bname}: {', '.join(sorted(missing))}")
        dest = load(to)
        dest["items"] = [it for it in dest["items"] if it["id"] not in args] + moving
        board["items"] = [it for it in items if it["id"] not in args]
        save(to, dest)
        save(bname, board)
        print(f"moved {len(moving)} to {to}")
    elif cmd == "clear-done":
        before = len(items)
        board["items"] = [it for it in items if it.get("stage") != DONE]
        save(bname, board)
        print(f"removed {before - len(board['items'])} from {bname}")
    else:
        sys.exit(f"unknown command {cmd!r}; see board.py --help")


if __name__ == "__main__":
    main(sys.argv[1:])
