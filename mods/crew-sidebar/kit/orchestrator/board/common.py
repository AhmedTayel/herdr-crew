"""Shared settings for the crew scripts. Everything lives in ~/orchestrator (the mods read it there).

Optional overrides go in ~/orchestrator/config.json; any key left out keeps the default below.
Python 3.9: no 3.10+ syntax.
"""
import datetime, fnmatch, json, os, pathlib, shutil, sys, time

# Windows: print UTF-8 even into a pipe (an agent reading our output), never crash on a character.
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

ROOT = pathlib.Path(__file__).resolve().parent.parent  # ~/orchestrator
BOARD_DIR = ROOT / "board"
INBOX = ROOT / "inbox"
HEALTH = ROOT / "health"
REGISTRY = ROOT / "registry"  # registry/<role> holds a Lead's hc address (written by lead.py register)
HC = shutil.which("hc") or str(pathlib.Path.home() / ".local" / "bin" / "hc")

DEFAULTS = {
    # The pipeline, in order. The last one is "done". Rows only move forward through it.
    "stages": ["Working", "In review", "Waiting for approval", "On staging", "Testing", "Ready for release", "Done"],
    # Stages outside the pipeline. They show after it, before the done stage.
    "side_stages": ["Blocked", "Standing by"],
    # Open PR -> stage.
    "pr_open": {"draft": "Working", "review": "In review", "approved": "Waiting for approval"},
    # Merged PR, by base branch (glob) -> stage. First match wins. Other bases say nothing.
    "merged_into": {"main": "Done", "master": "Done", "release/*": "Ready for release", "hotfix/*": "Ready for release",
                    "development": "On staging", "develop": "On staging", "staging": "On staging"},
    "github_org": "",          # limit "my open PRs" to one org; empty = every repo you can see
    "min_approvals": 1,        # approvals a PR needs at least, even where branch rules ask for none
    "pr_poll_seconds": 60,
    "pr_port": 8787,           # 127.0.0.1 port the PR watcher listens on (sidebar refresh, webhooks)
    "digest_max_chars": 8000,  # an /inbox digest longer than this is cut, the rest saved to a file
    "notify": True,            # desktop notification when a reminder fires
}


def config():
    try:
        user = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        user = {}
    return {**DEFAULTS, **{k: v for k, v in user.items() if not k.startswith("_")}}


CFG = config()
STAGES = CFG["stages"]
DONE = STAGES[-1]
FIRST = STAGES[0]
ALL_STAGES = STAGES[:-1] + CFG["side_stages"] + [DONE]


def merged_stage(base):
    for pattern, stage in CFG["merged_into"].items():
        if fnmatch.fnmatchcase(base or "", pattern):
            return stage
    return None


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def load_json(p, default):
    try:
        return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def replace(src, dst, tries=20):
    """os.replace that waits out Windows, where a file another process has open (a mod reading it) can't be
    replaced for a moment."""
    for i in range(tries):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.05)


def write_json(p, data, indent=None):
    p = pathlib.Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=indent), encoding="utf-8")
    replace(tmp, p)


def log(name, s):
    INBOX.mkdir(parents=True, exist_ok=True)
    with (INBOX / f"{name}.log").open("a", encoding="utf-8") as f:
        f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {s}\n")


def heartbeat(key, name, every, **extra):
    """health/<key>.json: the sidebar footer light turns red when it goes stale or carries an error."""
    write_json(HEALTH / f"{key}.json", {"at": time.time(), "every": every, "name": name, **extra})


class CodeWatch:
    """Restarts a long-running script (relay, PR watcher) after its code was updated, once the files have been
    quiet for 10 seconds, so an install in progress is never loaded half-way."""

    def __init__(self):
        self.stamp, self.seen, self.since = self.now(), None, 0.0

    @staticmethod
    def now():
        files = [f for d in ("board", "scripts", "prs") for f in (ROOT / d).glob("*.py")]
        return max((f.stat().st_mtime for f in files if f.exists()), default=0.0)

    def check(self, before_restart=None):
        cur = self.now()
        if cur == self.stamp:
            return
        if cur != self.seen:
            self.seen, self.since = cur, time.time()
            return
        if time.time() - self.since < 10:
            return
        log("relay", f"code updated: restarting {pathlib.Path(sys.argv[0]).name}")
        print(f"{time.strftime('%H:%M:%S')} Crew was updated: restarting with the new code", flush=True)
        if before_restart:
            before_restart()
        argv = [sys.executable] + sys.argv
        if os.name == "nt":  # no exec on Windows: run the new code as a child and pass on its exit code
            import subprocess
            sys.exit(subprocess.call(argv))
        os.execv(sys.executable, argv)


def registry():
    """role -> hc address, from registry/<role> files, plus the Orchestrator (first word of board/owner)."""
    out = {}
    if REGISTRY.is_dir():
        for f in REGISTRY.iterdir():
            if f.is_file() and not f.name.startswith("."):
                a = f.read_text(encoding="utf-8").strip()
                if a:
                    out[f.name] = a
    owner = BOARD_DIR / "owner"
    if owner.exists() and owner.read_text(encoding="utf-8").split():
        out.setdefault("orchestrator", owner.read_text(encoding="utf-8").split()[0])
    return out
