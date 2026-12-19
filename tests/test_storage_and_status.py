"""ACs for check_storage (§4.8) and nersc_status (§4.1)."""

import json
import os
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from nersc_mcp.tools import status, storage


def _mock(monkeypatch, module, mapping, projects=()):
    def fake(argv, timeout=30, stdin_text=None):
        return mapping.get(argv[0], (127, "", f"command not found: {argv[0]}"))
    monkeypatch.setattr(module.slurm, "run", fake)
    if module is storage:
        monkeypatch.setattr(storage, "user_projects", lambda: list(projects))


def test_storage_placement_software(monkeypatch):
    _mock(monkeypatch, storage, {"showquota": (0, "HOME 12G/40G\n", "")})
    res = storage.check_storage("software")
    assert res["ok"]
    assert "/global/common/software" in res["data"]["placement"]["path"]


def test_storage_cfs_flock_warning(monkeypatch):
    _mock(monkeypatch, storage, {"showquota": (0, "", "")})
    res = storage.check_storage("shared_data")
    assert any("flock" in w for w in res["warnings"])


def test_storage_scratch_purge_warning(monkeypatch):
    _mock(monkeypatch, storage, {"showquota": (0, "", "")})
    res = storage.check_storage("job_io")
    assert any("purged" in w for w in res["warnings"])


def test_storage_unknown_need(monkeypatch):
    _mock(monkeypatch, storage, {"showquota": (0, "", "")})
    res = storage.check_storage("everything")
    assert not res["ok"] and res["error"]["kind"] == "bad_args"


SHOWQUOTA_FIXTURE = """\
Filesystem    Usage        Limit      %Used
home          12.3GiB      40.0GiB    31%
pscratch      1.2TiB       20.0TiB    6%
cfs_m5020     8.7TiB       20.0TiB    43%
"""


def test_storage_parses_showquota(monkeypatch):
    # Table output flows through the -J path and normalizes to the JSON keys.
    _mock(monkeypatch, storage, {"showquota": (0, SHOWQUOTA_FIXTURE, "")})
    res = storage.check_storage()
    rows = res["data"]["quotas"]
    assert {"fs": "home", "space_used": "12.3GiB", "space_quota": "40.0GiB"} in rows
    assert len(rows) == 3
    assert res["data"]["raw"]["user"].startswith("Filesystem")


def test_storage_retries_without_J_flag(monkeypatch):
    calls = []
    def fake(argv, timeout=30, stdin_text=None):
        calls.append(list(argv))
        if "-J" in argv:
            return 2, "", "unknown option -J"
        return 0, SHOWQUOTA_FIXTURE, ""
    monkeypatch.setattr(storage.slurm, "run", fake)
    monkeypatch.setattr(storage, "user_projects", lambda: [])
    res = storage.check_storage()
    assert calls[0] == ["showquota", "-J"] and calls[1] == ["showquota"]
    assert res["data"]["quotas"][0]["fs"] == "home"


def test_storage_unparseable_quota_warns(monkeypatch):
    _mock(monkeypatch, storage, {"showquota": (0, "something novel\n", "")})
    res = storage.check_storage()
    assert res["data"]["quotas"] == []
    assert any("did not match" in w for w in res["warnings"])


def _q(fs, sp="10.00GiB", sq="100.00GiB", spp="10.0%", iu="1.00K", iq="1.00M", ipp="0.1%"):
    return {"fs": fs, "space_used": sp, "space_quota": sq, "space_perc": spp,
            "inode_used": iu, "inode_quota": iq, "inode_perc": ipp}


JSON_USER = json.dumps([_q("home"), _q("pscratch")])
JSON_CFS = json.dumps([_q("m5020", sp="2.97TiB", sq="20.00TiB", spp="14.9%")])
JSON_CMN = json.dumps([_q("m5020", sp="88.24GiB", sq="100.00GiB", spp="88.2%",
                          iu="727.37K", ipp="72.7%")])


