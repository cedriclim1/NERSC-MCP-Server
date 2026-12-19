import json
import os
import re
import shutil
import subprocess
from importlib.metadata import version
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
AGY_MANIFEST = ROOT / ".antigravity-plugin" / "plugin.json"
CODEX_MANIFEST = ROOT / ".codex-plugin" / "plugin.json"
CLAUDE_MANIFEST = ROOT / ".claude-plugin" / "plugin.json"
AGY_MCP_CONFIG = ROOT / "mcp_config.json"
AGY_HOOKS = ROOT / "hooks.json"
HOOK_SCRIPT = ROOT / "hooks" / "session-context.sh"


def _write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def _healthy_data(path: Path, marker: str = "AGY_BOOTSTRAP_OK") -> Path:
    bindir = path / "venv" / "bin"
    bindir.mkdir(parents=True)
    _write_executable(bindir / "python3", "#!/bin/sh\nexit 0\n")
    _write_executable(bindir / "pip", "#!/bin/sh\nexit 0\n")
    _write_executable(bindir / "nersc-mcp", f"#!/bin/sh\necho {marker}\n")
    (path / "build-stamp").write_text(
        f"root={ROOT}\npython=/bin/true\n", encoding="utf-8"
    )
    return path


def test_antigravity_manifest_matches_schema_and_version():
    from nersc_mcp import __version__

    agy = json.loads(AGY_MANIFEST.read_text(encoding="utf-8"))
    codex = json.loads(CODEX_MANIFEST.read_text(encoding="utf-8"))
    claude = json.loads(CLAUDE_MANIFEST.read_text(encoding="utf-8"))

    assert agy["$schema"] == "https://antigravity.google/schemas/v1/plugin.json"
    assert agy["name"] == codex["name"] == claude["name"] == "nersc"
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", agy["name"])
    assert agy["version"] == codex["version"] == claude["version"] == __version__ == version("nersc-mcp")
    assert agy["displayName"]
    assert agy["description"]
    assert 1 <= len(agy["suggestedPrompts"]) <= 3
    assert agy["author"]["name"] == "cedriclim1"
    assert agy["repository"] == "https://github.com/cedriclim1/NERSC-MCP-Server"
    assert "skills" not in agy  # default skills/ directory discovery


def test_antigravity_mcp_config_schema_and_timeout():
    config = json.loads(AGY_MCP_CONFIG.read_text(encoding="utf-8"))
    assert set(config) == {"mcpServers"}
    servers = config["mcpServers"]
    assert set(servers) == {"nersc"}
    server = servers["nersc"]

    assert server["command"] == "bash"
    assert server["args"] == ["${PLUGIN_ROOT}/bin/plugin-bootstrap.sh"]
    assert server["timeoutSeconds"] == 480
    assert "variables" not in server
    env = server.get("env", {})
    assert "PLUGIN_ROOT" not in env
    assert "PLUGIN_DATA" not in env


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is required")
def test_antigravity_mcp_launch_expands_plugin_root_and_uses_plugin_data(tmp_path):
    data = _healthy_data(tmp_path / "plugin-data", "AGY_LAUNCH_OK")
    config = json.loads(AGY_MCP_CONFIG.read_text(encoding="utf-8"))
    server = config["mcpServers"]["nersc"]
    expanded_args = [
        arg.replace("${PLUGIN_ROOT}", str(ROOT)).replace("${PLUGIN_DATA}", str(data))
        for arg in server["args"]
    ]
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "PLUGIN_ROOT": str(ROOT),
        "PLUGIN_DATA": str(data),
        "NERSC_MCP_PYTHON": "/bin/true",
    }
    result = subprocess.run(
        [server["command"], *expanded_args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "AGY_LAUNCH_OK"


def test_antigravity_root_hooks_json_schema():
    hooks = json.loads(AGY_HOOKS.read_text(encoding="utf-8"))
    assert "hooks" not in hooks
    assert len(hooks) == 1
    group = next(iter(hooks.values()))
    session_start = group["SessionStart"]
    assert isinstance(session_start, list) and len(session_start) == 1
    handler = session_start[0]
    assert handler["type"] == "command"
    assert handler["command"].startswith("sh ./hooks/session-context.sh ")
    assert "--antigravity" in handler["command"]
    assert "${PLUGIN_ROOT}" not in handler["command"]
    assert handler["timeout"] <= 30


@pytest.mark.skipif(shutil.which("sh") is None, reason="sh is required")
def test_antigravity_session_start_hook_emits_strict_protojson():
    hooks = json.loads(AGY_HOOKS.read_text(encoding="utf-8"))
    command = next(iter(hooks.values()))["SessionStart"][0]["command"]
    payload = json.dumps({
        "conversationId": "00000000-0000-0000-0000-000000000000",
        "workspacePaths": [str(ROOT)],
        "hookEventName": "SessionStart",
        "cwd": str(ROOT),
    })
    plain = subprocess.run(
        ["sh", str(HOOK_SCRIPT)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert plain.returncode == 0, plain.stderr

    result = subprocess.run(
        ["sh", "-c", command],
        cwd=ROOT,
        input=payload,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode == 0, result.stderr
    parsed = json.loads(result.stdout)
    assert set(parsed) == {"injectSteps"}
    assert len(parsed["injectSteps"]) == 1
    step = parsed["injectSteps"][0]
    assert set(step) == {"systemMessage"}
    assert set(step["systemMessage"]) == {"systemMessage"}
    message = step["systemMessage"]["systemMessage"]
    assert message == plain.stdout.rstrip("\n")
    assert "check_storage" in message
    assert "login node" in message.lower()


def test_antigravity_docs_and_skill_markers():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    skill = (ROOT / "skills" / "nersc" / "SKILL.md").read_text(encoding="utf-8")
    for marker in [
        "agy plugin install https://github.com/cedriclim1/NERSC-MCP-Server",
        "agy plugin uninstall nersc",
        "agy plugin validate .",
        "agy mcp add",
        "timeoutSeconds",
        ".antigravity-plugin/plugin.json",
    ]:
        assert marker in readme
    for marker in ["agy plugin list", "agy mcp list", "call_mcp_tool", "schedule"]:
        assert marker in skill
