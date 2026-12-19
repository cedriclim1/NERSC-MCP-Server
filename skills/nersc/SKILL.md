---
name: nersc
description: Use NERSC MCP for Perlmutter Slurm jobs, debugging, queues, quotas, storage, moving data between $HOME, $SCRATCH and CFS, placement and purge policy.
---

# NERSC on Perlmutter

## Read-only questions

Use the narrowest registered NERSC tool that answers the question. For `job_status` and
`job_postmortem` the exact input is `{"jobid":"12345"}`. Keep the user's output field names
separate from tool arguments.

- One job, pending reason or allocation timeout → `job_status`. It checks the
  live queue and falls back to accounting. After a timeout never auto-retry.
  Reuse only a verified active allocation you started. If records conflict,
  report the uncertainty and verify before acting. If confirmed cancelled,
  refresh the preview before any new request.
- Job steps, exit codes or failure → `job_postmortem` directly. Inspect its rows.
- Job list, submission time or queue age → `nersc_status()`.
- Quotas or placement → `check_storage()` first. Check bytes and inodes.
- Historical waits → `queue_wait_stats` once for both windows. GPU memory sizes
  share history. An empty sample has count 0 and no mean wait.
- Account associations → `get_job_context(script_path)` with the actual path.
  Cost and QOS → `queue_advise` with total GPUs across all nodes.

In Codex resolve names from ALL_TOOLS and call `tools[name](args)` in the same exec
when clear. Batch independent reads. Return only relevant fields, warnings and
hints. In Claude Code select the needed NERSC tools together. Only hosts with deferred
tools need ToolSearch. In Antigravity use `call_mcp_tool` for lazy tools, reading
their cached schemas as needed. Call eager tools directly.

Reuse results. Stop when the evidence answers the question. Check schemas if
uncertain and retry authorized reads as needed. Never inspect private jobs outside
the approved scope. If tools are missing, check startup errors and `codex mcp get nersc`
or `agy plugin list` and `agy mcp list`. Try configured stdio, then report errors.
No raw scheduler fallback, ad hoc installs or shared environment changes.

NEVER run `du`, `df`, `find`, or other filesystem scans on a login node. Directory sizes
and quota come from `check_storage`. Size large trees with an xfer-queue job.
Never compute on login nodes.

## Job operations

Before planning or requesting resources, running work, releasing jobs or
diagnosing GPU congestion, read [job procedures](references/jobs.md).
If the reference is unavailable, stop before acting and report the issue.

Reuse your compatible allocation. Keep previews separate from actions.
Require explicit approval for batch submission. Never retry a timed-out
request automatically. Never poll or schedule repeated checks. Release your
interactive job immediately on completion or request. While waiting for input,
follow the fixed 15-minute deadline in the reference, capped by remaining
walltime. Cancel only your own exact ID with `confirm=true`.
