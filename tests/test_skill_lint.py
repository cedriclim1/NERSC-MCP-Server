import asyncio
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "nersc" / "SKILL.md"
JOBS = SKILL.parent / "references" / "jobs.md"

REQUIRED_MARKERS = [
    "submit anyway",
    "fatal",
    "likely-waste",
    "cosmetic",
    "debug timing run",
    "pre-submit summary",
]

REQUIRED_TOOLS = [
    "submit_job",
    "get_job_context",
    "save_job_profile",
    "queue_wait_stats",
    "job_status",
    "job_postmortem",
    "check_storage",
    "queue_advise",
]


def _skill_text():
    return SKILL.read_text(encoding="utf-8") + "\n" + JOBS.read_text(encoding="utf-8")


def test_read_path_has_tool_syntax_and_links_job_safety_procedures():
    main = SKILL.read_text(encoding="utf-8")
    assert '{"jobid":"12345"}' in main
    assert "[job procedures](references/jobs.md)" in main
    assert "Require explicit approval for batch submission" in main
    assert 'get_job_context(script_path="")' in main
    assert "unverified" in main
    assert "same exec" in main and "ALL_TOOLS" in main
    assert "call visible tools directly" in main
    assert "queue_wait_stats(constraint, qos, hours, nodes)" in main
    assert "gpu&hbm40g" in main and "gpu&hbm80g" in main
    assert "## Batch submission" not in main
    jobs = JOBS.read_text(encoding="utf-8")
    for task in ("test", "production"):
        assert f'task="{task}"' in jobs
    for heading in ("Interactive work", "Batch submission", "GPU queue diagnosis"):
        assert f"## {heading}" in jobs


def _frontmatter(text):
    assert text.startswith("---\n")
    end = text.find("\n---\n", 4)
    assert end != -1
    fields = {}
    current = None
    for line in text[4:end].splitlines():
        if not line.strip():
            continue
        if not line.startswith(" ") and ":" in line:
            key, value = line.split(":", 1)
            current = key.strip()
            fields[current] = value.strip()
        elif current:
            fields[current] = (fields[current] + " " + line.strip()).strip()
    return fields


def _registered_tools():
    from nersc_mcp.server import app

    return {tool.name for tool in asyncio.run(app.list_tools())}


def test_skill_frontmatter_has_name_and_description():
    fields = _frontmatter(_skill_text())
    assert fields["name"] == "nersc"
    assert fields["description"]


def test_skill_description_triggers_on_storage_vocabulary():
    description = _frontmatter(_skill_text())["description"]
    for term in ["quotas", "moving data", "$SCRATCH", "purge"]:
        assert term in description


def test_skill_contains_required_marker_strings():
    text = _skill_text()
    for marker in REQUIRED_MARKERS:
        assert marker in text


def test_required_tool_mentions_are_registered_and_present():
    text = _skill_text()
    registered = _registered_tools()
    assert set(REQUIRED_TOOLS) <= registered
    for tool in REQUIRED_TOOLS:
        assert re.search(rf"\b{re.escape(tool)}\b", text), f"missing {tool}"


def test_codex_discovery_and_allocation_reuse():
    text = _skill_text()
    assert "ALL_TOOLS" in text and "Only hosts with deferred" in text
    assert "codex mcp get nersc" in text
    assert "srun --jobid=" in text and "Skip the interview" in text
    assert 'constraint="gpu"' in text and "exclude_nodes" in text
    assert "gpu&hbm40g" in text and "gpu&hbm80g" in text
    assert "one-node step" in text and "Partial GPU use" in text
    assert "estimated_start" in text and "Refresh only the dry run" in text
    for task in ("workflow", "iterative", "standalone", "distributed_test"):
        assert f"`{task}`" in text


def test_interactive_wait_policy():
    skill = " ".join(_skill_text().split())
    assert "every granted interactive job" in skill
    assert "15 minutes" in skill and "capped by remaining walltime" in skill
    assert "interruptible host wait" in skill and "does not reset the deadline" in skill
    assert "resume approved work on the same job" in skill
    assert "Release immediately when the overall goal is complete" in skill
    assert "still-idle job" in skill and "`confirm=true`" in skill


def test_skill_bans_login_node_filesystem_scans():
    text = _skill_text()
    assert "NEVER run `du`, `df`, `find`, or other filesystem scans on a login node" in text
    assert "Directory sizes\nand quota come from `check_storage`" in text
    assert "xfer-queue job" in text


def test_tool_style_references_name_only_registered_tools():
    text = _skill_text()
    registered = _registered_tools()
    token_mentions = set(re.findall(r"\b[a-z_]+\b", text))
    assert token_mentions & registered

    backticked_calls = set(
        re.findall(r"`((?:mcp__[A-Za-z0-9_]*__)?[a-z_]+)\s*\(", text)
    )
    tool_fields = set(
        re.findall(r"\btool:\s*`?((?:mcp__[A-Za-z0-9_]*__)?[a-z_]+)`?", text)
    )
    suspicious = backticked_calls | tool_fields

    def is_registered_tool_reference(token):
        if token in registered:
            return True
        match = re.fullmatch(r"mcp__[A-Za-z0-9_]*__([a-z_]+)", token)
        return bool(match and match.group(1) in registered)

    assert not {token for token in suspicious if not is_registered_tool_reference(token)}


def test_fastmcp_server_exposes_instructions():
    from nersc_mcp import server

    assert server.app.instructions == server.NERSC_SERVER_INSTRUCTIONS
    assert "one batched ToolSearch call" in server.app.instructions
    assert "15 minutes within remaining walltime" in server.app.instructions
    assert "Never run du, df, find" in server.app.instructions
