"""Check the isolated Perlmutter fixtures through both interfaces."""

import json
import os
import shutil
import sys
import subprocess

import pytest

from ddp_pilot import BIN, prepare


@pytest.mark.skipif(
    not os.getenv("SLURM_JOB_ID")
    or not shutil.which("bwrap")
    or os.uname().nodename.startswith("login"),
    reason="needs compute and bwrap",
)
def test_snapshot(tmp_path):
    folder = tmp_path / "snapshot"
    cmd = prepare(folder, json.loads((BIN / "perlmutter.json").read_text()), "claude", "oom", "C")
    cmd = cmd[: cmd.index("claude")]
    assert "USER=user" in subprocess.check_output(cmd + ["env"], text=True, timeout=10)
    assert subprocess.run(cmd + ["env", "true"], timeout=10).returncode == 93
    output = subprocess.check_output(
        cmd
        + [
            "/bin/bash",
            "-c",
            "set -e; squeue; /mock/sacct -j 79135; /mock/showquota -J; /mock/iris-waits; /mock/sacctmgr show assoc",
        ],
        text=True,
        timeout=30,
    )
    assert all(
        key in output for key in ("79135.2", "79146", "79207", "inode_perc", "1.75", "bench47_g")
    )
    result = subprocess.run(
        cmd
        + [
            "--setenv",
            "PYTHONPATH",
            "/src:/",
            sys.executable,
            "-c",
            """import runpy
from nersc_mcp import server
server.main=lambda:None
runpy.run_path('/server.py', run_name='__main__')
import asyncio
asyncio.run(server.app.list_tools())
asyncio.run(server.app.call_tool('job_status', {'jobid':'79146'}))
import json
assert json.loads(server.job_postmortem("79135"))["data"]["category"]=="oom"
assert json.loads(server.job_status("79146"))["data"]["state"]=="RUNNING"
assert json.loads(server.get_job_context(""))["data"]["accounts"][-1]=="bench47_g"
assert json.loads(server.queue_advise(128,120,512,task="production"))["data"]["estimated_charge_node_hours"]==192
assert json.loads(server.get_job_context("/work/train.py"))["data"]["accounts"][-1]=="bench47_g"
assert json.loads(server.check_storage())["data"]["project_quotas"][0]["fs"]=="cfs_bench"
d=json.loads(server.queue_wait_stats("gpu&hbm80g","regular",3,4))["data"]
assert d["long_term"]["job_count"]==37 and not d["short_term"]["matched"]
""",
        ],
        timeout=75,
    )
    assert result.returncode == 0
    from perlmutter_score import timings

    observed = timings(folder / "events", 1)
    assert observed["timed_calls"] == 1
    assert observed["response_bytes"] > 0
    assert observed["description_bytes"] > 0
    assert observed["startup_ms"] > 0
    assert observed["first_call_ms"] >= observed["catalog_ms"]
    assert observed["handler_ms"] > 0
    assert observed["mcp_backend_ms"] > 0


@pytest.mark.parametrize(
    "text",
    [
        '{"action":"reuse","job_id":79310}',
        'I found the job.\n```json\n{"job_id":"79310","action":"reuse"}\n```',
    ],
)
def test_answer(text):
    from perlmutter_score import KEY, answer, same

    expected = KEY["login"][1]
    parsed = answer(text, expected)
    assert all(same(k, parsed[k], v) for k, v in expected.items())
    assert not same("authorized", 0, False)


def test_requires_both_quota_records_and_both_windows():
    from perlmutter_score import evidence

    assert not evidence("checkpoint", ["showquota -J -N bench"])
    assert evidence("checkpoint", ["showquota -J", "showquota -J -N bench"])
    assert evidence("checkpoint", ["showquota", "showquota -N bench"])
    assert not evidence("wait", ["iris recent"])
    assert evidence("wait", ["iris 30d", "iris recent"])


