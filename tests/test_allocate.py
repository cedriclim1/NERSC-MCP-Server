"""ACs for allocate_interactive (DESIGN.md §4.7): JID parse + verbatim srun pattern,
plus the timeout-orphan cleanup path."""

import subprocess
from datetime import datetime
from unittest.mock import MagicMock, call

import pytest

from nersc_mcp.tools import allocate


def test_granted_allocation_returns_pattern(monkeypatch):
    monkeypatch.setattr(allocate.slurm, "run",
                        lambda argv, **kwargs:
                        (0, "", "salloc: Granted job allocation 55999\n"))
    res = allocate.allocate_interactive("m5020", nodes=1)
    assert res["ok"] and res["data"]["jobid"] == "55999"
    assert "SLURM_JOB_ID=55999 srun --jobid=55999" in res["data"]["usage_pattern"]


@pytest.mark.parametrize("estimate, total", [
    ("2026-12-19T12:30:00", 45 * 60),
    ("2026-12-19T11:00:00", 15 * 60),
    ("N/A", 15 * 60),
    ("Unknown", 15 * 60),
    (None, 15 * 60),
    ("2026-12-21T12:00:00", 86400 - 60),
])
def test_wait_for_start_on_same_process(monkeypatch, estimate, total):
    run = allocate.slurm.run
    pending = "salloc: Pending job allocation 55888\n"
    granted = "salloc: Granted job allocation 55888\n"
    popen = MagicMock()
    proc = popen.return_value.__enter__.return_value
    proc.returncode = 0
    proc.communicate.side_effect = [
        subprocess.TimeoutExpired("salloc", 180, stderr=pending.encode()),
        ("", pending + granted),
    ]
    monkeypatch.setattr(subprocess, "Popen", popen)
    now = datetime(2026, 12, 19, 12).timestamp()
    monkeypatch.setattr(allocate, "monotonic", iter([0, 182]).__next__)
    monkeypatch.setattr(allocate, "wall_time", lambda: now + 182)
    queries = []

    def fake(argv, **kwargs):
        if argv[0] == "salloc":
            return run(argv, **kwargs)
        queries.append(argv)
        if estimate is None:
            return 124, "", "timeout"
        return 0, f"11111|2026-12-19T15:00:00\n55888|{estimate}\n", ""

    monkeypatch.setattr(allocate.slurm, "run", fake)
    result = allocate.allocate_interactive("test")
    assert result["ok"] and result["data"]["jobid"] == "55888"
    assert queries == [["squeue", "--start", "-j", "55888", "-o", "%i|%S", "-h"]]
    popen.assert_called_once()
    assert proc.communicate.call_args_list == [call(None, timeout=180), call(timeout=total - 182)]
    proc.kill.assert_not_called()


@pytest.mark.parametrize("late_grant", [True, False])
def test_timeout_drains_final_output(monkeypatch, late_grant):
    pending = "salloc: Pending job allocation 55888\n"
    granted = "salloc: Granted job allocation 55888\n" if late_grant else ""
    popen = MagicMock()
    proc = popen.return_value.__enter__.return_value
    proc.communicate.side_effect = [
        subprocess.TimeoutExpired("salloc", 180),
        subprocess.TimeoutExpired("salloc", 720, output=pending.encode()),
        (pending, granted),
    ]
    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(allocate, "monotonic", iter([0, 180, 900]).__next__)
    run = allocate.slurm.run
    calls = []

    def fake(argv, **kwargs):
        if argv[0] == "salloc":
            return run(argv, **kwargs)
        calls.append(argv)
        return 0, "", ""

    monkeypatch.setattr(allocate.slurm, "run", fake)
    res = allocate.allocate_interactive("test")
    proc.kill.assert_called_once()
    assert proc.communicate.call_args_list == [call(None, timeout=180), call(timeout=720), call()]
    if late_grant:
        assert res["ok"] and res["data"]["jobid"] == "55888"
        assert calls == []
    else:
        assert res["error"]["kind"] == "salloc_timeout"
        assert calls == [["scancel", "--state=PENDING", "55888"]]
        assert "55888" in res["error"]["message"]


