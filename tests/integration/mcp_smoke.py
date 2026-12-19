#!/usr/bin/env python3
"""MCP stdio smoke test (DESIGN.md §6.2) — read-only + dry-run only; safe anytime.

Speaks JSON-RPC to a nersc-mcp server over a subprocess's stdio and verifies:
initialize, tools/list (11 tools), queue_advise, submit_job(dry_run).

Usage:
  python tests/integration/mcp_smoke.py <command to start the server...>
e.g. on Perlmutter:   python tests/integration/mcp_smoke.py .venv/bin/nersc-mcp
from a dev machine:   python tests/integration/mcp_smoke.py ssh perl /pscratch/sd/c/cedlim/nersc_mcp/run-server.sh
"""

import json
import os
import subprocess
import sys

EXPECTED_TOOLS = {
    "nersc_status", "submit_job", "job_status", "job_postmortem",
    "cancel_job", "queue_advise", "allocate_interactive", "check_storage",
    "queue_wait_stats",
    "get_job_context", "save_job_profile",
}


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    proc = subprocess.Popen(argv[1:], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, bufsize=1)
    msg_id = [0]

    def send(method, params=None, notify=False):
        payload = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            msg_id[0] += 1
            payload["id"] = msg_id[0]
        proc.stdin.write(json.dumps(payload) + "\n")
        proc.stdin.flush()
        if notify:
            return None
        while True:
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError("server closed stdout")
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if msg.get("id") == msg_id[0]:
                if "error" in msg:
                    raise RuntimeError(f"{method} -> {msg['error']}")
                return msg["result"]

    failures = []
    try:
        info = send("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "mcp-smoke", "version": "0"}})
        send("notifications/initialized", notify=True)
        print(f"initialize ok: {info['serverInfo']['name']}")

        tools = {t["name"] for t in send("tools/list")["tools"]}
        if tools != EXPECTED_TOOLS:
            failures.append(f"unexpected tool set: {tools ^ EXPECTED_TOOLS}")
        print(f"tools/list ok: {sorted(tools)}")

        cs = send("tools/call", {"name": "check_storage", "arguments": {}})
        body = json.loads(cs["content"][0]["text"])
        data = body.get("data") or {}
        if not body["ok"] or not (data.get("quotas") or data.get("project_quotas")):
            failures.append(f"check_storage wrong: {body}")
        print(f"check_storage user={len(data.get('quotas', []))} "
              f"project={len(data.get('project_quotas', []))}")

        adv = send("tools/call", {"name": "queue_advise",
                                  "arguments": {"nodes": 2, "time_minutes": 20}})
        body = json.loads(adv["content"][0]["text"])
        if body["data"]["qos"] != "debug":
            failures.append(f"queue_advise wrong: {body}")
        print("queue_advise ok (debug)")

        plan = send("tools/call", {"name": "queue_advise", "arguments": {
            "nodes": 4, "gpus": 16, "time_minutes": 85, "task": "workflow"}})
        body = json.loads(plan["content"][0]["text"])
        if body["data"]["time"] != "02:00:00" or body["data"]["qos"] != "interactive":
            failures.append(f"workflow routing wrong: {body}")
        print("workflow advice", body["data"])

        dry = send("tools/call", {"name": "submit_job", "arguments": {
            "spec": {"nodes": 1, "time": "00:05:00", "constraint": "gpu&hbm80g", "exclude_nodes": ["nid000001"],
                     "qos": "debug", "account": os.environ.get("ACCT", "test"), "gpus": 1,
                     "command": "hostname"},
            "dry_run": True}})
        body = json.loads(dry["content"][0]["text"])
        script = body["data"]["script"]
        if ("--constraint=gpu&hbm80g" not in script or "--exclude=nid000001" not in script
                or body["data"]["submitted"]):
            failures.append(f"submit_job dry_run wrong: {body}")
        print("submit_job dry_run ok")

        if os.environ.get("ACCT"):
            preview = send("tools/call", {"name": "submit_job", "arguments": {
                "spec": {"nodes": 1, "time": "00:05:00", "constraint": "gpu", "gpus": 4,
                         "qos": "interactive", "account": os.environ["ACCT"]},
                "dry_run": True}})
            body = json.loads(preview["content"][0]["text"])
            print("interactive preview", body)
            if body["data"]["submitted"] or body["data"]["recommended_action"] not in (
                    "wait", "allocate_now", "try_once"):
                failures.append(f"interactive preview wrong: {body}")

        st = send("tools/call", {"name": "nersc_status", "arguments": {}})
        body = json.loads(st["content"][0]["text"])
        if not body["ok"]:
            failures.append(f"nersc_status failed: {body}")
        print(f"nersc_status ok={body['ok']} queued={len(body['data']['queued']) if body['ok'] else 'n/a'}")

    finally:
        proc.stdin.close()
        proc.wait(timeout=10)

    if failures:
        print("FAILURES:", *failures, sep="\n  ")
        return 1
    print("SMOKE PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
