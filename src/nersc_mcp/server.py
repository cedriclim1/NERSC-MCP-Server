"""FastMCP app — tool registrations ONLY, no logic (DESIGN.md §3).

Run on a Perlmutter login node:  nersc-mcp   (or: python -m nersc_mcp.server)
Transport: stdio.
"""

from __future__ import annotations

import json
from typing import Optional

from mcp.server.fastmcp import FastMCP

from .tools.allocate import RELEASE_GUIDANCE, allocate_interactive as _allocate
from .tools.cancel import cancel_job as _cancel
from .tools.context import get_job_context as _context, save_job_profile as _save_profile
from .tools.jobinfo import job_status as _job_status
from .tools.postmortem import job_postmortem as _postmortem
from .tools.queue_advise import queue_advise as _queue_advise
from .tools.queue_wait import queue_wait_stats as _queue_wait_stats
from .tools.status import nersc_status as _status
from .tools.storage import check_storage as _storage
from .tools.submit import submit_job as _submit

NERSC_SERVER_INSTRUCTIONS = f"""Use registered NERSC tools directly. For deferred tools use the host catalog (ALL_TOOLS in Codex) or one batched ToolSearch call where supported. If tools are missing, diagnose MCP startup. Raw scheduler access is unsafe and raw shell is not a fallback for missing tools.

Reuse a compatible owned allocation via srun --jobid for the whole task, including one-node analysis. For new allocations use queue_advise with task, queue_wait_stats and submit_job(dry_run=true) once per approved shape. If the interactive preview says wait, defer allocation until estimated_start and refresh only the preview then. Use job_postmortem on failure.

{RELEASE_GUIDANCE}

Only after a GPU scheduling failure or a live interactive GPU estimate beyond six minutes, consider nersc_status(diagnostics=true) once. The hourly summary is shared across sessions. Never poll or repeat personal status for cluster diagnosis.

For any NERSC filesystem, storage, or quota question, call check_storage before any shell probing.

Never run du, df, find, or other filesystem scans on a login node. Directory sizes and quota come from check_storage; sizing a large tree is an xfer-queue job, not a login-node command."""

app = FastMCP("nersc", instructions=NERSC_SERVER_INSTRUCTIONS)


def _j(payload: dict) -> str:
    return json.dumps(payload, indent=2)


@app.tool()
def nersc_status(diagnostics: bool = False) -> str:
    """Default returns your jobs and recent accounting. Only after GPU scheduling failure or a long live interactive GPU estimate use diagnostics=true for a compact hourly snapshot of node states, interactive demand, your limits and major reservations. No polling. Cached diagnostics cannot confirm job state or predict a start."""
    return _j(_status(diagnostics=diagnostics))


@app.tool()
def submit_job(
               # Keep this as dict: FastMCP pre-validates typed SubmitSpec params
               # before tool code runs, bypassing the I6/DESIGN error envelope.
               # The docstring surfaces the schema; tools/submit.py validates it.
               spec: Optional[dict] = None, script_body: Optional[str] = None,
               dry_run: bool = False) -> str:
    """Build and submit a validated sbatch job. Pass spec={nodes,time,constraint:'cpu'|'gpu'|'gpu&hbm40g'|'gpu&hbm80g',qos,account,command,exclude_nodes?:[hostname],gpus?,ntasks_per_node?,cpus_per_task?,gpu_bind?,env_lines?,script_path?,job_name?} or script_body. Use 'gpu' for either size, 'gpu&hbm40g' for 40 GB per GPU or 'gpu&hbm80g' for 80 GB per GPU. Review the exact script first with dry_run=true. For interactive spec previews follow recommended_action before allocating. On wait, refresh at estimated_start."""
    return _j(_submit(spec=spec, script_body=script_body, dry_run=dry_run))


@app.tool()
def job_status(jobid: str) -> str:
    """State of one job (queued, running, or finished) with the reason code decoded into plain English and a start estimate when pending."""
    return _j(_job_status(jobid))


@app.tool()
def job_postmortem(jobid: str) -> str:
    """Classify why a finished job died: oom | time_limit | node_fail | cancelled | quota | script_error | unknown, each with a concrete fix hint."""
    return _j(_postmortem(jobid))


@app.tool()
def cancel_job(jobid: str, confirm: bool = False, force: bool = False) -> str:
    """Cancel a job. Requires confirm=true. Refuses PENDING jobs older than 60 min unless force=true — queue age accrues scheduler priority and cancelling discards it."""
    return _j(_cancel(jobid, confirm=confirm, force=force))


@app.tool()
def queue_advise(nodes: int, time_minutes: int, gpus: int = 0,
                 interactive: bool = False, task: Optional[str] = None) -> str:
    """Recommend QOS, walltime and node-hour cost. For automatic sizing, set task to 'workflow' (whole hours), 'iterative' (uncertain duration, use 0 minutes), 'standalone' (small analysis/light test) or 'distributed_test' (debug if feasible). Pass whole-task minutes before 25% margin. Task selects QOS. Omit task for explicit time and interactive flag."""
    return _j(_queue_advise(nodes, time_minutes, gpus=gpus, interactive=interactive, task=task))


@app.tool()
def queue_wait_stats(constraint: str, qos: str, hours: float, nodes: int = 1,
                     window_days: int = 30) -> str:
    """Forecast queue wait from Iris history. Match the job constraint ('cpu', 'gpu', 'gpu&hbm40g' or 'gpu&hbm80g'). Both memory sizes share the whole GPU queue forecast. Forecast failures should not block submission."""
    return _j(_queue_wait_stats(constraint, qos, hours, nodes=nodes, window_days=window_days))


@app.tool()
def allocate_interactive(account: str, nodes: int = 1, time: str = "04:00:00",
                         constraint: str = "gpu", exclude_nodes: Optional[list[str]] = None) -> str:
    """Request one persistent allocation after interactive dry-run advice. If advised to wait, defer this call. Use constraint='gpu' (default) for either size, 'gpu&hbm40g' for 40 GB per GPU, 'gpu&hbm80g' for 80 GB per GPU or 'cpu' for CPU only. Reuse the returned srun --jobid pattern for the whole task."""
    return _j(_allocate(account, nodes=nodes, time=time, constraint=constraint,
                        exclude_nodes=exclude_nodes))


@app.tool()
def check_storage(need: str = "") -> str:
    """Show filesystem quotas and, given need = software | job_io | shared_data | archive, say exactly where that data belongs and which gotchas apply (scratch purge, flock-on-CFS, quota-rejects-jobs)."""
    return _j(_storage(need))


@app.tool()
def get_job_context(script_path: str) -> str:
    """Report accounts, remembered profile/defaults, recent history joined to live sacct state, current hash safety flags, and available cudatoolkit module versions for a script. This tool never auto-applies an account; honor the user-approved account and scope."""
    return _j(_context(script_path))


@app.tool()
def save_job_profile(script_path: str, profile: dict,
                     set_default_account: bool = False) -> str:
    """Save the user-confirmed submit profile for a script path, optionally remembering profile.account as the session/user default account."""
    return _j(_save_profile(script_path, profile, set_default_account=set_default_account))


def main() -> None:
    app.run()


if __name__ == "__main__":
    main()
