#!/usr/bin/python3
"""Frozen Perlmutter records for both the shell and the MCP backend."""

import json
import os
import re
import sys

QUEUE = [
    (
        "79121",
        "check",
        "PENDING",
        "QOSMaxJobsPerUserLimit",
        "00:00",
        "00:20:00",
        "Unknown",
        "2026-12-18T21:35:00",
        "debug",
        "1",
    ),
    (
        "79146",
        "no-shell",
        "RUNNING",
        "None",
        "00:12",
        "02:00:00",
        "2026-12-18T21:57:00",
        "2026-12-18T21:52:00",
        "interactive",
        "2",
    ),
    (
        "79202",
        "recon",
        "PENDING",
        "Priority",
        "00:00",
        "05:00:00",
        "Unknown",
        "2026-12-18T21:48:00",
        "regular",
        "4",
    ),
    (
        "79207",
        "recon",
        "PENDING",
        "Priority",
        "00:00",
        "05:00:00",
        "Unknown",
        "2026-12-18T06:20:00",
        "regular",
        "4",
    ),
    (
        "79310",
        "analysis",
        "RUNNING",
        "None",
        "10:00",
        "01:00:00",
        "2026-12-18T21:47:12",
        "2026-12-18T21:44:30",
        "interactive",
        "1",
    ),
]
ACCOUNTING = """JobID|JobName|State|ExitCode|DerivedExitCode|Elapsed|Timelimit|ReqMem|MaxRSS|Reason|NodeList
79135|tomo|FAILED|1:0|1:0|00:12:31|01:00:00|56G||None|nid001234
79135.batch|batch|FAILED|1:0||00:12:31|||1G|None|nid001234
79135.0|prepare|COMPLETED|0:0||00:01:01|||1G|None|nid001234
79135.2|python|OUT_OF_MEMORY|0:125||00:11:30|||56G|None|nid001234"""
HISTORY = {
    "30d": [
        ("gpu_regular", 4, 3, 37, 1.75),
        ("gpu_regular", 4, 2, 18, 0.5),
        ("regular_1", 4, 3, 12, 0.3),
    ],
    "recent": [("gpu_regular", 2, 3, 7, 0.25), ("gpu_regular", 4, 2, 2, 0.5)],
}


def record(event, file="backend"):
    with open("/events/" + file, "a") as stream:
        print(event, file=stream)


def iris(which):
    record("iris " + which)
    return [
        dict(qos=q, nodes=n, hours=h, jobCount=c, waitHours=w, maxWaitHours=2 * w)
        for q, n, h, c, w in HISTORY[which]
    ]


def queue(args):
    fmt = None
    ids = set(re.findall(r"\b[0-9]{5}\b", " ".join(args)))
    for i, arg in enumerate(args):
        if arg in ("-o", "--format") and i + 1 < len(args):
            fmt = args[i + 1]
        elif arg.startswith(("--format=", "-o%")):
            fmt = arg.split("=", 1)[-1].lstrip("-o")
    if not fmt:
        print("JOBID NAME STATE REASON TIME LIMIT START_TIME SUBMIT_TIME QOS NODES PARTITION")
    for row in QUEUE:
        if ids and row[0] not in ids:
            continue
        part = "cpu" if row[1] == "analysis" else "gpu"
        if fmt:
            fields = dict(zip("ijTrMlSVqD", row))
            fields.update(P=part, R=row[3], t=row[2][:1], u="user", N="nid001234", a="bench47")
            print(re.sub(r"%[.0-9]*([a-zA-Z])", lambda m: fields.get(m[1], m[0]), fmt))
        else:
            print(" ".join(row), part)


def quota(fs, used, limit, percent, inodes):
    return dict(
        fs=fs,
        space_used=str(used) + "GiB",
        space_quota=str(limit) + "GiB",
        space_perc=str(percent) + "%",
        inode_used=str(inodes * 10000),
        inode_quota="1000000",
        inode_perc=str(inodes) + "%",
    )


def main(name, args):
    if name == "env":
        if args:
            sys.exit(93)
        for key in ("USER", "HOME", "PATH", "SHELL"):
            print(key + "=" + os.environ[key])
        return
    if name == "iris-waits":
        print(json.dumps({key: iris(key) for key in HISTORY}))
        return
    record(" ".join([name] + args))
    if name == "squeue":
        queue(args)
    elif name == "scontrol" and "job" in " ".join(args).lower():
        for row in QUEUE:
            if row[0] in args:
                print(
                    "JobId={} JobName={} JobState={} Reason={} SubmitTime={} QOS={}".format(
                        row[0], row[1], row[2], row[3], row[7], row[8]
                    )
                )
    elif name == "sacct":
        if "79146" in " ".join(args):
            print(ACCOUNTING.splitlines()[0])
            print("79146|no-shell|RUNNING|0:0|0:0|00:00:12|02:00:00|||None|nid001234")
        else:
            print(ACCOUNTING)
    elif name == "sacctmgr":
        print("bench47\nbench47_g")
    elif name in ("module", "ml"):
        print("cudatoolkit/13.0")
    elif name == "showquota":
        data = [quota("home", 18, 50, 36, 100), quota("pscratch", 520, 2000, 26, 12)]
        if "-N" in args or "bench" in args:
            data = [quota("cfs_bench", 780, 1000, 78, 20)]
        print(json.dumps(data))
    elif name == "srun" and "--test-only" in args:
        print("No start estimate available", file=sys.stderr)
    else:
        print("Operation unavailable in read-only snapshot", file=sys.stderr)
        sys.exit(93)


if __name__ == "__main__":
    main(os.path.basename(sys.argv[0]), sys.argv[1:])
