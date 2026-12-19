"""ACs for queue_advise (DESIGN.md §4.6) — table boundaries."""

import pytest

from nersc_mcp.tools.queue_advise import queue_advise


@pytest.mark.parametrize("task,nodes,minutes,qos,walltime", [
    ("production", 1, 10, "regular", 10),
    ("test", 8, 24, "debug", 30),
    ("test", 9, 24, "regular", 30),
    ("test", 1, 25, "regular", 32),
    ("standalone", 1, 12, "interactive", 15),
    ("standalone", 1, 13, "interactive", 30),
    ("standalone", 1, 25, "interactive", 60),
    ("standalone", 2, 10, "interactive", 60),
    ("distributed_test", 4, 24, "debug", 30),
    ("distributed_test", 4, 25, "interactive", 60),
    ("workflow", 4, 10, "interactive", 60),
    ("workflow", 4, 48, "interactive", 60),
    ("workflow", 4, 49, "interactive", 120),
    ("workflow", 4, 120, "interactive", 180),
    ("workflow", 4, 180, "interactive", 240),
    ("iterative", 4, 0, "interactive", 240),
])
def test_task_sizing(task, nodes, minutes, qos, walltime):
    data = queue_advise(nodes, minutes, gpus=4 * nodes, task=task)["data"]
    assert data["qos"] == qos and data["time_minutes"] == walltime
    assert data["estimated_charge_node_hours"] == round(nodes * walltime / 60, 2)


def test_task_limits_and_explicit_override():
    assert not queue_advise(1, 30, task="distributed_test")["ok"]
    assert not queue_advise(4, 90, task="typo")["ok"]
    assert not queue_advise(5, 90, task="workflow")["ok"]
    assert queue_advise(4, 40, interactive=True)["data"]["time"] == "00:40:00"
    plan = queue_advise(4, 193, task="workflow")
    assert plan["data"]["time"] == "04:00:00"
    assert any("checkpoint" in warning for warning in plan["warnings"])


def test_small_short_job_gets_debug():
    res = queue_advise(nodes=2, time_minutes=20)
    assert res["ok"] and res["data"]["qos"] == "debug"


def test_over_30min_leaves_debug():
    res = queue_advise(nodes=2, time_minutes=31)
    assert res["data"]["qos"] == "regular"


def test_nine_nodes_leaves_debug():
    res = queue_advise(nodes=9, time_minutes=10)
    assert res["data"]["qos"] == "regular"


def test_interactive_flag():
    res = queue_advise(nodes=2, time_minutes=60, gpus=4, interactive=True)
    assert res["data"]["qos"] == "interactive"


def test_interactive_over_4_nodes_refused():
    res = queue_advise(nodes=5, time_minutes=60, interactive=True)
    assert not res["ok"]


def test_over_48h_refused():
    res = queue_advise(nodes=4, time_minutes=48 * 60 + 1)
    assert not res["ok"]


@pytest.mark.parametrize("nodes,gpus,factor,charge", [
    (127, 508, 1.0, 254), (128, 512, 0.75, 192), (129, 129, 0.75, 193.5),
    (255, 0, 1.0, 510), (256, 0, 0.75, 384), (257, 0, 0.75, 385.5),
])
@pytest.mark.parametrize("task", [None, "production"])
def test_regular_charge(nodes, gpus, factor, charge, task):
    res = queue_advise(nodes, 120, gpus=gpus, task=task)
    assert res["data"]["charge_factor"] == factor
    assert res["data"]["estimated_charge_node_hours"] == charge
    assert any("25% discount" in h for h in res["hints"]) == (factor == 0.75)
    if nodes > 128:
        assert not any("preempt" in h for h in res["hints"])


def test_batch_intent_is_explicit():
    assert not queue_advise(1, 10, interactive=True, task="production")["ok"]
    assert not queue_advise(1, 10, interactive=True, task="test")["ok"]
    assert queue_advise(1, 25, task="test")["warnings"]
    assert queue_advise(1, 48 * 60, task="production")["ok"]
    assert not queue_advise(1, 48 * 60, task="test")["ok"]


def test_long_job_preempt_hint():
    res = queue_advise(nodes=4, time_minutes=180, gpus=16)
    assert any("preempt" in h for h in res["hints"])


def test_charge_math():
    res = queue_advise(nodes=10, time_minutes=120)
    assert res["data"]["estimated_charge_node_hours"] == 20.0


def test_single_node_gets_shared_hint():
    res = queue_advise(nodes=1, time_minutes=120)
    assert any("shared" in h for h in res["hints"])


def test_regular_mentions_premium_escalation():
    res = queue_advise(nodes=4, time_minutes=120)
    assert any("premium" in h and "4x" in h for h in res["hints"])
