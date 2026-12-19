"""FastMCP app — tool registrations ONLY, no logic (DESIGN.md §3).

Run on a Perlmutter login node:  nersc-mcp   (or: python -m nersc_mcp.server)
Transport: stdio.
"""

from __future__ import annotations

import json
from inspect import signature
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

NERSC_SERVER_INSTRUCTIONS = f"""Call visible NERSC tools directly. For missing schemas use ALL_TOOLS or one batched ToolSearch call. If tools are missing, diagnose startup because raw shell is not a fallback. Pass jobid as a string. Stop when evidence suffices.

Reuse your compatible allocation via srun --jobid. Before allocating, check storage, queue_advise, queue_wait_stats and submit_job(dry_run=true). On wait, refresh only the preview at estimated_start. Require explicit batch approval.

{RELEASE_GUIDANCE}

Use check_storage first for storage questions. Never run du, df, find, scans or compute on login nodes. Size large trees via xfer. Never poll."""

app = FastMCP("nersc", instructions=NERSC_SERVER_INSTRUCTIONS)

# Older FastMCP versions have no tool metadata parameter.
_PRELOAD = (
    {"meta": {"anthropic/alwaysLoad": True}}
    if "meta" in signature(app.tool).parameters else {}
)


def _j(payload: dict) -> str:
    return json.dumps(payload, separators=(",", ":"))


@app.tool()
def nersc_status(diagnostics: bool = False) -> str:
    """List your jobs and recent accounting. For one job including queue age use job_status. diagnostics=true is a shared hourly summary only for GPU scheduling failures or live interactive GPU estimates beyond six minutes. Never infer live state from it."""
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


@app.tool(**_PRELOAD)
def job_status(jobid: str) -> str:
    """job_status(jobid="12345") checks the live queue (including submitted, reason, start estimate) then accounting if absent. Unverified means investigate before reuse or retry."""
    return _j(_job_status(jobid))


@app.tool(**_PRELOAD)
def job_postmortem(jobid: str) -> str:
    """job_postmortem(jobid="12345") returns accounting for the job and steps, exit codes, failure category and fix. Call directly for step checks."""
    return _j(_postmortem(jobid))


@app.tool()
def cancel_job(jobid: str, confirm: bool = False, force: bool = False) -> str:
    """Cancel a job. Requires confirm=true. Refuses PENDING jobs older than 60 min unless force=true — queue age accrues scheduler priority and cancelling discards it."""
    return _j(_cancel(jobid, confirm=confirm, force=force))


@app.tool()
def queue_advise(nodes: int, time_minutes: int, gpus: int = 0,
                 interactive: bool = False, task: Optional[str] = None) -> str:
    """QOS and charge for total gpus. task='production' uses exact regular minutes. 'test' adds 25% for batch validation. For hands-on sizing use 'workflow', 'standalone', 'distributed_test' or 'iterative' (0 if uncertain). Omit task for fixed minutes."""
    return _j(_queue_advise(nodes, time_minutes, gpus=gpus, interactive=interactive, task=task))


@app.tool()
def queue_wait_stats(constraint: str, qos: str, hours: float, nodes: int = 1,
                     window_days: int = 30) -> str:
    """Both historical Iris windows in one call. GPU sizes share history. No matching jobs means count 0 and mean null. Use submit_job(dry_run=true) for live interactive estimates."""
    return _j(_queue_wait_stats(constraint, qos, hours, nodes=nodes, window_days=window_days))


@app.tool()
def allocate_interactive(account: str, nodes: int = 1, time: str = "04:00:00",
                         constraint: str = "gpu", exclude_nodes: Optional[list[str]] = None) -> str:
    """Request one persistent allocation after interactive dry-run advice. If advised to wait, defer this call. Use constraint='gpu' (default) for either size, 'gpu&hbm40g' for 40 GB per GPU, 'gpu&hbm80g' for 80 GB per GPU or 'cpu' for CPU only. Reuse the returned srun --jobid pattern for the whole task."""
    return _j(_allocate(account, nodes=nodes, time=time, constraint=constraint,
                        exclude_nodes=exclude_nodes))


@app.tool(**_PRELOAD)
def check_storage(need: str = "") -> str:
    """Get user and available project quotas together, including space and inodes. Optional need (software, job_io, shared_data or archive) adds placement advice. Call before filesystem probes."""
    return _j(_storage(need))


@app.tool()
def get_job_context(script_path: str) -> str:
    """Use script_path="" for account associations only. A real path adds profile, history, hash and CUDA checks. Never auto-apply an account."""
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
