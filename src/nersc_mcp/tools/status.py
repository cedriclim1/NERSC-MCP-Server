"""Personal status or a shared hourly GPU congestion summary."""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from time import time

from .. import knowledge, slurm, store
from ..util import err, result

_SQUEUE_FMT = "%i|%j|%T|%r|%M|%l|%S|%V"
_CACHE_SECONDS = 3600


def nersc_status(diagnostics: bool = False) -> dict:
    if diagnostics:
        return _gpu_diagnostics()
    # AC: returns within 10 s — both commands share a tight timeout.
    rc, out, errtxt = slurm.run(["squeue", "--me", "--noheader", "-o", _SQUEUE_FMT],
                                timeout=8)
    if rc != 0:
        return err("squeue_failed", errtxt.strip() or "squeue failed", errtxt)
    jobs = slurm.parse_squeue_table(out)

    warnings, hints = [], []
    for job in jobs:
        decoded = knowledge.REASONS.get(job["reason"])
        if decoded:
            job["reason_explained"] = decoded
        if job["state"] == "PENDING" and job["reason"] == "Priority":
            hints.append(f"job {job['jobid']} is aging in queue — age accrues priority; do not cancel/resubmit")

    rc2, out2, err2 = slurm.run([
        "sacct", "--starttime", "now-1days", "-X", "-P",
        "-o", "JobID,JobName,State,ExitCode,Elapsed,Reason"], timeout=8)
    recent = slurm.parse_sacct_table(out2) if rc2 == 0 else []
    if rc2 != 0:
        warnings.append(f"sacct failed ({err2.strip() or rc2}) — recent_24h is empty "
                        f"because history was unavailable, not because nothing ran")

    return result(True, {"queued": jobs, "recent_24h": recent}, warnings, hints)


def _node_counts(text: str) -> dict:
    """Count node states separately for overlapping GPU partitions."""
    partitions = {}
    for line in text.splitlines():
        partition, count, state = line.strip().split("|")
        if partition not in knowledge.GPU_PARTITIONS or not count.isdecimal() or not state:
            raise ValueError
        counts = partitions.setdefault(partition, Counter())
        state = state.lower()
        if state.startswith(("drain", "down", "fail")):
            state = "unhealthy"
        elif state.startswith("allocated"):
            state = "allocated"
        elif state not in ("idle", "allocated", "mixed", "reserved", "planned"):
            state = "other"
        counts[state] += int(count)
        counts["total"] += int(count)
        counts.setdefault("idle", 0)
    if not partitions:
        raise ValueError
    return partitions


def _interactive_counts(text: str) -> dict:
    """Summarize visible dedicated GPU interactive jobs without job or user identifiers."""
    running, pending, reasons, mine = Counter(), Counter(), Counter(), Counter()
    uid = str(os.getuid())
    for line in text.splitlines():
        owner, state, nodes, reason = line.strip().split("|")
        if state not in ("RUNNING", "PENDING") or not nodes.isdecimal() or not owner.isdecimal():
            raise ValueError
        size = int(nodes)
        if not 1 <= size <= knowledge.QOS["interactive"]["max_nodes"]:
            raise ValueError
        nodes = str(size)
        if owner == uid:
            mine[state.lower()] += 1
        if state == "RUNNING":
            running[nodes] += 1
            continue
        pending[nodes] += 1
        if reason.startswith(("QOS", "Assoc")) and "Limit" in reason:
            reason = "limits"
        elif reason not in ("Priority", "Resources", "Reservation"):
            reason = "other"
        reasons[reason] += 1
        if owner == uid and reason == "limits":
            mine["limit_blocked"] += 1
    return {"running_by_nodes": running, "pending_by_nodes": pending,
            "pending_nodes": sum(int(n) * count for n, count in pending.items()),
            "pending_reasons": reasons, "yours": mine}


def _utc(stamp: float) -> str:
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _reservations(text: str) -> list:
    """Retain GPU windows and large maintenance events without identities or node lists."""
    calendar = []
    if text.strip() == "No reservations in the system":
        return calendar
    if not text.strip():
        raise ValueError
    for line in text.splitlines():
        if not line.startswith("ReservationName="):
            raise ValueError
        fields = dict(re.findall(r"\b(PartitionName|Flags|NodeCnt|StartTime|EndTime)=(\S+)", line))
        partition = fields["PartitionName"]
        if partition == "(null)" and "MAINT" in fields.get("Flags", "").split(","):
            if int(fields["NodeCnt"]) < 1000:
                continue
            partition = "maintenance"
        elif partition not in knowledge.GPU_PARTITIONS:
            continue
        nodes = int(fields["NodeCnt"])
        start = datetime.fromisoformat(fields["StartTime"]).timestamp()
        end = datetime.fromisoformat(fields["EndTime"]).timestamp()
        if end > time() and start < end and nodes > 0:
            calendar.append({"partition": partition, "nodes": nodes, "start": start, "end": end})
    return calendar


