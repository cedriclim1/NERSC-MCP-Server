"""allocate_interactive — salloc --no-shell + the srun --jobid pattern (DESIGN.md §4.7).

Agent shells do not persist env between tool calls, so `salloc` into a shell or
`export SLURM_JOB_ID` is useless. The working pattern (wiki: friction-points §2,
s-tomo-runbook): allocate with --no-shell, then target the allocation explicitly
on every call.
"""

from __future__ import annotations

import re
from time import monotonic

from .. import knowledge, slurm
from ..util import err, result
from .cancel import AGE_GUARD_MINUTES
from .submit import interactive_args, node_exclusions, validate_time

_GRANTED_RE = re.compile(r"Granted job allocation (\d+)")
_PENDING_RE = re.compile(r"Pending job allocation (\d+)")

RELEASE_GUIDANCE = (
    "For every interactive job, release immediately on overall completion or explicit release. "
    "While awaiting user input or next steps, announce the job ID and deadline, then wait "
    "up to 15 minutes within remaining walltime using an interruptible host wait. "
    "Reuse the job on direction, or release if still idle at the deadline. "
    "Release only your exact job ID via cancel_job with confirm=true."
)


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

    argv = ["salloc", *interactive_args(account, constraint, nodes, time, excluded), "--no-shell"]
    started = monotonic()
    rc, out, errtxt = slurm.run(argv, timeout=knowledge.INTERACTIVE_TIMEOUT_SECONDS + 30)
    text = out + "\n" + errtxt
    m = _GRANTED_RE.search(text)

    if rc != 0 and not m:
        pending = _PENDING_RE.search(text)
        timed_out = rc == 124 or re.search(r"timed? out|timeout|immediate execution", text, re.I)
        if not timed_out and not pending:
            return err("salloc_failed", text.strip() or "salloc failed", text)
        kind = "salloc_timeout" if timed_out else "salloc_failed"
        reason = "timed out" if timed_out else "failed"
        if pending:
            jid = pending.group(1)
            if rc != 124:
                cleanup = "salloc exited"
            elif monotonic() - started >= AGE_GUARD_MINUTES * 60:
                cleanup = "no cancellation requested because of queue age"
            else:
                cancel_rc, _, detail = slurm.run(["scancel", "--state=PENDING", jid])
                cleanup = ("pending cancellation requested" if not cancel_rc
                           else f"cancellation failed: {detail.strip()}")
            return err(kind, f"salloc {reason} for {jid}, {cleanup}. Check job_status({jid}) "
                       "and confirm final accounting before another dry run. Do not auto-retry.", text)
        return err("salloc_timeout",
                   "salloc timed out without a job ID. Check nersc_status for pending, "
                   "running and recently finished jobs before retrying.", text)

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
        "use the same job for retries and one-node analysis (-N 1 -n 1, plus -G for GPU steps)",
        RELEASE_GUIDANCE,
    ])
