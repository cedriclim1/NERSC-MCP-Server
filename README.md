# NERSC MCP for Perlmutter

NERSC MCP v0.2.7 gives Claude Code and Codex 11 tools to plan, submit and
diagnose Slurm jobs and check storage on Perlmutter. Both plugins include the
same MCP server, guided skill and session hook.

## Before you install

Use a Perlmutter login shell with your own NERSC account, Python 3.10 or
newer, and the client you plan to use. Run `module load python` before
starting the client or point the plugin at an absolute Python executable.
The installer needs access to Python package downloads.

The server runs with your permissions. It can submit jobs that consume your
allocation and cancel jobs with confirmation. Start with a read-only request
such as “Show my queue” or ask for a dry run. Review the account, resource
request and script before approving a submission.

Choose one setup per client to avoid duplicate registrations.

## Claude Code

Run these commands inside Claude Code on Perlmutter.

```text
/plugin marketplace add cedriclim1/nersc-claude-plugin
/plugin install nersc@nersc-claude-plugin
```

Use `/mcp` to check that `nersc` is connected. Ask for `nersc_status`, then
use `/nersc` for guided job or storage assistance. If prompted, **Python
interpreter** and **Install/data directory** are optional. Choose a private
directory dedicated to this plugin.

## Codex

The local marketplace requires Git and `jq`. Start with a clean checkout.
The staging script packages the Git index, records absolute paths in the
snapshot and prepares a private runtime. Keep the snapshot in place for as
long as the plugin is installed.

```bash
module load python
git clone https://github.com/cedriclim1/nersc-claude-plugin.git
cd nersc-claude-plugin
SNAPSHOT="$HOME/.local/share/nersc-mcp/codex-$(git rev-parse --short HEAD)"
scripts/stage-codex-marketplace.sh "$SNAPSHOT"
codex plugin marketplace add "$SNAPSHOT"
codex plugin add nersc@nersc-local
codex plugin list --marketplace nersc-local
codex mcp get nersc
```

Check the installed runtime from the same shell. The smoke check reads queue
and quota information and previews a submission. It does not submit a job.

```bash
"$SNAPSHOT/runtime/venv/bin/python" tests/integration/mcp_smoke.py \
  "$SNAPSHOT/runtime/venv/bin/nersc-mcp"
```

Expect `SMOKE PASS`. Start a fresh Codex session and ask for `nersc_status`.
Review the `SessionStart` hook before granting hook trust. The tools and
skill work without the hook.

### Update or uninstall

To update, check out the desired revision and stage it in a new directory
before switching the registration. The staging script refuses to overwrite
an existing snapshot. Keep the previous snapshot until the new one works.

```bash
module load python
NEXT="$HOME/.local/share/nersc-mcp/codex-$(git rev-parse --short HEAD)"
scripts/stage-codex-marketplace.sh "$NEXT" &&
  codex plugin remove nersc@nersc-local &&
  codex plugin marketplace remove nersc-local &&
  codex plugin marketplace add "$NEXT" &&
  codex plugin add nersc@nersc-local
```

To uninstall, run only the two removal commands. The client registration is
separate from user data in `~/.nersc-mcp/`.

## Standalone MCP server

For tools alone, register the bootstrap from the repository root in your
preferred client. This setup omits the bundled skill and hook.

```bash
module load python
codex mcp add nersc --env NERSC_MCP_PYTHON="$(command -v python3)" -- "$PWD/bin/plugin-bootstrap.sh"
```

For Claude Code, use the following command instead.

```bash
module load python
claude mcp add nersc -- "$PWD/bin/plugin-bootstrap.sh"
```

## Runtime and troubleshooting

- The bootstrap resolves the plugin directory from `PLUGIN_ROOT`, then
  `CLAUDE_PLUGIN_ROOT`, then the checkout containing the script. If the
  wrong copy starts, check these variables and the registered command.
- The bootstrap uses `NERSC_MCP_PYTHON`, the configured Claude interpreter,
  or `python3` on `PATH`, in that order. It checks that the MCP server imports
  and the console script points to a working interpreter.
- For the runtime directory it checks `NERSC_MCP_DATA`, `PLUGIN_DATA`,
  `CLAUDE_PLUGIN_DATA`, the configured Claude directory, then
  `~/.local/share/nersc-mcp`. The bootstrap can replace the `venv/` inside
  this directory. Use a private directory with no other environments.
- If startup fails, check the Python version, write permissions, quota and
  package download access. For a standalone checkout, run
  `bin/plugin-bootstrap.sh --refresh --prepare` with the same environment.
  For a staged installation, prepare a fresh snapshot.
- Script paths, account choices and submission history may appear in
  `~/.nersc-mcp/state.json`. Keep this file private and preserve it when
  reinstalling. Redact personal information from bug reports.

## What you can say

| prompt | what happens |
|---|---|
| "Submit my train.py as a job" | The skill reads the script first, asks only walltime/nodes when needed, always confirms your account, nudges untested code to a debug timing run, and shows a full pre-submit summary with cost and queue-wait forecast before anything is submitted. |
| "Why did job 55391394 die?" | `job_postmortem` runs first and classifies the failure before guessing from symptoms. |
| "How long will a 4-node GPU job wait right now?" | `queue_wait_stats` queries Iris history for the requested shape and contrasts recent vs. long-window waits. |
| "Give me an interactive GPU node for 2 hours" | After approval and a live preview, `allocate_interactive` returns a persistent job ID to reuse with `srun --jobid`. |
| "Where should this checkpoint directory live?" | `check_storage` explains scratch, CFS, common, and HOME placement with quota and parallel-I/O warnings. |

## Guardrails

