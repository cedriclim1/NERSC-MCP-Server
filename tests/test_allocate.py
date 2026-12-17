"""ACs for allocate_interactive (DESIGN.md §4.7): JID parse + verbatim srun pattern,
plus the timeout-orphan cleanup path."""

from nersc_mcp.tools import allocate


def test_granted_allocation_returns_pattern(monkeypatch):
    monkeypatch.setattr(allocate.slurm, "run",
                        lambda argv, timeout=30, stdin_text=None:
                        (0, "", "salloc: Granted job allocation 55999\n"))
    res = allocate.allocate_interactive("m5020", nodes=1)
    assert res["ok"] and res["data"]["jobid"] == "55999"
    assert "SLURM_JOB_ID=55999 srun --jobid=55999" in res["data"]["usage_pattern"]


def test_timeout_with_pending_jid_cancels_it(monkeypatch):
    calls = []

    def fake(argv, timeout=30, stdin_text=None):
        calls.append(argv)
        if argv[0] == "salloc":
            return 124, "salloc: Pending job allocation 55888\n", "timeout after 180s"
        return 0, "", ""
    monkeypatch.setattr(allocate.slurm, "run", fake)
    res = allocate.allocate_interactive("m5020")
    assert not res["ok"] and res["error"]["kind"] == "salloc_timeout"
    assert ["scancel", "55888"] in calls
    assert "55888" in res["error"]["message"]


def test_timeout_without_jid_warns(monkeypatch):
    monkeypatch.setattr(allocate.slurm, "run",
                        lambda argv, timeout=30, stdin_text=None:
                        (124, "", "timeout after 180s"))
    res = allocate.allocate_interactive("m5020")
    assert not res["ok"] and "nersc_status" in res["error"]["message"]


def test_rejects_ambiguous_time():
    res = allocate.allocate_interactive("m5020", time="04:00")
    assert not res["ok"] and "MINUTES:SECONDS" in res["error"]["message"]


def test_rejects_bad_constraint_and_missing_account():
    assert not allocate.allocate_interactive("m5020", constraint="tpu")["ok"]
    assert not allocate.allocate_interactive("")["ok"]


def test_memory_constraint_and_exclusions_match_dry_run(monkeypatch):
    from nersc_mcp.tools.submit import submit_job

    calls = []

    def fake(argv, **kwargs):
        calls.append(argv)
        return 0, "", "salloc: Granted job allocation 12345"

    monkeypatch.setattr(allocate.slurm, "run", fake)
    shape = dict(account="test", nodes=2, time="00:05:00", constraint="gpu&hbm40g",
                 exclude_nodes=["nid000001", "nid000002"])
    preview = submit_job(spec=dict(shape, qos="interactive", command="hostname"), dry_run=True)
    assert preview["ok"] and not preview["data"]["submitted"]
    script = preview["data"]["script"]
    assert "#SBATCH --constraint=gpu&hbm40g\n" in script
    assert "#SBATCH --exclude=nid000001,nid000002\n" in script
    assert "#SBATCH --gpus=8\n" in script and "-G 8" in script
    assert allocate.allocate_interactive(**shape)["ok"]
    assert calls == [["salloc", "-A", "test", "-C", "gpu&hbm40g", "-q", "interactive",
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
