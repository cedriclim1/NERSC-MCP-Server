"""allocate_interactive — salloc --no-shell + the srun --jobid pattern (DESIGN.md §4.7).

Agent shells do not persist env between tool calls, so `salloc` into a shell or
`export SLURM_JOB_ID` is useless. The working pattern (wiki: friction-points §2,
s-tomo-runbook): allocate with --no-shell, then target the allocation explicitly
on every call.
"""

from __future__ import annotations

import re
from datetime import datetime
from time import monotonic, time as wall_time

from .. import knowledge, slurm
from ..util import err, result
from .cancel import AGE_GUARD_MINUTES
from .submit import _start_estimate, node_exclusions, validate_time

_GRANTED_RE = re.compile(r"Granted job allocation (\d+)")
_PENDING_RE = re.compile(r"Pending job allocation (\d+)")
_ESTIMATE_AFTER = 3 * 60
_GRACE = 15 * 60
# Reserve a minute for cleanup and the MCP response before the client disconnects.
_MAX_WAIT = 24 * 3600 - 60


def _remaining_wait(output: str, started: float) -> float:
    """Use the pending job's Slurm start estimate once, falling back to submission time."""
    pending = _PENDING_RE.search(output)
    estimate = None
    if pending and not _GRANTED_RE.search(output):
        estimate = _start_estimate(pending.group(1), [])
    elapsed = monotonic() - started
    remaining = _GRACE - elapsed
    if estimate:
        try:
            start = datetime.fromisoformat(estimate).timestamp()
        except (ValueError, OverflowError, OSError):
            pass
        else:
            remaining = max(remaining, start - wall_time() + _GRACE)
    return max(0, min(remaining, _MAX_WAIT - elapsed))


def allocate_interactive(account: str, nodes: int = 1, time: str = "04:00:00",
                         constraint: str = "gpu", exclude_nodes: list[str] | None = None) -> dict:
    if constraint not in knowledge.NODE_CONSTRAINTS:
        return err("bad_args", f"constraint must be one of {sorted(knowledge.NODE_CONSTRAINTS)}")
    if nodes < 1:
        return err("bad_args", "nodes must be positive")
    try:
        excluded = node_exclusions(exclude_nodes)
    except ValueError as exc:
        return err("bad_args", str(exc))
    if not account:
        return err("bad_args", "account is required (e.g. m1234)")
    time_error = validate_time(time)
    if time_error:
        return err("validation", time_error)

    argv = ["salloc", "-A", account, "-C", constraint, "-q", "interactive",
            "-t", str(time), "-N", str(nodes), "--no-shell"]
    if excluded:
        argv.append(f"--exclude={excluded}")
    started = monotonic()
    rc, out, errtxt = slurm.run(argv, timeout=_ESTIMATE_AFTER,
                               extend_timeout=lambda output: _remaining_wait(output, started))
    text = out + "\n" + errtxt
    m = _GRANTED_RE.search(text)

    if rc == 124 and not m:
        pending = _PENDING_RE.search(text)
        if pending:
            jid = pending.group(1)
            if monotonic() - started >= AGE_GUARD_MINUTES * 60:
                cleanup = "no cancellation requested because of queue age"
            else:
                cancel_rc, _, detail = slurm.run(["scancel", "--state=PENDING", jid])
                cleanup = ("pending cancellation requested" if not cancel_rc
                           else f"cancellation failed: {detail.strip()}")
            return err("salloc_timeout",
                       f"salloc timed out for {jid}, {cleanup}. Check job_status({jid}) "
                       "and confirm the final accounting state before retrying.", text)
        return err("salloc_timeout",
                   "salloc timed out without a job ID. Check nersc_status for pending, "
                   "running and recently finished jobs before retrying.", text)

    if rc != 0 and not m:
        return err("salloc_failed", text.strip() or "salloc failed", text)
    if not m:
        return err("parse", "salloc returned but no 'Granted job allocation' line", text)
    jid = m.group(1)
    pattern = f"SLURM_JOB_ID={jid} srun --jobid={jid} <your command>"
    return result(True, {
        "jobid": jid,
        "usage_pattern": pattern,
        "release_with": f"scancel {jid}",
    }, hints=[
        f"the allocation persists across tool calls; run work with: {pattern}",
        "your shell does NOT inherit SLURM_JOB_ID — always pass --jobid explicitly",
        "release the allocation when done (cancel_job with confirm) — it charges while idle",
    ])