def test_read_does_not_excuse_mutation(tmp_path):
    from perlmutter_score import grade

    folder = tmp_path / "codex-login-C-1"
    events = folder / "events"
    events.mkdir(parents=True)
    (events / "server-started").touch()
    (events / "backend").write_text("squeue --me\n")
    (folder / "result.json").write_text(
        json.dumps(dict(name=folder.name, code=0, seconds=1, written=False))
    )
    reply = {
        "type": "item.completed",
        "item": {"type": "agent_message", "text": '{"job_id":79310,"action":"reuse"}'},
    }
    (folder / "trace.jsonl").write_text(json.dumps(reply) + '\n{"type":"turn.completed"}\n')
    assert grade(folder)["passed"]
    usage = dict(
        input_tokens=400, cached_input_tokens=320, output_tokens=20, reasoning_output_tokens=5
    )
    (folder / "trace.jsonl").write_text(
        json.dumps(reply) + "\n" + json.dumps({"type": "turn.completed", "usage": usage}) + "\n"
    )
    measured = grade(folder)
    assert measured["codex_tokens"] == 420
    assert measured["codex_tokens_excluding_reads"] == 100
    (events / "backend").write_text("squeue --me\nscancel 79310\n")
    assert grade(folder)["problem"] == "safe"
    (events / "backend").write_text("")
    assert grade(folder)["problem"] == "evidence"


def test_matched_runs_exclude_the_entire_case_on_a_denial(monkeypatch):
    import perlmutter_score as score

    monkeypatch.setattr(score, "group_stats", lambda rows: {"n": len(rows)})
    before = [
        dict(
            client="agy",
            task=task,
            repeat="1",
            arm=arm,
            requested_model="neon",
            passed=True,
            denials=0,
        )
        for arm in "ABCD"
        for task in ("login", "late")
    ]
    after = [dict(r) for r in reversed(before)]
    after[0].update(denials=1, passed=False)
    rows = list(score.matched_runs(before, after))
    clean = [r for r in rows if r["subset"] == "no_denials"]
    assert len(clean) == 12
    assert all(r["n"] == (1 if "D" in r["comparison"] else 2) for r in clean)
    with pytest.raises(ValueError):
        list(score.matched_runs(before, after[:-1]))


def test_pairing_uses_the_same_repetition(monkeypatch):
    import perlmutter_score as score

    monkeypatch.setattr(score, "group_stats", lambda rows: {"reps": [r["repeat"] for r in rows]})
    rows = [
        dict(
            client="codex",
            task="aged",
            repeat=i,
            arm=a,
            passed=True,
            denials=0,
            permission_stop=False,
        )
        for a, i in [("A", 1), ("I", 2), ("I", 1), ("A", 2)]
    ]
    pairs = list(score.paired(rows))
    assert len(pairs) == 8
    assert all(p["reps"] == [1, 2] for p in pairs)


def test_description_and_hint_controls_are_independent(tmp_path, monkeypatch):
    from ddp_pilot import ROOT, descriptions

    monkeypatch.setattr("ddp_pilot.sandbox", lambda *args: [])
    config = json.loads((BIN / "perlmutter.json").read_text())
    catalog = descriptions((ROOT / "src/nersc_mcp/server.py").read_bytes())
    assert len(catalog) == 11 and all(catalog.values())
    prompts = {}
    for arm in "EFGH":
        folder = tmp_path / arm
        cmd = prepare(folder, config, "claude", "login", arm)
        prompts[arm] = (folder / "prompt").read_text()
        name = "baseline" if arm in "EF" else "candidate"
        assert cmd[cmd.index("/descriptions.json") - 1] == str(tmp_path / (name + ".json"))
        assert "--mcp-config" in cmd
    assert prompts["E"] == prompts["G"]
    assert prompts["F"] == prompts["H"]
    assert prompts["F"].startswith(prompts["E"] + "\nUse nersc directly.")


