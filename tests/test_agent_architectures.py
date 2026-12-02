"""Offline tests using a scripted model; no provider API calls."""
import unittest
from types import SimpleNamespace

from agent_eval.core.models import AgentInput, Config, ToolSpec
from agent_eval.tool_gateway.gateway import ToolGateway

try:
    from agent_eval.agents import create_agent
    from agent_eval.agents.dynamic_dag import ExecutionGraph, validate_graph
except ModuleNotFoundError as exc:
    if exc.name != "pydantic":
        raise
    create_agent = None


class ScriptedModel:
    def __init__(self, outputs):
        self.outputs = iter(outputs)

    def with_structured_output(self, schema):
        return SimpleNamespace(invoke=lambda messages: schema.model_validate(
            next(self.outputs)))

    def invoke(self, messages):
        return SimpleNamespace(content="final synthesis")


@unittest.skipIf(create_agent is None, "Optional integration dependencies absent")
class ArchitectureTests(unittest.TestCase):
    def setUp(self):
        def echo(value):
            return {"value": value}

        self.gateway = ToolGateway([ToolSpec("echo", "1", echo, lambda args: None)])
        self.gateway.begin_task(["echo"], 4)
        self.task = AgentInput("test", "Echo a value", {})
        self.config = Config("test", "1")

    def run_agent(self, architecture, outputs):
        return create_agent(architecture, llm=ScriptedModel(outputs),
                            gateway=self.gateway).run(self.task, self.config)

    def test_react(self):
        result = self.run_agent("react", [
            {"kind": "tool", "tool": "echo", "arguments": {"value": 7}},
            {"kind": "finish", "answer": "7"},
        ])
        self.assertEqual(result.answer["text"], "7")
        self.assertEqual(len(self.gateway.events), 1)

    def test_plan_and_execute(self):
        result = self.run_agent("plan_and_execute", [
            {"steps": ["Echo 7"]},
            {"kind": "tool", "tool": "echo", "arguments": {"value": 7}},
            {"kind": "finish", "answer": "7"},
            {"steps": []},
        ])
        self.assertEqual(result.status, "ok")
        self.assertEqual(len(self.gateway.events), 1)

    def test_dag_resolves_dependency(self):
        result = self.run_agent("dynamic_dag", [
            {"tasks": [
                {"id": "b", "tool": "echo", "dependencies": ["a"],
                 "arguments": {"value": {"$ref": "a", "path": ["value"]}}},
                {"id": "a", "tool": "echo", "arguments": {"value": 7}},
            ]},
            {"tasks": []},
        ])
        self.assertEqual(result.status, "ok")
        self.assertEqual([e["arguments"]["value"] for e in self.gateway.events], [7, 7])

    def test_dag_rejects_cycles(self):
        graph = ExecutionGraph.model_validate({"tasks": [
            {"id": "a", "tool": "echo", "dependencies": ["b"]},
            {"id": "b", "tool": "echo", "dependencies": ["a"]},
        ]})
        with self.assertRaises(ValueError):
            validate_graph(graph, {"echo"})


if __name__ == "__main__":
    unittest.main()