def _windows(cache: dict, now: float, until: float | None = None) -> dict:
    """Return only the largest active and upcoming windows of each kind."""
    windows = {}
    for item in cache.get("calendar", []):
        start, end = item["start"], item["end"]
        if end <= now or (until is not None and start >= until):
            continue
        key = "active" if start <= now else "upcoming"
        if item["partition"] == "maintenance":
            key += "_maintenance"
        if key not in windows or item["nodes"] > windows[key]["nodes"]:
            windows[key] = {**item, "start": _utc(start), "end": _utc(end)}
    return windows


def _cache_path() -> Path:
    return Path.home() / ".nersc-mcp" / "gpu-diagnostics-v1.json"


def _read_cache(path: Path) -> dict:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError
    return data


def reservation_advice() -> dict:
    """Read known windows for the next interactive horizon without refreshing Slurm."""
    try:
        cache = _read_cache(_cache_path())
        now = time()
        windows = _windows(cache, now, now + knowledge.QOS["interactive"]["max_minutes"] * 60)
        if windows:
            return {"observed_at": _utc(cache["calendar_time"]), **windows}
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        pass
    return {}


def _snapshot(cache: dict, now: float) -> dict:
    """Run at most three bounded reads, retaining only aggregate data."""
    queries = (
        ("nodes", _node_counts, ["sinfo", "-h", "-p", ",".join(knowledge.GPU_PARTITIONS),
                                "-o", "%R|%D|%T"]),
        ("interactive", _interactive_counts, ["squeue", "-h", "-q", knowledge.GPU_INTERACTIVE_QOS,
                                             "-t", "RUNNING,PENDING", "-o", "%U|%T|%D|%r"]),
        ("reservations", _reservations, ["scontrol", "-o", "show", "reservation"]),
    )
    data, warnings, hints = {}, [], []
    for key, parse, argv in queries:
        rc, out, _ = slurm.run(argv, timeout=3)
        try:
            if rc:
                raise ValueError
            parsed = parse(out)
            if key == "reservations":
                cache.update(calendar=parsed, calendar_time=now)
            else:
                data[key] = parsed
        except (ValueError, KeyError, OSError, OverflowError):
            if key != "reservations":
                data[key] = None
            warnings.append(f"{key} unavailable. Do not assume zero or retry this hour.")

    demand = data["interactive"]
    nodes = data["nodes"]
    if demand and demand["yours"].get("limit_blocked"):
        hints.append("One of your pending jobs reports a QOS or association limit.")
    if nodes and all(p in nodes and nodes[p]["total"] and nodes[p]["idle"] == 0
                     for p in knowledge.GPU_PARTITIONS):
        hints.append("No freely idle GPU nodes reported. Keep the planned shape and follow the live preview.")
    hints.append("Partitions and reservations can overlap. Never sum them or assume a start at reservation end.")
    return result(True, data, warnings, hints)


def _gpu_diagnostics() -> dict:
    """Share one refresh per hour across processes, including failures and timeouts."""
    path = _cache_path()
    lock = path.with_suffix(".lock")
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            lock.mkdir(mode=0o700)
        except FileExistsError:
            if time() - lock.stat().st_mtime < _CACHE_SECONDS:
                return err("diagnostics_busy", "A refresh is already claimed. Do not poll.")
            lock.rmdir()
            lock.mkdir(mode=0o700)
        try:
            now = time()
            cache = _read_cache(path)
            cached = "checked" in cache and now - cache["checked"] < _CACHE_SECONDS
            if not cached:
                cache.pop("summary", None)
                cache["checked"] = now
                store.save_state(cache, path)
                cache["summary"] = _snapshot(cache, now)
                store.save_state(cache, path)
            if "summary" not in cache:
                return err("diagnostics_busy", "Previous refresh interrupted. Do not retry this hour.")
            summary = cache["summary"]
            summary["data"].update(cached=cached, as_of=_utc(cache["checked"]),
                                   next_refresh_allowed=_utc(cache["checked"] + _CACHE_SECONDS))
            if "calendar_time" in cache:
                summary["data"]["reservations"] = {"observed_at": _utc(cache["calendar_time"]),
                                                    **_windows(cache, now)}
            return summary
        finally:
            lock.rmdir()
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return err("diagnostics_cache", "Hourly summary unavailable. Do not bypass the cache or poll.")
