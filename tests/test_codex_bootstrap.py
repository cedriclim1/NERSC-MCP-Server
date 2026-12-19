import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = ROOT / "bin" / "plugin-bootstrap.sh"


def _write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def _healthy_data(
    path: Path, marker: str = "BOOTSTRAP_OK", root: Path = ROOT
) -> Path:
    bindir = path / "venv" / "bin"
    bindir.mkdir(parents=True)
    _write_executable(bindir / "python3", "#!/bin/sh\nexit 0\n")
    _write_executable(bindir / "pip", "#!/bin/sh\nexit 0\n")
    _write_executable(bindir / "nersc-mcp", f"#!/bin/sh\necho {marker}\n")
    (path / "build-stamp").write_text(
        f"root={root}\npython=/bin/true\n", encoding="utf-8"
    )
    return path


def _run(data_env: dict, home: Path, *args: str) -> subprocess.CompletedProcess:
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "NERSC_MCP_PYTHON": "/bin/true",
        **data_env,
    }
    return subprocess.run(
        ["bash", str(BOOTSTRAP), *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_codex_root_precedes_claude_root(tmp_path):
    data = _healthy_data(tmp_path / "with spaces" / "data")
    result = _run({
        "PLUGIN_ROOT": str(ROOT),
        "CLAUDE_PLUGIN_ROOT": "/wrong/claude/root",
        "NERSC_MCP_DATA": str(data),
    }, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "BOOTSTRAP_OK" in result.stdout


@pytest.mark.parametrize("root_var", [None, "PLUGIN_ROOT", "CLAUDE_PLUGIN_ROOT"])
def test_shared_mcp_launch_from_installed_plugin(tmp_path, root_var):
    data = _healthy_data(tmp_path / "checkout-data", "CHECKOUT_ROOT_OK")
    config = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))
    server = config["mcpServers"]["nersc"]
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "NERSC_MCP_PYTHON": "/bin/true",
        "NERSC_MCP_DATA": str(data),
    }
    if root_var:
        env[root_var] = str(ROOT)
    result = subprocess.run(
        [server["command"], *server["args"]],
        cwd=tmp_path if root_var else ROOT / server["cwd"],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "CHECKOUT_ROOT_OK"


def test_old_default_python_falls_back_but_explicit_choice_fails(tmp_path):
    data = _healthy_data(tmp_path / "data")
    old = tmp_path / "python3"
    modern = tmp_path / "python3.11"
    _write_executable(old, "#!/bin/sh\nexit 1\n")
    _write_executable(modern, "#!/bin/sh\nexit 0\n")
    (data / "build-stamp").write_text(f"root={ROOT}\npython={modern}\n")
    env = {
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "NERSC_MCP_DATA": str(data),
        "NERSC_MCP_PYTHON": "",
    }
    result = _run(env, tmp_path)
    assert result.stdout.strip() == "BOOTSTRAP_OK", result.stderr
    result = _run({**env, "NERSC_MCP_PYTHON": str(old)}, tmp_path)
    assert result.returncode != 0 and ">=3.10" in result.stderr


def test_data_precedence_explicit_then_codex_then_claude(tmp_path):
    explicit = _healthy_data(tmp_path / "explicit", "SELECTED_EXPLICIT")
    plugin = _healthy_data(tmp_path / "plugin", "SELECTED_CODEX")
    claude = _healthy_data(tmp_path / "claude", "SELECTED_CLAUDE")
    option = _healthy_data(tmp_path / "claude-option", "SELECTED_CLAUDE_OPTION")
    common = {
        "PLUGIN_ROOT": str(ROOT),
        "PLUGIN_DATA": str(plugin),
        "CLAUDE_PLUGIN_DATA": str(claude),
        "CLAUDE_PLUGIN_OPTION_NERSC_DATA_DIR": str(option),
    }
    result = _run({**common, "NERSC_MCP_DATA": str(explicit)}, tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "SELECTED_EXPLICIT"
    result = _run(common, tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "SELECTED_CODEX"
    result = _run({
        "PLUGIN_ROOT": str(ROOT),
        "CLAUDE_PLUGIN_DATA": str(claude),
        "CLAUDE_PLUGIN_OPTION_NERSC_DATA_DIR": str(option),
    }, tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "SELECTED_CLAUDE"
    result = _run({
        "PLUGIN_ROOT": str(ROOT),
        "CLAUDE_PLUGIN_OPTION_NERSC_DATA_DIR": str(option),
    }, tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "SELECTED_CLAUDE_OPTION"


def test_unexpanded_or_relative_data_dirs_are_skipped(tmp_path):
    claude = _healthy_data(tmp_path / "claude", "SELECTED_CLAUDE")
    result = _run({
        "PLUGIN_ROOT": str(ROOT),
        "NERSC_MCP_DATA": "${CLAUDE_PLUGIN_DATA}",
        "PLUGIN_DATA": "relative/dir",
        "CLAUDE_PLUGIN_DATA": str(claude),
    }, tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "SELECTED_CLAUDE"
    assert "ignoring data dir '${CLAUDE_PLUGIN_DATA}'" in result.stderr
    assert not (ROOT / "${CLAUDE_PLUGIN_DATA}").exists()
    assert not (ROOT / "relative").exists()

    default = _healthy_data(tmp_path / ".local" / "share" / "nersc-mcp", "SELECTED_DEFAULT")
    result = _run({
        "PLUGIN_ROOT": str(ROOT),
        "CLAUDE_PLUGIN_DATA": "${CLAUDE_PLUGIN_DATA}",
    }, tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "SELECTED_DEFAULT"
    assert default.exists()


def test_tilde_data_dir_expands_to_home(tmp_path):
    home_data = _healthy_data(tmp_path / "nersc-data", "SELECTED_TILDE")
    result = _run({
        "PLUGIN_ROOT": str(ROOT),
        "CLAUDE_PLUGIN_OPTION_NERSC_DATA_DIR": "~/nersc-data",
    }, tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "SELECTED_TILDE"
    assert home_data.exists()


def test_default_data_and_script_relative_root(tmp_path):
    default = _healthy_data(tmp_path / ".local" / "share" / "nersc-mcp")
    result = _run({}, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "BOOTSTRAP_OK" in result.stdout
    assert default.exists()


def test_failed_bootstrap_preserves_manifests_and_user_state(tmp_path):
    state = tmp_path / ".nersc-mcp" / "state.json"
    state.parent.mkdir()
    state.write_text('{"defaults":{"account":"m5020"}}\n', encoding="utf-8")
    data = _healthy_data(tmp_path / "broken-data", "OLD_INSTALL")
    failing_python = tmp_path / "failing-python"
    _write_executable(
        failing_python,
        "#!/bin/sh\n"
        "if [ \"${1:-}\" = \"-c\" ]; then exit 0; fi\n"
        "echo forced-venv-failure >&2\n"
        "exit 7\n",
    )
    before = {
        path: path.read_bytes()
        for path in [
            ROOT / ".mcp.json",
            ROOT / ".codex-plugin" / "plugin.json",
            ROOT / ".claude-plugin" / "plugin.json",
            state,
        ]
    }
    result = _run({
        "PLUGIN_ROOT": str(ROOT),
        "NERSC_MCP_DATA": str(data),
        "NERSC_MCP_PYTHON": str(failing_python),
    }, tmp_path, "--refresh")
    assert result.returncode != 0
    assert "failed to create virtualenv" in result.stderr
    assert "requested --refresh" in result.stderr
    assert str(failing_python) in result.stderr
    for path, content in before.items():
        assert path.read_bytes() == content
    assert not (data / "venv").exists()
    assert (data / "build-stamp").exists()


def test_prepare_checks_real_server_import_without_launch(tmp_path):
    data = _healthy_data(tmp_path / "runtime")
    _write_executable(data / "venv/bin/python3", """#!/bin/sh
[ "$2" = "from nersc_mcp.server import app" ]
""")
    result = _run({"NERSC_MCP_DATA": str(data)}, tmp_path, "--prepare")
    assert result.returncode == 0, result.stderr
    assert not result.stdout


@pytest.mark.parametrize("broken", [False, True])
def test_standard_launch_reuses_import_and_repairs_only_on_import_failure(tmp_path, broken):
    data = _healthy_data(tmp_path / "runtime")
    venv = data / "venv"
    bindir = venv / "bin"
    (venv / "pyvenv.cfg").touch()
    _write_executable(bindir / "nersc-mcp", f"#!{bindir}/python3\nraise AssertionError\n")
    _write_executable(bindir / "python3", f"""#!/bin/sh
exec "{sys.executable}" -I -c 'import sys
sys.path.insert(0, sys.argv.pop(1))
exec(sys.argv.pop(1))' "$HOME" "$3" "$4"
""")
    package = tmp_path / "nersc_mcp"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "server.py").write_text(
        "raise ImportError('broken')\n" if broken else "def main(): print('served')\n"
    )
    result = _run({"NERSC_MCP_DATA": str(data)}, tmp_path)
    if broken:
        assert result.returncode != 0
        assert "requested --refresh" in result.stderr
    else:
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "served"


@pytest.mark.parametrize("same", [True, False])
def test_serving_interpreter_checks_its_own_version(tmp_path, same):
    data = _healthy_data(tmp_path / "runtime")
    bindir = data / "venv/bin"
    (data / "venv/pyvenv.cfg").touch()
    _write_executable(bindir / "nersc-mcp", f"#!{bindir}/python3\nexit 1\n")
    probe = tmp_path / "python"
    shim = """#!/bin/sh
if test "$2" = "-c"; then
    echo "$3" | grep -F 'sys.version_info < (3, 10)' >/dev/null || exit 1
    echo served
else
    echo probed >> "$HOME/probes"
fi
"""
    _write_executable(bindir / "python3", shim)
    if same:
        probe.symlink_to(bindir / "python3")
    else:
        _write_executable(probe, shim)
    (data / "build-stamp").write_text(f"root={ROOT}\npython={probe}\n")
    result = _run({"NERSC_MCP_DATA": str(data), "NERSC_MCP_PYTHON": str(probe)}, tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "served"
    assert (tmp_path / "probes").exists() != same
