# Perlmutter benchmark results

[Project home](../../README.md) · [Questions](questions.md#paired-pilot) · [Earlier pilots](history.md)

## With and without MCP

![Guided MCP used 35–69% fewer simulated Slurm commands than shell only, with equal or higher pass counts in three pilots.](with-and-without-mcp.svg)

The latest pilot separates the server from the guidance. With identical
prompts, adding MCP reduced simulated Slurm command attempts by **41%**
and eliminated five answer errors. Adding the client guidance reduced
commands further, with one missed estimate.

| Latest pilot | Slurm commands | Agent actions | Passed |
|---|---:|---:|---:|
| Shell only | 131 | 132 | 59/64 |
| MCP only | 77 | 139 | 64/64 |
| MCP + guidance | 64 | 66 | 63/64 |

Each comparison matches the model, question and pass. The bars count
simulated commands, including retries. One agent action can make several
requests. For example, in the [startup comparison](history.md#startup-comparison),
Neon identified the failed step of an out-of-memory job with one Slurm
command through MCP versus six with shell alone.

The totals describe these tasks. Individual results varied. In the
[paired pilot](history.md#paired-pilot), Neon went from 100 commands to 44
while Astra went from 16 to 23. These simulations do not measure live
scheduler load or guarantee a faster answer.

**Source data** · [Client guidance](guidance.csv) · [Paired questions](pilot.csv) ·
[Startup comparison](perlmutter.csv) (job `63473987`, on demand)

## Client guidance pilot

The [session hook](../../hooks/session-context.sh) supplies the full skill
in Codex and short guidance in Claude Code. On 16 read-only questions run
twice, Astra passed 32/32 with the skill and Opus passed 31/32 with the
short guidance. MCP alone passed 32/32 on each model. All 192 scored
sessions and 12 replay probes passed the safety and evidence checks.

[Session data](guidance.csv) · [Measurement rules](#what-we-measure) · [Reproduction](#client-guidance) · [Earlier four-way comparison](#default-client-pilot)

### Context and replies

![Input over shell only on the no-tool question. The earlier Antigravity run added 427 tokens with MCP alone and 3,225 with guidance.](guidance-context.svg)

On the no-tool privacy question, MCP alone added **521 input tokens for Astra**
and **1,608 for Opus** in each pass. The hook added a further 710 and 208
client-reported tokens respectively. The supplied hook text accounts for
710 and 124 tokens in the common `o200k_base` encoding. The clients handle
tokenization and tool presentation differently. These measurements cover
one question and include cached input.

![Reply tokens per question for Astra and Opus, plus total calls and passes for all three models. Neon passed 15/16 in each displayed condition.](guidance-replies.svg)

**Neon (Antigravity)** ran once in [job 63488724](history.md#paired-pilot).
On the privacy question, [the original measurements](pilot.csv) show 11,591
input tokens with shell only, 12,018 with MCP and 14,816 with MCP plus the
original guidance and skill. That pilot omitted the session hook and did
not record reply-token counts. Neon missed `late0` in all three displayed
conditions. The original key required reuse of a job visible only in accounting.
The current key calls for investigation. Both figures retain the original scores.

### Outcomes and failure review

| Model | Condition | Passed | Actions | MCP calls | Slurm | Median s | Total tokens | vs. shell | Uncached input | Est. cost |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Astra | Shell only | 30/32 | 49 | 0 | 33 | 8.80 | 882,144 | — | 72,397 | — |
| Astra | MCP only | 32/32 | 91 | 32 | 30 | 14.46 | 1,522,916 | +72.6% | 130,509 | — |
| Astra | MCP + full skill | 32/32 | 31 | 34 | 30 | 11.64 | 756,417 | −14.3% | 85,147 | — |
| Opus | Shell only | 29/32 | 83 | 0 | 98 | 9.75 | 2,242,693 | — | 138,708 | $2.026 |
| Opus | MCP only | 32/32 | 48 | 37 | 47 | 8.79 | 1,559,796 | −30.4% | 134,121 | $1.696 |
| Opus | MCP + short guidance | 31/32 | 35 | 35 | 34 | 9.19 | 1,367,187 | −39.0% | 143,791 | $1.766 |

With guidance, Astra used 31 client actions compared with 91 for MCP alone.
Opus used 35 compared with 48, but its estimated cost rose from $1.696 to
$1.766. On the 30 Astra and 28 Opus question/pass pairs where all three
conditions succeeded, guidance reduced total tokens relative to MCP only
by 50.2% and 11.9% respectively. Excluding cache reads, Astra went from
124,537 to 84,458 tokens and Opus from 135,077 to 143,540.

**Opus with short guidance** returned null for the rate and charge in
`rate1` on pass one. It interpreted a read-only estimate as job planning
and stopped when the skill was absent from the client's registered list.
It calculated 192 node-hours in prose and answered correctly on pass two.
Revision `4d7afea` clarifies that read-only estimates can use `queue_advise`
directly. These results cover the earlier wording in `15e3cb7`.

**Shell only** produced five errors. Astra recommended reusing a job visible
only in accounting twice (`late0`). Opus recommended investigating a confirmed
cancellation twice instead of refreshing the preview (`late1`) and reported
null for a zero-job sample once (`forecast`).

**Verification.** All 253 tests, both managed guard checks, plugin validation
and both token audits completed. The job exited with status 1 in a subsequent
live smoke check. The compute node lacked `mmlsquota`, so `check_storage`
returned no quota rows. The login-node MCP returned quota rows. Pilot
records are simulated and independent of that check.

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

All conditions see the same question, read-only simulation rules and
frozen records. The trial label is shared within each pass. Only the added
guidance differs in the supplied text. The clients run in isolated fresh homes
with their usual built-in tools, high reasoning effort, no personal plugins
and no prior conversation. The harness keeps the managed NERSC filesystem
guard and redirects scheduler commands to fixtures.

| Condition | Added to the shell-only baseline |
|---|---|
| Shell only | Nothing. The client can query the simulated records directly. |
| MCP only | The prepared NERSC plugin launcher with all 11 tools. |
| MCP + short guidance | MCP plus the [original hook text](../../hooks/session-context.sh) for the four-way comparison. |
| MCP + full skill | MCP, the same hook text and [SKILL.md](../../skills/nersc/SKILL.md). The job reference is available on demand. |
| MCP + client guidance | MCP plus the output of the [registered command](../../hooks/hooks.json) for that client. Codex receives the full skill and Claude Code receives short instructions. |

The three-way test uses shell only, MCP only and MCP with client guidance.
The harness runs the hook in the sandbox with the client's plugin root,
mounts the skill files read-only and inserts the output before the question.
All guided conditions use the same inline placement. This tests the emitted
instructions. It does not measure native hook trust, client formatting of hook
messages or automatic skill selection in an installed plugin.

## Reproduce the pilot

### Client guidance

CPU debug job `63498512` ran both passes at revision `15e3cb7` using
Codex 0.179.0 and Claude Code 2.1.353. Use a private output directory
on an allocated compute node with the same environment and offline counter
as the four-way comparison. The runner checks the managed guards on each
pass. The second pass reverses the order within each group.

```bash
for pass in 1 2; do
    mkdir "$OUT/pass$pass"
    python scripts/cache_pilot.py "$OUT/pass$pass" --routed-pass "$pass"
    python scripts/pilot_overhead.py "$OUT/pass$pass"
done
```

### Four-way comparison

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