- Untested or changed scripts get a debug-first nudge; if you decline, the readiness review calls out fatal, likely-waste, and cosmetic findings, and fatal findings require an explicit `submit anyway`.
- Accounts are never auto-applied; the remembered or detected account is always confirmed.
- Job history is remembered per script, so unchanged successful scripts can skip the submit interview.
- CFS job I/O warnings are surfaced: parallel output belongs on `$SCRATCH`, not CFS or `$HOME`, and CFS flock hazards are called out.
- Aged pending jobs are protected; `cancel_job` refuses to throw away queue-age priority unless you force it.

## Tools

Use `constraint="gpu"` for either memory size, `"gpu&hbm40g"` for 40 GB per GPU
or `"gpu&hbm80g"` for 80 GB per GPU. Pass the same value to `allocate_interactive`,
`queue_wait_stats` and `submit_job` (inside `spec`). Both sizes share the GPU queue forecast.

| tool | what it encodes |
|---|---|
| `nersc_status` | Personal queue and recent completions by default. Optional compact GPU diagnostics after scheduling trouble. |
| `submit_job` | Validated SLURM submission with required account/time/constraint/QOS, GPU requests, env exports, dry-run, and storage/history warnings. |
| `job_status` | `squeue` + `sacct` state, reason, start estimate, elapsed time, and plain-English explanation. |
| `job_postmortem` | Failure classification: OOM, time limit, node fail, cancelled, quota, script error, or unknown, with fix hints. |
| `cancel_job` | Confirm-gated `scancel` with an aged-pending-job guard. |
| `queue_advise` | QOS, optional whole-task walltime sizing, node-hour cost and policy warnings. |
| `allocate_interactive` | One `salloc --no-shell` with the native pending timeout and a reusable `SLURM_JOB_ID=<JID> srun --jobid=<JID>` pattern. |
| `check_storage` | Quotas and placement advice for `$SCRATCH`, CFS, `/global/common`, and `$HOME`, including CFS/flock warnings. |
| `queue_wait_stats` | Iris queue-wait history for a requested constraint, QOS, hours, and node count. |
| `get_job_context` | Accounts, remembered defaults/profile, per-script history, current hash flags, and CUDA module versions. |
| `save_job_profile` | Persists a confirmed per-script submit profile and optional default account in `~/.nersc-mcp/state.json`. |

## Interactive routing

Reuse an owned allocation through analysis and retries. For example, use
`srun --jobid=<JID> -N 1 -n 1 -G 1` for single-GPU scoring inside a four-node job.
Release immediately when the overall goal is complete or the user asks to release.
When the user is deciding what to analyze next or needs to approve a step, hold
any interactive CPU or GPU allocation for up to 15 minutes within its walltime.
Announce the job ID and deadline, resume on direction, or release the still-idle
job at the deadline. The agent manages this wait. The MCP server has no background
timer, so a disconnected agent can leave the allocation running until walltime.

For new work, `queue_advise(nodes=4, gpus=16, time_minutes=85, task="workflow")`
adds 25% to the estimated total and rounds up to two hours (8 node-hours).
`iterative` with zero minutes recommends four hours for uncertain work.
`standalone` allows 15 or 30 minutes for light one-node tasks. `distributed_test`
prefers debug when feasible, otherwise multi-node interactive. Omit `task` to
keep explicit walltime and QOS selection via `interactive`.

Pass the approved shape to `submit_job(spec=..., dry_run=true)` with interactive
QOS. The server uses [Slurm's test-only estimate](https://slurm.schedmd.com/srun.html#OPT_test-only).
If the start is beyond the [six-minute window](https://docs.nersc.gov/jobs/interactive/),
`wait` tells the agent to defer allocation and refresh the preview at
`estimated_start` (UTC). Otherwise `allocate_now` advises one request.
`try_once` warns that the estimate is unavailable. Verify the shape before
proceeding. No request is queued by the preview. Check accounting after a timeout.

## GPU queue diagnostics

Use `nersc_status(diagnostics=true)` only after a GPU scheduling failure or a
live interactive GPU estimate over six minutes, when the cause is still unclear.
Ordinary status, batch waits and Iris forecasts never trigger a refresh.

The first diagnostic call collects partition counts, dedicated interactive
demand by node count, pending reasons and reservation windows. The private
`~/.nersc-mcp/gpu-diagnostics-v1.json` cache is shared across sessions. Each
hour permits at most one filtered queue read, one node summary and one
reservation read. Failures count. There is no automatic refresh or bypass.
The response omits individual jobs, accounts, node lists and raw output.

Interactive GPU previews read the local calendar for active and upcoming windows
within four hours, even after the hourly counts expire. They show the largest
active and upcoming GPU reservations and unscoped maintenance separately.
For maintenance with no partition specified, the summary uses a 1,000-node
cutoff to exclude small standing reservations that may cover unrelated nodes.
Use the observation time to judge freshness. Overlapping partitions and
reservations cannot be added together or used to guarantee a start.

## Development

Read [AGENTS.md](AGENTS.md) and [DESIGN.md](DESIGN.md) before changing a
tool. The [schema fixture](tests/fixtures/tool_schemas.json) covers the public
API. From a clean checkout on a development machine or allocated compute
node, use an isolated Python environment for the mocked unit suite.
Never run pytest on a Perlmutter login node.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest -q
```

For plugin changes, check the manifest with `claude plugin validate .` and
verify discovery with `codex plugin list --marketplace nersc-local` and
`codex mcp list` in the relevant clients. On Perlmutter, run the installed
smoke check above or use a checkout with the development environment.

```bash
.venv/bin/python tests/integration/mcp_smoke.py .venv/bin/nersc-mcp
```

The smoke check exercises all 11 tool registrations, storage, job status,
queue advice and a dry run. It requires access to Perlmutter services.
Actual job submission requires separate approval.
