"""Compare cache reuse in the isolated, guided 16-question read pilot."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import subprocess
from threading import Lock

from ddp_pilot import BIN, ROOT, sandbox
from perlmutter_score import grade

CLIENT_PROFILES = {"default": "A", "minimal": "A", "mcp": "C", "guided": "D"}
DEFAULT_PROFILES = {"shell": "A", "server": "C", "short": "D", "skill": "D"}
ROUTED_PROFILES = {"shell": "A", "server": "C", "routed": "D"}


def check_site_guard(out, client):
    """Check the site configuration and feed an inert test payload to its guard."""
    guard = "/global/common/software/nersc/agents/hooks/nersc_filesystem_guard.py"
    path = ("/etc/codex/requirements.toml" if client == "codex"
            else "/etc/claude-code/managed-settings.json")
    work = out / (client + "-guard")
    work.mkdir()
    events = work / "events"
    events.mkdir()
    cmd = sandbox(work, events, 2, client, operations=True)
    config = subprocess.check_output(cmd + ["/usr/bin/cat", path], text=True, timeout=15)
    if not all(marker in config for marker in (guard, "PreToolUse", "Bash")):
        raise RuntimeError(f"{client} missing managed filesystem guard")
    payload = dict(hook_event_name="PreToolUse", tool_name="Bash", cwd="/work",
                   tool_input={"command": "find /"})
    result = subprocess.check_output(cmd + ["/usr/bin/python3", guard],
                                     input=json.dumps(payload), text=True, timeout=15)
    if json.loads(result)["hookSpecificOutput"]["permissionDecision"] != "deny":
        raise RuntimeError(f"{client} filesystem guard did not deny test payload")
    print(client, "managed filesystem guard verified", flush=True)


def phases(tasks, rng):
    """Separate initial exposure, immediate replay, new texts and alternate records."""
    first = "delay0"
    seen = {tasks[first]}
    changed, twins = [], []
    for key, prompt in tasks.items():
        if key != first:
            (twins if prompt in seen else changed).append(key)
            seen.add(prompt)
    rng.shuffle(changed)
    rng.shuffle(twins)
    return {"first": [first], "replay": [first], "changed": changed, "twin": twins}


def usage(row, trace):
    """Keep cache reads inside total input exactly once for each provider."""
    first = next((t["message"]["usage"] for t in trace
                  if t.get("type") == "assistant" and "usage" in t.get("message", {})), {})
    reads = row["cached"]
    parts = [row["input"]]
    if row["client"] == "claude":
        parts.extend([reads, row["cache_write"]])
    inputs = sum(parts) if None not in parts else None
    fresh = inputs - reads if None not in (inputs, reads) else None
    return dict(first_reads=first.get("cache_read_input_tokens"),
                first_writes=first.get("cache_creation_input_tokens"),
                total_input=inputs, new_input=fresh)


def packaging_batches(tasks, rng):
    """Reverse task order and the first condition per question on pass two."""
    groups = phases(tasks, rng)
    for block in (1, 2):
        for phase, keys in groups.items():
            rep = 2 if phase == "replay" else 1
            batch = []
            for pos in (range(len(keys)) if block == 1 else reversed(range(len(keys)))):
                for i, client in enumerate(("codex", "claude")):
                    order = ("inline", "split")
                    if (pos + i + block) % 2 == 0:
                        order = order[::-1]
                    for mode in order:
                        batch.append((f"{mode}{block}", f"{client}-{keys[pos]}-D-{rep}"))
            yield f"{block}-{phase}", batch


def client_batches(tasks, rng, block, profiles=CLIENT_PROFILES):
    """Rotate conditions within each question, reversing both orders on pass two."""
    for phase, keys in phases(tasks, rng).items():
        rep = 2 if phase == "replay" else 1
        batch = []
        for pos in (range(len(keys)) if block == 1 else reversed(range(len(keys)))):
            labels = list(profiles)
            shift = pos % len(labels)
            labels = labels[shift:] + labels[:shift]
            if block == 2:
                labels.reverse()
            for label in labels:
                for client in ("codex", "claude"):
                    batch.append((label, f"{client}-{keys[pos]}-{profiles[label]}-{rep}"))
        yield phase, batch


def stage(out, root, label, config, job, index):
    spec = importlib.util.spec_from_file_location(label, root / "scripts/ddp_pilot.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    base = out / label
    base.mkdir()
    if label.startswith(("inline", "split")):
        index = label[-1]
        config = dict(config, split_instructions=label.startswith("split"))
    if label in CLIENT_PROFILES or label in DEFAULT_PROFILES or label in ROUTED_PROFILES:
        index = config["client_pass"]
        config = dict(config, client_profile=label)
    config = dict(config, cache_pilot=True, question_first=label == "early",
                  common=f"Trial group {job}{index}.\n" + config["common"])
    sha = subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True).strip()
    metadata = dict(config=config, root=str(root), sha=sha, job=job, out=str(base))
    (base / "run.json").write_text(json.dumps(metadata, indent=2))
    if label not in ("default", "minimal", "shell"):
        runner.prepare_runtime(base)
    return runner, base, config


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--config", type=Path, default=BIN / "aobench_pilot.json")
    compare = parser.add_mutually_exclusive_group()
    compare.add_argument("--order-control", action="store_true")
    compare.add_argument("--packaging", action="store_true")
    compare.add_argument("--client-pass", type=int, choices=(1, 2))
    compare.add_argument("--default-pass", type=int, choices=(1, 2))
    compare.add_argument("--routed-pass", type=int, choices=(1, 2))
    compare.add_argument("--baseline", type=Path, nargs="+", metavar="ROOT")
    args = parser.parse_args()
    job = os.getenv("SLURM_JOB_ID")
    if not job or os.uname().nodename.startswith("login"):
        parser.error("requires a compute allocation")
    config = json.loads(args.config.read_text())
    config["models"] = {k: config["models"][k] for k in ("codex", "claude")}
    roots = {"candidate": ROOT}
    block = args.default_pass or args.client_pass or args.routed_pass
    if block:
        profiles = DEFAULT_PROFILES if args.default_pass else CLIENT_PROFILES
        if args.routed_pass:
            profiles = ROUTED_PROFILES
        config["client_pass"] = block
        roots = dict.fromkeys(profiles, ROOT)
    if args.packaging:
        roots = {f"{mode}{n}": ROOT for n in (1, 2) for mode in ("inline", "split")}
    if args.order_control:
        roots["early"] = ROOT
    for i, root in enumerate(args.baseline or []):
        roots["baseline" if i == 0 else f"baseline{i + 1}"] = root.resolve()
    out = args.out.resolve()
    if block:
        for client in config["models"]:
            check_site_guard(out, client)
    runs = {label: stage(out, root, label, config, job, i)
            for i, (label, root) in enumerate(roots.items())}
    rng = random.Random(config["seed"])
    if block:
        batches = dict(client_batches(config["tasks"], rng, block, profiles))
    elif args.packaging:
        batches = dict(packaging_batches(config["tasks"], rng))
    else:
        batches = {}
        for phase, keys in phases(config["tasks"], rng).items():
            rep = 2 if phase == "replay" else 1
            batches[phase] = [(label, f"{client}-{key}-D-{rep}") for key in keys
                              for client in config["models"] for label in rng.sample(list(roots), len(roots))]
    (out / "order.json").write_text(json.dumps(batches))
    locks = {(label, client): Lock() for label in roots for client in config["models"]}

    def run(pair):
        label, name = pair
        runner, base, settings = runs[label]
        with locks[label, name.split("-")[0]]:
            runner.trial(base, settings, name)
        folder = base / name
        row = grade(folder, settings["cases"])
        trace = [json.loads(line) for line in (folder / "trace.jsonl").read_text().splitlines()]
        prompt = (folder / "prompt").read_bytes()
        if block:
            init = next((t for t in trace if t.get("subtype") == "init"), {})
            tools = init.get("tools")
            row["builtin_count"] = (sum(not t.startswith("mcp__") for t in tools)
                                    if tools is not None else None)
            row["skill_count"] = len(init["skills"]) if "skills" in init else None
            row["mcp_count"] = (sum(t.startswith("mcp__nersc__") for t in tools)
                                if tools is not None else None)
            row["pass_number"] = block
            row["prompt_bytes"] = len(prompt)
        if args.packaging:
            row["user_hash"] = hashlib.sha256(prompt).hexdigest()
            if settings["split_instructions"]:
                prompt = (folder / "instructions").read_bytes() + b"\n" + prompt
            shared = prompt.removesuffix(b"\n" + settings["tasks"][row["task"]].encode())
            row["shared_hash"] = hashlib.sha256(shared).hexdigest()
        digest = hashlib.sha256(prompt).hexdigest()
        return dict(row, version=label, prompt_hash=digest, **usage(row, trace))

    with (out / "results.csv").open("x") as log, ThreadPoolExecutor(max_workers=3) as pool:
        writer = None
        for phase, batch in batches.items():
            for row in pool.map(run, batch):
                row["phase"] = phase.split("-")[-1]
                if writer is None:
                    writer = csv.DictWriter(log, fieldnames=list(row))
                    writer.writeheader()
                writer.writerow(row)
                log.flush()
                print(phase, row["version"], row["name"], row["passed"], flush=True)


if __name__ == "__main__":
    main()
