# Contributing to NERSC MCP

Read [DESIGN.md](DESIGN.md) sections 2 and 7 before editing. Keep the work
within the requested scope. The 11-tool API is closed. Get explicit approval
before adding, removing, renaming or changing the semantics of a tool.

## Safety and implementation

- Preserve invariants I1–I8. Never run compute, pytest, filesystem scans
  (`du`, `df`, `find`), background processes or pollers on a login node.
- Keep NERSC policy and system facts in `src/nersc_mcp/knowledge.py`. Cite
  official documentation or a dated, reproducible observation. If behavior
  conflicts with a parser or the design, report the evidence before changing it.
- Keep tool registration in `server.py`, tool logic in `tools/`, and response
  helpers in `util.py`. Route subprocesses through `slurm.run()` with a timeout.
  Return `{ok, data, warnings, hints}` and structured errors without tracebacks.
- Preserve unrelated changes. Use small imperative commits. Push only with
  explicit authorization. Never force-push.

## Verification

Follow the [development checks](README.md#development). Mock `slurm.run` in
unit tests. Add coverage for changed behavior. Keep installed-client checks
read-only with submission dry runs. Real smoke jobs need separate authorization,
debug or interactive QOS, at most one node and five minutes, and the exact job
ID in scope. Report which checks passed and which could not run.

## Distribution

Claude Code and Codex share the root `.mcp.json` and `hooks/hooks.json`;
Antigravity uses `.antigravity-plugin/plugin.json`, root `mcp_config.json`,
and root `hooks.json`. All three clients share `skills/`,
`hooks/session-context.sh`, and `bin/plugin-bootstrap.sh`. Keep a single server
registration per client format, preserve all client root fallbacks, and ensure
`bin/plugin-bootstrap.sh` installs only into a private virtual environment.
