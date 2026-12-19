#!/bin/sh
set -eu

if [ "$#" -ne 1 ]; then
    echo "usage: $0 TARGET_DIRECTORY" >&2
    exit 2
fi

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
TARGET=$1

if [ -e "$TARGET/runtime" ] || [ -e "$TARGET/plugins/nersc" ] || [ -e "$TARGET/.agents/plugins/marketplace.json" ]; then
    echo "refusing to replace an existing staged marketplace under $TARGET" >&2
    echo "choose a new empty target; staged marketplaces are immutable snapshots" >&2
    exit 1
fi

if ! git -C "$ROOT" diff --quiet; then
    echo "refusing to stage with unstaged tracked changes; stage or revert them first" >&2
    exit 1
fi
if [ -n "$(git -C "$ROOT" ls-files --others --exclude-standard)" ]; then
    echo "refusing to stage with untracked files; add or remove them first" >&2
    exit 1
fi

PY=$(command -v "${NERSC_MCP_PYTHON:-python3}") || { echo "Python not found" >&2; exit 1; }
case "$PY" in
    /*) ;;
    *) PY="$PWD/$PY" ;;
esac
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "Load Python >=3.10 before staging (module load python)")'
command -v jq >/dev/null || { echo "jq is required to stage Codex" >&2; exit 1; }

umask 077
TREE=$(git -C "$ROOT" write-tree)
mkdir -p "$TARGET/plugins/nersc" "$TARGET/.agents/plugins"
git -C "$ROOT" archive "$TREE" | tar -x -C "$TARGET/plugins/nersc"
cp "$ROOT/packaging/codex-marketplace.json" "$TARGET/.agents/plugins/marketplace.json"

# Codex MCP processes can start in unrelated repositories without hook variables.
TARGET=$(CDPATH= cd -- "$TARGET" && pwd -P)
PLUGIN="$TARGET/plugins/nersc"
DATA="$TARGET/runtime"
jq --arg command "$PLUGIN/bin/plugin-bootstrap.sh" --arg python "$PY" --arg data "$DATA" '
  .mcpServers.nersc |= (.command = $command | del(.args, .env_vars, .cwd)
    | .env = {NERSC_MCP_PYTHON: $python, NERSC_MCP_DATA: $data})
' "$ROOT/.mcp.json" > "$PLUGIN/.mcp.json"
NERSC_MCP_PYTHON="$PY" NERSC_MCP_DATA="$DATA" PLUGIN_ROOT="$PLUGIN" \
    "$PLUGIN/bin/plugin-bootstrap.sh" --prepare

echo "staged NERSC marketplace at $TARGET from Git tree $TREE"
echo "next: codex plugin marketplace add $TARGET"
