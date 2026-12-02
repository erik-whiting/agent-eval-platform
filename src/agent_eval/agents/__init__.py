"""Experimental LLM orchestration strategies (optional integration dependencies)."""

from .react import ReActAgent
from .plan_and_execute import PlanAndExecuteAgent
from .dynamic_dag import DynamicDAGAgent

ARCHITECTURES = {
    "react": ReActAgent,
    "plan_and_execute": PlanAndExecuteAgent,
    "dynamic_dag": DynamicDAGAgent,
}


def create_agent(architecture, **kwargs):
    """Select an orchestration strategy without changing the model or tools."""
    return ARCHITECTURES[architecture](**kwargs)
