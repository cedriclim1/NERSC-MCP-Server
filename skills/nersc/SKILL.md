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
when provided) for NERSC once. In the same exec, invoke the selected read-only
tools if the arguments are clear. Batch independent reads and reuse discovered
names. Pass job IDs as strings. Inspect the schema when uncertain and retry
authorized reads as needed. Return the relevant data, warnings and safety guidance.
Keep approval and preview steps separate from mutations.
In Antigravity, read a
lazy-loaded tool's cached schema file when needed and call it through `call_mcp_tool`
(or invoke eager tools directly). Only hosts with deferred schemas and ToolSearch need
one batched ToolSearch call for "nersc". A SessionStart message does not establish
server health.

If tools are absent, check `codex mcp get nersc` in Codex, `agy plugin list` /
`agy mcp list` (or `/mcp`) in Antigravity, and the server startup error.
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
   within that allocation. Use the same ID for reconstruction, retries, export,
   analysis and verification. A one-node step (`-N 1 -n 1`, plus `-G 1` if needed)
   belongs inside the four-node allocation. Partial GPU use during analysis is
   active work. Never borrow someone else's job or release and requeue to downsize.
2. For a new allocation, use the workspace's effective compute settings, including
   unexpired overrides. Check the account, nodes, walltime, concurrent job limit,
   constraints and exclusions. Ask only for missing decisions or a change in scope.
   Treat an approved plan covering these settings as confirmation.
3. Plan one allocation per approved independent workflow. Use the largest node
   count required by its steps. Estimate end-to-end minutes from comparable runs
   and logs, including setup, retries, export and analysis. Call `queue_advise`
   with nodes, total GPUs and `time_minutes` before margin. Choose one `task`.

   - `workflow` adds 25% and rounds up to whole hours. Use this for reconstruction
     with analysis, even if individual steps take minutes.
   - `iterative` with zero minutes requests advice for the full four-hour window
     when runtime is uncertain. Respect shorter workspace limits.
   - `standalone` allows 15 or 30 minutes only for small one-node jobs such as
     analysis of existing data or light tests. Never split a workflow to fit.
   - `distributed_test` suggests debug if the test fits with margin. Follow the
     batch approval rules for debug. Otherwise use multi-node interactive work.
     Test inside the existing multi-node job if one is already allocated.

   For explicit walltime omit `task` and pass `interactive=true`. Review the cost,
   limits and warnings. Never increase an approved budget or open a second job
   just because the concurrency limit permits it.
4. For new interactive work run `check_storage`, `queue_wait_stats` and
   `submit_job` (dry_run=true, structured spec with qos=interactive) once for the
   approved shape. Use the recommended `time` unless explicitly overridden.
   Match account, nodes, constraint, walltime and `exclude_nodes` (individual
   hostnames) to the allocation. Iris provides historical context only.
   Never submit the batch preview. Follow the live `recommended_action`.

   - `wait` means the estimate exceeds six minutes. Defer allocation until
     `estimated_start` (UTC). Use a host reminder or resume then, without shell
     sleeps or polling. Refresh only the dry run then. Estimates can move.
   - `allocate_now` means the estimate is within six minutes.
   - `try_once` means no usable estimate. Review any errors and allow one
     approved attempt if the shape is valid.

5. Call `allocate_interactive` once with the approved settings and keep the returned
   ID. On timeout, check `job_status` or `nersc_status` and confirm accounting before
   refreshing the preview. Never automatically resubmit after a timeout. Use
   `job_postmortem` first for failures. Never cancel aged queued work or put
   cancellation in an individual step's exit trap.

### Waiting for user input

Apply this to every granted interactive job, including short one-node CPU and
GPU jobs. Release immediately when the overall goal is complete or the user
requests release. Finishing one analysis in an open-ended session can leave
the next step undecided.

1. When work pauses for a decision, approval or next direction, even with no
   next goal yet, keep the allocation for up to 15 minutes (or the effective
   compute policy's interval). Set a fixed deadline per job from the start of
   the pause, capped by remaining walltime. Ask the user what to do next and
   include the job ID and release time with time zone.
2. Keep the turn open with an interruptible host wait. In Codex, ask
   asynchronously and use `clock.sleep` for the remaining time. In Antigravity,
   use a one-shot `schedule` timer with `TimerCondition` set to `"any"` and end
   the turn to wait for either the user or the timer. Never use
   shell sleeps, Slurm polling or a background process. If the host cannot
   wake on a deadline, disclose that limitation and release safely.
3. On direction, resume approved work on the same job. A clarification or
   reminder does not reset the deadline. A new pause after work resumes gets
   its own deadline. Never extend walltime or requeue to wait.
4. At the deadline, check for a reply or resumed work before releasing a
   still-idle job. For every release use `cancel_job` with your exact job ID
   and `confirm=true`. Report the outcome, including any cancellation failure.

## GPU queue diagnosis

Use `nersc_status(diagnostics=true)` only after a GPU scheduling failure (including
an allocation timeout) or a live interactive GPU preview returning `wait`. Skip
it if cached reservations or an existing diagnosis already explain the delay.
Never use it for routine setup, Iris forecasts, long batch waits or application
errors. Use exact job accounting to confirm a timeout before considering another request.

The optional summary shares one refresh per hour across sessions, including
failed reads. Do not poll or schedule an hourly refresh. Report the observation
time, relevant counts and decision only. GPU partitions overlap. Reservation
windows may change and do not guarantee a start. Future interactive GPU previews
automatically include relevant cached windows without a new diagnostic query.

## Batch submission

Use absolute script and output paths. The MCP server can start in the plugin
cache. For jobs that depend on a working directory, use a batch script with
an explicit `#SBATCH --chdir` and check it in the dry run.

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

Users include materials scientists, physicists, chemists, and computer scientists. When
an application code is named, such as LAMMPS, VASP, GROMACS, or QE, prefer NERSC's
prebuilt images or modules over pip-installing. The catalog lives at
hub.docker.com/u/nersc.