def test_storage_parses_showquota_json(monkeypatch):
    _mock(monkeypatch, storage, {"showquota": (0, JSON_USER, "")})
    res = storage.check_storage()
    assert [r["fs"] for r in res["data"]["quotas"]] == ["home", "pscratch"]
    assert res["data"]["quotas"][0]["space_quota"] == "100.00GiB"


def test_storage_project_and_common_quotas(monkeypatch):
    def fake(argv, timeout=30, stdin_text=None):
        if "--cmn" in argv:
            return 0, JSON_CMN, ""
        if "m5020" in argv:
            return 0, JSON_CFS, ""
        return 0, JSON_USER, ""
    monkeypatch.setattr(storage.slurm, "run", fake)
    monkeypatch.setattr(storage, "user_projects", lambda: ["m5020"])
    monkeypatch.setattr(storage.os.path, "isdir", lambda p: True)
    res = storage.check_storage()
    assert res["data"]["projects"] == ["m5020"]
    assert res["data"]["project_quotas"][0]["fs"] == "m5020"
    gc = res["data"]["global_common"]
    assert gc["root"].startswith("/global/common/software")
    assert gc["quotas"][0]["space_perc"] == "88.2%"
    # 88.2% space is over the 85% threshold -> a near-quota warning fires
    assert any("global common" in w and "88%" in w for w in res["warnings"])


def test_storage_no_cmn_dir_skips_common(monkeypatch):
    def fake(argv, timeout=30, stdin_text=None):
        return (0, JSON_CFS, "") if "m5020" in argv else (0, JSON_USER, "")
    monkeypatch.setattr(storage.slurm, "run", fake)
    monkeypatch.setattr(storage, "user_projects", lambda: ["m5020"])
    monkeypatch.setattr(storage.os.path, "isdir", lambda p: False)
    res = storage.check_storage()
    assert "global_common" not in res["data"]
    assert res["data"]["project_quotas"][0]["fs"] == "m5020"


def test_storage_rc_is_overquota_count_not_error(monkeypatch):
    # showquota exits with the COUNT of over-quota filesystems; valid JSON on
    # stdout with rc=1 must be kept (live capture 2026-07-04: cmn at 105%).
    over = json.dumps([_q("m5241", sp="10.50GiB", sq="10.00GiB", spp="105.0%")])
    calls = []
    def fake(argv, timeout=30, stdin_text=None):
        calls.append(list(argv))
        if "--cmn" in argv:
            return 1, over, ""
        if "m5241" in argv:
            return 0, JSON_CFS, ""
        return 0, JSON_USER, ""
    monkeypatch.setattr(storage.slurm, "run", fake)
    monkeypatch.setattr(storage, "user_projects", lambda: ["m5241"])
    monkeypatch.setattr(storage.os.path, "isdir", lambda p: True)
    res = storage.check_storage()
    assert res["data"]["global_common"]["quotas"][0]["space_perc"] == "105.0%"
    assert any("105%" in w for w in res["warnings"])
    # rc=1 with parseable JSON must NOT trigger the no-J retry
    assert all("-J" in c for c in calls if "--cmn" in c)


def test_storage_software_hint_mentions_inodes(monkeypatch):
    _mock(monkeypatch, storage, {"showquota": (0, JSON_USER, "")})
    res = storage.check_storage("software")
    assert any("inode" in h for h in res["hints"])


def test_status_zero_jobs(monkeypatch):
    _mock(monkeypatch, status, {"squeue": (0, "", ""), "sacct": (0, "", "")})
    res = status.nersc_status()
    assert res["ok"] and res["data"]["queued"] == []


def test_status_decodes_reason(monkeypatch):
    line = "1|j|PENDING|QOSMaxJobsPerUserLimit|0:00|1:00|N/A|2026-07-03T00:00:00\n"
    _mock(monkeypatch, status, {"squeue": (0, line, ""), "sacct": (0, "", "")})
    res = status.nersc_status()
    assert "per-user run limit" in res["data"]["queued"][0]["reason_explained"]


