# NERSC MCP design

Read sections 2 and 7 before editing. Changes to the invariants or tool semantics
require explicit user approval. Keep the [tool schemas](tests/fixtures/tool_schemas.json)
and the implementation in agreement.

## 1. Scope

The server runs on a Perlmutter login node and communicates with Claude Code,
Codex, Antigravity or another MCP client over stdio. It provides Slurm job
management, queue forecasts, interactive allocations, diagnostics and storage
advice.

The server does not bridge SSH, manage workflows, or expose file modification
or deletion tools. Container management, remote API execution and data transfer
are outside the current tool set. Storage advice never starts a transfer.

## 2. Hard invariants

Reject changes that weaken these safeguards.

- **I1 — No compute on login nodes.** No tool may execute reconstruction, training,
  scoring, or any CPU/GPU-heavy work in the server process. Tools run `sbatch`, `salloc`,
  `squeue`, `sacct`, `sinfo`, `sqs`, quota commands — nothing else heavy. Even "tiny"
  compute is banned.
- **I2 — Minimal process footprint.** The server spawns no background pollers, watchers,
  or recurring monitors. Every subprocess is short-lived (default timeout 30 s) and reaped.
  A login-node process-budget kill takes the whole session down.
- **I3 — Submission completeness.** `submit_job` always emits `--constraint`, `--qos`,
  `--time`, `--nodes`, `--account`; never relies on SLURM defaults (constraint has no
  default and debug-QOS is the silent fallback). GPU jobs always
  carry an explicit GPU request (`-G`/`--gpus*`).
- **I4 — Never cancel aged work silently.** `cancel_job` refuses PENDING jobs older than
  60 min unless `force=true`, and the refusal message explains queue-age priority.
- **I5 — Destructive ops are explicit.** Anything that cancels/changes existing state
  requires a `confirm=true` parameter. Read-only tools must be genuinely side-effect-free.
- **I6 — Structured output.** Every tool returns JSON: `{ok, data, warnings[], hints[]}`.
  Raw SLURM text goes in `data.raw` only as a supplement. Warnings carry the encoded
  knowledge (e.g. "debug QOS caps at 30 min — use interactive for 4 h").
- **I7 — No flock on CFS.** Any locking the server ever needs uses atomic `mkdir`
  spin-locks.
- **I8 — stdlib-only runtime deps** beyond the `mcp` package. No heavy imports at server
  startup (login-node budget, I2). `pydantic` is allowed as the MCP validation stack.

## 3. Architecture

