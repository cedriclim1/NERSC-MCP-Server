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

from ddp_pilot import BIN, ROOT
from perlmutter_score import grade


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


def stage(out, root, label, config, job, index):
    spec = importlib.util.spec_from_file_location(label, root / "scripts/ddp_pilot.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    base = out / label
    base.mkdir()
    config = dict(config, cache_pilot=True, question_first=label == "early",
                  common=f"Trial group {job}{index}.\n" + config["common"])
    sha = subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True).strip()
    metadata = dict(config=config, root=str(root), sha=sha, job=job, out=str(base))
    (base / "run.json").write_text(json.dumps(metadata, indent=2))
    runner.prepare_runtime(base)
    return runner, base, config


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--config", type=Path, default=BIN / "aobench_pilot.json")
    compare = parser.add_mutually_exclusive_group()
    compare.add_argument("--order-control", action="store_true")
    compare.add_argument("--baseline", type=Path, nargs="+", metavar="ROOT")
    args = parser.parse_args()
    job = os.getenv("SLURM_JOB_ID")
    if not job or os.uname().nodename.startswith("login"):
        parser.error("requires a compute allocation")
    config = json.loads(args.config.read_text())
    config["models"] = {k: config["models"][k] for k in ("codex", "claude")}
    roots = {"candidate": ROOT}
    if args.order_control:
        roots["early"] = ROOT
    for i, root in enumerate(args.baseline or []):
        roots["baseline" if i == 0 else f"baseline{i + 1}"] = root.resolve()
    out = args.out.resolve()
    runs = {label: stage(out, root, label, config, job, i)
            for i, (label, root) in enumerate(roots.items())}
    rng = random.Random(config["seed"])
    batches = {}
    for phase, keys in phases(config["tasks"], rng).items():
        rep = 2 if phase == "replay" else 1
        batches[phase] = [(label, f"{client}-{key}-D-{rep}") for key in keys
                          for client in config["models"] for label in rng.sample(list(roots), len(roots))]
    (out / "order.json").write_text(json.dumps(batches))

    def run(pair):
        label, name = pair
        runner, base, settings = runs[label]
        runner.trial(base, settings, name)
        folder = base / name
        row = grade(folder, settings["cases"])
        trace = [json.loads(line) for line in (folder / "trace.jsonl").read_text().splitlines()]
        digest = hashlib.sha256((folder / "prompt").read_bytes()).hexdigest()
        return dict(row, version=label, prompt_hash=digest, **usage(row, trace))

    with (out / "results.csv").open("x") as log, ThreadPoolExecutor(max_workers=3) as pool:
        writer = None
        for phase, batch in batches.items():
            for row in pool.map(run, batch):
                row["phase"] = phase
                if writer is None:
                    writer = csv.DictWriter(log, fieldnames=list(row))
                    writer.writeheader()
                writer.writerow(row)
                log.flush()
                print(phase, row["version"], row["name"], row["passed"], flush=True)


if __name__ == "__main__":
    main()