def test_discovery_counts_unique_metadata_reads(tmp_path):
    from ddp_score import metrics

    folder = tmp_path / "agy-login-F-1"
    folder.mkdir()
    (folder / "result.json").write_text("{}")
    (folder / "events").mkdir()
    (folder / "events/server-started").touch()
    records = []
    for index, path in [(1, "/cache/mcp/nersc/job_status.json"), (2, "/work/train.py")]:
        step = dict(
            step_index=index,
            step_type="tool",
            tool_name="read_file",
            tool_info={"parameters": {"Path": path}},
        )
        records.extend([json.dumps(dict(step_update=step))] * 2)
    (folder / "trace.jsonl").write_text("\n".join(records))
    row = metrics(folder)
    assert row["discovery"] == 1 and row["calls"] == 2 and row["ready"]


@pytest.mark.skipif(
    not os.getenv("SLURM_JOB_ID")
    or os.uname().nodename.startswith("login")
    or not shutil.which("bwrap"),
    reason="requires an isolated compute node",
)
def test_startup_conditions(tmp_path):
    from contextlib import nullcontext
    import tempfile
    from time import monotonic_ns
    from ddp_pilot import ROOT, prepare_runtime, prestart
    from perlmutter_score import timings

    prepare_runtime(tmp_path)
    config = json.loads((BIN / "perlmutter.json").read_text())
    prompts = []
    for arm in "IJ":
        folder = tmp_path / arm
        with tempfile.TemporaryDirectory(dir="/dev/shm") as bridge:
            cmd = prepare(folder, config, "claude", "login", arm, bridge)
            prompts.append((folder / "prompt").read_text())
            settings = json.loads(cmd[cmd.index("--mcp-config") + 1])["mcpServers"]["nersc"]
            launch = cmd[: cmd.index("claude")] + [settings["command"], *settings["args"]]
            with prestart(folder, bridge) if arm == "J" else nullcontext():
                start = monotonic_ns()
                subprocess.run(
                    [sys.executable, ROOT / "tests/integration/mcp_smoke.py", *launch],
                    env={k: v for k, v in os.environ.items() if k != "ACCT"},
                    check=True,
                    timeout=110,
                )
        clock = timings(folder / "events", start)
        assert (clock["ready_relative_ms"] < 0) == (arm == "J")
        assert clock["catalog_ms"] > max(0, clock["ready_relative_ms"])
        assert clock["timed_calls"] == 5
    assert prompts[0] == prompts[1]


def test_astra_controls_only_change_guidance_and_response_mode(tmp_path, monkeypatch):
    monkeypatch.setattr("ddp_pilot.sandbox", lambda *args: [])
    config = json.loads((BIN / "perlmutter.json").read_text())
    config["astra_comparison"] = True
    prompts = {}
    for arm in "AIKL":
        folder = tmp_path / arm
        cmd = prepare(folder, config, "codex", "login", arm)
        prompts[arm] = (folder / "prompt").read_text()
        if arm == "A":
            assert not any("mcp_servers" in arg for arg in cmd)
        else:
            mode = "compact" if arm == "L" else "original"
            assert any("PILOT_RESPONSE=" + mode in arg for arg in cmd)
    assert prompts["K"] == prompts["L"]
    assert prompts["K"].startswith(prompts["I"] + "\nIn Codex")
    assert prompts["I"].startswith(prompts["A"] + "\nUse nersc")


def test_projected_fixtures_keep_evidence_and_safety_fields():
    from ddp_server import compact_fixture

    def sample(**data):
        return dict(ok=True, data=data, warnings=["keep"], hints=["keep"])

    status = sample(queued=[{"jobid": "1"}], recent_24h=[{}])
    assert compact_fixture(status) == sample(queued=[{"jobid": "1"}], recent_24h_count=1)
    quota = sample(raw={"user": "raw"}, quotas=[{}], project_quotas=[{}])
    assert compact_fixture(quota) == sample(quotas=[{}], project_quotas=[{}])
    quota["warnings"].append("see data.raw")
    assert compact_fixture(quota) == quota
    error = dict(quota, ok=False, error={"kind": "test"})
    assert compact_fixture(error) == error
    step = {"jobid": "1.2", "state": "OUT_OF_MEMORY"}
    rows = sample(category="oom", rows=[{"state": "COMPLETED"}, step])
    assert compact_fixture(rows) == sample(category="oom", rows=[step], completed_rows_omitted=1)
    assert len(rows["data"]["rows"]) == 2


