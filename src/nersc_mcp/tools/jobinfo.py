"""job_status — squeue+sacct merge with decoded states (DESIGN.md §4.3)."""

from __future__ import annotations

from .. import knowledge, slurm
from ..util import err, result

_SQUEUE_FMT = "%i|%j|%T|%r|%M|%l|%S|%V"


def job_status(jobid: str) -> dict:
    jobid = str(jobid).strip()
    if not jobid.replace("_", "").replace(".", "").isdigit():
        return err("bad_args", f"jobid must be numeric, got {jobid!r}")

    queue_rc, out, queue_error = slurm.run(["squeue", "-j", jobid, "--noheader", "-o", _SQUEUE_FMT])
    live = slurm.parse_squeue_table(out) if queue_rc == 0 else []
    job = next((j for j in live if j["jobid"] == jobid), None)
    if job:
        state = job["state"]
        reason = job["reason"]
        explained = knowledge.REASONS.get(
            reason, f"state {state}" + (f", reason {reason}" if reason and reason != "None" else ""))
        return result(True, {
            "jobid": jobid, "phase": "queued/running", "state": state,
            "state_explained": explained, "reason": reason,
            "elapsed": job["elapsed"], "time_limit": job["time_limit"],
            "start_estimate": job["start_estimate"], "submitted": job["submitted"],
            "source": "squeue",
        })

    rc, out, errtxt = slurm.run([
        "sacct", "-j", jobid, "-X", "-P",
        "-o", "JobID,JobName,State,ExitCode,Elapsed,Timelimit,Reason"])
    if rc != 0:
        return err("sacct_failed", errtxt.strip() or "sacct failed", errtxt)
    rows = slurm.parse_sacct_table(out)
    row = next((item for item in rows if item.get("jobid") == jobid), None)
    if row is None:
        if queue_rc:
            return err("squeue_failed", "Live lookup failed and accounting has no matching job",
                       queue_error.strip())
        return err("not_found", f"No job {jobid} in the queue or recent accounting. State and cause unknown.")
    state = row.get("state") or "UNKNOWN"
    code = state.split()[0]
    finished = code in knowledge.TERMINAL_STATES
    warnings = ["Live queue lookup failed. Showing accounting only."] if queue_rc else []
    if not finished:
        warnings.append("No live confirmation. Investigate before reuse or a new request.")
    explained = {
        "COMPLETED": "finished successfully",
        "FAILED": "exited nonzero — run job_postmortem for classification",
        "TIMEOUT": "hit its time limit — request more time or checkpoint",
        "OUT_OF_MEMORY": "killed by the OOM handler — run job_postmortem",
        "CANCELLED": "cancelled (by user or admin)",
        "NODE_FAIL": "node failure",
    }.get(code, f"accounting reports {state}")
    return result(True, {
        "jobid": jobid, "phase": "finished" if finished else "unverified",
        "state": state, "source": "sacct",
        "state_explained": explained, "exit_code": row.get("exitcode"),
        "elapsed": row.get("elapsed"), "time_limit": row.get("timelimit"),
    }, warnings)