@pytest.fixture
def gpu_snapshot(monkeypatch, tmp_path):
    now = datetime(2026, 12, 19, 4, tzinfo=timezone.utc).timestamp()
    monkeypatch.setattr(status, "time", lambda: now)
    monkeypatch.setenv("HOME", str(tmp_path))
    demand = "".join(f"88888|PENDING|{n}|Priority\n" for n in [1] * 4 + [2] * 4 + [3] + [4] * 2)
    replies = {
        "sinfo": (0, "gpu_ss11|1713|allocated\ngpu_ss11|60|reserved\ngpu_ss11|19|down$\n"
                     "urgent_gpu_ss11|1834|allocated\nurgent_gpu_ss11|60|reserved\n"
                     "urgent_gpu_ss11|23|drained$\nurgent_gpu_ss11|2|mixed\n"
                     "urgent_gpu_ss11|1|planned\n", ""),
        "squeue": (0, demand + f"{os.getuid()}|PENDING|4|Resources\n" +
                   "88888|RUNNING|4|None\n" * 3000, ""),
        "scontrol": (0, "ReservationName=private StartTime=2026-12-19T02:00:00+00:00 "
                     "EndTime=2026-12-19T05:30:00+00:00 NodeCnt=1596 PartitionName=gpu_ss11 "
                     "Users=private Nodes=nid000012 State=ACTIVE\n"
                     "ReservationName=later StartTime=2026-12-21T22:00:00+00:00 "
                     "EndTime=2026-12-22T01:30:00+00:00 NodeCnt=1596 PartitionName=gpu_ss11\n"
                     "ReservationName=debug StartTime=2025-11-06T14:03:31+00:00 "
                     "EndTime=2030-11-06T14:03:31+00:00 NodeCnt=44 PartitionName=(null) Flags=MAINT\n"
                     "ReservationName=site StartTime=2027-01-10T02:00:00+00:00 "
                     "EndTime=2027-01-11T01:30:00+00:00 NodeCnt=5248 PartitionName=(null) Flags=MAINT\n", ""),
    }
    run = MagicMock(side_effect=lambda argv, timeout: replies[argv[0]])
    monkeypatch.setattr(status.slurm, "run", run)
    return now, replies, run


def test_diagnostics_compact_and_shared(gpu_snapshot, monkeypatch):
    now, _, run = gpu_snapshot
    summary = status.nersc_status(diagnostics=True)
    assert summary["ok"] and len(json.dumps(summary, indent=2)) < 2048
    data = summary["data"]
    assert data["nodes"]["gpu_ss11"]["total"] == 1792
    assert data["nodes"]["urgent_gpu_ss11"]["total"] == 1920
    assert data["interactive"]["pending_by_nodes"] == {"1": 4, "2": 4, "3": 1, "4": 3}
    assert data["interactive"]["pending_reasons"] == {"Priority": 11, "Resources": 1}
    assert data["interactive"]["pending_nodes"] == 27
    assert data["reservations"]["active"]["nodes"] == 1596
    assert data["reservations"]["upcoming_maintenance"]["nodes"] == 5248
    assert "active_maintenance" not in data["reservations"]
    assert "recent_24h" not in data and not data["cached"]
    for raw in ("private", "88888", "nid000012"):
        assert raw not in json.dumps(summary) and raw not in status._cache_path().read_text()
    monkeypatch.setattr(status, "time", lambda: now + 3599)
    assert status.nersc_status(True)["data"]["cached"]
    assert [c.args[0][0] for c in run.call_args_list] == ["sinfo", "squeue", "scontrol"]
    assert "gpu_interactive" in run.call_args_list[1].args[0]
    assert all(c.kwargs["timeout"] == 3 for c in run.call_args_list)
    monkeypatch.setattr(status, "time", lambda: now + 3600)
    assert not status.nersc_status(True)["data"]["cached"]
    assert run.call_count == 6


