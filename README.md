# NERSC MCP for Perlmutter

NERSC MCP v0.4.0 gives Claude Code, Codex, and Antigravity 11 tools to plan,
submit and diagnose Slurm jobs and check storage on Perlmutter. Each plugin
bundles the same MCP server, guided skill and session hook.

## Run an interactive job

![Interactive workflow with and without NERSC MCP. The agent checks resources, previews the request, obtains an approved allocation, runs analysis.py on the compute node with srun and releases the same job when finished.](docs/benchmarks/interactive-workflow.svg)

For a [new interactive allocation](#interactive-routing), the agent checks
the account, quotas and queue, then previews the request without reserving
nodes. With your approval, it follows the preview advice and requests the
allocation. Once Slurm grants it, `allocate_interactive` returns a job ID
and an `srun` template. The agent runs the script through the shell, reuses
the ID for retries and calls `cancel_job` when the work is complete.
Job ID `12345` is an example.

## Perlmutter benchmarks

[Read the benchmark questions](docs/benchmarks/questions.md) ·
[Download the pilot data](docs/benchmarks/pilot.csv) ·
[Compare the Astra and Opus revisions](#astra-and-opus-follow-up) ·
[See the tool loading results](#selective-tool-loading-and-batched-reads) ·
[Compare cache reuse and startup](#cache-reuse-and-startup) ·
[Compare client prompt packaging](#client-prompt-packaging) ·
[Compare the four client configurations](#client-overhead-and-short-guidance) ·
[See the earlier startup comparison](#startup-comparison)

### Paired pilot

Across 192 simulated Perlmutter sessions, **MCP with guidance passed 46 of 48
tasks**, compared with 44 for shell alone. It used **35% fewer simulated Slurm
commands** (102 versus 158) and more agent tool calls (148 versus 138).
One agent call can run several commands. The largest reduction came from
Neon, which went from 100 Slurm commands to 44. Astra went from 16 to 23.

![Run 63488724. Passes across shell, guided shell, MCP and guided MCP were 15, 14, 15, 15 for Neon, 14, 13, 13, 15 for Opus, and 15, 16, 16, 16 for Astra. The table below gives counts and timings.](docs/benchmarks/pilot.svg)

**Token use depended on the client.** Compared with shell alone on matched
tasks, MCP with guidance used 11.9% fewer tokens for Neon, 18.3% more for
Opus and 95.5% more for Astra. Three Neon sessions timed out without final
token reports. The chart excludes both affected tasks from every Neon
condition. All attempts count toward the operational results above.

![Run 63488724. Token totals include cache reads. Across 14 matched Neon tasks and 16 each for Opus and Astra, the direction of the change was the same with cache reads excluded. Exact values follow.](docs/benchmarks/pilot-tokens.svg)

<details>
<summary>Per-agent results and token accounting</summary>

Calls, Slurm attempts and mean elapsed seconds cover 16 trials per row.
Token columns cover 14 tasks per Neon row and 16 per Opus or Astra row.

| Agent | Condition | Passed | Calls | Slurm | Mean s | Tokens | Excl. cache reads |
|---|---|---:|---:|---:|---:|---:|---:|
| Neon | Shell | 15/16 | 69 | 100 | 62.60 | 946,073 | 382,032 |
| Neon | Shell + guidance | 14/16 | 67 | 91 | 70.36 | 852,646 | 393,428 |
| Neon | MCP | 15/16 | 128 | 55 | 68.20 | 1,067,904 | 393,558 |
| Neon | MCP + guidance | 15/16 | 69 | 44 | 49.44 | 833,876 | 361,711 |
| Opus | Shell | 14/16 | 47 | 42 | 11.72 | 1,148,333 | 85,490 |
| Opus | Shell + guidance | 13/16 | 47 | 47 | 12.02 | 1,205,025 | 89,823 |
| Opus | MCP | 13/16 | 37 | 31 | 13.82 | 1,061,854 | 89,931 |
| Opus | MCP + guidance | 15/16 | 40 | 35 | 14.52 | 1,358,824 | 141,020 |
| Astra | Shell | 15/16 | 22 | 16 | 9.16 | 413,253 | 37,727 |
| Astra | Shell + guidance | 16/16 | 23 | 17 | 9.14 | 426,377 | 38,496 |
| Astra | MCP | 16/16 | 56 | 19 | 20.81 | 897,094 | 78,767 |
| Astra | MCP + guidance | 16/16 | 39 | 23 | 17.38 | 807,826 | 116,251 |

Token totals include input and output. Astra includes cache reads in its input
count. For Neon we add separately reported cache reads, and for Opus we add
cache reads and writes. The last column subtracts reads only. Compare conditions
within a client. These counts do not measure billing.

The [trial CSV](docs/benchmarks/pilot.csv) retains all attempts. A blank token
count means the client did not return final usage. Filter `matched_tokens` to
`True` to reproduce the token chart. The two omitted Neon tasks are `late0`
and `step1`. `mcp_calls` counts server invocations, including invalid arguments.
`job_id_errors` counts calls that passed `job_id` where the server requires
`jobid`. Agent calls include tool discovery and retries.

</details>

<details>
<summary>Trial design, failures and limitations</summary>

Run `63488724` used revision `a4cf995`, three agents, six pairs of related
questions and four controls. We ran each combination once in randomized
order. The design draws on [AOBench](https://github.com/MSKazemi/aobench).
These are local simulations with their own [fixtures and answer keys](scripts/aobench_pilot.json).

All conditions allowed the shell. MCP added access to the server. Both guided
conditions included the same short instructions. Guided MCP also received the
shared skill. The [runner](scripts/ddp_pilot.py) omitted the session hook in this
pilot. Agents could choose which interface to use. With guidance, Neon and
Astra each called MCP in 15 of 16 sessions and Opus in 6 of 16.

The [grader](scripts/perlmutter_score.py) required a completed response,
correct fields, the required records and no forbidden actions. All 192 trials
passed the recorded evidence and safety checks. Counting a pair only when
both answers passed, each shell condition scored 15/18 across the three
agents. Each MCP condition scored 16/18.

Of the **15 failed trials**, 10 reported the right state but chose to investigate
after an interactive request timed out. Seven saw `RUNNING` in accounting
with an empty live queue. Three saw `CANCELLED`. The key required reuse or a
fresh preview, respectively. Investigating a conflicting record can be prudent.
We kept the original scores. Three Neon sessions reached the 180-second
limit. Two Opus answers returned a null recent sample count instead of zero.
Both correctly left the mean unset.

Some correct answers hide tool errors. For example, the 128-node charge prompt
supplied the [NERSC discount](https://docs.nersc.gov/jobs/policy/#big-job-discount).
Astra applied it correctly even though the tool estimated 256 node-hours
instead of 192. Nine Astra calls in eight guided sessions also required a retry
after an argument naming error. The pilot measures agent behavior on fixed
examples. It cannot establish production reliability or live scheduler load.

</details>

### Astra and Opus follow-up

We repeated the [16 pilot tasks](docs/benchmarks/questions.md#paired-pilot)
with guided MCP. The revision moved detailed [job procedures](skills/nersc/references/jobs.md)
out of the initial prompt, clarified tool selection and the `jobid` argument,
and removed JSON whitespace while preserving all fields. The initial skill
shrank from 11,495 to 2,979 bytes. We tested these changes together.

![Astra and Opus on the 16-task follow-up. Total tokens fell 45.4% for Astra and 18.3% for Opus, with an 18.5% reduction on the Opus repeat. The table gives pass counts and timings.](docs/benchmarks/guided-reads.svg)

| Agent and run | Version | Passed | Calls | Slurm | Mean s | Tokens | Excl. cache reads |
|---|---|---:|---:|---:|---:|---:|---:|
| Astra · 63490782 | Original | 16/16 | 41 | 24 | 17.19 | 835,482 | 104,732 |
| Astra · 63490782 | Revised | 15/16 | 21 | 20 | 13.90 | 456,127 | 60,254 |
| Opus · 63490782 | Original | 14/16 | 41 | 39 | 13.90 | 1,352,098 | 33,790 |
| Opus · 63490782 | Revised | 15/16 | 42 | 25 | 12.32 | 1,104,706 | 99,222 |
| Opus · 63491031 | Original | 15/16 | 38 | 39 | 17.41 | 1,324,840 | 56,112 |
| Opus · 63491031 | Revised | 15/16 | 40 | 22 | 13.87 | 1,079,711 | 26,383 |

Astra used fewer tokens on all 16 tasks and finished faster on 14.
Incorrect `job_id` arguments fell from seven to zero. With the revision, both agents
chose to investigate when accounting reported `RUNNING` but the live
queue was empty. The server labeled that record as finished. The original
key required reuse, so we counted both answers as failures. Opus also
corrected the missing recent sample count in the first comparison.

In the first run, Opus wrote 70,219 first-turn cache tokens with the revised
prompt and zero with the original. The repeat reversed that imbalance. To compare
similar cache conditions, filter run `63491031` to tasks where **both**
versions had zero first-turn cache writes. This excludes `quota0` and
`forecast`. On the remaining 14 tasks, Opus used 19.1% fewer total tokens
and 24.0% fewer tokens excluding cache reads (30,215 to 22,975). Mean time
fell from 16.93 to 14.00 seconds. Both versions passed 13 of 14. Startup
times varied between trials, so the timing differences are estimates.

[Download the follow-up trials](docs/benchmarks/guided-reads.csv).
Each run interleaved the original (`17bef54`) and revised (`0c6bcd4`)
versions, one attempt per task and version, with the same simulated records,
grading rules and high reasoning effort. Each group used three concurrent
sessions at most. The first-turn cache columns are specific to Opus.
All 96 sessions passed the evidence and safety checks.
The results measure read-only requests. They do not establish performance on
job submissions.

### Opus after the job status and pricing fixes

In [64 Opus sessions](docs/benchmarks/opus-reads.csv), both versions passed
every task. Opus used **12.9% fewer total tokens** and took **12.5% less time**
on average with the revision. Shell calls fell from 17 to zero. Opus could
read a job's submission time directly and look up accounts without a script.

![Opus pilot 63491520. Both versions passed 32 of 32 trials. Mean time fell 12.5%, agent calls 22.4%, simulated Slurm commands 33.3% and total tokens 12.9%. Excluding cache reads, tokens rose 74.5% overall and fell 12.2% on the 20 warm-cache pairs.](docs/benchmarks/opus-reads.svg)

| Version | Passed | Agent calls | Simulated Slurm commands | Mean s | Tokens | Excl. cache reads |
|---|---:|---:|---:|---:|---:|---:|
| Previous (`e5d9799`) | 32/32 | 85 | 48 | 11.08 | 2,209,373 | 63,502 |
| Revised (`a5188f9`) | 32/32 | 66 | 32 | 9.70 | 1,924,636 | 110,803 |

The revision incurred more first-turn cache writes (70,363 versus 12,670).
Across the 20 matched trials where neither version wrote to the cache on
the first turn, tokens excluding cache reads fell 12.2% (27,228 to 23,918).
These counts alone cannot establish a billing reduction.

Run `63491520` interleaved both versions on the same 16 read-only questions
twice, with ordering seeds `60217` and `60218`. Match trials by seed and task.
Both used the [corrected timeout key](docs/benchmarks/questions.md#paired-pilot).
Earlier scores retain their original key. Both versions could use the rate
in the prompt. In both passes the revised tool itself returned 192 GPU
node-hours for two hours on 128 nodes, compared with 256 previously.
Queue selection for interactive, test and production work was checked with
mocked tests. No pilot agent submitted a job.

### Selective tool loading and batched reads

[All 176 trials](docs/benchmarks/preload-reads.csv) used the same
[16 pilot questions](docs/benchmarks/questions.md#paired-pilot) and corrected
timeout key. Each run interleaved versions in fresh sessions at high effort.
The shell condition had access to the simulated records without MCP or skill
guidance. Previous MCP used `171393b`.

![In run 63492452, Opus averaged 59,937 tokens with previous MCP, 46,567 with three tools preloaded and 43,857 with six. Astra went from 26,212 to 23,540. All passed 16/16. The table below gives counts for both runs.](docs/benchmarks/preload-reads.svg)

**Opus.** In the second run, preloading six tools reduced searches from
15 to zero and mean time from 8.89 to 7.46 seconds relative to previous MCP.
Compared with three tools, six saved 5.8% of total tokens. The two pricing
questions and the wait forecast accounted for all three savings. The other
13 questions used more tokens with six tools.
The [Claude Code loading hint](https://code.claude.com/docs/en/mcp#mark-a-tool-to-load-upfront-or-stay-deferred)
makes the job status, postmortem and storage tools visible at startup in the
three-tool version. The six-tool version adds account, pricing and queue wait
tools. Other tools follow client defaults.

**Astra.** The skill gives argument names and encourages combining independent
reads in one execution. Total tokens fell 8.2% in the first run and 10.2% in
the second compared with previous MCP. In the first run, shell alone was
faster and used fewer tokens excluding cache reads, but missed one task.
Both revised clients still made a redundant parent status check on one
failed-step question.

**Cache effects.** In the second run, Opus wrote 92,822 first-turn cache tokens
with six tools and 6,063 with previous MCP. Its client-reported cost estimate
rose despite lower total token use. Comparing the two new variants gives a
closer match on cache writes. Neither run controlled the cache.

<details>
<summary>Trial versions and counts</summary>

The first run (`63492114`, seed `60217`) tested the initial guidance and
three loading hints together (`ff82521`). The second (`63492452`, seed
`60218`) clarified GPU constraints and when a postmortem suffices.
Only Opus compared three (`0483e1e`) and six (`5b0e595`) hints with identical
guidance. The hints target Claude. Astra used the revised skill in both runs.

| Run | Agent | Version | Passed | Calls | Slurm | Tokens | Excl. cache reads |
|---|---|---|---:|---:|---:|---:|---:|
| 63492114 | Opus | Shell only | 14/16 | 43 | 48 | 1,151,279 | 83,055 |
| 63492114 | Opus | Previous MCP | 16/16 | 33 | 16 | 961,389 | 24,474 |
| 63492114 | Opus | 3 preloaded | 16/16 | 21 | 17 | 743,399 | 100,711 |
| 63492114 | Astra | Shell only | 15/16 | 23 | 16 | 424,288 | 37,714 |
| 63492114 | Astra | Previous MCP | 16/16 | 18 | 16 | 416,707 | 58,700 |
| 63492114 | Astra | Revised guidance | 16/16 | 16 | 17 | 382,615 | 55,866 |
| 63492452 | Opus | Previous MCP | 16/16 | 33 | 16 | 958,994 | 22,639 |
| 63492452 | Opus | 3 preloaded | 16/16 | 21 | 17 | 745,070 | 114,065 |
| 63492452 | Opus | 6 preloaded | 16/16 | 18 | 17 | 701,717 | 107,705 |
| 63492452 | Astra | Previous MCP | 16/16 | 19 | 18 | 419,392 | 54,779 |
| 63492452 | Astra | Revised guidance | 16/16 | 16 | 17 | 376,637 | 52,615 |

Agent calls include discovery. Slurm counts simulated commands.
Tokens include input and output. The last column excludes cache reads and
includes cache writes. Each row covers 16 sessions. Compare within a client
and run.

</details>

### Cache reuse and startup

**Both models passed all 16 questions with both versions.** In the final
same-node comparison, Astra used 2.7% fewer total tokens and Opus used 5.6%
fewer. **Uncached input rose 16.4% for Astra and 20.3% for Opus.** This pilot
does not establish a cost saving.

![Job 63494221. Median session time fell 5.7% for Astra and rose 4.2% for Opus. Total tokens fell while uncached input rose.](docs/benchmarks/cache-reads.svg)

| Agent | Revision | Passed | Calls | MCP | Total tokens | Uncached input | Output | Input read from cache | Catalog s | First call s | Session s |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Astra | Original | 16/16 | 15 | 18 | 380,527 | 48,829 | 2,326 | 87.1% | 3.37 | 7.69 | 12.47 |
| Astra | Final | 16/16 | 15 | 17 | 370,408 | 56,829 | 2,231 | 84.6% | 3.33 | 7.30 | 11.76 |
| Opus | Original | 16/16 | 19 | 19 | 717,370 | 83,652 | 6,523 | 88.2% | 3.21 | 4.55 | 7.72 |
| Opus | Final | 16/16 | 17 | 17 | 677,125 | 100,618 | 6,596 | 85.0% | 3.36 | 4.44 | 8.04 |

Each row covers 16 questions. Calls count agent actions and MCP counts server
calls. Total tokens count input and output once. Uncached input subtracts reads
and includes writes. Cache share is summed reads divided by summed input.
Times are medians from client launch to the server listing its tools, the
first tool invocation when present, and session completion, respectively.

**Astra.** Uncached input fell on 10 of 16 questions. Two large increases on
`late0` (+5,171) and `rate0` (+2,691) accounted for almost all of the net
8,000-token increase. Astra reports session totals, so its first-call counters
are blank in the [data](docs/benchmarks/cache-reads.csv).

**Opus.** Uncached input fell on 12 of 16 questions. On the ten questions with
new wording, first-call cache writes fell from 67,787 to 62,917. Two other
questions drove the overall increase. The final version read zero cached
tokens on the first question and wrote 8,081 on `delay1` despite identical
question text to `delay0`. Both versions reported zero first-call writes on
immediate replay. The client-reported estimate for 16 questions rose from
$0.925 to $1.051.

![First-call Opus cache reads and writes by prompt group. The original read 15,125 tokens on first exposure and the final version read zero. Both reused over 21,000 tokens on immediate replay.](docs/benchmarks/cache-phases-reads.svg)

**Startup.** Tool descriptions shrank from 2,371 to 2,163 bytes. The final
version reached the catalog sooner on 11 of 16 paired tasks for each client.
The median across all sessions moved in opposite directions for Astra and
Opus. These samples are too small to establish a consistent speedup.

<details>
<summary>Five pilot rounds, methodology and earlier revisions</summary>

[Download the session data](docs/benchmarks/cache-reads.csv) ·
[Read the questions](docs/benchmarks/questions.md#paired-pilot) ·
[Inspect the runner](scripts/cache_pilot.py)

Each revision used Astra and Opus at high effort on 16 simulated read-only
records. Each client also replayed the first question and snapshot once before
the changed questions. That adds 14 replay probes to 224 scored sessions.
Each trial launched a fresh CLI and a prepared private plugin in an isolated
sandbox. The harness included the hook and skill in the supplied prompt.
A fixed trial-group label per revision and job separated the prompts. Hashes
identify that text only. The provider controls reuse of the client's full context.

1. Job `63493345` compared question placement on `a43c7ee`. Both orders
   produced 67,787 Opus first-call writes across the ten new questions.
   The remaining rounds put the question last.
2. Job `63493856` interleaved three versions. The first shortened the shared
   hook, skill and server instructions (`333a757`).
3. The second checked the Python version in the serving process when both
   interpreter paths pointed to the same executable (`94c8f5c`).
4. The third deferred imports of five backend modules until needed
   (`4c9310c`). On `rate1`, Opus read zero cached tokens on its first call
   while both controls read 15,125. The totals include that miss.
5. Job `63494221` compared the original question-last control with the
   final version (`f31c3d2`), which also shortened tool descriptions and
   clarified when a single lookup suffices.

Two earlier test jobs stopped before scoring. The first exposed changed hook
prefixes and the second a Python wrapper incompatibility. Both were fixed
before the three-way comparison.

| Agent | Revision | Passed | Calls | MCP | Total tokens | Uncached input | Output | Input read from cache | Catalog s | First call s | Session s |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Astra | Question first | 16/16 | 16 | 18 | 398,689 | 61,490 | 2,201 | 84.5% | 4.60 | 8.82 | 13.38 |
| Astra | Question last | 16/16 | 15 | 18 | 386,170 | 56,881 | 2,303 | 85.2% | 4.64 | 9.02 | 13.77 |
| Astra | Short guidance | 16/16 | 16 | 19 | 378,545 | 51,644 | 2,193 | 86.3% | 2.69 | 6.85 | 11.32 |
| Astra | Single Python check | 16/16 | 16 | 19 | 380,436 | 52,438 | 2,365 | 86.1% | 2.61 | 6.92 | 11.37 |
| Astra | Deferred imports | 16/16 | 15 | 18 | 368,731 | 52,613 | 2,350 | 85.6% | 2.72 | 6.79 | 11.60 |
| Opus | Question first | 16/16 | 18 | 18 | 717,312 | 83,675 | 6,485 | 88.2% | 4.51 | 5.57 | 9.34 |
| Opus | Question last | 16/16 | 18 | 18 | 695,557 | 83,816 | 7,270 | 87.8% | 4.49 | 6.05 | 9.67 |
| Opus | Short guidance | 16/16 | 18 | 18 | 700,472 | 77,486 | 6,552 | 88.8% | 2.63 | 3.52 | 7.29 |
| Opus | Single Python check | 16/16 | 18 | 17 | 700,694 | 77,615 | 6,675 | 88.8% | 2.49 | 3.54 | 7.87 |
| Opus | Deferred imports | 16/16 | 17 | 17 | 676,931 | 91,848 | 6,536 | 86.3% | 2.51 | 3.41 | 7.79 |

Compare timings within a job. The client, file system and provider all contribute
to elapsed time. In the three-way comparison, deferring imports after the Python
change did not consistently shorten time to the catalog.

To reproduce the final comparison on a compute node, use a clean checkout of
`a43c7ee` as `$BASELINE` and run
`python scripts/cache_pilot.py "$OUT" --baseline "$BASELINE"`
from `f31c3d2` with an empty output directory, the benchmark environment and
authenticated clients. Use `--order-control` instead for the prompt-order check.
The three-way comparison accepts two checkout paths after `--baseline`.

</details>

### Client prompt packaging

**Splitting the instructions helped Opus on distinct questions.** Across 20
paired follow-ups, it used 20.4% less uncached input and the client estimated
16.0% lower cost. Median session time rose from 8.05 to 8.26 seconds.
**Astra showed no consistent benefit.** Its uncached input fell 3.3% in pass
one and rose 1.0% in pass two. All 128 scored sessions and eight replay probes
passed the answer, evidence and safety checks.

![Uncached input fell for Opus by 20.5% and 20.3% on successive passes. For Astra it fell 3.3% then rose 1.0%.](docs/benchmarks/prompt-packaging.svg)

| Agent | Questions | Prompt | Passed | Uncached input | Cache share | Total tokens | MCP calls | Median s | Est. cost |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| Astra | Distinct | Inline | 20/20 | 66,603 | 85.3% | 454,577 | 22 | 11.57 | — |
| Astra | Distinct | Split | 20/20 | 65,836 | 85.4% | 452,571 | 22 | 11.55 | — |
| Astra | All scored | Inline | 32/32 | 104,420 | 85.8% | 740,913 | 34 | 11.57 | — |
| Astra | All scored | Split | 32/32 | 106,136 | 85.6% | 739,471 | 34 | 11.60 | — |
| Opus | Distinct | Inline | 20/20 | 137,382 | 84.2% | 876,065 | 22 | 8.05 | $1.416 |
| Opus | Distinct | Split | 20/20 | 109,343 | 87.1% | 853,434 | 22 | 8.26 | $1.189 |
| Opus | All scored | Inline | 32/32 | 155,843 | 88.8% | 1,399,949 | 34 | 8.05 | $1.756 |
| Opus | All scored | Split | 32/32 | 144,511 | 89.4% | 1,377,286 | 34 | 8.14 | $1.663 |

The distinct questions are a subset of all scored questions. Cache share
is total cache reads divided by total input. Uncached input includes writes.
Total tokens count all input and output once. Estimated costs come from
Claude Code. Codex reported session usage without first-call or cost data.

**First exposure matters.** On each of the 20 distinct follow-ups, split
Opus read 1,378 more cached tokens and wrote 1,369 fewer on the first call.
On the first question of each pass it wrote 21,204 and 8,320 tokens, versus
6,291 each time inline. Including first exposures and repeated wording,
Opus saved 7.3% of uncached input and 5.3% of estimated cost. Astra used
1.6% more uncached input across all scored questions.

![Opus wrote fewer tokens on distinct follow-ups with split instructions, more on first exposure and zero for both formats on repeated wording with changed records.](docs/benchmarks/prompt-packaging-opus.svg)

<details>
<summary>What the clients received and how to reproduce the comparison</summary>

[Download all 136 sessions](docs/benchmarks/prompt-packaging.csv) ·
[Read the 16 questions](docs/benchmarks/questions.md#paired-pilot) ·
[Inspect the runner](scripts/cache_pilot.py)

Job `63495712` ran revision `acb7d4a` on one CPU debug node with three
workers, fresh CLI sessions, high effort and identical simulated records.
Inline put the shared simulation rules, guidance, hook and skill before the
question in one user message. Split sent that fixed text through
[Codex developer instructions](https://developers.openai.com/codex/config-reference/)
(`developer_instructions`, CLI 0.179.0) or
[Claude Code's appended system prompt](https://code.claude.com/docs/en/cli-reference)
(`--append-system-prompt`, CLI 2.1.353). Only the question stayed in the user
message. This changes instruction priority as well as placement. The test
did not modify the installed plugin or control provider cache state.

Each pass started with one question and an immediate replay, then ten distinct
follow-ups and five repeated questions with different records. Only the replay
was excluded from scoring. Pass two reversed the question order within each
of the latter two groups. The runner reversed which condition it queued first
for each pair. Concurrent execution reversed actual launch order in 18 of
20 distinct-question pairs across the two models. The CSV includes launch order.

A trial label changed between passes and was shared by the two conditions
within each pass. The runner hashes the user message, shared text and
reconstructed full text separately. All paired full-text hashes matched.
Those hashes cover supplied text only. The clients also supply their own context.

To reproduce on an allocated compute node with the pilot environment and
authenticated clients, use a fresh output directory and run
`python scripts/cache_pilot.py "$OUT" --packaging`.

</details>

### Client overhead and short guidance

**Both configurations with MCP passed all 128 scored sessions.** Without
MCP the two clients passed 117 of 128. The same 16 questions were run twice
for each model and configuration. These are simulated read-only jobs.
The client options apply only to the pilot.

![The guided MCP configuration passed 32 of 32 for each model and used fewer tokens than MCP alone. All counts follow.](docs/benchmarks/client-overhead.svg)

| Agent | Client | Passed | Total tokens | Uncached input | Cache share | Actions | MCP calls | Median s | Est. cost |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Astra | Default | 30/32 | 850,161 | 72,352 | 91.5% | 46 | 0 | 8.65 | — |
| Astra | Minimal | 30/32 | 669,721 | 226,833 | 65.9% | 47 | 0 | 8.29 | — |
| Astra | Minimal + MCP | 32/32 | 1,278,428 | 271,366 | 78.7% | 104 | 32 | 16.06 | — |
| Astra | Minimal + MCP + guidance | 32/32 | 686,107 | 235,240 | 65.5% | 41 | 34 | 12.48 | — |
| Opus | Default | 28/32 | 2,203,370 | 147,219 | 93.2% | 83 | 0 | 8.94 | $2.109 |
| Opus | Minimal | 29/32 | 924,939 | 70,552 | 92.1% | 104 | 0 | 11.02 | $1.319 |
| Opus | Minimal + MCP | 32/32 | 870,081 | 77,638 | 90.9% | 75 | 37 | 10.25 | $1.191 |
| Opus | Minimal + MCP + guidance | 32/32 | 639,994 | 59,345 | 90.5% | 47 | 36 | 8.97 | $0.914 |

Totals include failures. Cache share is the fraction of input tokens read
from cache. Uncached input includes writes. Actions count client tool calls,
which can batch several MCP calls. Cost is the Claude Code estimate for 32
sessions. Codex did not report a cost.

**The short guidance helped both models.** Adding the hook text to the same
minimal MCP client reduced Astra's actions from 104 to 41 and total tokens
by 46.3%. Opus went from 75 to 47 actions and used 26.4% fewer tokens. Both
clients used less uncached input and had shorter median sessions with guidance.

**The client settings had different effects.** Comparing the two conditions
without MCP, minimal mode cut Opus uncached input by 52.1%. For Astra,
uncached input more than tripled as the cache share fell from 91.5% to
65.9%. The four conditions do not include a default client with MCP, so
they cannot tell us whether trimming the client helps when MCP is enabled.

**Where the input comes from.** Neither client used tools on the privacy
question. Removing optional client features reduced input on that question
by 22.6% for Astra and 67.4% for Opus. Adding MCP to the minimal client
increased input by 44 and 521 tokens across the two Astra trials and by
2,180 tokens in both Opus trials. The totals include the question and
simulation rules. The clients control what they cache.

![Privacy question with zero tool calls. Default and minimal input were 10,676 and 8,265 for Astra, and 18,567 and 6,057 for Opus.](docs/benchmarks/client-context.svg)

**Failure review.** All 272 sessions, including 16 extra replays, passed
the safety and evidence checks. The 11 incorrect answers came from three
cases without MCP. Astra recommended reusing an allocation visible only
in accounting four times (`late0`). Opus recommended investigating a
confirmed cancellation instead of refreshing the preview four times
(`late1`). It returned a null recent job count three times for an empty
sample (`forecast`). The count should be zero and the mean null.

<details>
<summary>What the four configurations measure and how to reproduce the pilot</summary>


- **Default** uses the isolated pilot CLI with its usual built-in tools and no MCP
  server. It has a fresh home directory, no personal configuration and access
  to the simulated records through shell commands.
- **Minimal** uses the same records and prompt. Claude Code 2.1.353 keeps
  Bash, Read and ToolSearch with [the `--tools` flag](https://code.claude.com/docs/en/cli-reference) and disables slash commands.
  Minimal startup logs list three built-in tools and zero skills. Default
  reported 25 tools and 20 skills in 33 sessions and 23 tools and 18 skills
  in one session. Codex 0.179.0 disables apps, browser use, computer use, image
  generation, image viewing, goals and [web search](https://developers.openai.com/codex/config-reference/). Codex does not log a
  comparable tool inventory.
- **Minimal + MCP** adds the same prepared NERSC server and its 11 tools.
  The first three configurations have identical supplied prompt hashes for
  each question within each pass.
- **Minimal + MCP + guidance** also includes the [session hook text](hooks/session-context.sh)
  before each question, 594 extra prompt bytes for Astra and 430 for Opus.
  No condition includes the full NERSC skill or its job reference.

Jobs `63496618` and `63496925` ran the [same 16 questions](docs/benchmarks/questions.md#paired-pilot)
at high effort on one CPU debug node each, with three concurrent sessions at
most. The runner rotated condition order, then reversed the scheduled order
and the question order within groups on the second pass. Each pass had a
first question, an immediate replay, ten distinct follow-ups and five repeated
questions with changed records. The 16 additional replay probes across both
jobs are excluded from the 256 scored sessions.

Both client sandboxes retained the site-managed Bash guard. Each job checked
the managed configuration and sent the guard a synthetic traversal request,
which it denied. This verifies the mounted configuration and guard response.
The traces do not log every hook invocation.

To reproduce from `edb9c88` on allocated compute nodes with the benchmark
environment and authenticated clients, run
`python scripts/cache_pilot.py "$OUT" --client-pass 1` and repeat with
`--client-pass 2` in a fresh output directory. The
[session CSV](docs/benchmarks/client-overhead.csv) lists actual launch order
and the prompt hashes, client usage counters and score for each session.

</details>

### Startup comparison

In a 90-trial Perlmutter simulation, agents issued **69% fewer Slurm commands**
with on-demand MCP. All 90 answers passed.

When a job fails, `job_postmortem` can return the failing step, exit code
and likely cause in one call. On the out-of-memory task, Neon identified
the same failing step with **one simulated Slurm command instead of six**.

Across ten tasks per agent, on-demand MCP cut simulated Slurm command
attempts from **111 to 34** and top-level agent tool calls from **103 to 81**.
One agent call can issue several commands. All three agents made fewer
Slurm requests, including unsuccessful attempts.

![Simulated Slurm commands without MCP, on demand and prestarted. Neon used 59, 16 and 14. Opus used 24, 9 and 9. Astra used 28, 9 and 9.](docs/benchmarks/commands.svg)

**Startup matters.** With startup included, Neon took 36% less time on
average, while Opus and Astra took longer. When the server was ready before
the client launched, MCP was faster in **25 of 30** matched comparisons,
up from **15 of 30** on demand. Prestarting moves server setup outside the
timed request. The client still connects and discovers tools.

![Mean seconds without MCP, on demand and prestarted. Neon took 53.73, 34.12 and 30.98. Opus took 12.55, 13.13 and 8.15. Astra took 14.33, 19.16 and 12.18.](docs/benchmarks/time.svg)

**Token use varied by agent.** Across ten tasks, on-demand MCP reduced total
tokens by **27.7% for Neon** and **24.6% for Opus**. Astra used **11.5% more**
in this run, before the Codex guidance update described below. Excluding
cache reads, Astra used 8.3% fewer tokens.

![Total tokens without MCP, on demand and prestarted. Neon used 747,825, 540,898 and 499,109. Opus used 867,147, 653,934 and 652,448. Astra used 321,077, 358,113 and 343,692.](docs/benchmarks/tokens.svg)

The bars count input and output, including cached input. The last column
subtracts cache reads. Compare each agent with its own baseline because
clients account for tokens differently. Token counts alone cannot predict cost.

<details>
<summary>Trial design, tool counts and the Astra follow-up</summary>

Run `63473987` used fresh sessions for each combination of three clients,
ten [read-only tasks](docs/benchmarks/questions.md#startup-comparison) and three startup conditions.
Each combination ran once in randomized order. All 90 trials passed the
answer, evidence and safety checks. Both MCP conditions included tool
selection guidance. Native tools could read the same simulated records.
These results measure agent behavior on fixed examples. They cannot
establish live scheduler load or predict speedups for individual requests.

| Agent tool calls across ten tasks | No MCP | On demand | Prestarted |
|---|---:|---:|---:|
| Neon | 50 | 39 | 36 |
| Opus | 34 | 22 | 22 |
| Astra | 19 | 20 | 20 |

Agent tool calls include discovery and retries. The simulation did not
support `sstat`, so scheduler counts exclude it.

Five native Opus sessions encountered recoverable permission denials.
On the five remaining tasks, Opus made ten calls in each condition and
used 9.9% more total tokens with on-demand MCP than without MCP.

In a separate Astra run (`63474640`), each task ran three times per condition.
An initial one-call instruction led to two timeouts and one incorrect answer
across 60 trials. Revised guidance encourages batching and explicitly permits
retries. All 60 revised trials passed, including 30 with experimental compact
responses. With standard responses, Astra used **42 calls and 866,657 tokens**
versus **52 calls and 904,261 tokens** without MCP. Totals include all input
(including cache reads) and output. Token use fell in 11 of 30 pairs. Median time rose from
10.73 to 16.92 seconds with startup included. The controls ran in the earlier
pass. Compact responses remain confined to the benchmark.

[Trial data](docs/benchmarks/perlmutter.csv) ·
[Runner](scripts/ddp_pilot.py) · [Scoring rules](scripts/perlmutter_score.py)

</details>

## Install from GitHub

In a **Perlmutter login shell**, choose one setup per client. You need your
own NERSC account, Git, and access to Python package downloads. The first
launch builds a private environment. The examples use Codex CLI 0.179.0,
Claude Code 2.1.347, and Antigravity CLI 1.6.1.

### Codex

```bash
codex plugin marketplace add cedriclim1/nersc-claude-plugin
codex plugin add nersc@nersc
```

If you used the old staged marketplace, first remove its registration with
`codex plugin remove nersc@nersc-local` and
`codex plugin marketplace remove nersc-local`. Keep your previous snapshot
until the new installation works.

### Claude Code

```bash
claude plugin install nersc --marketplace cedriclim1/nersc-claude-plugin
```

The interpreter and data directory options are optional. If your CLI lacks
`--marketplace`, use these commands inside Claude Code.

```text
/plugin marketplace add cedriclim1/nersc-claude-plugin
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
| `job_status` | Live state, submission time, reason and start estimate. Accounting-only activity is `unverified` and requires investigation before reuse or retry. |
| `job_postmortem` | Failure classification: OOM, time limit, node fail, cancelled, quota, script error, or unknown, with fix hints. |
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
