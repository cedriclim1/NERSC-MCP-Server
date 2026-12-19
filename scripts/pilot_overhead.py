"""Count server payloads offline with a common reference tokenizer."""

import argparse
import asyncio
import csv
import json
import os
from pathlib import Path


def reply_tokens(folder, row, encode):
    """Count each returned text block once and reconcile against the server audit."""
    path = folder / "events/responses.jsonl"
    lines = path.read_text().splitlines() if path.exists() else []
    parts = [part for line in lines for part in json.loads(line)]
    if (len(lines) != int(row["server_calls"])
            or sum(len(p.encode()) for p in parts) != int(row["response_bytes"] or 0)):
        raise ValueError(f"response audit mismatch for {folder}")
    return sum(len(encode(p)) for p in parts)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if not os.getenv("SLURM_JOB_ID") or os.uname().nodename.startswith("login"):
        parser.error("requires a compute allocation")

    import tiktoken
    from nersc_mcp.server import app

    encode = tiktoken.get_encoding("o200k_base").encode_ordinary
    tools = [t.model_dump(mode="json", by_alias=True, exclude_none=True)
             for t in asyncio.run(app.list_tools())]
    catalog = json.dumps(tools, ensure_ascii=False, separators=(",", ":"))
    print("o200k_base", "tools", len(tools), "catalog", len(encode(catalog)),
          "instructions", len(encode(app.instructions)))
    with (args.out / "results.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        folder = args.out / row["version"] / row["name"]
        row["reply_o200k"] = reply_tokens(folder, row, encode)
        row["prompt_o200k"] = len(encode((folder / "prompt").read_text()))
    with (args.out / "payloads.csv").open("x") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
