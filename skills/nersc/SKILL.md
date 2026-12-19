---
name: nersc
description: Drive NERSC Perlmutter through the nersc MCP tools — submit and monitor
  SLURM jobs with guardrails, forecast queue waits, diagnose failures, and check or
  move/migrate data and projects between $SCRATCH, CFS, and $HOME, including quotas,
  disk usage, filesystem placement, I/O problems, and purge policy. Use whenever the
  user wants to run, submit, monitor, or debug work on NERSC, or asks about NERSC
  storage, quotas, file placement, or moving data/projects between filesystems.
---

# NERSC workflow

Use this skill whenever the user wants to run, submit, monitor, or debug work on NERSC
Perlmutter.

## Discover tools once

Use registered tools directly. In Codex, filter the available tool catalog (ALL_TOOLS
when provided) for NERSC once and use the names it returns. Only hosts with deferred
schemas and ToolSearch need one batched ToolSearch call for "nersc". A SessionStart
message does not establish server health.

If tools are absent, check `codex mcp get nersc` and the server startup error.
Use the configured stdio command and environment for a direct MCP connection if
available. If initialization fails, report the error and follow the plugin README.
Do not improvise pip installs, bypass MCP with raw scheduler commands, or change
shared environments.

For storage, quota, placement or data movement, call `check_storage` first.
NEVER run `du`, `df`, `find`, or other filesystem scans on a login node. Directory sizes
and quota come from `check_storage`; sizing a large tree is an xfer-queue job, not a
login-node command.

## GPU memory

Default to `constraint="gpu"` for either size. To select a specific size, use
`constraint="gpu&hbm40g"` for 40 GB per GPU or `constraint="gpu&hbm80g"` for 80 GB
per GPU. Use the same value in `queue_wait_stats`, `submit_job` (`spec.constraint`
for both preview and submission) and `allocate_interactive`. Iris forecasts cover
the whole GPU queue for both sizes.

## Interactive work

1. Reuse an active allocation you started within the approved scope. Source the
   workspace environment in each new shell and use `SLURM_JOB_ID=<JID> srun --jobid=<JID>`
   for each step. Skip the interview, dry run and queue checks for steps and retries
   within that allocation. Never borrow someone else's job.
2. For a new allocation, use the workspace's effective compute settings, including
   unexpired overrides. Check the account, nodes, walltime, concurrent job limit,
   constraints and exclusions. Ask only for missing decisions or a change in scope.
   Treat an approved plan covering these settings as confirmation.
3. Run `check_storage`, `queue_advise` (interactive=true), `queue_wait_stats` and
   `submit_job` (dry_run=true, qos=interactive) once for the requested shape.
   Review the cost and warnings before allocation. Pass `exclude_nodes` as a list of
   individual hostnames in both the dry-run spec and `allocate_interactive`. Do not
   submit the batch preview.
4. Call `allocate_interactive` once with the approved settings and keep the returned
   ID. On timeout, check `job_status` or `nersc_status` and confirm accounting before
   retrying. Use `job_postmortem` first for failures. Release only your exact job ID
   with `cancel_job` and confirm=true when finished or idle. Never cancel aged queued
   work or put cancellation in an individual step's exit trap.

## Batch submission

<!-- wiki: slurm-jobs -->
<!-- wiki: qos-policy -->
<!-- wiki: friction-points -->
<!-- wiki: ml-workflows -->

1. Locate the script. Ask only if the path or intended script is ambiguous.

2. INFER-FIRST: read the script before asking anything. Infer GPU usage from signals such
   as `torch.cuda`, `cupy`, or `jax`; distributed framework from `torchrun`,
   `dist.init_process_group`, or `mpi4py`; argparse surface; imports; and environment
   needs.

3. Call `get_job_context` with the script path. Use the approved account, environment,
   nodes and walltime. Confirm any missing choices. Run `check_storage`, `queue_advise`
   and `queue_wait_stats` for the proposed shape.

4. If `get_job_context` says `untested` or `changed_since_success`, always propose a
   debug timing run first. A debug timing run must be <=30 minutes and should validate
   the script while measuring walltime; extrapolate measured runtime with a +25% margin.
   If the user declines, do a mandatory readiness review: statically screen the code against
   the claimed job shape. Check parallelism claim vs actual distributed setup, GPU claim
   vs code that uses CUDA, hardcoded local paths, and checkpointing presence when
   walltime is long (>6h). Rank findings as fatal, likely-waste, or cosmetic. Findings
   are advisory and require explicit acknowledgement. A fatal finding requires the user
   to literally say "submit anyway"; never silently block and never silently proceed.

5. CUDA mismatch check: if the code pins a CUDA version, such as a torch build CUDA,
   `cupy-cudaNNx`, or an `nvcc` requirement, compare it against `get_job_context`
   `cudatoolkit_modules` and suggest an aligned module or a matching `nersc/pytorch`
   image tag.

6. Before any real submission, always provide a pre-submit summary: the full generated
   script; every parameter including inferred ones, each individually overridable; the
   confirmed account; estimated node-hour cost as `nodes x walltime x QOS charge factor`;
   and the `queue_wait_stats` forecast for the chosen QOS. Use `submit_job` with dry_run=true first. Submit only within explicit batch
   approval. Require explicit regular-QOS approval. Report the jobid and start_estimate, then use
   `job_status` for monitoring.

7. After a debug timing run completes, offer one-confirm promotion to production. Read
   the run's elapsed time from `get_job_context` history, extrapolate with margin,
   pre-fill the production spec, confirm it, and submit. Persist the confirmed spec with
   `save_job_profile` so resubmissions skip the interview entirely. Re-ask only when the
   user wants changes.

8. QOS guidance: refuse >30 minutes in debug; suggest interactive for short GPU sessions;
   suggest preempt for checkpointed workloads because it can provide cheap capacity; warn
   before premium because it has a 2x charge factor.

## User Spectrum

<!-- wiki: ml-workflows -->

Users include materials scientists, physicists, chemists, and computer scientists. When
an application code is named, such as LAMMPS, VASP, GROMACS, or QE, prefer NERSC's
prebuilt images or modules over pip-installing. The catalog lives at
hub.docker.com/u/nersc.
