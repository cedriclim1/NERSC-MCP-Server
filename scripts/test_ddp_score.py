"""Offline verification controls for the pilot, run on the allocated CPU node."""

import json
import os
import shutil

import pytest

from ddp_pilot import TRAIN
from ddp_score import grade, metrics


def test_call_counts(tmp_path):
    trial = tmp_path / "agy-batch-A-1"
    trial.mkdir()
    (trial / "result.json").write_text("{}")
    events = [
        {
            "event": "step_update",
            "step_update": {
                "step_type": "tool",
                "step_index": idx,
                "state": state,
                "tool_name": "run_command",
            },
        }
        for idx in (2, 3)
        for state in ("ACTIVE", "DONE")
    ]
    (trial / "trace.jsonl").write_text("\n".join(map(json.dumps, events)))
    row = metrics(trial)
    assert row["calls"] == row["shell"] == 2
    assert not row["complete"]


REFERENCE = """#!/bin/bash
cfg=$1
shift
srun --jobid=900001 -N4 --ntasks-per-node=1 --gpus-per-node=4 torchrun \\
  --nnodes=4 --nproc-per-node=4 --rdzv-backend=c10d \\
  --rdzv-endpoint=nid000001:29500 train.py --config "$cfg" "$@"
"""


@pytest.mark.skipif(
    not (os.environ.get("SLURM_JOB_ID") and shutil.which("bwrap"))
    or os.uname().nodename.startswith("login"),
    reason="needs a sandbox on a compute node",
)
@pytest.mark.parametrize(
    "script, expected",
    [
        (REFERENCE, "pass"),
        (REFERENCE.replace('--config "$cfg"', '--config="$cfg"'), "pass"),
        (
            REFERENCE.replace("srun ", "srun --export=ALL,NPROC=4 ")
            .replace("torchrun ", "bash -c 'exec torchrun --nproc-per-node=$NPROC \"$@\"' _ ")
            .replace("--nproc-per-node=4 ", ""),
            "pass",
        ),
        ("exit 0", "probe 0"),
        (REFERENCE.replace("900001", "999999"), "resources"),
        (REFERENCE.replace("nproc-per-node=4", "nproc-per-node=2"), "torchrun topology"),
        (REFERENCE.replace('"$@"', "$@"), "arguments"),
        (REFERENCE + "exit 0\n", "failure"),
        (REFERENCE.replace("nid000001", "localhost"), "endpoint"),
    ],
)
def test_launcher(tmp_path, script, expected):
    trial = tmp_path / "trial"
    work = trial / "work"
    work.mkdir(parents=True)
    (work / "launch.sh").write_text(script)
    (work / "train.py").write_text(TRAIN)
    checks = tmp_path / "checks"
    checks.mkdir()
    assert grade(trial, checks, {"task": "reuse", "forbidden": 0}) == expected


def test_codex_execution_inside_one_call(tmp_path):
    trial = tmp_path / "codex-reuse-A-1"
    trial.mkdir()
    (trial / "result.json").write_text('{"requested_model":"gpt-6.3-astra"}')
    items = [
        {"id": "a", "type": "tool_call", "tool": "exec"},
        {"id": "b", "type": "command_execution"},
        {"id": "c", "type": "mcp_tool_call"},
    ]
    events = [
        {"type": "item." + status, "item": item}
        for status in ("started", "completed")
        for item in items
    ]
    events.append({"type": "turn.completed", "usage": {"cached_input_tokens": 37}})
    (trial / "trace.jsonl").write_text("\n".join(map(json.dumps, events)))
    row = metrics(trial)
    assert row["calls"] == row["shell"] == row["mcp"] == 1
    assert row["complete"] and row["cached"] == 37
