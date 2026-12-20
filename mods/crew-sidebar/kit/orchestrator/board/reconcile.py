#!/usr/bin/env python3
"""Reconciler: works the board out from facts, so it stays right even when an agent forgets to report.

Run once a minute by the relay tab (scripts/relay.py calls tick()); every run recomputes from scratch, so
running it twice changes nothing. It never moves a row backwards and never touches what only a person or
agent can know (notes, questions they asked).

  1. Stage from the row's PRs (~/orchestrator/prs/state.json, kept fresh by the PR watcher), mapped by
     config.json "pr_open" and "merged_into". Defaults: draft -> Working, open -> In review, approved and
     green -> Waiting for approval, merged into development/develop/staging -> On staging, into release/* or
     hotfix/* -> Ready for release, into main/master -> Done.
     A row with several PRs takes the least advanced one. Closed-unmerged PRs, and PRs merged into branches
     "merged_into" does not name (feature/integration branches), are ignored. The row's stage only moves
     forward (Blocked only gives way to the last two stages), and never while the row's agent is working:
     a busy agent knows more than its PRs do. The PR summary is always kept in the row's "auto" field.
  2. Agent state from herdr:
       its tab waits on you (permission prompt, question) -> Needs you, cleared again when it moves on
       (only if the reconciler set it); its tab is gone -> the row is marked "agent gone" (stage kept).
  3. Labels: every Lead in ~/orchestrator/registry gets herdr label lead=<role> back if it lost it (the
     Agents sidebar shows Leads as big cards).

Each run writes ~/orchestrator/health/reconcile.json; the sidebar footer turns red when it goes stale.

  reconcile.py          one run, printing what changed
  reconcile.py --dry    show what would change, change nothing
"""
import json, subprocess, sys
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import board as B  # noqa: E402
import common as C  # noqa: E402
from common import HC, now  # noqa: E402

PRS = C.ROOT / "prs" / "state.json"
RANK = {s: i for i, s in enumerate(C.STAGES)}
LATE = set(C.STAGES[-2:])  # what Blocked and side stages may still move to
OPEN = C.CFG["pr_open"]


def log(s):
    C.log("reconcile", s)


def hc_json(*args):
    r = subprocess.run([HC, *args], capture_output=True, text=True, timeout=20)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None


def norm(a):
    return (a or "").strip()


# ---------- 1. stage from PRs ----------

def pr_stage(p):
    if p["state"] == "MERGED":
        s = C.merged_stage(p.get("base"))
        return s if s in RANK else None  # other bases (feature/integration branches) say nothing
    if p["state"] != "OPEN":
        return None
    if p.get("draft"):
        s = OPEN.get("draft")
    elif p.get("verdict") in ("Ready to merge", "Behind base") and p.get("approvals", 0) >= p.get("required", 1):
        s = OPEN.get("approved")
    else:
        s = OPEN.get("review")
    return s if s in RANK else None


def derived_stage(row_prs):
    stages = [s for s in map(pr_stage, row_prs) if s]
    if not stages:
        return None, ""
    least = min(stages, key=RANK.get)
    bits = {}
    for p in row_prs:
        s = pr_stage(p)
        if s:
            bits.setdefault(s, []).append(f"{p['repo_name']}#{p['number']}")
    why = "; ".join(f"{s}: {', '.join(v)}" for s, v in sorted(bits.items(), key=lambda kv: RANK[kv[0]]))
    return least, why


def forward(current, new):
    if not new or new == current:
        return False
    if not current:
        return True
    if current == "Standing by":
        return False
    if current not in RANK:  # Blocked and other side stages: only the end of the pipeline moves them
        return new in LATE
    return RANK[new] > RANK[current]


# ---------- 2+3. herdr ----------

def terminals():
    d = hc_json("ls", "--json")
    return {t["address"]: t for t in (d or {}).get("terminals", [])}


def labels(addr):
    d = hc_json("get", addr)
    return (d or {}).get("labels", {})


def fix_labels(live, dry, changes):
    """Every Lead in the registry gets lead=<role>. Only sets what is missing or wrong."""
    for role, addr in C.registry().items():
        if addr not in live:
            continue
        have = labels(addr)
        if have.get("lead") != role:
            changes.append(f"label {addr} lead={role} (was {have.get('lead')!r})")
            if not dry:
                subprocess.run([HC, "label", addr, f"lead={role}"], capture_output=True, text=True, timeout=20)


