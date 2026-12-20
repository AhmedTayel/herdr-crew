#!/usr/bin/env python3
"""Report to the Orchestrator from your herdr tab. Use this instead of `hc send <orchestrator>`: it costs the
Orchestrator nothing until it pulls its inbox, and board lines cost it nothing at all.

  report.py "stage: In review | ENG-576 | PR open, waiting for review"
  report.py "stage: Blocked | ENG-576 | NEEDS YOU: may I drop the old column?"
  report.py "pr: https://github.com/owner/repo/pull/12 | ENG-576"
  report.py "Question for the Orchestrator ..."        (several lines are fine)

stage:/pr: lines are applied to the board within seconds by the inbox router (no Orchestrator turn).
Everything else waits in the Orchestrator's inbox until it runs /inbox; put URGENT in the text to nudge it now.
Format: stage: <stage> | [board: <name>] | <ticket> | <note> | [NEEDS YOU: <question>]
"""
import os, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "board"))
import router  # noqa: E402

if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
    print(__doc__)
    sys.exit(0)
me = os.environ.get("HC_TERMINAL_ID")
if not me:
    sys.exit("report.py: not in a herdr tab (HC_TERMINAL_ID is empty); run it from your own tab")
router.drop(me, " ".join(sys.argv[1:]))
print("queued")
