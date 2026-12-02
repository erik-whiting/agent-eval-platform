"""Plan-and-Execute with adaptive replanning.

First the LLM decomposes the whole question into ordered subtasks. A second
model role executes one subtask at a time using a bounded ReAct executor.
After each subtask, the planner reviews the observations and can replace
the remaining plan or stop. All steps share the same gateway and budget.
"""
import json
from pydantic import BaseModel, Field

from agent_eval.core.models import AgentInput
from .base import BaseAgent
from .react import ReActAgent


class Plan(BaseModel):
    steps: list[str] = Field(default_factory=list)


class PlanAndExecuteAgent(BaseAgent):
    def run(self, task, config):
        observations, decisions = [], []
        plan = self.structured(
            Plan, "Produce an ordered list of concrete evidence-gathering "
            "subtasks. An empty list means no further computation is needed.",
            self.context(task),
        )
        decisions.append({"kind": "plan", "steps": plan.steps})
        for _ in range(self.max_rounds):
            if not plan.steps:
                return self.finish(task, observations, decisions)
            if len(self.gateway.events) >= config.max_tool_calls:
                break
            step = plan.steps[0]
            executor = ReActAgent(
                self.llm, self.gateway, self.descriptions,
                self.system_prompt + "\nExecute only the assigned subtask.",
                max_rounds=self.max_rounds,
            )
            subtask = AgentInput(task.id, step, {
                "original_question": task.prompt, "inputs": task.payload,
                "observations": observations.copy(),
            })
            result = executor.run(subtask, config)
            observations.append({"step": step, "answer": result.answer,
                                 "status": result.status})
            decisions.append({"kind": "execute", "step": step,
                              "status": result.status,
                              "decisions": result.decisions})
            if result.status != "ok":
                return self.finish(task, observations, decisions, result.status)
            plan = self.structured(
                Plan, "Revise the remaining ordered subtasks based on completed "
                "work. Return an empty list when evidence is sufficient.",
                self.context(task) + "\n" + json.dumps({
                    "completed": observations, "remaining": plan.steps[1:]
                }, default=str),
            )
            decisions.append({"kind": "replan", "steps": plan.steps})
        if not plan.steps:
            return self.finish(task, observations, decisions)
        return self.finish(task, observations, decisions, "budget_exhausted")
