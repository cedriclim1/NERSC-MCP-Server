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
runpy.run_path('/server.py')
import json
assert json.loads(server.job_postmortem("79135"))["data"]["category"]=="oom"
assert json.loads(server.job_status("79146"))["data"]["state"]=="RUNNING"
assert json.loads(server.get_job_context("/work/train.py"))["data"]["accounts"][-1]=="bench47_g"
assert json.loads(server.check_storage())["data"]["project_quotas"][0]["fs"]=="cfs_bench"
d=json.loads(server.queue_wait_stats("gpu&hbm80g","regular",3,4))["data"]
assert d["long_term"]["job_count"]==37 and not d["short_term"]["matched"]
""",
        ],
        timeout=75,
    )
    assert result.returncode == 0
