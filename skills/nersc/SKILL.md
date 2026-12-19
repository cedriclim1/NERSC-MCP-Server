---
name: nersc
description: Use NERSC MCP for Perlmutter Slurm jobs, debugging, queues, quotas, storage, moving data between $HOME, $SCRATCH and CFS, placement and purge policy.
---

# NERSC on Perlmutter

## Read-only questions

Use the narrowest registered NERSC tool that answers the question. For `job_status` and
`job_postmortem` the exact input is `{"jobid":"12345"}`. Keep the user's output field names
separate from tool arguments.

- One job, age or timeout → `job_status` once. It includes live `submitted`
  and checks accounting if absent. Treat `not_found` as unknown. Investigate
  `unverified` before reuse or retry. After confirmed cancellation refresh the
  preview before a new request.
- Steps, exit codes or failure → `job_postmortem` directly. Inspect its rows.
- Multiple jobs → `nersc_status()`.
- Quotas or placement → `check_storage()` first. Check bytes and inodes.
- Wait history → `queue_wait_stats` once for both windows. GPU sizes share
  history. An empty sample has count 0 and no mean.
- Accounts only → `get_job_context(script_path="")`. For an estimate also
  call `queue_advise` with total GPUs. Use `task="production"` for regular QOS.

In Codex resolve names from ALL_TOOLS and call `tools[name](args)` in the same exec
when clear. Batch independent reads. Return only relevant fields, warnings and
hints. Only hosts with deferred tools need ToolSearch. In Claude Code select
all needed tools in one search, then call independent tools together.
Never duplicate MCP checks in the shell. In Antigravity use `call_mcp_tool` for lazy tools, reading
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
