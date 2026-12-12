"""Orchestrator behaviour: parallelism, dependencies, retries, timeouts,
contract validation, caching and the QA correction loop."""
import asyncio
import time

import pytest
from pydantic import BaseModel

from app.agents.base import Agent, AgentContext
from app.llm.provider import NullProvider
from app.orchestrator.engine import Correction, Orchestrator, TaskSpec


class Num(BaseModel):
    value: int


class Other(BaseModel):
    x: int


class SleepAgent(Agent):
    name = "sleep"
    title = "Sleep"
    description = "sleeps then returns"
    output_type = Num

    def __init__(self, delay=0.2, value=1):
        self.delay, self.value = delay, value

    async def run(self, ctx: AgentContext, **inputs):
        await asyncio.sleep(self.delay)
        return Num(value=self.value + sum(v.value for v in inputs.values() if isinstance(v, Num)))


class FlakyAgent(Agent):
    name = "flaky"
    title = "Flaky"
    description = "fails the first n attempts"
    output_type = Num

    def __init__(self, fails):
        self.fails = fails
        self.calls = 0

    async def run(self, ctx, **inputs):
        self.calls += 1
        if self.calls <= self.fails:
            raise RuntimeError("transient")
        return Num(value=ctx.attempt)


class WrongTypeAgent(Agent):
    name = "wrong"
    title = "Wrong"
    description = "returns the wrong contract"
    output_type = Num

    async def run(self, ctx, **inputs):
        return Other(x=1)


class HintAgent(Agent):
    name = "hint"
    title = "Hint"
    description = "value depends on hints"
    output_type = Num

    async def run(self, ctx, **inputs):
        return Num(value=99 if ctx.hints.get("fix") else 1)


class CheckAgent(Agent):
    name = "check"
    title = "Check"
    description = "QA"
    output_type = Num

    async def run(self, ctx, target):
        return Num(value=target.value)


def orch(**kw):
    return Orchestrator("run-test", NullProvider(), retries=kw.pop("retries", 2), timeout_s=kw.pop("timeout_s", 5), **kw)


def test_independent_tasks_run_in_parallel():
    o = orch()
    for i in range(6):
        o.add(TaskSpec(f"t{i}", SleepAgent(0.3), lambda out: {}))
    t0 = time.perf_counter()
    asyncio.run(o.execute())
    elapsed = time.perf_counter() - t0
    assert all(r.status == "succeeded" for r in o.records.values())
    assert elapsed < 1.0, f"6 x 0.3s tasks took {elapsed:.2f}s - not parallel"


def test_dependencies_respected_and_outputs_flow():
    o = orch()
    o.add(TaskSpec("a", SleepAgent(0.05, 1), lambda out: {}))
    o.add(TaskSpec("b", SleepAgent(0.05, 10), lambda out: {"a": out["a"]}, deps=["a"]))
    asyncio.run(o.execute())
    assert o.outputs["b"].value == 11
    assert o.records["b"].started_at >= o.records["a"].finished_at


def test_retry_then_success():
    o = orch(retries=2)
    agent = FlakyAgent(fails=2)
    o.add(TaskSpec("f", agent, lambda out: {}))
    asyncio.run(o.execute())
    assert o.records["f"].status == "succeeded"
    assert o.records["f"].attempts == 3
    assert any(e.type == "task_retry" for e in o.events)


def test_failure_skips_hard_dependents_but_not_soft():
    o = orch(retries=0)
    o.add(TaskSpec("bad", FlakyAgent(fails=5), lambda out: {}))
    o.add(TaskSpec("hard", SleepAgent(0.01), lambda out: {"x": out["bad"]}, deps=["bad"]))
    o.add(TaskSpec("soft", SleepAgent(0.01), lambda out: {k: v for k, v in out.items() if k == "bad"}, soft_deps=["bad"]))
    asyncio.run(o.execute())
    assert o.records["bad"].status == "failed"
    assert o.records["hard"].status == "skipped"
    assert o.records["soft"].status == "succeeded"


def test_timeout_is_enforced():
    o = orch(retries=0, timeout_s=0.1)
    o.add(TaskSpec("slow", SleepAgent(1.0), lambda out: {}))
    asyncio.run(o.execute())
    assert o.records["slow"].status == "failed"
    assert "Timeout" in o.records["slow"].error


def test_output_contract_validation():
    o = orch(retries=0)
    o.add(TaskSpec("w", WrongTypeAgent(), lambda out: {}))
    asyncio.run(o.execute())
    assert o.records["w"].status == "failed"
    assert "expected Num" in o.records["w"].error


def test_cache_hit_skips_agent():
    store = {"k1": Num(value=42)}
    o = orch(cache_get=store.get, cache_put=store.__setitem__)
    o.add(TaskSpec("c", SleepAgent(5), lambda out: {}, cache_key="k1"))
    asyncio.run(o.execute())
    assert o.records["c"].status == "cached"
    assert o.outputs["c"].value == 42


def test_qa_correction_reruns_target_before_downstream():
    o = orch()
    o.add(TaskSpec("extract", HintAgent(), lambda out: {}))
    o.add(
        TaskSpec(
            "qa",
            CheckAgent(),
            lambda out: {"target": out["extract"]},
            deps=["extract"],
            correction=lambda qa: Correction("extract", {"fix": True}, "value too low") if qa.value < 50 else None,
        )
    )
    o.add(TaskSpec("down", SleepAgent(0.01, 0), lambda out: {"e": out["extract"]}, deps=["qa"]))
    asyncio.run(o.execute())
    assert o.outputs["extract"].value == 99
    assert o.outputs["qa"].value == 99
    assert o.outputs["down"].value == 99, "downstream must see the corrected output"
    assert any(e.type == "qa_correction" for e in o.events)
    assert any(m.kind == "correction" for m in o.messages)


def test_unknown_dependency_rejected():
    o = orch()
    with pytest.raises(ValueError):
        o.add(TaskSpec("x", SleepAgent(), lambda out: {}, deps=["nope"]))
