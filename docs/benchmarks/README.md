# Perlmutter benchmark results

[Project home](../../README.md) · [Questions](questions.md#paired-pilot) · [Earlier pilots](history.md)

## Default-client pilot

**MCP added 521 input tokens for Astra and 1,608 for Opus** on the same
no-tool question in both passes. Short guidance and the full skill each
passed all 64 scored sessions across both models. We ran 256 scored sessions
and 16 replay probes on the [16 pilot questions](questions.md#paired-pilot).
All 272 passed the safety and evidence checks.

[Download session data](default-clients.csv) · [Measurement rules](#what-we-measure) · [Reproduce the pilot](#reproduce-the-pilot)

### Startup overhead

![Both passes measured 521 additional input tokens for Astra and 1,608 for Opus with MCP alone.](default-context.svg)

| Model | Pass | Shell | MCP only | Increment | MCP + short guidance | MCP + full skill |
|---|---:|---:|---:|---:|---:|---:|
| Astra | 1 | 10,676 | 11,197 | +521 | 10,862 | 11,888 |
| Astra | 2 | 10,676 | 11,197 | +521 | 10,862 | 11,888 |
| Opus | 1 | 18,567 | 20,175 | +1,608 | 20,341 | 21,248 |
| Opus | 2 | 18,567 | 20,175 | +1,608 | 19,258 | 21,248 |

These client-reported input counts include the question and simulation rules.
The supplied text matched exactly between shell and MCP only. The differences
include the client's own setup. For example, on this question Opus registered
25 built-in tools without MCP and 28 with MCP alone. In the short-guidance
condition its built-in counts changed from 28 tools and 20 skills in pass one
to 26 tools and 18 skills in pass two. Codex did not expose an equivalent
inventory. Two observations on one prompt cannot predict every session.

The **raw server payload** provides a separate reference. Using
`o200k_base`, the compact JSON catalog of 11 tools measured 1,754 tokens and
the server instructions measured 187. On the privacy question the short
hook added 142 reference tokens for Astra and 105 for Opus to the supplied
text. The full skill added another 549 for both clients. Clients can choose
which schemas to include and how to format them.

### Server replies

![Mean reply text per task ranged from 179 to 205 reference tokens across the six MCP conditions.](default-replies.svg)

| Model | Condition | MCP calls | Reply bytes | Reply tokens | Per call | Per task |
|---|---|---:|---:|---:|---:|---:|
| Astra | MCP only | 34 | 20,678 | 6,146 | 180.8 | 192.1 |
| Astra | MCP + short guidance | 35 | 19,082 | 5,740 | 164.0 | 179.4 |
| Astra | MCP + full skill | 34 | 19,670 | 5,878 | 172.9 | 183.7 |
| Opus | MCP only | 37 | 22,137 | 6,564 | 177.4 | 205.1 |
| Opus | MCP + short guidance | 36 | 21,739 | 6,440 | 178.9 | 201.3 |
| Opus | MCP + full skill | 34 | 20,930 | 6,186 | 181.9 | 193.3 |

Reply tokens use the same reference encoding for both models. The per-task
mean includes all 32 scored sessions per row, even when no call was needed.
The per-call mean divides by the number of MCP calls. Raw response text is
excluded from the published data.

### Whole-session results

| Model | Condition | Passed | Actions | MCP calls | Slurm | Median s | Total tokens | vs. shell | Uncached input | Est. cost |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Astra | Shell only | 30/32 | 44 | 0 | 32 | 8.19 | 827,525 | — | 71,768 | — |
| Astra | MCP only | 32/32 | 101 | 34 | 30 | 16.43 | 1,614,349 | +95.1% | 133,923 | — |
| Astra | MCP + short guidance | 32/32 | 41 | 35 | 37 | 13.40 | 885,380 | +7.0% | 127,549 | — |
| Astra | MCP + full skill | 32/32 | 30 | 34 | 30 | 12.63 | 744,181 | −10.1% | 99,990 | — |
| Opus | Shell only | 29/32 | 97 | 0 | 93 | 10.38 | 2,382,916 | — | 146,806 | $2.166 |
| Opus | MCP only | 31/32 | 59 | 37 | 57 | 10.80 | 1,815,870 | −23.8% | 137,410 | $1.810 |
| Opus | MCP + short guidance | 32/32 | 38 | 36 | 38 | 9.48 | 1,377,647 | −42.2% | 147,627 | $1.738 |
| Opus | MCP + full skill | 32/32 | 34 | 34 | 30 | 8.82 | 1,345,027 | −43.6% | 172,305 | $1.858 |

All scored attempts count, including failures. The percentage is the change
in total input and output tokens from shell only for that model. Negative
values mean fewer tokens. Slurm counts simulated commands. Cost is the
Claude Code estimate for each set of 32 sessions. Codex did not report cost.

**Astra.** The full skill reduced client actions from 101 with MCP alone to
30 for the same 34 server calls. Compared with shell only, it saved 83,344
total tokens. Uncached input rose 39.3% and median time increased from
8.19 to 12.63 seconds.

**Opus.** The full skill had the lowest median time and saved 1,037,889
total tokens relative to shell only. Uncached input rose 17.4%. Short
guidance had the lowest client cost estimate and matched full-skill accuracy.

**Matched successes.** Keeping only question and pass pairs where all four
conditions succeeded leaves 30 pairs for Astra and 29 for Opus. Full-skill
totals fell from 740,020 to 696,831 tokens for Astra and from 2,127,922
to 1,215,211 for Opus. With cache reads excluded, totals rose from 70,389
to 97,707 and from 161,674 to 176,397 respectively.

**Failure review.** Astra twice recommended reusing an allocation visible
only in accounting (`late0`, shell only). The correct action was to investigate.
Opus recommended further investigation after a confirmed cancellation
instead of refreshing the preview (`late1`, twice with shell only and once
with MCP only). On one shell-only forecast it gave a null job count for an
empty sample. The count should be zero and the mean null.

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

CPU debug jobs `63497423` and `63497819` used Codex 0.179.0 and Claude Code
2.1.353 at high effort. Revisions `ae20552` and `128c1a1` differ only in
documentation. Each job ran the same tests and checked that both clients
could access the site configuration and that the filesystem guard denied
a synthetic traversal request. The test did not execute a scan.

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
sessions and writes `payloads.csv`. The [published data](default-clients.csv) exclude raw prompts,
responses and private logs. Prompt hashes identify the supplied text only.
