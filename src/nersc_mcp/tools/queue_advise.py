"""Recommend a QOS and estimate cost from local policy tables (DESIGN.md §4.6)."""

from __future__ import annotations

from math import ceil

from .. import knowledge
from ..util import err, result

TASKS = ("standalone", "distributed_test", "workflow", "iterative", "test", "production")


def queue_advise(nodes: int, time_minutes: int, gpus: int = 0,
                 interactive: bool = False, task: str | None = None) -> dict:
    nodes = int(nodes)
    time_minutes = int(time_minutes)
    if nodes < 1 or (time_minutes < 1 and not (task == "iterative" and time_minutes == 0)):
        return err("bad_args", "nodes and time_minutes must be >= 1")

    warnings, hints = [], []
    partition = "gpu" if gpus > 0 else "cpu"
    debug_q = knowledge.QOS["debug"]
    inter_q = knowledge.QOS["interactive"]
    preempt_q = knowledge.QOS["preempt"]

    if task is not None and task not in TASKS:
        return err("bad_args", f"task must be one of {', '.join(TASKS)}")
    if task in ("test", "production"):
        if interactive:
            return err("bad_args", f"{task} is a batch task. Use workflow for hands-on work.")
        if task == "test":
            time_minutes += ceil(time_minutes / 4)
        hints.append("Preview the batch job and obtain approval before submitting.")
    elif task is not None:
        padded = time_minutes + ceil(time_minutes / 4)
        debug_fit = padded <= debug_q["max_minutes"] and nodes <= debug_q["max_nodes"]
        interactive = not (task == "distributed_test" and debug_fit)
        if not interactive:
            time_minutes = padded
        elif task == "distributed_test" and nodes < 2:
            return err("no_fit", "Use multiple nodes for distributed testing beyond debug limits")
        elif task == "standalone" and nodes == 1 and padded <= 30:
            time_minutes = 15 if padded <= 15 else 30
        elif task == "iterative":
            time_minutes = inter_q["max_minutes"]
        else:
            time_minutes = ceil(padded / 60) * 60
        if padded > inter_q["max_minutes"] and interactive:
            warnings.append("The full task with margin exceeds one allocation. Plan a checkpoint "
                            "and review remaining work before requesting more time.")
        hints.append("Use this recommendation only for new work within approved limits. "
                     "Reuse a compatible owned job first, including for one-node analysis.")

    if interactive:
        qos = "interactive"
        if nodes > inter_q["max_nodes"]:
            return err("no_fit", f"interactive QOS caps at {inter_q['max_nodes']} nodes; "
                                 f"submit a batch job instead")
        if time_minutes > inter_q["max_minutes"]:
            warnings.append(f"interactive caps at {inter_q['max_minutes'] // 60} h — time clipped")
            time_minutes = inter_q["max_minutes"]
        hints.append("Check live start advice in the interactive submit_job dry run before allocating.")
    elif (task != "production" and time_minutes <= debug_q["max_minutes"]
          and nodes <= debug_q["max_nodes"]):
        qos = "debug"
        hints.append(f"debug fits (<= {debug_q['max_nodes']} nodes, "
                     f"<= {debug_q['max_minutes']} min) but allows only "
                     f"{debug_q['run_limit']} running jobs; for repeated test sessions "
                     "consider one reusable interactive allocation")
    else:
        qos = "regular"
        if time_minutes > knowledge.QOS[qos]["max_minutes"]:
            return err("no_fit", "no QOS allows more than "
                                 f"{knowledge.QOS[qos]['max_minutes'] // 60} h — "
                                 "checkpoint and chain jobs")
        if task == "test":
            warnings.append("Test exceeds debug limits. Reduce the test or obtain regular QOS approval.")
        if time_minutes >= preempt_q["min_minutes"] and nodes <= preempt_q["max_nodes"]:
            hints.append("preempt QOS charges factor 0.25 (GPU) / 0.5 (CPU) after the "
                         "first 2 h if your job tolerates preemption")
        if nodes == 1:
            hints.append("if you need less than a full node, shared QOS charges only "
                         "the fraction used")
        hints.append(f"premium QOS exists for urgent work but costs factor "
                     f"{knowledge.QOS['premium']['charge_factor']:.0f}x, escalating to "
                     f"4x after 20% of the allocation is spent on premium")

    factor = knowledge.QOS[qos]["charge_factor"]
    threshold = knowledge.REGULAR_DISCOUNT_NODES[partition]
    if qos == "regular" and nodes >= threshold:
        factor = knowledge.REGULAR_DISCOUNT_FACTOR
        hints.append(f"Regular QOS applies a {(1 - factor):.0%} discount from "
                     f"{threshold} {partition} nodes.")
    node_hours = nodes * time_minutes / 60.0
    return result(True, {
        "qos": qos, "partition": partition,
        "nodes": nodes, "time_minutes": time_minutes,
        "time": f"{time_minutes // 60:02d}:{time_minutes % 60:02d}:00",
        "estimated_charge_node_hours": round(node_hours * factor, 2),
        "charge_factor": factor,
        "qos_note": knowledge.QOS[qos]["note"],
    }, warnings, hints)
