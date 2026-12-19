"""Compare fresh plugin launches with repeated read-only calls over one stdio session."""

import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]


def measure(bootstrap, data, count):
    env = dict(
        os.environ, NERSC_MCP_DATA=str(data), PLUGIN_ROOT=str(ROOT), NERSC_MCP_PYTHON=sys.executable
    )
    start = perf_counter()
    with subprocess.Popen(
        ["bash", bootstrap], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as proc:

        def send(method, params, ident=None):
            msg = dict(jsonrpc="2.0", method=method, params=params)
            if ident is not None:
                msg["id"] = ident
            print(json.dumps(msg), file=proc.stdin, flush=True)
            if ident is not None:
                for line in proc.stdout:
                    response = json.loads(line)
                    if response.get("id") == ident:
                        return response["result"]
                raise RuntimeError("server closed stdio")

        try:
            send(
                "initialize",
                dict(
                    protocolVersion="2024-11-05",
                    capabilities={},
                    clientInfo=dict(name="timing", version="1"),
                ),
                1,
            )
            send("notifications/initialized", {})
            catalog = send("tools/list", {}, 2)
            assert len(catalog["tools"]) == 11
            listed = perf_counter()
            for i in range(count):
                before = perf_counter()
                result = send(
                    "tools/call",
                    dict(name="queue_advise", arguments=dict(nodes=1, time_minutes=20)),
                    3 + i,
                )
                end = perf_counter()
                assert json.loads(result["content"][0]["text"])["ok"]
                yield [i, (listed - start) * 1000, (end - before) * 1000, (end - start) * 1000]
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        if proc.returncode:
            raise RuntimeError(f"server exited with {proc.returncode}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path, help="Dedicated prepared pilot environment")
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--calls", type=int, default=10)
    args = parser.parse_args()
    if not os.getenv("SLURM_JOB_ID") or os.uname().nodename.startswith("login"):
        parser.error("run on a compute node")
    versions = [
        ("previous", args.data / "original-bootstrap.sh"),
        ("candidate", ROOT / "bin/plugin-bootstrap.sh"),
    ]
    with (args.data / "startup.csv").open("x") as log:
        writer = csv.writer(log)
        writer.writerow(["version", "round", "call", "catalog_ms", "rpc_ms", "elapsed_ms"])
        for rep in range(args.rounds):
            for version, path in versions[:: (-1) ** rep]:
                for row in measure(path, args.data, args.calls):
                    writer.writerow([version, rep, *row])
                log.flush()
                print(version, rep, row[1], flush=True)


if __name__ == "__main__":
    main()