def test_failed_refresh_keeps_calendar_and_enforces_cooldown(gpu_snapshot, monkeypatch):
    now, replies, run = gpu_snapshot
    status.nersc_status(True)
    monkeypatch.setattr(status, "time", lambda: now + 3601)
    for name in replies:
        replies[name] = (124, "", "private error " * 3000)
    response = status.nersc_status(True)
    assert "private" not in json.dumps(response)
    assert response["data"]["interactive"] is None and response["data"]["nodes"] is None
    assert response["data"]["reservations"]["active"]["nodes"] == 1596
    assert len(response["warnings"]) == 3
    assert status.nersc_status(True)["data"]["cached"]
    assert run.call_count == 6


def test_diagnostics_concurrent_claim(gpu_snapshot):
    _, _, run = gpu_snapshot
    lock = status._cache_path().with_suffix(".lock")
    lock.mkdir(parents=True)
    assert status.nersc_status(True)["error"]["kind"] == "diagnostics_busy"
    run.assert_not_called()


def test_diagnostics_interrupted_refresh(gpu_snapshot, monkeypatch):
    _, _, run = gpu_snapshot
    run.side_effect = KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        status.nersc_status(True)
    assert status.nersc_status(True)["error"]["kind"] == "diagnostics_busy"
    run.assert_called_once()


def test_interactive_delay_only_suggests_diagnostics(gpu_snapshot, monkeypatch):
    from nersc_mcp.tools.submit import submit_job

    live = MagicMock(return_value=(0, "Job 123 to start at 2099-12-21T23:00:00", ""))
    monkeypatch.setattr(status.slurm, "run", live)
    spec = dict(account="test", nodes=4, time="04:00:00", constraint="gpu", qos="interactive")
    delayed = submit_job(spec=spec, dry_run=True)
    assert any("diagnostics=true" in hint for hint in delayed["hints"])
    live.return_value = (0, "Job 123 to start at 2000-01-01T00:00:00", "")
    short = submit_job(spec=spec, dry_run=True)
    assert not any("diagnostics=true" in hint for hint in short["hints"])
    assert [c.args[0][0] for c in live.call_args_list] == ["srun", "srun"]
    assert not status._cache_path().exists()


def test_calendar_survives_across_days_without_scheduler(gpu_snapshot, monkeypatch):
    from nersc_mcp.tools.submit import submit_job

    now, _, run = gpu_snapshot
    status.nersc_status(True)
    assert "upcoming" not in status.reservation_advice()
    monkeypatch.setattr(status, "time", lambda: now + 2 * 3600)
    assert not status.reservation_advice()
    monkeypatch.setattr(status, "time", lambda: now + 64 * 3600)
    assert status.reservation_advice()["upcoming"]["nodes"] == 1596
    monkeypatch.setattr(status, "time", lambda: now + 67 * 3600)
    assert run.call_count == 3
    live = MagicMock(return_value=(0, "Job 123 to start at 2099-12-21T23:00:00", ""))
    monkeypatch.setattr(status.slurm, "run", live)
    spec = dict(account="test", nodes=4, time="04:00:00", constraint="gpu", qos="interactive")
    preview = submit_job(spec=spec, dry_run=True)
    assert preview["data"]["known_reservations"]["active"]["nodes"] == 1596
    assert preview["data"]["recommended_action"] == "wait"
    live.assert_called_once()
    assert live.call_args.args[0][:2] == ["srun", "--test-only"]
    monkeypatch.setattr(status, "time", lambda: now + 70 * 3600)
    assert not status.reservation_advice()
    assert not any("known_reservations" in submit_job(spec=dict(spec, qos=qos), dry_run=True)["data"]
                   for qos in ("debug", "regular"))
    live.assert_called_once()


def test_limit_and_unknown_state_are_distinct(gpu_snapshot):
    _, replies, _ = gpu_snapshot
    replies["squeue"] = (0, f"{os.getuid()}|PENDING|4|QOSMaxJobsPerUserLimit\n", "")
    replies["sinfo"] = (0, "bad data", "")
    data = status.nersc_status(True)["data"]
    assert data["interactive"]["yours"]["limit_blocked"] == 1
    assert data["nodes"] is None
