import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
HOOKS_JSON = ROOT / "hooks" / "hooks.json"
HOOK_SCRIPT = ROOT / "hooks" / "session-context.sh"


def test_session_start_hook_json_registers_context_command():
    data = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))

    session_entries = data["hooks"]["SessionStart"]
    assert isinstance(session_entries, list)
    assert session_entries

    commands = [
        hook["command"]
        for entry in session_entries
        for hook in entry.get("hooks", [])
        if hook.get("type") == "command"
    ]
    assert commands
    assert len(commands) == 1
    command = commands[0]
    assert "$PLUGIN_ROOT" in command
    assert "$CLAUDE_PLUGIN_ROOT" in command
    assert "git rev-parse" not in command
    assert "$PWD" not in command
    assert "session-context.sh" in command


def test_session_context_script_is_static_and_fast():
    assert HOOK_SCRIPT.exists()
    text = HOOK_SCRIPT.read_text(encoding="utf-8")
    assert text.splitlines()[0] == "#!/bin/sh"

    tokens = set(re.findall(r"[A-Za-z_]+", text.lower()))
    assert not {"curl", "ssh", "python"} & tokens


def test_discovery_hint_is_the_same_in_the_hook_and_pilot():
    hint = subprocess.check_output(["sh", HOOK_SCRIPT, "--discovery"], text=True)
    full = subprocess.check_output(["sh", HOOK_SCRIPT], text=True)
    assert full.startswith(hint)
    assert "job_status(jobid)" in hint and "job_postmortem(jobid)" in hint
    assert "ToolSearch" in hint and "get_job_context(script_path)" in hint


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not available")
def test_session_context_script_is_tracked_executable():
    result = subprocess.run(
        ["git", "ls-tree", "HEAD", "--", "hooks/session-context.sh"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("100755"), result.stdout


@pytest.mark.skipif(shutil.which("sh") is None, reason="sh is not available")
@pytest.mark.parametrize("root_var", ["PLUGIN_ROOT", "CLAUDE_PLUGIN_ROOT", "both", None])
def test_session_context_script_routes_by_client(root_var, tmp_path):
    data = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    command = data["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    env = os.environ.copy()
    env.pop("PLUGIN_ROOT", None)
    env.pop("CLAUDE_PLUGIN_ROOT", None)
    if root_var == "both":
        env.update(PLUGIN_ROOT=str(tmp_path), CLAUDE_PLUGIN_ROOT=str(ROOT))
    elif root_var:
        env[root_var] = str(ROOT)
    result = subprocess.run(
        ["sh", "-c", command],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )
    if not root_var:
        assert result.returncode != 0 and not result.stdout
        return
    assert result.returncode == 0, result.stderr
    assert "srun --jobid" in result.stdout and "dry-run" in result.stdout
    assert ("ALL_TOOLS" in result.stdout) == (root_var == "PLUGIN_ROOT")
    if root_var == "PLUGIN_ROOT":
        hint = subprocess.check_output(["sh", HOOK_SCRIPT, "--codex-discovery"], text=True)
        assert result.stdout.startswith(hint)
        assert "same exec" in hint and "authorized reads and retries" in hint
        assert "jobid as a string" in hint
        skill_dir = ROOT / "skills/nersc"
        skill = (skill_dir / "SKILL.md").read_text()
        assert result.stdout.endswith(skill) and result.stdout.count(skill) == 1
        assert str(skill_dir) in result.stdout
    else:
        assert len(result.stdout.encode()) <= 700
        assert "# NERSC on Perlmutter" not in result.stdout
        assert "visible tools directly" in result.stdout
        assert 'queue_advise(task="production") with total GPUs' in result.stdout
        assert "Stop if unavailable" in result.stdout
        assert "No raw scheduler fallback" in result.stdout
    assert "references/jobs.md" in result.stdout
    assert "check_storage" in result.stdout
    assert "login node" in result.stdout.lower()
