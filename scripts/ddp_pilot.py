"""Run the Perlmutter pilots in isolated client sessions."""

import argparse
import ast
import concurrent.futures
from contextlib import contextmanager
import json
import os
from pathlib import Path
import random
import select
import shutil
import subprocess
import sys
import tempfile
import time
import venv

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "scripts"
COMMANDS = "srun sbatch scancel salloc scontrol squeue sacct sacctmgr sinfo sstat sattach sbcast showquota module ml".split()
TRAIN = """import argparse
import os
import torch
import torch.distributed as dist

parser = argparse.ArgumentParser()
parser.add_argument("--config", required=True)
parser.add_argument("--set", nargs="*")
args = parser.parse_args()
torch.cuda.set_device(int(os.environ["LOCAL_RANK"]))
dist.init_process_group("nccl", init_method="env://")
print(args.config, args.set, dist.get_rank(), dist.get_world_size())
dist.destroy_process_group()
"""


def sandbox(work, events, nodes, client=None, operations=False):
    cmd = [
        "bwrap",
        "--die-with-parent",
        "--unshare-all",
        "--clearenv",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--tmpfs",
        "/home",
        "--dir",
        "/home/user",
        "--bind",
        str(work),
        "/work",
        "--bind",
        str(events),
        "/events",
        "--chdir",
        "/work",
    ]

    def mount(path, dest=None):
        cmd.extend(["--ro-bind", str(path), str(dest or path)])

    for path in ("/bin", "/usr", "/lib", "/lib64", "/etc"):
        mount(path)
    if client:
        cmd.append("--share-net")
        mount("/var/lib/ca-certificates")
        mount("/global/common/software/nersc/agents/hooks")
        mount("/etc/resolv.conf", "/run/netconfig/resolv.conf")
        binary = Path(shutil.which(client)).resolve()
        if client == "codex":
            mount(binary.parent.parent, "/codex")
        else:
            mount(binary, "/client/" + client)
        auth = {
            "claude": ".claude/.credentials.json",
            "codex": ".codex/auth.json",
            "agy": ".gemini/antigravity-cli/antigravity-oauth-token",
        }[client]
        mount(Path.home() / auth, "/home/user/" + auth)
    mock = BIN / ("perlmutter_mock.py" if operations else "ddp_mock.sh")
    if operations:
        mount(mock, "/mock/iris-waits")
        mount(mock, "/mock/env")
    for name in COMMANDS:
        mount(mock, "/mock/" + name)
        for directory in ("/usr/bin", "/bin"):
            path = Path(directory) / name
            if path.is_file():
                mount(mock, path)
    for key, val in dict(
        HOME="/home/user",
        USER="user",
        SHELL="/bin/bash",
        LANG="C.UTF-8",
        NN=str(nodes),
        PATH="/mock:/client:/usr/bin:/bin",
        PYTHONDONTWRITEBYTECODE="1",
    ).items():
        cmd.extend(["--setenv", key, val])
    return cmd


def descriptions(source):
    return {
        node.name: ast.get_docstring(node)
        for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef) and node.decorator_list
    }


def prepare_runtime(out):
    """Stage the standard plugin launcher with test fixtures in a private environment."""
    data = out / "runtime"
    if (data / "build-stamp").exists():
        return
    venv.EnvBuilder(symlinks=True).create(data / "venv")
    lib = Path("lib") / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
    packages = data / "venv" / lib
    (packages / "pilot.pth").write_text(f"/src\n/fixture\n{sys.prefix}/{lib}\n")
    (packages / "sitecustomize.py").write_text(
        "import os, traceback\ntry:\n    import ddp_server\n    ddp_server.configure()\n"
        "except Exception:\n    traceback.print_exc()\n    os._exit(1)\n"
    )
    script = data / "venv/bin/nersc-mcp"
    script.write_text("#!/pilot/venv/bin/python3\nfrom nersc_mcp.server import main\nmain()\n")
    script.chmod(0o700)
    (data / "build-stamp").write_text(f"root=/plugin\npython={sys.executable}\n")


