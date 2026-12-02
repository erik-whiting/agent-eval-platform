"""Dynamic DAG / LLMCompiler-inspired architecture.

The LLM generates a machine-readable graph of tool calls, with explicit
dependencies and references to upstream outputs. Python validates and
topologically schedules the graph; the LLM does not dispatch each call.
After execution, the planner can generate another DAG based on results.

The current gateway is mutable and not thread-safe, so execution is serial
within each topological order. Independent nodes are explicitly represented
for future parallel scheduling without changing the planner contract.
"""
import json
from graphlib import TopologicalSorter, CycleError
from typing import Any

from pydantic import BaseModel, Field

from .base import BaseAgent


class TaskNode(BaseModel):
    id: str
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list)


class ExecutionGraph(BaseModel):
    tasks: list[TaskNode] = Field(default_factory=list)


def references(value):
    """References use an explicit object: {"$ref": "node_id", "path": ["key"]}."""
    if isinstance(value, dict):
        if "$ref" in value:
            if set(value) - {"$ref", "path"} or not isinstance(value["$ref"], str):
                raise ValueError("Invalid output reference")
            path = value.get("path", [])
            if not isinstance(path, list) or any(
                not isinstance(part, (str, int)) for part in path
            ):
                raise ValueError("Invalid reference path")
            yield value["$ref"]
        else:
            for item in value.values():
                yield from references(item)
    elif isinstance(value, list):
        for item in value:
            yield from references(item)


def resolve(value, results):
    if isinstance(value, dict):
        if "$ref" in value:
            result = results[value["$ref"]]
            for part in value.get("path", []):
                result = result[part]
            return result
        return {key: resolve(item, results) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve(item, results) for item in value]
    return value


def validate_graph(graph, allowed):
    nodes = {node.id: node for node in graph.tasks}
    if len(nodes) != len(graph.tasks) or "" in nodes:
        raise ValueError("Node IDs must be unique and nonempty")
    for node in nodes.values():
        deps = set(node.dependencies)
        if node.tool not in allowed:
            raise ValueError(f"Unknown or disallowed tool: {node.tool}")
        if not deps <= nodes.keys():
            raise ValueError(f"Unknown dependency in {node.id}")
        if not set(references(node.arguments)) <= deps:
            raise ValueError(f"Undeclared output dependency in {node.id}")
    try:
        order = list(TopologicalSorter({
            node.id: node.dependencies for node in nodes.values()
        }).static_order())
    except CycleError as exc:
        raise ValueError("Execution graph contains a cycle") from exc
    return [nodes[node_id] for node_id in order]


class DynamicDAGAgent(BaseAgent):
    def run(self, task, config):
        observations, decisions = [], []
        for _ in range(self.max_rounds):
            graph = self.structured(
                ExecutionGraph,
                "Generate a DAG of additional tool calls. Each node has a unique "
                "ID, tool, arguments, and prerequisite node IDs. Reference an "
                'upstream output with {"$ref":"node_id","path":["field"]}; '
                "declare each referenced node as a dependency. References are "
                "local to this graph. Use an empty graph if evidence is sufficient.",
                self.context(task) + "\nObservations: " +
                json.dumps(observations, default=str),
            )
            decisions.append({"kind": "dag", "graph": graph.model_dump()})
            if not graph.tasks:
                return self.finish(task, observations, decisions)
            try:
                order = validate_graph(graph, self.gateway.allowed & self.gateway.tools.keys())
            except ValueError as exc:
                observations.append({"planning_error": str(exc)})
                continue
            results = {}
            for node in order:
                if any(dep not in results for dep in node.dependencies):
                    observations.append({"node": node.id, "status": "blocked"})
                    continue
                if len(self.gateway.events) >= config.max_tool_calls:
                    return self.finish(task, observations, decisions, "budget_exhausted")
                try:
                    arguments = resolve(node.arguments, results)
                    result = self.gateway.call(node.tool, arguments)
                    results[node.id] = result
                    observations.append({"node": node.id, "tool": node.tool,
                                         "result": result})
                except Exception as exc:
                    observations.append({"node": node.id, "tool": node.tool,
                                         "error": str(exc)})
        return self.finish(task, observations, decisions, "budget_exhausted")