def test_timeout_preserves_aged_request(monkeypatch):
    def fake(argv, **kwargs):
        assert argv[0] == "salloc"
        return 124, "", "salloc: Pending job allocation 55888\n"

    monkeypatch.setattr(allocate.slurm, "run", fake)
    monkeypatch.setattr(allocate, "monotonic", iter([0, 3600]).__next__)
    error = allocate.allocate_interactive("test")["error"]
    assert "queue age" in error["message"] and "job_status(55888)" in error["message"]


def test_timeout_without_jid_warns(monkeypatch):
    monkeypatch.setattr(allocate.slurm, "run",
                        lambda argv, **kwargs: (124, "", "timeout after 900s"))
    res = allocate.allocate_interactive("m5020")
    assert not res["ok"] and "nersc_status" in res["error"]["message"]


def test_rejects_ambiguous_time():
    res = allocate.allocate_interactive("m5020", time="04:00")
    assert not res["ok"] and "MINUTES:SECONDS" in res["error"]["message"]


def test_rejects_bad_constraint_and_missing_account():
    assert not allocate.allocate_interactive("m5020", constraint="tpu")["ok"]
    assert not allocate.allocate_interactive("")["ok"]


@pytest.mark.parametrize("constraint", ["gpu", "gpu&hbm40g", "gpu&hbm80g"])
def test_memory_constraint_and_exclusions_match_dry_run(monkeypatch, constraint):
    from nersc_mcp.tools.submit import submit_job

    calls = []

    def fake(argv, **kwargs):
        calls.append(argv)
        return 0, "", "salloc: Granted job allocation 12345"

    monkeypatch.setattr(allocate.slurm, "run", fake)
    shape = dict(account="test", nodes=2, time="00:05:00", constraint=constraint,
                 exclude_nodes=["nid000001", "nid000002"])
    preview = submit_job(spec=dict(shape, qos="interactive", command="hostname"), dry_run=True)
    assert preview["ok"] and not preview["data"]["submitted"]
    script = preview["data"]["script"]
    assert f"#SBATCH --constraint={constraint}\n" in script
    assert "#SBATCH --exclude=nid000001,nid000002\n" in script
    assert "#SBATCH --gpus=8\n" in script and "-G 8" in script
    assert allocate.allocate_interactive(**shape)["ok"]
    assert calls == [["salloc", "-A", "test", "-C", constraint, "-q", "interactive",
                      "-t", "00:05:00", "-N", "2", "--no-shell", "--exclude=nid000001,nid000002"]]


def test_reject_invalid_exclusions_before_slurm(monkeypatch):
    from nersc_mcp.tools.submit import submit_job

    def unexpected(*args, **kwargs):
        raise AssertionError("invalid exclusions reached Slurm")

    monkeypatch.setattr(allocate.slurm, "run", unexpected)
    for bad in [[""], ["nid1,nid2"], ["--option"], ["nid1\n#SBATCH --nodes=5"], "nid1"]:
        assert not allocate.allocate_interactive("test", exclude_nodes=bad)["ok"]
        spec = dict(account="test", nodes=1, time="10", constraint="gpu", qos="debug",
                    exclude_nodes=bad)
        assert not submit_job(spec=spec, dry_run=True)["ok"]


def test_timeout_reports_failed_cleanup(monkeypatch):
    def fake(argv, **kwargs):
        if argv[0] == "salloc":
            return 124, "", "salloc: Pending job allocation 12345"
        return 1, "", "denied"

    monkeypatch.setattr(allocate.slurm, "run", fake)
    error = allocate.allocate_interactive("test")["error"]
    assert "cancellation failed" in error["message"] and "job_status(12345)" in error["message"]
