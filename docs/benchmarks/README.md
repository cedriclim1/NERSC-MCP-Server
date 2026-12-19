# Perlmutter benchmark results

[Project home](../../README.md) · [Questions](questions.md#paired-pilot) · [Earlier pilots](history.md)

## What we measure

The primary comparison keeps the client's standard tools enabled. We check
**correctness, supporting evidence and safety** first. Then we measure the
context the server adds, the size of tool replies and the work needed for a
correct answer. Whole-session tokens are a secondary measure. Experiments
with trimmed clients are reported [separately](history.md#client-overhead-and-short-guidance).

| Measure | How to read it |
|---|---|
| Startup overhead | For the privacy question (`foreign`), subtract shell-only input from MCP-only input within the same pass and model. Neither condition needs a tool call. This includes client handling of the server catalog and instructions. |
| Reply size | Count each returned text block once with `o200k_base`. Reconcile calls and UTF-8 bytes with the server log. These estimates use one reference encoding across clients. Clients may defer tools, reformat replies, filter output or include it again on later turns. |
| Agent actions | Client tool invocations. One action can issue multiple MCP calls. Simulated Slurm commands are counted separately. |
| Net savings | Subtract session input plus output from the paired shell-only total. Positive values indicate fewer tokens. We also report savings excluding cache reads. |
| Uncached input | All input minus cache reads. Include writes. Codex includes reads in its input field. Claude Code reports reads and writes separately. |

Startup overhead and reply sizes are different views of the same sessions.
Adding them to the client totals would double count some input. The client
controls cache reuse. A fresh session can already have a cached prefix.

## Conditions

All four conditions see the same question, read-only simulation rules and
frozen records. The trial label is shared within each pass. Only the added
guidance differs in the supplied text. The clients run in isolated fresh homes
with their usual built-in tools, high reasoning effort, no personal plugins
and no prior conversation. The harness keeps the managed NERSC filesystem
guard and redirects scheduler commands to fixtures.

| Condition | Added to the shell-only baseline |
|---|---|
| Shell only | Nothing. The client can query the simulated records directly. |
| MCP only | The prepared NERSC plugin launcher with all 11 tools. |
| MCP + short guidance | MCP plus the client-specific [session hook text](../../hooks/session-context.sh). |
| MCP + full skill | MCP, the same hook text and [SKILL.md](../../skills/nersc/SKILL.md). The job reference is available on demand. |

Both guided conditions supply instructions inline to keep placement fixed.
The harness inserts the text explicitly. It does not measure how often a
real client would choose to load the skill.

## Reproduce the pilot

Use the [16-question configuration](../../scripts/aobench_pilot.json), the
[isolated runner](../../scripts/cache_pilot.py) and an authenticated benchmark
environment on an allocated Perlmutter compute node. Run one pass per job
with a fresh private output directory. Three workers interleave the four
conditions. Pass two reverses the scheduled condition and question order
within each group. Each pass starts with one question and its immediate
replay, followed by ten distinct questions and five repeated questions with
different records. The extra replays are excluded from the main comparison.

```bash
python scripts/cache_pilot.py "$OUT" --default-pass 1
# Use --default-pass 2 with a separate output directory for the second job.
python scripts/pilot_overhead.py "$OUT"
```

The [offline counter](../../scripts/pilot_overhead.py) requires
`tiktoken==0.12.0` in the analysis environment only. It runs after the
sessions and writes `payloads.csv`. The published data exclude raw prompts,
responses and private logs. Prompt hashes identify the supplied text only.