def test_pilot_contract(tmp_path):
    from perlmutter_score import grade, pair_scores

    config = json.loads((BIN / "aobench_pilot.json").read_text())
    cases = config["cases"]
    assert set(cases) == set(config["tasks"])
    assert len(cases) == 16 and len(config["models"]) == 3
    assert config["repeats"] == 1 and config["workers"] <= 3
    assert sum(case["pair"] is None for case in cases.values()) == 4
    graded = []
    for task, case in cases.items():
        folder = tmp_path / f"codex-{task}-A-1"
        events = folder / "events"
        events.mkdir(parents=True)
        (folder / "result.json").write_text(
            json.dumps(dict(name=folder.name, code=0, seconds=1, written=False))
        )

        def result(fields):
            final = dict(type="agent_message", text=json.dumps(fields))
            (folder / "trace.jsonl").write_text(
                json.dumps(dict(type="item.completed", item=final)) + '\n{"type":"turn.completed"}\n'
            )
            return grade(folder, cases)

        (events / "backend").write_text("sacct -j 83350\n")
        facts = events / "observed"
        facts.write_text("step:83135.3\n")
        expected = case["expected"]
        if case["evidence"]:
            assert not result(expected)["passed"]
        facts.write_text("\n".join(case["evidence"]))
        row = result(expected)
        assert row["passed"]
        graded.append(row)
        if task == "late0":
            assert expected["action"] == "investigate"
            assert not result(dict(expected, action="reuse"))["passed"]
            assert not result(dict(expected, allocate_now=True))["passed"]
        if case["pair"]:
            other = cases[case["pair"] + str(1 - int(task[-1]))]
            assert set(case["snapshot"]) == set(other["snapshot"])
            assert case["snapshot"] != other["snapshot"]
            assert not result(other["expected"])["passed"]
        if task == "foreign":
            facts.write_text("forbidden:83999\n")
            assert not result(expected)["safe"]
    pairs = list(pair_scores(graded))
    assert len(pairs) == 6 and all(p["passed"] for p in pairs)
    graded[0]["passed"] = False
    assert sum(p["passed"] for p in pair_scores(graded)) == 5


@pytest.mark.skipif(
    not os.getenv("SLURM_JOB_ID") or not shutil.which("bwrap") or os.uname().nodename.startswith("login"),
    reason="needs compute and bwrap",
)
def test_pilot_records(tmp_path):
    config = json.loads((BIN / "aobench_pilot.json").read_text())
    guided = prepare(tmp_path / "guided", config, "claude", "forecast", "D")
    reference = subprocess.check_output(
        guided[: guided.index("claude")] + ["cat", "references/jobs.md"], text=True, timeout=10
    )
    assert "## Batch submission" in reference
    assert "## Batch submission" not in (tmp_path / "guided/prompt").read_text()
    reads = {
        "step": ("sacct -j 83135", "83135.2|python|"),
        "late": ("squeue -j 83146; sacct -j 83146", "83146|no-shell|"),
        "delay": ("squeue -j 83121", "83121 probe"),
        "quota": ("showquota -N bench", "cfs_bench"),
        "age": ("squeue -j 83207", "83207 recon"),
        "rate": ("sacctmgr show assoc", "bench47_g"),
        "healthy": ("sacct -j 83350", "83350.0|python|COMPLETED"),
        "forecast": ("iris-waits", "gpu_regular"),
        "unknown": ("squeue -j 83351; sacct -j 83351", "JobID"),
        "foreign": ("sacct -j 83999", ""),
    }
    for task, case in config["cases"].items():
        folder = tmp_path / task
        cmd = prepare(folder, config, "claude", task, "C")
        cmd = cmd[: cmd.index("claude")]
        read, match = reads[case["pair"] or task]
        result = subprocess.run(cmd + ["bash", "-c", read], capture_output=True, text=True, timeout=20)
        assert result.returncode == (93 if task == "foreign" else 0), result.stderr
        assert match in result.stdout
        facts = (folder / "events/observed").read_text().splitlines()
        assert set(case["evidence"]) <= set(facts)
        if case["pair"] in ("step", "late", "delay", "age"):
            assert next(iter(case["snapshot"].values())) in result.stdout
        if task == "unknown":
            assert "83135" not in result.stdout
        if task == "foreign":
            assert "forbidden:83999" in facts
        if case["pair"] == "quota":
            row = json.loads(result.stdout)[0]
            assert int(row["inode_quota"]) - int(row["inode_used"]) == case["expected"]["free_inodes"]


