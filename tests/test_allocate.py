"""ACs for allocate_interactive (DESIGN.md §4.7): JID parse + verbatim srun pattern,
plus the timeout-orphan cleanup path."""

import subprocess
from datetime import datetime, timezone
from unittest.mock import MagicMock, call

import pytest

from nersc_mcp.tools import allocate, submit


@pytest.mark.parametrize("nodes,constraint,time", [
    (1, "cpu", "00:05:00"),
    (1, "gpu", "00:30:00"),
    (2, "gpu&hbm40g", "01:00:00"),
    (4, "gpu&hbm80g", "04:00:00"),
])
def test_granted_allocation_returns_pattern_and_release_policy(monkeypatch, nodes, constraint, time):
    monkeypatch.setattr(allocate.slurm, "run",
                        lambda argv, **kwargs:
                        (0, "", "salloc: Granted job allocation 55999\n"))
    res = allocate.allocate_interactive("test", nodes=nodes, constraint=constraint, time=time)
    assert res["ok"] and res["data"]["jobid"] == "55999"
    assert "SLURM_JOB_ID=55999 srun --jobid=55999" in res["data"]["usage_pattern"]
    guidance = " ".join(res["hints"])
    assert "release immediately on overall completion or explicit release" in guidance
    assert "user input or next steps" in guidance
    assert "15 minutes within remaining walltime" in guidance
    assert "still idle at the deadline" in guidance
    assert "cancel_job with confirm=true" in guidance


@pytest.mark.parametrize("stamp,action", [
    ("12:06:00Z", "allocate_now"),
    ("12:06:01Z", "wait"),
    ("04:23:00-08:00", "wait"),
    ("11:58:00Z", "allocate_now"),
])
def test_live_preview_decision(monkeypatch, stamp, action):
    class FrozenTime(datetime):
        @classmethod
        def now(cls, tz):
            return datetime(2026, 12, 19, 12, tzinfo=timezone.utc)

    monkeypatch.setattr(submit, "datetime", FrozenTime)
    output = f"srun: Job 123 to start at 2026-12-19T{stamp} using 1 processors on nid01"
    run = MagicMock(return_value=(0, "", output))
    monkeypatch.setattr(submit.slurm, "run", run)
    spec = dict(account="test", nodes=1, time="60", constraint="cpu", qos="interactive")
    result = submit.submit_job(spec=spec, dry_run=True)
    data = result["data"]
    assert result["ok"] and not data["submitted"] and data["recommended_action"] == action
    assert data["interactive_timeout_minutes"] == 6
    if action == "wait":
        assert data["estimated_start"] in result["hints"][0]
        assert data["estimated_wait_minutes"] > 6
    run.assert_called_once_with(["srun", "--test-only", "-A", "test", "-C", "cpu",
                                 "-q", "interactive", "-t", "60", "-N", "1", "/bin/true"])


@pytest.mark.parametrize("reply", [(124, "", "timeout"), (0, "Job 12 to start at Unknown", ""),
                                   (1, "Job 12 to start at 2027-01-01T12:00:00", "failed")])
def test_no_estimate_never_submits(monkeypatch, reply):
    run = MagicMock(return_value=reply)
    monkeypatch.setattr(submit.slurm, "run", run)
    spec = dict(account="test", nodes=1, time="60", constraint="gpu", qos="interactive")
    result = submit.submit_job(spec=spec, dry_run=True)
    assert result["ok"] and result["data"]["recommended_action"] == "try_once"
    assert result["data"]["estimated_start"] is None and not result["data"]["submitted"]
    assert any("unavailable" in warning for warning in result["warnings"])
    run.assert_called_once()
    assert run.call_args.args[0][:2] == ["srun", "--test-only"]


def test_site_timeout_does_not_cancel_or_retry(monkeypatch):
    run = MagicMock(return_value=(1, "", "salloc: Pending job allocation 12345\n"
                                        "salloc: error: Connection timed out"))
    monkeypatch.setattr(allocate.slurm, "run", run)
    error = allocate.allocate_interactive("test")["error"]
    assert error["kind"] == "salloc_timeout" and "job_status(12345)" in error["message"]
    run.assert_called_once()
    assert run.call_args.kwargs == {"timeout": 390}
    assert all("immediate" not in arg for arg in run.call_args.args[0])


@pytest.mark.parametrize("late_grant", [True, False])
def test_timeout_drains_final_output(monkeypatch, late_grant):
    pending = "salloc: Pending job allocation 55888\n"
    granted = "salloc: Granted job allocation 55888\n" if late_grant else ""
    popen = MagicMock()
    proc = popen.return_value.__enter__.return_value
    proc.communicate.side_effect = [
        subprocess.TimeoutExpired("salloc", 390, output=pending.encode()),
        (pending, granted),
    ]
    monkeypatch.setattr(subprocess, "Popen", popen)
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
    assert proc.communicate.call_args_list == [call(None, timeout=390), call()]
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
                        lambda argv, **kwargs: (124, "", "timeout after 390s"))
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
    args = ["-A", "test", "-C", constraint, "-q", "interactive", "-t", "00:05:00",
            "-N", "2", "--gpus", "8", "--exclude=nid000001,nid000002"]
    assert calls == [["srun", "--test-only", *args, "/bin/true"], ["salloc", *args, "--no-shell"]]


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
