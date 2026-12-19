"""Run the checkout's stdio server against the pilot fixtures."""

import json
import os
from pathlib import Path
from time import monotonic_ns

started = monotonic_ns()


def forecast(*args, **kwargs):
    if Path("/perlmutter_mock.py").exists():
        which = "30d" if (args[2] - args[1]).days >= 2 else "recent"
        return {"data": {"queueWaitTime": {"queueWaitTime": snapshot.iris(which)}}}
    with Path("/events/backend").open("a") as log:
        print("iris", file=log)
    return json.loads(Path("/iris.json").read_text())


def event(kind, **fields):
    snapshot.record(json.dumps(dict(kind=kind, ns=monotonic_ns(), **fields)), "timing.jsonl")


def compact_fixture(payload):
    """Project successful fixture lookups while retaining the complete safety envelope."""
    if not payload["ok"] or not isinstance(payload["data"], dict):
        return payload
    data = dict(payload["data"])
    if "queued" in data and "recent_24h" in data:
        data["recent_24h_count"] = len(data.pop("recent_24h"))
    elif data.get("quotas") and data.get("project_quotas"):
        if not any("data.raw" in w for w in payload["warnings"]):
            data.pop("raw", None)
    elif data.get("rows") and data.get("category") not in (None, "unknown"):
        failed = [row for row in data["rows"] if row.get("state") != "COMPLETED"]
        if failed:
            data["completed_rows_omitted"] = len(data["rows"]) - len(failed)
            data["rows"] = failed
    return {**payload, "data": data}


def timed_backend(func):
    def run(*args, **kwargs):
        begin = monotonic_ns()
        try:
            return func(*args, **kwargs)
        finally:
            event("backend", duration_ns=monotonic_ns() - begin)

    return run


def instrument(manager):
    invoke = manager.call_tool
    catalog = manager.list_tools
    override = Path("/descriptions.json")
    if override.is_file():
        descriptions = json.loads(override.read_text())
        if set(descriptions) != {tool.name for tool in catalog()}:
            raise ValueError("Description keys must match the registered tools")
        for tool in catalog():
            tool.description = descriptions[tool.name]

    def listed():
        tools = catalog()
        event("list", description_bytes=sum(len(t.description.encode()) for t in tools))
        return tools

    async def tracked(name, arguments, **kwargs):
        snapshot.record(json.dumps([name, arguments]), "mcp.jsonl")
        begin = monotonic_ns()
        size = None
        try:
            result = await invoke(name, arguments, **kwargs)
            content = result[0] if isinstance(result, tuple) else result
            parts = [content] if isinstance(content, str) else [block.text for block in content]
            size = sum(len(part.encode()) for part in parts)
            if os.getenv("PILOT_PAYLOADS") == "1":
                snapshot.record(json.dumps(parts), "responses.jsonl")
            return result
        finally:
            event(
                "call",
                tool=name,
                start_ns=begin,
                duration_ns=monotonic_ns() - begin,
                response_bytes=size,
            )

    manager.list_tools = listed
    manager.call_tool = tracked


def configure():
    global snapshot
    from nersc_mcp import server, slurm
    from nersc_mcp.tools import queue_wait, storage

    queue_wait._post_graphql = forecast
    storage.user_projects = lambda: []
    if Path("/perlmutter_mock.py").exists():
        import perlmutter_mock as snapshot

        storage.user_projects = lambda: ["bench"]
        queue_wait._post_graphql = timed_backend(forecast)
        slurm.run = timed_backend(slurm.run)
        mode = os.getenv("PILOT_RESPONSE")
        if mode == "compact":
            server._j = lambda payload: json.dumps(compact_fixture(payload), separators=(",", ":"))
        instrument(server.app._tool_manager)
        event("ready", start_ns=started, response_mode=mode)
    Path("/events/server-started").touch()
    if Path("/bridge").is_dir():
        import socket

        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind("/bridge/stdio")
            listener.listen(1)
            listener.settimeout(90)
            print("ready", flush=True)
            conn, _ = listener.accept()
            with conn:
                os.dup2(conn.fileno(), 0)
                os.dup2(conn.fileno(), 1)
    return server


if __name__ == "__main__":
    configure().main()