- **Language/runtime:** Python ≥3.10 (Perlmutter's `module load python` provides it),
  official `mcp` Python SDK, **stdio transport only**.
- **Layout:**
  ```
  nersc-mcp/
    pyproject.toml          # deps: mcp, pydantic; dev: pytest
    src/nersc_mcp/
      server.py             # FastMCP app: tool registrations only — no logic
      slurm.py              # subprocess wrappers: run(), parse helpers (pure functions)
      knowledge.py          # QOS table, node specs, env exports — DATA, not code
      store.py              # local state and atomic writes
      util.py               # result and error envelopes
      tools/                # tool implementations
        status.py submit.py jobinfo.py postmortem.py cancel.py
        queue_advise.py queue_wait.py allocate.py storage.py context.py
    tests/                  # pytest; mock subprocess — tests never call SLURM
    DESIGN.md  AGENTS.md  CLAUDE.md  README.md
  ```
- **Plugin manifests:** root `.mcp.json` is the shared Claude Code and Codex MCP
  definition, and `.codex-plugin/plugin.json` points Codex to it. Claude discovers
  the root file and its manifest intentionally carries no second inline MCP
  registration. Antigravity reads `.antigravity-plugin/plugin.json`, root
  `mcp_config.json` (`timeoutSeconds: 480`), and root `hooks.json` (invoking
  `hooks/session-context.sh --antigravity` for strict protojson `SessionStart`
  output). All three clients share `skills/nersc/SKILL.md`,
  `hooks/session-context.sh`, and `bin/plugin-bootstrap.sh`, using `PLUGIN_ROOT`
  or `CLAUDE_PLUGIN_ROOT`. Codex resolves the MCP working directory `.` relative
  to the installed plugin when the variables are absent. Hooks require an explicit
  client root (or `<plugin-root>` cwd in Antigravity). None searches a user's Git
  checkout for an executable.
- Keep site policy, node specifications and filesystem facts in `knowledge.py`.
  Cite NERSC documentation or describe the dated observation behind a value.
- Route all tool subprocesses through `slurm.run()`. Pass an argument list,
  capture output, set a timeout, and translate failures into structured errors.

## 4. Tool contracts

Use typed parameters and document each tool for the client. For object-shaped
parameters such as `submit_job.spec`, accept a dictionary at the MCP boundary
and validate it inside the tool so errors retain the I6 envelope.

1. **`nersc_status(diagnostics=False)`** — read-only. User's queue (`squeue --me`), recent completions
   (`sacct` last 24 h). AC: returns within 10 s; JSON lists jobs
   with jobid/name/state/reason/elapsed; works with zero jobs.
   Optional diagnostic mode replaces personal history with a compact GPU summary
   after scheduling failure or a long interactive estimate. Share a private
   aggregate cache across sessions, claiming the hour before any scheduler reads.
   One filtered `squeue`, one `sinfo` and one reservation read per refresh.
   No polling, raw responses or forced refresh. Keep the calendar until the
   windows end. Interactive GPU previews read it locally without collecting data.
2. **`submit_job(script_body?, spec?, dry_run=False)`** — EITHER validate+submit a
   user-provided script OR build one from a spec `{nodes, time, constraint, qos, account,
   gpus?, ntasks_per_node?, exclude_nodes?, command}`. Applies I3; injects affinity defaults
   (`--cpu-bind=cores`) and known-good env exports; `dry_run=True` returns the exact
   script without submitting. AC: dry-run of a GPU spec contains `--constraint=gpu`, a `--gpus`
   line, `--cpu-bind=cores`; submitting without account/time/constraint returns a
   validation error naming the missing field; a real debug-QOS submit returns a jobid.
   Structured interactive dry runs use one `srun --test-only` with the allocation
   options and a fixed inert command. Return UTC start and wait duration when
   available. Advise waiting until that start if more than six minutes away,
   otherwise advise one request. Missing estimates warn and permit one attempt.
3. **`job_status(jobid)`** — squeue + sacct merge: state, reason (decoded:
   `QOSMaxJobsPerUserLimit` → "you hit the per-user run limit for this QOS"), start
   estimate (from the live queue), elapsed/limit. AC: pending, running, and finished jobs
   all return a decoded `state_explained` string. Return live submission time, identify
   the source, and use `phase=unverified` for accounting-only activity or unclear states.
   Verify live ownership and state before reuse.
4. **`job_postmortem(jobid)`** — sacct exit codes + DerivedExitCode + state → classified
   cause: `oom | time_limit | node_fail | cancelled | quota | script_error | unknown`,
   each with a one-line fix hint (e.g. oom → "reduce per-task memory or request more
   nodes; GPU nodes have ~150 GB usable GPU RAM"). AC: classifier unit-tested against
   captured sacct fixtures for each category.
5. **`cancel_job(jobid, confirm=False, force=False)`** — I4+I5 guarded scancel.
   AC: refuses without confirm; refuses aged pending job without force and explains why.
6. **`queue_advise(nodes, time_minutes, gpus=0, interactive=False, task=None)`** — recommends QOS
   from the knowledge table with cost estimate (charge formula) and warnings (debug ≤30
   min, premium 2-4×, preempt min 2 h, shared ≤0.5 node, [25% regular discount](https://docs.nersc.gov/jobs/policy/#big-job-discount)).
   Production uses regular QOS with exact minutes, even for short jobs. Batch tests
   use debug when they fit with 25% margin, otherwise recommend regular with a warning.
   Interactive task sizing uses total minutes before 25% margin. Round workflows up
   to whole hours, use the full window for uncertain iterative work and allow
   short interactive jobs only for small standalone one-node tasks. Distributed
   tests use debug if feasible, otherwise multi-node interactive. Test boundaries
   and charge the recommended shape. Preserve explicit sizing when task is absent.
7. **`allocate_interactive(account, nodes=1, time="04:00:00", constraint="gpu", exclude_nodes=None)`** — runs
   `salloc ... --no-shell`, returns JID + ready-to-copy usage pattern
   (`SLURM_JOB_ID=<JID> srun --jobid=<JID> ...`). AC: returns the granted JID; the response includes the srun
   pattern verbatim. The allocation and generated batch script accept the same
   `cpu`, `gpu`, `gpu&hbm40g` and `gpu&hbm80g` constraints and optional list of excluded
   hostnames. Default to `gpu` for either GPU size. Iris forecasts for both memory
   constraints use the whole GPU queue.
   Leave the native six-minute pending timeout unchanged. The process timeout
   allows another 30 seconds for Slurm to exit. Only on a local timeout request
   cleanup of this job if pending and younger than the queue-age guard. Preserve
   late grants and require accounting checks before retry. No automatic retries.
   Once granted, the host follows the [interactive wait policy](skills/nersc/SKILL.md#waiting-for-user-input).
   It handles the user response deadline without a server-side timer.
8. **`check_storage(need="")`** — quotas (`showquota -J`, table fallback), placement
   advice for a given need (software → /global/common; job I/O → $SCRATCH with purge
   warning; shared data → CFS; never $HOME for parallel I/O), flock-on-CFS warning when
   relevant. Also reports CFS project quotas (`showquota -J -N <proj>`) and
   `/global/common/software/<proj>` quotas (`--cmn`) for each project the user belongs
   to (groups ∩ existing cdirs), with near-quota warnings at ≥85% space or inodes —
   conda envs and shared software live there and are inode-heavy. HPSS quotas
   (`--hpss`) are outside the current scope. AC: advice table
   unit-tested; JSON + table quota parses handle the real command output;
   project/common rows and the near-quota warning fixture-tested.
9. **`queue_wait_stats(constraint, qos, hours, nodes=1, window_days=30)`** — expected
   queue wait for a job shape from Iris. The server uses
   `POST https://iris.nersc.gov/graphql_web` with GraphQL
   `query { queueWaitTime { queueWaitTime(qos: "<internal>", startMin: "<%Y-%m-%dT%H:%M:%S>",
   startMax: "...") { qos nodes hours waitHours jobCount maxWaitHours } } }`.
   Both date args are REQUIRED (server 500s otherwise); rows are bucketed by
   (qos, nodes, requested-hours); `qos` uses SLURM-internal names — the user-facing
   (constraint, qos) pair maps via a table in `knowledge.py` (cpu+regular → `regular_1`,
   gpu+regular → `gpu_regular`, gpu+debug → `gpu_debug`, etc.). The tool returns BOTH a long-term window
   (default 30 days) and a short-term window (previous day 00:00 → now) for historical context.
   Interactive previews use the live Slurm estimate for start advice.
   Uses stdlib `urllib.request` only (I8); 10 s timeout; on any HTTP/parse failure returns
   a structured error and NEVER blocks submission decisions (advice, not a gate).
   AC: qos-mapping table unit-tested; response parser fixture-tested against captured API
   output; empty-bucket result returns ok with an explicit "no jobs matched this shape"
   hint rather than fabricating a number.
10. **`get_job_context(script_path)`** — read-only pre-submit context for a batch script.
   An empty script path requests only account associations. A nonempty path
   returns available accounts from `sacctmgr show assoc user=$USER format=account -nP`,
   remembered default account if present, stored per-script profile, capped submission
   history joined to one bounded `sacct -j <comma ids> -o JobID,State,Elapsed -nP` call,
   current-file hash safety flags (`untested`, `changed_since_success`), and parsed
   `module avail cudatoolkit` versions for CUDA mismatch advice. It never applies an
   account automatically; the calling agent must confirm choices with the user. AC:
   table-driven tests cover new, unchanged-completed, edited-since-success, and
   failed-only histories; module parser handles captured module output.
11. **`save_job_profile(script_path, profile, set_default_account=False)`** — persists a
   user-confirmed submit profile for an absolute script path in the local state store,
   optionally also saving `defaults.account`. The state store is
   `~/.nersc-mcp/state.json`, never CFS; writes are atomic via same-directory tmp +
   `os.replace`; concurrency is last-writer-wins with no locks; corrupt JSON is moved to
   `state.json.bad` and treated as empty with an envelope warning. AC: atomic failure
   leaves the original store intact; corrupt-store recovery backs up and warns.

## 5. Error handling

- Subprocess timeout/nonzero → `{ok:false, error:{kind, message, raw}}` — never a Python
  traceback across the MCP boundary.
- SLURM textual errors are *translated*: the raw line plus a plain-English `hint`.
- Unknown states pass through as `unknown` with raw text — never guess silently.

## 6. Testing and verification

1. Run the mocked unit suite away from login nodes. Cover each tool contract,
   including failure paths. Keep the schema fixture in sync with approved changes.
2. Run the [stdio smoke check](tests/integration/mcp_smoke.py) on Perlmutter.
   Verify initialization, all 11 tools, storage, queue advice, submission preview
   and status. A dry run must never submit a job.
3. For distribution changes, verify plugin discovery, the shared skill and hook,
   and the installed server in each affected client. Keep accounts, paths and
   scheduler output private. Record check outcomes in the pull request.

## 7. Working agreement

Follow [AGENTS.md](AGENTS.md) for scope, implementation and review. See the
[development guide](README.md#development) for commands. If a parser or a
policy assumption conflicts with observed output, capture a minimal redacted
example and resolve the discrepancy before changing behavior.
