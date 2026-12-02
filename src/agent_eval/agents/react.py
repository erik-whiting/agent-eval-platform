"""ReAct-style incremental reasoning and acting.

The model sees the request, available tools, and all previous observations.
It selects one tool call or a final answer each round. The runtime executes
the call through ToolGateway and feeds the result back. No upfront plan is
required. Structured actions make this variant provider-portable and auditable.
"""
import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from .base import BaseAgent


class Action(BaseModel):
    kind: Literal["tool", "finish"]
    tool: str = ""
    arguments: dict[str, Any] = Field(default_factory=dict)
    answer: str = ""


class ReActAgent(BaseAgent):
    def run(self, task, config):
        observations, decisions = [], []
        for _ in range(self.max_rounds):
            action = self.structured(
                Action,
                "Choose the next tool and arguments, or finish with an answer. "
                "Use prior observations to decide what evidence is still needed.",
                self.context(task) + "\nObservations: " +
                json.dumps(observations, default=str),
            )
            decisions.append({"kind": "action", **action.model_dump()})
            if action.kind == "finish":
                return self.response({"text": action.answer}, decisions)
            if len(self.gateway.events) >= config.max_tool_calls:
                break
            try:
                result = self.gateway.call(action.tool, action.arguments)
                observations.append({"tool": action.tool, "result": result})
            except Exception as exc:
                observations.append({"tool": action.tool, "error": str(exc)})
        return self.finish(task, observations, decisions, "budget_exhausted")
