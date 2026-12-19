# Using NERSC MCP on Perlmutter

[Quick start](../README.md) · [Standalone setup](#standalone-mcp-server) · [Tools](#tools) · [Queues](#choosing-a-queue) · [Troubleshooting](#runtime-and-troubleshooting)

## Run an interactive job

![Interactive workflow with and without NERSC MCP. The agent checks resources, previews the request, obtains an approved allocation, runs analysis.py on the compute node with srun and releases the same job when finished.](benchmarks/interactive-workflow.svg)

For a [new interactive allocation](#interactive-routing), the agent checks
the account, quotas and queue, then previews the request without reserving
nodes. With your approval, it follows the preview advice and requests the
allocation. Once Slurm grants it, `allocate_interactive` returns a job ID
and an `srun` template. The agent runs the script through the shell, reuses
the ID for retries and calls `cancel_job` when the work is complete.
Job ID `12345` is an example.

## Install from GitHub

In a **Perlmutter login shell**, choose one setup per client. You need your
own NERSC account, Git, and access to Python package downloads. The first
launch builds a private environment. The examples use Codex CLI 0.179.0,
Claude Code 2.1.347, and Antigravity CLI 1.6.1.

### Codex

```bash
codex plugin marketplace add cedriclim1/NERSC-MCP-Server
codex plugin add nersc@nersc
```

If you used the old staged marketplace, first remove its registration with
`codex plugin remove nersc@nersc-local` and
`codex plugin marketplace remove nersc-local`. Keep your previous snapshot
until the new installation works.

### Claude Code

```bash
claude plugin install nersc --marketplace cedriclim1/NERSC-MCP-Server
```

The interpreter and data directory options are optional. If your CLI lacks
`--marketplace`, use these commands inside Claude Code.

```text
/plugin marketplace add cedriclim1/NERSC-MCP-Server
/plugin install nersc@nersc-claude-plugin
```

### Antigravity

```bash
agy plugin install https://github.com/cedriclim1/NERSC-MCP-Server
```

Antigravity discovers the plugin manifest at `.antigravity-plugin/plugin.json`,
the MCP server in `mcp_config.json`, the `SessionStart` hook in `hooks.json`,
and the shared `/nersc` skill under `skills/nersc/`.

### Verify the installation

Start a new session in a project you trust. Ask “Use NERSC to show my queue.”
This reads scheduler state without allocating nodes. To check registration,
run `codex mcp get nersc`, open `/mcp` in Claude Code, or run
`agy plugin list` and `agy mcp list` (or open `/mcp`) in Antigravity. Review
the bundled session hook before granting hook trust. The tools and skill work
without it.

With the hook enabled, Codex receives the full [NERSC skill](../skills/nersc/SKILL.md)
at startup. Claude Code receives short lookup instructions. Both clients must
read the [job procedures](../skills/nersc/references/jobs.md) before job operations.
The hook selects by client, so these defaults apply to every model in that client.
Antigravity keeps its own short session message.

The server runs with your NERSC permissions. Submissions can consume your
allocation. Review the account, resources, paths and script in a dry run
before approving a job. Use absolute paths. The MCP working directory can be
the plugin cache, so specify `#SBATCH --chdir` for scripts that rely on
a particular working directory.

### Update or uninstall

For Codex, refresh the Git source with `codex plugin marketplace upgrade nersc`.
For Claude Code, use `claude plugin marketplace update nersc-claude-plugin`
followed by `claude plugin update nersc@nersc-claude-plugin`. For Antigravity,
reinstall from GitHub with
`agy plugin install https://github.com/cedriclim1/NERSC-MCP-Server`. Start a
fresh session after an update.

To uninstall, run `codex plugin remove nersc@nersc` and
`codex plugin marketplace remove nersc`,
`claude plugin uninstall nersc@nersc-claude-plugin` and
`claude plugin marketplace remove nersc-claude-plugin`, or
`agy plugin uninstall nersc`. These registrations
are separate from user data in `~/.nersc-mcp/`.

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

For Antigravity, register the bootstrap with `agy mcp add` and set
`"timeoutSeconds": 480` on the `nersc` entry in
`~/.gemini/config/mcp_config.json` so `allocate_interactive` can wait out
Slurm's six-minute interactive timeout.

```bash
module load python
agy mcp add -e NERSC_MCP_PYTHON="$(command -v python3)" nersc "$PWD/bin/plugin-bootstrap.sh"
```

## Runtime and troubleshooting

- The bootstrap uses `NERSC_MCP_PYTHON` or the configured Claude interpreter
  when set. Otherwise it tries `python3` and versioned interpreters on `PATH`
  for Python 3.10 or newer with `venv` and `ensurepip`. If detection fails,
  run `module load python` before starting your client. Explicit invalid
  settings produce an error.
- All clients launch the installed bootstrap. The launcher checks
  `PLUGIN_ROOT` and `CLAUDE_PLUGIN_ROOT`. Codex also resolves the working
  directory from the installed package, and Antigravity expands `${PLUGIN_ROOT}`
  in `mcp_config.json`. If tools are missing, check for an older local
  marketplace or a duplicate standalone registration.
- The bootstrap checks `NERSC_MCP_DATA`, `PLUGIN_DATA`, `CLAUDE_PLUGIN_DATA`,
  the configured Claude data directory and then `~/.local/share/nersc-mcp`.
  Use a dedicated private directory. The installer can replace its `venv/`.
- If the first launch times out, check quota, write permissions and package
  download access. For Claude Code, allow more time with `MCP_TIMEOUT=120000 claude`.
  For a standalone checkout, run `bin/plugin-bootstrap.sh --refresh --prepare`
  with the same environment.
- Keep `~/.nersc-mcp/state.json` private. It can contain script paths,
  account choices and submission history. Redact these from bug reports.

## What you can say

| prompt | what happens |
|---|---|
| "Submit my train.py as a job" | The skill reads the script first, asks only walltime/nodes when needed, confirms your account, recommends a debug run for untested code, and shows a full pre-submit summary with cost and queue-wait forecast before anything is submitted. |
| "Why did job 55391394 die?" | `job_postmortem` runs first and classifies the failure before guessing from symptoms. |
| "How long will a 4-node GPU job wait right now?" | `queue_wait_stats` queries Iris history for the requested shape and contrasts recent vs. long-window waits. |
| "Give me an interactive GPU node for 2 hours" | After approval and a live preview, `allocate_interactive` returns a persistent job ID to reuse with `srun --jobid`. |
| "Where should this checkpoint directory live?" | `check_storage` explains scratch, CFS, common, and HOME placement with quota and parallel-I/O warnings. |

## Guardrails

- For untested or changed scripts the agent suggests a debug run. If you decline, it reviews readiness. Fatal findings require an explicit `submit anyway`.
- Confirm the detected or remembered account before submission.
- Job history is remembered per script, so unchanged successful scripts can skip the submit interview.
- Use `$SCRATCH` for parallel output. The server warns about CFS job I/O and locking hazards.
- Aged pending jobs are protected; `cancel_job` refuses to throw away queue-age priority unless you force it.

## Tools

Use `constraint="gpu"` for either memory size, `"gpu&hbm40g"` for 40 GB per GPU
or `"gpu&hbm80g"` for 80 GB per GPU. Pass the same value to `allocate_interactive`,
`queue_wait_stats` and `submit_job` (inside `spec`). Both sizes share the GPU queue forecast.

| tool | what it encodes |
|---|---|
| `nersc_status` | Personal queue and recent completions by default. Optional compact GPU diagnostics after scheduling trouble. |
| `submit_job` | Validated SLURM submission with required account/time/constraint/QOS, GPU requests, env exports, dry-run, and storage/history warnings. |
| `job_status` | Live state, submission time, reason and start estimate. Accounting-only activity is `unverified` and requires investigation before reuse or retry. |
| `job_postmortem` | Classifies memory, timeout, node, cancellation, quota and script failures and suggests a fix when known. |
| `cancel_job` | Confirm-gated `scancel` with an aged-pending-job guard. |
| `queue_advise` | QOS, optional whole-task walltime sizing, node-hour cost and policy warnings. |
| `allocate_interactive` | One `salloc --no-shell` with the native pending timeout and a reusable `SLURM_JOB_ID=<JID> srun --jobid=<JID>` pattern. |
| `check_storage` | Quotas and placement advice for `$SCRATCH`, CFS, `/global/common`, and `$HOME`, including CFS/flock warnings. |
| `queue_wait_stats` | Iris queue-wait history for a requested constraint, QOS, hours, and node count. |
| `get_job_context` | Use `script_path=""` for accounts alone. A script path adds defaults, profile, history, hash checks and CUDA versions. |
| `save_job_profile` | Persists a confirmed per-script submit profile and optional default account in `~/.nersc-mcp/state.json`. |

## Choosing a queue

| Work | `queue_advise` task | Recommendation |
|---|---|---|
| Exploratory prototype or tuning with feedback | `workflow` or `iterative` | Reuse a compatible interactive allocation or preview a new one. |
| Unattended validation | `test` | Add 25% to estimated minutes. Use debug if it fits, otherwise reduce the test or seek regular approval. |
| Production, even a short run | `production` | Use regular and the supplied walltime including margin. |

For a new large workload, validate a representative input in debug or interactive
and use its timing to size production. Obtain separate approval for regular.
[NERSC's discount](https://docs.nersc.gov/jobs/policy/#big-job-discount) reduces
regular charges to 0.75× from 128 GPU nodes or 256 CPU nodes. For example, two
hours on 128 GPU nodes costs an estimated 192 GPU node-hours.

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

Read [AGENTS.md](../AGENTS.md) and [DESIGN.md](../DESIGN.md) before changing a
tool. The [schema fixture](../tests/fixtures/tool_schemas.json) covers the public
API. From a clean checkout on a development machine or allocated compute
node, use an isolated Python environment for the mocked unit suite.
Never run pytest on a Perlmutter login node.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest -q
```

For plugin changes, check the manifests with `claude plugin validate .` and
`agy plugin validate .` (multi-tool warnings on `.mcp.json`, `AGENTS.md`, and
`hooks/hooks.json` are expected in Antigravity), and verify discovery with
`codex plugin list --marketplace nersc`, `codex mcp list`, `agy plugin list`,
and `agy mcp list` in the relevant clients. On Perlmutter, run the read-only
smoke check from the checkout with the development environment.

```bash
.venv/bin/python tests/integration/mcp_smoke.py .venv/bin/nersc-mcp
```

The smoke check exercises all 11 tool registrations, storage, job status,
queue advice and a dry run. It requires access to Perlmutter services.
Actual job submission requires separate approval.
