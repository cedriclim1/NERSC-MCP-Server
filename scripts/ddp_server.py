"""Run the checkout's stdio server against the pilot fixtures."""

import json
from pathlib import Path

from nersc_mcp import server
from nersc_mcp.tools import queue_wait, storage


def forecast(*args, **kwargs):
    if Path("/perlmutter_mock.py").exists():
        which = "30d" if (args[2] - args[1]).days >= 2 else "recent"
        return {"data": {"queueWaitTime": {"queueWaitTime": snapshot.iris(which)}}}
    with Path("/events/backend").open("a") as log:
        print("iris", file=log)
    return json.loads(Path("/iris.json").read_text())


queue_wait._post_graphql = forecast
storage.user_projects = lambda: []
if Path("/perlmutter_mock.py").exists():
    import perlmutter_mock as snapshot

    storage.user_projects = lambda: ["bench"]
    manager = server.app._tool_manager
    invoke = manager.call_tool

    async def tracked(name, arguments, **kwargs):
        snapshot.record(json.dumps([name, arguments]), "mcp.jsonl")
        return await invoke(name, arguments, **kwargs)

    manager.call_tool = tracked
Path("/events/server-started").touch()
server.main()
