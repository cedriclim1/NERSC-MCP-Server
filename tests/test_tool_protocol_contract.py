import asyncio
import json
import subprocess
import sys
from inspect import signature
from pathlib import Path

from nersc_mcp import server


SCHEMA_FIXTURE = (
    Path(__file__).resolve().parent / "fixtures" / "tool_schemas.json"
)


def test_exact_tool_names_and_complete_schemas_are_stable():
    actual = {
        tool.name: tool.parameters
        for tool in server.app._tool_manager.list_tools()
    }
    expected = json.loads(SCHEMA_FIXTURE.read_text(encoding="utf-8"))
    assert actual == expected


def test_safety_contract_remains_encoded_in_docs_and_server():
    instructions = server.NERSC_SERVER_INSTRUCTIONS
    assert "raw shell is not a fallback" in instructions
    assert "Never run du, df, find" in instructions
    by_name = {tool.name: tool for tool in server.app._tool_manager.list_tools()}
    assert "dry_run=true" in by_name["submit_job"].description
    assert "Requires confirm=true" in by_name["cancel_job"].description


def test_only_frequent_reads_are_marked_for_upfront_loading():
    tools = asyncio.run(server.app.list_tools())
    expected = {
        "job_status", "job_postmortem", "check_storage",
        "queue_advise", "queue_wait_stats", "get_job_context",
    }
    marked = set()
    for tool in tools:
        wire = tool.model_dump(by_alias=True, exclude_none=True)
        if wire.get("_meta", {}).get("anthropic/alwaysLoad") is True:
            marked.add(tool.name)
    assert marked == (expected if "meta" in signature(server.app.tool).parameters else set())


def test_catalog_does_not_load_job_mutations():
    subprocess.run([sys.executable, "-c", """
import asyncio
import sys
from nersc_mcp.server import app
assert len(asyncio.run(app.list_tools())) == 11
for module in ("submit", "allocate", "cancel", "status", "context"):
    assert "nersc_mcp.tools." + module not in sys.modules
"""], check=True, timeout=60)
