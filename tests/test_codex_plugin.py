import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CODEX_MANIFEST = ROOT / ".codex-plugin" / "plugin.json"
CLAUDE_MANIFEST = ROOT / ".claude-plugin" / "plugin.json"
MCP_CONFIG = ROOT / ".mcp.json"
SHARED_HOOKS = ROOT / "hooks" / "hooks.json"
SERVER = ROOT / "src" / "nersc_mcp" / "server.py"


def _registered_tools():
    text = SERVER.read_text(encoding="utf-8")
    return set(re.findall(r"@app\.tool\(\)\s*\ndef\s+([a-z_]+)\(", text))


def test_codex_manifest_has_required_components_and_matching_version():
    codex = json.loads(CODEX_MANIFEST.read_text(encoding="utf-8"))
    claude = json.loads(CLAUDE_MANIFEST.read_text(encoding="utf-8"))
    assert codex["name"] == claude["name"] == "nersc"
    from nersc_mcp import __version__
    from importlib.metadata import version

    assert codex["version"] == claude["version"] == __version__ == version("nersc-mcp")
    assert codex["skills"] == "./skills/"
    assert codex["mcpServers"] == "./.mcp.json"
    assert "hooks" not in codex  # default hooks/hooks.json discovery


def test_github_marketplaces_install_the_plugin_from_the_repository_root():
    codex = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text())
    claude = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    assert codex["name"] == "nersc"
    assert claude["name"] == "nersc-claude-plugin"
    codex_entry, = codex["plugins"]
    claude_entry, = claude["plugins"]
    assert codex_entry["name"] == claude_entry["name"] == "nersc"
    assert codex_entry["source"] == {"source": "local", "path": "./"}
    assert claude_entry["source"] == "./"
    assert claude_entry["version"] == json.loads(CLAUDE_MANIFEST.read_text())["version"]


def test_shared_mcp_is_single_server_and_portable_across_clients():
    config = json.loads(MCP_CONFIG.read_text(encoding="utf-8"))
    assert set(config) == {"mcpServers"}
    config = config["mcpServers"]
    assert set(config) == {"nersc"}
    assert config["nersc"]["command"] == "sh"
    assert config["nersc"]["startup_timeout_sec"] >= 120
    assert config["nersc"]["tool_timeout_sec"] == 480
    command = config["nersc"]["args"]
    assert command[0] == "-c"
    assert "PLUGIN_ROOT" in command[1]
    assert "CLAUDE_PLUGIN_ROOT" in command[1]
    assert config["nersc"]["cwd"] == "."
    assert "git rev-parse" not in command[1]
    assert "$PWD" not in command[1]
    assert set(config["nersc"]["env_vars"]) == {
        "NERSC_MCP_PYTHON", "NERSC_MCP_DATA"
    }


def test_claude_has_no_second_inline_mcp_registration():
    claude = json.loads(CLAUDE_MANIFEST.read_text(encoding="utf-8"))
    assert "mcpServers" not in claude
    assert MCP_CONFIG.exists()


def test_shared_hook_uses_only_client_roots():
    hooks = json.loads(SHARED_HOOKS.read_text(encoding="utf-8"))
    command = hooks["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    assert "$PLUGIN_ROOT" in command
    assert "$CLAUDE_PLUGIN_ROOT" in command
    assert "git rev-parse" not in command
    assert "$PWD" not in command


def test_closed_tool_surface_is_exactly_eleven():
    assert _registered_tools() == {
        "nersc_status", "submit_job", "job_status", "job_postmortem",
        "cancel_job", "queue_advise", "queue_wait_stats",
        "allocate_interactive", "check_storage", "get_job_context",
        "save_job_profile",
    }


def test_codex_docs_and_agents_cover_install_and_safety_contracts():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert (ROOT / "CLAUDE.md").read_text(encoding="utf-8").strip() == "@AGENTS.md"
    for marker in [
        "codex plugin marketplace add", "codex plugin add",
        "codex plugin remove", "codex mcp add", "hook trust",
        "PLUGIN_ROOT", "PLUGIN_DATA", "user data",
    ]:
        assert marker in readme
    for marker in ["I1–I8", "du`, `df`, `find", "slurm.run", "11-tool"]:
        assert marker in agents
