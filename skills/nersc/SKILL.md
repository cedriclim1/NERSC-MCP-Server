---
name: nersc
description: Use NERSC MCP for Perlmutter Slurm jobs, debugging, queues, quotas, storage, moving data between $HOME, $SCRATCH and CFS, placement and purge policy.
---

# NERSC on Perlmutter

## Read-only questions

For both job tools pass `{"jobid":"12345"}`, even when the output key differs.

- One job, age or timeout → `job_status` once. It includes live `submitted`
  and checks accounting if absent. Stop on `not_found` and report unknown. Investigate
  `unverified` before reuse or retry. After confirmed cancellation refresh the
  preview before a new request.
- Steps, exit codes or failure → `job_postmortem` directly. Inspect its rows.
- Multiple jobs → `nersc_status()`.
- Quotas or placement → `check_storage()` first. Check bytes and inodes.
- Wait history → `queue_wait_stats(constraint, qos, hours, nodes)` returns both
  windows. GPU sizes share history. Empty sample means count 0 and no mean.
- Accounts only → `get_job_context(script_path="")`. Batch with
  `queue_advise(nodes, time_minutes, gpus, task="production")` for regular
  estimates. Use total GPUs.

In Codex use one exec for independent reads. Match `mcp__nersc__<tool>` in
ALL_TOOLS by name and await the calls in that same exec. Avoid printing
the catalog. Return relevant fields, warnings and hints once.
In Claude Code call visible tools directly. Only hosts with deferred tools
need ToolSearch. Select just the missing tools in one search.
In Antigravity use `call_mcp_tool` for lazy tools and call eager tools directly.

Stop once answered. Inspect schemas or retry authorized reads if needed.
Respect job privacy. For missing tools check startup errors, `codex mcp get nersc`
or `agy plugin list` and `agy mcp list`. Try configured stdio, then report errors.
No duplicate shell checks, raw scheduler fallback, installs or shared env changes.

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