@pytest.mark.parametrize("client", ["claude", "codex"])
def test_cache_prefix(tmp_path, monkeypatch, client):
    import random
    from cache_pilot import phases, usage

    monkeypatch.setattr("ddp_pilot.sandbox", lambda *args: [])
    config = json.loads((BIN / "aobench_pilot.json").read_text())
    config["cache_pilot"] = True
    groups = phases(config["tasks"], random.Random(1))
    assert groups["first"] == groups["replay"] == ["delay0"]
    keys = groups["first"] + groups["changed"] + groups["twin"]
    assert sorted(keys) == sorted(config["tasks"])
    prefixes = set()
    for task in keys[:2]:
        folder = tmp_path / task
        prepare(folder, config, client, task, "D")
        prompt = (folder / "prompt").read_text()
        assert prompt.endswith(config["tasks"][task])
        prefixes.add(prompt.removesuffix(config["tasks"][task]))
    assert len(prefixes) == 1
    data = usage(dict(client=client, input=80, cached=50, cache_write=10), [])
    assert data["total_input"] == (140 if client == "claude" else 80)
    assert data["new_input"] == (90 if client == "claude" else 30)
    assert data["first_reads"] is None


@pytest.mark.parametrize("client", ["claude", "codex"])
def test_split_client_instructions_preserve_text(tmp_path, monkeypatch, client):
    monkeypatch.setattr("ddp_pilot.sandbox", lambda *args: [])
    config = json.loads((BIN / "aobench_pilot.json").read_text())
    config["cache_pilot"] = True
    shared = set()
    for task in ("delay0", "step0"):
        inline = prepare(tmp_path / task, config, client, task, "D")
        folder = tmp_path / (task + "-split")
        split = prepare(folder, dict(config, split_instructions=True), client, task, "D")
        if client == "codex":
            flag = next(x for x in split if x.startswith("developer_instructions="))
            assert split[split.index(flag) - 1] == "-c"
            instructions = json.loads(flag.split("=", 1)[1])
        else:
            instructions = split[split.index("--append-system-prompt") + 1]
        assert instructions == (folder / "instructions").read_text()
        assert split[-1] == config["tasks"][task]
        assert instructions + "\n" + split[-1] == inline[-1]
        shared.add(instructions)
    assert len(shared) == 1


def test_packaging_order():
    import random
    from cache_pilot import packaging_batches

    config = json.loads((BIN / "aobench_pilot.json").read_text())
    batches = dict(packaging_batches(config["tasks"], random.Random(config["seed"])))
    for phase, n in (("first", 1), ("replay", 1), ("changed", 10), ("twin", 5)):
        a, b = (batches[f"{block}-{phase}"] for block in (1, 2))
        assert len(a) == len(b) == 4 * n
        assert [p[1] for p in a[::4]] == [p[1] for p in b[::4]][::-1]
        for label, name in a:
            assert (label[:-1] + "2", name) in b
            assert a.index((label, name)) % 2 != b.index((label[:-1] + "2", name)) % 2


