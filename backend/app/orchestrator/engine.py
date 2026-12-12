"""Central orchestrator: a deterministic DAG executor for agent tasks.

Responsibilities
  * task registration with explicit dependencies (hard and soft)
  * maximal safe parallelism (a task starts the moment its dependencies finish)
  * bounded concurrency, per-task timeouts, retries with exponential backoff
  * output contract validation (every output is re-validated against the
    agent's declared pydantic model before anyone may consume it)
  * result caching (e.g. a resume already extracted is reused on re-ranking)
  * QA-driven correction: a QA task may ask for its target to be re-run once
    with a hint; downstream tasks only ever see the corrected output
  * an append-only event stream + agent message log for tracing and the UI

Dependencies are "hard" (failure => this task is skipped) or "soft" (failure
=> this task still runs, the failed input is simply absent). Ranking, for
example, soft-depends on every candidate so one unreadable resume does not
block the whole evaluation.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional

from pydantic import BaseModel, ValidationError

from ..agents.base import Agent, AgentContext
from ..llm.provider import LLMProvider
from ..schemas.agents import AgentMessage, RunEvent, TaskRecord

log = logging.getLogger("ascend.orchestrator")

InputBuilder = Callable[[Dict[str, Any]], Dict[str, Any]]
EventSink = Callable[[RunEvent], Awaitable[None]]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass
class Correction:
    """Returned (inside a QA output) to ask the orchestrator to re-run a task."""

    target_task_id: str
    hints: Dict[str, Any]
    reason: str


@dataclass
class TaskSpec:
    task_id: str
    agent: Agent
    build_inputs: InputBuilder
    deps: List[str] = field(default_factory=list)
    soft_deps: List[str] = field(default_factory=list)
    candidate_id: Optional[str] = None
    cache_key: Optional[str] = None
    # for QA tasks: given the QA output, optionally request a correction
    correction: Optional[Callable[[BaseModel], Optional[Correction]]] = None
    timeout_s: Optional[float] = None


class TaskFailed(Exception):
    pass


class Orchestrator:
    def __init__(
        self,
        run_id: str,
        llm: LLMProvider,
        *,
        max_concurrency: int = 8,
        timeout_s: float = 180.0,
        retries: int = 2,
        sink: Optional[EventSink] = None,
        cache_get: Optional[Callable[[str], Optional[BaseModel]]] = None,
        cache_put: Optional[Callable[[str, BaseModel], None]] = None,
    ) -> None:
        self.run_id = run_id
        self.llm = llm
        self.max_concurrency = max_concurrency
        self.timeout_s = timeout_s
        self.retries = retries
        self.sink = sink
        self.cache_get = cache_get
        self.cache_put = cache_put
        self.specs: Dict[str, TaskSpec] = {}
        self.records: Dict[str, TaskRecord] = {}
        self.outputs: Dict[str, BaseModel] = {}
        self.messages: List[AgentMessage] = []
        self.events: List[RunEvent] = []
        self._seq = 0
        self._sem = asyncio.Semaphore(max_concurrency)
        self._corrected: set[str] = set()

    # ------------------------------------------------------------ registration
    def add(self, spec: TaskSpec) -> None:
        if spec.task_id in self.specs:
            raise ValueError(f"duplicate task {spec.task_id}")
        for d in spec.deps + spec.soft_deps:
            if d not in self.specs:
                raise ValueError(f"{spec.task_id} depends on unknown task {d} (register dependencies first)")
        self.specs[spec.task_id] = spec
        self.records[spec.task_id] = TaskRecord(
            task_id=spec.task_id,
            agent=spec.agent.name,
            candidate_id=spec.candidate_id,
            depends_on=spec.deps + spec.soft_deps,
        )

    # ------------------------------------------------------------------ events
    async def emit(self, type_: str, task_id: Optional[str] = None, detail: Optional[str] = None, **data: Any) -> None:
        self._seq += 1
        rec = self.records.get(task_id) if task_id else None
        ev = RunEvent(
            seq=self._seq,
            run_id=self.run_id,
            ts=now_iso(),
            type=type_,  # type: ignore[arg-type]
            task_id=task_id,
            agent=rec.agent if rec else None,
            candidate_id=rec.candidate_id if rec else None,
            detail=detail,
            data=data,
        )
        self.events.append(ev)
        if self.sink:
            try:
                await self.sink(ev)
            except Exception:  # noqa: BLE001 - tracing must never break a run
                log.exception("event sink failed")

    async def post(self, task_id: str, *, kind: str, payload_type: str, payload: Dict[str, Any], recipient: str) -> None:
        rec = self.records[task_id]
        msg = AgentMessage(
            message_id=uuid.uuid4().hex[:12],
            run_id=self.run_id,
            task_id=task_id,
            sender=rec.agent if kind != "task" else "orchestrator",
            recipient=recipient if kind != "task" else rec.agent,
            kind=kind,  # type: ignore[arg-type]
            payload_type=payload_type,
            payload=payload,
            created_at=now_iso(),
        )
        self.messages.append(msg)
        await self.emit("message", task_id, f"{msg.sender} → {msg.recipient}: {payload_type}", kind=kind)

    # --------------------------------------------------------------- execution
    async def execute(self) -> Dict[str, TaskRecord]:
        await self.emit("run_started", detail=f"{len(self.specs)} tasks")
        pending = dict(self.specs)
        running: Dict[str, asyncio.Task] = {}

        def state(tid: str) -> str:
            # a task still in flight (e.g. a QA task driving a correction) is never "done"
            return "running" if tid in running else self.records[tid].status

        while pending or running:
            # schedule every task whose dependencies are resolved
            for tid, spec in list(pending.items()):
                hard = [state(d) for d in spec.deps]
                soft = [state(d) for d in spec.soft_deps]
                if any(s in ("failed", "skipped") for s in hard):
                    del pending[tid]
                    rec = self.records[tid]
                    rec.status = "skipped"
                    rec.error = "dependency failed: " + ", ".join(d for d in spec.deps if state(d) in ("failed", "skipped"))
                    await self.emit("task_skipped", tid, rec.error)
                    continue
                if all(s in ("succeeded", "cached") for s in hard) and all(
                    s in ("succeeded", "cached", "failed", "skipped") for s in soft
                ):
                    del pending[tid]
                    running[tid] = asyncio.create_task(self._run_task(spec))
            if not running:
                if pending:  # unreachable for a valid DAG; guard against deadlock
                    for tid in pending:
                        self.records[tid].status = "skipped"
                        self.records[tid].error = "unschedulable"
                    pending.clear()
                break
            done, _ = await asyncio.wait(running.values(), return_when=asyncio.FIRST_COMPLETED)
            for tid in [t for t, fut in running.items() if fut in done]:
                fut = running.pop(tid)
                exc = fut.exception()
                if exc is not None:  # _run_task records its own failures; this is a bug guard
                    self.records[tid].status = "failed"
                    self.records[tid].error = f"internal: {exc!r}"
                    await self.emit("task_failed", tid, self.records[tid].error)
        ok = sum(1 for r in self.records.values() if r.status in ("succeeded", "cached"))
        await self.emit("run_finished", detail=f"{ok}/{len(self.records)} tasks succeeded")
        return self.records

    async def _run_task(self, spec: TaskSpec, hints: Optional[Dict[str, Any]] = None, is_correction: bool = False) -> None:
        rec = self.records[spec.task_id]
        # cache
        if spec.cache_key and self.cache_get and not is_correction:
            cached = self.cache_get(spec.cache_key)
            if cached is not None:
                self.outputs[spec.task_id] = cached
                rec.status = "cached"
                rec.output_type = type(cached).__name__
                rec.summary = spec.agent.summarize(cached)
                rec.started_at = rec.finished_at = now_iso()
                rec.duration_ms = 0
                await self.emit("task_cached", spec.task_id, rec.summary)
                return
        try:
            inputs = spec.build_inputs(self.outputs)
        except Exception as e:  # noqa: BLE001
            rec.status = "failed"
            rec.error = f"input assembly failed: {e}"
            await self.emit("task_failed", spec.task_id, rec.error)
            return

        async with self._sem:
            rec.status = "running"
            rec.started_at = now_iso()
            t0 = time.perf_counter()
            await self.emit("task_started", spec.task_id, spec.agent.title + (" (correction)" if is_correction else ""))
            await self.post(
                spec.task_id,
                kind="task",
                payload_type="TaskAssignment",
                payload={"inputs": sorted(inputs.keys()), "hints": hints or {}},
                recipient=spec.agent.name,
            )
            last_err = None
            for attempt in range(1, self.retries + 2):
                rec.attempts = attempt
                ctx = AgentContext(
                    run_id=self.run_id,
                    task_id=spec.task_id,
                    llm=self.llm,
                    candidate_id=spec.candidate_id,
                    hints=dict(hints or {}),
                    attempt=attempt,
                    _post=self.post,
                )
                try:
                    out = await asyncio.wait_for(spec.agent.run(ctx, **inputs), timeout=spec.timeout_s or self.timeout_s)
                    out = self._validate(spec.agent, out)
                    break
                except (asyncio.TimeoutError, TaskFailed, ValidationError, ValueError, KeyError, TypeError, RuntimeError) as e:
                    last_err = f"{type(e).__name__}: {e}"
                    if attempt <= self.retries:
                        await self.emit("task_retry", spec.task_id, f"attempt {attempt} failed: {last_err[:200]}", attempt=attempt)
                        await asyncio.sleep(min(0.25 * 2 ** (attempt - 1), 2.0))
            else:
                rec.status = "failed"
                rec.error = last_err
                rec.finished_at = now_iso()
                rec.duration_ms = int((time.perf_counter() - t0) * 1000)
                await self.post(spec.task_id, kind="error", payload_type="TaskError", payload={"error": last_err}, recipient="orchestrator")
                await self.emit("task_failed", spec.task_id, last_err)
                return

            self.outputs[spec.task_id] = out
            rec.status = "succeeded"
            rec.error = None
            rec.output_type = type(out).__name__
            rec.summary = spec.agent.summarize(out)
            rec.finished_at = now_iso()
            rec.duration_ms = int((time.perf_counter() - t0) * 1000)
            await self.post(
                spec.task_id,
                kind="result",
                payload_type=rec.output_type,
                payload={"summary": rec.summary},
                recipient="orchestrator",
            )
            await self.emit("task_succeeded", spec.task_id, rec.summary, duration_ms=rec.duration_ms)
            if spec.cache_key and self.cache_put:
                try:
                    self.cache_put(spec.cache_key, out)
                except Exception:  # noqa: BLE001
                    log.exception("cache put failed")

        # QA correction loop (outside the semaphore to avoid self-deadlock)
        if spec.correction and not is_correction:
            corr = spec.correction(out)
            if corr and corr.target_task_id in self.specs and corr.target_task_id not in self._corrected:
                self._corrected.add(corr.target_task_id)
                await self.post(
                    spec.task_id,
                    kind="correction",
                    payload_type="CorrectionRequest",
                    payload={"target": corr.target_task_id, "hints": corr.hints, "reason": corr.reason},
                    recipient=self.specs[corr.target_task_id].agent.name,
                )
                await self.emit("qa_correction", spec.task_id, corr.reason, target=corr.target_task_id)
                target = self.specs[corr.target_task_id]
                before = self.outputs.get(corr.target_task_id)
                await self._run_task(target, hints=corr.hints, is_correction=True)
                if self.records[corr.target_task_id].status != "succeeded" and before is not None:
                    # correction failed: keep the original output, mark as succeeded again
                    self.outputs[corr.target_task_id] = before
                    self.records[corr.target_task_id].status = "succeeded"
                # re-run QA on the corrected output (no further corrections)
                await self._run_task(spec, is_correction=True)

    @staticmethod
    def _validate(agent: Agent, out: Any) -> BaseModel:
        if not isinstance(out, agent.output_type):
            raise TaskFailed(f"{agent.name} returned {type(out).__name__}, expected {agent.output_type.__name__}")
        # round-trip through the contract to enforce every validator
        return agent.output_type.model_validate(out.model_dump(mode="python"))