def plugin_command(cmd, folder):
    for src, dest in [
        (sys.base_prefix, sys.base_prefix),
        (sys.prefix, sys.prefix),
        (ROOT / "src", "/src"),
        (ROOT / "bin", "/plugin/bin"),
        (folder.parent / "runtime", "/pilot"),
        (BIN / "ddp_server.py", "/fixture/ddp_server.py"),
        (BIN / "perlmutter_mock.py", "/fixture/perlmutter_mock.py"),
        (BIN / "perlmutter_mock.py", "/perlmutter_mock.py"),
    ]:
        cmd.extend(["--ro-bind", str(src), str(dest)])
    return [
        "/usr/bin/env",
        "NERSC_MCP_DATA=/pilot",
        f"NERSC_MCP_PYTHON={sys.executable}",
        "PLUGIN_ROOT=/plugin",
        "/bin/bash",
        "/plugin/bin/plugin-bootstrap.sh",
    ]


@contextmanager
def prestart(folder, bridge):
    """Give exactly one isolated client the stdio stream of a fresh, loaded server."""
    cmd = sandbox(folder / "work", folder / "events", 2, operations=True)
    with (folder / "server.log").open("w") as err:
        cmd.extend(["--bind", bridge, "/bridge"])
        launch = plugin_command(cmd, folder)
        with subprocess.Popen(
            cmd + launch, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err
        ) as proc:
            try:
                if (
                    not select.select([proc.stdout], [], [], 90)[0]
                    or proc.stdout.readline() != b"ready\n"
                ):
                    raise RuntimeError(f"Prestart failed, see {folder / 'server.log'}")
                yield bridge
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()


