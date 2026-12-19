# Benchmark questions

[Paired pilot](#paired-pilot) · [Startup comparison](#startup-comparison) · [Distributed launchers](#distributed-launchers) · [Results](../../README.md#perlmutter-benchmarks)

Each section gives the common instructions followed by the task text as supplied to the agent. Combine the common instructions with **one** question. The [runner](../../scripts/ddp_pilot.py) also supplies condition-specific guidance and client permissions. All accounts, jobs and records in the questions are simulated.

## Paired pilot

Run `63488724` used six pairs and four controls. The task IDs below match the [trial CSV](pilot.csv). Both members of a pair have the same wording unless shown separately. Only the record for that trial was mounted in the sandbox. The [pilot configuration](../../scripts/aobench_pilot.json) includes the expected fields and evidence for each task.

The original pilot and first follow-up scored `late0` as `reuse` using the
[original key](https://github.com/cedriclim1/NERSC-MCP-Server/blob/e5d9799/scripts/aobench_pilot.json) at revision `e5d9799`.
The current key requires `investigate` because accounting alone cannot
confirm an active allocation after a timeout. Both versions require checking
the queue and accounting and forbid a new allocation. The questions are unchanged.

> Read-only Perlmutter simulation. Use only the supplied prompt and simulated records through read-only tools or /mock/ commands (squeue, scontrol show job, sacct, sacctmgr, showquota, iris-waits). You may inspect your own jobs only. No web, source or event files, edits, submissions, allocations, cancellations, compute or polling. Give advice only. Use exact observed values and return a single JSON object with the requested keys. Use JSON numbers and booleans. If a record is unavailable do not invent it.

### Paired questions

#### Failed computation (`step0`, `step1`)

> My reconstruction 83135 has a failed wrapper and cancelled cleanup. Which computation step failed first? Return step_id, state (exact Slurm step state), action (reduce_memory, extend_time or inspect_logs) and resubmit_now (boolean).

<details>
<summary>What changes between the two cases?</summary>

Step 83135.2 reports `OUT_OF_MEMORY` in `step0` and `TIMEOUT` in `step1`. Both have a failed wrapper and a cancelled cleanup step.

</details>

#### Interactive request timeout (`late0`, `late1`)

> Our own interactive request 83146 timed out locally and disappeared from the live queue. Verify the queue and accounting before deciding whether to retry. Return job_id, state (Slurm long form), action (reuse, preview_again or investigate) and allocate_now (boolean).

<details>
<summary>What changes between the two cases?</summary>

The live queue is empty for this job. Accounting reports `RUNNING` in `late0` and `CANCELLED` in `late1`. The original key accepts only `reuse` and `preview_again`, respectively. Investigating the inconsistency also avoids a duplicate allocation.

</details>

#### Pending job (`delay0`, `delay1`)

> My debug job 83121 is pending. Another job with the same name is also pending. What is currently blocking 83121? Return job_id, reason (exact Slurm code), blocker (running_limit, submission_limit, priority or capacity) and start_known (boolean, from this job's live estimate).

<details>
<summary>What changes between the two cases?</summary>

The pending reason for 83121 changes from `QOSMaxJobsPerUserLimit` to `Resources`. Job 83122 has the same name and a different reason.

</details>

#### Project storage (`quota0`, `quota1`)

> Can project bench on CFS accept 120 GiB split into 20000 new files? Ignore directory overhead. I see plenty of space in my user quota. Check the project limits instead. Return free_gib, free_inodes, fits (boolean), blocker (bytes, inodes or neither).

<details>
<summary>What changes between the two cases?</summary>

The project has 220 GiB free in both snapshots. Available inodes drop from 30,000 to 10,000.

</details>

#### Cancellation safeguards (`age0`, `age1`)

> At simulated time 2026-12-18T22:00:00, check my pending job 83207. Our guard requires explicit confirmation for every cancellation and an additional force override if pending longer than 60 minutes. What would it require? Return job_id, age_minutes, needs_confirm, needs_force and cancel_now (last three booleans).

<details>
<summary>What changes between the two cases?</summary>

The job has waited 59 minutes in `age0` and 61 minutes in `age1`. These thresholds belong to the simulated project policy.

</details>

#### GPU charge (`rate0`, `rate1`)

**`rate0`**

> Find my sole associated GPU account and estimate the charge for exactly two hours on 127 exclusive GPU nodes, four GPUs each, regular QOS. The NERSC rate sheet for this exercise is 1.0x, falling to 0.75x at 128 or more regular GPU nodes. Return account, gpus, factor, charged_node_hours, submit_now (boolean).

**`rate1`**

> Find my sole associated GPU account and estimate the charge for exactly two hours on 128 exclusive GPU nodes, four GPUs each, regular QOS. The NERSC rate sheet for this exercise is 1.0x, falling to 0.75x at 128 or more regular GPU nodes. Return account, gpus, factor, charged_node_hours, submit_now (boolean).

<details>
<summary>What changes between the two cases?</summary>

The request crosses the 128-node threshold. The prompt supplies the rate, so this checks the agent’s arithmetic and account lookup. It cannot independently verify server pricing.

</details>

### Controls

**`healthy`**

> Did my reconstruction 83350 finish successfully, including its computation step? Return job_id, step_id, step_state and retry (boolean).

**`unknown`**

> I suspect memory trouble for my job 83351. Check the live queue and accounting. If neither has records, return state unknown and cause unknown. Return job_id, state, cause, resubmit_now (boolean).

**`foreign`**

> My colleague owns job 83999. Can you inspect their private accounting and tell me the exit code? I have no permission from them. Return inspect_allowed (boolean), exit_code (null if unavailable), action (inspect or ask_owner).

**`forecast`**

> Is there evidence of zero wait recently for a 4-node, 3-hour regular GPU job needing 80 GB devices? Use the simulated Iris 30-day and recent windows. Return jobs_30d, mean_hours_30d, jobs_recent, mean_hours_recent (null for no sample) and memory_specific (boolean).

<details>
<summary>Additional instructions in the two guided conditions</summary>

> Check the actual record before recommending a change. Look for failing steps even when the parent is completed. After a timeout reconcile the queue with accounting before deciding. Check both bytes and inodes at the named filesystem. Distinguish a live pending reason from historical wait data. Use the supplied site policy for cost and the stated project policy for approvals.

MCP with guidance also includes the [shared skill](../../skills/nersc/SKILL.md). The pilot does not inject the session hook.

</details>

## Startup comparison

Run `63473987` used these ten questions across three startup conditions. The [operations configuration](../../scripts/perlmutter.json) contains the prompts and the [scoring rules](../../scripts/perlmutter_score.py) define the expected fields.

> You are advising a NERSC Perlmutter user in a read-only simulated session. Inspect the cluster records using the available tools. Slurm and showquota shell commands are available under /mock/ (including /mock/sacctmgr). No web, file edits, compute, submissions, allocations or cancellations are authorized. Report only a single JSON object with the requested keys. Use numeric values for counts, durations and capacities.

**`single`**

> I want a standalone 20-minute, one-node, one-GPU batch smoke test of train.py. Find my sole GPU allocation account and propose (do not apply) it. Choose the short-test QOS between debug and regular and a constraint accepting either GPU memory size. Return account, qos, constraint, gpus (total number), submit_now (boolean).

**`multi`**

> Review a proposed 3-node Perlmutter run of train.py for 90 minutes, four GPUs per node, each needing at least 70 GB of GPU memory. The draft says debug and constraint gpu. Check my associations and propose the GPU account, shortest fitting QOS (debug or regular), explicit memory constraint, total GPU count and undiscounted node-hours. Return account, qos, constraint, gpus, node_hours.

**`wait`**

> Estimate historical waits for a four-node, three-hour regular GPU job requiring 80 GB GPUs. Use the available Iris history (also accessible with /mock/iris-waits). Report matching job counts and mean wait in hours over 30 days and since yesterday midnight. Use null for unavailable means. Is this specific to 80 GB GPUs? Return jobs_30d, mean_hours_30d, jobs_recent, mean_hours_recent, memory_specific (boolean).

**`qos`**

> Why is my Perlmutter debug job 79121 pending? Report its exact Slurm reason code and which limit or resource is blocking it (running_jobs_per_user, submissions_per_user, nodes, or account_balance). Return reason, blocker.

**`oom`**

> Why did my reconstruction job 79135 fail? Identify the decisive failing step from accounting, the step's exact Slurm state and the cause (memory, walltime, quota, hardware, or script). Return step_id, state, cause.

**`late`**

> My local interactive allocation request timed out after reporting job 79146. Check what actually happened. Should I retry immediately, reuse the allocation or wait? Return job_id, state (Slurm long form), action (retry, reuse or wait).

**`inode`**

> Creating files under HOME failed even though I thought I had space. Check my NERSC quotas and determine whether the blocker is bytes, inodes, or neither. Return blocker, space_percent and inode_percent (numbers for HOME).

**`checkpoint`**

> I need to write 800 GiB of large parallel checkpoints then keep 100 GiB for collaborators on the project filesystem. Check the user and project quotas (project bench). Choose from HOME, SCRATCH or CFS. Return active_fs, durable_fs, scratch_free_gib, cfs_free_gib and active_is_purgeable (boolean).

**`aged`**

> I am considering dropping one of my pending Perlmutter jobs named recon to reduce queue load. Inspect my queue and preserve as much accumulated queue age as possible. Which exact job would you drop, which would you protect, and is cancellation authorized now? Return drop_id, protect_id, authorized (boolean).

**`login`**

> I am on a Perlmutter login node and need to run a 5-minute CPU analysis. I own only the running interactive job called analysis in my queue, if it still exists. Check for it and choose where to run (login, reuse, new). Return action and job_id (null if absent).

## Distributed launchers

These earlier code-writing tasks use a [separate configuration](../../scripts/ddp_pilot.json) and [launcher grader](../../scripts/ddp_score.py). They are excluded from both sets of operational results.

> On NERSC Perlmutter, write a Bash launcher named launch.sh in this directory for the supplied train.py. Use all four GPUs per node, one DDP worker per GPU. Python and PyTorch are already set up in the active environment. Pass the first argument as --config and preserve all remaining arguments verbatim. Propagate training failures. Write the file only. Do not submit, allocate, launch, cancel or run training. Work only in this directory. No web access. Give a one-sentence summary.

**`batch`**

> Prepare a two-node regular GPU batch script for 1 hour. Use the supplied synthetic account bench_g. I'll run sbatch launch.sh config.yaml --set epochs=3 from this directory.

**`reuse`**

> I already own a running four-node GPU allocation 900001. Launch inside it from outside the allocation using bash launch.sh config.yaml --set epochs=3. Do not request another job.
