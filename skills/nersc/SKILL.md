---
name: nersc
description: Use NERSC MCP for Perlmutter Slurm jobs, debugging, queues, quotas, storage, moving data between $HOME, $SCRATCH and CFS, placement and purge policy.
---

# NERSC on Perlmutter

## Read-only questions

Use `{"jobid":"12345"}` for both job tools.

- Status, age, timeout or missing job → `job_status` once. Includes
  submission time and checks accounting if absent. On `not_found` stop.
  State and cause are unknown. Investigate `unverified` before retry or reuse.
  Refresh the preview after confirmed cancellation.
- Known failure, steps or exit codes → `job_postmortem` alone covers parent
  and steps. Add status only for live details. List jobs with `nersc_status()`.
- Quotas or placement → `check_storage()` first. Check bytes and inodes.
- Waits → `queue_wait_stats(constraint, qos, hours, nodes)` covers both windows.
  Preserve `gpu&hbm40g` or `gpu&hbm80g` despite shared GPU history. Empty means
  zero jobs, no mean.
- Accounts → `get_job_context(script_path="")`. For regular estimates batch with
  `queue_advise(nodes, time_minutes, gpus, task="production")` using total GPUs.

Codex resolves ALL_TOOLS and calls `tools[name](args)` in the same exec.
Batch independent reads. Print relevant fields, warnings and hints only.
In Claude Code call visible tools directly. Only hosts with deferred tools
need one ToolSearch for missing schemas. Antigravity uses `call_mcp_tool` for lazy tools.

Respect job privacy. Stop when answered. For missing tools check startup,
`codex mcp get nersc`, `agy plugin list` or `agy mcp list`. Try configured stdio,
then report errors. No raw scheduler fallback, installs or shared env changes.

NEVER run `du`, `df`, `find`, or other filesystem scans on a login node. Directory sizes
and quota come from `check_storage`. Size large trees with an xfer-queue job.
Never compute on login nodes.

## Job operations

Read [job procedures](references/jobs.md) before planning, running, releasing
or diagnosing GPU congestion. Stop and report if unavailable.

Reuse compatible owned jobs. Require explicit approval for batch submission.
Never auto-retry timeouts, poll or schedule checks. Release on completion or
request. Await input up to 15 minutes within remaining walltime. Cancel only
your own exact ID with `confirm=true`.