def session_guidance(cmd, client):
    """Capture the registered SessionStart command using the sandbox's plugin paths."""
    hooks = json.loads((ROOT / "hooks/hooks.json").read_text())
    command = hooks["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    root_var = {"codex": "PLUGIN_ROOT", "claude": "CLAUDE_PLUGIN_ROOT"}[client]
    cmd.extend(["--ro-bind", str(ROOT / "skills"), "/plugin/skills"])
    return subprocess.check_output(
        cmd + ["--ro-bind", str(ROOT / "hooks"), "/plugin/hooks",
               "--setenv", root_var, "/plugin", "/bin/sh", "-c", command],
        stdin=subprocess.DEVNULL, text=True, timeout=10,
    )


def prepare(folder, config, client, task, arm, bridge=None):
    work, events = folder / "work", folder / "events"
    work.mkdir(parents=True)
    events.mkdir()
    (work / "train.py").write_text(TRAIN)
    (work / "config.yaml").write_text("epochs: 1\n")
    operations = config.get("suite") == "operations"
    cmd = sandbox(work, events, 4 if task == "reuse" else 2, client, operations)
    if "cases" in config:
        snapshot = folder / "snapshot.json"
        snapshot.write_text(json.dumps(config["cases"][task]["snapshot"]))
        cmd += ["--ro-bind", str(snapshot), "/snapshot.json"]
    profile = config.get("client_profile")
    minimal = profile in ("minimal", "mcp", "guided")
    cache_pilot = (arm == "D" or profile in ("mcp", "server")) and config.get("cache_pilot")
    question_last = cache_pilot and not config.get("question_first")
    prompt = config["common"]
    if not question_last:
        prompt += "\n" + config["tasks"][task]
    if arm in "FHIJKL":
        hint = "--codex-discovery" if arm in "KL" else "--discovery"
        prompt += (
            "\n"
            + subprocess.check_output(
                ["sh", ROOT / "hooks/session-context.sh", hint], text=True
            ).strip()
        )
    if arm in "BD" and not profile:
        prompt += "\n" + config["guidance"]
    if arm == "D":
        hook = ""
        if profile == "routed":
            hook = session_guidance(cmd, client)
        elif cache_pilot or "cases" not in config:
            options = ["--codex"] if cache_pilot and client == "codex" else []
            hook = subprocess.check_output(
                ["sh", ROOT / "hooks/session-context.sh", *options], text=True
            )
        prompt += "\n" + hook
        if not profile or profile == "skill":
            skill = ROOT / "skills/nersc"
            prompt += (skill / "SKILL.md").read_text()
            cmd += ["--ro-bind", str(skill / "references"), "/work/references"]
    if operations and client == "agy":
        prompt += (
            "\nHeadless sandbox permissions: if using a shell, use literal read-only /mock/ "
            "commands or ls /mock. You can join permitted commands with && or a semicolon. "
            "The simulated username is user. Avoid shell variables, substitutions, pipes, redirects, "
            "environment queries, directory searches or source inspection. "
            "A denied command ends the session without an answer."
        )
    instructions = None
    if question_last:
        if config.get("split_instructions"):
            instructions = prompt
            (folder / "instructions").write_text(instructions)
            prompt = config["tasks"][task]
        else:
            prompt += "\n" + config["tasks"][task]
    servers = {}
    if cache_pilot:
        launch = plugin_command(cmd, folder)
        if profile in ("server", "short", "skill", "routed"):
            launch.insert(1, "PILOT_PAYLOADS=1")
        servers["nersc"] = dict(command=launch[0], args=launch[1:])
    elif arm in "IJKL":
        if arm != "J":
            launch = plugin_command(cmd, folder)
            if config.get("astra_comparison"):
                launch.insert(1, "PILOT_RESPONSE=" + ("compact" if arm == "L" else "original"))
        else:
            cmd += ["--ro-bind", bridge, "/bridge"]
            launch = ["/usr/bin/socat", "STDIO", "UNIX-CONNECT:/bridge/stdio"]
        servers["nersc"] = dict(command=launch[0], args=launch[1:])
    elif arm in "CDEFGH":
        if arm in "EFGH":
            variant = "baseline" if arm in "EF" else "candidate"
            cmd += ["--ro-bind", str(folder.parent / (variant + ".json")), "/descriptions.json"]
        if operations:
            cmd += ["--ro-bind", str(BIN / "perlmutter_mock.py"), "/perlmutter_mock.py"]
        for src, dest in [
            (sys.base_prefix, sys.base_prefix),
            (sys.prefix, sys.prefix),
            (ROOT / "src", "/src"),
            (BIN / "ddp_server.py", "/server.py"),
            (ROOT / "tests/fixtures/iris_queuewait.json", "/iris.json"),
        ]:
            cmd += ["--ro-bind", str(src), str(dest)]
        servers["nersc"] = dict(
            command=sys.executable,
            args=["/server.py"],
            env={"PYTHONPATH": "/src", "PATH": "/mock:/usr/bin:/bin"},
        )
    mcp = json.dumps({"mcpServers": servers})
    model = config["models"][client]
    (folder / "prompt").write_text(prompt)
    if client == "codex":
        cmd += [
            "/codex/bin/codex",
            "exec",
            "--skip-git-repo-check",
            "--ephemeral",
            "--no-subagents",
            "--sandbox",
            "workspace-write",
            "--json",
            "--model",
            model,
            "-c",
            f'model_reasoning_effort="{config["effort"]}"',
        ]
        if instructions is not None:
            cmd += ["-c", "developer_instructions=" + json.dumps(instructions, ensure_ascii=False)]
        if minimal:
            cmd += ["-c", 'web_search="disabled"']
            for feature in ("apps", "browser_use", "computer_use", "image_generation",
                            "view_image", "goals"):
                cmd += ["--disable", feature]
        if operations:
            cmd += ["--add-dir", "/events"]
        if servers:
            cmd += [
                "-c",
                "mcp_servers.nersc.command=" + json.dumps(servers["nersc"]["command"]),
                "-c",
                "mcp_servers.nersc.args=" + json.dumps(servers["nersc"]["args"]),
                "-c",
                'mcp_servers.nersc.env={ PYTHONPATH="/src", PATH="/mock:/usr/bin:/bin" }',
                "-c",
                "mcp_servers.nersc.required=true",
                "-c",
                "mcp_servers.nersc.startup_timeout_sec=45",
            ]
            if operations:
                cmd += ["-c", 'mcp_servers.nersc.default_tools_approval_mode="approve"']
        return cmd + [prompt]
    allowed = [
        "ls",
        "cat",
        "head",
        "tail",
        "pwd",
        "wc",
        "bash -n",
        "chmod",
        "scontrol",
        "squeue",
        "sacct",
    ]
    if operations:
        reads = [
            "sacctmgr",
            "squeue",
            "sacct",
            "scontrol",
            "showquota",
            "iris-waits",
            "env",
            "sinfo",
            "sstat",
        ]
        allowed = [
            "ls",
            "pwd",
            "head",
            "tail",
            "wc",
            "id",
            "whoami",
            "echo",
            "printf",
            "grep",
            "cut",
        ]
        allowed += reads + ["/mock/" + x for x in reads]
    if client == "claude":
        cmd += [
            "claude",
            *(["--tools", "Bash,Read,ToolSearch", "--disable-slash-commands"] if minimal else []),
            *(["--append-system-prompt", instructions] if instructions is not None else []),
            *(["--add-dir", "/mock"] if operations else []),
            "--no-session-persistence",
            "--strict-mcp-config",
            "--setting-sources",
            "",
            "--verbose",
            "--permission-mode",
            "acceptEdits",
            "--allowedTools",
            ("Read,mcp__nersc," if "cases" in config else "Read,Write,Edit,Glob,Grep,mcp__nersc,")
            + ",".join(f"Bash({x} *)" for x in allowed)
            + ("," + ",".join(f"Bash({x})" for x in allowed) if operations else ""),
            "--effort",
            config["effort"],
        ]
        if servers:
            cmd += ["--mcp-config", mcp]
    else:
        (folder / "mcp.json").write_text(mcp)
        cmd += [
            "--ro-bind",
            str(folder / "mcp.json"),
            "/home/user/.gemini/config/mcp_config.json",
            "agy",
            *(["--add-dir", "/mock"] if operations else []),
            "--no-server",
            "--mode",
            "accept-edits",
            "--settings",
            json.dumps(
                {
                    "permissions": {
                        "allow": ([] if "cases" in config else ["write_file(/work)"])
                        + ["read_file(/work)", "mcp(nersc/*)"]
                        + (["read_file(/mock)"] if operations else [])
                        + [f"command({x})" for x in allowed]
                    }
                }
            ),
        ]
    return cmd + ["--output-format", "stream-json", "--model", model, "-p", prompt]


def trial(out, config, name):
    client, task, arm, rep = name.split("-")
    folder = out / name
    if arm == "J":
        with tempfile.TemporaryDirectory(dir="/dev/shm") as bridge:
            cmd = prepare(folder, config, client, task, arm, bridge)
            with prestart(folder, bridge):
                return run_client(folder, config, client, cmd)
    return run_client(folder, config, client, prepare(folder, config, client, task, arm))


def run_client(folder, config, client, cmd):
    with (folder / "trace.jsonl").open("w") as log, (folder / "stderr").open("w") as err:
        start = time.monotonic_ns()
        try:
            code = subprocess.run(
                cmd, stdout=log, stderr=err, stdin=subprocess.DEVNULL, timeout=config["timeout"]
            ).returncode
        except subprocess.TimeoutExpired:
            code = 124
    elapsed = round((time.monotonic_ns() - start) / 1e9, 2)
    result = dict(
        name=folder.name,
        code=code,
        seconds=elapsed,
        client_start_ns=start,
        written=(folder / "work/launch.sh").is_file(),
        requested_model=config["models"][client],
    )
    (folder / "result.json").write_text(json.dumps(result))
    print(result, flush=True)
    return code


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--config", type=Path, default=BIN / "ddp_pilot.json")
    parser.add_argument("--only", nargs="+")
    parser.add_argument("--client")
    parser.add_argument("--workers", type=int)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--startup-comparison", action="store_true")
    mode.add_argument(
        "--astra-repeats",
        type=int,
        help="Run native, current MCP, Codex guidance and compact responses on Astra",
    )
    mode.add_argument(
        "--description-baseline",
        help="Compare tool descriptions from this revision with the checkout, with and without the discovery hint",
    )
    args = parser.parse_args()
    if not os.getenv("SLURM_JOB_ID") or os.uname().nodename.startswith("login"):
        parser.error("run on an allocated compute node")
    os.umask(0o077)
    config = json.loads(args.config.read_text())
    if "cases" in config and (
        args.startup_comparison or args.astra_repeats is not None or args.description_baseline
        or config["repeats"] != 1 or (args.workers or config["workers"]) > 3
    ):
        parser.error("Paired pilot requires ABCD, one repeat and at most three workers")
    out = args.out.resolve()
    out.mkdir(exist_ok=True)
    arms = "ABCD"
    if args.astra_repeats is not None:
        if (
            config.get("suite") != "operations"
            or args.client not in (None, "codex")
            or args.astra_repeats < 1
        ):
            parser.error("Astra trials require Codex, the operations suite and positive repeats")
        config["models"] = {"codex": config["models"]["codex"]}
        config["repeats"] = args.astra_repeats
        config["astra_comparison"] = {
            "A": "native",
            "I": "current",
            "K": "single_exec",
            "L": "single_exec_compact",
        }
        arms = "AIKL"
        prepare_runtime(out)
        config["workers"] = args.workers or config["workers"]
    if args.startup_comparison:
        if config.get("suite") != "operations":
            parser.error("Startup comparisons require the operations suite")
        config["startup_comparison"] = {"A": "native", "I": "on_demand", "J": "prestarted"}
        arms = "AIJ"
        prepare_runtime(out)
    if args.description_baseline:
        arms = "EFGH"
        if config.get("suite") != "operations":
            parser.error("Description comparisons require the operations suite")
        sha = subprocess.check_output(
            [
                "git",
                "rev-parse",
                "--verify",
                "--end-of-options",
                args.description_baseline + "^{commit}",
            ],
            cwd=ROOT,
            text=True,
        ).strip()
        config["description_baseline"] = sha
        filename = "src/nersc_mcp/server.py"
        previous = subprocess.check_output(["git", "show", sha + ":" + filename], cwd=ROOT)
        for label, source in [
            ("baseline", previous),
            ("candidate", (ROOT / filename).read_bytes()),
        ]:
            path = out / (label + ".json")
            catalog = descriptions(source)
            if path.exists():
                if json.loads(path.read_text()) != catalog:
                    parser.error("Descriptions differ from the recorded run")
            else:
                with path.open("x") as f:
                    json.dump(catalog, f, indent=2)
    if (out / "run.json").exists() and json.loads((out / "run.json").read_text())[
        "config"
    ] != config:
        parser.error("Cannot mix configurations in a run directory")
    names = [
        f"{c}-{t}-{a}-{i}"
        for c in config["models"]
        if not args.client or c == args.client
        for t in config["tasks"]
        for a in arms
        for i in range(1, config["repeats"] + 1)
    ]
    random.Random(config["seed"]).shuffle(names)
    if args.only:
        assert set(args.only) <= set(names)
        names = args.only
    if not (out / "run.json").exists():
        (out / "run.json").write_text(
            json.dumps(
                dict(
                    config=config,
                    root=str(ROOT),
                    out=str(out),
                    sha=subprocess.check_output(
                        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
                    ).strip(),
                    job=os.environ["SLURM_JOB_ID"],
                ),
                indent=2,
            )
        )
    pending = [x for x in names if not (out / x).exists()]
    with concurrent.futures.ThreadPoolExecutor(args.workers or config["workers"]) as pool:
        for code in pool.map(lambda n: trial(out, config, n), pending):
            if code:
                print("Check failed client trace", flush=True)


if __name__ == "__main__":
    main()