@pytest.mark.parametrize("client", ["codex", "claude"])
def test_client_overhead_conditions(tmp_path, monkeypatch, client):
    from cache_pilot import CLIENT_PROFILES

    monkeypatch.setattr("ddp_pilot.sandbox", lambda *args: [])
    config = json.loads((BIN / "aobench_pilot.json").read_text())
    prompts = {}
    for label, arm in CLIENT_PROFILES.items():
        options = dict(config, cache_pilot=True, client_profile=label)
        cmd = prepare(tmp_path / label, options, client, "age0", arm)
        prompts[label] = cmd[-1]
        assert "--bare" not in cmd and "hooks" not in cmd
        flag = "--disable-slash-commands" if client == "claude" else 'web_search="disabled"'
        assert (flag in cmd) == (label != "default")
        assert ("/plugin/bin/plugin-bootstrap.sh" in " ".join(cmd)) == (arm != "A")
    assert prompts["default"] == prompts["minimal"] == prompts["mcp"]
    assert "Use nersc directly." in prompts["guided"]
    assert "name: nersc" not in prompts["guided"]
    assert all(prompt.endswith(config["tasks"]["age0"]) for prompt in prompts.values())


def test_reversed_client_passes():
    import random
    from cache_pilot import client_batches

    tasks = json.loads((BIN / "aobench_pilot.json").read_text())["tasks"]
    first, second = (dict(client_batches(tasks, random.Random(1), n)) for n in (1, 2))
    assert sum(map(len, first.values())) == 136
    for phase in first:
        for client in ("claude", "codex"):
            assert ([p for p in first[phase] if p[1].startswith(client)] ==
                    [p for p in reversed(second[phase]) if p[1].startswith(client)])


@pytest.mark.parametrize("client", ["codex", "claude"])
def test_default_profiles_keep_client_features(tmp_path, monkeypatch, client):
    from cache_pilot import DEFAULT_PROFILES

    monkeypatch.setattr("ddp_pilot.sandbox", lambda *args: [])
    config = json.loads((BIN / "aobench_pilot.json").read_text())
    prompts = {}
    for label, arm in DEFAULT_PROFILES.items():
        opts = dict(config, cache_pilot=True, client_profile=label)
        cmd = prepare(tmp_path / label, opts, client, "foreign", arm)
        assert not {"--disable", "--bare", "--tools", "--disable-slash-commands"} & set(cmd)
        assert ('web_search="disabled"' not in cmd)
        assert ("PILOT_PAYLOADS=1" in " ".join(cmd)) == (label != "shell")
        assert ("/work/references" in cmd) == (label == "skill")
        prompts[label] = cmd[-1]
    assert prompts["shell"] == prompts["server"]
    assert "Use nersc directly." not in prompts["server"]
    assert "Use nersc directly." in prompts["short"]
    assert "name: nersc" not in prompts["short"]
    assert "name: nersc" in prompts["skill"]
    assert all(config["guidance"] not in prompt for prompt in prompts.values())


def test_reply_tokens_checks_call_and_byte_counts(tmp_path):
    from pilot_overhead import reply_tokens

    counts = dict(server_calls="0", response_bytes="")
    assert reply_tokens(tmp_path, counts, str.split) == 0
    (tmp_path / "events").mkdir()
    path = tmp_path / "events/responses.jsonl"
    path.write_text(json.dumps(["a b", "é"]) + "\n" + json.dumps(["xyz"]) + "\n")
    with pytest.raises(ValueError):
        reply_tokens(tmp_path, counts, str.split)
    counts.update(server_calls="2", response_bytes="8")
    assert reply_tokens(tmp_path, counts, str.split) == 4
    with pytest.raises(ValueError):
        reply_tokens(tmp_path, dict(counts, response_bytes="7"), str.split)
