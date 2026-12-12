"""Agent base class.

An agent is a specialised unit with a declared output contract. It receives
validated inputs from the orchestrator (never from another agent directly),
does one job, and returns a validated pydantic object. Agents may post
messages (warnings, findings, correction requests) to the run's message log
through `ctx.post`.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, ClassVar, Dict, Optional, Type

from pydantic import BaseModel

from ..llm.provider import LLMProvider


@dataclass
class AgentContext:
    run_id: str
    task_id: str
    llm: LLMProvider
    candidate_id: Optional[str] = None
    hints: Dict[str, Any] = field(default_factory=dict)
    attempt: int = 1
    _post: Optional[Callable[..., Awaitable[None]]] = None

    async def post(self, kind: str, payload_type: str, payload: Dict[str, Any], recipient: str = "orchestrator") -> None:
        if self._post:
            try:
                await self._post(self.task_id, kind=kind, payload_type=payload_type, payload=payload, recipient=recipient)
            except Exception:  # noqa: BLE001 - messaging must never fail the agent's work
                import logging

                logging.getLogger("ascend.agents").exception("ctx.post failed")


class Agent(ABC):
    name: ClassVar[str]
    title: ClassVar[str]
    description: ClassVar[str]
    output_type: ClassVar[Type[BaseModel]]
    uses_llm: ClassVar[bool] = False

    @abstractmethod
    async def run(self, ctx: AgentContext, **inputs: Any) -> BaseModel:  # pragma: no cover - interface
        ...

    def summarize(self, output: BaseModel) -> str:
        """One-line human summary of an output for the execution timeline."""
        return type(output).__name__

    @classmethod
    def card(cls) -> Dict[str, Any]:
        return {
            "name": cls.name,
            "title": cls.title,
            "description": cls.description,
            "output": cls.output_type.__name__,
            "uses_llm": cls.uses_llm,
        }
