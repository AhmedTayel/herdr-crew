#!/usr/bin/env python3
"""Leads: standing agents (Orchestrator, Reviewer, Tester...) that keep their tab. The Agents sidebar shows each
one as a big card with a mascot, and nests the workers it starts under it.

  lead.py register <role>     run in the Lead's own tab: records its address in ~/orchestrator/registry/<role>
                              and labels it lead=<role>. "orchestrator" also makes it the board owner.
  lead.py relabel             after a restart: label every registered Lead that is live again
  lead.py ls                  roles and addresses
  lead.py forget <role>       remove a Lead from the registry (and the dock)

Known roles get their own mascot: orchestrator, reviewer, tester, advisor, release-manager, resource-manager,
bodyguard. Any other role works, with the plain one."""
import os, pathlib, re, subprocess, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "board"))
import common as C  # noqa: E402


def write_index():
    """~/orchestrator/leads.json: role -> address, for the sidebar's Leads dock (mods can't list folders)."""
    C.write_json(C.ROOT / "leads.json", dict(sorted(C.registry().items())), indent=2)


def label(addr, role):
    r = subprocess.run([C.HC, "label", addr, f"lead={role}"], capture_output=True, text=True, timeout=20)
    return r.returncode == 0


a = sys.argv[1:]
if a[:1] == ["register"] and len(a) == 2:
    role, me = a[1], os.environ.get("HC_TERMINAL_ID")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", role):
        sys.exit("roles are lowercase letters, digits and '-'")
    if not me:
        sys.exit("not in a herdr tab (HC_TERMINAL_ID is empty)")
    C.REGISTRY.mkdir(parents=True, exist_ok=True)
    (C.REGISTRY / role).write_text(me + "\n", encoding="utf-8")
    if role == "orchestrator":
        owner = C.BOARD_DIR / "owner"
        rest = owner.read_text(encoding="utf-8").split()[1:] if owner.exists() else []
        owner.write_text(" ".join([me] + [x for x in rest if x != me]) + "\n", encoding="utf-8")
    write_index()
    print(f"{role} -> {me}{'' if label(me, role) else ' (label failed)'}")
elif a[:1] == ["forget"] and len(a) == 2:
    (C.REGISTRY / a[1]).unlink(missing_ok=True)
    write_index()
    print(f"forgot {a[1]}: it leaves the dock")
elif a[:1] == ["relabel"]:
    write_index()
    for role, addr in sorted(C.registry().items()):
        print(f"{role} -> {addr}{'' if label(addr, role) else ' (not live)'}")
elif a[:1] == ["ls"]:
    for role, addr in sorted(C.registry().items()):
        print(f"{role:<20} {addr}")
else:
    sys.exit(__doc__)