# ---------- the run ----------

def tick(dry=False):
    changes = []
    live = terminals()
    machines = {a.split("/", 1)[0] for a in live if "/" in a}  # other machines hc can see right now
    try:
        prs = json.loads(PRS.read_text(encoding="utf-8")).get("prs", [])
    except Exception:
        prs = []
    by_row = {}
    for p in prs:
        if p.get("board") and p.get("board_id"):
            by_row.setdefault((p["board"], p["board_id"]), []).append(p)

    for name in B.names():
        board = B.load(name)
        orig = {r["id"]: r.get("changed") for r in board["items"]}
        dirty = False
        for row in board["items"]:
            rid = row["id"]
            # 1. stage from PRs
            stage, why = derived_stage(by_row.get((name, rid), [])) if row.get("stage") != C.DONE else (None, "")
            if why != row.get("auto", "") and (why or "auto" in row):
                row["auto"] = why
                dirty = True
            busy = (live.get(norm(row.get("address"))) or {}).get("status") == "working"
            if stage and not busy and forward(row.get("stage"), stage):
                changes.append(f"{name}/{rid}: {row.get('stage')} -> {stage} ({why})")
                row["stage"], row["since"], row["changed"] = stage, now(), now()
                if stage == C.DONE and row.get("needs_you"):
                    row["needs_you"] = False
                dirty = True
            # 2. agent state
            addr = norm(row.get("address"))
            if not addr or row.get("stage") == C.DONE:
                if row.pop("gone", None) or row.pop("auto_needs", None):
                    dirty = True
                continue
            t = live.get(addr)
            checkable = "/" not in addr or addr.split("/", 1)[0] in machines  # an offline machine proves nothing
            gone = checkable and t is None
            if gone != bool(row.get("gone")):
                changes.append(f"{name}/{rid}: agent {addr} {'gone' if gone else 'back'}")
                if gone:
                    row["gone"] = True
                else:
                    row.pop("gone", None)
                dirty = True
            status = (t or {}).get("status")
            waiting = status == "blocked"
            if waiting and not row.get("needs_you"):
                changes.append(f"{name}/{rid}: its tab {addr} is waiting for you -> Needs you")
                row["needs_you"], row["auto_needs"], row["changed"] = True, True, now()
                dirty = True
            elif not waiting and row.get("auto_needs"):
                changes.append(f"{name}/{rid}: tab {addr} moved on -> Needs you cleared")
                row["needs_you"] = False
                row.pop("auto_needs")
                row["changed"] = now()
                dirty = True
            elif row.get("auto_needs") and not row.get("needs_you"):
                row.pop("auto_needs")
                dirty = True
        if dirty and not dry:
            fresh = B.load(name)  # re-read so a write from the Orchestrator a moment ago is not lost
            mine = {r["id"]: r for r in board["items"]}
            fresh["items"] = [r if r["id"] not in mine else
                              mine[r["id"]] if r.get("changed") == orig.get(r["id"]) else _merge(r, mine[r["id"]])
                              for r in fresh["items"]]
            B.save(name, fresh)

    try:
        fix_labels(live, dry, changes)
    except Exception as e:
        log(f"labels error {e!r}")

    for c in changes:
        log(("DRY " if dry else "") + c)
    if not dry:
        C.heartbeat("reconcile", "Reconciler", 60, changes=len(changes))
    return changes


def _merge(fresh_row, my_row):
    """The row changed under us: keep its edits, add only the reconciler's own fields."""
    out = dict(fresh_row)
    for k in ("auto", "gone", "auto_needs"):
        if k in my_row:
            out[k] = my_row[k]
        else:
            out.pop(k, None)
    if my_row.get("stage") != fresh_row.get("stage") and forward(fresh_row.get("stage"), my_row.get("stage")):
        out["stage"], out["since"] = my_row["stage"], my_row["since"]
    if my_row.get("auto_needs") and not fresh_row.get("needs_you"):
        out["needs_you"] = True
    return out


if __name__ == "__main__":
    dry = "--dry" in sys.argv
    for c in tick(dry) or ["nothing to change"]:
        print(("would: " if dry else "") + c)
