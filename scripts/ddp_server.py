"""Run the checkout's stdio server against the pilot fixtures."""

import json
from pathlib import Path

from nersc_mcp import server
from nersc_mcp.tools import queue_wait, storage


def forecast(*args, **kwargs):
    with Path("/events/backend").open("a") as log:
        print("iris", file=log)
    return json.loads(Path("/iris.json").read_text())


queue_wait._post_graphql = forecast
storage.user_projects = lambda: []
Path("/events/server-started").touch()
server.main()
