# NERSC MCP for Perlmutter

Use Claude Code, Codex or Antigravity to check quotas, diagnose Slurm jobs,
estimate queue waits and preview submissions. Each plugin bundles the same
[11 tools](docs/guide.md#tools), NERSC skill and session hook.

![Compared with shell alone, guided MCP reduced simulated Slurm commands from 111 to 34, 158 to 102 and 131 to 64. Both setups passed 30/30 in the first pilot. Pass counts rose from 44 to 46 and 59 to 63 in the next two.](docs/benchmarks/with-and-without-mcp.svg)

In the [latest pilot](docs/benchmarks/README.md#with-and-without-mcp),
**MCP alone** passed **64/64** tasks with **77** simulated Slurm commands.
Shell alone passed **59/64** with **131** commands.

## Install

Run the command for your client in a Perlmutter login shell. The first
launch builds a private Python environment.

**Codex**

```bash
codex plugin marketplace add cedriclim1/NERSC-MCP-Server
codex plugin add nersc@nersc
```

**Claude Code**

```bash
claude plugin install nersc --marketplace cedriclim1/NERSC-MCP-Server
```

**Antigravity**

```bash
agy plugin install https://github.com/cedriclim1/NERSC-MCP-Server
```

Start a new session and ask **“Use NERSC to show my queue.”** This checks
the connection without requesting resources. Review the session hook before
granting hook trust. The tools and skill work without it.

[Verify or update](docs/guide.md#verify-the-installation) ·
[Standalone server](docs/guide.md#standalone-mcp-server) ·
[Troubleshooting](docs/guide.md#runtime-and-troubleshooting)

## Run a job

Ask for a [queue recommendation](docs/guide.md#choosing-a-queue) and a dry
run. Check the account, resources, script and cost before approving. Jobs
run with your NERSC permissions and can consume your allocation.

| Your goal | Suggested workflow |
|---|---|
| Try a change and adjust it | Reuse an owned [interactive allocation](docs/guide.md#interactive-routing) and release it when done. |
| Validate a script unattended | Run a short debug job. |
| Run a production workload | Use the measured runtime to preview a regular job and approve it separately. |

## Perlmutter benchmarks

Codex loads the full NERSC skill at session start. Claude Code loads short
lookup guidance. Both require the [job procedures](skills/nersc/references/jobs.md)
before job operations. These defaults apply when the session hook is enabled.

![On the privacy question, MCP alone added 521 tokens for Astra, 1,608 for Opus and 427 for Neon. With guidance the increases were 1,231, 1,816 and 3,225 respectively. Neon used the earlier skill.](docs/benchmarks/guidance-context.svg)

![With guidance, Astra passed 32/32, Opus 31/32 and Neon 15/16. The earlier Neon run recorded calls and passes without reply-token counts.](docs/benchmarks/guidance-replies.svg)

Astra and Opus ran twice. We clarified the short guidance after Opus missed
one charge estimate. Neon (Antigravity) ran once in an [earlier pilot](docs/benchmarks/history.md#paired-pilot)
with different guidance and scoring.

[Results and failure review](docs/benchmarks/README.md) ·
[Questions](docs/benchmarks/questions.md#paired-pilot) ·
[Earlier pilots](docs/benchmarks/history.md)

## Development

Read [AGENTS.md](AGENTS.md), [DESIGN.md](DESIGN.md) and the
[development checks](docs/guide.md#development). Run tests in a private
environment on a development machine or compute node.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest -q
```

<details>
<summary>Plugin registration and removal</summary>

- Codex uses `PLUGIN_ROOT` and `PLUGIN_DATA`. Remove it with
  `codex plugin remove nersc@nersc`. Registration is separate from user data
  in `~/.nersc-mcp/`.
- Claude Code uses the [shared launcher](bin/plugin-bootstrap.sh).
  See [update or uninstall](docs/guide.md#update-or-uninstall).
- Antigravity reads `.antigravity-plugin/plugin.json`. Validate a checkout
  with `agy plugin validate .` and uninstall with `agy plugin uninstall nersc`.
- For a standalone checkout, use the [registration commands](docs/guide.md#standalone-mcp-server)
  for `codex mcp add`, `claude mcp add` or `agy mcp add`. Set Antigravity’s
  `timeoutSeconds` to 480. Keep one registration per client.

</details>
